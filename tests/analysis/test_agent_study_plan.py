"""The study plan through both doors (app/agent_tools_plan.py; concept "Studienplan über API und MCP", Ralf 2026-12-15):
reading the plan with what Askurious computes from it apart, the pre-registrations with their ZIP only as a link for an
agent, and the power simulations of the page started by a program."""
from werkzeug.datastructures import MultiDict

from app import constructs
from app.extensions import db
from app.models import Survey
from tests.analysis.test_sem_survey import _survey as sem_survey
from tests.analysis.test_study_plan import _plan, _questions
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token


def test_the_plan_is_read_with_what_is_computed_apart(app, client, survey):
    _questions(client, app)
    _plan(client, h_effect=["0,5", ""], sample_exclusions="20")
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    r = _rest(api, token, "GET", "/surveys/1/plan")
    assert r.status_code == 200, r.get_json()
    got = r.get_json()
    assert got["research_question"] == "Pendeln Gruppen unterschiedlich lange?" and got["goals"] == ["difference"]
    assert got["design"] == "cross" and got["sample"]["target"] == 120 and got["rules"].startswith("Speeder")
    first, second = got["hypotheses"]
    assert first["kind"] == "difference" and first["iv"] == "gruppe" and first["dv"] == "minuten"
    assert first["effect"] == 0.5 and first["mv"] == "" and first["after_start"] is False
    assert first["computed"]["suggested_analysis"] == "t" and first["computed"]["required_n"] == 128
    assert first["computed"]["labels"] == {"iv": "gruppe · Gruppe?", "dv": "minuten · Wie viele Minuten?"}
    assert first["computed"]["missing"] == [] and second["computed"]["required_n"] is None
    assert got["computed"]["required_n"] == 128 and got["computed"]["with_exclusions"] == 160
    assert {"code": "gruppe", "label": "gruppe · Gruppe?"} in got["computed"]["measures"]
    assert got["editable"] is True and r.headers["ETag"].strip('"') == got["version"]
    assert "layout" not in got and got["computed"]["simulation"] == {"sem": None, "panel": None}
    same = _result(_tool(api, token, "get_study_plan", survey_id=1))
    assert same["isError"] is False and same["structuredContent"]["hypotheses"][0]["id"] == first["id"]


def test_licensed_wording_goes_to_a_model_only_by_name(app, client, survey, monkeypatch):
    _questions(client, app)
    _plan(client)
    monkeypatch.setattr(constructs, "wording_withheld", lambda item: item.code == "minuten")
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    by_mcp = _result(_tool(api, token, "get_study_plan", survey_id=1))["structuredContent"]
    assert by_mcp["hypotheses"][0]["computed"]["labels"]["dv"] == "minuten"
    assert "Wie viele Minuten" not in str(by_mcp)
    by_rest = _rest(api, token, "GET", "/surveys/1/plan").get_json()               # the person's own program
    assert by_rest["hypotheses"][0]["computed"]["labels"]["dv"] == "minuten · Wie viele Minuten?"


