"""The diary API for the Android app (askurious-android) and the participant pages around it (app/diary/base.py,
concepts/experiencesampling.md 7.5). On the participants' address (hosts.BLUEPRINT_SIDES).

No account: joining returns a random secret, the app keeps it and sends it as a bearer token; the row keeps only its
hash (Enrolment.secret_hash). The app sends no id of the device, and it clears the WebView's cookies before every
entry, so two studies on one phone cannot be linked.

    GET  /api/diary/v1/join/<code>   what the join screen shows (title, period, modules); "rejoin": true for a
                                     personal code that connects its participation again
    POST /api/diary/v1/enrol         {"code", "lang"} -> {"secret", "url"}: a new person; url opens the entry part.
                                     With a used personal code that may connect again (diary.rejoin):
                                     {"secret", "url", "rejoined": true, "status"}, the same person with a new secret
                                     (the earlier phone's no longer works), url only while the entry part is open
    POST /api/diary/v1/study         {"tz", "lang", "quiet"} -> the study (status, period, modules, seed, quiet hours);
                                     also notes the time zone and the quiet hours
    POST /api/diary/v1/entry         {"module", "due", "notified", "tz", "uuid"} -> {"url"}: a short-lived address of
                                     one entry
    POST /api/diary/v1/leave         no more prompts; the answers stay unless the person deletes them
    POST /api/diary/v1/erase         deletes all answers of the person and the person (as their deletion code does)
    POST /api/diary/v1/offline/<m>   the page of module m to keep on the phone ({"offline", "html", "version"})
    POST /api/diary/v1/offline       an entry answered without a connection, sent later (form fields, times, "uuid")

"uuid" (optional, 36 characters): the app's random id of one answer. The server keeps it (unique per person); the
same uuid again gets the answer of the first time and stores nothing (audit 2026-10-11, M5). Apps without it work
as before.

    GET  /j/<code>                   the join link behind the QR code: opens the app (App Link), else this page
    GET  /s/<uid>/e/<token>          the address of an entry (ENTRY_SECONDS): the WebView continues on /s/<uid>

A test join code (diary.test_code) makes a test person (source "test") who may also join a draft. Answers:
401 an unknown secret (the study or the person was deleted), 429 too many wrong secrets or codes from this address or
too many entries of this person in a short time (the app keeps the study then and tries later; a valid secret or code
is never refused by the count of wrong ones, audit 2026-10-11, M4), 409 not possible now ("closed", "ended", "done",
"daily_limit": the daily limit of a self-started module, the app does not try again; "used": a personal code
someone joined with, which may not connect again now), 410 a prompt past its time,
400 a body that is no JSON object.
"""
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import jsonify

from app import secrets_box
from app.diary import access as diary_access
from app.diary import base as diary
from app.extensions import db
from app.models import Enrolment, Response, Survey, new_pid, utcnow

API = "/api/diary/v1"
PURPOSE = "diary-entry"  # the box of the entry addresses (secrets_box.seal)
ENTRY_SECONDS = 12 * 3600  # an entry address opens the entry within this time, again only in the browser that opened
# it first (the app's WebView after the system ended it; diary_access.REOPEN_SECONDS, Abgleich 2026-10-15, KR-12)
LATE_SECONDS = 5 * 60  # a prompt "due" this far in the future is still taken (clocks differ)


def _hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def _refuse(error, status):
    out = jsonify(error=error)
    out.status_code = status
    out.headers["Cache-Control"] = "no-store"
    if status == 401:
        out.headers["WWW-Authenticate"] = "Bearer"
    return out


def _ok(**values):
    out = jsonify(**values)
    out.headers["Cache-Control"] = "no-store"
    return out


def _lang(survey, wanted):
    if wanted in (survey.languages or []):
        return wanted
    if wanted == "de" and "de-du" in (survey.languages or []):
        return "de-du"
    return survey.default_language


def _wrong_code(why=None):
    """A code that leads nowhere: 404, counted against this address; past CODE_LIMIT 429. A valid code is never
    refused by this count (audit 2026-10-11, M4). why="limit": the study had too many wrong test or invitation codes
    (diary.by_code): 429, as for a sender over its limit (the app says "try again later")."""
    from app import limits

    if why == "limit" or not limits.allow_code_try(count=False):
        return _refuse("limit", 429)
    limits.allow_code_try()
    return _refuse("unknown", 404)


