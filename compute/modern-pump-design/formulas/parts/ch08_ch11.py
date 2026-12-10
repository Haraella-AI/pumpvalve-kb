# -*- coding: utf-8 -*-
"""
第9~11章 水力设计：可计算几何尺寸 + 经验系数
==============================================
覆盖三块内容：
1. 涡室/导叶喉部（p319、p323）：v₃ = k₃√(2gH)、a₃ = Q/(z v₃ b₃)
2. 恒扬程泵叶轮主要尺寸（p371~374）：D₂、D₃、D_j
3. 四种杂质/无堵塞泵的 K_D2、K_b2 经验式（p391 渣浆 / p401 单流道 /
   p404 双流道 / p410 螺旋离心）

单位约定
--------
本书这几页的设计尺寸都印成 mm（D₂=300、D₃=324~345、D_j=99.9），
故几何量一律 **输入 mm、输出 mm**；只 H 用 m、Q 用 m³/s、n 用 r/min。
与 `inlet_diameter`（D₀ 返回 m）衔接时按 `d0_mm = 1000 * inlet_diameter(...)`。

为什么不重复写 D₂=K∛(Q/n)、b₂=K∛(Q/n)
--------------------------------------
这两式与现有 `inlet_diameter`（D=K∛(Q/n)）是同一个闭式，只是 K 的物理含义不同；
本分片只补第11章真正缺的东西——由 n_s 算 K 的经验式。
"""
import math

from compute.kernel import G  # 书内统一取值 m/s²，只在 kernel 定义一次


# ---------------------------------------------------------------- 第9章 涡室/导叶喉部
def volute_velocity(k3: float, h_m: float) -> float:
    return k3 * math.sqrt(2 * G * h_m)


def throat_height(q_m3s: float, z: int, v3_mps: float, b3_m: float) -> float:
    return q_m3s / (z * v3_mps * b3_m)


# ---------------------------------------------------------------- 第10章 恒扬程泵
def impeller_d2_from_h(k2: float, h_m: float, n_rpm: float) -> float:
    return 1000.0 * k2 * math.sqrt(2 * G * h_m) / n_rpm


def base_circle_d3(d2_mm: float, k_lo: float = 1.08, k_hi: float = 1.15) -> tuple:
    return (k_lo * d2_mm, k_hi * d2_mm)


def impeller_inlet_dj(d0_mm: float, dh_mm: float) -> float:
    return math.sqrt(d0_mm**2 + dh_mm**2)


# ---------------------------------------------------------------- 第11章 经验系数
def kd2_slurry(ns_cn: float) -> tuple:
    r = (ns_cn / 100.0) ** -0.5
    return (9.35 * r, 9.6 * r)


def kb2_slurry(ns_cn: float) -> tuple:
    r = (ns_cn / 100.0) ** (5.0 / 6.0)
    return (1.0 * r, 1.4 * r)


def kd2_single_channel(ns_cn: float) -> float:
    return 11.11 * ns_cn**0.143


def kb2_single_channel(ns_cn: float) -> float:
    return 0.0375 * ns_cn**1.075


def kd2_double_channel(ns_cn: float) -> tuple:
    r = (ns_cn / 100.0) ** -0.5
    return (9.5 * r, 10.0 * r)


def kd2_screw(ns_cn: float) -> tuple:
    r = (ns_cn / 100.0) ** -0.5
    return (10.0 * r, 11.0 * r)


