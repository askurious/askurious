"""A file too large for an answer through MCP comes as a link instead of a refusal (Ralf 2026-12-12: "Es sollte keinen
Unterschied in den Fähigkeiten zwischen REST und MCP geben"; app/tool_downloads.py): once, for 15 minutes, only with
the same token, and with exactly the bytes the tool would have sent, so data about persons masked as for an AI
agent, never the unmasked file of /api/v1."""
import csv
import io
import time

from app import tool_downloads
from app.extensions import db
from app.models import AccessLog
from tests.conftest import experiments_on
from tests.interview.test_coding import _survey
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _answers, _result, _token


def _path(url):
    return "/" + url.split("://", 1)[1].split("/", 1)[1]


def _fetch(api, url, token):
    return api.get(_path(url), headers={"Authorization": f"Bearer {token}"})


def test_a_large_masked_file_comes_once_by_link(app, client, survey, monkeypatch):
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    _answers(app)
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent_data"})
    token, other = _token(client, ["data:read", "texts:ai"]), _token(client, ["data:read", "texts:ai"])
    monkeypatch.setattr("app.api.tools_page.MOST_BYTES", 10)  # imported here: at the top it would join the blueprint early
    api = app.test_client()
    got = _result(_tool(api, token, "get_data_csv", survey_id=1))
    assert got["isError"] is False, got
    assert not [c for c in got["content"] if c["type"] == "resource"]          # no resource: a link instead
    link = got["structuredContent"]["download"]
    assert "/mcp/files/" in link["url"] and link["expires"]
    assert _fetch(api, link["url"], other).status_code == 404                   # another token gets nothing ...
    assert api.get(_path(link["url"])).status_code == 401                       # a link alone neither
    r = _fetch(api, link["url"], token)                                         # ... and leaves it for its own
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    body = r.get_data(as_text=True)
    rows = list(csv.DictReader(io.StringIO(body.lstrip("﻿"))))
    assert rows and all(row["resp_id"].startswith("P") for row in rows)         # placeholders, as through MCP
    assert "anna@example.org" not in body and "Test-Text" not in body           # masked, real participations only
    assert _fetch(api, link["url"], token).status_code == 404                   # once
    with app.app_context():
        assert "Datei abgeholt" in db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc())).detail


def test_kept_files_go_when_their_time_is_over(app, monkeypatch):
    with app.app_context():
        key, expires = tool_downloads.keep(7, b"abc", "a.csv", "text/csv")
        assert expires - time.time() <= tool_downloads.LIFETIME
        assert tool_downloads.take(key, 8) is None                              # another token
        later = time.time() + tool_downloads.LIFETIME + 1
        monkeypatch.setattr(tool_downloads.time, "time", lambda: later)
        assert tool_downloads.take(key, 7) is None                              # too late
        assert not tool_downloads.storage.listdir(tool_downloads._folder())     # and gone
        monkeypatch.undo()
        keys = [tool_downloads.keep(7, b"x", "f", "text/plain")[0] for _ in range(tool_downloads.PER_TOKEN + 1)]
        assert tool_downloads.take(keys[0], 7) is None                          # the oldest made room
        path, name, mime = tool_downloads.take(keys[-1], 7)
        with tool_downloads.open_taken(path) as f:
            assert f.read() == b"x" and name == "f" and mime == "text/plain"
        tool_downloads.done(path)
        assert tool_downloads.take(keys[-1], 7) is None


def _large_data_set(app, client, monkeypatch):
    """A survey with the data set confirmed for AI agents, every data set counted as one that runs as a job."""
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    _answers(app)
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent_data"})
    monkeypatch.setitem(app.config, "REPORT_JOB_THRESHOLD", 1)
    return _token(client, ["data:read", "texts:ai"]), _token(client, ["data:read", "texts:ai"])


def _masked_csv(body):
    rows = list(csv.DictReader(io.StringIO(body.lstrip("﻿"))))
    assert rows and all(row["resp_id"].startswith("P") for row in rows)
    assert "anna@example.org" not in body and "Test-Text" not in body


def test_a_large_data_set_runs_as_a_masked_job(app, client, survey, monkeypatch):
    """With the container "jobs": the first call starts the job, the job masks in its own run, the same call again
    gives a link for this token only."""
    from app import agent_tools, background_jobs
    from app.models import BackgroundJob

    token, other = _large_data_set(app, client, monkeypatch)
    monkeypatch.setitem(app.config, "BACKGROUND_QUEUE", True)
    api = app.test_client()
    first = _result(_tool(api, token, "get_data_csv", survey_id=1))["structuredContent"]
    assert first["job"] == "running" and first["retry_after"]
    assert _result(_tool(api, token, "get_data_csv", survey_id=1))["structuredContent"]["job"] == "running"  # once
    with app.app_context():
        rows = db.session.scalars(db.select(BackgroundJob).filter_by(kind=agent_tools.DATA_JOB)).all()
        assert len(rows) == 1 and "askpt_" not in str(rows[0].payload) and "askpt_" not in rows[0].ref
        job_id = rows[0].id
        assert background_jobs.run_waiting() == 1
        assert db.session.get(BackgroundJob, job_id).state == BackgroundJob.DONE
    assert _result(_tool(api, other, "get_data_csv", survey_id=1))["structuredContent"]["job"] == "running"
    link = _result(_tool(api, token, "get_data_csv", survey_id=1))["structuredContent"]["download"]
    r = _fetch(api, link["url"], token)
    assert r.status_code == 200
    _masked_csv(r.get_data(as_text=True))
    assert _fetch(api, link["url"], token).status_code == 404


def test_without_the_queue_the_job_runs_at_once(app, client, survey, monkeypatch):
    token, _other = _large_data_set(app, client, monkeypatch)
    api = app.test_client()
    found = _result(_tool(api, token, "get_data_csv", survey_id=1))["structuredContent"]
    _masked_csv(_fetch(api, found["download"]["url"], token).get_data(as_text=True))
    rows = _result(_tool(api, token, "get_data_rows", survey_id=1))["structuredContent"]["download"]
    body = _fetch(api, rows["url"], token).get_data(as_text=True)
    assert '"P1"' in body and "anna@example.org" not in body


def test_a_revoked_token_gets_no_job_done(app, client, survey, monkeypatch):
    from app import background_jobs
    from app.models import ApiToken, BackgroundJob

    token, _other = _large_data_set(app, client, monkeypatch)
    monkeypatch.setitem(app.config, "BACKGROUND_QUEUE", True)
    api = app.test_client()
    assert _result(_tool(api, token, "get_data_csv", survey_id=1))["structuredContent"]["job"] == "running"
    with app.app_context():
        for row in db.session.scalars(db.select(ApiToken)).all():
            db.session.delete(row)
        db.session.commit()
        background_jobs.run_waiting()
        assert db.session.scalar(db.select(BackgroundJob)).state == BackgroundJob.FAILED
        assert not [n for n in tool_downloads.storage.listdir(tool_downloads._folder()) if n.endswith(".body")]
