"""Writing through the interface /api/v1 with the scope "drafts:write" (app/api/drafts_page.py, app/api_writes.py;
api-konzept.md E9): a survey file read in as a new draft, translations of a draft, a transcript and a recording of an
interview, through the same functions as the buttons; nothing without the scope, the role or the right to create."""
import json
from datetime import datetime

from app.extensions import db
from app.models import Response, Survey
from tests.accounts.test_roles import _join, _login_other
from tests.privacy.test_api import API, _create

WEBM = b"\x1a\x45\xdf\xa3"  # the first bytes of a WebM recording


def _call(api, method, path, token, **kw):
    headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
    return getattr(api, method)(API + path, headers=headers, **kw)


def test_a_survey_file_becomes_a_new_draft(app, client, survey):
    body = client.get("/surveys/1/export/survey.json").data
    _, token = _create(client, scopes=("surveys:read", "drafts:write"))
    api = app.test_client()
    r = _call(api, "post", "/surveys", token, data=body, content_type="application/json")
    assert r.status_code == 422 and "?title=" in r.get_json()["detail"]                  # the title is taken
    r = _call(api, "post", "/surveys?title=Kopie%20per%20Skript", token, data=body, content_type="application/json")
    assert r.status_code == 201
    made = r.get_json()["items"][0]
    assert made["title"] == "Kopie per Skript" and made["status"] == "draft" and made["role"] == "admin"
    with app.app_context():
        assert db.session.get(Survey, made["id"]).status == Survey.DRAFT
    assert _call(api, "post", "/surveys", token, data=b"kein JSON", content_type="application/json").status_code == 422


def test_reading_in_needs_the_scope_the_right_and_no_list(app, client, survey, monkeypatch):
    from app import transfer

    body = client.get("/surveys/1/export/survey.json").data
    _, reader = _create(client, name="Lesen", scopes=("surveys:read",))
    _, limited = _create(client, name="Liste", scopes=("drafts:write",), limit="1", survey="1")
    _, token = _create(client, name="Schreiben", scopes=("drafts:write",))
    api = app.test_client()
    assert _call(api, "post", "/surveys?title=X", reader, data=body).status_code == 403
    assert _call(api, "post", "/surveys?title=X", limited, data=body).status_code == 403
    monkeypatch.setattr(transfer, "may", lambda user: False)                           # no right to create surveys
    r = _call(api, "post", "/surveys?title=X", token, data=body)
    assert r.status_code == 422 and "anlegen" in r.get_json()["detail"]


def test_translations_of_a_draft(app, client, survey):
    client.post("/surveys/new", data={"title": "Zweisprachig", "languages": ["de", "en"], "default_language": "de"})
    _, token = _create(client, scopes=("surveys:read", "drafts:write"))
    api = app.test_client()
    items = _call(api, "get", "/surveys/2/translations/en", token).get_json()["items"]
    assert items and all({"unit", "path", "source", "text", "status"} <= set(i) for i in items)
    first = next(i for i in items if not i["admin"])
    r = _call(api, "put", "/surveys/2/translations/en", token,
              json={"items": [{"unit": first["unit"], "path": first["path"], "text": "Hello"},
                              {"unit": "nope", "path": "x", "text": "y"}]})
    assert r.status_code == 200 and [i["state"] for i in r.get_json()["items"]] == ["ok", "refused"]
    again = _call(api, "get", "/surveys/2/translations/en", token).get_json()["items"]
    assert next(i for i in again if (i["unit"], i["path"]) == (first["unit"], first["path"]))["text"] == "Hello"
    assert _call(api, "put", "/surveys/2/translations/en", token, json={"items": "x"}).status_code == 400
    assert _call(api, "get", "/surveys/2/translations/fr", token).status_code == 404
    with app.app_context():
        db.session.get(Survey, 2).status = Survey.RUNNING if hasattr(Survey, "RUNNING") else "running"
        db.session.commit()
    assert _call(api, "put", "/surveys/2/translations/en", token, json={"items": []}).status_code == 409


