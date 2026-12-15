"""Changing the study plan of a draft through both doors (app/agent_tools_plan.py; concept "Studienplan über API und
MCP", E3 to E5): only what is given changes, through the rules of study_plan.clean; unknown variable names are refused
with the list of possible ones; drafts only; one undo step each, also inside apply_changes."""
from app import study_plan
from app.extensions import db
from app.models import Survey
from tests.analysis.test_study_plan import _plan, _questions
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token


def _plan_now(app):
    with app.app_context():
        s = db.session.get(Survey, 1)
        return study_plan.plan_of(s), s.research_question


def test_only_what_is_given_changes(app, client, survey):
    _questions(client, app)
    _plan(client)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    r = _rest(api, write, "PATCH", "/surveys/1/plan", {"design": "experiment", "sample": {"exclusions": 15},
                                                       "holm": True})
    assert r.status_code == 200, r.get_json()
    assert set(r.get_json()["changed"]) == {"design", "sample", "holm"}
    plan, question = _plan_now(app)
    assert plan["design"] == "experiment" and plan["holm"] is True and plan["sample"]["exclusions"] == 15
    assert plan["sample"]["target"] == 120 and plan["sample"]["recruitment"] == "convenience"   # kept
    assert len(plan["hypotheses"]) == 2 and question == "Pendeln Gruppen unterschiedlich lange?"
    bad = _rest(api, write, "PATCH", "/surveys/1/plan", {"sample": {"exclusions": 95}})
    assert bad.status_code == 422 and "sample.exclusions" in bad.get_json()["detail"]
    assert _rest(api, write, "PATCH", "/surveys/1/plan", {"design": "kreuz"}).status_code == 422
    unknown = _rest(api, write, "PATCH", "/surveys/1/plan", {"sem": {"controls": ["alter"]}})
    assert unknown.status_code == 422 and "gruppe" in unknown.get_json()["detail"]      # names the possible ones
    read = _token(client, ["surveys:read"])
    assert _rest(api, read, "PATCH", "/surveys/1/plan", {"holm": False}).status_code == 403


def test_hypotheses_are_added_changed_and_deleted_and_undone(app, client, survey):
    _questions(client, app)
    _plan(client)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    made = _rest(api, write, "POST", "/surveys/1/plan/hypotheses",
                 {"text": "Mehr Minuten bei Gruppe B", "kind": "difference", "iv": "gruppe", "dv": "minuten",
                  "effect": 0.4, "basis": "literature", "position": 1})
    assert made.status_code == 201, made.get_json()
    hid = made.get_json()["id"]
    plan, _ = _plan_now(app)
    assert plan["hypotheses"][0]["id"] == hid and plan["hypotheses"][0]["effect"] == 0.4 and len(plan["hypotheses"]) == 3
    wrong = _rest(api, write, "POST", "/surveys/1/plan/hypotheses", {"text": "x", "iv": "alter", "dv": "minuten"})
    assert wrong.status_code == 422 and "minuten" in wrong.get_json()["detail"]
    changed = _result(_tool(api, write, "update_hypothesis", survey_id=1, hid=hid, kind="mediation", mv="minuten"))
    assert changed["isError"] is False, changed
    plan, _ = _plan_now(app)
    assert plan["hypotheses"][0]["kind"] == "mediation" and plan["hypotheses"][0]["mv"] == "minuten"
    assert plan["hypotheses"][0]["text"] == "Mehr Minuten bei Gruppe B"                  # kept
    assert _result(_tool(api, write, "update_hypothesis", survey_id=1, hid="nope", text="x"))["isError"]
    gone = _rest(api, write, "DELETE", f"/surveys/1/plan/hypotheses/{hid}")
    assert gone.status_code == 200 and gone.get_json()["deleted"]
    assert len(_plan_now(app)[0]["hypotheses"]) == 2
    assert _result(_tool(api, write, "undo", survey_id=1))["isError"] is False
    assert [h["id"] for h in _plan_now(app)[0]["hypotheses"]][0] == hid                # back again


def test_groups_and_dry_run(app, client, survey):
    _questions(client, app)
    _plan(client)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    hid = _plan_now(app)[0]["hypotheses"][0]["id"]
    assert _rest(api, write, "PATCH", f"/surveys/1/plan/hypotheses/{hid}", {"groups": ["7"]}).status_code == 422
    tried = _rest(api, write, "PATCH", f"/surveys/1/plan/hypotheses/{hid}?dry_run=true", {"text": "Probe"})
    assert tried.status_code == 200 and tried.get_json()["dry_run"] is True
    assert _plan_now(app)[0]["hypotheses"][0]["text"] == "Gruppe A pendelt länger als B"


def test_only_drafts_and_in_one_batch(app, client, survey):
    _questions(client, app)
    _plan(client)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    batch = _result(_tool(api, write, "apply_changes", survey_id=1, changes=[
        {"tool": "add_hypothesis", "arguments": {"text": "Erste", "kind": "correlation", "iv": "gruppe", "dv": "minuten"}},
        {"tool": "update_hypothesis", "arguments": {"hid": "$1.id", "text": "Erste, geändert"}},
        {"tool": "update_study_plan", "arguments": {"rules": "keine"}}]))
    assert batch["isError"] is False, batch
    plan, _ = _plan_now(app)
    assert plan["hypotheses"][-1]["text"] == "Erste, geändert" and plan["rules"] == "keine"
    assert _result(_tool(api, write, "undo", survey_id=1))["isError"] is False        # the batch is one step
    plan, _ = _plan_now(app)
    assert len(plan["hypotheses"]) == 2 and plan["rules"].startswith("Speeder")
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.status = "active"
        db.session.commit()
    refused = _rest(api, write, "PATCH", "/surveys/1/plan", {"holm": True})
    assert refused.status_code == 422 and "Abweichung" in refused.get_json()["detail"]


def test_the_research_question_is_undone_with_the_role_edit(app, client, survey):
    """The research question goes with the plan (undo part "plan"), not with the settings only admins take back."""
    _questions(client, app)
    _plan(client)
    write = _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    assert _rest(api, write, "PATCH", "/surveys/1/plan", {"research_question": "Neu?"}).status_code == 200
    assert _plan_now(app)[1] == "Neu?"
    with app.app_context():
        from app.models import EditStep
        step = db.session.scalars(db.select(EditStep).order_by(EditStep.id.desc())).first()
        assert set(step.data["parts"]) == {"plan"} and step.need == "editor"
    assert _result(_tool(api, write, "undo", survey_id=1))["isError"] is False
    assert _plan_now(app)[1] == "Pendeln Gruppen unterschiedlich lange?"
    assert _result(_tool(api, write, "redo", survey_id=1))["isError"] is False
    assert _plan_now(app)[1] == "Neu?"
