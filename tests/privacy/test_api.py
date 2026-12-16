"""The program access (app/api_tokens.py) and the public interface /api/v1 (app/api/; api-konzept.md E2 to E14):
making a token (tick, fresh sign-in, scopes, list of surveys), what it reads with each scope and role, what it never
reads, the refusals as problem details, no cookie and no CSRF, the limits, the access log, the end of a token with the
account and the switch of an organisation's admins."""
import re
from datetime import datetime, timedelta

from werkzeug.datastructures import MultiDict

from app import limits
from app.extensions import db
from app.models import (
    AccessLog,
    ApiToken,
    Organisation,
    OrganisationMember,
    Response,
    Survey,
    SurveyMember,
    User,
    UserLogin,
    once_hash,
    utcnow,
)
from tests.accounts.test_roles import OTHER, _join, _login_other
from tests.conftest import add

API = "/api/v1"


def _create(client, name="Skript", scopes=("surveys:read", "data:read"), understood=True, **extra):
    """Make a token in the dialog on Konto › Verbindungen: (response, the token shown once or None)."""
    data = MultiDict([("name", name), ("days", extra.pop("days", "90"))] + [("scope", s) for s in scopes]
                     + ([("understood", "1")] if understood else []) + list(extra.items()))
    r = client.post("/account/api-tokens/new", data=data)
    found = re.search(r'value="(askpt_[\w-]+)"', r.get_data(as_text=True))
    return r, found.group(1) if found else None


def _get(api, path, token, **kw):
    headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
    return api.get(API + path, headers=headers, **kw)


