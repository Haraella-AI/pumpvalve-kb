# -*- coding: utf-8 -*-
"""
泵设计常用公式计算器（试点）
=============================
设计原则
--------
1. 每个函数 = 书上一处公式，携带 书页码 / 原式 / 适用范围 / 单位约定。
2. 参数名自带单位（q_m3s、n_rpm、h_m），杜绝单位串用。
3. 每个函数尽量附书上原例题的印刷数值作回归用例；书上没有算例的用 derived
   （自洽校核）标注，`--selftest` 可自证与书一致。

为什么不用模型心算：书上印刷的公式片段会被 OCR 损伤。例：p90 "本书作者统计"
一栏原式指数是 4/3（1/0.75），OCR 丢掉了分母，块变成 (...)^4。
照文本心算得 56.8 m，正确值 3.84 m —— 差 15 倍，而同一格里就印着答案 3.84 m，
模型却看不到这种自相矛盾。脚本 + 印刷答案回归，能把它挡住。
"""
from __future__ import annotations

import contextvars
import math
from dataclasses import dataclass, field
from typing import Callable

G = 9.81  # 书内统一取值 m/s²
RHO_W = 1000.0  # 常温清水 kg/m³


@dataclass(frozen=True)
class Formula:
    id: str
    name: str
    chapter: str
    book_page: int
    latex: str
    ret_unit: str
    validity: str = ""
    note: str = ""
    fn: Callable | None = None
    examples: tuple = field(default_factory=tuple)


REGISTRY: dict[str, Formula] = {}


def _tables():
    """延迟导入 compute/tables 的查询层（避免与 tables 的导入顺序耦合）。"""
    from compute import tables  # noqa: PLC0415
    return tables


def _lookup(table_id: str, key, column=None) -> dict:
    """公式内部查表（出处由 tables.tracing 记录）。"""
    return _tables().lookup(table_id, key, column)


def formula(**meta):
    def deco(fn):
        f = Formula(fn=fn, **meta)
        REGISTRY[f.id] = f
        return fn

    return deco


def calculate(formula_id: str, **params) -> dict:
    """调用一个公式，返回数值 + 出处 + 内部查表轨迹。

    lookups 是公式内部自己查表得到的系数（如 motor_power 的 k、ηt）。
    这些系数没有出现在入参里，但结果依赖它们——必须一并返回，
    否则调用方只能凭记忆引用，等于把一个可核实的数变成了猜测。
    """
    f = REGISTRY.get(formula_id)
    if f is None:
        raise KeyError(f"未知公式 {formula_id}，可用：{', '.join(sorted(REGISTRY))}")
    trace: list = []
    with _tables().tracing() as trace:
        value = f.fn(**params)
    extra = {}
    if isinstance(value, dict):
        # 判据型公式返回 {value, verdict, allow_*, ...}，除 value/unit 外全部并入结果
        extra = {k: v for k, v in value.items() if k not in ("value", "unit")}
        value = value.get("value")
    out = {
        "formula_id": f.id,
        "name": f.name,
        "value": value,
        "unit": f.ret_unit,
        "book_page": f.book_page,
        "latex": f.latex,
        "validity": f.validity,
        "inputs": params,
        "lookups": trace,
    }
    out.update(extra)
    return out


# ---------------------------------------------------------------- 比转速
@formula(
    id="ns",
    name="比转速",
    chapter="第5章",
    book_page=90,
    latex=r"n_s=\frac{3.65\,n\sqrt{Q}}{H^{0.75}}",
    ret_unit="—",
    validity="Q m³/s，H m（单级扬程），n r/min；中国习惯定义",
    note="同一台泵不同工况 n_s 不同，取最高效率点。",
    examples=(
        ({"n_rpm": 2900, "q_m3s": 0.0278, "h_m": 32}, 131.2),
        ({"n_rpm": 2950, "q_m3s": 0.0051, "h_m": 187 / 7}, 65.44),
    ),
)
def ns(n_rpm: float, q_m3s: float, h_m: float) -> float:
    return 3.65 * n_rpm * math.sqrt(q_m3s) / h_m**0.75


