"""The pages of the transcripts: starting, cancelling, editing, uploading and downloading. The transcription jobs and
their state stand in app/interview/transcribe.py, which has no pages (architecture review 2026-11-29, E5)."""
import hmac

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from app import autosave, interviewer, transcribe_jobs
from app.extensions import csrf, db
from app.interview import transcribe as interview_transcribe
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en

bp = Blueprint("interview_transcribe", __name__, url_prefix="/guide")


def _relay_key_matches(secret):
    """Whether the request carries the relay key: X-Transcribe-Cancel, or X-Whisper-Cancel as the header was called
    until 2026-12 (a container of the earlier version during a rolling deploy)."""
    given = request.headers.get("X-Transcribe-Cancel") or request.headers.get("X-Whisper-Cancel") or ""
    return bool(secret) and hmac.compare_digest(secret.encode(), given.encode())


# the relay paths named "whisper" until 2026-12 stay: TRANSCRIBE_CANCEL_URL of an older .env leads there
@bp.route("/internal/transcribe/cancel", methods=["POST"])
@bp.route("/internal/whisper/cancel", methods=["POST"])
@csrf.exempt
def cancel_remote_jobs():
    """Erasure relay for participants and housekeeping; never reads audio or transcripts. Only for the app's own
    containers: its key comes from SECRET_KEY (transcribe_jobs.relay_key), and nginx answers 404 from outside."""
    from app.transcribe_jobs import relay_key

    secret = relay_key()
    if not _relay_key_matches(secret):
        abort(403)
    if not current_app.config.get("TRANSCRIBE_JOBS") or not current_app.config.get("TRANSCRIBE_TOKEN"):
        abort(503)
    if request.content_length is None or request.content_length > 16384:
        abort(413)
    payload = request.get_json(silent=True)
    records = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(records, dict) or len(records) > 32:
        abort(400)
    from app.transcribe_jobs import cancel_records
    if not cancel_records(records, allow_relay=False):
        abort(503)
    return {"ok": True}


@bp.route("/internal/transcribe/resume", methods=["POST"])
@bp.route("/internal/whisper/resume", methods=["POST"])
@csrf.exempt
def resume_remote_jobs():
    """Resume relay for housekeeping (resume_stale): the transcriptions broken off by a restart are taken up here,
    in the researchers' container, which alone reaches the transcription service. Same key as the cancel relay."""
    from app.transcribe_jobs import here, relay_key

    secret = relay_key()
    if not _relay_key_matches(secret):
        abort(403)
    if not here():
        abort(503)
    return {"taken": interview_transcribe.resume_stale()}


@bp.get("/<code>/interviews/<int:rid>/transcribe/progress")
@interviewer_or_signed_in
def progress_status(code, rid):
    survey, row = interview_transcribe._row(code, rid)
    return jsonify(interview_transcribe.progress_info(row)), 200, {"Cache-Control": "no-store"}


@bp.route("/<code>/interviews/<int:rid>/transcribe", methods=["POST"])
@interviewer_or_signed_in
def begin(code, rid):
    from app import ai_access
    from app.interview import audio as interview_audio

    survey, row = interview_transcribe._row(code, rid)
    back = redirect(interviewer.list_url(survey, row.id))
    if not interview_transcribe.configured():
        abort(404)
    who = interviewer.actor(survey)  # an interviewer: the switch of the researcher who made the access
    if not (interviewer.transcribe_on(who) if who else ai_access.ai_on()):  # "Generative KI nutzen" off: the recording
        flash(de_en(*ai_access.OFF), "error")                              # goes to no AI service (K7/R4, decision 3a)
        return back
    if who and any(interview_transcribe.running(r) for r in interviewer.own_interviews(survey, who) if r.id != row.id):
        flash(de_en("Es läuft schon eine Transkription. Bitte warten, bis sie fertig ist.",
                    "A transcription is already running. Please wait until it is done."), "warning")
        return back
    if not interview_audio.parts(row):
        flash(de_en("Für dieses Interview gibt es keine Aufnahme.", "There is no recording for this interview."), "error")
        return back
    if interview_transcribe.running(row):
        flash(de_en("Die Transkription läuft bereits.", "The transcription is already running."), "warning")
        return back
    if interview_transcribe.busy(row.id):
        flash(de_en("Die abgebrochene Anfrage an den Transkriptionsserver läuft noch. Bitte später erneut starten, sonst würde derselbe Teil doppelt transkribiert.",
                    "The cancelled request to the transcription server is still running. Please start again later; otherwise the same part would be transcribed twice."), "warning")
        return back
    model = None
    if current_app.config.get("TRANSCRIBE_JOBS"):
        # an interview of before names an old key (small, large-v3-turbo): its successor (transcribe_jobs.LEGACY_MODELS)
        model = transcribe_jobs.model_key(request.form.get("model") or interview_transcribe.state(row).get("requested_model")
                                       or interview_transcribe._default_model(current_app.config))
        if model not in transcribe_jobs.MODELS:
            flash(de_en("Bitte ein verfügbares Transkriptionsmodell auswählen.", "Please select an available transcription model."), "error")
            return back
    interview_transcribe.start(survey, row, background=not current_app.config.get("TESTING"), model=model)
    flash(de_en("Transkription von {label} gestartet; das dauert je nach Länge und Server einige Minuten bis mehrere Stunden.",
                "Transcription of {label} started; depending on the length and server this takes a few minutes to several hours.",
                label=(row.interview or {}).get("label", "")), "success")
    return back


