""""Vorhandene Texte auswerten": the fourth card of a new interview guide and its wizard (app/interview/texts.py,
app/interview/material.py; concept textauswertung-konzept.md, option B, Ralf 2026-12-16): material, texts and the
first analysis, the tabs without "Leitfaden", and "Leitfaden ergänzen"."""
import io

from app.extensions import db
from app.models import CodingProject, Survey
from tests.interview.test_interview_texts import pdf_with_text


def _create(app, client, title="Alte Interviews Pflege"):
    r = client.post("/guide/new?start=texte", data={"title": title, "language": "de", "texts": "1",
                                                     "research_question": "Wie erleben sie die Pflege?"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/setup/material")
    with app.app_context():
        survey = db.session.scalar(db.select(Survey).filter_by(title=title))
        return survey.code, survey.id


def test_the_start_card_leads_to_a_form_without_a_guide(client):
    page = client.get("/guide/new").get_data(as_text=True)
    assert "Vorhandene Texte auswerten" in page
    page = client.get("/guide/new?start=texte").get_data(as_text=True)
    assert 'name="texts" value="1"' in page and "Material" in page


def test_material_texts_and_categories_make_a_text_analysis(app, client):
    code, sid = _create(app, client)
    with app.app_context():
        survey = db.session.get(Survey, sid)
        assert survey.interview["texts"] is True
    assert client.get(f"/surveys/{sid}/setup/material").status_code == 200
    r = client.post(f"/surveys/{sid}/setup/material", data={
        "wizard": "next", "kind": ["leitfaden", "akten"], "kind_other": "1", "other": "Supervisionsnotizen",
        "origin": "others", "source": "Muster, A. (2019). Pflegeinterviews [Datensatz]. Archiv.", "from": "2018",
        "to": "2019"})
    assert r.headers["Location"].endswith("/setup/texts")
    with app.app_context():
        m = db.session.get(Survey, sid).interview["material"]
        assert m["kinds"] == ["leitfaden", "akten"] and m["other"] == "Supervisionsnotizen"
        assert m["origin"] == "others" and m["from"] == 2018 and m["to"] == 2019
    page = client.get(f"/surveys/{sid}/setup/texts").get_data(as_text=True)
    assert "data-tx-upload" in page
    r = client.post(f"/guide/{code}/interviews/texts",
                    data={"files": [(io.BytesIO(pdf_with_text("I: Frage", "B: Antwort")), "PK01.pdf")], "basis": "1",
                          "back": "wizard"}, content_type="multipart/form-data")
    assert r.headers["Location"].endswith("/setup/texts")
    r = client.post(f"/surveys/{sid}/setup/texts", data={"wizard": "next"})
    assert r.headers["Location"].endswith("/setup/categories")
    r = client.post(f"/surveys/{sid}/setup/categories", data={"wizard": "next", "start": "empty",
                                                              "name": "Belastungen"})
    assert r.headers["Location"].endswith("/setup/team")
    with app.app_context():
        projects = db.session.scalars(db.select(CodingProject).filter_by(survey_id=sid)).all()
        assert [p.name for p in projects] == ["Belastungen"]
    page = client.get(f"/surveys/{sid}/setup/done").get_data(as_text=True)
    assert "Supervisionsnotizen" in page


def test_the_tabs_show_texts_and_no_guide_until_one_is_added(app, client):
    code, sid = _create(app, client)
    page = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert "Textauswertung" in page and "Texte hochladen" in page
    assert f'href="/guide/{code}"' not in page  # no tab "Leitfaden"
    page = client.get(f"/guide/{code}/settings").get_data(as_text=True)
    assert "Leitfaden ergänzen" in page
    r = client.post(f"/guide/{code}/add-guide")
    assert r.headers["Location"].endswith(f"/guide/{code}")
    with app.app_context():
        assert db.session.get(Survey, sid).interview["texts"] is False
    page = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert "Textauswertung" not in page
