"""Quotas, dashboards, model versions, live sessions, the AI chat element and shared dashboards.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import date, datetime

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import utcnow
from app.models.surveys import Survey
from app.shared_tokens import SharedLinkToken


class Quota(db.Model):
    """A quota: a named set of cells, calculated at one place in the flow (node "quota", app/flow.py). A person
    gets a place in the first cell whose conditions all hold (or, with pick "least", in the least-filled of
    those that hold), or none if there is no room (app/quotas.py)."""

    HARD, SOFT = "hard", "soft"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40))  # export columns quota_<code>, quota_<code>_res
    name: Mapped[str] = mapped_column(String(200), default="")
    # hard: reserved and completed places never exceed the target. soft: people are let in until the target is
    # reached by completed participations; those inside may finish, at most `tolerance` above the target
    mode: Mapped[str] = mapped_column(String(10), default=HARD)
    tolerance: Mapped[int] = mapped_column(default=10)
    tolerance_pct: Mapped[bool] = mapped_column(default=True)  # the tolerance is a percentage of each target
    # nobody's cell: always "continue" now; "end" only in surveys started with a "Quotenprüfung" (app/quotas.py)
    no_cell: Mapped[str] = mapped_column(String(10), default="continue")
    # a reserved place is given back after this many minutes without a page being sent (app/quotas.py; 15 for new
    # quotas = quotas.DEFAULT_HOLD since the audit 2026-10-18, BIZ-06)
    hold_minutes: Mapped[int] = mapped_column(default=15)
    # when a participation counts: "complete" = when it is completed (until then its place is only reserved).
    # "check" (at once and for good, whatever happens afterwards) only in surveys started with a "Quotenprüfung"
    count_at: Mapped[str] = mapped_column(String(10), default="complete")
    # several cells fit a person: "first" = the first one in the quota's order, "least" = the least-filled one
    pick: Mapped[str] = mapped_column(String(10), default="first")
    position: Mapped[int] = mapped_column(default=0)

    survey: Mapped[Survey] = relationship(back_populates="quotas")
    cells: Mapped[list["QuotaCell"]] = relationship(
        back_populates="quota", cascade="all, delete-orphan", order_by="(QuotaCell.position, QuotaCell.id)")


class QuotaCell(db.Model):
    """One cell of a quota: conditions that must all hold (as in the flow: {"item", "op", "value"}), a target,
    and the counters. The counters only change through single UPDATE statements (app/quotas.py), so two
    people who arrive at the same moment never share the last place."""

    __tablename__ = "quota_cell"

    id: Mapped[int] = mapped_column(primary_key=True)
    quota_id: Mapped[int] = mapped_column(ForeignKey("quota.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200), default="")
    conds: Mapped[list | None] = mapped_column(JSON)
    target: Mapped[int] = mapped_column(default=0)
    closed: Mapped[bool] = mapped_column(default=False)  # closed by hand: nobody gets in, whatever the count
    running: Mapped[int] = mapped_column(default=0)   # reserved places of participations still under way
    done: Mapped[int] = mapped_column(default=0)      # completed participations
    refused: Mapped[int] = mapped_column(default=0)   # turned away because the cell was full
    over: Mapped[int] = mapped_column(default=0)      # of `done`: completed without a reserved place
    freed: Mapped[int] = mapped_column(default=0, server_default="0")  # completed, marked by quality assurance, place given back
    position: Mapped[int] = mapped_column(default=0)

    quota: Mapped[Quota] = relationship(back_populates="cells")


class QuotaShare(SharedLinkToken, db.Model):
    """A link that shows the state of the quotas without signing in, read-only, e.g. for a panel provider
    (app/quota_views.py). It names no person; it can be revoked and may run out. `param`/`value`: only the
    participations that came with this value of a stored URL parameter are counted (the provider's own)."""

    __tablename__ = "quota_share"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column("token", String(64), unique=True)
    token_box: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(100), default="")
    param: Mapped[str] = mapped_column(String(41), default="")
    value: Mapped[str] = mapped_column(String(100), default="")
    show_conds: Mapped[bool] = mapped_column(default=True)
    expires_at: Mapped[datetime | None]
    revoked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Board(db.Model):
    """A dashboard of a survey (app/boards/): tiles that show the results of single questions, the state of
    quotas and figures of the fieldwork, in the look of the survey. `tiles`: [{"key": "item:<id>" |
    "quota:<id>" | "field:<name>", "view", "w" (width in twelfths), "x" (column it begins in, 0 = automatic), "pct", "n", "by" (the question it is split by), "title"}] in the order they are shown.
    `settings`: free for later options (the old "future" is gone, boards.settle_future)."""

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    tiles: Mapped[list | None] = mapped_column(JSON)
    settings: Mapped[dict | None] = mapped_column(JSON)
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    survey: Mapped["Survey"] = relationship(back_populates="boards")
    shares: Mapped[list["BoardShare"]] = relationship(
        back_populates="board", cascade="all, delete-orphan", order_by="BoardShare.id")


