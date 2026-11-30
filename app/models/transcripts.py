"""Coding interview transcripts (app/transcript_coding/base.py): projects, categories, events, memos, keys, members.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import utcnow


# --- coding interview transcripts (app/transcript_coding/base.py) -------------------------------------------------
# No foreign keys, like interviewer_access: the rows go in code with the guide (lifecycle.delete) and lose only names
# and ids of a deleted account (accounts.delete). The interviewer links themselves are never changed by them.


class CodingProject(db.Model):
    """An analysis of an interview guide's transcripts ("Auswertung"): a name, a research question, a category system
    of its own and members of its own; several per guide, all on the same transcripts. `visibility`: "all" (every
    member sees every interview) or "own" (each member, group or coding link sees only its own interviews; the team
    always sees all). `mains_fixed`: only the team changes the main categories; the others add candidates and
    propose changes."""

    __tablename__ = "coding_project"
    ALL, OWN = "all", "own"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    question: Mapped[str] = mapped_column(Text, default="")
    visibility: Mapped[str] = mapped_column(String(10), default=ALL)
    mains_fixed: Mapped[bool] = mapped_column(default=False)
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_by_name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    # "KI-Vorschläge erlauben" (app/transcript_coding/ai.py): off until the team switches it on
    ai_allowed: Mapped[bool] = mapped_column(default=False, server_default="0")
    # further settings of the analysis that need no column of their own (e.g. double coding)
    settings: Mapped[dict | None] = mapped_column(JSON)


class CodingCategory(db.Model):
    """A category of an analysis: "main" (a main category), "sub" (a subcategory under `parent_id`) or "candidate" (a
    proposed main category, drawn dashed, until the team takes it on). `guid`: the key for REFI-QDA (from the guide as
    in app/qdc.py, else a new one); `source`: where it came from in the guide ("block:12", "item:34"). The author
    (`author_key` "u:<user>", "l:<coding link>", "i:<interviewer link>") and the time stay with each entry. Removed
    entries keep their row (`removed_at`), so that "Rückgängig" and the history find them; `merged_into` and
    `former_names` belong to merging and renaming (stage 3)."""

    __tablename__ = "coding_category"
    MAIN, SUB, CANDIDATE = "main", "sub", "candidate"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    parent_id: Mapped[int | None] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(10), default=SUB)
    guid: Mapped[str] = mapped_column(String(36))
    source: Mapped[str | None] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    definition: Mapped[str] = mapped_column(Text, default="")
    delimitation: Mapped[str] = mapped_column(Text, default="")
    anchor: Mapped[dict | None] = mapped_column(JSON)  # a coded passage (stage 2): {"interview", "coding"}
    examples: Mapped[list | None] = mapped_column(JSON)  # up to two further ones, like the anchor (0110)
    colour: Mapped[str] = mapped_column(String(7), default="")
    position: Mapped[int] = mapped_column(default=0)
    author_key: Mapped[str] = mapped_column(String(40), default="")
    author_id: Mapped[int | None] = mapped_column(index=True)
    author_name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_at: Mapped[datetime | None]
    merged_into: Mapped[int | None] = mapped_column(index=True)
    former_names: Mapped[list | None] = mapped_column(JSON)


class CodingEvent(db.Model):
    """One entry of an analysis's history: a category made, changed, removed, taken on, a change proposed and decided,
    a step taken back ("created", "changed", "removed", "restored", "promoted", "proposal", "undone"; stage 3 adds
    merging with its answers "Passt" and "herausgelöst"). `data`: the state before and after, or what is proposed;
    `reply_to`: the entry this one answers; `status` of a proposal: "open", "accepted", "declined". `merge`: the
    saves of one visit to a text field are one entry (app/autosave.py, merge)."""

    __tablename__ = "coding_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    category_id: Mapped[int | None] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    reply_to: Mapped[int | None] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(10), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict | None] = mapped_column(JSON)
    actor_key: Mapped[str] = mapped_column(String(40), default="")
    actor_id: Mapped[int | None] = mapped_column(index=True)
    actor_name: Mapped[str] = mapped_column(String(200), default="")
    merge: Mapped[str | None] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class CodingMemo(db.Model):
    """A memo of an analysis (app/transcript_coding/memos.py, after Kuckartz & Rädiker; Ralf 2026-10-29): a note at a
    coded passage ("passage": `response_id` and `coding_id`), at a category ("category": `category_id`) or at an
    interview ("interview": `response_id`), with its author (`author_key` as in CodingCategory) and time. Only the
    author and the team change or delete it; a deleted one keeps its row for a day (`deleted_at`), so that
    "Rückgängig" brings it back. It goes with the analysis, the interview, the coded passage and the author's account."""

    __tablename__ = "coding_memo"
    PASSAGE, CATEGORY, INTERVIEW = "passage", "category", "interview"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(10))
    response_id: Mapped[int | None] = mapped_column(index=True)
    coding_id: Mapped[str | None] = mapped_column(String(24))
    category_id: Mapped[int | None] = mapped_column(index=True)
    text: Mapped[str] = mapped_column(Text)
    author_key: Mapped[str] = mapped_column(String(40), default="")
    author_id: Mapped[int | None] = mapped_column(index=True)
    author_name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    deleted_at: Mapped[datetime | None]


class CodingKey(db.Model):
    """The keys 1 to 9 of one person in one analysis (feedback 2026-11-06, P10): {"1": category id, ...}; mark a
    passage, press the key, it is assigned. Per actor (`actor_key` as in CodingCategory), so the same on every device;
    it goes with the analysis and the account."""

    __tablename__ = "coding_key"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    actor_key: Mapped[str] = mapped_column(String(40), default="")
    keys: Mapped[dict | None] = mapped_column(JSON)
    # how the person last had the diagram of the category system drawn (app/transcript_coding/review.py, map_options;
    # Ralf 2026-11-20): {"dir", "counts", "pairs", "by"}
    view: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class CodingMember(db.Model):
    """Who works in an analysis besides the team of the guide: a person ("person", `user_id`), an Askurious group
    ("group", `group_id`, live for its members) or an interviewer link assigned to this analysis ("interviewer",
    `access_id`; it codes here only while the link has the right InterviewerAccess.may_code, which says which
    interviews). `role`: "coder" ("Kodieren": codes, never changes the guide) or, for a person or a group, "reader"
    ("Lesen": sees what the coders see and changes nothing, Ralf 2026-11-27). `access_ids`: with "own" interviews,
    the interviewer links whose interviews count as theirs."""

    __tablename__ = "coding_member"
    PERSON, GROUP, INTERVIEWER = "person", "group", "interviewer"
    CODER, READER = "coder", "reader"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(12))
    user_id: Mapped[int | None] = mapped_column(index=True)
    group_id: Mapped[int | None] = mapped_column(index=True)
    access_id: Mapped[int | None] = mapped_column(index=True)
    role: Mapped[str] = mapped_column(String(10), default="coder")
    access_ids: Mapped[list | None] = mapped_column(JSON)
    added_by_id: Mapped[int | None] = mapped_column(index=True)
    added_by_name: Mapped[str] = mapped_column(String(200), default="")
    added_at: Mapped[datetime] = mapped_column(default=utcnow)
