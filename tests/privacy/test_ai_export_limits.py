"""What the exports through MCP leave out for an AI model (security check 2026-12-13): the files of an analysis hold
only the interviews whose transcript was handed over as checked; the rows of the prompts nobody answered in a diary
study go through the same mask as the others; files that print the wording of the questions are not given for a survey
with licensed instruments; reading in survey files counts against the daily number of new surveys; the XML mask finds
names written with entities."""
import types

import pytest

from app import ai_privacy, export, limits
from app.extensions import db
from app.models import Survey
from app.transcript_coding import export as coding_export
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token


def _interview(rid, checked):
    return types.SimpleNamespace(id=rid, interview={"transcript": {"text": "Text " + str(rid), "checked": checked}})


def test_the_files_of_an_analysis_hold_only_checked_transcripts_for_an_ai(monkeypatch):
    from app.interview import data as interview_data

    rows = [_interview(1, True), _interview(2, False)]
    monkeypatch.setattr(interview_data, "interviews", lambda survey, source="real": rows)
    survey = types.SimpleNamespace()
    assert [r.id for r in coding_export._rows(survey)] == [1, 2]             # the team's own export: all
    mark = coding_export.FOR_AI.set(True)
    try:
        assert [r.id for r in coding_export._rows(survey)] == [1]
    finally:
        coding_export.FOR_AI.reset(mark)


def test_an_anchor_example_goes_to_an_ai_only_as_anchor_for_ai_gives_it(monkeypatch):
    cat = types.SimpleNamespace(anchor={"quote": "Frau Beispiel aus Köln", "interview": 2}, definition="", delimitation="",
                                former_names=[])
    monkeypatch.setattr(coding_export.coding_ai, "anchor_for_ai", lambda project, c: "")
    assert coding_export._anchor(None, cat) == "Frau Beispiel aus Köln"
    mark = coding_export.FOR_AI.set(True)
    try:
        assert coding_export._anchor(None, cat) == ""
        assert "Beispiel" not in coding_export.description(cat, "B02", coding_export._anchor(None, cat))
    finally:
        coding_export.FOR_AI.reset(mark)


def test_the_rows_of_missed_prompts_are_masked_like_the_others(app, survey, monkeypatch):
    from app import vignette_positions
    from app.diary import base as diary

    seen = {}

    def missed(s, data, sources):
        seen["persons"] = [r.get("person") for r in data]                 # read before the mask
        return [{"person": "TB-4711", "teil": "abend", "faellig": "2026-12-01T20:00"}]

    monkeypatch.setattr(diary, "missed_rows", missed)
    monkeypatch.setattr(vignette_positions, "rows", lambda s, data: data)

    def mask(s, table):
        return export.Table([{**r, "person": None} for r in table])

    with app.app_context():
        s = db.session.get(Survey, 1)
        monkeypatch.setattr(type(s), "sampling", property(lambda self: {"kind": "diary"}), raising=False)
        mark = export.AI_MASK.set(mask)
        try:
            out = export._with_missed(s, ("real",), lambda: export.Table([{"person": "TB-1"}]))
        finally:
            export.AI_MASK.reset(mark)
    assert seen["persons"] == ["TB-1"]
    assert [r["person"] for r in out] == [None, None]


def test_files_with_the_wording_stay_with_the_people_of_a_survey_with_licensed_instruments(app, client, survey,
                                                                                          monkeypatch):
    from tests.conftest import experiments_on

    experiments_on(client, "agent")
    token = _token(client, ["data:read", "surveys:read"])
    monkeypatch.setattr(export, "withheld", lambda s: {1})
    for name in ("get_codebook_csv", "get_ddi_codebook"):
        got = _result(_tool(app.test_client(), token, name, survey_id=1))
        assert got["isError"] and "lizenzierte Instrumente" in got["content"][0]["text"], name


def test_reading_in_survey_files_counts_against_the_daily_number(app, monkeypatch):
    from app import api_writes, survey_files, transfer

    monkeypatch.setattr(survey_files, "read", lambda raw: [object(), object()])
    monkeypatch.setattr(transfer, "may", lambda user: True)
    monkeypatch.setattr(limits, "agent_cost_left", lambda what, uid: 1)
    with app.app_context(), pytest.raises(transfer.Refused):
        api_writes.read_in(b"", types.SimpleNamespace(id=1))


def test_the_xml_mask_finds_names_written_with_entities():
    xml = b'<Code name="M&#252;ller &amp; S&#246;hne"><Description>bei M\xc3\xbcller &amp; S\xc3\xb6hne</Description></Code>'
    out = ai_privacy.mask_xml(xml, ["Müller & Söhne"]).decode("utf-8")
    assert "ller" not in out and "hne" not in out
    assert ai_privacy.mask_xml(b"<a>Tom &amp; Jerry</a>", ["Anna"]) == b"<a>Tom &amp; Jerry</a>"   # untouched
