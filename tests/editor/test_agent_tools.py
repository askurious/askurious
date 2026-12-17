"""The tool layer for AI agents (app/agent_tools.py, for everyone; concept KI-Agenten-Schnittstelle 2026-10-15,
decisions 1b and 2b): the tools run the editor's own views, so roles, drafts, undo steps and the pre-launch check hold as
in the editor; reading gives no answers and no wording of NOT_SHARED constructs."""
import json
from datetime import datetime

import pytest

from app import agent_tools, constructs
from app.extensions import db
from app.models import EditStep, Item, Response, Survey, SurveyMember, User
from tests.conftest import add, experiments_on
from tests.helpers import mcp_output

ORCID = "0000-0000-0000-001X"
OTHER = "0000-0002-1825-0097"


def _call(app, name, orcid=ORCID, scope="edit", token_id=7, surveys=None, **args):
    with app.test_request_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
        agent = agent_tools.Agent(user, token_id, "Laptop", scope, surveys)
        result = agent_tools.call(agent, name, args)
        mcp_output.check(name, {k: v for k, v in result.items() if k != "_picture"})  # its outputSchema (E2)
        return result


def _refused(app, name, **args):
    with pytest.raises(agent_tools.ToolError) as e:
        _call(app, name, **args)
    return str(e.value)


@pytest.fixture
def on(app, client, survey):
    return survey


def test_open_without_the_feature(app, client, survey):
    """MCP concept E14: the tools work without the experimental feature "agent"."""
    assert _call(app, "list_surveys", scope="read")["surveys"][0]["survey_id"] == 1


def test_registry_describes_each_tool_once(app):
    names = set(agent_tools.TOOLS)
    assert {"list_surveys", "get_survey", "list_element_types", "list_constructs", "add_block", "update_block",
            "add_item", "update_item", "move_item", "delete_item", "insert_construct", "undo"} <= names
    # no tool that changes something starts, deletes a survey, or touches data, links, members or consent; the
    # tools that read data or results are those of the requests of /api/v1 (#736) and need the scope data:read
    # (get_results, MCP concept E5: summarised, small numbers as "< 5"; the data set only masked, with texts:ai)
    # the consent only through update_consent, of a draft and checked by a person before the start (concept
    # "Einwilligung über MCP", Ralf 2026-12-14); start_power_simulation starts the power simulation of the study plan,
    # not the fieldwork (concept "Studienplan über API und MCP", E9, Ralf 2026-12-15); the own links of a survey only
    # with their scope of their own and the role admin, as on "Datenerhebung" (concept "Teilnahmelinks und Gruppen über
    # MCP", Ralf 2026-12-17); the general link and removing a link stay with people
    for t in agent_tools.TOOLS.values():
        if "link" in t.name and t.name != "get_participation_link":   # the general link: read only, surveys:read
            assert t.scope == "links:write" and t.role == "admin", t.name
            assert "remove" not in t.name and "general" not in t.name, t.name
        if not t.read_only and t.name != "start_power_simulation":
            words = ("start", "stop", "data", "member", "result") + (() if t.scope == "links:write" else ("link",))
            assert not any(word in t.name for word in words), t.name
            assert "consent" not in t.name or t.name == "update_consent", t.name
        if "data" in t.name or "result" in t.name:
            assert t.scope == "data:read", t.name
    for t in agent_tools.TOOLS.values():
        d = t.describe()
        assert d["inputSchema"]["type"] == "object" and d["annotations"]["readOnlyHint"] == t.read_only
        assert set(d["_meta"]["de.askurious/hints"]) == {"readOnlyHint", "consequentialHint", "untrustedContentHint"}
    read = agent_tools.Agent(None, 1, "x", agent_tools.READ)
    assert all(t.read_only for t in agent_tools.available(read))


def test_read_scope_offers_no_write_tool(app, on):
    with pytest.raises(KeyError):
        _call(app, "add_block", scope="read", survey_id=1)


