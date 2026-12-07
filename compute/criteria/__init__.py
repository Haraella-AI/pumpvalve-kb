# -*- coding: utf-8 -*-
"""判据：查表 + 比较 + 给结论。

判据本质是公式库里的一个特例——返回值不是单个数值，而是
``{value, verdict, allow_*, conclusion}``。实现仍注册在
``compute.formulas.REGISTRY``，这里只暴露给上层按“判据”取用，
避免调用方去翻 90 条公式找那两个函数。
"""
from compute.formulas import seal_pv_check, shaft_safety_check  # noqa: F401

__all__ = ["seal_pv_check", "shaft_safety_check"]
