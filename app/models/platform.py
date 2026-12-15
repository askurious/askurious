"""The platform around the surveys: trash, feedback, blog, labels, comments, AI usage, rate limits, logs,
undo steps, diary enrolments, research projects.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
import secrets
from datetime import date, datetime

from sqlalchemy import JSON, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import utcnow
from app.models.surveys import Survey
from app.models.users import User


class TrashedItem(db.Model):
    """A deleted question, kept for TRASH_DAYS so it can be restored (see app/trash.py).

    `data` holds the item as it was (type, code, answer_mode, config, texts, block_id,
    position, block title and its assets); the asset files stay on disk until purged."""

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    deleted_at: Mapped[datetime] = mapped_column(default=utcnow)

    survey: Mapped[Survey] = relationship(back_populates="trash")


class Feedback(db.Model):
    """A bug report or suggestion from a researcher (bug icon in the header), or a complaint about a survey from
    anyone who opens it (link on its privacy page): severity COMPLAINT, `tag` the kind, listed first."""

    SEVERITIES = {
        1: ("Anregung", "suggestion"),
        2: ("Störend", "annoying problem"),
        3: ("Fehler", "error"),
        4: ("Beschwerde", "complaint"),
    }
    COMPLAINT = 4

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True)
    severity: Mapped[int] = mapped_column(default=1)
    message: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(500), default="")  # where the report was written
    status: Mapped[str] = mapped_column(String(10), default="new", index=True)  # new | done
    tag: Mapped[str] = mapped_column(String(40), default="", server_default="")  # e.g. SCALE_TAG
    # complaints: the survey they are about and how to reach the sender (optional)
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("survey.id", ondelete="SET NULL"), index=True)
    contact: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # when it was set to "done": three years later a complaint's name and address go (feedback.forget_contacts, 0122)
    done_at: Mapped[datetime | None]
    # the image sent along (app/feedback_shots.py, 0125): file name in instance/feedback-shots/ and its size
    shot: Mapped[str | None] = mapped_column(String(40))
    shot_w: Mapped[int | None]
    shot_h: Mapped[int | None]

    user: Mapped[User | None] = relationship()
    survey: Mapped[Survey | None] = relationship()

    SCALE_TAG = "Scale suggestion"


class BlogPost(db.Model):
    """An entry of the public news page /blog (app/blog.py; blog-konzept.md, Ralf 2026-10-10 "wie empfohlen"). Site
    admins write, publish, withdraw and delete entries. German is required to publish, English may stay empty (the
    page then shows the German text with a note). `brands`: the keys of the brands it appears under (brand.site(),
    "askurious" for the main name); empty = all. Published entries are public; a draft only for admins."""

    DRAFT, PUBLISHED = "draft", "published"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    published_at: Mapped[datetime | None] = mapped_column(index=True)  # set at the first "Veröffentlichen", changeable
    # the last change of title, summary or text after the first publication ("aktualisiert am"); None before
    content_changed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    # no foreign keys, like api_token: accounts.delete empties them in code, and a process of the code before, still
    # running during a rolling deploy, deletes an account without a key it does not know standing in its way
    created_by_id: Mapped[int | None]
    updated_by_id: Mapped[int | None]
    category: Mapped[str] = mapped_column(String(20), default="feature")  # key of blog.CATEGORIES
    brands: Mapped[list | None] = mapped_column(JSON)
    title_de: Mapped[str] = mapped_column(String(200), default="")
    title_en: Mapped[str] = mapped_column(String(200), default="")
    summary_de: Mapped[str] = mapped_column(Text, default="")
    summary_en: Mapped[str] = mapped_column(Text, default="")
    body_de: Mapped[str] = mapped_column(Text, default="")
    body_en: Mapped[str] = mapped_column(Text, default="")
    cover_image_id: Mapped[int | None]  # a BlogImage of this entry; no key, the image goes with its entry

    updated_by: Mapped[User | None] = relationship(primaryjoin="foreign(BlogPost.updated_by_id) == User.id", viewonly=True)
    images: Mapped[list["BlogImage"]] = relationship(primaryjoin="BlogPost.id == foreign(BlogImage.post_id)",
                                                     back_populates="post", cascade="all, delete-orphan",
                                                     order_by="BlogImage.id")
    old_slugs: Mapped[list["BlogSlug"]] = relationship(primaryjoin="BlogPost.id == foreign(BlogSlug.post_id)",
                                                       cascade="all, delete-orphan")


class BlogImage(db.Model):
    """An image of a blog entry, written anew as WebP (app/blog.py store_image); the file lies under
    UPLOAD_FOLDER/../blog/<post id>/<name>. In the text it stands as {{bild<id>}}; its alternative text is required."""

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(index=True)  # no key: the images go with their entry in code (cascade)
    filename: Mapped[str] = mapped_column(String(40))
    width: Mapped[int] = mapped_column(default=0)
    height: Mapped[int] = mapped_column(default=0)
    alt_de: Mapped[str] = mapped_column(String(300), default="")
    alt_en: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    post: Mapped[BlogPost] = relationship(primaryjoin="BlogPost.id == foreign(BlogImage.post_id)", back_populates="images")


class BlogSlug(db.Model):
    """An earlier address of a published blog entry: /blog/<old> leads to the entry (301)."""

    slug: Mapped[str] = mapped_column(String(100), primary_key=True)
    post_id: Mapped[int] = mapped_column(index=True)


class SurveyLabel(db.Model):
    """A chosen name for the participant link (/s/<label>). Labels are never released: once used, a
    label is taken for good and keeps leading to its survey, also after a newer label was set."""

    label: Mapped[str] = mapped_column(String(40), primary_key=True)  # lower case
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("survey.id", ondelete="SET NULL"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PreviewComment(db.Model):
    """A comment left in the preview (editor or phone link) on an item or a whole page. Researchers mark
    comments as resolved or ignored; the list with its handling is part of the export (comments.csv)."""

    OPEN, RESOLVED, IGNORED = "open", "resolved", "ignored"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int | None]
    item_id: Mapped[int | None] = mapped_column(index=True)  # None = the whole page
    target: Mapped[str] = mapped_column(String(300), default="")  # block and item as shown then (kept if deleted)
    page: Mapped[int | None]
    qversion: Mapped[int] = mapped_column(default=1)
    text: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(120), default="")
    # the account that wrote it in the editor preview, and the one that handled it: account deletion blanks the
    # names by these (app/accounts.py), whatever the name is by then; None on the phone link and in older rows
    author_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    via: Mapped[str] = mapped_column(String(10), default="editor")  # editor | phone | import (app/transfer.py, read in from another program)
    status: Mapped[str] = mapped_column(String(10), default=OPEN, index=True)
    handled_by: Mapped[str] = mapped_column(String(120), default="")
    handled_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    handled_at: Mapped[datetime | None]
    note: Mapped[str] = mapped_column(Text, default="")
    # an image of the page (app/comment_shots.py): the file name in instance/comment-shots/<survey uid>/, None = none
    shot: Mapped[str | None] = mapped_column(String(40))
    shot_w: Mapped[int | None]
    shot_h: Mapped[int | None]
    # where it was written: {"device", "os", "browser", "size", "lang", "scheme"}, all short labels (comment_shots.env)
    env: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TranslationMark(db.Model):
    """What one translated text field is based on (app/translations.py): the text of the default language at the
    time it was translated or confirmed, and whether the AI translated it and nobody has confirmed it yet.

    The translation itself stays where it always is (item.texts[lang] and the like); this row only allows to see
    that the source has changed since (and how), without a history. `unit` is "item:12", "block:3", "end",
    "contact", "flow:<node id>" or "loop:<block id>"; `path` the place of the text inside it ("options.a1b2")."""

    __table_args__ = (UniqueConstraint("survey_id", "unit", "lang", "path"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    unit: Mapped[str] = mapped_column(String(60))
    lang: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(Text, default="")
    ai: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class SurveyPin(db.Model):
    """A survey pinned (starred) by a researcher: it stands at the top of their list on the start page."""

    __table_args__ = (UniqueConstraint("user_id", "survey_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DurationCount(db.Model):
    """How long pages took against their estimate, counted without any participation (app/duration_count.py,
    calibration of the estimated duration, E4): per survey, the kind of element that takes most of a page's estimated
    time, the coarse device and a class of the factor actual ÷ estimated, the number of pages. Nothing says whose page
    it was or when; the rows go with the survey (lifecycle.delete)."""

    __table_args__ = (UniqueConstraint("survey_id", "item_type", "device", "bucket"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(index=True)  # no foreign key, like SurveyHide: removed in code
    item_type: Mapped[str] = mapped_column(String(40))
    device: Mapped[str] = mapped_column(String(10))  # mobile | tablet | desktop | "" (not known)
    bucket: Mapped[int] = mapped_column()  # round(log(actual ÷ estimated) / log(STEP)), see duration_count
    n: Mapped[int] = mapped_column(default=0, server_default="0")


class SurveyHide(db.Model):
    """A survey a researcher took out of their own list ("Für mich ausblenden"): it stands under "Ausgeblendet" on
    the start page. Only for that person; no right changes, and the survey's admins cannot hide their own."""

    __table_args__ = (UniqueConstraint("user_id", "survey_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign keys, like ai_access: the rows go in code with the account (accounts.delete) and with the survey
    # (lifecycle.delete)
    user_id: Mapped[int] = mapped_column(index=True)
    survey_id: Mapped[int] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AiCall(db.Model):
    """One AI request, for the admin page "KI-Nutzung aller Konten" (app/ai_stats.py) and the person's own page "KI-Nutzung"
    (app/ai_access.py): purpose, item type, model and the usage the provider reports (tokens; images and size), and
    who clicked (user_id, ki-nutzung-seite-konzept.md E6; emptied when the account is deleted). No survey, no prompt,
    no content."""

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(10))           # text | image
    purpose: Mapped[str] = mapped_column(String(30))        # see ai_stats.PURPOSES
    item_type: Mapped[str | None] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    images: Mapped[int] = mapped_column(default=0)
    size: Mapped[str | None] = mapped_column(String(20))
    ms: Mapped[int | None]                                   # duration of the request
    ok: Mapped[bool] = mapped_column(default=True)
    # whose access: None or "platform" (the installation's key), "own" (a researcher's own key, app/ai_access.py;
    # no cost on the admin page); provider of an own key: kiconnect | openai | custom
    source: Mapped[str | None] = mapped_column(String(10))
    provider: Mapped[str | None] = mapped_column(String(20))
    # the person who clicked; no foreign key, like ai_access: accounts.delete empties it (migration 0042)
    user_id: Mapped[int | None] = mapped_column(index=True)


class AiUsage(db.Model):
    """AI calls of a researcher per day and kind ("text", "image"), for the daily limits (app/limits.py)."""

    __table_args__ = (UniqueConstraint("user_id", "day", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))  # local date, YYYY-MM-DD
    kind: Mapped[str] = mapped_column(String(10))
    count: Mapped[int] = mapped_column(default=0)


class RateHit(db.Model):
    """One counted request of a rate limit that has to hold across all server processes and containers
    (app/limits.py, _take_shared; security audit 2026-10-13, TN-2/DP-3): tries of deletion codes, survey and diary codes,
    sign-ins with a password, "Passwort vergessen?", /verify, read tokens, secrets of the diary app, invitations and
    join links. key: a keyed digest of the sender (IPv4 address or IPv6 /64, salted per day) or of the sender and the
    account, never the address itself. at: seconds since 1970 (time.time()). Rows older than the longest window go
    every minute (limits.sweep, lifecycle.close_due_surveys)."""

    __tablename__ = "rate_hit"
    __table_args__ = (Index("ix_rate_hit_kind_key_at", "kind", "key", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(32))
    at: Mapped[float] = mapped_column(Float, index=True)


class RateCount(db.Model):
    """How many requests of a limit against load came from one sender in a short time slot, for all server processes
    and containers together (app/limits.py, _take_counted; audit 2026-10-18, BIZ-01): new participations (START_LIMIT,
    SURVEY_SENDER_LIMIT), live votes, complaints and their mails of receipt. Before, each of the 24 participants'
    processes counted in its own memory, so the limits were up to 24 times as wide. One row per kind, sender and slot
    (a tenth of the window), raised by one statement, so a request costs one indexed sum and one upsert. key: a keyed
    digest of the sender (IPv4 address or IPv6 /64, with a key that changes every day), of the sender and the survey or
    of a recipient's address, never the address itself. slot: the slot's start in seconds since 1970. Rows go once the
    longest window is over (limits.sweep, every minute; at most a day)."""

    __tablename__ = "rate_count"

    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    slot: Mapped[int] = mapped_column(primary_key=True, index=True)
    n: Mapped[int] = mapped_column(default=1)


class ResearcherActivity(db.Model):
    """How many sign-in sessions of researchers were active in one hour (app/researcher_activity.py): the hour's start
    in UTC and a number, no account, no session, nothing finer than the hour. Kept researcher_activity.KEEP_DAYS days."""

    __tablename__ = "researcher_activity"

    hour: Mapped[datetime] = mapped_column(primary_key=True)
    n: Mapped[int] = mapped_column(default=0)


class ToolUse(db.Model):
    """How often the tools of the AI agent interface (/mcp, app/agent_tools.py) were called on one local day: per tool
    the calls, those refused (a check of the tool said no) and those that failed (an error of the server). No account,
    no token, no survey, no arguments or answers (app/tool_usage.py; MCP round 2, E8). Kept tool_usage.KEEP_DAYS."""

    __tablename__ = "tool_use"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # local date, YYYY-MM-DD
    tool: Mapped[str] = mapped_column(String(60), primary_key=True)
    calls: Mapped[int] = mapped_column(default=0)
    refused: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)


class EditMark(db.Model):
    """Who has a part of a survey open in an editor and who saved it last (see app/edit_guard.py).

    One row per person and part ("item:12", "loop:ab3", "settings:meta"). `seen_at` is refreshed while the
    editor is open, `saved_at` on every save; both are only shown to the other members."""

    __table_args__ = (UniqueConstraint("survey_id", "key", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    seen_at: Mapped[datetime | None]
    saved_at: Mapped[datetime | None]

    user: Mapped[User] = relationship()


class AccessLog(db.Model):
    """One entry of the access log (app/audit.py): who did what with whose data, and when. Person and survey are
    kept as text as well, so that an entry stays readable once the account or the survey is gone; entries are
    removed after audit.KEEP_DAYS days."""

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(index=True)  # no foreign key: the entry outlives the account
    who: Mapped[str] = mapped_column(String(220), default="")
    survey_id: Mapped[int | None] = mapped_column(index=True)  # no foreign key: the entry outlives the survey
    survey_code: Mapped[str] = mapped_column(String(20), default="", index=True)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[int] = mapped_column(default=200)


class EditStep(db.Model):
    """One change to a draft questionnaire that its author can take back and redo (see app/undo.py).

    `data["parts"]` holds, per changed part ("item:12", "order:3", "block:3", "flow"), its state before and
    after the change; None means the part did not exist. `undone` steps wait for "Wiederholen". `need`: the
    role taking it back or redoing it needs ("admin" for a step with settings only admins change, else
    "editor"; empty for steps from before this column, undo.need reads it from `data` then)."""

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    label: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    undone: Mapped[bool] = mapped_column(default=False)
    need: Mapped[str | None] = mapped_column(String(10), nullable=True)

    user: Mapped[User] = relationship()


class IdFloor(db.Model):
    """The highest id a deleted survey, block, question, quota, group, dashboard or participation ever had, per
    table. SQLite gives the id of a deleted last row to the next one; answers, layouts and stored files are kept
    under these ids, so a new question would show the answers to a deleted one. `_keep_ids_apart` below never gives
    an id at or below this floor again."""

    __tablename__ = "id_floor"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)  # table name
    highest: Mapped[int] = mapped_column(default=0)


class Enrolment(db.Model):
    """One person in a diary study (app/diary/base.py, concepts/experiencesampling.md): the participation of that kind. It
    holds no name, address or device id: the app keeps a random secret and the row only its hash, so two studies on
    one phone cannot be linked. Its entries are Response rows with enrolment_id; they go with it."""

    PENDING, ACTIVE, LEFT, ENDED = "pending", "active", "left", "ended"  # "finished" follows from last_day
    PAUSED = "paused"  # paused by the researchers (app/diary/base.py, pause); settings["pauses"] holds the days

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign key (as survey_invite): the rows go with the survey by hand (lifecycle.delete, retention)
    survey_id: Mapped[int] = mapped_column(index=True)
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # the pseudonymous id of the person in the export, like Response.pid
    pid: Mapped[str] = mapped_column(String(40), unique=True)
    source: Mapped[str] = mapped_column(String(10), default="real", server_default="real")  # real | test | dummy
    status: Mapped[str] = mapped_column(String(10), default=PENDING, server_default="pending")
    language: Mapped[str] = mapped_column(String(8), default="de")
    tz: Mapped[str] = mapped_column(String(64), default="Europe/Berlin", server_default="Europe/Berlin")
    # the study period, in the person's local dates: set when the entry part is completed
    first_day: Mapped[date | None]
    last_day: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_sync_at: Mapped[datetime | None]
    # what the person set in the app: {"quiet": [{"from": "YYYY-MM-DD", "q": ["22:00", "07:00"] | None}]}, the quiet
    # hours for the random prompts, each from the day after it was set (app/diary/base.py, set_quiet); "tz": [{"from":
    # "YYYY-MM-DD" | None, "tz": name}], the time zones of the phone, each from the day after the change (set_tz);
    # "offline_at": when the phone last fetched the pages to answer without a connection; "left_at": when the
    # person left the study in the app
    settings: Mapped[dict | None] = mapped_column(JSON)


class DiaryInvite(db.Model):
    """A personal invitation code of a diary study (app/diary/base.py): each joins one person. A row of its own, so that
    two people joining with one code at the same moment cannot both use it (used_at is set by one UPDATE that only
    one of them wins) and no join overwrites the schedule (audit 2026-10-11, N4; before: a list in survey.sampling)."""

    __tablename__ = "diary_invite"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column()  # no foreign key, like enrolment: the rows go with the survey by hand
    code: Mapped[str] = mapped_column(String(8))
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # the person who joined with the code, so that the code can connect a phone to that participation again
    # (diary.rejoin; no foreign key, like survey_id); empty for codes used before 2026-10-13
    enrolment_id: Mapped[int | None] = mapped_column()
    # when the researchers released the code to connect once more (rejoin "release"); empty again once used
    released_at: Mapped[datetime | None]

    __table_args__ = (UniqueConstraint("survey_id", "code"),)


class ParticipantHandover(db.Model):
    """What the main address hands over to the participants' address for one browser (app/hosts.py, code review
    2026-10-08 H1/H2): only the random `id` goes into the address, the content stays here. `payload` holds the keys
    of a participation under way, the right to see a draft and the mark "took part"; a handover is taken once
    (`used`, payload emptied). `fingerprint`: the participation's keys hashed, one row each, so that a copied cookie
    of the main address never moves the same participation a second time; kept for a session's lifetime."""

    __tablename__ = "participant_handover"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    survey_id: Mapped[int] = mapped_column()  # no foreign key: the row lives two minutes, or a week as a fingerprint
    fingerprint: Mapped[str | None] = mapped_column(String(64), unique=True)
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    used: Mapped[bool] = mapped_column(default=False)


class BackgroundJob(db.Model):
    """Work a page leaves for the container "jobs" (app/background_jobs.py; architecture review 2026-11-29, E7):
    a message to Slack, an automatic upload to Coscine. A row says which kind of work, for which survey and
    account and in which state; `ref` names the part of the survey it is about (which frozen file), `payload`
    what the work cannot read again from the database (the text of a Slack message) and is emptied when the
    work ends. Never a key or a token: the job reads those where the page would. A finished row goes after
    background_jobs.KEEP_DAYS."""

    __tablename__ = "background_job"
    # per survey and kind at most one open job about the same part
    __table_args__ = (Index("uq_background_job_open", "kind", "survey_id", "ref", unique=True,
                            sqlite_where=sql_text("state IN ('waiting', 'running') AND survey_id IS NOT NULL"),
                            postgresql_where=sql_text("state IN ('waiting', 'running') AND survey_id IS NOT NULL")),
                      Index("ix_background_job_state", "state", "run_after"))

    WAITING, RUNNING, DONE, FAILED = "waiting", "running", "done", "failed"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    ref: Mapped[str] = mapped_column(String(120), default="", server_default="")
    payload: Mapped[dict | None] = mapped_column(JSON)
    # the database role that wrote the row: CURRENT_USER, a default migration 0141 gives on PostgreSQL alone (the ORM
    # does not know it, so it neither sets nor reads it back); app/queue_origin.py
    origin: Mapped[str | None] = mapped_column(String(63))
    state: Mapped[str] = mapped_column(String(10), default=WAITING, server_default=WAITING)
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    run_after: Mapped[datetime | None]       # a job that failed waits until then for its next attempt
    started_at: Mapped[datetime | None]
    beat_at: Mapped[datetime | None]         # the last sign of life of the run
    finished_at: Mapped[datetime | None]


class UpdateRequest(db.Model):
    """A request of a platform admin under Administration > Server, section "Aktualisierung" (app/updates.py): check
    a release, or bring it in. The web app only writes the request; the service on the Docker server
    (deploy/docker/update_service.py, from the crontab) takes it, reads from it only the kind, a version that must
    stand in a signed manifest, the switch `backup` and a time from a fixed list, and sets its state. Never a path, a
    command or an address. Finished rows stay with their run (UpdateRun) as the protocol."""

    __tablename__ = "update_request"
    CHECK, UPDATE = "check", "update"
    OPEN, TAKEN, DONE, FAILED, REFUSED = "open", "taken", "done", "failed", "refused"
    NOW, WINDOW = "now", "window"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    version: Mapped[str | None] = mapped_column(String(20))
    backup: Mapped[bool] = mapped_column(default=True, server_default="1")
    timing: Mapped[str] = mapped_column(String(10), default=NOW, server_default=NOW)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    state: Mapped[str] = mapped_column(String(10), default=OPEN, server_default=OPEN, index=True)
    taken_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class UpdateRun(db.Model):
    """The protocol of updates (Administration > Server, "Aktualisierung", table "Letzte Läufe"): who asked, when,
    from which release or commit to which, with a backup or without, the result and how long it took. Written by the
    service on the server when a run ends (deploy/docker/update_service.py); one line also goes into
    ~/askurious-deploys.log there. The account goes with its deletion (SET NULL), the line stays."""

    __tablename__ = "update_run"
    OK, REFUSED, FAILED, ROLLED_BACK, HALTED = "ok", "refused", "failed", "rolled_back", "halted"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("update_request.id", ondelete="SET NULL"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    from_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    to_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    backup: Mapped[bool] = mapped_column(default=False, server_default="0")
    result: Mapped[str] = mapped_column(String(20), default="", server_default="")
    seconds: Mapped[int | None]


class ResearchProject(db.Model):
    """A research project in AInstein (app/ainstein.py), before there is a survey: a researcher develops a research
    question with the AI along a canvas, derives hypotheses and constructs and turns them into a survey.
    `canvas`: {box key: {"text": what the researcher wrote, "proposal": the AI's last suggestion not yet taken,
    "before": the text the AI last replaced}}.
    `chat`: [{"role": "user" | "ai", "text", "at"}]. `plan`: {"intervention": what happens between the measurements,
    "hypotheses": [{"text", "kind", "constructs"}], "constructs": [{"name", "role", "definition", "measure", "spec",
    "when", "n"}]} (measure: a toolbox key, "agreed" (built from `spec`, as agreed in the conversation), "ai" or "";
    when: "before", "after" or "both")."""

    id: Mapped[int] = mapped_column(primary_key=True)
    # the address of the project (/ainstein/<code>): 8 random hex digits, so projects cannot be counted through
    code: Mapped[str] = mapped_column(String(8), unique=True, default=lambda: secrets.token_hex(4))
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)

    # the organisation it belongs to (app/orgs.py, konzept-abteilungen-2026-10-15.md): a fence, not an access; None =
    # the organisation everything started in. No foreign key: the column is added to a table with triggers without
    # copying it, and an organisation is only deleted once nothing belongs to it (migration 0071)
    org_id: Mapped[int | None] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    idea: Mapped[str] = mapped_column(Text, default="")
    canvas: Mapped[dict | None] = mapped_column(JSON)
    chat: Mapped[list | None] = mapped_column(JSON)
    plan: Mapped[dict | None] = mapped_column(JSON)
    # notes on the earlier conversation for the model, every 25 messages: {"text", "upto" (messages covered), "at"}
    memory: Mapped[dict | None] = mapped_column(JSON)
    # who else may open it: [{"kind": "person", "orcid", "name", "role"} | {"kind": "group", "group_id", "name",
    # "role"}], role "view" (read and comment) or "edit" (also talk with AInstein and change canvas and plan)
    shares: Mapped[list | None] = mapped_column(JSON)
    # comments of the people it is shared with (and its owner): [{"id", "orcid", "name", "text", "box", "at"}]
    comments: Mapped[list | None] = mapped_column(JSON)
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("survey.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Webhook(db.Model):
    """A notification of a program at an address of its own when something happens in a survey (app/webhooks.py;
    api-konzept.md E10): an event without content ("response.completed", ...), signed with HMAC-SHA256; the program
    then fetches what it needs through /api/v1. Made by the admins of the survey; goes with the survey. `secret`: the
    key of the signature, encrypted (secrets_box); shown once when it is made."""

    __tablename__ = "webhook"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(Text)
    events: Mapped[list] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_at: Mapped[datetime | None]
    last_status: Mapped[str | None] = mapped_column(String(80))
    failures: Mapped[int] = mapped_column(default=0, server_default="0")
