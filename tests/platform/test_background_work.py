"""Administration > Hintergrundarbeiten (architecture review 2026-11-29, E7, step 1): one page that reads what
runs in the background (app/background.py): estimations and large reports by their markers, waiting mails and
account requests by their tables. Only to read, only for admins; the blocks of the estimations and of the
transcription came from the tab "Server"."""
import json
import os
from datetime import timedelta

from app import background, estimate_store
from app.extensions import db
from app.models import MailOutbox, Survey, utcnow


def _marker(app, uid, name, **values):
    folder = os.path.join(app.config["UPLOAD_FOLDER"], "hb", uid)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        json.dump(values, f)


def _uid(app):
    with app.app_context():
        return db.session.get(Survey, 1).uid


def test_running_estimations_are_read_from_their_markers(app, client, survey):
    uid, now = _uid(app), estimate_store.now()
    fresh, old = now.isoformat(), (now - timedelta(seconds=estimate_store.STALE_HEARTBEAT + 60)).isoformat()
    _marker(app, uid, "item_3.run.json", state="running", started=old, beat=fresh, progress=0.4)
    _marker(app, uid, "sem.run.json", state="running", started=old, beat=old, progress=0.1)        # went silent
    _marker(app, uid, "item_4.lc.run.json", state="failed", started=old, beat=old)                 # not running
    _marker(app, uid, "panel.run.json", state="running", started=fresh, beat=fresh, remote=True)
    with app.app_context():
        rows = {r["kind"]: r for r in background.estimations()}
    assert set(rows) == {"hb", "sem", "panel"}
    assert rows["hb"]["stuck"] is False and rows["sem"]["stuck"] is True and rows["panel"]["remote"] is True
    assert rows["hb"]["seconds"] >= estimate_store.STALE_HEARTBEAT and rows["hb"]["silent"] < 60
    assert [background.estimation_kind(n) for n in ("item_1.ww.run.json", "sem_power.panel.run.json", "omega-a.run.json",
                                                    "sem_fit.run.json")] == ["interactions", "power", "omega", "sem"]


def test_large_reports_are_read_from_their_markers(app, client, survey):
    import time

    uid = _uid(app)
    _marker(app, uid, "report-abc.run.json", state="running", started=time.time() - 30, job="x")
    _marker(app, uid, "report-old.run.json", state="running", started=time.time() - 2 * 3600, job="y")
    _marker(app, uid, "report-done.run.json", state="done", started=time.time(), job="z")
    with app.app_context():
        rows = background.reports()
        assert background.estimations() == []                     # a report is no estimation
    assert sorted(r["stuck"] for r in rows) == [False, True]


def test_waiting_mails_are_counted_not_shown(app, client, survey):
    with app.app_context():
        assert background.mails() == {"waiting": 0, "retried": 0, "seconds": None}
        db.session.add(MailOutbox(to="a@example.org", subject="Geheim", body="Text", created_at=utcnow() - timedelta(minutes=5)))
        db.session.add(MailOutbox(to="b@example.org", subject="s", body="b", attempts=2))
        db.session.add(MailOutbox(to="", subject="", body="", sent_at=utcnow()))               # sent: does not wait
        db.session.commit()
        state = background.mails()
    assert state["waiting"] == 2 and state["retried"] == 1 and 290 <= state["seconds"] <= 400
    page = client.get("/admin/background").get_data(as_text=True)
    assert "2 warten" in page and "a@example.org" not in page and "Geheim" not in page


def test_the_page_names_the_survey_and_what_is_computed(app, client, survey):
    uid, now = _uid(app), estimate_store.now()
    old = (now - timedelta(seconds=estimate_store.STALE_HEARTBEAT + 60)).isoformat()
    _marker(app, uid, "sem.run.json", state="running", started=old, beat=old, progress=0.25)
    _marker(app, "gone-folder", "item_1.run.json", state="running", started=now.isoformat(), beat=now.isoformat())
    page = client.get("/admin/background")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    with app.app_context():
        title = db.session.get(Survey, 1).title
    assert title in html and "Strukturgleichungsmodell" in html and "25 %" in html
    assert "1 ohne Lebenszeichen" in html and "Befragung gelöscht" in html
    assert "Administration – Hintergrundarbeiten" in html
    # only to read: the one form of the page is the check of the estimation process
    main = html.split("<main", 1)[1].split("</main>", 1)[0]
    assert main.count("<form") == 1 and 'value="probe"' in main


