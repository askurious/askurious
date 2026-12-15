"""Data about persons through MCP (Ralf 2026-12-12, "Ja, mit Haken Weitergabe"; app/api/tools_page.py): the tools of
the data set, transcripts, recordings and codings give the files of /api/v1, but only with the tick texts:ai, only
where the participants were told (the data set: the recipient "AI agent with the data set"), only real participations,
placeholders instead of participation numbers, what points to a person left empty and the texts masked."""
import base64
import csv
import io
import re
from datetime import datetime

from app.extensions import db
from app.models import AccessLog, Response, Survey
from tests.conftest import experiments_on
from tests.interview.test_coding import _survey
from tests.privacy.test_agent_access import _tool


def _token(client, scopes):
    data = {"name": "Agent", "scope": scopes, "days": "90", "understood": "1", "data_understood": "1"}
    page = client.post("/account/api-tokens/new", data=data).get_data(as_text=True)
    return re.search(r'value="(askpt_[\w-]+)"', page).group(1)


def _result(r):
    return r.get_json()["result"]


def _answers(app):
    with app.app_context():
        for pid, source, text in (("pa", "real", "Schreiben Sie an anna@example.org"), ("pb", "test", "Test-Text"),
                                  ("pc", "real", "Zu teuer")):
            db.session.add(Response(survey_id=1, source=source, is_preview=False, status=Response.COMPLETED, pid=pid,
                                    qversion=1, answers={"2": text}, layout={}, started_at=datetime(2026, 11, 2)))
        db.session.commit()


def test_the_data_set_only_with_the_tick_and_the_confirmation(app, client, survey):
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    _answers(app)
    api = app.test_client()
    plain = _token(client, ["data:read"])
    got = _result(_tool(api, plain, "get_data_rows", survey_id=1))
    assert got["isError"] and "Antworten und Interviews an KI weitergeben" in got["content"][0]["text"]
    token = _token(client, ["data:read", "texts:ai"])
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent"})
    got = _result(_tool(api, token, "get_data_rows", survey_id=1))
    assert got["isError"] and "Datensatz" in got["content"][0]["text"]                # answer texts only: not enough
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent_data"})
    got = _result(_tool(api, token, "get_data_rows", survey_id=1))
    assert got["isError"] is False, got
    rows = got["structuredContent"]["items"]
    with app.app_context():
        real = db.session.scalar(db.select(db.func.count(Response.id)).filter_by(survey_id=1, source="real"))
    assert [r["resp_id"] for r in rows] == [f"P{n}" for n in range(1, real + 1)]      # real only, placeholders
    assert all(r["pid"] is None and r["started"] is None for r in rows)
    text = str(rows)
    assert "anna@example.org" not in text and "[EMAIL]" in text and "Test-Text" not in text and "Zu teuer" in text
    with app.app_context():
        assert "Angaben über Personen" in db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc())).detail
        from app.items import consent

        assert "Datensatz" in consent.ai_coding_sentence("de", db.session.get(Survey, 1))
    csv_file = _result(_tool(api, token, "get_data_csv", survey_id=1))
    body = next(c["resource"] for c in csv_file["content"] if c["type"] == "resource")["text"]
    table = list(csv.DictReader(io.StringIO(body.lstrip("﻿"))))
    assert [r["resp_id"] for r in table] == [f"P{n}" for n in range(1, real + 1)] and "anna@example.org" not in body
    spss = _result(_tool(api, token, "get_data_spss", survey_id=1))
    blob = base64.b64decode(next(c["resource"] for c in spss["content"] if c["type"] == "resource")["blob"])
    assert b"anna@example.org" not in blob and b"P1" in blob
    stata = _result(_tool(api, token, "get_data_stata", survey_id=1))
    blob = base64.b64decode(next(c["resource"] for c in stata["content"] if c["type"] == "resource")["blob"])
    assert blob.startswith(b"<stata_dta>") and b"anna@example.org" not in blob and b"P1" in blob


def test_rest_keeps_its_rules(app, client, survey):
    """The same request through /api/v1 gives the data set as before: the rules are those of the AI door."""
    _survey(app, client)
    _answers(app)
    token = _token(client, ["data:read"])
    r = app.test_client().get("/api/v1/surveys/1/data?source=real&source=test",
                              headers={"Authorization": f"Bearer {token}"})
    found = r.get_json()
    assert r.status_code == 200 and "anna@example.org" in str(found) and "Test-Text" in str(found)
    assert all(isinstance(row["resp_id"], int) for row in found["items"])


def test_interviews_only_where_the_analysis_allows_ai(app, client, survey):
    experiments_on(client, "agent")
    token = _token(client, ["interviews:read", "audio:read", "texts:ai"])
    got = _result(_tool(app.test_client(), token, "get_transcript", survey_id=1, rid=1))
    assert got["isError"] is True                                                     # no interview, no checked text


def test_masking_keeps_the_places_of_coded_passages():
    """A REFI-QDA project: the source texts masked with as many characters, so the places of the passages stay."""
    import zipfile

    from app import ai_privacy
    from app.api import tools_page

    text = "Anna Maier sagt: schreib an anna@example.org oder 0241 123456."
    masked = ai_privacy.mask_text(text, ["Anna Maier"], keep_length=True)
    assert len(masked) == len(text) and "Maier" not in masked and "example" not in masked and "sagt" in masked
    xml = b'<Code guid="a-1" name="Anna Maier"><Description>Mail anna@example.org</Description></Code>'
    out = ai_privacy.mask_xml(xml, ["Anna Maier"])
    assert b'guid="a-1"' in out and b"Maier" not in out and b"example" not in out
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("project.qde", xml)
        z.writestr("sources/a.txt", text.encode("utf-8"))
    found = zipfile.ZipFile(io.BytesIO(tools_page._masked_zip(buffer.getvalue(), ("Anna Maier",), None)))
    assert len(found.read("sources/a.txt").decode("utf-8")) == len(text) and b"Maier" not in found.read("project.qde")
    assert ai_privacy.mask_cell("12.5") == "12.5" and ai_privacy.mask_cell("2026-11-02 01:00") == "2026-11-02 01:00"
    assert ai_privacy.mask_cell("0241 123456") != "0241 123456" and ai_privacy.mask_cell(3) == 3
