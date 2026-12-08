"""The function search in the header (app/find.py, app/find_page.py, app/static/find.js; Funktionssuche 2026-12-07):
what the list holds for whom (E4, E6, E2 option B), what is counted and how (E9 to E11), and the dialog in base.html."""
import re

from app.extensions import db
from app.models import FindCount, Survey
from tests.conftest import allow

OTHER = "0000-0002-1825-0097"


def _other(app):
    """A researcher who is no site admin and may create surveys, signed in on a client of their own."""
    allow(app, OTHER)
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={OTHER}&name=Kollegin")
    c.post("/terms/", data={"accept": "1"})
    return c


def _new(client, title):
    client.post("/surveys/new", data={"title": title, "languages": ["de"], "default_language": "de"})
    with client.application.app_context():
        return db.session.scalar(db.select(Survey.id).filter_by(title=title))


def _keys(data):
    return {e["k"] for e in data["entries"]}


def test_the_header_has_the_button_and_the_dialog(client):
    """A magnifier without words (Ralf, 2026-12-07): its title and label name the shortcut."""
    page = client.get("/dashboard/").data.decode()
    assert "data-find-open" in page and "data-find-dialog" in page and "find.js" in page
    button = re.search(r"<button[^>]*data-find-open[^>]*>.*?</button>", page, re.S).group(0)
    assert 'class="icon-btn"' in button and 'title="Suchen (Strg K)"' in button and 'aria-label="Suchen (Strg K)"' in button
    assert "#search" in button and "<kbd" not in button and "find-btn-label" not in page
    assert 'data-placeholder="Askurious durchsuchen …"' in page and 'aria-label="Suchen"' in page


def test_outside_a_survey_pages_surveys_and_the_functions_of_every_survey_once(client, survey):
    data = client.get("/find/index").get_json()
    assert "page:dashboard" in _keys(data) and "page:admin" in _keys(data)
    assert {"k": "survey:1", "t": "Test"}.items() <= next(e for e in data["entries"] if e["g"] == "survey").items()
    assert data["start"] is True and data["top"][:2] == ["page:dashboard", "page:wizard"]
    bound = [e for e in data["entries"] if e["g"] in ("tab", "block", "element") and not e["k"].startswith("mark:gruppe")]
    assert bound and all(e.get("p") == 1 and e["u"] == "" for e in bound)  # no address: the survey is chosen next
    keys = [e["k"] for e in bound]
    assert len(keys) == len(set(keys)) and {"tab:editor", "block:gestaltung", "type:likert"} <= set(keys)
    assert "Test" not in {e["w"] for e in bound}  # no survey is named
    editor = next(e for e in bound if e["k"] == "tab:editor")
    assert editor["w"] == "in einer Befragung" and "Leitfaden" in editor["s"] and "Folien" in editor["s"]


def test_inside_a_survey_its_tabs_blocks_and_elements(client, survey):
    keys = _keys(client.get("/find/index?survey=1").get_json())
    assert {"tab:settings", "tab:editor", "tab:field", "block:gestaltung", "block:einwilligung",
            "mark:teilnahmelink-kopieren", "mark:datenschutz-aufbewahrung", "type:likert"} <= keys
    assert "tab:present" not in keys and "tab:schedule" not in keys  # not this kind of survey
    entry = next(e for e in client.get("/find/index?survey=1").get_json()["entries"] if e["k"] == "block:gestaltung")
    assert entry["u"].endswith("#find=block:gestaltung") and "Logo" in entry["s"]


def test_the_page_of_a_survey_names_it_for_the_search(client, survey):
    assert 'data-survey="1"' in client.get("/surveys/1/editor/").data.decode()
    assert 'data-survey=""' in client.get("/dashboard/").data.decode()


