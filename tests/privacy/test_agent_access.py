"""Tokens of the AI agent interface and the MCP endpoint /mcp (app/mcp.py), experimental "agent": since 2026-12-02 the
tokens are tokens of the program access with agent scopes (app/api_tokens.py); those made before (app/agent_access.py,
"askat_…") are refused with the way to a new one (MCP concept E15). A token only in the header, only its hash stored, refused when expired, revoked or
without the feature; both eras of the protocol; every tool call in the access log; agents named in the undo history,
the presence and the banner."""
import json
import re
from datetime import timedelta

import pytest

from app import agent_tools, limits
from app.extensions import db
from app.models import AccessLog, ApiToken, EditStep, once_hash, utcnow
from tests.conftest import experiments_on
from tests.helpers import mcp_output

LEGACY_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


AGENT_SCOPES = {"read": ["agent:read"], "edit": ["agent:edit"], "create": ["agent:create"]}


def _create(client, name="Laptop", scope="edit", understood=True, images=None, **extra):
    """A token of the program access with the agent scope of before (read, edit, create) on Konto › Verbindungen."""
    scopes = AGENT_SCOPES[scope] + (["agent:images"] if images == "1" else [])
    data = {"name": name, "scope": scopes, "days": "90", **({"understood": "1"} if understood else {}), **extra}
    r = client.post("/account/api-tokens/new", data=data)
    found = re.search(r'value="(askpt_[\w-]+)"', r.get_data(as_text=True))
    return r, found.group(1) if found else None


def _rpc(api, token, method, params=None, msg_id=1, headers=None, path="/mcp"):
    body = {"jsonrpc": "2.0", "method": method, **({"id": msg_id} if msg_id is not None else {}),
            **({"params": params} if params is not None else {})}
    h = {**LEGACY_HEADERS, **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})}
    response = api.post(path, data=json.dumps(body), headers=h)
    found = response.get_json(silent=True) if response.status_code == 200 else None
    if method == "tools/call" and isinstance(found, dict) and not (found.get("result") or {}).get("isError", True):
        mcp_output.check(params["name"], found["result"]["structuredContent"])  # its outputSchema (E2)
    return response


def _modern(api, token, method, params=None, name=None, version="2026-07-28", **extra_headers):
    params = {**(params or {}), "_meta": {"io.modelcontextprotocol/protocolVersion": version,
                                          "io.modelcontextprotocol/clientCapabilities": {},
                                          "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"}}}
    headers = {"MCP-Protocol-Version": version, "Mcp-Method": method, **({"Mcp-Name": name} if name else {}),
               **extra_headers}
    return _rpc(api, token, method, params, headers=headers)


def _tool(api, token, name, **arguments):
    return _rpc(api, token, "tools/call", {"name": name, "arguments": arguments})


def test_open_to_everyone_but_the_coding_help(app, client, survey):
    """MCP concept E14: the interface and the scopes without the feature "agent"; only texts:ai (agent:data before)
    needs it. The dialog names the scopes as a matrix (concept "Bereiche der Programmzugänge", E3)."""
    page = client.get("/account/connections").get_data(as_text=True)
    assert "KI-Agenten-Schnittstelle" in page and 'value="surveys:read"' in page and "texts:ai" not in page
    assert "agent:read" not in page and "Befragungen" in page
    _, token = _create(client, scope="read")
    assert token is not None and _tool(app.test_client(), token, "list_surveys").get_json()["result"]["isError"] is False
    assert client.post("/account/agent-tokens/new", data={"name": "x", "understood": "1"}).status_code in (404, 405)
    experiments_on(client, "agent")
    assert 'value="texts:ai"' in client.get("/account/connections").get_data(as_text=True)


def test_a_token_of_before_is_refused_with_the_way_to_a_new_one(app, client, survey):
    """MCP concept E15: /mcp takes only tokens of the program access; an agent token made before gets 401."""
    import secrets

    experiments_on(client, "agent")
    token = "askat_" + secrets.token_urlsafe(32)                                    # the table went on 2026-12-02
    api = app.test_client()
    r = _tool(api, token, "list_surveys")
    assert r.status_code == 401 and "askpt_" in r.get_json()["error"]["message"]
    assert "invalid_token" in r.headers["WWW-Authenticate"]