def test_deviations_after_the_start_name_no_person(app, client, survey):
    _questions(client, app)
    _plan(client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.status = "active"
        db.session.commit()
    _plan(client, sample_target="150")
    token = _token(client, ["surveys:read"])
    got = _rest(app.test_client(), token, "GET", "/surveys/1/plan").get_json()
    assert got["editable"] is False and got["deviations"] and set(got["deviations"][0]) == {"at", "what"}
    assert "Stichprobe" in got["deviations"][0]["what"]


def test_pre_registrations_are_listed_and_their_zip_is_only_a_link(app, client, survey):
    from tests.exports.test_prereg import _start

    _start(client)
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    listed = _rest(api, token, "GET", "/surveys/1/preregistrations").get_json()["preregistrations"]
    [entry] = listed
    assert entry["version"] == 1 and len(entry["sha256"]) == 64 and entry["current_version"]
    assert entry["differences"] == {"count": 0, "items": []}
    r = _rest(api, token, "GET", f"/surveys/1/preregistrations/{entry['name']}")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    import hashlib

    assert hashlib.sha256(r.data).hexdigest() == entry["sha256"]
    assert _rest(api, token, "GET", "/surveys/1/preregistrations/v9_20260101-000000.zip").status_code == 404
    tool = _result(_tool(api, token, "list_preregistrations", survey_id=1))["structuredContent"]
    assert tool["preregistrations"][0]["name"] == entry["name"]
    got = _tool(api, token, "get_preregistration_file", survey_id=1, snapshot=entry["name"]).get_json()["result"]
    assert got["isError"] is False and "download" in got["structuredContent"]
    assert not any(c.get("type") == "resource" for c in got["content"])    # never the file in the message


def test_a_power_simulation_is_started_and_read_in_the_plan(app, client, survey, monkeypatch):
    sem_survey(app, client, n=10, plan=False)
    client.post("/surveys/1/researchdesign", data=MultiDict({
        "research_question": "TB", "goal": "correlation", "design": "cross", "sample_target": "250",
        "h_id": ["", ""], "h_text": ["TB wirkt auf Einstellung", "Einstellung wirkt auf Absicht"],
        "h_kind": ["effect", "effect"], "h_dir": ["pos", "pos"], "h_iv": ["tb", "einst"], "h_dv": ["einst", "absicht"],
        "h_analysis": ["sem", "sem"], "h_effect": ["0,3", "0,3"], "sem_method": "cb", "sem_shown": "1"}))
    from app.sem import planning as sem_planning

    monkeypatch.setattr(sem_planning, "POWER_REPS", 40)
    app.config["HB_SYNC"] = True
    read, write = _token(client, ["surveys:read"]), _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    before = _rest(api, read, "GET", "/surveys/1/plan").get_json()["computed"]["simulation"]
    assert before["sem"]["state"] == "none" and before["sem"]["n"] == 250 and before["panel"] is None
    assert _rest(api, read, "POST", "/surveys/1/plan/simulation", {"model": "sem"}).status_code == 403
    r = _rest(api, write, "POST", "/surveys/1/plan/simulation", {"model": "sem"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["state"] == "started" and r.get_json()["simulation"]["state"] == "done"
    sim = _result(_tool(api, read, "get_study_plan", survey_id=1))["structuredContent"]["computed"]["simulation"]["sem"]
    assert sim["state"] == "done" and sim["reps"] == 40 and sim["drawn_n"] == 250
    assert [p["number"] for p in sim["power"]] == [1, 2] and all(0 <= p["power"] <= 1 for p in sim["power"])
    again = _result(_tool(api, write, "start_power_simulation", survey_id=1, model="sem"))["structuredContent"]
    assert again["state"] == "current"
    panel = _result(_tool(api, write, "start_power_simulation", survey_id=1, model="panel"))["structuredContent"]
    assert panel["state"] == "nothing" and panel["simulation"] is None and "Wirkung über die Zeit" in panel["reason"]


def test_the_daily_number_of_simulations_holds(app, client, survey, monkeypatch):
    sem_survey(app, client, n=10, plan=False)
    client.post("/surveys/1/researchdesign", data=MultiDict({
        "research_question": "TB", "goal": "correlation", "design": "cross", "sample_target": "250",
        "h_id": [""], "h_text": ["TB wirkt auf Einstellung"], "h_kind": ["effect"], "h_dir": ["pos"], "h_iv": ["tb"],
        "h_dv": ["einst"], "h_analysis": ["sem"], "h_effect": ["0,3"], "sem_method": "cb", "sem_shown": "1"}))
    from app.sem import planning as sem_planning

    monkeypatch.setattr(sem_planning, "POWER_REPS", 20)
    app.config.update(HB_SYNC=True, AGENT_SIMULATION_LIMIT=1)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    assert _result(_tool(api, write, "start_power_simulation", survey_id=1, model="sem"))["isError"] is False
    client.post("/surveys/1/researchdesign", data=MultiDict({
        "research_question": "TB", "goal": "correlation", "design": "cross", "sample_target": "300",
        "h_id": [""], "h_text": ["TB wirkt auf Einstellung"], "h_kind": ["effect"], "h_dir": ["pos"], "h_iv": ["tb"],
        "h_dv": ["einst"], "h_analysis": ["sem"], "h_effect": ["0,3"], "sem_method": "cb", "sem_shown": "1"}))
    refused = _rest(api, write, "POST", "/surveys/1/plan/simulation", {"model": "sem"})
    assert refused.status_code == 422 and "Simulationen" in refused.get_json()["detail"]
