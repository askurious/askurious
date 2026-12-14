"""Single and multiple choice with the answer options in random order (editor tick "Optionen in zufälliger
Reihenfolge zeigen", config "randomize"): an order per participation, options with a text field, missing, excluding
the others or "Position fest" keep their place, the order shown goes into <code>_order (Ralf 2026-12-14, E1-E7 a)."""
import csv
import io
import random
import re

from werkzeug.datastructures import MultiDict

from app import design, export, runtime
from app.extensions import db
from app.models import Item, Response, Survey
from tests.conftest import CONSENT_OK, add, fill_consent
from tests.editor.test_agent_tools import _call, on  # noqa: F401 (fixture)

E = "/surveys/1/editor"


def _options(*rows):
    form = []
    for oid, code, label, *marks in rows:
        form += [("option_id", oid), ("option_code", code), ("option_label", label)]
        form += [(f"option_{m}", oid) for m in marks]
    return form


def multi(client, randomize=True):
    """Item 2: multiple choice A B C D, "Anderes" with a text field, "keine davon" excluding the others."""
    add(client, "multiple_choice")
    client.post(E + "/items/2", data=MultiDict([
        ("code", "obst"), ("question", "Welches Obst?"), *([("randomize", "1")] if randomize else []),
        *_options(("a", "1", "Apfel"), ("b", "2", "Birne"), ("c", "3", "Kirsche"), ("d", "4", "Pflaume", "fixed"),
                  ("o", "5", "Anderes, und zwar", "text"), ("n", "6", "keine davon", "exclusive"))]))


def test_editor_saves_the_tick_and_the_fixed_option_off_by_default(app, client, survey):
    add(client, "single_choice")                                   # 2
    multi_html = client.get(E + "/items/2").data.decode()
    assert 'name="randomize"' in multi_html and 'name="option_fixed"' in multi_html
    with app.app_context():
        assert not db.session.get(Item, 2).config.get("randomize")  # E4: off unless ticked
    client.post(E + "/items/2", data=MultiDict([
        ("code", "farbe"), ("question", "Farbe?"), ("randomize", "1"),
        *_options(("a", "1", "Rot"), ("b", "2", "Blau", "fixed"), ("k", "9", "keine Angabe", "missing"))]))
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.config["randomize"] and [o.get("fixed", False) for o in item.config["options"]] == [False, True, False]
        assert item.kind.fixed_order_ids(item) == {"b", "k"}
        assert item.kind.order_codes(item) == {"a": "1", "b": "2", "k": "9"}


def test_federal_state_offers_no_random_order(app, client, survey):
    add(client, "federal_state")                                   # 2
    with app.app_context():
        assert not db.session.get(Item, 2).kind.supports_shuffle


def test_fixed_options_keep_their_place_in_every_draw(app, client, survey):
    multi(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        ids = runtime._random_elements(item)
        assert ids == ["a", "b", "c", "d", "o", "n"]
        seen = set()
        for seed in range(60):
            order = runtime._shuffled(item, list(ids), random.Random(seed))
            assert order[3:] == ["d", "o", "n"] and sorted(order[:3]) == ["a", "b", "c"]
            seen.add(tuple(order[:3]))
        assert len(seen) == 6  # all orders of the three free options occur
        shown = [o["id"] for o in item.kind.options(item, "de", None, ["c", "a", "b", "d", "o", "n"])]
        assert shown == ["c", "a", "b", "d", "o", "n"]


def test_without_the_tick_nothing_is_shuffled_or_exported(app, client, survey):
    multi(client, randomize=False)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert runtime._random_elements(item) is None and item.kind.order_codes(item) is None
        assert "obst_order" not in [c for c, _ in export.columns(db.session.get(Survey, 1))]


def test_order_exported_as_columns_for_multiple_and_codes_for_single(app, client, survey):
    multi(client)
    add(client, "single_choice")                                   # 3
    client.post(E + "/items/3", data=MultiDict([
        ("code", "farbe"), ("question", "Farbe?"), ("randomize", "1"), *_options(("r", "1", "Rot"), ("g", "2", "Grün"))]))
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.responses.append(Response(status=Response.COMPLETED, answers={"2": ["2"], "3": "1"},
                                    layout={"pages": [], "stmt": {"2": ["b", "a", "c", "d", "o", "n"], "3": ["g", "r"]}}))
        db.session.commit()
        cols = dict(export.columns(s))
        assert cols["obst_order"] == "Gezeigte Reihenfolge (Variablennamen)"
        assert cols["farbe_order"] == "Gezeigte Reihenfolge (Antwortcodes)"
        row = export.rows(s, include_incomplete=True)[0]
        assert row["obst_order"] == "obst_2|obst_1|obst_3|obst_4|obst_5|obst_6" and row["farbe_order"] == "2|1"


def test_ordered_answers_shuffled_get_a_warning(app, client, survey):
    add(client, "single_choice")                                   # 2
    client.post(E + "/items/2", data=MultiDict([
        ("code", "oft"), ("question", "Wie oft?"), ("randomize", "1"), ("level", "ordinal"),
        *_options(("a", "1", "nie"), ("b", "2", "manchmal"), ("c", "3", "immer"))]))
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.level(item) == "ordinal"
        assert any("zufälliger Reihenfolge" in f.message for f in design.option_findings(item))
        item.config = {**item.config, "randomize": False}
        assert not any("zufälliger Reihenfolge" in f.message for f in design.option_findings(item))


def test_participant_sees_the_drawn_order_also_on_the_way_back(app, client, survey):
    fill_consent(client)
    multi(client)
    add(client, "page_break")                                      # 3
    add(client, "info")                                            # 4
    client.post(E + "/items/4", data={"code": "bye", "question": "Fast fertig"})
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        url = f"/s/{db.session.get(Survey, 1).code}"
    p = app.test_client()
    p.get(url)
    p.post(url, data=dict(CONSENT_OK))

    def shown(html):
        return re.findall(r'name="i2" value="(\d)"', html)

    first = shown(p.get(url).data.decode())
    with app.app_context():
        order = db.session.scalar(db.select(Response)).layout["stmt"]["2"]
    codes = {"a": "1", "b": "2", "c": "3", "d": "4", "o": "5", "n": "6"}
    assert first == [codes[o] for o in order] and first[3:] == ["4", "5", "6"]
    p.post(url, data={"nav": "next", "i2": "1"})
    assert "Fast fertig" in p.get(url).data.decode()
    p.post(url, data={"nav": "back"})
    assert shown(p.get(url).data.decode()) == first  # the same order on the way back
    data = client.get("/surveys/1/export/data.csv?all=1").data.decode("utf-8-sig")
    row = list(csv.DictReader(io.StringIO(data)))[0]
    assert row["obst_order"] == "|".join(f"obst_{codes[o]}" for o in order)


def test_mcp_reads_and_sets_the_tick(app, client, on):
    added = _call(app, "add_item", survey_id=1, block_id=2, type="multiple_choice")
    item_id = added["items"][0]["item_id"]
    got = _call(app, "get_item", survey_id=1, item_id=item_id)
    assert "randomize" in got["controls"]
    _call(app, "update_item", survey_id=1, item_id=item_id, base=got["base"], fields={"randomize": True})
    with app.app_context():
        assert db.session.get(Item, item_id).config["randomize"]
