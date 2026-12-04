"""Work a page leaves behind waits in the table background_job for the container "jobs" (architecture review
2026-11-29, E7, step 3): taken once, tried again after a failure, ended when its process is gone, removed after
KEEP_DAYS. Before, such work ran in a thread of the web process and was lost with it."""
from datetime import timedelta

import pytest

from app import background_jobs, notify
from app.extensions import db
from app.models import BackgroundJob, Survey, utcnow


@pytest.fixture
def queue(app, monkeypatch):
    """The queue as on the server, with three kinds of work of the test: "ok" and "quick" note their job, "bad"
    always fails (three attempts)."""
    monkeypatch.setitem(app.config, "BACKGROUND_QUEUE", True)
    seen = {"ran": [], "failed": []}

    def bad(job):
        raise RuntimeError("secret content that must not reach the row")

    monkeypatch.setattr(background_jobs, "KINDS", dict(background_jobs.KINDS))
    background_jobs.register("ok", lambda job: seen["ran"].append(job))
    background_jobs.register("quick", lambda job: seen["ran"].append(job), quick=True)
    background_jobs.register("bad", bad, attempts=3, waits=(30, 120), stale=60,
                             failed=lambda job: seen["failed"].append(job.id))
    with app.app_context():
        yield seen


def _rows():
    db.session.expire_all()
    return db.session.execute(db.select(BackgroundJob).order_by(BackgroundJob.id)).scalars().all()


def _survey_id():
    return db.session.scalar(db.select(Survey.id))


def test_without_the_queue_the_work_runs_within_the_call(app, monkeypatch):
    ran = []
    monkeypatch.setattr(background_jobs, "KINDS", dict(background_jobs.KINDS))
    background_jobs.register("ok", lambda job: ran.append((job.id, job.ref, job.payload)))
    with app.app_context():
        assert background_jobs.enqueue("ok", ref="a", payload={"n": 1}) is True
        assert ran == [(None, "a", {"n": 1})] and _rows() == []
        with pytest.raises(KeyError):
            background_jobs.enqueue("unknown")


def test_a_job_waits_until_the_container_takes_it_and_keeps_nothing_afterwards(queue):
    assert background_jobs.enqueue("ok", ref="a", payload={"n": 1}) is True
    row, = _rows()
    assert (row.kind, row.state, row.attempts, row.payload) == ("ok", "waiting", 0, {"n": 1}) and queue["ran"] == []
    assert background_jobs.run_waiting() == 1
    job, = queue["ran"]
    assert (job.ref, job.payload, job.attempts) == ("a", {"n": 1}, 1)
    row, = _rows()
    assert (row.state, row.payload, row.error) == ("done", None, None) and row.finished_at is not None
    assert background_jobs.run_waiting() == 0 and background_jobs.take() is None


def test_a_failed_attempt_waits_and_the_last_one_ends_the_job(queue):
    background_jobs.enqueue("bad", payload={"n": 1})
    now = utcnow()
    for attempt, wait in ((1, 30), (2, 120)):
        job = background_jobs.take(now=now)
        assert job.attempts == attempt
        assert background_jobs.run(job) is False
        row, = _rows()
        assert (row.state, row.error) == ("waiting", "RuntimeError")       # the kind of error, never its text
        assert timedelta(seconds=wait - 20) < row.run_after - utcnow() <= timedelta(seconds=wait)
        assert background_jobs.take() is None                              # not yet due
        now = row.run_after + timedelta(seconds=1)
    assert queue["failed"] == []
    assert background_jobs.run(background_jobs.take(now=now)) is False
    row, = _rows()
    assert (row.state, row.attempts, row.payload, row.error) == ("failed", 3, None, "RuntimeError")
    assert queue["failed"] == [row.id]                                     # its kind hears of it, once
    assert background_jobs.take(now=now + timedelta(days=1)) is None


def test_a_run_without_a_sign_of_life_counts_as_a_failed_attempt(queue):
    background_jobs.enqueue("bad")
    now = utcnow()
    job = background_jobs.take(now=now)
    assert background_jobs.end_stale(now + timedelta(seconds=30)) == 0     # within what its kind allows
    background_jobs.beat(job)
    assert background_jobs.end_stale(now + timedelta(seconds=120)) == 1
    row, = _rows()
    assert (row.state, row.error) == ("waiting", "broken off")
    # the process that was thought gone ends after all: its outcome no longer counts
    background_jobs._done(job)
    assert _rows()[0].state == "waiting"


