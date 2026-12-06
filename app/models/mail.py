"""Invitation lists of surveys and the queue of mails of a series (app/survey_invites.py, app/mailqueue.py).

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import utcnow


class SurveyInvite(db.Model):
    """An address on the invitation list of a survey (app/survey_invites.py, mailversand-konzept.md M6, M7; mail on
    only). The participation never stores the token: the row only knows "open, started, done" (no time, no
    participation), so reminders reach only those who have not taken part, and the answers stay without a link to
    the address. Opting out empties the address and keeps a salted hash, so the address is not added again. The rows
    go with the survey, by hand ("Adressliste löschen"), and with the period "Kennungen und Kontaktdaten" of the
    survey (retention.anonymise). No foreign keys, like participant_handover."""

    __tablename__ = "survey_invite"
    # one row per address and survey: two uploads at the same moment cannot add it twice (audit 2026-10-09b, E1)
    __table_args__ = (Index("uq_survey_invite_survey_email", "survey_id", "email_hash", unique=True),)
    OPEN, STARTED, DONE, OPTOUT = "open", "started", "done", "optout"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    email: Mapped[str] = mapped_column(String(254), default="")
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    lang: Mapped[str] = mapped_column(String(10), default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(10), default=OPEN)
    sends: Mapped[int] = mapped_column(default=0)  # mails that went out: invitation and reminders
    last_sent_at: Mapped[datetime | None]
    failed: Mapped[bool] = mapped_column(default=False)  # the mail server refused the last mail several times
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # "started"/"done" noted by the participation, taken into status once a day (survey_invites.apply_states)
    pending_status: Mapped[str | None] = mapped_column(String(10))


class MailOutbox(db.Model):
    """Mails waiting to go out (app/mailqueue.py): those of a series, sent at MAIL_PER_MINUTE, and single ones
    (mail.send, kind "notice"), which go first. Once sent, a row keeps only
    who queued it and when it went (address and text are emptied) for a day, for the limit per account; after
    MAX_ATTEMPTS refusals of the mail itself it goes (a mail server that cannot be reached counts for none)."""

    __tablename__ = "mail_outbox"
    # at most one waiting mail per list entry: invitation or reminder, never both or twice (audit 2026-10-09b, E1)
    __table_args__ = (Index("uq_mail_outbox_waiting_invite", "invite_id", unique=True,
                            sqlite_where=text("sent_at IS NULL AND invite_id IS NOT NULL"),
                            postgresql_where=text("sent_at IS NULL AND invite_id IS NOT NULL")),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int | None] = mapped_column(index=True)
    invite_id: Mapped[int | None] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(10), default="invite")  # invite | reminder | links | reset | notice
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    reply_to: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    claimed_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    sender_id: Mapped[int | None] = mapped_column(index=True)  # the account that queued it (MAIL_PER_ACCOUNT_DAY)
    sent_at: Mapped[datetime | None]
    # the database role that wrote the row: CURRENT_USER, a default migration 0141 gives on PostgreSQL alone (the ORM
    # does not know it, so it neither sets nor reads it back); app/queue_origin.py
    origin: Mapped[str | None] = mapped_column(String(63))
