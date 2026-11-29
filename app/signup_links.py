"""Registration links of the platform (konzept-organisation-sichtbarkeit-einladungen-2026-10-23.md, E1-E9, Ralf
2026-10-23 "wie empfohlen").

A site admin makes a link under Administration > Personen ("Einladungslink anlegen …"): an organisation, how many
registrations, how long the link works, the user type and the period of the accounts (as the type says, 30 to 180 days,
12 months, until a date, or without end). Whoever opens it and signs in with ORCID for the first time gets an account
at home in that organisation, with that type and period from this first sign-in on (E4).

It works by the sign-in list: at the moment of use the iD is put on it (SignInOrcid with the link's choices and
link_id), and the sign-in that follows takes over organisation, type and period as for "Person hinzufügen". So the link
lets in while "only with an invitation" is set (E6), but not past the number of accounts the organisation may have.
Since 2026-10-29 a link can be without a limit and without an end (Ralf: the way for open sign-up into a particular
organisation); revoking ends it at any time. An account that exists already is not changed (E5). Only ORCID (E7). Only the hash
of a token is stored; the link is shown once (E8).

"Nur Link" in the dialog "Person hinzufügen" (2026-11-06) makes a link for one person whose way of signing in nobody
knows yet: SignUpLink.password_ok, used once, made by a site admin or an admin of the organisation. The person chooses
ORCID (as above) or an email address with a new password (_create_with_password, the same outcome for the
account). Such a link rests once its maker may no longer make it (AU-3). Whoever makes it, a site admin or an admin of
the organisation, decides by choosing this way (Ralf 2026-11-06: no switch of the organisation; an
email address with a password is equal to ORCID, neither is preferred).
"""
import hashlib
import secrets
import time
from datetime import date, datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for)
from flask_login import current_user

from app import brand
from app.extensions import db
from app.lang import de_en
from app.models import SignInOrcid, SignUpLink, User, utcnow

bp = Blueprint("signup_links", __name__, url_prefix="/signup")

UNLIMITED = 0  # in the dialog: "ohne Grenze" for the number, "ohne Ablauf" for the time
USES = (1, 5, 10, 20, 30, 50, 100, 250, UNLIMITED)
DAYS = (1, 7, 14, 30, 90, UNLIMITED)
NO_LIMIT = 2_000_000_000  # max_uses of a link without a limit (the column is a plain integer)
NO_END = datetime(9999, 12, 31)  # expires_at of a link without an end
DEFAULT_USES, DEFAULT_DAYS = 20, 14
# the period of the accounts: "type" as the user type says, a spec of app/account_types.py, "date" a chosen end date
PERIODS = ("type", "t:30", "t:60", "t:90", "t:180", "m:12", "date", "")
MAX_OPEN = 50
MAX_OPEN_ORG = 20           # open "Nur Link" links an organisation's admins may hold
ONE_PERSON_DAYS = tuple(d for d in DAYS if d != UNLIMITED)  # "Nur Link" always ends
SESSION_KEY = "signup"      # the token while the person signs in at ORCID
SESSION_SECONDS = 30 * 60
SHOW_KEY = "signup_new"     # a new link, shown once on the next page


def _hash(token):
    return hashlib.sha256((token or "").encode()).hexdigest()


def period_label(value):
    from app import account_types

    if value == "type":
        return de_en("wie der Nutzertyp", "as the user type")
    if value == "date":
        return de_en("bis zu einem Datum", "until a date")
    return account_types.describe(value)


def sweep():
    """Links that expired more than 30 days ago go; until then they stay listed as ended."""
    db.session.execute(db.delete(SignUpLink).where(SignUpLink.expires_at < utcnow() - timedelta(days=30)))


def listed():
    """All links, newest first, for the administration."""
    sweep()
    return list(db.session.scalars(db.select(SignUpLink).order_by(SignUpLink.created_at.desc())))


def is_open(link):
    return link.expires_at >= utcnow() and link.uses < link.max_uses


def valid(token):
    row = db.session.scalar(db.select(SignUpLink).filter_by(token_hash=_hash(token))) if token else None
    return row if row is not None and is_open(row) and not _rests(row) else None


