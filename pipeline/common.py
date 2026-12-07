# -*- coding: utf-8 -*-
"""建库管线的公共件：按书定位输入输出，不写死任何绝对路径。

每个 stage 都接受 ``--book <slug>``，默认取环境变量 ``PUMP_KB_BOOK``，
再退回 ``modern-pump-design``。换书只换参数，不改代码。

    python -m pipeline.parse.build_pages --book modern-pump-design
"""
from __future__ import annotations

import sys
from pathlib import Path

from server.common import catalog, paths


def get(book: str | None = None) -> catalog.Book:
    return catalog.get(book or paths.DEFAULT_BOOK)


def book_from_argv(default: str | None = None) -> catalog.Book:
    """从命令行取 --book；没有就用默认书。"""
    if "--book" in sys.argv:
        i = sys.argv.index("--book")
        if i + 1 < len(sys.argv):
            return get(sys.argv[i + 1])
    return get(default)


def work_dir(book: str | None = None) -> Path:
    """中间产物：可重建、不进版本库。"""
    return paths.DATA_DIR / "work" / get(book).slug


def mineru_dir(book: str | None = None) -> Path:
    return work_dir(book) / "mineru"


def full_json(book: str | None = None) -> Path:
    """MinerU 合并后的全书结构（建库的源头）。"""
    return mineru_dir(book) / "full.json"


def pdf(book: str | None = None) -> Path:
    b = get(book)
    if not b.source_file:
        raise ValueError(f"{b.slug} 的 book.yaml 没写 source.file")
    p = b.path / "source" / b.source_file
    if not p.exists():
        raise FileNotFoundError(f"找不到原书：{p}（应放在 books/{b.slug}/source/）")
    return p


def ensure(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def rel(p: Path) -> str:
    """相对仓库根的路径，日志里用，避免打印一长串绝对路径。"""
    try:
        return str(Path(p).resolve().relative_to(paths.REPO_ROOT))
    except ValueError:
        return str(p)
