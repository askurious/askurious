"""The writing tools of the MCP endpoint as requests of /api/v1 (Ralf 2026-12-12: "Direkt einheitlich MCP und REST";
app/api/drafts_page.py): one entry in app/agent_tools.py (`rest=`) gives the tool, the route and the registry entry,
and a request runs the same function with the same checks."""
from app import agent_tools
from app.api.registry import DOCS
from app.extensions import db
from app.models import Item, Survey
from tests.privacy.test_api import API, _create
from tests.privacy.test_api_writes import _call

# the writing tools without a request of their own: the translations have PUT …/translations/{lang} (the file and the
# JSON of the button), the coding help with answer texts comes with the reading of the codings
NOT_YET = {"set_translation", "suggest_codings", "suggest_passages"}


def test_every_writing_tool_is_a_request(app):
    for t in agent_tools.TOOLS.values():
        if t.read_only or t.name in NOT_YET or t.api:  # a tool of a request of its own (app/api/tools_page.py)
            continue
        assert t.rest, f"{t.name}: rest=(method, path) is missing"
        entry = DOCS[t.endpoint()]
        assert entry.mcp.name == t.name and entry.scope == t.scope and entry.methods == (t.rest[0],), t.name


def test_the_description_names_body_and_tool(app):
    spec = app.test_client().get(API + "/openapi.json").get_json()
    op = spec["paths"]["/surveys/{survey_id}/blocks/{block_id}/items"]["post"]
    assert op["x-mcp-tool"] == "add_item" and op["x-scope"] == "surveys:write" and "201" in op["responses"]
    body = op["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["properties"]) == {"type", "position"} and body["required"] == ["type"]
    assert spec["paths"]["/drafts"]["post"]["x-scope"] == "surveys:create"
    assert "200" in spec["paths"]["/surveys/{survey_id}/undo"]["post"]["responses"]


def test_a_script_builds_a_questionnaire(app, client, survey):
    _, token = _create(client, scopes=("surveys:create",))
    api = app.test_client()
    r = _call(api, "post", "/drafts", token, json={"title": "Per Skript", "kind": "live_poll"})
    assert r.status_code == 201 and r.get_json()["kind"] == "live_poll"
    sid, block = r.get_json()["survey_id"], r.get_json()["blocks"][0]["block_id"]
    r = _call(api, "post", f"/surveys/{sid}/blocks/{block}/items", token, json={"type": "single_choice"})
    assert r.status_code == 201
    item = r.get_json()["items"][0]["item_id"]
    assert _call(api, "post", f"/surveys/{sid}/items/{item}/move", token, json={"direction": "up"}).status_code == 200
    r = _call(api, "delete", f"/surveys/{sid}/items/{item}", token)
    assert r.status_code == 200 and r.get_json()["deleted"] is True
    assert _call(api, "post", f"/surveys/{sid}/undo", token).status_code == 200
    with app.app_context():
        assert db.session.get(Item, item).block_id == block                           # back from the trash
        assert db.session.get(Survey, sid).live is not None


def test_the_same_checks_as_mcp(app, client, survey):
    _, reader = _create(client, name="Lesen", scopes=("surveys:read",))
    _, writer = _create(client, name="Schreiben", scopes=("surveys:write",))
    _, limited = _create(client, name="Liste", scopes=("surveys:create",), limit="1", survey="1")
    api = app.test_client()
    r = _call(api, "post", "/surveys/1/blocks", reader, json={})
    assert r.status_code == 403 and "surveys:write" in r.get_json()["detail"]          # the scope
    assert _call(api, "post", "/drafts", limited, json={"title": "x"}).status_code == 403  # a list makes no new one
    r = _call(api, "post", "/surveys/1/blocks", writer, json={"nonsense": 1})
    assert r.status_code == 422 and "nonsense" in r.get_json()["detail"]              # the tool's own check
    r = _call(api, "post", "/surveys/1/blocks/2/items", writer, json={"block_id": 3, "type": "single_choice"})
    assert r.status_code == 400                                                       # the path is not in the body
    assert _call(api, "post", "/surveys/99/blocks", writer, json={}).status_code == 404
    r = _call(api, "post", "/surveys/1/blocks", writer, json={"title": "Neu"})
    assert r.status_code == 201
    with app.app_context():
        survey_row = db.session.get(Survey, 1)
        survey_row.status = Survey.RUNNING                                            # no longer a draft
        db.session.commit()
    assert _call(api, "post", "/surveys/1/blocks", writer, json={}).status_code == 422
