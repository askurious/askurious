"""What the database keeps in step by itself: hosts of new rows, floors of deleted ids, values kept once,
free survey codes, revisions of participations; and the last small tables.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app import queue_origin
from app.extensions import db
from app.models import base
from app.models.base import utcnow
from app.models.fieldwork import Board, Quota, QuotaCell
from app.models.platform import DiaryInvite, Enrolment, IdFloor, SurveyLabel
from app.models.questionnaire import Block, Item, _random_id
from app.models.records import OnceValue
from app.models.surveys import Response, Survey, WorkGroup
from app.models.users import User


def _created_host():
    """The domain a new account or survey is made under: the brand's (BRANDS, SITE_BRAND; app/brand.py) or, in a
    request to the main name, PUBLIC_BASE_URL's. None outside a request without SITE_BRAND (a script, a test)."""
    from flask import current_app, has_app_context, has_request_context

    from app import brand
    from config import url_host

    if not has_app_context():
        return None
    found = brand.domain()
    if found:
        return found
    return (url_host(current_app.config["PUBLIC_BASE_URL"]) or None) if has_request_context() else None


def _remember_host(mapper, connection, target):
    if target.created_host is None:
        target.created_host = _created_host()


# Tables whose floor is kept on SQLite only: a participation is deleted on the participants' side too (declined),
# whose database role has no right on id_floor, and the sequences of PostgreSQL never go back anyway
_FLOOR_ON_SQLITE_ONLY = {"response", "enrolment"}


def _raise_floor(connection, name, highest):
    """Lift the floor of table `name` to `highest` (never lower it)."""
    floors = IdFloor.__table__
    # marked for the recorder of the participants' SQL (tests/helpers/participant_sql.py): never sent on PostgreSQL
    only = {"sqlite_only": name in _FLOOR_ON_SQLITE_ONLY}
    floor = connection.scalar(db.select(floors.c.highest).where(floors.c.name == name).execution_options(**only))
    if floor is None:
        connection.execute(floors.insert().values(name=name, highest=highest).execution_options(**only))
    elif floor < highest:
        connection.execute(floors.update().where(floors.c.name == name).values(highest=highest).execution_options(**only))


def keep_floor_before_bulk_delete(model, *where):
    """Before a DELETE in one SQL statement (past the mapper events, which `_keep_ids_apart` listens to): lift the floor
    to the highest id the statement deletes, in the same transaction (audit 2026-10-21, B1)."""
    table = model.__table__
    connection = db.session.connection()
    if table.name in _FLOOR_ON_SQLITE_ONLY and connection.dialect.name != "sqlite":
        return
    highest = connection.scalar(db.select(db.func.max(table.c.id)).where(*where))
    if highest:
        _raise_floor(connection, table.name, highest)


def _keep_ids_apart(model):
    from sqlalchemy import event

    table, floors = model.__table__, IdFloor.__table__

    @event.listens_for(model, "after_delete")
    def _remember(mapper, connection, target):
        if table.name in _FLOOR_ON_SQLITE_ONLY and connection.dialect.name != "sqlite":
            return
        _raise_floor(connection, table.name, target.id)

    @event.listens_for(model, "before_insert")
    def _above_floor(mapper, connection, target):
        if target.id is not None or connection.dialect.name != "sqlite":
            return  # sequences of other databases never go back
        def above():
            floor = connection.scalar(db.select(floors.c.highest).where(floors.c.name == table.name)
                                      .execution_options(sqlite_only=True)) or 0
            highest = connection.scalar(db.select(db.func.max(table.c.id)).execution_options(sqlite_only=True)) or 0
            return floor, floor < highest

        floor, by_itself = above()
        if by_itself:
            return  # the database counts on above the floor by itself
        # An id of our own: take the write lock first (a write that changes nothing, as quotas.recount does), so that
        # two processes inserting at the same moment do not both take floor + 1; then read again, as the other one may
        # have stored its row meanwhile (participations are stored by many at once; audit 2026-10-21, B1)
        connection.execute(floors.update().where(floors.c.name == table.name).values(highest=floors.c.highest)
                           .execution_options(sqlite_only=True))
        floor, by_itself = above()
        if by_itself:
            return
        given = connection.info.setdefault("ids_given", {})  # several new rows in one flush
        target.id = given[table.name] = max(floor, given.get(table.name, 0)) + 1


