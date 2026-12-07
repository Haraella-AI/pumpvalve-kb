# -*- coding: utf-8 -*-
"""快速自检：不需要向量模型，秒级完成，适合每次提交跑。

覆盖三件事：
  1. 54 张系数表的 256 条断言（含不变量：单调性、区间不重叠）
  2. 94 个公式的 159 条印刷值回归
  3. 轻装检索能返回结果，且父节上下文接得上

    python tests/test_compute.py
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from compute import formulas, tables  # noqa: E402
from server.common.search import Searcher  # noqa: E402


def test_tables():
    assert len(tables.TABLES) == 54
    assert tables.selftest(verbose=False) == 0


def test_formulas():
    assert len(formulas.REGISTRY) == 94
    assert formulas.selftest(verbose=False) == 0


def test_search_light():
    s = Searcher(light=True)
    assert s.mode == "bm25"
    hits = s.search("离心泵汽蚀余量怎么计算", 3)
    assert len(hits) == 3
    assert all(h["chunk"]["book_page"] for h in hits)
    assert hits[0]["parent_text"], "父节上下文为空"


def test_criteria():
    assert formulas.calculate("seal_pv_check", p_mpa=0.48, v_mps=9.6, pair="SiC-石墨")["verdict"] == "合格"


def test_kb_version():
    from server.common import version

    v = version.kb_version()
    assert v.startswith(version.SERVICE_VERSION + "+d-"), v
    assert v == version.kb_version(), "同进程内应缓存"
    assert len(version.data_version()) == 12, "d- + 10 位十六进制"


def test_model_path_resolution():
    """index_meta 里可能是模型 ID、失效路径或另一台机器的绝对路径。"""
    from server.common import paths

    assert paths._resolve_model("BAAI/bge-m3") == "BAAI/bge-m3"
    assert paths._resolve_model("Qwen/Qwen3-Embedding-0.6B") == "Qwen/Qwen3-Embedding-0.6B"
    assert paths._resolve_model(r"D:\old\machine\model") is None
    assert paths._resolve_model("/nonexistent/model") is None
    assert paths._resolve_model(None) is None
    assert paths._resolve_model("") is None

    # 仓库里放了本地模型时，模型 ID 应解析到 data/models/<name>
    local = paths.models_dir() / "bge-m3"
    if local.exists():
        assert paths._prefer_local("BAAI/bge-m3") == str(local)
        assert paths.model_path() == str(local), paths.model_path()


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