def _rests(link):
    """A link for one person rests once its maker is blocked or no longer an admin of the platform or the organisation."""
    if not link.password_ok:
        return False
    from app import accounts, orgs

    maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
    return (maker is None or accounts.is_blocked(maker)
            or not (orgs._site_admin(maker) or orgs.is_admin_of(maker, link.org_id)))


def came_by(link):
    """The accounts that came in by this link (their iD on the sign-in list names it)."""
    orcids = db.select(SignInOrcid.orcid).where(SignInOrcid.link_id == link.id)
    return list(db.session.scalars(db.select(User).where(User.orcid.in_(orcids), User.pending.is_(False))
                                   .order_by(User.created_at)))


def create(by, org, account_type, period, max_uses, days, note="", password_ok=False, kinds=None, may_create=None):
    """A new link; returns (address, None) or (None, message). The token is not kept."""
    from app import account_types

    sweep()
    if db.session.scalar(db.select(db.func.count(SignUpLink.id)).where(SignUpLink.expires_at >= utcnow())) >= MAX_OPEN:
        return None, de_en("Mehr als {n} offene Einladungslinks sind nicht möglich; bitte zuerst einen widerrufen.",
                           "More than {n} open invitation links are not possible; please revoke one first.", n=MAX_OPEN)
    if account_type is None:
        account_type = account_types.default_type(org.id if org is not None else None)
    if period == "type" and account_type is not None and account_types.needs_input(account_type.duration):
        return None, de_en("Dieser Nutzertyp lässt die Laufzeit offen; bitte eine Laufzeit wählen.",
                           "This user type leaves the period open; please choose a period.")
    token = secrets.token_urlsafe(32)
    db.session.add(SignUpLink(token_hash=_hash(token), org_id=org.id if org is not None else None,
                              account_type_id=account_type.id if account_type is not None else None,
                              valid_spec=None if period == "type" else period,
                              max_uses=max_uses or NO_LIMIT, uses=0, note=(note or "").strip()[:200], created_by_id=by.id,
                              password_ok=password_ok, kinds=kinds, may_create=may_create,
                              expires_at=utcnow() + timedelta(days=days) if days else NO_END))
    db.session.commit()
    from app import security_log

    security_log.event("sign_up_link_created", by=by.id, target=f"org {org.id}" if org is not None else None)
    return brand.public_base() + url_for("signup_links.page", token=token), None


def create_for_one(by, org, account_type, period, days, note="", kinds=None, may_create=None, org_admin=False):
    """A link for one person (the one-time link of "Person hinzufügen"): as create, used once, with the survey types and
    the tick of the dialog; an organisation's admins hold at most MAX_OPEN_ORG."""
    if org_admin and db.session.scalar(db.select(db.func.count(SignUpLink.id)).where(
            SignUpLink.org_id == org.id, SignUpLink.password_ok.is_(True), SignUpLink.uses < SignUpLink.max_uses,
            SignUpLink.expires_at >= utcnow())) >= MAX_OPEN_ORG:
        return None, de_en("Mehr als {n} offene Einladungslinks sind nicht möglich; bitte zuerst einen zurückziehen.",
                           "More than {n} open invitation links are not possible; please withdraw one first.",
                           n=MAX_OPEN_ORG)
    return create(by, org, account_type, period, 1, days, note, password_ok=True, kinds=kinds, may_create=may_create)


def period_from_form(form):
    """The period chosen in the dialog: (spec or "type", None) or (None, message)."""
    value = form.get("period", "type")
    if value not in PERIODS:
        return None, de_en("Bitte eine Laufzeit wählen.", "Please choose a period.")
    if value != "date":
        return value, None
    from app.timeutil import local_today

    try:
        end = date.fromisoformat(form.get("period_date") or "")
    except ValueError:
        end = None
    if end is None or end < local_today():
        return None, de_en("Bitte ein Enddatum ab heute angeben.", "Please give an end date from today on.")
    return f"d:{end.isoformat()}", None


def show_once(link):
    """The new link waits in the session, encrypted (the cookie is signed, not encrypted), for the next page."""
    from app import secrets_box

    session[SHOW_KEY] = secrets_box.encrypt(link)


def take_shown():
    from app import secrets_box

    held = session.pop(SHOW_KEY, None)
    return secrets_box.decrypt(held) if held else None


