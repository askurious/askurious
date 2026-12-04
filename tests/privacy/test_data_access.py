"""The token downloads for R and Python (app/data_access_page.py): the CSV, .rds and codebook files with a token of the
programme access (scope "data:read") in the Authorization header, the access log and the limits. The read tokens of
one survey that came before went on 2026-12-02; _create makes a programme access token limited to the survey."""
from datetime import datetime, timedelta

from werkzeug.datastructures import MultiDict

from app import limits
from app.extensions import db
from app.models import AccessLog, ApiToken, Response, Survey, SurveyMember, User, UserLogin, once_hash, utcnow
from tests.accounts.test_roles import OTHER, _join, _login_other
from tests.conftest import add
from tests.exports.test_rds import read

API = "/api/v1/surveys/1"


def _answers(app, client):
    add(client, "single_choice")                                    # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([
        ("code", "gender"), ("question", "Geschlecht?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "weiblich"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "männlich")]))
    with app.app_context():
        s = db.session.get(Survey, 1)
        for g in ("1", "2"):
            s.responses.append(Response(status=Response.COMPLETED, completed_at=datetime(2026, 9, 2),
                                        started_at=datetime(2026, 9, 2), answers={"2": g}))
        db.session.add(Response(survey_id=1, status=Response.COMPLETED, completed_at=datetime(2026, 9, 2),
                                started_at=datetime(2026, 9, 2), answers={"2": "1"}, source="dummy", is_preview=True))
        db.session.commit()


def _create(client, name="Laptop", days=90, survey_id=1):
    """A token of the programme access with the scope "data:read" for one survey, of the person signed in on `client`:
    (None, token)."""
    import secrets

    with client.session_transaction() as sess:
        uid = int(str(sess["_user_id"]).split(".")[0])
    token = "askpt_" + secrets.token_urlsafe(32)
    with client.application.app_context():
        now = utcnow()
        db.session.add(ApiToken(user_id=uid, name=name, token_hash=once_hash(token), scopes=["data:read"],
                                surveys=[survey_id], created_at=now, expires_at=now + timedelta(days=days)))
        db.session.commit()
    return None, token


def _get(client, path, token, **kw):
    return client.get(path, headers={"Authorization": f"Bearer {token}"}, **kw)


def _api(app):
    """A client without a session: a script."""
    return app.test_client()


def test_the_export_page_points_to_the_account(app, client, survey):
    page = client.get("/surveys/1/data").get_data(as_text=True)
    assert "Programmzugang" in page and "/account/connections#programmzugaenge" in page and "dlg-tokens" not in page
    assert client.post("/surveys/1/data-access/new", data={"name": "x"}).status_code in (404, 405)  # no form any more
    assert client.post("/surveys/1/data-access/1/revoke").status_code in (404, 405)


def test_csv_equals_the_export_button_and_rds_works(app, client, survey):
    _answers(app, client)
    _, token = _create(client)
    api = _api(app)
    r = _get(api, f"{API}/data.csv", token)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store" and "Set-Cookie" not in r.headers
    assert r.data == client.get("/surveys/1/export/data.csv").data
    # the choices of the export page: separator, sources, marked ones
    for query in ("?sep=semicolon", "?source=real", "?source=real&source=dummy&all=1&drop=1"):
        assert _get(api, f"{API}/data.csv{query}", token).data == client.get(f"/surveys/1/export/data.csv{query}").data, query
    assert _get(api, f"{API}/data.csv?source=real", token).data.count(b"\r\n") == 3   # header and two real ones
    assert _get(api, f"{API}/codebook.csv", token).data == client.get("/surveys/1/export/codebook.csv").data
    r = _get(api, f"{API}/data.rds", token)
    assert r.status_code == 200 and r.headers["Content-Disposition"].endswith('.rds"')
    assert r.data == client.get("/surveys/1/export/data.rds").data
    values, attrs = read(r.data)["gender"]
    assert sorted(values) == [1.0, 1.0, 2.0] and attrs["label"][0] == ["Geschlecht?"]
    with app.app_context():
        assert db.session.scalar(db.select(ApiToken)).last_used_at is not None


def test_wrong_missing_or_foreign_tokens_are_refused(app, client, survey):
    _, token = _create(client)
    api = _api(app)
    assert api.get(f"{API}/data.csv").status_code == 401
    assert api.get(f"{API}/data.csv").headers["WWW-Authenticate"].startswith("Bearer")
    assert _get(api, f"{API}/data.csv", token + "x").status_code == 401
    assert api.get(f"{API}/data.csv", headers={"Authorization": f"Basic {token}"}).status_code == 401
    # never in the address, not even together with a right header
    assert api.get(f"{API}/data.csv?token={token}").status_code == 400
    assert _get(api, f"{API}/data.csv?access_token={token}", token).status_code == 400
    # a token of another survey
    client.post("/surveys/new", data={"title": "Zweite", "languages": ["de"], "default_language": "de"})
    assert _get(api, "/api/v1/surveys/2/data.csv", token).status_code == 404
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(AccessLog.id))) == 0   # refusals are not written down