def test_reading_gives_structure_but_no_answers(app, client, on):
    add(client, "text_input")                                         # item 2
    client.post("/surveys/1/editor/items/2", data={"code": "beruf", "question": "Ihr Beruf?"})
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.responses.append(Response(status=Response.COMPLETED, started_at=datetime(2026, 9, 2),
                                    completed_at=datetime(2026, 9, 2), answers={"2": "Geheimagentin"}))
        db.session.commit()
    listed = _call(app, "list_surveys")["surveys"]
    assert [s["survey_id"] for s in listed] == [1] and listed[0]["editable"] and listed[0]["role"] == "admin"
    got = _call(app, "get_survey", survey_id=1)
    text = json.dumps(got, ensure_ascii=False)
    assert "Ihr Beruf?" in text and "beruf" in text
    assert "Geheimagentin" not in text and "responses" not in text
    consent = next(i for b in got["blocks"] for i in b["items"] if i["type"] == "consent")
    assert "contact_email" not in consent["config"] and "researchers" not in consent["config"]
    assert _call(app, "list_element_types", survey_id=1)["element_types"]
    assert any(c["key"] == "gdms" and not c["wording_shared"] for c in _call(app, "list_constructs", limit=200)["constructs"])


def test_survey_outside_the_token_list_or_without_role_is_not_there(app, client, on):
    assert "Keine Befragung" in _refused(app, "get_survey", survey_id=1, surveys=[99])
    assert "Keine Befragung" in _refused(app, "get_survey", survey_id=42)
    assert _call(app, "list_surveys", surveys=[99])["surveys"] == []


def test_add_and_update_an_element_with_one_undo_step_each(app, client, on):
    added = _call(app, "add_item", survey_id=1, block_id=2, type="single_choice")
    item_id = added["items"][0]["item_id"]
    got = _call(app, "get_item", survey_id=1, item_id=item_id)
    assert "question" in got["fields"] and got["controls"]["answer_mode"]["kind"] == "radio"
    assert got["base"] and "csrf_token" not in got["fields"]
    done = _call(app, "update_item", survey_id=1, item_id=item_id, base=got["base"], fields={
        "code": "lieblingsfarbe", "question": "Welche Farbe?", "answer_mode": "required",
        "option_id": ["", ""], "option_code": ["1", "2"], "option_label": ["Rot", "Blau"]})
    assert done["code"] == "lieblingsfarbe"
    with app.app_context():
        item = db.session.get(Item, item_id)
        assert item.code == "lieblingsfarbe" and item.answer_mode == "required"
        assert [item.texts["de"]["options"][o["id"]] for o in item.config["options"]] == ["Rot", "Blau"]
        steps = db.session.scalars(db.select(EditStep).order_by(EditStep.id)).all()
        assert [s.data.get("agent") for s in steps] == [7, 7]
        assert all(s.label.startswith("KI-Agent (Token „Laptop“): ") for s in steps)
        assert steps[-1].data["label_en"].startswith("AI agent (token “Laptop”): ")
    # the editor's checks hold: a stale base is a conflict, an unknown field is refused, not added
    assert "Diese Felder hat das Element nicht" in _refused(app, "update_item", survey_id=1, item_id=item_id,
                                                            fields={"evil": "1"})
    assert "Nicht gespeichert" in _refused(app, "update_item", survey_id=1, item_id=item_id, base=got["base"],
                                           fields={"question": "Doch anders?"})
    # the agent's own step can be taken back; a step of the person cannot
    assert _call(app, "undo", survey_id=1)["undone"]
    add(client, "text_input")
    assert "nicht von diesem Agenten" in _refused(app, "undo", survey_id=1)


