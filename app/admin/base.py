"""Admin pages (site admins only): researchers (signed-in ORCIDs), AI usage, themes of institutions and groups."""

from flask_login import current_user

from app import kind_access
from app.lang import de_en


def _euro(value):
    """'0,15' or '0.15' -> 0.15, '1.000' -> 1000 in German (units.read_entry in the language of the page; Mathe-Audit
    2026-10-06, Z-4: it was 1); empty or no number -> None (no price)."""
    from app import units

    found = units.read_entry(value)
    return None if found is None else max(found, 0)


CATALOG_UPLOAD_MAX = 5_000_000


DB_FIELDS = ("host", "port", "name", "user", "password")


def _operation_security(app):
    """What the panel "Sicherheit des Betriebs" warns about (audit 2026-10-13, KR-5, SV-5/DP-9):
    keys that are weak (names only, never a value), and a deploy that
    skipped its tests or the check for known vulnerabilities."""
    from app import _deployed_at, key_strength

    deployed = _deployed_at() or {}
    return {"admin_totp": bool(app.config.get("ADMIN_TOTP")), "keys": key_strength.findings(app.config),
            "skipped": deployed.get("skipped") or []}


def _real(*more):
    from app.models import Response

    from app import plugins

    # no further words of a live vote, no imports of an add-on module (app/plugins.py)
    return (Response.source == "real", Response.is_preview.is_(False), Response.not_live_extra(),
            *plugins.counted_responses(), *more)


def _signup_links():
    """The block "Einladungslinks" (app/signup_links.py): the links, the one made just now, and the choices of the
    dialog: organisations (not the guests) with their user types."""
    from app import account_types, orgs, signup_links
    from app import signup_links_web

    links = signup_links.listed()
    choices = [(o, account_types.all_types(hidden=False, org_id=o.id)) for o in orgs.all_orgs(guests=False)]
    return {"links": [(link, orgs.get(link.org_id), account_types.get(link.account_type_id),
                       signup_links.came_by(link), signup_links.is_open(link)) for link in links],
            "new": signup_links_web.take_shown(), "orgs": choices, "uses": signup_links.USES, "days": signup_links.DAYS,
            "default_uses": signup_links.DEFAULT_USES, "default_days": signup_links.DEFAULT_DAYS,
            "one_person_days": signup_links.ONE_PERSON_DAYS,
            "no_limit": signup_links.NO_LIMIT, "no_end": signup_links.NO_END,
            "periods": [(p, signup_links.period_label(p)) for p in signup_links.PERIODS]}


def _period_of(user):
    """User type, period and supervisor of the account for its page (app/account_types.py, N5, N10, N13)."""
    from app import account_types, accounts, passwords

    login = passwords.login_row(user)
    info = account_types.summary(login)
    due = account_types.deletion_due(login)
    from app import orgs

    home = orgs.get(orgs.home_id(user))
    return {"period": info, "types": account_types.all_types(org_id=orgs.home_id(user)),
            "home": home, "home_choices": orgs.all_orgs(guests=False) if orgs.several() else [],
            "also_in": [orgs.get(i) for i in sorted(orgs.ids_of(user) - {orgs.home_id(user), orgs.guest_id()})],
            "supervisors": account_types.supervisors_of(user),
            "supervisor_choices": [u for u in _supervisor_choices(user)
                                   if u not in account_types.supervisors_of(user)],
            "deletion_due": due, "open_points": account_types.open_points(accounts.plan(user)) if due else [],
            "describe_spec": account_types.describe}


def _supervisor_choices(user):
    """Who can supervise the account, picked by name (Ralf 2026-10-18: a number nobody remembers): the people of its
    home organisation with an account, without the account itself; the current supervisors stay in the list."""
    from app import account_types, orgs

    home = orgs.get(orgs.home_id(user))
    people = [u for u, _row in orgs.members_of(home)] if home is not None else []
    for current in account_types.supervisors_of(user):
        if current not in people:
            people.append(current)
    return [u for u in people if u.id != user.id]


def _kind_rows(user):
    """The four survey types of the account (app/kind_access.py) for its page: [(type, level, {lower level: what it
    would take away})], the latter for the question before a lower level (konzept F4)."""
    from app import kind_access

    levels = kind_access.full(kind_access.stored(user))
    rows = []
    for kind in kind_access.KINDS:
        lower = {}
        for lvl in (kind_access.VIEW, kind_access.OFF):
            if lvl != levels[kind]:
                hits = kind_access.affected(user, kind, lvl)
                if hits:
                    lower[lvl] = {"n": len(hits), "running": [s.title for s, _r, run, _o in hits if run],
                                  "only": [s.title for s, _r, _run, only in hits if only]}
        rows.append((kind, levels[kind], lower))
    return rows


def _full_org(org):
    return de_en("{o} hat ihre Höchstzahl an Konten erreicht.", "{o} has reached its maximum number of accounts.", o=org.name)


