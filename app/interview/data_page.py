"""The pages of the stored interviews ("Interviews erheben"): the list, a new interview, its forms, finishing,
reopening and deleting. What an interview holds stands in app/interview/data.py, which has no pages (architecture
review 2026-11-29, E5)."""
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import transcribe_jobs, undo
from app.extensions import db
from app.interview import base as interview
from app.interview import case_vars as interview_case_vars
from app.interview import data as interview_data
from app.interview import data_web as interview_data_web
from app.interview import texts as interview_texts
from app.interview import transcribe as interview_transcribe
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en
from app.models import Response, utcnow

bp = Blueprint("interview_data", __name__, url_prefix="/guide")


@bp.route("/<code>/interviews")
@login_required
def index(code):
    from app import ai_access, erasure, interviewer
    from app.interview import offline as interview_offline

    survey = interview_data.survey_of(code, need="editor")
    from app.tables_web import ListPage

    every = interview_data.interviews(survey)
    chosen = {name: request.args.get(f"iv_{name}", "") for name in interview_data.FILTERS}
    rows = interview_data.filtered(every, chosen)
    listing = ListPage("iv", rows, anchor="gefuehrt", sorts=interview_data.sorts(survey, interview.modes()))
    def audio_minutes(r):
        """Minutes of the stored recording, for an interview whose clock never ran (a file uploaded afterwards)."""
        from app import audio_length
        from app.interview import audio as interview_audio

        found = [audio_length.seconds(full, p["mime"]) for p in interview_audio.parts(r)
                 for full, p in [interview_audio.path(survey, r, p.get("part"))] if full]
        found = [s for s in found if s]
        return round(sum(found) / 60) if found else None

    return render_template("interview/interviews.html", survey=survey, rows=listing.items, every=every, listing=listing,
                           case_vars=interview_case_vars.defined(survey), case_value=interview_case_vars.value,
                           case_rows=[r for r in rows if r.source == "real"],  # as the filters above the list chose
                           chosen=chosen, used_modes=sorted({(r.interview or {}).get("mode") or "" for r in every} - {""}),
                           stages=interview_data.transcript_stages(), st=interview.state(survey),
                           audio_minutes=audio_minutes, duration=interview_data.duration_seconds,
                           measured=interview_data.measured_seconds, correction=interview_data.correction,
                           minutes=interview_data.minutes, max_minutes=interview_data.MAX_MINUTES,
                           accesses=interviewer.accesses(survey),
                           see_choices=interviewer.see_choices(),
                           new_link=interviewer.show_once(survey), access_state=interviewer.state,
                           access_counts=interviewer.interview_count(survey), link_days=interviewer.DAYS,
                           default_days=interviewer.DEFAULT_DAYS, default_devices=interviewer.DEFAULT_DEVICES,
                           max_devices=interviewer.MAX_DEVICES, max_batch=interviewer.MAX_BATCH,
                           modes=interview.modes(), forms=interview_data.consent_forms(), label=interview_data.next_label(survey), due=interview_data.due, left_open=interview_data.left_open,
                           day=interview.day_text,
                           transcribe_models=[(m, transcribe_jobs.model_label(m)) for m in transcribe_jobs.MODELS],
                           transcribe_requested=transcribe_jobs.model_key, transcribe_default=transcribe_jobs.default_model(current_app.config),
                           today=f"{utcnow():%Y-%m-%d}", may_edit=survey.can(current_user, "editor"),
                           may_delete=survey.can(current_user, "admin"), erasures=erasure.summary(survey),
                           transcribe=interview_transcribe.configured() and ai_access.ai_on(), transcribing=interview_transcribe.shown_running,
                           transcription_progress=interview_transcribe.progress_info,
                           transcription_error=interview_transcribe.error_info, offline=interview_offline.panel(survey))


@bp.route("/<code>/interviews/new", methods=["POST"])
@login_required
def new(code):
    """A new interview after the consent step: no interview begins without the tick (concept I10)."""
    survey = interview_data.survey_of(code, need="editor")
    back = redirect(url_for("interview_data.index", code=survey.code))
    if not request.form.get("consent"):
        flash(de_en("Ohne Einwilligung beginnt kein Interview: bitte „Einwilligung aller Sprechenden liegt vor“ ankreuzen.",
                    "No interview begins without consent: please tick “Consent of everyone who speaks given”."), "error")
        return back
    label = " ".join(request.form.get("label", "").split())[:20] or interview_data.next_label(survey)
    from app.interview import offline as interview_offline

    if label in {(r.interview or {}).get("label") for r in interview_data.interviews(survey)} | interview_offline.reserved_labels(survey):
        flash(de_en("Die Kennung „{label}“ ist schon vergeben.", "The identifier “{label}” is already taken.", label=label), "error")
        return back
    date = request.form.get("date", "")[:10]
    mode = request.form.get("mode") if request.form.get("mode") in interview.MODES else interview.state(survey)["mode"]
    row = interview_data.begin(survey, {"label": label, "by": current_user.id, "by_name": current_user.name or "", "date": date,
                                        "mode": mode, "consent": interview_data.consent_of(request.form, request.form.get("audio"))},
                               trial=bool(request.form.get("trial")))
    db.session.commit()
    return redirect(url_for("interview.conduct", code=survey.code, interview=row.id))