def test_the_overview_names_what_is_open_stuck_and_failed(queue):
    background_jobs.enqueue("ok")
    background_jobs.enqueue("bad")
    now = utcnow()
    background_jobs.take(now=now)
    seen = background_jobs.overview(now + timedelta(seconds=700))
    assert (seen["running"], seen["waiting"], seen["failed"], seen["stuck"]) == (1, 1, 0, 1)
    assert [(r["kind"], r["state"], r["stuck"]) for r in seen["rows"]] == [("bad", "waiting", False),
                                                                            ("ok", "running", True)]
    assert seen["rows"][1]["seconds"] == 700


def test_the_worker_for_quick_work_leaves_the_long_work_alone(queue):
    background_jobs.enqueue("ok")
    background_jobs.enqueue("quick")
    assert background_jobs.run_waiting(quick_only=True) == 1
    assert [job.kind for job in queue["ran"]] == ["quick"]
    assert [(r.kind, r.state) for r in _rows()] == [("ok", "waiting"), ("quick", "done")]


def test_one_open_job_per_survey_kind_and_part(queue, survey):
    sid = _survey_id()
    assert background_jobs.enqueue("ok", survey_id=sid, ref="a") is True
    assert background_jobs.enqueue("ok", survey_id=sid, ref="a") is False
    assert background_jobs.enqueue("ok", survey_id=sid, ref="b") is True
    assert background_jobs.enqueue("quick", survey_id=sid, ref="a") is True
    assert background_jobs.enqueue("ok") is True and background_jobs.enqueue("ok") is True   # no survey: no limit
    assert background_jobs.run_waiting() == 5
    assert background_jobs.enqueue("ok", survey_id=sid, ref="a") is True   # the first one is finished


def test_finished_jobs_go_after_thirty_days_and_with_their_survey(queue, survey):
    sid = _survey_id()
    background_jobs.enqueue("ok", survey_id=sid, ref="old")
    background_jobs.enqueue("ok", ref="open")
    background_jobs.run(background_jobs.take())
    now = utcnow()
    assert background_jobs.sweep(now + timedelta(days=29)) == 0
    assert background_jobs.sweep(now + timedelta(days=31)) == 1
    assert [r.ref for r in _rows()] == ["open"]                            # what still waits stays
    background_jobs.enqueue("ok", survey_id=sid, ref="new")
    db.session.delete(db.session.get(Survey, sid))
    db.session.commit()
    assert [r.ref for r in _rows()] == ["open"]


def test_a_slack_message_is_tried_three_times_and_its_address_is_not_stored(app, queue, monkeypatch):
    monkeypatch.setitem(app.config, "SLACK_WEBHOOK_URL", "https://hooks.slack.example/services/T/B/geheim")
    monkeypatch.setattr(background_jobs, "KINDS", {**background_jobs.KINDS, "slack": background_jobs.KINDS["slack"]})
    calls = []

    def down(url, payload):
        calls.append((url, payload["text"]))
        raise OSError("Slack is away")

    monkeypatch.setattr(notify, "_send", down)
    notify.slack("Neue Beschwerde")
    row, = _rows()
    assert row.kind == "slack" and "geheim" not in str(row.payload) and calls == []
    now = utcnow()
    for _ in range(3):
        background_jobs.run(background_jobs.take(now=now))
        now += timedelta(seconds=200)
    row, = _rows()
    assert (row.state, row.attempts, row.payload, row.error) == ("failed", 3, None, "OSError")
    assert calls == [("https://hooks.slack.example/services/T/B/geheim", "Neue Beschwerde")] * 3


