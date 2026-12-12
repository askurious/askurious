"""Signing in: with ORCID (OAuth 2.0, /authenticate scope), or with e-mail address and password.

ORCID returns the iD and the public name directly in the token response,
so no further API call is needed for login. Passwords: app/passwords.py. The third way, a passkey: app/passkeys.py.
"""
import time

from flask import current_app, session
from flask_login import login_user
from sqlalchemy.exc import IntegrityError

from app import brand, lang
from app.digits import is_whole
from app.extensions import db, login_manager
from app.lang import de_en
from app.models import (
    ORCID_RE,  # noqa: F401 - from app.auth import ORCID_RE (groups_page, designs_page, surveys/people)
    DeletedAccount,
    SignInGrant,
    SurveyMember,
    User,
    UserLogin,
    WorkGroupMember,
    is_orcid,
    utcnow,
)


@login_manager.user_loader
def load_user(user_id):
    """The signed-in user, as long as the account may still sign in (a removed iD is signed out on its next
    request) and the session is of the account's current version (User.get_id)."""
    from flask import g

    from app import hosts, sessions, twofactor

    if hosts.on_interviewer_side():
        return None  # nobody is signed in on the interviewers' address (app/hosts.py)
    parts = str(user_id).split(".") + ["", "", ""]
    uid, version, sid = parts[:3]
    if not is_whole(uid) or not is_whole(version or "0") or not sid:
        return None  # a cookie from before the session list (H6): signing in once more makes a session
    user = db.session.get(User, int(uid))
    if user is None or sessions.open_row(user.id, sid) is None:
        return None  # signed out ("Abmelden", ended on the page Konto): also every copy of the cookie
    g.login_sid = sid
    row = db.session.get(UserLogin, user.id)
    if row is not None and row.status == UserLogin.BLOCKED:
        return None
    if row is not None and row.valid_until is not None and row.valid_until < utcnow():
        return None  # its period ended (app/account_types.py): at once, not only after the hourly sweep blocked it
    if ((row.session_version or 0) if row is not None else 0) != int(version or 0):
        return None
    if not current_app.config["DEV_LOGIN"] and not _may_sign_in_kept(user.orcid):
        return None
    if session.get("signed_in_via") is None and parts[3] in twofactor.VIAS:
        session["signed_in_via"] = parts[3]  # authenticated session/remember token, after version and revocation checks
    # ADMIN_ORCIDS decides, not the last sign-in: a new admin need not sign in again, a removed one loses the pages
    admin = user.orcid in current_app.config["ADMIN_ORCIDS"]
    method = session.get("signed_in_via")
    if (admin and method == "password") or (not admin and twofactor.enabled(user)
                                            and method not in ("orcid", "password+code", twofactor.VIA_PASSKEY)):
        # signed in with the password alone, before the iD came into ADMIN_ORCIDS: a site admin gives a code as well,
        # so this session ends (audit 2026-10-09b, T3; twofactor.SIGNED_IN_VIA)
        return None
    if user.is_admin != admin:
        user.is_admin = admin
        db.session.commit()
    return user


def on_whitelist(orcid):
    """This iD is let in by itself, not by an invitation: ADMIN_ORCIDS of the configuration, the sign-in list or the
    switch "every person" of the administration (app/signin.py; ALLOWED_ORCIDS until 2026-10-06)."""
    from app import signin

    if not is_orcid(orcid):
        return False
    return orcid in current_app.config["ADMIN_ORCIDS"] or signin.listed(orcid) or signin.everyone()


def _may_sign_in(orcid):
    """Admins, whitelisted iDs, and anyone who was invited to a survey or added to a group. An account without
    ORCID was created by a site admin, which is the admin's yes; keeping it out is blocking (app/accounts.py)."""
    if not is_orcid(orcid):
        return True
    if on_whitelist(orcid):
        return True
    uid = db.session.scalar(db.select(User.id).filter_by(orcid=orcid))  # also a pending account (app/people_keys.py)
    if uid is None:
        return False
    if db.session.get(SignInGrant, uid) is not None:
        return True  # an admin's yes for this account, e.g. made by an admin and connected to ORCID later
    if db.session.scalar(db.select(SurveyMember.id).filter_by(user_id=uid).limit(1)) is not None:
        return True
    return db.session.scalar(db.select(WorkGroupMember.id).filter_by(user_id=uid).limit(1)) is not None


