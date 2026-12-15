"""Resources and prompts of the MCP endpoint (app/agent_resources.py; MCP concept E6 and E7): offered in server/discover
and initialize, listed and read in both eras of the protocol; a resource of a survey goes through its tool (scope,
role, withheld wording, the note that survey texts are data); prompts in the person's language, without brand names."""
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import _create, _modern, _rpc
from tests.privacy.test_mcp_survey_tools import _token


def _result(r):
    body = r.get_json()
    assert "error" not in body, body
    return body["result"]


def test_both_eras_offer_resources_and_prompts(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, scope="read")
    api = app.test_client()
    legacy = _result(_rpc(api, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                    "clientInfo": {"name": "x", "version": "1"}}))
    modern = _result(_modern(api, token, "server/discover"))
    for found in (legacy, modern):
        assert {"tools", "resources", "prompts"} <= set(found["capabilities"])
    listed = {r["uri"] for r in _result(_rpc(api, token, "resources/list"))["resources"]}
    assert {"askurious://glossary", "askurious://docs/api", "askurious://element-types"} <= listed
    again = {r["uri"] for r in _result(_modern(api, token, "resources/list"))["resources"]}
    assert again == listed
    templates = {t["uriTemplate"] for t in _result(_rpc(api, token, "resources/templates/list"))["resourceTemplates"]}
    assert templates == {"askurious://surveys/{survey_id}/questionnaire", "askurious://surveys/{survey_id}/codebook"}
    page = _result(_rpc(api, token, "resources/read", {"uri": "askurious://docs/api"}))["contents"][0]
    assert page["mimeType"] == "text/markdown" and "askpt_" in page["text"]
    questionnaire = _result(_modern(api, token, "resources/read", {"uri": "askurious://surveys/1/questionnaire"},
                                    name="askurious://surveys/1/questionnaire"))
    assert questionnaire["_meta"]["de.askurious/untrustedContent"] and '"survey_id": 1' in questionnaire["contents"][0]["text"]
    book = _result(_rpc(api, token, "resources/read", {"uri": "askurious://surveys/1/codebook"}))
    assert '"columns"' in book["contents"][0]["text"]
    missing = _rpc(api, token, "resources/read", {"uri": "askurious://surveys/99/questionnaire"}).get_json()
    assert missing["error"]["code"] == -32602 and "Keine Befragung" in missing["error"]["message"]
    unknown = _rpc(api, token, "resources/read", {"uri": "askurious://nothing"}).get_json()
    assert unknown["error"]["code"] == -32002


def test_resources_follow_the_scopes_of_the_token(app, client, survey):
    experiments_on(client, "agent")
    results_only = _token(client, ["data:read"])
    api = app.test_client()
    listed = {r["uri"] for r in _result(_rpc(api, results_only, "resources/list"))["resources"]}
    assert "askurious://element-types" not in listed and "askurious://glossary" in listed
    assert _result(_rpc(api, results_only, "resources/templates/list"))["resourceTemplates"] == []
    refused = _rpc(api, results_only, "resources/read", {"uri": "askurious://surveys/1/questionnaire"}).get_json()
    assert refused["error"]["code"] == -32002                                          # its tool is not offered


def test_prompts_in_the_persons_language(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, scope="read")
    api = app.test_client()
    names = {p["name"] for p in _result(_rpc(api, token, "prompts/list"))["prompts"]}
    assert names == {"check_questionnaire", "translate_survey", "guide_from_question", "summarise_results",
                     "plan_from_question"}
    got = _result(_modern(api, token, "prompts/get", {"name": "check_questionnaire", "arguments": {"survey_id": "1"}},
                          name="check_questionnaire"))
    text = got["messages"][0]["content"]["text"]
    assert "Befragung 1" in text and "check_survey" in text
    assert not any(brand in text for brand in ("Claude", "ChatGPT", "OpenAI", "Gemini", "Copilot"))
    assert _rpc(api, token, "prompts/get", {"name": "check_questionnaire"}).get_json()["error"]["code"] == -32602
    client.post("/account/language", data={"lang": "en"})
    english = _result(_rpc(api, token, "prompts/get", {"name": "summarise_results", "arguments": {"survey_id": 1}}))
    assert "Summarise the results of survey 1" in english["messages"][0]["content"]["text"]
