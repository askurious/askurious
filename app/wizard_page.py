"""The pages of app/wizard.py (the blueprint "wizard"). Its logic stays in app/wizard.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave, wizard, wizard_web
from app.extensions import db
from app.interview import texts as interview_texts
from app.lang import current, de_en

bp = Blueprint("wizard", __name__, url_prefix="/surveys")


def _step_url(survey, key, **kw):
    return url_for("wizard.step", survey_id=survey.id, key=key, **kw)


def finish_url(survey):
    """Where the wizard ends: the questionnaire, the diary's schedule or the interview guide."""
    kind = wizard.kind_of(survey)
    if kind == "texts":  # into the first analysis, else to the texts
        first = interview_texts.analyses(survey)
        return (url_for("transcript_coding.project", code=survey.code, pid=first[0].id) if first
                else url_for("interview_data.index", code=survey.code))
    if kind == "diary":
        return url_for("diary.schedule", survey_id=survey.id)
    if kind == "interview":
        return url_for("interview.guide", code=survey.code)
    return url_for("editor.index", survey_id=survey.id)


def _saved(survey, key, form, lang):
    """A step's values saved (wizard._save); the steps of "Vorhandene Texte auswerten" by app/interview/texts.py.
    Returns an error or None."""
    if key in wizard.TEXT_KEYS:
        return interview_texts.save_step(survey, key, form, current_user, request.files)
    return wizard._save(survey, key, form, lang)


def _extra(survey, kind, key):
    """What a step shows besides the survey's own fields: who takes part (diary survey, interview guide), what the
    texts are, the texts, the analyses (an interview guide without a guide)."""
    if kind == "texts":
        return interview_texts.step_values(survey, key, current_user)
    if kind == "survey" or key != "studienplan":
        return {}
    from app import study_plan

    extra = {"who": (study_plan.plan_of(survey).get("sample") or {}),
             "recruitment": study_plan.interview_recruitment() if kind == "interview" else study_plan.recruitment()}
    if kind == "interview":
        from app.interview import base as interview

        extra.update(lead_targets=interview.targets(), lead_modes=interview.modes(),
                     who_target=(survey.interview or {}).get("target") or "",
                     who_mode=(survey.interview or {}).get("mode") or "")
    return extra


def ai_way(survey):
    """(url, label) of the kind's AI assistant at the end of the wizard, or None: the guide's assistant (develop
    questions) for an interview guide, the construct suggestions of the editor for a questionnaire, the diary's
    assistant (app/diary/ai.py: design, moment questions, check) for a diary survey. Only where AI is on for the
    person (ai_access.ai_on, as every AI button)."""
    from app import ai_access

    if not ai_access.ai_on():
        return None
    kind = wizard.kind_of(survey)
    if kind == "interview":
        return url_for("interview_ai.develop", code=survey.code), de_en("Mit dem KI-Assistenten Leitfragen entwickeln",
                                                                         "Develop guide questions with the AI assistant")
    if kind == "survey":
        return (url_for("editor.index", survey_id=survey.id) + "#ai-scales",
                de_en("Mit KI passende Skalen vorschlagen lassen", "Have AI suggest matching scales"))
    if kind == "diary":
        return url_for("diary_ai.assistant", survey_id=survey.id), de_en("Mit dem KI-Assistenten Design und Fragen planen",
                                                                           "Plan design and questions with the AI assistant")
    return None


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    """Step 1 before the survey exists."""
    from app import kind_access_web, surveys

    refused = kind_access_web.creation_refused(current_user, "survey")  # "Anlegen" for questionnaires (app/kind_access.py)
    if refused:
        return refused

    if request.method == "POST":
        survey, error = wizard.make_survey(request.form)
        if error:
            flash(error, "error")
        else:
            return redirect(_step_url(survey, "studienplan"))
    # three ways to begin, as cards at the top of the page (UI/UX audit 2026-10-05, V25): empty, from a template, from a file
    start = request.args.get("start") if request.args.get("start") in wizard.STARTS else "leer"
    return render_template("wizard/step.html", survey=None, key="projekt", steps=wizard.steps(), index=0, starts=wizard.starts(), start=start,
                           form=request.form, projects=surveys._my_projects(), languages=surveys.LANGUAGE_NAMES,
                           values_languages=request.form.getlist("languages") or ["en" if current() == "en" else "de"],
                           lang_editable=True, demographics=wizard.demographic_choices())


