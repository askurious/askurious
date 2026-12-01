"""Invitation links of an organisation in the request: the link shown once, and accepting one after the sign-in. The
links themselves: app/org_links.py."""
import json
import time
from flask import flash, session, url_for
from app import orgs
from app.extensions import db
from app.lang import de_en
from app.models import SignInOrcid, User
from app import org_links


def show_once(address):
    from app import secrets_box

    session[org_links.SHOW_KEY] = secrets_box.encrypt(address)


def take_shown():
    from app import secrets_box

    held = session.pop(org_links.SHOW_KEY, None)
    return secrets_box.decrypt(held) if held else None


def _invalid():
    flash(de_en("Dieser Link gilt nicht mehr: Er ist abgelaufen, wurde schon benutzt oder widerrufen. Bitte fragen Sie "
                "die Person, die ihn Ihnen gegeben hat.",
                "This link is no longer valid: it has expired, was used already or has been revoked. Please ask the "
                "person who gave it to you."), "error")


def accept_after_orcid(orcid):
    """Called by the ORCID callback before it asks whether this iD may sign in. Returns (organisation, None) when it
    was created, (None, address) when the person goes back to the form, else (None, None): the sign-in goes on as
    without a link. Does not sign in; the iD is on the sign-in list then."""
    from app import auth, secrets_box, security_log

    held = session.pop(org_links.SESSION_KEY, None)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > org_links.SESSION_SECONDS:
        return None, None
    try:
        data = json.loads(secrets_box.decrypt(held.get("box")) or "")
    except (TypeError, ValueError):
        return None, None
    link = org_links.valid(data.get("token"))
    if link is None:
        _invalid()
        return None, None
    if db.session.scalar(db.select(User.id).filter_by(orcid=orcid, pending=False)) is not None:
        flash(org_links._have_account(), "info")
        return None, None
    name, long_name = org_links._names(data)
    if not name or orgs.name_taken(name):  # taken while the person was at ORCID: nothing used, back to the form
        flash(org_links._name_taken(name), "error")
        session[org_links.DRAFT_KEY] = {"name": name, "long_name": long_name}
        return None, url_for("org_links.page", token=data.get("token"))
    if not org_links._take(link):
        db.session.rollback()
        _invalid()
        return None, None
    maker = db.session.get(User, link.created_by_id)
    org = orgs.make(name, maker, long_name=long_name)
    org.max_accounts, org.invite_scope = link.max_accounts, org_links.SCOPE
    row = orgs.add(org, orcid, role="admin", by=maker)
    link.org_id, link.used_by_id = org.id, row.user_id
    note = de_en("Gründungslink", "Founding link") + (f": {link.note}" if link.note else "")
    listed_row = db.session.get(SignInOrcid, orcid)
    if listed_row is None:
        db.session.add(SignInOrcid(orcid=orcid, note=note[:200], added_by_id=maker.id, org_id=org.id))
    else:  # listed before for another way in: this link decides, or that entry would give the home
        listed_row.org_id, listed_row.account_type_id, listed_row.valid_spec = org.id, None, None
        listed_row.link_id, listed_row.added_by_id = None, maker.id
    db.session.commit()
    auth.forget_sign_in_yes()
    security_log.event("organisation_created", by=maker.id, target=f"org {org.id}", reason=f"link {link.id}")
    flash(de_en("Organisation „{o}“ angelegt. Sie sind ihr Admin.", "Organisation “{o}” created. You are its admin.",
                o=org.name), "success")
    return org, None
