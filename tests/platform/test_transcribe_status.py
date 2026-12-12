"""Optional transcription status: bounded counters, no job contents, no false outages."""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from app import status_node


def reply(data, code=200):
    return SimpleNamespace(status_code=code, json=lambda: data)


def test_disabled_relay_does_not_connect(app, monkeypatch):
    app.config.update(TRANSCRIBE_JOBS=False, TRANSCRIBE_URL="http://whisper:8091")
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("Disabled service must not connect"))
    response = app.test_client().get("/healthz/transcribe")
    assert response.status_code == 200
    assert response.json == {"state": "disabled", "queued": 0, "running": 0}
    assert response.headers["Cache-Control"] == "no-store"


def test_relay_strips_contents_and_uses_private_credential(app, monkeypatch):
    app.config.update(TRANSCRIBE_JOBS=True, TRANSCRIBE_URL="http://whisper:8091/", TRANSCRIBE_TOKEN="private-token")
    def get(url, **kwargs):
        assert url == "http://whisper:8091/v1/status"
        assert kwargs == {"headers": {"Authorization": "Bearer private-token"}, "timeout": (1, 2), "allow_redirects": False}
        return reply({"state": "ready", "queued": 2, "running": 1, "id": "private", "text": "private"})
    monkeypatch.setattr(requests, "get", get)
    response = app.test_client().get("/healthz/transcribe")
    assert response.status_code == 200
    assert response.json == {"state": "busy", "queued": 2, "running": 1}


@pytest.mark.parametrize("data", [None, {"state": "busy", "queued": True, "running": 0},
    {"state": "busy", "queued": 30, "running": 3}, {"state": "busy", "queued": 0, "running": 5},
    {"state": "ready", "queued": -1, "running": 0}])
def test_invalid_relay_response_fails_without_contents(app, monkeypatch, data):
    app.config.update(TRANSCRIBE_JOBS=True, TRANSCRIBE_URL="http://whisper:8091", TRANSCRIBE_TOKEN="private")
    monkeypatch.setattr(requests, "get", lambda *a, **k: reply(data))
    response = app.test_client().get("/healthz/transcribe")
    assert response.status_code == 503
    assert response.json == {"state": "unavailable", "queued": 0, "running": 0}


def test_timeout_details_are_not_public(app, monkeypatch):
    app.config.update(TRANSCRIBE_JOBS=True, TRANSCRIBE_URL="http://whisper:8091", TRANSCRIBE_TOKEN="private")
    def fail(*a, **k):
        raise requests.Timeout("private recording and credentials")
    monkeypatch.setattr(requests, "get", fail)
    assert app.test_client().get("/healthz/transcribe").status_code == 503
    assert status_node.check("transcribe", "http://researcher:8000/healthz/transcribe")[2] == "transcribe:unavailable:0:0"


@pytest.mark.parametrize("state,q,r,ok,detail", [
    ("disabled", 0, 0, True, "transcribe:disabled:0:0"),
    ("busy", 2, 1, True, "transcribe:ready:0:0"),            # T02-NEU-3: no use of the service in public
    ("ready", 0, 0, True, "transcribe:ready:0:0"),
    ("disabled", 1, 0, False, "transcribe:unavailable:0:0"),
    ("busy", 13, 3, True, "transcribe:ready:0:0"),          # three slots and 16 open places since 2026-11-24
    ("busy", 0, 5, False, "transcribe:unavailable:0:0"),
    ("busy", 30, 3, False, "transcribe:unavailable:0:0"),
    ("unavailable", 0, 0, False, "transcribe:unavailable:0:0")])
def test_status_check_validates_state(monkeypatch, state, q, r, ok, detail):
    monkeypatch.setattr(requests, "get", lambda *a, **k: reply({"state": state, "queued": q, "running": r}))
    result = status_node.check("transcribe", "http://researcher:8000/healthz/transcribe")
    assert (result[0], result[2]) == (ok, detail)