@formula(
    id="type_number",
    name="型式数 K（无因次比转速）",
    chapter="第4章",
    book_page=57,
    latex=r"K=0.005\,175\,9\,n_s",
    ret_unit="—",
    validity="n_s 为中国习惯定义值",
    note="式(4-14) K=2πn√Q/[60(gH)^0.75]，与 n_s 之比恒为 0.005 175 9。",
    examples=(({"ns_cn": 65.44}, 0.3387),),
)
def type_number(ns_cn: float) -> float:
    return 0.0051759 * ns_cn


_NS_CODES = ("cn", "us", "uk", "jp", "de")
# 表4-1 的 de 列印 0.274（3.65 的倒数四舍五入），公式给的是精确的 3.65 倍。
# 这里保留精确值，其余四国一律查表，避免同一组系数在代码与表里各写两份。
_NS_DE = 1 / 3.65


def _ns_factor(code: str) -> float:
    code = str(code).strip().lower()
    if code == "de":
        return _NS_DE
    if code not in _NS_CODES:
        raise ValueError(f"国别代号只支持 {list(_NS_CODES)}，收到 {code!r}")
    return _lookup("t4_1_ns", code)["value"]


@formula(
    id="ns_convert",
    name="比转速跨国换算",
    chapter="第4章",
    book_page=57,
    latex=r"n_{s中}=\frac{n_{s美}}{14.16}=\frac{n_{s英}}{12.89}=\frac{n_{s日}}{2.12}=3.65\,n_{s德}",
    ret_unit="—",
    validity="cn/us/uk/jp/de 五套定义，由表4-1",
    note="最易踩的坑：拿美国 n_s 当中国 n_s 用，数值差 14 倍，泵型判断全错。",
    examples=(
        ({"value": 14.16, "frm": "us", "to": "cn"}, 1.0),
        ({"value": 1.0, "frm": "de", "to": "cn"}, 3.65),
        ({"value": 2.12, "frm": "jp", "to": "cn"}, 1.0),
        ({"value": 100.0, "frm": "cn", "to": "us"}, 1416.0, "derived"),
    ),
)
def ns_convert(value: float, frm: str, to: str) -> float:
    # 表4-1 的系数是"该国的 n_s 相对于中国 n_s 的倍率"，故先归一到 cn 再折算到 to
    return value * _ns_factor(to) / _ns_factor(frm)


# ---------------------------------------------------------------- 汽蚀
@formula(
    id="cavitation_C",
    name="汽蚀比转速 C",
    chapter="第5章",
    book_page=90,
    latex=r"C=\frac{5.62\,n\sqrt{Q}}{\mathrm{NPSH_r}^{0.75}}",
    ret_unit="—",
    validity="n r/min，Q m³/s，NPSHr m",
    note="C 越大抗汽蚀越好；只与泵本身几何有关。",
    examples=(
        ({"n_rpm": 2900, "q_m3s": 0.0278, "npshr_m": 4.61}, 862),
        ({"n_rpm": 2900, "q_m3s": 0.0278, "npshr_m": 5.35}, 772),
        ({"n_rpm": 2900, "q_m3s": 0.0278, "npshr_m": 3.93}, 973),
        ({"n_rpm": 2900, "q_m3s": 0.0278, "npshr_m": 3.84}, 990),
    ),
)
def cavitation_C(n_rpm: float, q_m3s: float, npshr_m: float) -> float:
    return 5.62 * n_rpm * math.sqrt(q_m3s) / npshr_m**0.75


@formula(
    id="npsh_from_C",
    name="由 C 反算必需汽蚀余量",
    chapter="第5章",
    book_page=90,
    latex=r"\mathrm{NPSH_r}=\left(\frac{5.62\,n\sqrt{Q}}{C}\right)^{4/3}",
    ret_unit="m",
    validity="C 由统计曲线给出（如 C=990）",
    note="书上原式指数为 4/3（因 1/0.75=4/3），OCR 丢失分母后成 ^4；照 ^4 算得 56.8 m，与同格印刷答案 3.84 m 差 15 倍。",
    examples=(({"C": 990, "n_rpm": 2900, "q_m3s": 0.0278}, 3.84),),
)
def npsh_from_C(C: float, n_rpm: float, q_m3s: float) -> float:
    return (5.62 * n_rpm * math.sqrt(q_m3s) / C) ** (4.0 / 3.0)


