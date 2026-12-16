"""The plain counts behind /api/v1/monitoring (app/monitoring_feed.py) and the state of the services as JSON
(app/status_node.py, /status/<token>.json). The feed with the token in the address and its block under
Administration > Server are gone since 2026-12-16; the answer of /api/v1/monitoring is tested in tests/privacy/test_api.py."""
from datetime import datetime, timedelta, timezone

from app import monitoring_feed, status_node
from app.extensions import db
from app.models import Response, Survey, utcnow
from app.timeutil import LOCAL_TZ


def _survey(app, opened_days_ago=40):
    with app.app_context():
        s = Survey(title="Feed", status=Survey.RUNNING, opened_at=utcnow() - timedelta(days=opened_days_ago))
        db.session.add(s)
        db.session.commit()
        return s.id


def _finished(app, survey_id, n, days_ago, hour, *, source="real", preview=False):
    """n participations finished days_ago at hour o'clock local time; returns the weekday (0 Monday) of that day."""
    day = (datetime.now(LOCAL_TZ) - timedelta(days=days_ago)).replace(hour=hour, minute=30, second=0, microsecond=0)
    done = day.astimezone(timezone.utc).replace(tzinfo=None)
    with app.app_context():
        for _ in range(n):
            db.session.add(Response(survey_id=survey_id, source=source, is_preview=preview, status=Response.COMPLETED,
                                    started_at=done - timedelta(minutes=8), completed_at=done, last_active_at=done))
        db.session.commit()
    return day.weekday()


def _feed(app):
    with app.app_context():
        return monitoring_feed.figures()


# ---- the answer --------------------------------------------------------------------------------------------------
def test_payload_fills_up_in_front_and_keeps_the_last_day_last():
    body = monitoring_feed.payload(days=[3, 6], dates=["2026-10-20", "2026-10-21"], opened=[1, 0], hours=[1] * 30, quarters=[2] * 10,
                                   active=2, now="2026-10-21T16:35:12")
    assert body["v"] == 5 and body["active"] == 2 and body["now"] == "2026-10-21T16:35:12"
    assert len(body["days"]) == 31 and len(body["hours"]) == 168 and body["hours"][:138] == [0] * 138
    assert body["days"][-1] == {"date": "2026-10-21", "done": 6, "opened": 0}
    assert body["days"][-2] == {"date": "2026-10-20", "done": 3, "opened": 1}
    assert body["days"][0] == {"date": "", "done": 0, "opened": 0}              # no day before the first one known
    assert len(str(body).encode()) < 4096                                     # small: it is polled every few minutes


def test_feed_counts_real_participations_only(app, client):
    sid = _survey(app)
    _finished(app, sid, 30, 2, 10)                                        # real: two days ago, 10 h
    _finished(app, sid, 30, 2, 10, source="dummy")                        # test data: not counted
    _finished(app, sid, 60, 5, 15, preview=True)                          # preview: not counted
    body = _feed(app)
    assert [d["done"] for d in body["days"]] == [0] * 28 + [30, 0, 0]       # two days ago is the third from last
    assert len(body["hours"]) == 168 and sum(body["hours"]) == 30 and sum(body["hours"][-24:]) == 0   # not in the last day
    ago = round((datetime.now(LOCAL_TZ).replace(minute=0, second=0, microsecond=0)
                 - (datetime.now(LOCAL_TZ) - timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)).total_seconds() / 3600)
    assert abs((167 - body["hours"].index(30)) - ago) <= 1                    # at its place, counted back from the hour now
    assert isinstance(body["active"], int) and body["now"][:10] == datetime.now(LOCAL_TZ).date().isoformat()


def test_surveys_opened_per_day(app, client):
    _survey(app, opened_days_ago=2)
    _survey(app, opened_days_ago=2)
    assert [d["opened"] for d in _feed(app)["days"]] == [0] * 28 + [2, 0, 0]


def test_the_answer_is_kept_for_a_minute(app, client):
    sid = _survey(app)
    first = _feed(app)
    _finished(app, sid, 30, 1, 10)
    assert _feed(app) == first         # computed once a minute, whoever asks