FUNCS = [
    # ------------------------------------------------------------ 第9章
    dict(
        id='volute_velocity',
        name='涡室（导叶）喉部流速 v₃',
        chapter='第9章',
        book_page=323,
        latex=r'v_3=k_3\sqrt{2gH}',
        ret_unit='m/s',
        validity='k₃ 按 n_s 查图9-7；导叶是多流道涡室，查得值应再乘 0.8；H m',
        note=('p323 例：n_s=95.4 查得 k₃=0.38、H=85 → 15.5 m/s。注意 p319 又要求导叶'
              '（多流道涡室）把查图所得 k₃ 再乘 0.8，而 p323 例直接取 0.38 未乘——'
              '两处口径不一致，本例按印刷值 0.38。'),
        fn=volute_velocity,
        examples=((dict(k3=0.38, h_m=85.0), 15.5),),
    ),
    dict(
        id='throat_height',
        name='导叶喉部高度 a₃',
        chapter='第9章',
        book_page=323,
        latex=r'a_3=\frac{Q}{z\,v_3\,b_3}',
        ret_unit='m',
        validity='Q m³/s，v₃ m/s，b₃ m（喉部轴面宽度），z 为导叶叶片数；返回 m',
        note=('p323 例：Q=220 m³/h、z=6、v₃=15.5、b₃=0.024 → 0.0274 m，书取 a₃=24 mm。'
              '同页先写“取导叶叶片数为7枚”，但代入式的是 6：用 7 算得 0.0235，与印刷 0.0274 不符。'),
        fn=throat_height,
        examples=((dict(q_m3s=220 / 3600, z=6, v3_mps=15.5, b3_m=0.024), 0.0274),),
    ),
    # ------------------------------------------------------------ 第10章
    dict(
        id='impeller_d2_from_h',
        name='叶轮出口直径 D₂（由扬程）',
        chapter='第10章',
        book_page=372,
        latex=r'D_2=10^{3}K_2\frac{\sqrt{2gH}}{n}\ (\mathrm{mm})',
        ret_unit='mm',
        validity='K₂ 无因次（恒扬程泵 16.5~17），H m，n r/min；返回 mm',
        note=('p372 例1：K₂=17、H=140、n=2970 → 300 mm；p374 例2：K₂=16.5、H=42、'
              'n=2960 → 160 mm。书 p372 的分母 OCR 成 2.970（应为 2970）。'
              '单流道泵出口宽度同式：b₂=K_b2√(2gH)/n（p401），换 K 即可。'),
        fn=impeller_d2_from_h,
        examples=(
            (dict(k2=17.0, h_m=140.0, n_rpm=2970), 300.0),
            (dict(k2=16.5, h_m=42.0, n_rpm=2960), 160.0, 374),
        ),
    ),
    dict(
        id='base_circle_d3',
        name='压水室基圆直径 D₃ 区间',
        chapter='第10章',
        book_page=372,
        latex=r'D_3=(1.08\sim1.15)D_2',
        ret_unit='mm',
        validity='d2_mm 输入；返回 (下限, 上限) mm；渣浆泵取 1.1~1.15（p392），传 k_lo/k_hi',
        note=('p372：D₃=(1.08~1.15)×300=324~345 mm，但紧接着“D₃ 取 300 mm”落在区间外'
              '（疑为 330 之误），自相矛盾；p374：172.8~184、取 180，一致。'),
        fn=base_circle_d3,
        examples=(
            (dict(d2_mm=300.0), (324.0, 345.0)),
            (dict(d2_mm=160.0), (172.8, 184.0), 374),
        ),
    ),
    dict(
        id='impeller_inlet_dj',
        name='叶轮进口直径 D_j',
        chapter='第10章',
        book_page=373,
        latex=r'D_j=\sqrt{D_0^2+d_h^2}',
        ret_unit='mm',
        validity='D₀、d_h 均 mm；返回 mm。D₀ 用现有 inlet_diameter（其返回 m，先 ×1000）',
        note=('p373：√(86.5²+50²)=99.9、取 100（向上取整）；p374：√(69.1²+45²)=82.5、取 80'
              '（向下取整）——两例圆整方向相反，取整以书为准，函数只给计算值。'),
        fn=impeller_inlet_dj,
        examples=(
            (dict(d0_mm=86.5, dh_mm=50.0), 99.9),
            (dict(d0_mm=69.1, dh_mm=45.0), 82.5, 374),
        ),
    ),
    # ------------------------------------------------------------ 第11章
    dict(
        id='kd2_slurry',
        name='渣浆泵 K_D2 经验系数',
        chapter='第11章',
        book_page=391,
        latex=r'K_{D2}=(9.35\sim9.6)\left(\frac{n_s}{100}\right)^{-0.5}',
        ret_unit='—',
        validity='n_s 中国定义；返回 (下限, 上限)，供 D₂=K_D2·∛(Q/n)（m³/s、r/min → m）',
        note=('p391 渣浆泵。n_s=100 时即括号内 9.35~9.6（印刷值）；n_s=60 一例为格式回归。'
              'p392 表11-3 的 K_D2 列（0.64~1.81）与此式差一个量级：按表内 D₂、Q、n '
              '反算得 9.6~15.0，与该列对不上，故该列定义不明，不据此校验。'),
        fn=kd2_slurry,
        examples=(
            (dict(ns_cn=100.0), (9.35, 9.6)),
            (dict(ns_cn=60.0), (12.07, 12.39), 'derived'),
        ),
    ),
    dict(
        id='kb2_slurry',
        name='渣浆泵 K_b2 经验系数',
        chapter='第11章',
        book_page=391,
        latex=r'K_{b2}=(1.0\sim1.4)\left(\frac{n_s}{100}\right)^{5/6}',
        ret_unit='—',
        validity='n_s 中国定义；返回 (下限, 上限)，供 b₂=K_b2·∛(Q/n)',
        note=('p391。n_s=100 时即 1.0~1.4（印刷值）。b₂=K_b2∛(Q/n) 与 inlet_diameter 同式，'
              '未另设函数（换 K 即可）。'),
        fn=kb2_slurry,
        examples=(
            (dict(ns_cn=100.0), (1.0, 1.4)),
            (dict(ns_cn=60.0), (0.6533, 0.9146), 'derived'),
        ),
    ),
    dict(
        id='kd2_single_channel',
        name='单流道泵 K_D2 经验系数',
        chapter='第11章',
        book_page=401,
        latex=r'K_{D2}=11.11\,n_s^{0.143}',
        ret_unit='—',
        validity='n_s 按印刷式直接代入（不除 100）；配 D₂=K_D2·√(2gH)/n',
        note=('p401 单流道泵，基式是 √(2gH)/n，不是 p391 的 ∛(Q/n)，勿串。'
              '本页无算例，断言为格式回归（锁指数）。同页另有备选式 D₂=K_DC∛(Q/n)，'
              'K_DC=(9.8~10.3)(n_s/100)^-0.5，未单列函数。'),
        fn=kd2_single_channel,
        examples=(
            (dict(ns_cn=100.0), 21.464, 'derived'),
            (dict(ns_cn=150.0), 22.745, 'derived'),
        ),
    ),
    dict(
        id='kb2_single_channel',
        name='单流道泵 K_b2 经验系数',
        chapter='第11章',
        book_page=401,
        latex=r'K_{b2}=0.0375\,n_s^{1.075}',
        ret_unit='—',
        validity='n_s 按印刷式直接代入（不除 100）；配 b₂=K_b2·√(2gH)/n',
        note=('p401。若误按 (n_s/100)^{1.075}，n_s=150 时 K 只有 0.026，b₂ 小两个量级——'
              '说明印刷式的 n_s 是直接代入的。本页无算例，断言为格式回归。'),
        fn=kb2_single_channel,
        examples=(
            (dict(ns_cn=100.0), 5.297, 'derived'),
            (dict(ns_cn=150.0), 8.191, 'derived'),
        ),
    ),
    dict(
        id='kd2_double_channel',
        name='双流道泵 K_D2 经验系数',
        chapter='第11章',
        book_page=404,
        latex=r'K_{D2}=(9.5\sim10)\left(\frac{n_s}{100}\right)^{-0.5}',
        ret_unit='—',
        validity='n_s 中国定义；返回 (下限, 上限)，供 D₂=K_D2·∛(Q/n)',
        note=('p404 双流道泵。n_s=100 时即 9.5~10（印刷值）。本书出口宽度取 b₂=(0.65~0.75)D_j，'
              '无双流道 K_b2 式，不要套 p391 的渣浆泵系数。'),
        fn=kd2_double_channel,
        examples=(
            (dict(ns_cn=100.0), (9.5, 10.0)),
            (dict(ns_cn=150.0), (7.757, 8.165), 'derived'),
        ),
    ),
    dict(
        id='kd2_screw',
        name='螺旋离心泵 K_D2 经验系数',
        chapter='第11章',
        book_page=410,
        latex=r'K_{D2}=(10\sim11)\left(\frac{n_s}{100}\right)^{-0.5}',
        ret_unit='—',
        validity='n_s 中国定义；返回 (下限, 上限)，供 D₂=K_D2·∛(Q/n)',
        note=('p410（11.11.3 节；p409 只有轮毂锥角 θ=30°~70°，无 K 式）。'
              'n_s=100 时即 10~11（印刷值）。出口宽度取 b₂≈0.3D_j。'),
        fn=kd2_screw,
        examples=(
            (dict(ns_cn=100.0), (10.0, 11.0)),
            (dict(ns_cn=150.0), (8.165, 8.981), 'derived'),
        ),
    ),
]