@bp.route("/new/import", methods=["POST"])
@login_required
def import_file():
    """New surveys from a file written by "Als Datei exportieren" (app/transfer.py, app/survey_files.py): a JSON
    file or a ZIP of one or several surveys; or a questionnaire of another program (.lss, .qsf, .xml),
    translated first (app/survey_import). The upload is put aside and a preview shows what it holds; its form
    names the titles (a survey that is already here needs one of its own, as duplicating) and, of several,
    which to read in. Each becomes a draft whose admin is whoever reads it in."""
    from app import survey_files, transfer

    if not transfer.may(current_user):
        return redirect(url_for("wizard.new"))  # says why (or, for whoever creates no questionnaires, the dashboard)
    token, upload = request.form.get("token", ""), request.files.get("file")
    if not token and request.form.get("coscine_pfad"):  # a survey file chosen in Coscine (app/coscine.py, package G)
        from app import coscine

        try:
            raw = coscine.survey_file(request.form)
        except coscine.CoscineError as e:
            flash(str(e), "error")
            return redirect(wizard_web._import_back())
        upload = None
    if token:  # the answer of the preview: the file was put aside
        raw = transfer.kept(current_user, token)
        if raw is None:
            flash(de_en("Die Datei liegt nicht mehr vor (nach einer Stunde wird sie verworfen). Bitte noch einmal auswählen.",
                        "The file is no longer there (it is discarded after an hour). Please choose it again."), "error")
            return redirect(wizard_web._import_back())
    elif request.form.get("coscine_pfad"):
        pass  # read from Coscine above
    elif upload is None or not upload.filename:
        flash(de_en("Bitte eine Befragungsdatei auswählen.", "Please choose a survey file."), "error")
        return redirect(wizard_web._import_back())
    elif not upload.filename.lower().endswith((".json", ".zip", *survey_files.FOREIGN_ENDINGS)):
        # pre-test 2026-10-16: a questionnaire from Word could not be chosen, and nothing said why
        flash(de_en("„{name}“ ist keine Fragebogendatei, die Askurious einliest. Eingelesen werden Dateien, die Askurious "
                    "unter „Als Datei exportieren“ schreibt (.json oder .zip), und Fragebögen als .lss, .qsf oder .xml "
                    "(welche Programme sie schreiben, sagt das Handbuch). Einen Fragebogen aus Word, PDF oder Excel liest Askurious "
                    "nicht ein; seine Fragen lassen sich im Fragebogen anlegen.",
                    "“{name}” is not a questionnaire file Askurious reads in. Read in are files that Askurious writes "
                    "under “Export as file” (.json or .zip) and questionnaires as .lss, .qsf or .xml (the handbook says "
                    "which programs write them). Askurious does not read a questionnaire from Word, PDF or Excel; its "
                    "questions can be created in the questionnaire.", name=upload.filename[:80]), "error")
        return redirect(wizard_web._import_back())
    else:
        raw = upload.read()
    try:
        parts = survey_files.read(raw)
        # one survey file after the other: each is parsed for its summary and let go of again
        rows = [survey_files.summary(part, current_user) for part in parts]
    except transfer.Refused as e:
        transfer.forget(current_user, token)
        flash(str(e), "error")
        return redirect(wizard_web._import_back())
    if not token:
        return render_template("wizard/import_preview.html", rows=rows, token=transfer.keep(current_user, raw),
                               form={}, errors={}, **wizard_web._import_origin())

    chosen, errors, seen = [], {}, set()
    for n, (part, row) in enumerate(zip(parts, rows)):
        if len(parts) > 1 and not request.form.get(f"take-{n}"):
            continue
        title = transfer.title_of({}, request.form.get(f"title-{n}", "")) or row["title"]
        wanted = " ".join(title.split()).casefold()
        if title and transfer.twin_of(current_user, title) is not None:
            errors[n] = de_en("Auch diesen Titel hat schon eine Ihrer Befragungen. Die neue Befragung braucht einen anderen Titel, damit beide zu unterscheiden sind.",
                              "One of your surveys already has this title too. The new survey needs a different title so that the two can be told apart.")
        elif wanted in seen:
            errors[n] = de_en("Diesen Titel bekommt schon eine andere Befragung aus dieser Datei.",
                              "Another survey from this file already gets this title.")
        seen.add(wanted)
        chosen.append((part, title if title != row["title"] else ""))
    if not chosen:
        errors[-1] = de_en("Bitte mindestens eine Befragung zum Einlesen auswählen.", "Please choose at least one survey to read in.")
    if errors:
        return render_template("wizard/import_preview.html", rows=rows, token=token, form=request.form, errors=errors,
                               **wizard_web._import_origin())

    return _read_in(chosen, token, parts, rows)


