"""The request's side of invite_links: a new link from the form."""
import secrets
from datetime import timedelta

from flask import abort

from app import invite_links
from app.extensions import db
from app.lang import de_en
from app.models import MemberInvite, utcnow


def make(survey, people, role, days, end_day, by):
    """The invitations, one per person: [(invite, token)], or a message why not. An address that has an account
    already becomes a link as well (its holder accepts it signed in); a new link for the same address replaces the
    open one of this survey."""
    from app import invites, mail, mailqueue
    from app.timeutil import end_of_local_day_utc

    refused = invites.invite_refusal(by, survey=survey)
    if refused:
        return refused
    if role not in invite_links.ROLES or days not in invite_links.DAYS:
        abort(400)
    if not people:
        return de_en("Bitte mindestens eine Person mit Namen eintragen.", "Please enter at least one person with a name.")
    if len(people) > invite_links.MAX_PEOPLE:
        return de_en("Höchstens {n} Personen auf einmal.", "At most {n} people at once.", n=invite_links.MAX_PEOPLE)
    invites.sweep()
    mailqueue.lock_account(by.id)
    sent = mailqueue.sent_by(by.id, invites.KIND, utcnow() - timedelta(days=1))
    if sent + len(people) > invites.PER_DAY:
        return de_en("Mehr als {n} Einladungen in 24 Stunden sind nicht möglich (heute noch {r}).",
                     "More than {n} invitations within 24 hours are not possible ({r} left today).",
                     n=invites.PER_DAY, r=max(0, invites.PER_DAY - sent))
    until = end_of_local_day_utc(end_day)
    rows = []
    for name, email in people:
        if email:
            db.session.execute(db.delete(MemberInvite).where(MemberInvite.survey_id == survey.id,
                                                             MemberInvite.email == email))
        token = secrets.token_urlsafe(32)
        invite = MemberInvite(survey_id=survey.id, role=role, email=email, name=name, token_hash=invites._hash(token),
                              created_by_id=by.id, expires_at=utcnow() + timedelta(days=days), access_until=until,
                              handed_out=True)
        db.session.add(invite)
        mailqueue.record(by.id, invites.KIND)  # counts for PER_DAY as a mailed invitation does
        rows.append((invite, token))
    db.session.commit()
    from app import security_log

    security_log.event("invitation_links", by=by.id, role=role, target=f"survey {survey.id}",
                       counts={"links": len(rows), "with_address": sum(1 for _n, e in people if e),
                               "mail": int(mail.enabled())})
    return rows
