"""How often the AI agents' tools are called (MCP round 2, E8; app/tool_usage.py): per local day and tool the calls,
the refused and the failed ones, nothing about people; Administration > KI-Nutzung shows the sums of the period, and
the housekeeping removes days after KEEP_DAYS."""
from datetime import datetime, timedelta

from app import agent_tools, tool_usage
from app.extensions import db
from app.models import ToolUse
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_mcp_survey_tools import _result, _token


def _counts(app):
    with app.app_context():
        return {r.tool: (r.calls, r.refused, r.failed) for r in db.session.scalars(db.select(ToolUse))}


def test_the_table_holds_nothing_about_people():
    assert set(ToolUse.__table__.columns.keys()) == {"day", "tool", "calls", "refused", "failed"}
    assert not ToolUse.__table__.foreign_keys


def test_calls_refusals_and_errors_are_counted(app, client, survey, monkeypatch):
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    assert _result(_tool(api, token, "list_surveys"))["isError"] is False
    assert _result(_tool(api, token, "list_surveys"))["isError"] is False
    assert _result(_tool(api, token, "get_survey", survey_id=99999))["isError"] is True

    def boom(agent, name, arguments):
        raise RuntimeError("broken")

    monkeypatch.setattr(agent_tools, "call", boom)
    assert _tool(api, token, "get_field", survey_id=1).get_json()["error"]["code"] == -32603
    assert _counts(app) == {"list_surveys": (2, 0, 0), "get_survey": (1, 1, 0), "get_field": (1, 0, 1)}


def test_the_admin_page_shows_the_tools(app, client, survey):
    token = _token(client, ["surveys:read"])
    _tool(app.test_client(), token, "list_surveys")
    page = client.get("/admin/ai").get_data(as_text=True)
    assert "Werkzeuge der KI-Agenten" in page and "<code>list_surveys</code>" in page
    with app.app_context():
        db.session.execute(db.delete(ToolUse))
        db.session.commit()
    assert "hat kein KI-Agent ein Werkzeug aufgerufen" in client.get("/admin/ai").get_data(as_text=True)


def test_report_sums_the_days_of_the_period_and_sweep_removes_old_days(app):
    now = datetime(2026, 12, 3, 12)
    with app.app_context():
        for days, tool in ((0, "get_survey"), (3, "get_survey"), (40, "get_survey"), (500, "list_surveys")):
            with app.test_request_context("/"):
                tool_usage.count(tool, "refused" if days == 3 else "calls", now=now - timedelta(days=days))
                db.session.commit()
        week = tool_usage.report(now - timedelta(days=7), now)
        assert week["tools"] == [{"tool": "get_survey", "calls": 2, "refused": 1, "failed": 0}]
        assert week["total"] == {"calls": 2, "refused": 1, "failed": 0}
        assert tool_usage.sweep(now) == 1
        assert {r.tool for r in db.session.scalars(db.select(ToolUse))} == {"get_survey"}
