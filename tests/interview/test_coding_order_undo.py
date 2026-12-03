"""Categorising open answers: the order of the own categories (dragging the handle or Alt+arrow, coding.js) and taking
back reordering and merging (Drag-and-drop concept, E2 and E3; app/coding.py reorder_categories, undoable, undo_step).
The codes stay, "Sonstiges" and "nicht verwertbar" stay last, any later change of the schemes ends the undo, and an
assignment set anew after a merge keeps the new choice."""
from app import coding
from app.extensions import db
from app.models import Survey
from tests.interview.test_coding import _add, _assign, _codings, _survey

JSON = {"Accept": "application/json"}


def _ids(app, key):
    with app.app_context():
        return [c["id"] for c in coding.scheme(db.session.get(Survey, 1), key)["cats"]]


def test_reorder_keeps_the_codes_and_is_taken_back(app, client, survey):
    key = _survey(app, client)
    for name in ("Preis", "Kosten", "Lieferung"):
        _add(client, name)
    page = client.get(f"/surveys/1/categorise/{key}").data.decode()
    assert "data-coding-order=" in page and page.count("data-coding-grab") == 3          # a handle per own category
    r = client.post(f"/surveys/1/categorise/{key}/order", data={"ids": ["3", "1", "2"]}, headers=JSON)
    assert r.status_code == 200 and r.json["status"] == "saved" and r.json["undo"].endswith(f"/categorise/{key}/undo")
    assert _ids(app, key) == [3, 1, 2, 98, 99]
    page = client.get(f"/surveys/1/categorise/{key}").data.decode()
    assert page.index('data-coding-cat="3"') < page.index('data-coding-cat="1"') and "Zuletzt: Reihenfolge geändert." in page
    # an order that does not fit the categories (a fixed one, one missing) changes nothing
    bad = client.post(f"/surveys/1/categorise/{key}/order", data={"ids": ["98", "1", "2"]}, headers=JSON)
    assert bad.status_code == 400 and _ids(app, key) == [3, 1, 2, 98, 99]
    r = client.post(f"/surveys/1/categorise/{key}/undo", headers=JSON)
    assert r.json["status"] == "saved" and _ids(app, key) == [1, 2, 3, 98, 99]
    # once the categories changed otherwise, nothing older is taken back
    client.post(f"/surveys/1/categorise/{key}/order", data={"ids": ["2", "1", "3"]}, headers=JSON)
    _add(client, "Service")
    r = client.post(f"/surveys/1/categorise/{key}/undo", headers=JSON)
    assert r.status_code == 400 and _ids(app, key) == [2, 1, 3, 4, 98, 99]


def test_merge_is_taken_back_and_new_ticks_stay(app, client, survey):
    key = _survey(app, client)
    for name in ("Preis", "Kosten", "Lieferung"):
        _add(client, name)
    _assign(client, "zu teuer", 2)
    _assign(client, "lieferung dauert", 2, 3)
    before = _codings(app)
    page = client.get(f"/surveys/1/categorise/{key}").data.decode()
    assert "nicht rückgängig" not in page and "data-coding-merge" in page
    client.post(f"/surveys/1/categorise/{key}/merge", data={"source": "2", "target": "1"})
    assert _ids(app, key) == [1, 3, 98, 99] and _codings(app)["p2"][key] == [1, 3]
    page = client.get(f"/surveys/1/categorise/{key}").data.decode()
    assert "Zuletzt: „Kosten“ in „Preis“ zusammengelegt." in page
    with app.app_context():
        assert "undo" not in coding.scheme(db.session.get(Survey, 1), key)    # readers never get the record
    _assign(client, "zu teuer", 3)                                           # set anew after the merge
    r = client.post(f"/surveys/1/categorise/{key}/undo")
    assert r.status_code == 302 and "bleiben, wie sie sind" in client.get(r.headers["Location"]).data.decode()
    with app.app_context():
        found = db.session.get(Survey, 1).codings[key]
        assert [c["id"] for c in found["cats"]] == [1, 2, 3, 98, 99] and not any(c.get("merged") for c in found["cats"])
        assert "undo" not in found
    after = _codings(app)
    assert after["p2"][key] == before["p2"][key] == [2, 3]                  # back to what it had
    assert after["p0"][key] == [3]                                         # the new tick stays
    assert client.post(f"/surveys/1/categorise/{key}/undo", headers=JSON).status_code == 400  # only once


def test_a_deletion_drops_the_record_of_a_merge(app, client, survey):
    key = _survey(app, client)
    for name in ("Preis", "Kosten"):
        _add(client, name)
    _assign(client, "zu teuer", 2)
    client.post(f"/surveys/1/categorise/{key}/merge", data={"source": "2", "target": "1"})
    with app.app_context():
        s = db.session.get(Survey, 1)
        assert s.codings[key]["undo"]["rows"]                               # which participations had what
        coding.empty_quoted(s, {})
        db.session.commit()
        assert "undo" not in db.session.get(Survey, 1).codings[key]
