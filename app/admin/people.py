"""Administration > Forschende: what the list reads from the database. The page (app/admin/pages.py, researchers)
names the filters of its address and shows the rows; the columns, the filters and the numbers are here."""
from datetime import timedelta

from app import account_types, kind_access, orgs
from app.admin import base as admin
from app.extensions import db
from app.models import (
    Organisation,
    OrganisationMember,
    Response,
    Survey,
    SurveyMember,
    User,
    UserLogin,
    WorkGroup,
    WorkGroupMember,
    utcnow,
)
from app.tables import by_text


def _count(column, *where, join=None):
    query = db.select(db.func.count(column))
    if join is not None:
        query = query.join(*join)
    return query.where(*where).scalar_subquery()


def columns():
    """The numbers and names of a person as parts of a query: surveys (as member), running ones, own ones, real
    completed participations in them, the first group and the home organisation."""
    done = admin._real(Response.status == Response.COMPLETED)
    home = (db.select(OrganisationMember.org_id)
            .where(OrganisationMember.user_id == User.id, OrganisationMember.is_home.is_(True))
            .correlate(User).limit(1).scalar_subquery())  # two levels down: named, or it reads "user" anew
    return {
        "surveys": _count(SurveyMember.id, SurveyMember.user_id == User.id),
        "running": _count(SurveyMember.id, SurveyMember.user_id == User.id, Survey.status == Survey.RUNNING,
                          join=(Survey, Survey.id == SurveyMember.survey_id)),
        "own": _count(Survey.id, Survey.created_by_id == User.id),
        "completed": _count(Response.id, SurveyMember.user_id == User.id, *done,
                            join=(SurveyMember, SurveyMember.survey_id == Response.survey_id)),
        "first_group": (db.select(db.func.min(by_text(WorkGroup.name))).join(WorkGroupMember)
                        .where(WorkGroupMember.user_id == User.id).scalar_subquery()),
        # the short name of the home organisation as the column shows it (orgs.short_of): "main" without a row of
        # its own, nothing for guests, so they come last (Ralf, 2026-10-20: the column could not be sorted)
        "home_org": (db.select(db.case((Organisation.key == orgs.GUEST, ""), else_=Organisation.name))
                     .where(Organisation.id == db.func.coalesce(home, orgs.default_id())).correlate(User)
                     .scalar_subquery()),
    }


def search():
    """Where the search of the list looks: name, ORCID iD, e-mail address and the names of the groups."""
    return [User.name, User.orcid, UserLogin.email,
            lambda match: db.exists().where(WorkGroupMember.user_id == User.id, WorkGroupMember.group_id == WorkGroup.id,
                                            match(WorkGroup.name))]


def chosen(kinds_only=False, period=None, type_filter=None, org_filter=None, group_filter=None):
    """The ids of the accounts the filters leave, as a query. kinds_only: only accounts with a survey type below
    "edit" (app/kind_access.py); period: accounts by their period (app/account_types.py, N16): ending within 30 days
    ("soon"), ended, due for deletion; the others: the accounts of one type, organisation or group."""
    base = db.select(User.id).outerjoin(UserLogin, UserLogin.user_id == User.id).where(User.pending.is_(False))
    if kinds_only:
        base = base.where(kind_access.below_edit_clause())
    if period == "soon":
        base = base.where(UserLogin.valid_until.is_not(None), UserLogin.valid_until > utcnow(),
                          UserLogin.valid_until < utcnow() + timedelta(days=account_types.NOTICE_DAYS[0] + 1))
    elif period in ("ended", "due"):
        base = base.where(UserLogin.block_reason == account_types.EXPIRED)
    if type_filter is not None:
        base = base.where(UserLogin.account_type_id == type_filter.id)
    if org_filter is not None:  # the people of one organisation (from the tab "Organisationen")
        base = base.where(User.id.in_(orgs.user_ids_in([org_filter.id])))
    if group_filter is not None:  # the members of one group (Ralf 2026-10-16)
        base = base.where(User.id.in_(db.select(WorkGroupMember.user_id).where(WorkGroupMember.group_id == group_filter.id)))
    if period == "due":  # few rows: the ended ones whose type's months are over (N13)
        due = [uid for uid in db.session.scalars(base) if account_types.deletion_due(db.session.get(UserLogin, uid))]
        base = base.where(User.id.in_(due))
    return base


def group(group_id):
    """The group of the filter, or None."""
    return db.session.get(WorkGroup, group_id or 0)


def group_options():
    """[(id, name)] of every group, apart from the organisation filter; with several organisations named with theirs
    (same names may stand in two organisations)."""
    shorts = {o.id: o.name for o in orgs.all_orgs()} if orgs.several() else None
    return [(g.id, f"{g.name} · {shorts.get(orgs.of(g), '')}" if shorts else g.name) for g in db.session.scalars(
        db.select(WorkGroup).order_by(db.func.lower(WorkGroup.name), WorkGroup.id))]


def rows(ids, cols, admin_orcids=()):
    """The rows of one page of the list, in the order of ids; the numbers are counted for these accounts only.
    admin_orcids: the admins by the server's configuration, whose rights the page does not manage."""
    users = {u.id: u for u in db.session.scalars(db.select(User).where(User.id.in_(ids)))}
    logins = {row.user_id: row for row in db.session.scalars(db.select(UserLogin).where(UserLogin.user_id.in_(ids)))}
    numbers = {row[0]: row for row in db.session.execute(
        db.select(User.id, cols["surveys"], cols["running"], cols["own"], cols["completed"]).where(User.id.in_(ids)))}
    groups_of = {}
    for uid, name in db.session.execute(
            db.select(WorkGroupMember.user_id, WorkGroup.name).join(WorkGroup)
            .where(WorkGroupMember.user_id.in_(ids)).order_by(by_text(WorkGroup.name))):
        groups_of.setdefault(uid, []).append(name)
    out = []
    for uid in ids:
        u, login, (_, n_all, running, own, completed) = users[uid], logins.get(uid), numbers[uid]
        out.append({"user": u, "surveys": n_all, "groups": groups_of.get(u.id, []), "login": login,
                    "blocked": login is not None and login.status == UserLogin.BLOCKED,
                    "managed": u.orcid not in admin_orcids,  # admins: by the server's configuration
                    "running": running, "own": own, "completed": completed,
                    "kinds": kind_access.clean(login.kinds) if login is not None else None,
                    "period": account_types.summary(login),
                    "org_name": orgs.short_of(u)})  # the short name on the platform's pages
    return out


def total():
    """How many accounts there are (without the pending ones)."""
    return db.session.scalar(db.select(db.func.count(User.id)).where(User.pending.is_(False)))


def reset_requests():
    """[(User, UserLogin)] of the requests "Passwort vergessen?" from the sign-in page (auth.forgot_password),
    oldest first."""
    return db.session.execute(
        db.select(User, UserLogin).join(UserLogin, UserLogin.user_id == User.id)
        .where(UserLogin.reset_requested_at.is_not(None)).order_by(UserLogin.reset_requested_at)).all()


def experiment_choices():
    """The persons (signed in at least once) and the groups an experimental feature can be switched on for, by name."""
    people = sorted(db.session.scalars(db.select(User).where(User.pending.is_(False))), key=lambda u: (u.display_name.casefold(), u.id))
    groups = sorted(db.session.scalars(db.select(WorkGroup)), key=lambda w: (w.name.casefold(), w.id))
    return people, groups
