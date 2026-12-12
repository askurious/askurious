"""Concurrent editing through /api/v1 and MCP (app/edit_guard.py, if_version / If-Match; API concept E3): every read
of a draft, element, guide, dashboard or quota gives a version, a writing call may name the version it builds on, and
if that changed in between nothing is changed and the answer names the current version. Without a version a call
works as before."""
import pytest

from app import agent_tools, edit_guard
from app.extensions import db
from app.models import Item, Quota, QuotaCell, Survey
from tests.conftest import add
from tests.editor.test_agent_dry_run import requests_as_tools
from tests.editor.test_agent_tools import _call
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_api_personal_tools import _result, _token


def test_every_writing_tool_with_a_survey_takes_a_version(app):
    made = requests_as_tools()
    for found in agent_tools.TOOLS.values():
        if found.name in made:
            assert "if_version" not in found.schema["properties"], found.name
            continue
        takes = "if_version" in found.schema["properties"]
        assert takes == (not found.read_only and "survey_id" in found.schema["properties"]), found.name
        if takes and found.output:
            assert "version" in found.output["properties"], found.name


def test_a_stale_version_changes_nothing(app, client, survey):
    read = _call(app, "get_survey", survey_id=1)
    old = read["version"]
    done = _call(app, "update_survey", survey_id=1, title="Erster Titel", if_version=old)
    assert done["version"] != old and done["version"] == _call(app, "get_survey", survey_id=1)["version"]
    with pytest.raises(agent_tools.VersionConflict) as e:
        _call(app, "update_survey", survey_id=1, title="Zweiter Titel", if_version=old)   # built on the old version
    assert e.value.current == done["version"] and done["version"] in str(e.value)
    with app.app_context():
        assert db.session.get(Survey, 1).title == "Erster Titel"
    assert _call(app, "update_survey", survey_id=1, title="Ohne Version")["title"] == "Ohne Version"   # as before


def test_an_element_has_its_own_version(app, client, survey):
    item_id = _call(app, "add_item", survey_id=1, block_id=2, type="text_input")["items"][0]["item_id"]
    got = _call(app, "get_item", survey_id=1, item_id=item_id)
    assert got["version"]
    _call(app, "add_block", survey_id=1, title="Anderswo")                    # another part: the element's version holds
    changed = _call(app, "update_item", survey_id=1, item_id=item_id, base=got["base"], if_version=got["version"],
                    fields={"code": "neu", "question": "Neu?"})
    assert changed["version"] != got["version"]
    with pytest.raises(agent_tools.VersionConflict):
        _call(app, "delete_item", survey_id=1, item_id=item_id, if_version=got["version"])
    with app.app_context():
        assert db.session.get(Item, item_id) is not None
    assert "gibt es" in str(pytest.raises(agent_tools.ToolError, _call, app, "delete_item", survey_id=1, item_id=999,
                                          if_version="x").value)


def test_a_quota_version_ignores_the_counters(app, survey):
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.quotas.append(Quota(code="g", name="G", cells=[QuotaCell(code="w", name="W", target=2)]))
        db.session.commit()
        quota = s.quotas[0]
        before = edit_guard.version_of_quota(quota)
        quota.cells[0].done = 2
        assert edit_guard.version_of_quota(quota) == before
        quota.cells[0].target = 3
        assert edit_guard.version_of_quota(quota) != before
        assert edit_guard.version_part(s, {"quota_id": quota.id}) == ("quota", quota)
        with pytest.raises(edit_guard.VersionGone):
            edit_guard.version_part(s, {"dashboard_id": 99})


def test_if_match_and_etag_through_both_doors(app, client, survey):
    add(client, "text_input")
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    got = _rest(api, token, "GET", "/surveys/1/items/2")
    version = got.get_json()["version"]
    assert got.headers["ETag"] == f'"{version}"'
    head = {"Authorization": f"Bearer {token}"}
    questionnaire = api.get("/api/v1/surveys/1/questionnaire", headers=head)
    survey_version = questionnaire.headers["ETag"].strip('"')
    assert survey_version == _result(_tool(api, token, "get_survey", survey_id=1))["structuredContent"]["version"]
    board = _rest(api, token, "POST", "/surveys/1/dashboards", {"name": "Eins"}).get_json()
    assert board["version"]
    renamed = api.patch(f"/api/v1/surveys/1/dashboards/{board['dashboard_id']}", json={"name": "Zwei"},
                        headers={**head, "If-Match": f'W/"{board["version"]}"'})
    assert renamed.status_code == 200 and renamed.headers["ETag"] != f'"{board["version"]}"'
    stale = api.patch(f"/api/v1/surveys/1/dashboards/{board['dashboard_id']}", json={"name": "Drei"},
                      headers={**head, "If-Match": f'"{board["version"]}"'})
    assert stale.status_code == 412 and stale.get_json()["version"] == renamed.get_json()["version"]
    assert stale.headers["ETag"] == renamed.headers["ETag"]
    listed = _rest(api, token, "GET", "/surveys/1/dashboards").get_json()["dashboards"]
    assert [(b["name"], b["version"]) for b in listed] == [("Zwei", renamed.get_json()["version"])]
    refused = _result(_rpc(api, token, "tools/call", {"name": "update_dashboard", "arguments": {
        "survey_id": 1, "dashboard_id": board["dashboard_id"], "name": "Vier", "if_version": board["version"]}}))
    assert refused["isError"] and refused["_meta"]["de.askurious/version"] == renamed.get_json()["version"]
    spec = api.get("/api/v1/openapi.json").get_json()
    params = spec["paths"]["/surveys/{survey_id}/dashboards/{dashboard_id}"]["patch"]["parameters"]
    assert any(p["name"] == "If-Match" and p["in"] == "header" for p in params)
