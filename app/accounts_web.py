"""What the accounts need of the request: the fresh sign-in before a sensitive step, the entries of a form kept over a
redirect, the count of wrong passwords of a session and the account an admin page is about. The accounts themselves:
app/accounts.py."""
import json
import secrets
import time
from urllib.parse import urlsplit

from flask import abort, flash, redirect, request, session, url_for
from flask_login import current_user, logout_user

from app import accounts, secrets_box
from app.extensions import db
from app.lang import de_en
from app.models import User


def _fresh():
    return time.time() - session.get("signed_in_at", 0) <= accounts.FRESH_SECONDS


def fresh_for_password():
    """_fresh() for setting a password: a passkey never counts here, neither a sign-in with one nor a proof with one
    (passkeys.confirm), so a passkey cannot make a password (Ralf 2026-11-27)."""
    from app import passkeys, twofactor

    return (_fresh() and session.get(passkeys.FRESH_BY) != "passkey"
            and session.get(twofactor.SIGNED_IN_VIA) != twofactor.VIA_PASSKEY)


def need_fresh(back):
    """None if this browser signed in within FRESH_SECONDS; else the way to sign in again, back to `back` (a path
    of this site) afterwards. A sent form is then sent again by itself (hold). For actions that hand out or remove everything at once (security audit 2026-10-04,
    N3): a computer left signed in must not be enough for them. Where the form cannot be sent again (a password, a
    file), what it held is kept for the way back (keep_entries), so nothing has to be typed twice."""
    if _fresh():
        return None
    from flask import g

    g.audit_skip = True  # nothing was done: no entry in the access log
    from app import autosave

    if autosave.wanted():  # a form that saves by itself cannot follow the way to the sign-in: it says "not saved"
        flash(de_en("Nicht gespeichert: Die letzte Anmeldung ist älter als {n} Minuten. Bitte die Seite neu laden, neu "
                    "anmelden und die Änderung wiederholen.",
                    "Not saved: the last sign-in is older than {n} minutes. Please reload the page, sign in again and "
                    "repeat the change.", n=accounts.FRESH_SECONDS // 60), "error")
        return redirect(back)
    from app import passkeys

    onward = hold("fresh", back)
    if passkeys.offered():
        # an account with a passkey confirms with it and goes on, or signs in again from that page
        if not onward:
            keep_entries(back)
        return redirect(url_for("passkeys.confirm_page", next=onward or back))
    _say_sign_in_again(bool(onward), not onward and keep_entries(back))
    if current_user.has_orcid:
        return redirect(url_for("auth.login", fresh=1, next=onward or back))
    return redirect(url_for("auth.sign_in", next=onward or back))


def _say_sign_in_again(goes_on, kept):
    """Why the sign-in comes now, and what happens to the action and the entries afterwards."""
    if goes_on:
        flash(de_en("Für diese Aktion bitte neu anmelden: Die letzte Anmeldung ist älter als {n} Minuten. "
                    "Danach wird die Aktion ausgeführt.",
                    "Please sign in again for this action: the last sign-in is older than {n} minutes. "
                    "The action is carried out afterwards.", n=accounts.FRESH_SECONDS // 60), "warning")
    elif kept:
        flash(de_en("Für diese Aktion bitte neu anmelden: Die letzte Anmeldung ist älter als {n} Minuten. "
                    "Danach geht es hier weiter, Ihre Eingaben stehen wieder im Formular; die Aktion bitte noch einmal "
                    "auslösen.",
                    "Please sign in again for this action: the last sign-in is older than {n} minutes. "
                    "You will come back here afterwards with your entries filled in again; please start the action "
                    "once more.", n=accounts.FRESH_SECONDS // 60), "warning")
    else:
        flash(de_en("Für diese Aktion bitte neu anmelden: Die letzte Anmeldung ist älter als {n} Minuten. "
                    "Danach geht es hier weiter; die Aktion bitte noch einmal auslösen.",
                    "Please sign in again for this action: the last sign-in is older than {n} minutes. "
                    "You will come back here afterwards; please start the action once more.",
                    n=accounts.FRESH_SECONDS // 60), "warning")


# sent forms whose answer leads to another program: the page that would send them again may not follow there
_NOT_REPEATED = ("oauth.approve",)


def hold(need, back):
    """A sent form was stopped for a proof (need: "fresh" sign-in or "code" of the second factor): keep it, encrypted
    in this browser's session, and return the address that sends it again once the proof is given (held; `back` is
    the page it belongs to). None if it cannot be sent again exactly: not a form of a page, with a file, a password or
    code, or too long for the cookie."""
    if (request.method != "POST" or not current_user.is_authenticated or request.is_json
            or request.headers.get("X-Requested-With") or request.endpoint in _NOT_REPEATED
            or any(file.filename for file in request.files.values())):
        return None
    fields = [[k, v] for k, v in request.form.items(multi=True) if k != "csrf_token"]
    if any(v and accounts.NOT_KEPT.search(k) for k, v in fields):
        return None
    rid = secrets.token_urlsafe(12)
    entry = json.dumps({"id": rid, "user": current_user.get_id(), "at": time.time(), "need": need,
                        "action": request.script_root + request.full_path.rstrip("?"),
                        "back": urlsplit(back or "").path, "fields": fields}, ensure_ascii=False)
    if len(entry) > accounts.REFILL_MAX:
        return None
    session[accounts.RESUME_KEY] = secrets_box.encrypt(entry)
    session.pop(accounts.REFILL_KEY, None)
    return url_for("accounts.resume", rid=rid)


def held(rid):
    """The form hold kept under `rid`, handed over once and only to the account that sent it; else None. "auto": the
    page may send it without a click (not while a fresh sign-in is still missing, which would go round in circles)."""
    box = session.get(accounts.RESUME_KEY)
    try:
        entry = json.loads(secrets_box.decrypt(box) or "{}") if box else {}
    except ValueError:
        entry = {}
    if (entry.get("id") != rid or entry.get("user") != current_user.get_id()
            or time.time() - float(entry.get("at") or 0) > accounts.FRESH_SECONDS):
        return None
    session.pop(accounts.RESUME_KEY, None)
    return {"action": entry["action"], "back": entry["back"], "fields": entry["fields"],
            "auto": entry["need"] != "fresh" or _fresh()}


def keep_entries(back):
    """need_fresh sends to the sign-in: keep what the sent form held, encrypted in this browser's session, for
    the page `back` the sign-in returns to (refill). Passwords, codes and tokens are left out. True if kept."""
    session.pop(accounts.REFILL_KEY, None)
    if request.method != "POST" or not current_user.is_authenticated:
        return False
    fields = [[k, v] for k, v in request.form.items(multi=True) if not accounts.NOT_KEPT.search(k)]
    if not any(v.strip() for k, v in fields if k != "action"):
        return False  # nothing typed or chosen: nothing to keep
    entry = json.dumps({"user": current_user.get_id(), "at": time.time(), "action": request.path,
                        "page": urlsplit(back).path, "fields": fields}, ensure_ascii=False)
    if len(entry) > accounts.REFILL_MAX:
        return False
    session[accounts.REFILL_KEY] = secrets_box.encrypt(entry)
    return True


def refill():
    """For base.html: the entries keep_entries kept, once, on the page they belong to and only after the fresh
    sign-in; app.js puts them back into the form that sent them. None otherwise."""
    box = session.get(accounts.REFILL_KEY)
    if not box or request.method != "GET" or not current_user.is_authenticated:
        return None
    try:
        entry = json.loads(secrets_box.decrypt(box) or "{}")
    except ValueError:
        entry = {}
    if entry.get("user") != current_user.get_id() or time.time() - float(entry.get("at") or 0) > 2 * accounts.FRESH_SECONDS:
        session.pop(accounts.REFILL_KEY, None)  # another account, or left for too long
        return None
    if request.path != entry.get("page") or not _fresh():
        return None  # on the way back (the sign-in, its callback): stays for the page it belongs to
    session.pop(accounts.REFILL_KEY, None)
    return {"action": entry.get("action"), "fields": entry.get("fields") or []}


def orcid_fresh(user=None):
    """True if this browser signed in with ORCID within FRESH_SECONDS, ORCID asking for the password (auth.remember
    with fresh=True after such a round trip): it may set a new password without the forgotten one."""
    from app import twofactor

    user = current_user if user is None else user
    return bool(user.has_orcid and fresh_for_password() and session.get(twofactor.SIGNED_IN_VIA) == "orcid")


def _too_many_wrong(user):
    """After MAX_FAILURES wrong current passwords (per sender, as at the sign-in) this session ends: whoever guesses
    at an open computer has to sign in, which pauses as well (security audit 2026-10-06, S14). None while it may
    go on, False if the account pauses because of wrong passwords from elsewhere: then the session stays and the
    message says so, so whoever only knows the address cannot sign its owner out (code review 2026-10-15, H3)."""
    from app import passwords, sessions

    if not passwords.paused_here(user):
        if not passwords.paused(user):
            return None
        flash(de_en("Die Anmeldung mit Passwort pausiert gerade wegen zu vieler falscher Passwörter von anderswo. "
                    "Sie bleiben angemeldet; versuchen Sie es in 15 Minuten erneut.",
                    "Signing in with a password is paused because of too many wrong passwords from elsewhere. "
                    "You stay signed in; try again in 15 minutes."), "error")
        return False
    sessions.end(user.id, sessions.current_sid())
    logout_user()
    session.pop("signed_in_at", None)
    flash(de_en("Das Passwort war {n}-mal falsch. Sie wurden abgemeldet; die Anmeldung mit Passwort pausiert für 15 Minuten.",
                "The password was wrong {n} times. You were signed out; signing in with a password is paused for 15 minutes.",
                n=passwords.MAX_FAILURES), "error")
    return redirect(url_for("auth.sign_in"))


def admin_target(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if accounts.managed_by_config(user):
        flash(de_en("Admins der Plattform werden in der Konfiguration des Servers verwaltet (ADMIN_ORCIDS) und lassen sich "
                    "hier weder sperren noch löschen.",
                    "Platform admins are managed in the server configuration (ADMIN_ORCIDS) and can be neither blocked "
                    "nor deleted here."), "error")
        abort(redirect(url_for("admin.researchers")))
    return user
