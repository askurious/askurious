"""create_survey with a kind, and the questions and slides of a live poll through the agent interface (concept
"Bereiche der Programmzugänge vereinheitlichen", E6; Ralf 2026-12-12 on live polls: "Ja, wenn gerade nicht live")."""
import time

import pytest

from app import agent_tools
from app.extensions import db
from app.models import Survey, User
from tests.editor.test_agent_flow_tools import ORCID, _call, _refused, on  # noqa: F401  (fixture)


def _user():
    return db.session.scalar(db.select(User).filter_by(orcid=ORCID))


@pytest.mark.parametrize("kind", ["diary", "interview_guide", "live_poll"])
def test_create_makes_each_kind_as_its_form(app, client, on, kind):
    with app.app_context():
        out = _call(app, "create_survey", scope="create", title=f"Neu {kind}", kind=kind, research_question="Warum?")
        survey = db.session.get(Survey, out["survey_id"])
        assert out["kind"] == kind and survey.title == f"Neu {kind}" and survey.status == Survey.DRAFT
        assert survey.role_of(_user()) == "admin" and out["blocks"]
        assert (survey.live is not None) == (kind == "live_poll")
        assert (survey.interview is not None) == (kind == "interview_guide")
        assert (survey.sampling is not None) == (kind == "diary")
        if kind == "diary":
            assert survey.consent_item is not None and len(survey.blocks) >= 3   # entry, "Moment", exit
        if kind == "interview_guide":
            assert survey.research_question == "Warum?"


def test_create_refuses_an_unknown_kind_and_a_kind_without_the_right(app, client, on, monkeypatch):
    from app import kind_access

    with app.app_context():
        assert "unbekannter Wert" in _refused(app, "create_survey", scope="create", title="x", kind="quiz")
        monkeypatch.setattr(kind_access, "may_create", lambda user, k: k != "live")
        assert "nicht anlegen" in _refused(app, "create_survey", scope="create", title="x", kind="live_poll")
        assert _call(app, "create_survey", scope="create", title="Tagebuch", kind="diary")["kind"] == "diary"


def _poll(app):
    out = _call(app, "create_survey", scope="create", title="Vorlesung", kind="live_poll")
    return out["survey_id"], out["blocks"][0]["block_id"]


def test_the_questions_of_a_live_poll_are_added_changed_moved_and_deleted(app, client, on):
    with app.app_context():
        sid, block = _poll(app)
        types = {t["type"] for t in _call(app, "list_element_types", survey_id=sid)["element_types"]}
        assert {"single_choice", "text_input", "free_text", "info"} <= types and "matrix" not in types
        assert "Unbekannter Elementtyp" in _refused(app, "add_item", survey_id=sid, block_id=block, type="matrix")
        first = _call(app, "add_item", survey_id=sid, block_id=block, type="single_choice")["items"][0]["item_id"]
        second = _call(app, "add_item", survey_id=sid, block_id=block, type="info")["items"][0]["item_id"]
        got = _call(app, "get_item", survey_id=sid, item_id=first)
        assert got["item"]["type"] == "single_choice"
        _call(app, "move_item", survey_id=sid, item_id=second, block_id=block, position=0)
        db.session.expire_all()
        assert [i.id for i in db.session.get(Survey, sid).blocks[0].items][:2] == [second, first]
        _call(app, "delete_item", survey_id=sid, item_id=second)
        assert _call(app, "undo", survey_id=sid)["undone"]
        # what does not belong to a live poll stays closed
        assert "nur Fragen und Folien" in _refused(app, "add_flow_node", survey_id=sid, kind="rand")
        assert "nur Fragen und Folien" in _refused(app, "insert_construct", survey_id=sid, block_id=block,
                                                    construct_key="tb")


def test_while_a_run_is_on_the_interface_only_reads(app, client, on):
    with app.app_context():
        sid, block = _poll(app)
        item = _call(app, "add_item", survey_id=sid, block_id=block, type="single_choice")["items"][0]["item_id"]
        survey = db.session.get(Survey, sid)
        survey.live = {**survey.live, "screen": item, "at": time.time()}          # a question on the screen
        db.session.commit()
        for tool, args in (("add_item", {"block_id": block, "type": "rating"}), ("delete_item", {"item_id": item}),
                           ("move_item", {"item_id": item, "direction": "down"})):
            assert "läuft gerade" in _refused(app, tool, survey_id=sid, **args), tool
        assert _call(app, "get_item", survey_id=sid, item_id=item)["item"]["type"] == "single_choice"
        survey = db.session.get(Survey, sid)
        survey.live = {**survey.live, "screen": None}                                # the run has ended
        db.session.commit()
        assert _call(app, "move_item", survey_id=sid, item_id=item, direction="down")


def test_the_refusal_of_before_is_gone():
    import inspect

    assert "lassen sich über die Agenten-Schnittstelle nicht bearbeiten" not in inspect.getsource(agent_tools._draft) \
        .split("if survey.interview is not None")[0]