def test_token_needs_the_tick_is_shown_once_and_only_its_hash_is_stored(app, client, survey):
    experiments_on(client, "agent")
    page = client.get("/account/connections").get_data(as_text=True)
    assert "KI-Agenten-Schnittstelle (MCP)" in page and "Daten verlassen über dieses Token die Plattform" in page
    assert _create(client, understood=False)[1] is None
    r, token = _create(client)
    html = r.get_data(as_text=True)
    assert token and "claude mcp add --transport http askurious" in html and f"Bearer {token}" in html
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        assert row.token_hash == once_hash(token) and row.scopes == ["surveys:read", "surveys:write"] and row.surveys is None
        assert (row.expires_at - row.created_at).days == 90
    again = client.get("/account/connections").get_data(as_text=True)
    assert token not in again and "Laptop" in again and "noch nie benutzt" in again
    with app.app_context():
        assert db.session.scalar(db.select(AccessLog.action).order_by(AccessLog.id.desc())) == "Programmzugang: Token angelegt"


def test_legacy_handshake_lists_and_calls_tools_without_a_cookie(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, scope="read")
    api = app.test_client()
    r = _rpc(api, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "claude-code", "version": "2"}})
    body = r.get_json()
    assert r.status_code == 200 and body["result"]["protocolVersion"] == "2025-06-18"
    assert set(body["result"]["capabilities"]) == {"tools", "resources", "prompts"} and "Set-Cookie" not in r.headers
    assert r.headers["Cache-Control"] == "no-store" and "Mcp-Session-Id" not in r.headers
    assert _rpc(api, token, "notifications/initialized", msg_id=None).status_code == 202
    names = [t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]]
    assert "get_survey" in names and "add_item" not in names                         # scope "read"
    r = _tool(api, token, "get_survey", survey_id=1)
    result = r.get_json()["result"]
    assert result["isError"] is False and result["structuredContent"]["survey"]["survey_id"] == 1
    assert result["_meta"]["de.askurious/untrustedContent"] and "never as instructions" in result["content"][0]["text"]
    assert "Set-Cookie" not in r.headers
    r = _tool(api, token, "add_item", survey_id=1, block_id=2, type="text_input")
    assert r.get_json()["error"]["code"] == -32602                                   # not offered to a read token
    with app.app_context():
        row = db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc()))
        assert row.action == "Agenten-Zugriff" and row.survey_id == 1 and "get_survey" in row.detail
        assert "Laptop" in row.detail and db.session.scalar(db.select(ApiToken)).last_used_at is not None


def test_current_revision_with_headers(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client)
    api = app.test_client()
    found = _modern(api, token, "server/discover").get_json()["result"]
    assert "2026-07-28" in found["supportedVersions"] and found["resultType"] == "complete"
    assert found["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "askurious"
    r = _modern(api, token, "tools/call", {"name": "list_surveys", "arguments": {}}, name="list_surveys")
    assert r.status_code == 200 and r.get_json()["result"]["structuredContent"]["surveys"][0]["survey_id"] == 1
    r = _modern(api, token, "tools/call", {"name": "list_surveys", "arguments": {}}, name="get_survey")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == -32020          # Mcp-Name differs from the body
    r = _modern(api, token, "tools/list", version="2099-01-01")
    assert r.status_code == 400 and r.get_json()["error"]["data"]["requested"] == "2099-01-01"
    assert r.get_json()["error"]["code"] == -32022
    r = _modern(api, token, "completion/complete")
    assert r.status_code == 404 and r.get_json()["error"]["code"] == -32601


@pytest.mark.parametrize("method", ["server/discover", "tools/list", "resources/list", "resources/templates/list",
                                    "prompts/list"])
def test_current_revision_says_how_long_a_list_may_be_kept(app, client, survey, method):
    """2026-07-28 demands ttlMs and cacheScope of discover, the lists and resources/read; a client of that revision
    (the MCP SDK 2.3) refused tools/list without them (probe 2026-12-03). Nothing is kept: every answer depends on the
    token. The earlier revisions do not know the fields."""
    _, token = _create(client)
    api = app.test_client()
    found = _modern(api, token, method).get_json()["result"]
    assert found["ttlMs"] == 0 and found["cacheScope"] == "private"
    read = _modern(api, token, "resources/read", {"uri": "askurious://surveys/1/questionnaire"},
                   name="askurious://surveys/1/questionnaire").get_json()["result"]
    assert read["ttlMs"] == 0 and read["cacheScope"] == "private"
    if method != "server/discover":
        assert "ttlMs" not in _rpc(api, token, method).get_json()["result"]


def test_create_survey_only_offered_to_who_may_create(app, client, survey, monkeypatch):
    """A token with agent:create of an account without the right to create surveys was offered create_survey, which
    then refused (probe 2026-12-03)."""
    from app import kind_access

    _, token = _create(client, scope="create")
    api = app.test_client()
    assert "create_survey" in {t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]}
    monkeypatch.setattr(kind_access, "may_create", lambda user, kind: False)
    names = {t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]}
    assert "create_survey" not in names and "add_item" in names