def _read_in(chosen, token, parts, rows):
    """Make the chosen surveys of the file drafts and say what came of it."""
    from app import transfer

    made, budget = [], transfer.Budget()  # the images of all surveys of the upload together (transfer._Files)
    for part, title in chosen:
        try:
            made.append(transfer.create(part.load(), current_user, title, fetch=part.fetch, budget=budget,
                                        origin=part.origin))
        except transfer.Refused as e:
            flash(de_en("„{title}“: {e}", "“{title}”: {e}", title=title or rows[parts.index(part)]['title'], e=e)
                  if len(parts) > 1 else str(e), "error")
    transfer.forget(current_user, token)
    if not made:
        return redirect(wizard_web._import_back())
    if len(made) == 1:
        flash(de_en("„{title}“ ist als Entwurf angelegt: Fragebogen und Einstellungen aus der Datei. Sie sind Admin der "
                    "Befragung; weitere Forschende und Gruppen fügen Sie in den Einstellungen hinzu.",
                    "“{title}” has been created as a draft: questionnaire and settings from the file. You are admin of the "
                    "survey; add further researchers and groups in the settings.", title=made[0][0].title), "success")
    else:
        flash(de_en("{n} Befragungen sind als Entwürfe angelegt: {titles}. Sie sind jeweils Admin; weitere Forschende und "
                    "Gruppen fügen Sie in den Einstellungen hinzu.",
                    "{n} surveys have been created as drafts: {titles}. You are admin of each; add further researchers and "
                    "groups in the settings.", n=len(made),
                    titles=", ".join(de_en("„{t}“", "“{t}”", t=s.title) for s, _ in made)), "success")
    notes = [(de_en("„{t}“: ", "“{t}”: ", t=s.title) if len(made) > 1 else "") + note for s, found in made for note in found]
    for note in notes[:12]:
        flash(note, "warning")
    if len(notes) > 12:
        flash(de_en("{n} weitere Hinweise dieser Art.", "{n} more notes of this kind.", n=len(notes) - 12), "warning")
    if len(made) == 1:
        return redirect(url_for("surveys.detail", survey_id=made[0][0].id))
    return redirect(url_for("dashboard.index"))


@bp.errorhandler(413)
def _too_large(error):
    if request.endpoint != "wizard.import_file":
        return error
    limit = current_app.config["IMPORT_MAX_BYTES"] // (1024 * 1024)
    flash(de_en("Die Datei ist größer als {limit} MB. Eine Befragung mit vielen Bildern lässt sich als ZIP-Datei exportieren (rund "
                "ein Viertel kleiner) oder ohne Bilder (Häkchen „Bilder und Logos einschließen“ entfernen); mehrere Befragungen "
                "einzeln.",
                "The file is larger than {limit} MB. A survey with many images can be exported as a ZIP file (about a "
                "quarter smaller) or without images (untick “Include images and logos”); several surveys one by one.",
                limit=limit), "error")
    return redirect(wizard_web._import_back())


