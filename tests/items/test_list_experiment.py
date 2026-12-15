"""Heikle Frage (Listen-Experiment, items/list_experiment.py; E1 stage 2, 2026-12-15): editor, halves and order,
answers, export, the participant page, results, group comparison, CSV of the results, dummy data and the privacy
texts."""
import random
from datetime import datetime, timedelta

import pytest
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.items.base import AnswerError, FormRefused
from app.models import Item, Response, Survey
from tests.conftest import add

SENSITIVE = "Ich habe in den letzten zwölf Monaten Schwarzarbeit in Anspruch genommen."
INNOCUOUS = "Ich lese gern Krimis.\nIch war dieses Jahr im Ausland.\nIch spiele ein Instrument.\nIch habe einen Hund."


def setup(client, **extra):
    add(client, "list_experiment")                                               # item 2
    data = [("code", "le"), ("question", "Wie viele der folgenden Aussagen treffen auf Sie zu?"),
            ("sensitive", SENSITIVE), ("innocuous", extra.pop("innocuous", INNOCUOUS)), ("answer_mode", "required"),
            ("le_shown", "1")] + list(extra.items())
    return client.post("/surveys/1/editor/items/2", data=MultiDict(data))


def answers(app, values, group=None):
    with app.app_context():
        s = db.session.get(Survey, 1)
        t0 = datetime(2026, 12, 1, 10)
        for n, v in enumerate(values):
            given = {"2": v}
            if group:
                given["3"] = group[n]
            s.responses.append(Response(status=Response.COMPLETED, source="real", is_preview=False, started_at=t0,
                                        completed_at=t0 + timedelta(seconds=300), answers=given))
        db.session.commit()