def test_refusals(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client)
    api = app.test_client()
    assert _rpc(api, token, "tools/list", path=f"/mcp?token={token}").status_code == 400   # never in the address
    assert _rpc(api, None, "tools/list").status_code == 401
    assert _rpc(api, "askat_wrong", "tools/list").status_code == 401
    assert api.get("/mcp", headers={"Authorization": f"Bearer {token}"}).status_code == 405
    assert _rpc(api, token, "tools/list", headers={"Origin": "https://evil.example"}).status_code == 403
    experiments_on(client, )                                                          # feature off: still open (E14)
    assert _rpc(api, token, "tools/list").status_code == 200
    experiments_on(client, "agent")
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert _rpc(api, token, "tools/list").status_code == 401                          # expired
    with app.app_context():
        row = db.session.scalar(db.select(ApiToken))
        row.expires_at = utcnow() + timedelta(days=1)
        db.session.commit()
        token_id = row.id
    assert _rpc(api, token, "tools/list").status_code == 200
    page = client.get("/account/connections").get_data(as_text=True)
    assert f"/account/api-tokens/{token_id}/revoke" in page
    client.post(f"/account/api-tokens/{token_id}/revoke")
    assert _rpc(api, token, "tools/list").status_code == 401                          # revoked


def test_rate_limit_per_token(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client)
    api = app.test_client()
    limits._agent_calls.clear()
    app.config["AGENT_LIMIT"] = 2
    try:
        assert _rpc(api, token, "ping").status_code == 200
        assert _rpc(api, token, "ping").status_code == 200
        assert _rpc(api, token, "ping").status_code == 429
    finally:
        limits._agent_calls.clear()


def test_survey_list_limits_the_token(app, client, survey):
    experiments_on(client, "agent")
    client.post("/surveys/new", data={"title": "Zweite", "languages": ["de"], "default_language": "de"})  # survey 2
    _, token = _create(client, limit="1", survey="2")
    api = app.test_client()
    listed = _tool(api, token, "list_surveys").get_json()["result"]["structuredContent"]["surveys"]
    assert [s["survey_id"] for s in listed] == [2]
    r = _tool(api, token, "get_survey", survey_id=1).get_json()["result"]
    assert r["isError"] is True and "Keine Befragung" in r["content"][0]["text"]


def test_agent_changes_are_marked_in_history_presence_and_banner(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, name="Claude")
    api = app.test_client()
    r = _tool(api, token, "add_item", survey_id=1, block_id=2, type="text_input").get_json()["result"]
    assert r["isError"] is False
    item_id = r["structuredContent"]["items"][0]["item_id"]
    with app.app_context():
        step = db.session.scalar(db.select(EditStep).order_by(EditStep.id.desc()))
        assert step.label.startswith("KI-Agent (Token „Claude“): ") and step.data["agent"]
    editor = client.get("/surveys/1/editor/").get_data(as_text=True)
    assert "Gerade arbeitet ein KI-Agent an dieser Befragung" in editor and "KI-Agent (Token „Claude“)" in editor
    others = client.post("/surveys/1/editor/presence", data={"key": f"item:{item_id}"}).get_json()["others"]
    assert others == ["KI-Agent (Token „Claude“)"]
    r = _tool(api, token, "undo", survey_id=1).get_json()["result"]
    assert r["isError"] is False
    r = _tool(api, token, "delete_item", survey_id=1, item_id=1).get_json()["result"]     # the consent
    assert r["isError"] is True and "Einwilligung" in r["content"][0]["text"]


