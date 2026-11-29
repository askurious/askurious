"""Signing in: user types, logins, sessions, passkeys, tokens, grants and sign-up links.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import utcnow


class AccountType(db.Model):
    """A user type (app/account_types.py, konzept-nutzertypen-2026-10-15.md): a template site admins keep under
    Administration > Personen, taken over once when an account comes in: its period, its survey types
    (app/kind_access.py), whether it may create surveys, whether it has a supervisor, and how long after its end the
    account is kept. Seeded with five types (key); further ones have no key."""

    __tablename__ = "account_type"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str | None] = mapped_column(String(20), unique=True)
    # the organisation the type belongs to (Ralf 2026-10-16: types per organisation, each starts with "Mitarbeitende"
    # only); None = the organisation everything started in (app/orgs.py, migration 0075)
    org_id: Mapped[int | None] = mapped_column(index=True)
    name_de: Mapped[str] = mapped_column(String(80))
    name_en: Mapped[str] = mapped_column(String(80), default="")
    # "" without end; "m:4" / "w:6" months or weeks from the start; "m:" / "w:" the number is given at the invitation;
    # "d:" a fixed end date given at the invitation (courses)
    duration: Mapped[str] = mapped_column(String(20), default="")
    kinds: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))  # as UserLogin.kinds; None = all four
    may_create: Mapped[bool | None]  # no longer read since 2026-10-18: "create" in kinds (app/kind_access.py); migration 0080
    supervised: Mapped[bool] = mapped_column(default=False)
    delete_months: Mapped[int | None]  # None: kept after its end until an admin deletes it
    is_default: Mapped[bool] = mapped_column(default=False)  # the type of new accounts
    hidden: Mapped[bool] = mapped_column(default=False)
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class UserLogin(db.Model):
    """What the site keeps about an account besides the person: whether an admin blocked it or lets it create
    surveys (app/accounts.py), and the sign-in with e-mail and password (app/passwords.py). Some columns are
    for later (verified addresses, a second factor); they exist because a new column would need a manual
    ALTER TABLE on every server. No row = an ORCID account nobody changed anything about."""

    __tablename__ = "user_login"
    ACTIVE, PENDING, BLOCKED = "active", "pending", "blocked"

    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(10), default=ACTIVE)
    status_changed_at: Mapped[datetime | None]
    status_changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    # until 2026-10-18 the right to create surveys (None = by groups, True, False); since then the level "create" per type
    # in kinds took its place (app/kind_access.py, migration 0080), and only False is read: an admin's "no", which the
    # sign-in list does not overturn (kind_access.said_no, S17)
    may_create: Mapped[bool | None] = mapped_column(default=None)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)  # lower case; the sign-in name
    email_verified_at: Mapped[datetime | None]  # mailbox confirmation; None for legacy/manual access
    # True: the person typed the address themself on a link's page and no mail confirmed it (mail off); such an
    # address is a sign-in name only, nobody finds the account by it (surveys/people.search_people). None: entered
    # by an admin or an inviter, or from before the column (migration 0129)
    email_self_chosen: Mapped[bool | None]
    password_hash: Mapped[str | None] = mapped_column(String(255))
    password_changed_at: Mapped[datetime | None]
    failed_count: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None]
    # wrong passwords and codes in a row since the last right one (app/passwords.py, audit 2026-10-11 AU3): the pause
    # does not reset it; at passwords.HARD_LIMIT the sign-in with password and code is locked (hard_locked_at) until a
    # site admin releases it, a new password over a one-time link, or passwords.HARD_LOCK has passed
    failed_streak: Mapped[int] = mapped_column(default=0, server_default="0")
    hard_locked_at: Mapped[datetime | None]
    session_version: Mapped[int] = mapped_column(default=0)
    # "open": the account came in by the former limit of open sign-up alone (2026-10-10 to 2026-10-29); no longer
    # written or read (app/signin.py). Mapped until a later migration drops it with the table sign_in_wait.
    came_via: Mapped[str | None] = mapped_column(String(10))
    # the survey types this account may see or edit (app/kind_access.py, konzept-rechte-befragungstypen-2026-10-15.md):
    # only what differs from "edit", e.g. {"live": "view", "diary": "off"}; None = all four types (migration 0067)
    kinds: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # user types with a period (app/account_types.py, konzept-nutzertypen-2026-10-15.md): the type taken over when the
    # account came in; the period waiting for its start (valid_spec, "m:4", "w:6", "d:2027-03-31", until the person
    # sets the password of an account made by an admin); then from when and until when it holds. At valid_until the
    # account is blocked with block_reason "expired" (an admin's block leaves it empty); supervisor: the person who
    # becomes admin of every survey it creates; origin_group: the course it came in through (one-time links by the lead);
    # expiry_noticed: the last advance notice by mail (30, 14 or 3 days)
    account_type_id: Mapped[int | None] = mapped_column(ForeignKey("account_type.id", ondelete="SET NULL"), index=True)
    valid_spec: Mapped[str | None] = mapped_column(String(20))
    valid_from: Mapped[datetime | None]
    valid_until: Mapped[datetime | None] = mapped_column(index=True)
    block_reason: Mapped[str | None] = mapped_column(String(10))
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    origin_group_id: Mapped[int | None] = mapped_column(ForeignKey("workgroup.id", ondelete="SET NULL"), index=True)
    expiry_noticed: Mapped[int | None]
    totp_secret: Mapped[str | None] = mapped_column(String(64))  # unused: too short for the encrypted secret
    # second factor (app/twofactor.py): the TOTP secret encrypted with secrets_box, and the last time step used
    totp_box: Mapped[str | None] = mapped_column(String(255))
    totp_step: Mapped[int | None]
    # backup codes for a lost phone (twofactor.new_backup_codes): SHA-256 hashes as a JSON list, each used once
    totp_backup: Mapped[str | None] = mapped_column(Text)
    # "Passwort vergessen?" on the sign-in page (auth.forgot_password): when the person last asked for a new one-time
    # link; site admins see it under Forschende. Cleared by a new link, a new password or "Anfrage erledigt"
    reset_requested_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LoginSession(db.Model):
    """One sign-in of an account in one browser (app/sessions.py): open until "Abmelden", ending it on the page
    "Konto", a new password or "überall abmelden"."""

    __tablename__ = "login_session"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(index=True)
    label: Mapped[str] = mapped_column(String(60), default="")  # browser and system, coarse ("Firefox · Windows")
    ended_at: Mapped[datetime | None]


class Passkey(db.Model):
    """A passkey of an account (WebAuthn; app/passkeys.py): a third way to sign in besides ORCID and e-mail with
    password, always in addition to one of them. Kept: the credential's id and public key (base64url; the private
    key never leaves the person's device or its key store), the counter of signatures, the name the person gave it,
    when it was made and last used, and whether it is synchronised (the backup state the device reports). No
    attestation, no make or model of the device. `user_handle`: a random id of the account for the device (32 bytes,
    the same for all passkeys of the account; neither the account's number nor an address)."""

    __tablename__ = "passkey"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str] = mapped_column(String(1400), unique=True)
    public_key: Mapped[str] = mapped_column(Text)
    user_handle: Mapped[str] = mapped_column(String(64))
    sign_count: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(60), default="")
    backed_up: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None]


