"""Interviewers without an account on an address of their own (INTERVIEWER_BASE_URL, app/hosts.py; concept
"Interviewende ohne Konto in eigenem Container", option C, Ralf 2026-10-28 and 2026-12-01).

Their links lead to that address; it answers the pages a link may open and nothing else, takes no sign-in and has a
cookie of its own. A link opened on the main address moves there, the key after "#" stays with the browser. For a
time of transition (INTERVIEWER_MAIN_UNTIL) the main address still takes the sessions opened before and the devices
with an offline pack. A container with SIDE=interviewer loads only the blueprints with such pages."""
import re
from datetime import date, timedelta

import pytest

from app import hosts
from tests.interview.test_interview_offline_mode import _on, _pack
from tests.interview.test_interviewer import HINTS, add, begin, open_link
from tests.interview.test_interview import make

MAIN = "http://localhost"
IV = "http://interview.localhost"


def _own_address(app, until=None):
    app.config.update(PUBLIC_BASE_URL=MAIN, INTERVIEWER_BASE_URL=IV,
                      INTERVIEWER_MAIN_UNTIL=(date.today() + timedelta(days=until)).isoformat() if until is not None else "")


def _open_there(app, code, key):
    c = app.test_client()
    r = c.post(f"/i/{code}", data={"key": key, "hints": HINTS}, base_url=IV)
    return c, r


def test_the_blueprints_with_link_pages_are_named(app):
    """hosts.LINK_BLUEPRINTS says which of the researchers' blueprints a container of the interviewers loads: exactly
    those with a page a link may open (hosts.link_page)."""
    with_pages = {endpoint.rsplit(".", 1)[0] for endpoint, view in app.view_functions.items() if getattr(view, "link_page", False)}
    assert with_pages == set(hosts.LINK_BLUEPRINTS)
    assert all(hosts.BLUEPRINT_SIDES[name] == hosts.RESEARCHER for name in hosts.LINK_BLUEPRINTS)
    # what a link asks today: its own pages, the interview view and the service worker, the results of "sieht Ergebnisse"
    for endpoint in ("interviewer.start", "interviewer.home", "interviewer.new", "interview.conduct", "interview.interview_sw",
                     "interview_results.page", "interview_offline.sync_view", "transcript_coding.project"):
        assert getattr(app.view_functions[endpoint], "link_page", False), endpoint
    # managing the links stays with the researchers
    for endpoint in ("interviewer.add", "interviewer.change", "interviewer.rights", "auth.login" if "auth.login" in app.view_functions else "dashboard.index"):
        assert not getattr(app.view_functions[endpoint], "link_page", False), endpoint


def test_without_the_setting_everything_stays_on_the_main_address(app, client):
    code, sid = make(app, client)
    client.post(f"/guide/{code}/interviewers/new", data={"name": "Anna Becker", "days": "90", "devices": "3", "may_record": "1", "may_transcribe": "1"})
    page = client.get(f"/guide/{code}/interviews").data.decode()
    key = re.search(rf"{re.escape(app.config['PUBLIC_BASE_URL'])}/i/{code}#([A-Za-z0-9_\-]+)", page).group(1)
    c, r = open_link(app, code, key)
    assert r.status_code == 302 and c.get(f"/i/{code}/interviews").status_code == 200


def test_links_lead_to_the_own_address_and_old_ones_move_there(app, client):
    _own_address(app)
    code, sid = make(app, client)
    client.post(f"/guide/{code}/interviewers/new", data={"name": "Anna Becker", "days": "90", "devices": "3", "may_record": "1", "may_transcribe": "1"})
    page = client.get(f"/guide/{code}/interviews").data.decode()
    key = re.search(rf"{re.escape(IV)}/i/{code}#([A-Za-z0-9_\-]+)", page).group(1)   # link and QR code carry the new address
    # an old link on the main address: the browser goes on to the new one and keeps the part after "#"
    stranger = app.test_client()
    r = stranger.get(f"/i/{code}")
    assert r.status_code == 302 and r.headers["Location"] == f"{IV}/i/{code}"
    r = stranger.post(f"/i/{code}", data={"key": key, "hints": HINTS})                # a page still open there
    assert r.status_code == 303 and r.headers["Location"] == f"{IV}/i/{code}"
    # the main address takes no link session any more
    assert stranger.get(f"/i/{code}/interviews").status_code == 302
    assert "/auth/" in stranger.get(f"/guide/{code}/conversation").headers["Location"]
    # the new address does
    c, r = _open_there(app, code, key)
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/i/{code}/interviews")
    assert c.get(f"/i/{code}/interviews", base_url=IV).status_code == 200
    rid = None
    r = c.post(f"/i/{code}/interviews/new", base_url=IV,
               data={"label": "", "date": "2026-10-15", "mode": "praesenz", "consent_form": "schriftlich", "consent": "1", "audio": "1"})
    rid = int(re.search(r"interview=(\d+)", r.headers["Location"]).group(1))
    assert c.get(f"/guide/{code}/conversation?interview={rid}", base_url=IV).status_code == 200
    # the researchers work on the main address as before
    assert client.get(f"/guide/{code}/interviews").status_code == 200
    assert client.get(f"/guide/{code}/conversation?interview={rid}").status_code == 200


