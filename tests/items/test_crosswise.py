"""Heikle Frage (Kreuzmodell, items/crosswise.py; E1 stage 1, 2026-12-15): editor, answers, export, the participant
page, results, group comparison, CSV of the results, paper, dummy data and the privacy texts."""
import random
from datetime import datetime, timedelta

import pytest
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.items.base import AnswerError, FormRefused
from app.items.crosswise import ONE, SAME
from app.models import Item, Response, Survey
from tests.conftest import add

SENSITIVE = "Ich habe schon einmal bei einer Prüfung abgeschrieben."


def setup(client, **extra):
    add(client, "crosswise")                                                     # item 2
    data = [("code", "cw"), ("question", "Bitte lesen Sie die beiden Aussagen."), ("sensitive", SENSITIVE),
            ("answer_mode", "required"), ("cw_shown", "1"), ("template", extra.pop("template", "mother_q1"))]
    data += [(k, v) for k, v in extra.items()]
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


def test_editor_refuses_one_half_and_warns_near_it(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.share(item) == 0.25 and item.kind.validate(item) == []
        item.config = {**item.config, "template": "free", "p": 0.45, "source": ""}
        warnings = " ".join(item.kind.check_warnings(item))
        assert "50" in warnings and "Quelle" in warnings
        with pytest.raises(FormRefused, match="50 %"):
            item.kind.update_from_form(item, MultiDict([("cw_shown", "1"), ("template", "free"), ("p", "50")]), "de", True)
        with pytest.raises(FormRefused, match="1 bis 99"):
            item.kind.update_from_form(item, MultiDict([("cw_shown", "1"), ("template", "free"), ("p", "")]), "de", True)
        item.kind.update_from_form(item, MultiDict([("cw_shown", "1"), ("template", "free"), ("p", "15"),
                                                    ("innocuous", "Ich bin im Dezember geboren."),
                                                    ("source", "Statistisches Bundesamt (2024)")]), "de", True)
        assert item.config["p"] == 0.15 and item.config["control_template"] == "mother_q1"
    editor = client.get("/surveys/1/editor/items/2").data.decode()
    assert 'name="cw_shown"' in editor and "Jann, Jerke &amp; Krumpal (2012)" in editor


def test_answers_and_export_columns(app, client, survey):
    setup(client, control="1", direct_half="1", check="1")
    with app.app_context():
        item = db.session.get(Item, 2)
        form = MultiDict({"i2": str(SAME), "i2_c": str(ONE), "i2_u": str(SAME)})
        cm = item.kind.parse_answer(item, form)
        assert cm == {"arm": "cm", "a": SAME, "c": ONE, "u": SAME}
        direct = item.kind.parse_answer(item, MultiDict({"i2_arm": "direct", "i2": "0"}))
        assert direct == {"arm": "direct", "d": 0}
        with pytest.raises(AnswerError):
            item.kind.parse_answer(item, MultiDict())
        assert [c for c, _ in item.kind.export_columns(item)] == ["cw", "cw_direct", "cw_dq", "cw_ctrl", "cw_check"]
        assert item.kind.export_values(item, cm) == {"cw": SAME, "cw_direct": 0, "cw_dq": None, "cw_ctrl": ONE,
                                                     "cw_check": 1}
        assert item.kind.export_values(item, direct)["cw_direct"] == 1
        assert item.kind.result_column(item, "cw")[0] is None


def test_participant_page_shows_the_pair_and_the_fixed_explanation(app, client, survey):
    setup(client, control="1")
    html = client.get("/surveys/1/editor/preview?page=2", follow_redirects=True).data.decode()
    assert SENSITIVE in html and "Meine Mutter hat im Januar, Februar oder März Geburtstag." in html
    assert "Niemand, auch nicht die Forschenden" in html and 'name="i2_c"' in html
    assert "Mein Vater hat im Oktober, November oder Dezember Geburtstag." in html  # the control pair's other template


def test_results_estimate_and_csv(app, client, survey):
    setup(client)
    # 110 of 200 "both or neither" at p = .25: π = .40 (tests/analysis/test_rrt.py)
    answers(app, [{"arm": "cm", "a": SAME}] * 110 + [{"arm": "cm", "a": ONE}] * 90)
    html = client.get("/surveys/1/results").data.decode()
    assert "Geschätzter Anteil der heiklen Aussage" in html and "40,0 %" in html and "Yu, J.-W." in html
    with app.app_context():
        from app import results, results_tables

        data = results.compute(db.session.get(Survey, 1))
        rows = results_tables.core(data).rows["heikle_fragen.csv"]
        assert [(r["verfahren"], r["n"]) for r in rows] == [("kreuzmodell", 200)]
        assert rows[0]["anteil"] == pytest.approx(0.4)


def test_few_answers_show_nothing_but_the_count(app, client, survey):
    setup(client)
    answers(app, [{"arm": "cm", "a": SAME}] * 3)
    html = client.get("/surveys/1/results").data.decode()
    assert "Antworten im Kreuzmodell: &lt; 5" in html


def test_group_comparison_per_group(app, client, survey):
    setup(client)
    add(client, "single_choice")                                                 # 3: the grouping
    client.post("/surveys/1/editor/items/3", data=MultiDict([
        ("code", "g"), ("question", "Gruppe?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "Ost"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "West")]))
    rng = random.Random(3)
    values = [{"arm": "cm", "a": SAME if rng.random() < 0.6 else ONE} for _ in range(80)]
    answers(app, values, group=[1] * 40 + [2] * 40)
    html = client.get("/surveys/1/results?gruppen=3").data.decode()
    assert "geschätzter Anteil" in html and "z = " in html


def test_paper_dummy_and_privacy(app, client, survey):
    setup(client, control="1", check="1")
    with app.app_context():
        from app import dummy, paper_pdf, runtime
        from app.items.consent import Consent

        s = db.session.get(Survey, 1)
        layout = runtime.build_layout(s, random.Random(1))
        texts = " ".join(str(op) for page in paper_pdf.build_sheet(s, "de", layout)[0] for op in page)
        assert "Aussage A" in texts and "Genau eine der beiden Aussagen trifft zu" in texts
        dummy.generate(s, 12, seed=2)
        db.session.commit()
        item = db.session.get(Item, 2)
        got = [r.answers.get("2") for r in db.session.scalars(db.select(Response).filter_by(source="dummy"))]
        assert got and all(not item.kind.is_missing(item, a) for a in got)
        consent = db.session.get(Item, 1)
        assert "heikle Frage stellen wir so" in Consent().template_body(consent, "de")
