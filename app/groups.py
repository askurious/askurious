"""Groups: named lists of researchers, to share things with all of them at once.

A group owns nothing. Surveys and designs stay with persons; a group only carries access to what was shared
with it: surveys (app/access.py) and designs (app/designs.py). Deleting a group or leaving one therefore loses nothing, it only ends
the access that came through the group. Members are stored by ORCID iD and added directly, like the co-owners
of a survey; everyone can leave at any time. Two roles: "lead" manages the group, "member" sees it.

Who may create groups: who may create surveys (auth.may_create_surveys), and site admins without becoming a member,
naming the first lead (app/admin/base.py group_new, gruppen-freischaltung-konzept.md). Being a member of a group lets a
person sign in, like an invitation to a survey does (auth._may_sign_in). Two things only a site admin can give
a group (app/admin/base.py): that its members may create surveys of their own, and the theme of an institution.
"""
from flask_login import current_user

from app import orgs, people_keys
from app.auth import may_create_surveys
from app.extensions import db
from app.lang import de_en
from app.models import Construct, WorkGroup, WorkGroupMember

MAX_NAME = 80
MAX_DESCRIPTION = 500
MAX_GROUPS = 50     # memberships per researcher
MAX_MEMBERS = 200   # per group


def of(user, within=None):
    """The groups this researcher is a member of, by name; with `within` (a survey, design, linked element or
    research project) only those of its organisation, the ones it can be shared with (app/orgs.py, A8)."""
    query = (db.select(WorkGroup).join(WorkGroupMember).filter(WorkGroupMember.user_id == user.id)
             .order_by(db.func.lower(WorkGroup.name), WorkGroup.id))
    if within is not None:
        from app import orgs

        query = query.filter(orgs.column(WorkGroup.org_id) == orgs.of(within))
    return list(db.session.scalars(query))


def ids_of(user):
    """Subquery: ids of the groups this researcher is a member of."""
    return db.select(WorkGroupMember.group_id).filter(WorkGroupMember.user_id == user.id)


def count_for(user_id):
    """In how many groups this account is (MAX_GROUPS)."""
    if user_id is None:
        return 0
    return db.session.scalar(db.select(db.func.count(WorkGroupMember.id)).filter_by(user_id=user_id))


def in_nav(user):
    """Show "Gruppen" in the header? Only to those who are in a group or may create one."""
    return may_create_surveys(user) or count_for(user.id) > 0


def colleagues(user, like=None):
    """Members of this researcher's groups (without the researcher), for the people search: (account key, name)."""
    query = (db.select(WorkGroupMember).filter(WorkGroupMember.group_id.in_(ids_of(user)),
                                               WorkGroupMember.user_id.is_not(None),
                                               WorkGroupMember.user_id != user.id)
             .order_by(WorkGroupMember.id))
    found = {}
    for m in db.session.scalars(query):
        name = m.display_name
        if m.user_id not in found and (like is None or like.lower() in name.lower()):
            found[m.user_id] = (people_keys.key_for(m.user), name)
    return list(found.values())


def label(group):
    """A group's name with its lead, wherever a group is named to people who may not know it: names are free
    and not unique."""
    leads = [m.display_name for m in group.leads()]
    if not leads:
        return group.name
    return de_en("{name} (Leitung: {leads}{more})", "{name} (lead: {leads}{more})", name=group.name, leads=", ".join(leads[:2]),
                 more=de_en(" u. a.", " et al.") if len(leads) > 2 else "")


def _name(value):
    return " ".join(str(value or "").split())[:MAX_NAME]


def end_shares_of_user(group, owner):
    """Someone leaves the group (also by deleting the account): what this person shared with it is no longer
    shared (surveys that already use a design or a linked element keep it)."""
    if owner is None:
        return []
    for share in list(group.design_shares):
        if share.design.owner_id == owner.id:
            db.session.delete(share)
    for share in list(group.construct_shares):  # linked elements this person made (only the maker shares them)
        if db.session.get(Construct, share.construct_id).created_by_id == owner.id:
            group.construct_shares.remove(share)
    # surveys this person shared with the group: no longer shared, unless another admin of the survey is still in
    # the group (who could share it again at once). Returns the titles of the surveys that stay shared for that reason
    staying = {m.user_id for m in group.members if m.user_id is not None and m.user_id != owner.id}
    kept = []
    for link in list(group.survey_links):
        if link.added_by_id != owner.id:
            continue
        if any(m.role == "admin" and m.user_id in staying for m in link.survey.members):
            kept.append(link.survey.title)
        else:
            group.survey_links.remove(link)
    return kept