def test_admin_pages_only_for_site_admins_and_no_survey_of_another_person(app, client, survey):
    other = _other(app)
    data = other.get("/find/index?survey=1").get_json()
    keys = _keys(data)
    assert not any(k.startswith("page:admin") for k in keys)
    assert "survey:1" not in keys
    # outside a survey they may open: the functions of every survey, without anything of survey 1
    assert all(e.get("p") == 1 and e["u"] == "" for e in data["entries"] if e["g"] in ("tab", "block"))
    assert "/surveys/1/" not in str(data) and "Test" not in {e["t"] for e in data["entries"]}
    assert other.get("/find/questions?survey=1").get_json() == {"entries": []}
    assert other.get("/find/targets?key=tab:editor").get_json() == {"entries": []}
    own = _new(other, "Eigene")
    keys = _keys(other.get(f"/find/index?survey={own}").get_json())
    assert f"survey:{own}" in keys and "survey:1" not in keys and "tab:editor" in keys


def test_element_types_only_for_who_may_edit(app, client, survey):
    from app.models import SurveyMember, User

    other = _other(app)
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        db.session.add(SurveyMember(survey_id=1, user_id=user.id, role="viewer"))
        db.session.commit()
    keys = _keys(other.get("/find/index?survey=1").get_json())
    assert "tab:editor" in keys and "block:gestaltung" in keys and not any(k.startswith("type:") for k in keys)


def test_questions_of_the_open_survey_without_markup(app, client, survey):
    client.post("/surveys/1/editor/blocks/2/items", data={"type": "likert"})
    from app.models import Item

    with app.app_context():
        item = db.session.scalar(db.select(Item).filter_by(type="likert"))
        item.texts = {**item.texts, "de": {**item.texts.get("de", {}), "question": "Wie **zufrieden** sind Sie?"}}
        item.code = "zufr"
        db.session.commit()
        item_id = item.id
    found = client.get("/find/questions?survey=1").get_json()["entries"]
    row = next(e for e in found if e["k"] == f"item:{item_id}")
    assert row["t"] == "Wie zufrieden sind Sie?" and row["s"] == "zufr" and row["u"].endswith(f"#find=item:{item_id}")


def test_a_pick_is_counted_per_organisation_without_person_or_time(app, client):
    for _ in range(3):
        assert client.post("/find/pick", data={"key": "tab:editor"}).status_code == 204
    with app.app_context():
        rows = db.session.scalars(db.select(FindCount)).all()
        assert [(r.key, r.n) for r in rows] == [("tab:editor", 3)] and rows[0].org_id is not None
    assert set(FindCount.__table__.columns.keys()) == {"id", "org_id", "key", "n"}


def test_surveys_questions_and_unknown_keys_are_never_counted(app, client, survey):
    for key in ("survey:1", "item:1", "construct:bfi10", "page:nothing", "", "tab:editor:1"):
        assert client.post("/find/pick", data={"key": key}).status_code == 400, key
    assert client.post("/find/pick?key=tab:editor").status_code == 400  # the key goes in the body, never the address
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(FindCount.id))) == 0


def test_often_picked_replaces_the_start_list_after_twenty_picks(app, client, survey):
    for _ in range(19):
        client.post("/find/pick", data={"key": "page:designs"})
    assert client.get("/find/index").get_json()["start"] is True
    client.post("/find/pick", data={"key": "tab:quality"})
    data = client.get("/find/index").get_json()
    assert data["start"] is False and data["top"] == ["page:designs", "tab:quality"]  # outside: with the survey next
    assert client.get("/find/index?survey=1").get_json()["top"] == ["page:designs", "tab:quality"]


def test_the_counts_go_with_their_organisation(app, client):
    from app import orgs
    from app.models import Organisation

    with app.app_context():
        org = Organisation(name="Weg")
        db.session.add(org)
        db.session.flush()
        db.session.add(FindCount(org_id=org.id, key="tab:editor", n=4))
        db.session.commit()
        assert orgs.delete(org) is None
        db.session.commit()
        assert db.session.scalar(db.select(db.func.count(FindCount.id))) == 0


