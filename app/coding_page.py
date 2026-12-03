"""The page "Kategorisieren" of one open answer and its forms (blueprint "coding"; the second coder and the AI
suggestions add their routes from app/coding_check_page.py and app/coding_ai_page.py), and the coding guide of the
Export page. What a category scheme is and does stands in app/coding.py, which has no pages: the results, the exports
and the deletions read it from there (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave, coding, coding_ai, coding_check, coding_web, experimental_web
from app.extensions import db
from app.lang import de_en

bp = Blueprint("coding", __name__, url_prefix="/surveys")


# --- routes ------------------------------------------------------------------------------------------------------

@bp.errorhandler(coding.Conflict)
def _conflict(_):
    """Someone else saved the schemes in between (L-9): nothing of this request is kept, the page says so."""
    db.session.rollback()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(status="conflict", message=coding.conflict_text()), 409
    flash(coding.conflict_text(), "error")
    args = request.view_args or {}
    return redirect(url_for("coding.page", survey_id=args.get("survey_id"), key=args.get("key")))


def _not_blind(survey, key):
    """403 for the second coder while they code `key` blind: the scheme and the first coding are not theirs to change
    (removing, merging or splitting a category moves the first coder's categories; audit 2026-10-10, R2)."""
    if coding_check.blind_for(survey, key, current_user):
        abort(403)


def _open(survey_id, key):
    """The survey of a page "Kategorisieren" for an editor, its question and column; 404/403 as every route here."""
    from app import surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    item, column, _ = coding_web.target(survey, key)
    _not_blind(survey, key)
    return survey, item, column


@bp.route("/<sid:survey_id>/categorise/<key>")
@login_required
def page(survey_id, key):
    """The page "Kategorisieren" of one open answer (role "Bearbeiten")."""
    from app import ai_access, surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    item, column, label = coding_web.target(survey, key)
    if coding_check.blind_for(survey, key, current_user):  # the second coder does not see the first coding
        return redirect(url_for("coding.second_page", survey_id=survey.id, key=key))
    found = coding.scheme(survey, key)
    rows = coding.answers(survey, item, column, key)
    names = {c["id"]: c["name"] for c in (found or {}).get("cats", [])}
    second = coding_check.state(survey, key)
    return render_template("surveys/coding.html", survey=survey, item=item, column=column, label=label, key=key,
                           scheme=found, rows=rows, names=names, ai_distribution=coding_ai.assignment_distribution(found, rows), done=sum(1 for r in rows if r["cats"] is not None and not r["mixed"]),
                           max_cats=coding.MAX_CATS, mayring=coding.MAYRING, fixed=coding.FIXED, second=second,
                           check=coding_check.report(survey, item, column, key),
                           coders=coding_check.candidates(survey, current_user),
                           sample_n=coding_check.sample_size(sum(1 for r in rows if "real" in r["sources"])), check_sources=(coding_check.KRIPPENDORFF, coding_check.HAYES),
                           coding_ai_on=coding_ai.available(), ai_needs_own=coding_ai.needs_own(), ai_own=coding_ai.own(), proposals=(found or {}).get("proposals") or [],
                           base=coding.version(survey.codings), undo_step=coding.undoable(survey, key), ai_informed=coding.ai_informed(survey, ai_access.recipient_key()),
                           ai_notice={lang: coding.ai_notice(lang, own=coding_ai.own() is not None) for lang in ("de", "en")},
                           ai_to=ai_access.recipient(), ai_may_confirm=ai_access.may_confirm(survey),
                           ai_pending=coding.ai_pending(survey) if coding_ai.available() else [])


@bp.route("/<sid:survey_id>/categorise/<key>/scheme", methods=["POST"])
@login_required
@autosave.aware
def update_scheme(survey_id, key):
    """The form of the categories: names, definitions, examples, main categories, the tick "nur eine"."""
    from flask import g

    survey, item, column = _open(survey_id, key)
    try:
        coding.check_base(survey, request.form)
        problem = coding.save_scheme(survey, key, request.form)
    except coding.Conflict:  # the autosave of the page shows "Nicht gespeichert: Jemand anderes hat geändert" (app/autosave.py)
        db.session.rollback()
        g.edit_conflict = {"key": f"coding:{key}", "base": str(coding.version(survey.codings)), "who": de_en("Jemand anderes", "Someone else"),
                           "when": None}
        flash(coding.conflict_text(), "error")
        return redirect(url_for("coding.page", survey_id=survey.id, key=key))
    if problem:
        flash(problem, "error")
    else:
        db.session.commit()
        autosave.base(str(coding.version(survey.codings)))
        flash(de_en("Kategorien gespeichert.", "Categories saved."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key))


@bp.route("/<sid:survey_id>/categorise/<key>/add", methods=["POST"])
@login_required
def add(survey_id, key):
    """"Kategorie hinzufügen"; the first one also lays out the scheme with "Sonstiges" and "nicht verwertbar"."""
    survey, item, column = _open(survey_id, key)
    coding.check_base(survey, request.form)
    problem = coding.add_category(survey, key, request.form.get("name", ""))
    if problem:
        flash(problem, "error")
    else:
        db.session.commit()
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/remove/<int:cat_id>", methods=["POST"])
@login_required
def remove(survey_id, key, cat_id):
    survey, item, column = _open(survey_id, key)
    coding.check_base(survey, request.form)
    problem = coding.remove_category(survey, key, cat_id)
    if problem:
        flash(problem, "error")
    else:
        coding_check.remember(survey, item, column, key)  # alpha may be rescored: its interval anew, once (P4)
        db.session.commit()
        flash(de_en("Kategorie entfernt.", "Category removed."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/merge", methods=["POST"])
@login_required
def merge(survey_id, key):
    """"Zusammenlegen": one category into another."""
    survey, item, column = _open(survey_id, key)
    coding.check_base(survey, request.form)
    try:
        source, target = int(request.form.get("source", "")), int(request.form.get("target", ""))
    except ValueError:
        source = target = None
    problem = coding.merge_categories(survey, key, source, target)
    if problem:
        flash(problem, "error")
    else:
        coding_check.remember(survey, item, column, key)  # alpha may be rescored: its interval anew, once (P4)
        db.session.commit()
        flash(de_en("Kategorien zusammengelegt. Rückgängig steht über den Kategorien.",
                    "Categories merged. Undo is above the categories."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/order", methods=["POST"])
@login_required
def order(survey_id, key):
    """The order of the own categories (handle ⋮⋮ or Alt+arrow, coding.js): `ids` in their new order. JSON with the
    new version of the schemes (`base`) for the page's forms."""
    survey, _, _ = _open(survey_id, key)
    coding.check_base(survey, request.form)
    ids = [int(v) for v in request.form.getlist("ids") if str(v).isdigit()]
    problem = coding.reorder_categories(survey, key, ids)
    if problem:
        db.session.rollback()
        return jsonify(status="error", message=problem), 400
    db.session.commit()
    return jsonify(status="saved", base=str(coding.version(survey.codings)),
                   message=de_en("Reihenfolge gespeichert.", "Order saved."),
                   undo=url_for("coding.undo", survey_id=survey.id, key=key))


@bp.route("/<sid:survey_id>/categorise/<key>/undo", methods=["POST"])
@login_required
def undo(survey_id, key):
    """"Rückgängig" after reordering or merging (Drag-and-drop concept, E2 and E3); JSON for the page's script, a
    redirect without it."""
    survey, item, column = _open(survey_id, key)
    problem, kept = coding.undo_step(survey, key)
    if problem:
        db.session.rollback()
        message = problem
    else:
        coding_check.remember(survey, item, column, key)  # alpha as it was before the merge
        db.session.commit()
        message = de_en("Zurückgenommen.", "Taken back.") if not kept else de_en(
            "Zurückgenommen. {n} inzwischen neu gesetzte Zuordnungen bleiben, wie sie sind.",
            "Taken back. {n} assignments set anew in the meantime stay as they are.", n=kept)
    if request.accept_mimetypes.best == "application/json":
        return jsonify(status="error" if problem else "saved", message=message), 400 if problem else 200
    flash(message, "error" if problem else "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#kategorien")


@bp.route("/<sid:survey_id>/categorise/<key>/split/<int:cat_id>", methods=["POST"])
@login_required
def split(survey_id, key, cat_id):
    """"Teilen": a new category beside one, its answers marked to be checked again."""
    survey, item, column = _open(survey_id, key)
    coding.check_base(survey, request.form)
    problem = coding.split_category(survey, key, cat_id, request.form.get("name", ""))
    if problem:
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Neue Kategorie angelegt. Die Antworten der bisherigen sind als „neu prüfen“ markiert.",
                    "New category created. The answers of the old one are marked “check again”."), "success")
    return redirect(url_for("coding.page", survey_id=survey.id, key=key) + "#antworten")


@bp.route("/<sid:survey_id>/categorise/<key>/assign", methods=["POST"])
@login_required
def assign_route(survey_id, key):
    """One answer (all participations with that text) gets its categories; answered with JSON for the page's
    script, with a redirect without it."""
    from app import surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    item, column, _ = coding_web.target(survey, key)
    cats = []
    for value in request.form.getlist("cat"):
        try:
            cats.append(int(value))
        except ValueError:
            continue
    if request.form.get("slot") == "second":  # the second coder, on their own page
        second = coding_check.state(survey, key)
        if not second or second.get("by") != current_user.id or second.get("done"):
            abort(403)
        result = coding.assign(survey, item, column, key, request.form.get("norm", ""), cats, slot=coding.SECOND)
    elif coding_check.blind_for(survey, key, current_user):
        abort(403)
    else:
        result = coding.assign(survey, item, column, key, request.form.get("norm", ""), cats)
    wants_json = request.accept_mimetypes.best == "application/json"
    if isinstance(result, str):
        if wants_json:
            return jsonify(status="invalid", message=result), 400
        flash(result, "error")
    else:
        db.session.commit()
        if wants_json:
            return jsonify(status="saved", changed=result)
    return redirect(url_for("coding.page", survey_id=survey.id, key=key))


@bp.route("/<sid:survey_id>/export/kodierleitfaden.md")
@login_required
def guide(survey_id):
    """"Kodierleitfaden (Markdown)" of the Export page."""
    from flask import Response as FlaskResponse

    from app import export, surveys

    survey = surveys.get_survey(survey_id, need="editor")
    experimental_web.require("coding", survey)
    return FlaskResponse(coding.guide_md(survey), mimetype="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "kodierleitfaden")[:-4]}.md"',
        "Cache-Control": "no-store"})


from app import coding_ai_page, coding_check_page  # noqa: E402,F401  the second coder and the AI suggestions, with their routes on bp
