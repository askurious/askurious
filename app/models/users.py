"""Researchers' accounts and what gives access in their name: invitations, join links, tokens for data and
AI agents, interviewer links.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime
from typing import TYPE_CHECKING

from flask_login import UserMixin
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import _default_mode, is_orcid, utcnow

if TYPE_CHECKING:  # named in annotations only; SQLAlchemy finds the class by its name
    from app.models.organisations import Contact


class User(UserMixin, db.Model):
    """A researcher. Identified by ORCID iD; participants never have accounts."""

    id: Mapped[int] = mapped_column(primary_key=True)
    orcid: Mapped[str | None] = mapped_column(String(19), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    affiliation: Mapped[str] = mapped_column(String(300), default="")
    is_admin: Mapped[bool] = mapped_column(default=False)
    # Registration number: 1 = first researcher who signed in, then 2, 3, ...; never reused
    number: Mapped[int | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # the domain the account was made under (askurious.de, polltergeist.de; _created_host): for a later split into
    # one database per brand (datenbank-je-marke-konzept.md, migration 0029); None for accounts from before
    created_host: Mapped[str | None] = mapped_column(String(253))
    last_login_at: Mapped[datetime | None]
    # Version of licence.md the researcher accepted (None = not yet); see app/terms.py
    terms_version: Mapped[str | None] = mapped_column(String(20))
    terms_accepted_at: Mapped[datetime | None]
    # the experimental features a site admin switched on for this person (keys of app/experimental.FEATURES; until
    # 2026-10-05 the person ticked them on the page "Konto"); groups and "for everyone": ExperimentGrant
    experiments: Mapped[list | None] = mapped_column(JSON)
    # the old single tick for all experimental features (until October 2026); carried over into `experiments`
    # by the start of that time, false on every account since then and no longer read
    experimental_legacy: Mapped[bool] = mapped_column("experimental", default=False)
    # the switch "Lernhilfen" on the page "Konto" (app/learning.py): reasons at decisions, reading aids at statistics,
    # the method finder; on for new accounts, off for those that existed before (migration 0004)
    learning_aids: Mapped[bool] = mapped_column(default=True, server_default="0")
    # the switch "Generative KI nutzen" on the page "KI-Nutzung" (app/ai_access.py, ki-nutzung-seite-konzept.md E4):
    # off, Askurious shows no AI functions and AI notes to this person and sends nothing of theirs to AI services
    ai_enabled: Mapped[bool] = mapped_column(default=True, server_default="1")
    # the folds "Warum?" this person chose "Nicht mehr zeigen" for (keys of app/learning.REASONS; migration 0015);
    # emptied by "Ausgeblendete Erklärungen wieder zeigen" on "Konto"
    learning_hidden: Mapped[list | None] = mapped_column(JSON)
    # the look of the researchers' pages for this person (app/display.py): light/dark, colour style, text size;
    # empty = Askurious as it comes, light or dark after the device (migration 0005); new accounts start "Hell"
    # (Ralf, 2026-10-05), accounts from before keep what they had. Beside the look it keeps the language ("lang"),
    # the mail notices ("mail_notices") and when the person last heard that others added them to a group or survey
    # ("joins_seen", app/join_notices.py: "" for a new account, so it hears once of what came before its first page)
    display: Mapped[dict | None] = mapped_column(JSON, default=lambda: {"mode": _default_mode(), "joins_seen": ""})
    # the newest blog entry this person had seen, for the dashboard line "Neu in den Neuigkeiten" (migration 0038);
    # the line is gone (Ralf, 2026-10-10), the column stays unused so no migration is needed
    blog_seen_at: Mapped[datetime | None]
    # the setup assistant after the first sign-in (app/account_setup.py, konto-einrichtung-konzept.md, Ralf 2026-10-18):
    # true for an account made from then on until the person finishes or ends it; accounts from before never see it
    setup_due: Mapped[bool] = mapped_column(default=False, server_default="0")
    # an account kept for an ORCID iD someone added before its first sign-in (app/people_keys.py,
    # konto-schluessel-plan.md B2): no number yet, in no list of accounts; the first sign-in with ORCID makes it whole
    pending: Mapped[bool] = mapped_column(default=False, server_default="0")

    contacts: Mapped[list["Contact"]] = relationship(
        foreign_keys="Contact.owner_id", back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def display_name(self):
        """The name the signed-in person sees: "Mitglied 12" when this person's organisation hides names
        (app/names.py)."""
        from app import names

        return names.shown(self, self.name or "ORCID user")

    @property
    def experimental(self):
        """Whether any experimental feature is on for this person (app/experimental.py)."""
        from app import experimental

        return bool(experimental.active(self))

    @experimental.setter
    def experimental(self, on):
        """All experimental features on or off at once (tests, and code from before one tick per feature)."""
        from app import experimental

        self.experiments = list(experimental.KEYS) if on else []

    @property
    def has_orcid(self):
        return is_orcid(self.orcid)

    def get_id(self):
        """What the session and the "stay signed in" cookie hold: the id, the account's session version and the id
        of this sign-in session (app/sessions.py), and when known its authenticated sign-in method. Raising the
        version (new password, "überall abmelden") ends every
        session at once; closing the session row ("Abmelden") ends this one with all copies of its cookies
        (auth.load_user)."""
        from app import sessions
        from app.models.signin import UserLogin  # defined after User (signin.py imports nothing from here)
        from flask import has_request_context, session

        row = db.session.get(UserLogin, self.id)
        token = f"{self.id}.{(row.session_version or 0) if row is not None else 0}.{sessions.current_sid()}"
        via = session.get("signed_in_via") if has_request_context() else None
        # Flask-Login signs this value in its remember cookie too. Preserve the proof of ORCID across restore.
        return token + "." + via if via in ("orcid", "password", "password+code", "link", "passkey") else token


class MemberInvite(db.Model):
    """An invitation by e-mail address to a survey or a group (app/invites.py), only with mail switched on: the
    person gets a link, signs in with ORCID or sets a password, and becomes a member with the role chosen. Only the
    hash of the token is stored; the row goes once the link is used, withdrawn, or expired (INVITE_DAYS), with the
    survey or group, and with the account that invited (account deletion)."""

    __tablename__ = "member_invite"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign keys, like participant_handover: the rows go in code with the survey (lifecycle.delete), the group
    # (groups.remove) and the account that invited (accounts.delete)
    survey_id: Mapped[int | None] = mapped_column(index=True)
    group_id: Mapped[int | None] = mapped_column(index=True)
    role: Mapped[str] = mapped_column(String(10))
    email: Mapped[str] = mapped_column(String(254), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    # an invitation of a list whose links the inviter passed on himself (Sammeleinladung without mail,
    # app/bulk_invites.py): it can be accepted also while mail is off
    handed_out: Mapped[bool | None]
    # a personal link of "Mehrere Personen per Link einladen" (app/invite_links.py, Ralf 2026-11-20): the name it is
    # meant for (email may then be ""), and the day the access ends (end of that day, naive UTC); None for the others
    name: Mapped[str | None] = mapped_column(String(200))
    access_until: Mapped[datetime | None]


class GroupJoinLink(db.Model):
    """A link to join a group (app/joinlinks.py, gruppen-freischaltung-konzept.md E5-E8): whoever opens it and signs
    in becomes a member, until it expires, is used `max_uses` times or is revoked. A lead with the right to create
    surveys makes them for the role "member"; a site admin makes one for the role "lead", used once, to give a group
    its lead. Only the hash of the token is stored."""

    __tablename__ = "group_join_link"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign keys, like member_invite: the rows go in code with the group (groups.remove) and the account that
    # made them (accounts.delete)
    group_id: Mapped[int] = mapped_column(index=True)
    role: Mapped[str] = mapped_column(String(10), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    max_uses: Mapped[int] = mapped_column(default=30)
    uses: Mapped[int] = mapped_column(default=0)
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]


class DataToken(db.Model):
    """A read token for the data of one survey (app/data_access.py): R or Python fetch the CSV, the .rds file or the
    codebook with it, as the buttons of the export page give them. Only the hash of the token is stored; the token
    itself is shown once. It works while it has not expired and its person may download the data of the survey
    (role "Bearbeiten" or "Admin", checked at every request) with an account that is not blocked. Revoking removes
    the row."""

    __tablename__ = "data_token"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign keys, like member_invite: the rows go in code with the survey (lifecycle.delete) and the account
    # (accounts.delete), and a process of the code before, still running during a rolling deploy, deletes either
    # without a key it does not know standing in its way
    survey_id: Mapped[int] = mapped_column(index=True)
    user_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]


class AgentToken(db.Model):
    """A personal token of the AI agent interface (app/agent_access.py, app/mcp.py; experimental "agent"): an agent
    such as Claude Code reads the questionnaires of its person, with the scope "edit" changes drafts and with "create"
    also makes new ones. Only the hash is stored; the token is shown once. It works while it has not expired, the feature is on for its person and
    their account may sign in; the role in each survey is checked at every call. `surveys`: the survey ids it is
    limited to, or None for all of the person's surveys. Revoking removes the row."""

    __tablename__ = "agent_token"
    READ, EDIT, CREATE = "read", "edit", "create"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign key, like data_token: the rows go in code with the account (accounts.delete, account_access.revoke)
    user_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(10), default="read")
    # whether its agent may generate images (generate_image): the only tool that sends something to a model of the
    # platform, so its own tick, off unless chosen
    images: Mapped[bool] = mapped_column(default=False, server_default="0")
    surveys: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]


