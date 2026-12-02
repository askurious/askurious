"""Join links in the request: the link shown once, and accepting one after the sign-in. The links themselves:
app/joinlinks.py."""
import time

from flask import flash, session

from app import joinlinks
from app.extensions import db
from app.lang import de_en
from app.models import User, WorkGroup


def show_once(group, link):
    """The new link waits in the session, encrypted (the cookie is signed, not encrypted), for the next page."""
    from app import secrets_box

    session[joinlinks.SHOW_KEY] = {"group": group.id, "link": secrets_box.encrypt(link)}


def take_shown(group):
    """The link made just now for this group, once; else None."""
    from app import secrets_box

    held = session.get(joinlinks.SHOW_KEY)
    if not isinstance(held, dict) or held.get("group") != group.id:
        return None
    session.pop(joinlinks.SHOW_KEY, None)
    return secrets_box.decrypt(held.get("link"))


def accept_after_orcid(orcid, name):
    """Called by the ORCID callback before it asks whether this iD may sign in: a link the person opened before going
    to ORCID makes the iD a member first, which is its reason to sign in. Returns the url to go to, or None."""
    from app import secrets_box

    held = session.pop(joinlinks.SESSION_KEY, None)
    token = None
    if isinstance(held, dict) and time.time() - float(held.get("at") or 0) <= joinlinks.SESSION_SECONDS:
        token = secrets_box.decrypt(held.get("box"))
    link = joinlinks.valid(token) if token else None
    if link is None:
        return None
    if joinlinks.paused(link):
        flash(joinlinks._paused_said(), "error")
        return None
    user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
    goal, said = joinlinks.join(link, user=user, orcid=orcid, name=(name or "")[:200])
    flash(said or de_en("Sie sind jetzt in der Gruppe.", "You are now in the group."), "error" if said else "success")
    return goal


def reopen_expired(orcid):
    """Called by the ORCID callback before it checks a block: an account whose period ended, of the type of the course
    whose link this browser opened, opens again with the course's end (app/account_types.py, N8). The token stays in
    the session for accept_after_orcid."""
    from app import account_types, secrets_box

    held = session.get(joinlinks.SESSION_KEY)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > joinlinks.SESSION_SECONDS:
        return False
    link = joinlinks.valid(secrets_box.decrypt(held.get("box")))
    group = db.session.get(WorkGroup, link.group_id) if link is not None and link.role == "member" else None
    user = db.session.scalar(db.select(User).filter_by(orcid=orcid)) if group is not None else None
    if user is None or group.account_type_id is None or joinlinks.paused(link, group):
        return False
    if account_types.reopen_for_course(user, group):
        db.session.commit()
        return True
    return False
