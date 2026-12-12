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
