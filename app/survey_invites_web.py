"""The request's side of survey_invites: the invitation a participant came with."""
from app.extensions import db
from app.models import SurveyInvite
from app import survey_invites


def capture(survey, args):
    """The personal link was opened: remember the entry for this participation (not the token, nothing stored)."""
    from flask import session

    value = args.get(survey_invites.PARAM)
    if not value:
        return
    invite = survey_invites.find(survey, value)
    if invite is not None and invite.status != SurveyInvite.OPTOUT:
        session[survey_invites.session_key(survey)] = invite.id


def refusal(survey):
    """Why this browser may not begin a participation (only_invited): "missing" without a personal link of the list,
    "used" once its link began or ended a participation (also in another browser); else None. Nothing about the
    entry goes into the participation, as before (M6)."""
    from flask import session

    if not survey_invites.only_invited(survey):
        return None
    invite = db.session.execute(db.select(*survey_invites._SEEN).where(
        SurveyInvite.id == (session.get(survey_invites.session_key(survey)) or 0))).first()
    if invite is None or invite.survey_id != survey.id or invite.status == SurveyInvite.OPTOUT:
        return "missing"
    if invite.status != SurveyInvite.OPEN or invite.pending_status is not None:
        return "used"
    return None


def started(survey):
    """The participation of this browser was stored: its entry is "begonnen" (noted only; the list shows it after the
    next daily step, apply_states). Returns False if the survey takes only invited people (only_invited) and this
    browser's link is missing or began a participation already: then the caller stores nothing. Claimed in one
    statement, so of two browsers with the same link at the same moment only one goes on."""
    from flask import session

    invite_id = session.get(survey_invites.session_key(survey))
    claimed = 0
    if invite_id:
        claimed = db.session.execute(db.update(SurveyInvite).where(SurveyInvite.id == invite_id,
                                                                   SurveyInvite.survey_id == survey.id,
                                                                   SurveyInvite.status == SurveyInvite.OPEN,
                                                                   SurveyInvite.pending_status.is_(None))
                                     .values(pending_status=SurveyInvite.STARTED)
                                     .execution_options(synchronize_session=False)).rowcount
    return bool(claimed) or not survey_invites.only_invited(survey)


def ended(survey, commit=True):
    """The participation ended (completed, screened out, quota full): no reminder any more. Called where the flow
    ends it (runtime, within its transaction) and again by the end page."""
    from flask import has_request_context, session

    if not has_request_context():
        return
    invite_id = session.pop(survey_invites.session_key(survey), None)
    if invite_id:
        db.session.execute(db.update(SurveyInvite).where(SurveyInvite.id == invite_id,
                                                         SurveyInvite.status.in_((SurveyInvite.OPEN, SurveyInvite.STARTED)))
                           .values(pending_status=SurveyInvite.DONE))
        if commit:
            db.session.commit()