def test_quarters_count_the_last_day_in_fifteen_minutes_with_the_running_quarter_last(app, client):
    sid = _survey(app)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    quarter_now = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    with app.app_context():
        for done in (quarter_now + timedelta(seconds=1), quarter_now - timedelta(minutes=14), quarter_now - timedelta(minutes=14),
                     quarter_now - timedelta(hours=23, minutes=45), quarter_now - timedelta(hours=24, minutes=1)):
            db.session.add(Response(survey_id=sid, source="real", is_preview=False, status=Response.COMPLETED,
                                    started_at=done - timedelta(minutes=8), completed_at=done, last_active_at=done))
        db.session.commit()
    q = _feed(app)["quarters"]
    assert len(q) == 96 and q[-1] == 1 and q[-2] == 2 and q[0] == 1 and sum(q) == 4   # the one before the first quarter is out


# ---- the status page ---------------------------------------------------------------------------------------------
def _node(monkeypatch, tmp_path, token="s" * 24):
    monkeypatch.setenv("STATUS_CHECKS", "web=http:http://127.0.0.1:9/healthz,compute=http:http://127.0.0.1:9/healthz")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setenv("STATUS_JSON_TOKEN", token)
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    return status_node.create(), status_node.Store(str(tmp_path / "status.db"))


def test_status_json_needs_the_token(monkeypatch, tmp_path):
    node, _ = _node(monkeypatch, tmp_path)
    c = node.test_client()
    assert c.get("/status/" + "x" * 24 + ".json").status_code == 404          # a wrong token
    assert c.get("/status/.json").status_code == 404 and c.get("/status.json").status_code == 404
    right = c.get("/status/" + "s" * 24 + ".json")
    assert right.status_code == 200 and right.is_json
    assert right.headers["Cache-Control"] == "no-store" and "noindex" in right.headers["X-Robots-Tag"]


def test_status_json_is_off_without_a_long_token(monkeypatch, tmp_path):
    for token in ("", "short"):
        node, _ = _node(monkeypatch, tmp_path, token=token)
        assert node.test_client().get(f"/status/{token}.json").status_code == 404


def test_status_json_lists_every_service_and_the_state_of_the_whole(monkeypatch, tmp_path):
    node, store = _node(monkeypatch, tmp_path)
    c = node.test_client()
    url = "/status/" + "s" * 24 + ".json"
    assert c.get(url).get_json() == {"state": 1, "services": [{"key": "compute", "state": "none"}, {"key": "web", "state": "none"}]}  # the page's order
    now = int(status_node.time.time())
    store.add([(now, "web", 1, 5, "ok"), (now, "compute", 0, 0, "unreachable")])
    assert c.get(url).get_json() == {"state": 2, "services": [{"key": "compute", "state": "down"}, {"key": "web", "state": "ok"}]}
    store.add([(now + 40, "compute", 1, 4, "ok")])
    monkeypatch.setattr(status_node.time, "time", lambda real=status_node.time.time: real() + 70)
    assert c.get(url).get_json()["state"] == 0


def test_services_are_asked_from_inside_with_the_status_token(app, monkeypatch):
    import io
    import json as _json

    asked = []

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(request, timeout):
        asked.append((request.full_url, timeout))
        return Answer(_json.dumps({"state": 0, "services": [{"key": "web", "state": "ok"}]}).encode())

    monkeypatch.setattr(monitoring_feed.urllib.request, "urlopen", fake_open)
    wanted = "s" * 30
    app.config.update(STATUS_URL="https://status.example.org/", STATUS_INTERNAL_URL="http://status:8070/", STATUS_JSON_TOKEN=wanted)
    with app.app_context():
        assert monitoring_feed.services()["services"][0]["key"] == "web"
        app.config["STATUS_JSON_TOKEN"] = "short"
        assert monitoring_feed.services() is None                           # no token: not asked at all
    assert asked == [(f"http://status:8070/status/{wanted}.json", monitoring_feed.STATUS_SECONDS)]


def test_last_week_is_the_same_day_until_the_same_time(app, client):
    """last_week (the view "Heute" of the desk display): the same weekday a week ago, from midnight to the same time."""
    sid = _survey(app)
    _finished(app, sid, 4, 7, 0)                                           # 00:30 a week ago
    _finished(app, sid, 6, 7, 23)                                          # 23:30 a week ago
    _finished(app, sid, 9, 8, 12)                                          # the day before: never
    now = datetime.now(LOCAL_TZ)
    minutes = now.hour * 60 + now.minute
    expected = (4 if minutes > 31 else 0) + (6 if minutes > 23 * 60 + 31 else 0)
    if minutes in (30, 31, 23 * 60 + 30, 23 * 60 + 31):                   # on the edge itself: either is right
        return
    assert _feed(app)["last_week"] == {"done": expected, "opened": 0}
