# 公式

将原书中「给定工程输入、得出决策量」的封闭公式实现为可调用函数，并以原书印刷数值固定其返回值。现有 94 个函数、159 条断言，覆盖第 3 至 22 章。

| 用途 | 路径 |
|---|---|
| 内核（注册表、装载、计算） | `compute/kernel/`（通用），本书引擎在 `compute/<slug>/__init__.py` |
| 本书公式（装饰器写法） | `compute/<slug>/formulas/inline.py`，含 26 个函数 |
| 本书公式（分片写法） | `compute/<slug>/formulas/parts/*.py`，含 68 个函数 |
| 审计与静态检查 | `pipeline/qa/audit_formulas.py`、`pipeline/qa/lint_formulas.py` |

公式按书存放，书归属由目录名派生：加载器在导入某本书的模块前把当前书设为该目录名，`@formula` 与 `FUNCS` 都据此登记，公式定义里**不写 book 字段**。引擎不含任何一本书的数值。

`REGISTRY` 按书存放，短 id（如 `ns`）只在书内唯一；对外一律写全局 id `<book>:<local_id>`（如 `modern-pump-design:ns`），`calculate` / `lookup_table` 据此解析，不再单独传 `book`。两本书定义同一个短 id 时各有一条，前缀不同即互不遮蔽。

| 分片 | 函数数 | 内容 |
|---|---|---|
| `inline.py` | 26 | 基础公式、选型、判据（seal_pv_check、shaft_safety_check） |
| `parts/ch05_19_21.py` | 15 | 汽蚀补充、轴向力链、轴强度 |
| `parts/ch06_ch07.py` | 21 | 管路系统、试验与不确定度 |
| `parts/ch08_ch11.py` | 11 | 水力设计几何、n_s 到 K 的经验式 |
| `parts/ch12_16_22.py` | 21 | 射流泵、旋涡泵、轴流泵、机械密封 |

## 1. 以函数形式实现的原因

模型依照检索得到的公式文本心算时，会接受原书印刷错误且不易察觉。例如 p692 的机械密封算例印为 `pv = 0.48 × 9.6 = 4.68`，而正确结果为 4.61，偏差 1.5%，但该值决定密封副是否可用。以文本形式提供时模型会照抄 4.68；以函数形式提供时，返回值与原文的差异可被发现。

## 2. 断言规则

**每条断言的值必须是原书印出的数值，不得自行计算，也不得由公式反推。**

`pipeline/qa/audit_formulas.py` 会检索断言所引页面的原文，核对期望值是否确实出现在该页。自行编造的数值不会出现在该页原文中，因而会被检出。

仅有两类例外，且必须显式标注：

- 第三个元素写为 `"derived"`，表示自洽校核用例（原书仅有公式、无算例），审计时跳过；
- 第三个元素写为整数页号，表示印刷值位于相邻页。

无法取得原书印刷值时不应编写该条断言，相应公式不予实现。

## 3. 实现格式

公式写在 `compute/<slug>/formulas/parts/<分片名>.py` 中，仅导出 `FUNCS`；也可写在同目录的 `inline.py` 里，用 `from compute.kernel import formula` 装饰器，两者等价。

```python
# -*- coding: utf-8 -*-
import math

G = 9.81


def pipeline_velocity(q_m3s: float, d_m: float) -> float:
    return q_m3s / (math.pi * d_m ** 2 / 4)


FUNCS = [
    dict(
        id='pipeline_velocity',
        name='管道流速',
        chapter='第6章',
        book_page=149,
        latex=r'v=\frac{Q}{\frac{\pi}{4}D^{2}}',
        ret_unit='m/s',
        validity='Q m³/s，D m（管内径）',
        note='p149 例题：Q=0.593、D=0.7 → 1.54 m/s。',
        fn=pipeline_velocity,
        examples=((dict(q_m3s=0.593, d_m=0.7), 1.54),),
    ),
]
```

字段均为必填。`fn` 的参数名须与 `examples` 中的关键字参数一致，且参数名自带单位，如 `q_m3s`、`n_rpm`、`h_m`、`d_mm`。

分片只导出 `FUNCS`，不导入主模块，以避免循环导入。装载后函数同时挂到模块属性与 `REGISTRY` 上：

```python
F.pipeline_velocity(0.025, 0.1)                        # 直接调用
F.calculate('pipeline_velocity', q_m3s=0.025, d_m=0.1)  # 返回带出处的完整结果
```

