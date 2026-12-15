"""Bayes factors and equivalence tests (app/evidence.py) and their place in the results per hypothesis (E3,
2026-12-15). Reference values from R 4.2.1 as an independent way: BayesFactor 0.9.12-4.4 (ttest.tstat, correlationBF)
and base R t.test with a shifted mu for the two one-sided tests; they are fixed numbers here."""
import math

import pytest

from app import evidence, hypotheses, methods_text, study_plan
from app.extensions import db
from app.models import Survey
from tests.conftest import add

X = [4.1, 5.2, 3.8, 4.9, 5.5, 4.4, 4.7, 5.0, 3.9, 4.6, 5.1, 4.3]
Y = [4.0, 4.8, 4.5, 5.3, 3.7, 4.2, 4.9, 4.4, 5.0, 4.1, 4.6]


@pytest.mark.parametrize(("t", "n1", "n2", "bf"), [
    (2.5, 20, 25, 3.368474),        # exp(ttest.tstat(t = 2.5, n1 = 20, n2 = 25, rscale = sqrt(2)/2)$bf)
    (-1.2, 30, None, 0.3733752),    # one sample / paired
    (0.3, 40, 45, 0.2357808),
    (8.0, 50, 50, 2.444761120e9),
    (0.0, 10, None, 0.3087935567),
])
def test_jzs_bayes_factor_as_bayesfactor(t, n1, n2, bf):
    assert math.isclose(evidence.jzs_bf10(t, n1, n2), bf, rel_tol=1e-6)


@pytest.mark.parametrize(("r", "n", "kappa", "bf"), [
    (0.3, 50, 1.0, 1.555451212),    # exp(correlationBF(x, y, rscale = 1)@bayesFactor$bf), cor(x, y) = 0.3 exactly
    (0.1, 100, 1.0, 0.2026173137),
    (-0.5, 20, 1.0, 2.915944801),
    (0.3, 50, 1 / 3, 2.400433261),  # rscale = 1/3 ("medium" of BayesFactor): stretched beta(3, 3)
])
def test_correlation_bayes_factor_as_bayesfactor(r, n, kappa, bf):
    assert math.isclose(evidence.correlation_bf10(r, n, kappa), bf, rel_tol=1e-6)


def test_bayes_factor_edges():
    assert evidence.jzs_bf10(1.0, 1) is None and evidence.jzs_bf10(1.0, 1, 5) is None
    assert evidence.correlation_bf10(1.0, 20) is None and evidence.correlation_bf10(0.2, 2) is None
    assert evidence.correlation_bf10(0.95, 500) > 1e200  # far beyond the cap of the page, no overflow


def test_tost_two_groups_as_t_test_with_shifted_mu():
    # raw = 0.5 * sqrt((var(x) + var(y)) / 2) = 0.2547838; t.test(x, y, mu = raw, alternative = "less"):
    # t = -0.6116779, df = 20.9884, p = 0.2736601 (the larger p; mu = -raw, "greater": t = 1.789941, p = 0.04395)
    t = evidence.tost_two_groups(X, Y, 0.5)
    assert math.isclose(t["raw_bound"], 0.2547838, rel_tol=1e-6)
    assert math.isclose(t["t"], -0.6116779, rel_tol=1e-6) and math.isclose(t["df"], 20.9884, rel_tol=1e-5)
    assert math.isclose(t["p"], 0.2736601, rel_tol=1e-6)
    assert evidence.tost_two_groups(X, Y, 0) is None and evidence.tost_two_groups([1.0], Y, 0.5) is None


def test_tost_correlation_by_fisher_z():
    # z = (atanh(.05) - atanh(.3)) * sqrt(97) = -2.555561, pnorm(z) = 0.005300844 (R)
    t = evidence.tost_correlation(0.05, 100, 0.3)
    assert math.isclose(t["z"], -2.5555606928, rel_tol=1e-9) and math.isclose(t["p"], 0.0053008435, rel_tol=1e-8)
    assert evidence.tost_correlation(0.05, 3, 0.3) is None and evidence.tost_correlation(0.05, 100, 1.0) is None


