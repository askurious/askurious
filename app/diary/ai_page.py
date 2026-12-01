"""The page of the AI assistant of a diary study (blueprint "diary_ai"). The prompts, the calls and what is done
with the answers stand in app/diary/ai.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from app import ai
from app.extensions import db
from app.lang import de_en
from app.diary import ai as diary_ai


bp = Blueprint("diary_ai", __name__, url_prefix="/diary")


STEPS = ("design", "fragen", "pruefen")


def _survey(survey_id):
    from app import ai_access
    from app.diary import pages as diary_pages

    survey = diary_pages._survey(survey_id, need="editor")
    if not survey.is_editable or not ai_access.ai_on():
        abort(404 if not ai_access.ai_on() else 400)
    return survey


@bp.route("/<sid:survey_id>/ai", methods=["GET", "POST"])
@login_required
def assistant(survey_id):
    """The three steps on one page, chosen above; each suggests on request and takes over what is ticked."""
    from app import undo
    from app.diary import base as diary

    survey = _survey(survey_id)
    step = request.values.get("step") if request.values.get("step") in STEPS else "design"
    steps = (("design", de_en("Design", "Design")), ("fragen", de_en("Moment-Fragen", "Moment questions")),
             ("pruefen", de_en("Prüfen", "Check")))
    page = lambda **kw: render_template("diary/ai.html", survey=survey, step=step, steps=steps, schemes=diary_ai.schemes(),  # noqa: E731
                                        topics=diary_ai.note_topics(), bolger=diary.BOLGER, burden=diary_ai.burden(survey), **kw)
    if request.method == "GET":
        return page()
    action = request.form.get("action", "")
    try:
        if action == "design":
            return page(design=diary_ai.design(survey))
        if action == "apply_design":
            d = diary_ai.design_from_form(request.form)
            if not d:
                flash(de_en("Der Vorschlag ist unvollständig; nichts übernommen.", "The suggestion is incomplete; nothing accepted."), "error")
                return page()
            rec = undo.begin(survey)
            if not diary_ai.apply_design(survey, d):
                abort(400)
            rec.done(undo.both("Zeitplan vom KI-Assistenten übernommen", "Schedule accepted from the AI assistant"),
                     page="settings", node="diary")
            db.session.commit()
            flash(de_en("Zeitplan übernommen; im Reiter „Zeitplan“ lässt er sich weiter anpassen.",
                        "Schedule accepted; you can adjust it further on the tab “Schedule”."), "success")
            return redirect(url_for("diary_ai.assistant", survey_id=survey.id, step="fragen"))
        if action == "questions":
            return page(questions=diary_ai.questions(survey))
        if action == "apply_questions":
            names = {k: n for k, n, _ in diary_ai.short_constructs(survey)}
            chosen = diary_ai.questions_from_form(request.form, names)
            block = diary_ai.moment_block(survey)
            if not chosen or block is None:
                flash(de_en("Keine Frage ausgewählt; nichts übernommen.", "No question selected; nothing accepted."), "warning")
                return page()
            rec = undo.begin(survey)
            new = diary_ai.apply_questions(survey, block, chosen)
            db.session.flush()
            if not new:
                db.session.rollback()
                flash(de_en("Nichts übernommen.", "Nothing accepted."), "warning")
                return page()
            rec.done(undo.both("{n} Fragen vom KI-Assistenten übernommen", "{n} questions accepted from the AI assistant",
                               n=len(new)), item=new[0].id)
            db.session.commit()
            flash(de_en("{n} Fragen in die Kurzbefragung übernommen.", "{n} questions added to the short survey.", n=len(new)),
                  "success")
            return redirect(url_for("diary_ai.assistant", survey_id=survey.id, step="pruefen"))
        if action == "check":
            return page(notes=diary_ai.check(survey))
    except ai.AIError as e:
        flash(str(e), "error")
        return page()
    abort(400)