class AuthToken(db.Model):
    """A one-time link (app/passwords.py): so far "setup", the link a site admin passes on so that someone
    sets their password. Only the hash of the token is stored."""

    __tablename__ = "auth_token"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20), default="setup")
    email: Mapped[str | None] = mapped_column(String(254))  # pending address; not yet a sign-in name
    secret_box: Mapped[str | None] = mapped_column(Text)  # pending password hash/version, never a plaintext password
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccountJob(db.Model):
    """Short-lived encrypted reset requests, including unknown addresses; resolved outside the HTTP request."""
    __tablename__ = "account_job"
    id: Mapped[int] = mapped_column(primary_key=True)
    payload_box: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class SignInGrant(db.Model):
    """A site admin's yes that this account may sign in, whatever the whitelist says (auth._may_sign_in). An
    account without ORCID needs none, a site admin made it. It gets one when it connects an ORCID iD
    (accounts.link_orcid), so that the rules for ORCID iDs do not lock it out afterwards."""

    __tablename__ = "sign_in_grant"

    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    granted_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SignInOrcid(db.Model):
    """An ORCID iD a site admin lets in (Administration > Personen), whether it has an account yet or not
    (app/signin.py). Until October 2026 this list was ALLOWED_ORCIDS in the server's configuration; it is kept here
    since (Ralf, 2026-10-06)."""

    __tablename__ = "sign_in_orcid"

    orcid: Mapped[str] = mapped_column(String(19), primary_key=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"), index=True)
    # the survey types chosen for this iD in "Person hinzufügen" (app/kind_access.py): taken over at its first
    # sign-in; None = the default for new accounts
    kinds: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # the tick "darf eigene Befragungen anlegen" of that dialog (migration 0115); None = NEW_ACCOUNTS_MAY_CREATE
    may_create: Mapped[bool | None]
    # the user type and period chosen for this iD in "Person hinzufügen" (app/account_types.py): taken over at its
    # first sign-in, the period starting then; None = the type for new accounts
    account_type_id: Mapped[int | None] = mapped_column(ForeignKey("account_type.id", ondelete="SET NULL"), index=True)
    valid_spec: Mapped[str | None] = mapped_column(String(20))
    # the organisation this iD comes into at its first sign-in (app/orgs.py); None = the one everything started in
    org_id: Mapped[int | None] = mapped_column(index=True)
    # the registration link this iD came by (app/signup_links.py, migration 0098); None = added by hand
    link_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SignUpLink(db.Model):
    """A registration link of the platform (app/signup_links.py, konzept-organisation-sichtbarkeit-einladungen-2026-10-23.md
    E1-E9): whoever opens it and signs in with ORCID for the first time gets an account at home in `org_id`, with the
    user type and period chosen here, until it expires, is used `max_uses` times or is revoked. Only the hash of the
    token is stored. No foreign keys, like group_join_link: the rows go in code (revoking, the sweep)."""

    __tablename__ = "sign_up_link"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    org_id: Mapped[int | None] = mapped_column(index=True)
    account_type_id: Mapped[int | None] = mapped_column(index=True)
    valid_spec: Mapped[str | None] = mapped_column(String(20))  # None: as the user type says
    max_uses: Mapped[int] = mapped_column(default=1)
    uses: Mapped[int] = mapped_column(default=0)
    note: Mapped[str] = mapped_column(String(200), default="")
    # "Nur Link" (migration 0113): one person, who chooses ORCID or an email address with a new password
    password_ok: Mapped[bool] = mapped_column(default=False, server_default="0")
    # what "Person hinzufügen" chose for that person (migration 0115); None: as for any link
    kinds: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    may_create: Mapped[bool | None]
    created_by_id: Mapped[int | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
