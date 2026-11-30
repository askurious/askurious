"""Links to join a group (gruppen-freischaltung-konzept.md, Ralf 2026-10-10, E5-E8 as recommended).

A lead makes a link with a validity (1, 7, 14 or 30 days) and a highest number of joins, and may revoke it. Whoever
opens it and signs in becomes a member at once (E7). The link brings in people nobody named, so only a lead who may
create surveys makes one (E5, the rule of auth.may_admit, rechte-uebersicht-konzept.md H3); in a group with "darf
Befragungen anlegen" the people who join may create surveys too, through the group, as members added by hand.

A site admin makes the same kind of link for the role "lead", used once: the lead link, for a group whose lead is
not known by ORCID iD or account (E2, app/admin/base.py).

The way in: signed in, one click; else with ORCID (the token waits encrypted in the session for SESSION_SECONDS, as
with invitations by mail, app/invites.py), and with mail switched on also by e-mail address, which sends an
invitation by mail from the lead who made the link: the address is confirmed by the person opening it (E8).
Only the hash of a token is stored.
"""
import hashlib
import secrets
import time
from datetime import timedelta

from flask import current_app, flash, session, url_for

from app import brand
from app.extensions import db
from app.lang import de_en
from app.models import GroupJoinLink, User, UserLogin, WorkGroup, WorkGroupMember, utcnow

DAYS = (1, 7, 14, 30)
DEFAULT_DAYS = 14
DEFAULT_USES = 30
LEAD_DAYS = 14
MAX_OPEN = 20               # open links per group
SESSION_KEY = "join"        # the token while the person signs in at ORCID
SESSION_SECONDS = 30 * 60
SHOW_KEY = "join_link_new"  # a new link, shown once on the next page (Post/Redirect/Get)


def _hash(token):
    return hashlib.sha256((token or "").encode()).hexdigest()


def sweep():
    """Expired links go (called before every listing and every new link)."""
    db.session.execute(db.delete(GroupJoinLink).where(GroupJoinLink.expires_at < utcnow()))


def open_for(group, role="member"):
    sweep()
    return list(db.session.scalars(db.select(GroupJoinLink).filter_by(group_id=group.id, role=role)
                                   .order_by(GroupJoinLink.created_at)))


def open_lead_links(group_ids):
    """{group id: number of open lead links} for the groups listed in the administration."""
    from app.models import GroupJoinLink as L

    if not group_ids:
        return {}
    rows = db.session.execute(db.select(L.group_id, db.func.count(L.id)).where(
        L.group_id.in_(group_ids), L.role == "lead", L.expires_at >= utcnow(), L.uses < L.max_uses).group_by(L.group_id))
    return dict(rows.all())


def valid(token):
    """The link for this token while it may still be used, or None."""
    row = db.session.scalar(db.select(GroupJoinLink).filter_by(token_hash=_hash(token))) if token else None
    if row is None or row.expires_at < utcnow() or row.uses >= row.max_uses:
        return None
    return row


def may_make(user, group):
    """A lead who may bring in people nobody named: who may create surveys (E5, auth.may_admit)."""
    from app import auth

    from app import orgs

    # a link brings in people nobody named, so from outside (orgs.SCOPES)
    return group.led_by(user) and auth.may_admit(user) and orgs.may_bring_in(user, orgs.of(group))


def paused(link, group=None):
    """Whether the link rests because the person who made it may no longer make it (audit 2026-10-10, A1): blocked,
    no longer lead of the group, no longer allowed to create surveys; a lead link when its maker is no longer a site
    admin. Checked at every use, as invitations by mail check auth.may_admit: the link is kept and works again when
    the rights come back; revoking it stays with the group."""
    maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
    if maker is None:
        return True
    row = db.session.get(UserLogin, maker.id)
    if row is not None and row.status == UserLogin.BLOCKED:
        return True
    if link.role == "lead":
        return maker.orcid not in current_app.config["ADMIN_ORCIDS"]
    group = group if group is not None else db.session.get(WorkGroup, link.group_id)
    return group is None or not may_make(maker, group)


