"""OAuth for MCP clients (MCP concept E11; app/oauth.py, app/oauth_clients.py): the protected resources describe
themselves (RFC 9728) and /mcp names that description in its 401; a program may name itself by a client-ID metadata
document, let in only from a domain the platform's admins listed; agent scopes may be asked; the resource a token was
asked for (RFC 8707) binds it, so a token for /mcp does not open /api/v1; still no refresh tokens."""
import base64
import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit

from app.extensions import db
from app.models import ApiToken, OAuthClient
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import _rpc

DOC = "https://agent.example.org/oauth/client.json"
BACK = "http://127.0.0.1:8765/callback"


def _pkce():
    verifier = "v" * 50
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def _document(monkeypatch, body=None):
    from app import oauth_clients, webservice

    oauth_clients._cache.clear()
    found = body or {"client_id": DOC, "client_name": "Ein Agent", "redirect_uris": [BACK]}
    calls = []

    def fetch_full(method, url, body=None, headers=None, timeout=None, max_bytes=None):
        calls.append(url)
        return 200, {}, json.dumps(found).encode()

    monkeypatch.setattr(webservice, "fetch_full", fetch_full)
    return calls


def _base(app):
    from app import brand

    with app.test_request_context():
        return brand.public_base()


def test_the_resources_describe_themselves(app, client, survey):
    api = app.test_client()
    base = _base(app)
    mcp = api.get("/.well-known/oauth-protected-resource/mcp").get_json()
    assert mcp["resource"] == base + "/mcp" and mcp["authorization_servers"] == [base]
    assert "surveys:write" in mcp["scopes_supported"] and "agent:read" not in mcp["scopes_supported"]
    assert api.get("/.well-known/oauth-protected-resource").get_json() == mcp
    rest = api.get("/.well-known/oauth-protected-resource/api/v1").get_json()
    assert rest["resource"] == base + "/api/v1" and "surveys:create" in rest["scopes_supported"] \
        and "agent:read" not in rest["scopes_supported"]
    server = api.get("/.well-known/oauth-authorization-server").get_json()
    assert server["client_id_metadata_document_supported"] is True and "surveys:write" in server["scopes_supported"]
    assert "refresh_token" not in server["grant_types_supported"]
    r = _rpc(api, None, "tools/list")
    assert r.status_code == 401 and 'resource_metadata="' + base + '/.well-known/oauth-protected-resource/mcp"' in \
        r.headers["WWW-Authenticate"]


def test_a_client_named_by_its_document_only_from_a_listed_domain(app, client, survey, monkeypatch):
    calls = _document(monkeypatch)
    experiments_on(client, "agent")
    base = _base(app)
    verifier, challenge = _pkce()
    query = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "scope": "agent:read",
             "state": "s", "code_challenge": challenge, "code_challenge_method": "S256", "resource": base + "/mcp"}
    assert client.get("/oauth/authorize", query_string=query).status_code == 400      # domain not listed
    assert calls == []                                                                 # nothing fetched then
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    page = client.get("/oauth/authorize", query_string=query)
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "Ein Agent" in text and "agent.example.org" in text
    assert "an seinen Anbieter" in text and base + "/mcp" in text
    assert client.get("/oauth/authorize", query_string={**query, "redirect_uri": "https://evil.example/cb"}).status_code == 400
    assert client.get("/oauth/authorize", query_string={**query, "resource": "https://elsewhere.example/mcp"}) \
        .status_code == 302                                                            # invalid_target back to it
    r = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items()), data={"answer": "allow", "scope": query["scope"].split()})
    code = parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]
    api = app.test_client()
    answer = api.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "client_id": DOC,
                                            "redirect_uri": BACK, "code_verifier": verifier,
                                            "resource": base + "/mcp"}).get_json()
    token = answer["access_token"]
    assert answer["scope"] == "surveys:read" and "refresh_token" not in answer           # asked with its old name
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        assert row.resource == base + "/mcp"
        assert db.session.get(OAuthClient, row.client_id).metadata_url == DOC
    assert _rpc(api, token, "tools/list").status_code == 200                           # bound to /mcp
    assert api.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    client.post("/admin/programs/domains/1/remove")
    assert client.get("/oauth/authorize", query_string=query).status_code == 400