@bp.route("/<sid:survey_id>/setup/<step:key>", methods=["GET", "POST"])
@login_required
@autosave.aware
def step(survey_id, key):
    from app import contact, image_styles, surveys

    survey = surveys.get_survey(survey_id)
    if survey.setup_step in wizard.FORMER_KEYS:  # a wizard left on one of the two former steps continues on the merged one
        wizard.go_to(survey, wizard.FORMER_KEYS[survey.setup_step])
        db.session.commit()
    if key in wizard.FORMER_KEYS:
        return redirect(_step_url(survey, wizard.FORMER_KEYS[key]))
    kind = wizard.kind_of(survey)
    if kind is None or key not in wizard.keys_of(kind):
        abort(404)
    keys = wizard.keys_of(kind)
    prev_key, next_key = wizard._neighbours(key, keys)
    lang = survey.default_language

    if request.method == "POST" and autosave.wanted():
        # the page saves by itself, like the settings page: one step for "Rückgängig", the page stays where it is
        from app import undo

        if key == "fertig":
            return redirect(_step_url(survey, key))
        recorder = undo.begin(survey)
        error = _saved(survey, key, request.form, lang)
        if error:
            db.session.rollback()
            flash(error, "error")
            return redirect(_step_url(survey, key))
        what = autosave.what()
        name = undo.both(next(t for k, t, *_ in wizard.STEPS if k == key), wizard.STEPS_EN[key][0])
        recorder.done(undo.both("Assistent, {name}: {what} geändert", "Assistant, {name}: {what} changed", name=name, what=what) if what
                      else undo.both("Assistent: {name} geändert", "Assistant: {name} changed", name=name),
                      page="settings", merge=autosave.merge(f"wizard:{key}"))
        db.session.commit()
        flash(de_en("Gespeichert.", "Saved."), "success")
        return redirect(_step_url(survey, key))

    if request.method == "POST":
        action = request.form.get("wizard", "next")
        if action != "skip":
            error = _saved(survey, key, request.form, lang)
            if error:
                flash(error, "error")
                return redirect(_step_url(survey, key))
        if action in ("draft_template", "draft_ai"):
            return redirect(_step_url(survey, key) + "#consent-text")
        target = prev_key if action == "back" else next_key
        if action != "back" and (key == "fertig" or target is None):
            wizard.go_to(survey, None)
            db.session.commit()
            way = ai_way(survey) if action == "ai" else None  # the second way on of the overview
            return redirect(way[0] if way else finish_url(survey))
        # remember the furthest step reached (for "Einrichtung fortsetzen")
        if survey.setup_step in keys and action != "back" and keys.index(target) > keys.index(survey.setup_step):
            wizard.go_to(survey, target)
        db.session.commit()
        return redirect(_step_url(survey, target))

    q = request.args.get("q", "").strip()
    extra = _extra(survey, kind, key)
    return render_template(
        "wizard/step.html", survey=survey, key=key, steps=wizard.steps(kind), index=keys.index(key), form={}, kind=kind,
        # steps up to the furthest one reached stay open for a visit, also after going back
        reached=keys.index(survey.setup_step) if survey.setup_step in keys else len(keys) - 1,
        ai_way=ai_way(survey) if key == "fertig" else None, finish=finish_url(survey), **extra,
        projects=surveys._my_projects(), languages=surveys.LANGUAGE_NAMES, lang=lang,
        values=survey, values_languages=survey.languages, lang_editable=survey.is_editable,
        # as on the settings page: only admins of the survey add people, so only they search
        q=q, results=surveys._search_people(q, survey) if q and survey.can(current_user, "admin") else None,
        consent=survey.consent_item, image_styles=image_styles, style_cfg=image_styles.settings(survey),
        contact=contact, demographics=wizard.demographic_choices() if key == "studienplan" and kind == "survey" else None,
        demographics_now=wizard.demographics_kind(survey) if key == "studienplan" and kind == "survey" else None,
        wizard_keys=keys, personal=bool((survey.sampling or {}).get("invite_only")), **wizard._interview_names(kind),
    )
