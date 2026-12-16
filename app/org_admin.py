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

from flask_login import current_user

from app import account_types, kind_access, mail, orgs, passwords
from app.extensions import db
from app.models import OrgJoinUse, User, UserLogin, utcnow

JOIN_DAYS = 14        # an invitation link to join (people_action, join) is valid this long
JOIN_SALT = "org-join"


def _log(name, **fields):
    from app import security_log

    security_log.event(name, by=current_user.id, **fields)


def set_factor_required(org, on):
    """Whether every account at home in `org` needs a second factor (orgs.factor_required, Ralf 2026-12-16)."""
    org.factor_required = bool(on)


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
    """The signer of the links: the researchers' session key where the server has one (the participants' and the
    interviewers' sides never hold it, app/cookies.py), else SECRET_KEY. The links SECRET_KEY signed until 2026-11 have
    run out (JOIN_DAYS), so a server with the researchers' key no longer reads any signed with SECRET_KEY, which the
    other sides hold as well (security check 2026-12-13)."""
    from flask import current_app
    from itsdangerous import URLSafeTimedSerializer

    from app import cookies

    return [URLSafeTimedSerializer(cookies.researcher_key() or current_app.secret_key, salt=JOIN_SALT)]


def join_token(org, user, by):
    """A signed invitation for one account to join `org`, valid JOIN_DAYS and once (note_join_use). It names the sign-in
    version of its maker: once that account signs out everywhere or gets a new password, its links end with it."""
    from app import auth

    return _join_serializers()[0].dumps({"o": org.id, "u": user.id, "b": by.id, "sv": auth._sign_in_version(by.id)})


def _join_digest(token):
    import hashlib

    return hashlib.sha256(("org-join:" + token).encode()).hexdigest()


def join_of(token):
    """(org, inviter) of a valid invitation for the signed-in account, or None: not taken before, the inviter still an
    admin of the organisation (or a site admin) with the sign-in version the link names, and still allowed to bring
    this account in (orgs.may_bring_in)."""
    from itsdangerous import BadSignature

    data = None
    for serializer in _join_serializers():
        try:
            data = serializer.loads(token, max_age=JOIN_DAYS * 86400)
            break
        except (BadSignature, ValueError, TypeError):
            continue
    if not isinstance(data, dict) or data.get("u") != current_user.id or "sv" not in data:
        return None
    if db.session.scalar(db.select(OrgJoinUse.id).where(OrgJoinUse.token_hash == _join_digest(token))) is not None:
        return None  # taken already (security check 2026-12-13): a removed member does not come back with it
    org = orgs.get(data.get("o"))
    inviter = db.session.get(User, data.get("b") or 0)
    if org is None or org.key == orgs.GUEST or inviter is None:
        return None
    from app import accounts, auth

    if accounts.is_blocked(inviter) or data["sv"] != auth._sign_in_version(inviter.id):
        return None
    if not (orgs.is_admin_of(inviter, org.id) or orgs.site_admin(inviter)):
        return None
    if not orgs.may_bring_in(inviter, org.id, current_user):
        return None
    return org, inviter


def note_join_use(token):
    """The invitation `token` was taken: it holds no more. Rows past the links' lifetime go on the way. The caller
    commits."""
    from datetime import timedelta

    db.session.execute(db.delete(OrgJoinUse).where(OrgJoinUse.used_at < utcnow() - timedelta(days=JOIN_DAYS + 1)))
    db.session.add(OrgJoinUse(token_hash=_join_digest(token), used_at=utcnow()))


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


# --- Nutzertypen (Ralf 2026-10-16: per organisation, each starts with "Mitarbeitende" only) ----------------------------


# --- the lists of the pages (what they read from the database) -----------------------------------------------------------

def _count(column, *where, join=None):
    query = db.select(db.func.count(column))
    if join is not None:
        query = query.join(*join)
    return query.where(*where).scalar_subquery()


