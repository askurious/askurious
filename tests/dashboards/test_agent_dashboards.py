"""Dashboards through both doors (app/agent_tools_more.py; Ralf 2026-12-12, "wie empfohlen"): listed with what can go
onto them, made, changed and deleted through the designer's views; public links stay with a person, and licensed
wording goes to an AI model only by its code."""
from app import api_queries
from app.extensions import db
from app.models import Board
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token
from tests.quotas.test_quotas import questionnaire


def test_dashboards_are_made_changed_and_deleted_through_both_doors(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    listed = _rest(api, token, "GET", "/surveys/1/dashboards").get_json()
    keys = [r["key"] for g in listed["candidates"] for r in g["rows"]]
    assert listed["dashboards"] == [] and "field:count" in keys and "field" in listed["templates"]
    board = _rest(api, token, "POST", "/surveys/1/dashboards", {"template": "field", "name": "Feldstand"}).get_json()
    assert board["name"] == "Feldstand" and "field:count" in [t["key"] for t in board["tiles"]]
    tiles = [{"key": "text:kopf", "kind": "heading", "text": "Stand heute", "w": 12},
             {"key": "field:count", "w": 12, "title": "Teilnahmen"}, {"key": "nothing:here"}]
    changed = _rest(api, token, "PATCH", f"/surveys/1/dashboards/{board['dashboard_id']}",
                    {"name": "Heute", "tiles": tiles, "min_tile": 10}).get_json()
    assert changed["name"] == "Heute" and changed["min_tile"] == 10
    assert [(t["key"], t.get("title"), t.get("text")) for t in changed["tiles"]] == [
        ("text:kopf", "", "Stand heute"), ("field:count", "Teilnahmen", None)]            # an unknown key is dropped
    gone = _result(_tool(api, token, "delete_dashboard", survey_id=1, dashboard_id=board["dashboard_id"]))
    assert gone["structuredContent"]["deleted"]
    with app.app_context():
        assert db.session.scalar(db.select(Board)) is None


def test_licensed_wording_goes_to_an_ai_model_only_by_its_code(app, client, survey, monkeypatch):
    questionnaire(client)
    api = app.test_client()
    token = _token(client, ["surveys:read"])
    monkeypatch.setattr(api_queries, "withheld_key", lambda item: "lizenz")
    rows = [r for g in _result(_tool(api, token, "list_dashboards", survey_id=1))["structuredContent"]["candidates"]
            for r in g["rows"] if r["key"].startswith("item:")]
    rest_rows = [r for g in _rest(api, token, "GET", "/surveys/1/dashboards").get_json()["candidates"]
                 for r in g["rows"] if r["key"].startswith("item:")]
    assert rows and len(rows) == len(rest_rows)
    with app.app_context():
        from app.models import Item

        codes = {f"item:{i.id}": i.code for i in db.session.scalars(db.select(Item))}
    assert all(r["label"] == codes[r["key"].split("@")[0]] for r in rows)
    assert any(r["label"] != codes[r["key"].split("@")[0]] for r in rest_rows)               # REST: the wording
    refused = _tool(api, token, "add_dashboard", survey_id=1).get_json()                      # surveys:read only
    assert "error" in refused or refused["result"]["isError"]