def test_editor_takes_three_to_six_statements(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.size(item) == 4 and item.kind.validate(item) == []
        # two lines are a draft while typing: saved, and the check before the start names it
        item.kind.update_from_form(item, MultiDict([("le_shown", "1"), ("innocuous", "a\nb")]), "de", True)
        assert "es braucht 3 bis 6 harmlose Aussagen" in item.kind.validate(item)
        with pytest.raises(FormRefused, match="höchstens 6"):
            item.kind.update_from_form(item, MultiDict([("le_shown", "1"), ("innocuous", "\n".join("abcdefg"))]), "de",
                                       True)
    editor = client.get("/surveys/1/editor/items/2").data.decode()
    assert 'name="le_shown"' in editor and "Glynn, 2013" in editor


def test_halves_and_order_are_stable_and_shuffled(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        seen = [item.kind.shown(item, f"seed{n}", "de") for n in range(200)]
        assert item.kind.shown(item, "seed7", "de") == seen[7]                    # the same person, the same list
        treated = sum(v["treated"] for v in seen)
        assert 70 < treated < 130                                                 # about half each
        assert all(len(v["rows"]) == 4 + v["treated"] and v["counts"] == list(range(5 + v["treated"])) for v in seen)
        assert all((SENSITIVE in v["rows"]) == bool(v["treated"]) for v in seen)
        assert len({v["order"] for v in seen if not v["treated"]}) > 10           # the order is shuffled per person


def test_answers_and_export_columns(app, client, survey):
    setup(client, direct_half="1")
    with app.app_context():
        item = db.session.get(Item, 2)
        listed = item.kind.parse_answer(item, MultiDict({"i2_arm": "list", "i2_t": "1", "i2_o": "3,S,1,4,2", "i2": "3"}))
        assert listed == {"arm": "list", "t": 1, "n": 3, "o": "3,S,1,4,2"}
        with pytest.raises(AnswerError):                                         # 6 is more than the list holds
            item.kind.parse_answer(item, MultiDict({"i2_arm": "list", "i2_t": "1", "i2_o": "3,S,1,4,2", "i2": "6"}))
        tampered = item.kind.parse_answer(item, MultiDict({"i2_arm": "list", "i2_t": "0", "i2_o": "S,1", "i2": "1"}))
        assert tampered["o"] == ""                                               # an order that does not fit is dropped
        direct = item.kind.parse_answer(item, MultiDict({"i2_arm": "direct", "i2": "1"}))
        assert direct == {"arm": "direct", "d": 1}
        assert [c for c, _ in item.kind.export_columns(item)] == ["le", "le_list", "le_order", "le_direct", "le_dq"]
        assert item.kind.export_values(item, listed) == {"le": 3, "le_list": 1, "le_order": "3,S,1,4,2", "le_direct": 0,
                                                         "le_dq": None}
        assert item.kind.export_values(item, direct) == {"le": None, "le_list": None, "le_order": None, "le_direct": 1,
                                                         "le_dq": 1}
        kind, values, notes = item.kind.codebook_info(item, "le", "de")
        assert values == "0–5" and "Blair & Imai" in notes[1]


def test_participant_page_shows_a_list_and_the_counts(app, client, survey):
    setup(client)
    html = client.get("/surveys/1/editor/preview?page=2", follow_redirects=True).data.decode()
    assert "Ich spiele ein Instrument." in html and 'name="i2_t"' in html and 'name="i2_o"' in html
    assert "nicht welche" in html and 'name="i2" value="4"' in html


def test_results_estimate_design_effect_and_csv(app, client, survey):
    setup(client)
    # with the sensitive statement 2, 3, 1, 2, 4, 3, 2, 3, without it 1, 2, 2, 1, 3, 2, 1 (tests/analysis/test_listexp.py)
    treated = [{"arm": "list", "t": 1, "n": n, "o": ""} for n in (2, 3, 1, 2, 4, 3, 2, 3)]
    control = [{"arm": "list", "t": 0, "n": n, "o": ""} for n in (1, 2, 2, 1, 3, 2, 1)]
    answers(app, treated + control)
    html = client.get("/surveys/1/results").data.decode()
    assert "Geschätzter Anteil der heiklen Aussage" in html and "78,6 %" in html and "Blair, G." in html
    assert "Schätzung sehr unsicher" in html
    with app.app_context():
        from app import results, results_tables

        data = results.compute(db.session.get(Survey, 1))
        rows = results_tables.core(data).rows["heikle_fragen.csv"]
        assert [(r["verfahren"], r["n"]) for r in rows] == [("listenexperiment", 15)]
        assert rows[0]["roh"] == pytest.approx(2.5 - 12 / 7)


def test_few_answers_per_list_show_only_the_counts(app, client, survey):
    setup(client)
    answers(app, [{"arm": "list", "t": 1, "n": 2, "o": ""}] * 3 + [{"arm": "list", "t": 0, "n": 1, "o": ""}] * 6)
    html = client.get("/surveys/1/results").data.decode()
    assert "Antworten je Liste: mit &lt; 5, ohne 6" in html


def test_group_comparison_per_group(app, client, survey):
    setup(client)
    add(client, "single_choice")                                                 # 3: the grouping
    client.post("/surveys/1/editor/items/3", data=MultiDict([
        ("code", "g"), ("question", "Gruppe?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "Ost"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "West")]))
    rng = random.Random(5)
    values = [{"arm": "list", "t": n % 2, "n": rng.randint(0, 4) + (n % 2), "o": ""} for n in range(120)]
    answers(app, values, group=[1] * 60 + [2] * 60)
    html = client.get("/surveys/1/results?gruppen=3").data.decode()
    assert "geschätzter Anteil" in html and "Listen-Experiment" in html and "z = " in html


def test_dummy_and_privacy(app, client, survey):
    setup(client)
    with app.app_context():
        from app import dummy
        from app.items.consent import Consent

        s = db.session.get(Survey, 1)
        dummy.generate(s, 12, seed=2)
        db.session.commit()
        item = db.session.get(Item, 2)
        got = [r.answers.get("2") for r in db.session.scalars(db.select(Response).filter_by(source="dummy"))]
        assert got and all(not item.kind.is_missing(item, a) and a["n"] <= 4 + a["t"] for a in got)
        consent = db.session.get(Item, 1)
        assert "wie viele Aussagen einer Liste" in Consent().template_body(consent, "de")
