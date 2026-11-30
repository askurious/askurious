"""Paper questionnaires, values given only once, erasures and the seal chains.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import utcnow


class PaperRun(db.Model):
    """A print run of a paper questionnaire (app/paper.py): a number of sheets in one language, each with its own
    random sheet number and its own drawn layout. `plans`: {plan key: the positions of every box and writing field
    per page of a sheet (app/paper_pdf.py)}; sheets with the same layout share a plan."""

    __tablename__ = "paper_run"
    # no foreign keys in the three paper tables, like group_join_link: their rows go in code with the survey
    # (paper.delete_survey)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    language: Mapped[str] = mapped_column(String(8), default="de")
    qversion: Mapped[int] = mapped_column(default=1)
    count: Mapped[int] = mapped_column(default=0)
    plans: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column()  # no foreign key: the account may go, the run stays
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PaperSheet(db.Model):
    """One printed sheet of a print run. `key`: the random number printed on every page (40 bits, readable as
    7K3Q-9F2M); it says nothing about the person. `state`: printed | scanned (pages under way) | review | done
    (taken over: `response_id`) | declined (no consent: never stored) | erased (deleted on request before or after it
    was taken over) | discarded (thrown away by the researchers). `values`: what the review set by hand {field
    index: "x" ticked | "o" empty | text typed}; `erase_hash`: the hash of the deletion code on the slip."""

    __tablename__ = "paper_sheet"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(index=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    key: Mapped[int] = mapped_column(BigInteger, unique=True)
    number: Mapped[int] = mapped_column(default=1)  # 1..count within its run
    layout: Mapped[dict | None] = mapped_column(JSON)
    plan: Mapped[str] = mapped_column(String(16), default="")
    pages: Mapped[int] = mapped_column(default=1)
    state: Mapped[str] = mapped_column(String(10), default="printed")
    values: Mapped[dict | None] = mapped_column(JSON)
    erase_hash: Mapped[str | None] = mapped_column(String(64))
    # the participation id the sheet becomes (drawn at printing, so the deletion code on its slip can be printed)
    pid: Mapped[str | None] = mapped_column(String(40))
    response_id: Mapped[int | None] = mapped_column()  # no foreign key: a deleted participation leaves the number
    checked_by: Mapped[int | None] = mapped_column()
    checked_at: Mapped[datetime | None]
    done_at: Mapped[datetime | None]
    destroy: Mapped[bool] = mapped_column(default=False)  # deleted on request: the paper is still to be destroyed

    # a deletion code typed on the privacy page that fits no participation is looked up here (paper.erase_unscanned);
    # a partial index like ix_response_erase_hash (audit 2026-10-10, P-S10)
    __table_args__ = (Index("ix_paper_sheet_erase_hash", "erase_hash", sqlite_where=text("erase_hash IS NOT NULL"),
                            postgresql_where=text("erase_hash IS NOT NULL")),)


class PaperPage(db.Model):
    """One scanned page: the file (instance/paper-scans/<survey uid>/<name>), which sheet and page it is, and what
    was read from it (`reading`: {"H": the page's transform, "f": {field index: share of ink}}). A page whose code
    could not be read has no sheet (`sheet_id` None) and goes after a week."""

    __tablename__ = "paper_page"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    sheet_id: Mapped[int | None] = mapped_column(index=True)
    page: Mapped[int] = mapped_column(default=0)
    filename: Mapped[str] = mapped_column(String(80), default="")
    state: Mapped[str] = mapped_column(String(10), default="new")  # new | read | unreadable | foreign | double
    reading: Mapped[dict | None] = mapped_column(JSON)
    uploaded_by: Mapped[int | None] = mapped_column()
    uploaded_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class OnceValue(db.Model):
    """A value of a URL parameter stored with a real participation, as its SHA-256 (app/panel/entry.py): whether a value
    of a once-only parameter (a panel ID) took part already is one look in the index, not a search through the
    parameters of every participation within the write lock (audit 2026-10-06, P5). Kept in step with
    Response.params by mapper events (_keep_once_values); every value is there, not only those of once-only parameters, so a
    parameter made once-only later still finds the participations before. `once`: claimed as once-only when the
    participation was stored; the UNIQUE index over these keeps two first pages with the same ID sent at the same
    moment from both staying (it took the place of an advisory lock, audit 2026-10-05, T-11)."""

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"))
    response_id: Mapped[int] = mapped_column(ForeignKey("response.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(41))
    value_hash: Mapped[str] = mapped_column(String(64))
    once: Mapped[bool] = mapped_column(default=False, server_default="0")

    __table_args__ = (Index("ix_once_value_lookup", "survey_id", "name", "value_hash"),
                      Index("ix_once_value_claim", "survey_id", "name", "value_hash", unique=True,
                            sqlite_where=text("once"), postgresql_where=text("once")))


class Erasure(db.Model):
    """Participations and entries of the separated section that were deleted because someone asked for it, as
    bare numbers per day and way: "self" (the person, in the browser that took part or with the deletion code)
    or "request" (the researchers, for a person who wrote to them). No id, no time of day, nothing of what was
    deleted: the row says that data left the survey, so that researchers replace files they downloaded before,
    and it cannot tell whose data it was (app/erasure.py)."""

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    day: Mapped[str] = mapped_column(String(10))  # local date, YYYY-MM-DD
    way: Mapped[str] = mapped_column(String(10))
    responses: Mapped[int] = mapped_column(default=0)
    contacts: Mapped[int] = mapped_column(default=0)


class BoardEraseFloor(db.Model):
    """After a participation was deleted, the dashboard links (/d/...) show a new state only once the data pool holds
    this many participations (erasure._remove: the count then plus MIN_CELL), so the before and after of the
    deleted person's answers is never published (TN-30). A table of its own, not survey.data_pool: the participants'
    side deletes too (deletion code, diary app) and may not write the survey's settings (access audit 2026-11-11,
    B2 stage 2). Only ever raised; a number, nothing of whom it was. No foreign key, like sem_version: the row goes in
    code with the survey (lifecycle.delete)."""

    survey_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    public_after: Mapped[int] = mapped_column(default=0, server_default="0")


class SealEntry(db.Model):
    """One entry of a survey's seal chain (app/seal.py): a case sealed when it ended, amended, deleted, or all cases
    deleted at once. Rows are only ever added; none is changed except that the salt and the participation's id go
    with the participation (neither is part of the hash). Kept by the survey's uid, not its id: the chain outlives
    the survey, as the deletion records do the participations."""
    __tablename__ = "seal_entry"
    __table_args__ = (db.UniqueConstraint("survey_uid", "seq", name="uq_seal_entry_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_uid: Mapped[str] = mapped_column(String(16), index=True)
    seq: Mapped[int] = mapped_column()  # 1, 2, … per survey
    # enabled | sealed | amended | deleted | purged | closed | prereg | fieldstarted | fieldclosed
    kind: Mapped[str] = mapped_column(String(20))
    ref: Mapped[int | None] = mapped_column()  # the case (seq of its entry "sealed") an amendment or a deletion is about
    status: Mapped[str | None] = mapped_column(String(10))  # the case's status (Response.status)
    content: Mapped[str | None] = mapped_column(String(64))  # SHA-256 of salt and the case's stored data
    salt: Mapped[str | None] = mapped_column(String(32))  # random; emptied when the case is deleted
    response_id: Mapped[int | None] = mapped_column(index=True)  # emptied when the case is deleted
    # a short code ("erasure_self", "retention", …) or, for a deletion by the platform, "platform: " and its reason
    # in a few words (app/platform_erase.py); part of the hash like every field
    reason: Mapped[str | None] = mapped_column(String(200))
    at: Mapped[str] = mapped_column(String(32))  # UTC, ISO 8601, as it goes into the hash
    prev: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
    # what the content hash covers (seal.record): empty = 1 (answers, status, language, end, version), 2 = also the
    # values handed back by external sections and web services (audit 2026-10-10, L-15); not part of the hash
    rec: Mapped[int | None] = mapped_column()


class SealChain(db.Model):
    """A survey that has a seal chain: its number (the first part of a check code), uid and title. Written with the
    first entry and kept when the survey is deleted, so that /verify/<code> still finds the chain and shows that the
    survey went and why (audit 2026-10-10, L-1). No foreign key, like the entries."""
    __tablename__ = "seal_chain"

    survey_uid: Mapped[str] = mapped_column(String(16), primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(300))


class SealAnchor(db.Model):
    """A timestamp of a seal chain (app/seal.py): the DFN (RFC 3161) signed that the chain of survey_uid up to entry
    seq, whose hash is digest, existed at time. `path`: empty if the token stamps digest itself; else the steps from
    digest to the root of the Merkle tree of a round that the token stamps (seal.anchor_round, SEAL_MERKLE)."""
    __tablename__ = "seal_anchor"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_uid: Mapped[str] = mapped_column(String(16), index=True)
    seq: Mapped[int] = mapped_column()
    digest: Mapped[str] = mapped_column(String(64))
    tsa: Mapped[str] = mapped_column(String(200))
    token: Mapped[bytes] = mapped_column(db.LargeBinary)
    time: Mapped[datetime] = mapped_column()  # the time the token states (UTC)
    path: Mapped[list | None] = mapped_column(JSON, nullable=True)  # seal_verify.MERKLE_RULE


class SealStatus(db.Model):
    """The last check of a survey's seal chain against the participations stored now (app/seal.py, check_quick): run
    every hour in the background, at "Jetzt prüfen" and for /verify/. Shown on the tab "Export" and on /verify/ so
    that a case removed past the app shows without anyone pressing a button (siegelkette-konzept.md, E1, E2).
    `problems`: [[kind, value], …] (missing, changed, unsealed, chain), at most PROBLEMS_KEPT; `notified`: a hash of
    the problems the researchers were told of, so that each break is told once."""
    __tablename__ = "seal_status"

    survey_uid: Mapped[str] = mapped_column(String(16), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(default=utcnow)
    chain_ok: Mapped[bool] = mapped_column(default=True)
    data_ok: Mapped[bool] = mapped_column(default=True)
    present: Mapped[int] = mapped_column(default=0)  # cases stored now that match their hash
    missing: Mapped[int] = mapped_column(default=0)  # cases gone without a deletion record
    changed: Mapped[int] = mapped_column(default=0)  # cases whose data changed past the app
    unsealed: Mapped[int] = mapped_column(default=0)  # participations that ended without an entry
    problems: Mapped[list | None] = mapped_column(JSON)
    notified: Mapped[str | None] = mapped_column(String(64))
    # what the survey looked like at the last check (seal.fingerprint) and when the hourly round last looked at it:
    # an unchanged survey is not read again every hour (audit 2026-10-10, S6/P5)
    fingerprint: Mapped[str | None] = mapped_column(String(100))
    looked_at: Mapped[datetime | None]
