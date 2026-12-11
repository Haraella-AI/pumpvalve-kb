# -*- coding: utf-8 -*-
"""公式注册与装载（通用，不含任何一本书的数据）。

一个 ``FormulaRegistry`` 对应一本书：装载该书 ``formulas/`` 下的全部模块，
只登记该书的 id。模块里可以写 ``@formula(...)`` 装饰器，也可以导出 ``FUNCS``
列表；两种写法都在下面同一处登记。

公式内部要查表时用本包的 :func:`lookup`，它会落到"当前正在计算的那本书"的
表上（由 :func:`use_engine` 置位），所以公式源码不用写书名字。
"""
from __future__ import annotations

import contextlib
import contextvars
import glob
import importlib.util
import os
from dataclasses import dataclass, field
from typing import Callable

from .tables import tracing


@dataclass(frozen=True)
class Formula:
    id: str
    name: str
    chapter: str
    book_page: int
    latex: str
    ret_unit: str
    validity: str = ""
    note: str = ""
    fn: Callable | None = None
    examples: tuple = field(default_factory=tuple)
    book: str = ""            # 由所属引擎填写，公式源码里不写


# 当前装配中的注册表与"正在计算"的引擎
_CURRENT: contextvars.ContextVar = contextvars.ContextVar("pump_kb_registry", default=None)
_ENGINE: contextvars.ContextVar = contextvars.ContextVar("pump_kb_engine", default=None)


@contextlib.contextmanager
def use_engine(engine):
    """在此上下文内，公式里的 lookup 落到 engine 所属的书。"""
    token = _ENGINE.set(engine)
    try:
        yield engine
    finally:
        _ENGINE.reset(token)


def current_engine():
    return _ENGINE.get()


def formula(**meta):
    """注册一个公式；装载期间 _CURRENT 决定它进哪本书的注册表。"""
    def deco(fn):
        reg = _CURRENT.get()
        if reg is None:
            raise RuntimeError(f"公式 {meta.get('id')} 不在装载上下文中："
                               "只应在 compute/<book>/formulas/ 里定义")
        reg.add(Formula(book=reg.book, fn=fn, **meta))
        return fn

    return deco


class FormulaRegistry:
    """一本书的公式集合。"""

    def __init__(self, book: str):
        self.book = book
        self._f: dict = {}

    def __len__(self) -> int:
        return len(self._f)

    def __contains__(self, fid) -> bool:
        return fid in self._f

    def get(self, fid: str) -> "Formula":
        if fid not in self._f:
            raise KeyError(f"未知公式 {fid}")
        return self._f[fid]

    def values(self) -> list:
        return list(self._f.values())

    def items(self):
        return self._f.items()

    def add(self, f: "Formula") -> None:
        if f.id in self._f:
            raise ValueError(f"{self.book} 内重复公式 id：{f.id}")
        self._f[f.id] = f

    # ---------------------------------------------------------------- 装载
    def load_dir(self, path: str) -> int:
        """装载目录下所有 ``*.py``（含子目录），返回登记条数。

        装饰器式模块在导入时经 :func:`formula` 登记；列表式模块导出 ``FUNCS``，
        在这里逐条登记。两种都支持，便于一个分片一个作者。
        """
        n = 0
        token = _CURRENT.set(self)
        try:
            for path_ in sorted(glob.glob(os.path.join(path, '**', '*.py'), recursive=True)):
                name = os.path.basename(path_)
                if name.startswith('_') or '__pycache__' in path_:
                    continue
                spec = importlib.util.spec_from_file_location(
                    'fx_%s_%s' % (self.book.replace('-', '_'), name[:-3]), path_)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                for d in getattr(mod, 'FUNCS', []):
                    self.add(Formula(book=self.book, **d))
                    n += 1
        finally:
            _CURRENT.reset(token)
        return n

    # ---------------------------------------------------------------- 计算
    def calculate(self, formula_id: str, engine=None, **params) -> dict:
        """调用一个公式，返回数值 + 出处 + 内部查表轨迹。

        lookups 是公式内部自己查表得到的系数（如 motor_power 的 k、ηt）。
        这些系数没有出现在入参里，但结果依赖它们——必须一并返回，
        否则调用方只能凭记忆引用，等于把一个可核实的数变成了猜测。
        """
        f = self.get(formula_id)
        trace: list = []
        with tracing() as trace, use_engine(engine):
            value = f.fn(**params)
        extra = {}
        if isinstance(value, dict):
            # 判据型公式返回 {value, verdict, allow_*, ...}，除 value/unit 外全部并入结果
            extra = {k: v for k, v in value.items() if k not in ("value", "unit")}
            value = value.get("value")
        out = {
            "formula_id": f.id,
            "book": f.book,
            "name": f.name,
            "value": value,
            "unit": f.ret_unit,
            "book_page": f.book_page,
            "latex": f.latex,
            "validity": f.validity,
            # 书上算例的代人数与易错点：算完给一份，调用方才能核对自己的口径
            "note": f.note,
            "inputs": params,
            "lookups": trace,
        }
        out.update(extra)
        return out
