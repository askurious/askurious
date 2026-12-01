"""What the groups need of the request: the group of a page (404 or 403 otherwise), the way back and a new group from a
form. The groups themselves: app/groups.py."""
from flask import abort, flash, redirect, request, url_for
from flask_login import current_user
from app import kind_access, orgs
from app.auth import may_create_surveys
from app.extensions import db
from app.lang import de_en
from app.models import User, WorkGroup, WorkGroupMember
from app import groups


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


def create(org, back_url):
    """Make a group in `org` from the dialog "Neue Gruppe", whichever page it stands on (Gruppen, Organisation >
    Gruppen, Administration > Gruppen). By default the maker leads it; an admin may name another lead instead and does
    not become a member then. Returns the response."""
    from app import account_types
    from app import accounts_web
    from app.admin.base import _lead_from_outside, _lead_link, _make_lead
    from app.timeutil import end_of_local_day_utc

    form = request.form
    offer = groups.new_form(org)
    admin = offer["admin"]
    if not admin and not may_create_surveys(current_user):
        abort(403)
    back = redirect(back_url)

    def refused(text):
        flash(text, "error")
        return back

    name = groups._name(form.get("name"))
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
        until = groups._course_end(form)
        if until is None and account_types.needs_input(course.duration):
            return refused(de_en("Bitte ein Enddatum der Lehrveranstaltung ab heute angeben.",
                                 "Please give an end date of the course from today on."))
    if not myself or may_create or course is not None:
        again = accounts_web.need_fresh(back_url)  # it hands out rights: as fresh a sign-in as the other rights actions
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
    elif myself and groups.count_for(current_user.id) >= groups.MAX_GROUPS:
        return refused(de_en("Mehr als {n} Gruppen je Person sind nicht möglich.",
                             "More than {n} groups per person are not possible.", n=groups.MAX_GROUPS))
    group = orgs.put(WorkGroup(name=name, description=(form.get("description") or "").strip()[:groups.MAX_DESCRIPTION],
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
