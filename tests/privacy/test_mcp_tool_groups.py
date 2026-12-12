"""Tool groups of the MCP endpoint (MCP round 3, E2; app/agent_tools.GROUPS): /mcp?tools=read,design offers only the
tools of these groups, the resources behind them and the prompts that need nothing else; a tool outside is refused,
an unknown group too. Without a choice everything stays as before. The address stays /mcp, so a token bound to …/mcp
(RFC 8707) holds with any choice, and the description of the resource and the 401 stay the same."""
from urllib.parse import parse_qs, urlsplit

from app import agent_tools
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import LEGACY_HEADERS, _rpc
from tests.privacy.test_mcp_survey_tools import _token
from tests.privacy.test_oauth_mcp_clients import BACK, DOC, _base, _document, _pkce

MODERN = "2026-07-28"


def _modern(api, token, method, params=None, name=None, path="/mcp"):
    params = {**(params or {}), "_meta": {"io.modelcontextprotocol/protocolVersion": MODERN,
                                          "io.modelcontextprotocol/clientCapabilities": {},
                                          "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"}}}
    headers = {"MCP-Protocol-Version": MODERN, "Mcp-Method": method, **({"Mcp-Name": name} if name else {})}
    return _rpc(api, token, method, params, headers=headers, path=path)


def _names(r):
    return {t["name"] for t in r.get_json()["result"]["tools"]}


def _all_scopes(client):
    return _token(client, ["surveys:read", "data:read", "drafts:write", "agent:read", "agent:edit", "agent:create"])


def test_without_a_choice_all_tools_as_before(app, client, survey):
    token = _all_scopes(client)
    api = app.test_client()
    everything = _names(_rpc(api, token, "tools/list"))
    assert {"list_surveys", "add_item", "get_guide", "generate_dummies"} <= everything
    assert _names(_rpc(api, token, "tools/list", path="/mcp?tools=read,design,guide,test,data,interviews")) == everything


def test_the_choice_narrows_the_list_in_both_versions(app, client, survey):
    token = _all_scopes(client)
    api = app.test_client()
    read = set(agent_tools.GROUPS["read"][2]) - {"get_monitoring"}  # only a token of an admin with monitoring:read
    assert _names(_rpc(api, token, "tools/list", path="/mcp?tools=read")) == read
    assert _names(_modern(api, token, "tools/list", path="/mcp?tools=read")) == read
    both = _names(_rpc(api, token, "tools/list", path="/mcp?tools=lesen,%20Entwerfen"))   # German names, spaces, case
    assert both == read | (set(agent_tools.GROUPS["design"][2]) & _names(_rpc(api, token, "tools/list")))
    assert "get_guide" not in both and "generate_dummies" not in both


def test_the_groups_never_widen_the_scopes(app, client, survey):
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    design = _names(_rpc(api, token, "tools/list", path="/mcp?tools=design"))
    assert design and all(agent_tools.TOOLS[n].read_only for n in design)   # its reading tools, nothing that writes
    assert _names(_rpc(api, token, "tools/list", path="/mcp?tools=read")) <= _names(_rpc(api, token, "tools/list"))


def test_a_tool_outside_the_choice_is_refused(app, client, survey):
    token = _all_scopes(client)
    api = app.test_client()
    r = _rpc(api, token, "tools/call", {"name": "add_block", "arguments": {"survey_id": survey}},
             path="/mcp?tools=read")
    error = r.get_json()["error"]
    assert error["code"] == -32602 and "not in the chosen tool groups" in error["message"] and "tools=design" in \
        error["message"]
    r = _modern(api, token, "tools/call", {"name": "add_block", "arguments": {"survey_id": survey}}, name="add_block",
                path="/mcp?tools=read")
    assert r.get_json()["error"]["code"] == -32602
    ok = _rpc(api, token, "tools/call", {"name": "list_surveys", "arguments": {}}, path="/mcp?tools=read")
    assert ok.get_json()["result"]["isError"] is False


def test_an_unknown_group_is_refused_with_the_list(app, client, survey):
    token = _all_scopes(client)
    api = app.test_client()
    for path in ("/mcp?tools=read,alles", "/mcp?tools=", "/mcp?tools=,"):
        r = _rpc(api, token, "tools/list", path=path)
        body = r.get_json()
        assert r.status_code == 400 and body["error"]["code"] == -32602, path
        assert body["error"]["data"]["groups"] == list(agent_tools.GROUPS)
    assert "alles" in _rpc(api, token, "tools/list", path="/mcp?tools=read,alles").get_json()["error"]["message"]
    assert _rpc(api, None, "tools/list", path="/mcp?tools=alles").status_code == 401   # unknown: first the sign-in