def revoke(link_id):
    link = db.session.get(SignUpLink, link_id)
    if link is not None:
        # stays listed as ended, with who came by it; a moment before now, so that it is closed at once: is_open
        # counts a link whose end is this very moment as open, and a clock can stand still for some milliseconds
        link.expires_at = min(link.expires_at, utcnow() - timedelta(microseconds=1))
    return link


def _take_use(link):
    """Count one use only while uses < max_uses, in the database (two people cannot take the last place)."""
    done = db.session.execute(db.update(SignUpLink).where(SignUpLink.id == link.id, SignUpLink.uses < SignUpLink.max_uses)
                              .values(uses=SignUpLink.uses + 1).execution_options(synchronize_session=False)).rowcount
    db.session.refresh(link)
    return done == 1


def _invalid():
    flash(de_en("Dieser Einladungslink gilt nicht mehr: Er ist abgelaufen, aufgebraucht oder wurde widerrufen. Bitte "
                "fragen Sie die Person, die ihn Ihnen gegeben hat.",
                "This invitation link is no longer valid: it has expired, been used up or been revoked. Please ask the "
                "person who gave it to you."), "error")
    return redirect(url_for("public.index"))


def _have_account():
    return de_en("Sie haben schon ein Konto. Der Einladungslink ist für neue Konten; an Ihrem Konto ändert er nichts.",
                 "You already have an account. The invitation link is for new accounts; it changes nothing about yours.")


def _full():
    return de_en("Für diese Organisation sind keine Plätze mehr frei. Bitte fragen Sie die Person, die Ihnen den Link "
                 "gegeben hat.", "This organisation has no places left. Please ask the person who gave you the link.")


@bp.route("/<token>", methods=["GET", "POST"])
def page(token):
    """The link itself: register with ORCID. Signed in already: the account stays as it is (E5)."""
    from app import limits, orgs

    if not limits.allow_invite_try(count=False):
        abort(429)
    link = valid(token)
    if link is None:
        limits.allow_invite_try()
        return _invalid()
    if current_user.is_authenticated:
        flash(_have_account(), "info")
        return redirect(url_for("dashboard.index"))
    if request.method == "POST" and request.form.get("way") == "password" and link.password_ok:
        done, said = _create_with_password(link, token)
        if done is not None:
            return done
        flash(said, "error")
    elif request.method == "POST":
        from app import secrets_box

        session[SESSION_KEY] = {"box": secrets_box.encrypt(token), "at": time.time()}
        return redirect(url_for("auth.login"))
    from app import passwords

    org = orgs.get(link.org_id)
    response = current_app.make_response(render_template(
        "signup/link.html", link=link, org=org, full=orgs.accounts_left(org) == 0, platform_name=brand.name(),
        orcid_on=bool(current_app.config.get("ORCID_CLIENT_ID")), min_length=passwords.MIN_LENGTH,
        form=request.form if request.method == "POST" else {}))
    response.headers["Cache-Control"] = "no-store"  # the address of the page is the token
    return response


CONFIRM_HOURS = 24  # how long the link of the mail holds
CONFIRM_SEAL = "signup-confirm"  # the link's content is sealed for this purpose only (secrets_box.seal)


def _create_with_password(link, token):
    """The form of a link for one person with a password: (response, None) or (None, message). With mail on, nothing
    is made yet: the details go in an encrypted confirmation link to the address, and only its click makes the
    account (confirm), so an address becomes a sign-in name only after mailbox proof and the page says the same
    whether the address has an account or not (access audit 2026-11-11). With mail off, the account is made at once,
    its address unconfirmed (the privacy policy says so). Home, type, period and "create" as the same link gives with
    ORCID."""
    from app import accounts, limits, mail, orgs, passwords

    name = " ".join(request.form.get("name", "").split())[:200]
    email = passwords.normal_email(request.form.get("email"))
    password = request.form.get("password", "")
    if not name or email is None:
        return None, de_en("Bitte Namen und eine gültige E-Mail-Adresse angeben.",
                           "Please enter your name and a valid email address.")
    error = passwords.problem(password, name, email)
    if not error and password != request.form.get("repeat", ""):
        error = de_en("Die beiden Eingaben stimmen nicht überein.", "The two entries do not match.")
    if error:
        return None, error
    org = orgs.get(link.org_id)
    if orgs.accounts_left(org) == 0:
        return None, _full()
    if mail.enabled():
        limits.allow_invite_try()  # each try counts: whoever holds the link cannot ask address after address
        if limits._take_shared("signup_confirm", email, 3, 3600):
            _mail_confirmation(token, name, email, password) if accounts.email_free(email) else _mail_taken(email)
        flash(_check_mail(email), "info")
        return redirect(url_for("public.index")), None
    if not accounts.email_free(email):
        limits.allow_invite_try()
        return None, de_en("Mit diesen Angaben lässt sich hier kein neues Konto anlegen. Haben Sie schon ein Konto, "
                           "melden Sie sich bitte wie gewohnt an.", "No new account can be created here with these "
                           "details. If you already have an account, please sign in as usual.")
    from werkzeug.security import generate_password_hash

    return _make_account(link, name, email, generate_password_hash(password), confirmed=False)