class ApiToken(db.Model):
    """A personal token of the programme access (app/api_tokens.py, app/api/; concept api-konzept.md, E3 to E5):
    a script or a program reads under /api/v1 what its person may read, within the token's scopes ("surveys:read",
    "data:read", ...; app/api_tokens.SCOPES), and the MCP endpoint takes its agent scopes. It replaces the read tokens
    (data_token) and the agent tokens (agent_token); those keep working until they expire. Only the hash is stored;
    the token is shown once. The role in each survey is checked at every request. `surveys`: the survey ids it is
    limited to, or None for all of the person's surveys. Revoking removes the row."""

    __tablename__ = "api_token"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign key, like agent_token: the rows go in code with the account (accounts.delete, account_access.revoke)
    user_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON)
    surveys: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    # made for a program registered by the platform's admins (OAuth 2.1, app/oauth.py), None for one made by hand
    client_id: Mapped[int | None] = mapped_column(index=True)


class OAuthClient(db.Model):
    """A program the platform's admins registered for OAuth 2.1 (app/oauth.py; api-konzept.md E3): a person signs in
    there through Askurious, agrees on a page of their own, and the program gets a token of the programme access for
    that person (ApiToken.client_id). Public clients with PKCE only: no client secret. `redirect_uris`: the addresses
    the program may be sent back to, exactly as registered."""

    __tablename__ = "oauth_client"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    redirect_uris: Mapped[list] = mapped_column(JSON)
    scopes: Mapped[list] = mapped_column(JSON)  # the scopes it may ask for at most
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    active: Mapped[bool] = mapped_column(default=True, server_default="1")