def _group_here(org):
    from app.models import WorkGroup

    return orgs.column(WorkGroup.org_id) == org.id


def people_columns(org):
    """The numbers and names of a person as parts of a query; the numbers count only the organisation's own surveys:
    what someone does elsewhere is not the organisation's business."""
    from app.models import OrganisationMember, Response, Survey, SurveyMember, WorkGroup, WorkGroupMember
    from app.tables import by_text

    here = orgs.column(Survey.org_id) == org.id
    real = (Response.source == "real", Response.is_preview.is_(False), Response.not_live_extra(),
            Response.status == Response.COMPLETED)
    home_row = db.exists().where(OrganisationMember.user_id == User.id, OrganisationMember.is_home.is_(True),
                                 OrganisationMember.org_id == org.id)
    if org.id == orgs.default_id():  # "main" is the home of everyone without a home row
        home_row = db.or_(home_row, ~db.exists().where(OrganisationMember.user_id == User.id,
                                                       OrganisationMember.is_home.is_(True)))
    return {
        "surveys": _count(SurveyMember.id, SurveyMember.user_id == User.id, here,
                          join=(Survey, Survey.id == SurveyMember.survey_id)),
        "running": _count(SurveyMember.id, SurveyMember.user_id == User.id, here, Survey.status == Survey.RUNNING,
                          join=(Survey, Survey.id == SurveyMember.survey_id)),
        "own": _count(Survey.id, Survey.created_by_id == User.id, here),
        "completed": (db.select(db.func.count(Response.id))
                      .join(SurveyMember, SurveyMember.survey_id == Response.survey_id)
                      .join(Survey, Survey.id == Response.survey_id).where(SurveyMember.user_id == User.id, here, *real)
                      .scalar_subquery()),
        "first_group": (db.select(db.func.min(by_text(WorkGroup.name))).join(WorkGroupMember)
                        .where(WorkGroupMember.user_id == User.id, _group_here(org)).scalar_subquery()),
        "home": db.case((home_row, 0), else_=1),
    }


def people_search(org):
    """Where the search of the people looks: name, ORCID iD and the names of the organisation's groups."""
    from app.models import WorkGroup, WorkGroupMember

    return [User.name, User.orcid,
            lambda match: db.exists().where(WorkGroupMember.user_id == User.id, WorkGroupMember.group_id == WorkGroup.id,
                                            _group_here(org), match(WorkGroup.name))]


def groups_of(org):
    """The groups of the organisation, by name."""
    from app.models import WorkGroup

    return list(db.session.scalars(db.select(WorkGroup).where(_group_here(org))
                                   .order_by(db.func.lower(WorkGroup.name), WorkGroup.id)))


def people_chosen(org, group=None, kinds_only=False, period=None):
    """The ids of the organisation's accounts the filters leave, as a query. group: the members of one group (Ralf
    2026-10-16); kinds_only: as on the platform, survey types below "Bearbeiten"; period: accounts by their period
    (app/account_types.py, N16), ending soon or ended."""
    from datetime import timedelta

    from app.models import WorkGroupMember

    base = (db.select(User.id).outerjoin(UserLogin, UserLogin.user_id == User.id)
            .where(User.id.in_(orgs.user_ids_in([org.id])), User.pending.is_(False)))
    if group is not None:
        base = base.where(User.id.in_(db.select(WorkGroupMember.user_id).where(WorkGroupMember.group_id == group.id)))
    if kinds_only:
        base = base.where(kind_access.below_edit_clause())
    if period == "soon":
        base = base.where(UserLogin.valid_until.is_not(None), UserLogin.valid_until > utcnow(),
                          UserLogin.valid_until < utcnow() + timedelta(days=account_types.NOTICE_DAYS[0] + 1))
    elif period == "ended":
        base = base.where(UserLogin.block_reason == account_types.EXPIRED)
    return base


