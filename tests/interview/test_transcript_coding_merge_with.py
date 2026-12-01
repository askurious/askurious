"""Interviews kodieren: "Zusammenführen mit …" at every category of the list (its targets from the page's one list, not a
list per category) and merging without a reason (Ralf 2026-12-01)."""
from app.extensions import db
from app.models import CodingCategory, CodingEvent
from tests.interview.test_transcript_coding_guarded import _guard
from tests.interview.test_transcript_coding_review import _code, _decide, _setup, _sub


def test_the_fold_stands_where_there_is_a_target(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a = _sub(client, base, main, "Alpha")
    assert "data-tc-merge-of" not in client.get(f"{base}?view=categories").data.decode()  # nothing to merge with
    b = _sub(client, base, main, "Beta")
    client.post(f"{base}/categories/new", data={"kind": "main", "name": "Entlastung", "anyway": "1"})
    page, theirs = (w.get(f"{base}?view=categories").data.decode() for w in (client, bea))
    for cid in (a, b, main):
        assert f'data-tc-merge-of="{cid}"' in page
    assert f'data-tc-merge-of="{a}"' in theirs and f'data-tc-merge-of="{main}"' not in theirs  # main categories: the team


def test_the_page_grows_by_the_category_not_by_the_square(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    subs = [_sub(client, base, main, f"Kategorie {k}") for k in range(20)]
    page = client.get(f"{base}?view=categories").data.decode()
    assert page.count('data-tc-merge-of="') == len(subs)
    assert page.count(f'value="{subs[3]}"') == 1  # in the page's one list only


def test_merging_without_a_reason(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    _decide(client, base)
    tired, exhausted = _sub(bea, base, main, "Müdigkeit"), _sub(client, base, main, "Erschöpfung")
    _code(bea, base, rid, "Abends", tired, 29)
    client.post(f"{base}/merge", data={"source": tired, "target": exhausted, "reason": " "})
    with app.app_context():
        assert db.session.get(CodingCategory, tired).merged_into == exhausted
        assert db.session.scalar(db.select(CodingEvent).filter_by(kind="merged")).reason == ""
    assert "„“" not in client.get(f"{base}/history").data.decode()
    page = bea.get(f"{base}/overview").data.decode()
    assert "zusammengeführt" in page and "„“" not in page
    form = client.get(f"{base}?view=categories").data.decode().split("data-tc-drop-merge>", 1)[1].split("</form>", 1)[0]
    assert "required" not in form.split('<input name="reason"', 1)[1].split(">", 1)[0]


def test_a_proposal_without_a_reason(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a, b = _sub(client, base, main, "Alpha"), _sub(client, base, main, "Beta")
    _guard(client, base)
    d = bea.post(f"{base}/merge", data={"json": "1", "source": a, "target": b}).json
    assert d["ok"] and not d["removed"]
    with app.app_context():
        eid = db.session.scalar(db.select(CodingEvent.id).filter_by(kind="proposal", status="open"))
    client.post(f"{base}/proposals/{eid}/accept")
    with app.app_context():
        assert db.session.get(CodingCategory, a).merged_into == b
        assert db.session.scalar(db.select(CodingEvent).filter_by(kind="merged")).reason == ""