@formula(
    id="max_speed_by_npsh",
    name="汽蚀条件允许的最高转速",
    chapter="第8章",
    book_page=247,
    latex=r"n<\frac{C\,\mathrm{NPSH_r}^{3/4}}{5.62\sqrt{Q}}",
    ret_unit="r/min",
    validity="选定 C 后校核；实取转速须小于此值",
    note="p247 例题：C=980、NPSHr=5 m、Q=90 m³/h → 3688 r/min，实取 2950。",
    examples=(({"C": 980, "npshr_m": 5.0, "q_m3s": 0.025}, 3688),
              ({"C": 900, "npshr_m": 4.78, "q_m3s": 0.15}, 1337, 97)),
)
def max_speed_by_npsh(C: float, npshr_m: float, q_m3s: float) -> float:
    return C * npshr_m**0.75 / (5.62 * math.sqrt(q_m3s))


@formula(
    id="npsh_tomas",
    name="托马汽蚀系数法估算 NPSHr",
    chapter="第5章",
    book_page=90,
    latex=r"\sigma=216\times10^{-6}n_s^{4/3},\qquad \mathrm{NPSH_r}=\sigma H",
    ret_unit="m",
    validity="n_s 按中国定义；统计公式，误差可达 ±20%",
    note="p90 例题：n_s=131.2 → σ=0.144，H=32 m → 4.61 m。",
    examples=(({"ns_cn": 131.2, "h_m": 32}, 4.61),),
)
def npsh_tomas(ns_cn: float, h_m: float) -> float:
    return 216e-6 * ns_cn ** (4.0 / 3.0) * h_m


@formula(
    id="npsh_ushijima",
    name="酉岛公式估算 NPSHr",
    chapter="第5章",
    book_page=90,
    latex=r"\mathrm{NPSH_r}=0.001\,24\,n^{4/3}Q^{2/3}+\frac{v_s^2}{2g}",
    ret_unit="m",
    validity="n r/min，Q m³/s，v_s 进口流速 m/s",
    note="p90 例题：n=2900、Q=0.0278、v_s=3.54 → 5.35 m。",
    examples=(({"n_rpm": 2900, "q_m3s": 0.0278, "vs_mps": 3.54}, 5.35),),
)
def npsh_ushijima(n_rpm: float, q_m3s: float, vs_mps: float) -> float:
    return 0.00124 * n_rpm ** (4.0 / 3.0) * q_m3s ** (2.0 / 3.0) + vs_mps**2 / (2 * G)


@formula(
    id="npsh_hexijie",
    name="何希杰统计国标公式估算 NPSHr",
    chapter="第5章",
    book_page=90,
    latex=r"\mathrm{NPSH_r}=8.15\left(\frac{n_s}{100}\right)^{1.59}\left(\frac{H}{100}\right)^{1.02}",
    ret_unit="m",
    validity="n_s 中国定义，H m",
    note="p90 例题：n_s=131.2、H=32 → 3.93 m。",
    examples=(({"ns_cn": 131.2, "h_m": 32}, 3.93),),
)
def npsh_hexijie(ns_cn: float, h_m: float) -> float:
    return 8.15 * (ns_cn / 100) ** 1.59 * (h_m / 100) ** 1.02


@formula(
    id="max_suction_lift",
    name="吸上装置最大几何安装高度",
    chapter="第8章",
    book_page=247,
    latex=r"h_s=\frac{p_a}{\rho g}-h_c-\frac{p_v}{\rho g}-\mathrm{NPSH_a}",
    ret_unit="m",
    validity="吸上装置（液面在泵下方）；倒灌装置末项改为 +h_g",
    note="p247 例题：10.33-0.5-0.24-6.5=3.09 m。各项均为水头，m。",
    examples=(({"h_atm_m": 10.33, "h_loss_m": 0.5, "h_vap_m": 0.24, "npsh_a_m": 6.5}, 3.09),),
)
def max_suction_lift(h_atm_m: float, h_loss_m: float, h_vap_m: float, npsh_a_m: float) -> float:
    return h_atm_m - h_loss_m - h_vap_m - npsh_a_m


