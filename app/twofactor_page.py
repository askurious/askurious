"""The pages of app/twofactor.py (the blueprint "twofactor"). Its logic stays in app/twofactor.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import orgs, twofactor, twofactor_web
from app.extensions import db
from app.lang import de_en
from app.links import local_path

bp = Blueprint("twofactor", __name__, url_prefix="/account/second-factor")


def _only_when_active():
    """Voluntary setup is available to every signed-in account (Ralf, 2026-10-13)."""
    from flask import abort

    if not current_user.is_authenticated:
        abort(404)


@bp.route("/set-up", methods=["GET", "POST"])
@login_required
def setup():
    """Switch the factor on: a new secret as QR code, confirmed with a first code."""
    _only_when_active()
    nxt = local_path(request.values.get("next", "")) or url_for("accounts.index")
    if twofactor.enabled(current_user):
        return redirect(nxt)
    if getattr(current_user, "orcid", None) in current_app.config["ADMIN_ORCIDS"] and twofactor_web.via() == twofactor.VIA_PASSWORD:
        # a password alone never sets the factor up: only a session an ORCID sign-in or a one-time link opened (T3)
        flash(de_en("Den zweiten Faktor richten Admins der Plattform nach einer Anmeldung mit ORCID ein. Bitte abmelden "
                    "und mit ORCID anmelden.",
                    "Platform admins set up the second factor after signing in with ORCID. Please sign out and sign "
                    "in with ORCID."), "error")
        return redirect(url_for("accounts.index"))
    from app import accounts_web, secrets_box

    # a changed factor of sign-in only after a fresh sign-in: a session left open or taken over must not lock the
    # owner out with a factor of its own (ASVS V7.5.1; access audit 2026-11-11)
    again = accounts_web.need_fresh(url_for("twofactor.setup", next=nxt))
    if again is not None:
        return again
    # in the session cookie only encrypted: it is signed, not encrypted (audit 2026-10-09, A6)
    secret = secrets_box.decrypt(session.get("totp_setup"))
    if not secret or request.method == "GET":
        secret = twofactor.new_secret()  # a fresh one for every visit of the page
        session["totp_setup"] = secrets_box.encrypt(secret)
    if request.method == "POST":
        if twofactor.check(current_user, request.form.get("code"), secret=secret):
            twofactor._row(current_user, create=True).totp_box = secrets_box.encrypt(secret)
            codes = twofactor.new_backup_codes(current_user)
            db.session.commit()
            _event("second_factor_on")
            twofactor._mail_factor_on(current_user)
            session.pop("totp_setup", None)
            if twofactor_web.via() not in (twofactor.VIA_ORCID, twofactor.VIA_PASSKEY):
                from app import auth

                auth.remember(current_user._get_current_object(), fresh=False, via=twofactor.VIA_CODE)
            twofactor_web._passed()
            flash(de_en("Zweiter Faktor eingerichtet. Künftig fragt die App nach einem Code aus der Authenticator-App.",
                        "Second factor set up. From now on the app asks for a code from the authenticator app."), "success")
            return _show_backup(codes, nxt)
        flash(de_en("Der Code stimmt nicht. Bitte den aktuellen Code aus der App eingeben (er wechselt alle 30 Sekunden).",
                    "The code is not correct. Please enter the current code from the app (it changes every 30 seconds)."), "error")
    response = current_app.make_response(render_template(
        "accounts/twofactor_setup.html", qr=twofactor._qr(twofactor.uri(secret, current_user)), secret=secret, nxt=nxt))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/code", methods=["GET", "POST"])
@login_required
def ask():
    """The code before the administration."""
    _only_when_active()
    nxt = local_path(request.values.get("next", "")) or url_for("admin.surveys_page")
    passkey = twofactor._passkey_offered()  # "Mit Passkey bestätigen" beside the code, or alone without a factor set up
    if not twofactor.enabled(current_user):
        if not passkey:
            return redirect(url_for("twofactor.setup", next=nxt))
        return render_template("accounts/twofactor_code.html", nxt=nxt, passkey=True, code=False)
    if twofactor.unreadable(current_user):
        flash(de_en("Der gespeicherte zweite Faktor ist nicht mehr lesbar (der Schlüssel des Servers wurde gewechselt). "
                    "Kein Code passt mehr. Die Admins der Plattform müssen ihn zurücksetzen.",
                    "The stored second factor can no longer be read (the server's key was changed). No code fits "
                    "any more. A platform admin has to reset it."), "error")
        return render_template("accounts/twofactor_code.html", nxt=nxt, passkey=passkey, code=True)
    if request.method == "POST":
        backups = twofactor.backup_left(current_user)
        if twofactor.check_any(current_user, request.form.get("code")):
            db.session.commit()
            twofactor_web._passed()
            if twofactor.required_at_signin(current_user) and twofactor.backup_left(current_user) < backups:
                twofactor.tell("backup_code_used", current_user)
            return redirect(nxt)
        db.session.commit()
        _event("second_factor_failed", via="administration")
        flash(de_en("Der Code stimmt nicht oder wurde schon verwendet.", "The code is not correct or was already used.")
              + twofactor.too_many_said(current_user), "error")
    return render_template("accounts/twofactor_code.html", nxt=nxt, passkey=passkey, code=True)


def _event(name, **fields):
    """The security log of the signed-in person (audit 2026-10-13, DP-7/AU-7): never a code or a secret."""
    from app import security_log

    security_log.event(name, account=current_user.id, **fields)


def _show_backup(codes, nxt):
    response = current_app.make_response(render_template("accounts/twofactor_backup.html", codes=codes, nxt=nxt))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/backup-codes", methods=["POST"])
@login_required
def backup_codes():
    """Eight new backup codes, with a current code from the app (the ones before end)."""
    _only_when_active()
    if twofactor.enabled(current_user) and twofactor.check(current_user, request.form.get("code")):
        codes = twofactor.new_backup_codes(current_user)
        db.session.commit()
        _event("backup_codes_new")
        return _show_backup(codes, url_for("accounts.index") + "#zweiter-faktor")
    db.session.commit()
    flash(de_en("Der Code stimmt nicht; die bisherigen Ersatzcodes bleiben gültig.",
                "The code is not correct; the backup codes so far stay valid."), "error")
    return redirect(url_for("accounts.index") + "#zweiter-faktor")


@bp.route("/off", methods=["POST"])
@login_required
def disable():
    """Switch the factor off, with a current code (a site admin then sets it up again before the administration)."""
    _only_when_active()
    if orgs.factor_required(current_user):
        flash(de_en("Ihre Organisation verlangt einen zweiten Faktor; er bleibt eingeschaltet.",
                    "Your organisation asks for a second factor; it stays switched on."), "error")
        return redirect(url_for("accounts.index") + "#zweiter-faktor")
    if twofactor.enabled(current_user) and twofactor.check(current_user, request.form.get("code")):
        twofactor.switch_off(current_user)
        db.session.commit()
        _event("second_factor_off")
        session.pop("totp_ok", None)
        if twofactor.required_at_signin(current_user):
            twofactor.tell("factor_off", current_user)
        flash(de_en("Zweiter Faktor ausgeschaltet.", "Second factor switched off."), "success")
    else:
        db.session.commit()
        flash(de_en("Der Code stimmt nicht; der zweite Faktor bleibt eingeschaltet.",
                    "The code is not correct; the second factor stays switched on."), "error")
    return redirect(url_for("accounts.index") + "#zweiter-faktor")
