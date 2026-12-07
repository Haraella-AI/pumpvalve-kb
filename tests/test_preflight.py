# -*- coding: utf-8 -*-
"""启动自检本身的测试：仓库当前状态应当是“可运行”。

    python tests/test_preflight.py
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from server.common import preflight  # noqa: E402


def test_no_fatal_items():
    items = preflight.check()
    bad = [i for i in items if i.level == "error"]
    assert not bad, preflight.render(items)


def test_optional_is_only_warning():
    items = preflight.check()
    st = [i for i in items if i.name == "sentence_transformers"]
    assert st and st[0].level in ("ok", "warn"), "全装缺失只能算 warn，不能阻断启动"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"  FAIL {name}: {e}")
    print(f"\n{'通过' if not failed else str(failed) + ' 项失败'}")
    sys.exit(1 if failed else 0)