# ---------------------------------------------------------------- 效率 / 功率
@formula(
    id="efficiency_at_speed",
    name="转速改变后的效率估算",
    chapter="第4章",
    book_page=65,
    latex=r"\eta=\frac{\eta'\times100}{\eta'+(100-\eta')\left(\frac{n'}{n}\right)^{0.17}}",
    ret_unit="%",
    validity="百分数输入输出；降速幅度不宜过大",
    note="p65 例题：n'=2900、η'=80% → 1450/960/740/590 r/min 分别 78.05/76.82/76.03/75.32。",
    examples=(
        ({"eta_pct_ref": 80, "n_ref_rpm": 2900, "n_rpm": 1450}, 78.05),
        ({"eta_pct_ref": 80, "n_ref_rpm": 2900, "n_rpm": 960}, 76.82),
        ({"eta_pct_ref": 80, "n_ref_rpm": 2900, "n_rpm": 740}, 76.03),
        ({"eta_pct_ref": 80, "n_ref_rpm": 2900, "n_rpm": 590}, 75.32),
    ),
)
def efficiency_at_speed(eta_pct_ref: float, n_ref_rpm: float, n_rpm: float) -> float:
    return eta_pct_ref * 100 / (eta_pct_ref + (100 - eta_pct_ref) * (n_ref_rpm / n_rpm) ** 0.17)


@formula(
    id="mech_efficiency",
    name="机械效率（仅圆盘摩擦损失）",
    chapter="第8章",
    book_page=246,
    latex=r"\eta_m=1-\frac{0.07}{(n_s/100)^{7/6}}",
    ret_unit="—",
    validity="n_s 中国定义；低比转速时可能为负，说明该式失效",
    note="p602 同式：n_s=66 → η_m=0.114（即 88.6%）。",
    examples=(({"ns_cn": 66}, 1 - 0.114),),
)
def mech_efficiency(ns_cn: float) -> float:
    return 1 - 0.07 / (ns_cn / 100) ** (7.0 / 6.0)


@formula(
    id="shaft_power",
    name="泵轴功率",
    chapter="第8章",
    book_page=247,
    latex=r"P=\frac{\rho g Q H}{1000\,\eta}\;(\mathrm{kW})",
    ret_unit="kW",
    validity="Q m³/s，H m，η 为 0–1 小数",
    note="p234：Q=450 m³/h=0.125、H=600、η=0.8 → 919.7 kW；p248：0.025/950/0.65 → 358.4 kW。",
    examples=(
        ({"q_m3s": 0.125, "h_m": 600, "eta": 0.8}, 919.7, 234),
        ({"q_m3s": 0.025, "h_m": 950, "eta": 0.65}, 358.4),
    ),
)
def shaft_power(q_m3s: float, h_m: float, eta: float, rho: float = RHO_W) -> float:
    if not 0 < eta <= 1:
        raise ValueError(f"η 应取 0–1 小数，收到 {eta}（80% 请写 0.8）")
    return rho * G * q_m3s * h_m / (1000 * eta)


@formula(
    id="motor_power",
    name="原动机配用功率",
    chapter="第8章",
    book_page=247,
    latex=r"P_g=\frac{k}{\eta_t}P",
    ret_unit="kW",
    validity="k 按表8-9，ηt 按表8-10；k/eta_t 省略时自动查表",
    note="p248：k=1.1、P=358.4 → 394.2 kW。k 不给则按 P 查表8-9（电动机列）。",
    examples=(
        ({"P_kW": 358.4, "k": 1.1, "eta_t": 1.0}, 394.24),
        ({"P_kW": 358.4}, 1.10 * 358.4, "derived"),          # 自动查表：P>55 → k=1.10
        ({"P_kW": 10.0, "drive": "三角皮带传动"}, 1.25 / 0.92 * 10.0, "derived"),
    ),
)
def motor_power(P_kW: float, k: float | None = None, eta_t: float | None = None,
                drive: str = "直联传动") -> float:
    if k is None:
        k = _lookup("t8_9_k", P_kW, "电动机")["value"]
    if eta_t is None:
        v = _lookup("t8_10_eta_t", drive)["value"]
        if isinstance(v, list):
            raise ValueError(f"{drive} 的 ηt 是范围 {v}，请显式给 eta_t")
        eta_t = v
    return k / eta_t * P_kW