def test_blocks_moving_and_deleting(app, client, on):
    block = _call(app, "add_block", survey_id=1, title="Demografie")["block_id"]
    _call(app, "update_block", survey_id=1, block_id=block, randomize_items=True)
    first = _call(app, "add_item", survey_id=1, block_id=2, type="text_input")["items"][0]["item_id"]
    moved = _call(app, "move_item", survey_id=1, item_id=first, block_id=block, position=0)
    assert moved["block_id"] == block
    with app.app_context():
        from app.models import Block

        b = db.session.get(Block, block)
        assert b.titles["de"] == "Demografie" and b.randomize_items
    assert _call(app, "delete_item", survey_id=1, item_id=first)["deleted"]
    with app.app_context():
        s = db.session.get(Survey, 1)
        assert db.session.get(Item, first) is None and len(s.trash) == 1      # in the bin, not gone
    assert "Einwilligung" in _refused(app, "delete_item", survey_id=1, item_id=1)
    assert "Einwilligung" in _refused(app, "update_item", survey_id=1, item_id=1, fields={"question": "x"})
    assert "nicht hinzufügen" in _refused(app, "add_item", survey_id=1, block_id=2, type="consent")


def test_viewer_cannot_edit_and_running_survey_is_refused(app, client, on):
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.members.append(SurveyMember(orcid=OTHER, name="Kollegin", role="viewer", position=1))
        db.session.commit()
    client.get("/auth/logout")
    client.get(f"/auth/dev-login?orcid={OTHER}&name=Kollegin")
    client.post("/terms/", data={"accept": "1"})
    assert _call(app, "get_survey", orcid=OTHER, survey_id=1)["blocks"]       # reading is fine
    assert "fehlen die Rechte" in _refused(app, "add_item", orcid=OTHER, survey_id=1, block_id=2, type="text_input")
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.status = Survey.RUNNING
        db.session.commit()
    assert "Nur Textkorrekturen" in _refused(app, "add_block", survey_id=1)
    assert "Nur Textkorrekturen" in _refused(app, "update_item", survey_id=1, item_id=1, fields={})


def test_not_shared_wording_is_withheld(app, client, on):
    from tests.instrument_permissions import grant_instrument

    grant_instrument(app, "gdms")  # inserting it needs a documented permission since PR #1187
    added = _call(app, "insert_construct", survey_id=1, block_id=2, construct_key="gdms")
    item_id = added["items"][0]["item_id"]
    with app.app_context():
        wording = constructs.instrument_wordings()["gdms"]["statements"][0]["en"]
    got = _call(app, "get_survey", survey_id=1)
    item = next(i for b in got["blocks"] for i in b["items"] if i["id"] == item_id)
    assert item["construct"]["key"] == "gdms" and "Scott" in item["construct"]["source"]
    assert wording not in json.dumps(got, ensure_ascii=False) and "texts" not in item
    one = _call(app, "get_item", survey_id=1, item_id=item_id)
    assert "fields" not in one and wording not in json.dumps(one, ensure_ascii=False)
    assert "Wortlaut" in _refused(app, "update_item", survey_id=1, item_id=item_id, fields={"question": "x"})
    book = _call(app, "get_codebook", survey_id=1)  # the codebook of the agent: names stand in for the labels
    assert book["columns"] and wording not in json.dumps(book, ensure_ascii=False)
    with app.app_context():
        from app import api_queries

        survey = db.session.get(Survey, 1)
        own = api_queries.codebook(survey, api_queries.pool(survey))  # the person's own program gets the labels
        assert {c["name"] for c in own} == {c["name"] for c in book["columns"]}


def test_form_parser_reads_what_a_browser_sends():
    html = """<form class="stack item-editor"><input name="csrf_token" value="t"><input name="code" value="Q1">
      <input type="checkbox" name="opt" value="a" checked><input type="checkbox" name="opt" value="b">
      <input name="off" value="x" disabled><template><input name="row" value="tpl"></template>
      <textarea name="question">
Hallo &amp; tschüss</textarea><select name="mode"><option value="1">eins<option value="2" selected>zwei</select>
      <button name="after" value="back">s</button></form><form><input name="other"></form>"""
    values, controls = agent_tools.form_fields(html)
    assert values == [("csrf_token", "t"), ("code", "Q1"), ("opt", "a"), ("question", "Hallo & tschüss"), ("mode", "2")]
    assert controls["opt"] == {"kind": "checkbox", "choices": ["a", "b"]} and "row" not in controls and "other" not in controls
    merged = agent_tools.merged_form(values, controls, {"opt": ["a", "b"], "mode": "1"})
    assert merged == [("csrf_token", "t"), ("code", "Q1"), ("opt", "a"), ("opt", "b"), ("question", "Hallo & tschüss"),
                      ("mode", "1")]
    with pytest.raises(agent_tools.ToolError):
        agent_tools.merged_form(values, controls, {"mode": "3"})


