"""Who wrote a row of a queue (background_job, mail_outbox, participant_cleanup), and what that allows.

The containers of the participants and of the interviewers write into these queues under database roles of their
own (app/participant_grants.py, app/interviewer_grants.py), and the containers jobs and housekeeping carry the rows
out with the researchers' role, its keys and the mail server. So a row may not be trusted for more than its writer
could do itself. Each row notes the role that wrote it (column origin, default CURRENT_USER, migration 0141); those
roles may write every column but this one. A row written by another role than the one carrying it out is foreign:

- background_job: only the kinds registered with outside=True (app/background_jobs.py: a message to Slack, the
  events of webhooks, the seal of a survey); any other kind ends as failed without running.
- mail_outbox: only single mails (kind "notice"), and at most FOREIGN_MAILS_PER_HOUR an hour per role; others go.
- participant_cleanup: the steps check themselves what they touch (app/participant_cleanup.py).

An empty origin (rows from before, SQLite, a database without the default) and the own role count as the own side.
"""
from sqlalchemy import text

from app.extensions import db

FOREIGN_MAILS_PER_HOUR = 60
_OWN = {}


def install(connection):
    """The default of the column on PostgreSQL (migration 0141; a database made with create_all, models/events.py)."""
    if connection.dialect.name != "postgresql":
        return
    for table in ("background_job", "mail_outbox", "participant_cleanup"):
        connection.execute(text(f"ALTER TABLE {table} ALTER COLUMN origin SET DEFAULT CURRENT_USER"))


def own_role():
    """The database role of this process, or None (not PostgreSQL)."""
    engine = db.engine
    if engine.dialect.name != "postgresql":
        return None
    if engine.url not in _OWN:
        with engine.connect() as connection:
            _OWN[engine.url] = connection.execute(text("SELECT current_user")).scalar()
    return _OWN[engine.url]


def foreign(origin):
    """Whether a row with this origin was written by another role than this process's own."""
    if not origin:
        return False
    own = own_role()
    return own is not None and origin != own
