"""The pages of app/waves.py (the blueprint "waves"). Its logic stays in app/waves.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave, heavy, waves
from app import report_jobs_web
from app.extensions import db
from app.lang import de_en


bp = Blueprint("waves", __name__, url_prefix="/surveys")


# --- routes ------------------------------------------------------------------------------------------------------------

@bp.route("/<sid:survey_id>/waves", methods=["POST"])
@login_required
@autosave.aware
def update(survey_id):
    """The panel "Wellen" of the page "Studienplan" (people who may download the data)."""
    from app import surveys

    survey = surveys.get_survey(survey_id, need="editor")
    problem = waves.save(survey, current_user, request.form.getlist("wave_survey"), request.form.getlist("wave_label"))
    if not problem and request.form.get("panel_form") == "1":
        from app.panel import models as panel_models

        panel_models.save_settings(survey, current_user, request.form)
    if problem:
        flash(problem, "error")  # the page's own save shows it as the reason it was refused (app/autosave.py)
        return redirect(url_for("study_plan.page", survey_id=survey.id) + "#wellen")
    db.session.commit()
    flash(de_en("Wellen gespeichert.", "Waves saved."), "success")
    # the rows come back drawn anew: a new empty row below the last one, and the notes on each wave
    autosave.redraw(render_template("surveys/_waves_form.html", survey=survey, **waves.form_context(current_user, survey)))
    return redirect(url_for("study_plan.page", survey_id=survey.id) + "#wellen")


@bp.route("/<sid:survey_id>/waves/merged.zip")
@login_required
@report_jobs_web.background(count=waves.participations)
@heavy.limited
def export_merged(survey_id):
    """"Wellen zusammenführen" of the Export page: the merged data of the waves the person may download."""
    from flask import Response as FlaskResponse

    from app import audit, export, surveys

    survey = surveys.get_survey(survey_id, need="editor")
    layout = request.args.get("layout") if request.args.get("layout") in waves.LAYOUTS else "wide"
    fmt = request.args.get("fmt") if request.args.get("fmt") in waves.FORMATS else "csv"
    body, merged = waves.zip_file(current_user, survey, layout, fmt, request.args.get("tolerant") == "1")
    if body is None:
        flash(de_en("Zum Zusammenführen braucht es mindestens zwei Wellen mit passendem persönlichem Code, deren Daten Sie "
                    "herunterladen dürfen.",
                    "Merging needs at least two waves with a matching personal code whose data you may download."), "error")
        return redirect(url_for("surveys.data", survey_id=survey.id) + "#wellen")
    audit.note("waves=" + "+".join(str(w["id"]) for w in merged))
    from app.timeutil import local_today  # the date in Europe/Berlin, not the container's UTC (G-07)
    name = f"wellen-{export.slug(survey.title)}-{local_today():%Y%m%d}.zip"
    return FlaskResponse(body, mimetype="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
