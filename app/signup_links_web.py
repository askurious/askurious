"""Sign-up links in the request: the link shown once, and accepting one after the sign-in. The links themselves:
app/signup_links.py."""
import time

from flask import flash, redirect, request, session, url_for

from app import signup_links
from app.extensions import db
from app.lang import de_en
from app.models import SignInOrcid, User


def show_once(link):
    """The new link waits in the session, encrypted (the cookie is signed, not encrypted), for the next page."""
    from app import secrets_box

    session[signup_links.SHOW_KEY] = secrets_box.encrypt(link)


def take_shown():
    from app import secrets_box

    held = session.pop(signup_links.SHOW_KEY, None)
    return secrets_box.decrypt(held) if held else None


def _invalid():
    flash(de_en("Dieser Einladungslink gilt nicht mehr: Er ist abgelaufen, aufgebraucht oder wurde widerrufen. Bitte "
                "fragen Sie die Person, die ihn Ihnen gegeben hat.",
                "This invitation link is no longer valid: it has expired, been used up or been revoked. Please ask the "
                "person who gave it to you."), "error")
    return redirect(url_for("public.index"))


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


def accept_after_orcid(orcid, name):
    """Called by the ORCID callback before it asks whether this iD may sign in: a link opened before going to ORCID puts
    a new iD on the sign-in list with the link's organisation, type and period. True when it did."""
    from app import auth, orgs, secrets_box

    held = session.pop(signup_links.SESSION_KEY, None)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > signup_links.SESSION_SECONDS:
        return False
    link = signup_links.valid(secrets_box.decrypt(held.get("box")))
    if link is None:
        _invalid()
        return False
    if db.session.scalar(db.select(User.id).filter_by(orcid=orcid, pending=False)) is not None:
        flash(signup_links._have_account(), "info")
        return False
    if db.session.get(SignInOrcid, orcid) is not None:
        return False  # on the list already: it comes in as chosen there
    if orgs.accounts_left(orgs.get(link.org_id)) == 0:
        flash(signup_links._full(), "error")
        return False
    if not signup_links._take_use(link):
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
