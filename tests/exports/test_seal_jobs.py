"""The checks and timestamps of the seal chains are jobs of the container "jobs" (app/background_jobs.py;
architecture review 2026-11-29, E7, step 4): before, each ran in a thread of the web process and was lost with it."""
from types import SimpleNamespace

import pytest

from app import background_jobs, seal
from app.extensions import db
from app.models import BackgroundJob, Survey
from tests.exports.test_seal import sealed_survey, tsa  # noqa: F401 - tsa is a fixture


@pytest.fixture
def queue(app, monkeypatch):
    monkeypatch.setitem(app.config, "BACKGROUND_QUEUE", True)


def _jobs():
    db.session.expire_all()
    return [(j.kind, j.survey_id, j.state) for j in db.session.execute(
        db.select(BackgroundJob).order_by(BackgroundJob.id)).scalars()]


def test_the_stamp_at_the_start_and_the_close_is_a_quick_job_per_chain(app, client, survey, tsa, queue, monkeypatch):  # noqa: F811
    sealed_survey(app, client)
    stamped = []
    monkeypatch.setattr(seal, "anchor", stamped.append)
    with app.app_context():
        uid = db.session.get(Survey, 1).uid
        db.session.execute(db.delete(BackgroundJob))
        db.session.commit()
        seal.anchor_now({uid})
        assert _jobs() == [("seal_anchor", 1, "waiting")] and stamped == []      # never inside the caller
        seal.anchor_now({uid})                                                   # one open job per chain
        assert len(_jobs()) == 1
        assert background_jobs.run_waiting(quick_only=True) == 1                 # the worker kept free for quick work
        assert stamped == [uid] and _jobs() == [("seal_anchor", 1, "done")]



def test_the_close_of_the_fieldwork_queues_its_stamp_from_the_commit_hook(app, client, survey, tsa, queue, caplog):  # noqa: F811
    """The real way through the commit hook (_stamp_after_commit): anchor_now ran its query on the session that had
    just committed, SQLAlchemy refused it ("session is in 'committed' state") and the stamp at the close of the
    fieldwork was only logged as failed (server log 2026-12-05 00:00). Now it reads on a connection of its own."""
    app.config["SEAL_MERKLE"] = True
    sealed_survey(app, client)
    with app.app_context():
        db.session.execute(db.delete(BackgroundJob))
        db.session.commit()
    client.post("/surveys/1/close")
    with app.app_context():
        assert ("seal_anchor", 1, "waiting") in _jobs()
    assert "stamping after closing the fieldwork failed" not in caplog.text

def test_without_the_container_the_stamp_waits_for_the_next_round(app, client, survey, tsa, monkeypatch):  # noqa: F811
    sealed_survey(app, client)
    monkeypatch.setattr(seal, "anchor", lambda uid: pytest.fail("must not run inside the caller"))
    monkeypatch.setattr(seal, "anchor_due", lambda: pytest.fail("must not run inside a commit hook"))
    with app.app_context():
        seal.anchor_now({db.session.get(Survey, 1).uid})
        seal.anchor_in_background()
        assert _jobs() == []


def test_the_check_of_one_chain_tells_of_a_break(app, client, survey, queue, monkeypatch):
    sealed_survey(app, client)
    told = []
    monkeypatch.setattr(seal, "tell_broken", lambda survey, row: told.append(survey.id))
    job = SimpleNamespace(id=1, kind="seal_check", survey_id=1, user_id=None, ref="", payload={}, attempts=1)
    with app.app_context():
        seal._check_job(job)
        assert told == [] and seal.status(db.session.get(Survey, 1)).chain_ok
        monkeypatch.setattr(seal, "check_quick", lambda s: SimpleNamespace(chain_ok=False, data_ok=True))
        seal._check_job(job)
        assert told == [1]
        seal._check_job(SimpleNamespace(survey_id=999))                          # the survey is gone: nothing
        app.testing = False
        try:
            db.session.execute(db.delete(BackgroundJob))
            db.session.commit()
            seal.check_soon(db.session.get(Survey, 1).uid)
            seal.check_soon(db.session.get(Survey, 1).uid)
        finally:
            app.testing = True
        assert _jobs() == [("seal_check", 1, "waiting")]


def test_the_hourly_round_leaves_one_job_of_each_kind(app, tsa, queue, monkeypatch):  # noqa: F811
    ran = []
    monkeypatch.setattr(seal, "anchor_due", lambda: ran.append("stamps"))
    monkeypatch.setattr(seal, "check_due", lambda: ran.append("checks"))
    with app.app_context():
        app.testing = False
        try:
            seal.sweep_in_background()
            seal.sweep_in_background()                                           # the first round still waits
        finally:
            app.testing = True
        assert _jobs() == [("seal_stamps", None, "waiting"), ("seal_checks", None, "waiting")] and ran == []
        assert background_jobs.run_waiting() == 2 and ran == ["stamps", "checks"]
        assert background_jobs.KINDS["seal_stamps"].quick and not background_jobs.KINDS["seal_checks"].quick
