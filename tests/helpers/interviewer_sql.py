"""What the interviewers' side does in the database: a recorder of the SQL statements of the pages a link opens.

The interviewers' containers (SIDE=interviewer, app/hosts.py) may run under a role of their own with only the rights
in app/interviewer_grants.py. This recorder sees every statement sent while a request to one of their pages
(hosts.link_endpoint) is answered, and in the thread of a transcription such a page started (transcribe-…), and turns it
into (table, privilege) pairs as tests/helpers/participant_sql.py does for the participants' side.

Most tests open these pages signed in as a researcher, which the interviewers' side never sees (it takes no sign-in,
app/auth.py). Their statements count as well, so that the list is checked against every test of such a page; only the
tables a signed-in account alone touches (ACCOUNT: its session, its organisations and groups, its rights to
experimental features, its undo steps, the access log) are left out for them.

Two uses: tests/conftest.py checks the tests of tests/interview against the list (`violations`), and
INTERVIEWER_SQL_RECORD=<file> writes every pair seen with the endpoints that needed it (to measure the list anew).
"""
import threading

from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.helpers import participant_sql

# what only a request with a researcher's sign-in touches on these pages (measured 2026-12-01 over all tests)
ACCOUNT = {"login_session", "user_login", "organisation", "organisation_member", "workgroup", "workgroup_member",
           "experiment_grant", "feedback", "access_log", "edit_step", "ai_access", "board", "participant_cleanup"}
# written on SQLite only (the floor of deleted ids, app/models/events.py); PostgreSQL's sequences never go back
SQLITE_ONLY = {"id_floor"}

_lock = threading.Lock()
state = {"on": False, "seen": {}}


def _where():
    """(endpoint or thread, signed in) of a statement that counts, else None."""
    from flask import has_request_context, request

    if not has_request_context():
        name = threading.current_thread().name
        return (name.split("-")[0], False) if name.startswith("transcribe") else None
    from app import hosts

    endpoint = request.endpoint
    if endpoint is None or not hosts.link_endpoint(endpoint):
        return None
    from flask.globals import request_ctx

    session = getattr(request_ctx, "session", None)  # as it is: asking flask.session here would open it too early
    try:
        signed_in = bool(session is not None and session.get("_user_id"))
    except Exception:  # noqa: BLE001 - a session that cannot be read is no sign-in
        signed_in = False
    return endpoint, signed_in


def pairs(statement, compiled=None):
    from app.interviewer_grants import columns

    found = set()
    for table, privilege in participant_sql.pairs(statement, compiled, columns):
        # here a participation is deleted with DELETE itself, not through the participants' function
        found.add((table, "DELETE" if privilege == participant_sql.ERASE else privilege))
    return found


@event.listens_for(Engine, "before_cursor_execute")
def _record(_conn, _cursor, statement, _parameters, context, _executemany):
    if not state["on"]:
        return
    try:
        where = _where()
    except RuntimeError:
        return
    if where is None:
        return
    if getattr(context, "execution_options", {}).get("sqlite_only"):
        return
    endpoint, signed_in = where
    for table, privilege in pairs(statement, getattr(context, "compiled", None)):
        if table in SQLITE_ONLY or (signed_in and table in ACCOUNT):
            continue
        with _lock:
            state["seen"].setdefault((table, privilege), set()).add(endpoint)


def start():
    with _lock:
        state["seen"] = {}
        state["on"] = True


def stop():
    with _lock:
        state["on"] = False
        return dict(state["seen"])


def violations(seen):
    """The pairs outside app/interviewer_grants.py, each with the endpoints that needed it."""
    from app.interviewer_grants import allowed, columns

    def ok(table, privilege):
        for verb in ("SELECT", "UPDATE"):
            if privilege.startswith(verb + ":"):
                return privilege[len(verb) + 1:] in (columns(table, verb) or ())
        return privilege in allowed(table)

    return {pair: sorted(where) for pair, where in seen.items() if not ok(*pair)}


write = participant_sql.write
