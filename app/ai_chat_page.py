"""The pages of app/ai_chat.py (the blueprint "ai_chat"). Its logic stays in app/ai_chat.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import ai_chat
from app.lang import de_en


bp = Blueprint("ai_chat", __name__, url_prefix="/surveys")


# --- the page of the access (researchers) ----------------------------------------------------------------------


@bp.app_context_processor
def _template_globals():
    return {"ai_chat_access": ai_chat.access_info}


@bp.route("/<sid:survey_id>/ai-chat", methods=["GET", "POST"])
@login_required
def page(survey_id):
    """The model access of the survey: provider, address, key, model, messages per day."""
    survey = ai_chat._survey(survey_id, need="admin" if request.method == "POST" else "viewer")
    row = ai_chat.access(survey)
    if request.method == "POST":
        from app import accounts, ai_access

        # a key and the address the participants' messages go to: as for the personal access (app/ai_access.py), only
        # after a fresh sign-in, only with generative AI switched on, and a limited number of checks per hour (each
        # one asks the provider)
        again = accounts.need_fresh(url_for("ai_chat.page", survey_id=survey.id))
        if again is not None:
            return again
        if not ai_access.ai_on():
            problem = de_en(*ai_access.OFF) + " " + de_en(
                "Schalten Sie sie auf der Seite „KI-Nutzung“ ein, um den Modellzugang zu speichern.",
                "Switch it on on the page “AI usage” to save the model access.")
        elif not ai_access.allow_save(current_user.id):
            problem = de_en("Zu viele Versuche in kurzer Zeit. Bitte später noch einmal.",
                            "Too many attempts in a short time. Please try again later.")
        else:
            problem = ai_chat.save(survey, row, request.form)
        if problem:
            flash(problem, "error")
        else:
            flash(de_en("Modellzugang gespeichert.", "Model access saved."), "success")
        return redirect(url_for("ai_chat.page", survey_id=survey.id))
    from app import ai_access

    return render_template("ai_chat/access.html", survey=survey, row=row, locked=ai_chat.locked(survey),
                           may_edit=survey.can(current_user, "admin"), providers=ai_access.providers(),
                           origin=ai_access.origin(row.provider, row.model) if row else "",
                           provider_label=ai_access.provider_label(row.provider) if row else "",
                           items=ai_chat.chat_items(survey), default_per_day=ai_chat.DEFAULT_PER_DAY)