def test_expired_and_revoked_tokens_stop(app, client, survey):
    _, token = _create(client)
    api = _api(app)
    assert _get(api, f"{API}/data.csv", token).status_code == 200
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert _get(api, f"{API}/data.csv", token).status_code == 401
    _, second = _create(client, name="Server")
    with app.app_context():
        second_id = db.session.scalar(db.select(ApiToken.id).filter_by(name="Server"))
    client.post(f"/account/api-tokens/{second_id}/revoke")
    assert _get(api, f"{API}/data.csv", second).status_code == 401


def test_a_lost_right_stops_the_token(app, client, survey):
    _join(app, "editor")
    _login_other(app, client)
    _, token = _create(client)
    api = _api(app)
    assert _get(api, f"{API}/data.csv", token).status_code == 200
    with app.app_context():                                       # back to "Ansehen": the token stops at once
        db.session.scalar(db.select(SurveyMember).filter_by(orcid=OTHER)).role = "viewer"
        db.session.commit()
    assert _get(api, f"{API}/data.csv", token).status_code == 403
    with app.app_context():                                       # removed from the survey
        db.session.delete(db.session.scalar(db.select(SurveyMember).filter_by(orcid=OTHER)))
        db.session.commit()
    assert _get(api, f"{API}/data.csv", token).status_code == 404


def test_blocked_or_deleted_account_and_deleted_survey(app, client, survey):
    _join(app, "editor")
    _login_other(app, client)
    _, token = _create(client)
    api = _api(app)
    with app.app_context():
        other = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        db.session.add(UserLogin(user_id=other.id, status=UserLogin.BLOCKED))
        db.session.commit()
    assert _get(api, f"{API}/data.csv", token).status_code == 403
    # the survey goes: the token reaches nothing any more
    from app import lifecycle

    with app.app_context(), app.test_request_context():
        db.session.execute(db.delete(UserLogin).where(UserLogin.status == UserLogin.BLOCKED))
        lifecycle.delete(db.session.get(Survey, 1), force=True)
        db.session.commit()
    assert _get(api, f"{API}/data.csv", token).status_code == 404


def test_account_deletion_takes_its_tokens(app, client, survey):
    from app import accounts

    _join(app, "editor")
    _login_other(app, client)
    _create(client)
    with app.app_context():
        other = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        with app.test_request_context():
            accounts.delete(other, by="admin")
        assert db.session.scalar(db.select(db.func.count(ApiToken.id))) == 0


def test_access_log_names_the_token(app, client, survey):
    _, token = _create(client, name="Laptop")
    api = _api(app)
    _get(api, f"{API}/data.csv?source=real", token)
    _get(api, f"{API}/data.rds", token)
    _get(api, f"{API}/data.csv", token + "x")                          # refused: not written down
    with app.app_context():
        token_id = db.session.scalar(db.select(ApiToken.id))
    client.post(f"/account/api-tokens/{token_id}/revoke")
    with app.app_context():
        rows = [(r.action, r.survey_code, r.detail, r.who) for r in db.session.scalars(db.select(AccessLog).order_by(AccessLog.id))]
    assert [r[0] for r in rows] == ["Datenexport CSV (Token)", "Datenexport .rds (Token)", "Programmzugang: Token widerrufen"]
    assert all("Token „Laptop“" in r[2] and "Philipp" in r[3] for r in rows) and rows[0][1] == rows[1][1] == "1"
    assert "source=real" in rows[0][2]


