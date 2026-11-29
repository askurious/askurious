"""The construct toolbox: tags, constructs, submissions, citations, sync, picks, shortlists.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import utcnow
from app.models.users import User
from app.models.surveys import ConstructGroupShare, ConstructShare


construct_tag = db.Table(
    "construct_tag",
    db.Column("construct_id", ForeignKey("construct.id"), primary_key=True),
    db.Column("tag_id", ForeignKey("tag.id"), primary_key=True),
)


class Tag(db.Model):
    """A classification of constructs within a facet, e.g. art:einstellung, thema:technik, fach:psychologie."""

    id: Mapped[int] = mapped_column(primary_key=True)
    facet: Mapped[str] = mapped_column(String(20), index=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)  # "<facet>:<name>"
    name: Mapped[str] = mapped_column(String(80))


class Construct(db.Model):
    """A validated instrument from the construct toolbox.

    `spec` holds the item template ({"type", "code", "config", "texts": {lang: …}}); inserting a
    construct copies it into an ordinary item. Seed constructs come from the construct catalogue
    (app/construct_catalog.py) and are updated when their seed_version increases; surveys keep the copy they were
    built from."""

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    short: Mapped[str] = mapped_column(String(300), default="")

    # the organisation it belongs to (app/orgs.py, konzept-abteilungen-2026-10-15.md): a fence, not an access; None =
    # the organisation everything started in. No foreign key: the column is added to a table with triggers without
    # copying it, and an organisation is only deleted once nothing belongs to it (migration 0071)
    org_id: Mapped[int | None] = mapped_column(index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    authors: Mapped[str] = mapped_column(String(300), default="")
    year: Mapped[int | None]
    citation: Mapped[str] = mapped_column(Text, default="")
    doi: Mapped[str] = mapped_column(String(200), default="")
    scoring: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    spec: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="review")  # review | verified
    visibility: Mapped[str] = mapped_column(String(20), default="public")  # public | private (own constructs, later)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True)
    seed_version: Mapped[int] = mapped_column(default=0)
    # where it comes from: "catalog" (the construct catalogue, app/construct_catalog.py) or "instance" (made on this
    # installation: linked elements, accepted submissions); with "catalog" the catalogue's version ("4.0", major =
    # seed_version) and the release of the snapshot it was last taken from (migration 0117)
    source: Mapped[str] = mapped_column(String(20), default="instance", server_default="instance")
    version: Mapped[str | None] = mapped_column(String(20))
    catalog_release: Mapped[str | None] = mapped_column(String(40))
    # the fingerprint of what the catalogue wrote last (constructs.row_fingerprint): differs once the construct was
    # changed on this installation, which a newer version of the catalogue then does not overwrite (migration 0120)
    catalog_hash: Mapped[str | None] = mapped_column(String(64))
    search_text: Mapped[str] = mapped_column(Text, default="")  # flattened text for the LIKE fallback
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    tags: Mapped[list[Tag]] = relationship(secondary=construct_tag, order_by="Tag.slug")
    # linked elements only (app/linked.py): the groups it is shared with
    group_shares: Mapped[list["ConstructGroupShare"]] = relationship(cascade="all, delete-orphan")
    person_shares: Mapped[list["ConstructShare"]] = relationship(cascade="all, delete-orphan")

    @property
    def languages(self):
        return list((self.spec or {}).get("texts", {}))

    @property
    def n_items(self):
        config = (self.spec or {}).get("config", {})
        return len(config.get("statements") or config.get("pairs") or []) or 1

    @property
    def points(self):
        return (self.spec or {}).get("config", {}).get("points")

    @property
    def author_year(self):
        return f"{self.authors} ({self.year})" if self.year else self.authors


class ConstructSubmission(db.Model):
    """A linked element (app/linked.py) submitted for the construct toolbox (app/submissions.py). The operator asks
    back, rejects with a reason or accepts: accepting makes a new toolbox construct (`toolbox_key`) as a copy; the
    linked element and its uses stay as they are. `fields` holds what the submitter gave (description, citation,
    doi, scoring, reverse, answer to a question); `seen` is False while the submitter has not seen the latest
    decision."""

    __tablename__ = "construct_submission"
    SUBMITTED, QUESTION, ACCEPTED, REJECTED = "submitted", "question", "accepted", "rejected"
    OPEN = (SUBMITTED, QUESTION)

    id: Mapped[int] = mapped_column(primary_key=True)
    construct_id: Mapped[int] = mapped_column(ForeignKey("construct.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    state: Mapped[str] = mapped_column(String(12), default="submitted", index=True)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")  # the operator's question or reason
    toolbox_key: Mapped[str] = mapped_column(String(60), default="")
    # None: submitted to the operator for the toolbox; else proposed to this organisation for a construct of its own
    # (app/org_constructs.py, migration 0119)
    org_id: Mapped[int | None] = mapped_column(index=True)
    seen: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]

    construct: Mapped["Construct"] = relationship()
    user: Mapped[User | None] = relationship()


class ConstructCitation(db.Model):
    """A publication that used a toolbox construct (app/citations.py): an article or a data set, by DOI, with the
    metadata doi.org gave when it was entered. Entered by researchers for their survey (`survey_id`; it then counts
    for every toolbox construct in it) or by the operator at the construct."""

    __tablename__ = "construct_citation"
    __table_args__ = (UniqueConstraint("construct_id", "doi"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    construct_id: Mapped[int] = mapped_column(ForeignKey("construct.id", ondelete="CASCADE"), index=True)
    doi: Mapped[str] = mapped_column(String(200))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # title, authors [[family, given]], year, journal, kind
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("survey.id", ondelete="SET NULL"), index=True)
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ConstructSync(db.Model):
    """One look at the construct catalogue (app/construct_sync.py): a nightly or manual sync, an uploaded manifest, or
    going back to an earlier one. status "applied" carries the manifest the installation took (the last of them is the
    active catalogue, construct_catalog.active()); "preview" one fetched and shown before taking it; "unchanged" and
    "failed" only that and when. No personal data: who clicked is not kept (the audit log has the admin's action)."""

    APPLIED, PREVIEW, UNCHANGED, FAILED = "applied", "preview", "unchanged", "failed"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    trigger: Mapped[str] = mapped_column(String(20))  # auto | manual | upload | undo
    status: Mapped[str] = mapped_column(String(20), index=True)
    release: Mapped[str | None] = mapped_column(String(40))
    commit: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(500), default="")
    signature: Mapped[str] = mapped_column(String(300), default="")  # the trusted comment of a verified signature
    changes: Mapped[list | None] = mapped_column(JSON)  # [{key, kind, name, before, after}] against the active one then
    manifest: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str] = mapped_column(Text, default="")