def _plan(app, client, *hyps):
    add(client, "single_choice")
    client.post("/surveys/1/editor/items/2", data={"code": "gruppe", "question": "Gruppe?", "option_id": ["a", "b"],
                                                   "option_code": ["1", "2"], "option_label": ["A", "B"]})
    add(client, "text_input")
    client.post("/surveys/1/editor/items/3", data={"code": "wert", "question": "Wert?", "validation": "decimal"})
    add(client, "text_input")
    client.post("/surveys/1/editor/items/4", data={"code": "zweit", "question": "Zweiter Wert?", "validation": "decimal"})
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.study_plan = {"hypotheses": [{"id": f"h{i}", "text": f"H {i}", "direction": "", **h} for i, h in enumerate(hyps)]}
        db.session.commit()


def test_welch_hypothesis_gets_bayes_factor_and_tost(app, client, survey):
    _plan(app, client, {"kind": "difference", "iv": "gruppe", "dv": "wert", "effect": 0.5},
          {"kind": "difference", "iv": "gruppe", "dv": "wert"})
    table = [{"gruppe": "1", "wert": str(v)} for v in X] + [{"gruppe": "2", "wert": str(v)} for v in Y]
    with app.test_request_context("/"):
        s = db.session.get(Survey, 1)
        with_effect, without = (hypotheses.evaluate_one(s, h, table) for h in study_plan.plan_of(s)["hypotheses"])
        assert with_effect["tested"] == "t"
        student = evidence.student_t(X, Y)
        assert math.isclose(with_effect["bayes"]["bf10"], evidence.jzs_bf10(student, 12, 11))
        assert ", BF<sub>10</sub> = 0," in with_effect["sentence"]
        assert "Rouder et al., 2009" in with_effect["bayes"]["text"]
        tost = with_effect["tost"]
        assert tost["sentence"] == "TOST (δ* = ±0,50): t(21,0) = −0,61, p = ,274" and not tost["equivalent"]
        assert "Äquivalenz nicht gezeigt" in tost["text"] and "_raw" not in with_effect
        assert "tost" not in without and without["bayes"]  # no effect in the plan: no TOST, still the Bayes factor
        lines = methods_text._result_lines(s, table, [], methods_text.TEXT["de"], "de", False)
        assert "BF₁₀" in lines[0] and "TOST (δ* = ±0,50)" in lines[0] and "<sub>" not in lines[0]
        heads = [head for head, _refs in hypotheses.sources([with_effect])]
        assert any("Bayes-Faktor" in head for head in heads) and any("Äquivalenztest" in head for head in heads)


def test_correlation_gets_bayes_factor_rank_tests_none(app, client, survey):
    _plan(app, client, {"kind": "correlation", "iv": "wert", "dv": "zweit", "effect": 0.3, "analysis": "r"},
          {"kind": "correlation", "iv": "wert", "dv": "zweit", "analysis": "rho"})
    xs = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0]
    ys = [2.1, 1.9, 3.5, 3.0, 5.2, 4.1, 6.8, 6.0, 7.7, 9.1, 8.4, 10.2]
    table = [{"wert": str(x), "zweit": str(y)} for x, y in zip(xs, ys, strict=True)]
    with app.test_request_context("/"):
        s = db.session.get(Survey, 1)
        r, rho = (hypotheses.evaluate_one(s, h, table, "en") for h in study_plan.plan_of(s)["hypotheses"])
        assert r["bayes"]["bf10"] > 100 and "Ly, Verhagen & Wagenmakers, 2016" in r["bayes"]["text"]
        assert r["tost"]["sentence"].startswith("TOST (r = ±.30): z = ") and not r["tost"]["equivalent"]
        assert "bayes" not in rho and "tost" not in rho

