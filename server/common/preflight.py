# -*- coding: utf-8 -*-
"""启动自检：缺什么、缺了该跑哪条命令。

只依赖标准库——它要能在“什么都没装”的环境里跑起来，才有资格报错。
server 启动时调用 check()：有 error 就打人话并退出，而不是抛 ImportError 堆栈。
"""
from __future__ import annotations

import importlib
import json
from dataclasses import dataclass
from pathlib import Path

from server.common import paths

# (模块, 用途, 属于哪一档)
REQUIRED = [
    ("mcp", "MCP 协议", "light"),
    ("numpy", "索引与向量", "light"),
    ("jieba", "中文分词", "light"),
    ("rank_bm25", "词法检索", "light"),
    ("yaml", "book.yaml 解析", "light"),
]
OPTIONAL = [
    ("sentence_transformers", "语义检索（全装才需要，缺了自动退回 BM25）", "full"),
]

TIER_CMD = {
    "light": "scripts/bootstrap.ps1 -Tier light   （Linux: bash scripts/bootstrap.sh light）",
    "full": "scripts/bootstrap.ps1 -Tier full",
    "pipeline": "scripts/bootstrap.ps1 -Tier pipeline",
}


@dataclass
class Item:
    level: str      # ok / warn / error
    name: str
    detail: str
    hint: str = ""


def _mod(name: str) -> str | None:
    try:
        m = importlib.import_module(name)
        return getattr(m, "__version__", "")
    except Exception:  # noqa: BLE001
        return None


