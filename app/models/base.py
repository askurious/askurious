"""What every model module shares: the clock, the participation counts of a request, codes and ids of
surveys and participations, the keys of accounts.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
import re
import secrets
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def counted_once(key, count):
    """A count of participations, counted once per request: a page asked Survey.tally, completed_count and
    export.median_seconds two or three times each (the tabs, the page, the footer; audit 2026-10-06, P8). Every
    write of the session (a flush, an UPDATE or DELETE past it, a rollback) forgets what was counted, so a count
    after a completion in the same request is counted afresh (lifecycle.maybe_close). Outside a request: counted
    every time."""
    from flask import g, has_request_context

    if not has_request_context():
        return count()
    memo = g.setdefault("_counted", {})
    if key not in memo:
        memo[key] = count()
    return memo[key]


def _forget_counts(*_args):
    from flask import g, has_app_context

    if has_app_context():
        g.pop("_counted", None)


def _forget_counts_on_write(state):
    if not state.is_select:
        _forget_counts()


def _watch_counts():
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    event.listen(Session, "after_flush", _forget_counts)
    event.listen(Session, "after_rollback", _forget_counts)
    event.listen(Session, "after_soft_rollback", _forget_counts)
    event.listen(Session, "do_orm_execute", _forget_counts_on_write)


_watch_counts()


# Survey codes: no characters that are easily confused (0/o, 1/l/i); lower case, so case never matters
CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
CODE_LENGTH = 6


def random_code():
    """A random survey code with at least one letter (so it never looks like a number)."""
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if not code.isdigit():
            return code


def new_code():
    return random_code()  # tests replace this with sequential codes ("1", "2", ...): asked as base.new_code()


PID_LENGTH = 20


def new_pid(survey_code):
    """Participant ID for {{pid}}: <survey code>-<20 random characters> (same alphabet as the codes)."""
    return f"{survey_code}-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(PID_LENGTH))


def display_seed(response):
    """Seed of the random displays per participant (sides of "Zuordnung", order of the conjoint options, the
    crowd's sample): the pid, known before the first save, so the first page and the export agree. Participations
    whose layout was drawn before that (no "seed" mark) keep their id, as they were shown (review 2026-10-15, F1)."""
    pid = getattr(response, "pid", None)
    if pid and ((getattr(response, "layout", None) or {}).get("seed") == "pid"):
        return pid
    return getattr(response, "id", None)


# A person is known by a key, stored in the columns named "orcid": the ORCID iD, or for an account without
# ORCID (sign-in with e-mail and password, app/passwords.py) an internal key. Where the account behind an
# author entry was deleted, the entry keeps the name under a key no account can ever have (app/accounts.py).
ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]\Z")
FORMER_PREFIX = "x-"
LOCAL_PREFIX = "q-"


def is_orcid(key):
    return bool(key) and ORCID_RE.match(key) is not None


def local_key():
    """The key of an account without ORCID: never an ORCID iD, and not guessable, so nobody adds accounts to
    a survey by counting through keys. 18 characters."""
    return LOCAL_PREFIX + "".join(secrets.choice(CODE_ALPHABET) for _ in range(16))


def former_key():
    """A key for the author entry of a deleted account: never an ORCID iD, never guessable, 18 characters."""
    return FORMER_PREFIX + "".join(secrets.choice(CODE_ALPHABET) for _ in range(16))


def _default_mode():
    """Light or dark for a new account: the standard of the brand it is made under (app/brand.py)."""
    from app import brand

    return brand.default_mode()