def test_the_own_address_answers_only_what_a_link_may_open(app, client):
    _own_address(app)
    code, sid = make(app, client)
    key = add(client, code, "Anna Becker")
    c, _ = _open_there(app, code, key)
    assert c.get("/healthz", base_url=IV).status_code == 200
    assert c.get("/static/app.css", base_url=IV).status_code == 200
    # the researchers' pages live on the main address: a page moves there, a form is not taken
    for path in ("/dashboard/", f"/guide/{code}/interviews", "/account/", "/admin/", "/auth/sign-in", "/"):
        r = c.get(path, base_url=IV)
        assert r.status_code == 302 and r.headers["Location"].startswith(MAIN + "/"), path
    assert c.post(f"/guide/{code}/interviewers/new", data={"name": "X"}, base_url=IV).status_code == 404
    assert c.post("/auth/dev-login", data={"name": "X"}, base_url=IV).status_code == 404
    # a participant's page moves to where participants are answered
    r = c.get(f"/s/{code}", base_url=IV)
    assert r.status_code == 302 and r.headers["Location"].startswith(MAIN + "/s/")
    # links on its pages: its own stay, the others carry the main address
    with app.test_request_context(f"/i/{code}/interviews", base_url=IV):
        assert hosts.on_interviewer_side()
        assert hosts.url_for("interviewer.home", code=code) == f"/i/{code}/interviews"
        assert hosts.url_for("interviewer.start", code=code, _external=True) == f"{IV}/i/{code}"
        assert hosts.url_for("dashboard.index") == MAIN + "/dashboard/"
        assert hosts.url_for("public.privacy").startswith(MAIN + "/")
        assert hosts.url_for("static", filename="app.css").startswith("/static/")
        assert hosts.own_base() == IV
    with app.test_request_context(f"/guide/{code}/interviews"):
        assert not hosts.on_interviewer_side() and hosts.own_base() == MAIN
        assert hosts.url_for("interviewer.start", code=code, _external=True) == f"{IV}/i/{code}"


def test_the_pages_of_a_link_ask_only_what_the_own_address_answers(app, client):
    """Every local address on the pages a link opens (links, scripts, forms, the addresses its scripts read) is a page
    of the link or a shared file: nothing there leads into a 404 or to the sign-in of the main address."""
    from tests.interview.test_transcript_coding import _guide, _new

    code, sid = _guide(app, client)
    pid = _new(client, code)
    client.post(f"/guide/{code}/offline/switch", data={"on": "1"})
    key = add(client, code, "Anna Becker", may_code="all", may_see="results")
    _own_address(app)
    c, _ = _open_there(app, code, key)
    r = c.post(f"/i/{code}/interviews/new", base_url=IV,
               data={"label": "", "date": "2026-10-15", "mode": "praesenz", "consent_form": "schriftlich", "consent": "1", "audio": "1"})
    rid = int(re.search(r"interview=(\d+)", r.headers["Location"]).group(1))
    adapter = app.url_map.bind("interview.localhost")
    elsewhere = {}
    for page in (f"/i/{code}/interviews", f"/guide/{code}/conversation?interview={rid}", f"/guide/{code}/offline",
                 f"/guide/{code}/interviews/{rid}/transcript", f"/guide/{code}/interviews/coding/{pid}",
                 f"/guide/{code}/interviews/analysis", f"/guide/{code}/interviews/{rid}/recorder"):
        r = c.get(page, base_url=IV)
        assert r.status_code == 200, page
        for path in re.findall(r'(?:href|src|action|data-[a-z-]+)="(/[^"#?]*)', r.data.decode()):
            endpoint = None
            for method in ("GET", "POST"):
                try:
                    endpoint = adapter.match(path, method=method)[0]
                    break
                except Exception:
                    continue
            with app.app_context():
                if endpoint is None or not (hosts.side_of(endpoint) == hosts.SHARED or hosts.link_endpoint(endpoint)):
                    elsewhere.setdefault(f"{endpoint} {path}", page)
    assert elsewhere == {}