def test_interview_guide_is_refused_by_the_write_tools(app, client, on):
    """Code review 2026-10-15, H2: the write tools run the editor's views without before_request, so a guide got a
    block behind its short questionnaire and postscript. Now the tools refuse guides, and an inner call keeps to
    the pages a guide has not (interview.guard)."""
    from tests.interview.test_interview import blocks, make

    experiments_on(client, "interview")
    code, sid = make(app, client)
    before = blocks(app, sid)
    assert "Interviewleitfäden" in _refused(app, "add_block", survey_id=sid)
    assert blocks(app, sid) == before
    with app.test_request_context():
        guide = db.session.get(Survey, sid)
        user = db.session.scalar(db.select(User).filter_by(orcid=ORCID))
        with agent_tools.acting(agent_tools.Agent(user, 7, "Laptop", "edit", None)):
            with pytest.raises(agent_tools.ToolError):
                agent_tools.editor_call("editor.add_block", guide)
    assert blocks(app, sid) == before


def test_an_unknown_element_type_is_named(app, on):
    """An unknown type got the answer "no draft, or your role is not enough" (probe 2026-12-03)."""
    message = _refused(app, "add_item", survey_id=1, block_id=2, type="single")
    assert "single" in message and "list_element_types" in message


def test_a_batch_is_one_step_and_all_or_nothing(app, client, on):
    """apply_changes (MCP round 2, E3): changes in order, later ones name results of earlier ones, one undo step."""
    with app.app_context():
        items_before = db.session.scalar(db.select(db.func.count(Item.id)))
    done = _call(app, "apply_changes", survey_id=1, changes=[
        {"tool": "add_block", "arguments": {"title": "Freizeit"}},
        {"tool": "add_item", "arguments": {"block_id": "$1.block_id", "type": "text_input"}},
        {"tool": "update_item", "arguments": {"item_id": "$2.items.0.item_id", "fields": {"code": "hobby"}}}])
    assert done["applied"] == 3 and done["results"][2]["code"] == "hobby"
    with app.app_context():
        steps = db.session.scalars(db.select(EditStep)).all()
        assert len(steps) == 1 and steps[0].label == "KI-Agent (Token „Laptop“): 3 Änderungen auf einmal"
        assert steps[0].data["agent"] == 7
    assert _call(app, "undo", survey_id=1)["undone"]
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Item.id))) == items_before
        assert db.session.scalar(db.select(Item).filter_by(code="hobby")) is None

    # a refused change takes back those before it: nothing stays
    refused = _refused(app, "apply_changes", survey_id=1, changes=[
        {"tool": "add_item", "arguments": {"block_id": 2, "type": "text_input"}},
        {"tool": "add_item", "arguments": {"block_id": 2, "type": "no_such_type"}}])
    assert "Änderung 2 (add_item) abgelehnt" in refused and "Nichts wurde geändert" in refused
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Item.id))) == items_before


def test_a_batch_names_what_it_cannot_do(app, client, on):
    assert "keine frühere Änderung" in _refused(app, "apply_changes", survey_id=1, changes=[
        {"tool": "add_item", "arguments": {"block_id": "$1.block_id", "type": "text_input"}}])
    assert "Jede Änderung braucht" in _refused(app, "apply_changes", survey_id=1, changes=[{"tool": "delete_survey"}])
    assert "Befragung des Aufrufs" in _refused(app, "apply_changes", survey_id=1, changes=[
        {"tool": "add_block", "arguments": {"survey_id": 2}}])
    too_many = [{"tool": "add_block", "arguments": {}}] * (agent_tools.BATCH_MAX + 1)
    assert "1 bis 50" in _refused(app, "apply_changes", survey_id=1, changes=too_many)