class ConstructPick(db.Model):
    """A construct starred by a researcher as a favourite: favourites are the constructs the questionnaire
    editor lists without a search (constructs.sidebar). `used_at` (last inserted) is no longer written or read:
    the list is filled up by how often a construct occurs in the surveys (constructs.counts)."""

    __tablename__ = "construct_pick"
    __table_args__ = (UniqueConstraint("user_id", "construct_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    construct_id: Mapped[int] = mapped_column(ForeignKey("construct.id", ondelete="CASCADE"), index=True)
    starred: Mapped[bool] = mapped_column(default=False)
    used_at: Mapped[datetime | None]


class ConstructShortlist(db.Model):
    """One entry of a curated "Schnellbox" of the questionnaire editor (app/shortlist.py, konzept-konstrukt-schnellbox-
    2026-10-16.md, K1): the list of an organisation, kept by its admins, or with org_id empty the platform's list, kept
    by site admins, which holds for every organisation without a list of its own. By construct key (a toolbox construct
    taken out of the toolbox is simply left out), in the order of `position`."""

    __tablename__ = "construct_shortlist"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no database key: SQLite's table copies of "organisation" would leave it pointing at a temporary table; orgs.delete
    # takes the rows along (as agent_token, migration 0065)
    org_id: Mapped[int | None] = mapped_column(index=True)
    key: Mapped[str] = mapped_column(String(80))
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
