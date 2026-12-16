"""The pages of app/auth.py (the blueprint "auth"). Its logic stays in app/auth.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import secrets
import time
from urllib.parse import urlencode

import requests
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user

from app import auth, brand, lang, orgs, signin
from app.extensions import db
from app.lang import de_en
from app.links import local_path
from app.models import ORCID_RE, User, utcnow

bp = Blueprint("auth", __name__, url_prefix="/auth")


def _redirect_uri():
    return brand.public_base() + url_for("auth.orcid_callback")


@bp.route("/csrf-token")
def csrf_token():
    """A fresh CSRF token for an open page (app.js): a signed-in researcher's token counts CSRF_HOURS
    (audit 2026-10-18, INJ-4), and an editor stays open longer than that."""
    from flask_wtf.csrf import generate_csrf

    response = current_app.make_response({"token": generate_csrf()})
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    """Both ways in on one page: the ORCID button, and e-mail address with password. Wrong address, wrong
    password and a paused account get the same answer."""
    from app import accounts, limits, passwords, twofactor

    nxt = local_path(request.values.get("next", "")) or ""
    if request.method == "POST":
        session["remember_signin"] = request.form.get("remember") == "1"
        email = request.form.get("email", "")
        allowed = limits.allow_login()
        user = passwords.check(email, request.form.get("password", "")) if allowed else None
        if user is not None:
            limits.login_succeeded_here()  # only failed attempts count toward the limit per sender (H5)
        if not allowed:
            # the limit per sender, not the password: its own message (code review 2026-10-15, H5)
            flash(de_en("Von diesem Netzwerk gab es gerade zu viele Anmeldeversuche. Bitte versuchen Sie es in einigen "
                        "Minuten erneut.",
                        "There have just been too many sign-in attempts from this network. Please try again in a few "
                        "minutes."), "error")
        elif user is None:
            flash(de_en("Anmeldung nicht möglich: E-Mail-Adresse oder Passwort stimmen nicht. Nach {n} Fehlversuchen "
                        "pausiert die Anmeldung für 15 Minuten.",
                        "Sign-in not possible: the email address or the password is not correct. After {n} failed "
                        "attempts, signing in pauses for 15 minutes.", n=passwords.MAX_FAILURES), "error")
        elif accounts.is_blocked(user):
            flash(accounts.blocked_said(user), "error")
        elif not auth._may_sign_in(user.orcid):
            flash(de_en("Ihr Konto ist (noch) nicht freigeschaltet. Die Admins der Plattform schalten es frei und helfen bei "
                        "Fragen (siehe Impressum).",
                        "Your account is not (yet) allowed to sign in. A platform admin allows it and helps with "
                        "questions (see the legal notice)."), "error")
        elif twofactor.required_at_signin(user) and not twofactor.enabled(user):
            # a password alone never sets up the factor: the setup follows an ORCID sign-in or a one-time link
            flash(de_en("Admins der Plattform brauchen zum Passwort einen Code aus einer Authenticator-App. Bitte einmal mit "
                        "ORCID oder über einen Einmal-Link anmelden und unter „Konto › Profil und Anmeldung“ den zweiten Faktor einrichten.",
                        "Platform admins need a code from an authenticator app besides the password. Please sign in once "
                        "with ORCID or through a one-time link and set up the second factor under “Account › Profile and sign-in”."), "error")
        elif twofactor.required_at_signin(user):
            # the password is right; signed in only after the code (Ralf 2026-10-09)
            session["pw2fa"] = {"user": user.id, "at": time.time(), "next": nxt, "v": auth._sign_in_version(user.id)}
            return redirect(url_for("auth.sign_in_code"))
        elif orgs.factor_required(user):
            # the organisation asks for a second factor and none is set up: a password alone never sets it up either
            flash(de_en("Ihre Organisation verlangt zum Passwort einen Code aus einer Authenticator-App. Bitte einmal mit "
                        "ORCID, einem Passkey oder einem Einmal-Link der Admins Ihrer Organisation anmelden und unter "
                        "„Konto › Profil und Anmeldung“ den zweiten Faktor einrichten.",
                        "Your organisation asks for a code from an authenticator app besides the password. Please sign in "
                        "once with ORCID, a passkey or a one-time link from the admins of your organisation and set up "
                        "the second factor under “Account › Profile and sign-in”."), "error")
        else:
            auth._signed_in(user)
            return redirect(nxt or url_for("dashboard.index"))
        return render_template("auth/sign_in.html", nxt=nxt, email=email), 401
    return render_template("auth/sign_in.html", nxt=nxt, email="")


@bp.route("/sign-in/code", methods=["GET", "POST"])
def sign_in_code():
    """Accounts with an enabled factor (and password admins): an authenticator code or backup code.
    Only then is the browser signed in."""
    from app import accounts, twofactor, twofactor_web

    pending = session.get("pw2fa")
    user = db.session.get(User, pending.get("user")) if isinstance(pending, dict) and pending.get("user") else None
    if (user is None or time.time() - float(pending.get("at") or 0) > auth.PW2FA_SECONDS or accounts.is_blocked(user)
            or pending.get("v") != auth._sign_in_version(user.id) or not twofactor.enabled(user)):
        session.pop("pw2fa", None)
        flash(de_en("Bitte erneut mit E-Mail-Adresse und Passwort anmelden.", "Please sign in again with email address and password."), "warning")
        return redirect(url_for("auth.sign_in"))
    if request.method == "POST":
        backups = twofactor.backup_left(user)
        if twofactor.check_any(user, request.form.get("code")):
            nxt = local_path(pending.get("next") or "")
            session.pop("pw2fa", None)
            auth._signed_in(user, via="password+code")
            twofactor_web._passed()  # the administration asks for no second code now
            if twofactor.backup_left(user) < backups:
                twofactor.tell("backup_code_used", user)  # T9
            if twofactor.backup_left(user) <= 2:
                flash(de_en("Nur noch {n} Ersatzcodes übrig: Neue gibt es unter „Konto › Profil und Anmeldung“.",
                            "Only {n} backup codes left: new ones under “Account › Profile and sign-in”.", n=twofactor.backup_left(user)), "warning")
            return redirect(nxt or url_for("dashboard.index"))
        db.session.commit()
        from app import security_log

        security_log.event("second_factor_failed", account=user.id, via="sign_in")
        twofactor.alert_wrong_code(user)  # the password was right: Slack hears of it, once an hour (T2)
        flash(de_en("Der Code stimmt nicht oder wurde schon verwendet.", "The code is not correct or was already used.")
              + twofactor.too_many_said(user), "error")
    response = current_app.make_response(render_template("auth/sign_in_code.html"))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """"Passwort vergessen?": the person leaves the address they sign in with. With e-mail (app/mail.py) a link valid
    for an hour goes to that address; without, the site admins see the request under Administration > Personen, and
    the admins of the person's organisation under Verwaltung > Personen (org_admin.reset_requests), and pass a new
    one-time link on. The answer is the
    same for every address and also once the sender asked too often (limits.allow_reset), so the page says nothing
    about which addresses have an account."""
    from app import limits, mail, passwords

    if request.method == "POST":
        email = passwords.normal_email(request.form.get("email"))
        if email is None:
            flash(de_en("Bitte eine gültige E-Mail-Adresse angeben.", "Please enter a valid email address."), "error")
            return render_template("auth/forgot_password.html", email=request.form.get("email", "")[:254]), 422
        if limits.allow_reset():
            from app import account_jobs

            account_jobs.enqueue_reset(email, brand.public_base())
        if mail.enabled():
            flash(de_en("Gehört die Adresse zu einem Konto mit Passwort, kommt gleich eine E-Mail mit einem Link, mit dem Sie "
                        "ein neues Passwort setzen (gültig {hours} Stunde). Ihr bisheriges Passwort gilt bis dahin weiter.",
                        "If the address belongs to an account with a password, an email with a link to set a new password "
                        "arrives shortly (valid for {hours} hour). Your current password stays valid until then.",
                        hours=passwords.RESET_HOURS), "success")
            return redirect(url_for("auth.sign_in"))
        flash(de_en("Anfrage gesendet. Gehört die Adresse zu einem Konto, sehen die Admins der Plattform Ihre Anfrage "
                    "und geben Ihnen einen Link, mit dem Sie ein neues Passwort setzen. Askurious "
                    "selbst schreibt Ihnen keine E-Mail. Ihr bisheriges Passwort gilt bis dahin weiter.",
                    "Request sent. If the address belongs to an account, the admins of the "
                    "platform see your request and give you a link to set a new password. Askurious itself does not "
                    "email you. Your current password stays valid until then."), "success")
        return redirect(url_for("auth.sign_in"))
    return render_template("auth/forgot_password.html", email="")


@bp.route("/password/<token>", methods=["GET", "POST"])
def set_password(token):
    """The one-time link a site admin passed on (or "Passwort vergessen?" mailed): set the password, and be signed
    in. A site admin (twofactor.required_at_signin) is not signed in by the link: whoever reads the mailbox must not
    pass the second factor (audit 2026-10-09b, T1; Ralf: the reset leads into the code step). With a factor the code
    page follows, as after the password at the sign-in; without one the password is saved and the factor is set up
    after a sign-in with ORCID."""
    from app import accounts, mail, passwords, twofactor

    row = passwords.link_row(token)
    user = db.session.get(User, row.user_id) if row is not None else None
    if user is None or accounts.is_blocked(user) or (row.created_by_id is not None and user.has_orcid)             or not auth.may_sign_in(user.orcid):  # site admins too (Ralf 2026-10-09, in place of H1)
        flash(de_en("Dieser Link ist nicht mehr gültig: Er wurde schon benutzt, ist abgelaufen oder durch einen neueren "
                    "ersetzt. Einen neuen bekommen Sie über „Passwort vergessen?“.",
                    "This link is no longer valid: it was already used, has expired or was replaced by a newer one. "
                    "You get a new one through “Forgot your password?”.") if mail.enabled() else de_en(
                    "Dieser Link ist nicht mehr gültig: Er wurde schon benutzt, ist abgelaufen oder durch einen neueren "
                    "ersetzt. Bitte wenden Sie sich an einen Admin der Plattform.",
                    "This link is no longer valid: it was already used, has expired or was replaced by a newer one. "
                    "Please contact a platform admin."), "error")
        return redirect(url_for("auth.sign_in"))
    login = passwords.login_row(user, create=True)
    if request.method == "POST":
        password = request.form.get("password", "")
        error = passwords.problem(password, user.name, login.email)
        if not error and password != request.form.get("repeat", ""):
            error = de_en("Die beiden Eingaben stimmen nicht überein.", "The two entries do not match.")
        if error:
            flash(error, "error")
        else:
            if not passwords.claim_link(row):
                db.session.rollback()
                return redirect(url_for("auth.sign_in"))
            used_at, created_by = utcnow(), row.created_by_id
            passwords.set_password(user, password)
            from app import account_types

            account_types.start_pending(user, used_at)  # the period of an account an admin made starts now (N4)
            from app import security_log

            security_log.event("one_time_link_used", account=user.id, by=created_by)
            if created_by is not None and mail.enabled() and login.email:
                from app import lang

                with mail.in_language(lang.of(user)):
                    mail.send(login.email, de_en("Askurious: Passwort geändert", "Askurious: password changed"),
                              de_en("Ihr Passwort wurde über einen von einem Admin erzeugten Einmal-Link geändert. Falls Sie das nicht waren, wenden Sie sich bitte sofort an die Plattform-Admins.",
                                    "Your password was changed through a one-time link created by an admin. If this was not you, please contact the platform admins immediately.") + mail.signature())
            if twofactor.required_at_signin(user):
                db.session.commit()
                twofactor.tell("admin_password_reset", user)  # T9
                if twofactor.enabled(user):
                    # read after the commit: the new password raised the version, the old one's half sign-in ended
                    session["pw2fa"] = {"user": user.id, "at": time.time(), "next": "", "v": auth._sign_in_version(user.id)}
                    flash(de_en("Passwort gespeichert. Bitte jetzt noch den Code aus der Authenticator-App eingeben.",
                                "Password saved. Now please enter the code from the authenticator app."), "success")
                    return redirect(url_for("auth.sign_in_code"))
                flash(de_en("Passwort gespeichert. Admins der Plattform brauchen zum Passwort einen Code aus einer "
                            "Authenticator-App: Bitte mit ORCID anmelden und unter „Konto › Profil und Anmeldung“ den zweiten Faktor einrichten.",
                            "Password saved. Platform admins need a code from an authenticator app besides the password: "
                            "please sign in with ORCID and set up the second factor under “Account › Profile and sign-in”."), "warning")
                return redirect(url_for("auth.sign_in"))
            accounts.note_sign_in(user, used_at)
            db.session.commit()
            auth.remember(user, via="link")
            flash(de_en("Passwort gespeichert. Sie sind angemeldet.", "Password saved. You are signed in."), "success")
            return redirect(url_for("dashboard.index"))
    response = current_app.make_response(render_template(
        "auth/set_password.html", user=user, email=login.email, min_length=passwords.MIN_LENGTH))
    # the address of this page is a secret: not kept by the browser, not passed on to other sites. "same-origin", not
    # "no-referrer": over https the CSRF check wants the Referer of the form's own POST ("The referrer header is
    # missing", 2026-10-09, the first password set on polltergeist.de)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@bp.route("/login", methods=["GET", "POST"])
def login():
    # "Angemeldet bleiben" only from the form (POST with the CSRF token): a link on another site must not choose it,
    # nor start a sign-in at ORCID that ends a connection under way (audit 2026-10-22, A-03)
    if request.method == "GET" and request.headers.get("Sec-Fetch-Site") == "cross-site":
        return redirect(url_for("auth.sign_in", next=local_path(request.args.get("next", "")) or None))
    if request.method == "POST":
        session["remember_signin"] = request.form.get("remember") == "1"
    cfg = current_app.config
    if not cfg["ORCID_CLIENT_ID"]:
        # a page that says why and leads to the other way in, not a bare 503 (UI audit 2026-10-12, U58)
        return render_template("error.html", kind="orcid_off", survey_id=None, signed_in=current_user.is_authenticated,
                               nxt=local_path(request.args.get("next", "")) or None), 503
    state = secrets.token_urlsafe(24)
    session["oauth_state"] = state
    # PKCE with S256 (RFC 7636; RFC 9700 asks for it of confidential clients too, against an injected authorisation
    # code; audit 2026-10-11, AU6): the verifier stays in the session, ORCID gets its hash
    verifier = secrets.token_urlsafe(48)
    session["oauth_verifier"] = verifier
    session["next"] = request.args.get("next", "")
    # fresh=1: ORCID asks for the password again instead of passing a signed-in browser through. Kept next to
    # the state (as the time the round trip began), so the callback knows whether it was asked for. Every round
    # trip keeps its start (oauth_began): a plain sign-in for which ORCID did ask for the password counts as fresh
    # too, so an admin who just signed in is not sent to ORCID again for the first protected action (2026-10-15).
    fresh = bool(request.values.get("fresh"))
    session["oauth_fresh"] = time.time() if fresh else 0
    session["oauth_began"] = time.time()
    # link=1 from the form on the page "Konto": the iD that comes back is connected to the signed-in account
    # without ORCID. Only as a POST (with the CSRF token of the page): a link on another site must not start it.
    # The account proves itself first, with its current password and, where set up, a code of the second factor:
    # an open session alone gave whoever sat at the computer a lasting way in with their own iD (audit 2026-10-22,
    # A-01).
    session.pop("orcid_link", None)
    if request.method == "POST" and request.form.get("link") and current_user.is_authenticated             and not current_user.has_orcid:
        refused = _link_refused(current_user)
        if refused is not None:
            return refused
        session["orcid_link"] = {"user": current_user.id, "at": time.time()}
    query = urlencode(
        {
            "client_id": cfg["ORCID_CLIENT_ID"],
            "response_type": "code",
            # openid: ORCID then says in its answer when the person signed in there (auth_time, see _signed_in_since);
            # it grants nothing beyond /authenticate (the iD and the name)
            "scope": "openid",
            "redirect_uri": _redirect_uri(),
            "state": state,
            "code_challenge": auth._pkce_challenge(verifier),
            "code_challenge_method": "S256",
            **({"prompt": "login"} if fresh else {}),
        }
    )
    return redirect(f"{cfg['ORCID_BASE_URL']}/oauth/authorize?{query}")


@bp.route("/orcid/callback")
def orcid_callback():
    cfg = current_app.config
    state = session.pop("oauth_state", None)
    verifier = session.pop("oauth_verifier", None)
    link = session.pop("orcid_link", None)
    began = session.pop("oauth_fresh", 0) or 0
    started = session.pop("oauth_began", 0) or began
    if not state or request.args.get("state") != state:
        abort(400, "Invalid sign-in state. Please try again.")
    if "error" in request.args or "code" not in request.args:
        flash(de_en("ORCID-Anmeldung abgebrochen.", "ORCID sign-in was cancelled."), "warning")
        return redirect(url_for("accounts.index" if link else "public.index"))

    data = _orcid_token(cfg, verifier)
    orcid = data.get("orcid", "")
    if not ORCID_RE.match(orcid):
        abort(502, "ORCID returned no valid iD.")
    # fresh when ORCID asked for the password during this round trip, whether or not fresh=1 asked it to: a browser
    # still signed in at ORCID is passed through with the time of that earlier sign-in, and that does not count
    fresh = bool(started) and auth._signed_in_since(data.get("id_token"), started, orcid)
    if began and not fresh:
        # asked for a fresh sign-in, but ORCID did not ask for the password (the request was changed on its way, or
        # ORCID sent no time): the person is signed in, the sign-in does not count as fresh
        flash(de_en("ORCID hat das Passwort nicht neu abgefragt; die Anmeldung gilt deshalb nicht als neu. Bitte melden "
                    "Sie sich bei ORCID ab und versuchen Sie es noch einmal.",
                    "ORCID did not ask for the password again, so the sign-in does not count as fresh. Please sign out "
                    "at ORCID and try once more."), "warning")
    if link is not None:
        return _connect(link, orcid, data.get("name", ""), fresh)
    from app import joinlinks_web

    joinlinks_web.reopen_expired(orcid)  # an ended account of a course's type joining a new course opens again (N8)
    if auth._blocked(orcid):
        from app import accounts

        flash(accounts.blocked_said(signin.account_of(orcid, pending=None)), "error")
        return redirect(url_for("public.index"))
    from app import invites_web

    new = signin.account_of(orcid) is None
    invited = invites_web.accept_after_orcid(orcid, data.get("name", ""))  # an invitation by mail opened before (M5)
    if invited:
        session["next"] = invited
    from app import joinlinks_web

    joined = joinlinks_web.accept_after_orcid(orcid, data.get("name", ""))  # a join link of a group opened before
    if joined:
        session["next"] = joined
    from app import signup_links_web

    signup_links_web.accept_after_orcid(orcid, data.get("name", ""))  # a registration link opened before: on the list now
    from app import org_links_web, orgs

    founded, back = org_links_web.accept_after_orcid(orcid)  # a founding link: organisation made, the iD on the list now
    if back:
        return redirect(back)
    if founded is not None:
        session["next"] = url_for("org.index", org_id=founded.id)
    if new and orcid not in cfg["ADMIN_ORCIDS"] and orgs.home_is_full(orcid):
        flash(orgs.home_full_said(), "error")  # the sign-in would make an account beyond the organisation's limit
        return redirect(url_for("public.index"))
    if not auth._may_sign_in(orcid):
        flash(de_en("Ihr ORCID-Konto ist (noch) nicht freigeschaltet.", "Your ORCID account is not (yet) allowed to sign in."),
              "error")
        return redirect(url_for("public.index"))

    user = auth._sign_in(orcid, data.get("name", ""), fresh=fresh)
    if new:  # the first sign-in is the registration: the operators hear of it in Slack
        from app import notify

        notify.new_user(user)
    if founded is not None:
        from app import notify

        notify.report_new_org(founded, "link", user)
    nxt = session.pop("next", "")
    return redirect(local_path(nxt) or url_for("dashboard.index"))


def _orcid_token(cfg, verifier):
    """What ORCID answers to the code of the sign-in: the iD and the name, or the request ends with 502."""
    try:
        resp = requests.post(
            f"{cfg['ORCID_BASE_URL']}/oauth/token",
            data={
                "client_id": cfg["ORCID_CLIENT_ID"],
                "client_secret": cfg["ORCID_CLIENT_SECRET"],
                "grant_type": "authorization_code",
                "code": request.args["code"],
                "redirect_uri": _redirect_uri(),
                # a round trip begun before PKCE (no verifier in the session) goes on without it (AU6)
                **({"code_verifier": verifier} if verifier else {}),
            },
            headers={"Accept": "application/json"},
            timeout=15,
        )
        if resp.status_code != 200:
            current_app.logger.warning("ORCID token exchange failed: %s %s", resp.status_code, resp.text[:300])
            abort(502, "ORCID sign-in failed.")
        data = resp.json()
    except (requests.RequestException, ValueError) as e:  # ORCID unreachable or slow, or an answer that is no JSON
        current_app.logger.warning("ORCID token exchange failed: %s", e)
        abort(502, "ORCID sign-in failed.")
    if not isinstance(data, dict):
        current_app.logger.warning("ORCID token exchange failed: answer is no object")
        abort(502, "ORCID sign-in failed.")
    return data


def _link_refused(user):
    """None if the account proved itself for connecting ORCID (A-01): the current password where it has one, else a
    fresh sign-in, and a code of the second factor where it is set up. Else the way back to "Konto" with a message."""
    from app import accounts, accounts_web, passwords, twofactor

    back = redirect(url_for("accounts.index") + "#anmeldung")
    if request.form.get("passkey_proof"):
        from app import passkeys_web

        if passkeys_web.proved("orcid_link", user):
            return None  # confirmed with a passkey of the account: it stands for the password and the code
        flash(de_en(*accounts.PROOF_GONE), "error")
        return back
    if passwords.has_password(user):
        if not passwords.confirm(user, request.form.get("current", "")):
            ended = accounts_web._too_many_wrong(user)
            if ended:
                return ended
            if ended is None:
                flash(de_en("Das aktuelle Passwort stimmt nicht.", "The current password is not correct."), "error")
            return back
    elif not accounts_web._fresh():
        flash(de_en("Die Anmeldung liegt zu lange zurück. Bitte melden Sie sich neu an und versuchen Sie es dann erneut.",
                    "The sign-in was too long ago. Please sign in again and then try once more."), "error")
        return back
    if twofactor.enabled(user) and not twofactor.check_any(user, request.form.get("code", "")):
        db.session.commit()  # the wrong try counts
        flash(de_en("Der Code stimmt nicht.", "The code is not correct."), "error")
        return back
    db.session.commit()
    return None


def _connect(link, orcid, name, fresh=False):
    """The signed-in account without ORCID proved this iD at ORCID: from now on it is the account's key. `link` is
    what login() kept after the account proved itself; the round trip must have begun within FRESH_SECONDS."""
    from app import accounts

    back = redirect(url_for("accounts.index"))
    user_id = link.get("user") if isinstance(link, dict) else None
    began = link.get("at") if isinstance(link, dict) else None
    if (not current_user.is_authenticated or current_user.id != user_id or current_user.has_orcid
            or not isinstance(began, (int, float)) or time.time() - began > accounts.FRESH_SECONDS):
        flash(de_en("Das Verbinden mit ORCID wurde abgebrochen. Bitte erneut versuchen.",
                    "Connecting with ORCID was cancelled. Please try again."), "error")
        return back
    if signin.account_of(orcid) is not None:
        flash(de_en("Diese ORCID iD hat schon ein eigenes Konto bei Askurious. Zwei Konten lassen sich noch nicht "
                    "zusammenführen; bitte wenden Sie sich an einen Admin der Plattform.",
                    "This ORCID iD already has its own account at Askurious. Two accounts cannot be merged yet; please "
                    "contact a platform admin."), "error")
        return back
    user = db.session.get(User, user_id)
    accounts.link_orcid(user, orcid, name)
    accounts.mark_admin(user, orcid)
    db.session.commit()
    if fresh:
        session["signed_in_at"] = time.time()
    from app import mail, passwords, security_log

    security_log.event("orcid_linked", account=user.id)
    login = passwords.login_row(user)
    if mail.enabled() and login is not None and login.email:  # the owner hears of it, also when it was not them
        with mail.in_language(lang.of(user)):
            mail.send(login.email, de_en("Askurious: ORCID iD verbunden", "Askurious: ORCID iD connected"),
                      de_en("Ihr Konto ist jetzt mit der ORCID iD {orcid} verbunden; mit ihr kann man sich bei Ihrem Konto "
                            "anmelden. Falls Sie das nicht waren, trennen Sie die iD unter „Konto“ und wenden Sie sich an "
                            "die Plattform-Admins.",
                            "Your account is now connected with the ORCID iD {orcid}; it can be used to sign in to your "
                            "account. If this was not you, disconnect the iD under “Account” and contact the platform "
                            "admins.", orcid=orcid) + mail.signature())
    flash(de_en("Ihr Konto ist jetzt mit Ihrer ORCID iD verbunden. Sie können sich mit ORCID anmelden oder wie bisher "
                "mit E-Mail-Adresse und Passwort.",
                "Your account is now connected with your ORCID iD. You can sign in with ORCID or, as before, with "
                "email address and password."), "success")
    return back


@bp.route("/dev-login", methods=["GET", "POST"])
def dev_login():
    """Password-less login for local development. Disabled unless DEV_LOGIN=1, and never there for a request
    that came in under another name than this computer's own, or from another computer, with or without a proxy
    (app.is_local_request; audit 2026-10-18, CFG-01): a server that was started with DEV_LOGIN by mistake (create_app can only look at
    PUBLIC_BASE_URL) does not hand out sign-ins to the world."""
    from app import is_local_request

    if not current_app.config["DEV_LOGIN"] or not is_local_request():
        abort(404)
    session["remember_signin"] = request.values.get("remember") == "1"
    orcid = request.values.get("orcid", "0000-0000-0000-0000")
    if not ORCID_RE.match(orcid):
        abort(400)
    if auth._blocked(orcid):
        abort(403)
    auth._sign_in(orcid, request.values.get("name", "Dev User"))
    return redirect(local_path(request.values.get("next", "")) or url_for("dashboard.index"))


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    from app import sessions

    sessions.end(current_user.id, sessions.current_sid())  # a copy of this browser's cookies signs in no more
    logout_user()
    session.clear()
    session["_remember"] = "clear"  # Flask-Login must still delete the persistent cookie
    response = redirect(url_for("public.index"))
    # the browser forgets the pages it held for this account; the stored data of the offline field kit stays, it is
    # encrypted and may not be synced yet
    response.headers["Clear-Site-Data"] = '"cache"'
    return response
