"""Webhooks (app/webhooks.py) and programs with sign-in through OAuth 2.1 (app/oauth.py; api-konzept.md E3, E10):
only admins make webhooks, the address is checked, an event leaves a job and the notification is signed and carries no
content; a registered program gets a token of the person only with PKCE, the registered address and the person's yes."""
import base64
import hashlib
import hmac
import json
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from app.extensions import db
from app.models import ApiToken, OAuthClient, Survey, Webhook
from tests.accounts.test_roles import _join, _login_other

URL = "https://programm.example.org/hook"


def _hook(client, url=URL, events=("response.completed",)):
    r = client.post("/surveys/1/webhooks/new", data={"url": url, "event": list(events)})
    found = re.search(r'value="(whsec_[\w-]+)"', r.get_data(as_text=True))
    return r, found.group(1) if found else None


def test_admins_make_webhooks_with_a_checked_address(app, client, survey):
    assert _hook(client, url="http://programm.example.org/hook")[1] is None            # https only
    assert _hook(client, events=())[1] is None
    r, key = _hook(client)
    assert key and "Askurious-Signature" in r.get_data(as_text=True)
    with app.app_context():
        row = db.session.scalar(db.select(Webhook))
        assert row.url == URL and row.events == ["response.completed"] and key not in row.secret
        assert db.session.get(Survey, 1).webhooks_on is True
        hook_id = row.id
    assert URL in client.get("/surveys/1/data").get_data(as_text=True)
    client.post(f"/surveys/1/webhooks/{hook_id}/delete")
    with app.app_context():
        assert db.session.scalar(db.select(Webhook)) is None and db.session.get(Survey, 1).webhooks_on is False


def test_an_editor_makes_no_webhook(app, client, survey):
    _join(app, "editor")
    _login_other(app, client)
    assert client.post("/surveys/1/webhooks/new", data={"url": URL, "event": "response.completed"}).status_code in (302, 403)
    with app.app_context():
        assert db.session.scalar(db.select(Webhook)) is None


