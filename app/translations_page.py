"""The pages of app/translations.py (the blueprint "translations"). Its logic stays in app/translations.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import translations
from app.extensions import db
from app.lang import de_en


bp = Blueprint("translations", __name__, url_prefix="/surveys/<sid:survey_id>/translation")


# Units with admin=True: their texts belong to a section of the settings that only the role "Admin" changes
# (surveys.section_role): the end texts (/end-texts), the wording of the tempo hint (project facts) and the separate
# contact section (/panel, personal data). In other languages, too, they are the admins' (S9 of the security audit
# 2026-10-03): "Bearbeiten" sees them on this page without a field, the AI leaves them out for them, "confirm" too. The
# consent is a question of the questionnaire: its text stays with "Bearbeiten", its key facts with the admins
# (decisions.md, "Rollenregeln").


def may_change(survey, unit, user=None):
    """May this person change the texts of `unit` here (role "Bearbeiten", and "Admin" for admin units)?"""
    user = user or current_user
    return survey.can(user, "admin" if unit.admin else "editor")


# ---- views ---------------------------------------------------------------------------------------------------


def _target(survey):
    others = [lang for lang in survey.languages if lang != survey.default_language]
    lang = request.values.get("lang")
    return lang if lang in others else (others[0] if others else None), others


@bp.route("/")
@login_required
def index(survey_id):
    from app.surveys import LANGUAGE_NAMES
    from app.surveys import get_survey

    survey = get_survey(survey_id)
    lang, others = _target(survey)
    rows, counts = translations.overview(survey, lang, *translations._on_open(survey)) if lang else ([], {})
    is_admin = survey.can(current_user, "admin")
    groups = []
    for u in rows:
        if not groups or groups[-1]["key"] != u.group:
            block = None
            if u.group.startswith("block:"):
                block = next((b for b in survey.blocks if f"block:{b.id}" == u.group), None)
            groups.append({"key": u.group, "block": block, "units": []})
        groups[-1]["units"].append(u)
    return render_template("surveys/translation.html", survey=survey, target=lang, others=others, groups=groups,
                           counts=counts, total=sum(counts.values()), names=LANGUAGE_NAMES, status_labels=translations.status_labels(),
                           open_n=sum(1 for u in rows for f in u.fields if translations._for_ai(f) and (is_admin or not u.admin)),
                           check_n=sum(1 for u in rows for f in u.fields if f["status"] in ("ai", "changed") and (is_admin or not u.admin)),
                           can_edit=survey.can(current_user, "editor"), is_admin=is_admin, active_tab="translation")


def _find(survey, lang, unit_key):
    u = next((x for x in translations.units(survey, lang) if x.key == unit_key), None)
    if u is None:
        abort(404)
    return u


@bp.route("/fieldwork", methods=["POST"])
@login_required
def save_field(survey_id):
    """One translation typed on the page (saved when the field is left)."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    if not lang:
        abort(400)
    u = _find(survey, lang, request.form.get("unit", ""))
    if not may_change(survey, u):
        return jsonify(error=de_en("Dafür fehlen die Rechte: „{label}“ ändert nur die Rolle „Admin“, wie in den Einstellungen.",
                                    "You lack the rights for this: only the role “Admin” changes “{label}”, as in the settings.", label=u.label)), 403
    path = request.form.get("path", "")
    # an element's texts with its standard wordings, which are not stored (S9)
    model = u.item.t(survey.default_language) if u.item is not None else u.get(survey.default_language)
    source = translations.get_path(model, path)
    if u.validated or source is None:
        abort(400)
    text = request.form.get("text", "").strip()
    from app.items.base import TEXT_MAX

    if len(text) > TEXT_MAX:  # the same limit as every text of an element in the editor
        return jsonify(error=de_en("Der Text ist {n} Zeichen lang; erlaubt sind höchstens {max}. Bitte kürzen.",
                                   "The text is {n} characters long; at most {max} are allowed. Please shorten it.",
                                   n=len(text), max=TEXT_MAX)), 400
    from app import undo
    from app.surveys import LANGUAGE_NAMES

    step = undo.begin(survey)
    u.set(lang, translations.set_path(u.get(lang), model, path, text))
    from app import carry

    carry.sync_survey(survey)  # carried options follow the wording of the question they come from
    from app import linked

    linked.save_survey(survey, current_user)  # an open linked element: the other uses in drafts take the translation
    # only what belongs to the questionnaire (questions, block names, flow texts) is a step; title and end texts are settings
    step.done(undo.both("Übersetzung ({name}) geändert: {label}", "Translation ({name}) changed: {label}",
                        name=LANGUAGE_NAMES.get(lang, lang), label=u.label), page="translation", node=lang)
    marks = translations._marks(survey, lang)
    if text:
        translations._mark(survey, marks, u.key, lang, path, source, False)
    elif (u.key, path) in marks:
        db.session.delete(marks[(u.key, path)])
    db.session.commit()
    _, counts = translations.overview(survey, lang)
    return jsonify(status="ok" if text else "missing", label=translations.status_labels()["ok" if text else "missing"], counts=counts)


@bp.route("/confirm", methods=["POST"])
@login_required
def confirm(survey_id):
    """Confirm what is translated (a block, the general texts or everything): AI translations count as checked,
    changed sources as still matching. Missing translations stay missing."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    scope = request.form.get("scope", "all")
    rows, _ = translations.overview(survey, lang) if lang else ([], {})
    marks, n = translations._marks(survey, lang), 0
    for u in rows:
        if scope != "all" and u.group != scope and u.key != scope:
            continue
        if not may_change(survey, u):  # the admins' texts stay as they are for "Bearbeiten" (Unit.admin)
            continue
        for f in u.fields:
            if f["status"] in ("ai", "changed"):
                translations._mark(survey, marks, u.key, lang, f["path"], f["source"], False)
                n += 1
    db.session.commit()
    if n == 1:
        flash(de_en("1 Übersetzung bestätigt.", "1 translation confirmed."), "success")
    elif n:
        flash(de_en("{n} Übersetzungen bestätigt.", "{n} translations confirmed.", n=n), "success")
    else:
        flash(de_en("Nichts zu bestätigen.", "Nothing to confirm."), "info")
    anchor = f"#{scope.replace(':', '-')}" if scope != "all" else ""
    return redirect(url_for("translations.index", survey_id=survey.id, lang=lang) + anchor)


@bp.route("/ai", methods=["POST"])
@login_required
def ai_translate(survey_id):
    """Translate the next chunk of open texts; the page calls this until nothing is open."""
    from app import ai
    from app.surveys import get_survey

    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    if not lang:
        abort(400)
    from app import undo
    from app.surveys import LANGUAGE_NAMES

    step = undo.begin(survey)
    try:
        done, left = translations.translate_next(survey, lang, survey.can(current_user, "admin"))
    except ai.AIError as e:
        db.session.rollback()
        return jsonify(error=str(e)), 502
    from app import carry

    carry.sync_survey(survey)
    from app import linked

    linked.save_survey(survey, current_user)
    # the page calls this chunk by chunk: one run is one step
    step.done(undo.both("KI-Übersetzung ({name})", "AI translation ({name})", name=LANGUAGE_NAMES.get(lang, lang)), page="translation", node=lang, merge=f"ai-translation:{lang}")
    db.session.commit()
    return jsonify(done=done, left=left)
