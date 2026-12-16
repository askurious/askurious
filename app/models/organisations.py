"""Organisations with their members, links, places and settings; supervisors, deleted accounts, contacts.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint, select
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import utcnow
from app.models.users import User


class OrgFoundLink(db.Model):
    """A founding link (app/org_links.py): one new person creates an organisation and becomes its admin. used_at is set
    when the organisation is created. Only the hash of the token is stored. No foreign keys, like sign_up_link: the rows
    go in code (the sweep)."""

    __tablename__ = "org_found_link"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    max_accounts: Mapped[int]  # of the new organisation
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    org_id: Mapped[int | None]  # what came of it
    used_by_id: Mapped[int | None]


class OrgSeatRequest(db.Model):
    """A request of an organisation's admin for more places (accounts at home there, Organisation.max_accounts;
    app/org_seats.py, Philipp 2026-11-13): a short reason, the number of places at the time; a site admin grants it
    with a number of their own (None: no limit) or refuses it. No foreign keys, like org_found_link: the rows go with
    the organisation (orgs.delete), and the number of the person stays when the account goes."""

    __tablename__ = "org_seat_request"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(index=True)
    by_id: Mapped[int | None]
    reason: Mapped[str] = mapped_column(Text, default="")
    seats_before: Mapped[int | None]  # Organisation.max_accounts when asked
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | granted | refused
    seats_after: Mapped[int | None]  # granted: the new max_accounts (None: no limit)
    decided_by_id: Mapped[int | None]
    decided_at: Mapped[datetime | None]


class Organisation(db.Model):
    """An organisation (app/orgs.py, konzept-abteilungen-2026-10-15.md, Ralf 2026-10-15): a department, chair,
    institute or company above the groups. A fence, not an access: people, groups, surveys and designs belong to one,
    and sharing, searching and "for everyone" end at its edge; the one gap is the personal entry in a survey. The
    organisation everything started in has the key "main". The caps (kinds_cap, may_create, max_accounts, the two
    switches for invitations across the fence, the type for new accounts) are set by site admins only."""

    __tablename__ = "organisation"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str | None] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))  # short, for the platform's pages
    # the full name for the texts of surveys (consent, privacy notes, Zenodo; Ralf 2026-10-16), e.g. "Lehrstuhl für
    # Kommunikationswissenschaft, RWTH Aachen University"; empty: the short name
    long_name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="")
    kinds_cap: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))  # as UserLogin.kinds; None = all four
    may_create: Mapped[bool | None]  # False: no member whose home it is creates surveys
    max_accounts: Mapped[int | None]
    invite_out: Mapped[bool] = mapped_column(default=True)  # members may bring people from outside into surveys
    invite_in: Mapped[bool] = mapped_column(default=True)  # members may be brought into surveys of others
    # who brings in people from outside (app/orgs.py SCOPES; migration 0097): "create" | "admins" | "platform";
    # None = "create". invite_scope by site admins, invite_scope_own by the organisation's admins, only stricter
    invite_scope: Mapped[str | None] = mapped_column(String(10))
    invite_scope_own: Mapped[str | None] = mapped_column(String(10))
    # whether members see each other's names (app/names.py; migration 0099): "shown" | "hidden" | "admins" (its admins
    # decide with names_hidden_own); None = "shown"
    names_mode: Mapped[str | None] = mapped_column(String(10))
    names_hidden_own: Mapped[bool | None]
    basis: Mapped[str] = mapped_column(String(300), default="")  # contract or legal basis, site admins only
    default_type_id: Mapped[int | None] = mapped_column(ForeignKey("account_type.id", ondelete="SET NULL"), index=True)
    # the user types its admins may give (ids of AccountType); None = all that are not hidden (A16, migration 0072)
    allowed_types: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    # the organisation's admins switched the program access off for the accounts at home here (app/api_tokens.py,
    # api-konzept.md E13): their tokens stop at once and no new ones are made
    api_off: Mapped[bool] = mapped_column(default=False, server_default="0")
    # the organisation's admins switched the scope texts:ai off (MCP concept E9): no AI agent of these accounts gets
    # answer texts or transcripts for coding, whatever the token says
    agent_data_off: Mapped[bool] = mapped_column(default=False, server_default="0")
    # the organisation's admins ask every account at home here for a second factor (orgs.factor_required,
    # Ralf 2026-12-16): a password alone no longer signs in, and a browser signed in without a code sets one up first
    factor_required: Mapped[bool] = mapped_column(default=False, server_default="0")
    # The organisation design, light and dark (app/org_designs.py, konzept-org-designs-2026-10-19.md, Ralf 2026-10-19):
    # a whole theme with preset "org" (app/theme.py), made by the organisation's admins; new surveys start with it and
    # members choose it, a copy each time. The templates are what site admins uploaded as a starting point for them.
    # The former columns themes (the "RWTH" tick), theme_light and theme_dark went with migration 0091.
    design_light: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    design_dark: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    template_light: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    template_dark: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    from_group_name: Mapped[str] = mapped_column(String(80), default="")  # made from this group (Ralf, A23)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    members: Mapped[list["OrganisationMember"]] = relationship(
        back_populates="org", cascade="all, delete-orphan", order_by="(OrganisationMember.role, OrganisationMember.id)")


class OrgAlias(db.Model):
    """The number a person has in an organisation that hides names (app/names.py, E16): shown as "Mitglied 12" to
    other members, given once and kept. No foreign keys, like group_join_link: the rows go in code with the account
    (accounts.delete) and the organisation (orgs.delete)."""

    __tablename__ = "org_alias"
    __table_args__ = (UniqueConstraint("org_id", "user_id", name="uq_org_alias_person"),
                      UniqueConstraint("org_id", "number", name="uq_org_alias_number"))

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(index=True)
    user_id: Mapped[int] = mapped_column(index=True)
    number: Mapped[int]


class FindCount(db.Model):
    """How often the people of an organisation picked an entry of the function search (app/find.py): only the key of
    the function (a page, tab, settings block or element type) and a number. No person, no time and never a survey or
    a question (Funktionssuche 2026-12-07, E9, E10). People without an organisation share the rows without org_id.
    No foreign key, like org_alias: the rows go with the organisation in code (orgs.delete)."""

    __tablename__ = "find_count"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_find_count_org_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int | None] = mapped_column(index=True)
    key: Mapped[str] = mapped_column(String(80))
    n: Mapped[int] = mapped_column(default=0, server_default="0")


class OrgJoinUse(db.Model):
    """An invitation to join an organisation that was taken (org_admin.join_token): only a digest of the link and the
    time, so that the same link does not bring the account in a second time, after it was removed (security check
    2026-12-13). Rows older than the links' lifetime go (org_admin.note_join_use)."""

    __tablename__ = "org_join_use"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    used_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class PersonRow:
    """A row that names a person (app/people_keys.py): `account` is the account once the person has signed in, None
    while it is only kept for an iD added before (User.pending) or the account was deleted. `orcid` is the account's
    iD (None without ORCID or account); the key column of that name went with migration 0085, setting it names the
    account of an iD (a pending one if it never signed in)."""

    @hybrid_property
    def orcid(self):
        user = self.user
        return user.orcid if user is not None else None

    @orcid.inplace.setter
    def _orcid_setter(self, key):
        from app import people_keys

        if key:  # an empty key names nobody: user_id given beside it stays
            self.user = people_keys.account(key, getattr(self, "name", "") or "")

    @orcid.inplace.expression
    @classmethod
    def _orcid_expression(cls):
        return select(User.orcid).where(User.id == cls.user_id).scalar_subquery()

    @property
    def account(self):
        user = self.user
        return user if user is not None and not user.pending else None

    @property
    def signed_up(self):
        return self.account is not None

    @property
    def orcid_id(self):
        """The person's ORCID iD for links and exports, or None (an account without ORCID, a deleted account, or a
        person whose organisation hides names from the viewer, app/names.py)."""
        user = self.user
        if user is None or not user.has_orcid:
            return None
        from app import names

        return None if names.is_hidden(user) else user.orcid


