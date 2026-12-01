"""The pages of the second coder of an open answer: starting and stopping the check, the page to code blind and
finishing it (routes on the blueprint "coding" of app/coding_page.py). Sample, agreement and report stand in
app/coding_check.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import coding, coding_check
from app import experimental_web
from app.coding_page import bp
from app.extensions import db
from app.lang import de_en


# --- routes ------------------------------------------------------------------------------------------------------


def _open(survey_id, key):
    from app import surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    found = coding.find(survey, key)
    if found is None:
        abort(404)
    return survey, found


@bp.route("/<sid:survey_id>/categorise/<key>/second/start", methods=["POST"])
@login_required
def second_start(survey_id, key):
    survey, (item, column, _) = _open(survey_id, key)
    try:
        coder = int(request.form.get("coder", ""))
    except ValueError:
        coder = None
    problem = coding_check.start(survey, item, column, key, coder, current_user)
    if problem:
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Zweitkodierung angelegt. Die gewählte Person findet sie auf der Ergebnisseite unter „Kategorisieren“.",
                    "Second coding set up. The person chosen finds it on the results page under “Categorise”."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#zweitkodierung")


@bp.route("/<sid:survey_id>/categorise/<key>/second/stop", methods=["POST"])
@login_required
def second_stop(survey_id, key):
    survey, _ = _open(survey_id, key)
    coding_check.stop(survey, key)
    db.session.commit()
    flash(de_en("Zweitkodierung beendet.", "Second coding ended."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#zweitkodierung")


@bp.route("/<sid:survey_id>/categorise/<key>/second")
@login_required
def second_page(survey_id, key):
    """The second coder's page: only the texts of the sample, none of the first coding."""
    survey, (item, column, label) = _open(survey_id, key)
    second = coding_check.state(survey, key)
    if not second or second.get("by") != current_user.id or second.get("done"):
        return redirect(url_for("coding.page", survey_id=survey.id, key=key))
    found = coding.scheme(survey, key)
    units = coding_check.units_of(survey, item, column, key)
    return render_template("surveys/coding_second.html", survey=survey, item=item, column=column, label=label,
                           key=key, scheme=found, units=units, done=sum(1 for u in units if u["second"] is not None))


@bp.route("/<sid:survey_id>/categorise/<key>/second/finish", methods=["POST"])
@login_required
def second_finish(survey_id, key):
    survey, (item, column, _) = _open(survey_id, key)
    second = coding_check.state(survey, key)
    if not second or second.get("by") != current_user.id:
        abort(403)
    problem = coding_check.finish(survey, item, column, key)
    if problem:
        flash(problem, "error")
        return redirect(url_for("coding.second_page", survey_id=survey.id, key=key))
    db.session.commit()
    flash(de_en("Zweitkodierung abgeschlossen. Danke!", "Second coding finished. Thank you!"), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#zweitkodierung")
