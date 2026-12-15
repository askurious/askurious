"""Gabor-Granger beside Van Westendorp (app/price_compare.py, concept E12.6): the shared axis, where a price stands
against the acceptable range, the verdict on the price of the highest revenue, the choice of the element and the
section on the results page."""
from werkzeug.datastructures import MultiDict

from app import price_compare as pc
from app import results

PSM = {"n": 20, "curves": {"prices": [8.0, 12.0]}, "points": {"PMC": 9.0, "OPP": 10.0, "IPP": 11.0, "PME": 14.0}}


def gg(best_price=15.0):
    rows = [{"price": p, "share": s, "revenue": p * s} for p, s in ((5.0, 0.9), (10.0, 0.7), (15.0, 0.5), (20.0, 0.1))]
    best = next(r for r in rows if r["price"] == best_price)
    return {"n": 30, "weighted": False, "rows": rows, "best_revenue": {"price": best_price, "share": best["share"]}}


def test_position_against_the_range_includes_the_limits():
    assert pc.position(8.99, 9, 14) == "below" and pc.position(9, 9, 14) == "inside"
    assert pc.position(14, 9, 14) == "inside" and pc.position(14.01, 9, 14) == "above"
    assert pc.position(10, None, 14) is None


def test_axis_covers_the_ladder_and_the_price_points():
    assert pc.axis([10, 20], {"PMC": 8.5, "OPP": None, "IPP": 12, "PME": 22}) == (8.5, 22)


def test_verdict_rows_and_charts():
    out = pc.compare(gg(), PSM)
    assert out["state"] == "ok" and out["verdict"] == "above" and out["best"] == {"price": 15.0, "share": 0.5}
    assert [r["position"] for r in out["rows"]] == ["below", "inside", "above", "above"]
    assert out["axis"] == (5.0, 20.0) and out["band"] == (9.0, 14.0)
    results._price_pair_charts(out)
    assert out["demand_chart"]["band"]["w"] > 0 and out["revenue_chart"]["band"] == out["demand_chart"]["band"]
    assert {m["label"] for m in out["demand_chart"]["marks"]} == {"OPP", "IPP"}
    assert [m["label"] for m in out["revenue_chart"]["marks"]] == ["max. Umsatz"]
    assert pc.compare(gg(10.0), PSM)["verdict"] == "inside" and pc.compare(gg(5.0), PSM)["verdict"] == "below"


def test_states_without_a_comparison():
    assert pc.compare(gg(), PSM, same_unit=False)["state"] == "unit"
    assert pc.compare(gg(), {"n": 1, "curves": None, "points": {}})["state"] == "psm_empty"
    assert pc.compare({"n": 0, "rows": []}, PSM)["state"] == "gg_empty"
    open_range = {**PSM, "points": {**PSM["points"], "PME": None}}
    out = pc.compare(gg(), open_range)
    assert out["verdict"] is None and out["band"] is None


def test_pick_the_chosen_the_first_or_none():
    assert pc.pick("", ["a", "b"]) == "a" and pc.pick("b", ["a", "b"]) == "b"
    assert pc.pick("gone", ["a", "b"]) == "a" and pc.pick("none", ["a"]) is None and pc.pick("", []) is None


def _survey(client, psm_item=None, currency="EUR"):
    from tests.conftest import add

    add(client, "psm")                                              # item 2
    client.post("/surveys/1/editor/items/2", data={
        "code": "wtp", "question": "Preise?", "product": "Ein Produkt.", "answer_mode": "required",
        "currency": currency, "decimals": "0", "order": "asc", "consistency": "required", "min": "", "max": "",
        "q_tc": "Zu billig?", "q_c": "Günstig?", "q_e": "Teuer?", "q_te": "Zu teuer?"})
    add(client, "gabor_granger")                                    # item 3
    data = MultiDict({"code": "gg", "product": "Ein Produkt.", "answer_mode": "required", "currency": "EUR",
                      "decimals": "0", "answer": "yesno", "ask": "Für {price}?"})
    if psm_item is not None:
        data["psm_item"] = psm_item
    for p in ("5", "10", "15", "20", "25"):
        data.add("price", p)
    client.post("/surveys/1/editor/items/3", data=data)


def test_results_page_section_and_the_link_back(app, client, survey):
    from app import dummy
    from app.extensions import db
    from app.models import Item, Survey

    _survey(client)
    page = client.get("/surveys/1/editor/items/3").data.decode()
    assert 'name="psm_item"' in page and "automatisch: wtp" in page
    with app.app_context():
        s = db.session.get(Survey, 1)
        dummy.generate(s, 40, seed=3)
        db.session.commit()
        items = results.compute(s, sources=("dummy",))["items"]
        found = next(e for e in items if e.get("gg_psm"))["gg_psm"]
        assert found["psm_code"] == "wtp" and found["state"] == "ok"
        assert next(e for e in items if e.get("psm_gg"))["psm_gg"][0]["code"] == "gg"
        assert db.session.get(Item, 3).kind.psm_choices(db.session.get(Item, 3))[0][0] == "wtp"
    html = client.get("/surveys/1/results?source=dummy").data.decode()
    assert "Neben Van Westendorp" in html and 'id="gg-psm-gg"' in html and 'href="#gg-psm-gg"' in html
    assert 'class="psm-band"' in html and "Lage zur Spanne PMC bis PME" in html
    assert "Beide Verfahren messen Verschiedenes" in html


def test_switched_off_or_another_currency(app, client, survey):
    from app import dummy
    from app.extensions import db
    from app.models import Item, Survey

    _survey(client, psm_item="none")
    with app.app_context():
        s = db.session.get(Survey, 1)
        dummy.generate(s, 20, seed=4)
        db.session.commit()
        assert not any(e.get("gg_psm") for e in results.compute(s, sources=("dummy",))["items"])
    with app.app_context():
        gg_item, psm_item = db.session.get(Item, 3), db.session.get(Item, 2)
        gg_item.config = {**gg_item.config, "psm_item": ""}
        psm_item.config = {**psm_item.config, "currency": "USD"}
        db.session.commit()
        found = [e["gg_psm"] for e in results.compute(db.session.get(Survey, 1), sources=("dummy",))["items"]
                 if e.get("gg_psm")]
        assert found and found[0]["state"] == "unit"
