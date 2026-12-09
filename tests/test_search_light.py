# -*- coding: utf-8 -*-
"""轻装路径：没有向量模型时必须降级到 BM25，而不是让工具抛错。

线上先撞到的就是这个：服务器只装了 light 档，`search_book` 直接返回
"Error executing tool search_book"，因为 `_shared_model()` 把 ImportError 抛给了
MCP 框架，而 `mode` 里那句 "self.model is not None" 永远等不到 False。

    python tests/test_search_light.py
"""
import os
import sys
import types

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from server.common import paths  # noqa: E402
from server.common.search import Searcher, _reset_model_cache  # noqa: E402


class _Block:
    """让 import sentence_transformers 失败，模拟只装了 light 的机器。"""

    def find_spec(self, name, path=None, target=None):
        if name == "sentence_transformers" or name.startswith("sentence_transformers."):
            raise ImportError("blocked by test_search_light")
        return None


def test_degrades_without_package():
    sys.modules.pop("sentence_transformers", None)
    blocker = _Block()
    sys.meta_path.insert(0, blocker)
    try:
        _reset_model_cache()
        s = Searcher([paths.DEFAULT_BOOK])
    finally:
        sys.meta_path.remove(blocker)

    assert s.model is None, "缺 sentence-transformers 时 model 必须是 None"
    assert s.mode == "bm25", f"降级后 mode 应为 bm25，实际 {s.mode}"
    assert s.model_note, "降级必须留痕，否则线上只剩一句 'Error executing tool'"

    hits = s.search("汽蚀余量 计算", 3)
    assert hits, "降级后 BM25 仍必须出结果"
    assert all(h["dense"] is None for h in hits), "没有模型就不该有向量分"
    assert all(h["bm25"] > 0 for h in hits), "命中的片段 BM25 分应大于 0"


def test_degrades_when_model_load_fails():
    """装了包但模型加载失败（下不动 / 内存不够）同样要降级，不能整台服务躺平。"""
    fake = types.ModuleType("sentence_transformers")

    def boom(*a, **k):
        raise RuntimeError("CUDA out of memory (simulated)")

    fake.SentenceTransformer = boom
    sys.modules["sentence_transformers"] = fake
    try:
        _reset_model_cache()
        s = Searcher([paths.DEFAULT_BOOK])
    finally:
        sys.modules.pop("sentence_transformers", None)

    assert s.model is None
    assert s.mode == "bm25"
    assert "RuntimeError" in s.model_note, s.model_note
    assert s.search("叶轮 水力设计", 2), "加载失败也不能影响 BM25 检索"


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