def _may_sign_in_kept(orcid):
    """_may_sign_in for the check on every request (load_user): a yes is kept SIGN_IN_SECONDS per server process, as
    balance.cached keeps its counts; it asks up to four tables (code review 2026-10-15, H10). A no is never kept.
    Taking a right away (an entry of a survey or a group, an admin's yes, the sign-in list, the switch "every ORCID
    holder") forgets every kept yes of this process at once (forget_sign_in_yes; audit 2026-10-18, AUTH-3); other
    processes ask again after SIGN_IN_SECONDS at the latest."""
    ttl = current_app.config.get("SIGN_IN_SECONDS", 10)
    store = current_app.extensions.setdefault("may_sign_in", {})
    now = time.monotonic()
    at = store.get(orcid)
    if ttl and at is not None and now - at < ttl:
        return True
    ok = _may_sign_in(orcid)
    if ok and ttl:
        if len(store) > 5000:
            store.clear()
        store[orcid] = now
    else:
        store.pop(orcid, None)
    return ok


def forget_sign_in_yes():
    """Drop the kept yes of _may_sign_in_kept in this process."""
    from flask import has_app_context

    if has_app_context():
        current_app.extensions.get("may_sign_in", {}).clear()


def _takes_rights_away(session):
    """Whether this flush deletes what lets a person sign in, or changes the switch "every person"."""
    from app.models import SignInOrcid, SiteSetting

    if any(isinstance(obj, (SurveyMember, WorkGroupMember, SignInGrant, SignInOrcid)) for obj in session.deleted):
        return True
    return any(isinstance(obj, SiteSetting) for obj in list(session.dirty) + list(session.deleted))


def _watch_sign_in_rights():
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from app.models import SignInOrcid, SiteSetting

    tables = {m.__table__.name for m in (SurveyMember, WorkGroupMember, SignInGrant, SignInOrcid, SiteSetting)}

    def after_flush(session, _context):
        if _takes_rights_away(session):
            session.info["sign_in_changed"] = True
            forget_sign_in_yes()

    def on_execute(state):
        # bulk deletes and updates (db.delete(SurveyMember).where(...)) pass no object through the flush
        if state.is_delete or state.is_update:
            table = getattr(state.statement, "table", None)
            if getattr(table, "name", None) in tables:
                state.session.info["sign_in_changed"] = True

    def after_commit(session):
        if session.info.pop("sign_in_changed", False):
            forget_sign_in_yes()  # also a yes another request kept between the flush and the commit

    event.listen(Session, "after_flush", after_flush)
    event.listen(Session, "do_orm_execute", on_execute)
    event.listen(Session, "after_commit", after_commit)


_watch_sign_in_rights()


def may_admit(user, orcid=None):
    """May `user` add the person with this key to a survey or a group (or invite an address by mail: orcid None)?
    Being added lets a person sign in (_may_sign_in), so only who may create surveys brings in someone who cannot
    sign in yet; an account that came by an invitation adds only people who can already sign in (Ralf, 2026-10-09,
    rechte-uebersicht-konzept.md H3). Accounts without ORCID were made by a site admin and can always sign in."""
    if may_create_surveys(user) and not _limited(user):
        return True
    return orcid is not None and _may_sign_in(orcid)


def _limited(user):
    """An account with a period (app/account_types.py: thesis, internship, course) brings in nobody new: an invitation
    or a join link of it would give a new account the type of new accounts, without end. It adds people who can sign
    in already."""
    if user.orcid in current_app.config["ADMIN_ORCIDS"]:
        return False
    row = db.session.get(UserLogin, user.id)
    return row is not None and (row.valid_until is not None or row.valid_spec is not None)


def not_admitted():
    return de_en("Diese Person kann sich noch nicht bei Askurious anmelden. Hinzufügen darf sie nur, wer eigene "
                 "Befragungen anlegen darf; bitte eine Person mit diesem Recht oder einen Admin der Plattform fragen.",
                 "This person cannot sign in to Askurious yet. Only someone who may create their own surveys can add "
                 "them; please ask a person with this right or a platform admin.")


def may_sign_in(orcid):
    """Whether the person with this key can sign in (_may_sign_in), for sharing a design, a linked element or a
    research project with a person: sharing gives no right to sign in, so it is refused for someone who cannot
    (Ralf, 2026-10-09, rechte-uebersicht-konzept.md H4)."""
    return _may_sign_in(orcid)