def test_signed_out_gets_nothing(app):
    c = app.test_client()
    assert c.get("/find/index").status_code in (302, 401)
    assert c.post("/find/pick", data={"key": "tab:editor"}).status_code in (302, 400, 401)


def test_constructs_as_the_konstrukte_page_lists_them_never_counted(app, client):
    """Konstrukte (Ralf 2026-12-07): those of the platform with the wording of their items; the constructs of an
    organisation the person is not in never appear, and a construct is never counted."""
    from app.models import Construct, Organisation

    spec = {"type": "likert", "code": "hilf", "config": {},
            "texts": {"de": {"question": "Wie **hilfsbereit**?", "statements": {"s1": "Ich helfe gern."}}}}
    with app.app_context():
        org = Organisation(name="Fremd")
        db.session.add(org)
        db.session.flush()
        db.session.add_all([Construct(key="hilfe", name="Hilfsbereitschaft", authors="Muster", year=2020, spec=spec),
                            Construct(key="geheim", name="Geheimskala", visibility="org", org_id=org.id, spec=spec)])
        db.session.commit()
    found = {e["k"]: e for e in client.get("/find/constructs").get_json()["entries"]}
    row = found["construct:hilfe"]
    assert row["g"] == "construct" and row["i"] == "construct" and row["u"].endswith("/constructs/hilfe")
    assert "hilf" in row["s"] and "Muster" in row["s"] and "2020" in row["s"]
    assert "Wie hilfsbereit?" in row["x"] and "Ich helfe gern." in row["x"]
    assert "construct:geheim" not in found
    assert client.post("/find/pick", data={"key": "construct:hilfe"}).status_code == 400
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(FindCount.id))) == 0


def _found(entry, word):
    """As find.js finds one word (E7): inside the title or the words of the entry, case folded."""
    return word in (entry["t"] + " " + entry["s"]).lower()


def test_link_outside_a_survey_finds_the_participation_and_the_interviewer_links(app, client, survey):
    """Ralf 2026-12-07: "link" on "Meine Befragungen" found nothing. With a questionnaire and an interview guide it
    finds the participation link, the interviewer links and the tabs they are on, each once."""
    from tests.interview.test_interview import make

    make(app, client)
    entries = client.get("/find/index").get_json()["entries"]
    hits = {e["k"]: e for e in entries if _found(e, "link")}
    assert {"mark:teilnahmelink-kopieren", "mark:interviewerlinks", "tab:field", "tab:interviews"} <= set(hits)
    assert hits["mark:interviewerlinks"]["w"].endswith("in einem Interviewleitfaden")
    assert hits["mark:teilnahmelink-kopieren"]["w"].endswith("in einer Befragung")
    assert sum(1 for e in entries if e["k"] == "mark:teilnahmelink-kopieren") == 1


def test_the_second_step_lists_only_the_surveys_that_have_the_function(app, client, survey):
    from tests.interview.test_interview import make

    code, sid = make(app, client)
    guide = client.get("/find/targets?key=mark:interviewerlinks").get_json()["entries"]
    assert [e["k"] for e in guide] == [f"survey:{sid}"]
    assert f"/{code}/" in guide[0]["u"] and guide[0]["u"].endswith("#find=mark:interviewerlinks")
    field = client.get("/find/targets?key=mark:teilnahmelink-kopieren").get_json()["entries"]
    assert [e["k"] for e in field] == ["survey:1"] and field[0]["u"].endswith("/surveys/1/field#find=mark:teilnahmelink-kopieren")
    both = {e["k"] for e in client.get("/find/targets?key=tab:editor").get_json()["entries"]}
    assert both == {"survey:1", f"survey:{sid}"}
    block = client.get("/find/targets?key=block:gestaltung").get_json()["entries"]
    assert [e["k"] for e in block] == ["survey:1"] and block[0]["u"].endswith("#find=block:gestaltung")
    for key in ("tab:schedule", "survey:1", "item:1", "page:dashboard", "mark:nothing", "", "tab:quotas"):
        assert client.get("/find/targets", query_string={"key": key}).get_json() == {"entries": []}, key
    assert client.get("/find/targets?key=tab:editor").headers["Cache-Control"] == "private, no-store"