def test_resources_prompts_and_instructions_follow_the_choice(app, client, survey):
    token = _all_scopes(client)
    api = app.test_client()
    templates = _rpc(api, token, "resources/templates/list", path="/mcp?tools=guide").get_json()["result"]
    assert templates["resourceTemplates"] == []
    resources = _rpc(api, token, "resources/list", path="/mcp?tools=guide").get_json()["result"]["resources"]
    assert not any(r["uri"] == "askurious://element-types" for r in resources)
    assert any(r["uri"] == "askurious://glossary" for r in resources)
    r = _rpc(api, token, "resources/read", {"uri": f"askurious://surveys/{survey}/questionnaire"},
             path="/mcp?tools=guide")
    assert r.get_json()["error"]["code"] == -32002
    prompts = {p["name"] for p in _rpc(api, token, "prompts/list", path="/mcp?tools=read").get_json()["result"]["prompts"]}
    assert prompts == {"check_questionnaire", "summarise_results"}
    r = _rpc(api, token, "prompts/get", {"name": "translate_survey", "arguments": {"survey_id": "1", "lang": "en"}},
             path="/mcp?tools=read")
    assert r.get_json()["error"]["code"] == -32602
    assert len(_rpc(api, token, "prompts/list").get_json()["result"]["prompts"]) == 4
    init = _rpc(api, token, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                           "clientInfo": {"name": "t", "version": "1"}}, path="/mcp?tools=read,test")
    text = init.get_json()["result"]["instructions"]
    assert text.startswith("This connection offers only the tool groups read, test") and "design" in text
    found = _modern(api, token, "server/discover", path="/mcp?tools=guide").get_json()["result"]["instructions"]
    assert "only the tool groups guide" in found
    plain = _rpc(api, token, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                            "clientInfo": {"name": "t", "version": "1"}}).get_json()["result"]
    assert "only the tool groups" not in plain["instructions"]


def test_a_token_bound_to_mcp_holds_with_a_choice(app, client, survey, monkeypatch):
    """The resource of a token (RFC 8707) is …/mcp; asked with the choice in it, it is stored as …/mcp as well. The
    description of the resource and the 401 header name …/mcp, with and without a choice."""
    _document(monkeypatch)
    experiments_on(client, "agent")
    client.post("/admin/programs/domains", data={"domain": "example.org"})
    base = _base(app)
    api = app.test_client()
    plain = _rpc(api, None, "tools/list")
    chosen = _rpc(api, None, "tools/list", path="/mcp?tools=read")
    assert chosen.status_code == plain.status_code == 401
    assert chosen.headers["WWW-Authenticate"] == plain.headers["WWW-Authenticate"]
    assert api.get("/.well-known/oauth-protected-resource/mcp").get_json()["resource"] == base + "/mcp"
    for asked in (base + "/mcp", base + "/mcp?tools=read,design"):
        verifier, challenge = _pkce()
        query = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "scope": "surveys:read agent:read",
                 "state": "s", "code_challenge": challenge, "code_challenge_method": "S256", "resource": asked}
        page = client.get("/oauth/authorize", query_string=query)
        assert page.status_code == 200, asked
        r = client.post("/oauth/authorize", query_string=query,
                        data={"answer": "allow", "scope": ["surveys:read", "agent:read"]})
        code = parse_qs(urlsplit(r.headers["Location"]).query)["code"][0]
        answer = api.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "client_id": DOC,
                                                "redirect_uri": BACK, "code_verifier": verifier,
                                                "resource": asked}).get_json()
        token = answer["access_token"]
        everything = _names(_rpc(api, token, "tools/list"))
        assert _names(_rpc(api, token, "tools/list", path="/mcp?tools=read")) == set(agent_tools.GROUPS["read"][2]) & everything
        assert "list_surveys" in everything and "get_results" not in everything   # data:read not given
        assert api.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    other = {"response_type": "code", "client_id": DOC, "redirect_uri": BACK, "scope": "agent:read", "state": "s",
             "code_challenge": _pkce()[1], "code_challenge_method": "S256", "resource": base + "/mcp?other=1"}
    assert client.get("/oauth/authorize", query_string=other).status_code == 302     # invalid_target: only tools=…


def test_the_token_stays_out_of_the_address(app, client, survey):
    token = _all_scopes(client)
    r = app.test_client().post("/mcp?tools=read&access_token=" + token, data="{}", headers=LEGACY_HEADERS)
    assert r.status_code == 400