class OAuthCode(db.Model):
    """An authorisation code of OAuth 2.1, given once a person agreed, valid for minutes and taken once (only its hash
    is stored)."""

    __tablename__ = "oauth_code"

    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    client_id: Mapped[int] = mapped_column(index=True)
    user_id: Mapped[int] = mapped_column(index=True)
    redirect_uri: Mapped[str] = mapped_column(String(500))
    scopes: Mapped[list] = mapped_column(JSON)
    surveys: Mapped[list | None] = mapped_column(JSON)
    challenge: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]


class InterviewerAccess(db.Model):
    """A personal link of one interviewer for one interview guide (app/interviewer.py; concept
    konzept-interviewer-zugang-2026-10-15.md, Ralf 2026-10-15): whoever opens it conducts interviews of that guide
    without an account and sees only their own (Response.interview["access"]). The link alone is the key; only its
    hash is stored, and it is shown once. `revision` changes when the access is blocked, gets a new link or its
    devices are signed out, so that every session of it ends with its next request. `devices`: the browsers that
    opened it, [{"id", "kind", "first", "last"}], at most `max_devices`. The rights (`may_record`,
    `may_transcribe`, `may_code`) change on the page "Interviews" without a new link: the server reads them with every
    request, and neither the revision nor a session changes with them. Without `may_interview` the link only codes:
    no interview to begin, record or transcribe (the server refuses them). `may_code` ("Interviews kodieren"):
    "none", "own" (its own interviews) or "all" (all interviews of an analysis it is assigned to; Ralf 2026-10-28).
    `show_learning` ("Lernhilfen zeigen", on by default, Ralf 2026-10-29): its sessions see the learning aids
    (app/learning.py, on) as a researcher with the switch on. `may_see` (Ralf 2026-11-05): "own" (its own interviews
    only), "all" (also every other interview of the guide, only to read: app/interviewer.py, read) or "results" (also
    the guide's results page, app/interview/results.py; never the export, the settings or the guide)."""

    __tablename__ = "interviewer_access"
    CODE_NONE, CODE_OWN, CODE_ALL = "none", "own", "all"
    SEE_OWN, SEE_ALL, SEE_RESULTS = "own", "all", "results"

    id: Mapped[int] = mapped_column(primary_key=True)
    # no foreign keys, like data_token: the rows go in code with the guide (lifecycle.delete); the account that made
    # one only loses its name there (accounts.delete)
    survey_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    revision: Mapped[str] = mapped_column(String(32))
    blocked: Mapped[bool] = mapped_column(default=False)
    may_interview: Mapped[bool] = mapped_column(default=True, server_default="1")
    may_record: Mapped[bool] = mapped_column(default=True)
    may_transcribe: Mapped[bool] = mapped_column(default=True)
    may_code: Mapped[str] = mapped_column(String(8), default="none", server_default="none")
    show_learning: Mapped[bool] = mapped_column(default=True, server_default="1")  # "Lernhilfen zeigen" (0108)
    may_see: Mapped[str] = mapped_column(String(8), default="own", server_default="own")  # Sichtrecht (0111)
    max_devices: Mapped[int] = mapped_column(default=3)
    devices: Mapped[list | None] = mapped_column(JSON)
    hints_version: Mapped[str | None] = mapped_column(String(20))
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_by_name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