def _rejoin(survey, code):
    """A phone connects again to the participation its personal code joined (diary.rejoin; Philipp, 2026-10-13): the
    person gets a new secret, the earlier phone's no longer works, and everything the person did stays. "rejoined"
    tells the app not to begin anew; the address of the entry part only while it is not completed."""
    person = diary.rejoin(survey, code)
    if person is None:  # another phone used the release at the same moment
        return _refuse("used", 409)
    secret = secrets.token_urlsafe(32)

    if diary_access.lock_person(person) is None or person.status == Enrolment.LEFT:
        return _refuse("used", 409)
    diary_access.revoke(person)
    person.secret_hash = _hash(secret)
    person.settings = {**(person.settings or {}), "rejoined_at": utcnow().replace(microsecond=0).isoformat()}
    status = diary.refresh(survey, person)
    first = diary.entry_part(person)
    url = None
    if status == Enrolment.PENDING and (first is None or first.status != Response.COMPLETED):
        response = first if first is not None and first.status == Response.ACTIVE else \
            _new_entry(survey, person, diary.ENTRY)
        url = _entry_url(survey, response) if response is not None else None
    db.session.commit()
    return _ok(secret=secret, url=url, rejoined=True, status=status)


def _tz(name):
    return name if isinstance(name, str) and diary.zone(name).key == name else "Europe/Berlin"


def _again(survey, person, uid, part, due):
    """After a write refused by a unique key: what the other request stored. The same answer (uuid): its address;
    the same prompt: its address while it is open, else "done"."""
    db.session.expire_all()
    known = _by_uuid(person, uid)
    if known is None and due is not None:
        known = db.session.scalar(db.select(Response).filter_by(enrolment_id=person.id, part=part, due_at=due))
    if known is None or (uid is None and known.status != Response.ACTIVE):
        return _refuse("done", 409)
    url = _entry_url(survey, known)
    db.session.commit()
    return _ok(url=url)


def _check_module(survey, person, status, part, data, at, entries=None):
    """May this person begin an entry of module `part` at `at` (naive UTC; the time the person answered, for an
    entry sent later from the phone)? A refusal, or {"occasion", "same"}: the occasion of the new entry, and an
    entry already made for the same prompt (or None). An optional supplied history is for bulk callers;
    app requests use targeted queries under the admission lock."""
    m = diary.module(survey, part)
    if m is None:
        return _refuse("unknown", 404)
    if status == Enrolment.PAUSED:
        return _refuse("paused", 409)
    if status not in (Enrolment.ACTIVE, "finished") or (survey.status == Survey.DRAFT and person.source != "test"):
        return _refuse("ended", 409)
    trigger = (m.get("trigger") or {}).get("t")
    due, same = _millis(data.get("due")), None
    if due is not None:  # to the minute before every check: one prompt is one entry (audit 2026-10-11, M2)
        due = due.replace(second=0)
    started = diary.self_start(m)
    # a prompt belongs to the day it was due on, not to the day of the answer: the prompt of 23:30 on the last day
    # answered at 00:10 is still in the period (review 2026-10-15, G5)
    today = diary.prompt_day(person, due) if trigger != "self" and due is not None else diary.local_date(person, at)
    day = diary.day_index(person, today)
    if not diary.active_on(m, day) or (person.last_day and today > person.last_day):
        return _refuse("ended", 409)
    if trigger == "self":
        due = None
        # "0 = ohne Grenze" still has a ceiling (audit 2026-10-11, N5)
        limit = int((started or {}).get("max_per_day") or 0) or SELF_CEILING
        if _today_count(person, part, today, entries) >= limit:
            return _refuse("daily_limit", 409)  # not 429: the app does not try again (audit 2026-10-11, M4)
    else:
        # a time of the person's schedule, to the minute: the app cannot make entries of its own (review 2026-10-11, B2)
        if due is None or due > at + timedelta(seconds=LATE_SECONDS) or not diary.is_prompt(survey, person, part, due):
            return _refuse("unknown", 400)
        # over after its expiry, or without one at the end of its day, online as offline (review 2026-10-15, G4)
        if at > diary.prompt_over(m, due, today, diary.zone_on(person, today)):
            return _refuse("expired", 410)
        same = _same_prompt(part, due, entries, person=person)
    occasion = {"day": day, "due": due.isoformat() if due else None, "notified": _iso(_millis(data.get("notified"))),
                "tz": person.tz, "trigger": trigger if trigger in diary.TRIGGERS else "fixed"}  # random too (D-13)
    if data.get("reminded") is True and trigger != "self":  # opened from the reminder (diary.reminder_of)
        occasion["reminded"] = True
    return {"occasion": occasion, "same": same, "due": due, "module": m}


SELF_CEILING = 50  # entries a day of a self-started module whose limit is "0 = ohne Grenze" (the form's highest)


