# -*- coding: utf-8 -*-
"""
第5章（汽蚀补充）、第19章（轴向力）、第21章（轴强度）的可计算公式
================================================================

只导出 ``FUNCS``（dict 列表），由本书引擎装配时装载（见 ``compute/<slug>/__init__.py``）；
本文件不 import formulas.py，避免循环导入。

断言规则（docs/data/formulas.md）
--------------------------------
``examples`` 每个用例的第二个元素必须是**书上印出来的数字**；
印刷值不在公式页时，第三个元素写印刷值所在页号。
本分片全部用例都有印刷答案，**没有 derived 用例**。

几条与书页有关的判断
--------------------
* p573~574 是"平衡孔平衡程度"的完整算例（Q=200 m³/h、H=40 m、n=2900），
  中间量 H_t=45.98、ζ_m=3.5、F_m=8.8e-5、F_B=3.02e-4、u_B=12.15、H_p=34.74
  以及结果 q=1.01e-3、A=2896.8、A_1=3254.5、T=13.7 都逐个做成了函数。
* 式(19-8)印成 ∛ 且分母写成 ζ_m²/F_m²，但同页算例用 √ 和 ζ_m/F_m²，
  代入印刷数只能复现 1.01×10⁻³；本实现按算例（物理上也正确）取 √、ζ_m/F_m²。
* 轴功率→扭矩常数：p249/p250 印 9550，p624 印 9552。已有 ``torque`` 用 9552（p624），
  本分片另立 ``shaft_torque_9550`` 与 p249 例题对齐，不统一、不互相覆盖。
* [τ] 只在表8-11（p249）给出（35 钢 34.3~44.1 MPa … 35CrMo 68.7~78.5 MPa），
  该表不在 本书的 tables.json 中，故 [τ] 一律作显式参数传入。
  本书的 tables.json 的 ``t21_3_allow_safety`` 是**许用安全系数 [n]**（5~28），
  不是 [τ]，量纲不同，不能拿来当 [τ] 用。

未收录的候选公式及原因
----------------------
* p85 托马 σ=1.3346×10⁻⁴n_s^(4/3)/η₀、普夫莱德尔 σ=1.5659×10⁻⁴n_s^(4/3)/η₀：
  该页只印公式和系数，全书没有这两式的算例（p84/p85 均无 σ 数值结果），
  按"拿不到印刷值就不做"的规矩不收录。
* p97 n=C·NPSH_f^(3/4)/(5.62√Q)→1337 r/min：与已有 ``max_speed_by_npsh`` 同式
  （那条印在 p247，算例 3688），不另立 id，建议给已有函数补 p97 这条断言。
* p573 u₂=πnD₂/60=30.37、u_B=πnD_B/60=12.15：与已有 ``tip_speed`` 同式，
  不重复；这两个数已由 potential_head / balance_leak_flow 的算例间接钉住。
"""
import math

# 物理常数只在 compute.kernel 定义一次：这里再写一份，等于把「书内统一取值」
# 拆成五个互不相关的事实，改一处漏四处。
from compute.kernel import G, RHO_W


# ---------------------------------------------------------------- 第5章 汽蚀补充
def npsh_available(h_surface_m: float, vs_mps: float, h_vap_m: float, h_vac_m: float) -> float:
    return h_surface_m + vs_mps**2 / (2 * G) - h_vap_m - h_vac_m


def min_submergence(npsh_m: float, h_atm_m: float, h_vap_m: float,
                    h_loss_m: float = 0.0) -> float:
    return npsh_m - h_atm_m + h_loss_m + h_vap_m


# ---------------------------------------------------------------- 第19章 轴向力
def theoretical_head(h_m: float, eta_h: float) -> float:
    return h_m / eta_h


def seal_gap_loss_coef(lam: float, l_m: float, b_m: float) -> float:
    return 1.5 + lam * l_m / (2 * b_m)


def seal_gap_area(d_m_m: float, b_m: float) -> float:
    return d_m_m * math.pi * b_m


def balance_hole_area(d_m: float, z: int) -> float:
    return d_m**2 / 4 * math.pi * z


def potential_head(h_t_m: float, u2_mps: float) -> float:
    return h_t_m * (1 - G * h_t_m / (2 * u2_mps**2))


