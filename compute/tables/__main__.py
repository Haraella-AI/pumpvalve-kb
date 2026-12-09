# -*- coding: utf-8 -*-
"""``python -m compute.tables [--selftest]`` 的入口。"""
import sys

from compute.tables import list_tables, selftest


def main() -> int:
    if "--selftest" in sys.argv:
        return 1 if selftest() else 0
    for row in list_tables():
        print(f"{row['table_id']:22s} {row['label']:9s} p{row['book_page']:<4} {row['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