OFFLINE_DAYS = 7  # an entry answered without a connection is taken within this time


def _millis(value):
    """A time the app sends as epoch milliseconds, as naive UTC like the database; None for anything else."""
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).replace(tzinfo=None, microsecond=0)
    except (OverflowError, OSError, ValueError):
        return None


def _iso(value):
    return value.isoformat() if value else None


def _person_may_send(person):
    """The brake per person on /entry and /offline (limits.allow_diary_person): a phone in a loop, or a script with
    the person's key, cannot keep the server busy (audit 2026-10-11, H2). 429 like the other rate limits; the app
    tries again later."""
    from app import limits

    return limits.allow_diary_person(person.pid)


def _person_may_sync(person):
    """The brake per person on the other requests with the person's key: /study, /offline/<module>, /leave, /erase
    (limits.allow_diary_sync; security audit 2026-10-13, AN-2, TN-11). /offline/<module> draws the whole participant
    page, /study reads all entries of the person; the app asks them now and then, a script in a loop no longer
    keeps the participants' processes busy. 429: the app tries again later."""
    from app import limits

    return limits.allow_diary_sync(person.pid)


def _may_answer(survey, person):
    """Whether the person may still answer modules now, as _check_module asks before an entry (security audit
    2026-10-13, AN-6): active (or finished, for entries sent later), not in a draft unless a test person, and the study
    not closed. A person who left, ended or has not finished the entry part gets no page to keep."""
    status = diary.refresh(survey, person)
    if status not in (Enrolment.ACTIVE, "finished") or survey.status == Survey.CLOSED:
        return False
    return not (survey.status == Survey.DRAFT and person.source != "test")


def _lock_entries(person):
    """Serialise admission, daily counting and insertion until the request commits or rolls back.

    PostgreSQL locks the person's row, including against leave/erase updates. SQLite's harmless
    write takes its database write lock before any entries are read. Refresh the person after waiting;
    another request may have changed their status in the meantime. No schema or new retention data.
    """
    with db.session.no_autoflush:
        if db.engine.dialect.name == "sqlite":
            db.session.execute(db.delete(Enrolment).where(db.false()))
        locked = db.session.scalar(db.select(Enrolment).where(Enrolment.id == person.id)
                                   .with_for_update().execution_options(populate_existing=True))
        return locked is not None


def _today_count(person, part, today, entries=None):
    """The reports this person started themselves (no prompt) of module `part` on their local today and sent off; the
    answered prompts do not count (a module is either timed or started on an event, diary.self_start). A report counts
    only once it is no longer open (completed, or kept for review): opening one and leaving it does not use up the
    limit, so another app that opens the entry screen again and again cannot spend it (Abgleich 2026-10-15, T07-N-1);
    a new start continues the open one instead (_open_report)."""
    return diary.self_started(person, part, today, entries)


def _open_report(person, part, today):
    """The report of `part` this person started themselves today and has not sent off yet, or None: a new start opens
    it again instead of a new empty entry (Abgleich 2026-10-15, T07-N-1)."""
    rows = db.session.execute(diary.self_reports(person, part, today, [Response.id, Response.started_at],
                                            Response.status == Response.ACTIVE)).all()
    ids = [i for i, at in rows if diary.local_date(person, diary.virtual(person, at)) == today]
    return db.session.get(Response, max(ids)) if ids else None


UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _uuid(data):
    """The app's id of an answer (M5): a UUID text of 36 characters, else None (an older app, or something else)."""
    value = data.get("uuid")
    return value.lower() if isinstance(value, str) and UUID_RE.match(value) else None


def _by_uuid(person, uid):
    return db.session.scalar(db.select(Response).filter_by(enrolment_id=person.id, uuid=uid)) if uid else None


def _same_identity(response, data):
    due = _millis(data.get("due"))
    due = due.replace(second=0) if due is not None else None
    return (response.occasion or {}).get("part") == data.get("module") and response.due_at == due


def _same_prompt(part, due, entries=None, person=None):
    key = due.isoformat()
    if entries is None:
        return db.session.scalar(db.select(Response).where(
            Response.enrolment_id == person.id, diary.part_filter(part),
            db.or_(Response.due_at == due, db.and_(Response.due_at.is_(None),
                                                  Response.occasion["due"].as_string() == key)))
            .order_by(Response.id.desc()).limit(1))
    return next((r for r in entries
                 if (r.occasion or {}).get("part") == part and (r.occasion or {}).get("due") == key), None)