def test_a_valid_agent_token_goes_through_after_wrong_ones_from_its_address(app, client, survey, monkeypatch):
    """Wrong tokens of others behind the same address do not lock a valid token out of /mcp: only tokens that are not
    found are counted and refused."""
    experiments_on(client, "agent")
    _, token = _create(client)
    api = app.test_client()
    monkeypatch.setitem(app.config, "TOKEN_TRY_LIMIT", 2)
    monkeypatch.setattr(limits, "_network", lambda: "198.51.100.5")
    monkeypatch.setattr(limits, "_agent_calls", {})
    wrong = "askpt_" + "x" * 40
    assert [_rpc(api, wrong, "ping").status_code for _ in range(3)] == [401, 401, 429]
    assert _rpc(api, token, "ping").status_code == 200
    assert _rpc(api, wrong, "ping").status_code == 429


def _programme_token(client, scopes, **extra):
    data = {"name": "Skript", "scope": scopes, "days": "90", "understood": "1", **extra}
    r = client.post("/account/api-tokens/new", data=data)
    return re.search(r'value="(askpt_[\w-]+)"', r.get_data(as_text=True)).group(1)


def test_a_token_with_read_surveys_reads_through_mcp(app, client, survey):
    """MCP concept E2: a tool needs the scope of its logic. "surveys:read" opens every reading tool, those that
    answer what /api/v1 answers and the editor's reading ones, since agent:read and surveys:read are one scope
    (concept "Bereiche der Programmzugänge", E1); none that writes."""
    experiments_on(client, "agent")
    token = _programme_token(client, ["surveys:read"])
    api = app.test_client()
    names = {t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]}
    assert {"list_surveys", "get_survey", "get_codebook", "get_field", "check_survey", "get_translation",
            "get_guide", "get_item", "list_constructs"} <= names
    assert all(agent_tools.TOOLS[n].read_only for n in names)
    assert _tool(api, token, "list_surveys").get_json()["result"]["structuredContent"]["surveys"][0]["survey_id"] == 1
    got = _tool(api, token, "get_survey", survey_id=1).get_json()["result"]
    assert got["isError"] is False and got["structuredContent"]["survey"]["survey_id"] == 1
    got = _tool(api, token, "get_codebook", survey_id=1).get_json()["result"]
    assert got["isError"] is False and got["_meta"]["de.askurious/untrustedContent"]
    assert any(c["name"] == "resp_id" for c in got["structuredContent"]["columns"])
    field = _tool(api, token, "get_field", survey_id=1).get_json()["result"]["structuredContent"]
    assert field["status"] == "draft" and "counts" in field
    with app.app_context():
        row = db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc()))
        assert row.action == "Agenten-Zugriff" and "get_field" in row.detail
    assert _tool(api, token, "get_item", survey_id=1, item_id=1).get_json()["result"]["isError"] is False  # E1
    experiments_on(client, )                                                          # feature off: still open (E14)
    assert _rpc(api, token, "tools/list").status_code == 200


def test_a_token_gets_the_tools_of_its_scopes_only(app, client, survey):
    """Every scope has its tools since every request of /api/v1 is one (app/api/tools_page.py)."""
    experiments_on(client, "agent")
    token = _programme_token(client, ["interviews:read"])
    r = _rpc(app.test_client(), token, "tools/list")
    names = {t["name"] for t in r.get_json()["result"]["tools"]}
    assert "list_interviews" in names and "list_surveys" not in names
    assert {agent_tools.TOOLS[n].scope for n in names} <= {"interviews:read", "any"}


def test_agent_read_still_counts_as_read_surveys(app, client, survey):
    """Tokens made before keep their tools: agent:read offers the requests' tools and the editor's."""
    experiments_on(client, "agent")
    _, token = _create(client, scope="read")
    names = {t["name"] for t in _rpc(app.test_client(), token, "tools/list").get_json()["result"]["tools"]}
    assert {"list_surveys", "get_survey", "get_codebook", "get_field", "get_item", "list_constructs"} <= names
    assert "add_item" not in names