@bp.route("/<code>/interviews/texts", methods=["POST"])
@login_required
def add_texts(code):
    """Transcripts or other texts from an earlier project, one interview each, ready to code (app/interview/texts.py).
    The page's script sends one file per request (the researchers' address takes 11 MB per request), a form without
    the script all files at once."""
    survey = interview_data.survey_of(code, need="editor")
    files = [(f.filename or "", f.read(interview_transcribe.UPLOAD_MAX + 1))
             for f in request.files.getlist("files")]
    added, refused = interview_texts.add(survey, current_user, files, bool(request.form.get("basis")))
    db.session.commit()
    if added:
        interview_transcribe.transcript_ready(survey.id)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"added": [(r.interview or {}).get("label") for r in added],
                        "refused": [{"file": name, "reason": reason} for name, reason in refused]})
    for name, reason in refused:
        flash(f"{name}: {reason}" if name else reason, "error")
    if added:
        flash(de_en("{n} Texte hochgeladen.", "{n} texts uploaded.", n=len(added)) if len(added) != 1 else
              de_en("1 Text hochgeladen.", "1 text uploaded."), "success")
    if request.form.get("back") == "wizard":  # the step "Texte" of the setup wizard
        return redirect(url_for("wizard.step", survey_id=survey.id, key="texte"))
    return redirect(url_for("interview_data.index", code=survey.code) + "#gefuehrt")


@bp.route("/<code>/interviews/case-variables", methods=["POST"])
@login_required
def case_variables(code):
    """The grid "Fallvariablen" of the page: names and values (app/interview/case_vars.py)."""
    survey = interview_data.survey_of(code, need="editor")
    problem = interview_case_vars.save(survey, request.form, interview_data.interviews(survey, source="real"))
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Fallvariablen gespeichert.", "Case variables saved."), "success")
    return redirect(url_for("interview_data.index", code=survey.code) + "#fallvariablen")


@bp.route("/<code>/interviews/case-variables/import", methods=["POST"])
@login_required
def case_variables_import(code):
    """Values of the case variables from a table: identifiers on the left, names in the first row."""
    survey = interview_data.survey_of(code, need="editor")
    f = request.files.get("table")
    try:
        table = interview_case_vars.read_table(f.filename if f else "", f.read(interview_case_vars.TABLE_BYTES + 1) if f else b"")
        n, missing = interview_case_vars.take_table(survey, table, interview_data.interviews(survey, source="real"))
    except interview_case_vars.Refused as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("interview_data.index", code=survey.code) + "#fallvariablen")
    db.session.commit()
    flash(de_en("{n} Werte übernommen.", "{n} values taken.", n=n), "success")
    if missing:
        flash(de_en("Keine Kennung gefunden für: {labels}", "No identifier found for: {labels}",
                    labels=", ".join(missing[:20]) + (" …" if len(missing) > 20 else "")), "error")
    return redirect(url_for("interview_data.index", code=survey.code) + "#fallvariablen")


@bp.route("/<code>/interviews/<int:rid>/save", methods=["POST"])
@interviewer_or_signed_in
def save_view(code, rid):
    from app import interviewer

    survey, row = interviewer.row_for(code, rid)
    from app.interview import audio as interview_audio
    from app.timeutil import to_local

    payload = request.get_json(silent=True)
    interview_audio.retried(lambda: interview_data_web.save(survey, row, payload))  # a piece of the recording stored meanwhile

    return jsonify(ok=True, saved=f"{to_local(utcnow()):%H:%M:%S}")


@bp.route("/<code>/interviews/<int:rid>/form", methods=["POST"])
@interviewer_or_signed_in
def save_form(code, rid):
    from app import interviewer

    survey, row = interviewer.row_for(code, rid)
    from app.interview import audio as interview_audio

    errors = interview_audio.retried(lambda: interview_data.save_forms(survey, row, request.form))
    part = request.form.get("part") if request.form.get("part") in interview_data.FORM_PARTS else None
    # a task (part "task") has no required check here: its own card asks for a result
    task = request.form.get("part") == "task"
    missing = {} if task else interview_data.missing_required(survey, row, part)
    nudges = {} if task else interview_data.missing_required(survey, row, part, mode="nudge")
    return jsonify(ok=True, errors={str(k): v for k, v in errors.items()},
                   missing={str(k): v for k, v in missing.items() if k not in errors},
                   nudges={str(k): v for k, v in nudges.items() if k not in errors})


