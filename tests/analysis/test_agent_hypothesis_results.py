"""The results of the hypotheses through both doors and the prompt plan_from_question (app/api_queries.py,
app/agent_tools_plan.py, app/agent_resources.py; concept "Studienplan über API und MCP", E7 and E10): the verdicts as
the results page tests them, groups under 5 as "< 5" without figures, data:read needed, a large survey through the
background work."""
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Response, Survey
from tests.analysis.test_study_plan import _plan, _questions
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_api_personal_tools import _result, _token


def _answers(app, longer=("55", "60", "58", "52", "57", "61")):
    """Group 1 commutes 20 to 27 minutes (8 persons), group 2 longer (6 persons by default)."""
    with app.app_context():
        s = db.session.get(Survey, 1)
        t0 = datetime(2026, 9, 1, 10)
        rows = [("1", str(m)) for m in range(20, 28)] + [("2", m) for m in longer]
        for group, minutes in rows:
            s.responses.append(Response(status=Response.COMPLETED, started_at=t0, completed_at=t0 + timedelta(seconds=300),
                                        answers={"2": group, "3": minutes}))
        db.session.commit()


def test_the_verdicts_with_small_groups_masked(app, client, survey):
    _questions(client, app)
    _plan(client)
    _answers(app)
    token = _token(client, ["surveys:read", "data:read"])
    api = app.test_client()
    r = _rest(api, token, "GET", "/surveys/1/results/hypotheses")
    assert r.status_code == 200, r.get_json()
    found = r.get_json()
    assert found["computed"] is True and found["alpha"] == 0.05 and found["holm"] is False
    first, second = found["hypotheses"]
    assert first["number"] == 1 and first["text"] == "Gruppe A pendelt länger als B" and first["n"] == 14
    assert first["verdict"] in ("supported", "not_supported", "opposite") and first["method"] == "t"
    assert isinstance(first["p"], float) and first["effect"]["measure"] and "t(" in first["sentence"]
    assert "<" not in first["sentence"].replace("< ", "")                       # no HTML in the sentence
    groups = {g["code"]: g for g in first["groups"]}
    assert groups["1"]["n"] == 8 and groups["1"]["mean"] == 23.5 and groups["2"]["n"] == 6
    assert second["verdict"] == "open" and second["p"] is None and second["sentence"] == ""
    by_mcp = _result(_tool(api, token, "get_hypothesis_results", survey_id=1))
    assert by_mcp["isError"] is False and by_mcp["structuredContent"]["hypotheses"][0]["groups"] == first["groups"]
    without = _token(client, ["surveys:read"])
    assert _rest(api, without, "GET", "/surveys/1/results/hypotheses").status_code == 403


def test_a_small_group_comes_as_under_five(app, client, survey):
    """A group of 3 is left out of the test (hypotheses.MIN_GROUP); the answer names it "< 5", also in the note."""
    _questions(client, app)
    _plan(client)
    _answers(app, longer=("55", "60", "58"))
    token = _token(client, ["surveys:read", "data:read"])
    first = _rest(app.test_client(), token, "GET", "/surveys/1/results/hypotheses").get_json()["hypotheses"][0]
    assert first["verdict"] == "open" and first["p"] is None and first["sentence"] == ""
    groups = {g["code"]: g for g in first["groups"]}
    assert groups["2"]["n"] == "< 5" and groups["2"]["mean"] is None and groups["2"]["median"] is None
    notes = " ".join(first["notes"])
    assert "< 5 Personen" in notes and "3 Personen" not in notes


def test_a_large_survey_goes_through_the_background_work(app, client, survey):
    _questions(client, app)
    _plan(client)
    _answers(app)
    app.config["REPORT_JOB_THRESHOLD"] = 1
    token = _token(client, ["surveys:read", "data:read"])
    api = app.test_client()
    found = _rest(api, token, "GET", "/surveys/1/results/hypotheses").get_json()
    # without the queue of the container the job runs within the call (background_jobs.enqueue) and keeps its result
    assert found["computed"] is True and found["hypotheses"][0]["groups"][1]["n"] == 6
    with app.app_context():
        from app.models import BackgroundJob
        assert not db.session.scalar(db.select(BackgroundJob).where(BackgroundJob.state == BackgroundJob.FAILED))
    client.post("/account/language", data={"lang": "en"})
    english = _rest(api, token, "GET", "/surveys/1/results/hypotheses").get_json()
    assert english["computed"] is True and english["hypotheses"][1]["notes"][0].startswith("Open research question")


def test_the_prompt_asks_before_entering(app, client, survey):
    token = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    got = _result(_rpc(api, token, "prompts/get", {"name": "plan_from_question",
                                                    "arguments": {"survey_id": "1", "research_question": "Pendeln?"}}))
    text = got["messages"][0]["content"]["text"]
    assert "„Pendeln?“" in text and "computed.measures" in text and "Erst wenn ich zustimme" in text
    assert "add_hypothesis" in text
    plain = _result(_rpc(api, token, "prompts/get", {"name": "plan_from_question", "arguments": {"survey_id": "1"}}))
    assert "die der Studienplan nennt" in plain["messages"][0]["content"]["text"]