def test_translations_as_a_file_and_back(app, client, survey):
    """The file of "Exportieren" through the interface (concept uebersetzung-extern-konzept.md, E13): GET with
    format=xlsx/xliff, PUT of the file with dry_run first; writing only into drafts, dry_run also in the field."""
    from app import xliff
    from app.api import drafts_page

    client.post("/surveys/new", data={"title": "Zweisprachig", "languages": ["de", "en"], "default_language": "de"})
    _, token = _create(client, scopes=("surveys:read", "drafts:write"))
    api = app.test_client()
    excel = _call(api, "get", "/surveys/2/translations/en?format=xlsx", token)
    assert excel.status_code == 200 and excel.mimetype == drafts_page.XLSX and excel.data[:2] == b"PK"
    r = _call(api, "get", "/surveys/2/translations/en?format=xliff&scope=all", token)
    assert r.status_code == 200 and b"askurious-translation 2 en" in r.data
    info, units = xliff.read(r.data, 1000)
    title = next(u for u in units if u.id.startswith("title/title#"))
    body = r.data.replace(f'id="{title.id}" xml:space="preserve">'.encode(), f'id="{title.id}" xml:space="preserve">'
                          f'<target state="translated">Bilingual</target>'.encode())
    tried = _call(api, "put", "/surveys/2/translations/en?dry_run=1", token, data=body, content_type=drafts_page.XLIFF)
    got = tried.get_json()
    assert tried.status_code == 200 and got["dry_run"] and got["taken"] == 0 and got["counts"]["new"] == 1
    assert got["items"][0]["outcome"] == "new" and got["items"][0]["text"] == "Bilingual"
    with app.app_context():
        assert not (db.session.get(Survey, 2).title_translations or {}).get("en")
    done = _call(api, "put", "/surveys/2/translations/en", token, data=body, content_type=drafts_page.XLIFF)
    assert done.status_code == 200 and done.get_json()["taken"] == 1
    with app.app_context():
        assert db.session.get(Survey, 2).title_translations["en"] == "Bilingual"
        db.session.get(Survey, 2).status = Survey.RUNNING
        db.session.commit()
    assert _call(api, "put", "/surveys/2/translations/en", token, data=body, content_type=drafts_page.XLIFF).status_code == 409
    assert _call(api, "put", "/surveys/2/translations/en?dry_run=1", token, data=body,
                 content_type=drafts_page.XLIFF).status_code == 200
    r = _call(api, "put", "/surveys/2/translations/en?dry_run=1", token, data=b"no file", content_type=drafts_page.XLSX)
    assert r.status_code == 422


def test_a_viewer_gets_no_translation_file(app, client, survey):
    _join(app, "viewer")
    _login_other(app, client)
    _, token = _create(client, scopes=("surveys:read",))
    api = app.test_client()
    assert _call(api, "get", "/surveys/1/translations/en", token).status_code == 200
    assert _call(api, "get", "/surveys/1/translations/en?format=xlsx", token).status_code == 403


def test_a_viewer_writes_nothing(app, client, survey):
    _join(app, "viewer")
    _login_other(app, client)
    _, token = _create(client, scopes=("surveys:read", "drafts:write"))
    r = _call(app.test_client(), "put", "/surveys/1/translations/en", token, json={"items": []})
    assert r.status_code == 403


def _interview(app, client):
    from tests.interview.test_interview import make

    code, sid = make(app, client)
    with app.app_context():
        row = Response(survey_id=sid, status=Response.COMPLETED, source="real", started_at=datetime(2026, 11, 2),
                       interview={"label": "I01", "mode": "praesenz"})
        db.session.add(row)
        db.session.commit()
        return sid, row.id


def test_a_transcript_and_a_recording_for_an_interview(app, client, survey):
    import io

    sid, rid = _interview(app, client)
    _, token = _create(client, scopes=("interviews:read", "drafts:write"))
    api = app.test_client()
    r = _call(api, "post", f"/surveys/{sid}/interviews/{rid}/transcript", token,
              data={"file": (io.BytesIO("I: Wie war das?\nB: Gut.".encode()), "t.txt")}, content_type="multipart/form-data")
    assert r.status_code == 201
    text = _call(api, "get", f"/surveys/{sid}/interviews/{rid}/transcript", token).get_json()["text"]
    assert "B: Gut." in text
    r = _call(api, "post", f"/surveys/{sid}/interviews/{rid}/audio?part=1&seq=0", token, data=WEBM + b"x" * 100,
              content_type="audio/webm")
    assert r.status_code == 403                                                          # no consent=all
    r = _call(api, "post", f"/surveys/{sid}/interviews/{rid}/audio?part=1&seq=0&consent=all&origin=phone", token,
              data=WEBM + b"x" * 100, content_type="audio/webm")
    assert r.status_code == 201 and r.get_json() == {"part": 1, "next": 1}
    with app.app_context():
        row = db.session.get(Response, rid)
        assert row.interview["consent"]["upload"] and row.interview["audio"][0]["origin"] == "phone"


def test_the_writing_requests_are_in_the_description(app):
    spec = app.test_client().get(API + "/openapi.json").get_json()
    assert spec["paths"]["/surveys"]["post"]["x-scope"] == "surveys:create"
    assert "application/zip" in spec["paths"]["/surveys"]["post"]["requestBody"]["content"]
    assert spec["paths"]["/surveys/{survey_id}/translations/{lang}"]["put"]["requestBody"]
    assert json.dumps(spec)
