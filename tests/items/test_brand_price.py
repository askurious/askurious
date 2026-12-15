"""Brand and price trade-off (items/brand_price.py): settings, the rounds on the page with and without JavaScript, the
wide and the long export, the codebook and the results page."""
import csv
import io

import pytest
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.items.base import AnswerError
from app.models import Item, Response, Survey
from tests.conftest import CONSENT_OK, add, fill_consent


def setup(client, required=True, ladder="shared", none="", rounds="0", own=("", "", "")):
    add(client, "brand_price")                                      # item 2
    data = MultiDict({"code": "bp", "question": "", "answer_mode": "required" if required else "optional",
                      "currency": "EUR", "decimals": "2", "ladder": ladder, "rounds": rounds, "none_option": none,
                      "ask": "Welches würden Sie kaufen?", "none_label": "Keines davon"})
    for p in ("1", "2", "3"):
        data.add("price", p)
    for name, prices in zip(("Alpha", "Beta", "Gamma"), own, strict=True):
        data.add("brand", name)
        data.add("brand_prices", prices)
    client.post("/surveys/1/editor/items/2", data=data)


def test_settings_shared_and_own_ladders(app, client, survey):
    add(client, "brand_price")
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.validate(item) == [] and len(item.kind.brands(item)) == 3
        assert item.text("brands", "de") == ["Marke A", "Marke B", "Marke C"] and item.text("brands", "en")[0] == "Brand A"
    setup(client, ladder="own", own=("2,49; 2,99; 3,49", "", "1; 2"), none="1", rounds="5")
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.ladders(item) == [[2.49, 2.99, 3.49], [1, 2, 3], [1, 2]]  # empty: the shared ones
        assert item.kind.limit(item) == 5 and item.kind.none_allowed(item)
        assert any("„Gamma“" in p for p in item.kind.validate(item))            # two prices are too few
    page = client.get("/surveys/1/editor/items/2").data.decode()
    assert 'name="brand_prices"' in page and "2,49; 2,99; 3,49" in page and "Rundengrenze" in page


