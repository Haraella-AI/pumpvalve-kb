# -*- coding: utf-8 -*-
"""一本书的引擎：表集 + 公式集 + 断言 + 本书专属组合函数。

``Engine`` 是通用外壳，书目录在 ``__init__.py`` 里组装它：

    engine = Engine(slug, TableSet.from_json(...), FormulaRegistry(slug), book_dir)
    engine.formulas.load_dir(os.path.join(book_dir, 'formulas'))
    engine.efficiency = my_efficiency

书专属的东西（如把表8-3 与表8-6 串起来的 ``efficiency``）挂在实例上，
不进 kernel。
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass

from . import checks as _checks
from .errors import Ambiguous  # noqa: F401  便于书目录 re-export
from .formula import FormulaRegistry, use_engine
from .tables import TableSet


@dataclass
class Engine:
    slug: str
    tables: TableSet
    formulas: FormulaRegistry
    book_dir: str = ""
    checks: dict = None          # 由书目录在装配后填入（load_checks）
    efficiency: object = None    # 书专属组合函数 (q_m3h, ns, kind) -> dict

    def __post_init__(self):
        self.checks = self.checks or {"lookup": [], "efficiency": []}

    # ---------------------------------------------------------------- 查询
    def calculate(self, formula_id: str, **params) -> dict:
        return self.formulas.calculate(formula_id, engine=self, **params)

    def lookup(self, table_id: str, key, column=None) -> dict:
        return self.tables.lookup(table_id, key, column)

    def formula(self, formula_id: str):
        return self.formulas.get(formula_id)

    def table(self, table_id: str) -> dict:
        return self.tables.get(table_id)

    def signature(self, formula_id: str) -> list:
        """参数签名，带单位：q_m3s、h_m、n_rpm=2950。"""
        fn = self.formulas.get(formula_id).fn
        out = []
        for name, p in inspect.signature(fn).parameters.items():
            out.append(name if p.default is inspect.Parameter.empty
                       else f"{name}={p.default:g}"
                       if isinstance(p.default, (int, float)) else f"{name}={p.default}")
        return out

    # ---------------------------------------------------------------- 列表
    def list_formulas(self) -> list[dict]:
        return [{'id': f.id, 'book': f.book, 'name': f.name, 'chapter': f.chapter,
                 'book_page': f.book_page, 'returns': f.ret_unit, 'note': f.note,
                 'validity': f.validity}
                for f in self.formulas.values()]

    def list_tables(self) -> list[dict]:
        return self.tables.list()

    # ---------------------------------------------------------------- 自检
    def selftest(self, verbose: bool = True) -> tuple:
        """返回 ``(总数, 失败数)``：结构不变量 + 公式断言 + 表断言。"""
        total = fail = 0
        for b in self.tables.invariants():
            fail += 1
            print(f'  FAIL 不变量 {self.slug}:{b}')
        total += len(self.tables)

        t, f = _checks.run_examples(self, verbose)
        total += t
        fail += f

        if not self.checks or not (self.checks.get("lookup") or self.checks.get("efficiency")):
            print(f'  WARN {self.slug} 没有断言（{self.book_dir}/table_checks.json）')
            return total, fail
        t, f = _checks.run(self, verbose)
        return total + t, fail + f