def test_the_second_step_never_lists_a_survey_of_another_person(app, client, survey):
    other = _other(app)
    own = _new(other, "Eigene")
    for key in ("tab:editor", "tab:field", "block:gestaltung", "mark:teilnahmelink-kopieren", "type:likert"):
        keys = {e["k"] for e in other.get(f"/find/targets?key={key}").get_json()["entries"]}
        assert keys == {f"survey:{own}"}, key


def test_the_second_step_follows_the_role_in_each_survey(app, client, survey):
    from app.models import SurveyMember, User

    other = _other(app)
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        db.session.add(SurveyMember(survey_id=1, user_id=user.id, role="viewer"))
        db.session.commit()
    assert {e["k"] for e in other.get("/find/targets?key=tab:editor").get_json()["entries"]} == {"survey:1"}
    assert other.get("/find/targets?key=type:likert").get_json() == {"entries": []}  # adding elements needs "editor"


def test_a_function_chosen_in_the_second_step_is_counted_never_the_survey(app, client, survey):
    assert client.post("/find/pick", data={"key": "mark:interviewerlinks"}).status_code == 204
    assert client.post("/find/pick", data={"key": "block:interview:members"}).status_code == 204
    with app.app_context():
        assert {r.key for r in db.session.scalars(db.select(FindCount))} == {"mark:interviewerlinks",
                                                                           "block:interview:members"}


def test_join_and_invitation_links_of_groups_and_organisations(app, client):
    """The join link of a group the person leads and the invitation link of an organisation they manage, as marks on
    those pages; somebody else sees neither."""
    from app import orgs

    client.post("/groups/new", data={"name": "Team"})
    entries = client.get("/find/index").get_json()["entries"]
    group = [e for e in entries if e["k"] == "mark:gruppe-beitrittslink"]
    assert len(group) == 1 and group[0]["w"] == "Team" and group[0]["u"].endswith("#find=mark:gruppe-beitrittslink")
    assert "data-find=\"gruppe-beitrittslink\"" in client.get(group[0]["u"].split("#")[0]).data.decode()
    with app.app_context():
        from app.models import User

        managed = orgs.administered(db.session.scalar(db.select(User).filter_by(orcid="0000-0000-0000-001X")))
    org = [e for e in entries if e["k"] == "mark:organisation-einladungslink"]
    assert len(org) == len(managed)
    if org:
        assert "data-find=\"organisation-einladungslink\"" in client.get(org[0]["u"].split("#")[0]).data.decode()
    assert any(_found(e, "einladungslink") for e in entries if e["k"] == "page:groups")
    other = _other(app)
    keys = _keys(other.get("/find/index").get_json())
    assert "mark:gruppe-beitrittslink" not in keys and "mark:organisation-einladungslink" not in keys



def test_two_rows_without_organisation_count_a_pick_once(app, client, monkeypatch):
    """The unique key does not hold for org_id NULL: two rows made at the same moment still count a pick once."""
    from app import find
    from app.models import User

    monkeypatch.setattr(find, "_org", lambda user: None)                 # a person without organisation
    with app.app_context():
        db.session.add_all([FindCount(org_id=None, key="tab:editor", n=1), FindCount(org_id=None, key="tab:editor", n=1)])
        db.session.commit()
        assert find.pick(db.session.get(User, 1), "tab:editor")
        db.session.commit()
        assert db.session.scalar(db.select(db.func.sum(FindCount.n)).where(FindCount.org_id.is_(None))) == 3
