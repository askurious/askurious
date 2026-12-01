"""Interviews kodieren: the dashed lines of the diagram (app/transcript_coding/review.py, map_svg; Ralf 2026-12-01): on the
page a line opens a dialog with the reason; "Passt so" hides the pair for the analysis, in the overview, the diagram and
its downloads, and can be taken back."""
from app.extensions import db
from app.models import CodingCategory, CodingEvent, CodingMember, CodingProject
from app.transcript_coding import review
from app.transcript_coding.base import Actor
from tests.interview.test_transcript_coding_review import _code, _setup, _sub

DASHED = 'stroke-dasharray="6 5"'


def _pair(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a, b = _sub(client, base, main, "Müdigkeit"), _sub(client, base, main, "Erschöpfung")
    for word in ("Abends", "Manchmal"):
        _code(client, base, rid, word, a)
        _code(client, base, rid, word, b)
    return pid, base, bea, a, b


def test_lines_open_a_dialog_only_on_the_page(app, client):
    pid, base, bea, a, b = _pair(app, client)
    for who in (client, bea):
        page = who.get(f"{base}?view=categories&show=diagram").data.decode()
        assert f'data-tc-pair="{a},{b}"' in page and 'data-why="2 Stellen mit beiden kodiert"' in page
        assert 'stroke="transparent"' in page and "data-tc-pair-dialog" in page and "Klick auf die Linie" in page
        line = page.split("data-tc-pair=", 1)[1].split("</g>", 1)[0]
        assert 'tabindex="0"' in line and 'role="button"' in line
    for direction in ("v", "t"):
        assert "data-tc-pair=" in client.get(f"{base}?view=categories&show=diagram&o=1&pairs=1&dir={direction}").data.decode()
    svg = client.get(f"{base}/map.svg").data.decode()
    assert DASHED in svg and "data-tc-pair" not in svg and "transparent" not in svg and "Klick" not in svg


def test_fine_as_is_hides_the_pair_and_back(app, client):
    pid, base, bea, a, b = _pair(app, client)
    assert "unscharf</span>" in client.get(f"{base}/overview").data.decode()
    assert bea.post(f"{base}/pairs", data={"json": "1", "a": b, "b": a, "ok": "1"}).json["ok"]  # in either order
    bea.post(f"{base}/pairs", data={"json": "1", "a": a, "b": b, "ok": "1"})                    # twice changes nothing
    with app.app_context():
        assert db.session.get(CodingProject, pid).settings["pairs_ok"] == [[a, b]]
        assert len(db.session.scalars(db.select(CodingEvent).filter_by(project_id=pid, kind="pair_ok")).all()) == 1
    assert DASHED not in client.get(f"{base}/map.svg").data.decode()
    assert "data-tc-pair=" not in client.get(f"{base}?view=categories&show=diagram").data.decode()
    assert client.get(f"{base}/map.png").data[:4] == b"\x89PNG" and client.get(f"{base}/map.pdf").data[:4] == b"%PDF"
    page = client.get(f"{base}/overview").data.decode()
    assert "unscharf</span>" not in page and "Ausgeblendet: „Passt so“ (1)" in page and "Wieder zeigen" in page
    assert "nebeneinander stehen" in page                                              # in the history
    r = client.post(f"{base}/pairs", data={"a": a, "b": b, "ok": ""})
    assert r.status_code == 302 and r.headers["Location"].endswith("#unscharf")
    assert DASHED in client.get(f"{base}/map.svg").data.decode()
    page = client.get(f"{base}/overview").data.decode()
    assert "unscharf</span>" in page and "wieder als unscharfes Paar" in page
    assert client.post(f"{base}/pairs", data={"a": a, "b": 0, "ok": "1"}).status_code == 404


def test_checks_of_a_hidden_pair_no_longer_blur(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    a, b = _sub(client, base, main, "Müdigkeit"), _sub(client, base, main, "Sorgen")
    for word in ("Abends", "Manchmal", "wie lange"):
        coding = _code(client, base, rid, word, a)
        bea.post(f"{base}/check", data={"rid": rid, "coding": coding, "cat": b})
    assert "unscharf</span>" in client.get(f"{base}/overview").data.decode()
    client.post(f"{base}/pairs", data={"a": a, "b": b, "ok": "1"})
    page = client.get(f"{base}/overview").data.decode()
    assert "unscharf</span>" not in page
    with app.test_request_context():
        project, who = db.session.get(CodingProject, pid), Actor("team", "", "")
        assert review.blurred(project, who) == set() and review.probe(project, who)[a] == (0, 3)  # the figure itself stays
        assert review.hidden_pairs(project) == [tuple(db.session.get(CodingCategory, c) for c in (a, b))]


def test_a_reader_sees_the_lines_and_hides_nothing(app, client):
    pid, base, bea, a, b = _pair(app, client)
    with app.app_context():
        mid = db.session.scalar(db.select(CodingMember.id).filter_by(project_id=pid, kind="person"))
    client.post(f"{base}/members/{mid}/role", data={"role": "reader"})
    page = bea.get(f"{base}?view=categories&show=diagram").data.decode()
    assert DASHED in page and "data-tc-pair" not in page
    assert bea.post(f"{base}/pairs", data={"a": a, "b": b, "ok": "1"}).status_code == 403
    assert "Passt so" not in bea.get(f"{base}/overview").data.decode()
