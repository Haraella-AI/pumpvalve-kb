# -*- coding: utf-8 -*-
"""
生成 compute/<slug>/tables.json —— 第8章选型系数表 + 表4-1

每条数据都对着 PDF 页图逐格核过（verified="image"），不是直接搬 OCR。
核验发现的两处源数据问题记在 note 里，见 t4_1_ns 与 t8_7_eff_deepwell。
"""
import json
import os
import sys

# 允许 `python pipeline/tables/build_tables.py` 与 `python -m pipeline.tables.build_tables`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import glob
import importlib.util

from pipeline.common import ensure
from server.common import paths as P

T = []


def add(**kw):
    kw.setdefault('verified', 'image')
    T.append(kw)


# ---------------------------------------------------------------- 表8-1
add(
    table_id='t8_1_inlet', label='表8-1', title='泵吸入口径、流量和流速的关系',
    book_page=242, kind='exact',
    key={'name': '吸入口径', 'unit': 'mm'},
    cols=[{'name': '单级流速', 'unit': 'm/s'}, {'name': '单级流量', 'unit': 'm3/h'},
          {'name': '多级流速', 'unit': 'm/s'}, {'name': '多级流量', 'unit': 'm3/h'}],
    xs=[40, 50, 65, 80, 100, 150, 200, 250, 300, 400],
    data=[[1.38, 6.25, 1.38, 6.25],
          [1.77, 12.5, 1.77, 12.5],
          [2.1, 25, 2.1, 25],
          [2.76, 50, 2.54, 45],
          [3.53, 100, 3.01, 85],
          [2.83, 180, 2.44, 155],
          [2.53, 400, 2.48, 280],
          [2.83, 500, 2.55, 450],
          [None, None, 2.84, 720],
          [None, None, 3.32, 1500]],
    note='单级只到 DN250，DN300/400 书上是"—"（不推荐）。多级到 DN400。',
)

# ---------------------------------------------------------------- 表8-2
add(
    table_id='t8_2_sync', label='表8-2', title='电动机的同步转速',
    book_page=242, kind='exact',
    key={'name': '极数', 'unit': '—'},
    cols=[{'name': '同步转速 n0', 'unit': 'r/min'}],
    xs=[2, 4, 6, 8, 10, 12],
    data=[[3000], [1500], [1000], [750], [600], [500]],
    note='实际额定转速按 2% 滑差另算：n = n0(1-s)，p242。',
)

# ---------------------------------------------------------------- 效率表
def eff(tid, label, title, page, xs, ys, note=''):
    add(table_id=tid, label=label, title=title, book_page=page, kind='interp',
        key={'name': 'Q', 'unit': 'm3/h'},
        cols=[{'name': '总效率 η', 'unit': '%'}],
        xs=xs, data=[[y] for y in ys], note=note)


eff('t8_3_eff_single', '表8-3', '单级离心清水泵效率', 243,
    [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80,
     90, 100, 150, 200, 300, 400, 500, 600, 700, 800, 900,
     1000, 1500, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000],
    [58.0, 64.0, 67.2, 69.4, 70.9, 72.0, 73.8, 74.9, 75.8, 76.5, 77.0,
     77.6, 78.0, 79.8, 80.8, 82.0, 83.0, 83.7, 84.2, 84.7, 85.0, 85.3,
     85.7, 86.6, 87.2, 88.0, 88.6, 89.0, 89.2, 89.5, 89.7, 89.9, 90.0],
    '表值为 n_s=120~210 的效率；n_s 超出须减 Δη，见 efficiency()。')

eff('t8_4_eff_multi', '表8-4', '多级离心清水泵效率', 244,
    [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100,
     150, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1500, 2000, 3000],
    [55.4, 59.4, 61.8, 63.5, 64.8, 65.9, 67.5, 68.9, 69.9, 70.9, 71.5, 72.3, 72.9,
     73.5, 76.9, 79.2, 80.6, 81.5, 82.2, 82.8, 83.1, 83.5, 83.9, 84.8, 85.1, 85.5])

eff('t8_5_eff_oil', '表8-5', '离心油泵和离心耐腐蚀泵效率', 244,
    [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100,
     150, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1500, 2000, 3000],
    [50.0, 56.1, 59.5, 61.9, 63.8, 65.0, 67.1, 68.8, 70.0, 71.0, 71.8, 72.5, 73.0,
     75.0, 76.4, 78.2, 79.4, 80.2, 80.9, 81.4, 81.9, 82.2, 82.5, 83.6, 85.0, 89.2])

eff('t8_7_eff_deepwell', '表8-7', '长轴离心深井泵效率', 245,
    [5, 10, 18, 30, 50, 80, 130, 160, 210, 340, 550, 900, 1000, 1500],
    [51.5, 60.0, 65.0, 68.0, 71.5, 73.5, 75.0, 75.5, 76.5, 78.0, 79.0, 80.0, 80.5, 81.0],
    '适用 n_s=110~210。OCR 把 1000 与 1500 两格粘成 "1 0001500"，已按页图拆开。')

