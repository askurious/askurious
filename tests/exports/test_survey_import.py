"""Questionnaires of other programs read in (app/survey_import): LimeSurvey (.lss), Qualtrics (.qsf) and SoSci
Survey (XML) translated into a survey file of Askurious, shown in the preview with what had to be adapted, created
with comments on those elements, and the same through /api/v1 and MCP. The sample files in
tests/data/fragebogenimport are written for these tests."""
import base64
import re
from pathlib import Path

import pytest

from app.extensions import db
from app.models import PreviewComment, Survey
from app.survey_import import conditions, formats, langs, richtext, safe_xml, sosci_php
from app.survey_import.builder import Unreadable
from app.surveys import LANGUAGE_NAMES
from tests.conftest import experiments_on
from tests.exports.test_transfer import _preview, _upload
from tests.privacy.test_agent_access import _programme_token, _tool

DATA = Path(__file__).resolve().parent.parent / "data" / "fragebogenimport"


def _raw(name):
    return (DATA / name).read_bytes()


def _one(name):
    found = formats.translate(_raw(name), langs.KNOWN)
    assert len(found) == 1
    return found[0]


def _items(data):
    return {i["code"]: i for b in data["blocks"] for i in b["items"]}


def _flow_nodes(node):
    for child in node.get("children", []):
        yield child
        yield from _flow_nodes(child)


def test_the_languages_are_those_of_askurious():
    assert set(langs.KNOWN) == set(LANGUAGE_NAMES)


@pytest.mark.parametrize("name, source", [("beispiel.lss", ".lss"), ("beispiel.qsf", ".qsf"),
                                          ("beispiel_sosci.xml", ".xml")])
def test_the_format_is_told_by_the_content(name, source):
    assert formats.detect(_raw(name)) == source
    assert formats.detect(b'{"format": "askurious-survey"}') is None and formats.detect(b"PK\x03\x04") is None


def test_limesurvey_groups_questions_languages_and_conditions():
    found = _one("beispiel.lss")
    data, items = found.data, _items(found.data)
    assert data["survey"]["title"] == "Mobilität im Alltag" and data["survey"]["languages"] == ["de", "en"]
    assert data["survey"]["title_translations"] == {"en": "Everyday mobility"}
    assert data["survey"]["end_texts"]["en"]["thanks"] == "Thank you!"
    q1 = items["Q1"]
    assert q1["type"] == "single_choice" and q1["answer_mode"] == "required"
    assert [o["code"] for o in q1["config"]["options"]] == ["A1", "A2"]
    assert q1["texts"]["de"]["question"] == "Nutzen Sie *regelmäßig* Bus und Bahn?"         # italics as markup
    assert q1["texts"]["en"]["options"] == {"o1": "Yes", "o2": "No"}
    assert items["Alter"]["config"]["validation"] == "integer"
    likert = items["Zufr"]
    assert likert["type"] == "likert" and likert["config"]["points"] == 3 and likert["answer_mode"] == "nudge"
    assert [s["code"] for s in likert["config"]["statements"]] == ["SQ001", "SQ002"]
    ways = items["Wege"]
    assert ways["config"]["randomize"] is True and ways["config"]["options"][-1] == {"id": "o3", "code": "other", "text": True}
    assert ways["config"]["when"] == {"item": items["Alter"]["id"], "op": "ge", "value": "18"}    # Alter.NAOK >= 18
    # the group's relevance: a condition of the flow around its block
    branch = next(n for n in _flow_nodes(data["flow"]) if n["t"] == "branch")
    assert branch["cond"] == {"item": q1["id"], "op": "eq", "value": "A1"}
    # a condition on two questions: its element in a block of its own, inside conditions of the flow
    assert any(n["t"] == "branch" and "conds" in n["cond"] for n in _flow_nodes(data["flow"]))
    # an upload has nothing near it here: a text with the wording, named and commented
    assert items["Foto"]["type"] == "info"
    assert any(a.startswith("Foto: ") and "angepasst" in a for a in found.adapted)
    assert any(item == items["Foto"]["id"] and "Beim Einlesen (.lss-Datei)" in text
               for _, item, text in found.comments)


