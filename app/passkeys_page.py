"""The pages of app/passkeys.py (the blueprint "passkeys"). Its logic stays in app/passkeys.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import time

from flask import Blueprint, current_app, flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from app import passkeys
from app import passkeys_web
from app.extensions import db
from app.lang import de_en
from app.links import local_path


bp = Blueprint("passkeys", __name__, url_prefix="/account/passkeys")


# --- signing in ----------------------------------------------------------------------------------------------------


@bp.route("/sign-in/options", methods=["POST"])
def sign_in_options():
    """The one-time value for a sign-in. No account is named: the device offers the passkeys it holds for this
    address (discoverable credentials), so the page learns nothing about which accounts exist."""
    from fido2.webauthn import UserVerificationRequirement

    options, state = passkeys._server().authenticate_begin(user_verification=UserVerificationRequirement.REQUIRED)
    session[passkeys.SIGN_IN_KEY] = {"c": state["challenge"], "at": time.time()}
    return passkeys._options(options)


@bp.route("/sign-in", methods=["POST"])
def sign_in():
    """The device's answer: signed in when the signature fits a stored passkey, with the checks of the sign-in with
    a password (auth.sign_in): the limit per network, a blocked account, an account not allowed to sign in. An
    unknown passkey, a wrong origin, a used or expired one-time value and a missing user verification all get the
    same answer."""
    from app import accounts, auth, invites, joinlinks, limits, twofactor
    from app.models import User, utcnow

    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    kept = session.pop(passkeys.SIGN_IN_KEY, None)  # counts once, whatever follows
    nxt = local_path(str(data.get("next") or "")) or ""
    session["remember_signin"] = data.get("remember") is True
    if not limits.allow_login():
        return passkeys._refused(de_en("Von diesem Netzwerk gab es gerade zu viele Anmeldeversuche. Bitte versuchen Sie es in "
                              "einigen Minuten erneut.",
                              "There have just been too many sign-in attempts from this network. Please try again in "
                              "a few minutes."), 429)
    row, found = passkeys._assertion(kept, data.get("credential"))
    if row is None:
        passkeys._event("passkey_failed", reason=found)
        return passkeys._refused(de_en(*passkeys.NOT_POSSIBLE), 401)
    limits.login_succeeded_here()  # only failed attempts count toward the limit per sender
    user = db.session.get(User, row.user_id)
    if user is None:
        return passkeys._refused(de_en(*passkeys.NOT_POSSIBLE), 401)
    if accounts.is_blocked(user):
        return passkeys._refused(accounts.blocked_said(user), 403)
    if not auth._may_sign_in(user.orcid):
        return passkeys._refused(de_en("Ihr Konto ist (noch) nicht freigeschaltet. Die Admins der Plattform schalten es frei und "
                              "helfen bei Fragen (siehe Impressum).",
                              "Your account is not (yet) allowed to sign in. A platform admin allows it and helps with "
                              "questions (see the legal notice)."), 403)
    passkeys._used(row, found)
    session.pop(invites.SESSION_KEY, None)  # an invitation is taken only by the ORCID way it was opened for
    session.pop(joinlinks.SESSION_KEY, None)
    user.is_admin = user.orcid in current_app.config["ADMIN_ORCIDS"]
    user.last_login_at = utcnow()
    db.session.commit()
    auth.remember(user, via=twofactor.VIA_PASSKEY)  # fresh: the person has just proved who they are
    return passkeys._answer({"ok": True, "next": nxt or url_for("dashboard.index")})


@bp.route("/confirm/options", methods=["POST"])
@login_required
def confirm_options():
    """The one-time value of a proof, bound to its purpose and to the signed-in account; the device is told which
    passkeys count (those of the account)."""
    from fido2.webauthn import UserVerificationRequirement

    user = current_user._get_current_object()
    data = request.get_json(silent=True)
    purpose = str((data if isinstance(data, dict) else {}).get("purpose") or "")
    session.pop(passkeys.CONFIRM_KEY, None)
    rows = passkeys.of(user)
    if purpose not in passkeys.PURPOSES or not rows:
        return passkeys._refused(de_en("Für dieses Konto ist kein Passkey hinterlegt.", "This account has no passkey."))
    options, state = passkeys._server().authenticate_begin(credentials=[passkeys._descriptor(row) for row in rows],
                                                  user_verification=UserVerificationRequirement.REQUIRED)
    session[passkeys.CONFIRM_KEY] = {"c": state["challenge"], "at": time.time(), "user": user.id, "purpose": purpose}
    return passkeys._options(options)


@bp.route("/confirm", methods=["POST"])
@login_required
def confirm():
    """The device's answer to a proof. Wrong tries count toward the limit per network as at the sign-in and stand
    in the security log with their purpose."""
    from app import limits, twofactor
    from app import twofactor_web

    user = current_user._get_current_object()
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    purpose = str(data.get("purpose") or "")
    kept = session.pop(passkeys.CONFIRM_KEY, None)  # counts once, whatever follows
    session.pop(passkeys.PROOF_KEY, None)
    failed = passkeys._refused(de_en("Die Bestätigung mit Passkey hat nicht geklappt. Bitte erneut versuchen.",
                            "Confirming with the passkey did not work. Please try again."), 401)
    if not limits.allow_login():
        return passkeys._refused(de_en("Von diesem Netzwerk gab es gerade zu viele Versuche. Bitte versuchen Sie es in einigen "
                              "Minuten erneut.",
                              "There have just been too many attempts from this network. Please try again in a few "
                              "minutes."), 429)
    if (purpose not in passkeys.PURPOSES or not isinstance(kept, dict) or kept.get("user") != user.id
            or kept.get("purpose") != purpose):
        passkeys._event("passkey_failed", account=user.id, reason="purpose", kind=purpose[:20])
        return failed
    row, found = passkeys._assertion(kept, data.get("credential"), owner=user)
    if row is None:
        passkeys._event("passkey_failed", account=user.id, reason=found, kind=purpose)
        return failed
    limits.login_succeeded_here()
    passkeys._used(row, found)
    db.session.commit()
    passkeys._event("passkey_confirmed", account=user.id, kind=purpose)
    if purpose == passkeys.FRESH:
        session["signed_in_at"], session[passkeys.FRESH_BY] = time.time(), "passkey"
    elif purpose == passkeys.ADMIN:
        twofactor_web._passed(by=twofactor.VIA_PASSKEY)  # counts as the code before the administration
    else:
        session[passkeys.PROOF_KEY] = {"purpose": purpose, "user": user.id, "at": time.time()}
    nxt = local_path(str(data.get("next") or "")) or ""
    return passkeys._answer({"ok": True, "next": nxt} if nxt else {"ok": True})


@bp.route("/confirm")
@login_required
def confirm_page():
    """Where accounts.need_fresh sends an account with a passkey: confirm with it and go on, or sign in again."""
    from flask import render_template

    from app import accounts
    from app import accounts_web

    nxt = local_path(request.args.get("next", "")) or url_for("accounts.index")
    if accounts_web._fresh() or not passkeys.offered():
        return redirect(nxt)
    again = (url_for("auth.login", fresh=1, next=nxt) if current_user.has_orcid else url_for("auth.sign_in", next=nxt))
    response = current_app.make_response(render_template("accounts/passkey_confirm.html", nxt=nxt, again=again,
                                                         minutes=accounts.FRESH_SECONDS // 60))
    response.headers["Cache-Control"] = "no-store"
    return response


# --- adding, renaming, removing on the page "Konto" -----------------------------------------------------------------


def _back():
    return url_for("accounts.index") + "#passkeys"


def _proof_refused(user, data):
    """None if the account proved itself for a further way in, as for connecting ORCID (auth._link_refused): the
    current password where it has one, else a fresh sign-in, and a code of the second factor where it is set up.
    Else the answer to the script."""
    from app import accounts, passwords, twofactor
    from app import accounts_web

    if data.get("proof") is True:
        if passkeys_web.proved("add", user):
            return None  # confirmed with a passkey the account has already: it stands for the password and the code
        return passkeys._refused(de_en(*accounts.PROOF_GONE))
    if passwords.has_password(user):
        if not passwords.confirm(user, str(data.get("current") or "")):
            ended = accounts_web._too_many_wrong(user)  # says so itself on the page that follows
            if ended is None:
                return passkeys._refused(de_en("Das aktuelle Passwort stimmt nicht.", "The current password is not correct."))
            return passkeys._answer({"ok": False, "redirect": url_for("auth.sign_in") if ended else _back()}, 400)
    elif not accounts_web._fresh():
        return passkeys._refused(de_en("Die Anmeldung liegt zu lange zurück. Bitte melden Sie sich neu an und versuchen Sie es "
                              "dann erneut.",
                              "The sign-in was too long ago. Please sign in again and then try once more."))
    if twofactor.enabled(user) and not twofactor.check_any(user, str(data.get("code") or "")):
        db.session.commit()  # the wrong try counts
        return passkeys._refused(de_en("Der Code stimmt nicht.", "The code is not correct."))
    db.session.commit()
    return None


@bp.route("/add/options", methods=["POST"])
@login_required
def add_options():
    """The first step of "Passkey hinzufügen": the name and the proof are checked, then the device gets the one-time
    value and the passkeys the account has already (so the same device is not added twice)."""
    from fido2.webauthn import PublicKeyCredentialUserEntity, ResidentKeyRequirement, UserVerificationRequirement

    from app import passwords

    user = current_user._get_current_object()
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    session.pop(passkeys.ADD_KEY, None)
    name = passkeys.clean_name(data.get("name"))
    if not name:
        return passkeys._refused(de_en("Bitte einen Namen für den Passkey angeben.", "Please enter a name for the passkey."))
    rows = passkeys.of(user)
    if len(rows) >= passkeys.MAX_PER_ACCOUNT:
        return passkeys._full()
    refused = _proof_refused(user, data)
    if refused is not None:
        return refused
    login = passwords.login_row(user)
    handle = passkeys._handle(user)
    # what the device shows when it offers the passkey: the sign-in address where there is one, else the name
    shown = (login.email if login is not None and login.email else None) or user.name or "Askurious"
    options, state = passkeys._server().register_begin(
        PublicKeyCredentialUserEntity(id=passkeys._decode(handle), name=shown[:64], display_name=(user.name or shown)[:64]),
        credentials=[passkeys._descriptor(row) for row in rows],
        resident_key_requirement=ResidentKeyRequirement.REQUIRED,
        user_verification=UserVerificationRequirement.REQUIRED)
    session[passkeys.ADD_KEY] = {"c": state["challenge"], "at": time.time(), "user": user.id, "name": name, "handle": handle}
    return passkeys._options(options)


@bp.route("/add", methods=["POST"])
@login_required
def add():
    """The second step: the device's answer to the one-time value becomes a passkey of the account."""
    from sqlalchemy.exc import IntegrityError

    from fido2 import cbor

    from app import twofactor
    from app.models import Passkey

    user = current_user._get_current_object()
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    kept = session.pop(passkeys.ADD_KEY, None)  # counts once
    state = passkeys._state(kept)
    failed = passkeys._refused(de_en("Der Passkey konnte nicht hinzugefügt werden. Bitte erneut versuchen.",
                            "The passkey could not be added. Please try again."))
    if state is None or kept.get("user") != user.id:
        return failed
    try:
        found = passkeys._server().register_complete(state, data.get("credential"))
        credential = found.credential_data
        key = passkeys._encode(cbor.encode(credential.public_key))
        credential_id = passkeys._encode(credential.credential_id)
    except Exception:  # noqa: BLE001 - whatever the browser sent that does not read or check
        passkeys._event("passkey_failed", account=user.id, reason="add")
        return failed
    if passkeys.count(user) >= passkeys.MAX_PER_ACCOUNT:
        return passkeys._full()
    known = passkeys._refused(de_en("Dieser Passkey ist schon hinterlegt.", "This passkey has already been added."))
    if db.session.scalar(db.select(Passkey.id).filter_by(credential_id=credential_id)) is not None:
        return known
    db.session.add(Passkey(user_id=user.id, credential_id=credential_id, public_key=key, user_handle=kept["handle"],
                           sign_count=found.counter, name=passkeys.clean_name(kept.get("name")),
                           backed_up=bool(found.is_backed_up())))
    try:
        db.session.commit()
    except IntegrityError:  # the same passkey in two tabs at the same moment
        db.session.rollback()
        return known
    passkeys._event("passkey_added", account=user.id)
    passkeys.mail_changed(user, added=True)
    twofactor.tell("passkey_added", user)  # Slack hears of a new way into a site admin's account
    flash(de_en("Passkey hinzugefügt. Sie können sich ab jetzt auch mit ihm anmelden.",
                "Passkey added. From now on you can also sign in with it."), "success")
    return passkeys._answer({"ok": True, "redirect": _back()})


