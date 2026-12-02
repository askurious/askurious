"""Writing with the scope "drafts:write" (api-konzept.md E9): a survey file or interview guide read in as a new draft,
the translations of a draft, a transcript or a recording of an interview, each through the same functions as the
buttons (app/api_writes.py). Never fieldwork, deleting, the consent or the people involved. Reading the translations
needs "surveys:read"."""
from flask import current_app, g, jsonify, request

from app import api_writes
from app.api import base as api
from app.api.base import bp
from app.api.registry import SURVEY_ID, Param, doc
from app.extensions import db
from app.lang import de_en

LANG = Param("lang", "path", "string", "Sprachcode der Übersetzung, z. B. en", "language code of the translation, "
             "e.g. en", required=True)
RID = Param("rid", "path", "integer", "Nummer des Interviews", "number of the interview", required=True)


def _send_back(response, status=200):
    """The answer of a route of this module, stored with the request's transaction (as the other parts of app/api)."""
    db.session.commit()
    return response, status


@bp.post("/surveys")
@doc("surveys", "drafts:write", "Eine Befragungsdatei (JSON) oder eine ZIP-Datei mit Befragungsdateien als neue Entwürfe "
     "einlesen, wie „Befragung aus Datei“; auch Interviewleitfäden. Braucht das Recht, Befragungen anzulegen, und ein "
     "Token ohne Beschränkung auf einzelne Befragungen", "Read in a survey file (JSON) or a ZIP of survey files as new "
     "drafts, as “Survey from file”; interview guides too. Needs the right to create surveys and a token not limited to "
     "single surveys", (Param("title", "query", "string", "ein anderer Titel (nur bei einer Befragung)",
                              "another title (only for one survey)"),),
     survey=False, methods=("POST",), body=("application/json", "application/zip"))
def create_survey():
    from app import transfer

    if g.api_token.surveys is not None:
        raise api.Problem(403, de_en("Ein Token mit einer Liste von Befragungen legt keine neuen an.",
                                         "A token with a list of surveys creates no new ones."))
    if (request.content_length or 0) > current_app.config["IMPORT_MAX_BYTES"]:
        raise api.Problem(413, de_en("Die Datei ist zu groß.", "The file is too large."))
    try:
        made = api_writes.read_in(request.get_data(cache=False), api.token_user(),
                                  request.args.get("title", "").strip()[:300])
    except transfer.Refused as e:
        raise api.Problem(422, str(e))
    from app.api_queries import summary

    return _send_back(jsonify({"items": [{**summary(s, api.token_user()), "notes": notes} for s, notes in made]}), 201)


@bp.get("/surveys/<sid:survey_id>/translations/<lang>")
@doc("surveys", "surveys:read", "Die Texte einer Übersetzung: je Text Quelle, Übersetzung und Stand",
     "The texts of a translation: per text source, translation and state", (SURVEY_ID, LANG))
def translations(survey_id, lang):
    from app import translations as translations_mod

    found = api.survey(survey_id)
    if lang == found.default_language or lang not in (found.languages or []):
        raise api.Problem(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                         "This survey has no translation into “{l}”.", l=lang))
    return _send_back(jsonify({"language": lang, "items": translations_mod.listing(found, lang)}))


@bp.put("/surveys/<sid:survey_id>/translations/<lang>")
@doc("surveys", "drafts:write", "Übersetzungen eines Entwurfs schreiben: {\"items\": [{\"unit\", \"path\", \"text\"}]} "
     "(unit und path wie beim Lesen); ein leerer Text löscht die Übersetzung", "Write translations of a draft: "
     "{\"items\": [{\"unit\", \"path\", \"text\"}]} (unit and path as when reading); an empty text removes the "
     "translation", (SURVEY_ID, LANG), methods=("PUT",), body="application/json")
def translations_write(survey_id, lang):
    from app import translations as translations_mod

    found = api.survey(survey_id)
    if not api_writes.is_draft(found):
        raise api.Problem(409, de_en("Übersetzungen schreibt die Schnittstelle nur in Entwürfe.",
                                         "The interface writes translations into drafts only."))
    if lang == found.default_language or lang not in (found.languages or []):
        raise api.Problem(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                         "This survey has no translation into “{l}”.", l=lang))
    entries = api.json_items(("unit", "path", "text"))
    results = translations_mod.save_texts(found, lang, entries, api.token_user())
    return _send_back(jsonify({"items": [{"unit": k, "path": p, "state": s if s in ("ok", "missing") else "refused",
                                     **({"detail": s} if s not in ("ok", "missing") else {})}
                                    for k, p, s in results]}))


