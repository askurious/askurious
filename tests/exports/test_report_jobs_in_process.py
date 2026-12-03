"""The worker of a background report (app/report_jobs.run) run in this process with the payload the page hands to
its child: the suite starts it only as a process of its own, where it is never measured (code quality review
2026-12-02, E12). Also the clean-up after an hour and the memory limit."""
import os
import time

from app import report_jobs, storage
from tests.conftest import add
from tests.exports.test_background_reports import _answer, _poll_url


def _started(app, client, monkeypatch):
    """The expected CSV, the poll address and the payload of a report whose process was never started."""
    add(client, "single_choice")
    _answer(app)
    expected = client.get("/surveys/1/export/data.csv").data
    app.config["REPORT_JOB_THRESHOLD"] = 1
    payloads = []
    monkeypatch.setattr(report_jobs, "_spawn", lambda payload: payloads.append(payload))
    response = client.get("/surveys/1/export/data.csv")
    assert response.status_code == 202 and len(payloads) == 1
    return expected, _poll_url(response), payloads[0]


def test_the_worker_writes_the_same_file_the_page_serves(app, client, survey, monkeypatch):
    expected, url, payload = _started(app, client, monkeypatch)
    assert client.get(url, headers={"X-Report-Poll": "1"}).status_code == 202          # still running
    report_jobs.run(payload)
    assert report_jobs._read(payload["base"] + ".run.json")["state"] == "done"
    assert report_jobs._read(payload["base"] + ".meta.json")["status"] == 200
    assert not storage.exists(payload["base"] + ".body.tmp")
    assert client.get(url, headers={"X-Report-Poll": "1"}).status_code == 204
    ready = client.get(url)
    assert ready.status_code == 200 and ready.data == expected


def test_a_cancelled_job_leaves_no_result(app, client, survey, monkeypatch):
    _, _, payload = _started(app, client, monkeypatch)
    report_jobs._remove(payload["base"] + ".run.json")                                  # erased meanwhile
    report_jobs.run(payload)
    assert not storage.exists(payload["base"] + ".body")
    assert not storage.exists(payload["base"] + ".run.json")                            # not revived


def test_a_worker_whose_app_does_not_start_marks_the_job_failed(app, client, survey, monkeypatch):
    _, url, payload = _started(app, client, monkeypatch)
    report_jobs.run({**payload, "config": {"SQLALCHEMY_DATABASE_URI": 5}})              # no app from this
    assert report_jobs._read(payload["base"] + ".run.json")["state"] == "failed"
    report_jobs._failed(payload["base"], "another job")                                 # not its own marker
    assert report_jobs._read(payload["base"] + ".run.json")["job"] == payload["job"]


def test_a_request_that_fails_marks_the_job_failed(app, client, survey, monkeypatch):
    _, _, payload = _started(app, client, monkeypatch)
    report_jobs.run({**payload, "uri": "/surveys/1/export/no-such-report"})
    assert report_jobs._read(payload["base"] + ".run.json")["state"] == "failed"
    assert not storage.exists(payload["base"] + ".body")


def test_sweep_removes_reports_older_than_an_hour(app, survey):
    with app.app_context():
        folder = storage.results(_uid(app))
        storage.makedirs(folder, exist_ok=True)
        old, new, claim = (os.path.join(folder, name) for name in
                           ("report-old.body", "report-new.body", "report-old.claim"))
        for path in (old, new, claim):
            with storage.open(path, "w", encoding="utf-8") as f:
                f.write("x")
        hour_ago = time.time() - report_jobs.TTL - 60
        os.utime(old, (hour_ago, hour_ago))
        os.utime(claim, (hour_ago, hour_ago))
        report_jobs.sweep()
        assert not storage.exists(old) and storage.exists(new)
        assert storage.exists(claim)                                                    # the lock file stays


def _uid(app):
    from app.extensions import db
    from app.models import Survey

    return db.session.get(Survey, 1).uid


def test_memory_limit_only_where_it_is_asked_and_possible(monkeypatch):
    assert report_jobs.limit_memory(None) is False
    assert report_jobs.limit_memory("many") is False
    assert report_jobs.limit_memory(0) is False
    monkeypatch.setattr(report_jobs.os, "name", "nt")
    assert report_jobs.limit_memory(512) is False                                       # no such limit on Windows


def test_stop_leaves_what_it_cannot_identify():
    report_jobs._stop(None)
    report_jobs._stop({"pid": 0, "identity": {}})
    report_jobs._stop({"pid": os.getpid(), "identity": {"start": None}})                # no start time: not ours
