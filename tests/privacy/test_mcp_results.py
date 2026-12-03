"""The summarised results for programs and AI agents (MCP concept E5; app/api_queries.results_summary): per question
n, frequencies with shares, mean and SD from the results page's logic; a number of participations under 5 as "< 5"
(app/small_cells.py) and then no statistic; never typed texts, single values or rows. The tool get_results needs the
scope data:read and the role "Bearbeiten"."""
from datetime import datetime

from app.extensions import db
from app.models import Item, Response
from tests.conftest import add, experiments_on
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_mcp_survey_tools import _result, _token


def _answers(app):
    with app.app_context():
        item = db.session.scalar(db.select(Item).filter_by(type="single_choice"))
        codes = [str(o.get("value", n + 1)) if isinstance(o, dict) else str(n + 1)
                 for n, o in enumerate((item.config or {}).get("options", []))] or ["1", "2"]
        for n in range(8):
            db.session.add(Response(survey_id=1, status=Response.COMPLETED, source="real",
                                    started_at=datetime(2026, 11, 2), completed_at=datetime(2026, 11, 2),
                                    answers={str(item.id): codes[0] if n < 6 else codes[1]}))
        db.session.commit()
        return item.id


def test_results_in_numbers_with_small_cells(app, client, survey):
    experiments_on(client, "agent")
    add(client, "single_choice")
    item_id = _answers(app)
    reading = _token(client, ["surveys:read"])
    api = app.test_client()
    assert "get_results" not in {t["name"] for t in _result(_rpc(api, reading, "tools/list"))["tools"]}
    token = _token(client, ["data:read"])
    out = _result(_tool(api, token, "get_results", survey_id=1))
    assert out["isError"] is False and out["_meta"]["de.askurious/untrustedContent"]
    found = out["structuredContent"]
    assert found["computed"] is True
    entry = next(e for e in found["items"] if e["item_id"] == item_id)
    column = entry["columns"][0]
    assert column["n"] == 8 and column["kind"] == "frequencies"
    counts = {r["count"] for r in column["rows"]}
    assert 6 in counts and "< 5" in counts                                            # 2 answers: "< 5"
    small = next(r for r in column["rows"] if r["count"] == "< 5")
    assert small["share"] is None
    assert "texts" not in str(found) and "min" not in column
    same = api.get("/api/v1/surveys/1/results/summary", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert next(e for e in same["items"] if e["item_id"] == item_id)["columns"][0]["n"] == 8   # the same function


def test_a_large_survey_is_computed_as_a_job_and_asked_again(app, client, survey):
    """MCP round 2, E6: from REPORT_JOB_THRESHOLD on the results are a job of the container "jobs" (api_queries.kept_summary);
    the answer says how far it is, and the next call after the job gives the results. API and MCP alike."""
    from app import background_jobs

    experiments_on(client, "agent")
    add(client, "single_choice")
    item_id = _answers(app)
    app.config.update(REPORT_JOB_THRESHOLD=5, BACKGROUND_QUEUE=True)
    token = _token(client, ["data:read"])
    api = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    first = _result(_tool(api, token, "get_results", survey_id=1))["structuredContent"]
    assert first["computed"] is False and first["job"] == "waiting" and first["retry_after"] == 10
    again = api.get("/api/v1/surveys/1/results/summary", headers=headers).get_json()
    assert again["computed"] is False and again["job"] == "waiting"                        # one job, not two
    with app.app_context():
        assert background_jobs.run_waiting() == 1
    done = _result(_tool(api, token, "get_results", survey_id=1))["structuredContent"]
    assert done["computed"] is True and any(e["item_id"] == item_id for e in done["items"])
    assert api.get("/api/v1/surveys/1/results/summary", headers=headers).get_json()["computed"] is True


def test_without_the_container_a_large_survey_is_computed_within_the_call(app, client, survey):
    experiments_on(client, "agent")
    add(client, "single_choice")
    _answers(app)
    app.config["REPORT_JOB_THRESHOLD"] = 5
    token = _token(client, ["data:read"])
    found = _result(_tool(app.test_client(), token, "get_results", survey_id=1))["structuredContent"]
    assert found["computed"] is True and found["items"]


def test_a_failed_job_is_not_started_again_at_once(app, client, survey, monkeypatch):
    from app import api_queries, background_jobs

    experiments_on(client, "agent")
    add(client, "single_choice")
    _answers(app)
    app.config.update(REPORT_JOB_THRESHOLD=5, BACKGROUND_QUEUE=True)

    def broken(_survey):
        raise RuntimeError("no")

    monkeypatch.setattr(api_queries, "compute_summary", broken)
    token = _token(client, ["data:read"])
    api = app.test_client()
    _tool(api, token, "get_results", survey_id=1)
    with app.app_context():
        background_jobs.run_waiting()
    found = _result(_tool(api, token, "get_results", survey_id=1))["structuredContent"]
    assert found["computed"] is False and found["job"] == "failed" and found["retry_after"] is None
    with app.app_context():
        assert background_jobs.run_waiting() == 0                                        # nothing new queued


def test_model_results_only_what_is_kept_and_small_numbers_hidden(app, client, survey, monkeypatch):
    """get_model_estimates and GET /results/models (MCP round 2, E7): nothing is estimated; the HB figures of an element,
    the fit of the current SEM version and the counts of the quality page as far as they are kept; under 5 persons
    "< 5" without figures."""
    from app import maxdiff_hb, quality
    from app.sem import versions as sem_versions

    experiments_on(client, "agent")
    add(client, "maxdiff")
    token = _token(client, ["data:read"])
    api = app.test_client()
    empty = _result(_tool(api, token, "get_model_estimates", survey_id=1))["structuredContent"]
    assert empty["hb"] == [] and empty["sem"] is None and empty["quality"] is None
    persons = {"n": 12}
    monkeypatch.setattr(maxdiff_hb, "load", lambda item: {"stored": True})
    monkeypatch.setattr(maxdiff_hb, "current", lambda item: {"pids": list(range(persons["n"]))})
    monkeypatch.setattr(maxdiff_hb, "summary", lambda res, labels: {
        "rows": [{"label": "Preis", "score": 31.23456, "lo": 28.0, "hi": 34.5, "u": 1.2}], "anchored": False,
        "converged": True, "rlh": {"mean": 0.61, "chance": 0.25}})
    monkeypatch.setattr(sem_versions, "page", lambda survey: {"current": type("V", (), {"number": 2, "figures": {
        "n": 40, "method": "cb", "fit": {"chi2": 3.1, "df": 2, "cfi": 0.99, "rmsea": 0.03, "srmr": 0.02},
        "r2": {"Absicht": 0.4}, "measure": {}, "paths": [["Einstellung", "Absicht", 0.5, 0.001]]}})()})
    monkeypatch.setattr(quality, "kept_patterns", lambda survey, pool: {
        "n": 40, "speeders": 3, "marked": 6, "rows": [{"column": "qc_straight", "label": "Geradeaus", "notable": 7}]})
    found = _result(_tool(api, token, "get_model_estimates", survey_id=1))["structuredContent"]
    hb = found["hb"][0]
    assert hb["state"] == "current" and hb["persons"] == 12 and hb["statements"][0]["score"] == 31.2346
    assert found["sem"]["fit"]["cfi"] == 0.99 and found["sem"]["paths"][0] == {"from": "Einstellung", "to": "Absicht",
                                                                               "std": 0.5, "p": 0.001}
    assert found["quality"]["speeders"] == "< 5" and found["quality"]["marked"] == 6
    same = api.get("/api/v1/surveys/1/results/models", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert same["hb"] == found["hb"] and same["sem"] == found["sem"]                          # the same function
    persons["n"] = 3
    small = _result(_tool(api, token, "get_model_estimates", survey_id=1))["structuredContent"]["hb"][0]
    assert small["persons"] == "< 5" and "statements" not in small
    monkeypatch.setattr(maxdiff_hb, "current", lambda item: None)
    assert _result(_tool(api, token, "get_model_estimates", survey_id=1))["structuredContent"]["hb"][0]["state"] == "stale"


def test_model_results_need_data_read(app, client, survey):
    experiments_on(client, "agent")
    reading = _token(client, ["surveys:read"])
    tools = {t["name"] for t in _result(_rpc(app.test_client(), reading, "tools/list"))["tools"]}
    assert "get_model_estimates" not in tools
