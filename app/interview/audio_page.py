"""The pages of the recordings of an interview: upload, listening, the network check and deleting. Storing and naming
the parts stands in app/interview/audio.py, which has no pages (architecture review 2026-11-29, E5)."""
import re

from flask import Blueprint, abort, current_app, jsonify, make_response, request, send_file
from flask_login import login_required

from app import webm_duration
from app.extensions import db
from app.interview import audio as interview_audio
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en
from app.models import utcnow
from app import storage


bp = Blueprint("interview_audio", __name__, url_prefix="/guide")


@bp.app_template_global()
def part_label(p):
    """Where an uploaded part comes from and, if it holds one voice, whose: "Zoom, lokale Aufzeichnung · nur I"."""
    return " · ".join(t for t in (interview_audio.label(p.get("origin"), interview_audio.ORIGINS), interview_audio.label(p.get("speaker"), interview_audio.SPEAKERS) if p.get("speaker") else "") if t)


@bp.app_template_global()
def skip_note(p):
    """The note in the draft and in the list for a part the transcription leaves out."""
    why = interview_audio.skipped(p)
    if why == "copy":
        return de_en("Teil {n} ist eine abgebrochene oder doppelte Kopie von Teil {m} und wird nicht transkribiert.",
                     "Part {n} is a broken-off or repeated copy of part {m} and is not transcribed.",
                     n=p.get("part"), m=p.get("copy_of"))
    if why == "incomplete":
        return de_en("Teil {n} ist nicht vollständig hochgeladen und wird nicht transkribiert. Dieselbe Datei noch einmal hochladen: Das Hochladen geht dann dort weiter, wo es abgebrochen ist.",
                     "Part {n} has not been uploaded in full and is not transcribed. Upload the same file again: the upload then continues where it broke off.",
                     n=p.get("part"))
    return ""


@bp.after_app_request
def _private(response):
    """Recordings, transcripts, notes and their exports never stay in the browser's cache (a shared tablet of the
    institute; data audit I-18)."""
    if request.blueprint in interview_audio.PRIVATE:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.route("/<code>/interviews/<int:rid>/audio", methods=["POST"])
@interviewer_or_signed_in
def upload(code, rid):
    survey, row = interview_audio._row(code, rid, right="record")
    if not ((row.interview or {}).get("consent") or {}).get("audio"):
        # no consent to the recording: nothing is taken, except a file recorded elsewhere whose upload confirms the
        # consent of everybody who speaks (the tick of upload_page; Ralf 2026-11-10: an interview begun without
        # "Tonaufnahme erlaubt" had no way to a recording at all)
        if request.args.get("source") != "upload" or request.args.get("all") != "1":
            abort(403)
    mime = (request.content_type or "").split(";")[0].strip().lower()
    data = request.get_data(cache=False)
    rec = re.sub(r"[^a-z0-9]", "", request.args.get("rec", "").lower())[:16]
    part, seq = request.args.get("part", type=int) or 0, request.args.get("seq", type=int) or 0
    meta = None
    if request.args.get("source") == "upload":  # a file recorded elsewhere (upload_page)
        meta = {"source": "upload", "origin": request.args.get("origin") if request.args.get("origin") in interview_audio.ORIGINS else "other",
                "speaker": request.args.get("speaker") if request.args.get("speaker") in interview_audio.SPEAKERS else ""}
        size = request.args.get("size", type=int)
        if size and 0 < size <= interview_audio.MAX_TOTAL:  # the whole file: an upload that broke off is known as such
            meta["size"] = size

    def work():
        # the tick of the upload page: everybody who speaks consented before the recording and to its transfer
        # (§ 201 StGB); asked once per interview, also when the tick at its start ("all") was given (Ralf 2026-10-15)
        if meta is not None and not ((row.interview or {}).get("consent") or {}).get("upload"):
            if request.args.get("all") != "1":
                abort(make_response(jsonify(ok=False, error="consent"), 403))  # everybody who speaks (§ 201 StGB)
            now = utcnow().isoformat(timespec="seconds")
            old = (row.interview or {}).get("consent") or {}
            consent = {**old, "all": old.get("all") or now, "upload": now, "audio": True}
            row.interview = {**(row.interview or {}), "consent": consent}
        if meta is not None:
            return interview_audio.append(survey, row, part, seq, mime, data, request.args.get("start", type=int) or 0, rec, meta)
        start = request.args.get("start", type=int)
        if start is None:  # from the recording device (app/interview/remote.py): it does not know the interview clock;
            # it sends how long ago (ms) its recording began, so the part begins there and not when its first piece
            # got through (data audit I-6)
            age = max(0, min(request.args.get("age", type=int) or 0, 86400 * 1000))
            start = interview_audio.clock(row) - age // 1000
        return interview_audio.append(survey, row, part, seq, mime, data, start, rec)

    return jsonify(ok=True, next=interview_audio.retried(work))