def balance_leak_flow(hp_m: float, u2_mps: float, ub_mps: float, zeta_m: float,
                      fm_m2: float, zeta_b: float, fb_m2: float) -> float:
    dv_head = (u2_mps**2 - ub_mps**2) / (8 * G)
    return math.sqrt(2 * G * (hp_m - dv_head) / (zeta_m / fm_m2**2 + zeta_b / fb_m2**2))


def balance_force(q_m3s: float, fm_m2: float, zeta_m: float, rm_m: float, rh_m: float,
                  rho: float = RHO_W) -> float:
    return rho * zeta_m / 2 * (q_m3s / fm_m2) ** 2 * math.pi * (rm_m**2 - rh_m**2)


def closed_impeller_axial_force(hp_m: float, n_rpm: float, r2_m: float, rm_m: float,
                                rh_m: float, rho: float = RHO_W) -> float:
    w = 2 * math.pi * n_rpm / 60
    return (math.pi * rho * G * (rm_m**2 - rh_m**2)
            * (hp_m - w**2 / (8 * G) * (r2_m**2 - (rm_m**2 + rh_m**2) / 2)))


def residual_axial_force(a1_n: float, a_n: float, a2_n: float) -> float:
    return a1_n - a_n - a2_n


# ---------------------------------------------------------------- 第21章 轴强度
def shaft_torque_9550(pc_kw: float, n_rpm: float) -> float:
    return 9550 * pc_kw / n_rpm


def shaft_min_diameter(mn_nm: float, tau_mpa: float) -> float:
    if tau_mpa <= 0:
        raise ValueError(f"[τ] 应为正数（MPa），收到 {tau_mpa}")
    return (mn_nm / (0.2 * tau_mpa * 1e6)) ** (1.0 / 3.0)


def shaft_equivalent_stress(sigma_w_mpa: float, sigma_b_mpa: float, tau_mpa: float) -> float:
    return math.sqrt((sigma_w_mpa + sigma_b_mpa) ** 2 + 3 * tau_mpa**2)


def shaft_safety_factor(sigma_s_mpa: float, sigma_d_mpa: float) -> float:
    return sigma_s_mpa / sigma_d_mpa