@bp.route("/<code>/interviews/<int:rid>/transcribe/cancel", methods=["POST"])
@interviewer_or_signed_in
def cancel(code, rid):
    """Stop waiting for a transcription: the thread drops its result; parts already done stay for the next run."""
    from app.interview import audio as interview_audio

    survey, row = interview_transcribe._row(code, rid)
    if interview_transcribe.state(row).get("state") == "running":
        plan = interview_transcribe._plan(survey, row)
        interview_audio.retried(lambda: interview_transcribe._set(row, **interview_transcribe._partial(interview_transcribe.state(row), plan), state="error", error="Abgebrochen.", run="",
                                             progress={}))
        from app.transcribe_jobs import cancel_records
        cancel_records(interview_transcribe.state(row).get("jobs"))
        flash(de_en("Transkription abgebrochen. Schon fertige Teile bleiben für den nächsten Versuch.",
                    "Transcription cancelled. Parts already done are kept for the next attempt."), "success")
    return redirect(interviewer.list_url(survey, row.id))


@bp.route("/<code>/interviews/<int:rid>/transcript", methods=["GET", "POST"])
@interviewer_or_signed_in
@autosave.aware
def edit(code, rid):
    """The transcript to check and correct (speakers I: and B:, wording); "Transkript geprüft" marks it checked and
    notes which parts of the recording it holds (data audit I-3: only those go by the period)."""
    from app import transcript_export
    from app.interview import audio as interview_audio
    from app.interview import base as interview
    from app.interview.results import DRESING_PEHL

    survey, row = interview_transcribe._row(code, rid)
    if request.method == "POST":
        from app.transcript_coding import correction as correction

        text = request.form.get("text")
        text = None if text is None else text[:interview_transcribe.MAX_TEXT].replace("\r\n", "\n")  # None: "übergeben" keeps the text
        def refused():
            # the page shows an older text (an upload, an accepted draft or another window changed it since): nothing
            # is saved; the page offers to load the stored text or to keep its own (app.js, "conflict")
            who = de_en("Ein Upload oder ein anderes Fenster", "An upload or another window")
            g.edit_conflict = {"key": f"transcript:{row.id}", "base": interview_transcribe.text_base(row), "who": who, "when": None}
            if not autosave.wanted():
                flash(de_en("Nicht gespeichert: Das Transkript wurde inzwischen an anderer Stelle geändert, zum Beispiel "
                            "durch einen Upload. Diese Seite zeigt jetzt den gespeicherten Text.",
                            "Not saved: the transcript has been changed elsewhere in the meantime, for example by an "
                            "upload. This page now shows the stored text."), "error")
            return redirect(url_for("interview_transcribe.edit", code=survey.code, rid=row.id))

        if interview_transcribe._outdated(row, request.form):
            return refused()
        before = interview_transcribe.text_base(row)
        changed = text is not None and text != (interview_transcribe.state(row).get("text") or "")
        lost, shown = correction.lost_after(survey, row, text) if changed else (0, [])
        if lost and autosave.wanted() and not autosave.asked("lost") and not request.form.get("leaving"):
            # coded passages would be lost: the page asks first (Ralf 2026-10-30); nothing is saved yet
            title, note = correction.ask_text(lost, shown)
            autosave.ask("lost", title, note, de_en("Trotzdem speichern", "Save anyway"))
            return redirect(url_for("interview_transcribe.edit", code=survey.code, rid=row.id))

        def work():
            if interview_transcribe._outdated(row, request.form):  # read again after a conflict of two saves (retried): an upload that
                raise interview_transcribe._Outdated()             # came in at the same moment as this page's last save stays
            tr = {**interview_transcribe.state(row), "edited": True, **({} if text is None else {"text": text})}
            if changed:  # a beacon sent while this save was under way builds on it (_outdated)
                tr["own"] = [before, interview_transcribe._now()]
            if "checked_shown" in request.form:
                if not request.form.get("checked"):
                    tr["checked"] = None
                    tr.pop("checked_parts", None)
                elif not tr.get("checked"):
                    tr["checked"], tr["checked_parts"] = interview_transcribe._now(), interview_audio.covered(row)
                    tr["checked_by"] = interview_transcribe._checker(survey)  # "geprüft von" in the exported head (app/transcript_export.py)
            if text is not None and tr.get("draft") == text:
                tr.pop("draft")  # kept only while it differs from the text (data audit L-14)
                tr.pop("draft_covers", None)
            head = (row.interview or {}).get("transcript_head")
            if "head_shown" in request.form:  # the fields "Transkriptkopf": only the changed values are kept
                head = transcript_export.kept_head(request.form)
            iv = {k: v for k, v in (row.interview or {}).items() if k != "transcript_head"}
            if changed and iv.get("codings"):  # the coded passages move with the text (app/transcript_coding/correction.py)
                iv["codings"] = correction.refit(survey, row, text)
            if changed and iv.get("highlights"):  # so does what is printed bold in the coding view
                iv["highlights"] = correction.refit_marks(row, text)
            interview_transcribe.keep(row, {**iv, "transcript": tr, **({"transcript_head": head} if head else {})})

        try:
            interview_audio.retried(work)
        except interview_transcribe._Outdated:
            db.session.rollback()
            return refused()
        autosave.base(interview_transcribe.text_base(row))
        if lost and not autosave.wanted():  # a form sent without script: saved as before, said afterwards (leaving: as before)
            flash(correction.ask_text(lost, shown)[0] + ".", "warning")
        if interviewer.actor(survey) is not None and not interviewer.visible(row):
            # an interviewer's "geprüft" hands the interview over (decision E): it no longer opens for them
            flash(de_en("Transkript von {label} an die Forschenden übergeben.", "Transcript of {label} handed over to the researchers.",
                        label=(row.interview or {}).get("label", "")), "success")
            return redirect(interviewer.list_url(survey))
        flash(de_en("Gespeichert.", "Saved."), "success")
        return redirect(url_for("interview_transcribe.edit", code=survey.code, rid=row.id))
    from app.interview import tasks as interview_tasks

    st = interview_transcribe.state(row)
    draft_model, draft_source = transcribe_jobs.draft_source(st.get("model"))
    sources = [(de_en("Transkriptionsregeln", "Transcription rules"), [DRESING_PEHL])]
    if st.get("model") and st.get("source") != "upload":
        sources.append(draft_source)  # a draft by a model: its source in the same fold (audit 2026-10-05)
    return render_template("interview/transcript.html", survey=survey, row=row, st=st, draft_model=draft_model,
                           has_tasks=bool(interview_tasks.tasks(survey)), base=interview_transcribe.text_base(row),
                           head=transcript_export.head(survey, row, transcript_export.lang_of(survey)),
                           keep=interview.state(survey)["audio_keep"], grace=interview_audio.GRACE_DAYS, day=interview.day_text,
                           sources=sources)


