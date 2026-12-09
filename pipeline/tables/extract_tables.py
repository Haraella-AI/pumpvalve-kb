# -*- coding: utf-8 -*-
"""把全书 446 张表抽成规范化记录，带质量标记；题注按"表格紧邻上一行"取。"""
from __future__ import annotations

import json
import re
import sys
from lxml import html as LH

TABLE_RE = re.compile(r'<table>.*?</table>', re.S)
CAP = re.compile(r'^\s*(表\s*\d+\s*[-—－]\s*\d+)\s*(.*)$')
NUMISH = re.compile(r'^[\d\s.．~～<>≤≥±%/\-－—、,，()（）]*$')


def clean(s: str) -> str:
    s = s.replace('\u3000', ' ')
    s = re.sub(r'<eq>(.*?)</eq>', r'\1', s, flags=re.S)
    s = re.sub(r'\s+', ' ', s)
    return s.strip()


def grid_of(table_html: str):
    """展开 rowspan/colspan，返回二维列表。"""
    dom = LH.fromstring(table_html)
    trs = dom.findall('.//tr')
    grid: list[list[str | None]] = []
    pending: dict[tuple[int, int], str] = {}  # (r,c) -> text
    for r, tr in enumerate(trs):
        row: list[str | None] = []
        c = 0
        for td in tr.findall('./td'):
            while (r, c) in pending:
                row.append(pending.pop((r, c)))
                c += 1
            txt = clean(td.text_content())
            rs = int(td.get('rowspan') or 1)
            cs = int(td.get('colspan') or 1)
            for i in range(rs):
                for j in range(cs):
                    if i == 0 and j == 0:
                        continue
                    pending[(r + i, c + j)] = txt if (i == 0) else ''
            row.append(txt)
            c += cs
        while (r, c) in pending:
            row.append(pending.pop((r, c)))
            c += 1
        grid.append(row)
    # 补齐矩形
    w = max((len(x) for x in grid), default=0)
    for row in grid:
        row.extend([''] * (w - len(row)))
    return grid


def extract(pages_file):
    pages = [json.loads(l) for l in open(pages_file, encoding='utf-8')]
    out = []
    for p in pages:
        txt = p.get('text') or ''
        for m in TABLE_RE.finditer(txt):
            head = txt[:m.start()]
            last_line = head.rsplit('\n', 1)[-1] if '\n' in head else ''
            cm = CAP.match(last_line)
            tid, title = (re.sub(r'\s*([-—－])\s*', r'\1', cm.group(1)), cm.group(2).strip()) if cm else ('', '')
            try:
                grid = grid_of(m.group(0))
            except Exception as e:  # noqa: BLE001
                grid = []
            cells = [c for row in grid for c in row if c]
            numish = sum(1 for c in cells if re.fullmatch(r'[\d.．~～<>=≤≥±%/\-－—、,，]+', c))
            out.append({
                'book_page': p['book_page'],
                'table_id': tid,
                'title': title,
                'nrow': len(grid),
                'ncol': max((len(r) for r in grid), default=0),
                'ncell': len(cells),
                'numish': numish,
                'num_ratio': round(numish / len(cells), 2) if cells else 0.0,
                'has_eq': '<eq>' in m.group(0),
                'spans': bool(re.search(r'rowspan|colspan', m.group(0))),
                'grid': grid,
                'html': m.group(0),
            })
    return out


if __name__ == '__main__':
    from pipeline.common import book_from_argv, ensure
    from server.common import paths

    B = book_from_argv()
    rows = extract(paths.pages_path(B.slug))
    out = ensure(paths.book_dir(B.slug) / 'tables') / 'tables_raw.json'
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(rows, f, ensure_ascii=False)
    print('抽出表格:', len(rows), '->', out)
    print('有规范题注:', sum(1 for r in rows if r['table_id']))
    print('含合并单元格:', sum(1 for r in rows if r['spans']))
    print('含 <eq>:', sum(1 for r in rows if r['has_eq']))
    if 'list' in sys.argv:
        for r in rows:
            print('p%-4d %-8s %-30s %dx%d num=%.2f %s' % (
                r['book_page'], r['table_id'] or '-', r['title'][:28],
                r['nrow'], r['ncol'], r['num_ratio'], 'EQ' if r['has_eq'] else ''))
