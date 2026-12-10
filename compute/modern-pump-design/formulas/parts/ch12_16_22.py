# -*- coding: utf-8 -*-
"""
分片：第12章（射流泵）、第13章（旋涡泵）、第15/16章（斜流/轴流泵）、第22章（轴封）

只导出 `FUNCS`（dict 列表），由本书引擎装配时装载（见 compute/<slug>/__init__.py）。
每个函数的 examples 都取自书上原算例的印刷结果；印刷值无法复现的，
按规范改用 "derived"（自洽用例）并在 note 里写明原因，绝不伪造印刷值。

本文件涉及的几处书印错 / OCR 错，均已在 note 里注明，摘要：
- p693 例② 载荷系数分母印成 "77.9 − 67.9²"（漏了 77.9 的平方）；
- p693 例③ 比压一行印成 "p = p_t(K−λ) = 245 + (0.8−0.7)×68.6 = 0.252"：
  漏了 p_t 与后项的 "+"，0.245 印成 245，p_j 用 68.6（kPa）而其余量用 MPa；
- p692 例① pv 印成 0.48×9.6=4.68，实为 4.61（书算错，故不作断言）；
- p692/p693 例② 末尾重复一行 "P_j = p_t + 0.2p_2 = 0.980 + 0.2×2.45 = 1.47"（应为 p_1）；
- p432 小标题 "②流量比 R_H 的说明" 应为 R_Q（正文式子是 R_Q 的推导）。
"""
import math

from compute.kernel import G  # 书内统一取值 m/s²，只在 kernel 定义一次


# ============================================================ 第12章 射流泵
def jet_npsh(h_atm_m: float, h_suction_m: float, h_vap_m: float) -> float:
    """射流泵装置汽蚀余量 NPSH = p_a/(ρg) − h_g − p_v/(ρg)。"""
    return h_atm_m - h_suction_m - h_vap_m


def jet_head_ratio(h1_m: float, h2_m: float, hs_m: float) -> float:
    """射流泵扬程比 R_H = (H1 − Hs)/(H2 − Hs)（斯捷潘诺夫体系之外的一套）。"""
    return (h1_m - hs_m) / (h2_m - hs_m)


def jet_area_ratio(r_eta: float, r_h: float) -> float:
    """射流泵流量比 R_Q = R_η·√R_H − 1（由动量方程导出）。"""
    return r_eta * math.sqrt(r_h) - 1.0


def jet_working_flow(q_s_m3h: float, r_q: float) -> float:
    """射流泵工作流量 Q1 = Q_s / R_Q。"""
    return q_s_m3h / r_q


def jet_stepanov_head_ratio(h1_m: float, h2_m: float, hs_m: float) -> float:
    """斯捷潘诺夫书中的扬程比 N = (H2 − Hs)/(H1 − H2)。"""
    return (h2_m - hs_m) / (h1_m - h2_m)


def jet_pump_efficiency(m_flow_ratio: float, n_head_ratio: float) -> float:
    """射流泵效率 η_p = M·N（流量比 × 扬程比）。"""
    return m_flow_ratio * n_head_ratio


# ============================================================ 第13章 旋涡泵
def vortex_impeller_diameter(n_rpm: float, h_m: float, psi: float) -> float:
    """旋涡泵叶轮（流道断面重心）直径 D = 84.6/n·√(H/ψ)。"""
    return 84.6 / n_rpm * math.sqrt(h_m / psi)


# ============================================================ 第15/16章 轴流泵
def axial_impeller_diameter(q_m3s: float, K: float) -> float:
    """轴流泵叶轮直径 D = 10.5·√(Q/K)，K 为 nD 值（350~415）。"""
    return 10.5 * math.sqrt(q_m3s / K)


def axial_blade_thickness(d_m: float, h_m: float):
    """轮毂处翼型最大厚度 δ_max = (0.012~0.015)·D·√H，返回 (下限, 上限)。"""
    base = d_m * math.sqrt(h_m)
    return (0.012 * base, 0.015 * base)


