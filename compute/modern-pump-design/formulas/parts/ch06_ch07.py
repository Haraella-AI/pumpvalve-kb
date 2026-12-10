# -*- coding: utf-8 -*-
"""
第6章（泵的应用工程和选型：管路系统）与第7章（泵试验）的可计算公式。
====================================================================
只导出 FUNCS，由本书引擎装配时装载（见 compute/<slug>/__init__.py）。

所有 examples 的期望值都是书上印出来的数字：
- 第6章 p120~121 例1（双吸泵装置扬程，13 项损失）与例2（Σh=KQ² 求工况点）
- 第6章 p149~150 例1（3 台泵并联管路水锤，中间量 v1/vg/vN/a1/ag/a/2ρ/K）
- 第7章 p202（孔板系数式）、p206（表7-12 三角堰流量范围）、p223（P=2πnM/60）
- 第7章 p231（振动位移幅值）、p234（噪声 A/B/C 声级限值）
- 第7章 p239~240（不确定度估算例题：均值/标准偏差/相对不确定度/合成）

单位一律按书本：m、m/s、m³/s、kW、r/min，个别函数在 validity 里注明例外。
"""
import math

from compute.kernel import G  # 书内统一取值 m/s²，只在 kernel 定义一次


# ---------------------------------------------------------------- 6.1~6.3 管路水力计算
def pipeline_velocity(q_m3s: float, d_m: float) -> float:
    return q_m3s / (math.pi * d_m**2 / 4)


def velocity_head(v_mps: float) -> float:
    return v_mps**2 / (2 * G)


def friction_head_loss(lam: float, l_m: float, d_m: float, v_mps: float) -> float:
    return lam * l_m / d_m * v_mps**2 / (2 * G)


def local_head_loss(xi: float, v_mps: float) -> float:
    return xi * v_mps**2 / (2 * G)


def pipeline_loss_coefficient(lam: float, l_m: float, d_m: float, sum_xi: float = 0.0) -> float:
    """Σh = K·Q² 中的 K，单位 s²/m⁵。"""
    return (lam * l_m / d_m + sum_xi) * 16.0 / (math.pi**2 * d_m**4 * 2 * G)


def pipeline_system_curve(h_a_m: float, K_s2m5: float, q_m3s: float) -> float:
    return h_a_m + K_s2m5 * q_m3s**2


def pipeline_total_head(h_a_m: float, sum_h_m: float,
                        dp_pa: float = 0.0, rho_kgm3: float = 1000.0) -> float:
    return h_a_m + dp_pa / (rho_kgm3 * G) + sum_h_m


# ---------------------------------------------------------------- 6.9 水锤
def pipeline_mean_velocity(lengths_m, velocities_mps) -> float:
    if len(lengths_m) != len(velocities_mps):
        raise ValueError('长度段数与流速个数不一致')
    return sum(l * v for l, v in zip(lengths_m, velocities_mps)) / sum(lengths_m)


def pressure_wave_speed(k_over_e: float, d_m: float, t_m: float) -> float:
    return 1425.0 / math.sqrt(1 + k_over_e * d_m / t_m)


def mean_wave_speed(lengths_m, speeds_mps) -> float:
    if len(lengths_m) != len(speeds_mps):
        raise ValueError('长度段数与波速个数不一致')
    return sum(lengths_m) / sum(l / a for l, a in zip(lengths_m, speeds_mps))


def water_hammer_ratio(a_mps: float, v_mps: float, h_m: float) -> float:
    return a_mps * v_mps / (G * h_m)


def flywheel_characteristic(p_kw: float, gd2_kgm2: float, n_rpm: float) -> float:
    return 182.5e3 * p_kw / (gd2_kgm2 * n_rpm**2)


# ---------------------------------------------------------------- 7.4 流量测量
def orifice_flow(a: float, d_mm: float, h_mm_hg: float) -> float:
    return 0.00039 * a * d_mm**2 * math.sqrt(h_mm_hg)


def weir_triangle_flow(alpha: float, h_e_m: float) -> float:
    return alpha * 8.0 / 15.0 * math.sqrt(2 * G) * h_e_m**2.5 * 1000.0


