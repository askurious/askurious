"""Replay-safe live device state, isolated by survey/run and expiring after seven days.

The device id of a phone is issued by the server (issue): a random part and its HMAC with the server's key. It is
kept in the signed session cookie and, for a phone that loses its cookie, in localStorage (live.js); an id the
phone sends in the form is only taken when its signature fits. A script can no longer name a new device with every
request: each one needs a page of the server first (audit 2026-10-18, BIZ-02). Votes and Q&A upvotes stay once per
device and are limited per sender's network and question (allow_sender, counted by the database for all processes).
"""
import base64
import hashlib
import hmac
import re
import secrets

from flask import current_app

from app.extensions import db


DEVICE_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")


RANDOM_CHARS, SIGNATURE_CHARS = 24, 22  # 18 random bytes and 16 bytes of the HMAC, Base64 for addresses
SENDER_WINDOW = 3600  # seconds: a vote is over within this; rate_hit keeps its rows at least as long


def _mac(rand):
    secret = str(current_app.config.get("SECRET_KEY") or "").encode()
    digest = hmac.new(secret, f"live-device|{rand}".encode(), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def issue():
    """A new device id: random, signed by the server (BIZ-02)."""
    rand = secrets.token_urlsafe(18)
    return rand + _mac(rand)


def signed(raw):
    """True if `raw` is a device id this server issued."""
    raw = str(raw or "")
    if len(raw) != RANDOM_CHARS + SIGNATURE_CHARS:
        return False
    return hmac.compare_digest(raw[RANDOM_CHARS:], _mac(raw[:RANDOM_CHARS]))


def allow_sender(survey, st, what):
    """One more device votes on `what` (a question, a page of a block, a question of the Q&A) from this sender's
    network in the current run: False once LIVE_SENDER_QUESTION_VOTES devices did (0 = no limit). Counted in rate_hit
    for all processes; the network is never stored, only a keyed digest of it (limits._shared_key). Counted within
    the request's own transaction (the device receipt of the request holds the write lock already), so the row goes
    with the vote: a vote refused later counts nothing."""
    import time

    from app import limits
    from app.models import RateHit

    limit = int(current_app.config.get("LIVE_SENDER_QUESTION_VOTES", 300) or 0)
    network = limits._network()
    if not limit or network is None:
        return True
    # the network, and for IPv6 its /48 as well with LIVE_SENDER_WIDE_FACTOR times the limit: one /48 is 65 536
    # networks /64, and each had the whole limit (business logic audit 2026-11-11, BIZ-02)
    counts = [("live_sender", network, limit)]
    wide, factor = limits._network_wide(), int(current_app.config.get("LIVE_SENDER_WIDE_FACTOR", 4) or 0)
    if wide is not None and factor > 0:
        counts.append(("live_sender48", wide, limit * factor))
    now = time.time()
    keys = []
    for kind, net, most in counts:
        key = limits._shared_key(kind, survey.id, st["run"]["id"], what, net)
        if db.session.get_bind().dialect.name == "postgresql":  # one count at a time per key, until the vote is stored
            lock = int.from_bytes(hashlib.sha256(f"rate_hit:{kind}:{key}".encode()).digest()[:8], "big", signed=True)
            db.session.execute(db.text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
        hits = db.session.scalar(db.select(db.func.count(RateHit.id)).where(
            RateHit.kind == kind, RateHit.key == key, RateHit.at > now - SENDER_WINDOW))
        if hits >= most:
            limits._note_refused(kind)
            return False
        keys.append((kind, key))
    for kind, key in keys:
        db.session.add(RateHit(kind=kind, key=key, at=now))
    return True
