"""Interviews kodieren: removing a category (app/transcript_coding/base.py, remove; Ralf 2026-12-01). Without passages at
once and without a jump; with passages a dialog asks: into another category (merging), or removed with them, which hides
them and brings them back with "Rückgängig". The passages of others remove only the team; the author proposes it."""
from app.extensions import db
from app.models import CodingCategory, CodingEvent, Response
from app.transcript_coding import base as tc
from tests.interview.test_transcript_coding_review import _code, _decide, _setup, _sub


def _gone(app, cid):
    with app.app_context():
        return db.session.get(CodingCategory, cid).removed_at is not None


def _remove(who, base, cid, **data):
    return who.post(f"{base}/categories/{cid}/remove", data={"json": "1", **data})


def _open(app, pid):
    with app.app_context():
        return [e.id for e in db.session.scalars(db.select(CodingEvent).filter_by(project_id=pid, kind="proposal", status="open"))]


def test_without_passages_at_once_and_the_page_stays(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a, b, c = (_sub(client, base, main, n) for n in ("Alpha", "Beta", "Gamma"))
    d = _remove(client, base, b).json
    assert d["ok"] and d["removed"] and d["beside"] == a and _gone(app, b)
    # "Rückgängig" of the message takes back this step, not a later one
    assert _remove(client, base, a).json["beside"] == main                         # the first one: the category above
    r = client.post(f"{base}/undo", data={"json": "1", "step": d["step"]}).json
    assert not r["ok"] and "weiteren Schritt" in r["error"] and _gone(app, a) and _gone(app, b)
    assert client.post(f"{base}/undo", data={"json": "1"}).json["ok"] and not _gone(app, a)
    # without JavaScript: the form, then beside the category that is gone instead of the top of the page
    r = client.post(f"{base}/categories/{c}/remove")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"#k{a}")
    r = client.post(f"{base}/categories/{main}/remove")                            # subcategories first
    assert r.headers["Location"].endswith(f"#k{main}") and not _gone(app, main)
    assert "Erst die Unterkategorien" in _remove(client, base, main).json["error"]
    # the button asks nothing beforehand
    page = client.get(f"{base}?view=categories").data.decode()
    assert f'data-tc-remove="{a}"' in page and "data-tc-remove-dialog" in page
    assert "data-confirm" not in page.split(f'data-tc-remove="{a}"')[0].rsplit("<form", 1)[1]