def rename(group, name, description=None):
    """A group's new name and, when given, its description (cut to its length). The caller commits."""
    group.name = name
    if description is not None:
        group.description = description.strip()[:MAX_DESCRIPTION]


def set_role(member, role):
    """A member's role in the group. The caller commits."""
    member.role = role


def set_course(group, account_type, until):
    """Make a group a course (Lehrveranstaltung, app/account_types.py, N7): new accounts that come in through it
    take this user type, valid until the end of that local day (None: no course, or a type without an end)."""
    from app.timeutil import end_of_local_day_utc

    if account_type is None:
        group.account_type_id, group.course_until = None, None
    else:
        group.account_type_id = account_type.id
        group.course_until = end_of_local_day_utc(until) if until is not None else None


def set_kinds_preset(group, preset):
    """The survey types new accounts take over once through this group (app/kind_access.py, F9); None: none."""
    group.kinds_preset = preset


def set_may_create(group, wanted, by):
    """Whether whoever newly joins the group may create surveys; the members get "Anlegen" with it."""
    from app import kind_access

    group.may_create = wanted
    kind_access.group_allowed(group, by)


def make_lead(member):
    """Make a member of a group one of its leads."""
    set_role(member, "lead")


def remove(group):
    """Delete a group: memberships and shares go, the shared things stay with their owners. Research projects
    (AInstein) name the groups they are shared with in a list (ResearchProject.shares): the group goes from there too."""
    from app.models import MemberInvite, ResearchProject

    db.session.execute(db.delete(MemberInvite).where(MemberInvite.group_id == group.id))  # open invitations (app/invites.py)
    from app.models import GroupJoinLink

    db.session.execute(db.delete(GroupJoinLink).where(GroupJoinLink.group_id == group.id))  # its join links (app/joinlinks.py)
    from app.models import CodingMember

    # its role "Kodieren" in analyses of interview guides (app/transcript_coding/base.py)
    db.session.execute(db.delete(CodingMember).where(CodingMember.kind == CodingMember.GROUP,
                                                     CodingMember.group_id == group.id))
    for project in db.session.scalars(db.select(ResearchProject).where(ResearchProject.shares.isnot(None))):
        shares = project.shares if isinstance(project.shares, list) else []
        kept = [s for s in shares if not (isinstance(s, dict) and s.get("kind") == "group" and s.get("group_id") == group.id)]
        if len(kept) != len(shares):
            project.shares = kept
    db.session.delete(group)


def new_form(org):
    """What the one dialog "Neue Gruppe" (groups/_new.html) offers in `org`: the same dialog and the same way for every
    page and everyone (Ralf 2026-10-24). Admins of the organisation and site admins also choose the lead, "Anlegen"
    for who joins and a course; a lead link only site admins, since only theirs stays valid (joinlinks.paused)."""
    site = orgs.acts_as_site_admin(current_user)
    admin = site or (org is not None and orgs.acts_as_org_admin(current_user, org.id))
    people = [u for u, _ in orgs.members_of(org) if u.id != current_user.id] if admin and org is not None else []
    return {"org": org, "admin": admin, "lead_link": site, "people": people,
            "types": orgs.allowed_types(org) if admin else [],
            "may_create": admin and (org is None or org.may_create is not False)}


def _course_end(form):
    from datetime import date

    from app.timeutil import local_today

    try:
        until = date.fromisoformat(form.get("course_until") or "")
    except ValueError:
        return None
    return until if until >= local_today() else None


def shared_designs(group):
    """The designs shared with the group, by name."""
    from app.models import Design, DesignGroupShare

    return list(db.session.scalars(
        db.select(Design).join(DesignGroupShare).filter(DesignGroupShare.group_id == group.id).order_by(Design.name)))


def shared_constructs(group):
    """The linked elements shared with the group, by name."""
    from app.models import Construct, ConstructGroupShare

    return list(db.session.scalars(db.select(Construct).join(ConstructGroupShare)
                                   .filter(ConstructGroupShare.group_id == group.id).order_by(Construct.name)))


def makers_of(things):
    """{account: name} of those who made the things (linked elements) of a list."""
    from app.models import User

    return {u.id: u.display_name for u in db.session.scalars(
        db.select(User).filter(User.id.in_({thing.created_by_id for thing in things})))}


def sign_in_rows(group):
    """{account: its sign-in row} of the members with an account: the end of each one's time in a course."""
    from app.models import UserLogin

    ids = [m.user_id for m in group.members if m.user_id]
    return {r.user_id: r for r in db.session.scalars(db.select(UserLogin).where(UserLogin.user_id.in_(ids)))}