def cannot_sign_in():
    return de_en("Diese Person kann sich nicht bei Askurious anmelden; Teilen allein gibt kein Anmelderecht. Bitte die "
                 "Person zuerst zu einer Befragung oder Gruppe hinzufügen oder einen Admin der Plattform fragen.",
                 "This person cannot sign in to Askurious; sharing alone gives no right to sign in. Please add the person "
                 "to a survey or group first or ask a platform admin.")


def may_create_surveys(user):
    """May create what needs no survey type (groups, designs, mail invitations, bringing in new people): "create" for
    at least one type (app/kind_access.py). Site admins always. Until 2026-10-18 this was a right of its own
    (UserLogin.may_create, three states with "nach Gruppen"); it is now the fourth level per type
    (konzept-stufe-anlegen-2026-10-18.md), and a new survey of a type asks kind_access.may_create(user, kind).
    New accounts let in by themselves (on_whitelist) get "create" when they are made (_sign_in,
    NEW_ACCOUNTS_MAY_CREATE), not when they came by an invitation (S11 of the audit 2026-10-06)."""
    if user.orcid in current_app.config["ADMIN_ORCIDS"]:
        return True
    from app import kind_access

    return kind_access.creates_any(user)


def new_account_ids():
    """id and registration number for a new account: those of deleted accounts stay taken (DeletedAccount), so
    an old "stay signed in" cookie never fits a new person and a number is never given twice."""
    def top(column):
        return db.session.scalar(db.select(db.func.max(column))) or 0

    return {"id": max(top(User.id), top(DeletedAccount.user_id)) + 1,
            "number": max(top(User.number), top(DeletedAccount.number)) + 1}


def _sign_in(orcid, name, fresh=True):
    for attempt in range(2):
        user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
        created = user is None or user.pending
        if user is not None and user.pending:
            # the account kept since someone added this iD (people_keys, B2) becomes whole: its number now
            user.pending, user.setup_due, user.created_at = False, True, utcnow()
            user.number = new_account_ids()["number"]
            if lang.browser() != lang.STANDARD:  # kept beside it: what others added it to (app/join_notices.py)
                user.display = dict(user.display or {}, mode=brand.default_mode(), lang=lang.browser())
            from app import join_notices

            join_notices.first_sign_in(user)  # an account kept from before the notice: it hears once of it too
        elif created:
            user = User(orcid=orcid, setup_due=True, **new_account_ids())  # the setup assistant (account_setup)
            if lang.browser() != lang.STANDARD:  # a new account takes the browser's language once (app/lang.py)
                user.display = dict(user.display or {}, mode=brand.default_mode(), lang=lang.browser())  # the column's default
            db.session.add(user)
        if name:
            user.name = name[:200]  # the column's length; ORCID sets no limit
        user.is_admin = orcid in current_app.config["ADMIN_ORCIDS"]
        user.last_login_at = utcnow()
        try:
            db.session.flush()
            break
        except IntegrityError:
            # two first sign-ins at the same moment (the same iD in two tabs, or two people): id and number are
            # the highest so far plus one, and the other insert took them, or the account itself. Read again once
            # and go on with what is committed now (audit 2026-10-05, L-13)
            db.session.rollback()
            if attempt:
                raise
    # a new account may create surveys of its own from the start; a site admin can take that back on its
    # page (Ralf, 2026-10-05). Only for iDs let in by themselves (the sign-in list, the switch "every person",
    # ADMIN_ORCIDS):
    # someone who is only here because they were invited to a survey or added to a group works on what is
    # shared until a site admin raises them, or every invitation would hand out the right to invite further
    # people (security audit 2026-10-06, S11). Accounts from before keep what they had.
    # The tick of "Person hinzufügen" decides where the dialog set one (SignInOrcid.may_create).
    from app.models import SignInOrcid

    wish = getattr(db.session.get(SignInOrcid, orcid), "may_create", None)
    may_create = created and on_whitelist(orcid) and (
        wish if wish is not None else current_app.config["NEW_ACCOUNTS_MAY_CREATE"])
    from app import signin

    signin.came_in(user)  # in by "every person" alone: an admin's yes, so switching off locks nobody out
    if created:
        from app import account_types

        # its user type and period (the list's choice, its course or the type for new accounts), then its survey
        # types: the list's choice, a group's preset or the type's, raised by invitations
        account_types.new_account_levels(user, account_types.start_new(user))
        if may_create:
            from app import kind_access

            kind_access.give_create(user, log=False)  # "edit" becomes "create" where the type left "edit"
    # invitations made before this first sign-in already name the account, kept as pending until now (people_keys)
    db.session.commit()
    if not fresh:
        session.pop("signed_in_at", None)  # nor does the time of an earlier sign-in in this browser count for this one
    remember(user, fresh=fresh, via="orcid")
    return user