@bp.route("/<code>/interviews/<int:rid>/end", methods=["POST"])
@interviewer_or_signed_in
def finish(code, rid):
    """End of the interview: completed; the page with the deletion code to hand over."""
    from app import erasure, interviewer

    survey, row = interviewer.row_for(code, rid)
    if row.status != Response.COMPLETED:
        from app.interview import screen as interview_screen

        # like a page of a questionnaire: no end while a required question of the Kurzfragebogen is open; the
        # Postskript may still be written afterwards (under "Interviews"), so it does not hold the end
        if interview_data.missing_required(survey, row, "short"):
            flash(de_en("Im Kurzfragebogen sind noch Pflichtfragen offen. Bitte zuerst beantworten.",
                        "Required questions of the short questionnaire are still open. Please answer them first."), "error")
            return redirect(url_for("interview.conduct", code=survey.code, interview=row.id))

        interview_screen.disconnect(row)  # the interviewee's screen ends with the interview
        interview_data.complete(row)
        db.session.commit()
    return render_template("interview/finished.html", survey=survey, row=row, code_=erasure.code_for(survey, row))


@bp.route("/<code>/interviews/<int:rid>/resume", methods=["POST"])
@interviewer_or_signed_in
def reopen(code, rid):
    from app import interviewer

    survey, row = interviewer.row_for(code, rid)
    interview_data.reopen(row)
    db.session.commit()
    return redirect(url_for("interview.conduct", code=survey.code, interview=row.id))


@bp.route("/<code>/interviews/<int:rid>/details", methods=["POST"])
@login_required
def details(code, rid):
    """The dialog "Angaben ändern" of an interview: date, mode and the duration, corrected or measured again
    (Ralf 2026-12-16). One step of "Rückgängig"."""
    survey = interview_data.survey_of(code, need="editor")
    row = interview_data_web.interview_row(survey, rid)
    step = undo.begin(survey)
    problem = interview_data.change_details(row, request.form, current_user, interview.MODES)
    label = (row.interview or {}).get("label", "")
    if problem:
        flash(problem, "error")
        return redirect(interview_data_web.back_url(survey, row.id))
    kept = step.done(undo.both("Angaben von Interview „{label}“ geändert", "Details of interview “{label}” changed",
                               label=label), page="interviews", node=str(row.id))
    db.session.commit()
    flash(de_en("Angaben von {label} gespeichert.", "Details of {label} saved.", label=label),
          "undo" if kept is not None else "success")
    return redirect(interview_data_web.back_url(survey, row.id))


@bp.route("/<code>/interviews/<int:rid>/delete", methods=["POST"])
@login_required
def delete(code, rid):
    from app import erasure

    survey = interview_data.survey_of(code, need="admin")
    row = interview_data_web.interview_row(survey, rid)
    label = (row.interview or {}).get("label", "")
    erasure.erase(survey, [row], "request")
    flash(de_en("Interview {label} gelöscht. Eine Tonaufnahme außerhalb von Askurious bitte ebenfalls löschen.",
                "Interview {label} deleted. Please also delete any audio recording outside Askurious.", label=label), "success")
    return redirect(interview_data_web.back_url(survey))


@bp.route("/<code>/interviews/deletion-code", methods=["POST"])
@login_required
def delete_by_code(code):
    """A request by deletion code or identifier, as the interviewed person sends it."""
    from app import erasure

    survey = interview_data.survey_of(code, need="admin")
    back = redirect(url_for("interview.export", code=survey.code) + "#loeschen")
    term = request.form.get("term", "")
    found = [r for r in erasure.find(survey, term)[0] if r.interview is not None]
    found += [r for r in interview_data.interviews(survey) if (r.interview or {}).get("label") == " ".join(term.split()) and r not in found]
    if not found:
        from app.interview import offline as interview_offline

        if interview_offline.erase_pending(term, survey) is not None:  # a place of a field pack not synced yet
            flash(de_en("Das Interview ist noch auf dem Gerät und nicht abgeglichen: Es ist zum Löschen vorgemerkt und "
                        "kommt nicht auf den Server; das Gerät löscht seine Kopie beim nächsten Abgleich.",
                        "The interview is still on the device and not synced: it is marked for deletion and will not "
                        "reach the server; the device deletes its copy at the next sync."), "success")
            return back
        flash(de_en("Kein Interview mit diesem Löschcode oder dieser Kennung gefunden.",
                    "No interview found with this deletion code or identifier."), "error")
        return back
    labels = ", ".join((r.interview or {}).get("label", "") for r in found)
    erasure.erase(survey, found, "request")
    flash(de_en("Gelöscht: {labels}.", "Deleted: {labels}.", labels=labels), "success")
    return back
