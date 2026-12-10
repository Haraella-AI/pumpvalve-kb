# -*- coding: utf-8 -*-
"""跨书歧义。

一本书的引擎只认自己的 id，所以引擎内部不会歧义；歧义只出现在派发层：
两本书都声明了同一个表号或公式 id，而调用方没指定 book。
"""
from __future__ import annotations


class Ambiguous(Exception):
    """同一标识在多本书里都有，必须由调用方指定 book。"""

    def __init__(self, kind: str, name: str, candidates: list):
        self.kind = kind            # "表" / "公式"
        self.name = name
        self.candidates = list(candidates)
        super().__init__(f"{kind} {name} 在多本书里都有：{', '.join(self.candidates)}")
