"""Gabor-Granger (items/gabor_granger.py): the direct purchase question at fixed prices, asked adaptively from the
middle of the price ladder; asked and inferred answers in their own columns; the list without JavaScript."""
import csv
import io

import pytest
from werkzeug.datastructures import MultiDict

from app import gabor_granger_analysis as gga
from app.extensions import db
from app.items.base import AnswerError
from app.models import Item, Response, Survey
from tests.conftest import CONSENT_OK, add, fill_consent


def setup(client, answer="yesno", prices=("5", "10", "15", "20", "25"), required=True, **extra):
    add(client, "gabor_granger")                                    # item 2
    data = MultiDict({"code": "gg", "question": "", "product": "Ein **E-Bike** mit 80 km Reichweite.",
                      "answer_mode": "required" if required else "optional", "currency": "EUR", "decimals": "2",
                      "answer": answer, "ask": "Würden Sie es für {price} kaufen?", **extra})
    for p in prices:
        data.add("price", p)
    client.post("/surveys/1/editor/items/2", data=data)


def form(adaptive=True, **answers):
    data = MultiDict({f"i2_p{k[1:]}": str(v) for k, v in answers.items()})
    if adaptive:
        data["i2_adaptive"] = "1"
    return data


# --- the sequence (binary search over the ladder) ---------------------------------------------------------------

def test_the_search_starts_in_the_middle_and_moves_up_after_buying():
    assert gga.path(5, {}) == ([2], False)                          # 5 prices: the third first
    assert gga.path(4, {}) == ([1], False)                          # even: the lower middle
    assert gga.path(5, {2: True}) == ([2, 3], False)                # bought: higher
    assert gga.path(5, {2: False}) == ([2, 0], False)               # not bought: lower
    assert gga.path(5, {2: True, 3: False}) == ([2, 3], True)       # nothing left between 15 € and 20 €
    assert gga.path(5, {2: False, 0: True, 1: True}) == ([2, 0, 1], True)
    assert gga.next_position(5, {2: False, 0: True}) == 1 and gga.next_position(5, {2: True, 3: False}) is None


@pytest.mark.parametrize("n", range(3, 11))
def test_at_most_log2_plus_one_questions(n):
    for limit in range(-1, n):                                      # every possible highest price bought
        known = {}
        while (i := gga.next_position(n, known)) is not None:
            known[i] = i <= limit
        assert len(known) <= n.bit_length()


def test_top_two_box_counts_as_buying():
    assert [gga.buys(c, "scale") for c in (1, 2, 3, 4, 5)] == [False, False, False, True, True]
    assert gga.buys(1, "yesno") and not gga.buys(0, "yesno")


def test_inferred_answers_follow_from_the_asked_ones():
    assert gga.infer(5, {2: 1, 3: 0}, "yesno") == {0: 1, 1: 1, 4: 0}
    assert gga.infer(5, {2: 4, 3: 2}, "scale") == {0: 4, 1: 4, 4: 2}   # lower bound below, upper bound above
    assert gga.infer(5, {2: 5, 3: 4, 4: 1}, "scale") == {0: 5, 1: 5}    # the highest code bought above
    # a list answered with a contradiction (buys at 20 €, refuses 10 €): nothing inferred between
    assert gga.infer(5, {1: 0, 3: 1}, "yesno") == {4: 0, 0: 1}
    assert gga.infer(5, {}, "yesno") == {}


def test_replay_keeps_only_the_answers_on_the_path():
    assert gga.replay(5, {2: 1, 3: 0, 0: 1}, "yesno") == ({2: 1, 3: 0}, True)
    assert gga.replay(5, {2: 0}, "yesno") == ({2: 0}, False)


# --- the element ------------------------------------------------------------------------------------------------

def test_defaults_editor_and_checks(app, client, survey):
    add(client, "gabor_granger")
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.config["prices"] == [5, 10, 15, 20, 25] and item.config["answer"] == "scale"
        assert item.config["weights"] == [0, 10, 30, 50, 70]            # those of the Van Westendorp element
        assert "zum Preis von {price}" in item.text("ask", "de") and "{price}" in item.text("ask", "en")
        assert "Produktbeschreibung fehlt" in item.kind.validate(item)
    setup(client, prices=("9,99", "4,99", "", "14,99", "4,99"), unit_cost="2,50")
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.config["prices"] == [4.99, 9.99, 14.99]          # sorted, empty and doubled left out
        assert item.config["unit_cost"] == 2.5 and item.kind.validate(item) == []
        assert item.kind.amount(item, 9.99, "de") == "9,99 €" and item.kind.amount(item, 9.99, "en") == "€9.99"
    setup(client, prices=("5", "10"))                               # item 3 would be next; item 2 changes
    with app.app_context():
        item = db.session.get(Item, 2)
        assert any("3 bis 10" in p for p in item.kind.validate(item))
    page = client.get("/surveys/1/editor/items/2").data.decode()
    assert 'name="price"' in page and 'name="unit_cost"' in page and "Stückkosten" in page


