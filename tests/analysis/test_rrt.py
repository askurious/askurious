"""Estimators of the randomized response technique (app/rrt.py; E1 stage 1, 2026-12-15). The expected values are
worked out by hand from the formulas of Yu et al. (2008) and Jann et al. (2012), the p values and χ² points as R
gives them (2 * pnorm(-z), qchisq(0.95, df)), not taken from the code under test."""
import math

import pytest

from app import rrt


def flags(true, false):
    return [True] * true + [False] * false


def test_crosswise_share_standard_error_and_interval():
    # λ = 110/200 = .55, p = .25: π = (.55 + .25 − 1) / (.5 − 1) = .40; Var = .55·.45 / (199·.25)
    est = rrt.crosswise(flags(110, 90), 0.25)
    assert est["n"] == 200 and est["lam"] == pytest.approx(0.55)
    assert est["pi"] == pytest.approx(0.4) and est["raw"] == pytest.approx(0.4)
    assert est["se"] == pytest.approx(0.0705327893, abs=1e-9)
    assert est["low"] == pytest.approx(0.261758, abs=1e-6) and est["high"] == pytest.approx(0.538242, abs=1e-6)
    assert est["outside"] is False


def test_crosswise_outside_zero_to_one_is_clipped_and_named():
    # λ = .80 with p = .25 gives π = (.80 − .75) / −.5 = −.10: shown as 0 with the interval cut there
    est = rrt.crosswise(flags(80, 20), 0.25)
    assert est["raw"] == pytest.approx(-0.1) and est["pi"] == 0.0 and est["low"] == 0.0 and est["outside"] is True
    assert est["high"] == pytest.approx(-0.1 + rrt.Z95 * math.sqrt(0.8 * 0.2 / (99 * 0.25)))


def test_no_estimate_at_one_half_or_without_answers():
    assert rrt.crosswise(flags(10, 10), 0.5) is None
    assert rrt.crosswise([], 0.25) is None and rrt.crosswise([True], 0.25) is None


def test_weighted_share_takes_kish_effective_n():
    # weights 1, 1, 1, 3 for True, True, False, False: λ = 2/6, n_eff = 6² / 12 = 3
    est = rrt.crosswise([True, True, False, False], 0.2, [1.0, 1.0, 1.0, 3.0])
    assert est["n"] == 4 and est["n_eff"] == pytest.approx(3.0) and est["lam"] == pytest.approx(1 / 3)
    assert est["raw"] == pytest.approx((1 / 3 + 0.2 - 1) / (0.4 - 1))
    assert est["se"] == pytest.approx(math.sqrt((1 / 3) * (2 / 3) / (2 * 0.36)))


def test_direct_half_and_the_z_test_of_the_difference():
    d = rrt.direct(flags(50, 150))
    assert d["pi"] == pytest.approx(0.25) and d["se"] == pytest.approx(0.0306954566, abs=1e-9)
    diff = rrt.difference(rrt.crosswise(flags(110, 90), 0.25), d)
    assert diff["diff"] == pytest.approx(0.15) and diff["se"] == pytest.approx(0.0769225937, abs=1e-9)
    assert diff["z"] == pytest.approx(1.9500122, abs=1e-6)
    assert diff["p"] == pytest.approx(0.05117466, abs=1e-7)  # R: 2 * pnorm(-1.9500122)
    assert rrt.difference(None, d) is None


def test_chi2_and_the_wald_test_of_equal_shares():
    for x, df in ((3.841459, 1), (5.991465, 2), (7.814728, 3), (11.0705, 5)):  # R: qchisq(0.95, df)
        assert rrt.chi2_sf(x, df) == pytest.approx(0.05, abs=1e-5)
    a = {"raw": 0.4, "se": 0.1}
    b = {"raw": 0.2, "se": 0.1}
    test = rrt.equal_shares([a, b])
    # mean .3 weighted equally; χ² = (.1² + .1²) / .01 = 2, df 1: p = 2 * pnorm(-sqrt(2)) = .1572992
    assert test["chi2"] == pytest.approx(2.0) and test["df"] == 1 and test["p"] == pytest.approx(0.1572992, abs=1e-6)
    assert rrt.equal_shares([a]) is None


def test_planning_answers_and_the_factor_against_a_direct_question():
    # π = .40, p = .25: λ = .55; n − 1 = 1.96² · .2475 / (.25 · .05²) = 1521.22, so 1523
    assert rrt.crosswise_n(0.4, 0.25, 0.05) == 1523
    assert rrt.crosswise_factor(0.4, 0.25) == pytest.approx(0.2475 / (0.25 * 0.24))
    assert rrt.crosswise_n(0.4, 0.5, 0.05) is None and rrt.crosswise_factor(0.0, 0.25) is None
