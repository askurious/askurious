"""Gabor-Granger analysis (app/gabor_granger_analysis.py) against an example worked out by hand: demand, its 95 %
interval, revenue with the best price, arc elasticity, profit with unit costs, the weighted view and the results page."""
import math

import pytest

from app import gabor_granger_analysis as gga
from app import intervals

PRICES = [10, 20, 30]
NMS = [0, 10, 30, 50, 70]


def yesno_cases():
    """Ten persons: 8 buy at 10 €, 5 at 20 €, 2 at 30 € (all asked, so nothing inferred)."""
    limits = [30, 30, 20, 20, 20, 10, 10, 10, 0, 0]       # the highest price each one buys at (0: none)
    return [{"asked": {i: int(p <= limit) for i, p in enumerate(PRICES)}, "inferred": {}, "weight": 1.0}
            for limit in limits]


def test_demand_revenue_elasticity_and_profit_by_hand():
    a = gga.analyse(yesno_cases(), PRICES, "yesno", NMS, unit_cost=5)
    rows = a["rows"]
    assert [r["share"] for r in rows] == pytest.approx([0.8, 0.5, 0.2])
    assert [r["revenue"] for r in rows] == pytest.approx([8.0, 10.0, 6.0])        # price × demand
    assert a["best_revenue"]["price"] == 20 and a["best_revenue"]["value"] == pytest.approx(10.0)
    # arc elasticity 10 → 20: (−0.3 / 0.65) / (10 / 15) = −0.6923; 20 → 30: (−0.3 / 0.35) / (10 / 25) = −2.1429
    assert rows[0]["elasticity"] == pytest.approx(-0.692308, abs=1e-6)
    assert rows[1]["elasticity"] == pytest.approx(-2.142857, abs=1e-6)
    assert rows[2]["elasticity"] is None
    # profit (price − 5) × demand: 4, 7.5, 5
    assert [r["profit"] for r in rows] == pytest.approx([4.0, 7.5, 5.0])
    assert a["best_profit"]["price"] == 20
    # Wilson interval of 8 / 10: centre (0.8 + z²/20) / (1 + z²/10) = 0.71675, half 0.22658
    assert rows[0]["ci"] == pytest.approx((0.490162, 0.943317), abs=1e-5)
    assert rows[0]["ci"] == pytest.approx(intervals.wilson(8, 10))
    assert (rows[0]["asked"], rows[0]["inferred"], rows[0]["n"]) == (10, 0, 10)


def test_five_point_scale_mean_purchase_probability_with_t_interval():
    # at 10 €: five times "bestimmt" (70 %), five times "vielleicht" (30 %): mean 0.5, SD sqrt(10 · 0.04 / 9)
    found = [{"asked": {0: 5 if k < 5 else 3}, "inferred": {}, "weight": 1.0} for k in range(10)]
    a = gga.analyse(found, PRICES, "scale", NMS)
    row = a["rows"][0]
    assert row["share"] == pytest.approx(0.5)
    half = intervals.t_quantile(0.975, 9) * math.sqrt(10 * 0.04 / 9) / math.sqrt(10)
    assert half == pytest.approx(0.150810, abs=1e-5)
    assert row["ci"] == pytest.approx((0.5 - half, 0.5 + half))
    assert a["rows"][1]["share"] is None and a["rows"][1]["revenue"] is None    # nobody reached 20 €
    assert a["best_revenue"]["price"] == 10


def test_inferred_answers_count_and_are_reported_apart():
    found = [{"asked": {1: 1, 2: 0}, "inferred": {0: 1}, "weight": 1.0},
             {"asked": {1: 0, 0: 0}, "inferred": {2: 0}, "weight": 1.0}]
    a = gga.analyse(found, PRICES, "yesno", NMS)
    assert [(r["asked"], r["inferred"]) for r in a["rows"]] == [(1, 1), (2, 0), (1, 1)]
    assert [r["share"] for r in a["rows"]] == pytest.approx([0.5, 0.5, 0.0])
    assert all(r["ci"] is None for r in a["rows"])                              # fewer than 10: no interval


