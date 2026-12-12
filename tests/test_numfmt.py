#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file test_numfmt.py
@brief Tests of the number format helper (pcbthermal.numfmt): plain decimal in a window, engineering notation outside it.
"""

import math

import pytest

from pcbthermal import numfmt
from pcbthermal.numfmt import eng, num


@pytest.mark.parametrize("value, text", [
    (0.0, "0"), (-0.0, "0"), (1e-12, "1.00E-12"), (12e-12, "12.00E-12"), (1.5e-9, "1.50E-9"), (120e-6, "120.00E-6"),
    (10.03e-3, "10.03E-3"), (10e-3, "10.00E-3"), (10e-6, "10.00E-6"), (10.04e3, "10.04E3"), (120.5e6, "120.50E6"),
    (999.9e-6, "999.90E-6"), (1e3, "1.00E3"), (3300.0, "3.30E3"), (1.2345e6, "1.23E6"), (-4.7e-3, "-4.70E-3"), (47.0, "47.00"),
    (999.4, "999.40"), (123456.0, "123.46E3"), (-1e-12, "-1.00E-12"), (0.5, "500.00E-3"), (1e12, "1.00E12"),
])
def test_eng_two_decimals_trailing_zeros_kept(value, text):
    """!
    @brief Engineering notation: exponent a multiple of three, mantissa from 1 to 999.99 with two decimals, zeros kept.
    @param value Number written.
    @param text Expected text.
    """
    assert eng(value) == text


def test_eng_rounding_carries_to_the_next_power_of_three():
    """!
    @brief 999.996E-6 is 1.00E-3, never "1000.00E-6"; more decimals keep it.
    """
    assert eng(999.996e-6) == "1.00E-3"
    assert eng(999.996e-6, 4) == "999.9960E-6"
    assert eng(999.996) == "1.00E3"
    assert eng(-999.996e-6) == "-1.00E-3"
    assert eng(999.994e-6) == "999.99E-6"


def test_eng_sign_and_special_values():
    """!
    @brief Explicit sign on request, and the non-finite values.
    """
    assert eng(1.5e-9, sign=True) == "+1.50E-9" and eng(-1.5e-9, sign=True) == "-1.50E-9" and eng(0.0, sign=True) == "+0"
    assert eng(math.nan) == "nan" and eng(math.inf) == "inf" and eng(-math.inf) == "-inf"


@pytest.mark.parametrize("value", [1e-12, 1.5e-9, 120e-6, 3.3e3, 1.2345e6, 47.0, -4.7e-3, 999.4, 5e-7, 1e-3, 1e-6, 1e9])
def test_eng_value_is_kept(value):
    """!
    @brief The text read back as a number equals the value to the decimals written.
    @param value Number written.
    """
    assert float(eng(value, 6)) == pytest.approx(value, rel=1e-5)


def test_the_plain_window_has_named_limits():
    """!
    @brief The window is 0.01 up to but not including 10000, held in two constants.
    """
    assert numfmt.PLAIN_MIN == 0.01 and numfmt.PLAIN_MAX == 10000.0


@pytest.mark.parametrize("value, text", [
    (0.9, "0.9"), (0.5, "0.5"), (25.3, "25.3"), (1234.5, "1234.5"), (0.45, "0.45"), (0.01, "0.01"), (9999.5, "9999.5"), (0.0, "0"),
    (-25.3, "-25.3"), (100000.0 / 10, "10.00E3"), (10000.0, "10.00E3"), (0.00999, "9.99E-3"), (1e-12, "1.00E-12"), (2.44e6, "2.44E6"),
    (1e-3, "1.00E-3"),
])
def test_num_plain_inside_the_window_and_engineering_outside(value, text):
    """!
    @brief Plain decimal for 0.01 <= |x| < 10000, engineering notation elsewhere, zero as "0".
    @param value Number written.
    @param text Expected text.
    """
    assert num(value) == text


def test_num_digits_sign_and_edge_of_the_window():
    """!
    @brief Significant digits of the plain part, explicit sign, and a rounding that reaches the top of the window.
    """
    assert num(12.3456, 3) == "12.3" and num(1234.7, 3) == "1235" and num(0.45, sign=True) == "+0.45" and num(-0.45, sign=True) == "-0.45"
    assert num(9999.96, 3) == "10.00E3"
    assert num(1.5e-9, sign=True) == "+1.50E-9" and num(0.0, sign=True) == "+0" and num(math.inf) == "inf" and num(math.nan) == "nan"


def test_balance_column_of_the_summary_is_a_percentage_with_a_floor():
    """!
    @brief The Markdown summary shows the power balance as a percentage with a floor ("0.00 %", never round-off noise such as +111.10E-15); the raw value is kept in the table rows.
    """
    from pcbthermal.api import SolverOptions, balance_text, simulate
    from pcbthermal.examples import example_board
    res = simulate(example_board(), SolverOptions(models=("fvm",), cell_mm=2.0))
    lines = res.to_markdown().split("\n")
    head = [ln for ln in lines if ln.startswith("| Model")][0].split("|")
    row = [ln for ln in lines if ln.startswith("| FVM")][0].split("|")
    balance = row[[h.strip() for h in head].index("Balance")].strip()
    assert balance.endswith(" %") and "E" not in balance
    assert balance == "0.00 %" or abs(float(balance[:-2])) >= 0.005                      # a floor: nothing between zero and 0.005 %
    assert balance_text(1.1e-13) == "0.00 %" and balance_text(-3.6e-11) == "0.00 %" and balance_text(0.0031) == "+0.31 %" and balance_text(-0.0125) == "-1.25 %"
    assert res.table()[0]["energy_balance"] == res.results["fvm"].balance_error          # the raw value stays in the rows (and in summary.json)


def test_eng_of_a_subnormal_number():
    """!
    @brief The smallest numbers of a double are written, not divided by zero (10.0 ** -324 is 0).
    """
    assert eng(5e-324) == "4.94E-324" and eng(1e-310) == "100.00E-312" and eng(-2.2e-308) == "-22.00E-309"


@pytest.mark.parametrize("lo,hi", [(85.300, 85.320), (25.0, 25.0004), (1000.0, 1000.02), (100000.0, 100000.5), (20.0, 80.0)])
def test_tick_labels_of_a_narrow_range_differ(lo, hi):
    """!
    @brief Every tick of an axis gets its own label, also on a range that four significant digits cannot tell apart.
    @param lo Lowest value plotted.
    @param hi Highest value plotted.
    @note Regression: a range of 85.300 to 85.320 gave "85.3" on four ticks and 25.0000 to 25.0004 "25" on every tick.
    """
    from pcbthermal import plots
    fig = plots.new_figure()
    ax = fig.add_subplot(111)
    ax.plot([0, 1], [lo, hi])
    plots.engineering_ticks(fig)
    fig.canvas.draw()
    labels = [t.get_text() for t in ax.get_yticklabels()]
    assert len(set(labels)) == len(labels) and all("e" not in t for t in labels)


def test_signed_fixed_never_prints_a_negative_zero():
    """!
    @brief A difference that rounds to zero prints "+0.000", not "-0.000" (review of the surface read-out: the part rows printed '-0.000 K').
    """
    from pcbthermal.numfmt import signed_fixed
    assert signed_fixed(-1e-5) == "+0.000" and signed_fixed(-0.0) == "+0.000" and signed_fixed(-0.0004) == "+0.000"
    assert signed_fixed(-0.0006) == "-0.001" and signed_fixed(0.0031) == "+0.003" and signed_fixed(-1.25, 2) == "-1.25"
    assert signed_fixed(-1e-4, 2) == "+0.00"
