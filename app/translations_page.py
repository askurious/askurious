"""The pages of app/translations.py (the blueprint "translations"). Its logic stays in app/translations.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import io

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import translation_files, translations
from app.extensions import db
from app.lang import de_en
from app.surveys import LANGUAGE_NAMES, get_survey

bp = Blueprint("translations", __name__, url_prefix="/surveys/<sid:survey_id>/translation")


# Units with admin=True: their texts belong to a section of the settings that only the role "Admin" changes
# (surveys.section_role): the end texts (/end-texts), the wording of the tempo hint (project facts) and the separate
# contact section (/panel, personal data). In other languages, too, they are the admins' (S9 of the security audit
# 2026-10-03): "Bearbeiten" sees them on this page without a field, the AI leaves them out for them, "confirm" too. The
# consent is a question of the questionnaire: its text stays with "Bearbeiten", its key facts with the admins
# (decisions.md, "Rollenregeln").


def may_change(survey, unit, user=None):
    """May this person change the texts of `unit` here (role "Bearbeiten", and "Admin" for admin units)?"""
    return translations.may_change(survey, unit, user or current_user)


# ---- views ---------------------------------------------------------------------------------------------------


def _target(survey):
    others = [lang for lang in survey.languages if lang != survey.default_language]
    lang = request.values.get("lang")
    return lang if lang in others else (others[0] if others else None), others


@bp.route("/")
@login_required
def index(survey_id):
    survey = get_survey(survey_id)
    lang, others = _target(survey)
    return _page(survey, lang, others)


def _page(survey, lang, others, **extra):
    """The page of the tab; extra: the dialogs of reading a file back (`preview`, `import_error`)."""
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
                           export_n=translation_files.counts(rows), can_import=translation_files.can_import(survey),
                           can_edit=survey.can(current_user, "editor"), is_admin=is_admin, active_tab="translation", **extra)


def _find(survey, lang, unit_key):
    u = next((x for x in translations.units(survey, lang) if x.key == unit_key), None)
    if u is None:
        abort(404)
    return u


@bp.route("/fieldwork", methods=["POST"])
@login_required
def save_field(survey_id):
    """One translation typed on the page (saved when the field is left)."""
    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    if not lang:
        abort(400)
    u = _find(survey, lang, request.form.get("unit", ""))
    if not may_change(survey, u):
        return jsonify(error=de_en("Dafür fehlen die Rechte: „{label}“ ändert nur die Rolle „Admin“, wie in den Einstellungen.",
                                    "You lack the rights for this: only the role “Admin” changes “{label}”, as in the settings.", label=u.label)), 403
    text = request.form.get("text", "").strip()
    [(_key, _path, state)] = translations.save_texts(survey, lang, [(u.key, request.form.get("path", ""), text)],
                                                     current_user)
    if state not in ("ok", "missing"):
        return jsonify(error=state), 400
    db.session.commit()
    _, counts = translations.overview(survey, lang)
    return jsonify(status=state, label=translations.status_labels()[state], counts=counts)


@bp.route("/confirm", methods=["POST"])
@login_required
def confirm(survey_id):
    """Confirm what is translated (a block, the general texts or everything): AI translations count as checked,
    changed sources as still matching. Missing translations stay missing."""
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

    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    if not lang:
        abort(400)
    from app import undo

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


# ---- the texts as a file for a translator, and back (app/translation_files.py) ---------------------------------


@bp.route("/export")
@login_required
def export(survey_id):
    """The texts of the target language as an Excel or XLIFF file: what is open, or all texts (role "Bearbeiten",
    E11)."""
    survey = get_survey(survey_id, "editor")
    lang, _ = _target(survey)
    if not lang:
        abort(404)
    scope = "all" if request.args.get("scope") == "all" else "open"
    kind = "xliff" if request.args.get("format") == "xliff" else "xlsx"
    data, name = translation_files.EXPORTS[kind](survey, lang, scope, LANGUAGE_NAMES)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=name,
                     mimetype="application/x-xliff+xml" if kind == "xliff" else
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/import", methods=["POST"])
@login_required
def read_in(survey_id):
    """A file of "Exportieren" read back: the preview of what it would change, nothing stored yet (E10)."""
    survey = get_survey(survey_id, "editor")
    lang, others = _target(survey)
    if not lang:
        abort(404)
    if not translation_files.can_import(survey):
        return _page(survey, lang, others, import_error=de_en(
            "Die Befragung ist geschlossen: Übersetzungen lassen sich nur noch exportieren.",
            "The survey is closed: translations can only be exported now."))
    upload = request.files.get("file")
    filename = (upload.filename or "") if upload else ""
    try:
        rows = translation_files.read_file(translation_files.file_bytes(upload), filename, survey, lang)
    except translation_files.Refused as e:
        return _page(survey, lang, others, import_error=str(e))
    plan = translation_files.plan(survey, lang, rows, current_user)
    token = translation_files.sign(survey, lang, current_user, filename, plan.carry)
    return _page(survey, lang, others, preview={"plan": plan, "token": token, "filename": filename,
                                                "running": survey.status == "running"})


@bp.route("/import/apply", methods=["POST"])
@login_required
def take_file(survey_id):
    """Take what the preview showed, planned anew against the survey as it is now: one undo step (E6, E10)."""
    survey = get_survey(survey_id, "editor")
    lang, others = _target(survey)
    if not lang or not translation_files.can_import(survey):
        abort(404)
    try:
        filename, rows = translation_files.unsign(request.form.get("token"), survey, lang, current_user)
    except translation_files.Refused as e:
        return _page(survey, lang, others, import_error=str(e))
    n = translation_files.apply(survey, lang, rows, current_user, filename, LANGUAGE_NAMES)
    db.session.commit()
    if n == 1:
        flash(de_en("1 Text übernommen.", "1 text taken."), "success")
    elif n:
        flash(de_en("{n} Texte übernommen.", "{n} texts taken.", n=n), "success")
    else:
        flash(de_en("Nichts übernommen: Die Datei ändert nichts mehr.", "Nothing taken: the file changes nothing any more."), "info")
    return redirect(url_for("translations.index", survey_id=survey.id, lang=lang))
