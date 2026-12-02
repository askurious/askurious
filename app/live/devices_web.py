"""The device of a live vote in the request: its mark in the session and in the cookie. What is kept per device:
app/live/devices.py."""
from flask import abort, g, request, session

from app import browser_receipts
from app.extensions import db
from app.live import devices
from app.models import BrowserReceipt, utcnow


def _device(survey):
    """The device id an answer names (form field "device", else the session's), as kept with the participation:
    hashed with the vote, so the same phone carries a different value in every live vote; None without one. The
    form field counts only with the server's signature (or as the session's own id): an id a script makes up is
    no new device (BIZ-02)."""
    import hashlib

    raw = request.form.get("device", "") if request.method == "POST" else ""
    if devices.DEVICE_RE.fullmatch(raw) and (devices.signed(raw) or raw == session.get("live-device")):
        session["live-device"] = raw  # localStorage recovery also restores Q&A state for subsequent GETs
    else:
        raw = str(session.get("live-device") or "")
    if not devices.DEVICE_RE.fullmatch(raw):
        return None
    return hashlib.sha256(f"{survey.uid}:{raw}".encode()).hexdigest()[:32]


def marker(survey, st, lock=False):
    token = _device(survey)
    if not token:
        if request.method == "POST":
            abort(400)
        return None
    key = (survey.id, st["run"]["id"])
    cached = g.get("live_receipt")
    if cached and cached[0] == key and (cached[2] or not lock):
        return cached[1]
    scope = "live:" + str(st["run"]["id"])
    if lock:
        known = db.session.get(BrowserReceipt, (survey.id, scope, browser_receipts.digest(token)))
        if known is None:
            # a device id this run has not seen: a new row only within the limit of new devices per sender and run,
            # so a script that names a new id with every request cannot fill the table (audit 2026-10-15, NB-7)
            from app import limits

            if not limits.allow_live_run("device", survey, st["run"]["id"]):
                abort(429)
        row = browser_receipts.receipt(survey, scope, token, lock=True)
        if not row.data:
            # Import legacy cookie state once during the transition; all subsequent reads use the server.
            prefix = f"{survey.id}:{st['run']['id']}"
            row.data = {"votes": session.get("live-votes:" + prefix) or [],
                        "asked": session.get("live-asked:" + prefix) or 0,
                        "unclear": session.get("live-unclear:" + prefix) or {},
                        "sent": session.get("live-sent:" + prefix) or {},
                        "reaction": session.get(f"live-react:{survey.id}") or 0}
    else:
        row = db.session.get(BrowserReceipt, (survey.id, scope, browser_receipts.digest(token)))
        if row is None or row.expires_at <= utcnow():
            return None
    g.live_receipt = (key, row, lock)
    return row


def read(survey, st, name, default=None):
    row = marker(survey, st)
    return (row.data or {}).get(name, default) if row is not None else default


def write(survey, st, name, value):
    row = marker(survey, st, lock=True)
    row.data = {**(row.data or {}), name: value}