def _check_mail(email):
    return de_en("Wir haben eine E-Mail an {email} geschickt. Bitte öffnen Sie den Link darin innerhalb von {h} Stunden; "
                 "erst dann ist das Konto angelegt.", "We have sent an email to {email}. Please open the link in it "
                 "within {h} hours; only then is the account created.", email=email, h=CONFIRM_HOURS)


def _mail_confirmation(token, name, email, password):
    import json

    from werkzeug.security import generate_password_hash

    from app import mail, mailqueue, secrets_box

    held = secrets_box.seal(CONFIRM_SEAL, json.dumps({"t": token, "name": name, "email": email,
                                                      "hash": generate_password_hash(password),
                                                      "until": time.time() + CONFIRM_HOURS * 3600}).encode())
    link = brand.public_base() + url_for("signup_links.confirm", held=held)
    mailqueue.enqueue(email, de_en("Askurious: Registrierung bestätigen", "Askurious: confirm your registration"),
                      de_en("Guten Tag {name},\n\nmit diesem Link legen Sie Ihr Konto an (gültig {h} Stunden):\n\n"
                            "{link}\n\nHaben Sie sich nicht registriert, ignorieren Sie diese E-Mail; es wird kein "
                            "Konto angelegt.", "Hello {name},\n\nthis link creates your account (valid for {h} hours):"
                            "\n\n{link}\n\nIf you did not register, ignore this email; no account is created.",
                            name=name, h=CONFIRM_HOURS, link=link) + mail.signature(), kind="emailcheck")
    db.session.commit()
    mailqueue.kick()


def _mail_taken(email):
    """The answer to an address that has an account already: the page says the same as for a free one, the owner of
    the address hears of it by mail, without a link (as email_confirmation.taken)."""
    from werkzeug.security import generate_password_hash

    from app import mail, mailqueue

    generate_password_hash(request.form.get("password", "") or "x")  # as long as a free address takes
    mailqueue.enqueue(email, de_en("Askurious: Adresse schon registriert", "Askurious: address already registered"),
                      de_en("Jemand hat mit dieser Adresse ein neues Konto angefragt. Mit ihr meldet sich aber schon ein "
                            "Konto an, deshalb ändert sich nichts.\n\nWaren Sie das, melden Sie sich mit dem "
                            "vorhandenen Konto an. Sonst ignorieren Sie diese E-Mail.",
                            "Someone requested a new account with this address. An account already signs in with it, "
                            "so nothing changes.\n\nIf that was you, sign in with the existing account. Otherwise "
                            "ignore this email.") + mail.signature(), kind="emailcheck")
    db.session.commit()
    mailqueue.kick()


