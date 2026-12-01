"""Verwaltung: what the admins of an organisation manage for it (konzept-abteilungen-2026-10-15.md, stage 3, A15-A20).

An organisation admin manages the people, groups and surveys of their organisation, never more than its caps allow
(A16: survey types, creating surveys, user types, number of accounts; set by site admins under Administration >
Organisationen):
- Personen: take a person in (by ORCID iD; someone without an account can then sign in and has their home here),
  remove someone who also belongs to another organisation (with the organisation's groups; a home here moves there),
  and for accounts at home here (not those of other admins of the organisation) the user type, the period, the survey types, the right to create surveys, blocking,
  the one-time link of an account without ORCID and deleting (app/org_delete.py: blocked at once, deleted after 30
  days, what belongs to the person alone passes to a person of the organisation or goes).
- Gruppen: create one with its lead, appoint a lead, rename, delete, "darf Befragungen anlegen", the preset of survey
  types for new accounts and the course (user type and end); adding and removing members stays with the group.
- Befragungen, the first tab and the page the management opens with (Ralf 2026-10-17): the dashboard of the
  organisation's surveys and participations in a chosen period (app/admin/stats.py, as on Administration >
  Befragungen) and the list of its surveys with status, people and participations, never their content or answers
  (A15); surveys whose admins asked to be left out of overviews are only counted.
Like the administration it asks for the second factor after a sign-in with a password (A20), and a fresh sign-in for
changes of rights. Every change goes into the security log. Admins of the organisation are deleted by site admins.
"""

from flask import abort
from flask_login import current_user

from app import account_types, kind_access, orgs
from app.extensions import db
from app.models import User, UserLogin, utcnow


JOIN_DAYS = 14        # an invitation link to join (people_action, join) is valid this long
JOIN_SALT = "org-join"


def _log(name, **fields):
    from app import security_log

    security_log.event(name, by=current_user.id, **fields)


# --- Personen ----------------------------------------------------------------------------------------------------------


def _supervisor_choices(org, user):
    """Who can supervise the account from here: the people of this organisation with an account, without the account
    itself; the current supervisors stay in the list (as admin._supervisor_choices for the home organisation). Whoever
    an admin of the organisation chooses, themself or someone else, the person is only asked (_supervisor_action)."""
    people = [u for u, _row in orgs.members_of(org)]
    for current in account_types.supervisors_of(user):
        if current not in people:
            people.append(current)
    return [u for u in people if u.id != user.id]


def _asks_only(sup):
    """A supervisor an admin of the organisation enters: a supervisor becomes admin of every survey the person
    creates, and an admin of the organisation sees no survey's content or answers (A15) unless the person agrees; so
    it is a request the person confirms on "Konto" (account_types.request_supervision). That holds for the admin
    themself (Ralf 2026-11-12) and for anyone else they choose (Ralf 2026-11-20: an admin makes accounts, so a second
    account of their own entered at once took the person's consent away). A site admin enters it at once."""
    return not orgs.acts_as_site_admin(current_user)


def _account_context(org, user):
    from app import org_delete

    deletion = org_delete.marked(user)
    return {"deletion": deletion, "deletion_refused": org_delete.refusal(current_user, user, org),
            "deletion_due": deletion is not None and (deletion.due_at <= utcnow() or bool(deletion.open_points)), "why_label": org_delete.why_label,
            "other_orgs": [orgs.label(orgs.get(i)) for i in sorted(org_delete.other_orgs(user, org))],
            "levels": kind_access.full(kind_access.stored(user)), "cap": kind_access.org_cap(org),
            "period": account_types.summary(db.session.get(UserLogin, user.id)), "types": orgs.allowed_types(org),
            "current_type": account_types.of(user), "active": "people",
            "supervisors": account_types.supervisors_of(user),
            "supervisor_requests": [sup for _row, sup in account_types.requests_of(user)],
            "supervisor_choices": [u for u in _supervisor_choices(org, user)
                                   if u not in account_types.supervisors_of(user)
                                   and u not in [sup for _row, sup in account_types.requests_of(user)]],
            "blocked": (db.session.get(UserLogin, user.id) or UserLogin()).status == UserLogin.BLOCKED}


# --- joining by one's own consent (audit 2026-10-18, AUTHZ-01, AUTHZ-02) --------------------------------------------

def _join_serializers():
    """The signer that makes the links first, then those that still read links handed out before: the researchers'
    session key where the server has one (the participants' side never holds it, app/cookies.py), else SECRET_KEY,
    which signed them until 2026-11 and reads those links until they run out."""
    from flask import current_app
    from itsdangerous import URLSafeTimedSerializer

    from app import cookies

    keys = [k for k in (cookies.researcher_key(), current_app.secret_key) if k]
    return [URLSafeTimedSerializer(key, salt=JOIN_SALT) for key in dict.fromkeys(keys)]


def _join_token(org, user, by):
    """A signed invitation for one account to join `org`, valid JOIN_DAYS; nothing is stored. It names the sign-in
    version of its maker: once that account signs out everywhere or gets a new password, its links end with it."""
    from app import auth

    return _join_serializers()[0].dumps({"o": org.id, "u": user.id, "b": by.id, "sv": auth._sign_in_version(by.id)})


def _join_of(token):
    """(org, inviter) of a valid invitation for the signed-in account, or None: the inviter must still be an admin of
    the organisation (or a site admin)."""
    from itsdangerous import BadSignature

    data = None
    for serializer in _join_serializers():
        try:
            data = serializer.loads(token, max_age=JOIN_DAYS * 86400)
            break
        except (BadSignature, ValueError, TypeError):
            continue
    if not isinstance(data, dict) or data.get("u") != current_user.id:
        return None
    org = orgs.get(data.get("o"))
    inviter = db.session.get(User, data.get("b") or 0)
    if org is None or org.key == orgs.GUEST or inviter is None:
        return None
    from app import accounts, auth

    if accounts.is_blocked(inviter):
        return None
    if "sv" in data and data["sv"] != auth._sign_in_version(inviter.id):  # links from before carry none: until they run out
        return None
    if not (orgs.is_admin_of(inviter, org.id) or orgs._site_admin(inviter)):
        return None
    return org, inviter


def _no_store(page):
    """The address of the page is the token: the browser keeps no copy."""
    from flask import current_app

    response = current_app.make_response(page)
    response.headers["Cache-Control"] = "no-store"
    return response


# --- Gruppen -----------------------------------------------------------------------------------------------------------


# --- Befragungen -------------------------------------------------------------------------------------------------------


# --- Konstrukte: the organisation's "Schnellbox" (konzept-konstrukt-schnellbox-2026-10-16.md, K9) ------------------


# --- Design (Ralf 2026-10-16) ----------------------------------------------------------------------------------------


def _design_download(data, stem):
    """A design file as a download (also for the template, app/admin/base.py)."""
    import json
    import re

    from flask import Response as FlaskResponse

    from app import theme

    if data is None:
        abort(404)
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:60] or "design"
    return FlaskResponse(json.dumps(theme.design_file(data), ensure_ascii=False, indent=2), mimetype="application/json",
                         headers={"Content-Disposition": f'attachment; filename="{name}.askurious-design.json"'})


# --- Nutzertypen (Ralf 2026-10-16: per organisation, each starts with "Mitarbeitende" only) ----------------------------


