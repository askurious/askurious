"""Multiple choice: an option marked "fehlend" ("keine Angabe", "weiß nicht") excludes the others, is missing in the
columns of the other options and stays outside the base of their shares and Wilson intervals (Ralf, 2026-12-17)."""
from datetime import datetime, timedelta

from werkzeug.datastructures import MultiDict

from app import export, results
from app.extensions import db
from app.models import Item, Response, Survey
from tests.conftest import add


def _answer(s, answers):
    t0 = datetime(2026, 9, 1, 10)
    s.responses.append(Response(status=Response.COMPLETED, started_at=t0, completed_at=t0 + timedelta(seconds=300),
                                answers=answers))


def _question(client, exclusive=True):
    add(client, "multiple_choice")                                  # 2
    data = [("code", "mc"), ("question", "Welche?"), ("answer_mode", "optional"),
            ("option_id", "a"), ("option_code", "1"), ("option_label", "A"),
            ("option_id", "b"), ("option_code", "2"), ("option_label", "B"),
            ("option_id", "k"), ("option_code", "9"), ("option_label", "keine Angabe"), ("option_missing", "k")]
    if exclusive:
        data.append(("option_exclusive", "k"))
    client.post("/surveys/1/editor/items/2", data=MultiDict(data))


def test_missing_option_is_kept_on_multiple_choice(app, client, survey):
    _question(client)
    with app.app_context():
        options = {o["code"]: o for o in db.session.get(Item, 2).config["options"]}
        assert options["9"].get("missing") and options["9"].get("exclusive")
        assert not options["1"].get("missing")


def test_missing_option_must_exclude_the_others(app, client, survey):
    _question(client, exclusive=False)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert any("ausschließen" in p or "exclude" in p for p in item.kind.validate(item))


def test_missing_option_leaves_the_base(app, client, survey):
    _question(client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        for _ in range(6):
            _answer(s, {"2": ["1"]})
        for _ in range(4):
            _answer(s, {"2": ["1", "2"]})
        for _ in range(2):
            _answer(s, {"2": []})                                   # nothing ticked beside an exclusive option: skipped
        for _ in range(3):
            _answer(s, {"2": ["9"]})                                # "keine Angabe": outside the base
        db.session.commit()
        rows = [{k: v for k, v in r.items() if k.startswith("mc_")} for r in export.rows(s)]
        assert {"mc_1": None, "mc_2": None, "mc_9": 1} in rows
        assert {"mc_1": 1, "mc_2": 0, "mc_9": 0} in rows
        e = results.compute(s)["items"][0]
        (m,) = e["multi"]
        assert m["n"] == 10                                         # 15 answers, 2 skipped, 3 "keine Angabe"
        assert [(r["label"], r["count"], r["n"]) for r in m["rows"]] == [("A", 10, 10), ("B", 4, 10)]
        assert m["apart"] == [{"value": "9", "label": "keine Angabe", "count": 3}]
        top = m["rows"][0]
        assert top["ci"] == results.intervals.wilson(10, 10)        # Wilson on the base of 10, not 13


def test_results_page_names_the_missing_option(app, client, survey):
    _question(client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        for _ in range(10):
            _answer(s, {"2": ["1"]})
        _answer(s, {"2": ["9"]})
        db.session.commit()
    page = client.get("/surveys/1/results").get_data(as_text=True)
    assert "als fehlend gewertet" in page and "keine Angabe (1)" in page
