"""The request's side of the interview AI: the survey the request names."""
from flask import abort


def _survey(code):
    from app.interview import base_web as interview_web

    survey = interview_web.survey_of(code, need="editor")
    if not survey.is_editable:
        abort(400)
    return survey