def _member_match(group, *where):
    """For the search of a list of groups: a member (with `where`: e.g. only the leads) by name or ORCID iD."""
    from app.extensions import db
    from app.models import User, WorkGroupMember

    def condition(match):
        return (db.select(WorkGroupMember.id).outerjoin(User, User.id == WorkGroupMember.user_id)
                .where(WorkGroupMember.group_id == group.id, *where,
                       db.or_(match(User.name), match(WorkGroupMember.name), match(User.orcid))).exists())

    return condition


def _lead_from_outside(text, name=""):
    """The person a site admin names as lead of a group: an ORCID iD (also as the address of the profile) or the
    e-mail address or key of an existing account. Returns (orcid, account or None, name) or a message why not
    (gruppen-freischaltung-konzept.md, E2: the lead need not have an account yet)."""
    from app import accounts, orcid_api, passwords, signin
    from app.extensions import db
    from app.models import User, UserLogin

    text = (text or "").strip()
    orcid = signin.clean(text)
    user = None
    if orcid:
        user = db.session.scalar(db.select(User).filter_by(orcid=orcid, pending=False))
    elif accounts.local_account(text) is not None:
        user = accounts.local_account(text)
    elif passwords.normal_email(text):
        user = db.session.scalar(db.select(User).join(UserLogin, UserLogin.user_id == User.id)
                                 .filter(UserLogin.email == passwords.normal_email(text)))
        if user is None:
            return de_en("Zu dieser E-Mail-Adresse gibt es kein Konto. Bitte die ORCID iD der Person angeben oder zuerst "
                         "ein Konto anlegen.", "There is no account with this email address. Please give the person's "
                         "ORCID iD or create an account first.")
    else:
        return de_en("Bitte eine ORCID iD (Form 0000-0000-0000-0000) oder die E-Mail-Adresse eines Kontos angeben.",
                     "Please give an ORCID iD (form 0000-0000-0000-0000) or the email address of an account.")
    if user is not None:
        return user.orcid, user, user.name or " ".join((name or "").split())[:200]
    name = " ".join((name or "").split())[:200]
    if not name:
        found = orcid_api.lookup(orcid)
        if not found:
            return de_en("Diese ORCID iD gibt es nicht. Bitte die 16 Ziffern prüfen (Form 0000-0000-0000-0000).",
                         "This ORCID iD does not exist. Please check the 16 digits (form 0000-0000-0000-0000).")
        name = found["name"]
    return orcid, None, name


def _make_lead(group, found):
    """Put the person `_lead_from_outside` found into the group as lead, or make the member lead. Returns a message
    if that is not possible, else None; commits."""
    from app import groups as groups_mod, invites, people_keys
    from app.extensions import db
    from app.models import WorkGroupMember

    orcid, user, name = found
    person = user or people_keys.account(orcid, name)  # a pending account for an iD without one
    member = next((m for m in group.members if m.user_id == person.id), None)
    if member is None:
        if len(group.members) >= groups_mod.MAX_MEMBERS:
            return de_en("Mehr als {n} Mitglieder je Gruppe sind nicht möglich.",
                         "More than {n} members per group are not possible.", n=groups_mod.MAX_MEMBERS)
        if groups_mod.count_for(person.id) >= groups_mod.MAX_GROUPS:
            return de_en("Diese Person ist schon in {n} Gruppen; mehr sind nicht möglich.",
                         "This person is already in {n} groups; more are not possible.", n=groups_mod.MAX_GROUPS)
        member = WorkGroupMember(user=person, name=name, role="lead", invited_by_id=current_user.id)
        group.members.append(member)
        kind_access.joined(group, user, current_user)  # "darf Befragungen anlegen": "create" once (E3)
    member.role = "lead"
    db.session.commit()
    invites.notice(user, current_user, group=group, role="lead")  # a mail, if switched on (M5a)
    return None


def _lead_link(group):
    """A lead link for this group (app/joinlinks.py, E2): used once, LEAD_DAYS days; shown once on the next view of
    the panel. Returns a message if it could not be made."""
    from app import joinlinks
    from app import joinlinks_web

    link, said = joinlinks.create(group, current_user, days=joinlinks.LEAD_DAYS, max_uses=1, role="lead")
    if said:
        return said
    joinlinks_web.show_once(group, link)
    return None


def _experiment_said(label, who, state):
    said = {"on": ("„{label}“ ist jetzt für {who} eingeschaltet.", "“{label}” is now switched on for {who}."),
            "off": ("„{label}“ ist für {who} nicht mehr persönlich eingeschaltet. Gruppen und „für alle“ gelten weiter.",
                    "“{label}” is no longer switched on for {who} personally. Groups and “for everyone” still apply."),
            "blocked": ("{who} ist von „{label}“ ausgeschlossen, auch über Gruppen und „für alle“. Befragungen, die die "
                        "Funktion schon nutzen, laufen weiter.", "{who} is kept out of “{label}”, also through groups and "
                        "“for everyone”. Surveys that already use the feature keep running.")}[state]
    return de_en(*said, label=label, who=who)


def _template_sides(org):
    from app import org_designs

    return [{"mode": mode, "label": org_designs.mode_label(mode), "template": org_designs.get(org, mode, template=True),
             "design": org_designs.get(org, mode)} for mode in org_designs.MODES]


def accounts_need_fresh(back):
    from app import accounts_web

    return accounts_web.need_fresh(back)