def test_weighted_demand_uses_the_linearization_like_the_frequencies():
    from app import weights as wmod

    rows = []
    for k in range(20):                                   # 12 of 20 buy at 10 €; weights 1, 2, 3, 1, 2, 3, …
        rows.append({"asked": {0: int(k < 12)}, "inferred": {}, "weight": float(k % 3 + 1)})
    a = gga.analyse(rows, PRICES, "yesno", NMS, weighted=True)
    r = a["rows"][0]
    w = [c["weight"] for c in rows]
    x = [c["asked"][0] for c in rows]
    whole, square = sum(w), sum(v * v for v in w)
    p = sum(a_ * b for a_, b in zip(w, x, strict=True)) / whole
    assert r["share"] == pytest.approx(p) and r["n_eff"] == pytest.approx(whole * whole / square)
    n_lin = wmod.share_n(p, 20, whole, sum(v * v for v, y in zip(w, x, strict=True) if y), square)
    assert r["ci"] == pytest.approx(intervals.wilson(p * n_lin, n_lin))
    # equal weights give the unweighted share
    same = gga.analyse([{**c, "weight": 2.0} for c in rows], PRICES, "yesno", NMS, weighted=True)
    assert same["rows"][0]["share"] == pytest.approx(0.6)


def test_cases_read_asked_and_inferred_columns_and_skip_empty_rows():
    table = [{"gg_p1": None, "gg_p1_erschlossen": 1, "gg_p2": 1, "gg_p2_erschlossen": None,
              "gg_p3": 0, "gg_p3_erschlossen": None},
             {"gg_p1": None, "gg_p2": None, "gg_p3": None},                    # did not answer
             {"gg_p1": 0, "gg_p2": 0, "gg_p3": None, "gg_p3_erschlossen": 0}]
    found = gga.cases(table, "gg", 3, "yesno", weights=[1.0, 1.0, 0.5])
    assert found == [{"asked": {1: 1, 2: 0}, "inferred": {0: 1}, "weight": 1.0},
                     {"asked": {0: 0, 1: 0}, "inferred": {2: 0}, "weight": 0.5}]


def test_nobody_buys_no_best_price():
    found = [{"asked": {1: 0, 0: 0}, "inferred": {2: 0}, "weight": 1.0}] * 10
    a = gga.analyse(found, PRICES, "yesno", NMS, unit_cost=5)
    assert a["best_revenue"] is None and a["best_profit"] is None
    assert a["rows"][0]["ci"] == (0.0, pytest.approx(intervals.wilson(0, 10)[1]))


def test_results_page_with_dummies(app, client, survey):
    from werkzeug.datastructures import MultiDict

    from app import dummy, results
    from app.extensions import db
    from app.models import Survey
    from tests.conftest import add

    add(client, "gabor_granger")
    data = MultiDict({"code": "gg", "product": "Ein Produkt.", "answer_mode": "required", "currency": "EUR",
                      "decimals": "0", "answer": "scale", "unit_cost": "4"})
    for p in ("5", "10", "15", "20", "25"):
        data.add("price", p)
    client.post("/surveys/1/editor/items/2", data=data)
    with app.app_context():
        s = db.session.get(Survey, 1)
        dummy.generate(s, 40, seed=3)
        db.session.commit()
        a = next(e for e in results.compute(s, sources=("dummy",))["items"] if e.get("gabor_granger"))["gabor_granger"]
        assert a["n"] == 40 and len(a["rows"]) == 5 and a["best_revenue"] is not None
        assert all(r["asked"] + r["inferred"] == r["n"] for r in a["rows"])
    html = client.get("/surveys/1/results?source=dummy").data.decode()
    assert "Höchster Umsatz bei" in html and "Gewinnindex" in html and html.count("data-psm-chart") == 3
    assert "Gabor, A., &amp; Granger, C. W. J. (1966)" in html and "überschätzen die Kaufbereitschaft" in html