def _answers(app, client):
    add(client, "single_choice")                                    # item 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([
        ("code", "gender"), ("question", "Geschlecht?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "weiblich"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "männlich")]))
    with app.app_context():
        s = db.session.get(Survey, 1)
        for value in ("1", "2", "2"):
            s.responses.append(Response(status=Response.COMPLETED, completed_at=datetime(2026, 9, 2),
                                        started_at=datetime(2026, 9, 2), answers={"2": value}))
        db.session.commit()


def test_making_a_token_needs_the_tick_and_shows_it_once(app, client, survey):
    page = client.get("/account/connections").get_data(as_text=True)
    assert 'id="programmzugaenge"' in page and 'data-dialog-open="dlg-api-token"' in page
    # the agent scopes are open to everyone since 2026-12-02 (MCP concept E14); texts:ai needs the feature "agent"
    assert "Daten verlassen über dieses Token die Plattform" in page and "texts:ai" not in page
    assert _create(client, understood=False)[1] is None
    assert _create(client, scopes=())[1] is None                                     # no scope
    assert _create(client, days="366")[1] is None
    r, token = _create(client)
    shown = r.get_data(as_text=True)
    # the token shown once, in the field with "Kopieren"; the variable only named, the line for Claude Code only to
    # copy (Ralf, 2026-12-05)
    assert token and r.status_code == 200 and shown.count(f'value="{token}"') == 1
    assert "ASKURIOUS_TOKEN" in shown and f"ASKURIOUS_TOKEN={token}" not in shown and "<pre" not in shown.split(token)[1][:300]
    assert 'data-copy="#new-api-token"' in shown
    # what a program needs besides the token (Ralf, 2026-12-14): both addresses, the header only shortened, the
    # templates with the token only to copy
    assert 'value="http://localhost:5060/mcp"' in shown and 'value="http://localhost:5060/api/v1"' in shown
    assert f'value="Authorization: Bearer {token[:12]}…"' in shown
    assert f'Authorization: Bearer {token}</textarea>' in shown and '&#34;mcpServers&#34;' in shown
    assert f'{API}/surveys</textarea>' in shown
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        assert row.token_hash == once_hash(token) and row.scopes == ["surveys:read", "data:read"] and row.surveys is None
        assert (row.expires_at - row.created_at).days == 90
        assert db.session.scalar(db.select(AccessLog.action).order_by(AccessLog.id.desc())) == "Programmzugang: Token angelegt"
    again = client.get("/account/connections").get_data(as_text=True)
    assert token not in again and "Skript" in again and "noch nie benutzt" in again


def test_making_a_token_needs_a_fresh_sign_in(app, client, survey):
    import time

    with client.session_transaction() as sess:
        sess["signed_in_at"] = time.time() - 3600
    assert _create(client)[0].status_code == 302
    with app.app_context():
        assert db.session.scalar(db.select(ApiToken)) is None


def test_reading_surveys_and_the_data(app, client, survey):
    _answers(app, client)
    _, token = _create(client)
    api = app.test_client()
    me = _get(api, "/me", token).get_json()
    assert me["token"]["name"] == "Skript" and me["token"]["scopes"] == ["surveys:read", "data:read"]
    listed = _get(api, "/surveys", token).get_json()
    assert [s["id"] for s in listed["items"]] == [1] and listed["next"] is None and listed["items"][0]["role"] == "admin"
    one = _get(api, "/surveys/1", token).get_json()
    assert one["title"] and one["counts"]["real"]["completed"] == 3
    assert _get(api, "/surveys/1/field", token).get_json()["completed"] == 3
    link = _get(api, "/surveys/1/link", token).get_json()
    assert "/s/" in link["url"] and link["qr_svg"].endswith("/api/v1/surveys/1/qr.svg")
    assert _get(api, "/surveys/1/qr.svg", token).mimetype == "image/svg+xml"
    questionnaire = _get(api, "/surveys/1/questionnaire", token)
    assert questionnaire.status_code == 200 and "Geschlecht?" in questionnaire.get_data(as_text=True)
    columns = [c["name"] for c in _get(api, "/surveys/1/codebook", token).get_json()["columns"]]
    assert "gender" in columns
    assert _get(api, "/surveys/1/ddi-codebook.xml", token).mimetype == "application/xml"
    assert _get(api, "/surveys/1/cdif.jsonld", token).status_code == 200
    # the data set as JSON, page by page, the same values as the CSV file
    first = _get(api, "/surveys/1/data?limit=2", token).get_json()
    assert [r["gender"] for r in first["items"]] == ["1", "2"] and first["next"]
    rest = _get(api, f"/surveys/1/data?limit=2&cursor={first['next']}", token).get_json()
    assert [r["gender"] for r in rest["items"]] == ["2"] and rest["next"] is None
    assert any(c["name"] == "gender" and c["label"] for c in first["columns"])
    sav = _get(api, "/surveys/1/data.sav", token)
    assert sav.status_code == 200 and sav.headers["Content-Disposition"].endswith('.sav"')
    stata = _get(api, "/surveys/1/data.dta", token)
    assert stata.status_code == 200 and stata.headers["Content-Disposition"].endswith('.dta"')
    assert stata.mimetype == "application/x-stata-dta" and stata.data.startswith(b"<stata_dta>")
    # the read token addresses of before take it too
    assert _get(api, "/surveys/1/data.csv", token).data == client.get("/surveys/1/export/data.csv").data
    r = _get(api, "/surveys/1/data", token)
    assert r.headers["Cache-Control"] == "no-store" and "Set-Cookie" not in r.headers


def test_scopes_and_roles(app, client, survey):
    _, only_surveys = _create(client, name="Nur Befragungen", scopes=("surveys:read",))
    api = app.test_client()
    r = _get(api, "/surveys/1/data", only_surveys)
    assert r.status_code == 403 and r.mimetype == "application/problem+json" and "data:read" in r.get_json()["detail"]
    assert _get(api, "/surveys/1/data.csv", only_surveys).status_code == 403
    # a viewer reads the survey, never its data, also with the scope
    _join(app, "viewer")
    _login_other(app, client)
    _, token = _create(client)
    assert _get(api, "/surveys/1", token).get_json()["role"] == "viewer"
    assert _get(api, "/surveys/1/data", token).status_code == 403
    assert _get(api, "/surveys/1/questionnaire", token).status_code == 403              # as the button: from "Bearbeiten"
    with app.app_context():                                                             # the role is asked every time
        db.session.scalar(db.select(SurveyMember).filter_by(orcid=OTHER)).role = "editor"
        db.session.commit()
    assert _get(api, "/surveys/1/data", token).status_code == 200
    with app.app_context():
        db.session.delete(db.session.scalar(db.select(SurveyMember).filter_by(orcid=OTHER)))
        db.session.commit()
    assert _get(api, "/surveys/1", token).status_code == 404
    assert _get(api, "/surveys", token).get_json()["items"] == []


def test_a_list_of_surveys_limits_the_token(app, client, survey):
    client.post("/surveys/new", data={"title": "Zweite", "languages": ["de"], "default_language": "de"})   # survey 2
    _, token = _create(client, limit="1", survey="2")
    api = app.test_client()
    assert [s["id"] for s in _get(api, "/surveys", token).get_json()["items"]] == [2]
    assert _get(api, "/surveys/1", token).status_code == 404


def test_refusals_are_problem_details(app, client, survey):
    _, token = _create(client)
    api = app.test_client()
    r = api.get(API + "/surveys")
    assert r.status_code == 401 and r.mimetype == "application/problem+json" and r.headers["WWW-Authenticate"].startswith("Bearer")
    assert r.get_json()["status"] == 401 and r.get_json()["title"] == "Unauthorized"
    assert _get(api, "/surveys", token + "x").status_code == 401
    assert _get(api, f"/surveys?token={token}", token).status_code == 400                # never in the address
    assert _get(api, "/surveys", token, headers={"Origin": "https://evil.example"}).status_code == 403
    assert _get(api, "/surveys", token, headers={"Origin": "http://localhost"}).status_code == 200
    assert _get(api, "/surveys?limit=0", token).status_code == 400
    assert _get(api, "/surveys?cursor=nonsense", token).status_code == 400
    assert _get(api, "/surveys/99", token).status_code == 404
    with app.app_context():
        db.session.scalar(db.select(ApiToken)).expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert _get(api, "/surveys", token).status_code == 401


def test_no_cookie_is_read_or_set(app, client, survey):
    """A browser with a session gets nothing without a token: the cookie is not read (E14)."""
    assert client.get(API + "/surveys").status_code == 401
    assert client.get(API + "/surveys/1/data.csv").status_code == 401
    _, token = _create(client)
    r = client.get(API + "/surveys", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and "Set-Cookie" not in r.headers


def test_the_access_log_names_token_scope_and_survey(app, client, survey):
    _, token = _create(client, name="Laptop")
    api = app.test_client()
    _get(api, "/surveys/1/data", token)
    _get(api, "/surveys/1/data", "askpt_falsch")                                       # refused: not written down
    with app.app_context():
        row = db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc()))
        assert row.action == "Programmzugang" and row.survey_id == 1
        assert "Token „Laptop“" in row.detail and "data:read" in row.detail
        token_id = db.session.scalar(db.select(ApiToken.id))
    client.post(f"/account/api-tokens/{token_id}/revoke")
    assert _get(api, "/surveys", token).status_code == 401
    with app.app_context():
        assert db.session.scalar(db.select(AccessLog.action).order_by(AccessLog.id.desc())) == "Programmzugang: Token widerrufen"