def _new_entry(survey, person, part, occasion=None, entries=None, uid=None, rng=None):
    """A stored participation of one part, laid out with the blocks of that part only (runtime.build_layout).
    entries: optional history for bulk callers; otherwise count the part in SQL. uid: the app's answer id. None
    when a unique key refuses it: another request stored the same prompt (person, part, due) or the same answer
    (uuid) at the same moment (audit 2026-10-11, M2, M5); the request's transaction is rolled back then (no
    savepoint: SQLite's driver would commit an outermost one), and the caller reads what the other one stored."""
    from sqlalchemy.exc import IntegrityError

    from app import runtime

    n = (db.session.scalar(db.select(db.func.count(Response.id)).where(
        Response.enrolment_id == person.id, diary.part_filter(part))) if entries is None else
        sum(1 for r in entries if (r.occasion or {}).get("part") == part)) + 1
    now = utcnow()
    occasion = {"part": part, "n": n, **(occasion or {"tz": person.tz})}
    due = datetime.fromisoformat(occasion["due"]) if occasion.get("due") else None
    response = Response(survey_id=survey.id, language=person.language, answers={}, qversion=survey.qversion,
                        pid=new_pid(survey.code), started_at=now, last_active_at=now, status=Response.ACTIVE,
                        position=0, source=person.source, is_preview=False, enrolment_id=person.id,
                        occasion=occasion, due_at=due, uuid=uid)
    runtime.ensure_layout(survey, response, rng)
    db.session.add(response)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return None
    return response


def _entry_url(survey, response):
    from app import hosts, secrets_box

    stamp = int(utcnow().replace(tzinfo=timezone.utc).timestamp())
    # AES-SIV is deterministic. Random JSON whitespace supplies 128 nonce bits while preserving
    # the existing two-field payload understood by older participant containers during rolling deploys.
    padding = "".join("\t" if byte & (1 << bit) else " " for byte in secrets.token_bytes(16) for bit in range(8))
    token = secrets_box.seal(PURPOSE, (json.dumps([response.pid, stamp], separators=(",", ":")) + padding).encode(),
                             secrets_box.PARTICIPANT)

    diary_access.issue(survey, response, token)
    return hosts.url_for("diary_api.open_entry", uid=survey.code, token=token, _external=True)


def participate_lang(survey):
    from app import participate_web

    return participate_web._pick_language(survey)


def entry_response(uid, token):
    """(survey, response) of an entry address (/s/<uid>/e/<token>) still within ENTRY_SECONDS, or (survey, None);
    (None, None) when `uid` is no diary study. Any survey state: a test person opens a draft (the caller decides)."""
    survey = db.session.scalar(db.select(Survey).filter_by(code=(uid or "").lower()))
    if not diary.is_diary(survey):
        return None, None
    raw = secrets_box.unseal(PURPOSE, token, secrets_box.PARTICIPANT) if len(token) < 400 else None
    try:
        pid, stamp = json.loads(raw) if raw else (None, 0)
    except (ValueError, TypeError):
        pid, stamp = None, 0
    fresh = utcnow().replace(tzinfo=timezone.utc).timestamp() - int(stamp or 0) <= ENTRY_SECONDS
    response = db.session.scalar(db.select(Response).filter_by(pid=pid, survey_id=survey.id)) if pid and fresh else None
    return survey, response


def enrol(survey, secret, source, lang, tz, fast=False):
    """A new person of the study (the app's "join"); `fast`: a study day in ten minutes, from now (diary.virtual).
    The caller commits."""
    person = Enrolment(survey_id=survey.id, secret_hash=_hash(secret), pid=new_pid(survey.code), source=source,
                       status=Enrolment.PENDING, language=lang, tz=tz, created_at=utcnow())
    if fast:
        person.settings = {"clock": {"t0": utcnow().replace(microsecond=0).isoformat(), "factor": diary.FAST_FACTOR}}
    db.session.add(person)
    return person


def synced(person, lang=None):
    """The app fetched the study now, in `lang` when it says one. The caller commits."""
    if lang:
        person.language = lang
    person.last_sync_at = utcnow()


def offline_page_fetched(person):
    """When the phone last fetched the offline page: an answer sent later cannot have begun before it (audit
    2026-10-11, M1). The caller commits."""
    person.settings = {**(person.settings or {}), "offline_at": utcnow().replace(microsecond=0).isoformat()}


def adopt(report, uid):
    """An open report becomes the entry the phone sends under its own id. The caller commits."""
    report.uuid = uid


def leave(person):
    """A person who leaves without entries: its access ends and its row goes. The caller commits."""

    diary_access.revoke(person)
    db.session.delete(person)
