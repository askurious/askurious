"""Interviews kodieren: the limits of a coded passage moved with its grips or Shift+arrow (Drag-and-drop concept, E4;
app/transcript_coding/bounds.py). New limits snap to whole words, keep the id, category, author and anchor (whose quote
follows), stand in the history as "resized" and are taken back from the status line while nothing changed since.
Readers and others than the author or the team are refused; the script gets no grips for a reader."""
import json
import re

from app.extensions import db
from app.models import CodingCategory, CodingEvent, Response
from tests.interview.test_transcript_coding import BEA, _person
from tests.interview.test_transcript_coding_reader import TEXT, _setup

FETCH = {"X-Requested-With": "fetch"}


def _coding(app, rid, cid):
    with app.app_context():
        return next(c for c in db.session.get(Response, rid).interview["codings"] if c["id"] == cid)


def test_new_limits_snap_follow_the_anchor_and_are_taken_back(app, client):
    code, pid, rid, other, base, sub, cid = _setup(app, client)
    assert client.post(f"{base}/i/{rid}/codings/{cid}/anchor", headers=FETCH).json["ok"]
    page = client.get(f"{base}/i/{rid}").data.decode()
    assert "Umschalt+Alt+Pfeil" in page                                               # the hint names the keys
    start, end = TEXT.index("bin"), TEXT.index("Manchmal") + 3                        # inside a word: whole words
    d = client.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": start, "end": end}, headers=FETCH).json
    assert d["ok"] and d["coding"]["id"] == cid and d["coding"]["quote"] == "bin ich einfach fertig. Manchmal"
    stored = _coding(app, rid, cid)
    assert (stored["start"], stored["end"]) == (start, TEXT.index("Manchmal") + 8) and stored["cat"] == sub
    with app.app_context():
        assert db.session.get(CodingCategory, sub).anchor["quote"] == "bin ich einfach fertig. Manchmal"
        event = db.session.scalar(db.select(CodingEvent).filter_by(project_id=pid, kind="resized"))
        assert event.data["from"][2] == "Abends bin ich einfach fertig" and event.category_id == sub
    assert "ändert die Grenzen einer Stelle" in client.get(f"{base}/history").data.decode()
    # nothing changed or nothing left: refused
    same = client.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": start, "end": end}, headers=FETCH)
    assert same.status_code == 400
    blank = TEXT.index("\n")
    assert client.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": blank, "end": blank + 1}, headers=FETCH).status_code == 400
    # taken back: the old limits and the old anchor quote, once
    u = client.post(d["undo_url"], headers=FETCH).json
    assert u["ok"] and u["coding"]["quote"] == "Abends bin ich einfach fertig"
    assert _coding(app, rid, cid)["quote"] == "Abends bin ich einfach fertig"
    with app.app_context():
        assert db.session.get(CodingCategory, sub).anchor["quote"] == "Abends bin ich einfach fertig"
    assert client.post(d["undo_url"], headers=FETCH).status_code == 400
    assert "(zurückgenommen)" in client.get(f"{base}/history").data.decode()


def test_an_undo_after_a_later_change_changes_nothing(app, client):
    code, pid, rid, other, base, sub, cid = _setup(app, client)
    first = client.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": TEXT.index("bin"), "end": TEXT.index("fertig") + 6},
                        headers=FETCH).json
    client.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": TEXT.index("ich"), "end": TEXT.index("fertig") + 6}, headers=FETCH)
    r = client.post(first["undo_url"], headers=FETCH)
    assert r.status_code == 400 and "seither geändert" in r.json["error"]
    assert _coding(app, rid, cid)["quote"] == "ich einfach fertig"


def test_a_reader_gets_no_grips_and_is_refused(app, client):
    code, pid, rid, other, base, sub, cid = _setup(app, client)
    bea, _ = _person(app)
    client.post(f"{base}/members", data={"kind": "person", "person": BEA, "role": "reader"})
    page = bea.get(f"{base}/i/{rid}").data.decode()
    data = json.loads(re.search(r'<script type="application/json" id="tc-data">(.*?)</script>', page, re.S).group(1))
    assert data["readonly"] is True and not data["codings"][0]["mine"]               # the script shows grips only on "mine"
    r = bea.post(f"{base}/i/{rid}/codings/{cid}/bounds", json={"start": 0, "end": 30}, headers=FETCH)
    assert r.status_code == 403
    assert _coding(app, rid, cid)["quote"] == "Abends bin ich einfach fertig"
