"""The use of the platform, or of one organisation, as plain counts, for /api/v1/monitoring (app/api/monitoring_page.py):
a token of the program access with the scope "Monitoring lesen" (monitoring:read), which only admins of the platform or
of an organisation can give a token of their own, sends it in the header. A desk display (askurious-dashboard-geekmagic)
or the Android app "Askurious Dashboard" draws from it; the app is set up by the QR code shown once when such a token is
made (api_tokens.app_setup_qr). The feed with the token in the address, its picture and its block under
Administration > Server are gone since 2026-12-16 (Ralf: it goes through the personal tokens).

``now``     the local time of the platform, "2026-10-21T16:35:12"
``days``    the last 31 local days, today last: {"date": "2026-10-21", "done": finished participations,
            "opened": surveys opened}
``quarters`` finished participations in each of the last 96 quarter hours (24 hours, UTC-aligned, the last one the
            quarter hour now, still running)
``hours``   finished participations in each of the last 168 local hours, the last one the hour now (so 24 numbers are
            a day, and the same position in each 24 is the same time of day)
``active``  participations with a page in the last five minutes
``last_week`` the same day a week ago until the same time: {"done", "opened"}, to compare today with

Only counts of real participations and surveys (the rule of Administration > Befragungen, admin_stats), never answers
or names. The answer is computed once a minute whoever asks.

The state of the services comes from the status page (/status/<token>.json, app/status_node.py), which keeps running
when the platform does not; the platform asks it from inside (STATUS_INTERNAL_URL, else STATUS_URL) with the token of
the server's .env (STATUS_JSON_TOKEN), because the status page cannot read this database."""
import json
import time
import urllib.request
from bisect import bisect_right
from datetime import time as clock
from datetime import timedelta

from flask import current_app

from app import orgs
from app.admin import stats as admin_stats
from app.models import Response, Survey
from app.timeutil import local_to_utc, to_local

MIN_TOKEN = 24                         # characters of a token the status page accepts (STATUS_JSON_TOKEN)
DAYS, HOURS, QUARTERS = 31, 7 * 24, 96      # a month of days, a week of hours, a day of quarter hours
KEPT_SECONDS = 60                      # the answer is computed once a minute whatever the number of requests
STATUS_SECONDS = 3                     # the status page answers from inside within this, or the answer goes without it


# ---- the answer -----------------------------------------------------------------------------------------------------
def _last(counts, n):
    """The last n of counts, filled up with zeros in front."""
    return [0] * (n - len(counts)) + list(counts[-n:])


def payload(days, dates, opened, hours, quarters, active, now):
    """The answer. days: finished participations per day (oldest first, today last), dates: the date of each day,
    opened: surveys opened per day, hours: per hour (the last one the hour now), quarters: per quarter hour (the last one
    the quarter hour now), active: taking part, now: local time."""
    days, opened, dates = _last(days, DAYS), _last(opened, DAYS), ([""] * DAYS + list(dates))[-DAYS:]
    return {"v": 5, "now": now, "days": [{"date": d, "done": n, "opened": o} for d, n, o in zip(dates, days, opened)],
            "hours": _last(hours, HOURS), "quarters": _last(quarters, QUARTERS), "active": active}


def _org_scope(org_id):
    """SQL conditions on Survey for one organisation (its surveys, as Verwaltung > Befragungen counts them), none for
    the whole platform (org_id None)."""

    return (orgs.column(Survey.org_id) == org_id,) if org_id is not None else ()


def _done(db, org_id, start, end):
    """The conditions of the participations finished between start and end (naive UTC), of one organisation or all."""
    return (*admin_stats._real(), Response.status == Response.COMPLETED,
            *((Response.survey_id.in_(db.select(Survey.id).where(*_org_scope(org_id))),) if org_id is not None else ()),
            Response.completed_at >= start, Response.completed_at < end)


def hourly(now, org_id=None):
    """Finished participations in each of the last HOURS local hours (the hour now last) and in each of the last QUARTERS
    quarter hours (UTC-aligned, the quarter hour now last): one query for the week, binned twice. org_id: only the
    surveys of this organisation."""
    from app.extensions import db

    spans = admin_stats._buckets({"start": now - timedelta(hours=HOURS), "end": now, "step": "hour"})[-HOURS:]
    if not spans:
        return [], []
    starts = [s for s, _ in spans]
    hours = [0] * len(spans)
    quarter = timedelta(minutes=15)
    q_now = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    q_first = q_now - (QUARTERS - 1) * quarter
    quarters = [0] * QUARTERS
    for done in db.session.scalars(db.select(Response.completed_at).where(*_done(db, org_id, starts[0], spans[-1][1]))):
        hours[max(0, bisect_right(starts, done) - 1)] += 1
        if done >= q_first:
            quarters[min(QUARTERS - 1, int((done - q_first) / quarter))] += 1
    return hours, quarters