def test_requests_per_token_are_limited(app, client, survey, monkeypatch):
    monkeypatch.setitem(app.config, "API_LIMIT", 2)
    _, token = _create(client)
    api = app.test_client()
    assert [_get(api, "/me", token).status_code for _ in range(3)] == [200, 200, 429]
    r = _get(api, "/me", token)
    assert r.headers["Retry-After"] and r.mimetype == "application/problem+json"


def test_wrong_tokens_per_sender_are_limited(app, client, survey, monkeypatch):
    monkeypatch.setitem(app.config, "TOKEN_TRY_LIMIT", 2)
    monkeypatch.setattr(limits, "_network", lambda: "198.51.100.5")
    _, token = _create(client)
    api = app.test_client()
    assert [_get(api, "/me", "askpt_x").status_code for _ in range(3)] == [401, 401, 429]
    assert _get(api, "/me", token).status_code == 200                                 # a valid token goes through


def test_the_token_ends_with_the_account(app, client, survey):
    from app import account_access, accounts

    _join(app, "editor")
    _login_other(app, client)
    _, token = _create(client)
    api = app.test_client()
    with app.app_context():
        other_id = db.session.scalar(db.select(User.id).filter_by(orcid=OTHER))
        db.session.add(UserLogin(user_id=other_id, status=UserLogin.BLOCKED))
        db.session.commit()
    assert _get(api, "/me", token).status_code == 403
    with app.app_context():
        db.session.delete(db.session.get(UserLogin, other_id))
        db.session.commit()
    assert _get(api, "/me", token).status_code == 200
    with app.app_context():                                                             # password, "Überall abmelden"
        account_access.revoke(other_id)
        db.session.commit()
    assert _get(api, "/me", token).status_code == 401
    _, token = _create(client)
    with app.app_context(), app.test_request_context():
        accounts.delete(db.session.get(User, other_id), by="admin")
        assert db.session.scalar(db.select(db.func.count(ApiToken.id))) == 0