@pytest.mark.parametrize("state,q,r,de,en,down", [
    ("disabled", 0, 0, "deaktiviert", "disabled", False),
    ("ready", 0, 0, "läuft", "running", False),          # the words of every other service (Ralf, 2026-10-19)
    ("busy", 2, 1, "läuft", "running", False),           # a row of before 2026-10-15
    ("unavailable", 0, 0, "gestört", "disrupted", True)])
def test_page_and_availability(tmp_path, monkeypatch, state, q, r, de, en, down):
    path = str(tmp_path / "status.db")
    store = status_node.Store(path)
    store.add([(int(time.time()) - 1, "transcribe", int(not down), 3, f"transcribe:{state}:{q}:{r}")])
    summary = status_node.summary(store, "transcribe")
    assert bool(status_node.disrupted([summary], [])) == down
    assert summary["checks"] == (0 if state == "disabled" else 1)
    assert summary["share"] == (None if state == "disabled" else 0 if down else 100)
    monkeypatch.setenv("STATUS_DB", path)
    monkeypatch.setenv("STATUS_CHECKS", "transcribe=transcribe:http://researcher:8000/healthz/transcribe")
    monkeypatch.setattr(status_node.threading.Thread, "start", lambda self: None)
    client = status_node.create().test_client()
    for lang, label in [("de", de), ("en", en)]:
        page = client.get("/", headers={"Accept-Language": lang}).get_data(as_text=True)
        assert f">{label}</span>" in page and {"de": "Transkription", "en": "Transcription"}[lang] in page
        assert "WhisperX" not in page
        assert "Betriebsbereit" not in page and "Ready" not in page
        assert "transcribe:" not in page and "whisper:" not in page
        # Abgleich 2026-10-15, T02-NEU-3/NB-11: the public page showed the transcription's queue
        assert "wartend" not in page and "queued" not in page and "Beschäftigt" not in page
        if state == "disabled":
            assert "status-badge status-none" in page and "Disrupted:" not in page and "Gestört:" not in page


def test_internal_network_boundary():
    root = Path(__file__).resolve().parents[2] / "deploy/docker"
    for path in [root / "compose.yaml", root / "isolation/networks.yaml"]:
        assert "transcribe=transcribe:http://researcher:8000/healthz/transcribe," in path.read_text()
    for side in ["researcher", "participant"]:
        text = (root / "nginx/locations" / f"{side}.conf").read_text()
        assert "location = /healthz/transcribe { return 404; }" in text and "location = /healthz/whisper { return 404; }" in text


def test_relay_accepts_several_slots(app, monkeypatch):
    """2026-11-24: the service computes up to TRANSCRIBE_WORKERS jobs at once (3 on the RWTH server, 16 open places);
    the relay took more than one running job for a broken reply."""
    app.config.update(TRANSCRIBE_JOBS=True, TRANSCRIBE_URL="http://whisper:8091", TRANSCRIBE_TOKEN="private")
    monkeypatch.setattr(requests, "get", lambda *a, **k: reply({"state": "busy", "queued": 13, "running": 3}))
    response = app.test_client().get("/healthz/transcribe")
    assert response.status_code == 200 and response.json == {"state": "busy", "queued": 13, "running": 3}


@pytest.mark.parametrize("kind", ["transcribe", "http"])
def test_a_reset_connection_is_asked_once_more(monkeypatch, kind):
    """2026-12-05, 09:32: the check met a gunicorn worker of the researchers' container just renewing itself
    (--max-requests) and showed a red minute for the transcription without any disruption. A refused or reset connection is
    asked once more after a short pause; a second failure still counts."""
    calls, pauses = [], []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError("Connection reset by peer")
        return reply({"state": "ready", "queued": 0, "running": 0})

    monkeypatch.setattr(requests, "get", flaky)
    monkeypatch.setattr(status_node.time, "sleep", pauses.append)
    ok, _ms, detail = status_node.check(kind, "http://researcher:8000/healthz/transcribe")
    assert ok and len(calls) == 2 and pauses == [status_node.RETRY_PAUSE]
    assert detail == ("transcribe:ready:0:0" if kind == "transcribe" else "")

    def down(*a, **k):
        calls.append(1)
        raise requests.ConnectionError("Connection refused")

    calls.clear()
    monkeypatch.setattr(requests, "get", down)
    assert status_node.check(kind, "http://researcher:8000/healthz/transcribe")[0] is False
    assert len(calls) == 2