def _paused_said():
    return de_en("Dieser Link ist zurzeit ausgesetzt: Die Person, die ihn erzeugt hat, darf keine Personen mehr in die "
                 "Gruppe holen. Bitte fragen Sie die Leitung der Gruppe nach einem neuen Link.",
                 "This link is suspended for now: the person who created it may no longer bring people into the group. "
                 "Please ask the lead of the group for a new link.")


def _take_use(link):
    """Count one use, in the database and only while uses < max_uses: two people at the same moment cannot both take
    the last place (audit 2026-10-10, A4). True if the use was taken."""
    done = db.session.execute(db.update(GroupJoinLink).where(GroupJoinLink.id == link.id,
                                                             GroupJoinLink.uses < GroupJoinLink.max_uses)
                              .values(uses=GroupJoinLink.uses + 1)
                              .execution_options(synchronize_session=False)).rowcount
    db.session.refresh(link)
    return done == 1


def _used_up():
    return de_en("Dieser Link ist inzwischen aufgebraucht.", "This link has been used up in the meantime.")


def create(group, by, days=DEFAULT_DAYS, max_uses=DEFAULT_USES, role="member"):
    """A new link; returns its address (the token is not kept), or a message why not."""
    from app import groups as groups_mod

    sweep()
    if len(open_for(group, role)) >= MAX_OPEN:
        return None, de_en("Mehr als {n} offene Links je Gruppe sind nicht möglich; bitte zuerst einen widerrufen.",
                           "More than {n} open links per group are not possible; please revoke one first.", n=MAX_OPEN)
    token = secrets.token_urlsafe(32)
    db.session.add(GroupJoinLink(group_id=group.id, role=role, token_hash=_hash(token),
                                 max_uses=max(1, min(int(max_uses), groups_mod.MAX_MEMBERS)),
                                 created_by_id=by.id, expires_at=utcnow() + timedelta(days=days)))
    db.session.commit()
    from app import security_log

    security_log.event("join_link_created", by=by.id, role=role, target=f"group {group.id}")  # Abgleich 2026-10-15, AU-7
    return brand.public_base() + url_for("joinlinks.page", token=token), None


def show_once(group, link):
    """The new link waits in the session, encrypted (the cookie is signed, not encrypted), for the next page."""
    from app import secrets_box

    session[SHOW_KEY] = {"group": group.id, "link": secrets_box.encrypt(link)}


def take_shown(group):
    """The link made just now for this group, once; else None."""
    from app import secrets_box

    held = session.get(SHOW_KEY)
    if not isinstance(held, dict) or held.get("group") != group.id:
        return None
    session.pop(SHOW_KEY, None)
    return secrets_box.decrypt(held.get("link"))