后者返回 `value`、`unit`、`book_page`、`latex`、`validity`、`lookups`，可直接写入回答并标注页码。

## 4. 收录标准

**收录**：给定 3 至 6 个工程量、输出一个可判断的量的公式，例如由管径与流量求流速、由 Q/H/n 求 D₂、由轴功率与转速求轴径。

**不收录**：

1. 纯推导、矩阵运算，或需查图迭代才能收敛的公式，如 Colebrook 摩阻系数、飞轮 GD²、水锤过渡过程。此类公式将系数（λ、ξ）作为输入，不做内部迭代。
2. 结果依赖用户自选系数，且该系数无法由本书系数表查得的公式。
3. 单位不明确，或与已有函数同式的公式。例如 `D₂=K_D2∛(Q/n)` 与 `inlet_diameter` 同式，不重复实现。

第 1、14、15、17、18、20 章基本未收录，原因是内容为推导、查图设计流程，或算例不构成完整链条。

## 5. 与系数表的衔接

公式中的系数若已存在于本书的系数表，不得写死：

```python
from compute.kernel import lookup
k = lookup('t8_9_k', P_kW, '电动机')['value']
```

公式内部的查表结果会随 `calculate` 一并返回。`motor_power` 在未提供 k 时查询表8-9 与表8-10，`pump_efficiency` 查询表8-3 与表8-6，`motor_rated_speed` 查询表8-2，`axial_pitch` 在提供 `ns_cn` 时查询表16-3。查表记录在 `lookup()` 内通过 `tracing()` 上下文完成，任何公式只要通过 `lookup()` 取值即自动记录。

## 6. 原书印刷错误

四个分片共发现十余处印刷错误，处理原则为：函数返回正确值，`note` 记录原书印刷值，断言避开错误值。影响计算结果的条目如下。

| 页码 | 原书印刷值 | 实际值 | 影响 |
|---|---|---|---|
| p692 | pv = 0.48×9.6 = 4.68 | 4.61 | 密封副许用值判定错误 |
| p149 | v₁ = 0.593/(π×0.7²) = 1.54 | 分母遗漏 4，按字面计算得 0.385 | 流速相差 4 倍 |
| p693 | 载荷系数分母 77.9 − 67.9² | 应为 77.9²−67.9² | 载荷系数计算错误 |
| p499 | D = 1 0 . 5 √(Q/K) | 10.5 | 结果相差 10 倍 |
| p574 | F_B 印为 (3.02×10⁻¹)² | 应为 (3.02×10⁻⁴)² | 泄漏量相差 10⁶ |
| p323 | 正文写「叶片数取 7」，代入使用 6 | 使用 6 才等于 0.0274 | 面积相差 17% |
| p249、p624 | 9550 与 9552 并存 | 按页取值 | 扭矩相差 0.02% |

处理口径与系数表一致：不隐去修改，原书印刷值保留在 `note` 中；函数返回正确值，回答时可同时说明两者差异。

## 7. 已知局限

- 审计只能证明某数值出现在所引页面，不能证明其属于该公式。补偿措施为：p692 与 p149 的原文已人工核对；教材例题的中间量均构成链条，如 p573–574 的轴向力链、p149–150 的水锤链、p692–693 的密封链。
- 容差为 0.5%，两位有效数字的印刷值会落在边界，因此放弃了个别条目，如 μ=2L/a 印刷值 0.73、复算值 0.7337。
- 94 个函数对模型选择而言数量偏多，因此 `search_formulas` 在空 `query` 时只返回章节索引，不一次性输出全部内容；按关键词查时才展开为清单。

## 8. 新增公式流程

1. 在 `compute/<slug>/formulas/parts/<章>.py` 中新增 `dict(...)`，或在同目录 `inline.py` 中加 `@formula(...)`；`examples` 只填写原书印刷值，公式定义里不写 book。
2. 执行 `.venv/Scripts/python.exe -m compute --selftest`。
3. 执行 `python pipeline/qa/audit_formulas.py --book <slug>`，可疑条目须为 0（只核本书的公式）。
4. 执行 `python pipeline/qa/lint_formulas.py`。

四项全部通过方可提交。修改后应执行 `--check` 观察 `kb_version` 的变化，该值由公式代码参与计算。
