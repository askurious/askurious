"""The element type Kano (app/items/kano.py): editor, participant page, answers, export, codebook, results page and
the group comparison of the categories."""
from datetime import datetime, timedelta

import pytest
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.items.base import AnswerError
from app.models import Item, Response, Survey
from tests.conftest import add


def setup(client, importance=False, randomize=False, required=True, item_id=2):
    add(client, "kano")
    data = [("code", "kn"), ("question", "Es geht um eine Lern-App."), ("answer_mode", "required" if required else "optional"),
            ("attr_id", "a1"), ("attr_code", "offline"), ("attr_name", "eine Offline-Funktion"), ("attr_f", ""), ("attr_d", ""),
            ("attr_id", "a2"), ("attr_code", ""), ("attr_name", "Werbung"), ("attr_f", "Wie fänden Sie es, wenn die App Werbung zeigt?"),
            ("attr_d", "")]
    data += [("importance", "1")] if importance else []
    data += [("randomize", "1")] if randomize else []
    client.post(f"/surveys/1/editor/items/{item_id}", data=MultiDict(data))


def test_editor_saves_attributes_and_validates(app, client, survey):
    setup(client, importance=True)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.type == "kano" and item.kind.validate(item) == []
        assert item.config["attributes"] == [{"id": "a1", "code": "offline"}, {"id": "a2", "code": ""}]
        assert item.config["importance"] is True and item.config["randomize"] is False
        attrs = item.kind.attributes(item, "de")
        assert [a["stem"] for a in attrs] == ["offline", "kn_2"] and attrs[0]["name"] == "eine Offline-Funktion"
        # the general question takes the name; an own question stays as written
        assert str(item.kind.question(item, attrs[0], "f", "de")) == "Wie fänden Sie es, wenn eine Offline-Funktion vorhanden ist?"
        assert str(item.kind.question(item, attrs[0], "d", "de")).endswith("nicht vorhanden ist?")
        assert str(item.kind.question(item, attrs[1], "f", "de")) == "Wie fänden Sie es, wenn die App Werbung zeigt?"
        assert item.kind.labels(item, "de")[0] == "Das würde mich sehr freuen"
        assert item.kind.labels(item, "en")[4] == "It would bother me a lot"
        # a question without the placeholder and an attribute without its own text: refused
        item.texts = {"de": {**item.texts["de"], "q_d": "Und ohne?"}}
        assert any("Platzhalter" in p for p in item.kind.validate(item))
    html = client.get("/surveys/1/editor/items/2").data.decode()
    assert "eine Offline-Funktion" in html and 'name="attr_code"' in html and "Das setze ich voraus" in html


def test_answers_required_and_export(app, client, survey):
    setup(client, importance=True)
    with app.app_context():
        item = db.session.get(Item, 2)
        form = MultiDict({"i2_a1_f": "1", "i2_a1_d": "3", "i2_a1_w": "7", "i2_a2_f": "5"})
        with pytest.raises(AnswerError, match="noch offen: 1"):
            item.kind.parse_answer(item, form, "de")
        form.update({"i2_a2_d": "1", "i2_a2_w": "2"})
        answer = item.kind.parse_answer(item, form, "de")
        assert answer == {"a1": {"f": 1, "d": 3, "w": 7}, "a2": {"f": 5, "d": 1, "w": 2}}
        assert not item.kind.is_missing(item, answer)
        assert [c for c, _ in item.kind.export_columns(item)] == [
            "offline_f", "offline_d", "offline_kat", "offline_w", "kn_2_f", "kn_2_d", "kn_2_kat", "kn_2_w"]
        assert item.kind.export_values(item, answer) == {
            "offline_f": 1, "offline_d": 3, "offline_kat": "A", "offline_w": 7,
            "kn_2_f": 5, "kn_2_d": 1, "kn_2_kat": "R", "kn_2_w": 2}
        assert item.kind.export_values(item, None)["offline_kat"] is None
        # codebook: the five answers for _f, the categories for _kat, the ends for _w
        assert item.kind.codebook_info(item, "offline_f", "de")[1].startswith("1 = Das würde mich sehr freuen")
        assert "A = Begeisterung" in item.kind.codebook_info(item, "offline_kat", "de")[1]
        assert item.kind.codebook_info(item, "offline_w", "de")[1] == "1 = überhaupt nicht wichtig; 9 = äußerst wichtig"
        assert item.kind.result_column(item, "offline_kat")[0] == "categorical"
        assert item.kind.result_column(item, "offline_f")[0] is None