def test_nobody_is_signed_in_on_the_own_address(app, client):
    """A researcher's cookie is worth nothing there and the other way round (its own salt, app/cookies.py), and a
    sign-in is never read."""
    _own_address(app)
    code, sid = make(app, client)
    key = add(client, code, "Anna Becker")
    name = app.config["SESSION_COOKIE_NAME"]
    researcher = client.get_cookie(name).value
    c = app.test_client()
    c.set_cookie(name, researcher, domain="interview.localhost")
    r = c.get(f"/guide/{code}/conversation", base_url=IV)                              # a link page: asks for a sign-in ...
    assert r.status_code == 302 and "/auth/" in r.headers["Location"]
    assert c.get(f"/guide/{code}/interviews", base_url=IV).headers["Location"].startswith(MAIN + "/")  # ... on the main address
    # the cookie of a link opened there, carried to the main address: no link session
    c, _ = _open_there(app, code, key)
    link = c.get_cookie(name, domain="interview.localhost").value
    other = app.test_client()
    other.set_cookie(name, link, domain="localhost")
    assert other.get(f"/i/{code}/interviews").status_code == 302
    app.config["INTERVIEWER_MAIN_UNTIL"] = (date.today() + timedelta(days=5)).isoformat()   # not during the transition either
    assert other.get(f"/i/{code}/interviews").status_code == 302
    # even a session that says "signed in" loads no user there
    from app.auth import load_user
    from app.models import User
    from app.extensions import db

    with app.app_context():  # the account's own value, read outside the interviewers' address (it reads user_login)
        token = db.session.scalar(db.select(User)).get_id()
    with app.test_request_context(f"/i/{code}", base_url=IV):
        assert load_user(token) is None


def test_sessions_opened_before_go_on_during_the_transition(app, client):
    code, sid = make(app, client)
    key = add(client, code, "Anna Becker")
    c, _ = open_link(app, code, key)                       # opened on the main address, before the change
    rid = begin(c, code)
    _own_address(app, until=14)
    assert c.get(f"/i/{code}/interviews").status_code == 200
    assert c.get(f"/guide/{code}/conversation?interview={rid}").status_code == 200
    assert c.get(f"/i/{code}").status_code == 302 and c.get(f"/i/{code}").headers["Location"].endswith(f"/i/{code}/interviews")
    # a browser without such a session goes to the new address at once
    assert app.test_client().get(f"/i/{code}").headers["Location"] == f"{IV}/i/{code}"
    # the transition is over: the session counts no longer here, and the page of the link moves
    _own_address(app, until=-1)
    assert c.get(f"/i/{code}/interviews").status_code == 302
    assert c.get(f"/i/{code}").headers["Location"] == f"{IV}/i/{code}"
    r = c.get(f"/guide/{code}/conversation?interview={rid}")
    assert r.status_code == 302 and "/auth/" in r.headers["Location"]


def test_a_device_with_an_offline_pack_hands_in_where_it_took_it(app, client):
    code, sid = _on(app, client)
    key = add(client, code, "Anna Becker")
    c, _ = open_link(app, code, key)
    pack = c.post(f"/guide/{code}/offline/pack", json={"n": 2, "device": "tablet"}).json
    assert pack.get("pack")
    _own_address(app, until=14)
    fresh = app.test_client()                               # the tablet after a day in the field: its session has ended
    assert fresh.get(f"/i/{code}").status_code == 200       # the link opens here, where its interviews are
    r = fresh.post(f"/i/{code}", data={"key": key, "hints": HINTS})
    assert r.status_code == 302 and fresh.get(f"/guide/{code}/offline").status_code == 200
    # a pack taken on the new address does not hold the guide on the old one
    with app.app_context():
        from app.extensions import db
        from app.interview import offline as interview_offline
        from app.models import Survey

        survey = db.session.get(Survey, sid)
        assert interview_offline.open_on_main(survey)
        interview_offline._store(survey, [{**p, "withdrawn": True} for p in interview_offline.packs(survey)])
        db.session.commit()
    assert app.test_client().get(f"/i/{code}").headers["Location"] == f"{IV}/i/{code}"
    there, _ = _open_there(app, code, key)
    made = there.post(f"/guide/{code}/offline/pack", json={"n": 1, "device": "phone"}, base_url=IV)
    assert made.status_code == 200, made.data
    with app.app_context():
        survey = db.session.get(Survey, sid)
        assert interview_offline.packs(survey)[-1].get("side") == "interviewer"
        assert not interview_offline.open_on_main(survey)
    assert app.test_client().get(f"/i/{code}").headers["Location"] == f"{IV}/i/{code}"
    # researchers' packs never count
    assert _pack(client, code, n=1, device="office")
    with app.app_context():
        assert not interview_offline.open_on_main(db.session.get(Survey, sid))