def test_qualtrics_blocks_flow_randomizer_and_display_logic():
    found = _one("beispiel.qsf")
    data, items = found.data, _items(found.data)
    assert data["survey"]["languages"] == ["de", "en"] and data["survey"]["allow_back"] is True
    assert items["sport"]["texts"]["de"]["question"] == "Treiben Sie **regelmäßig** Sport?"
    assert items["sport"]["texts"]["en"]["options"]["o1"] == "Yes"
    assert items["stunden"]["config"]["when"] == {"item": items["sport"]["id"], "op": "eq", "value": "1"}
    assert items["stunden"]["config"]["validation"] == "decimal"
    assert items["arten"]["type"] == "multiple_choice" and items["arten"]["config"]["randomize"] is True
    assert items["zust"]["type"] == "likert" and items["zust"]["config"]["points"] == 4
    nodes = list(_flow_nodes(data["flow"]))
    rand = next(n for n in nodes if n["t"] == "rand")
    assert rand["k"] == 1 and rand["balanced"] is True and len(rand["children"]) == 2
    assert not any(n["t"] == "end" for n in nodes)                     # the end at the very end is the normal end
    assert items["route"]["type"] == "info" and items["vb"]["texts"]["de"]["question"] == "Text B mit [Bild: Logo]"
    assert any("EmbeddedData" in a for a in found.adapted) and any(a.startswith("vb: Bilder") for a in found.adapted)


def test_soscisurvey_pages_php_filters_and_random_generator():
    found = _one("beispiel_sosci.xml")
    data, items = found.data, _items(found.data)
    assert data["survey"]["title"] == "Lernen zu Hause" and data["survey"]["languages"] == ["de"]
    assert data["survey"]["end_texts"]["de"]["thanks"] == "Vielen Dank für Ihre Teilnahme!"
    al01 = items["AL01"]
    assert [o["code"] for o in al01["config"]["options"]] == ["1", "2", "-1"] and al01["config"]["options"][-1]["missing"]
    assert al01["texts"]["de"]["question"] == "Lernen Sie **zu Hause**?\n\nBitte *eine* Antwort wählen."
    assert items["AL02"]["type"] == "likert" and items["AL02"]["config"]["labeling"] == "endpoints"
    assert items["AL04_01"]["config"]["when"] == {"item": items["AL03"]["id"], "op": "contains", "value": "02"}
    assert items["begruessung"]["texts"]["de"]["question"] == "Willkommen! **Danke** fürs Mitmachen."
    nodes = list(_flow_nodes(data["flow"]))
    # goToPage('ende') if AL01 == 2: the pages it skips are shown only otherwise
    branch = next(n for n in nodes if n["t"] == "branch")
    assert branch["cond"] == {"item": al01["id"], "op": "ne", "value": "2"}
    # the cases of the random generator AL05: a randomisation with a block per case
    rand = next(n for n in nodes if n["t"] == "rand")
    assert rand["code"] == "AL05" and [c["level"] for c in rand["children"]] == [1, 2]
    assert "AL05" not in items
    assert any("mt_rand" in text for _, _, text in found.comments)    # other PHP: a comment on its page


def test_php_patterns():
    steps = sosci_php.read("if (value('A101') == 1 && value('A102') > 3) { question('B101'); } else { text('t1'); }")
    assert [(s.kind, s.name) for s in steps] == [("question", "B101"), ("text", "t1")]
    assert steps[1].cond == conditions.negate(steps[0].cond)
    steps = sosci_php.read("$p = array('P1', 'P2'); shuffle($p); setPageOrder($p, 'P3');")
    assert [s.kind for s in steps if s.kind != "rest"] == ["order"] and steps[-1].pages == ["P1", "P2"]
    assert sosci_php.read("redirect('https://example.org');")[0].kind == "rest"
    assert sosci_php.read("// nur ein Kommentar\ndebug('x');") == []


def test_conditions_and_markup():
    cond = conditions.parse("Q1 == 'A1' or (Q2 >= 3 and !is_empty(Q3))", lambda n: n,
                            {"is_empty": lambda args: conditions.Leaf(args[0], "empty")})
    assert isinstance(cond, conditions.Group) and cond.rule == "any"
    with pytest.raises(conditions.Unsupported):
        conditions.parse("count(Q1, Q2) > 1", lambda n: n)
    text, images = richtext.from_html('<p>Ein <a href="https://example.org">Link</a></p><ul><li>eins</li></ul>'
                                      '<img src="x/y.png"><script>alert(1)</script>')
    assert "Link (https://example.org)" in text and "- eins" in text and "alert" not in text and images


