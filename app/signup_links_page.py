"""The pages of app/signup_links.py (the blueprint "signup_links"). Its logic stays in app/signup_links.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import time

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user

from app import brand, signup_links, signup_links_web
from app.extensions import db
from app.lang import de_en
from app.models import User, utcnow

bp = Blueprint("signup_links", __name__, url_prefix="/signup")


@bp.route("/<token>", methods=["GET", "POST"])
def page(token):
    """The link itself: register with ORCID. Signed in already: the account stays as it is (E5)."""
    from app import limits, orgs

    if not limits.allow_invite_try(count=False):
        abort(429)
    link = signup_links.valid(token)
    if link is None:
        limits.allow_invite_try()
        return signup_links_web._invalid()
    if current_user.is_authenticated:
        flash(signup_links._have_account(), "info")
        return redirect(url_for("dashboard.index"))
    if request.method == "POST" and request.form.get("way") == "password" and link.password_ok:
        done, said = _create_with_password(link, token)
        if done is not None:
            return done
        flash(said, "error")
    elif request.method == "POST":
        from app import secrets_box

        session[signup_links.SESSION_KEY] = {"box": secrets_box.encrypt(token), "at": time.time()}
        return redirect(url_for("auth.login"))
    from app import passwords

    org = orgs.get(link.org_id)
    response = current_app.make_response(render_template(
        "signup/link.html", link=link, org=org, full=orgs.accounts_left(org) == 0, platform_name=brand.name(),
        orcid_on=bool(current_app.config.get("ORCID_CLIENT_ID")), min_length=passwords.MIN_LENGTH,
        form=request.form if request.method == "POST" else {}))
    response.headers["Cache-Control"] = "no-store"  # the address of the page is the token
    return response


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
    if orgs.accounts_left(org, lock=True) == 0:
        return None, signup_links._full()
    if mail.enabled():
        limits.allow_invite_try()  # each try counts: whoever holds the link cannot ask address after address
        if limits._take_shared("signup_confirm", email, 3, 3600):
            _mail_confirmation(token, name, email, password) if accounts.email_free(email) else signup_links_web._mail_taken(email)
        flash(signup_links._check_mail(email), "info")
        return redirect(url_for("public.index")), None
    if not accounts.email_free(email):
        limits.allow_invite_try()
        return None, de_en("Mit diesen Angaben lässt sich hier kein neues Konto anlegen. Haben Sie schon ein Konto, "
                           "melden Sie sich bitte wie gewohnt an.", "No new account can be created here with these "
                           "details. If you already have an account, please sign in as usual.")
    from werkzeug.security import generate_password_hash

    return _make_account(link, name, email, generate_password_hash(password), confirmed=False)


def _mail_confirmation(token, name, email, password):
    import json

    from werkzeug.security import generate_password_hash

    from app import mail, mailqueue, secrets_box

    held = secrets_box.seal(signup_links.CONFIRM_SEAL, json.dumps({"t": token, "name": name, "email": email,
                                                      "hash": generate_password_hash(password),
                                                      "until": time.time() + signup_links.CONFIRM_HOURS * 3600}).encode())
    link = brand.public_base() + url_for("signup_links.confirm", held=held)
    mailqueue.enqueue(email, de_en("Askurious: Registrierung bestätigen", "Askurious: confirm your registration"),
                      de_en("Guten Tag {name},\n\nmit diesem Link legen Sie Ihr Konto an (gültig {h} Stunden):\n\n"
                            "{link}\n\nHaben Sie sich nicht registriert, ignorieren Sie diese E-Mail; es wird kein "
                            "Konto angelegt.", "Hello {name},\n\nthis link creates your account (valid for {h} hours):"
                            "\n\n{link}\n\nIf you did not register, ignore this email; no account is created.",
                            name=name, h=signup_links.CONFIRM_HOURS, link=link) + mail.signature(), kind="emailcheck")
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
        data = json.loads(secrets_box.unseal(signup_links.CONFIRM_SEAL, held) or secrets_box.decrypt(held) or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    link = signup_links.valid(data.get("t", "")) if data.get("t") and float(data.get("until") or 0) > time.time() else None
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
    if orgs.accounts_left(org, lock=True) == 0:
        return None, signup_links._full()
    if not signup_links._take_use(link):
        db.session.rollback()
        return signup_links_web._invalid(), None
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