def people_rows(org, ids, cols, viewer):
    """The rows of one page of the people, in the order of ids. viewer: the admin who looks, for what they may do."""
    from app import org_delete
    from app.models import WorkGroup, WorkGroupMember
    from app.tables import by_text

    users = {u.id: u for u in db.session.scalars(db.select(User).where(User.id.in_(ids)))}
    logins = {row.user_id: row for row in db.session.scalars(db.select(UserLogin).where(UserLogin.user_id.in_(ids)))}
    numbers = {row[0]: row for row in db.session.execute(
        db.select(User.id, cols["surveys"], cols["running"], cols["own"], cols["completed"]).where(User.id.in_(ids)))}
    members = {m.user_id: m for m in org.members if m.user_id is not None}
    groups = {}
    for user_id, name in db.session.execute(
            db.select(WorkGroupMember.user_id, WorkGroup.name).join(WorkGroup).where(
                _group_here(org), WorkGroupMember.user_id.in_(ids)).order_by(by_text(WorkGroup.name))):
        groups.setdefault(user_id, []).append(name)
    marks = org_delete.of_org(org)
    rows = []
    for uid in ids:
        user, login, (_, n_all, running, own, completed) = users[uid], logins.get(uid), numbers[uid]
        managed = orgs.manages(viewer, user, org)
        home = orgs.home_id(user) == org.id
        rows.append({"user": user, "member": members.get(user.id), "home": home,
                     "login": login, "period": account_types.summary(login), "groups": groups.get(user.id, []),
                     "surveys": n_all, "running": running, "own": own, "completed": completed,
                     "kinds": kind_access.clean(login.kinds) if login is not None else None,
                     "blocked": login is not None and login.status == UserLogin.BLOCKED,
                     "managed": managed, "why": None if managed or not home else orgs.not_managed_said(user, org),
                     "deletion": marks.get(uid), "deletion_due": uid in marks and (marks[uid].due_at <= utcnow() or bool(marks[uid].open_points)),
                     "removable": home and bool(org_delete.other_orgs(user, org))
                     and orgs.may_remove(viewer, user, org),
                     "admin_change": _admin_change(viewer, user, org)})
    return rows


def link_way(user, row=None):
    """How an organisation's admin hands this account a one-time link (the link signs in as the person): "mail" to the
    address on file while mail is on, never on the screen; "screen" for an account that has no password yet (a new
    account, mail off). None otherwise: an account with a password gets no link from an admin of the organisation
    while mail is off, also not to its own request "Passwort vergessen?"; that request is answered by the admins of
    the platform (Administration > Personen). `row` (its UserLogin) is kept for the callers."""
    if mail.enabled():
        return "mail"
    if not passwords.has_password(user):
        return "screen"
    return None


def answers_request(viewer, user, row):
    """May `viewer` answer the open request "Passwort vergessen?" of `user` on the organisation's pages (a link or
    "Erledigt")? Site admins always; an admin of the organisation only where it may hand the account a link."""
    return bool(getattr(viewer, "is_admin", False)) or link_way(user, row) is not None


def reset_requests(org, viewer):
    """[(User, UserLogin)] of the requests "Passwort vergessen?" (auth.forgot_password, without e-mail) of the accounts
    `viewer` manages in `org` (orgs.manages: at home here, no other admin, no roles beyond), oldest first, and only
    those `viewer` may answer here (answers_request). The site admins see every request under Administration >
    Personen and answer those of accounts with a password."""
    pairs = db.session.execute(
        db.select(User, UserLogin).join(UserLogin, UserLogin.user_id == User.id)
        .where(UserLogin.reset_requested_at.is_not(None)).order_by(UserLogin.reset_requested_at, User.id)).all()
    return [(user, login) for user, login in pairs
            if orgs.manages(viewer, user, org) and answers_request(viewer, user, login)]


def reset_count(org, viewer):
    """How many requests "Passwort vergessen?" wait for `viewer` in `org` (the number on the tab "Personen")."""
    return len(reset_requests(org, viewer))


