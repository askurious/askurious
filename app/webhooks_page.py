"""The pages of app/webhooks.py (the blueprint "webhooks"): the admins of a survey make and remove its notifications
of programs on the export page (api-konzept.md E10). The key of the signature is shown once, on the page drawn as the
answer."""
from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import audit, webhooks
from app.extensions import db
from app.lang import de_en
from app.models import Webhook

bp = Blueprint("webhooks", __name__, url_prefix="/surveys/<sid:survey_id>/webhooks")


def _back(survey):
    return redirect(url_for("surveys.data", survey_id=survey.id) + "#webhooks")


@bp.route("/new", methods=["POST"])
@login_required
def create(survey_id):
    from app import accounts_web
    from app.surveys import _data_page, get_survey

    survey = get_survey(survey_id, need="admin")
    again = accounts_web.need_fresh(url_for("surveys.data", survey_id=survey.id) + "#webhooks")
    if again:
        return again
    try:
        row, key = webhooks.make(survey, current_user, request.form.get("url"), request.form.getlist("event"))
    except webhooks.Refused as e:
        flash(str(e), "error")
        return _back(survey)
    db.session.commit()
    audit.done(detail=f"Webhook {row.url[:80]}")
    return _data_page(survey, new_webhook={"key": key, "url": row.url})


@bp.route("/<int:hook_id>/delete", methods=["POST"])
@login_required
def delete(survey_id, hook_id):
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    row = db.session.get(Webhook, hook_id)
    if row is None or row.survey_id != survey.id:
        abort(404)
    url = row.url
    webhooks.remove(survey, row)
    db.session.commit()
    audit.done(detail=f"Webhook {url[:80]}")
    flash(de_en("Webhook entfernt.", "Webhook removed."), "success")
    return _back(survey)
