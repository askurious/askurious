""""Vorhandene Texte auswerten" through REST and MCP alike (concept textauswertung-konzept.md, Ralf 2026-12-16; Ralf
2026-12-12: "Direkt einheitlich MCP und REST"): a text analysis created, texts uploaded with the legal basis confirmed,
analyses created empty, from the guide or from a .qdc file."""
import base64
import io

from app.extensions import db
from app.models import CodingProject, Response, Survey
from tests.interview.test_interview import make
from tests.interview.test_interview_texts import pdf_with_text
from tests.interview.test_transcript_coding_qdc_import import QDC
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_api import API, _create
from tests.privacy.test_mcp_survey_tools import _token


def _call(api, method, path, token, **kw):
    return getattr(api, method)(API + path, headers={"Authorization": f"Bearer {token}"}, **kw)


def test_texts_and_analyses_through_rest(app, client):
    code, sid = make(app, client)
    _, token = _create(client, scopes=("interviews:read", "interviews:write"))
    api = app.test_client()
    pdf = {"file": (io.BytesIO(pdf_with_text("I: Frage", "B: Antwort")), "PK01.pdf")}
    r = _call(api, "post", f"/surveys/{sid}/interviews/texts", token, data=pdf, content_type="multipart/form-data")
    assert r.status_code == 403                                                          # no basis=confirmed
    pdf = {"file": (io.BytesIO(pdf_with_text("I: Frage", "B: Antwort")), "PK01.pdf")}
    r = _call(api, "post", f"/surveys/{sid}/interviews/texts?basis=confirmed", token, data=pdf,
              content_type="multipart/form-data")
    assert r.status_code == 201 and r.get_json()["label"] == "PK01"
    rid = r.get_json()["id"]
    r = _call(api, "post", f"/surveys/{sid}/interviews/texts?basis=confirmed", token,
              data={"file": (io.BytesIO(b"\x89PNG"), "Bild.png")}, content_type="multipart/form-data")
    assert r.status_code == 422
    with app.app_context():
        row = db.session.get(Response, rid)
        assert row.interview["transcript"]["checked"] and row.interview["consent"]["basis"]
    r = _call(api, "post", f"/surveys/{sid}/codings?name=Leer&start=empty", token)
    assert r.status_code == 201 and r.get_json()["categories"] == 0
    r = _call(api, "post", f"/surveys/{sid}/codings?name=Leer", token)
    assert r.status_code == 422                                                          # the name is taken
    r = _call(api, "post", f"/surveys/{sid}/codings/qdc?name=MAXQDA", token,
              data={"file": (io.BytesIO(QDC), "k.qdc")}, content_type="multipart/form-data")
    assert r.status_code == 201 and r.get_json()["categories"] == 5
    names = [c["name"] for c in _call(api, "get", f"/surveys/{sid}/codings", token).get_json()["items"]]
    assert names == ["Leer", "MAXQDA"]


def test_reading_tokens_cannot_write_and_a_questionnaire_has_no_texts(app, client, survey):
    code, sid = make(app, client)
    _, token = _create(client, scopes=("interviews:read",))
    r = _call(app.test_client(), "post", f"/surveys/{sid}/codings?name=X", token)
    assert r.status_code == 403
    _, token = _create(client, scopes=("interviews:read", "interviews:write"))
    r = _call(app.test_client(), "post", "/surveys/1/codings?name=X", token)
    assert r.status_code in (403, 404)


def test_a_text_analysis_texts_and_an_analysis_through_mcp(app, client):
    token = _token(client, ["surveys:read", "surveys:create", "interviews:read", "interviews:write"])
    api = app.test_client()
    names = {t["name"] for t in _rpc(api, token, "tools/list").get_json()["result"]["tools"]}
    assert {"upload_text", "create_coding", "create_coding_from_qdc"} <= names
    made = _tool(api, token, "create_survey", title="Alte Texte", kind="interview_guide", texts=True).get_json()
    sid = made["result"]["structuredContent"]["survey_id"]
    with app.app_context():
        assert db.session.get(Survey, sid).interview["texts"] is True
    out = _tool(api, token, "upload_text", survey_id=sid, basis="confirmed", file_name="PK02.txt",
                content_base64=base64.b64encode("I: Hallo\nB: Ja".encode()).decode()).get_json()["result"]
    assert out["isError"] is False and out["structuredContent"]["label"] == "PK02"
    out = _rpc(api, token, "tools/call", {"name": "create_coding_from_qdc", "arguments": {
        "survey_id": sid, "name": "Übernommen", "file_name": "k.qdc",
        "content_base64": base64.b64encode(QDC).decode()}}).get_json()["result"]
    assert out["isError"] is False and out["structuredContent"]["categories"] == 5
    with app.app_context():
        assert db.session.scalar(db.select(CodingProject).filter_by(survey_id=sid)).name == "Übernommen"