def test_a_document_that_does_not_name_itself_is_refused(app, client, survey, monkeypatch):
    _document(monkeypatch, {"client_id": "https://other.example.org/x.json", "redirect_uris": [BACK]})
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    _, challenge = _pkce()
    query = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "code_challenge": challenge,
             "code_challenge_method": "S256"}
    r = client.get("/oauth/authorize", query_string=query)
    assert r.status_code == 400 and "ungültig" in r.get_data(as_text=True)


def test_the_person_picks_the_scopes(app, client, survey, monkeypatch):
    """An MCP client asks for every scope the resource names (the MCP SDK 2.3, probe 2026-12-03): the 401 of /mcp
    suggests the scopes of the tools without the answer texts for coding, /mcp names only the scopes of its tools, and
    the person unticks on the consent page what the program shall not get; agent:data stays unticked until ticked."""
    from app import api_tokens

    _document(monkeypatch)
    experiments_on(client, "agent")
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    base = _base(app)
    challenge = _rpc(app.test_client(), None, "tools/list").headers["WWW-Authenticate"]
    asked = challenge.split('scope="')[1].split('"')[0].split()
    assert "surveys:write" in asked and "texts:ai" not in asked and "audio:read" in asked  # every request is a tool
    mcp = app.test_client().get("/.well-known/oauth-protected-resource/mcp").get_json()
    assert mcp["scopes_supported"] == list(api_tokens.MCP_SCOPES) and "monitoring:read" not in mcp["scopes_supported"]
    verifier, pkce = _pkce()
    query = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "scope": " ".join(mcp["scopes_supported"]),
             "state": "s", "code_challenge": pkce, "code_challenge_method": "S256", "resource": base + "/mcp"}
    page = client.get("/oauth/authorize", query_string=query).get_data(as_text=True)
    assert re.search(r'value="surveys:write"[^>]*checked', page) and not re.search(r'value="texts:ai"[^>]*checked', page)
    url = "/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in query.items())
    nothing = client.post(url, data={"answer": "allow"})
    assert "error=access_denied" in nothing.headers["Location"]                       # nothing ticked: nothing given
    r = client.post(url, data={"answer": "allow", "scope": ["surveys:read", "agent:read", "audio:read"]})
    code = parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]
    answer = app.test_client().post("/oauth/token", data={"grant_type": "authorization_code", "code": code,
                                                          "client_id": DOC, "redirect_uri": BACK,
                                                          "code_verifier": verifier}).get_json()
    assert answer["scope"] == "surveys:read audio:read"            # agent:read is surveys:read


def test_registered_programs_may_ask_agent_scopes(app, client, survey):
    client.post("/admin/programs/new", data={"name": "Agent", "redirect_uris": BACK, "scope": ["agent:read"]})
    with app.app_context():
        assert db.session.scalar(db.select(OAuthClient)).scopes == ["surveys:read"]   # stored in today's name


def test_a_document_address_longer_than_its_column_is_refused(app, client, survey, monkeypatch):
    long_doc = "https://app.example.org/" + "x" * 500 + ".json"
    _document(monkeypatch, {"client_id": long_doc, "redirect_uris": [BACK]})
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    _, challenge = _pkce()
    query = {"response_type": "code", "client_id": long_doc, "redirect_uri": BACK, "code_challenge": challenge,
             "code_challenge_method": "S256"}
    assert client.get("/oauth/authorize", query_string=query).status_code == 400