def test_the_organisation_switches_the_tokens_off(app, client, survey):
    from app import api_tokens, orgs

    _, token = _create(client)
    api = app.test_client()
    with app.app_context():
        org = db.session.get(Organisation, orgs.home_id(db.session.get(User, 1)))
        api_tokens.set_org_off(org, True)
        db.session.commit()
    r = _get(api, "/me", token)
    assert r.status_code == 403 and "Organisation" in r.get_json()["detail"]
    assert _create(client)[1] is None
    assert "Ihre Organisation hat Programmzugänge ausgeschaltet" in client.get("/account/connections").get_data(as_text=True)


def test_interviews_transcripts_and_audio(app, client, survey):
    from tests.interview.test_interview import make

    code, sid = make(app, client)
    with app.app_context():
        row = Response(survey_id=sid, status=Response.COMPLETED, source="real", started_at=datetime(2026, 11, 2),
                       interview={"label": "I01", "mode": "praesenz",
                                  "transcript": {"text": "I: Wie war das?\nB: Anstrengend.", "checked": "2026-11-09"}})
        db.session.add(row)
        db.session.commit()
        rid = row.id
    _, token = _create(client, scopes=("interviews:read",))
    api = app.test_client()
    listed = _get(api, f"/surveys/{sid}/interviews", token).get_json()["items"]
    assert [(i["id"], i["label"], i["transcript"]) for i in listed] == [(rid, "I01", "checked")]
    found = _get(api, f"/surveys/{sid}/interviews/{rid}/transcript", token).get_json()
    assert found["turns"][1] == {"speaker": "B", "text": "Anstrengend.", "interviewer": False}
    assert "Anstrengend" in _get(api, f"/surveys/{sid}/interviews/{rid}/transcript.txt", token).get_data(as_text=True)
    assert _get(api, f"/surveys/{sid}/interviews/{rid}/transcript.docx", token).status_code == 200
    assert _get(api, f"/surveys/{sid}/codings", token).get_json() == {"items": []}
    assert _get(api, f"/surveys/{sid}/interviews/{rid}/audio", token).status_code == 403     # needs "audio:read"
    assert _get(api, f"/surveys/{sid}/interviews/999/transcript", token).status_code == 404
    assert _get(api, f"/surveys/{sid}/data", token).status_code == 403


def test_researcher_side_only(app, client, survey):
    from app import hosts

    assert hosts.side_of("api.surveys") == hosts.RESEARCHER and "api" in hosts.API_BLUEPRINTS
    assert "api" not in hosts.LINK_BLUEPRINTS
    app.config.update(SIDE="participant", PARTICIPANT_BASE_URL="https://ask.example.org")
    assert app.test_client().get(API + "/surveys").status_code == 404