def _admin_change(viewer, user, org):
    """What the star in the row of the list does (Ralf 2026-12-02): "admin" makes the person an admin, "member" takes
    the role back; None where orgs.admin_change_refusal says no (oneself, a site admin, the last admin, ...)."""
    make = not orgs.is_admin_of(user, org.id)
    if orgs.admin_change_refusal(viewer, user, org, make) is not None:
        return None
    return "admin" if make else "member"


def survey_columns(since):
    """The numbers and names of a survey of the organisation as parts of a query: real completed participations in
    all and since `since` (the period of the dashboard), the first person involved, the order of kinds and states."""
    from app.extensions import json_given
    from app.models import Response, Survey, SurveyMember
    from app.tables import by_text

    real = (Response.survey_id == Survey.id, Response.status == Response.COMPLETED, Response.source == "real",
            Response.not_live_extra(),
            Response.is_preview.is_(False))
    return {
        "done": db.select(db.func.count(Response.id)).where(*real).scalar_subquery(),
        "period": db.select(db.func.count(Response.id)).where(*real, Response.completed_at >= since).scalar_subquery(),
        "first_member": (db.select(by_text(SurveyMember.name)).where(SurveyMember.survey_id == Survey.id)
                         .order_by(SurveyMember.position, SurveyMember.id).limit(1).scalar_subquery()),
        "kind": db.case((json_given(Survey.live), 1), (json_given(Survey.interview), 2),
                        (json_given(Survey.sampling), 3), else_=0),
        "status": db.case({Survey.DRAFT: 0, Survey.RUNNING: 1, Survey.CLOSED: 2}, value=Survey.status, else_=3),
    }


def survey_search():
    """Where the search of the surveys looks: title, code and the names of the people involved."""
    from app.models import Survey, SurveyMember

    return [Survey.title, Survey.code,
            lambda match: db.exists().where(SurveyMember.survey_id == Survey.id, match(SurveyMember.name))]


def surveys_listed(org, cols):
    """(Survey, completed, completed in the period) of the surveys the list shows, as a query: imported analyses of
    an add-on module are no surveys of the organisation, and those whose admins asked to be left out are not listed."""
    from app import plugins
    from app.models import Survey

    return (db.select(Survey, cols["done"], cols["period"])
            .where(orgs.column(Survey.org_id) == org.id, *plugins.counted_surveys())
            .where(Survey.admin_hidden.is_(False)))


def surveys_hidden(org):
    """How many surveys of the organisation are left out of the list."""
    from app.models import Survey

    return db.session.scalar(db.select(db.func.count(Survey.id)).where(orgs.column(Survey.org_id) == org.id,
                                                                       Survey.admin_hidden.is_(True)))


def survey_members(sids):
    """{survey id: [names of the people involved]}, in their order."""
    from app.models import SurveyMember

    members = {}
    for sid, name in db.session.execute(db.select(SurveyMember.survey_id, SurveyMember.name).where(
            SurveyMember.survey_id.in_(sids)).order_by(SurveyMember.position, SurveyMember.id)):
        members.setdefault(sid, []).append(name)
    return members


# ---- what the organisation's management sets on a group ----

def group_may_create(group, wanted, by):
    """Whether the members of a group may create surveys."""
    from app import groups

    groups.set_may_create(group, wanted, by)
    _log("group_may_create", target=f"group {group.id}", kind=str(group.may_create))


def group_kinds(group, preset):
    """The survey types a group starts with (None: none of its own)."""
    from app import groups

    groups.set_kinds_preset(group, preset)
    _log("kinds_changed", target=f"group {group.id}", kind=kind_access.encode(group.kinds_preset) or "none")


def group_course(group, account_type, until):
    """Make a group a course: its members get this user type until the end of that local day (None: no course, or
    a type without an end)."""
    from app import groups

    groups.set_course(group, account_type, until)
    _log("course_changed", target=f"group {group.id}",
         kind=(account_type.key or str(account_type.id)) if account_type is not None else "none")
