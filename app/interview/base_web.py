"""The request's side of interview guides: the survey the request names and its guard."""
from flask import abort, redirect, request, url_for

from app.extensions import db
from app.interview import base
from app.models import Survey


def _survey(code, need="viewer"):
    from app.surveys import get_survey

    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.interview is None:
        abort(404)
    return get_survey(survey.id, need=need)


def guard():
    """Before every request to a page of a survey: an interview guide has no questionnaire editor, flow, quotas,
    translation, data collection, results, dashboards or data export. Such pages lead to the guide (GET), or are
    refused (POST)."""
    survey_id = (request.view_args or {}).get("survey_id")
    endpoint = request.endpoint or ""
    if survey_id is None or "." not in endpoint:
        return None
    blueprint, view = endpoint.split(".", 1)
    if blueprint in ("editor",):
        if view not in base.CLOSED_EDITOR_PAGES:
            return None
    elif blueprint == "surveys":
        if view in base.OPEN_SURVEY_PAGES:
            return None
    elif blueprint not in ("flow_page", "translations", "boards"):  # the setup wizard has steps for guides (app/wizard.py)
        return None
    survey = db.session.get(Survey, survey_id)
    if survey is None or survey.interview is None:
        return None
    if request.method != "GET":
        abort(404)
    target = "settings" if endpoint == "surveys.detail" else "export" if endpoint == "surveys.data" else "guide"
    return redirect(url_for(f"interview.{target}", code=survey.code))