def test_downloads_per_token_and_wrong_tokens_are_limited(app, client, survey, monkeypatch):
    monkeypatch.setitem(app.config, "TOKEN_LIMIT", 2)
    monkeypatch.setattr(limits, "_tokens", {})
    _, token = _create(client)
    api = _api(app)
    assert [_get(api, f"{API}/codebook.csv", token).status_code for _ in range(3)] == [200, 200, 429]
    monkeypatch.setitem(app.config, "TOKEN_TRY_LIMIT", 2)
    monkeypatch.setattr(limits, "_network", lambda: "198.51.100.5")  # one sender; counted in the database (audit 2026-10-13)
    assert [_get(api, f"{API}/data.csv", "falsch").status_code for _ in range(3)] == [401, 401, 429]
    assert _get(api, f"{API}/data.csv", token).status_code == 429                   # this sender waits
    assert "Retry-After" in _get(api, f"{API}/data.csv", token).headers


def test_researcher_side_only(app, client, survey):
    from app import hosts

    assert hosts.side_of("data_access.api_csv") == hosts.RESEARCHER
    app.config.update(SIDE="participant", PARTICIPANT_BASE_URL="https://ask.example.org")
    assert _get(app.test_client(), f"{API}/data.csv", "egal").status_code == 404


def test_not_for_a_live_vote(app, client, survey):
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.live = {}
        db.session.commit()
    assert "Programmzugang" not in client.get("/surveys/1/data").get_data(as_text=True)
    _, token = _create(client)
    assert _get(_api(app), f"{API}/data.csv", token).status_code == 404


def test_token_needs_the_current_terms_of_use(app, client, survey):
    """Code review 2026-10-15, H8: a data token kept working after the terms changed, unlike an agent token. Now it
    answers 403 with a hint until its person accepts them."""
    _answers(app, client)
    _, token = _create(client)
    assert _get(_api(app), f"{API}/data.csv", token).status_code == 200
    with app.app_context():
        db.session.get(User, 1).terms_version = "2000-01-01"           # terms changed since
        db.session.commit()
    r = _get(_api(app), f"{API}/data.csv", token)
    assert r.status_code == 403 and "Nutzungsbedingungen" in r.get_json()["error"]
    client.post("/terms/", data={"accept": "1"})
    assert _get(_api(app), f"{API}/data.csv", token).status_code == 200


def test_a_valid_token_goes_through_after_wrong_ones_from_its_address(app, client, survey, monkeypatch):
    """The token is looked up before the limit on wrong tokens per sender: someone else's wrong tokens behind the same
    address (a shared network, NAT) do not lock a valid token out. Only tokens that are not found are counted."""
    monkeypatch.setitem(app.config, "TOKEN_TRY_LIMIT", 2)
    monkeypatch.setattr(limits, "_network", lambda: "198.51.100.5")  # one sender for everyone
    monkeypatch.setattr(limits, "_tokens", {})
    _, token = _create(client)
    api = _api(app)
    assert [_get(api, f"{API}/codebook.csv", "falsch").status_code for _ in range(4)] == [401, 401, 429, 429]
    assert _get(api, f"{API}/codebook.csv", token).status_code == 200
    assert _get(api, f"{API}/codebook.csv", "falsch").status_code == 429                # the wrong ones still wait


def test_a_token_bound_to_mcp_or_a_page_of_another_address_gets_no_file(app, client, survey):
    """A token a program asked for /mcp only (RFC 8707) reads aggregates there, never the data set; a page of another
    address is refused as on the rest of /api/v1."""
    from app import brand

    _answers(app, client)
    _, token = _create(client)
    script = app.test_client()
    auth = {"Authorization": f"Bearer {token}"}
    assert script.get(f"{API}/data.csv", headers={**auth, "Origin": "https://evil.example"}).status_code == 403
    assert script.get(f"{API}/data.csv", headers={**auth, "Origin": "http://localhost"}).status_code == 200
    with app.app_context(), app.test_request_context():
        db.session.scalar(db.select(ApiToken)).resource = brand.public_base() + "/mcp"
        db.session.commit()
    for path in ("data.csv", "data.rds", "codebook.csv", "results.zip"):
        assert script.get(f"{API}/{path}", headers=auth).status_code == 401, path
