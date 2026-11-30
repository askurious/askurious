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
from flask import abort, flash, redirect, request, url_for
from flask_login import current_user

from app import kind_access, orgs, people_keys
from app.auth import may_create_surveys
from app.extensions import db
from app.lang import de_en
from app.models import Construct, User, WorkGroup, WorkGroupMember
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


def count_of(key):
    """count_for the account with this key (ORCID iD or "q-..."), for callers that still hold a key."""
    user = people_keys.account(key, create=False)
    return count_for(user.id) if user is not None else 0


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


def _group(group_id, lead=False):
    """The group if the current user is a member (with lead=True: one of its leads); to everyone else it does
    not exist."""
    group = db.session.get(WorkGroup, group_id)
    if group is None or group.member_of(current_user) is None:
        abort(404)
    if lead and not group.led_by(current_user):
        flash(de_en("Das kann nur die Leitung der Gruppe.", "Only the lead of the group can do that."), "error")
        abort(redirect(url_for("groups.detail", group_id=group.id)))
    return group


def _back(group, anchor=""):
    return redirect(url_for("groups.detail", group_id=group.id) + anchor)


def end_shares_of(group, key):
    """end_shares_of_user for the account with this key (ORCID iD or "q-..."), for callers that still hold a key."""
    return end_shares_of_user(group, people_keys.account(key, create=False))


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
    admin = site or (org is not None and orgs.is_admin_of(current_user, org.id))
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


def create(org, back_url):
    """Make a group in `org` from the dialog "Neue Gruppe", whichever page it stands on (Gruppen, Organisation >
    Gruppen, Administration > Gruppen). By default the maker leads it; an admin may name another lead instead and does
    not become a member then. Returns the response."""
    from app import account_types, accounts
    from app.admin.base import _lead_from_outside, _lead_link, _make_lead
    from app.timeutil import end_of_local_day_utc

    form = request.form
    offer = new_form(org)
    admin = offer["admin"]
    if not admin and not may_create_surveys(current_user):
        abort(403)
    back = redirect(back_url)

    def refused(text):
        flash(text, "error")
        return back

    name = _name(form.get("name"))
    picked = form.get("lead_user", type=int) if admin else None
    typed = (form.get("lead") or "").strip() if admin else ""
    by_link = offer["lead_link"] and not picked and not typed and form.get("lead_link") == "1"
    myself = not (picked or typed or by_link)
    course = account_types.get(form.get("account_type")) if admin and form.get("account_type") else None
    may_create = offer["may_create"] and form.get("members_create") == "1"
    if not name:
        return refused(de_en("Bitte einen Namen für die Gruppe angeben.", "Please give the group a name."))
    if orgs.group_name_taken(name, org.id):  # unique within the organisation (2026-10-16)
        return refused(orgs.name_taken_said(name))
    until = None
    if course is not None:
        if course not in offer["types"]:
            abort(400)
        until = _course_end(form)
        if until is None and account_types.needs_input(course.duration):
            return refused(de_en("Bitte ein Enddatum der Lehrveranstaltung ab heute angeben.",
                                 "Please give an end date of the course from today on."))
    if not myself or may_create or course is not None:
        again = accounts.need_fresh(back_url)  # it hands out rights: as fresh a sign-in as the other rights actions
        if again:
            return again
    found = None
    if picked:
        user = db.session.get(User, picked)
        if user is None or not orgs.is_member(user, org.id):
            abort(400)
        found = (user.orcid, user, user.name)
    elif typed:
        lead_name = form.get("lead_name") or ""
        if not lead_name.strip() and not offer["lead_link"]:  # as before on the organisation's page: no ORCID lookup
            from app import signin

            key = signin.clean(typed) or typed
            lead_name = orgs.display_name(key) or key
        found = _lead_from_outside(typed, lead_name)
        if isinstance(found, str):
            from app import passwords

            # an address: the same answer whether it has no account or one outside the organisation (only a platform
            # admin is told which)
            return refused(found if offer["lead_link"] or not passwords.normal_email(typed) else orgs.not_in_org())
        if found[1] is not None and not offer["lead_link"] and not orgs.is_member(found[1], org.id):
            return refused(orgs.not_in_org())
        if found[1] is None and not offer["lead_link"]:
            # an iD without an account comes in from outside: only where the organisation lets its admins bring
            # people in, and while it has a place left
            if not orgs.may_bring_in(current_user, org.id, found[0]):
                return refused(orgs.not_brought_in(org.id))
            if orgs.accounts_left(org) == 0:
                return refused(orgs.home_full_said())
    elif myself and count_for(current_user.id) >= MAX_GROUPS:
        return refused(de_en("Mehr als {n} Gruppen je Person sind nicht möglich.",
                             "More than {n} groups per person are not possible.", n=MAX_GROUPS))
    group = orgs.put(WorkGroup(name=name, description=(form.get("description") or "").strip()[:MAX_DESCRIPTION],
                               created_by_id=current_user.id, may_create=may_create), org)
    if course is not None:
        group.account_type_id = course.id
        group.course_until = end_of_local_day_utc(until) if until is not None else None
    db.session.add(group)
    if myself:
        group.members.append(WorkGroupMember(user_id=current_user.id, name=current_user.name, role="lead",
                                             invited_by_id=current_user.id))
        kind_access.joined(group, current_user._get_current_object(), current_user)
        db.session.commit()
        said = de_en("Gruppe „{name}“ angelegt. Sie leiten sie; fügen Sie jetzt Mitglieder hinzu.",
                     "Group “{name}” created. You lead it; now add members.", name=name)
    elif by_link:
        db.session.commit()
        _lead_link(group)
        said = de_en("Gruppe „{g}“ angelegt. Schicken Sie den Leitungslink der Person, die sie leiten soll; wer ihn "
                     "zuerst öffnet und sich anmeldet, leitet die Gruppe.", "Group “{g}” created. Send the lead link to "
                     "the person who is to lead it; the first person who opens it and signs in leads the group.",
                     g=name)
    else:
        not_ok = _make_lead(group, found)
        if not_ok:
            db.session.rollback()
            return refused(not_ok)
        said = de_en("Gruppe „{g}“ angelegt; {name} leitet sie. Sie selbst sind nicht Mitglied.",
                     "Group “{g}” created; {name} leads it. You are not a member yourself.", g=name,
                     name=found[2] or found[0])
    if admin:
        from app import security_log

        security_log.event("organisation_group_created", by=current_user.id, target=f"group {group.id}")
    flash(said, "success")
    return _back(group) if myself else back