# ---------------------------------------------------------------- 几何 / 转速
@formula(
    id="tip_speed",
    name="叶轮圆周速度 u₂",
    chapter="第3章",
    book_page=44,
    latex=r"u_2=\frac{\pi D_2 n}{60}",
    ret_unit="m/s",
    validity="D₂ m，n r/min",
    note="p44：D₂=0.36、n=1450 → 27.33 m/s。",
    examples=(({"d2_m": 0.36, "n_rpm": 1450}, 27.33),),
)
def tip_speed(d2_m: float, n_rpm: float) -> float:
    return math.pi * d2_m * n_rpm / 60


@formula(
    id="inlet_diameter",
    name="泵进口（或出口）直径",
    chapter="第8章",
    book_page=241,
    latex=r"D=K\sqrt[3]{\frac{Q}{n}}",
    ret_unit="m",
    validity="K_s=4~5（进口），K_d=3.5~4.5（出口）；Q m³/s，n r/min",
    note="p373 例题：K=4、Q=108/3600、n=2970 → 86.5 mm。",
    examples=(({"q_m3s": 108 / 3600, "n_rpm": 2970, "K": 4.0}, 0.0865),),
)
def inlet_diameter(q_m3s: float, n_rpm: float, K: float) -> float:
    return K * (q_m3s / n_rpm) ** (1.0 / 3.0)


# ---------------------------------------------------------------- 轴 / 强度
@formula(
    id="torque",
    name="轴传递扭矩",
    chapter="第21章",
    book_page=624,
    latex=r"M_n=9\,552\,\frac{P}{n}\;(\mathrm{N\cdot m})",
    ret_unit="N·m",
    validity="P kW，n r/min",
    note="p624 的 9552；p249 印的是 9550，两处并存，按各自页取值。",
    examples=(({"P_kW": 100, "n_rpm": 1450}, 658.76, "derived"),),
)
def torque(P_kW: float, n_rpm: float) -> float:
    return 9552 * P_kW / n_rpm


@formula(
    id="unbalance_force",
    name="残余不平衡质量离心力",
    chapter="第21章",
    book_page=624,
    latex=r"F_e=10.98\times10^{-9}G_c\,n^2R\;(\mathrm{N})",
    ret_unit="N",
    validity="G_c 最大半径处残余不平衡质量 g，R 最大半径 mm，n r/min",
    note="式(21-1)。1.12×9.8×10⁻⁹ 的合并常数，不要拆开算。",
    examples=(({"Gc_g": 10, "n_rpm": 2900, "R_mm": 100}, 92.34, "derived"),),
)
def unbalance_force(Gc_g: float, n_rpm: float, R_mm: float) -> float:
    return 10.98e-9 * Gc_g * n_rpm**2 * R_mm


# ---------------------------------------------------------------- 相似定律
@formula(
    id="affinity",
    name="相似定律（转速改变）",
    chapter="第4章",
    book_page=87,
    latex=r"Q_2=Q_1\frac{n_2}{n_1},\quad H_2=H_1\left(\frac{n_2}{n_1}\right)^2,\quad P_2=P_1\left(\frac{n_2}{n_1}\right)^3",
    ret_unit="同输入单位",
    validity="仅转速变化、几何不变；NPSH 按 2 次方",
    note="返回 (Q2,H2,P2)。p87 例题：H=70、n 2800→1300 → 15.1 m。",
    examples=(
        ({"q1": 1.0, "h1": 70.0, "p1": 1.0, "n1_rpm": 2800, "n2_rpm": 1300}, [0.4643, 15.1, 0.1001]),
    ),
)
def affinity(q1: float, h1: float, p1: float, n1_rpm: float, n2_rpm: float) -> tuple:
    r = n2_rpm / n1_rpm
    return (q1 * r, h1 * r * r, p1 * r**3)