def test_the_consent_page_may_send_its_form_on_to_the_program(app, client, survey, monkeypatch):
    """The answer of the consent page redirects to the program's redirect_uri; without its origin in form-action the
    browser stops that redirect and "Zulassen" (and "Ablehnen") do nothing (Ralf, 2026-12-12, claude.ai). Only that
    page names the origin, and only the one validated redirect_uri, loopback addresses of local programs included."""
    _document(monkeypatch, {"client_id": DOC, "client_name": "Ein Agent",
                            "redirect_uris": [BACK, "https://claude.example.org/api/mcp/auth_callback"]})
    experiments_on(client, "agent")
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    _, challenge = _pkce()
    query = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "scope": "agent:read", "state": "s",
             "code_challenge": challenge, "code_challenge_method": "S256", "resource": _base(app) + "/mcp"}

    def form_action(response):
        policy = response.headers["Content-Security-Policy"]
        return next(p for p in policy.split(";") if p.strip().startswith("form-action")).split()[1:]

    page = client.get("/oauth/authorize", query_string=query)
    assert page.status_code == 200 and "http://127.0.0.1:8765" in form_action(page)
    page = client.get("/oauth/authorize", query_string={**query, "redirect_uri": "https://claude.example.org/api/mcp/auth_callback"})
    assert page.status_code == 200 and "https://claude.example.org" in form_action(page)
    assert "http://127.0.0.1:8765" not in form_action(page) and "https:" not in form_action(page)
    other = form_action(client.get("/admin/database"))
    assert "https://claude.example.org" not in other and "http://127.0.0.1:8765" not in other
    refused = client.get("/oauth/authorize", query_string={**query, "redirect_uri": "https://evil.example/cb"})
    assert refused.status_code == 400 and "https://evil.example" not in form_action(refused)


def test_a_local_program_may_come_back_on_any_port(app, client, survey, monkeypatch):
    """Programs on the person's computer (Codex CLI and others) open a free port only at sign-in, so their metadata
    document names the loopback address without it or with another one; RFC 8252 7.3: any port counts there, but
    scheme, host, path and query must match, and only on loopback (Ralf, 2026-12-14)."""
    _document(monkeypatch, {"client_id": DOC, "client_name": "Ein Agent",
                            "redirect_uris": ["http://127.0.0.1/callback", "http://localhost:3000/cb",
                                              "https://agent.example.org/cb"]})
    experiments_on(client, "agent")
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    base = _base(app)
    verifier, challenge = _pkce()
    query = {"response_type": "code", "client_id": DOC, "scope": "agent:read", "state": "s",
             "code_challenge": challenge, "code_challenge_method": "S256", "resource": base + "/mcp"}

    def status(uri):
        return client.get("/oauth/authorize", query_string={**query, "redirect_uri": uri}).status_code

    assert status("http://127.0.0.1:54321/callback") == 200
    assert status("http://127.0.0.1/callback") == 200
    assert status("http://localhost:4100/cb") == 200
    assert status("http://127.0.0.1:54321/other") == 400                               # other path
    assert status("http://127.0.0.1:54321/callback?x=1") == 400                        # other query
    assert status("http://localhost:54321/callback") == 400                            # other loopback host
    assert status("http://127.0.0.1.evil.example:54321/callback") == 400
    assert status("https://agent.example.org:8443/cb") == 400                          # https keeps its port
    assert status("http://127.0.0.1:notaport/callback") == 400
    uri = "http://127.0.0.1:54321/callback"

    def code():
        r = client.post("/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in {**query, "redirect_uri": uri}.items()),
                        data={"answer": "allow", "scope": ["agent:read"]})
        assert r.headers["Location"].startswith(uri + "?")
        return parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]

    def exchange(back):
        return app.test_client().post("/oauth/token", data={
            "grant_type": "authorization_code", "code": code(), "client_id": DOC, "redirect_uri": back,
            "code_verifier": verifier, "resource": base + "/mcp"})

    assert exchange("http://127.0.0.1:1/callback").status_code == 400                 # the code keeps its port
    answer = exchange(uri)
    assert answer.status_code == 200 and answer.get_json()["access_token"]