def test_a_hidden_survey_is_counted_and_not_named(app, client, survey):
    uid, now = _uid(app), estimate_store.now().isoformat()
    with app.app_context():
        row = db.session.get(Survey, 1)
        row.admin_hidden, title = True, row.title
        db.session.commit()
    _marker(app, uid, "item_1.run.json", state="running", started=now, beat=now)
    html = client.get("/admin/background").get_data(as_text=True)
    assert "ausgeblendete Befragung" in html and title not in html.split("<main", 1)[1]


def test_the_estimation_blocks_moved_from_the_server_tab(app, client):
    server = client.get("/admin/database").get_data(as_text=True)
    assert 'id="schaetzungen"' not in server and 'id="rechenknecht"' not in server
    page = client.get("/admin/background").get_data(as_text=True)
    assert 'id="rechenknecht"' in page and 'id="prozess"' in page
    assert 'href="/admin/background"' in server                    # the tab is there


def test_only_admins_see_it(app, client):
    other = app.test_client()
    other.get("/auth/dev-login?orcid=0000-0002-1825-0097&name=Andere")
    other.post("/terms/", data={"accept": "1"})
    assert other.get("/admin/background").status_code == 403


def test_running_transcriptions_are_read_from_the_row_of_the_interview(app, client, survey):
    from app.interview import transcribe
    from app.models import Response

    now = utcnow()
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.interview = {"title": "Leitfaden"}
        fresh = now.isoformat(timespec="seconds")
        old = (now - timedelta(seconds=transcribe.STALE_BEAT + 60)).isoformat(timespec="seconds")
        for state in ({"state": "running", "started": old, "beat": fresh}, {"state": "running", "started": old, "beat": old},
                      {"state": "done", "started": old}):
            db.session.add(Response(survey_id=s.id, interview={"transcript": state}))
        db.session.commit()
        rows = background.transcriptions(transcribe)
    assert sorted(r["stuck"] for r in rows) == [False, True]            # the finished one is not listed
    assert all(r["survey_id"] == 1 and r["seconds"] >= transcribe.STALE_BEAT for r in rows)


def test_a_survey_whose_uid_begins_with_an_underscore_is_listed(app, client, survey):
    """One uid in 64 begins with "_" (token_urlsafe); only the folders of the mechanics are left out, by name."""
    now = estimate_store.now().isoformat()
    with app.app_context():
        db.session.get(Survey, 1).uid = "_Fpp64M0K_TC"
        db.session.commit()
    _marker(app, "_Fpp64M0K_TC", "item_1.run.json", state="running", started=now, beat=now)
    for name in background.NOT_SURVEYS:
        _marker(app, name, "x.run.json", state="running", started=now, beat=now)
    with app.app_context():
        assert [r["uid"] for r in background.estimations()] == ["_Fpp64M0K_TC"]


def test_the_page_lists_open_and_failed_jobs_of_the_container_jobs(app, client, survey, monkeypatch):
    """Architecture review 2026-11-29, E7, step 3: the jobs of the table background_job with their survey; what
    failed stays to be seen, the text of a message never shows."""
    from app import background_jobs

    monkeypatch.setitem(app.config, "BACKGROUND_QUEUE", True)
    monkeypatch.setattr(background_jobs, "KINDS", dict(background_jobs.KINDS))

    def broken(job):
        raise OSError("weg")

    background_jobs.register("coscine_auto", broken)
    with app.app_context():
        background_jobs.enqueue("coscine_auto", survey_id=1, ref="fassungen")
        background_jobs.run_waiting()
        background_jobs.enqueue("slack", payload={"message": {"text": "Beschwerde mit Geheimtext"}})
        seen = background.overview(None)["jobs"]
        assert (seen["waiting"], seen["failed"], seen["running"]) == (1, 1, 0)
    page = client.get("/admin/background").get_data(as_text=True)
    section = page[page.index('id="auftraege"'):]
    section = section[:section.index("</section>")]
    assert "Nachricht an Slack" in section and "Automatische Ablage in Coscine" in section
    assert ">Test</a>" in section and "<strong>fehlgeschlagen</strong>" in section and "<code>OSError</code>" in section
    assert "Geheimtext" not in page and "1 fehlgeschlagen" in page
