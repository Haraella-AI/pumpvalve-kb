# -*- coding: utf-8 -*-
"""语料清洗规则的单测：公式定界符只包一层、v/ν 按页修正。

    python tests/test_textfix.py
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from pipeline.textfix import (  # noqa: E402
    extract, fix_other_symbols, fix_symbols, fix_velocity_nu,
)


def test_inline_with_dollars_not_wrapped():
    node = {"type": "equation_inline", "content": "最大过盈应力 $a$ 温差应力 $b$"}
    assert extract(node) == "最大过盈应力 $a$ 温差应力 $b$"


def test_inline_without_dollars_wrapped():
    assert extract({"type": "equation_inline", "content": "a=1"}) == "$a=1$"


def test_equation_with_dollars_not_wrapped():
    assert extract({"type": "equation", "content": "$$x=1$$"}) == "$$x=1$$"


def test_equation_without_dollars_wrapped():
    assert extract({"type": "equation", "content": "x=1"}) == "$$x=1$$"


def test_velocity_nu_fixed_on_ch13_pages():
    assert fix_velocity_nu(r"\frac{\nu^2}{2g}", 7) == r"\frac{v^2}{2g}"


def test_velocity_nu_fixed_on_ch1_pages():
    text = r"\boldsymbol{\nu}_2 - \boldsymbol{\nu}_1"
    assert fix_velocity_nu(text, 9) == r"\boldsymbol{v}_2 - \boldsymbol{v}_1"


def test_velocity_nu_fixed_on_page11_continuation():
    assert fix_velocity_nu(r"\nu = \frac{v_{\infty}}{\delta^{2}}", 11) == \
        r"v = \frac{v_{\infty}}{\delta^{2}}"


def test_p54_mixed_keeps_one_viscosity():
    text = r"\frac{\nu}{\nu L} = 1/Re,\quad \nu^2"
    got = fix_velocity_nu(text, 54)
    assert r"\frac { \nu } { v L }" in got
    assert r"v ^ 2" not in got  # 原字符串是 \nu^2，替换后应为 v^2 无空格
    assert r"v^2" in got


def test_later_velocity_pages_fixed():
    assert fix_velocity_nu(r"\boldsymbol{\nu}_u R", 277) == r"\boldsymbol{v}_u R"
    assert fix_velocity_nu(r"\nu_{m2}", 252) == r"v_{m2}"


def test_upsilon_and_eta_nu():
    assert fix_other_symbols(r"\upsilon_{u2}") == r"v_{u2}"
    assert fix_other_symbols("\u03c5") == "v"
    assert fix_other_symbols(r"\eta _ { \nu }") == r"\eta _ { v }"
    assert fix_other_symbols(r"\eta_{v}") == r"\eta_{v}"


def test_p833_viscosity_ratio_adds_prime():
    assert fix_symbols(r"(\frac{\nu}{\nu})^{-0.07}", 833) == r"(\frac{\nu'}{\nu})^{-0.07}"


def test_fix_symbols_combines():
    text = r"\boldsymbol{\nu}_2 \upsilon_{u2} \eta _ { \nu }"
    assert fix_symbols(text, 277) == r"\boldsymbol{v}_2 v_{u2} \eta _ { v }"


def test_re_denominator_kept_on_p10():
    text = r"$R e = { \frac { v D } { \nu } }$ 同时 $\nu = \nu \infty$"
    got = fix_velocity_nu(text, 10)
    assert r"\frac { v D } { \nu }" in got
    assert r"v = v \infty" in got


def test_viscosity_pages_untouched():
    assert fix_velocity_nu(r"\nu = \mu/\rho", 1) == r"\nu = \mu/\rho"
    assert fix_velocity_nu(r"\mu = \nu = 0", 4) == r"\mu = \nu = 0"


def test_idempotent():
    once = fix_velocity_nu(r"\nu^2", 7)
    assert fix_velocity_nu(once, 7) == once


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"  FAIL {name}: {e}")
    print(f"\n{'通过' if not failed else str(failed) + ' 项失败'}")
    sys.exit(1 if failed else 0)
