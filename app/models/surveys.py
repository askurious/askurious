"""Surveys, who may open them (designs, work groups, shares, members) and participations.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
import secrets
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.extensions import db, json_given
from app.models import base
from app.models.base import counted_once, utcnow
from app.models.organisations import PersonRow
from app.models.users import User

if TYPE_CHECKING:  # named in annotations only; SQLAlchemy finds the class by its name
    from app.models.fieldwork import Board, Quota, QuotaShare
    from app.models.platform import SurveyLabel, SurveyPin, TranslationMark, TrashedItem
    from app.models.questionnaire import Block
    from app.models.records import Erasure


def _seal_default():
    """A new survey starts with the seal chain on (config SEAL_DEFAULT; existing surveys keep theirs)."""
    from flask import current_app, has_app_context

    return bool(current_app.config.get("SEAL_DEFAULT", True)) if has_app_context() else False


class Survey(db.Model):
    """A questionnaire, owned jointly by all of its members.

    Lifecycle: draft (editable) -> running -> closed. A closed survey can be reopened,
    but never returns to draft, because responses were collected under its logic.
    """

    DRAFT, RUNNING, CLOSED = "draft", "running", "closed"
    # Changed by database triggers, including bulk SQL and code from before a rolling deployment.
    data_rev: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    structure_rev: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    data_nonce: Mapped[str] = mapped_column(String(32), default="", server_default="")
    structure_nonce: Mapped[str] = mapped_column(String(32), default="", server_default="")

    id: Mapped[int] = mapped_column(primary_key=True)
    # Public, unguessable id for the participant link (/s/<uid>)
    uid: Mapped[str] = mapped_column(String(16), unique=True, default=lambda: secrets.token_urlsafe(9))
    # Short public code for links (/s/<code>, /surveys/<code>/...); the uid stays internal (upload folder)
    code: Mapped[str] = mapped_column(String(12), unique=True, default=lambda: base.new_code())
    title: Mapped[str] = mapped_column(String(300))
    # the title in the other languages {lang: text} (Übersetzung page); `title` is the default language
    title_translations: Mapped[dict | None] = mapped_column(JSON)
    project: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # research question / hypotheses: context for the AI suggestions (constructs, items)
    research_question: Mapped[str] = mapped_column(Text, default="", server_default="")
    # the study plan (app/study_plan.py): hypotheses, design, sample, quality rules, analysis plan; None = not begun
    study_plan: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default=DRAFT, index=True)
    archived: Mapped[bool] = mapped_column(default=False)
    # the domain the survey was made under (as User.created_host); None for surveys from before
    created_host: Mapped[str | None] = mapped_column(String(253))

    # the organisation it belongs to (app/orgs.py, konzept-abteilungen-2026-10-15.md): a fence, not an access; None =
    # the organisation everything started in. No foreign key: the column is added to a table with triggers without
    # copying it, and an organisation is only deleted once nothing belongs to it (migration 0071)
    org_id: Mapped[int | None] = mapped_column(index=True)

    # Flow options
    allow_back: Mapped[bool] = mapped_column(default=True, server_default="1")
    # Continue automatically once a single click completes the page (only on suitable pages)
    auto_advance: Mapped[bool] = mapped_column(default=False, server_default="0")
    # The progress bar at the top of each questionnaire page
    show_progress: Mapped[bool] = mapped_column(default=True, server_default="1")
    # Participants may switch the language (switch at the top of each page); else the browser's setting decides
    language_choice: Mapped[bool] = mapped_column(default=True, server_default="1")
    # Entry and exit via external systems (URL parameters, redirects), see app/panel/entry.py
    panel: Mapped[dict | None] = mapped_column(JSON)
    # Zenodo deposit of this survey: {"id", "doi", "state", "url", "target", "files"}
    zenodo: Mapped[dict | None] = mapped_column(JSON)
    # Coscine (app/coscine.py): {"project", "resource", "values": {profile: {path: value}},
    # "uploads": [{"at", "by", "project", "resource", "pid", "folder", "files": [{"name", "sha256", "size"}]}]}
    coscine: Mapped[dict | None] = mapped_column(JSON)
    # Next step of the setup wizard; None once the setup is finished
    setup_step: Mapped[str | None] = mapped_column(String(20))
    # Keep preview runs (source "test") so they can be exported
    keep_test_runs: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Record coarse technical information (device class, OS, browser, window width class), see app/paradata.py
    paradata: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Record the time spent on each page (seconds, measured on the server), see app/paradata.py
    page_timing: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Count per participation how often the window or tab was left and how often text was pasted into a text
    # field (app/paradata.py, FOCUS_COLUMNS); named in the consent, fixed once the survey has started
    focus_paste: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Every page carries a note to AI systems that people do not see, asking for a code word (app/quality.py, BAIT_FIELD);
    # named in the consent, fixed once the survey has started
    ai_bait: Mapped[bool] = mapped_column(default=False, server_default="0")
    # "Schneller blättern, auch bei schwachem Netz" (app/blockload.py): the pages of a block without
    # dependencies inside it come in one document and are switched in the browser
    block_load: Mapped[bool] = mapped_column(default=False, server_default="0")
    # With focus_paste: also the length of pasted text and the input steps in text fields (app/paradata.py). Set with
    # focus_paste from 2026-10-04 on; surveys whose consent was written before keep False and count as before
    focus_inputs: Mapped[bool] = mapped_column(default=False, server_default="0")
    # A cookie without an identifier marks the browser once a participation has ended; the link then shows only a
    # note there (app/participate.py, MARKER_DAYS); named in the consent, fixed once the survey has started
    repeat_marker: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Estimate country and German federal state from the IP address, once, with the agreement to take part; only
    # the result is kept (app/geoip.py); named in the consent, fixed once the survey has started
    geo_ip: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Left out of the site admins' overview of all surveys (admin area, tab "Forschende"); the counts on that page
    # still include it. A wish of the survey's admins, changeable at any time
    admin_hidden: Mapped[bool] = mapped_column(default=False, server_default="0")
    # An example survey (demo): every signed-in researcher may open it as "Ansehen" (app/access.py), without
    # commenting, and take a copy of their own; set only by site admins who are its admins (concept
    # demo-befragungen-konzept.md, Ralf 2026-10-11). Changeable at any time, written to the access log
    showcase: Mapped[bool] = mapped_column(default=False, server_default="0")
    # an example survey of its organisation (app/orgs.py, A13): every member of the survey's organisation may open it
    # as "Ansehen"; set by the admins of that organisation who are admins of the survey (migration 0072)
    org_showcase: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Participants get a deletion code on the end page and the privacy page; with it they delete their own
    # answers later, from any device (app/erasure.py). On for new surveys, off for those from before the code
    # existed (their consent says what holds without it); named in the consent, fixed once the survey has started
    erase_code: Mapped[bool] = mapped_column(default=False, server_default="0")  # off for new surveys too since the pre-test 2026-10-16
    # Seal chain (app/seal.py; on for new surveys, SEAL_DEFAULT): every real participation that ended gets a numbered entry in a
    # hash chain, deletions a deletion record, and the chain is stamped by the DFN. Can be switched on at any time,
    # never off once there is a chain: a chain that stops would hide what was deleted after
    seal: Mapped[bool] = mapped_column(default=lambda: _seal_default(), server_default="0")
    # Retention periods in months, counted from the end of the fieldwork (app/retention.py): {"personal": the
    # identifiers stored from the link and the entries of the separated section, "answers": all participations};
    # a missing or empty value = no period. New surveys start with 6 months and 10 years; surveys from before the
    # periods existed have none. Named in the consent; with real participations a period can only get shorter
    retention: Mapped[dict | None] = mapped_column(JSON, default=lambda: {"personal": 6, "answers": 120})
    # paper questionnaires (experimental "paper", app/paper.py): {"review": "unsure" | "all" | "none" (which sheets are
    # checked by hand before they become participations), "keep": "0" | "30" | "answers" (how long scans stay after
    # the sheet was taken over)}; None = the defaults
    paper: Mapped[dict | None] = mapped_column(JSON)
    # A note for pages sent faster than they can be read, see app/tempo.py: "off" | "all" (every page with
    # questions) | "blocks" (the blocks with settings["tempo_hint"]); shown "once" per participation or "always"
    tempo_hint: Mapped[str] = mapped_column(String(10), default="off", server_default="off")
    tempo_dose: Mapped[str] = mapped_column(String(10), default="once", server_default="once")
    # More of the hint (tempo.options): {"rule": "words" | "median", "read": also pages without a question,
    # "tasks": also the choice tasks of conjoint and MaxDiff}; empty = reading time, pages with questions only
    tempo_options: Mapped[dict | None] = mapped_column(JSON)
    # An own wording of the hint: {lang: {"hint": on pages with questions, "hint_read": on pages without}};
    # empty = the standard wording (tempo.message)
    tempo_texts: Mapped[dict | None] = mapped_column(JSON)
    # Quality assurance (page "Qualitätssicherung"): a completed participation faster than this share of the median
    # completion time (percent, 5..100) counts as a speeder, in results and in every export (app/export.py)
    speeder_pct: Mapped[int] = mapped_column(default=50, server_default="50")
    # Which speeder rule holds (export.speeder_rule): "duration" (speeder_pct above) | "rsi" (the relative speed
    # index of Leiner 2019 over the page times, only with page_timing) | "" = the default: the index with page
    # times, else the duration. speeder_rsi: the limit of the index in tenths (20 = 2.0); above it = speeder.
    # New surveys get "" (the default rule); surveys that existed when the column was added keep "duration"
    # (server_default, filled in by add_missing_columns), so a running survey does not change its speeders
    speeder_rule: Mapped[str] = mapped_column(String(10), default="", server_default="duration")
    speeder_rsi: Mapped[int] = mapped_column(default=20, server_default="20")
    # The data pool of the results, set on the page "Qualitätssicherung" and offered first on the export page:
    # {"sources": ["real", ...], "all": bool (also unfinished)}; empty = real, completed (surveys.stored_pool)
    data_pool: Mapped[dict | None] = mapped_column(JSON)
    # Which conspicuous things mark a participation besides speeding (app/quality.py, rules()):
    # {"flags": ["straight", "missing", "attention", "self"], "min": 1..4}; empty = all of them, at least two
    quality_rules: Mapped[dict | None] = mapped_column(JSON)
    # The waves of a longitudinal design this survey belongs to (app/waves.py, page "Studienplan"): {"waves": [{"survey":
    # id, "label": "vorher"}, ...]} in their order, this survey among them; the same list is kept by every wave the person
    # who set it may edit. Empty = no waves. Not copied when the survey is duplicated (duplicate.SETTINGS)
    waves: Mapped[dict | None] = mapped_column(JSON)
    # The category schemes of open answers ("Kategorisieren" on the results page, app/coding.py): {key: {"single": bool,
    # "cats": [{"id", "name", "definition", "example", "group", "fixed"}], "next": int}}, key = item id + the rest of the
    # column after the item's code ("12", "12_a3_text"). The assignments lie in response.coding. Not copied when the
    # survey is duplicated: they belong to the answers
    codings: Mapped[dict | None] = mapped_column(JSON)
    # the survey has notifications of programs (app/webhooks.py): the participants' side then leaves an event for the
    # container "jobs" without reading the table webhook
    webhooks_on: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Participations that quality assurance marks as they complete (speeder against the median so far, or the marking
    # rule) fill no quota place: the place is given back (quotas.settle). Off = they fill it as before; some panel
    # providers want no filtering at run time. Page "Quoten", changeable in the field
    quota_drop_marked: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Weighting of the results by raking (app/weights.py), page "Quoten": {"kind": "quotas" | "census", "quotas":
    # [quota codes], "census": ["age", "gender", "state"]}; empty = no weighting. The results page offers "gewichtet"
    weighting: Mapped[dict | None] = mapped_column(JSON)
    # {lang: {"thanks": ..., "declined": ..., "closed": ...}}; empty = standard wording
    end_texts: Mapped[dict | None] = mapped_column(JSON)
    # Separate contact form after completion (raffle, comments), see ContactEntry
    # {"enabled": bool, "email": bool, "comment": bool, "texts": {lang: {"intro": ...}}}
    contact: Mapped[dict | None] = mapped_column(JSON)
    # Survey flow tree (randomizers, branches, end nodes over blocks), see app/flow.py
    flow: Mapped[dict | None] = mapped_column(JSON)
    # the standard of the scales of this survey (app/scale_default.py; user test 2026-10-27, point 10): {"points",
    # "anchors", "labeling", "label_display", "numbers"}; None: no standard, each scale as set at it
    scale_default: Mapped[dict | None] = mapped_column(JSON)
    # Declined consents are not stored; only this bare number is kept (for reporting decline rates)
    declined_count: Mapped[int] = mapped_column(default=0, server_default="0")
    # Illustration style for all AI images: {"key": "watercolor" | ... | "custom", "custom": "..."}
    image_style: Mapped[dict | None] = mapped_column(JSON)

    default_language: Mapped[str] = mapped_column(String(8), default="de")
    languages: Mapped[list] = mapped_column(JSON, default=lambda: ["de"])

    # Field period: at least one of field_end / max_responses must be set before starting
    field_end: Mapped[datetime | None]
    max_responses: Mapped[int | None]
    opened_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    close_reason: Mapped[str] = mapped_column(String(20), default="")  # manual | time | sample | quota | paused
    # a planned start of the fieldwork (UTC; "Start planen" on the page "Datenerhebung"): the housekeeping starts the
    # draft or paused survey then, by the same path as the button (lifecycle.start_due_surveys); None = none planned
    start_at: Mapped[datetime | None]
    # what the planned start goes with: {"field_end": ISO UTC or None, "max_responses": n or None, "lang": "de" | "en",
    # "by": user id}; after a planned start that did not go through {"failed": reason, "planned": ISO UTC, "lang"}
    # (shown on the page until someone starts, plans again or removes the note). Neither is copied with the survey
    start_plan: Mapped[dict | None] = mapped_column(JSON)
    # [{"at": ISO UTC, "event": "start" | "close", "reason": ...}] for the timeline on the Export page
    status_log: Mapped[list | None] = mapped_column(JSON)
    # a live vote (app/live/) instead of a questionnaire: {"current": item id or None, "open": answers taken,
    # "show": results on the screen}; None for every other survey
    live: Mapped[dict | None] = mapped_column(JSON)
    # an interview guide (app/interview/base.py) instead of a questionnaire: {"template", "target", "mode", "order",
    # "short", "post"}; None for every other survey. Askurious collects no answers for it (concept
    # interviewleitfaden-konzept.md): no participant link, no consent, nothing stored from the interview view
    interview: Mapped[dict | None] = mapped_column(JSON)
    # a diary study (experience sampling, app/diary/base.py) instead of a questionnaire: {"modules": [{"key", "name",
    # "trigger": {"t": "fixed", "times", "weekdays"} | {"t": "self", "label", "max_per_day"}, "expires", "days",
    # "notify"}], "period_days", "start": "same_day" | "next_day"}; the blocks name their part in
    # Block.settings["part"] ("entry", a module key, "exit"). None for every other survey
    sampling: Mapped[dict | None] = mapped_column(JSON)
    # Questionnaire version: raised when a paused/closed survey is opened for editing again
    qversion: Mapped[int] = mapped_column(default=1, server_default="1")

    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    members: Mapped[list["SurveyMember"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="(SurveyMember.position, SurveyMember.id)"
    )
    # ordered: PostgreSQL gives unordered rows in no fixed order (e.g. the rows of a pooled construct export)
    # passive_deletes: lifecycle.delete removes the participations in one statement first (code review 2026-10-07, K8)
    responses: Mapped[list["Response"]] = relationship(back_populates="survey", cascade="all, delete-orphan",
                                                       order_by="Response.id", passive_deletes=True)
    blocks: Mapped[list["Block"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="Block.position"
    )
    trash: Mapped[list["TrashedItem"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="TrashedItem.deleted_at.desc()"
    )
    # newest first; on deletion of the survey the labels stay taken (survey_id becomes NULL)
    labels: Mapped[list["SurveyLabel"]] = relationship(order_by="SurveyLabel.created_at.desc()")
    # groups the survey is shared with (app/access.py): access for their members, not authorship
    group_links: Mapped[list["SurveyGroup"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="SurveyGroup.id")
    pins: Mapped[list["SurveyPin"]] = relationship(cascade="all, delete-orphan")
    # quotas (app/quotas.py): cells with a target, calculated at a "Quotenberechnung" in the flow
    quotas: Mapped[list["Quota"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="(Quota.position, Quota.id)")
    quota_shares: Mapped[list["QuotaShare"]] = relationship(cascade="all, delete-orphan", order_by="QuotaShare.id")
    # dashboards (app/boards/): pages of tiles with results, quotas and field figures, shown by a link
    boards: Mapped[list["Board"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="(Board.position, Board.id)")
    translation_marks: Mapped[list["TranslationMark"]] = relationship(cascade="all, delete-orphan")
    # how many participations were deleted on request, as bare numbers per day (app/erasure.py)
    erasures: Mapped[list["Erasure"]] = relationship(cascade="all, delete-orphan", order_by="Erasure.day")
    # the look of the participant pages (app/theme.py); no row = the standard look
    theme_row: Mapped["SurveyTheme | None"] = relationship(back_populates="survey", cascade="all, delete-orphan", uselist=False)

    @property
    def theme(self):
        return self.theme_row.data if self.theme_row else None

    @theme.setter
    def theme(self, data):
        if not data:
            self.theme_row = None
        elif self.theme_row is None:
            self.theme_row = SurveyTheme(data=data)
        else:
            self.theme_row.data = data

    @property
    def label(self):
        return self.labels[0].label if self.labels else None

    @property
    def public_key(self):
        """What the participant link shows: the newest label, else the code."""
        return self.label or self.code

    @property
    def block_start(self):
        """Number of the first block: 0 if it is the consent block (the consent is block 0), else 1."""
        first = self.blocks[0] if self.blocks else None
        return 0 if first and len(first.items) == 1 and first.items[0].kind.gives_consent else 1

    def next_block_title(self):
        """Default name for a new block: counts content blocks only, so the first one after the
        consent is "Block 1", not "Block 2"."""
        content = [b for b in self.blocks if not (len(b.items) == 1 and b.items[0].kind.gives_consent)
                   and not (b.settings or {}).get("demographics")]  # neither consent nor the demographics block
        return f"Block {len(content) + 1}"

    @property
    def kind(self):
        """"live" (live vote), "interview" (interview guide), "diary" (diary study) or "survey" (a questionnaire): the
        columns `live`, `interview` and `sampling` tell them apart, at most one of them is set."""
        if self.live is not None:
            return "live"
        if self.interview is not None:
            return "interview"
        return "diary" if self.sampling is not None else "survey"

    def elements(self, *types):
        """The elements of the questionnaire in their order, block by block; with types only those of these types.
        The one way to walk the questionnaire, instead of a loop over blocks and items in every module (design pattern
        review 2026-12-18, E6)."""
        return [i for b in self.blocks for i in b.items if not types or i.type in types]

    def elements_by_id(self):
        """{id: element} of the questionnaire."""
        return {i.id: i for i in self.elements()}

    def has_element(self, *types):
        """Whether the questionnaire holds an element of one of these types."""
        return any(i.type in types for b in self.blocks for i in b.items)

    @property
    def consent_item(self):
        """The survey's consent: the first one alone in its block, else the first one."""
        consents = self.elements("consent")
        alone = [i for i in consents if len(i.block.items) == 1]
        return (alone or consents or [None])[0]

    @property
    def is_editable(self):
        """Logic may only change in draft; running/closed surveys allow text fixes only."""
        return self.status == self.DRAFT

    @property
    def has_run(self):
        """Started at least once, also when a draft again in a new revision: the page "Datenerhebung" then shows status
        and timeline on top (Ralf, 2026-10-11)."""
        return (self.status != self.DRAFT or self.opened_at is not None
                or any(e.get("event") in ("start", "edit") for e in self.status_log or []))

    def member_of(self, user):
        """The person's own entry in the list of co-owners (authors), or None; access may also come through a
        group, see role_of."""
        return next((m for m in self.members if m.user_id == user.id), None)

    def role_of(self, user):
        """The role this person has on the survey, as co-owner or through a group (app/access.py); None = no access."""
        from app import access

        return access.role(user, self)

    def title_in(self, lang=None):
        """The title for participants in a language, else in the default language."""
        if lang and lang != self.default_language:
            return (self.title_translations or {}).get(lang) or self.title
        return self.title

    def can(self, user, need):
        """True if `user` has at least role `need` (viewer < editor < admin)."""
        role = self.role_of(user)
        return role is not None and SurveyMember.LEVEL[role] >= SurveyMember.LEVEL[need]

    def admins(self):
        return [m for m in self.members if m.role == "admin"]

    def tally(self):
        """{(source, is_preview, status): number of participations}, counted by the database. The pages of a
        survey used to load every participation with all its answers to count them. Counted once per request
        (counted_once). A diary study (app/diary/base.py) counts persons: the participation of each person's entry part;
        its entries are counted by diary.entry_tally."""
        def count():
            if self.sampling is not None:  # the entry parts only, filtered by the database (audit 2026-10-11, M10)
                rows = db.session.execute(
                    db.select(Response.source, Response.is_preview, Response.status, db.func.count(Response.id))
                    .filter(Response.survey_id == self.id, Response.part_expr() == "entry")
                    .group_by(Response.source, Response.is_preview, Response.status))
                counts = {}
                for source, preview, status, n in rows:
                    counts[(source, bool(preview), status)] = counts.get((source, bool(preview), status), 0) + n
                return counts
            rows = db.session.execute(
                db.select(Response.source, Response.is_preview, Response.status, db.func.count(Response.id))
                # further words of a live vote are no participations; only live votes have them (audit 2026-10-21, B2)
                .filter(Response.survey_id == self.id, *([Response.not_live_extra()] if self.live is not None else []))
                .group_by(Response.source, Response.is_preview, Response.status))
            return {(source, bool(preview), status): n for source, preview, status, n in rows}
        return dict(counted_once(("tally", self.id), count))

    def has_real_responses(self):
        return db.session.scalar(db.select(Response.id).filter_by(survey_id=self.id, source="real").limit(1)) is not None

    def completed_count(self):
        if self.sampling is not None:  # a diary study: persons whose entry part is completed (the sample target)
            return counted_once(("completed", self.id), lambda: sum(
                n for (source, preview, status), n in self.tally().items() if not preview and status == Response.COMPLETED))
        return counted_once(("completed", self.id), lambda: db.session.scalar(
            db.select(db.func.count(Response.id)).filter(
                Response.survey_id == self.id, Response.completed_at.is_not(None), Response.is_preview.is_(False),
                *([Response.not_live_extra()] if self.live is not None else [])
            )
        ))