def test_a_timeout_or_a_bad_answer_is_not_asked_again(monkeypatch):
    """A timeout already waited TIMEOUT seconds and a 503 is an answer: both count at once."""
    calls = []

    def slow(*a, **k):
        calls.append(1)
        raise requests.Timeout()

    monkeypatch.setattr(requests, "get", slow)
    monkeypatch.setattr(status_node.time, "sleep", lambda s: pytest.fail("no second attempt"))
    assert status_node.check("transcribe", "http://researcher:8000/healthz/transcribe")[0] is False
    monkeypatch.setattr(requests, "get", lambda *a, **k: calls.append(1) or reply({}, 503))
    assert status_node.check("http", "http://researcher:8000/healthz")[0] is False
    assert len(calls) == 2


def test_the_names_until_2026_12_still_work(app, tmp_path, monkeypatch):
    """The service was called "whisper" until 2026-12: an older STATUS_CHECKS (kind and address), the rows of the last
    day under the old key and an older update service's key keep working beside the new names."""
    app.config.update(TRANSCRIBE_JOBS=True, TRANSCRIBE_URL="http://whisper:8091", TRANSCRIBE_TOKEN="private")
    monkeypatch.setattr(requests, "get", lambda *a, **k: reply({"state": "ready", "queued": 0, "running": 0}))
    assert app.test_client().get("/healthz/whisper").json == {"state": "ready", "queued": 0, "running": 0}
    assert status_node.parse_checks("whisper=whisper:http://researcher:8000/healthz/whisper") == [
        ("whisper", "whisper", "http://researcher:8000/healthz/whisper")]
    assert status_node.check("whisper", "http://researcher:8000/healthz/whisper")[:1] == (True,)
    store = status_node.Store(str(tmp_path / "status.db"))
    now = int(time.time())
    store.add([(now - 120, "whisper", 1, 3, "whisper:ready:0:0"), (now - 60, "transcribe", 1, 3, "transcribe:ready:0:0")])
    summary = status_node.summary(store, "transcribe")
    assert summary["checks"] == 2 and summary["transcribe"] == {"state": "ready"}
    with app.app_context():
        from app import updates
        assert updates.item_text({"key": "whisper"}) == updates.item_text({"key": "transcribe"})


def test_the_settings_until_2026_12_still_work(monkeypatch):
    """An .env with WHISPER_* keeps working, the new name wins, an empty value (what compose passes for a missing
    line) counts as unset, in the app (config.py) as in the service (settings.py)."""
    import sys

    import config
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/docker/transcribe"))
    from transcribe_service.settings import Settings

    for name in ("TRANSCRIBE_URL", "WHISPER_URL", "TRANSCRIBE_ALIGN", "WHISPER_ALIGN", "TRANSCRIBE_THREADS", "WHISPER_THREADS"):
        monkeypatch.delenv(name, raising=False)
    assert config._transcribe("TRANSCRIBE_URL") == "" and config._transcribe_bool("TRANSCRIBE_ALIGN", True) is True
    monkeypatch.setenv("WHISPER_URL", "http://whisper:8091")
    monkeypatch.setenv("TRANSCRIBE_ALIGN", "")
    monkeypatch.setenv("WHISPER_ALIGN", "0")
    assert config._transcribe("TRANSCRIBE_URL") == "http://whisper:8091"
    assert config._transcribe_bool("TRANSCRIBE_ALIGN", True) is False
    monkeypatch.setenv("TRANSCRIBE_URL", "http://transcribe:8091")
    assert config._transcribe("TRANSCRIBE_URL") == "http://transcribe:8091"
    monkeypatch.setenv("WHISPER_THREADS", "5")
    assert Settings.environment().threads == 5
    monkeypatch.setenv("TRANSCRIBE_THREADS", "6")
    assert Settings.environment().threads == 6