class SemVersion(db.Model):
    """A version of the structural equation model of a survey (app/sem/versions.py, model versions 2026-10-26): the
    settings of the model ("settings": method, the model settings of the plan, the hypotheses of the model) with
    their key, and the figures as they were when the version was made ("figures": N, paths, R², measurement,
    redundancy, BIC or fit, PLSpredict; no answers, no participation). number counts per survey; name is optional.
    No foreign key, like live_ink: the rows go in
    code with the survey (lifecycle.delete)."""

    __tablename__ = "sem_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    number: Mapped[int] = mapped_column(default=1)
    name: Mapped[str] = mapped_column(String(80), default="")
    key: Mapped[str] = mapped_column(String(32), default="")
    settings: Mapped[dict | None] = mapped_column(JSON)
    figures: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LiveReaction(db.Model):
    """An emoji sent from a phone to the screen of a live vote (app/live/, concept package G). Kept for a short
    while only: the screen shows the new ones, and older rows go when the next one comes."""

    __tablename__ = "live_reaction"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    emoji: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LiveQuestion(db.Model):
    """A question from the audience of a live vote (Q&A, app/live/, concept package E): anonymous, one run of
    the live vote, voted up by other devices (the votes of a device are kept in its session, never here).
    status: "open", "pending" (waits for the presenter: approval required or a swear word), "answered", "hidden"."""

    __tablename__ = "live_question"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int] = mapped_column(BigInteger, default=0)
    # the run it was asked in, once that run was merged into another one (live.control._merge_run); None: run_id
    origin_run_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    text: Mapped[str] = mapped_column(String(300))
    votes: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(10), default="open")
    # the slide (question or presentation slide) on the screen when it was asked: the review at the end groups the
    # questions by it (concept konzept-live-feedback-praesentation-2026-10-12.md); None: asked before any slide
    item_id: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LiveFeedback(db.Model):
    """A tap on "Unklar" on a phone of a live vote (app/live/, concept konzept-live-feedback-praesentation-2026-10-12.md):
    one row per tap, counted per slide and run for the presenter view and the review at the end. Names no device:
    which taps are a phone's own (to take one back) stands in that phone's session only.
    item_id: the slide on the screen at the tap, None before any slide. No foreign key, like ai_access: the rows go in
    code with the survey (lifecycle.delete) and with a run (live.control)."""

    __tablename__ = "live_feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    run_id: Mapped[int] = mapped_column(BigInteger, default=0)
    item_id: Mapped[int | None] = mapped_column(nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="unclear")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LiveInk(db.Model):
    """What the presenter wrote with a pen on a presentation slide of a live vote (app/live/ink.py, concept
    stiftnotizen-konzept-2026-10-23.md): one row per run and slide. strokes: [{"id", "c" colour, "w" width as a share
    of the slide's width, "m" 1 for the highlighter, "p" [[x, y, pressure], ...] with x and y from 0 to 1 over the
    slide}]; laser: [x, y, unix seconds] of the laser dot, shown on the screen for two seconds, never exported. rev
    counts every change, so the screen fetches the strokes only when they changed. The presenter's own content, no
    data of participants. No foreign key, like live_feedback: the rows go in code with the survey (lifecycle.delete)
    and with a run (live.control)."""

    __tablename__ = "live_ink"
    __table_args__ = (UniqueConstraint("survey_id", "run_id", "item_id", name="uq_live_ink_slide"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    run_id: Mapped[int] = mapped_column(BigInteger, default=0)
    item_id: Mapped[int] = mapped_column()
    strokes: Mapped[list | None] = mapped_column(JSON)
    laser: Mapped[list | None] = mapped_column(JSON)
    rev: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AiChatAccess(db.Model):
    """The model access of a survey with the element "KI-Chat" (experimental "ai_chat", app/ai_chat.py; concept
    ki-assistent-tagebuch-konzept.md, E4 as decided by Ralf 2026-10-23): the chatbot is itself what the study looks at,
    so its origin is set per survey and recorded, never a researcher's personal access and never the platform's key.
    The key is locked in the participants' box (secrets_box.PARTICIPANT), since their containers make the calls; it is
    never shown again, only its last four characters. From the start on, provider, address and model stay fixed; a new
    key (KI:connect keys run out after 30 days) raises `version`, which every logged message carries. No foreign key,
    like live_ink: the row goes in code with the survey (lifecycle.delete)."""

    __tablename__ = "ai_chat_access"

    survey_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    provider: Mapped[str] = mapped_column(String(20))          # kiconnect | openai | custom
    base_url: Mapped[str] = mapped_column(String(300))
    key_enc: Mapped[str] = mapped_column(Text)                  # encrypted (participants' box)
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    version: Mapped[int] = mapped_column(default=1)
    per_day: Mapped[int] = mapped_column(default=500)          # messages of all participants of the survey per day
    valid_until: Mapped[date | None]
    set_by: Mapped[str] = mapped_column(String(300), default="")  # the name of who entered it (kept if the account goes)
    set_at: Mapped[datetime] = mapped_column(default=utcnow)
    history: Mapped[list | None] = mapped_column(JSON)         # earlier versions: [{version, provider, base_url, model, set_by, set_at}]


class AiChatTurn(db.Model):
    """One message of the element "KI-Chat" (app/ai_chat.py): what the participant wrote (role "user") or what the model
    answered ("assistant"), in full, as study data (Ralf 2026-10-23: the original text is kept, the masked one sent to
    the model beside it). status: ok, pending (the model is being asked), error, limit, crisis (a hint to help was
    shown), no_access. No foreign key: the
    rows go in code with their participation (an event on Response), with the survey (lifecycle.delete, retention.purge)
    and orphans with the housekeeping (ai_chat.sweep)."""

    __tablename__ = "ai_chat_turn"
    __table_args__ = (Index("ix_ai_chat_turn_survey_at", "survey_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column()
    response_id: Mapped[int] = mapped_column(index=True)
    item_id: Mapped[int] = mapped_column()
    seq: Mapped[int] = mapped_column(default=0)
    role: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text, default="")
    masked: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="ok")
    model: Mapped[str] = mapped_column(String(120), default="")
    access_version: Mapped[int] = mapped_column(default=0)
    prompt_hash: Mapped[str] = mapped_column(String(16), default="")
    tokens_in: Mapped[int | None]
    tokens_out: Mapped[int | None]
    millis: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BoardShare(SharedLinkToken, db.Model):
    """A link that shows a dashboard without signing in (/d/<token>), read-only. Like QuotaShare it names no
    person, runs out and can be revoked. `hall`: the lecture hall view, which also shows the QR code and the
    address of the survey. `opens` and `opened_at` count how often the page was opened; nothing about who."""

    __tablename__ = "board_share"

    id: Mapped[int] = mapped_column(primary_key=True)
    board_id: Mapped[int] = mapped_column(ForeignKey("board.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column("token", String(64), unique=True)
    token_box: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(100), default="")
    hall: Mapped[bool] = mapped_column(default=False)
    # as QuotaShare: only the participations that came with this value of a stored URL parameter (a panel
    # provider's own); such a link shows the figures of the fieldwork and the quotas, never results of questions
    param: Mapped[str] = mapped_column(String(41), default="")
    value: Mapped[str] = mapped_column(String(100), default="")
    # the code of a group of the links per person (app/panel/link_groups.py): then the link shows the participations
    # through every link of that group, its sum and target (concept "Teilnahmelinks und Gruppen über MCP", E8)
    link_group: Mapped[str] = mapped_column(String(20), default="", server_default="")
    expires_at: Mapped[datetime]
    # "field": the link was made to work until some days after the field end and follows it when it is moved
    # (boards.expiry); empty for links with a fixed end and for those from before this column
    valid: Mapped[str | None] = mapped_column(String(8))
    revoked: Mapped[bool] = mapped_column(default=False)
    opens: Mapped[int] = mapped_column(default=0)
    opened_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    board: Mapped[Board] = relationship(back_populates="shares")