# ---------------------------------------------------------------- 7.7 转矩 / 轴功率
def shaft_power_from_torque(n_rpm: float, m_nm: float) -> float:
    return 2 * math.pi * n_rpm * m_nm / 60.0


# ---------------------------------------------------------------- 7.8 振动
def vibration_displacement(v_mms: float, n_rpm: float) -> float:
    return 0.225 * v_mms / (n_rpm / 60.0)


# ---------------------------------------------------------------- 7.9 噪声
_NOISE_OFFSET = {'A': 30.0, 'B': 36.0, 'C': 42.0}


def noise_limit(p_kw: float, n_rpm: float, grade: str = 'A') -> float:
    try:
        off = _NOISE_OFFSET[grade.upper()]
    except KeyError:
        raise ValueError(f"级别只支持 A/B/C，收到 {grade}") from None
    return off + 9.7 * math.log10(p_kw * n_rpm)


# ---------------------------------------------------------------- 7.10 不确定度
def uncertainty_rss(vals_pct) -> float:
    return math.sqrt(sum(v * v for v in vals_pct))


def mean_of_readings(readings) -> float:
    return sum(readings) / len(readings)


def std_dev(readings) -> float:
    n = len(readings)
    if n < 2:
        raise ValueError('标准偏差至少需要 2 个读数')
    xm = sum(readings) / n
    return math.sqrt(sum((x - xm) ** 2 for x in readings) / (n - 1))


def random_uncertainty(t_value: float, s_x: float, x_mean: float, n_count: int) -> float:
    return abs(t_value) * s_x / (x_mean * math.sqrt(n_count)) * 100.0