def test_an_event_leaves_a_job_and_the_notification_is_signed(app, client, survey, monkeypatch):
    from app import background_jobs, webhooks, webservice

    _, key = _hook(client, events=("response.completed", "survey.closed"))
    left = []
    monkeypatch.setattr(background_jobs, "enqueue", lambda kind, **kw: left.append((kind, kw)) or True)
    with app.app_context():
        webhooks.fire(db.session.get(Survey, 1), "response.completed")
        webhooks.fire(db.session.get(Survey, 1), "transcript.done")  # not asked for: left all the same,
    assert [(k, kw["ref"]) for k, kw in left] == [("webhook", "response.completed"), ("webhook", "transcript.done")]
    left.clear()
    sent = []
    monkeypatch.setattr(webservice, "fetch", lambda method, url, body, headers, timeout=None:
                        sent.append((method, url, body, headers)) or (204, b""))
    with app.app_context(), app.test_request_context():
        webhooks._spread(SimpleNamespace(survey_id=1, ref="response.completed"))
        webhooks._spread(SimpleNamespace(survey_id=1, ref="transcript.done"))            # ... but sent to nobody
        assert [kw["ref"] for _k, kw in left] == [f"{db.session.scalar(db.select(Webhook.id))}:response.completed"]
        webhooks._send(SimpleNamespace(id=7, survey_id=1, ref=left[0][1]["ref"]))
        row = db.session.scalar(db.select(Webhook))
        assert row.last_status == "ok" and row.failures == 0
    method, url, body, headers = sent[0]
    data = json.loads(body)
    assert (method, url, data["event"], data["survey_id"]) == ("POST", URL, "response.completed", 1)
    assert set(data) == {"event", "survey_id", "occurred_at", "delivery"}
    stamp, mac = re.fullmatch(r"t=(\d+),v1=([0-9a-f]+)", headers["Askurious-Signature"]).groups()
    assert hmac.compare_digest(mac, hmac.new(key.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest())


def test_a_failed_notification_is_tried_again(app, client, survey, monkeypatch):
    import pytest

    from app import webhooks, webservice

    _hook(client)
    monkeypatch.setattr(webservice, "fetch", lambda *a, **k: (500, b""))
    with app.app_context():
        hook_id = db.session.scalar(db.select(Webhook.id))
        with pytest.raises(RuntimeError):
            webhooks._send(SimpleNamespace(id=1, survey_id=1, ref=f"{hook_id}:response.completed"))
        assert db.session.get(Webhook, hook_id).failures == 1


def _register(client, uris="http://127.0.0.1:8765/callback", scopes=("surveys:read",)):
    client.post("/admin/programs/new", data={"name": "Auswertung", "redirect_uris": uris, "scope": list(scopes)})


def _pkce():
    verifier = "v" * 50
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def test_a_registered_program_gets_a_token_of_the_person(app, client, survey):
    _register(client)                                                     # the person of the tests is a site admin
    with app.app_context():
        program = db.session.scalar(db.select(OAuthClient))
    assert program is not None, "the admin could not register"
    verifier, challenge = _pkce()
    query = {"response_type": "code", "client_id": program.client_id, "redirect_uri": "http://127.0.0.1:8765/callback",
             "scope": "surveys:read", "state": "xyz", "code_challenge": challenge, "code_challenge_method": "S256"}
    page = client.get("/oauth/authorize", query_string=query)
    assert page.status_code == 200 and "Auswertung" in page.get_data(as_text=True)
    # a foreign address is never a way back
    assert client.get("/oauth/authorize", query_string={**query, "redirect_uri": "https://evil.example/cb"}).status_code == 400
    r = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items()), data={"answer": "allow", "scope": query["scope"].split()})
    back = urlsplit(r.headers["Location"])
    values = parse_qs(back.query)
    assert back.netloc == "127.0.0.1:8765" and values["state"] == ["xyz"]
    api = app.test_client()
    form = {"grant_type": "authorization_code", "code": values["code"][0], "client_id": program.client_id,
            "redirect_uri": "http://127.0.0.1:8765/callback"}
    assert api.post("/oauth/token", data={**form, "code_verifier": "w" * 50}).status_code == 400   # wrong verifier
    assert api.post("/oauth/token", data={**form, "code_verifier": verifier}).get_json()["error"] == "invalid_grant"  # used
    r = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items()), data={"answer": "allow", "scope": query["scope"].split()})
    code = parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]
    token = api.post("/oauth/token", data={**form, "code": code, "code_verifier": verifier}).get_json()
    assert token["token_type"] == "Bearer" and token["scope"] == "surveys:read"
    me = api.get("/api/v1/me", headers={"Authorization": f"Bearer {token['access_token']}"}).get_json()
    assert me["id"] == 1 and me["token"]["name"] == "Auswertung"
    with app.app_context():
        assert db.session.scalar(db.select(ApiToken.client_id)) == program.id
    denied = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items()), data={"answer": "deny"})
    assert "error=access_denied" in denied.headers["Location"]
    meta = app.test_client().get("/.well-known/oauth-authorization-server").get_json()
    assert meta["code_challenge_methods_supported"] == ["S256"] and meta["token_endpoint"].endswith("/oauth/token")


def _code(client, program, challenge):
    query = {"response_type": "code", "client_id": program.client_id, "redirect_uri": "http://127.0.0.1:8765/callback",
             "scope": "surveys:read", "state": "xyz", "code_challenge": challenge, "code_challenge_method": "S256"}
    r = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items()),
                    data={"answer": "allow", "scope": ["surveys:read"]})
    return parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]


