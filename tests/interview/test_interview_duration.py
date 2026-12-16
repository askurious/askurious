"""The duration of an interview afterwards (Ralf 2026-12-16): the dialog "Angaben ändern" under "Geführte Interviews"
corrects date, mode and duration; the clock's measured value stays, "Gemessene Dauer wiederherstellen" and "Rückgängig"
bring it back; the case overview, the exports and the programming interface take the corrected duration, the times
per Themenblock leave corrected interviews out (app/interview/data.change_details)."""
import json

from app.extensions import db
from app.models import Response
from tests.interview.test_interview import make
from tests.interview.test_interview_data import start


def _clock(client, code, rid, seconds, blocks=None):
    client.post(f"/guide/{code}/interviews/{rid}/save", content_type="application/json", data=json.dumps(
        {"states": {}, "ticks": [], "notes": {}, "marks": [], "elapsed": seconds * 1000,
         "blocks": {k: v * 1000 for k, v in (blocks or {}).items()}}))


def _meta(app, rid):
    with app.app_context():
        return dict(db.session.get(Response, rid).interview)


def test_correct_restore_and_undo(app, client):
    code, sid = make(app, client)
    rid = start(app, client, code)
    _clock(client, code, rid, 86400)                                          # the window stayed open
    page = client.get(f"/guide/{code}/interviews").data.decode()
    assert f'data-dialog-open="iv-details-{rid}"' in page and "1440 Min." in page
    r = client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-13", "mode": "video", "minutes": "52"})
    assert r.status_code == 302 and f"#iv-{rid}" in r.headers["Location"]
    meta = _meta(app, rid)
    assert meta["elapsed"] == 86400 and meta["duration"]["seconds"] == 52 * 60 and meta["duration"]["by_name"] == "Philipp"
    assert meta["date"] == "2026-10-13" and meta["mode"] == "video"
    page = client.get(f"/guide/{code}/interviews").data.decode()
    assert "52 Min." in page and "korrigiert" in page and "gemessen 1440 Min." in page
    assert "Gemessene Dauer wiederherstellen" in page and "Rückgängig" in page
    # the clock goes on saving: the correction stays
    _clock(client, code, rid, 86400)
    assert _meta(app, rid)["duration"]["seconds"] == 52 * 60
    # saving the same duration again (only the date changed) keeps the correction as it was
    client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-14", "mode": "video", "minutes": "52"})
    assert _meta(app, rid)["duration"]["seconds"] == 52 * 60
    # undo takes the step back: the date of before, the correction stays (it came with the step before)
    client.post(f"/surveys/{sid}/editor/undo")
    meta = _meta(app, rid)
    assert meta["date"] == "2026-10-13" and meta["duration"]["seconds"] == 52 * 60
    client.post(f"/surveys/{sid}/editor/undo")                               # and the first step: no correction
    meta = _meta(app, rid)
    assert "duration" not in meta and meta["date"] == "2026-10-12" and meta["mode"] == "praesenz"
    client.post(f"/surveys/{sid}/editor/redo")
    assert _meta(app, rid)["duration"]["seconds"] == 52 * 60
    client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-13", "mode": "video", "measured": "1"})
    assert "duration" not in _meta(app, rid) and _meta(app, rid)["elapsed"] == 86400


def test_refusals_and_the_measured_value(app, client):
    code, sid = make(app, client)
    rid = start(app, client, code)
    _clock(client, code, rid, 600)
    for wrong in ({"minutes": "0"}, {"minutes": "1441"}, {"minutes": "abc"}, {"minutes": "30", "date": "2026-13-40"}):
        client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-12", "mode": "praesenz", **wrong})
        meta = _meta(app, rid)
        assert "duration" not in meta and meta["date"] == "2026-10-12"
    client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-12", "mode": "praesenz", "minutes": "10"})
    assert "duration" not in _meta(app, rid)                                  # as measured: nothing to correct
    client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-12", "mode": "praesenz", "minutes": "75"})
    client.post(f"/guide/{code}/interviews/{rid}/details", data={"date": "2026-10-12", "mode": "praesenz", "minutes": "10"})
    assert "duration" not in _meta(app, rid)                                  # back to the measured minutes


def test_results_exports_and_api(app, client):
    from app import api_queries
    from app.interview import base as interview
    from app.interview import data as interview_data
    from app.interview import qdpx
    from app.interview import results as interview_results
    from app.models import Survey

    code, sid = make(app, client)
    r1, r2 = start(app, client, code), start(app, client, code)
    with app.app_context():
        block = interview.guide_blocks(db.session.get(Survey, sid))[0].id
    _clock(client, code, r1, 86400, {str(block): 86000})
    _clock(client, code, r2, 1800, {str(block): 900})
    client.post(f"/guide/{code}/interviews/{r1}/details", data={"date": "2026-10-12", "mode": "praesenz", "minutes": "45"})
    csv_ = client.get(f"/guide/{code}/interviews/cases.csv").data.decode("utf-8-sig").splitlines()
    head = csv_[0].split(";")
    one = dict(zip(head, csv_[1].split(";"), strict=False))
    assert float(one["dauer_min"]) == 45 and float(one["dauer_gemessen_min"]) == 1440 and one["dauer_korrigiert"] == "1"
    two = dict(zip(head, csv_[2].split(";"), strict=False))
    assert float(two["dauer_min"]) == 30 and two["dauer_korrigiert"] == "0"
    with app.app_context():
        survey = db.session.get(Survey, sid)
        rows = interview_data.interviews(survey)
        first = interview_results.durations(survey, rows)[0]
        assert first["n"] == 1 and first["high"] == 15 and first["left_out"] == 1     # the 23 h block stays out
        listed = {i["id"]: i for i in api_queries.interviews(survey)}
        assert listed[r1]["duration_minutes"] == 45 and listed[r1]["measured_minutes"] == 1440 and listed[r1]["duration_corrected"]
        assert listed[r2]["duration_minutes"] == 30 and not listed[r2]["duration_corrected"]
        dauer = next(f for key, _, f in qdpx.variables(survey) if key == "dauer")
        assert dauer(db.session.get(Response, r1)) == "45"
    page = client.get(f"/guide/{code}/interviews/analysis").data.decode()
    assert "45 Min." in page and "korrigiert" in page and "(ohne 1 korrigierte)" in page