@bp.route("/confirm/<path:held>", methods=["GET", "POST"])
def confirm(held):
    """The link of the confirmation mail. Opening it shows one button; only pressing it makes the account, with the
    details of the form, and signs it in: a program that opens the links of a mail to check them uses nothing up. A
    link that ran out, was used already or whose invitation no longer holds makes nothing."""
    import json

    from app import accounts, limits, secrets_box

    if not limits.allow_invite_try(count=False):
        abort(429)
    try:
        # links mailed before the seal were locked with the general box: they hold until they run out
        data = json.loads(secrets_box.unseal(CONFIRM_SEAL, held) or secrets_box.decrypt(held) or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    link = valid(data.get("t", "")) if data.get("t") and float(data.get("until") or 0) > time.time() else None
    if link is None or current_user.is_authenticated or not accounts.email_free(data.get("email", "")):
        limits.allow_invite_try()
        flash(de_en("Dieser Bestätigungslink gilt nicht mehr. Ist das Konto schon angelegt, melden Sie sich bitte an.",
                    "This confirmation link is no longer valid. If the account was created already, please sign in."),
              "error")
        return redirect(url_for("auth.sign_in"))
    if request.method != "POST":
        response = current_app.make_response(render_template("signup/confirm.html", name=data["name"], email=data["email"]))
        response.headers["Cache-Control"] = "no-store"  # the address of the page is the link
        return response
    done, said = _make_account(link, data["name"], data["email"], data["hash"], confirmed=True)
    if done is None:
        flash(said, "error")
        return redirect(url_for("auth.sign_in"))
    return done


def _make_account(link, name, email, password_hash, confirmed):
    """The account of the link: (response, None) or (None, message)."""
    from app import account_types, accounts, auth, kind_access, notify, orgs, passwords, security_log

    org = orgs.get(link.org_id)
    if orgs.accounts_left(org) == 0:
        return None, _full()
    if not _take_use(link):
        db.session.rollback()
        return _invalid(), None
    maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
    user = accounts.create_local(name, email, "", False, maker, self_chosen=not confirmed)
    db.session.flush()
    passwords.set_password_hash(user, password_hash)
    if confirmed:
        passwords.login_row(user).email_verified_at = utcnow()
    user.last_login_at = utcnow()
    if org is not None and org.key != orgs.MAIN:
        orgs.add(org, user, by=maker, home=True)
    t = account_types.get(link.account_type_id) or account_types.default_type(org.id if org is not None else None)
    if t is not None:
        account_types.assign(user, t, link.valid_spec if link.valid_spec is not None else t.duration,
                             supervisor=account_types.bringing_in(maker), log=False)
    if link.kinds is not None:
        kind_access.store(user, link.kinds, maker, log=False)
    else:
        account_types.new_account_levels(user, t)
    if link.may_create if link.may_create is not None else current_app.config["NEW_ACCOUNTS_MAY_CREATE"]:
        kind_access.give_create(user, log=False)
    db.session.commit()
    security_log.event("sign_up_link_used", by=link.created_by_id, target=f"link {link.id}", account=user.id)
    auth.remember(user, via="password")
    try:
        notify.new_user(user)
    except Exception as e:  # noqa: BLE001 - the note to the operators must not break the page
        current_app.logger.warning("New account not reported in Slack: %s", type(e).__name__)
    flash(de_en("Konto angelegt.", "Account created."), "success")
    return redirect(url_for("dashboard.index")), None



def accept_after_orcid(orcid, name):
    """Called by the ORCID callback before it asks whether this iD may sign in: a link opened before going to ORCID puts
    a new iD on the sign-in list with the link's organisation, type and period. True when it did."""
    from app import auth, orgs, secrets_box

    held = session.pop(SESSION_KEY, None)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > SESSION_SECONDS:
        return False
    link = valid(secrets_box.decrypt(held.get("box")))
    if link is None:
        _invalid()
        return False
    if db.session.scalar(db.select(User.id).filter_by(orcid=orcid, pending=False)) is not None:
        flash(_have_account(), "info")
        return False
    if db.session.get(SignInOrcid, orcid) is not None:
        return False  # on the list already: it comes in as chosen there
    if orgs.accounts_left(orgs.get(link.org_id)) == 0:
        flash(_full(), "error")
        return False
    if not _take_use(link):
        db.session.rollback()
        _invalid()
        return False
    note = de_en("Einladungslink", "Invitation link") + (f": {link.note}" if link.note else "")
    db.session.add(SignInOrcid(orcid=orcid, note=note[:200], added_by_id=link.created_by_id, org_id=link.org_id,
                               account_type_id=link.account_type_id, valid_spec=link.valid_spec, link_id=link.id,
                               kinds=link.kinds, may_create=link.may_create))
    db.session.commit()
    auth.forget_sign_in_yes()
    from app import security_log

    security_log.event("sign_up_link_used", by=link.created_by_id, target=f"link {link.id}")
    return True