def test_the_recorder_link_carries_the_address_it_was_asked_on(app, client):
    _own_address(app)
    code, sid = make(app, client)
    key = add(client, code, "Anna Becker")
    c, _ = _open_there(app, code, key)
    r = c.post(f"/i/{code}/interviews/new", base_url=IV,
               data={"label": "", "date": "2026-10-15", "mode": "praesenz", "consent_form": "schriftlich", "consent": "1", "audio": "1"})
    rid = int(re.search(r"interview=(\d+)", r.headers["Location"]).group(1))
    from app import links

    seen = []
    original = links.qr
    try:
        links.qr = lambda url, *a, **k: seen.append(url) or original(url, *a, **k)
        assert c.get(f"/guide/{code}/interviews/{rid}/recorder/qr.svg", base_url=IV).status_code == 200
        assert client.get(f"/guide/{code}/interviews/{rid}/recorder/qr.svg").status_code == 200
    finally:
        links.qr = original
    assert seen[0].startswith(IV + "/guide/") and seen[1].startswith(MAIN + "/guide/")


def test_settings_that_stop_a_start(app):
    from app import create_app

    settings = {k: v for k, v in app.config.items() if k.isupper()}

    def start(**changed):
        return create_app(type("C", (), {**settings, **changed}))

    with pytest.raises(RuntimeError, match="INTERVIEWER_BASE_URL"):
        start(SIDE="interviewer", INTERVIEWER_BASE_URL="")
    with pytest.raises(RuntimeError, match="host name of its own"):
        start(INTERVIEWER_BASE_URL=settings["PUBLIC_BASE_URL"])
    with pytest.raises(RuntimeError, match="INTERVIEWER_MAIN_UNTIL"):
        start(INTERVIEWER_BASE_URL=IV, INTERVIEWER_MAIN_UNTIL="bald")


# --- a container of the interviewers (SIDE=interviewer) --------------------------------------------------------------

# the researchers' page modules such a container never loads (a sample: the large ones and the sign-in)
NEVER_LOADED = ("app.admin.pages", "app.dashboard", "app.wizard_page", "app.accounts_page", "app.blog", "app.ainstein",
                "app.coscine_page", "app.auth_page", "app.diary.pages", "app.passkeys_page", "app.twofactor_page")


@pytest.fixture(scope="module")
def apps(tmp_path_factory):
    from tests.platform.test_participant_side import inventory

    return inventory(tmp_path_factory.mktemp("full")), inventory(tmp_path_factory.mktemp("interviewer"), "interviewer")


def test_a_container_of_the_interviewers_loads_only_its_pages(apps):
    from tests.platform.test_participant_side import RESEARCHER_ONLY

    full, own = apps
    assert own["rules"] == full["rules"]                    # every path known, so links to the main address are built
    assert own["link_pages"] == full["link_pages"] and own["link_pages"]
    assert all(name in full["modules"] for name in NEVER_LOADED)
    assert [name for name in NEVER_LOADED if name in own["modules"]] == []
    researchers = {name for name, side in hosts.BLUEPRINT_SIDES.items() if side == hosts.RESEARCHER} - {"public"}
    # (account_setup hangs on the sign-in's module, which every container loads)
    assert set(own["blueprints"]) & researchers - {"account_setup"} == set(hosts.LINK_BLUEPRINTS)
    missing = sorted(x for x in set(full["listeners"]) - set(own["listeners"]) if not x.startswith("sqlalchemy."))
    assert missing == [], "database listeners the interviewers' container lacks: " + "; ".join(missing)
    assert own["jobs"] == full["jobs"] and own["errors"] == full["errors"] and own["tests"] == full["tests"]
    for kind in ("globals", "filters", "context", "before", "after", "teardown"):
        lacking = set(full[kind]) - set(own[kind]) - set(RESEARCHER_ONLY.get(kind, {}))
        assert not lacking, f"{kind} the interviewers' container lacks (app/page_helpers.py): {sorted(lacking)}"


def test_a_container_of_the_interviewers_answers(tmp_path):
    from app import create_app
    from tests.conftest import _config

    class Interviewer(_config(tmp_path)):
        SIDE = "interviewer"
        PUBLIC_BASE_URL = "https://www.example.org"
        PARTICIPANT_BASE_URL = "https://ask.example.org"
        INTERVIEWER_BASE_URL = "https://interview.example.org"
        DEV_LOGIN = False

    app = create_app(Interviewer)
    assert "dashboard" not in app.blueprints and "interviewer" in app.blueprints and "transcript_coding" in app.blueprints
    client = app.test_client()
    assert client.get("/healthz").status_code == 200
    r = client.get("/dashboard/")
    assert r.status_code == 302 and r.headers["Location"] == "https://www.example.org/dashboard/"
    assert client.get("/i/unknown").status_code == 404      # its own page: asked here, no such guide
    r = client.get("/s/abc")
    assert r.status_code == 302 and r.headers["Location"].startswith("https://ask.example.org/")
    with app.app_context():
        from app import mail

        assert mail.queued_here() and hosts.current_side() == hosts.RESEARCHER and hosts.on_interviewer_side()