def join(link, user=None, orcid=None, name=""):
    """Make the person a member (or lead) as the link says. Returns (url to go to, message or None)."""
    from app import groups as groups_mod, people_keys

    if user is not None:
        orcid, name = user.orcid, user.name
    person = user or people_keys.account(orcid, create=False)  # an iD added before has a pending account
    from app import orgs

    group = db.session.get(WorkGroup, link.group_id)
    if group is None:
        db.session.delete(link)
        db.session.commit()
        return url_for("dashboard.index"), de_en("Die Gruppe gibt es nicht mehr.", "The group no longer exists.")
    if paused(link, group):
        return url_for("public.index"), _paused_said()
    member = next((m for m in group.members if person is not None and m.user_id == person.id), None)
    if member is not None:
        if link.role == "lead" and member.role != "lead":
            if not _take_use(link):
                db.session.rollback()
                return url_for("public.index"), _used_up()
            member.role = "lead"
            db.session.delete(link)
            db.session.commit()
            _used(link, user, group)
            return url_for("groups.detail", group_id=group.id), None
        return url_for("groups.detail", group_id=group.id), de_en("Sie sind schon in dieser Gruppe.",
                                                                  "You are already in this group.")
    if orgs.new_account_refused(person, orgs.get(orgs.of(group))):
        return url_for("public.index"), orgs.home_full_said()
    if len(group.members) >= groups_mod.MAX_MEMBERS or groups_mod.count_for(person and person.id) >= groups_mod.MAX_GROUPS:
        return url_for("dashboard.index"), de_en("Die Gruppe ist voll, oder Sie sind schon in zu vielen Gruppen.",
                                                 "The group is full, or you are already in too many groups.")
    if not _take_use(link):
        db.session.rollback()
        return url_for("public.index"), _used_up()
    group.members.append(WorkGroupMember(user=person or people_keys.account(orcid, name), name=name or "",
                                         role="lead" if link.role == "lead" else "member",
                                         invited_by_id=link.created_by_id,
                                         via="leadlink" if link.role == "lead" else "link"))
    from app import kind_access

    kind_access.joined(group, user)  # "darf Befragungen anlegen": "create" once (E3)
    if link.role == "lead":
        db.session.delete(link)
    db.session.commit()
    _used(link, user, group)
    return url_for("groups.detail", group_id=group.id), None


def _used(link, user, group):
    """The security log (audit 2026-10-13, AU-7): a join link gave a role in a group. Numbers only, no address."""
    from app import security_log

    security_log.event("join_link_used", account=user.id if user is not None else None, target=group.id,
                       role=link.role, by=link.created_by_id)


def accept_after_orcid(orcid, name):
    """Called by the ORCID callback before it asks whether this iD may sign in: a link the person opened before going
    to ORCID makes the iD a member first, which is its reason to sign in. Returns the url to go to, or None."""
    from app import secrets_box

    held = session.pop(SESSION_KEY, None)
    token = None
    if isinstance(held, dict) and time.time() - float(held.get("at") or 0) <= SESSION_SECONDS:
        token = secrets_box.decrypt(held.get("box"))
    link = valid(token) if token else None
    if link is None:
        return None
    if paused(link):
        flash(_paused_said(), "error")
        return None
    user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
    goal, said = join(link, user=user, orcid=orcid, name=(name or "")[:200])
    flash(said or de_en("Sie sind jetzt in der Gruppe.", "You are now in the group."), "error" if said else "success")
    return goal


def reopen_expired(orcid):
    """Called by the ORCID callback before it checks a block: an account whose period ended, of the type of the course
    whose link this browser opened, opens again with the course's end (app/account_types.py, N8). The token stays in
    the session for accept_after_orcid."""
    from app import account_types, secrets_box

    held = session.get(SESSION_KEY)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > SESSION_SECONDS:
        return False
    link = valid(secrets_box.decrypt(held.get("box")))
    group = db.session.get(WorkGroup, link.group_id) if link is not None and link.role == "member" else None
    user = db.session.scalar(db.select(User).filter_by(orcid=orcid)) if group is not None else None
    if user is None or group.account_type_id is None or paused(link, group):
        return False
    if account_types.reopen_for_course(user, group):
        db.session.commit()
        return True
    return False


def password_way(link, group):
    """Without mail, whoever has the link creates an account with e-mail address and password here: first for courses
    (konzept-nutzertypen-2026-10-15.md, N14), since 2026-10-24 for every group link, so a person without ORCID can
    join (Ralf). With mail on, the address is confirmed by an invitation instead."""
    from app import mail

    return not mail.enabled()


def _no_store(page):
    """The address of the page is the token, so the browser keeps no copy."""
    response = current_app.make_response(page)
    response.headers["Cache-Control"] = "no-store"
    return response


def revoke_lead_links(group):
    """A site admin takes back the open lead links of a group (audit 2026-10-10, A5). Returns how many."""
    return db.session.execute(db.delete(GroupJoinLink).where(GroupJoinLink.group_id == group.id,
                                                             GroupJoinLink.role == "lead")
                              .execution_options(synchronize_session=False)).rowcount
