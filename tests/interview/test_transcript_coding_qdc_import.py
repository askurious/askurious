"""A category system read from a REFI-QDA codebook (.qdc) as the start of a new analysis
(app/transcript_coding/qdc_import.py; concept textauswertung-konzept.md, Ralf 2026-12-16): the tree with names, colours,
descriptions and GUIDs, deep trees cut at MAX_DEPTH, unsafe or foreign files refused, and the ways in (the dialog
"Neue Auswertung" and the step "Kategorien" of "Vorhandene Texte auswerten")."""
import io

import pytest

from app.extensions import db
from app.models import CodingCategory, CodingProject
from app.transcript_coding import base as transcript_coding
from app.transcript_coding import qdc_import
from tests.interview.test_interview import make
from tests.interview.test_interview_texts_wizard import _create

GUID = "6F9619FF-8B86-D011-B42D-00C04FC964FF"
QDC = f"""<?xml version="1.0" encoding="utf-8"?>
<CodeBook xmlns="urn:QDA-XML:codebook:1.0" origin="MAXQDA">
  <Codes>
    <Code guid="{GUID}" name="Belastungen" isCodable="true" color="#B3261E">
      <Description>Was Angehörige als schwer beschreiben</Description>
      <Code guid="not-a-guid" name="Zeit" isCodable="true"/>
      <Code name="Geld" isCodable="true"><Code name="Pflegegeld" isCodable="true"/></Code>
    </Code>
    <Code name="Entlastung" isCodable="true" color="blue"/>
  </Codes>
</CodeBook>""".encode()


def _deep(levels):
    inner = ""
    for n in reversed(range(levels)):
        inner = f'<Code name="Ebene {n + 1}" isCodable="true">{inner}</Code>'
    return f'<CodeBook xmlns="urn:QDA-XML:codebook:1.0"><Codes>{inner}</Codes></CodeBook>'.encode()


def test_the_tree_is_read_with_names_colours_descriptions_and_guids():
    codes = qdc_import.read(QDC)
    assert [c["name"] for c in codes] == ["Belastungen", "Entlastung"]
    first = codes[0]
    assert first["guid"] == GUID and first["colour"] == "#B3261E"
    assert first["definition"] == "Was Angehörige als schwer beschreiben"
    assert [c["name"] for c in first["below"]] == ["Zeit", "Geld"]
    assert first["below"][0]["guid"] is None  # not a GUID: a new one later
    assert codes[1]["colour"] == ""  # only #RRGGBB
    assert qdc_import.count(codes) == 5


@pytest.mark.parametrize("raw, words", [
    (b"", "Bitte eine Datei"),
    (b"<html><body/></html>", "kein REFI-QDA"),
    (b'<!DOCTYPE x [<!ENTITY a "aaaa">]><CodeBook/>', "DTD"),
    (b'<CodeBook xmlns="urn:QDA-XML:codebook:1.0"><Codes/></CodeBook>', "keine Kategorien"),
    (b"not xml at all", "keine lesbare XML"),
])
def test_foreign_unsafe_and_empty_files_are_refused(app, raw, words):
    with app.test_request_context(), pytest.raises(qdc_import.Refused, match=words):
        qdc_import.read(raw)


def test_a_new_analysis_from_a_codebook_in_the_dialog(app, client):
    code, sid = make(app, client)
    r = client.post(f"/guide/{code}/interviews/coding/new",
                    data={"name": "Aus MAXQDA", "start": "qdc", "qdc": (io.BytesIO(QDC), "kategorien.qdc")},
                    content_type="multipart/form-data")
    assert r.status_code == 302
    with app.app_context():
        project = db.session.scalar(db.select(CodingProject).filter_by(survey_id=sid, name="Aus MAXQDA"))
        cats = {c.name: c for c in transcript_coding.live(project)}
        assert set(cats) == {"Belastungen", "Zeit", "Geld", "Pflegegeld", "Entlastung"}
        assert cats["Belastungen"].kind == CodingCategory.MAIN and cats["Belastungen"].guid == GUID
        assert cats["Belastungen"].colour == "#B3261E" and cats["Belastungen"].definition.startswith("Was")
        assert cats["Pflegegeld"].parent_id == cats["Geld"].id and cats["Geld"].parent_id == cats["Belastungen"].id
        assert cats["Zeit"].kind == CodingCategory.SUB and cats["Zeit"].guid != "not-a-guid"
        assert cats["Entlastung"].colour  # a colour of the palette for a main category without one


def test_a_tree_deeper_than_allowed_hangs_on_the_last_level(app, client):
    code, sid = make(app, client)
    client.post(f"/guide/{code}/interviews/coding/new",
                data={"name": "Tief", "start": "qdc", "qdc": (io.BytesIO(_deep(10)), "tief.qdc")},
                content_type="multipart/form-data")
    with app.app_context():
        project = db.session.scalar(db.select(CodingProject).filter_by(survey_id=sid, name="Tief"))
        cats = transcript_coding.live(project)
        assert len(cats) == 10
        by_id = {c.id: c for c in cats}
        assert max(transcript_coding.level_of(c, by_id) for c in cats) == transcript_coding.MAX_DEPTH


def test_a_refused_file_creates_no_analysis(app, client):
    code, sid = make(app, client)
    r = client.post(f"/guide/{code}/interviews/coding/new",
                    data={"name": "Kaputt", "start": "qdc", "qdc": (io.BytesIO(b"<x/>"), "x.qdc")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert "kein REFI-QDA" in r.get_data(as_text=True)
    with app.app_context():
        assert db.session.scalar(db.select(CodingProject).filter_by(survey_id=sid)) is None


def test_the_step_categories_takes_a_codebook_and_the_dialog_has_no_guide_start(app, client):
    code, sid = _create(app, client)
    page = client.get(f"/surveys/{sid}/setup/categories").get_data(as_text=True)
    assert 'value="qdc"' in page and 'enctype="multipart/form-data"' in page
    r = client.post(f"/surveys/{sid}/setup/categories",
                    data={"wizard": "next", "name": "Übernommen", "start": "qdc", "qdc": (io.BytesIO(QDC), "k.qdc")},
                    content_type="multipart/form-data")
    assert r.headers["Location"].endswith("/setup/team")
    with app.app_context():
        project = db.session.scalar(db.select(CodingProject).filter_by(survey_id=sid))
        assert project.name == "Übernommen" and len(transcript_coding.live(project)) == 5
    page = client.get(f"/guide/{code}/interviews/coding").get_data(as_text=True)
    assert 'name="start" value="guide"' not in page and 'value="qdc"' in page
