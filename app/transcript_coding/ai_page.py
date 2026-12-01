"""The buttons of the AI help on a transcript: switching it on, the masked terms, suggesting passages and taking or
discarding a suggestion (routes on the blueprint "transcript_coding"). The calls to the model and what they return
stand in app/transcript_coding/ai.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import jsonify, request

from app import ai
from app.extensions import db
from app.lang import de_en
from app.transcript_coding import ai as transcript_coding_ai
from app.transcript_coding.base import _in, signed_in_or_coder
from app.transcript_coding.pages import bp
from app.transcript_coding.view_web import _row


# --- the routes ------------------------------------------------------------------------------------------------------


def _ids():
    data = request.get_json(silent=True) or {}
    ids = data.get("ids")
    cat = data.get("cat")
    return ({str(i) for i in ids} if isinstance(ids, list) else None), (cat if type(cat) is int else None)


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/suggest", methods=["POST"])
@signed_in_or_coder
def suggest_passages(code, pid, rid):
    survey, project, who = _in(code, pid)
    row = _row(project, who, rid)
    data = request.get_json(silent=True) or {}
    try:
        index = int(data.get("section", 0))
    except (TypeError, ValueError):
        index = 0
    try:
        fresh, total = transcript_coding_ai.suggest(project, who, row, index)
    except ai.AIError as e:
        db.session.rollback()
        return jsonify(ok=False, error=str(e)), 409 if isinstance(e, transcript_coding_ai.NotChecked) else 400
    return jsonify(ok=True, total=total, suggestions=[{k: s[k] for k in ("id", "cat", "start", "end", "quote", "reason", "by_name")}
                                                      for s in fresh])


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/suggestions/<action>", methods=["POST"])
@signed_in_or_coder
def suggestion_action(code, pid, rid, action):
    from app.transcript_coding.view import _json_coding

    survey, project, who = _in(code, pid)
    row = _row(project, who, rid)
    ids, cat = _ids()
    if action == "accept":
        made = transcript_coding_ai.accept(project, who, row, ids, cat)
        db.session.commit()
        return jsonify(ok=True, codings=[_json_coding(c, project, who) | {"suggestion": c["suggestion"]} for c in made])
    if action == "discard":
        gone = transcript_coding_ai.discard(project, who, row, ids, cat)
        db.session.commit()
        return jsonify(ok=True, ids=sorted(gone))
    if action == "undo" and ids:
        transcript_coding_ai.take_back(project, who, row, ids)
        db.session.commit()
        return jsonify(ok=True)
    return jsonify(ok=False), 400


@bp.route("/<code>/interviews/coding/<int:pid>/ai", methods=["POST"])
@signed_in_or_coder
def allow_ai(code, pid):
    """The team switches "KI-Vorschläge erlauben" on or off."""
    from flask import flash, redirect, url_for

    survey, project, who = _in(code, pid, team_only=True)
    project.ai_allowed = bool(request.form.get("ai_allowed"))
    db.session.commit()
    flash(de_en("KI-Vorschläge erlaubt.", "AI suggestions allowed.") if project.ai_allowed
          else de_en("KI-Vorschläge ausgeschaltet.", "AI suggestions switched off."), "success")
    return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id, view="settings") + "#einstellungen")


@bp.route("/<code>/interviews/coding/<int:pid>/ai/mask", methods=["POST"])
@signed_in_or_coder
def save_mask(code, pid):
    """The team's list of names to replace before anything of this analysis goes to an AI (mask_terms)."""
    from flask import flash, redirect, url_for

    survey, project, who = _in(code, pid, team_only=True)
    terms = transcript_coding_ai.read_mask_terms(request.form.get("ai_mask"))
    project.settings = {**(project.settings or {}), "ai_mask": terms}
    db.session.commit()
    flash(de_en("Gespeichert: {n} Namen werden vor dem Senden ersetzt.", "Saved: {n} names are replaced before sending.",
                n=len(terms)), "success")
    return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id, view="settings") + "#einstellungen")