FUNCS = [
    # ------------------------------------------------------------ 第5章
    dict(
        id='npsh_available',
        name='装置（有效）汽蚀余量 NPSH_s',
        chapter='第5章',
        book_page=97,
        latex=r'\mathrm{NPSH_s}=\frac{p_s}{\rho g}+\frac{v_s^{2}}{2g}-\frac{p_v}{\rho g}-H_s',
        ret_unit='m',
        validity='各项均为水头：p_s/ρg 为吸液面压力头（敞开液面取 10.33），'
                 'v_s 为泵进口流速 m/s，H_s 为泵进口真空度 m（已含吸入管损失）',
        note='p97 例题3：吸上装置，D_s=250 mm、Q=540 m³/h → v_s=3.06 m/s；'
             '28 ℃ 水 p_v/ρg≈0.4 m；真空度 H_s=4.2 m；'
             'NPSH_s=10.33+3.06²/2g−0.4−4.2=6.21 m。'
             '注意不能与 max_suction_lift 混用：那条是"给定 NPSH_a 求安装高度"，方向相反。',
        fn=npsh_available,
        examples=((dict(h_surface_m=10.33, vs_mps=3.06, h_vap_m=0.4, h_vac_m=4.2), 6.21),),
    ),
    dict(
        id='min_submergence',
        name='倒灌（淹没）装置的最小淹没深度',
        chapter='第5章',
        book_page=97,
        latex=r'h_g=[\mathrm{NPSH}]-\frac{p_a}{\rho g}+h_c+\frac{p_v}{\rho g}',
        ret_unit='m',
        validity='倒灌装置（液面在泵上方）；[NPSH] 取 [NPSH]=NPSH_c=12 m，h_c 为吸入管损失',
        note='p97 例题4：立式斜流泵，海拔 1000 m 处 p_a/ρg=9.16 m、30 ℃ 水 p_v/ρg=0.43 m、'
             'NPSH=12 m、无吸入管（h_c=0）→ h_g=12−9.16+0.43=3.27 m。'
             '书印公式写作 p_s/ρg，算例代的是当地大气压头 p_a/ρg。',
        fn=min_submergence,
        examples=((dict(npsh_m=12.0, h_atm_m=9.16, h_vap_m=0.43), 3.27),),
    ),
    # ------------------------------------------------------------ 第19章
    dict(
        id='theoretical_head',
        name='理论扬程 H_t',
        chapter='第19章',
        book_page=573,
        latex=r'H_t=\frac{H}{\eta_h}',
        ret_unit='m',
        validity='H 为单级扬程 m，η_h 为水力效率（0~1 小数）',
        note='p573 例题：H=40、η_h=0.87 → 45.98 m；p570 例题：H=32、η_h=0.95 → 33.7 m。'
             'η_h 通常先用 hydraulic_efficiency 估算。',
        fn=theoretical_head,
        examples=(
            (dict(h_m=40.0, eta_h=0.87), 45.98),
            (dict(h_m=32.0, eta_h=0.95), 33.7, 570),
        ),
    ),
    dict(
        id='seal_gap_loss_coef',
        name='密封间隙阻力系数 ζ_m',
        chapter='第19章',
        book_page=572,
        latex=r'\zeta_m=1.5+\frac{\lambda L}{2b}',
        ret_unit='—',
        validity='ζ_m 无因次（下标 m 指"密封间隙"，不是米）；λ=0.04~0.06（光滑间隙），'
                 'L 为间隙长度 m，b 为单边间隙 m；L、b 同单位即可',
        note='p573 例题：λ=0.04、L=0.02 m、b=0.0002 m（即 0.2 mm）→ ζ_m=3.5。'
             'b 是**单边**间隙，D_m 是口环直径，故过流面积用 seal_gap_area 的 D_mπb。',
        fn=seal_gap_loss_coef,
        examples=((dict(lam=0.04, l_m=0.02, b_m=0.0002), 3.5, 573),),
    ),
    dict(
        id='seal_gap_area',
        name='密封间隙过流面积 F_m',
        chapter='第19章',
        book_page=572,
        latex=r'F_m=D_m\pi b',
        ret_unit='m²',
        validity='D_m 为口环（密封环）直径 m，b 为单边间隙 m',
        note='p573 例题：D_m=0.14 m、b=0.0002 m → 8.8×10⁻⁵ m²。'
             '注意不是 π(D_m²−d²)/4——这里按周长×单边间隙算过流面积。',
        fn=seal_gap_area,
        examples=((dict(d_m_m=0.14, b_m=0.0002), 8.8e-5, 573),),
    ),
    dict(
        id='balance_hole_area',
        name='平衡孔总面积 F_B',
        chapter='第19章',
        book_page=573,
        latex=r'F_B=\frac{d^{2}}{4}\pi z',
        ret_unit='m²',
        validity='d 为单个平衡孔直径 m，z 为孔数',
        note='p573 例题：d=0.008 m（8 mm）、z=6 → 3.02×10⁻⁴ m²。'
             'p572 给出选取原则：F_B=(5~8)×密封间隙面积。',
        fn=balance_hole_area,
        examples=((dict(d_m=0.008, z=6), 3.02e-4, 573),),
    ),
    dict(
        id='potential_head',
        name='叶轮出口势扬程 H_p',
        chapter='第19章',
        book_page=565,
        latex=r'H_p=H_t\left(1-\frac{gH_t}{2u_2^{2}}\right)',
        ret_unit='m',
        validity='H_t 为理论扬程 m，u₂ 为叶轮出口圆周速度 m/s（=tip_speed）',
        note='式(19-2)。p574 例题：H_t=45.98、u₂=30.37 → 34.74 m；'
             'p570 例题：H_t=33.7、u₂=25 → 24.8 m。'
             'H_p 是盖板力、平衡孔泄漏量两处的输入，算错会一路错到底。',
        fn=potential_head,
        examples=(
            (dict(h_t_m=45.98, u2_mps=30.37), 34.74, 574),
            (dict(h_t_m=33.7, u2_mps=25.0), 24.8, 570),
        ),
    ),
    dict(
        id='balance_leak_flow',
        name='平衡孔泄漏量 q',
        chapter='第19章',
        book_page=572,
        latex=r'q=\sqrt{\frac{\left[H_p-\frac{u_2^{2}-u_B^{2}}{8g}\right]2g}'
              r'{\frac{\zeta_m}{F_m^{2}}+\frac{\zeta_B}{F_B^{2}}}}',
        ret_unit='m³/s',
        validity='ζ_m、ζ_B 无因次（ζ_B 通常取 2）；F_m、F_B m²；u₂、u_B m/s；H_p m',
        note='式(19-8)。书印成 ∛ 且分母写 ζ_m²/F_m²、F_B 印成 (3.02×10⁻¹)²，'
             '都是排印/OCR 错：按同页算例应为 √ 与 ζ_m/F_m²、F_B=3.02×10⁻⁴。'
             'p574 例题：3.5、2、(8.8×10⁻⁵)²、(3.02×10⁻⁴)² 代入 → 1.01×10⁻³ m³/s=3.64 m³/h，'
             '占设计流量 1.82%。',
        fn=balance_leak_flow,
        examples=(
            (dict(hp_m=34.74, u2_mps=30.37, ub_mps=12.15, zeta_m=3.5,
                  fm_m2=8.8e-5, zeta_b=2.0, fb_m2=3.02e-4), 1.01e-3, 574),
        ),
    ),
    dict(
        id='balance_force',
        name='平衡孔平衡力 A',
        chapter='第19章',
        book_page=573,
        latex=r'A=\frac{\zeta_m}{2g}\left(\frac{q}{F_m}\right)^{2}\rho g\,\pi'
              r'\left(R_m^{2}-R_h^{2}\right)',
        ret_unit='N',
        validity='ζ_m 无因次（下标 m 指"密封间隙"，不是米）；q m³/s，F_m m²，R_m、R_h m；'
                 'ρ 默认 1000 kg/m³',
        note='式(19-9)。书印式子带 /2g，算式里把 ρg 折成 ×1000，两者等价；'
             '本实现写成 ρζ_m/2·(q/F_m)²·π(R_m²−R_h²)，与印刷算式逐项对应。'
             'p574 例题：q=1.01×10⁻³、F_m=8.8×10⁻⁵、ζ_m=3.5、R_m=0.07、R_h=0.03 → 2896.8 N。',
        fn=balance_force,
        examples=(
            (dict(q_m3s=1.01e-3, fm_m2=8.8e-5, zeta_m=3.5, rm_m=0.07, rh_m=0.03), 2896.8, 574),
        ),
    ),
    dict(
        id='closed_impeller_axial_force',
        name='闭式离心叶轮盖板轴向力 T₁',
        chapter='第19章',
        book_page=565,
        latex=r'T_1=\pi\rho g\left(R_m^{2}-R_h^{2}\right)\left[H_p-'
              r'\frac{\omega^{2}}{8g}\left(R_2^{2}-\frac{R_m^{2}+R_h^{2}}{2}\right)\right]',
        ret_unit='N',
        validity='R₂、R_m、R_h 均为半径 m；n r/min（内部换 ω=2πn/60）；ρ 默认 1000',
        note='式(19-3)，即 p574 例题里"由式(19-3)可计算得 A₁=3254.5 N"的来源：'
             'R₂=0.1、R_m=0.07、R_h=0.03、H_p=34.74、n=2900 → 3254.5 N。'
             '这是**不开平衡孔**时的轴向力，与 balance_force 相减即得剩余轴向力。',
        fn=closed_impeller_axial_force,
        examples=(
            (dict(hp_m=34.74, n_rpm=2900.0, r2_m=0.1, rm_m=0.07, rh_m=0.03), 3254.5, 574),
        ),
    ),
    dict(
        id='residual_axial_force',
        name='开平衡孔后的剩余轴向力 T',
        chapter='第19章',
        book_page=574,
        latex=r'T=A_1-A-A_2',
        ret_unit='N',
        validity='A₁ 不开平衡孔的轴向力 N，A 平衡孔平衡力 N，A₂ 动反力 N',
        note='p574 例题第 7 步：3254.5−2896.8−344=13.7 N。'
             '动反力 A₂=ρQ_t(v_m0−v_m3cosα) 见 p569 19.1.5 节，'
             '本例题只印结果 344 N、未印中间流速，故 A₂ 只作输入、不单独成函数。',
        fn=residual_axial_force,
        examples=((dict(a1_n=3254.5, a_n=2896.8, a2_n=344.0), 13.7, 574),),
    ),
    # ------------------------------------------------------------ 第21章
    dict(
        id='shaft_torque_9550',
        name='轴扭矩（p249 常数 9550）',
        chapter='第21章',
        book_page=249,
        latex=r'M_n=9550\,\frac{P_c}{n}',
        ret_unit='N·m',
        validity='P_c 为计算功率 kW（可取 P_c=1.2P），n r/min',
        note='p249 印 9550（p624 印 9552，已有 torque 用 9552，两者不要统一）。'
             'p250 例题：P_c=1.2×353=423.5 kW、n=1480 → 2732.72 N·m。',
        fn=shaft_torque_9550,
        examples=((dict(pc_kw=423.5, n_rpm=1480.0), 2732.72, 250),),
    ),
    dict(
        id='shaft_min_diameter',
        name='按扭矩初算泵轴最小直径',
        chapter='第21章',
        book_page=624,
        latex=r'd=\sqrt[3]{\frac{M_n}{0.2\left[\tau\right]}}',
        ret_unit='m',
        validity='M_n N·m，[τ] MPa（表8-11：35 钢 34.3~44.1、45 钢 44.1~53.9、'
                 '40Cr 63.7~73.5、3Cr13 53.9~68.7、35CrMo 68.7~78.5）',
        note='p624 式（"符号意义和许用切应力的选用数值见叶轮设计部分"），'
             '与 p249 式完全同形。p250 例题：M_n=2732.72 N·m、[τ]=49 MPa → d=0.0653 m，'
             '取标准 70 mm、轮毂 80 mm。'
             '[τ] 传入 MPa，内部乘 10⁶ 换成 Pa（p249 注明 [τ] 用 Pa）。'
             '本书的 tables.json 的 t21_3_allow_safety 是许用安全系数 [n]（5~28），不是 [τ]，不可混用。',
        fn=shaft_min_diameter,
        examples=((dict(mn_nm=2732.72, tau_mpa=49.0), 0.0653, 250),),
    ),
    dict(
        id='shaft_equivalent_stress',
        name='轴危险断面折算应力 σ_d（第四强度理论）',
        chapter='第21章',
        book_page=626,
        latex=r'\sigma_d=\sqrt{\left(\sigma_w+\sigma_b\right)^{2}+3\tau^{2}}',
        ret_unit='MPa',
        validity='σ_w=M/W、σ_b=A/F、τ=M_n/W_n，三者同为 MPa；W、F、W_n 见表21-1',
        note='式(21-2)。p631 例题 1-1 断面：σ_w=8.3、σ_b=3.5、τ=32 → 56.7 MPa。'
             '注意书中该断面扭矩先印 9140 N·m、后按 7999 N·m 算 τ=32 MPa，'
             '两处不一致；本函数只用已印出的应力值，不掺入该矛盾。',
        fn=shaft_equivalent_stress,
        examples=((dict(sigma_w_mpa=8.3, sigma_b_mpa=3.5, tau_mpa=32.0), 56.7, 631),),
    ),
    dict(
        id='shaft_safety_factor',
        name='按屈服极限的轴安全系数 n',
        chapter='第21章',
        book_page=626,
        latex=r'n=\frac{\sigma_s}{\sigma_d}\geqslant\left[n\right]',
        ret_unit='—',
        validity='σ_s 为材料屈服极限 MPa，σ_d 为折算应力 MPa；[n] 查表21-3',
        note='p631 例题：40Cr 的 σ_s=736 MPa、σ_d=56.7 MPa → n=13；'
             '由 σ_s/σ_−1=736/402=1.83 查表21-3 得 [n]=17，n<[n] 故需再做疲劳计算。'
             '[n] 可由 本书的 tables.json 的 t21_3_allow_safety 查（键如 "合金钢 1.8"，列如 "轴上/键槽"）。',
        fn=shaft_safety_factor,
        examples=((dict(sigma_s_mpa=736.0, sigma_d_mpa=56.7), 13, 631),),
    ),
]