def axial_hydraulic_efficiency(d_mm: float) -> float:
    """轴流泵水力效率 η_h = 1 − 0.42/(lg D − 0.172)²，D 用 mm。"""
    return 1.0 - 0.42 / (math.log10(d_mm) - 0.172) ** 2


def axial_flow_velocity(q_m3s: float, d_m: float, d_hub_m: float, eta_v: float) -> float:
    """轴流泵叶轮轴向速度 v_m1' = 4Q/[π(D² − d_h²)·η_v]。"""
    return 4.0 * q_m3s / (math.pi * (d_m**2 - d_hub_m**2) * eta_v)


def axial_pitch(d_mm: float, z: int | None = None, ns_cn: float | None = None) -> float:
    """轴流泵叶片节距 t = πD/z，D 用 mm。z 不给时按 n_s 查表16-3。"""
    if z is None:
        if ns_cn is None:
            raise ValueError('z 与 ns_cn 至少给一个：z 直接给叶片数，ns_cn 则由表16-3 查 z')
        from compute.kernel import lookup   # 出处由 kernel.tables.tracing 记录
        z = lookup('t16_3_z_ns', ns_cn)['value']
        if not isinstance(z, int):
            z = int(z)
    return math.pi * d_mm / z


def axial_inlet_angle(v_m1_mps: float, u_mps: float) -> float:
    """轴流泵进口液流角 β1 = arctan(v_m1/u)，返回度。"""
    return math.degrees(math.atan(v_m1_mps / u_mps))


def axial_camber_radius(l_mm: float, beta1_deg: float, beta2_deg: float) -> float:
    """叶型圆弧半径 R = l/[2·sin((β2 − β1)/2)]。"""
    return l_mm / (2.0 * math.sin(math.radians((beta2_deg - beta1_deg) / 2.0)))


def axial_vu2(h_m: float, u_mps: float, eta_h: float) -> float:
    """叶片出口圆周分速 v_u2' = gH/(u·η_h)。"""
    return G * h_m / (u_mps * eta_h)


# ============================================================ 第22章 轴封
def seal_chamber_pressure(p1_mpa: float, p2_mpa: float) -> float:
    """机械密封密封腔压力 p_j = p1 + 0.2·p2（有平衡孔）。"""
    return p1_mpa + 0.2 * p2_mpa


def seal_load_factor(d2_mm: float, d_mm: float, d1_mm: float) -> float:
    """机械密封载荷系数 K = (d2² − d²)/(d2² − d1²)。"""
    return (d2_mm**2 - d_mm**2) / (d2_mm**2 - d1_mm**2)


def seal_balance_factor(K: float) -> float:
    """机械密封平衡系数 β = 1 − K。"""
    return 1.0 - K


def seal_face_pressure(p_t_mpa: float, K: float, lam: float, p_j_mpa: float) -> float:
    """机械密封端面比压 p = p_t + (K − λ)·p_j。"""
    return p_t_mpa + (K - lam) * p_j_mpa


def seal_face_velocity(n_rpm: float, d1_mm: float, d2_mm: float) -> float:
    """密封端面平均线速度 v = πn(d1 + d2)/2/60。"""
    return math.pi * n_rpm * (d1_mm + d2_mm) / 2.0 / 1000.0 / 60.0


def seal_pv(p_mpa: float, v_mps: float) -> float:
    """密封端面 pv 值 pv = p·v。"""
    return p_mpa * v_mps


