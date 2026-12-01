"""Interviews kodieren: the setting "Kodierende entscheiden über Änderungen mit" (base.coders_decide, off by default; Ralf
2026-12-01). Off: the team decides on proposals, and changes that carry someone's passages are information with one
"Gesehen" for all; on: the author decides too, and each change is answered."""
from app.extensions import db
from app.models import CodingCategory, CodingEvent, CodingProject
from tests.interview.test_interviewer import add, begin, open_link
from tests.interview.test_transcript_coding import _guide, _new, _person, _transcript
from tests.interview.test_transcript_coding_review import TEXT, _code, _decide, _setup, _sub

CARL = "0000-0001-5109-3700"


def _changes(client, base, main, bea, rid):
    """Four changes by the team that carry Bea's passages: renamed, moved, merged, removed."""
    cats = [_sub(client, base, main, n) for n in ("Eins", "Zwei", "Drei", "Vier", "Ziel")]
    for cat, word in zip(cats, ("Abends", "Manchmal", "fertig", "schaffe")):
        _code(bea, base, rid, word, cat)
    client.post(f"{base}/categories/{cats[0]}", data={"name": "Uno", "definition": "", "delimitation": ""})
    client.post(f"{base}/categories/{cats[1]}/move", data={"parent": cats[4]})
    client.post(f"{base}/merge", data={"source": cats[2], "target": cats[4]})
    client.post(f"{base}/categories/{cats[3]}/remove", data={"passages": "1"})


def test_off_changes_are_information_with_one_button(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    with app.app_context():
        assert not (db.session.get(CodingProject, pid).settings or {}).get("coders_decide")
    _changes(client, base, main, bea, rid)
    page = bea.get(f"{base}?view=categories").data.decode()
    assert "Änderungen an Kategorien mit Ihren Stellen (4)" in page and page.count("Gesehen</button>") == 1
    assert "Passt</button>" not in page and "herauslösen" not in page and "Alten Namen behalten" not in page
    for what in ("umbenannt", "unter „Belastung › Ziel“ gehängt", "mit „Ziel“ zusammengeführt", "mit den Stellen darin entfernt"):
        assert what in page
    with app.app_context():
        merged = db.session.scalar(db.select(CodingEvent.id).filter_by(project_id=pid, kind="merged"))
    assert bea.post(f"{base}/events/{merged}/split_off").status_code == 403         # checked on the server
    assert bea.post(f"{base}/events/{merged}/undo").status_code == 403
    # seen up to what the page showed: a later change is still shown
    upto = int(page.split('name="upto" value="')[1].split('"')[0])
    cat = _sub(client, base, main, "Später")
    _code(bea, base, rid, "lange", cat)
    client.post(f"{base}/categories/{cat}", data={"name": "Danach", "definition": "", "delimitation": ""})
    assert bea.post(f"{base}/seen", data={"upto": upto}).status_code == 302
    page = bea.get(f"{base}?view=categories").data.decode()
    assert "Änderungen an Kategorien mit Ihren Stellen (1)" in page and "Danach" in page
    bea.post(f"{base}/seen", data={"upto": 10 ** 9})                                # never beyond what there is
    assert "Änderungen an Kategorien" not in bea.get(f"{base}?view=categories").data.decode()
    with app.app_context():
        last = db.session.scalar(db.select(CodingEvent).filter_by(project_id=pid, kind="seen").order_by(CodingEvent.id.desc()))
        assert last.data["upto"] < last.id
    assert "seen" not in client.get(f"{base}/history").data.decode().split('class="tc-history"')[1].split("</ul>")[0]
    client.post(f"{base}/events/{merged}/undo")                                     # the team takes the merge back
    with app.app_context():
        assert db.session.get(CodingEvent, merged).data["undone"]


def test_off_only_the_team_decides_on_proposals(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    beas = _sub(bea, base, main, "Müdigkeit")
    carl, _ = _person(app, CARL, "Carl")
    client.post(f"{base}/members", data={"kind": "person", "person": CARL})
    carl.post(f"{base}/categories/{beas}/propose", data={"name": "Erschöpfung"})
    with app.app_context():
        eid = db.session.scalar(db.select(CodingEvent.id).filter_by(kind="proposal"))
    assert "/proposals/" not in bea.get(f"{base}?view=categories").data.decode()
    assert bea.post(f"{base}/proposals/{eid}/accept").status_code == 403
    assert "/proposals/" in client.get(f"{base}?view=categories").data.decode()
    # the author still changes the own category directly
    bea.post(f"{base}/categories/{beas}", data={"name": "Müde", "definition": "", "delimitation": ""})
    with app.app_context():
        assert db.session.get(CodingCategory, beas).name == "Müde"
    _decide(client, base)
    assert "/proposals/" in bea.get(f"{base}?view=categories").data.decode()
    assert bea.post(f"{base}/proposals/{eid}/accept").status_code == 302
    with app.app_context():
        assert db.session.get(CodingCategory, beas).name == "Erschöpfung"


def test_on_each_change_is_answered(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    _decide(client, base)
    _changes(client, base, main, bea, rid)
    page = bea.get(f"{base}?view=categories").data.decode()
    assert "4 Änderungen betreffen Ihre Stellen" in page and page.count("Passt</button>") == 4
    assert "Gesehen</button>" not in page and page.count("Meine Stellen herauslösen") == 3
    _decide(client, base, on=False)                                                 # off again: information
    assert "Gesehen</button>" in bea.get(f"{base}?view=categories").data.decode()


def test_the_setting_stays_when_a_form_does_not_carry_it(app, client):
    code, pid, rid, base, main, bea = _setup(app, client)
    _decide(client, base)
    client.post(f"{base}/settings", data={"name": "Seminar", "question": "", "visibility": "all"})
    with app.app_context():
        assert db.session.get(CodingProject, pid).settings["coders_decide"] is True
    assert "Kodierende entscheiden über Änderungen mit" in client.get(f"{base}?view=settings").data.decode()


def test_an_interviewer_link_sees_and_clears_its_changes(app, client):
    code, _sid = _guide(app, client)
    link = open_link(app, code, add(client, code, "Anna Neu", may_code="own"))[0]
    rid = begin(link, code)
    _transcript(app, rid, TEXT)
    pid = _new(client, code, start="empty")
    base = f"/guide/{code}/interviews/coding/{pid}"
    client.post(f"{base}/categories/new", data={"kind": "main", "name": "Belastung"})
    with app.app_context():
        main = db.session.scalar(db.select(CodingCategory.id).filter_by(project_id=pid, kind="main"))
    sub = _sub(client, base, main, "Müdigkeit")
    _code(link, base, rid, "Abends", sub)
    client.post(f"{base}/categories/{sub}", data={"name": "Schwäche", "definition": "", "delimitation": ""})
    page = link.get(f"{base}/i/{rid}").data.decode()
    assert "Änderungen an Kategorien mit Ihren Stellen (1)" in page
    upto = page.split('name="upto" value="')[1].split('"')[0]
    assert link.post(f"{base}/seen", data={"upto": upto}).status_code == 302
    assert "Änderungen an Kategorien" not in link.get(f"{base}/i/{rid}").data.decode()
