"""The results report as PDF and the webhooks through both doors (app/data_access_page.py, app/agent_tools_more.py;
Ralf 2026-12-12, "wie empfohlen"): the report as the button gives it, through MCP only with the tick texts:ai and
never with licensed wording; webhooks only for the admins of a survey, the key once."""
from app import export
from app.extensions import db
from app.models import Survey, Webhook
from tests.accounts.test_roles import _join, _login_other
from tests.conftest import experiments_on
from tests.editor.test_agent_tools_more import _rest
from tests.interview.test_coding import _survey
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _answers, _result, _token
from tests.privacy.test_webhooks_oauth import URL


def test_the_report_as_pdf_through_both_doors(app, client, survey, monkeypatch):
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    _answers(app)
    api = app.test_client()
    plain = _token(client, ["data:read"])
    r = api.get("/api/v1/surveys/1/results/report.pdf?lang=en", headers={"Authorization": f"Bearer {plain}"})
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
    assert ".pdf" in r.headers["Content-Disposition"]
    assert _result(_tool(api, plain, "get_results_report", survey_id=1))["isError"]       # no tick texts:ai
    token = _token(client, ["data:read", "texts:ai"])
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent_data"})
    got = _result(_tool(api, token, "get_results_report", survey_id=1))
    assert got["isError"] is False, got
    blob = next(c["resource"] for c in got["content"] if c["type"] == "resource")
    assert blob["mimeType"] == "application/pdf" and blob["blob"]
    monkeypatch.setattr(export, "withheld", lambda survey: {2})                            # a licensed instrument
    refused = _result(_tool(api, token, "get_results_report", survey_id=1))
    assert refused["isError"] and "lizenzierte" in refused["content"][0]["text"]


def test_admins_make_and_remove_webhooks_through_both_doors(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    assert _result(_tool(api, token, "add_webhook", survey_id=1, url="http://programm.example.org/hook",
                         events=["response.completed"]))["isError"]                       # https only
    made = _rest(api, token, "POST", "/surveys/1/webhooks", {"url": URL, "events": ["response.completed"]})
    found = made.get_json()
    assert made.status_code in (200, 201) and found["secret"].startswith("whsec_") and found["url"] == URL
    listed = _result(_tool(api, token, "list_webhooks", survey_id=1))["structuredContent"]
    assert [w["url"] for w in listed["webhooks"]] == [URL] and "secret" not in str(listed)
    with app.app_context():
        row = db.session.scalar(db.select(Webhook))
        assert found["secret"] not in row.secret and db.session.get(Survey, 1).webhooks_on is True
    gone = _result(_tool(api, token, "delete_webhook", survey_id=1, webhook_id=found["webhook_id"]))
    assert gone["structuredContent"]["deleted"]
    with app.app_context():
        assert db.session.scalar(db.select(Webhook)) is None and db.session.get(Survey, 1).webhooks_on is False


def test_an_editor_makes_no_webhook_through_the_interface(app, client, survey):
    _join(app, "editor")
    _login_other(app, client)
    token = _token(client, ["surveys:read", "surveys:write"])
    got = _result(_tool(app.test_client(), token, "add_webhook", survey_id=1, url=URL, events=["response.completed"]))
    assert got["isError"] and "admin" in got["content"][0]["text"].lower()
    with app.app_context():
        assert db.session.scalar(db.select(Webhook)) is None


def test_licensed_wording_is_not_told_for_a_survey_out_of_reach(app, client, survey, monkeypatch):
    """A token that does not reach a survey hears the same as for a survey that is not there, also when the survey
    has licensed instruments (security review 2026-12-15)."""
    from tests.accounts.test_roles import _login_other

    _login_other(app, client)
    experiments_on(client, "coding", "agent")
    api = app.test_client()
    token = _token(client, ["data:read", "texts:ai"])
    plain = _result(_tool(api, token, "get_results_report", survey_id=1))
    monkeypatch.setattr(export, "withheld", lambda survey: {2})
    licensed = _result(_tool(api, token, "get_results_report", survey_id=1))
    assert plain["isError"] and licensed["isError"]
    assert "lizenzierte" not in licensed["content"][0]["text"]
    assert licensed["content"][0]["text"] == plain["content"][0]["text"]
