"""The request's side of diary access: opening a personal link and the person it names."""
from datetime import datetime, timedelta

from flask import session

from app.diary import access
from app.extensions import db
from app.models import BrowserReceipt, Enrolment, utcnow


def open_link(survey, response, token):
    from app.browser_receipts import digest

    person = db.session.get(Enrolment, response.enrolment_id)
    person = access.lock_person(person) if person else None
    if not access.allowed(survey, person, response):
        return False
    grant = db.session.get(BrowserReceipt, (survey.id, access.scope(person), digest(token)))
    now = utcnow()
    data = grant.data if grant is not None and isinstance(grant.data, dict) else {}
    if grant is None or grant.expires_at <= now or data.get("response") != response.id             or data.get("revision") != access.revision(person):
        return False
    if not _may_open(survey, grant, data, now):
        return False
    if not data.get("opened"):
        grant.data = {**data, "opened": now.replace(microsecond=0).isoformat()}
    session[access.session_key(survey)] = {"person": person.id, "response": response.id, "grant": grant.key,
                                  "revision": access.revision(person), "until": grant.expires_at.isoformat()}
    return True


def _may_open(survey, grant, data, now):
    """A link not opened yet, or opened before in this browser, or by another one less than REOPEN_SECONDS ago: the
    address of an entry no longer works in any number of browsers for twelve hours (Abgleich 2026-10-15, KR-12). The
    app reloads it in the same WebView (same session cookie) after the system ended it, which still works."""
    opened = data.get("opened")
    if not opened:
        return True
    known = session.get(access.session_key(survey))
    if isinstance(known, dict) and known.get("grant") == grant.key:
        return True
    try:
        return now - datetime.fromisoformat(opened) <= timedelta(seconds=access.REOPEN_SECONDS)
    except (TypeError, ValueError):
        return False


def current(survey, response):
    person = db.session.get(Enrolment, response.enrolment_id)
    person = access.lock_person(person) if person else None
    known = session.get(access.session_key(survey))
    if person is None or not isinstance(known, dict) or known.get("person") != person.id \
            or known.get("response") != response.id or known.get("revision") != access.revision(person):
        return False
    try:
        if datetime.fromisoformat(known.get("until", "")) <= utcnow():
            return False
    except (TypeError, ValueError):
        return False
    db.session.refresh(response)
    return access.allowed(survey, person, response)