def test_parse_answer_adaptive_list_and_required(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        kind = item.kind
        # adaptive: 15 € bought, 20 € refused; an answer off the path (5 €) is dropped
        assert kind.parse_answer(item, form(p3=1, p4=0, p1=0)) == {"3": 1, "4": 0}
        # without JavaScript every answer of the list is kept as asked
        assert kind.parse_answer(item, form(False, p1=1, p2=1, p3=1, p4=0, p5=0)) == \
            {"1": 1, "2": 1, "3": 1, "4": 0, "5": 0}
        with pytest.raises(AnswerError, match="jedem gezeigten Preis"):
            kind.parse_answer(item, form(p3=1))                          # the search is not finished
        with pytest.raises(AnswerError):
            kind.parse_answer(item, form(p3=7, p4=0))                    # no such code
        assert kind.is_missing(item, {"3": 1}) and not kind.is_missing(item, {"3": 1, "4": 0})
        values = kind.export_values(item, {"3": 1, "4": 0})
        assert values == {"gg_p1": None, "gg_p1_erschlossen": 1, "gg_p2": None, "gg_p2_erschlossen": 1,
                          "gg_p3": 1, "gg_p3_erschlossen": None, "gg_p4": 0, "gg_p4_erschlossen": None,
                          "gg_p5": None, "gg_p5_erschlossen": 0}


def test_participation_page_export_and_codebook(app, client, survey):
    from app import export

    fill_consent(client)
    setup(client, answer="scale")
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        uid = db.session.get(Survey, 1).code
    p = app.test_client()
    p.get(f"/s/{uid}")
    p.post(f"/s/{uid}", data=CONSENT_OK)
    html = p.get(f"/s/{uid}").data.decode()
    # without JavaScript: every price as a question in the list; the script asks them one by one
    assert all(f'name="i2_p{n}"' in html for n in range(1, 6)) and "participant-gabor.js" in html
    assert "Würden Sie es für 5 € kaufen?" in html and "Würden Sie es für 25 € kaufen?" in html
    assert 'data-gg="2"' in html and "Bitte beantworten Sie die Frage für jeden Preis." in html
    html = p.post(f"/s/{uid}", data={"nav": "next", "i2_adaptive": "1", "i2_p3": "5"}).data.decode()
    assert "jedem gezeigten Preis" in html                           # 15 € bought, 20 € still to answer
    p.post(f"/s/{uid}", data={"nav": "next", "i2_adaptive": "1", "i2_p3": "5", "i2_p4": "2"})
    with app.app_context():
        r = db.session.scalar(db.select(Response).filter_by(is_preview=False))
        assert r.answers["2"] == {"3": 5, "4": 2}
        book = {row[0]: row for row in export.codebook(db.session.get(Survey, 1))}
        assert book["gg_p1"][2] == "Kaufwahrscheinlichkeit" and "5 = würde ich bestimmt kaufen" in book["gg_p1"][3]
        assert "Gabor & Granger, 1966" in book["gg_p1"][4] and "erschlossen" in book["gg_p1_erschlossen"][4]
    row = list(csv.DictReader(io.StringIO(client.get("/surveys/1/export/data.csv").data.decode("utf-8-sig"))))[0]
    assert [row[f"gg_p{n}"] for n in range(1, 6)] == ["", "", "5", "2", ""]
    assert [row[f"gg_p{n}_erschlossen"] for n in range(1, 6)] == ["5", "5", "", "", "2"]


def test_in_the_list_of_element_types_and_not_experimental(app):
    from app import experimental, items

    kind = items.get("gabor_granger")
    assert not getattr(kind, "experimental", None) and "gabor_granger" not in {k for k, *_ in experimental.FEATURES}
    assert kind.fact_sheet.group == items.get("psm").fact_sheet.group