def remember(user, fresh=True, keep_age=False, via=None):
    """Sign this browser in as the user. fresh: the person has just proved who they are (password, one-time
    link, or ORCID asked to demand the password: fresh=1); deleting the account and adding a password ask for
    that (app/accounts.py). A plain ORCID sign-in is passed through by a browser that is still signed in at
    ORCID and proves nothing about who sits there now; neither does signing the browser in again after "überall
    abmelden", which leaves the time of the sign-in as it is. keep_age: the browser is signed in again without a
    new sign-in ("überall abmelden"); the new session keeps the age of the one before (SESSION_MAX_AGE).
    via: how the person signed in ("orcid", "link", "password", "password+code", "passkey"; twofactor.SIGNED_IN_VIA, T3 of the
    audit 2026-10-09b); None keeps what this browser's session says (a new password, "überall abmelden")."""
    from app import sessions, twofactor

    before = sessions.end_current()  # a copy of the cookie this browser had does not stay valid (audit 2026-10-09, A5)
    since = before.created_at if keep_age and before is not None and before.user_id == user.id else None
    sessions.start(user, since)  # this sign-in gets its own session: "Abmelden" ends it, copies of its cookie included
    session.pop("csrf_token", None)
    if via is not None:
        session.pop("pw2fa", None)
        session.pop("totp_ok", None)
        session.pop("admin_link", None)
        session[twofactor.SIGNED_IN_VIA] = via
        from app import security_log

        security_log.event("sign_in", account=user.id, via=via)  # audit 2026-10-13, DP-7/AU-7
    keep = bool(session.get("remember_signin", False))
    login_user(user, remember=keep)
    if not keep:
        session["_remember"] = "clear"
    session.permanent = keep
    if via is not None or fresh:
        session.pop("fresh_by", None)  # what a passkey proof noted about an earlier sign-in (passkeys.FRESH_BY)
    if fresh:
        session["signed_in_at"] = time.time()


def _blocked(orcid):
    from app import accounts

    user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
    return user is not None and accounts.is_blocked(user)

def _signed_in(user, via="password"):
    """The end of a sign-in with e-mail and password (and, for site admins, the code: via "password+code")."""
    from app import invites, joinlinks

    session.pop(invites.SESSION_KEY, None)  # an invitation is taken only by the ORCID way it was opened for (T6)
    session.pop(joinlinks.SESSION_KEY, None)  # so is a join link of a group (audit 2026-10-10, A6)
    user.is_admin = user.orcid in current_app.config["ADMIN_ORCIDS"]
    user.last_login_at = utcnow()
    db.session.commit()
    remember(user, via=via)
    from app import passwords

    passwords.remember_device(user)  # the lock after 100 wrong tries does not hold this browser (AU-9 rest)


PW2FA_SECONDS = 300  # the code page after the right password stays open this long


def _sign_in_version(user_id):
    """The account's session_version (0 without a sign-in row). The half sign-in after the right password carries it:
    a new or removed password, a block or "Überall abmelden" before the code ends it (sign_in_code)."""
    return int(db.session.scalar(db.select(UserLogin.session_version).where(UserLogin.user_id == user_id)) or 0)


def _pkce_challenge(verifier):
    """The S256 code challenge of a PKCE verifier: base64url of its SHA-256, without padding (RFC 7636, 4.2)."""
    import base64
    import hashlib

    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


FRESH_SLACK = 120  # seconds the clocks of ORCID and of this server may differ


def _signed_in_since(id_token, began, orcid=None):
    """True if ORCID says the person signed in there after this round trip began. With the scope "openid" the
    answer of ORCID's token address holds an ID token (a JWT) whose claim auth_time is the moment of the sign-in
    at ORCID. Its signature, issuer, audience, expiry and iD are checked against ORCID's published keys
    (app/orcid_token.py; audit 2026-10-18, AUTH-2): a token that does not pass, or keys that cannot be read, count
    as "not fresh". Without it nothing proves that "prompt=login" reached ORCID: whoever sits at an open computer
    could take it out of the address, and ORCID would pass the signed-in browser through."""
    from app import orcid_token

    claims = orcid_token.claims(id_token, orcid) if id_token else None
    try:
        return claims is not None and float(claims["auth_time"]) >= began - FRESH_SLACK
    except (KeyError, TypeError, ValueError):
        return False