@formula(
    id="hydraulic_efficiency",
    name="水力效率",
    chapter="第8章",
    book_page=245,
    latex=r"\eta_h=1+0.083\,5\lg\sqrt[3]{\frac{Q}{n}}",
    ret_unit="—",
    validity="Q m³/s（双吸泵取 Q/2），n r/min",
    note="对数式，Q/n 越小效率越低；无量纲。",
    examples=(({"q_m3s": 0.025, "n_rpm": 2950}, 0.8588),),
)
def hydraulic_efficiency(q_m3s: float, n_rpm: float) -> float:
    return 1 + 0.0835 * math.log10((q_m3s / n_rpm) ** (1.0 / 3.0))


@formula(
    id="volumetric_efficiency",
    name="容积效率",
    chapter="第8章",
    book_page=245,
    latex=r"\eta_v=\frac{1}{1+0.68\,n_s^{-2/3}}",
    ret_unit="—",
    validity="n_s 中国定义",
    note="n_s<100 时容积损失明显；低比转速泵 η_v 常低于 0.95。",
    examples=(({"ns_cn": 100}, 0.9694),),
)
def volumetric_efficiency(ns_cn: float) -> float:
    return 1 / (1 + 0.68 * ns_cn ** (-2.0 / 3.0))


@formula(
    id="total_efficiency_components",
    name="总效率（三效率分解）",
    chapter="第8章",
    book_page=246,
    latex=r"\eta=\eta_h\,\eta_v\,\eta_m",
    ret_unit="—",
    validity="p246：先定总效率，再按此式分配到三个分效率",
    note="η_m 用 mech_efficiency 式（含圆盘摩擦）。总效率本身可查表8-3~8-8 并减 Δη。",
    examples=(({"ns_cn": 100, "q_m3s": 0.025, "n_rpm": 2950},
               0.8588 * 0.9694 * (1 - 0.07)),),
)
def total_efficiency_components(ns_cn: float, q_m3s: float, n_rpm: float) -> float:
    return hydraulic_efficiency(q_m3s, n_rpm) * volumetric_efficiency(ns_cn) * mech_efficiency(ns_cn)


