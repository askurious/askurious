"""How often the AI agents' tools are called (MCP round 2, E8): one row per local day and tool with the calls, those
refused (a check of the tool said no: role, scope, a wrong value, a limit) and those that failed (an error of the
server). Nothing else: no account, no token, no survey, no arguments, no answer; who called what stays in the access
log (Administration > Protokoll) as before. Administration > KI-Nutzung shows the sums of the chosen period
(ai_stats.report), so the admins see which tools are used, which are refused often and which fail. Rows go after
KEEP_DAYS (housekeeping, sweep).
"""
from contextlib import nullcontext
from datetime import timedelta

from flask import current_app
from sqlalchemy.dialects import postgresql, sqlite

from app.extensions import db
from app.timeutil import local_today

KEEP_DAYS = 400  # the longest period of the page (12 months) and a little more
OUTCOMES = ("calls", "refused", "failed")


def _table():
    """The table of app.models.ToolUse, by its name: importing app.models would pull this module into the large import
    cycle of the app (tests/platform/test_import_cycles.py), as lifecycle, ai_stats and mcp import it."""
    return db.metadata.tables["tool_use"]


def count(tool, outcome="calls", now=None):
    """One more call of `tool` today; outcome "refused" or "failed" counts it there as well. In the transaction of
    the call (its caller commits). Never raises: the count must not cost an agent its answer."""
    t = _table()
    plus = {"calls": 1, "refused": int(outcome == "refused"), "failed": int(outcome == "failed")}
    try:
        con = db.session.connection()
        # as researcher_activity.count: a savepoint on PostgreSQL, none on SQLite
        with nullcontext() if con.dialect.name == "sqlite" else con.begin_nested():
            insert = (postgresql if con.dialect.name == "postgresql" else sqlite).insert(t)
            con.execute(insert.values(day=local_today(now).isoformat(), tool=str(tool)[:60], **plus).on_conflict_do_update(
                index_elements=["day", "tool"], set_={k: t.c[k] + v for k, v in plus.items()}))
    except Exception as e:  # noqa: BLE001 - see the docstring
        current_app.logger.warning("Tool use not counted: %s", type(e).__name__)


def report(start, end):
    """The tools called from the local day of `start` to that of `end` (naive UTC), most called first:
    [{"tool", "calls", "refused", "failed"}] and the sums under "total"."""
    first, last = local_today(start).isoformat(), local_today(end).isoformat()
    col = _table().c
    rows = db.session.execute(
        db.select(col.tool, db.func.sum(col.calls), db.func.sum(col.refused), db.func.sum(col.failed))
        .where(col.day >= first, col.day <= last).group_by(col.tool)).all()
    tools = sorted(({"tool": tool, "calls": int(c or 0), "refused": int(r or 0), "failed": int(f or 0)}
                    for tool, c, r, f in rows), key=lambda x: (-x["calls"], x["tool"]))
    return {"tools": tools, "total": {k: sum(x[k] for x in tools) for k in OUTCOMES}}


def sweep(now):
    """Remove the days older than KEEP_DAYS (housekeeping)."""
    oldest = (local_today(now) - timedelta(days=KEEP_DAYS)).isoformat()
    t = _table()
    gone = db.session.execute(db.delete(t).where(t.c.day < oldest)).rowcount
    if gone:
        db.session.commit()  # commit: job
    return gone
