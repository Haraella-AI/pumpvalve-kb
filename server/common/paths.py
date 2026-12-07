# -*- coding: utf-8 -*-
"""仓库内所有路径的唯一出口。

任何模块都不许再出现 ``D:\\...`` 或 ``../kb``：路径全部从这里取，
换机器、换书目、改目录结构时只改这一个文件。
"""
from __future__ import annotations

import os
from pathlib import Path

# server/common/paths.py -> server/common -> server -> 仓库根
REPO_ROOT = Path(__file__).resolve().parents[2]

BOOKS_DIR = REPO_ROOT / "books"
DATA_DIR = REPO_ROOT / "data"
COMPUTE_DIR = REPO_ROOT / "compute"

# 默认书目；将来多书时由调用方显式传 book=
DEFAULT_BOOK = os.environ.get("PUMP_KB_BOOK", "modern-pump-design")


def book_dir(book: str = DEFAULT_BOOK) -> Path:
    return BOOKS_DIR / book


def pages_path(book: str = DEFAULT_BOOK) -> Path:
    return book_dir(book) / "pages" / "pages.jsonl"


def sections_path(book: str = DEFAULT_BOOK) -> Path:
    return book_dir(book) / "sections" / "sections.jsonl"


def chunks_path(book: str = DEFAULT_BOOK) -> Path:
    return book_dir(book) / "chunks" / "chunks.jsonl"


def figures_path(book: str = DEFAULT_BOOK) -> Path:
    return book_dir(book) / "figures"


def figures_index_path(book: str = DEFAULT_BOOK) -> Path:
    return figures_path(book) / "figures.jsonl"


def index_dir(book: str | None = None) -> Path:
    """构建产物（embeddings / bm25 / index_meta），不进版本库。

    多书时按书分目录：data/index/<slug>/；只有一本书时用 data/index/。
    """
    base = DATA_DIR / "index"
    if book:
        per_book = base / book
        if per_book.exists():
            return per_book
    return base


def model_path() -> str | None:
    """向量模型位置：环境变量优先，其次 index_meta.json，最后交给 HF 缓存。

    存的是绝对路径时先确认它还在——换机器后旧路径会失效，
    与其让 SentenceTransformer 抛错再退回 BM25，不如直接返回 None 走 HF 模型名。
    """
    env = os.environ.get("PUMP_KB_MODEL")
    if env:
        return env

    import json

    meta = index_dir() / "index_meta.json"
    if meta.exists():
        try:
            p = json.loads(meta.read_text(encoding="utf-8")).get("model")
        except (OSError, ValueError):
            return None
        if p and (not os.path.isabs(p) or os.path.exists(p)):
            return p
    return None


def has_index() -> bool:
    d = index_dir()
    return (d / "embeddings.npy").exists() and (d / "bm25.pkl").exists()
