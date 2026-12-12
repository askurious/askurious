"""Every request of /api/v1 as a tool of the MCP endpoint and every tool as a request (Ralf 2026-12-12: "Es sollte
keinen Unterschied in den Fähigkeiten zwischen REST und MCP geben"; app/api/tools_page.py): the tool runs the
request's own view for the agent's token, so its checks are those of /api/v1; a file comes back as a resource."""
import base64

from app import agent_tools
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import _programme_token, _rpc, _tool
from tests.privacy.test_api import API
from tests.privacy.test_api_writes import _call


def _result(r):
    found = r.get_json()["result"]
    return found


def test_requests_are_tools(app, client, survey):
    experiments_on(client, "agent")
    token = _programme_token(client, ["surveys:read"])
    api = app.test_client()
    names = {t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]}
    assert {"get_token_info", "get_survey_details", "get_participation_link", "get_qr_code", "get_ddi_codebook",
            "get_cdif", "get_api_description"} <= names
    assert "get_monitoring" not in names and "import_survey_file" not in names        # not in this token's scopes
    got = _result(_tool(api, token, "get_survey_details", survey_id=1))
    assert got["isError"] is False and got["structuredContent"]["id"] == 1
    got = _result(_tool(api, token, "get_ddi_codebook", survey_id=1))
    file = next(c["resource"] for c in got["content"] if c["type"] == "resource")
    assert file["mimeType"] == "application/xml" and "<codeBook" in file["text"]
    assert got["structuredContent"]["file"]["bytes"] > 100
    assert _result(_tool(api, token, "get_token_info"))["structuredContent"]["token"]["scopes"]


def test_the_checks_of_the_request_hold(app, client, survey):
    experiments_on(client, "agent")
    client.post("/surveys/new", data={"title": "Andere", "languages": ["de"], "default_language": "de"})
    limited = _programme_token(client, ["surveys:read"], limit="1", survey="1")
    api = app.test_client()
    got = _result(_tool(api, limited, "get_survey_details", survey_id=2))
    assert got["isError"] is True                                                     # outside the token's list
    assert _result(_tool(api, limited, "get_survey_details", survey_id=1))["isError"] is False


def test_a_survey_file_read_in_through_mcp(app, client, survey):
    experiments_on(client, "agent")
    body = client.get("/surveys/1/export/survey.json").data
    token = _programme_token(client, ["surveys:create"])
    api = app.test_client()
    got = _result(_tool(api, token, "import_survey_file", content_base64=base64.b64encode(body).decode(),
                        content_type="application/json"))
    assert got["isError"] is True and "title" in got["content"][0]["text"]            # the title is taken: as REST
    got = _result(_tool(api, token, "import_survey_file", content_base64="kein base64!",
                        content_type="application/json"))
    assert got["isError"] is True


def test_tools_are_requests(app, client, survey):
    token = _programme_token(client, ["surveys:read"])
    api = app.test_client()
    r = _call(api, "get", "/surveys/1/element-types", token)
    assert r.status_code == 200 and r.get_json()["element_types"]
    r = _call(api, "get", "/surveys/1/items/1", token)
    assert r.status_code == 200 and r.get_json()["item"]
    assert _call(api, "get", "/surveys/1/items/x1", token).status_code == 404
    r = _call(api, "get", "/constructs?limit=2", token)
    assert r.status_code == 200
    assert _call(api, "get", "/constructs?limit=zwei", token).status_code == 400
    spec = app.test_client().get(API + "/openapi.json").get_json()
    op = spec["paths"]["/constructs"]["get"]
    assert op["x-mcp-tool"] == "list_constructs" and {p["name"] for p in op["parameters"]} >= {"query", "limit"}
    assert spec["paths"]["/surveys/{survey_id}/link"]["get"]["x-mcp-tool"] == "get_participation_link"


def test_coding_help_as_requests_needs_texts_ai(app, client, survey):
    token = _programme_token(client, ["surveys:write"])
    r = _call(app.test_client(), "get", "/surveys/1/coding/columns", token)
    assert r.status_code == 403 and "texts:ai" in r.get_json()["detail"]
    assert agent_tools.TOOLS["list_coding_columns"].rest == ("GET", "/surveys/<sid:survey_id>/coding/columns")