def test_the_answer_to_a_click_in_slack_keeps_its_address_only_until_it_is_sent(app, queue, monkeypatch):
    monkeypatch.setitem(app.config, "SLACK_WEBHOOK_URL", "https://hooks.slack.example/services/T/B/geheim")
    sent = []
    monkeypatch.setattr(notify, "_send", lambda url, payload: sent.append((url, payload)))
    notify.post("https://hooks.slack.com/actions/einmal", {"text": "Erledigt"})  # only Slack's own address is called
    assert _rows()[0].payload == {"message": {"text": "Erledigt"}, "url": "https://hooks.slack.com/actions/einmal"}
    assert background_jobs.run_waiting(quick_only=True) == 1               # the worker kept free for quick work
    assert sent == [("https://hooks.slack.com/actions/einmal", {"text": "Erledigt"})]
    row, = _rows()
    assert (row.state, row.payload) == ("done", None)


def test_every_kind_of_work_the_container_knows_is_registered(app):
    """The container imports app.notify and app.seal itself; app.coscine comes with its pages (create_app)."""
    assert {"slack", "coscine_auto", "coscine_media", "coscine_tokens", "seal_check", "seal_anchor", "seal_stamps",
            "seal_checks"} <= set(background_jobs.KINDS)
    assert background_jobs.KINDS["slack"].quick and not background_jobs.KINDS["coscine_auto"].quick


def test_a_round_over_everything_is_queued_once_while_one_is_open(queue):
    """Step 4: single (a round without a survey) and inline=False (work that must not run inside the caller)."""
    assert background_jobs.enqueue("ok", single=True) is True
    assert background_jobs.enqueue("ok", single=True) is False
    assert background_jobs.run_waiting() == 1
    assert background_jobs.enqueue("ok", single=True) is True                    # the first is done
    assert [r.state for r in _rows()] == ["done", "waiting"]


def test_work_that_must_not_run_in_the_caller_is_left_out_without_the_queue(app, monkeypatch):
    ran = []
    monkeypatch.setattr(background_jobs, "KINDS", dict(background_jobs.KINDS))
    background_jobs.register("ok", ran.append)
    with app.app_context():
        assert background_jobs.enqueue("ok", inline=False) is False and ran == [] and _rows() == []


def test_the_status_page_hears_when_jobs_are_not_carried_out(app, queue):
    """/healthz/jobs for the status page: 503 once a job waits LATE seconds past its time or a run gives no sign
    of life; nothing about a job is said. nginx refuses the path on the public hosts."""
    client = app.test_client()
    assert background_jobs.healthy()
    background_jobs.enqueue("ok", ref="a")
    now = utcnow()
    assert background_jobs.healthy(now + timedelta(seconds=background_jobs.LATE - 5))
    assert not background_jobs.healthy(now + timedelta(seconds=background_jobs.LATE + 5))
    response = client.get("/healthz/jobs")
    assert (response.status_code, response.json, response.headers["Cache-Control"]) == (200, {"status": "ok"}, "no-store")
    db.session.execute(db.update(BackgroundJob).values(created_at=now - timedelta(seconds=background_jobs.LATE + 5)))
    db.session.commit()
    response = client.get("/healthz/jobs")
    assert (response.status_code, response.json) == (503, {"status": "degraded"})
    assert background_jobs.take() is not None                                    # taken: running, with a sign of life
    assert background_jobs.healthy()
    assert not background_jobs.healthy(utcnow() + timedelta(seconds=600 + background_jobs.LATE + 5))
    app.config["BACKGROUND_QUEUE"] = False                                       # no container: nothing to report
    assert background_jobs.healthy(utcnow() + timedelta(days=1))


def test_the_status_page_asks_the_researchers_app_and_only_shows_it():
    from pathlib import Path

    from app import status_node

    root = Path(__file__).resolve().parents[2] / "deploy" / "docker"
    for path in [root / "compose.yaml", root / "isolation" / "networks.yaml"]:
        assert "jobs=http:http://researcher:8000/healthz/jobs," in path.read_text(encoding="utf-8")
    assert "STATUS_INFO: backup,wartung,jobs" in (root / "compose.yaml").read_text(encoding="utf-8")
    for side in ["researcher", "participant"]:
        assert "location = /healthz/jobs { return 404; }" in (
            root / "nginx" / "locations" / f"{side}.conf").read_text(encoding="utf-8")
    assert status_node.NAMES["jobs"][1] == "Background jobs (messages, uploads, seals)"