eff('t8_8_eff_sub_lower', '表8-8', '小型潜水泵效率（下泵）', 245,
    [1.5, 3, 6, 10, 15, 25, 40, 65, 100, 160],
    [42.5, 53.0, 61.0, 66.0, 69.0, 72.5, 75.0, 77.0, 78.5, 80.0],
    '表8-8 分下泵/上泵两张，参数不同，不要混用。')

eff('t8_8_eff_sub_upper', '表8-8', '小型潜水泵效率（上泵）', 245,
    [6, 10, 15, 25, 40, 65, 100, 160, 250],
    [59.0, 63.0, 66.0, 69.0, 71.0, 73.0, 74.5, 75.5, 76.5],
    '表8-8 分下泵/上泵两张，参数不同，不要混用。')

# ---------------------------------------------------------------- 效率修正
def deta(tid, label, title, page, xs, ys, note=''):
    add(table_id=tid, label=label, title=title, book_page=page, kind='interp',
        key={'name': 'n_s', 'unit': '—'},
        cols=[{'name': '效率修正值 Δη', 'unit': '%'}],
        xs=xs, data=[[y] for y in ys], note=note)


deta('t8_6_deta_low', '表8-6', '单级(多级)离心清水泵、油泵和耐腐蚀泵效率修正值 n_s=20~120',
     244,
     [20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 110, 120],
     [32, 25.5, 24.6, 17.3, 14.7, 12.5, 10.5, 9.0, 7.5, 6.0, 5.0, 4.0, 3.2, 2.5, 2.0, 1.5, 1.0, 0.5, 0])

deta('t8_6_deta_high', '表8-6（续）', '效率修正值 n_s=210~300', 245,
     [210, 220, 230, 240, 250, 260, 270, 280, 290, 300],
     [0, 0.3, 0.7, 1.0, 1.3, 1.7, 1.9, 2.2, 2.7, 3.0],
     'n_s 在 120~210 之间不修正，Δη=0。')

deta('t8_7_deta', '表8-7 附', '长轴离心深井泵效率修正值 n_s=210~300', 245,
     [210, 220, 230, 240, 250, 260, 270, 280, 290, 300],
     [0, 0.2, 0.5, 0.7, 1.0, 1.4, 1.7, 2.1, 2.5, 3.0])

deta('t8_8_deta', '表8-8 附', '小型潜水泵效率修正值', 245,
     [20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 90, 100, 110, 120,
      210, 220, 230, 240, 250, 260, 270, 280, 290, 300, 320],
     [25, 22.5, 20, 17, 14.3, 12, 10, 8.5, 7.2, 6.0, 5.0, 4.0, 3.2, 2.0, 1.0, 0.6, 0,
      0, 0.3, 0.65, 1.0, 1.3, 1.6, 2.0, 2.3, 2.6, 3.0, 4.0],
     '120~210 为不修正段：两端补 0 作锚点（书上是空档），否则 210.1 会按 '
     '110→220 的直线插出 0.327，而正确值≈0.003。')

# ---------------------------------------------------------------- 表8-9
add(
    table_id='t8_9_k', label='表8-9', title='离心泵功率余量系数 k',
    book_page=247, kind='range',
    key={'name': '泵轴功率 P', 'unit': 'kW'},
    cols=[{'name': '电动机 k', 'unit': '—'}, {'name': '汽轮机 k', 'unit': '—'}],
    ranges=[[0, 15], [15, 55], [55, None]],
    data=[[1.25, 1.1], [1.15, 1.1], [1.10, 1.1]],
    note='区间含上界：P=15 取 1.25，P=55 取 1.15，P>55 取 1.10。',
)

# ---------------------------------------------------------------- 表8-10
add(
    table_id='t8_10_eta_t', label='表8-10', title='泵传动装置效率 ηt',
    book_page=247, kind='exact',
    key={'name': '传动方式', 'unit': '—'},
    cols=[{'name': 'ηt', 'unit': '—'}],
    xs=['直联传动', '平皮带传动', '三角皮带传动', '齿轮传动', '蜗杆传动'],
    data=[[1.0], [0.95], [0.92], [[0.9, 0.97]], [[0.7, 0.90]]],
    note='齿轮、蜗杆是有范围的经验值；直联取 1.0 即 k/ηt = k。',
)

# ---------------------------------------------------------------- 表4-1
add(
    table_id='t4_1_ns', label='表4-1', title='不同单位比转数值的换算',
    book_page=57, kind='exact',
    key={'name': '国别', 'unit': '—'},
    cols=[{'name': '相对中国 n_s 的倍率', 'unit': '—'}],
    xs=['cn', 'us', 'uk', 'jp', 'de'],
    data=[[1.0], [14.16], [12.89], [2.12], [0.274]],
    note=('以 p57 公式 n_s中=n_s美/14.16=n_s英/12.89=n_s日/2.12=3.65 n_s德 为准。'
          '表4-1 的德国列只有中国行与公式自洽，美/英/日三行按公式反算相差约 14 倍（把 3.65 '
          '乘除方向弄反），故不采用表内德国列；德国行同理。'),
)

