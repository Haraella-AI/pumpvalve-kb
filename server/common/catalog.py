# -*- coding: utf-8 -*-
"""书目登记：读 ``books/*/book.yaml``，按学科标签挑书。

为什么要这一层：一本书属于哪些学科（domains）、能被哪些服务用（applies_to），
是**数据自带的属性**，不该散落在 server 的 if/else 里。加第二本书时只改 yaml，
不改代码——这是多书能力真正的入口。

    from server.common import catalog
    catalog.select(applies_to="pump")            # 泵服务能用的书
    catalog.select(domains=["mechanical"])       # 机械相关的书（含泵书，因为泵书也讲了强度与密封）
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from server.common import paths

# 缺一个就不让过：宁可启动时报错，也别默默用目录名猜学科
REQUIRED = ("slug", "title", "domains", "applies_to")


@dataclass(frozen=True)
class Book:
    slug: str
    title: str
    domains: tuple[str, ...]
    applies_to: tuple[str, ...]
    path: Path                    # book.yaml 所在目录
    authors: tuple[str, ...] = ()
    book_id: str = ""             # 写进 chunk_id 的稳定标识（改了就断引用）
    page_offset: int = 0          # 印刷页码 = PDF 页序 − offset（PDF 前置页数）
    source_file: str = ""         # books/<slug>/source/ 下的原文件名
    pages: int = 0                # 全书页数

    def accepts(self, applies_to: str | None) -> bool:
        return applies_to is None or applies_to in self.applies_to

    def matches(self, domains) -> bool:
        """请求的学科里只要有一个命中就算（OR）。"""
        want = normalize(domains)
        return not want or bool(set(want) & set(self.domains))


def normalize(domains) -> tuple[str, ...]:
    """字符串或列表 → 小写去重元组；'a, b' 也能吃。"""
    if domains is None:
        return ()
    if isinstance(domains, str):
        domains = domains.replace("，", ",").replace("、", ",").split(",")
    out = []
    for d in domains:
        d = str(d).strip().lower()
        if d and d not in out:
            out.append(d)
    return tuple(out)


def load_book(book_dir: Path) -> Book:
    meta_file = book_dir / "book.yaml"
    if not meta_file.exists():
        raise ValueError(f"{book_dir} 下缺 book.yaml")
    meta = yaml.safe_load(meta_file.read_text(encoding="utf-8")) or {}

    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        raise ValueError(
            f"{meta_file} 缺字段 {missing}。domains/applies_to 是必填："
            "检索靠它们筛书，缺了就只能靠目录名猜学科。"
        )

    authors = meta.get("authors") or []
    if isinstance(authors, str):
        authors = [authors]

    b = Book(
        slug=str(meta["slug"]).strip(),
        title=str(meta["title"]).strip(),
        domains=normalize(meta["domains"]),
        applies_to=normalize(meta["applies_to"]),
        path=book_dir,
        authors=tuple(str(a) for a in authors),
        book_id=str(meta.get("book_id") or meta["slug"]).strip(),
        page_offset=int(meta.get("page_offset") or 0),
        source_file=str(((meta.get("source") or {}).get("file")) or ""),
        pages=int(meta.get("pages") or 0),
    )
    if b.path.name != b.slug:
        raise ValueError(f"{meta_file}: slug={b.slug!r} 与目录名 {b.path.name!r} 不一致")
    return b


def all_books() -> dict[str, Book]:
    """按目录名排序返回，便于稳定输出。"""
    out = {}
    if not paths.BOOKS_DIR.exists():
        return out
    for d in sorted(paths.BOOKS_DIR.iterdir()):
        if d.is_dir() and (d / "book.yaml").exists():
            b = load_book(d)
            out[b.slug] = b
    return out


def get(slug: str) -> Book:
    books = all_books()
    if slug not in books:
        raise KeyError(f"未登记的书目 {slug!r}，现有：{', '.join(books) or '（空）'}")
    return books[slug]


def select(domains=None, applies_to: str | None = None) -> list[Book]:
    """按学科 + 服务域挑书。

    domains 为空表示不限学科；applies_to=None 表示不限服务。
    没有命中返回空列表——由调用方决定是报错还是退回全部，不在这里替它做主。
    """
    return [b for b in all_books().values()
            if b.matches(domains) and b.accepts(applies_to)]
