"""The function search in the header (app/find.py, app/find_page.py, app/static/find.js; Funktionssuche 2026-12-07):
what the list holds for whom (E4, E6, E2 option B), what is counted and how (E9 to E11), and the dialog in base.html."""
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
    page = client.get("/dashboard/").data.decode()
    assert "data-find-open" in page and "data-find-dialog" in page and "find.js" in page
    assert "Strg K" in page and 'data-placeholder="Askurious durchsuchen …"' in page and 'aria-label="Suchen"' in page


def test_outside_a_survey_only_pages_and_the_persons_surveys(client, survey):
    data = client.get("/find/index").get_json()
    groups = {e["g"] for e in data["entries"]}
    assert groups <= {"page", "survey"} and "page:dashboard" in _keys(data) and "page:admin" in _keys(data)
    assert {"k": "survey:1", "t": "Test"}.items() <= next(e for e in data["entries"] if e["g"] == "survey").items()
    assert data["start"] is True and data["top"][:2] == ["page:dashboard", "page:wizard"]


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
    assert "survey:1" not in keys and not any(k.startswith(("tab:", "block:", "type:", "mark:")) for k in keys)
    assert other.get("/find/questions?survey=1").get_json() == {"entries": []}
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
    assert data["start"] is False and data["top"] == ["page:designs"]  # no survey open: its tab is not offered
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
