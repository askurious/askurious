"""The buttons of the AI suggestions on the page "Kategorisieren": a scheme, taking or dropping proposals,
assignments and accepting them (routes on the blueprint "coding" of app/coding_page.py). The calls to the model and
what they return stand in app/coding_ai.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import ai, coding, coding_ai, heavy
from app import experimental_web
from app.coding_page import bp
from app.extensions import db
from app.lang import de_en


# --- routes ------------------------------------------------------------------------------------------------------


def _open(survey_id, key):
    from app import coding_check, surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    found = coding.find(survey, key)
    if found is None or coding_check.blind_for(survey, key, current_user):
        from flask import abort

        abort(404)
    return survey, found


def _back(survey, key, anchor):
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + anchor)


@bp.route("/<sid:survey_id>/categorise/<key>/ai/scheme", methods=["POST"])
@login_required
def ai_scheme(survey_id, key):
    survey, (item, column, _) = _open(survey_id, key)
    try:
        n = coding_ai.suggest_scheme(survey, item, column, key)
    except ai.AIError as e:
        flash(str(e), "error")
        return _back(survey, key, "#kategorien")
    db.session.commit()
    flash(de_en("{n} Kategorien vorgeschlagen. Übernehmen Sie die passenden.", "{n} categories proposed. Accept the ones that fit.", n=n), "success")
    return _back(survey, key, "#vorschlaege")


@bp.route("/<sid:survey_id>/categorise/<key>/ai/informed", methods=["POST"])
@login_required
def ai_informed(survey_id, key):
    """The tick "Teilnehmende wurden über die Übermittlung informiert": once per survey and recipient, before the
    first use; only the owner or an admin of the survey (K3, decision 6a). `to`: the recipient key the paragraph
    named (one of the team's, ai_access.team_recipients)."""
    from app import ai_access

    survey, _ = _open(survey_id, key)
    if not ai_access.may_confirm(survey):
        flash(de_en("Diese Bestätigung gibt, wem die Befragung gehört, oder ein Admin der Befragung.",
                    "This confirmation is given by the owner or an admin of the survey."), "error")
        return _back(survey, key, "#vorschlaege")
    if request.form.get("informed") != "1":
        flash(de_en("Setzen Sie das Häkchen, um die KI-Hilfe zu nutzen.", "Tick the box to use the AI help."), "error")
        return _back(survey, key, "#vorschlaege")
    team = {r["key"]: r for r in ai_access.team_recipients(survey) if r["own"]}  # own accesses only (2026-10-21)
    to = team.get(request.form.get("to") or ai_access.recipient_key())
    if to is None:
        flash(de_en("Diesen KI-Dienst nutzt keine beteiligte Person mehr.", "No one involved uses this AI service any more."),
              "error")
        return _back(survey, key, "#vorschlaege")
    coding.check_base(survey, request.form)
    coding._store(survey, coding.AI_OK, ai_access.confirm((survey.codings or {}).get(coding.AI_OK), to["key"],
                                                          to["name"], current_user.id))
    db.session.commit()
    flash(de_en("Bestätigt. Die KI-Hilfe steht für diese Befragung bereit.", "Confirmed. The AI help is ready for this survey."),
          "success")
    return _back(survey, key, "#vorschlaege")


@bp.route("/<sid:survey_id>/categorise/<key>/ai/take", methods=["POST"])
@login_required
def ai_take_proposal(survey_id, key):
    survey, _ = _open(survey_id, key)
    which = request.form.get("n", "")
    problem = coding_ai.take_proposal(survey, key, None if which == "all" else int(which) if which.isdigit() else -1)
    if problem:
        flash(problem, "error")
    else:
        db.session.commit()
    return _back(survey, key, "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/ai/drop", methods=["POST"])
@login_required
def ai_drop_proposals(survey_id, key):
    survey, _ = _open(survey_id, key)
    coding_ai.drop_proposals(survey, key)
    db.session.commit()
    return _back(survey, key, "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/ai/assign", methods=["POST"])
@login_required
def ai_assign(survey_id, key):
    survey, (item, column, _) = _open(survey_id, key)
    try:
        n = coding_ai.suggest_assignment(survey, item, column, key)
    except ai.AIError as e:
        flash(str(e), "error")
        return _back(survey, key, "#antworten")
    db.session.commit()
    flash(de_en("Vorschläge für {n} Antworten. Sie gelten erst, wenn Sie sie übernehmen.",
                "Suggestions for {n} answers. They only count once you take them over.", n=n), "success")
    return _back(survey, key, "#antworten")


@bp.route("/<sid:survey_id>/categorise/<key>/ai/accept", methods=["POST"])
@login_required
@heavy.limited  # one pass over every participation: a place among the heavy evaluations (P1, K4)
def ai_accept(survey_id, key):
    survey, (item, column, _) = _open(survey_id, key)
    rows = coding.answers(survey, item, column, key)
    distribution = coding_ai.assignment_distribution(coding.scheme(survey, key), rows)
    if any(row["concentrated"] for row in distribution) and request.form.get("reviewed") != "1":
        flash(de_en("Prüfen Sie die auffällige Verteilung und bestätigen Sie die Prüfung vor dem Übernehmen.",
                    "Review the unusual distribution and confirm your review before accepting."), "error")
        return _back(survey, key, "#antworten")
    n = coding_ai.take_assignment(survey, item, column, key, rows=rows)
    db.session.commit()
    flash(de_en("KI-Vorschläge für {n} Antworten übernommen.", "AI suggestions accepted for {n} answers.", n=n), "success")
    return _back(survey, key, "#antworten")
