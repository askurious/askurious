"""The recording of an interview in the request: who may send to it and the piece a browser sends. The recordings
themselves: app/interview/audio.py."""
import os

from flask import abort, current_app, jsonify, make_response

from app import storage
from app.interview import audio as interview_audio
from app.models import utcnow


def _taken(audio):
    """409 with the next free part: the part asked for belongs to another recording (a second device records too)."""
    abort(make_response(jsonify(ok=False, part=max((p.get("part") or 0 for p in audio), default=0) + 1), 409))


def _room(where, size):
    """507 when the disk is nearly full: the browser keeps the piece and sends it again later."""
    try:
        free = storage.disk_usage(where).free
    except OSError:
        return
    if free - size < int(current_app.config.get("INTERVIEW_AUDIO_MIN_FREE", interview_audio.MIN_FREE)):
        current_app.logger.error("interview recording refused: only %s bytes free on the disk", free)
        abort(make_response(jsonify(ok=False, error="full"), 507))


def append(survey, row, part, seq, mime, data, start, rec="", meta=None):
    """Add one piece to a part (seq counts from 0; a piece sent twice is ignored, a gap refused). Returns the next seq.
    `rec` names the recording: a part another recording already holds is refused with the next free part, so two
    devices that both start at the same part number never write into one file. `meta` ({"source", "origin",
    "speaker"}) goes with a part a file was uploaded into; its first piece must hold no picture."""
    if mime not in interview_audio.MIMES:
        abort(415)
    if not data or len(data) > interview_audio.MAX_PIECE:
        abort(413)
    audio = [dict(p) for p in interview_audio.parts(row)]  # copies: changing the loaded JSON in place would not be stored
    if sum(p.get("bytes") or 0 for p in audio) + len(data) > interview_audio.MAX_TOTAL:
        abort(413)
    current = next((p for p in audio if p.get("part") == part), None)
    if current is None:
        if seq != 0 or len(audio) >= interview_audio.MAX_PARTS:  # the reason goes along: the page stops sending and names it (F15)
            abort(make_response(jsonify(ok=False, error="gap" if seq != 0 else "parts"), 409))
        size = (meta or {}).get("size")
        twin = interview_audio._upload_twin(survey, row, audio, data, size) if meta else None
        if twin is not None:  # the same file again: go on where its upload broke off, or say it is there already
            if size and twin["bytes"] < size and twin["bytes"] == twin["pieces"] * len(data):
                abort(make_response(jsonify(ok=False, error="resume", resume_part=twin["part"], seq=twin["pieces"],
                                            rec=twin.get("rec") or ""), 409))
            if size and twin["bytes"] == size:
                abort(make_response(jsonify(ok=False, error="duplicate", same_part=twin["part"]), 409))
        if part != max((p.get("part") or 0 for p in audio), default=0) + 1:
            _taken(audio)
        if interview_audio.sniff(data[:12]) != mime:  # the first piece starts the container the browser named (audit 2026-10-13, DA-6)
            abort(415)
        if meta and interview_audio.has_picture(data):
            abort(make_response(jsonify(ok=False, error="video"), 415))
        current = {"part": part, "file": f"teil-{part}{'-' + rec if rec else ''}.{interview_audio.MIMES[mime]}", "mime": mime, "bytes": 0,
                   "pieces": 0, "start": max(0, min(int(start or 0), 86400)), "rec": rec, **(meta or {})}
        audio.append(current)
    elif rec and current.get("rec") and current["rec"] != rec:
        _taken(audio)
    elif meta and meta.get("size") and "size" not in current:  # an upload from before 2026-11-05 that goes on
        current["size"] = meta["size"]
    if seq < current["pieces"]:
        return current["pieces"]  # sent twice (an answer that got lost): already there
    if seq > current["pieces"]:
        abort(make_response(jsonify(ok=False, error="gap"), 409))
    where = interview_audio.folder(survey, row)
    storage.makedirs(where, exist_ok=True)
    from app import media

    full = os.path.join(where, current["file"])
    try:
        with media.writing(survey, 0, check=False):
            _room(where, len(data))
            existing = storage.getsize(full) if storage.exists(full) else 0
            media.check_room(survey, max(0, current["bytes"] + len(data) - existing))
            with storage.open(full, "r+b" if storage.exists(full) else "wb") as f:
                # Retry overwrites bytes whose database commit failed rather than counting them twice.
                f.seek(current["bytes"])
                f.write(data)
                f.truncate()
    except ValueError:
        abort(make_response(jsonify(ok=False, error="full"), 507))
    current["bytes"] += len(data)
    current["pieces"] += 1
    current["at"] = utcnow().isoformat(timespec="seconds")
    row.interview = {**(row.interview or {}), "audio": [dict(p) for p in audio]}
    if current.get("source") == "upload" and current.get("size") == current["bytes"]:
        interview_audio.mark_copies(survey, row)  # the list names a copy at once, not only when the transcription starts
    row.last_active_at = utcnow()
    return current["pieces"]
