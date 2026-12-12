"""Notifications of programs about events of a survey ("Webhooks"; api-konzept.md E10, Ralf 2026-12-02).

The admins of a survey name an address of their program and the events it wants (EVENTS). When one happens, the
platform sends a POST without content beyond the event: {"event", "survey_id", "occurred_at", "delivery"}; the program
then fetches what it needs through /api/v1 with a token of its own. Each notification is signed with HMAC-SHA256 over
"<timestamp>.<body>" with a key shown once when the webhook is made (header "Askurious-Signature: t=…,v1=…"); the
program checks it and refuses old timestamps.

The participants' side only leaves the event for the container "jobs" (background_jobs, kind "webhook", one open job
per survey and event: a burst of completions becomes one notification) and reads nothing of the table webhook; the job
hands one job per address on (kind "webhook_send"), which is tried again on failure. The address is checked against
private networks and this server's own names at every call, as for web services (app/webservice.py: https only, port
443, no address inside). Without the container (tests, a development server) nothing is sent.
"""
import hashlib
import hmac
import json
import secrets
import time

from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import Survey, Webhook, utcnow

KIND, SEND = "webhook", "webhook_send"
MAX_PER_SURVEY = 5
TIMEOUT = 10
TOLERANCE = 300  # seconds a program should accept between the timestamp of a signature and its own clock


def events():
    return {"response.completed": de_en("Teilnahme abgeschlossen", "participation completed"),
            "survey.closed": de_en("Datenerhebung beendet (auch: Stichprobe oder Quoten erfüllt)",
                                   "fieldwork ended (also: sample or quotas reached)"),
            "transcript.done": de_en("Transkript fertig", "transcript ready"),
            "quota.full": de_en("Teilquote voll (eine Zelle einer Quote hat ihr Soll erreicht)",
                                "sub-quota full (a cell of a quota has reached its target)"),
            "comment.new": de_en("Neuer Kommentar in der Vorschau", "new comment in the preview"),
            "report.ready": de_en("Ergebnisbericht fertig (als Auftrag berechnet)",
                                  "results report ready (computed as a job)")}


# an event added later is only appended: the webhooks made before keep the names they chose (API concept E5)
EVENTS = ("response.completed", "survey.closed", "transcript.done", "quota.full", "comment.new", "report.ready")
# the requests whose job makes the results report (report_jobs.run tells "report.ready" when one is done)
REPORT_ENDPOINTS = ("data_access.api_report", "surveys.export_results_pdf")


class Refused(Exception):
    """The webhook cannot be made as asked; the text says why."""


def listing(survey):
    return list(db.session.scalars(db.select(Webhook).where(Webhook.survey_id == survey.id).order_by(Webhook.id)))


def make(survey, user, url, wanted):
    """A new webhook of the survey: (row, key shown once). Part of the caller's transaction. Raises Refused."""
    from app import secrets_box, webservice

    url = (url or "").strip()[:500]
    problem = webservice.url_error(url) or (None if url else de_en("Bitte eine Adresse angeben.", "Please give an address."))
    if problem is None:
        from urllib.parse import urlsplit

        if (urlsplit(url).hostname or "").lower().rstrip(".") in webservice.own_hosts():
            problem = de_en("keine Adresse dieses Servers.", "not an address of this server.")
    if problem:
        raise Refused(de_en("Adresse: {p}", "Address: {p}", p=problem))
    chosen = [e for e in EVENTS if e in set(wanted or ())]
    if not chosen:
        raise Refused(de_en("Bitte mindestens ein Ereignis wählen.", "Please choose at least one event."))
    if len(listing(survey)) >= MAX_PER_SURVEY:
        raise Refused(de_en("Mehr als {n} Webhooks je Befragung sind nicht möglich.",
                            "More than {n} webhooks per survey are not possible.", n=MAX_PER_SURVEY))
    key = "whsec_" + secrets.token_urlsafe(32)
    row = Webhook(survey_id=survey.id, created_by_id=user.id, url=url, secret=secrets_box.encrypt(key), events=chosen,
                  created_at=utcnow())
    db.session.add(row)
    survey.webhooks_on = True
    return row, key


def remove(survey, row):
    """Part of the caller's transaction."""
    db.session.delete(row)
    db.session.flush()
    survey.webhooks_on = bool(listing(survey))


def fire(survey, event):
    """Something happened: leave it for the container "jobs" (nothing is sent within this request). Reads only the
    survey's mark, not the table webhook (the participants' side)."""
    from app import background_jobs

    if not getattr(survey, "webhooks_on", False) or event not in EVENTS:
        return
    background_jobs.enqueue(KIND, survey_id=survey.id, ref=event, inline=False)


def fire_by_id(survey_id, event):
    """fire() for a survey named by its number (a job that holds no row of it)."""
    survey = db.session.get(Survey, survey_id) if survey_id is not None else None
    if survey is not None:
        fire(survey, event)


def sign(key, body, stamp=None):
    """The header "Askurious-Signature" of a body (bytes)."""
    stamp = int(stamp if stamp is not None else time.time())
    mac = hmac.new(key.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={mac}"


def _spread(job):
    """Kind "webhook": one job per address of the survey that wants the event."""
    from app import background_jobs

    for row in db.session.scalars(db.select(Webhook).where(Webhook.survey_id == job.survey_id, Webhook.active.is_(True))):
        if job.ref in (row.events or []):
            background_jobs.enqueue(SEND, survey_id=job.survey_id, ref=f"{row.id}:{job.ref}", inline=False)


def body_of(survey_id, event, delivery):
    return json.dumps({"event": event, "survey_id": survey_id, "occurred_at": utcnow().isoformat() + "Z",
                       "delivery": delivery}, separators=(",", ":")).encode()


def _send(job):
    """Kind "webhook_send": the POST to one address; a failure raises, so the job is tried again."""
    from app import secrets_box, webservice

    hook_id, _, event = job.ref.partition(":")
    row = db.session.get(Webhook, int(hook_id)) if is_whole(hook_id) else None
    if row is None or not row.active or row.survey_id != job.survey_id or db.session.get(Survey, row.survey_id) is None:
        return
    if event not in EVENTS or event not in (row.events or []):  # only an event the address asked for
        return
    body = body_of(row.survey_id, event, f"{job.id or 0}-{secrets.token_hex(4)}")
    key = secrets_box.decrypt(row.secret)
    headers = {"Content-Type": "application/json", "User-Agent": "Askurious-Webhook/1", "Askurious-Event": event,
               "Askurious-Signature": sign(key, body)}
    try:
        status, _answer = webservice.fetch("POST", row.url, body, headers, timeout=TIMEOUT)
        error = None if 200 <= status < 300 else f"HTTP {status}"
    except Exception as e:  # noqa: BLE001  Blocked, Unreachable, OSError: noted and tried again
        error = type(e).__name__
    row.last_at, row.last_status = utcnow(), error or "ok"
    row.failures = 0 if error is None else (row.failures or 0) + 1
    db.session.commit()  # commit: job
    if error:
        raise RuntimeError(error)


from app import background_jobs  # noqa: E402  (the kinds register themselves when the module is loaded)

background_jobs.register(KIND, _spread, quick=True, outside=True)  # an ended participation
background_jobs.register(SEND, _send, attempts=5, waits=(60, 300, 1800, 7200), quick=True)
