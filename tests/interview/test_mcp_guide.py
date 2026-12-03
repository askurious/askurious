"""Interview guides through MCP (MCP concept E4): get_guide (also GET /api/v1/surveys/{id}/guide, scope surveys:read)
and the write tools of a draft guide, which run the functions of the guide page (app/interview/base.py), not the
element editor: topics, guiding questions, sub-questions, changing and deleting; each a step in the undo history."""
from app.extensions import db
from app.models import EditStep, Item, Survey
from tests.conftest import experiments_on
from tests.interview.test_interview import first, make
from tests.privacy.test_agent_access import _create, _tool
from tests.privacy.test_mcp_survey_tools import _token


def _ok(r):
    result = r.get_json()["result"]
    assert result["isError"] is False, result["content"]
    return result["structuredContent"]


def test_read_and_edit_a_guide_through_mcp(app, client):
    code, sid = make(app, client)
    experiments_on(client, "agent")
    _, token = _create(client, scope="edit")
    api = app.test_client()
    guide = _ok(_tool(api, token, "get_guide", survey_id=sid))
    assert {p["part"] for p in guide["parts"]} >= {"guide"}
    reading = _token(client, ["surveys:read"])
    same = api.get(f"/api/v1/surveys/{sid}/guide", headers={"Authorization": f"Bearer {reading}"}).get_json()
    assert same["parts"] == guide["parts"]                                             # the same function
    topic = _ok(_tool(api, token, "add_guide_topic", survey_id=sid, title="Alltag"))
    assert topic["title"] == "Alltag"
    _ok(_tool(api, token, "rename_guide_topic", survey_id=sid, block_id=topic["block_id"], title="Alltag mit Pflege"))
    question = _ok(_tool(api, token, "add_guide_question", survey_id=sid, block_id=topic["block_id"],
                         question="Wie sieht ein typischer Tag aus?", aspects=["Morgen", "Abend"]))
    sub = _ok(_tool(api, token, "add_guide_subquestion", survey_id=sid, item_id=question["item_id"],
                    question="Und am Wochenende?", when="falls zutreffend"))
    assert sub["sub_of"] == question["item_id"]
    _ok(_tool(api, token, "update_guide_question", survey_id=sid, item_id=question["item_id"], core=True, minutes=15))
    after = _ok(_tool(api, token, "get_guide", survey_id=sid))
    block = next(p for p in after["parts"] if p["block_id"] == topic["block_id"])
    assert block["title"] == "Alltag mit Pflege"
    rows = {r["item_id"]: r for r in block["items"]}
    assert rows[question["item_id"]]["aspects"] == ["Morgen", "Abend"] and rows[question["item_id"]]["core"] is True
    assert rows[sub["item_id"]]["sub_of"] == question["item_id"] and rows[sub["item_id"]]["when"] == "falls zutreffend"
    _ok(_tool(api, token, "delete_guide_question", survey_id=sid, item_id=question["item_id"]))
    with app.app_context():
        assert db.session.get(Item, sub["item_id"]).config["sub"] is False             # stands as a Leitfrage now
        labels = [s.label for s in db.session.scalars(db.select(EditStep).filter_by(survey_id=sid))]
        assert len(labels) >= 6
    # the element editor's tools stay closed to a guide
    refused = _tool(api, token, "add_block", survey_id=sid).get_json()["result"]
    assert refused["isError"] is True


def test_guide_tools_refuse_a_questionnaire_and_a_running_guide(app, client, survey):
    experiments_on(client, "agent")
    _, token = _create(client, scope="edit")
    api = app.test_client()
    assert _tool(api, token, "get_guide", survey_id=1).get_json()["result"]["isError"] is True
    code, sid = make(app, client)
    with app.app_context():
        db.session.get(Survey, sid).status = Survey.RUNNING
        db.session.commit()
    item_id = first(app, sid)
    r = _tool(api, token, "update_guide_question", survey_id=sid, item_id=item_id, question="x").get_json()["result"]
    assert r["isError"] is True


def test_undo_takes_back_the_agents_own_last_step_of_a_guide(app, client):
    code, sid = make(app, client)
    experiments_on(client, "agent")
    _, token = _create(client, scope="edit")
    api = app.test_client()
    topic = next(p for p in _ok(_tool(api, token, "get_guide", survey_id=sid))["parts"] if p["part"] == "guide")
    question = _ok(_tool(api, token, "add_guide_question", survey_id=sid, block_id=topic["block_id"],
                         question="Was hat sich verändert?"))
    with app.app_context():
        step = db.session.scalars(db.select(EditStep).filter_by(survey_id=sid).order_by(EditStep.id.desc())).first()
        assert step.data.get("agent") is not None and step.label.startswith("KI-Agent (Token ")
    undone = _ok(_tool(api, token, "undo", survey_id=sid))
    assert undone["undone"]
    with app.app_context():
        assert db.session.get(Item, question["item_id"]) is None                       # the question is gone again
    assert _ok(_tool(api, token, "redo", survey_id=sid))["redone"]                         # and back (E4)
    with app.app_context():
        assert db.session.get(Item, question["item_id"]) is not None
    _ok(_tool(api, token, "undo", survey_id=sid))
    # a step of the person on top: the agent does not take it back
    _ok(_tool(api, token, "add_guide_question", survey_id=sid, block_id=topic["block_id"], question="Noch eine?"))
    assert client.post(f"/surveys/{sid}/editor/blocks/{topic['block_id']}/items",
                       data={"type": "guide_question"}).status_code == 302
    refused = _tool(api, token, "undo", survey_id=sid).get_json()["result"]
    assert refused["isError"] is True and "nicht von diesem Agenten" in refused["content"][0]["text"]
    # a running guide stays closed
    with app.app_context():
        db.session.get(Survey, sid).status = Survey.RUNNING
        db.session.commit()
    assert _tool(api, token, "undo", survey_id=sid).get_json()["result"]["isError"] is True
