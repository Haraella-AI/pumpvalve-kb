# -*- coding: utf-8 -*-
"""数据与代码的版本指纹。

为什么需要它：本机部署时，A 装了新数据、B 没装，两人问同一个问题，回答都带页码，
数字却不同，而**谁都不知道自己拿的是旧版**。把版本随每次计算返回，漂移才会被看见。

数据版本用**内容哈希**而不是时间戳——同样的数据在任何机器上算出同一个值，
时间戳做不到这一点。发布包里若带 manifest.json（含 data_version），优先用它。
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache

from server.common import paths

# 服务版本号：只在这里定义，MCP 握手与 kb_version 共用
SERVICE_VERSION = "2.2.0"


def _feed(h, p) -> None:
    """把文件内容与名字喂进哈希；路径参与命名，避免两个同名文件互换位置后哈希不变。

    行尾先归一成 LF：同一份仓库在 Windows（CRLF）与 Linux（LF）上必须算出同一个
    ``kb_version``，否则“数据是否一致”会被行尾差异污染。
    """
    try:
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    except OSError:
        return
    h.update(p.name.encode("utf-8"))


def _inputs(book: str):
    """决定“答案会变”的东西：语料、本书的引擎与数据、书目元数据。

    计算资产按书存放（compute/<slug>/），引擎代码也在其中，因此一本书的公式、
    系数表或引擎改动，只改这本书的 data_version，别的书不受牵连。
    """
    yield paths.book_dir(book) / "book.yaml"
    yield paths.pages_path(book)
    yield paths.chunks_path(book)
    yield paths.sections_path(book)
    yield paths.figures_index_path(book)
    compute = paths.COMPUTE_DIR / book
    for p in sorted(compute.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            yield p


def _content_hash(book: str) -> str:
    h = hashlib.sha256()
    for p in _inputs(book):
        _feed(h, p)
    return h.hexdigest()


@lru_cache(maxsize=8)
def data_version(book: str | None = None) -> str:
    """形如 ``d-1a2b3c4d5e``；manifest 优先，否则现算（约 30 ms，进程内只算一次）。"""
    slug = book or paths.DEFAULT_BOOK

    manifest = paths.index_dir(slug) / "manifest.json"
    if manifest.exists():
        try:
            v = json.loads(manifest.read_text(encoding="utf-8")).get("data_version")
            if v:
                return str(v)
        except (OSError, ValueError):
            pass

    return "d-" + _content_hash(slug)[:10]


def kb_version(book: str | None = None) -> str:
    """``1.9.0+d-1a2b3c4d5e``：代码版本 + 数据版本，一眼能比。"""
    return f"{SERVICE_VERSION}+{data_version(book)}"