@pytest.mark.parametrize("body", [
    b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]><surveyProject>&a;</surveyProject>',
    b'<!DOCTYPE d SYSTEM "x"><surveyProject><title>&ext;</title></surveyProject>',
    b'<!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]><document><LimeSurveyDocType>Survey</LimeSurveyDocType>&x;</document>',
])
def test_xml_with_entities_or_its_own_dtd_is_refused(body):
    with pytest.raises((safe_xml.Unsafe, Unreadable)):
        formats.translate(body, langs.KNOWN)


def test_a_broken_file_is_refused_with_a_reason():
    with pytest.raises(Unreadable):
        formats.translate(b'{"SurveyEntry": {}, "SurveyElements": [', langs.KNOWN)
    with pytest.raises(safe_xml.Unsafe):
        formats.translate(b"<surveyProject><title>offen", langs.KNOWN)


def test_preview_lists_what_was_adapted_and_reading_in_comments_it(app, client):
    page, token = _preview(client, raw=_raw("beispiel.lss"), name="mobilitaet.lss")
    assert token and ".lss-Datei" in page and "LimeSurvey" not in page and "Angepasst: 2 Stellen" in page
    assert "Den Typ „File upload“ gibt es hier nicht" in page
    page = _upload(client, None, raw=_raw("beispiel.lss"), name="mobilitaet.lss")
    assert "ist als Entwurf angelegt" in page and "Typ „File upload“" in page
    with app.app_context():
        survey = db.session.scalar(db.select(Survey).where(Survey.title == "Mobilität im Alltag"))
        codes = [i.code for b in survey.blocks for i in b.items]
        assert {"Q1", "Alter", "Zufr", "Wege", "Warum", "Foto"} <= set(codes)
        wege = next(i for b in survey.blocks for i in b.items if i.code == "Wege")
        alter = next(i for b in survey.blocks for i in b.items if i.code == "Alter")
        assert wege.config["when"]["item"] == alter.id                    # remapped onto the new ids
        notes = db.session.scalars(db.select(PreviewComment).where(PreviewComment.survey_id == survey.id)).all()
        assert {n.via for n in notes} == {"import"} and len(notes) == 2 and all(n.author_id for n in notes)
        foto = next(i for b in survey.blocks for i in b.items if i.code == "Foto")
        assert any(n.item_id == foto.id and n.target.endswith("· Foto") for n in notes)
        sid = survey.id
    page = client.get(f"/surveys/{sid}/editor/comments").data.decode()
    assert "Beim Einlesen" in page


@pytest.mark.parametrize("name", ["beispiel.qsf", "beispiel_sosci.xml"])
def test_the_other_formats_are_read_in(app, client, name):
    assert "ist als Entwurf angelegt" in _upload(client, None, raw=_raw(name), name=name)


def test_a_wrong_ending_names_the_formats(app, client):
    page = _upload(client, None, raw=b"egal", name="fragebogen.sav")
    assert ".lss, .qsf oder .xml" in page and "LimeSurvey" not in page and "Word, PDF oder Excel" in page


def test_an_unsafe_file_is_refused_on_the_page(app, client):
    body = b'<!DOCTYPE d [<!ENTITY a "a">]><surveyProject><title>&a;</title></surveyProject>'
    page = _upload(client, None, raw=body, name="projekt.xml")
    assert "XML-Deklarationen" in page and not re.search(r'name="token"', page)


def test_read_in_through_mcp(app, client):
    experiments_on(client, "agent")
    token = _programme_token(client, ["surveys:create"])
    got = _tool(app.test_client(), token, "import_survey_file",
                content_base64=base64.b64encode(_raw("beispiel_sosci.xml")).decode(),
                content_type="application/xml").get_json()["result"]
    assert got["isError"] is False
    made = got["structuredContent"]["items"][0]
    assert made["title"] == "Lernen zu Hause" and any("mt_rand" in n for n in made["notes"])


def test_the_interface_names_no_programs(app, client):
    page = client.get("/surveys/new?start=datei").data.decode()
    assert ".lss, .qsf oder .xml" in page and "fragebögen-aus-anderen-programmen-einlesen" in page
    assert not any(name in page for name in ("LimeSurvey", "Qualtrics", "SoSci"))