def check(book: str | None = None) -> list[Item]:
    slug = book or paths.DEFAULT_BOOK
    items: list[Item] = []

    for name, why, tier in REQUIRED:
        v = _mod(name)
        items.append(Item("ok", name, v or "已安装") if v is not None
                     else Item("error", name, f"缺失（{why}）", TIER_CMD[tier]))

    for name, why, tier in OPTIONAL:
        v = _mod(name)
        items.append(Item("ok", name, v or "已安装") if v is not None
                     else Item("warn", name, f"未安装（{why}）", TIER_CMD[tier]))

    # 书目（依赖 PyYAML；缺了就在这里停下，但上面的包检查已经给出原因）
    try:
        from server.common import catalog  # noqa: PLC0415

        b = catalog.get(slug)
    except Exception as e:  # noqa: BLE001
        items.append(Item("error", f"book:{slug}", str(e), "检查 books/<slug>/book.yaml 与 PyYAML"))
        return items
    items.append(Item("ok", f"book:{slug}", f"{b.title} · {b.domains} → {b.applies_to}"))

    # 语料
    for label, p in (("pages", paths.pages_path(slug)),
                     ("sections", paths.sections_path(slug)),
                     ("chunks", paths.chunks_path(slug)),
                     ("figures", paths.figures_index_path(slug))):
        if p.exists() and p.stat().st_size > 0:
            if p.suffix == ".jsonl":
                with p.open(encoding="utf-8") as f:
                    n = sum(1 for _ in f)
            else:
                n = 1
            items.append(Item("ok", label, f"{n} 行 · {_rel(p)}"))
        else:
            items.append(Item("error", label, f"缺失 {_rel(p)}", "跑 pipeline：python -m pipeline.run"))

    # 索引
    idx = paths.index_dir(slug)
    for label, fn in (("bm25", "bm25.pkl"), ("embeddings", "embeddings.npy")):
        p = idx / fn
        if p.exists() and p.stat().st_size > 0:
            items.append(Item("ok", f"index:{label}", f"{p.stat().st_size / 1e6:.1f} MB · {_rel(idx)}"))
        elif label == "bm25":
            items.append(Item("error", "index:bm25", "缺失", "python -m pipeline.run --stages index --bm25-only"))
        else:
            items.append(Item("warn", "index:embeddings", "缺失，检索退回 BM25",
                              "python -m pipeline.run --stages index"))

    # 索引归属：分书目录里的 index_meta 必须指回本书，防止旧布局串书
    meta = idx / "index_meta.json"
    if meta.exists():
        try:
            owner = json.loads(meta.read_text(encoding="utf-8")).get("book")
        except (OSError, ValueError):
            owner = None
        if owner and owner != slug:
            items.append(Item("error", "index:book", f"索引属于 {owner!r}，不是 {slug!r}",
                              "重建该书的索引：python -m pipeline.run --stages index --bm25-only"))
        else:
            items.append(Item("ok", "index:book", f"{owner or slug}"))

    # 其余书目：只报 warn。search_book 会跳过坏书，不必让整个服务起不来；
    # 但启动时就该让人看见，而不是等用户提问时才发现某本书没被检索。
    try:
        others = [b for b in catalog.select(applies_to="pump") if b.slug != slug]
    except Exception:  # noqa: BLE001
        others = []
    for b in others:
        idx_b = paths.index_dir(b.slug)
        missing = [str(p.name) for p in (paths.chunks_path(b.slug), idx_b / "bm25.pkl")
                   if not p.exists()]
        if missing:
            items.append(Item("warn", f"index:{b.slug}",
                              f"缺 {', '.join(missing)}，检索会跳过本书",
                              "python -m pipeline.run --stages index --bm25-only"))
        else:
            items.append(Item("ok", f"index:{b.slug}", "可用"))

    # 向量模型：轻装可没有，全装没有就会静默降级成 BM25——所以要显式报出来
    try:
        import os  # noqa: PLC0415

        mp = paths.model_path(slug)
        if mp and os.path.exists(mp):
            items.append(Item("ok", "model", f"{Path(mp).name} · {_rel(Path(mp))}"))
        elif mp:
            items.append(Item("warn", "model", f"未缓存：{mp}",
                              "全装首次检索会下载，或把模型放进 data/models/"))
        else:
            items.append(Item("warn", "model", "未找到向量模型",
                              "轻装可忽略；全装需 data/models/bge-m3 或 PUMP_KB_MODEL"))
    except Exception as e:  # noqa: BLE001
        items.append(Item("warn", "model", str(e), "不影响 BM25 检索与计算"))

    # 计算资产（每本书一个引擎；这里报本书的表/公式条数）
    try:
        import compute as KB  # noqa: PLC0415

        if slug in KB.ENGINES:
            eng = KB.ENGINES[slug]
            items.append(Item("ok", "compute:tables", f"{len(eng.tables)} 张（本书）"))
            items.append(Item("ok", "compute:formulas", f"{len(eng.formulas)} 条（本书）"))
        else:
            items.append(Item("error", "compute:book", f"{slug} 没有可用的计算引擎",
                              "检查 compute/<slug>/（books/ 与 compute/ 目录名要一致）"))
        for bad, why in KB.UNAVAILABLE.items():
            items.append(Item("warn", f"compute:{bad}", f"装载失败：{why}",
                              "修正或删除该目录；其余书不受影响"))
    except Exception as e:  # noqa: BLE001
        items.append(Item("error", "compute", str(e), "检查 compute/ 是否完整"))

    # 版本指纹：两组数字不同 = 两台机器的答案可能不同
    try:
        from server.common import version  # noqa: PLC0415

        items.append(Item("ok", "kb_version", version.kb_version(slug)))
    except Exception as e:  # noqa: BLE001
        items.append(Item("warn", "kb_version", str(e), "版本指纹不可用，不影响计算"))

    return items


def _rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(paths.REPO_ROOT))
    except ValueError:
        return str(p)


def fatal(items: list[Item]) -> bool:
    return any(i.level == "error" for i in items)


def render(items: list[Item]) -> str:
    mark = {"ok": "  OK  ", "warn": " WARN ", "error": " FAIL "}
    width = max((len(i.name) for i in items), default=10)
    out = []
    for i in items:
        out.append(f"{mark[i.level]} {i.name:<{width}}  {i.detail}")
        if i.hint and i.level != "ok":
            out.append(f"       -> {i.hint}")
    return "\n".join(out)