@bp.route("/<code>/interviews/<int:rid>/audio/batch", methods=["POST"])
@interviewer_or_signed_in
def upload_batch(code, rid):
    """Several pieces in one request (Ralf 2026-10-22, offline J): after a long time without a connection the browser
    catches up with a minute of recording per request instead of one request every five seconds. Form fields: "meta"
    (JSON list of {part, seq, rec, start or age}) and the files "p0", "p1", … in that order, all with one type. Stored
    as one by one in upload() and committed together; any refusal refuses the whole batch with the answer the single
    piece would get, and the page then sends piece by piece (409 of another part, a gap)."""
    import json

    survey, row = interview_audio._row(code, rid, right="record")
    if not ((row.interview or {}).get("consent") or {}).get("audio"):
        abort(403)
    try:
        metas = json.loads(request.form.get("meta") or "[]")
    except ValueError:
        abort(400)
    if not isinstance(metas, list) or not metas or len(metas) > interview_audio.BATCH_PIECES:
        abort(400)
    files = [request.files.get(f"p{n}") for n in range(len(metas))]
    if any(f is None for f in files):
        abort(400)
    blobs = [f.read(interview_audio.MAX_PIECE + 1) for f in files]
    if sum(len(b) for b in blobs) > interview_audio.BATCH_BYTES:
        abort(413)
    mime = (files[0].mimetype or "").split(";")[0].strip().lower()

    def work():
        last = 0
        for meta, data in zip(metas, blobs):
            if not isinstance(meta, dict):
                abort(400)
            rec = re.sub(r"[^a-z0-9]", "", str(meta.get("rec") or "").lower())[:16]
            part, seq = int(meta.get("part") or 0), int(meta.get("seq") or 0)
            start = meta.get("start")
            if start is None:  # the recording device: how long ago its recording began (upload())
                age = max(0, min(int(meta.get("age") or 0), 86400 * 1000))
                start = interview_audio.clock(row) - age // 1000
            last = interview_audio.append(survey, row, part, seq, mime, data, int(start), rec)
        return last

    return jsonify(ok=True, next=interview_audio.retried(work), pieces=len(metas))


@bp.route("/<code>/interviews/<int:rid>/netcheck", methods=["POST"])
@interviewer_or_signed_in
def netcheck(code, rid):
    """The connection check before an interview (offline K): the page sends some 100 KB and times the answer; nothing
    is kept."""
    interview_audio._row(code, rid, right="record")
    request.get_data(cache=False)
    return jsonify(ok=True)


@bp.route("/<code>/interviews/<int:rid>/audio/upload")
@interviewer_or_signed_in
def upload_page(code, rid):
    """A recording made elsewhere (Zoom, Teams, Webex, BBB, a voice recorder) added to the interview: the page cuts
    each file into pieces and sends them like a recording of the interview view (upload()). Open also for an interview
    begun without "Tonaufnahme erlaubt": the tick of everybody who speaks then gives the consent (Ralf 2026-11-10)."""
    from flask import render_template

    from app import interviewer

    survey, row = interview_audio._row(code, rid, right="record")
    used = sum(p.get("bytes") or 0 for p in interview_audio.parts(row))
    return render_template("interview/audio_upload.html", survey=survey, row=row, origins=interview_audio.ORIGINS, speakers=interview_audio.SPEAKERS,
                           label=interview_audio.label, piece=interview_audio.MAX_PIECE, left=max(0, interview_audio.MAX_TOTAL - used), parts_left=interview_audio.MAX_PARTS - len(interview_audio.parts(row)),
                           next_part=interview_audio.next_part(row), back=interviewer.list_url(survey, row.id),
                           whisper_jobs=bool(current_app.config.get("WHISPER_JOBS")))


@bp.route("/<code>/interviews/<int:rid>/audio/<int:part>")
@interviewer_or_signed_in
def listen(code, rid, part):
    survey, row = interview_audio._row(code, rid)
    full, found = interview_audio.path(survey, row, part)
    if full is None:
        abort(404)
    label = (row.interview or {}).get("label", str(row.id))
    name = f"{survey.code}-{label}-teil-{part}.{interview_audio.MIMES.get(found['mime'], 'webm')}"
    download = request.args.get("download") == "1"
    plan = webm_duration.head_plan(full) if found["mime"] == "audio/webm" else None
    if plan is None:
        return send_file(full, mimetype=found["mime"], as_attachment=download, download_name=name, conditional=True)
    # A recorder's WebM names no length (the player showed 0:00): served with a head that names it (app/webm_duration.py)
    from werkzeug.wsgi import wrap_file

    joined = webm_duration.Joined(plan[0], full, plan[1], plan[3])  # jumps in the timestamps closed (M-04)
    response = current_app.response_class(wrap_file(request.environ, joined), mimetype=found["mime"], direct_passthrough=True)
    response.headers.set("Content-Disposition", "attachment" if download else "inline", filename=name)
    stat = storage.stat(full)
    response.last_modified = int(stat.st_mtime)
    response.set_etag(f"wd2-{stat.st_size}-{stat.st_mtime_ns}")  # wd2: jumps closed since 2026-11-09
    response.content_length = joined.length
    return response.make_conditional(request, accept_ranges=True, complete_length=joined.length)


@bp.route("/<code>/interviews/<int:rid>/audio/delete", methods=["POST"])
@login_required
def delete(code, rid):
    from flask import flash, redirect, url_for

    survey, row = interview_audio._row(code, rid, need="admin")  # deleting data: admins (security audit 2026-10-06, S22)
    interview_audio.remove(survey, row)
    db.session.commit()
    flash(de_en("Aufnahme von {label} gelöscht.", "Recording of {label} deleted.", label=(row.interview or {}).get("label", "")), "success")
    from app.interview.data import back_url

    return redirect(back_url(survey, row.id))