class SurveyTheme(db.Model):
    """The theme of a survey: colours, font and corners of the pages participants see (app/theme.py). A table of
    its own instead of a column of Survey: db.create_all() adds a missing table by itself, a new column would
    need a manual ALTER TABLE on every server."""

    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    survey: Mapped["Survey"] = relationship(back_populates="theme_row")


class Design(db.Model):
    """A theme a researcher keeps under a name (app/designs.py): a copy of a survey's theme, used again by copying
    it into another survey. Its logo files lie in instance/uploads/_design_<id>/."""

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    # shared with the whole organisation it belongs to (app/orgs.py, A13): every member may apply and duplicate it
    org_shared: Mapped[bool] = mapped_column(default=False, server_default="0")

    # the organisation it belongs to (app/orgs.py, konzept-abteilungen-2026-10-15.md): a fence, not an access; None =
    # the organisation everything started in. No foreign key: the column is added to a table with triggers without
    # copying it, and an organisation is only deleted once nothing belongs to it (migration 0071)
    org_id: Mapped[int | None] = mapped_column(index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    owner: Mapped["User"] = relationship()
    shares: Mapped[list["DesignShare"]] = relationship(cascade="all, delete-orphan", order_by="DesignShare.id")
    editors: Mapped[list["DesignEditor"]] = relationship(cascade="all, delete-orphan", order_by="DesignEditor.id")
    group_shares: Mapped[list["DesignGroupShare"]] = relationship(
        back_populates="design", cascade="all, delete-orphan", order_by="DesignGroupShare.id")


class DesignShare(PersonRow, db.Model):
    """A design is shared with a researcher (by ORCID iD, so also before that person's first sign-in): they may
    use and duplicate it, and change it only with the right to edit (DesignEditor)."""

    __table_args__ = (UniqueConstraint("design_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("design.id", ondelete="CASCADE"), index=True)
    # the account (konto-schluessel-plan.md B1)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DesignEditor(PersonRow, db.Model):
    """The right of one researcher to change a design that is shared with them in person (designs.may_edit),
    given and taken by its owner. A table of its own, so the tables of the running servers stay as they are."""

    __tablename__ = "design_editor"
    __table_args__ = (UniqueConstraint("design_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("design.id", ondelete="CASCADE"), index=True)
    # the account (konto-schluessel-plan.md B1)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class WorkGroup(db.Model):
    """A group of researchers (app/groups.py): a named list of people. A group owns nothing; surveys and designs
    stay with persons, and a group only carries access to what was shared with it. So deleting a group, or
    leaving one, ends that access and loses nothing."""

    __tablename__ = "workgroup"  # "group" is a reserved word in SQL

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    # set by site admins only: whoever joins gets "create" for every type at "edit", once (kind_access.joined, E3 of
    # konzept-stufe-anlegen-2026-10-18.md)
    may_create: Mapped[bool] = mapped_column(default=False)
    # set by site admins only: the survey types a new account gets when it comes in through this group (join link,
    # invitation), once (app/kind_access.py); None = no preset, the default for new accounts holds
    kinds_preset: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # set by site admins only: a course (Lehrveranstaltung, app/account_types.py) gives the new accounts that come in
    # through it this user type, valid until course_until (end of that day)
    account_type_id: Mapped[int | None] = mapped_column(ForeignKey("account_type.id", ondelete="SET NULL"), index=True)
    course_until: Mapped[datetime | None]
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)

    # the organisation it belongs to (app/orgs.py, konzept-abteilungen-2026-10-15.md): a fence, not an access; None =
    # the organisation everything started in. No foreign key: the column is added to a table with triggers without
    # copying it, and an organisation is only deleted once nothing belongs to it (migration 0071)
    org_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    members: Mapped[list["WorkGroupMember"]] = relationship(
        back_populates="group", cascade="all, delete-orphan",
        order_by="(WorkGroupMember.role, WorkGroupMember.id)")  # "lead" sorts before "member"
    design_shares: Mapped[list["DesignGroupShare"]] = relationship(back_populates="group", cascade="all, delete-orphan")
    construct_shares: Mapped[list["ConstructGroupShare"]] = relationship(back_populates="group", cascade="all, delete-orphan")
    survey_links: Mapped[list["SurveyGroup"]] = relationship(back_populates="group", cascade="all, delete-orphan")
    experiment_grants: Mapped[list["ExperimentGrant"]] = relationship(cascade="all, delete-orphan")  # app/experimental.py

    def member_of(self, user):
        return next((m for m in self.members if m.user_id == user.id), None)

    def leads(self):
        return [m for m in self.members if m.role == "lead"]

    def led_by(self, user):
        m = self.member_of(user)
        return m is not None and m.role == "lead"


class WorkGroupMember(PersonRow, db.Model):
    """A member of a group. Stored by ORCID like SurveyMember, so people can be added before their first sign-in."""

    __tablename__ = "workgroup_member"
    __table_args__ = (UniqueConstraint("group_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("workgroup.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")  # cached for not-yet-registered people
    role: Mapped[str] = mapped_column(String(10), default="member")  # lead | member, see ROLES
    invited_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # how the person came in, when it was not by being added: "link" (a join link of the group), "leadlink" (a lead
    # link of a site admin); app/joinlinks.py, gruppen-freischaltung-konzept.md
    via: Mapped[str | None] = mapped_column(String(10))

    group: Mapped[WorkGroup] = relationship(back_populates="members")
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])

    ROLES = {
        "lead": ("Leitung", "Mitglieder aufnehmen und entfernen, Rollen ändern, Gruppe umbenennen und löschen"),
        "member": ("Mitglied", "sieht die Gruppe und was mit ihr geteilt wurde; kann jederzeit austreten"),
    }
    ROLES_EN = {
        "lead": ("Lead", "add and remove members, change roles, rename and delete the group"),
        "member": ("Member", "sees the group and what was shared with it; can leave at any time"),
    }

    @classmethod
    def roles(cls):
        """{role: (label, what it may)} in the language of the page."""
        from app.lang import english

        return cls.ROLES_EN if english() else cls.ROLES

    @property
    def display_name(self):
        real = (self.user and self.user.name) or self.name or "ORCID user"
        if self.user is None:
            return real
        from app import names

        return names.shown(self.user, real)


class ConstructShare(PersonRow, db.Model):
    """A linked element (app/linked.py) is shared with one researcher (by ORCID iD, so also before that person's
    first sign-in): they may insert it and see its shared analysis for the surveys they can open, not change it."""

    __tablename__ = "construct_share"
    __table_args__ = (UniqueConstraint("construct_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    construct_id: Mapped[int] = mapped_column(ForeignKey("construct.id", ondelete="CASCADE"), index=True)
    # the account (konto-schluessel-plan.md B1)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ConstructGroupShare(db.Model):
    """A linked element (app/linked.py) is shared with a group: every member, also future ones, may insert it and
    see its shared analysis for the surveys they can open; only whoever made it changes it."""

    __tablename__ = "construct_group_share"
    __table_args__ = (UniqueConstraint("construct_id", "group_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    construct_id: Mapped[int] = mapped_column(ForeignKey("construct.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("workgroup.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    group: Mapped["WorkGroup"] = relationship(back_populates="construct_shares")


class DesignGroupShare(db.Model):
    """A design is shared with a group: every member may use and duplicate it, not change it (also the leads of
    the group; changing takes the right of a person, DesignEditor). The right to the theme of an institution
    is still checked per person (designs.usable)."""

    __tablename__ = "design_group_share"
    __table_args__ = (UniqueConstraint("design_id", "group_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("design.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("workgroup.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    design: Mapped[Design] = relationship(back_populates="group_shares")
    group: Mapped[WorkGroup] = relationship(back_populates="design_shares")


class SurveyGroup(db.Model):
    """A survey is shared with a group: its members may open it in this role ("viewer" or "editor", never
    "admin"), also those who join the group later. They do not become co-owners (authors); see app/access.py."""

    __tablename__ = "survey_group"
    __table_args__ = (UniqueConstraint("survey_id", "group_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("workgroup.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    survey: Mapped["Survey"] = relationship(back_populates="group_links")
    group: Mapped[WorkGroup] = relationship(back_populates="survey_links")


class ExperimentGrant(db.Model):
    """A site admin's word on an experimental feature (app/experimental.py) beyond one person's own switch
    (User.experiments): on for a whole group (group_id), for a whole organisation (org_id), on for everyone (neither
    group, organisation nor person), or a person kept out (user_id, allowed false), which wins over all of them."""

    __tablename__ = "experiment_grant"

    id: Mapped[int] = mapped_column(primary_key=True)
    feature: Mapped[str] = mapped_column(String(40), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("workgroup.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organisation.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    allowed: Mapped[bool] = mapped_column(default=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SurveyMember(PersonRow, db.Model):
    """A co-owner of a survey. Stored by ORCID so people can be invited before their first login."""

    __table_args__ = (UniqueConstraint("survey_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")  # cached for not-yet-registered people
    affiliation: Mapped[str] = mapped_column(String(300), default="")
    invited_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True)
    # Author order (e.g. in the consent text and later in publications)
    position: Mapped[int] = mapped_column(default=0, server_default="0")
    # admin (everything) | editor (questionnaire, blocks, flow) | viewer (read only), see ROLES
    role: Mapped[str] = mapped_column(String(10), default="admin", server_default="admin")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # the end of a membership that came by a personal link with "Zugang endet am" (app/invite_links.py): the hourly
    # sweep ends it then (invite_links.end_due); None without end
    access_until: Mapped[datetime | None] = mapped_column(index=True)

    survey: Mapped[Survey] = relationship(back_populates="members")
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])

    ROLES = {
        "admin": ("Admin", "alles: Einstellungen, Beteiligte und Rollen, Veröffentlichen, Archivieren und Löschen"),
        "editor": ("Bearbeiten", "Fragebogen, Blöcke, Ablauf, Bilder, Testdurchläufe und Dummy-Daten, Daten herunterladen, Starten, Pausieren und Schließen, Duplizieren und Befragungsdatei; keine Einstellungen"),
        "viewer": ("Ansehen", "nur lesen: Fragebogen, Einstellungen, Vorschau; keine Daten herunterladen, keine Befragungsdatei"),
    }
    # the same roles told in the words of a live vote and an interview guide (Survey.kind; UI/UX audit 2026-10-05,
    # V89): there is no questionnaire, no start/pause
    ROLES_BY_KIND = {
        "live": {
            "admin": ("Admin", "alles: Einstellungen, Beteiligte und Rollen"),
            "editor": ("Bearbeiten", "Fragen bearbeiten und präsentieren; keine Einstellungen"),
            "viewer": ("Ansehen", "nur zusehen: Fragen und Ergebnisse lesen"),
        },
        "interview": {
            "admin": ("Admin", "alles: Einstellungen, Beteiligte und Rollen"),
            "editor": ("Bearbeiten", "Leitfaden bearbeiten und Interviews führen; keine Einstellungen"),
            "viewer": ("Ansehen", "Leitfaden lesen und die Interviewansicht durchgehen, ohne zu speichern; keine Interviewdaten"),
        },
    }
    LEVEL = {"viewer": 0, "editor": 1, "admin": 2}
    # the same in English (app/lang.py), key by key
    ROLES_EN = {
        "admin": ("Admin", "everything: settings, people involved and roles, publishing, archiving and deleting"),
        "editor": ("Edit", "questionnaire, blocks, flow, images, test runs and dummy data, downloading data, starting, pausing and closing, duplicating and the survey file; no settings"),
        "viewer": ("View", "read only: questionnaire, settings, preview; no downloading data, no survey file"),
    }
    ROLES_BY_KIND_EN = {
        "live": {
            "admin": ("Admin", "everything: settings, people involved and roles"),
            "editor": ("Edit", "edit and present questions; no settings"),
            "viewer": ("View", "watch only: read questions and results"),
        },
        "interview": {
            "admin": ("Admin", "everything: settings, people involved and roles"),
            "editor": ("Edit", "edit the guide and conduct interviews; no settings"),
            "viewer": ("View", "read the guide and go through the interview view without saving; no interview data"),
        },
    }

    @classmethod
    def roles(cls, kind="survey"):
        """{role: (label, what it may)} in the words of a kind (questionnaire, live vote, guide), in the language of
        the page."""
        from app.lang import english

        if english():
            return cls.ROLES_BY_KIND_EN.get(kind, cls.ROLES_EN)
        return cls.ROLES_BY_KIND.get(kind, cls.ROLES)

    @classmethod
    def roles_for(cls, survey):
        """{role: (label, what it may)} in the words of the survey's kind (questionnaire, live vote, guide)."""
        return cls.roles(getattr(survey, "kind", "survey"))

    @property
    def display_name(self):
        real = (self.user and self.user.name) or self.name or "ORCID user"
        if self.user is None:
            return real
        from app import names

        return names.shown(self.user, real)

    @property
    def is_former(self):
        """The account of this author was deleted: the entry keeps name and affiliation, nobody has access by it."""
        return self.user_id is None


class Response(db.Model):
    """One participant's session. Anonymous: no IP, no user agent.

    Preview runs by researchers are stored as responses with is_preview=True; they are
    never counted, exported, or used for balancing.
    """

    ACTIVE, COMPLETED, DECLINED, SCREENOUT = "active", "completed", "declined", "screenout"
    QUOTAFULL = "quotafull"  # ended at an end of the kind "Quote voll" (flow.END_KINDS)
    EXCLUDED = "excluded"  # ended at an end of the kind "Ausschluss", e.g. after failed attention checks
    ENDED_EARLY = (SCREENOUT, QUOTAFULL, EXCLUDED)  # ended by the flow before the last page
    # a participation without a new page for this long counts as abandoned (Administration > Befragungen,
    # the timeline on Datenerhebung); one rule for both: Response.abandoned
    ABANDON_HOURS = 24

    id: Mapped[int] = mapped_column(primary_key=True)
    # no index of its own: ix_response_counts and ix_response_start_flood begin with it (migration 0088, PERF-10)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"))
    language: Mapped[str] = mapped_column(String(8), default="de")
    # is_preview: not a real participant (test run or dummy); never counted, balanced, or auto-closing
    is_preview: Mapped[bool] = mapped_column(default=False, server_default="0")
    source: Mapped[str] = mapped_column(String(10), default="real", server_default="real")  # real | test | dummy
    status: Mapped[str] = mapped_column(String(10), default=ACTIVE, server_default="active")
    position: Mapped[int] = mapped_column(default=0, server_default="0")  # current page index
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # {item_id (str): answer}
    layout: Mapped[dict | None] = mapped_column(JSON)  # presentation order for this response (runtime.build_layout)
    paradata: Mapped[dict | None] = mapped_column(JSON)  # coarse device categories, if the survey records them
    params: Mapped[dict | None] = mapped_column(JSON)  # URL parameters declared with mode "store" (pseudonymous)
    # params["live_extra"] once more as a column of its own: a further word of a live vote (app/live/audience.py, T-19)
    # is no participation, and every count leaves it out. Read from the JSON, the counts read every row instead of the
    # index ix_response_counts (performance audit 2026-10-18, PERF-02: 50 ms instead of 1.4 ms at 10 000, the platform's
    # count a full scan). Kept in step with params by _live_extra_of_params; a row an older program wrote during a
    # rolling deploy is set by mark_live_extra (housekeeping)
    live_extra: Mapped[bool] = mapped_column(default=False, server_default="0")
    qversion: Mapped[int] = mapped_column(default=1, server_default="1")  # questionnaire version answered
    # participant ID for texts and redirects ({{pid}}), e.g. to link an external web app; see runtime.ensure_layout
    pid: Mapped[str | None] = mapped_column(String(40), unique=True)
    # where the participation came from, estimated from the IP address if the survey asks for it (Survey.geo_ip,
    # app/geoip.py): ISO code of the country and, in Germany, the state key of the element Bundesland. None = not
    # looked up, "" = looked up without a result. The address itself is never stored
    geo_country: Mapped[str | None] = mapped_column(String(2))
    geo_state: Mapped[str | None] = mapped_column(String(2))
    # the hash of the deletion code this participation was shown (Survey.erase_code, app/erasure.py): whoever
    # has the code finds the row by it; the row itself does not tell the code. None = no code was shown
    erase_hash: Mapped[str | None] = mapped_column(String(64))
    # an entry of a diary study (app/diary/base.py): the person it belongs to, and which part it is: {"part": "entry" |
    # module key | "exit", "n": number of the entry within the module, "day": day of the study period, "due": the
    # prompt's time (UTC, ISO) or None when the person started it, "notified": when the phone showed the prompt,
    # "tz": the time zone of the phone, "trigger": "fixed" | "self"}. None for every other participation
    # no foreign key, like enrolment.survey_id; no index of its own: ix_response_diary_started begins with it and
    # holds every row that has one (migration 0088, PERF-10)
    enrolment_id: Mapped[int | None] = mapped_column()
    occasion: Mapped[dict | None] = mapped_column(JSON)
    # occasion["part"] once more as a column of its own, so that the counts of a diary study (Survey.tally,
    # timeline._real_times, diary.entry_tally) filter in the database instead of reading the JSON of every entry
    # (audit 2026-10-11, M10/PF4). Kept in step with occasion by _part_of_occasion; None for every other
    # participation, and for an entry an older program wrote during a rolling deploy (part_expr reads the JSON then)
    part: Mapped[str | None] = mapped_column(String(8))
    # an entry of a diary study (audit 2026-10-11, M1, M2, M5): when the server received it (an entry answered in
    # the app's browser: its completion; one answered without a connection and sent later: the moment it arrived,
    # while started and completed are what the phone says), the prompt's time to the minute (one entry per person,
    # part and prompt: ix_response_prompt), and the random id the app gives each answer (ix_response_uuid: an answer
    # sent twice is stored once). None for every other participation
    received_at: Mapped[datetime | None]
    due_at: Mapped[datetime | None]
    uuid: Mapped[str | None] = mapped_column(String(36))
    # an interview of an interview guide (app/interview/data.py, experimental "Interviews erheben"): {"label", "by",
    # "by_name", "date", "mode", "consent": {"form", "audio"}, "elapsed", "blocks": {block id: seconds},
    # "marks": [{"t", "item", "text"}]}; None for every participation of a questionnaire or a live vote
    interview: Mapped[dict | None] = mapped_column(JSON)
    # what the quota calculations of the flow decided for this participation, once (app/quotas.py):
    # {quota id (str): {"cell": cell id or None, "res": "in" | "full" | "none" | "other" | "over",
    #                   "held": a place is reserved, "done": counted as completed, "marked": marked by quality
    #                   control at completion, the place given back (Survey.quota_drop_marked)}}
    quota: Mapped[dict | None] = mapped_column(JSON)
    # the external sections of the flow this participation left for and came back from (app/external.py):
    # {node id: {"k": key of its return link, "out": first left, "n": times left, "back": came back,
    #            "s": seconds outside, "v": {declared value: what the web app handed back}}}
    external: Mapped[dict | None] = mapped_column(JSON)
    # the categories researchers assigned to this participation's open answers (app/coding.py, schemes in
    # survey.codings): {key: [category id, ...]}; a key missing = not categorised yet. Part of the participation, so
    # it goes with a deletion request, a retention period and the survey (concept K7)
    coding: Mapped[dict | None] = mapped_column(JSON)
    # how the answers came in: None = online, "paper" = a paper questionnaire taken over from a scan (app/paper.py,
    # export column "mode"). A paper sheet has no completion time: started and finished are the moment of taking over
    channel: Mapped[str | None] = mapped_column(String(10))
    # a paper sheet: {"sheet": its number, "run": the print run id, "scanned": first scan (ISO), "checked_by": user id,
    # "checked_at": ISO, "changes": corrections made by hand}; None online
    paper: Mapped[dict | None] = mapped_column(JSON)
    # left for an external section and not back yet: since when (the Feld page counts these)
    outside_since: Mapped[datetime | None]
    last_active_at: Mapped[datetime | None]
    # both with an index: the dashboard of Administration > Befragungen counts by them per period (app/admin/stats.py)
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(index=True)
    # counts the changes of the row. Two requests of one participation that overlap (a page sent twice) both read
    # it before either has stored anything; the one that stores second is refused (StaleDataError) and nothing of
    # it is kept, so it cannot take a second quota place or count a completion twice (app/participate.py)
    version: Mapped[int] = mapped_column(default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}
    # the counts of a survey (Survey.tally, completed_count, export.completion_seconds, the admin list, the footer)
    # read only this index, not the rows: a row holds all answers (5 KB on average), and counting 5000 of them took
    # 23 ms on SQLite, 0.3 ms with the index (audit 2026-10-06, P3)
    # ix_response_outside: the housekeeping looks once a minute for who is outside past the return link
    # (external.sweep_params); only the few rows with outside_since are in it (code review 2026-10-07, D6)
    # ix_response_erase_hash: the page "Antworten löschen" of the platform looks a deletion code up in all surveys
    # (erasure.anywhere); only rows that were shown a code are in it
    # ix_response_start_flood: the start limit of a survey (limits.survey_start_flood) walks the newest real
    # participations of the survey; with this index it reads no row (16 ms -> 0.08 ms at 5000; audit 2026-10-09, N-7)
    # live_extra last: the counts that leave further words of a live vote out still read only the index (PERF-02)
    __table_args__ = (Index("ix_response_counts", "survey_id", "source", "is_preview", "status", "completed_at",
                            "started_at", "live_extra"),
                      Index("ix_response_start_flood", "survey_id", "source", "id", "started_at"),
                      Index("ix_response_outside", "outside_since", sqlite_where=text("outside_since IS NOT NULL"),
                            postgresql_where=text("outside_since IS NOT NULL")),
                      Index("ix_response_erase_hash", "erase_hash", sqlite_where=text("erase_hash IS NOT NULL"),
                            postgresql_where=text("erase_hash IS NOT NULL")),
                      # ix_response_channel: does a survey hold paper questionnaires (export.has_paper, every export and
                      # results computation); only the few rows with a channel are in it (audit 2026-10-22, G-03: 50 ms
                      # at 10 000 participations, reading every row)
                      Index("ix_response_channel", "survey_id", "channel", sqlite_where=text("channel IS NOT NULL"),
                            postgresql_where=text("channel IS NOT NULL")),
                      # ix_response_part: the entries of a diary study by their part (only rows with a part)
                      Index("ix_response_part", "survey_id", "part", sqlite_where=text("part IS NOT NULL"),
                            postgresql_where=text("part IS NOT NULL")),
                      # one entry per person, part and prompt; one row per answer the app sends (its uuid)
                      Index("ix_response_prompt", "enrolment_id", "part", "due_at", unique=True,
                            sqlite_where=text("due_at IS NOT NULL"), postgresql_where=text("due_at IS NOT NULL")),
                      Index("ix_response_diary_started", "enrolment_id", "part", "started_at",
                            sqlite_where=text("enrolment_id IS NOT NULL"),
                            postgresql_where=text("enrolment_id IS NOT NULL")),
                      Index("ix_response_uuid", "enrolment_id", "uuid", unique=True,
                            sqlite_where=text("uuid IS NOT NULL"), postgresql_where=text("uuid IS NOT NULL")))

    survey: Mapped[Survey] = relationship(back_populates="responses")

    @validates("occasion")
    def _part_of_occasion(self, _key, value):
        """Every occasion that is set also sets the column part (None without a part)."""
        part = value.get("part") if isinstance(value, dict) else None
        self.part = str(part)[:8] if part else None
        return value

    @validates("params")
    def _live_extra_of_params(self, _key, value):
        """Every params that is set also sets the column live_extra: only the mark live votes write themselves (True),
        never a URL parameter's value (a string; audit 2026-10-21, B2)."""
        self.live_extra = isinstance(value, dict) and value.get("live_extra") is True
        return value

    @classmethod
    def part_expr(cls):
        """The part of an entry in SQL: the column, else (a row of an older program) occasion["part"], else "entry",
        as (occasion or {}).get("part", "entry") reads it in Python."""
        return db.func.coalesce(cls.part, cls.occasion["part"].as_string(), "entry")

    @classmethod
    def not_live_extra(cls):
        """In SQL: not a further word of a live vote (params["live_extra"], app/live/audience.py, T-19), which is no
        participation of its own: counts of participations leave it out, as the live view and the export do (Ralf,
        2026-10-17: 94 instead of 40 in Administration > Befragungen). On the column live_extra, which ix_response_counts
        holds: the count reads no row (PERF-02)."""
        return cls.live_extra.is_(False)

    @classmethod
    def abandoned(cls, status, started_at, last_active_at, now):
        """A participation still marked active whose last page (else its start) is ABANDON_HOURS or more ago: left
        lying, counted as broken off; a younger one still runs. Other statuses are never abandoned."""
        last = last_active_at or started_at
        return status == cls.ACTIVE and last is not None and now - last >= timedelta(hours=cls.ABANDON_HOURS)


def live_extra_in_params(dialect=None):
    """In SQL: params says it is a further word of a live vote (what the column live_extra mirrors): the JSON value
    true, nothing else. Compared, not cast: a value that is no boolean (a URL parameter of that name) stopped the cast
    on PostgreSQL (audit 2026-10-21, B14). SQLite gives JSON true as 1, so it asks for the JSON type instead.
    PostgreSQL compares the JSON value as it is written: taken as a string (->>) the text "true" of a URL parameter
    reads like the boolean, as JSON it is "true" with its quotes (seen with the suite on PostgreSQL, 2026-11-29)."""
    dialect = dialect or db.session.get_bind().dialect.name
    if dialect == "sqlite":
        return db.func.coalesce(db.func.json_type(Response.params, "$.live_extra") == "true", False)
    return db.func.coalesce(db.cast(Response.params["live_extra"], db.Text) == "true", False)


def mark_live_extra():
    """Sets live_extra on the further words of live votes an older program stored without it (during a rolling deploy
    the participant container not yet restarted runs the old code; migration 0087 set the ones before). Reads only
    the rows of live votes; returns how many it set. Housekeeping, hourly (lifecycle._rare_sweeps)."""
    live = db.select(Survey.id).where(json_given(Survey.live))
    n = db.session.execute(db.update(Response).where(
        Response.survey_id.in_(live), Response.live_extra.is_(False), live_extra_in_params())
        .values(live_extra=True).execution_options(synchronize_session=False)).rowcount or 0
    db.session.commit()  # commit: job
    return n