def test_monitoring_for_site_admins_only(app, client, survey, monkeypatch):
    """/api/v1/monitoring (app/api/monitoring_page.py): the feed and the services in one document, only with the scope
    monitoring:read, which only admins of the platform or of an organisation can give a token, never a program through
    OAuth, and only while the person still is such an admin; an organisation's admin reads only that organisation."""
    from app import api_tokens, monitoring_feed

    monkeypatch.setattr(monitoring_feed, "services", lambda: {"state": 0, "services": [{"key": "web", "state": "ok",
                                                                                         "extra": 1}]})
    api = app.test_client()
    _, token = _create(client, name="Display", scopes=("monitoring:read",))
    r = _get(api, "/monitoring", token)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    body = r.get_json()
    assert {"now", "days", "hours", "quarters", "active"} <= set(body)
    assert body["services"] == [{"key": "web", "state": "ok"}] and body["org"] is None     # the whole platform
    assert set(body["last_week"]) == {"done", "opened"} and isinstance(body["orgs"], list)
    # the feedback only as counts, only for the whole platform (Ralf 2026-12-08)
    assert set(body["feedback"]["open"]) == {"error", "annoying", "suggestion", "complaint"}
    assert len(body["feedback"]["new"]) == 7
    _, other = _create(client, name="Skript", scopes=("surveys:read",))
    assert _get(api, "/monitoring", other).status_code == 403                          # the scope is needed
    assert _get(api, "/monitoring?org=999", token).status_code == 404                  # a site admin may name one
    with app.app_context():                                     # the list: only the organisations the admin administers
        admin = db.session.scalar(db.select(User).filter_by(orcid="0000-0000-0000-001X"))
        own, foreign = Organisation(name="Eigene"), Organisation(name="Fremde")
        db.session.add_all([own, foreign])
        db.session.flush()
        db.session.add(OrganisationMember(org_id=own.id, user_id=admin.id, role="admin"))
        db.session.commit()
        own_id, foreign_id = own.id, foreign.id
    listed = {o["id"] for o in _get(api, "/monitoring", token).get_json()["orgs"]}
    assert own_id in listed and foreign_id not in listed
    named = _get(api, f"/monitoring?org={foreign_id}", token)
    assert named.status_code == 200 and named.get_json()["feedback"] is None        # still readable when named
    with app.app_context():
        admin = db.session.scalar(db.select(User).filter_by(orcid="0000-0000-0000-001X"))
        db.session.execute(db.delete(OrganisationMember).where(OrganisationMember.org_id == own_id))
        assert "monitoring:read" in api_tokens.offered(admin)
        assert "monitoring:read" not in api_tokens.offered(admin, oauth=True)          # never through OAuth
        assert admin.is_admin
        db.session.commit()
    # taken out of ADMIN_ORCIDS: the token ends at once, though the column still says admin (the API never signs in)
    monkeypatch.setitem(app.config, "ADMIN_ORCIDS", type(app.config["ADMIN_ORCIDS"])(
        o for o in app.config["ADMIN_ORCIDS"] if o != "0000-0000-0000-001X"))
    r = _get(api, "/monitoring", token)
    assert r.status_code == 403 and r.mimetype == "application/problem+json"
    _login_other(app, client)                                                          # no admin at all
    _, none = _create(client, name="Display", scopes=("monitoring:read",))
    assert none is None
    assert "monitoring:read" not in client.get("/account/connections").get_data(as_text=True)
    with app.app_context():                                                            # now admin of an organisation
        org = Organisation(name="Institut")
        db.session.add(org)
        db.session.flush()
        other = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        db.session.add(OrganisationMember(org_id=org.id, user_id=other.id, role="admin"))
        db.session.commit()
        org_id, other_id = org.id, other.id
    _, mine = _create(client, name="Display", scopes=("monitoring:read",))
    r = _get(api, "/monitoring", mine)
    assert r.status_code == 200 and r.get_json()["org"] == {"id": org_id, "name": "Institut"}
    assert r.get_json()["feedback"] is None                                            # not for an organisation
    assert r.get_json()["orgs"] == [{"id": org_id, "name": "Institut"}]                 # only their own
    assert _get(api, f"/monitoring?org={org_id + 1}", mine).status_code == 403          # not another organisation
    assert _get(api, "/monitoring?org=x", mine).status_code == 400
    with app.app_context():
        db.session.execute(db.delete(OrganisationMember).where(OrganisationMember.user_id == other_id))
        db.session.commit()
    assert _get(api, "/monitoring", mine).status_code == 403                           # asked at every request


def test_monitoring_token_brings_the_app_qr(app, client):
    """A new token with "Monitoring lesen" shows, this once, the QR code that sets up the Android app "Askurious
    Dashboard" with the address of /api/v1/monitoring and the token (Ralf 2026-12-16: the monitoring goes through the
    personal tokens); a token without the scope shows none."""
    import json

    from app import api_tokens

    r, token = _create(client, name="Display", scopes=("monitoring:read",))
    page = r.get_data(as_text=True)
    assert token and 'class="token-qr"' in page and "<svg" in page
    text = json.loads(api_tokens.app_setup_text("https://askurious.example/api/v1/monitoring", token))
    assert text == {"askurious": "askurious-dashboard", "v": 2, "url": "https://askurious.example/api/v1/monitoring",
                    "token": token}
    r, token = _create(client, name="Skript", scopes=("surveys:read",))
    assert token and 'class="token-qr"' not in r.get_data(as_text=True)


def test_monitoring_answer_without_the_status_page(app, monkeypatch):
    from app import monitoring_feed

    monkeypatch.setattr(monitoring_feed, "services", lambda: None)
    with app.app_context():
        assert monitoring_feed.api_answer()["services"] is None


def test_a_file_name_cannot_break_its_header(app):
    from app.api import base as api_base

    with app.test_request_context():
        header = api_base.file(b"x", "text/plain", 'A"; filename=evil.exe; x="Ü\\.txt').headers["Content-Disposition"]
    plain = header.split('filename="')[1].split('"')[0]
    assert '"' not in plain and ";" not in plain and "\\" not in plain and "Ü" not in plain
    assert header.endswith("filename*=UTF-8''A%22%3B%20filename%3Devil.exe%3B%20x%3D%22%C3%9C%5C.txt")
