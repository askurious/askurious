"""/api/v1/surveys/<id>/interviews and /codings: the interviews of a guide, their transcripts, the analyses of
"Interviews kodieren" (scope "interviews:read") and the recordings (scope "audio:read"), each from the role
"Bearbeiten" on (api-konzept.md E6). Never the persons of an interviewer link, never contact data."""
import io

from flask import jsonify, send_file

from app import api_queries
from app.api import base as api
from app.api.base import bp
from app.extensions import db
from app.api.registry import PAGING, SURVEY_ID, Param, doc

RID = Param("rid", "path", "integer", "Nummer des Interviews", "number of the interview", required=True)
PID = Param("pid", "path", "integer", "Nummer der Auswertung", "number of the analysis", required=True)


def _send_back(response):
    """The answer of a route of this module: the token's last use and the request counted against its limits
    (api.base._guard) are stored with it, at the end of the request's transaction."""
    db.session.commit()
    return response


def _interview(survey_id, rid):
    found = api.survey(survey_id)
    row = api_queries.interview(found, rid)
    if row is None:
        raise api.Problem(404, "")
    return found, row


@bp.get("/surveys/<sid:survey_id>/interviews")
@doc("interviews", "interviews:read", "Die Interviews eines Leitfadens, seitenweise: Nummer, Kürzel, Art, Stand, Zeiten, "
     "Stand des Transkripts, Zahl der Aufnahmeteile", "The interviews of a guide, page by page: number, label, mode, "
     "state, times, state of the transcript, number of recorded parts", (SURVEY_ID, *PAGING), paged=True)
def interviews(survey_id):
    every = api_queries.interviews(api.survey(survey_id))
    position, size = api.cursor(), api.limit()
    return _send_back(api.page(every[position:position + size], position + size, position + size < len(every)))


@bp.get("/surveys/<sid:survey_id>/interviews/<int:rid>/transcript")
@doc("interviews", "interviews:read", "Das Transkript eines Interviews als JSON: Text und Redebeiträge",
     "The transcript of an interview as JSON: text and turns", (SURVEY_ID, RID))
def transcript(survey_id, rid):
    found, row = _interview(survey_id, rid)
    return _send_back(jsonify(api_queries.transcript(found, row)))


@bp.get("/surveys/<sid:survey_id>/interviews/<int:rid>/transcript.txt")
@doc("interviews", "interviews:read", "Das Transkript als Text", "The transcript as plain text", (SURVEY_ID, RID),
     media=("text/plain",))
def transcript_txt(survey_id, rid):
    from app.interview import transcribe as interview_transcribe

    found, row = _interview(survey_id, rid)
    text = interview_transcribe.state(row).get("text")
    if not text:
        raise api.Problem(404, "")
    label = (row.interview or {}).get("label", str(row.id))
    return _send_back(api.file(text.replace("\n", "\r\n").encode("utf-8"), "text/plain; charset=utf-8",
                    f"{found.code}-{label}-transkript.txt"))


@bp.get("/surveys/<sid:survey_id>/interviews/<int:rid>/transcript.docx")
@doc("interviews", "interviews:read", "Das Transkript als Word-Datei mit Kopf und Zeilennummern",
     "The transcript as Word file with head and line numbers", (SURVEY_ID, RID),
     media=("application/vnd.openxmlformats-officedocument.wordprocessingml.document",))
def transcript_docx(survey_id, rid):
    from app import transcript_export

    found, row = _interview(survey_id, rid)
    if not transcript_export.has_text(row):
        raise api.Problem(404, "")
    build, mimetype = transcript_export.FORMATS["docx"]
    return _send_back(api.file(build(found, row), mimetype, transcript_export.file_name(found, row, "docx")))


@bp.get("/surveys/<sid:survey_id>/interviews/<int:rid>/audio")
@doc("interviews", "audio:read", "Die Teile der Tonaufnahme eines Interviews: Nummer, Art, Größe",
     "The parts of the recording of an interview: number, type, size", (SURVEY_ID, RID))
def audio(survey_id, rid):
    from app.interview import audio as interview_audio

    found, row = _interview(survey_id, rid)
    return _send_back(jsonify({"items": [{"part": p.get("part"), "mime": p.get("mime"), "bytes": p.get("bytes")}
                              for p in interview_audio.parts(row)]}))


@bp.get("/surveys/<sid:survey_id>/interviews/<int:rid>/audio/<int:part>")
@doc("interviews", "audio:read", "Ein Teil der Tonaufnahme als Datei", "One part of the recording as a file",
     (SURVEY_ID, RID, Param("part", "path", "integer", "Nummer des Teils", "number of the part", required=True)),
     media=("audio/webm", "audio/mp4", "audio/mpeg", "audio/wav", "audio/ogg"))
def audio_part(survey_id, rid, part):
    from app.interview import audio as interview_audio

    found, row = _interview(survey_id, rid)
    full, info = interview_audio.path(found, row, part)
    if full is None:
        raise api.Problem(404, "")
    label = (row.interview or {}).get("label", str(row.id))
    name = f"{found.code}-{label}-teil-{part}.{interview_audio.MIMES.get(info['mime'], 'webm')}"
    return _send_back(send_file(full, mimetype=info["mime"], as_attachment=True, download_name=name, conditional=True))


@bp.get("/surveys/<sid:survey_id>/codings")
@doc("interviews", "interviews:read", "Die Auswertungen „Interviews kodieren“ eines Leitfadens",
     "The analyses “Coding interviews” of a guide", (SURVEY_ID,))
def codings(survey_id):
    return _send_back(jsonify({"items": api_queries.codings(api.survey(survey_id))}))


def _project(survey_id, pid):
    found = api.survey(survey_id)
    project = api_queries.coding_project(found, pid)
    if project is None:
        raise api.Problem(404, "")
    return found, project


@bp.get("/surveys/<sid:survey_id>/codings/<int:pid>")
@doc("interviews", "interviews:read", "Kategoriensystem und kodierte Stellen einer Auswertung als JSON",
     "Category system and coded passages of an analysis as JSON", (SURVEY_ID, PID))
def coding(survey_id, pid):
    from app.transcript_coding import export as coding_export

    found, project = _project(survey_id, pid)
    return _send_back(jsonify(coding_export.as_json(project, found, api_queries.team(api.token_user()))))


@bp.get("/surveys/<sid:survey_id>/codings/<int:pid>.qdpx")
@doc("interviews", "interviews:read", "Die Auswertung als REFI-QDA-Projekt (.qdpx)", "The analysis as REFI-QDA project "
     "(.qdpx)", (SURVEY_ID, PID), media=("application/zip",))
def coding_qdpx(survey_id, pid):
    from app.transcript_coding import export as coding_export

    found, project = _project(survey_id, pid)
    return _send_back(send_file(io.BytesIO(coding_export.build_qdpx(project, found, api_queries.team(api.token_user()))),
                     as_attachment=True, mimetype="application/zip", download_name=f"kodieren-{found.code}-{project.id}.qdpx"))


@bp.get("/surveys/<sid:survey_id>/codings/<int:pid>.qdc")
@doc("interviews", "interviews:read", "Das Kategoriensystem als REFI-QDA-Codebuch (.qdc)", "The category system as "
     "REFI-QDA codebook (.qdc)", (SURVEY_ID, PID), media=("application/xml",))
def coding_qdc(survey_id, pid):
    from app.transcript_coding import export as coding_export

    found, project = _project(survey_id, pid)
    return _send_back(api.file(coding_export.build_qdc(project, api_queries.team(api.token_user())), "application/xml",
                    f"kategoriensystem-{found.code}-{project.id}.qdc"))