# ---------------------------------------------------------------- 分片装载
# parts/*.py 各自导出 FUNCS（dict 列表），不 import 本模块，避免循环导入。
def _load_parts() -> int:
    import glob
    import importlib.util
    import os as _os
    import sys as _sys

    here = _os.path.dirname(_os.path.abspath(__file__))
    n = 0
    for path in sorted(glob.glob(_os.path.join(here, 'parts', '*.py'))):
        if _os.path.basename(path).startswith('_'):
            continue
        spec = importlib.util.spec_from_file_location('fp_' + _os.path.basename(path)[:-3], path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for d in getattr(mod, 'FUNCS', []):
            if d['id'] in REGISTRY:
                raise RuntimeError(f"重复公式 id: {d['id']} ({path})")
            REGISTRY[d['id']] = Formula(**d)
            # 同时挂到模块上，便于 F.pipeline_velocity(...) 这样直接调用
            if not hasattr(_sys.modules[__name__], d['id']):
                setattr(_sys.modules[__name__], d['id'], d['fn'])
            n += 1
    return n


# 分片在全部内联公式注册完成之后再装载：否则分片若撞上后注册的 id，
# 会静默覆盖而不会触发上面的重复检查。


# ---------------------------------------------------------------- 选型（绑表）
@formula(
    id="motor_rated_speed",
    name="按极数定电机额定转速",
    chapter="第8章",
    book_page=242,
    latex=r"n=n_0(1-s)",
    ret_unit="r/min",
    validity="poles 为极数（2/4/6/8/10/12）；slip 默认 0.02（书上按 2% 左右滑差）",
    note=("p242：同步转速查表8-2（2极=3000、4极=1500…），额定转速按 n=n0(1-s)。"
          "4 极 ≈1470、2 极 ≈2940。用户说 2900 r/min 时应对应 2 极，不是 4 极。"),
    examples=(
        ({"poles": 4, "slip": 0.0}, 1500),      # 同步转速，p242 表8-2
        ({"poles": 2, "slip": 0.0}, 3000),
        ({"poles": 4}, 1470, "derived"),
        ({"poles": 2}, 2940, "derived"),
    ),
)
def motor_rated_speed(poles: int, slip: float = 0.02) -> float:
    n0 = _lookup("t8_2_sync", poles)["value"]
    return n0 * (1 - slip)


@formula(
    id="pump_efficiency",
    name="泵总效率（查表 + 比转速修正）",
    chapter="第8章",
    book_page=243,
    latex=r"\eta=\eta_{表}(Q)-\Delta\eta(n_s)",
    ret_unit="%",
    validity="Q m³/h，n_s 中国定义；kind = single/multi/oil/deepwell/sub_lower/sub_upper",
    note=("p243：表8-3~8-8 的值对应 n_s=120~210，超出须减 Δη（表8-6）。"
          "kind: single=单级清水、multi=多级清水、oil=油泵/耐腐蚀、deepwell=深井、"
          "sub_lower/sub_upper=潜水泵下泵/上泵。两表的取值过程见返回的 lookups。"),
    examples=(
        ({"q_m3h": 90, "ns_cn": 150}, 77.6),                       # 表8-3 p243
        ({"q_m3h": 5, "ns_cn": 150}, 58.0),                        # 表8-3 p243
        ({"q_m3h": 90, "ns_cn": 60}, 70.1, "derived"),             # 77.6 − Δη 7.5
        ({"q_m3h": 200, "ns_cn": 300, "kind": "multi"}, 73.9, "derived"),  # 76.9 − 3.0
    ),
)
def pump_efficiency(q_m3h: float, ns_cn: float, kind: str = "single") -> float:
    return _tables().efficiency(q_m3h, ns_cn, kind)["efficiency_pct"]


@formula(
    id="seal_pv_check",
    name="机械密封 pv 值校核",
    chapter="第22章",
    book_page=691,
    latex=r"pv=p\,v\leqslant[pv]",
    ret_unit="MPa·m/s",
    validity="p MPa（端面比压）、v m/s（端面平均速度）；pair 取表22-3 的摩擦副名，如 'SiC—石墨'",
    note=("p692~693 算例给出 pv 的算法；许用 [pv] 查表22-3（p691）。"
          "许用值是区间时按下限判定（保守），区间本身仍在 allow_pv 里返回。"
          "摩擦副名里的破折号全角半角都接受。"),
    examples=(
        # 书上只给 pv、不给判定；[pv]=18 见 p691 表22-3
        ({"p_mpa": 0.48, "v_mps": 9.6, "pair": "SiC—石墨"}, 4.608, "derived"),
        ({"p_mpa": 0.252, "v_mps": 8.94, "pair": "WC—青铜"}, 2.253, "derived"),
    ),
)
def seal_pv_check(p_mpa: float, v_mps: float, pair: str) -> dict:
    pv = p_mpa * v_mps
    t = _tables()
    name = _resolve_pair(t, pair)
    r = t.lookup("t22_3_pv", name)
    allow = r["value"]
    limit = min(allow) if isinstance(allow, list) else allow
    ratio = pv / limit
    return {
        "value": pv,
        "pv": round(pv, 4),
        "pair": name,
        "allow_pv": allow,
        "limit_used": limit,
        "utilization": round(ratio, 3),
        "verdict": "合格" if ratio <= 1 else "超限",
        "conclusion": (f"pv={pv:.2f} ≤ [pv]={limit}，合格" if ratio <= 1
                       else f"pv={pv:.2f} > [pv]={limit}，超限，换摩擦副或降 p·v"),
    }


def _resolve_pair(t, pair: str) -> str:
    """摩擦副名的破折号/箭头写法不统一，容错到表里的标准写法。"""
    cand = t.TABLES["t22_3_pv"]["xs"]
    if pair in cand:
        return pair
    norm = (str(pair).replace("－", "—").replace("-", "—").replace("–", "—")
            .replace(" ", "").upper())
    for k in cand:
        if (k.replace("－", "—").replace("-", "—").replace("–", "—")
                .replace(" ", "").upper()) == norm:
            return k
    raise ValueError(f"表22-3 无摩擦副 {pair!r}，可选：{cand}")


@formula(
    id="shaft_safety_check",
    name="轴强度安全系数校核",
    chapter="第21章",
    book_page=627,
    latex=r"n=\frac{\sigma_s}{\sigma_d}\;\geqslant\;[n]",
    ret_unit="—",
    validity="σs、σd 用 MPa；sigma_ratio=σs/σ-1；section 取表21-3 的列名（如 '轴上/键槽'）",
    note=("p631 例：40Cr，σs=736、σd=56.7 → n=13；σs/σ-1=736/402=1.83，"
          "查表21-3 取 1.8 档 → [n]=17；因 13<17，书上结论是'应进行疲劳计算'。"
          "sigma_ratio 会就近吸附到表内档位（1.83→1.8），不要自己取整。"),
    examples=(
        ({"sigma_s_mpa": 736.0, "sigma_d_mpa": 56.7, "sigma_ratio": 1.83,
          "section": "轴上/键槽"}, 13, 631),
        ({"sigma_s_mpa": 736.0, "sigma_d_mpa": 56.7, "sigma_ratio": 1.83,
          "section": "轴上/键槽", "steel": "合金钢"}, 13, 631),
    ),
)
def shaft_safety_check(sigma_s_mpa: float, sigma_d_mpa: float, sigma_ratio: float,
                       section: str, steel: str = "合金钢") -> dict:
    t = _tables()
    rows = t.TABLES["t21_3_allow_safety"]["xs"]
    keys = [k for k in rows if str(k).startswith(steel)]
    if not keys:
        raise ValueError(f"表21-3 无材料档 {steel!r}，可选：{[str(k).split()[0] for k in rows]}")

    def num(k):
        try:
            return float(str(k).split()[-1])
        except ValueError:
            return None

    keys = [k for k in keys if num(k) is not None]
    if not keys:
        raise ValueError(f"表21-3 的材料档 {steel!r} 无法解析 σs/σ-1，数据有问题")
    key = min(keys, key=lambda k: abs(num(k) - sigma_ratio))
    r = t.lookup("t21_3_allow_safety", key, section)
    allow = r["value"]
    n = sigma_s_mpa / sigma_d_mpa
    return {
        "value": round(n, 2),
        "n": round(n, 2),
        "allow_n": allow,
        "row": key,
        "section": r["column"],
        "verdict": "合格" if n >= allow else "不合格",
        "conclusion": (f"n={n:.1f} ≥ [n]={allow}，安全" if n >= allow
                       else f"n={n:.1f} < [n]={allow}，需做疲劳强度计算"),
    }


# ---------------------------------------------------------------- 分片装载
# 放在所有内联公式之后：重复 id 检查才能覆盖整个注册表。
_N_FROM_PARTS = _load_parts()


# ---------------------------------------------------------------- 自检
def _close(got, want, rtol=0.005) -> bool:
    if isinstance(want, (list, tuple)):
        if not isinstance(got, (list, tuple)) or len(got) != len(want):
            return False
        return all(_close(g, w, rtol) for g, w in zip(got, want))
    return abs(got - want) <= abs(want) * rtol + 1e-9


def _fmt(v) -> str:
    if isinstance(v, (list, tuple)):
        return "(" + ", ".join(f"{x:.4g}" for x in v) + ")"
    return f"{v:.4g}"


def selftest(verbose: bool = True) -> int:
    total = fail = 0
    for fid, f in REGISTRY.items():
        for ex in f.examples:
            params, want = ex[0], ex[1]
            total += 1
            try:
                got = f.fn(**params)
            except Exception as e:  # noqa: BLE001
                fail += 1
                print(f"  ERR  {fid:20s} {e}")
                continue
            if isinstance(got, dict):
                got = got.get("value")
            ok = _close(got, want)
            if not ok:
                fail += 1
                print(f"  FAIL {fid:20s} p{f.book_page}  got={got!r}  book={want!r}  {params}")
            elif verbose:
                print(f"  ok   {fid:20s} p{f.book_page}  {_fmt(got)} ≈ {_fmt(want)}")
    print(f"\n{total - fail}/{total} 通过（{len(REGISTRY)} 个公式）")
    return fail


if __name__ == "__main__":
    import sys

    if "--selftest" in sys.argv:
        sys.exit(1 if selftest() else 0)
    for fid, f in sorted(REGISTRY.items()):
        print(f"{fid:20s} p{f.book_page:<4} {f.name}")