def _own(passkey_id):
    from flask import abort

    from app.models import Passkey

    row = db.session.get(Passkey, passkey_id)
    if row is None or row.user_id != current_user.id:
        abort(404)
    return row


@bp.route("/<int:passkey_id>/rename", methods=["POST"])
@login_required
def rename(passkey_id):
    row = _own(passkey_id)
    name = passkeys.clean_name(request.form.get("name"))
    if not name:
        flash(de_en("Bitte einen Namen für den Passkey angeben.", "Please enter a name for the passkey."), "error")
    else:
        row.name = name
        db.session.commit()
        flash(de_en("Name gespeichert.", "Name saved."), "success")
    return redirect(_back())


@bp.route("/<int:passkey_id>/remove", methods=["POST"])
@login_required
def remove(passkey_id):
    """Remove one passkey. ORCID or the password stay as the way in, so nobody locks themself out with it."""
    row = _own(passkey_id)
    user = current_user._get_current_object()
    db.session.delete(row)
    db.session.commit()
    passkeys._event("passkey_removed", account=user.id)
    passkeys.mail_changed(user, added=False)
    flash(de_en("Passkey entfernt. Mit ihm kann man sich nicht mehr anmelden.",
                "Passkey removed. It can no longer be used to sign in."), "success")
    return redirect(_back())