FUNCS = [

    # ------------------------------------------------------------ 第12章 射流泵
    dict(
        id='jet_npsh',
        name='射流泵装置汽蚀余量',
        chapter='第12章',
        book_page=432,
        latex=r'\mathrm{NPSH}=\frac{p_a}{\rho g}-h_g-\frac{p_v}{\rho g}',
        ret_unit='m',
        validity='h_atm 大气压头（10.33 m）；h_suction 泵（喷嘴）高出吸入液面的高度（题中坑深 6.1 m）；h_vap 汽化压头（0.33 m）',
        note=('p432 例题：10.33 − 6.1 − 0.33 = 3.9 m；再由 NPSH 查图12-12 得效率系数 R_η=0.77。'
              '本式为射流泵选型链的第一环，与离心泵的 NPSHa 同形，但 h_g 是坑深（射流泵放在坑上）。'),
        fn=jet_npsh,
        examples=(
            (dict(h_atm_m=10.33, h_suction_m=6.1, h_vap_m=0.33), 3.9),
        ),
    ),

    dict(
        id='jet_head_ratio',
        name='射流泵扬程比 R_H',
        chapter='第12章',
        book_page=432,
        latex=r'R_H=\frac{H_1-H_s}{H_2-H_s}',
        ret_unit='—',
        validity='H1 工作扬程，H2 排出扬程，Hs 吸入液面位置水头（坑内取负值）',
        note=('p432 例题：(42+6.1)/(7+6.1) = 3.67。注意 Hs 取负值（坑内液面在泵下方 6.1 m）。'
              'p431 定义写作"吸入扬程/排出扬程"，实为两水头差之比，R_H>1 表示工作扬程高于排出扬程。'),
        fn=jet_head_ratio,
        examples=(
            (dict(h1_m=42.0, h2_m=7.0, hs_m=-6.1), 3.67),
        ),
    ),

    dict(
        id='jet_area_ratio',
        name='射流泵流量比 R_Q',
        chapter='第12章',
        book_page=432,
        latex=r'R_Q=R_\eta\sqrt{R_H}-1',
        ret_unit='—',
        validity='R_η 由 NPSH 查图12-12（0.7~0.9）；理想流体时 R_η=1，退化为 √R_H−1',
        note=('p432 例题：0.77×√3.67 − 1 = 0.4751，书上按两位小数印作 0.48（0.4751 取两位即 0.48）；'
              '断言取未圆整的 0.4751，若取 0.48 会因书把 0.475 圆整到 0.48 而超出自检容差。'
              '同一页 OCR 把小标题"流量比 R_Q 的说明"误成 R_H——正文推导的确实是 R_Q。'),
        fn=jet_area_ratio,
        examples=(
            (dict(r_eta=0.77, r_h=3.67), 0.4751),
        ),
    ),

    dict(
        id='jet_working_flow',
        name='射流泵工作流量 Q1',
        chapter='第12章',
        book_page=433,
        latex=r'Q_1=\frac{Q_s}{R_Q}',
        ret_unit='m³/h',
        validity='Q_s 被吸流量（与 Q1 同单位）；比值可用 R_Q（p432 体系）或 M（斯捷潘诺夫体系）',
        note=('p433 例题：22.7/0.48 = 47.3 m³/h。p435 表12-2 用斯捷潘诺夫体系：22.7/0.78 = 29.1 m³/h。'
              '同一题两套参数得两个工作流量，选型时按斯捷潘诺夫体系（表12-2）取 30 m³/h。'),
        fn=jet_working_flow,
        examples=(
            (dict(q_s_m3h=22.7, r_q=0.48), 47.3),
            (dict(q_s_m3h=22.7, r_q=0.78), 29.1, 435),
        ),
    ),

    dict(
        id='jet_stepanov_head_ratio',
        name='射流泵扬程比 N（斯捷潘诺夫）',
        chapter='第12章',
        book_page=435,
        latex=r'N=\frac{H_2-H_s}{H_1-H_2}',
        ret_unit='—',
        validity='与 p432 的 R_H 不是同一个量，不可混用',
        note=('p435 表12-2：(7+6.1)/(42−7) = 0.374。书中特别提示"扬程比表示的含义不一样"：'
              'R_H 是工作/排出两水头之比，N 是排出水头与工作-排出水头差之比，数值差 10 倍。'),
        fn=jet_stepanov_head_ratio,
        examples=(
            (dict(h1_m=42.0, h2_m=7.0, hs_m=-6.1), 0.374),
        ),
    ),

    dict(
        id='jet_pump_efficiency',
        name='射流泵效率 η_p',
        chapter='第12章',
        book_page=435,
        latex=r'\eta_p=\frac{Q_s(H_2-H_s)}{Q_1(H_1-H_2)}=MN',
        ret_unit='—',
        validity='M 流量比、N 扬程比均取斯捷潘诺夫体系',
        note=('p435 表12-2：0.78×0.374 = 0.292，说明栏注"近似等于30%"——图12-14 正是按 η=30% 绘制的，'
              '效率不等于 30% 时须按 M′=M√(0.3/η)、N′=N√(0.3/η) 换算后再查图。'),
        fn=jet_pump_efficiency,
        examples=(
            (dict(m_flow_ratio=0.78, n_head_ratio=0.374), 0.292),
        ),
    ),

    # ------------------------------------------------------------ 第13章 旋涡泵
    dict(
        id='vortex_impeller_diameter',
        name='旋涡泵叶轮直径 D',
        chapter='第13章',
        book_page=447,
        latex=r'D=\frac{84.6}{n}\sqrt{\frac{H}{\psi}}',
        ret_unit='m',
        validity='n r/min，H m（单级扬程），ψ 由图13-12 按流道断面形状查（梯形 4.85、半圆 4.5、闭式 3.8）',
        note=('常数 84.6 = 60√(2g)/π（g=9.81），即由 ψ=2gH/u₂² 反解 D。'
              'p454 例题3：n=2900、H=28、ψ=3.8 → 0.07919 m，书印 0.079 m（唯一严格复现的一例）。'
              '另两例书印值与 84.6 反算有偏差，故不作断言：p452 例1 印 0.125 m（84.6 得 0.1257、84.0 得 0.1248）；'
              'p452 例2 印 0.0945 m（84.6 得 0.0953、84.0 得 0.0946）——两例都更接近 84.0，疑书中的结果按 84 算的。'),
        fn=vortex_impeller_diameter,
        examples=(
            (dict(n_rpm=2900, h_m=28.0, psi=3.8), 0.079, 454),
        ),
    ),

    # ------------------------------------------------------------ 第16章 轴流泵
    dict(
        id='axial_impeller_diameter',
        name='轴流泵叶轮直径 D',
        chapter='第16章',
        book_page=499,
        latex=r'D=10.5\sqrt{\frac{Q}{K}}\tag{16-11}',
        ret_unit='m',
        validity='Q m³/s，K=nD 值（书推荐 350~415，m/min 量纲）；D 算出后再选电机转速复核',
        note=('书未给算例，唯一"印刷值"线索是表16-5（p516）的给定参数 Q=350 L/s、n=1450、D=300 mm。'
              '按 K=nD=1450×0.3=435 代回得 0.2978 m，与 300 mm 差 0.7%——K=435 已略超书推荐的 350~415，'
              '说明书中该表值与式(16-11)只是近似一致，故本例标 derived。'
              '若按 K=415 取，D=0.3049 m。'),
        fn=axial_impeller_diameter,
        examples=(
            (dict(q_m3s=0.35, K=435), 0.2978, 'derived'),
        ),
    ),

    dict(
        id='axial_blade_thickness',
        name='轴流泵叶片最大厚度 δ_max',
        chapter='第16章',
        book_page=502,
        latex=r'\delta_{max}=(0.012\sim0.015)D\sqrt{H}',
        ret_unit='m',
        validity='D m，H m；系数 0.012~0.015 取下限偏薄（轮缘）、上限偏厚（轮毂）；返回 (下限, 上限)',
        note=('书未给算例。取表16-5 的模型（D=300 mm、H=11.5 m）得 12.2~15.3 mm，'
              '与 p502 同页"叶轮直径300mm，叶片外缘厚度取6mm，轮毂厚度取14mm"的 14 mm 相符，'
              '故用例标 derived（14 mm 是选取值，不是本式算出的单值）。'
              '轮缘相对厚度 δ/l=2%~5%、轮毂 δ/l=10%~15%，由本式定绝对厚度、由 l 定相对厚度。'),
        fn=axial_blade_thickness,
        examples=(
            (dict(d_m=0.3, h_m=11.5), [0.01221, 0.01526], 'derived'),
        ),
    ),

    dict(
        id='axial_hydraulic_efficiency',
        name='轴流泵水力效率 η_h',
        chapter='第16章',
        book_page=509,
        latex=r'\eta_h=1-\frac{0.42}{(\lg D-0.172)^2}\tag{16-18}',
        ret_unit='—',
        validity='D 为叶轮外径，单位 mm（书上明确写 mm，用 m 会算出 0.13 的荒谬值）',
        note=('轴流泵专用，与离心泵的 hydraulic_efficiency（1+0.0835·lg∛(Q/n)）不是一个式子，不可互换。'
              '书未给算例：D=300 mm → 0.9210（derived）。'
              '同节另给经验式 η_h=√η−(0.02~0.03)，表16-5 的水力效率行用的是后者（0.90~0.86）。'),
        fn=axial_hydraulic_efficiency,
        examples=(
            (dict(d_mm=300.0), 0.92096, 'derived'),
        ),
    ),

    dict(
        id='axial_flow_velocity',
        name='轴流泵叶轮轴向速度 v_m1′',
        chapter='第16章',
        book_page=516,
        latex=r"v_{m1}'=\frac{4Q}{\pi(D^2-d_h^2)\eta_v}",
        ret_unit='m/s',
        validity='Q m³/s，D、d_h 为叶轮外径与轮毂直径（m），η_v 容积效率（0.98）',
        note=('p516 表16-5 比转速500算例：Q=0.35、D=0.3、d_h=0.17、η_v=0.98 → 7.44 m/s（对五个截面取同一值）。'
              '下一行 v_m1 = v_m1′/ψ 才得各截面的实际轴面速度（ψ 由 δ_max 估算，表中 0.87~0.95）。'),
        fn=axial_flow_velocity,
        examples=(
            (dict(q_m3s=0.35, d_m=0.3, d_hub_m=0.17, eta_v=0.98), 7.44),
        ),
    ),

    dict(
        id='axial_pitch',
        name='轴流泵叶片节距 t',
        chapter='第16章',
        book_page=516,
        latex=r't=\frac{\pi D}{z}',
        ret_unit='mm',
        validity='D 截面直径 mm；z 叶片数，或给 ns_cn 由表16-3 自动查',
        note=('p516 表16-5：D=170 mm、z=5 → 106.81 mm。z 不给时按 本书的 tables.json 的 t16_3_z_ns 由 n_s 查'
              '（n_s=500→5、600→5、700→4、850→4、1000→3、1250→3、1500→3）。'
              '弦长 l 由 l/t（1.40→1.00 沿径向递减）乘 t 得到。'),
        fn=axial_pitch,
        examples=(
            (dict(d_mm=170.0, z=5), 106.81),
            (dict(d_mm=170.0, ns_cn=500), 106.81),          # 表16-3: n_s=500 → z=5，与上一例同值
            (dict(d_mm=340.0, ns_cn=1000), 356.05, 'derived'),  # z=3 → π×340/3
        ),
    ),

    dict(
        id='axial_inlet_angle',
        name='轴流泵进口液流角 β1',
        chapter='第16章',
        book_page=516,
        latex=r'\beta_1=\arctan\frac{v_{m1}}{u}',
        ret_unit='°',
        validity='v_m1 为该截面实际轴面速度（v_m1′/ψ），u=πDn/60',
        note=('p516 表16-5 截面Ⅰ：v_m1=8.55、u=12.91 → 33.53°。各截面 β1 由 33.53° 递减到 18.98°（轮缘），'
              '再加进口冲角 Δβ1（0~3°，沿径向线性增加）得叶片安放角。'),
        fn=axial_inlet_angle,
        examples=(
            (dict(v_m1_mps=8.55, u_mps=12.91), 33.53),
        ),
    ),

    dict(
        id='axial_camber_radius',
        name='叶型圆弧半径 R',
        chapter='第16章',
        book_page=516,
        latex=r'R=\frac{l}{2\sin\left(\frac{\beta_2-\beta_1}{2}\right)}',
        ret_unit='mm',
        validity='l 弦长 mm，β1/β2 为进出口安放角（含冲角），度',
        note=('p516 表16-5：l=149.54、β1=33.53°、β2=65.03° → 275 mm。'
              '这是单圆弧叶型的作图半径，轮毂截面弯曲最剧（R 最小），轮缘接近平板（R=2403 mm）。'),
        fn=axial_camber_radius,
        examples=(
            (dict(l_mm=149.54, beta1_deg=33.53, beta2_deg=65.03), 275.0),
        ),
    ),

    dict(
        id='axial_vu2',
        name='轴流泵出口圆周分速 v_u2′',
        chapter='第16章',
        book_page=516,
        latex=r"v_{u2}'=\frac{gH_t}{u}=\frac{gH}{u\,\eta_h}",
        ret_unit='m/s',
        validity='H 为单级扬程 m，u 为该截面圆周速度 m/s，η_h 水力效率',
        note=('p516 表16-5：截面Ⅰ g×11.5/(12.91×0.90)=9.71；截面Ⅴ g×11.5/(22.78×0.86)=5.76。'
              '再乘修正系数 ξ（0.90→1.10，线性修正环量）得 v_u2，用于出口速度三角形。'),
        fn=axial_vu2,
        examples=(
            (dict(h_m=11.5, u_mps=12.91, eta_h=0.90), 9.71),
            (dict(h_m=11.5, u_mps=22.78, eta_h=0.86), 5.76),
        ),
    ),

    # ------------------------------------------------------------ 第22章 轴封
    dict(
        id='seal_chamber_pressure',
        name='机械密封密封腔压力 p_j',
        chapter='第22章',
        book_page=692,
        latex=r'p_j=p_1+0.2\,p_2',
        ret_unit='MPa',
        validity='有平衡孔时取此式；p1 泵入口压力表值，p2 出口压力表值（MPa，表压）',
        note=('p692 例①：0.098+0.2×1.96=0.49 MPa；p693 例②：0.98+0.2×2.45=1.47 MPa。'
              'p693 例② 末尾又重复印了一行 "P_j=p_t+0.2p_2=0.980+0.2×2.45=1.47"，首项应为 p_1（印刷重复且有误）。'),
        fn=seal_chamber_pressure,
        examples=(
            (dict(p1_mpa=0.098, p2_mpa=1.96), 0.49),
            (dict(p1_mpa=0.98, p2_mpa=2.45), 1.47, 693),
        ),
    ),

    dict(
        id='seal_load_factor',
        name='机械密封载荷系数 K',
        chapter='第22章',
        book_page=692,
        latex=r'K=\frac{d_2^2-d^2}{d_2^2-d_1^2}',
        ret_unit='—',
        validity='d2 密封端面外径、d1 内径、d 轴（或轴套）径，同为 mm；内装式 K>1 为非平衡型',
        note=('p692 例①：(67²−55²)/(67²−57²)=1.18（非平衡型，K>1）；'
              'p693 例②：(77.9²−70²)/(77.9²−67.9²)=0.80（平衡型）。'
              '书 p693 分母印成 "77.9 − 67.9²"，漏了 77.9 的平方；按 77.9²−67.9²=1458 才得 0.80。'),
        fn=seal_load_factor,
        examples=(
            (dict(d2_mm=67.0, d_mm=55.0, d1_mm=57.0), 1.18),
            (dict(d2_mm=77.9, d_mm=70.0, d1_mm=67.9), 0.8, 693),
        ),
    ),

    dict(
        id='seal_balance_factor',
        name='机械密封平衡系数 β',
        chapter='第22章',
        book_page=693,
        latex=r'\beta=1-K',
        ret_unit='—',
        validity='β 为卸载面积占比，0 表示非平衡型；常用 0.2~0.3',
        note=('p693 例②：β=1−0.8=0.2。例③ 反向使用：先定 β=20% → K=0.8，再由 K 反解轴径 d=60 mm。'
              '注意 K 与 β 是同一件事的两种说法，别与 p692 的载荷系数定义混成两个独立参数。'),
        fn=seal_balance_factor,
        examples=(
            (dict(K=0.8), 0.2),
        ),
    ),

    dict(
        id='seal_face_pressure',
        name='机械密封端面比压 p',
        chapter='第22章',
        book_page=692,
        latex=r'p=p_t+(K-\lambda)p_j',
        ret_unit='MPa',
        validity='p_t 弹簧比压（0.1~0.25 MPa），λ 反压系数（0.5~0.7），p_j 密封腔压力 MPa',
        note=('三例：①0.147+(1.18−0.5)×0.49=0.48；②0.147+(0.8−0.5)×1.47=0.59；'
              '③0.245+(0.8−0.7)×0.069=0.252。'
              '例③ 书上印成 "p=p_t(K−λ)=245+(0.8−0.7)×68.6=0.252"：漏了 p_t 后的 "+"，0.245 印成 245，'
              '且 p_j 用 68.6（kPa，即 0.069 MPa）而其余量用 MPa——单位混用，结果 0.252 本身是对的。'),
        fn=seal_face_pressure,
        examples=(
            (dict(p_t_mpa=0.147, K=1.18, lam=0.5, p_j_mpa=0.49), 0.48),
            (dict(p_t_mpa=0.147, K=0.8, lam=0.5, p_j_mpa=1.47), 0.59, 693),
            (dict(p_t_mpa=0.245, K=0.8, lam=0.7, p_j_mpa=0.069), 0.252, 693),
        ),
    ),

    dict(
        id='seal_face_velocity',
        name='密封端面平均线速度 v',
        chapter='第22章',
        book_page=692,
        latex=r'v=\frac{\pi n(d_1+d_2)/2}{60\times10^{3}}',
        ret_unit='m/s',
        validity='n r/min，d1、d2 为端面内/外径 mm；返回平均直径处速度',
        note=('p692 例①：π×2960×0.062/60 = 9.61，书印 9.6；p693 例②：π×2960×0.0729/60 = 11.30，书印 11.3；'
              'p693 例③：π×2960×0.0576/60 = 8.93，书印 8.94。'),
        fn=seal_face_velocity,
        examples=(
            (dict(n_rpm=2960, d1_mm=57.0, d2_mm=67.0), 9.6),
            (dict(n_rpm=2960, d1_mm=67.9, d2_mm=77.9), 11.3, 693),
            (dict(n_rpm=2960, d1_mm=53.6, d2_mm=61.6), 8.94, 693),
        ),
    ),

    dict(
        id='seal_pv',
        name='密封端面 pv 值',
        chapter='第22章',
        book_page=692,
        latex=r'pv=p\cdot v',
        ret_unit='MPa·m/s',
        validity='p 端面比压 MPa，v 端面平均线速度 m/s；许用值查表22-3',
        note=('p693 例②：0.588×11.3=6.64；例③：0.252×8.94=2.25。'
              'p692 例① 书印 "0.48×9.6=4.68"，实为 4.61（书算错），故该例不作断言。'
              '算出的 pv 与表22-3 许用 [pv] 比较：SiC—石墨 18、SiC—SiC 14.5、WC—WC 4.4、WC—青铜 2（MPa·m/s）。'),
        fn=seal_pv,
        examples=(
            (dict(p_mpa=0.588, v_mps=11.3), 6.64, 693),
            (dict(p_mpa=0.252, v_mps=8.94), 2.25, 693),
        ),
    ),
]