# Quotas too: calculations and ends in the flow name them by id (undo can put such an element back after its
# quota was deleted), and participations keep their place by the id of the cell. Groups: a research project
# (AInstein) names a group it is shared with by id; dashboards: undo puts a deleted one back under its id
# (code review 2026-10-07, K1/E9). Participations: paper sheets, seal chains, saved states, the pseudonyms of the
# construct pool and older exports name them by id; SQLite gave the id of a deleted last one to a new participation
# in another survey (audit 2026-10-21, B1). Their bulk deletes call keep_floor_before_bulk_delete. The persons of a
# diary study: a used invitation code names its person by id, and SQLite gave the id of a deleted last person to the
# next one, whom the old code then connected (audit 2026-10-23, S-01)
for _model in (Survey, Block, Item, Quota, QuotaCell, WorkGroup, Board, Response, Enrolment):
    _keep_ids_apart(_model)


def _detach_invites():
    from sqlalchemy import event

    @event.listens_for(Enrolment, "before_delete")
    def _let_go(_mapper, connection, person):
        """A person who goes lets go of the invitation code they joined with, in the same transaction: the code never
        names anyone again, so no release can connect another person with it (audit 2026-10-23, S-01)."""
        connection.execute(DiaryInvite.__table__.update().where(DiaryInvite.__table__.c.enrolment_id == person.id)
                           .values(enrolment_id=None, released_at=None))


_detach_invites()

def _remember_hosts():
    from sqlalchemy import event

    for model in (User, Survey):
        event.listen(model, "before_insert", _remember_host)


_remember_hosts()


def once_hash(value):
    """How a value of a stored URL parameter stands in OnceValue (app/panel/entry.py, migration 0011)."""
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _once_rows(response):
    """{(name, hash)} a participation holds in OnceValue: the strings among the parameters of a real one."""
    if response.source != "real" or response.is_preview:
        return set()
    return {(name, once_hash(value)) for name, value in (response.params or {}).items()
            if isinstance(value, str) and value and len(name) <= 41}


def _keep_once_values():
    """OnceValue follows Response.params, whichever way a participation is stored, changed or deleted through the
    session. Deletions and changes past the session (retention.purge and anonymise, lifecycle.delete) remove the
    rows themselves."""
    from sqlalchemy import event, inspect

    table = OnceValue.__table__

    @event.listens_for(Response, "after_insert")
    def _inserted(mapper, connection, target):
        rows = _once_rows(target)
        if rows:
            connection.execute(table.insert(), [{"survey_id": target.survey_id, "response_id": target.id, "name": name,
                                                 "value_hash": h, "once": False} for name, h in sorted(rows)])

    @event.listens_for(Response, "after_update")
    def _updated(mapper, connection, target):
        state = inspect(target)
        if not any(state.attrs[key].history.has_changes() for key in ("params", "source", "is_preview")):
            return
        wanted = _once_rows(target)
        have = {(name, h): rid for rid, name, h in connection.execute(
            db.select(table.c.id, table.c.name, table.c.value_hash).where(table.c.response_id == target.id))}
        gone = [rid for key, rid in have.items() if key not in wanted]
        if gone:
            connection.execute(table.delete().where(table.c.id.in_(gone)))
        new = sorted(wanted - set(have))
        if new:
            connection.execute(table.insert(), [{"survey_id": target.survey_id, "response_id": target.id, "name": name,
                                                 "value_hash": h, "once": False} for name, h in new])

    @event.listens_for(Response, "after_delete")
    def _deleted(mapper, connection, target):
        loaded = inspect(target).dict
        if "params" in loaded and not loaded["params"]:
            return  # nothing of it is there
        connection.execute(table.delete().where(table.c.response_id == target.id))


_keep_once_values()