@bp.route("/<code>/interviews/<int:rid>/transcript/draft", methods=["POST"])
@interviewer_or_signed_in
def take_draft(code, rid):
    """The machine's new draft beside a corrected transcript ("Neu transkribieren" after a correction): "übernehmen"
    makes it the transcript (the corrections and the tick go, it holds the recording as it is now), "verwerfen"
    deletes it (audit 2026-10-10, E-1)."""
    from app.interview import audio as interview_audio

    survey, row = interview_transcribe._row(code, rid)
    take = request.form.get("action") == "take"
    from app.transcript_coding import correction as correction

    lost = correction.lost_after(survey, row, interview_transcribe.state(row)["draft"])[0] if take and interview_transcribe.state(row).get("draft") else 0

    def work():
        tr = dict(interview_transcribe.state(row))
        text, covers = tr.pop("draft", None), tr.pop("draft_covers", None)
        iv = dict(row.interview or {})
        if take and text:
            tr.update(text=text, checked=None, edited=False)
            for key in ("checked_parts", "source", "filename", "own"):
                tr.pop(key, None)
            if isinstance(covers, dict):
                tr["covers"] = covers
            if iv.get("codings"):  # the coded passages move with the text
                iv["codings"] = correction.refit(survey, row, text)
            if iv.get("highlights"):
                iv["highlights"] = correction.refit_marks(row, text)
        interview_transcribe.keep(row, {**iv, "transcript": tr})

    if interview_transcribe.state(row).get("draft") is not None:
        interview_audio.retried(work)
        if lost:
            flash(correction.ask_text(lost, [])[0] + ".", "warning")
        flash(de_en("Entwurf übernommen. Bitte das Transkript erneut prüfen.", "Draft accepted. Please check the "
                    "transcript again.") if take else de_en("Entwurf verworfen.", "Draft discarded."), "success")
    return redirect(url_for("interview_transcribe.edit", code=survey.code, rid=row.id))