class OrganisationMember(PersonRow, db.Model):
    """A person in an organisation, by ORCID iD like the members of groups. Role "admin" or "member"; is_home: the
    organisation whose admins manage the account (at most one per person; without such a row the home is "main").
    Members of the groups of an organisation belong to it too, without a row (app/orgs.py)."""

    __tablename__ = "organisation_member"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organisation.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="member")  # admin | member
    is_home: Mapped[bool] = mapped_column(default=False)
    valid_until: Mapped[datetime | None]  # a further membership with an end (not the home)
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    org: Mapped[Organisation] = relationship(back_populates="members")
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])


class SiteSetting(db.Model):
    """A setting of the platform that a site admin changes in the administration, not in the server's
    configuration: "every person may sign in with ORCID" (app/signin.py), and markers of data taken over once."""

    __tablename__ = "site_setting"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), default="")
    changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccountSupervisor(db.Model):
    """A person who supervises an account (app/account_types.py, N10): admin of every survey the account creates, told
    before its end. Several per account (Ralf 2026-10-18, migration 0081); UserLogin.supervisor_id mirrors the first
    for the code before."""

    __tablename__ = "account_supervisor"
    __table_args__ = (UniqueConstraint("user_id", "supervisor_id", name="uq_account_supervisor"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    supervisor_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # an admin of an organisation who made themself the supervisor only asked: no admin of new surveys until the
    # person confirms on "Konto" (account_types.request_supervision, migration 0121)
    pending: Mapped[bool] = mapped_column(default=False, server_default="0")


class DeletedAccount(db.Model):
    """What stays of a deleted account: its registration number and its internal id, so neither is ever given
    again, and when and by whom ("self" | "admin") it was deleted. Nothing about the person.

    The id matters for safety: SQLite gives the id of a deleted last row to the next one, and a browser that
    still holds the "stay signed in" cookie of the deleted account would then be signed in as the new person."""

    __tablename__ = "deleted_account"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(index=True)  # the former User.id; deliberately no foreign key
    number: Mapped[int | None] = mapped_column(index=True)
    deleted_at: Mapped[datetime] = mapped_column(default=utcnow)
    by: Mapped[str] = mapped_column(String(10), default="self")


class OrgDeletion(db.Model):
    """An account an organisation admin marked for deletion (app/org_delete.py, org-personen-loeschen-konzept.md):
    blocked from the mark on, deleted by the hourly sweep at due_at unless taken back. choices: what becomes of what
    belongs to the person alone, {"heir": user id (the preset), "items": {"s<survey id>" | "d<design id>": "delete" |
    "<user id>"}, "confirm": ["s<survey id>", ...]} (deleting a survey with real participations needs its tick)."""

    __tablename__ = "org_deletion"

    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    org_id: Mapped[int] = mapped_column(index=True)  # no foreign key, as Design.org_id
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    requested_at: Mapped[datetime] = mapped_column(default=utcnow)
    due_at: Mapped[datetime] = mapped_column(index=True)
    choices: Mapped[dict] = mapped_column(JSON, default=dict)
    open_points: Mapped[list | None] = mapped_column(JSON)  # what kept the sweep from deleting at due_at


class Contact(PersonRow, db.Model):
    """Cached "friends": researchers a user has invited or worked with, for quick re-invites.

    The contact may not have an account yet, so we keep the ORCID iD and a cached name.
    """

    __table_args__ = (UniqueConstraint("owner_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    name: Mapped[str] = mapped_column(String(200), default="")
    last_used_at: Mapped[datetime] = mapped_column(default=utcnow)

    owner: Mapped[User] = relationship(foreign_keys=[owner_id], back_populates="contacts")