# ---------------------------------------------------------------- 勘误口径
# 三处书印错：核表时按上下文推断出正确值并录入，但原书印刷值必须一并带出，
# 查询结果里会附 warning，回答时应当把"书上印 X"说明白，不能悄悄改。
ERRATA = {
    't6_5_contract': {
        'printed': '0.008 1',
        'at': 'd/D=0.50 × θ=4°',
        'value': 0.081,
        'why': '同列 d/D 0.556→0.081、0.455→0.086，d/D 减小时 ξ 应单调增，'
               '该格必落在 0.081~0.086；印作 0.008 1 是多印了一个 0。'
               '按最少改动取 0.081，真值可能略高（约 0.083），误差在 3% 内而非 10 倍。',
    },
    't21_4_k_thread_keyway': {
        'printed': '177',
        'at': '末行 σb 档',
        'value': 1177,
        'why': '同序列在表21-2、表21-5 均为 …883、981、1177，此处漏印首位 1。',
    },
    't8_14_kl2_multistage': {
        'printed': '0.038',
        'at': 'n_s=190',
        'value': 1.038,
        'why': '夹在 180 的 1.032 与 200 的 1.047 之间，且 170~210 的增量 '
               '0.003/0.006/0.009/0.011 单调；系漏印 "1."。',
    },
}
# 应用在分片合并之后（见文件末尾），否则分片里的表拿不到 warning。

# ---------------------------------------------------------------- 分片表
# pipeline/tables/parts/*.py 各自导出 TABLES / CHECKS，并行核表时互不干扰
# 产物按书存放：compute/<slug>/，一书一账，跨书不会互相覆盖
from pipeline.common import book_from_argv  # noqa: E402

_B = book_from_argv()
OUT = ensure(P.COMPUTE_DIR / _B.slug)
PARTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parts')

CHECKS: list = []
EFF_CHECKS: list = []
seen = {t['table_id'] for t in T}
for path in sorted(glob.glob(os.path.join(PARTS, '*.py'))):
    if os.path.basename(path).startswith('_'):
        continue  # 辅助脚本（裁剪/渲染）不参与集成
    name = path.replace('/', '.').replace('\\', '.')[:-3]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for t in getattr(mod, 'TABLES', []):
        if t['table_id'] in seen:
            raise SystemExit(f'重复 table_id: {t["table_id"]} ({path})')
        seen.add(t['table_id'])
        T.append(t)
    CHECKS.extend(getattr(mod, 'CHECKS', []))
    EFF_CHECKS.extend(getattr(mod, 'EFF_CHECKS', []))
    print('%s: %d 表 %d 断言 %d 组合断言' % (
        path, len(getattr(mod, 'TABLES', [])), len(getattr(mod, 'CHECKS', [])),
        len(getattr(mod, 'EFF_CHECKS', []))))

n_errata = 0
for t in T:
    e = ERRATA.get(t['table_id'])
    if e:
        t['book_printed'] = f"{e['printed']}（{e['at']}）"
        t['warning'] = (f"原书印作 {e['printed']}，本库按 {e['value']} 录入：{e['why']} "
                        f"引用时应说明这是勘误，不是照抄。")
        n_errata += 1

# 只收"可复用的选值/系数表"。录进来了但属于单台泵算例过程数据的，出库。
DROP = {
    't21_17_rotor_delta': '某 6 段转子（D2=0.215m、n=7500r/min）的逐步计算值，'
                          '段长/惯矩只属于该转子，套别的转子会算错；不是选值表。',
}
T = [t for t in T if t['table_id'] not in DROP]
CHECKS = [c for c in CHECKS if c[0] not in DROP]
print('\n出库:', ', '.join(f'{k}（{v[:20]}…）' for k, v in DROP.items()))

# 断言按书落盘：lookup 是单表断言，efficiency 是跨表组合断言。
# 引擎只负责跑，不再持有任何一本书的期望值。
with open(os.path.join(OUT, 'tables.json'), 'w', encoding='utf-8', newline='\n') as f:
    json.dump(T, f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, 'table_checks.json'), 'w', encoding='utf-8', newline='\n') as f:
    json.dump({'lookup': CHECKS, 'efficiency': EFF_CHECKS}, f, ensure_ascii=False, indent=1)

print('\n合计表数:', len(T), ' 单表断言:', len(CHECKS),
      ' 组合断言:', len(EFF_CHECKS), ' 勘误标注:', n_errata)
missing = [k for k in ERRATA if k not in seen]
if missing:
    print('  !! 勘误指向不存在的表:', missing)
for t in T:
    n = len(t.get('xs') or t.get('ranges') or [])
    print('  %-24s %-9s p%-4d %-6s %d 项%s' % (
        t['table_id'], t['label'], t['book_page'], t['kind'], n,
        '  [勘误]' if t.get('warning') else ''))