@bp.route("/<code>/interviews/<int:rid>/transcript/upload", methods=["POST"])
@interviewer_or_signed_in
def upload(code, rid):
    """A transcript made elsewhere replaces the text; it is checked and exported like the machine draft. It counts as
    the transcript of the recording as it is now."""
    survey, row = interview_transcribe._row(code, rid)
    back = redirect(url_for("interview_transcribe.edit", code=survey.code, rid=row.id))
    f = request.files.get("file")
    try:
        text = interview_transcribe.read_upload(f.filename if f else "", f.read(interview_transcribe.UPLOAD_MAX + 1) if f else b"")
    except ValueError as e:
        flash(str(e), "error")
        return back
    if not text.strip():
        flash(de_en("Die Datei enthält keinen Text.", "The file contains no text."), "error")
        return back

    from app.transcript_coding import correction as correction

    lost = interview_transcribe.take_upload(survey, row, f.filename, text)
    if lost:
        flash(correction.ask_text(lost, [])[0] + ".", "warning")
    flash(de_en("Transkript übernommen. Bitte prüfen und dann „Transkript geprüft“ ankreuzen.",
                "Transcript accepted. Please check it and then tick “Transcript checked”."), "success")
    return back


@bp.route("/<code>/interviews/<int:rid>/transcript.txt")
@interviewer_or_signed_in
def download(code, rid):
    import io

    survey, row = interview_transcribe._row(code, rid)
    text = interview_transcribe.state(row).get("text")
    if not text:
        abort(404)
    label = (row.interview or {}).get("label", str(row.id))
    return send_file(io.BytesIO(text.replace("\n", "\r\n").encode("utf-8")), as_attachment=True, mimetype="text/plain",
                     download_name=f"{survey.code}-{label}-transkript.txt")


@bp.route("/<code>/interviews/<int:rid>/transcript/export")
@interviewer_or_signed_in
def export(code, rid):
    """The transcript as Word or PDF with head and numbered lines (app/transcript_export.py); ?marks=1 keeps the
    time marks."""
    import io

    from app import transcript_export

    survey, row = interview_transcribe._row(code, rid)
    if interviewer.actor(survey) is not None:  # exports are the researchers' (interviewers: no exports)
        abort(404)
    fmt = request.args.get("format")
    if fmt not in transcript_export.FORMATS or not transcript_export.has_text(row):
        abort(404)
    build, mimetype = transcript_export.FORMATS[fmt]
    # the results of the tasks: in unless switched off (the form sends tasks=0 and, ticked, tasks=1)
    tasks = "1" in request.args.getlist("tasks") or "tasks" not in request.args
    return send_file(io.BytesIO(build(survey, row, marks=request.args.get("marks") == "1", tasks=tasks)), as_attachment=True,
                     mimetype=mimetype, download_name=transcript_export.file_name(survey, row, fmt))