def _free_survey_codes():
    """A new survey's code is one that is neither another survey's code nor a label taken already (SurveyLabel):
    links.resolve reads labels first, so a code like "survey" that someone had chosen as a label led to the other
    survey (audit 2026-10-12, T-11). Drawn here, before the insert, unless the code was set already."""
    from sqlalchemy import event

    @event.listens_for(Survey, "before_insert")
    def _draw(mapper, connection, target):
        if target.code:
            return
        code = base.new_code()
        for _ in range(20):
            taken = connection.execute(db.select(SurveyLabel.label).where(SurveyLabel.label == code)).first() \
                or connection.execute(db.select(Survey.id).where(Survey.code == code)).first()
            if not taken:
                break
            code = base.new_code()
        target.code = code


_free_survey_codes()


class BrowserReceipt(db.Model):
    """Short-lived server state for anonymous actions; never a participation or an answer pool."""
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(index=True)



class ResponsePoolRevision(db.Model):
    """Monotone revisions per data pool, including deleted participations (SP13 PF-3)."""
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(10), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    nonce: Mapped[str] = mapped_column(String(32), default="", server_default="")


class ResponseRevision(db.Model):
    """Revisions per data pool in SHARDS rows, one chosen by the participation's id (app/data_revision.py): two
    participants who save at the same moment count in different rows and do not wait for each other. Before, every
    saved page also wrote the survey's row and one row per pool, and on PostgreSQL all saves of a survey ran one
    after the other (audit 2026-10-15, T05-N-1). No foreign key: the rows of a deleted survey go with the hourly
    sweep (data_revision.sweep). response_pool_revision and survey.data_rev are no longer counted."""
    survey_id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(10), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), primary_key=True)
    shard: Mapped[int] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    nonce: Mapped[str] = mapped_column(String(32), default="", server_default="")


from sqlalchemy import event as _schema_event


@_schema_event.listens_for(db.metadata, "after_create")
def _revision_triggers(metadata, connection, **kwargs):
    from app.data_revision import install

    created = {table.name for table in kwargs.get("tables", ())}
    if {"survey", "response", "response_revision"} <= created:
        install(connection)
    if "response" in created:
        from app import participant_erase

        participant_erase.install(connection)  # the deletion with a proof (migration 0123)
    if {"background_job", "mail_outbox", "participant_cleanup"} <= created:
        queue_origin.install(connection)  # who wrote a row of a queue (migration 0141)


class TranscribeCancel(db.Model):
    """A transcription job to cancel, written by the participants' side when a deletion takes answers with an
    interview recording along (app/transcribe_jobs.py, cancel_records). The participants' containers reach neither the
    transcription service nor the researchers' container any more (audit 2026-10-22, E-01, stage 2b); the housekeeping hands
    the rows on (drain_cancels) and deletes them. Only the job's number and the service it runs on, nothing about the
    person; a random key, so the table needs no sequence."""

    __tablename__ = "whisper_cancel"  # the name of the table from before the rename (2026-12), no migration

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_random_id)
    job_id: Mapped[str] = mapped_column(String(32))
    service: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class ParticipantCleanup(db.Model):
    """A step a deletion on the participants' side leaves for the housekeeping (app/participant_cleanup.py): under
    their own database role the participants' containers write neither a survey's coding guide, nor the analyses of
    interview transcripts, nor the field packs of an interview guide. kind: "coding" (payload: digests of the anchor
    examples to empty), "transcripts" (ids of the interviews that went), "offline" (participation id of a field pack
    place whose interview is deleted before its sync). No answer, no text of a person; the housekeeping removes the
    row once the step is done. A random key, so the table needs no sequence; no foreign key (rows of a survey that
    went are dropped unread)."""

    __tablename__ = "participant_cleanup"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_random_id)
    kind: Mapped[str] = mapped_column(String(20))
    survey_id: Mapped[int] = mapped_column(index=True)
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    # the database role that wrote the row: CURRENT_USER, a default migration 0141 gives on PostgreSQL alone (the ORM
    # does not know it, so it neither sets nor reads it back); app/queue_origin.py
    origin: Mapped[str | None] = mapped_column(String(63))