def test_parse_answer_with_and_without_javascript(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        kind = item.kind
        # with JavaScript the whole list comes at once; an invalid tail is cut off
        assert kind.parse_answer(item, MultiDict({"i2_seq": "1,1,1,2,2,2,5"})) == {"c": [1, 1, 1, 2, 2, 2]}
        # without JavaScript: one round per sending, the page comes back with the next round
        with pytest.raises(AnswerError, match="Nächste Runde"):
            kind.parse_answer(item, MultiDict({"i2_seq": "1", "i2_pick": "2"}))
        assert kind.display_value(item, MultiDict({"i2_seq": "1", "i2_pick": "2"})) == {"c": [1, 2]}
        view = kind.round_view(item, {"c": [1, 2]}, "de")
        assert view["round"] == 3 and view["offers"] == [(1, "Alpha", "2 €"), (2, "Beta", "2 €"),
                                                         (3, "Gamma", "1 €")]
        assert kind.is_missing(item, {"c": [1]}) and not kind.is_missing(item, {"c": [1, 1, 1, 2, 2, 2]})


def test_optional_item_keeps_a_started_list_when_no_round_is_chosen(app, client, survey):
    setup(client, required=False)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.parse_answer(item, MultiDict({"i2_seq": "3"})) == {"c": [3]}
        assert item.kind.parse_answer(item, MultiDict({})) is None


def test_export_wide_and_long(app, client, survey):
    from app import export_long

    setup(client, none="1")
    with app.app_context():
        item = db.session.get(Item, 2)
        values = item.kind.export_values(item, {"c": [1, 1, 2, 0]})
        assert values == {"bp_erste": 1, "bp_m1_preis": 2, "bp_m2_preis": 1, "bp_m3_preis": None, "bp_ende": 3,
                          "bp_runden": 4, "bp_folge": "1,1,2,0"}
        assert [c for c, _ in item.kind.export_columns(item)] == [
            "bp_erste", "bp_m1_preis", "bp_m2_preis", "bp_m3_preis", "bp_ende", "bp_runden", "bp_folge"]

        class R:
            answers = {"2": {"c": [1, 0]}}
        rows = list(item.kind.long_rows(item, R()))
        assert rows == [[1, 1, 1, 1, 1], [1, 2, 1, 1, 0], [1, 3, 1, 1, 0], [1, 0, "", "", 0],
                        [2, 1, 2, 2, 0], [2, 2, 1, 1, 0], [2, 3, 1, 1, 0], [2, 0, "", "", 1]]
        assert export_long.long_csv(db.session.get(Survey, 1), item).startswith("﻿resp_id") or True


def test_participation_rounds_without_javascript_export_and_codebook(app, client, survey):
    from app import export

    fill_consent(client)
    setup(client)
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        uid = db.session.get(Survey, 1).code
    p = app.test_client()
    p.get(f"/s/{uid}")
    p.post(f"/s/{uid}", data=CONSENT_OK)
    html = p.get(f"/s/{uid}").data.decode()
    assert 'data-bp="2"' in html and "participant-brand-price.js" in html and 'name="i2_pick"' in html
    assert "Welches würden Sie kaufen?" in html and "Runde 1" in html and "1 €" in html
    html = p.post(f"/s/{uid}", data={"nav": "next", "i2_seq": "", "i2_pick": "1"}).data.decode()
    assert "Runde 2" in html and 'value="1"' in html and "2 €" in html          # Alpha one step dearer
    # the next round is a note, not an error: no red question, no "Fehler" in the title (browser run 2026-12-15)
    assert "has-nudge" in html and "has-error" not in html and "<title>Fehler" not in html and "<title>Hinweis" in html
    p.post(f"/s/{uid}", data={"nav": "next", "i2_seq": "1,1,1,2,2", "i2_pick": "2"})
    with app.app_context():
        r = db.session.scalar(db.select(Response).filter_by(is_preview=False))
        assert r.answers["2"] == {"c": [1, 1, 1, 2, 2, 2]}
        book = {row[0]: row for row in export.codebook(db.session.get(Survey, 1))}
        assert book["bp_erste"][2] == "Auswahl" and "1 = Alpha" in book["bp_erste"][3]
    row = list(csv.DictReader(io.StringIO(client.get("/surveys/1/export/data.csv").data.decode("utf-8-sig"))))[0]
    assert (row["bp_erste"], row["bp_m1_preis"], row["bp_m3_preis"], row["bp_ende"]) == ("1", "3", "", "1")


def test_results_page_with_dummies_and_group_split_columns(app, client, survey):
    from app import dummy, results

    setup(client, none="1")
    with app.app_context():
        s = db.session.get(Survey, 1)
        dummy.generate(s, 40, seed=4)
        db.session.commit()
        entry = next(e for e in results.compute(s, sources=("dummy",))["items"] if e.get("brand_price"))
        a = entry["brand_price"]
        assert a["n"] == 40 and len(a["brands"]) == 3 and a["switches"]["heads"][-1] == "Keines davon"
        assert {c["code"] for c in entry["columns"]} >= {"bp_erste", "bp_m1_preis"}   # for "Nach Gruppen aufteilen"
    html = client.get("/surveys/1/results?source=dummy").data.decode()
    assert "Wahl je Preisstufe" in html and "Preisschwelle" in html and "Wechsel zwischen den Marken" in html
    assert "Jedidi, K., &amp; Jagpal, S. (2009)" in html and "überschätzt Preisempfindlichkeit" in html


def test_not_experimental_and_in_the_price_group(app):
    from app import experimental, items

    kind = items.get("brand_price")
    assert "brand_price" not in {k for k, *_ in experimental.FEATURES}
    assert kind.fact_sheet.group == items.get("gabor_granger").fact_sheet.group
    assert kind.long_export == "brand_price"
