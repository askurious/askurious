"""Fallvariablen of an interview guide (app/interview/case_vars.py; concept textauswertung-konzept.md E9, Ralf
2026-12-16): named on "Interviews"/"Texte", values typed in or read from a table, kept by the settings, in the
REFI-QDA project as case variables."""
import io
import zipfile

from app import xlsx
from app.extensions import db
from app.models import Response, Survey
from tests.interview.test_interview import make
from tests.interview.test_interview_texts import _upload


def _texts(app, client):
    code, sid = make(app, client)
    _upload(client, code, [("PK01.txt", b"I: Hallo\nB: Ja"), ("PK02.txt", b"I: Na?\nB: Gut")])
    with app.app_context():
        rows = db.session.scalars(db.select(Response).filter_by(survey_id=sid).order_by(Response.id)).all()
        return code, sid, [r.id for r in rows]


def test_variables_are_named_filled_and_removed_on_the_page(app, client):
    code, sid, (a, b) = _texts(app, client)
    page = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert 'id="fallvariablen"' in page and 'name="var_new"' in page
    r = client.post(f"/guide/{code}/interviews/case-variables", data={"var_new": "Altersgruppe"})
    assert r.headers["Location"].endswith("#fallvariablen")
    client.post(f"/guide/{code}/interviews/case-variables",
                data={"var_v1": "Altersgruppe", "val_%d_v1" % a: "50–59", "val_%d_v1" % b: "", "var_new": "Jahr"})
    with app.app_context():
        survey = db.session.get(Survey, sid)
        assert survey.interview["case_vars"] == [{"key": "v1", "name": "Altersgruppe"}, {"key": "v2", "name": "Jahr"}]
        assert db.session.get(Response, a).interview["case_vars"] == {"v1": "50–59"}
        assert db.session.get(Response, b).interview["case_vars"] == {}
    r = client.post(f"/guide/{code}/interviews/case-variables", data={"var_v1": "Altersgruppe", "var_new": "jahr"},
                    follow_redirects=True)
    assert "gibt es schon" in r.get_data(as_text=True)
    client.post(f"/guide/{code}/interviews/case-variables", data={"var_v1": "", "var_v2": "Jahr"})
    with app.app_context():
        assert db.session.get(Survey, sid).interview["case_vars"] == [{"key": "v2", "name": "Jahr"}]
        assert db.session.get(Response, a).interview["case_vars"] == {}


def test_a_table_fills_values_and_names_unknown_identifiers(app, client):
    code, sid, (a, b) = _texts(app, client)
    table = "Kennung;Standort;Jahr\nPK01;Aachen;2019\npk02;Köln;\nPK99;Bonn;2020\n".encode()
    r = client.post(f"/guide/{code}/interviews/case-variables/import", data={"table": (io.BytesIO(table), "v.csv")},
                    content_type="multipart/form-data", follow_redirects=True)
    page = r.get_data(as_text=True)
    assert "3 Werte übernommen" in page and "PK99" in page
    with app.app_context():
        names = [v["name"] for v in db.session.get(Survey, sid).interview["case_vars"]]
        assert names == ["Standort", "Jahr"]
        assert db.session.get(Response, a).interview["case_vars"] == {"v1": "Aachen", "v2": "2019"}
        assert db.session.get(Response, b).interview["case_vars"] == {"v1": "Köln"}
    book = xlsx.workbook([("Tabelle", ["Kennung", "Jahr"], [["PK02", "2021"]], [12, 12])])
    client.post(f"/guide/{code}/interviews/case-variables/import", data={"table": (io.BytesIO(book), "v.xlsx")},
                content_type="multipart/form-data")
    with app.app_context():
        assert db.session.get(Response, b).interview["case_vars"] == {"v1": "Köln", "v2": "2021"}
    r = client.post(f"/guide/{code}/interviews/case-variables/import", data={"table": (io.BytesIO(b"x"), "v.pdf")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert "Nur Tabellen" in r.get_data(as_text=True)


def test_the_settings_keep_them_and_the_project_file_carries_them(app, client):
    code, sid, (a, _b) = _texts(app, client)
    client.post(f"/guide/{code}/interviews/case-variables", data={"var_new": "Standort"})
    client.post(f"/guide/{code}/interviews/case-variables", data={"var_v1": "Standort", "val_%d_v1" % a: "Aachen"})
    client.post(f"/guide/{code}/settings", data={"part": "interview", "mode": "praesenz", "order": "free",
                                                 "short": "after", "audio_keep": "transcript", "data_keep": "120"})
    with app.app_context():
        assert db.session.get(Survey, sid).interview["case_vars"] == [{"key": "v1", "name": "Standort"}]
    r = client.get(f"/guide/{code}/interviews/project.qdpx")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.data)) as z:
        project = z.read("project.qde").decode()
    assert 'name="Standort"' in project and ">Aachen<" in project
