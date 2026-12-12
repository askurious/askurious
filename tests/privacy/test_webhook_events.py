"""The events of webhooks added with API concept E5 (app/webhooks.py): a sub-quota full, a new comment in the
preview and a results report computed as a job. Each leaves a job without content, only for a survey with webhooks,
and a webhook made before keeps the events it chose."""
from app.extensions import db
from app.models import Quota, QuotaCell, Survey
from tests.conftest import add


def _left(monkeypatch):
    from app import background_jobs

    left = []
    monkeypatch.setattr(background_jobs, "enqueue", lambda kind, **kw: left.append((kind, kw["ref"])) or True)
    return left


def _webhooks_on(app, on=True):
    with app.app_context():
        db.session.get(Survey, 1).webhooks_on = on
        db.session.commit()


def test_the_new_events_are_offered_after_the_old_ones():
    from app import webhooks

    assert webhooks.EVENTS[:3] == ("response.completed", "survey.closed", "transcript.done")
    assert {"quota.full", "comment.new", "report.ready"} <= set(webhooks.EVENTS) <= set(webhooks.events())


def test_a_new_preview_comment_is_told(app, client, survey, monkeypatch):
    add(client, "info")
    left = _left(monkeypatch)
    client.post("/surveys/1/editor/preview/comment", data={"block_id": "2", "page": "2", "text": "Unklar"})
    assert left == []                                       # no webhooks: nothing left
    _webhooks_on(app)
    r = client.post("/surveys/1/editor/preview/comment", data={"block_id": "2", "page": "2", "text": "Unklar"})
    assert r.status_code == 200 and left == [("webhook", "comment.new")]


def test_a_cell_reaching_its_target_is_told_once(app, survey, monkeypatch):
    from app import quotas

    _webhooks_on(app)
    left = _left(monkeypatch)
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.quotas.append(Quota(code="g", name="G", cells=[QuotaCell(code="w", name="W", target=2, done=1)]))
        db.session.commit()
        cell = s.quotas[0].cells[0]
        quotas._tell_full(s, cell.id)                           # 1 of 2
        assert left == []
        cell.done = 2
        db.session.commit()
        quotas._tell_full(s, cell.id)                           # the target reached
        cell.done = 3
        db.session.commit()
        quotas._tell_full(s, cell.id)                           # above it: told before
    assert left == [("webhook", "quota.full")]


def test_a_finished_report_job_is_told(app, survey, monkeypatch):
    from app import report_jobs

    _webhooks_on(app)
    left = _left(monkeypatch)
    with app.app_context():
        report_jobs._tell_report(app, "/surveys/1/export/ergebnisbericht.pdf?_report_job=1")
        report_jobs._tell_report(app, "/api/v1/surveys/1/results/report.pdf")
        report_jobs._tell_report(app, "/api/v1/surveys/1/results.zip")      # another report: nothing
        report_jobs._tell_report(app, "/api/v1/surveys/999/results/report.pdf")
        report_jobs._tell_report(app, "/nowhere")
    assert left == [("webhook", "report.ready"), ("webhook", "report.ready")]


def test_the_report_endpoints_exist(app):
    from app import webhooks

    assert set(webhooks.REPORT_ENDPOINTS) <= set(app.view_functions)
