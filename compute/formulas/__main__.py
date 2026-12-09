# -*- coding: utf-8 -*-
"""``python -m compute.formulas [--selftest]`` 的入口。

包本身没有 ``__main__`` 时，``-m`` 不会执行 ``__init__.py`` 末尾的
``if __name__ == "__main__"`` 分支，文档里的自检命令会直接报错。
"""
import sys

from compute.formulas import REGISTRY, selftest


def main() -> int:
    if "--selftest" in sys.argv:
        return 1 if selftest() else 0
    for fid, f in sorted(REGISTRY.items()):
        print(f"{fid:20s} p{f.book_page:<4} {f.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