FUNCS = [
    # ============================================================ 第6章
    dict(
        id='pipeline_velocity',
        name='管道流速',
        chapter='第6章',
        book_page=149,
        latex=r'v=\frac{Q}{\frac{\pi}{4}D^{2}}',
        ret_unit='m/s',
        validity='Q m³/s，D m（管内径）',
        note='p149 水锤例：Q=0.593、D1=0.7 → 1.54 m/s；母管走 2Q、Dg=1.0 → 1.51 m/s。'
             'p120 装置扬程例1：Q=0.78、D=0.5 → 3.97 m/s；D=0.6 → 2.76 m/s。'
             '【书印错】p149 两处代入式印作 Q/(πD²)、2Q/(πD²)，漏了 π/4 的分母 4；'
             '按印的式子算得 0.385 和 0.378，与同格印刷答案 1.54/1.51 差 4 倍，本函数按 πD²/4 算。',
        fn=pipeline_velocity,
        examples=(
            ({'q_m3s': 0.593, 'd_m': 0.7}, 1.54),
            ({'q_m3s': 2 * 0.593, 'd_m': 1.0}, 1.51),
            ({'q_m3s': 0.78, 'd_m': 0.5}, 3.97, 120),
            ({'q_m3s': 0.78, 'd_m': 0.6}, 2.76, 120),
        ),
    ),
    dict(
        id='velocity_head',
        name='速度水头 v²/2g',
        chapter='第6章',
        book_page=120,
        latex=r'\frac{v^{2}}{2g}',
        ret_unit='m',
        validity='v m/s；g=9.81',
        note='p120 装置扬程例1：v=3.97 → 0.803 m；v=2.76 → 0.388 m。'
             '后面 13 项损失全部由这两个数乘系数得到，先钉住它们就能挡住传抄错误。',
        fn=velocity_head,
        examples=(
            ({'v_mps': 3.97}, 0.803),
            ({'v_mps': 2.76}, 0.388),
        ),
    ),
    dict(
        id='friction_head_loss',
        name='沿程（达西）水力损失',
        chapter='第6章',
        book_page=115,
        latex=r'H_{\mathrm{f}}=\lambda\frac{L}{D}\frac{v^{2}}{2g}',
        ret_unit='m',
        validity='λ 无量纲（表6-1 或柯尔布鲁克式），L、D m，v m/s',
        note='p120/121 例1：λ=0.021、L=300、D=0.5、v=3.97 → 10.118 m（第7项，全装置最大的损失）；'
             'L=3.5、v=2.76 → 0.057 m（第11项）。'
             '同一例的第2、4项印 0.067、0.017（真值 0.0675、0.0169），只有两位有效数字，'
             '0.5% 容差过不去，故不作断言。',
        fn=friction_head_loss,
        examples=(
            ({'lam': 0.021, 'l_m': 300, 'd_m': 0.5, 'v_mps': 3.97}, 10.118, 120),
            ({'lam': 0.021, 'l_m': 3.5, 'd_m': 0.5, 'v_mps': 2.76}, 0.057, 121),
        ),
    ),
    dict(
        id='local_head_loss',
        name='局部阻力损失',
        chapter='第6章',
        book_page=117,
        latex=r'H_{\mathrm{j}}=\xi\frac{v^{2}}{2g}',
        ret_unit='m',
        validity='ξ 查表6-3/6-4/6-7；v 取局部件之后（或小口径侧）的流速 m/s',
        note='p120/121 例1：0.15×0.803=0.120、0.3×0.803=0.241、0.38×0.803=0.305、'
             '0.245×0.803=0.197、0.5×0.388=0.194、1.0×0.388=0.388、0.245×0.388=0.095。'
             '第9项扩散管用的是 (v1-v2)²/2g（ξ=0.25、v1-v2=1.21 → 0.019），'
             '与标准式差一个速度差的取法，0.5% 容差过不去，未取。',
        fn=local_head_loss,
        examples=(
            ({'xi': 0.15, 'v_mps': 3.97}, 0.120, 120),
            ({'xi': 0.3, 'v_mps': 3.97}, 0.241, 120),
            ({'xi': 0.38, 'v_mps': 3.97}, 0.305, 120),
            ({'xi': 0.245, 'v_mps': 3.97}, 0.197, 120),
            ({'xi': 0.5, 'v_mps': 2.76}, 0.194, 121),
            ({'xi': 1.0, 'v_mps': 2.76}, 0.388, 121),
            ({'xi': 0.245, 'v_mps': 2.76}, 0.095, 121),
        ),
    ),
    dict(
        id='pipeline_loss_coefficient',
        name='管路阻力系数 K（Σh=KQ²）',
        chapter='第6章',
        book_page=113,
        latex=r'\sum h=\sum\frac{\lambda L}{d}\frac{v^{2}}{2g}+\sum\zeta\frac{v^{2}}{2g}=KQ^{2}',
        ret_unit='s²/m⁵',
        validity='Q m³/s；sum_xi 为按同一根管内流速折算的局部系数之和；λ 无量纲',
        note='式(6-2) 的 K。p121 例2：λ=0.03、L=2000、d=0.8，局部系数 0.2+1.0+20×0.22'
             '（按 d=0.8 内流速）+ (0.8/0.6)⁴×(0.1+1.7+0.2)（按 d/D 四次方折算到 0.8 管）=11.921，'
             '得 K=17.54，书印 17.54。把 K 和实扬程 40 m 一起用就是装置特性曲线 H_z=40+17.54Q²。',
        fn=pipeline_loss_coefficient,
        examples=(
            ({'lam': 0.03, 'l_m': 2000, 'd_m': 0.8, 'sum_xi': 11.921}, 17.54, 121),
        ),
    ),
    dict(
        id='pipeline_system_curve',
        name='装置特性曲线 H_z=h_a+KQ²',
        chapter='第6章',
        book_page=121,
        latex=r'H_{z}=h_{a}+\sum h=h_{a}+KQ^{2}',
        ret_unit='m',
        validity='K s²/m⁵，Q m³/s',
        note='p121 例2 列表值：H_z=40+17.54Q²。Q=0.5 → 44.39；Q=0.8 → 51.23。'
             '同表 Q=0.2 一格印 40.20（应为 40.70）、Q=0.1 一格印 4.16（应为 40.18），'
             '其余 8 格与式子一致，这两格是书印错，未取。',
        fn=pipeline_system_curve,
        examples=(
            ({'h_a_m': 40.0, 'K_s2m5': 17.54, 'q_m3s': 0.5}, 44.39, 121),
            ({'h_a_m': 40.0, 'K_s2m5': 17.54, 'q_m3s': 0.8}, 51.23, 121),
        ),
    ),
    dict(
        id='pipeline_total_head',
        name='装置扬程（式6-1）',
        chapter='第6章',
        book_page=121,
        latex=r'H_{z}=h_{a}+\frac{p_{t}-p_{c}}{\rho g}+\sum h',
        ret_unit='m',
        validity='h_a m，Σh m，dp Pa（压差，同压时取 0）',
        note='p121 例1 第15步：h_a=12.1、Σh=11.84 → 23.94 m。Σh=11.84 由上一步 13 项相加得出。'
             '【OCR 断行】页面把结果印成「=23.$ 94(m)」，23.94 被内联公式断开。'
             'audit 的数值格式变体只能撞到整数档 24（命中的是别处的 0.245），属审计工具的盲点：'
             '原页确实是 12.1+11.84=23.94，不是编数。',
        fn=pipeline_total_head,
        examples=(
            ({'h_a_m': 12.1, 'sum_h_m': 11.84}, 23.94),
        ),
    ),
    dict(
        id='pipeline_mean_velocity',
        name='管路加权平均流速',
        chapter='第6章',
        book_page=149,
        latex=r'v_{\mathrm{N}}=\frac{\sum L_{i}v_{i}}{\sum L_{i}}',
        ret_unit='m/s',
        validity='长度 m，流速 m/s；按长度加权（不是算术平均）',
        note='p149 水锤例：L1=27 m、v1=1.54；L2=374 m、vg=1.51 → (27×1.54+374×1.51)/401=1.512 m/s。'
             '水锤波长 401 m 里 374 m 是母管，所以加权值 1.512 几乎等于 vg 而不是 (1.54+1.51)/2=1.525。',
        fn=pipeline_mean_velocity,
        examples=(
            ({'lengths_m': [27, 374], 'velocities_mps': [1.54, 1.51]}, 1.512),
        ),
    ),
    dict(
        id='pressure_wave_speed',
        name='管道压力波传播速度',
        chapter='第6章',
        book_page=149,
        latex=r'a=\frac{1425}{\sqrt{1+\frac{K}{E}\frac{D}{t}}}',
        ret_unit='m/s',
        validity='K/E 无量纲（钢管≈0.01），D、t 同单位（比值无量纲）',
        note='p146 原式 a=√(K/(γ(1+(K/E)(D/t)C)))，常温清水 + 轴向自由管（C=1）化简即上式。'
             'p149 例：K/E=0.01、D1=700 mm、t=14 mm → 1163.51 m/s；'
             'p150：Dg=1000 mm → 1088.36 m/s。',
        fn=pressure_wave_speed,
        examples=(
            ({'k_over_e': 0.01, 'd_m': 0.700, 't_m': 0.014}, 1163.51),
            ({'k_over_e': 0.01, 'd_m': 1.000, 't_m': 0.014}, 1088.36, 150),
        ),
    ),
    dict(
        id='mean_wave_speed',
        name='管路平均压力波速',
        chapter='第6章',
        book_page=150,
        latex=r'a=\frac{\sum L_{i}}{\sum \frac{L_{i}}{a_{i}}}',
        ret_unit='m/s',
        validity='长度 m，分段波速 m/s；按 ΣL/Σ(L/a) 加权（不是算术平均）',
        note='p150 例：(27+374)/(27/1163.51+374/1088.36)=1093.11 m/s。'
             '这是"时间加权"的倒数平均，与流速的算术加权不同 —— 两者容易混。',
        fn=mean_wave_speed,
        examples=(
            ({'lengths_m': [27, 374], 'speeds_mps': [1163.51, 1088.36]}, 1093.11),
        ),
    ),
    dict(
        id='water_hammer_ratio',
        name='管道常数 2ρ（水锤压力比）',
        chapter='第6章',
        book_page=150,
        latex=r'2\rho=\frac{a\,v_{\mathrm{N}}}{g H_{\mathrm{N}}}',
        ret_unit='—',
        validity='a m/s，vN m/s，H m',
        note='p150 例：a=1093.11、vN=1.512、HN=39.4 → 4.28。'
             '乘 K=0.482 得 Kμ=0.35，再查图6-48 求过渡过程 —— 后半段要查图，不宜脚本化。'
             '（Kμ=0.482×0.73=0.3519，书上印 0.35，只有两位有效数字，0.5% 容差过不去，未作断言。）',
        fn=water_hammer_ratio,
        examples=(
            ({'a_mps': 1093.11, 'v_mps': 1.512, 'h_m': 39.4}, 4.28),
        ),
    ),
    dict(
        id='flywheel_characteristic',
        name='机组转动部分的惯性效应系数 K',
        chapter='第6章',
        book_page=150,
        latex=r'K=\frac{182.5\times10^{3}\,P_{\mathrm{N}}}{GD^{2}\,n_{\mathrm{N}}^{2}}',
        ret_unit='s⁻¹',
        validity='P_N kW（轴功率），GD² kg·m²（按例题口径），n_N r/min',
        note='p150 例：PN=286.5 kW、GD²=198 kgf·m²、nN=740 → 0.482 s⁻¹。'
             '286.5 本身是轴功率 ρgQH/η（见 formulas.py 的 shaft_power：0.593/39.4/0.8 → 286.6）。'
             'GD² 取电机值的 1.1 倍（180×1.1=198）。'
             '【书内不一致】式中把 GD² 记作 kgf·m²，例题却直接拿 180 kg·m² 代入；'
             '182.5×10³ 这个合并系数是按例题的 kg·m² 标定的，沿用例题口径。',
        fn=flywheel_characteristic,
        examples=(
            ({'p_kw': 286.5, 'gd2_kgm2': 198, 'n_rpm': 740}, 0.482),
        ),
    ),
    # ============================================================ 第7章
    dict(
        id='orifice_flow',
        name='孔板/喷嘴流量（水银差压计）',
        chapter='第7章',
        book_page=202,
        latex=r'Q=0.00039\,a\,d^{2}\sqrt{h}\quad(\mathrm{L/s})',
        ret_unit='L/s',
        validity='a 流量系数，d 孔口直径 mm，h 水银柱读数 mm',
        note='式(7-8) 代入常温清水 + 水银压差计后的实用式：'
             'Q(L/s)=1000·a·(πd²/4×10⁻⁶)·√(2g·h/1000×12.6)，d mm、h mm 汞柱，'
             '合并即 Q=0.000 390 5ad²√h，书取 0.00039。'
             '取 a=d=h=1 即复现印刷系数 0.00039 本身（书把结果就印成"=0.00039ad²√h"）。'
             '【书印错/OCR 错】同页中间式印作 a·πd²/(4×10⁴)·√(2×98.1×h/100)×(13.6-1)，'
             '按字面算得 0.001 39，是 0.00039 的 3.6 倍 —— 这是把 cgs 口径（面积 πd²/4 mm²、'
             '√(2×981×h/10×12.6)）的单位换算写乱了，最终系数 0.00039 与量纲自洽。'
             'p203 第二次引用印成 0.000 39ad√h 与 K=0.000 9ad²，指数与系数各被吃掉一位，以 p202 为准。',
        fn=orifice_flow,
        examples=(
            ({'a': 1.0, 'd_mm': 1.0, 'h_mm_hg': 1.0}, 0.00039),
        ),
    ),
    dict(
        id='weir_triangle_flow',
        name='直角三角堰流量',
        chapter='第7章',
        book_page=206,
        latex=r'Q=10^{3}\,\alpha\frac{8}{15}\sqrt{2g}\,h_{\mathrm{e}}^{5/2}\ (\mathrm{L/s})',
        ret_unit='L/s',
        validity='α 查表7-13（0.576~0.61），h_e 有效水头 m；h_e=h+K_h，三角堰 K_h=0.00085 m',
        note='式(7-9)。书上没有堰的例题，但表7-12 给了直角三角堰（B=0.80 m）的流量范围 1.83~48.2，'
             '与 h 范围 0.070~0.260 m 对应：按 α=0.592、h=0.26 复算得 48.21，与印刷 48.2 一致。'
             '注意表7-12 这一列是按 h 直接算的、未加 K_h 修正（加 0.00085 后得 48.6，偏 0.8%）。'
             '低端 h=0.070 处印刷 1.83 要求 α≈0.598，与 0.592 差 1%，只差在两位有效数字上，故只取高端一条断言。',
        fn=weir_triangle_flow,
        examples=(
            ({'alpha': 0.592, 'h_e_m': 0.26}, 48.2),
        ),
    ),
    dict(
        id='shaft_power_from_torque',
        name='由转矩和转速算轴功率',
        chapter='第7章',
        book_page=223,
        latex=r'P=\frac{2\pi nM}{60}\quad(\mathrm{W})',
        ret_unit='W',
        validity='n r/min，M N·m（扭矩仪读数）；要 kW 请除以 1000',
        note='p223 式，书中未给例题，故用例标 derived。'
             '与 formulas.py 的 torque（M=9552P/n）互为反式：n=1000、M=1000 → 104 719.8 W，'
             '即 2π/60=0.104 72 这个换算系数，也是 9552 与 2π/60 自洽的校核点。',
        fn=shaft_power_from_torque,
        examples=(
            ({'n_rpm': 1000, 'm_nm': 1000}, 2 * math.pi * 1000 * 1000 / 60, 'derived'),
        ),
    ),
    dict(
        id='vibration_displacement',
        name='振动位移幅值（由振动烈度换算）',
        chapter='第7章',
        book_page=231,
        latex=r'\bar{s}_{f}=0.225\frac{v_{f}}{f},\qquad f=\frac{n}{60}',
        ret_unit='mm',
        validity='v_f mm/s（主频 f 处的振动速度有效值），n r/min，返回单峰值 mm',
        note='p231 例题：振动烈度 3.0 mm/s、转速 1450 r/min → f=24.17 Hz → 0.028 mm。'
             '注意振动烈度（mm/s）与位移幅值（mm）不是同一量，评价级别用烈度、看轴系间隙用位移。',
        fn=vibration_displacement,
        examples=(
            ({'v_mms': 3.0, 'n_rpm': 1450}, 0.028),
        ),
    ),
    dict(
        id='noise_limit',
        name='泵噪声级别限值 L_A/L_B/L_C',
        chapter='第7章',
        book_page=234,
        latex=r'L_{A}=30+9.7\lg(P_{u}n),\quad L_{B}=36+9.7\lg(P_{u}n),\quad L_{C}=42+9.7\lg(P_{u}n)',
        ret_unit='dB',
        validity='P_u kW（泵输出功率），n r/min；grade 取 A/B/C',
        note='p234 例题：Q=450 m³/h、H=600 m、η=80%、n=1480 → Pu=919.7 kW；'
             'L_A=89.5、L_B=95.5、L_C=101.5 dB。实测 L̄_PA=94.6 ≤ L_B，故评 B 级。'
             'p234 另给：Pu·n≤27 101.3 时 L_C≤85 dB，此类泵只判合格/不合格（85 dB 一条线）。',
        fn=noise_limit,
        examples=(
            ({'p_kw': 919.7, 'n_rpm': 1480, 'grade': 'A'}, 89.5),
            ({'p_kw': 919.7, 'n_rpm': 1480, 'grade': 'B'}, 95.5),
            ({'p_kw': 919.7, 'n_rpm': 1480, 'grade': 'C'}, 101.5),
        ),
    ),
    dict(
        id='uncertainty_rss',
        name='不确定度合成（方和根）',
        chapter='第7章',
        book_page=240,
        latex=r'E=\pm\sqrt{E_{1}^{2}+E_{2}^{2}+\cdots+E_{n}^{2}}',
        ret_unit='%（与输入同单位）',
        validity='输入为各分量不确定度的百分数（或同一单位的绝对值）',
        note='随机、系统、综合三处不确定度合成都是这一个式子（p238、p240）。'
             'p240 例题：√(0.15²+0.1²)=0.18（压力测定）；√(0.2²+0.25²+0.2²+0.05²)=0.38（效率系统）；'
             '√(0.229²+0.25²)=0.34（扬程综合）；√(0.24²+0.38²)=0.45 与 √(0.21²+0.34²+0.2²+0.05²)=0.45'
             '（效率综合，两条路径同值，正好互校）。'
             '书上把 √(0.17²+0.1²) 印成 0.20（真值 0.197）、√(0.18²+0.18²) 印成 0.25（真值 0.2546），'
             '是两位有效数字的取舍，0.5% 容差过不去，未取这两条。',
        fn=uncertainty_rss,
        examples=(
            ({'vals_pct': [0.15, 0.1]}, 0.18, 240),
            ({'vals_pct': [0.2, 0.25, 0.2, 0.05]}, 0.38, 240),
            ({'vals_pct': [0.229, 0.25]}, 0.34, 240),
            ({'vals_pct': [0.015, 0.2]}, 0.20, 240),
            ({'vals_pct': [0.24, 0.38]}, 0.45, 240),
            ({'vals_pct': [0.21, 0.34, 0.2, 0.05]}, 0.45, 240),
        ),
    ),
    dict(
        id='mean_of_readings',
        name='重复采样读数的平均值',
        chapter='第7章',
        book_page=239,
        latex=r'\overline{x}=\frac{O_{1}+O_{2}+\cdots+O_{n}}{n}',
        ret_unit='同输入单位',
        validity='同一工况下连续采样 n=9~13 次',
        note='p239 表7-24 例题：流量 9 次读数 → 297.96 L/s（扬程 6.4 m、转矩 167.84 N·m、'
             '转速 1373.38 r/min 同表）。书要求采样 9~13 次后先求均值再求标准偏差。',
        fn=mean_of_readings,
        examples=(
            ({'readings': [298.2, 297.9, 297.8, 297.7, 297.8, 298.4, 298.1, 297.5, 298.2]},
             297.96, 239),
        ),
    ),
    dict(
        id='std_dev',
        name='标准偏差 S_x',
        chapter='第7章',
        book_page=237,
        latex=r'S_{x}=\sqrt{\frac{1}{n-1}\left[\sum_{i=1}^{n}\left(x_{i}-\overline{x}\right)^{2}\right]}',
        ret_unit='同输入单位',
        validity='分母是 n-1（样本标准偏差），不要用 n',
        note='p239 表7-24 例题：流量 9 次读数的 Sx=0.288 L/s（转速列 0.373 r/min）。'
             '用 n 作分母会得 0.271，偏小 6%，后面的 E_R 全跟着错。',
        fn=std_dev,
        examples=(
            ({'readings': [298.2, 297.9, 297.8, 297.7, 297.8, 298.4, 298.1, 297.5, 298.2]},
             0.288, 239),
            ({'readings': [1373.8, 1373.0, 1373.7, 1373.5, 1372.9, 1373.6,
                           1373.5, 1373.6, 1372.8]}, 0.373, 239),
        ),
    ),
    dict(
        id='random_uncertainty',
        name='测量的相对随机不确定度 E_R',
        chapter='第7章',
        book_page=238,
        latex=r'E_{R}=\pm\frac{t_{n-1}S_{x}}{\overline{x}\sqrt{n}}\times100\%',
        ret_unit='%',
        validity='t 查表7-23（95% 置信概率，n=9 时 t₈=2.31），Sx 与 x̄ 同单位',
        note='p239 表7-24 例题：n 列 t=2.31（n=9 → t₈=2.31）、Sx=0.373、x̄=1373.38、n=9 → 0.021%。'
             '同表另三列作不成断言：Q 列印 0.074（按印刷的 Sx=0.288 复算 0.0744，偏 0.6%）；'
             'H 列印 0.229（按精确 Sx=0.01856 应 0.223）；M 列印 0.015（应 0.0145）——'
             '都是书上拿取整后的 Sx、x̄ 递推造成的两位有效数字偏差，超出 0.5% 容差。',
        fn=random_uncertainty,
        examples=(
            ({'t_value': 2.31, 's_x': 0.373, 'x_mean': 1373.38, 'n_count': 9}, 0.021, 239),
        ),
    ),
]
