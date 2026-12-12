"""A dry run of a writing tool (app/agent_tools.py, dry_run; API concept E6): the same function with the same checks
runs and is rolled back, through MCP and /api/v1 alike. Nothing stays, no undo step, nothing started, and the log
names it a dry run; the answer is the tool's with dry_run true and the paths of the questionnaire that would change."""
from flask import g

from app import agent_tools, background_jobs
from app.extensions import db
from app.models import AccessLog, Block, EditStep, Item, Survey
from tests.conftest import add
from tests.editor.test_agent_tools import _call, _refused
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token


def _state(app):
    with app.app_context():
        return (db.session.scalar(db.select(db.func.count(Item.id))), db.session.scalar(db.select(db.func.count(Block.id))),
                db.session.scalar(db.select(db.func.count(EditStep.id))), db.session.get(Survey, 1).title)


def requests_as_tools():
    """The tools app/api/tools_page.install makes from requests of /api/v1 (reading a file in, uploads): they keep the
    transaction of their request and offer neither a dry run nor a version."""
    from app.api import tools_page  # once the app is built: imported first, it would install before the other routes
    every = {**tools_page.NAMES, **tools_page.DATA, **tools_page.TRANSCRIPTS, **tools_page.CODINGS}
    return {name for name, _de, _en in every.values()}


def test_every_writing_tool_but_those_that_start_work_offers_it(app):
    made = requests_as_tools()
    assert "import_survey_file" in made and "import_survey_file" in agent_tools.TOOLS  # installed with the app
    for found in agent_tools.TOOLS.values():
        if found.name in made:
            assert "dry_run" not in found.schema["properties"], found.name
            continue
        offered = "dry_run" in found.schema["properties"]
        assert offered == (not found.read_only and found.name not in agent_tools.NO_DRY_RUN), found.name
        if offered and found.output:
            assert {"dry_run", "changes"} <= set(found.output["properties"])


def test_a_dry_run_keeps_nothing_and_names_the_changes(app, client, survey):
    before = _state(app)
    tried = _call(app, "add_item", survey_id=1, block_id=2, type="text_input", dry_run=True)
    assert tried["dry_run"] is True and tried["items"] and any("/blocks" in c["path"] for c in tried["changes"])
    renamed = _call(app, "update_survey", survey_id=1, title="Neuer Titel", dry_run=True)
    assert renamed["dry_run"] is True
    assert {"path": "/survey/title", "before": before[3], "after": "Neuer Titel"} in renamed["changes"]
    assert _state(app) == before                                     # no element, no title, no undo step
    real = _call(app, "update_survey", survey_id=1, title="Neuer Titel")
    assert "dry_run" not in real and _state(app)[3] == "Neuer Titel"


def test_a_dry_run_is_refused_as_the_change_would_be(app, client, survey):
    assert "nicht hinzufügen" in _refused(app, "add_item", survey_id=1, block_id=2, type="consent", dry_run=True)
    assert "Unbekannte Angaben" in _refused(app, "generate_dummies", survey_id=1, n=5, dry_run=True)
    refused = _refused(app, "apply_changes", survey_id=1, changes=[
        {"tool": "add_block", "arguments": {"title": "A", "dry_run": True}}])
    assert "ganzen Aufruf" in refused


def test_a_batch_as_a_dry_run(app, client, survey):
    before = _state(app)
    got = _call(app, "apply_changes", survey_id=1, dry_run=True, changes=[
        {"tool": "add_block", "arguments": {"title": "Neu"}},
        {"tool": "add_item", "arguments": {"block_id": "$1.block_id", "type": "text_input"}}])
    assert got["dry_run"] is True and got["applied"] == 2 and got["step"] is None and got["changes"]
    assert _state(app) == before


def test_nothing_is_started_in_a_dry_run(app):
    with app.test_request_context():
        g.dry_run = True
        assert background_jobs.enqueue("webhook", survey_id=1, ref="survey.closed") is False


def test_the_same_through_both_doors_and_logged(app, client, survey):
    add(client, "text_input")
    before = _state(app)
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    made = _rest(api, token, "POST", "/surveys/1/blocks?dry_run=true", {"title": "Probe"})
    assert made.status_code == 200 and made.get_json()["dry_run"] is True             # 200: nothing was made
    body = _rest(api, token, "POST", "/surveys/1/blocks", {"title": "Probe", "dry_run": True})
    assert body.status_code == 200 and body.get_json()["dry_run"] is True
    gone = _rest(api, token, "DELETE", "/surveys/1/items/2?dry_run=1")
    assert gone.status_code == 200 and gone.get_json()["deleted"] is True
    got = _result(_tool(api, token, "update_block", survey_id=1, block_id=2, title="Probe", dry_run=True))
    assert got["isError"] is False and got["structuredContent"]["dry_run"] is True
    assert _state(app) == before
    with app.app_context():
        details = [row.detail for row in db.session.scalars(db.select(AccessLog))]
    assert sum("Probelauf" in d for d in details) == 4, details
    spec = api.get("/api/v1/openapi.json").get_json()
    params = spec["paths"]["/surveys/{survey_id}/items/{item_id}"]["delete"]["parameters"]
    assert any(p["name"] == "dry_run" and p["in"] == "query" for p in params)