def test_out_of_range_answers_are_dropped(app, client, survey):
    setup(client, required=False)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.parse_answer(item, MultiDict({"i2_a1_f": "6", "i2_a1_d": "x", "i2_a1_w": "3"}), "de") is None
        assert item.kind.parse_answer(item, MultiDict({"i2_a1_f": "2"}), "de") == {"a1": {"f": 2}}


def test_participant_page_and_random_order(app, client, survey):
    setup(client, randomize=True, importance=True)
    html = client.get("/surveys/1/editor/preview?page=2", follow_redirects=True).data.decode()
    assert 'class="p-kano-pair"' in html and 'name="i2_a1_f"' in html and 'name="i2_a2_d"' in html
    assert "Wie fänden Sie es, wenn eine Offline-Funktion vorhanden ist?" in html and "Das könnte ich in Kauf nehmen" in html
    assert 'name="i2_a1_w"' in html and "äußerst wichtig" in html
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.order_codes(item) == {"a1": "offline", "a2": "kn_2"}
        assert [a["id"] for a in item.kind.attributes(item, "de", ["a2", "a1"])] == ["a2", "a1"]


def test_english_participant_texts(app, client, survey):
    setup(client)
    with app.app_context():
        item = db.session.get(Item, 2)
        a = item.kind.attributes(item, "de")[0]
        assert str(item.kind.question(item, a, "f", "fr")).startswith("Que penseriez-vous de la présence de")
        assert item.kind.labels(item, "es")[2] == "Me da igual"


def fill(app, rows):
    """Participations with group answer (item 3) and Kano pairs (item 2) per row: (group, (f1, d1), (f2, d2))."""
    with app.app_context():
        s = db.session.get(Survey, 1)
        t0 = datetime(2026, 9, 1, 10)
        for g, p1, p2 in rows:
            s.responses.append(Response(status=Response.COMPLETED, started_at=t0, completed_at=t0 + timedelta(seconds=300),
                                        answers={"2": {"a1": {"f": p1[0], "d": p1[1]}, "a2": {"f": p2[0], "d": p2[1]}},
                                                 "3": g}))
        db.session.commit()


ROWS = ([("1", (1, 3), (5, 5))] * 6 + [("2", (2, 5), (3, 3))] * 6)


def test_results_page_and_group_comparison(app, client, survey):
    setup(client)
    add(client, "single_choice")                                    # 3: the groups
    client.post("/surveys/1/editor/items/3", data=MultiDict([
        ("code", "grp"), ("question", "Gruppe?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "Ost"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "West")]))
    fill(app, ROWS)
    html = client.get("/surveys/1/results").data.decode()
    assert 'class="kano-results"' in html and 'class="kano-chart"' in html and "Better" in html
    assert "Kano, N., Seraku, N., Takahashi, F., &amp; Tsuji, S. (1984)" in html and "Fong, D. (1996)" in html
    with app.app_context():
        from app import compare, results

        s = db.session.get(Survey, 1)
        data = results.compute(s, drop_speeders=True)
        entry = next(e for e in data["items"] if e["item"].id == 2)
        first, second = entry["kano"]["attributes"]
        # a1: 6 A (1/3) and 6 M (2/5): a tie, mixed; Better 0.5, Worse -0.5
        assert first["counts"]["A"] == 6 and first["counts"]["M"] == 6 and first["category"] == "mixed"
        assert first["better"] == 0.5 and first["worse"] == -0.5
        # a2: 6 Q (5/5) and 6 I (3/3): Q and R are not in the denominator
        assert second["counts"]["Q"] == 6 and second["better"] == 0 and second["worse"] == 0
        table = compare.table_of(s, {"sources": ["real"], "all": False, "drop": True, "speeder": 50})
        cmp = compare.compute(s, compare.chosen(s, "3"), data, table)
        cross = next(b for b in cmp["items"][2] if b["code"] == "offline_kat")
        assert cross["kind"] == "nominal" and cross["test"]["p"] < 0.01
    assert "χ²" in client.get("/surveys/1/results?gruppen=3").data.decode()


def test_dummy_answers_fill_the_results(app, client, survey):
    setup(client, importance=True)
    with app.app_context():
        from app import dummy

        dummy.generate(db.session.get(Survey, 1), 12, seed=5)
        db.session.commit()
        answers = [r.answers.get("2") for r in db.session.scalars(db.select(Response).filter_by(source="dummy"))]
        assert answers and all(set(a) == {"a1", "a2"} and all(set(v) == {"f", "d", "w"} for v in a.values())
                               for a in answers)
    assert 'class="kano-results"' in client.get("/surveys/1/results?source=dummy").data.decode()
