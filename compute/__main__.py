# -*- coding: utf-8 -*-
"""`python -m compute --selftest`：逐书跑结构不变量、公式断言与表断言。"""
import sys

import compute as KB


def main() -> int:
    if "--selftest" in sys.argv:
        total, fail = KB.selftest()
        return 1 if fail else 0
    for slug, eng in KB.ENGINES.items():
        print(f"{slug:24s} {len(eng.tables):3d} 表  {len(eng.formulas):3d} 公式  {eng.book_dir}")
    for slug, why in KB.UNAVAILABLE.items():
        print(f"{slug:24s} 装载失败：{why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