@bp.post("/surveys/<sid:survey_id>/interviews/<int:rid>/transcript")
@doc("interviews", "drafts:write", "Ein Transkript (Text, Word oder Untertitel, als Formularfeld „file“) ersetzt den Text "
     "des Interviews, wie „Transkript hochladen“", "A transcript (text, Word or subtitles, as form field “file”) replaces "
     "the text of the interview, as “Upload transcript”", (SURVEY_ID, RID), methods=("POST",), body="multipart/form-data")
def transcript_upload(survey_id, rid):
    from app.interview import transcribe as interview_transcribe

    found, row = api.interview(survey_id, rid)
    f = request.files.get("file")
    try:
        text = interview_transcribe.read_upload(f.filename if f else "",
                                                f.read(interview_transcribe.UPLOAD_MAX + 1) if f else b"")
    except ValueError as e:
        raise api.Problem(422, str(e))
    if not text.strip():
        raise api.Problem(422, de_en("Die Datei enthält keinen Text.", "The file contains no text."))
    lost = interview_transcribe.take_upload(found, row, f.filename, text)
    return _send_back(jsonify({"id": row.id, "transcript": "done", "passages_lost": lost}), 201)


@bp.post("/surveys/<sid:survey_id>/interviews/<int:rid>/audio")
@doc("interviews", "drafts:write", "Ein Stück einer Tonaufnahme hochladen (Rumpf: die Bytes, höchstens 4 MB je Stück, "
     "Content-Type audio/…); ein neuer Teil beginnt mit seq=0, die Antwort nennt das nächste seq. consent=all bestätigt, "
     "dass alle Sprechenden der Aufnahme und ihrer Übertragung zugestimmt haben", "Upload a piece of a recording (body: "
     "the bytes, at most 4 MB per piece, Content-Type audio/…); a new part starts with seq=0, the answer names the next "
     "seq. consent=all confirms that everybody who speaks agreed to the recording and its transfer",
     (SURVEY_ID, RID, Param("part", "query", "integer", "Nummer des Teils", "number of the part", required=True),
      Param("seq", "query", "integer", "Nummer des Stücks im Teil, ab 0", "number of the piece in the part, from 0",
            required=True),
      Param("size", "query", "integer", "Größe der ganzen Datei in Bytes", "size of the whole file in bytes"),
      Param("origin", "query", "string", "Herkunft der Aufnahme", "origin of the recording",
            enum=("zoom", "zoom_cloud", "teams", "webex", "bbb", "phone", "other")),
      Param("speaker", "query", "string", "nur eine Seite spricht", "only one side speaks", enum=("I", "B")),
      Param("consent", "query", "string", "Einwilligung aller Sprechenden", "consent of everybody who speaks",
            required=True, enum=("all",))),
     methods=("POST",), body="audio/*")
def audio_upload(survey_id, rid):
    from app.interview import audio as interview_audio
    from app.interview import audio_web as interview_audio_web

    found, row = api.interview(survey_id, rid)
    if request.args.get("consent") != "all":
        raise api.Problem(403, de_en("Bitte mit consent=all bestätigen, dass alle Sprechenden der Aufnahme und ihrer "
                                         "Übertragung zugestimmt haben (§ 201 StGB).", "Please confirm with consent=all "
                                         "that everybody who speaks agreed to the recording and its transfer."))
    meta = {"source": "upload", "origin": request.args.get("origin") if request.args.get("origin") in interview_audio.ORIGINS
            else "other", "speaker": request.args.get("speaker") if request.args.get("speaker") in interview_audio.SPEAKERS else ""}
    size = request.args.get("size", type=int)
    if size and 0 < size <= interview_audio.MAX_TOTAL:
        meta["size"] = size
    part, seq = request.args.get("part", type=int) or 0, request.args.get("seq", type=int) or 0
    mime = (request.content_type or "").split(";")[0].strip().lower()
    data = request.get_data(cache=False)

    def work():
        interview_audio.note_upload_consent(row)
        return interview_audio_web.append(found, row, part, seq, mime, data, 0, "", meta)

    return jsonify({"part": part, "next": interview_audio.retried(work)}), 201