def test_with_passages_hidden_and_back(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    tired, other = _sub(client, base, main, "Müdigkeit"), _sub(client, base, main, "Sorgen")
    _code(client, base, rid, "Abends", tired, 29)
    _code(bea, base, rid, "Manchmal", tired)
    d = _remove(client, base, tired).json
    assert d["ask"]["n"] == 2 and d["ask"]["others"] == 1 and d["ask"]["may"] and not _gone(app, tired)
    assert d["ask"]["text"] == "„Müdigkeit“ hat 2 Stellen, davon 1 von anderen."
    client.post(f"{base}/categories/{tired}/remove")                               # the form alone never takes passages along
    assert not _gone(app, tired)
    d = _remove(client, base, tired, passages="1").json
    assert d["ok"] and _gone(app, tired)
    with app.app_context():
        coded = db.session.get(Response, rid).interview["codings"]
        assert [c["cat"] for c in coded] == [tired, tired]                         # stored as they were
    assert "Müdigkeit;" not in client.get(f"{base}/matrix?format=csv").data.decode("utf-8-sig")
    assert "entfernt „Müdigkeit“ mit 2 Stellen" in client.get(f"{base}/history").data.decode()
    # whoever has passages in it sees it, as information
    page = bea.get(f"{base}?view=categories").data.decode()
    assert "hat „Müdigkeit“ mit den Stellen darin entfernt" in page and "Ihre Stellen darin: 1" in page
    # a comment or an answer of the others does not stand in the way of "Rückgängig"
    with app.app_context():
        event = db.session.scalar(db.select(CodingEvent).filter_by(project_id=pid, kind="removed"))
    bea.post(f"{base}/events/{event.id}/comment", data={"text": "schade"})
    bea.post(f"{base}/events/{event.id}/fits")
    assert client.post(f"{base}/undo", data={"json": "1", "step": d["step"]}).json["ok"]
    assert not _gone(app, tired)
    assert "Müdigkeit;2" in client.get(f"{base}/matrix?format=csv").data.decode("utf-8-sig")
    assert "mit den Stellen darin entfernt" not in bea.get(f"{base}?view=categories").data.decode()
    # the other way: the passages into another category, which keeps its name and definition
    d = client.post(f"{base}/merge", data={"json": "1", "source": tired, "target": other}).json
    assert d["ok"] and d["removed"]
    with app.app_context():
        kept = db.session.get(CodingCategory, other)
        assert db.session.get(CodingCategory, tired).merged_into == other and kept.name == "Sorgen" and kept.former_names == ["Müdigkeit"]
    assert "Sorgen;2" in client.get(f"{base}/matrix?format=csv").data.decode("utf-8-sig")


def test_merged_passages_go_and_come_back_too(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a, b = _sub(client, base, main, "Alpha"), _sub(client, base, main, "Beta")
    _code(client, base, rid, "Abends", a, 29)
    client.post(f"{base}/merge", data={"source": a, "target": b})
    assert _remove(client, base, b).json["ask"]["n"] == 1
    step = _remove(client, base, b, passages="1").json["step"]
    assert "Beta" not in client.get(f"{base}/matrix?format=csv").data.decode("utf-8-sig")
    assert client.post(f"{base}/undo", data={"json": "1", "step": step}).json["ok"]
    assert "Beta;1" in client.get(f"{base}/matrix?format=csv").data.decode("utf-8-sig")


def test_back_only_where_its_place_still_is(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a = _sub(client, base, main, "Alpha")
    _remove(client, base, a)
    new = _sub(bea, base, main, "Neu")
    with app.app_context():
        db.session.get(CodingCategory, new).name = "Alpha"
        db.session.commit()
    r = client.post(f"{base}/undo", data={"json": "1"}).json
    assert not r["ok"] and "gibt es hier schon" in r["error"] and _gone(app, a)
    with app.app_context():
        db.session.get(CodingCategory, new).name = "Anders"
        db.session.get(CodingCategory, main).removed_at = tc.utcnow()
        db.session.commit()
    r = client.post(f"{base}/undo", data={"json": "1"}).json
    assert not r["ok"] and "nicht mehr frei" in r["error"]


def test_passages_of_others_only_the_team(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    beas = _sub(bea, base, main, "Müdigkeit")
    _code(bea, base, rid, "Abends", beas, 29)
    assert _remove(bea, base, beas).json["ask"]["may"]                             # only own ones: the author removes it
    _code(client, base, rid, "Manchmal", beas)
    ask = _remove(bea, base, beas).json["ask"]
    assert ask["others"] == 1 and not ask["may"] and not ask["open"]
    d = _remove(bea, base, beas, passages="1").json                                # the server checks it, not only the page
    assert not d["ok"] and "Nur das Team" in d["error"] and not _gone(app, beas)
    # the author proposes, the team decides; also with "Kodierende entscheiden mit" not the author
    d = _remove(bea, base, beas, propose="1", reason="doppelt").json
    assert d["ok"] and not d["removed"] and not _gone(app, beas)
    assert not _remove(bea, base, beas, propose="1").json["ok"]                    # one open proposal
    (eid,) = _open(app, pid)
    page = client.get(f"{base}?view=categories").data.decode()
    assert "Mit Stellen entfernen" in page and "doppelt" in page
    assert "wartet auf eine Entscheidung" in bea.get(f"{base}?view=categories").data.decode()
    _decide(client, base)
    assert bea.post(f"{base}/proposals/{eid}/accept").status_code == 403
    assert "/proposals/" not in bea.get(f"{base}?view=categories").data.decode()
    client.post(f"{base}/proposals/{eid}/accept")
    assert _gone(app, beas)
    assert "schlägt vor, „Müdigkeit“ mit Stellen zu entfernen" in client.get(f"{base}/history").data.decode()
    client.post(f"{base}/undo")                                                    # the removal, not the decision
    assert not _gone(app, beas)
    # someone else neither removes nor proposes it
    teams = _sub(client, base, main, "Sorgen")
    assert bea.post(f"{base}/categories/{teams}/remove", data={"propose": "1"}).status_code == 403
    assert not _remove(bea, base, teams).json["ok"] and not _gone(app, teams)


def test_taking_the_own_passages_out_of_a_removed_category(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    _decide(client, base)
    tired = _sub(client, base, main, "Müdigkeit")
    _code(bea, base, rid, "Abends", tired, 29)
    _remove(client, base, tired, passages="1")
    with app.app_context():
        event = db.session.scalar(db.select(CodingEvent).filter_by(project_id=pid, kind="removed"))
    bea.post(f"{base}/events/{event.id}/split_off")
    with app.app_context():
        new = db.session.scalar(db.select(CodingCategory).filter_by(project_id=pid, name="Müdigkeit", removed_at=None))
        assert new.parent_id == main and db.session.get(Response, rid).interview["codings"][0]["cat"] == new.id
