"""The pages of app/accounts.py (the blueprint "accounts"). Its logic stays in app/accounts.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, make_response, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user

from app import accounts, accounts_web, audit, autosave, orgs, twofactor_web
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import SurveyMember, User

bp = Blueprint("accounts", __name__, url_prefix="/account")


def not_confirmed(user, purpose, back, field="current", wrong=None):
    """None if the account proved itself for a form that asks for the current password: with a passkey just before
    (the button "Mit Passkey bestätigen", passkeys.proved), else with the password typed (passwords.confirm). Else
    what to answer: back to the page with a message, or signed out after too many wrong passwords (_too_many_wrong).
    A proof that no longer holds is no wrong password and counts as none."""
    from app import passkeys_web, passwords

    if request.form.get("passkey_proof"):
        if passkeys_web.proved(purpose, user):
            return None
        flash(de_en(*accounts.PROOF_GONE), "error")
        return back
    if passwords.confirm(user, request.form.get(field, "")):
        return None
    ended = accounts_web._too_many_wrong(user)
    if ended:
        return ended
    if ended is None:
        flash(wrong or de_en("Das aktuelle Passwort stimmt nicht.", "The current password is not correct."), "error")
    return back


@bp.route("/continue/<rid>")
@login_required
def resume(rid):
    """Send a form again that was stopped for a fresh sign-in or a code (accounts_web.hold), once."""
    entry = accounts_web.held(rid)
    if entry is None:
        flash(de_en("Diese Aktion ist abgelaufen oder wurde schon ausgeführt. Bitte bei Bedarf noch einmal auslösen.",
                    "This action has expired or was already carried out. Please start it again if needed."), "warning")
        return redirect(url_for("accounts.index"))
    response = make_response(render_template("accounts/resume.html", **entry))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/supervision/<int:row_id>", methods=["POST"])
@login_required
def supervision(row_id):
    """The answer to a request to supervise this account (an admin of its organisation asked, for themself or for
    someone else, account_types.request_supervision): "accept" makes the person a supervisor, anything else declines."""
    from app import account_types

    accept = request.form.get("answer") == "accept"
    sup = account_types.answer_request(current_user, row_id, accept)
    if sup is None:
        abort(404)
    db.session.commit()
    if accept:
        flash(de_en("{s} betreut Sie jetzt.", "{s} now supervises you.", s=sup.display_name), "success")
    else:
        flash(de_en("Anfrage von {s} abgelehnt.", "Request from {s} declined.", s=sup.display_name), "success")
    return redirect(url_for("accounts.index", _anchor="nutzertyp"))


@bp.route("/")
@login_required
def index():
    """The page "Profil und Anmeldung", the first of the account pages (Konto-Seiten B2, Ralf 2026-10-20): details,
    access, sign-in and security, the experimental features, deleting the account. The connections and the display
    have pages of their own (connections, appearance), all four under "Konto" in the menu at the name."""
    from app import account_types, passkeys, passwords, sessions, twofactor
    from app import experimental as experimental_mod

    my_period = account_types.summary(passwords.login_row(current_user))
    return render_template("accounts/index.html",
                           my_period=my_period, my_supervisors=account_types.supervisors_of(current_user),
                           my_requests=account_types.requests_of(current_user),
                           my_contact=account_types.contact_of(current_user) if my_period["until"] else "",
                           supervised=account_types.supervised_by(current_user), login=passwords.login_row(current_user),
                           has_password=passwords.has_password(current_user), fresh=accounts_web._fresh(),
                           password_fresh=accounts_web.fresh_for_password(),
                           config_admin=accounts.managed_by_config(current_user),
                           totp=twofactor.enabled(current_user),
                           passkeys=passkeys.of(current_user), passkeys_max=passkeys.MAX_PER_ACCOUNT,
                           passkey_name_length=passkeys.NAME_LENGTH,
                           # Voluntary setup for everyone; ORCID admins remain exempt from an extra code.
                           totp_on=True, backup_left=twofactor.backup_left(current_user),
                           totp_org=orgs.factor_required(current_user),
                           sessions=sessions.active(current_user), this_sid=sessions.current_sid(),
                           session_label=sessions.shown_label,
                           minutes=accounts.FRESH_SECONDS // 60, min_length=passwords.MIN_LENGTH, orcid_fresh=accounts_web.orcid_fresh,
                           experimental_features=experimental_mod.features(on_account=True),
                           experimental_sources=experimental_mod.source_groups)


@bp.route("/connections")
@login_required
def connections():
    return accounts.connections_page()


@bp.route("/appearance")
@login_required
def appearance():
    """The page "Anzeige und Sprache": light or dark, style, text size and language of these pages, the emails,
    the learning aids. Called "Anzeige", not "Darstellung", so that it is not taken for "Designs" (Ralf, 2026-10-20)."""
    from app import display, lang, passwords

    return render_template("accounts/appearance.html", login=passwords.login_row(current_user),
                           display_settings=display.of(current_user), display_modes=display.modes(),
                           display_looks=display.looks_for(current_user), display_sizes=display.SIZES,
                           display_dropped=display.dropped_look(current_user), ui_languages=lang.LANGUAGES)


def _me():
    return db.session.get(User, current_user.id)


@bp.route("/details", methods=["POST"])
@login_required
@autosave.aware
def details():
    """The name, for accounts without ORCID (ORCID accounts get it from their public record)."""
    if current_user.has_orcid:
        abort(403)
    name = " ".join(request.form.get("name", "").split())[:200]
    if not name:
        flash(de_en("Bitte einen Namen angeben: Unter ihm stehen Sie in den Listen der Beteiligten.",
                    "Please enter a name: it is how you appear in the lists of people involved."), "error")
    else:
        user = _me()
        accounts.rename(user, name)
        db.session.commit()
        flash(de_en("Angaben gespeichert.", "Details saved."), "success")
    return redirect(url_for("accounts.index"))


@bp.route("/learning-aids", methods=["POST"])
@login_required
@autosave.aware
def learning_aids():
    """The switch "Lernhilfen" (app/learning.py)."""
    user = _me()
    accounts.set_learning_aids(user, request.form.get("on") == "1")
    db.session.commit()
    flash(de_en("Lernhilfen eingeschaltet.", "Learning aids switched on.") if user.learning_aids
          else de_en("Lernhilfen ausgeschaltet.", "Learning aids switched off."), "success")
    return redirect(url_for("accounts.appearance") + "#lernhilfen")


@bp.route("/mail-notices", methods=["POST"])
@login_required
@autosave.aware
def mail_notices():
    """The switch "Hinweise per E-Mail" (app/invites.py, M5a); shown only with mail switched on."""
    user = _me()
    accounts.set_display(user, mail_notices=request.form.get("on") == "1")
    db.session.commit()
    flash(de_en("Hinweise per E-Mail eingeschaltet.", "Notices by email switched on.") if user.display["mail_notices"]
          else de_en("Hinweise per E-Mail ausgeschaltet.", "Notices by email switched off."), "success")
    return redirect(url_for("accounts.appearance") + "#mail")


@bp.route("/expiry-seen", methods=["POST"])
@login_required
def expiry_seen():
    """"Verstanden" on the hint before the end of a limited account (app/account_types.py, N11): it stays away until
    the next step (14 or 3 days before)."""
    from app.links import local_path

    step = request.form.get("step", "")
    if is_whole(step):
        session["expiry_seen"] = int(step)
    return redirect(local_path(request.form.get("next", "")) or url_for("dashboard.index"))


@bp.route("/display", methods=["POST"])
@login_required
@autosave.aware
def display_settings():
    """The panel "Darstellung" (app/display.py): light or dark, colour style, text size."""
    from app import display

    user = _me()
    data = display.clean(request.form)
    if not display.allowed(user, data["look"]):
        flash(de_en("Diesen Farbstil können Sie nicht wählen.", "You cannot choose this colour style."), "error")
        return redirect(url_for("accounts.appearance") + "#anzeige")
    accounts.set_look(user, display.kept(user, data))
    db.session.commit()
    flash(de_en("Darstellung gespeichert.", "Appearance saved."), "success")
    return redirect(url_for("accounts.appearance") + "#anzeige")


@bp.route("/display/mode", methods=["POST"])
@login_required
def display_mode():
    """"Hell / Dunkel" in the menu at the name (app.js): the new mode, kept with the account."""
    from app import display

    user = _me()
    mode = request.form.get("mode")
    if mode not in ("light", "dark"):
        abort(400)
    accounts.set_look(user, display.kept(user, dict(display.of(user), mode=mode)))
    db.session.commit()
    return "", 204


@bp.route("/language", methods=["POST"])
@login_required
@autosave.aware
def language():
    """The panel "Sprache" (app/lang.py): German or English for these pages, kept beside the look in User.display."""
    from flask import g

    from app import lang

    user = _me()
    chosen = request.form.get("lang")
    if chosen not in lang.LANGUAGES:
        abort(400)
    accounts.set_display(user, lang=chosen)
    db.session.commit()
    g.ui_lang = chosen  # the message already in the new language
    flash(de_en("Sprache gespeichert.", "Language saved."), "success")
    return redirect(url_for("accounts.appearance") + "#sprache")


@bp.route("/password", methods=["POST"])
@login_required
def password():
    """Change the password (with the current one), or add the sign-in with e-mail and password to an ORCID
    account (with a fresh sign-in, so nobody does it at a computer left open)."""
    from app import account_setup, auth, passwords

    user = _me()
    back = account_setup.back("sign_in") or redirect(url_for("accounts.index") + "#passwort")
    # site admins may add a password as well (Ralf 2026-10-09, in place of H1 of the audit 2026-10-06): a way in when
    # ORCID is not at hand; the administration itself asks for the second factor while ADMIN_TOTP is on (twofactor.py)
    new = request.form.get("password", "")
    had_password = passwords.has_password(user)
    if had_password and request.form.get("forgot") == "1":
        # a forgotten password of an account with ORCID: a fresh sign-in with ORCID proves the person instead of the
        # current password (Ralf 2026-10-18, also for site admins, who get no admin link: AU-6); a site admin gives
        # the second factor as well, as for the administration (security check 2026-12-13)
        stop = twofactor_web.site_admin_proof()
        if stop is not None:
            return stop
        email = passwords.login_row(user).email
        if not accounts_web.orcid_fresh(user):
            flash(de_en("Bitte erst neu mit ORCID anmelden; danach können Sie hier ein neues Passwort setzen.",
                        "Please sign in again with ORCID first; then you can set a new password here."), "error")
            return back
    elif had_password:
        email = passwords.login_row(user).email
        if not passwords.confirm(user, request.form.get("current", "")):
            ended = accounts_web._too_many_wrong(user)
            if ended:
                return ended
            if ended is None:
                flash(de_en("Das aktuelle Passwort stimmt nicht.", "The current password is not correct."), "error")
            return back
    else:
        email = passwords.normal_email(request.form.get("email"))
        if not accounts_web.fresh_for_password():
            flash(de_en("Die Anmeldung liegt zu lange zurück. Bitte melden Sie sich neu an und versuchen Sie es dann erneut.",
                        "The sign-in was too long ago. Please sign in again and then try once more."), "error")
            return back
        if not email:
            flash(de_en("Bitte eine gültige E-Mail-Adresse angeben.", "Please enter a valid email address."), "error")
            return back
    error = passwords.problem(new, user.name, email)
    if not error and new != request.form.get("repeat", ""):
        error = de_en("Die beiden Eingaben stimmen nicht überein.", "The two entries do not match.")
    if error:
        flash(error, "error")
        return back
    if not had_password:
        from app import email_confirmation

        # an address of another account gets the same answer as a free one; its owner hears of it by mail (AUTH-5)
        error = (email_confirmation.begin(user, email, new) if accounts.email_free(email, user)
                 else email_confirmation.taken(user, email, new))
        flash(error or de_en("Bestätigen Sie die Anmeldeadresse über den Link in der E-Mail. Bis dahin bleibt ORCID Ihr Zugang.",
                             "Confirm the sign-in address using the link in the email. Until then, ORCID remains your access."),
              "error" if error else "success")
        return back
    passwords.login_row(user, create=True).email = email
    passwords.set_password(user, new)
    db.session.commit()
    # every other session of the account ended with the new password; this one counts as fresh only if the
    # current password was given (adding a password needed a fresh sign-in anyway and does not renew it)
    auth.remember(user, fresh=had_password, keep_age=not had_password)
    flash(de_en("Passwort gespeichert. Alle anderen Sitzungen dieses Kontos wurden beendet.",
                "Password saved. All other sessions of this account were ended."), "success")
    return back


@bp.route("/password/remove", methods=["POST"])
@login_required
def remove_password():
    """Remove the sign-in with e-mail and password, only while ORCID stays as the way in, with the current password
    (konto-einrichtung-konzept.md, 2 A; connecting ORCID cannot be undone by the person)."""
    from app import auth, passwords

    user = _me()
    back = redirect(url_for("accounts.index") + "#anmeldung")
    if not user.has_orcid or not passwords.has_password(user):
        abort(403)
    stop = twofactor_web.site_admin_proof() or not_confirmed(user, "password_remove", back)
    if stop is not None:
        return stop
    passwords.remove(user)
    db.session.commit()
    auth.remember(user, fresh=False, keep_age=True)
    flash(de_en("Die Anmeldung mit E-Mail-Adresse und Passwort ist entfernt. Sie melden sich jetzt nur noch mit ORCID an; "
                "alle anderen Sitzungen dieses Kontos wurden beendet.",
                "Sign-in with email address and password is removed. You now sign in with ORCID only; all other "
                "sessions of this account were ended."), "success")
    return back


@bp.route("/orcid/remove", methods=["POST"])
@login_required
def remove_orcid():
    """Disconnect the ORCID iD, only while e-mail and password stay as the way in, with the current password
    (konto-schluessel-plan.md B5). Site admins named by iD in the configuration keep it."""
    from app import auth, passwords

    user = _me()
    back = redirect(url_for("accounts.index") + "#anmeldung")
    if not user.has_orcid or not passwords.has_password(user) or accounts.managed_by_config(user):
        abort(403)
    stop = not_confirmed(user, "orcid_remove", back)
    if stop is not None:
        return stop
    accounts.unlink_orcid(user)
    db.session.commit()
    from app import security_log

    security_log.event("orcid_removed", account=user.id)
    auth.remember(_me(), fresh=False, keep_age=True)
    flash(de_en("Die ORCID iD ist von Ihrem Konto getrennt. Sie melden sich jetzt mit E-Mail-Adresse und Passwort an; "
                "Befragungen, Gruppen und Freigaben bleiben.",
                "The ORCID iD is disconnected from your account. You now sign in with email address and password; "
                "surveys, groups and shares stay."), "success")
    return back


@bp.route("/verify-email", methods=["POST"])
@login_required
def verify_email():
    from app import email_confirmation, passwords

    user = _me()
    row = passwords.login_row(user)
    if row is None or not row.email or not row.password_hash or not accounts_web.fresh_for_password():
        abort(403)
    error = email_confirmation.begin(user, row.email)
    flash(error or de_en("Bestätigen Sie Ihre bestehende Anmeldeadresse über den Link in der E-Mail.",
                         "Confirm your existing sign-in address using the link in the email."),
          "error" if error else "success")
    return redirect(url_for("accounts.index") + "#passwort")


@bp.route("/confirm-email/<token>", methods=["GET", "POST"])
@login_required
def confirm_email(token):
    from app import auth, email_confirmation

    user = _me()
    proof = email_confirmation.pending(user, token)
    if proof is None:
        abort(404)
    import json

    from app import secrets_box

    try:
        payload = json.loads(secrets_box.decrypt(proof.secret_box))
    except (ValueError, TypeError):
        abort(404)
    if request.method == "POST":
        if not accounts_web.fresh_for_password():
            flash(de_en("Melden Sie sich vor der Bestätigung erneut an.",
                        "Sign in again before confirming."), "error")
        elif email_confirmation.accept(user, token):
            auth.remember(user, fresh=False, keep_age=True)
            flash(de_en("Anmeldeadresse bestätigt und Passwort aktiviert.",
                        "Sign-in address confirmed and password activated.") if payload.get("activate") else
                  de_en("Anmeldeadresse bestätigt.", "Sign-in address confirmed."), "success")
        else:
            flash(de_en("Der Link ist nicht mehr gültig oder die Adresse wurde inzwischen belegt. Fordern Sie einen neuen Link an.",
                        "The link is no longer valid or the address has since been taken. Request a new link."), "error")
        return redirect(url_for("accounts.index") + "#passwort")
    return render_template("accounts/confirm_email.html", email=proof.email, activate=payload.get("activate", False))


@bp.route("/sessions/<sid>/end", methods=["POST"])
@login_required
def end_session(sid):
    """End one sign-in of this account on another device (the list on this page)."""
    from app import sessions

    if sid == sessions.current_sid():
        return redirect(url_for("accounts.index") + "#sitzungen")  # this one: the "Abmelden" in the menu
    if sessions.end(current_user.id, sid):
        from app import passwords

        passwords._event("session_ended", account=current_user.id)  # Abgleich 2026-10-15, AU-7
        flash(de_en("Die Sitzung wurde beendet; dort ist niemand mehr angemeldet.",
                    "The session was ended; nobody is signed in there any more."), "success")
    return redirect(url_for("accounts.index") + "#sitzungen")


@bp.route("/sign-out-everywhere", methods=["POST"])
@login_required
def sign_out_everywhere():
    from app import auth, passwords, sessions

    user = _me()
    accounts.end_sessions(passwords.login_row(user, create=True))
    sessions.end_all(user.id)
    from app import account_access, account_access_web

    gone = account_access.revoke(user.id)
    db.session.commit()
    auth.remember(user, fresh=False, keep_age=True)  # stays signed in; how long ago the sign-in was does not change
    passwords._event("signed_out_everywhere", account=user.id)  # Abgleich 2026-10-15, AU-7
    flash(de_en("Alle anderen Sitzungen und Datenzugänge sowie offene Einladungs-, Beitritts- und Pretest-Links wurden widerrufen. In diesem Browser bleiben Sie angemeldet.",
                "All other sessions and data access tokens, pending invitations, join links and pretest links were revoked. You stay signed in in this browser."), "success")
    account_access_web.tell(gone)
    return redirect(url_for("accounts.index"))


@bp.route("/delete", methods=["GET", "POST"])
@login_required
def delete_own():
    from app import passkeys, passwords

    by_password = passwords.has_password(current_user)  # else: a fresh ORCID sign-in and the typed name
    if request.method == "POST":
        stop = not_confirmed(current_user, "delete", redirect(url_for("accounts.delete_own")), field="password",
                             wrong=de_en("Das Passwort stimmt nicht. Es wurde nichts gelöscht.",
                                         "The password is not correct. Nothing was deleted.")) if by_password else None
        if stop is not None:
            return stop
        if not by_password and not accounts_web._fresh():
            flash(de_en("Die Anmeldung liegt zu lange zurück. Bitte melden Sie sich neu an und löschen Sie das Konto dann.",
                        "The sign-in was too long ago. Please sign in again and then delete the account."), "error")
        elif not by_password and not accounts._name_matches(current_user, request.form.get("name")):
            flash(de_en("Der eingegebene Name stimmt nicht. Es wurde nichts gelöscht.", "The name entered does not match. Nothing was deleted."), "error")
        else:
            user = db.session.get(User, current_user.id)
            audit.done(user)  # noted while the account is still there; the access log writes it after the sign-out (S16)
            try:
                accounts.delete(user, "self", request.form)
            except accounts.DeleteError as e:
                audit.done(None, worked=False)
                flash(str(e), "error")
            else:
                logout_user()  # also takes back the "stay signed in" cookie of this browser
                session.pop("signed_in_at", None)
                flash(de_en("Ihr Konto wurde gelöscht.", "Your account was deleted."), "success")
                return redirect(url_for("public.index"))
        return redirect(url_for("accounts.delete_own"))
    return render_template("accounts/delete.html", user=current_user, plan=accounts.plan(current_user), admin=False,
                           fresh=accounts_web._fresh(), minutes=accounts.FRESH_SECONDS // 60, role_names=SurveyMember.roles(),
                           by_password=by_password, passkey=passkeys.offered())
