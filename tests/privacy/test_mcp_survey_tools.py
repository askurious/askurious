"""MCP tools that share the logic of /api/v1 (MCP concept E3, E12, E13): the check before the start, reading and
writing a translation, the state of fieldwork with quotas and the page where unfinished participations stopped (small
numbers as "< 5"), long lists page by page, a limit of changes per survey and hour, and the last calls of each token
on the page "Verbindungen"."""
from datetime import datetime

from app.extensions import db
from app.models import Response
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import _create, _rpc, _tool


def _token(client, scopes):
    import re

    r = client.post("/account/api-tokens/new", data={"name": "Skript", "scope": list(scopes), "days": "90",
                                                     "understood": "1"})
    return re.search(r'value="(askpt_[\w-]+)"', r.get_data(as_text=True)).group(1)


def _result(r):
    return r.get_json()["result"]


def test_check_and_translation_through_mcp(app, client, survey):
    experiments_on(client, "agent")
    client.post("/surveys/new", data={"title": "Zweisprachig", "languages": ["de", "en"], "default_language": "de"})
    reading = _token(client, ["surveys:read"])
    api = app.test_client()
    names = {t["name"] for t in _result(_rpc(api, reading, "tools/list"))["tools"]}
    assert {"check_survey", "get_translation"} <= names and "set_translation" not in names
    found = _result(_tool(api, reading, "check_survey", survey_id=2))["structuredContent"]
    assert found["can_start"] in (True, False) and isinstance(found["findings"], list)
    page = _result(_tool(api, reading, "get_translation", survey_id=2, lang="en", limit=1))["structuredContent"]
    assert len(page["items"]) == 1 and page["next"]
    rest = _result(_tool(api, reading, "get_translation", survey_id=2, lang="en", cursor=page["next"], limit=500))
    assert rest["structuredContent"]["items"][0] != page["items"][0]
    assert _result(_tool(api, reading, "get_translation", survey_id=2, lang="fr"))["isError"] is True
    assert _result(_tool(api, reading, "get_translation", survey_id=2, lang="en", cursor="!"))["isError"] is True

    writing = _token(client, ["surveys:read", "drafts:write"])
    first = next(i for i in page["items"] + rest["structuredContent"]["items"] if not i["admin"])
    out = _result(_tool(api, writing, "set_translation", survey_id=2, lang="en",
                        items=[{"unit": first["unit"], "path": first["path"], "text": "Hello"}]))
    assert out["isError"] is False and out["structuredContent"]["items"][0]["state"] == "ok"
    again = _result(_tool(api, writing, "get_translation", survey_id=2, lang="en", limit=500))["structuredContent"]
    assert next(i for i in again["items"] if (i["unit"], i["path"]) == (first["unit"], first["path"]))["text"] == "Hello"
    assert _result(_tool(api, writing, "set_translation", survey_id=2, lang="en", items=["x"]))["isError"] is True


def test_an_edit_token_of_before_writes_translations(app, client, survey):
    """agent:edit counts as drafts:write for MCP (E2): tokens made before keep their writing."""
    experiments_on(client, "agent")
    _, token = _create(client, scope="edit")
    names = {t["name"] for t in _result(_rpc(app.test_client(), token, "tools/list"))["tools"]}
    assert {"set_translation", "check_survey", "get_translation"} <= names


def test_field_counts_quotas_and_small_numbers(app, client, survey):
    experiments_on(client, "agent")
    with app.app_context():
        for position, n in ((0, 2), (1, 6)):
            for _ in range(n):
                db.session.add(Response(survey_id=1, status=Response.ACTIVE, source="real", position=position,
                                        started_at=datetime(2026, 11, 2)))
        db.session.commit()
    token = _token(client, ["surveys:read"])
    field = _result(_tool(app.test_client(), token, "get_field", survey_id=1))["structuredContent"]
    assert field["stopped_on_page"] == [{"page": 1, "participations": "< 5"}, {"page": 2, "participations": 6}]
    assert field["quotas"] == []
    api_field = app.test_client().get("/api/v1/surveys/1/field", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert api_field["stopped_on_page"] == field["stopped_on_page"]                   # the same function
    # the parts of the timeline (Ralf 2026-12-15): all eight active ones began on 2 November, no page since: abandoned
    assert field["parts"] == {"completed": 0, "running": 0, "abandoned": 8,
                              "ended": {"screenout": 0, "quotafull": 0, "excluded": 0, "declined": 0}}
    assert api_field["parts"] == field["parts"]


def test_changes_per_survey_are_limited(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, scope="edit")
    api = app.test_client()
    app.config["AGENT_WRITE_LIMIT"] = 1
    try:
        assert _result(_tool(api, token, "add_block", survey_id=1))["isError"] is False
        refused = _result(_tool(api, token, "add_block", survey_id=1))
        assert refused["isError"] is True and "Zu viele Änderungen" in refused["content"][0]["text"]
        assert _result(_tool(api, token, "get_survey", survey_id=1))["isError"] is False    # reading goes on
    finally:
        app.config["AGENT_WRITE_LIMIT"] = 300


def test_recent_calls_of_a_token_on_the_page(app, client, survey):
    experiments_on(client, "agent")
    token = _token(client, ["surveys:read"])
    _tool(app.test_client(), token, "check_survey", survey_id=1)
    page = client.get("/account/connections").get_data(as_text=True)
    assert "Letzte Aufrufe (1)" in page and "check_survey" in page