def test_a_long_batch_stays_one_step(app, client, on):
    """More changes than the history keeps (undo.KEEP) still make one step, which takes all of them back."""
    from app import undo
    from app.models import Block

    with app.app_context():
        blocks = db.session.scalar(db.select(db.func.count(Block.id)))
    _call(app, "apply_changes", survey_id=1,
          changes=[{"tool": "add_block", "arguments": {"title": f"B{n}"}} for n in range(undo.KEEP + 5)])
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(EditStep.id))) == 1
        assert db.session.scalar(db.select(db.func.count(Block.id))) == blocks + undo.KEEP + 5
    _call(app, "undo", survey_id=1)
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Block.id))) == blocks


def test_redo_makes_the_agents_own_undone_step_again(app, client, on):
    """redo (MCP round 2, E4): only the agent's own step that undo took back, and only while nothing came after it."""
    assert "nichts mehr zu wiederholen" in _refused(app, "redo", survey_id=1)
    item_id = _call(app, "add_item", survey_id=1, block_id=2, type="text_input")["items"][0]["item_id"]
    _call(app, "undo", survey_id=1)
    with app.app_context():
        assert db.session.get(Item, item_id) is None
    assert _call(app, "redo", survey_id=1)["redone"]
    with app.app_context():
        assert db.session.get(Item, item_id) is not None
    # a step of another token on top of the redo list is not this agent's
    _call(app, "undo", survey_id=1)
    assert "nicht von diesem Agenten" in _refused(app, "redo", survey_id=1, token_id=8)
    # a new change ends what can be redone
    add(client, "text_input")
    assert "nichts mehr zu wiederholen" in _refused(app, "redo", survey_id=1)


def _ready(client):
    """A draft whose pre-launch check has no error: consent, one question, the project facts."""
    from tests.analysis.test_pagetime import setup

    setup(client, pages=1)


def test_a_test_run_fills_a_draft_with_dummies(app, client, on):
    """generate_dummies / dummy_progress (MCP round 2, E5): a job of the container "jobs", within the call without it."""
    _ready(client)
    started = _call(app, "generate_dummies", survey_id=1, n=3)
    assert started["requested"] == 3 and started["dummy_participations"] == 3 and started["state"] is None
    assert _call(app, "dummy_progress", survey_id=1, scope="read")["dummy_participations"] == 3
    app.config["DUMMY_MAX"] = 4
    assert _call(app, "generate_dummies", survey_id=1, n=10)["dummy_participations"] == 4      # up to the limit
    assert "mehr gehen nicht" in _refused(app, "generate_dummies", survey_id=1, n=1)


def test_a_test_run_waits_for_the_container_and_runs_once_at_a_time(app, client, on):
    from app import background_jobs

    _ready(client)
    app.config["BACKGROUND_QUEUE"] = True
    try:
        assert _call(app, "generate_dummies", survey_id=1, n=2)["state"] == "waiting"
        assert "entstehen schon Dummy-Daten" in _refused(app, "generate_dummies", survey_id=1, n=2)
        with app.app_context():
            assert background_jobs.run_waiting() == 1
        progress = _call(app, "dummy_progress", survey_id=1)
        assert progress["state"] == "done" and progress["dummy_participations"] == 2
    finally:
        app.config["BACKGROUND_QUEUE"] = False


def test_a_test_run_needs_a_draft_without_errors(app, client, on):
    with app.app_context():
        db.session.get(Survey, 1).status = Survey.RUNNING
        db.session.commit()
    assert "Nur Textkorrekturen" in _refused(app, "generate_dummies", survey_id=1, n=2)
