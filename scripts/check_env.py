# -*- coding: utf-8 -*-
"""环境自检：依赖、语料、索引、计算资产，缺什么就告诉你跑哪条命令。

    python scripts/check_env.py
    python scripts/check_env.py --book modern-pump-design

退出码 0 = 可用；1 = 有致命缺失。
"""
import argparse
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

# 中文 Windows 的控制台常是 GBK：宁可显示成 ?，也不要让自检自己崩掉
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(errors="replace")
        except Exception:  # noqa: BLE001
            pass

from server.common import preflight  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="检查 pumpvalve-kb 是否可运行")
    ap.add_argument("--book", default=None, help="书目 slug，默认取 PUMP_KB_BOOK")
    args = ap.parse_args()

    items = preflight.check(args.book)
    print(preflight.render(items))

    errors = [i for i in items if i.level == "error"]
    warns = [i for i in items if i.level == "warn"]
    print()
    print(f"结论：{len(items) - len(errors)} 项正常，{len(errors)} 项缺失，{len(warns)} 项可选未装")
    if errors:
        print("按上面 -> 的提示补齐；依赖缺失可跑 scripts/bootstrap.ps1 -Tier light")
    return 1 if preflight.fatal(items) else 0


if __name__ == "__main__":
    sys.exit(main())
