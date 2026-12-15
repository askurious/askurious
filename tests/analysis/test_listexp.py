"""Estimators of the list experiment (app/listexp.py; E1 stage 2, 2026-12-15). Expected values are worked out by hand
from the formulas of Welch (1947) and Blair and Imai (2012, section 3.1); quantiles and tail probabilities of t and
the normal distribution as R gives them (qt, pt, pnorm), not taken from the code under test."""
import math

import pytest

from app import listexp

TREATED = [2, 3, 1, 2, 4, 3, 2, 3]
CONTROL = [1, 2, 2, 1, 3, 2, 1]


def test_t_quantile_and_tail_as_r():
    for df, q in ((10, 2.228139), (13, 2.160369), (30, 2.042272)):  # R: qt(0.975, df)
        assert listexp.t_quantile(0.975, df) == pytest.approx(q, abs=1e-6)
    assert listexp.t_upper(2.160369, 13) == pytest.approx(0.025, abs=1e-7)  # R: pt(2.160369, 13, lower = FALSE)


def test_difference_of_means_with_welch():
    # means 2.5 and 12/7; variances 6/7 and 4/7; SE = √(6/7/8 + 4/7/7) = .4344830
    est = listexp.estimate(TREATED, CONTROL)
    assert est["n_treated"] == 8 and est["n_control"] == 7
    assert est["raw"] == pytest.approx(2.5 - 12 / 7) and est["pi"] == pytest.approx(0.7857143, abs=1e-7)
    assert est["se"] == pytest.approx(0.4344830, abs=1e-7)
    # Welch–Satterthwaite: (a + b)² / (a² / 7 + b² / 6) with a = 6/56, b = 4/49
    assert est["df"] == pytest.approx(12.955836, abs=1e-6)
    q = listexp.t_quantile(0.975, est["df"])
    assert 2.160369 < q < 2.228139  # between qt(.975, 13) and qt(.975, 10)
    assert 0.7857143 - q * 0.4344830 < 0 and est["low"] == 0.0 and est["high"] == 1.0  # both ends clipped to 0 … 1
    assert est["t"] == pytest.approx(0.7857143 / 0.4344830, abs=1e-6) and 0.05 < est["p"] < 0.1


def test_weights_give_kish_effective_n():
    # control 0, 0, 1, 1 with weights 1, 1, 1, 3: mean 4/6, n_eff = 36 / 12 = 3
    est = listexp.estimate([1, 1, 1], [0, 0, 1, 1], None, [1, 1, 1, 3])
    assert est["mean_control"] == pytest.approx(4 / 6) and est["raw"] == pytest.approx(1 - 4 / 6)
    # weighted variance (2 · 4/9 + 4 · 1/9) / 6 = 2/9, times n_eff / (n_eff − 1) = 1/3; SE² = 1/3 / 3 (treated: 0)
    assert est["se"] == pytest.approx(1 / 3)
    assert listexp.estimate([1], CONTROL) is None


def test_design_effect_of_blair_and_imai():
    # J = 2: control 0, 1, 2, 2 and treated 0, 0, 1, 3, each 25 times. F0 = .25, .5, 1; F1 = .5, .75, .75, 1:
    # π(0, 1) = π(1, 1) = −.25 with SE √((.1875 + .25) / 100); z = −3.7796447, pnorm(z) = 7.853e−05, times 6 tests
    control, treated = [0, 1, 2, 2] * 25, [0, 0, 1, 3] * 25
    test = listexp.design_effect(treated, control, 2)
    assert test["tests"] == 6 and test["negative"] == 2 and test["warn"]
    assert test["p"] == pytest.approx(6 * 7.8526e-05, rel=1e-3)
    clean = listexp.design_effect([0, 1, 1, 2, 3] * 20, [0, 1, 1, 2, 2] * 20, 2)
    assert clean["negative"] == 0 and not clean["warn"] and clean["p"] == 1.0


def test_floor_and_ceiling_of_the_control_list():
    edges = listexp.edges([0, 3, 3, 1, 2, 3, 2, 1, 1, 2], 3)
    assert edges["floor"] == pytest.approx(0.1) and not edges["warn_floor"]
    assert edges["ceiling"] == pytest.approx(0.3) and edges["warn_ceiling"]


def test_planned_answers():
    # π = .2, σ₀² = .8, margin .1: per half 1.96² (1.6 + .16) / .01 = 676.1, so 677 per half and 1354 in all
    assert listexp.list_n(0.2, 0.8, 0.1) == 1354
    assert listexp.list_n(0.2, 0.8, 0) is None
    assert math.isclose(listexp.difference({"raw": 0.3, "se": 0.1}, {"raw": 0.1, "se": 0.0})["z"], 2.0)
