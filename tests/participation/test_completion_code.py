"""The completion code participant pools ask for (Survey.panel["completion_code"], app/panel/entry.py; 2026-12-11, E2):
stored with the panel form, shown under the thanks of a completed participation only, also in the preview."""
from types import SimpleNamespace

from werkzeug.datastructures import MultiDict

from app import transfer
from app.extensions import db
from app.models import Response, Survey
from app.panel import entry as panel
from tests.conftest import CONSENT_OK
from tests.participation.test_end_links import E, build, run, start

CODE = "C1A2-B3XZ"


def save(client, code, redirects=None, modes=None):
    data = MultiDict({"completion_code": code})
    for outcome, url in (redirects or {}).items():
        data.add(f"redirect_{outcome}", url)
    for outcome, mode in (modes or {}).items():
        data.add(f"mode_{outcome}", mode)
    return client.post("/surveys/1/panel", data=data, follow_redirects=True)


def stored(app):
    with app.app_context():
        return panel.config(db.session.get(Survey, 1))["completion_code"]


def test_the_code_is_stored_trimmed_and_checked(app, client, survey):
    save(client, f"  {CODE} ")
    assert stored(app) == CODE
    html = client.get("/surveys/1/field").data.decode()
    assert f'name="completion_code" value="{CODE}"' in html and "Abschlusscode" in html
    page = save(client, "x" * (panel.MAX_CODE + 1)).data.decode()
    assert "höchstens 64 Zeichen" in page and stored(app) == CODE
    with app.app_context():
        assert panel.clean_code("AB\x07CD")[1] and panel.clean_code("AB\nCD")[1] and not panel.clean_code("Ä-1 x")[1]
    client.post("/surveys/1/panel", data={"param_name": "PID", "param_mode": "store", "param_required": "0",
                                          "param_allowed": ""})       # a form without the field keeps the code
    assert stored(app) == CODE
    save(client, "")
    assert stored(app) == ""


def test_only_a_completed_participation_sees_the_code(app, client, survey):
    save(client, CODE)
    build(app, client, kind="screenout")
    uid = start(app, client)
    out = run(app, uid, 16).get(f"/s/{uid}").data.decode()
    assert "andere Zielgruppe" in out and CODE not in out and "Abschlusscode" not in out
    done = run(app, uid, 40)
    done.post(f"/s/{uid}", data={"nav": "next"})
    html = done.get(f"/s/{uid}").data.decode()
    assert "Ihr Abschlusscode:" in html and f'<strong class="p-done-code" dir="ltr">{CODE}</strong>' in html
    assert f'data-copy="{CODE}"' in html
    assert html.index("Vielen Dank") < html.index("Ihr Abschlusscode:")                 # under the thanks
    declined = app.test_client()
    declined.get(f"/s/{uid}")
    assert CODE not in declined.post(f"/s/{uid}", data={"i1": "0"}, follow_redirects=True).data.decode()
    client.post("/surveys/1/close")
    assert CODE not in app.test_client().get(f"/s/{uid}").data.decode()


def test_the_code_is_the_same_in_every_language_and_stops_the_automatic_forward(app, client, survey):
    save(client, CODE, {"completed": "https://panel.example/done"}, {"completed": "auto"})
    build(app, client, kind="screenout")
    with app.app_context():
        db.session.get(Survey, 1).languages = ["de", "en"]
        db.session.commit()
    uid = start(app, client)
    done = run(app, uid, 40, "?lang=en")
    done.post(f"/s/{uid}", data={"nav": "next"})
    html = done.get(f"/s/{uid}").data.decode()
    assert "Your completion code:" in html and CODE in html and "data-forward-after" not in html and "http-equiv" not in html
    assert 'href="https://panel.example/done"' in html                                   # the button stays


def test_completion_code_by_status_and_diary_entries(app):
    with app.app_context():
        survey = SimpleNamespace(panel={"completion_code": CODE})
        for status in (Response.SCREENOUT, Response.QUOTAFULL, Response.EXCLUDED, Response.ACTIVE):
            assert panel.completion_code(survey, SimpleNamespace(status=status, enrolment_id=None)) == ""
        assert panel.completion_code(survey, SimpleNamespace(status=Response.COMPLETED, enrolment_id=None)) == CODE
        short = SimpleNamespace(status=Response.COMPLETED, enrolment_id=4, occasion={"part": "m1"})
        entry = SimpleNamespace(status=Response.COMPLETED, enrolment_id=4, occasion={"part": "entry"})
        assert panel.completion_code(survey, short) == "" and panel.completion_code(survey, entry) == CODE
        assert panel.completion_code(survey, None) == ""
        assert panel.completion_code(SimpleNamespace(panel=None), SimpleNamespace(status=Response.COMPLETED,
                                                                                 enrolment_id=None)) == ""


def test_preview_shows_the_code_after_a_completion(app, client, survey):
    save(client, CODE)
    build(app, client, kind="screenout")
    client.get(E + "/preview?restart=1")
    client.post(E + "/preview", data=CONSENT_OK)
    client.post(E + "/preview", data={"nav": "next", "i2": "40"})
    client.post(E + "/preview", data={"nav": "next"})
    assert CODE in client.get(E + "/preview").data.decode()


def test_check_warns_when_the_link_skips_the_end_page(app, client, survey):
    save(client, CODE, {"completed": "https://panel.example/done"})
    with app.app_context():
        found = [m for _, m in panel.check(db.session.get(Survey, 1))]
        assert any("Abschlusscode" in m for m in found)
    save(client, CODE, {"completed": "https://panel.example/done"}, {"completed": "button"})
    with app.app_context():
        assert not panel.code_check(db.session.get(Survey, 1))


def test_file_export_import_and_duplicate_leave_the_code_out(app, client, survey):
    """The code is a secret between the survey and its pool, like the signature key (2026-12-12): a survey file and a
    copy do not carry it, reading one in or copying says to enter it again, and an older file with a code is not
    taken."""
    save(client, CODE)
    body = client.get("/surveys/1/export/survey.json").data.decode()
    assert CODE not in body and '"completion_code_set": true' in body
    with app.app_context():
        notes = []
        cfg, _ = transfer._panel({"completion_code": f" {CODE}\n", "redirects": {"completed": ""}}, notes)
        assert cfg is None and any("Abschlusscode" in n for n in notes)             # an older file: not taken
        notes = []
        transfer._panel({"completion_code_set": True}, notes)
        assert any("neu eintragen" in n for n in notes)
    r = client.post("/surveys/1/duplicate", data={"title": "Kopie"}, follow_redirects=True)
    assert r.status_code == 200 and "Abschlusscode" in r.data.decode()
    with app.app_context():
        copies = db.session.scalars(db.select(Survey).where(Survey.id != 1)).all()
        assert copies and all(panel.config(s)["completion_code"] == "" for s in copies)
        assert panel.config(db.session.get(Survey, 1))["completion_code"] == CODE