def _figures(org_id=None):
    """The figures of the platform (or of one organisation) from admin_stats (kept 60 s there too), the hours and the
    surveys opened per day."""
    from app.extensions import db

    now = admin_stats._utc_now()
    week = admin_stats.overview(current_app, "30", org_id=org_id)
    spans = [(b["start"], b["end"]) for b in week["buckets"]][-DAYS:]
    from app import plugins

    counted = plugins.counted_surveys()  # not the analyses an add-on module imports

    def opened_between(start, end):
        return db.session.scalar(db.select(db.func.count(Survey.id)).where(
            Survey.opened_at >= start, Survey.opened_at < end, *counted, *_org_scope(org_id))) or 0

    opened = [opened_between(s, e) for s, e in spans]
    hours, quarters = hourly(now, org_id)
    # the same day a week ago until the same time, to compare today with (the view "Heute" of the desk display)
    then = now - timedelta(days=7)
    midnight = local_to_utc(to_local(then).date(), clock(0))
    last_week = {"done": db.session.scalar(db.select(db.func.count(Response.id)).where(*_done(db, org_id, midnight, then)))
                 or 0, "opened": opened_between(midnight, then)}
    return {**payload([b["done"] for b in week["buckets"]], [to_local(s).date().isoformat() for s, _ in spans], opened,
                      hours, quarters, week["active_now"], to_local(now).strftime("%Y-%m-%dT%H:%M:%S")),
            "last_week": last_week}


def figures(org_id=None):
    """The answer, computed at most once a minute (KEPT_SECONDS) whoever asks; org_id: of one organisation (kept per
    organisation)."""
    if org_id is not None:
        per_org = current_app.extensions.setdefault("monitoring_feed_orgs", {})
        kept = per_org.get(org_id)
        if kept is None or time.monotonic() - kept[0] > KEPT_SECONDS:
            kept = per_org[org_id] = (time.monotonic(), _figures(org_id))
        return kept[1]
    kept = current_app.extensions.get("monitoring_feed")
    if kept is None or time.monotonic() - kept[0] > KEPT_SECONDS:
        kept = current_app.extensions["monitoring_feed"] = (time.monotonic(), _figures())
    return kept[1]


# ---- the picture ----------------------------------------------------------------------------------------------------
def services():
    """The state of the services from the status page, asked from inside: {"services": [...]}, None when it cannot be
    asked (no address or token, no answer within STATUS_SECONDS, no JSON)."""
    base = (current_app.config.get("STATUS_INTERNAL_URL") or current_app.config.get("STATUS_URL") or "").rstrip("/")
    wanted = current_app.config.get("STATUS_JSON_TOKEN") or ""
    if not base or len(wanted) < MIN_TOKEN:
        return None
    request = urllib.request.Request(f"{base}/status/{wanted}.json", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=STATUS_SECONDS) as answer:  # noqa: S310 - a fixed address of the configuration
            body = json.loads(answer.read(64 * 1024).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) and isinstance(body.get("services"), list) else None


def services_kept():
    """services(), asked at most once a minute whoever asks (the picture and /api/v1/monitoring)."""
    kept = current_app.extensions.get("monitoring_services")
    if kept is None or time.monotonic() - kept[0] > KEPT_SECONDS:
        kept = current_app.extensions["monitoring_services"] = (time.monotonic(), services())
    return kept[1]


def api_answer(org_id=None):
    """The answer of /api/v1/monitoring (app/api/monitoring_page.py): the feed (of the platform, or with org_id of one
    organisation) and the state of the services in one document, "services": [{"key", "state": "ok" | "down" |
    "none"}] in the order of the status page (the same for everyone, as on the public status page), or null while the
    status page cannot be asked."""
    status = services_kept()
    found = None if status is None else [{"key": str(s.get("key", "")), "state": s.get("state", "none")}
                                         for s in status["services"] if isinstance(s, dict)]
    return {**figures(org_id), "services": found}