def test_a_program_switched_off_and_a_sign_out_everywhere_end_its_codes_and_tokens(app, client, survey):
    from app import account_access

    _register(client)
    with app.app_context():
        program = db.session.scalar(db.select(OAuthClient))
    verifier, challenge = _pkce()
    api = app.test_client()
    form = {"grant_type": "authorization_code", "client_id": program.client_id,
            "redirect_uri": "http://127.0.0.1:8765/callback", "code_verifier": verifier}
    token = api.post("/oauth/token", data={**form, "code": _code(client, program, challenge)}).get_json()["access_token"]
    me = {"Authorization": f"Bearer {token}"}
    assert api.get("/api/v1/me", headers=me).status_code == 200
    waiting = _code(client, program, challenge)                           # a code not yet exchanged
    assert client.post(f"/admin/programs/{program.id}/active", data={"active": "0"}).status_code == 302
    assert api.get("/api/v1/me", headers=me).status_code == 401           # its token stops at once
    assert api.post("/oauth/token", data={**form, "code": waiting}).status_code == 400
    assert client.post(f"/admin/programs/{program.id}/active", data={"active": "1"}).status_code == 302
    assert api.get("/api/v1/me", headers=me).status_code == 200           # on again: the token holds again
    waiting = _code(client, program, challenge)
    with app.app_context():
        account_access.revoke(1)                                          # "Überall abmelden" / new password
        db.session.commit()
    assert api.post("/oauth/token", data={**form, "code": waiting}).get_json()["error"] == "invalid_grant"


def test_only_registered_addresses_and_pkce(app):
    from app import oauth

    assert oauth.redirect_ok("https://a.example/cb") and oauth.redirect_ok("http://127.0.0.1:9/cb")
    assert not oauth.redirect_ok("http://a.example/cb") and not oauth.redirect_ok("https://a.example/cb#x")


def test_a_notification_goes_out_through_the_real_call_with_its_signed_bytes(app, client, survey, monkeypatch):
    """The body of a webhook is bytes (signed as they are): the call sends them unchanged and the hook counts as
    delivered. Before, every delivery stopped inside the call (bytes have no encode)."""
    import io

    import urllib3.connection

    from app import webhooks, webservice

    _hook(client)
    sent = []

    class Connection:
        def __init__(self, *a, **k):
            self.sock = None

        def request(self, method, path, body=None, headers=None, preload_content=False):
            sent.append((method, path, body, headers))

        def getresponse(self):
            return SimpleNamespace(status=204, headers={}, read1=io.BytesIO(b"").read1)

        def close(self):
            pass

    monkeypatch.setattr(webservice, "_public_address", lambda *a: "192.0.2.10")
    monkeypatch.setattr(urllib3.connection, "HTTPSConnection", Connection)
    with app.app_context():
        hook_id = db.session.scalar(db.select(Webhook.id))
        webhooks._send(SimpleNamespace(id=3, survey_id=1, ref=f"{hook_id}:response.completed"))
        row = db.session.get(Webhook, hook_id)
        assert (row.last_status, row.failures) == ("ok", 0)
    method, path, body, headers = sent[0]
    assert (method, path) == ("POST", "/hook") and isinstance(body, bytes)
    assert json.loads(body)["event"] == "response.completed" and headers["Askurious-Signature"].startswith("t=")


def test_a_code_is_redeemed_by_one_request_only(app, client, survey):
    """The code is deleted in the same statement that reads it (DELETE ... RETURNING): of two requests with the same
    code only the one whose statement deleted the row gets a token (2026-12-12)."""
    from app import oauth

    _register(client)
    with app.app_context():
        program = db.session.scalar(db.select(OAuthClient))
    verifier, challenge = _pkce()
    code = _code(client, program, challenge)
    with app.app_context():
        first = oauth.redeem(code)
        second = oauth.redeem(code)                     # the other request, after the first statement
        assert first is not None and first.challenge == challenge and second is None
        db.session.rollback()                           # as if the first request failed: the code is there again
    api = app.test_client()
    form = {"grant_type": "authorization_code", "client_id": program.client_id, "code": code,
            "redirect_uri": "http://127.0.0.1:8765/callback", "code_verifier": verifier}
    assert api.post("/oauth/token", data=form).status_code == 200
    assert api.post("/oauth/token", data=form).get_json()["error"] == "invalid_grant"
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(ApiToken)) == 1
