# -*- coding: utf-8 -*-
"""仓库内所有路径的唯一出口。

任何模块都不许再出现 ``D:\\...`` 或 ``../kb``：路径全部从这里取，
换机器、换书目、改目录结构时只改这一个文件。
"""
from __future__ import annotations

import json
import os
import re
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
    """索引目录（读路径）：分书布局 ``data/index/<slug>/``。

    旧部署可能把单本书的索引平铺在 ``data/index/``。这里只在
    ``index_meta.json`` 的 ``book`` 字段确实等于本书时才沿用它，避免
    “某本书没有自己的目录”被悄悄解释成“读另一本书的索引”。
    写入一律走 :func:`index_write_dir`，永远落在分书目录。
    """
    base = DATA_DIR / "index"
    if not book:
        return base
    per_book = base / book
    if per_book.exists():
        return per_book
    if _index_owner(base) == book:
        return base
    return per_book


def index_write_dir(book: str) -> Path:
    """索引目录（写路径）：永远是 ``data/index/<slug>/``，不会覆盖别的书。"""
    return DATA_DIR / "index" / book


def _index_owner(d: Path) -> str:
    """读 ``index_meta.json`` 的 book 字段；读不出来就返回空串。"""
    try:
        return str(json.loads((d / "index_meta.json").read_text(encoding="utf-8"))
                   .get("book") or "")
    except (OSError, ValueError):
        return ""


def models_dir() -> Path:
    """本地模型缓存：data/models/<name>/，不进版本库、不进镜像。"""
    return DATA_DIR / "models"


def _local_models() -> list[Path]:
    d = models_dir()
    if not d.exists():
        return []
    return sorted(p for p in d.iterdir() if p.is_dir() and (p / "config.json").exists())


def _prefer_local(spec: str) -> str:
    """HuggingFace 模型 ID → 仓库内同名目录（存在才用，否则仍返回 ID 交给 HF）。"""
    if "/" in spec:
        cand = models_dir() / spec.rsplit("/", 1)[-1]
        if (cand / "config.json").exists():
            return str(cand)
    return spec


def _resolve_model(spec: str | None) -> str | None:
    """把 index_meta 里的 model 字段解析成“能直接交给 SentenceTransformer 的值”。

    三种情况：
      - 本地目录存在 → 用这个路径；
      - 像路径但不存在（换机器、或 Windows 路径跑到 Linux 容器里）→ None，交给回退逻辑；
      - 其余当作 HuggingFace 模型 ID（"BAAI/bge-m3" 本身带斜杠，不能一概当路径）。
    """
    if not spec:
        return None
    spec = str(spec).strip()
    if os.path.exists(spec):
        return spec
    if spec.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", spec):
        return None
    return spec


def model_path() -> str | None:
    """向量模型的取值顺序：环境变量 → 书目录里的本地缓存 → HF 缓存。

    index_meta.json 里记的是**模型 ID**（如 BAAI/bge-m3），不是某台机器的路径，
    这样同一份索引在 Windows、Linux、容器里都能用。本地缓存在 data/models/<name>/，
    有就用，没有就交给 HuggingFace 下载到 HF_HOME。
    """
    env = os.environ.get("PUMP_KB_MODEL")
    if env:
        return env

    import json

    spec = None
    meta = index_dir(DEFAULT_BOOK) / "index_meta.json"
    if meta.exists():
        try:
            spec = json.loads(meta.read_text(encoding="utf-8")).get("model")
        except (OSError, ValueError):
            spec = None

    resolved = _resolve_model(spec)
    if resolved:
        if os.path.exists(resolved):
            return resolved
        return _prefer_local(resolved)

    # 索引没记模型、或记的是失效路径：仓库里只有一个模型目录时就用它
    local = _local_models()
    if len(local) == 1:
        return str(local[0])
    return None


def has_index() -> bool:
    d = index_dir(DEFAULT_BOOK)
    return (d / "embeddings.npy").exists() and (d / "bm25.pkl").exists()
