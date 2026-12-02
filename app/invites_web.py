"""The request's side of invites: an invitation opened before the ORCID sign-in."""
import time

from flask import flash, session

from app import invites
from app.extensions import db
from app.models import User


def accept_after_orcid(orcid, name):
    """Called by the ORCID callback before it asks whether this iD may sign in: an invitation the person opened
    before going to ORCID (the token in the session) makes the iD a member first, which is its reason to sign in.
    Returns the url to go to afterwards, or None. The token counts only if the person chose to accept with ORCID
    within SESSION_SECONDS; it is dropped either way (T6)."""
    from app import secrets_box

    held = session.pop(invites.SESSION_KEY, None)
    token = None
    if isinstance(held, dict) and time.time() - float(held.get("at") or 0) <= invites.SESSION_SECONDS:
        token = secrets_box.decrypt(held.get("box"))  # only encrypted in the cookie, which is signed, not encrypted
    invite = invites.valid(token) if token else None
    if invite is None:
        return None
    user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
    goal, said = invites.join(invite, user=user, orcid=orcid, name=(name or "")[:200])
    if said:
        flash(said, "error")
    return goal
