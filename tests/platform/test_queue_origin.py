"""Rows of the queues that another database role wrote (app/queue_origin.py; security review 2026-12-06): the roles of
the participants and the interviewers write every column but origin; the jobs container carries out only the kinds
they may queue, the mail queue only their single mails and not too many, the housekeeping only steps about what
really went; the jobs themselves check that their parts belong together."""
from types import SimpleNamespace

from app import (
    background_jobs,
    coscine,
    interviewer_grants,
    mailqueue,
    participant_cleanup,
    participant_grants,
    queue_origin,
    webhooks,
)
from app.extensions import db
from app.models import BackgroundJob, MailOutbox, ParticipantCleanup, Response, Webhook

QUEUES = ("background_job", "mail_outbox", "participant_cleanup")


def _foreign(monkeypatch):
    monkeypatch.setattr(queue_origin, "own_role", lambda: "askurious_app")


def test_the_restricted_roles_write_every_column_but_origin():
    for table in QUEUES:
        every = set(db.metadata.tables[table].columns.keys())
        assert participant_grants.columns(table, "INSERT") == every - {"origin"}, table
        assert ("column", table, "origin", "INSERT") in participant_grants.FORBIDDEN
    for table in ("background_job", "mail_outbox"):
        assert interviewer_grants.columns(table, "INSERT") == set(db.metadata.tables[table].columns.keys()) - {"origin"}
        assert ("column", table, "origin", "INSERT") in interviewer_grants.FORBIDDEN


def test_origin_counts_only_for_another_role(app, monkeypatch):
    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            assert not queue_origin.foreign("participant")  # SQLite: no roles, every row counts as its own
        _foreign(monkeypatch)
        assert queue_origin.foreign("askurious_participant")
        assert not queue_origin.foreign("askurious_app") and not queue_origin.foreign(None)


def _job(kind, origin):
    row = BackgroundJob(kind=kind, state=BackgroundJob.RUNNING, attempts=1, origin=origin)
    db.session.add(row)
    db.session.commit()
    return SimpleNamespace(id=row.id, kind=kind, survey_id=None, user_id=None, ref="", payload={}, attempts=1,
                           origin=origin)


def test_a_foreign_job_runs_only_when_its_kind_allows_it(app, monkeypatch):
    ran = []
    monkeypatch.setitem(background_jobs.KINDS, "t_inside", background_jobs.Kind("t_inside", ran.append, attempts=3))
    monkeypatch.setitem(background_jobs.KINDS, "t_outside", background_jobs.Kind("t_outside", ran.append, outside=True))
    with app.app_context():
        _foreign(monkeypatch)
        job = _job("t_inside", "askurious_participant")
        assert background_jobs.run(job) is False and ran == []
        assert db.session.get(BackgroundJob, job.id).state == BackgroundJob.FAILED  # no further attempt
        assert background_jobs.run(_job("t_inside", "askurious_app")) is True and len(ran) == 1
        assert background_jobs.run(_job("t_outside", "askurious_participant")) is True and len(ran) == 2
    for kind in ("coscine_media", "coscine_auto", "webhook_send"):
        assert not background_jobs.KINDS[kind].outside, kind
    assert background_jobs.KINDS["slack"].outside and background_jobs.KINDS[webhooks.KIND].outside


def test_a_foreign_mail_goes_only_as_a_single_mail_and_not_too_often(app, monkeypatch):
    with app.app_context():
        _foreign(monkeypatch)
        series = MailOutbox(kind="invite", to="a@example.org", subject="s", body="b", origin="askurious_participant")
        notice = MailOutbox(kind=mailqueue.NOTICE, to="a@example.org", subject="s", body="b",
                            origin="askurious_participant")
        own = MailOutbox(kind="invite", to="a@example.org", subject="s", body="b", origin="askurious_app")
        db.session.add_all([series, notice, own])
        db.session.commit()
        ids = series.id, notice.id, own.id
        assert mailqueue._foreign_refused(series) and db.session.get(MailOutbox, ids[0]) is None
        assert not mailqueue._foreign_refused(db.session.get(MailOutbox, ids[1]))
        assert not mailqueue._foreign_refused(db.session.get(MailOutbox, ids[2]))
        monkeypatch.setattr(queue_origin, "FOREIGN_MAILS_PER_HOUR", 0)
        assert mailqueue._foreign_refused(db.session.get(MailOutbox, ids[1]))


def test_the_housekeeping_forgets_only_interviews_that_are_gone(app, client, survey, monkeypatch):
    """A row names interviews deleted in its own transaction: an id a participation still holds is left out, so a
    row never reaches a living interview; forget_now keeps to the analyses of the row's survey."""
    seen = []
    monkeypatch.setattr("app.transcript_coding.view.forget_now", lambda rs: seen.append(sorted(r.id for r in rs)))
    with app.app_context():
        r = Response(survey_id=survey)
        db.session.add(r)
        db.session.commit()
        participant_cleanup._run(ParticipantCleanup(kind=participant_cleanup.TRANSCRIPTS, survey_id=survey,
                                                    payload={"interviews": [r.id, 999999]}))
    assert seen == [[999999]]  # the living interview is left out


def test_a_webhook_sends_only_events_it_asked_for(app, client, survey, monkeypatch):
    sent = []
    monkeypatch.setattr("app.webservice.fetch", lambda *a, **k: sent.append(a) or (200, b""))
    with app.app_context():
        from app import secrets_box

        hook = Webhook(survey_id=survey, url="https://example.org/h", secret=secrets_box.encrypt("k"),
                       events=["survey.closed"])
        db.session.add(hook)
        db.session.commit()
        for ref, sid in ((f"{hook.id}:response.completed", survey), (f"{hook.id}:anything", survey),
                         (f"{hook.id}:survey.closed", survey + 1)):
            webhooks._send(SimpleNamespace(id=1, survey_id=sid, ref=ref))
        assert sent == []
        webhooks._send(SimpleNamespace(id=1, survey_id=survey, ref=f"{hook.id}:survey.closed"))
        assert len(sent) == 1


def test_the_media_job_takes_only_a_media_element_of_its_survey(app, client, survey, monkeypatch):
    worked = []
    monkeypatch.setattr(coscine, "_media_work", lambda *a: worked.append(a))
    with app.app_context():
        from app.models import Item, Survey

        item = db.session.scalar(db.select(Item).limit(1))
        s = db.session.get(Survey, survey)
        job = SimpleNamespace(survey_id=s.id, user_id=None, payload={"item": item.id if item else 0, "key": "k",
                                                                     "value": "v", "path": "p"})
        coscine._media_job(job)  # not a media element (or none): nothing happens, not even an error note
    assert worked == []
