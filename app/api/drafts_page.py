"""Writing (api-konzept.md E9): a survey file or interview guide read in as a new draft (scope "surveys:create"), the
translations of a draft ("surveys:write"), a transcript ("interviews:write") or a recording of an interview
("audio:write"), each through the same functions as the buttons (app/api_writes.py); a token with the name of before
"drafts:write" holds all four (api_tokens.ALIASES). Never fieldwork, deleting, the consent or the people involved.
Reading the translations needs "surveys:read"."""
import io

from flask import current_app, g, jsonify, request, send_file

from app import api_writes, translation_files
from app.api import base as api
from app.api.base import bp
from app.api.registry import SURVEY_ID, Mcp, Param, doc
from app.extensions import db
from app.interview import texts as interview_texts
from app.interview import transcribe as interview_transcribe
from app.lang import de_en
from app.surveys import LANGUAGE_NAMES
from app.transcript_coding import base as transcript_coding
from app.transcript_coding import qdc_import as transcript_coding_qdc

LANG = Param("lang", "path", "string", "Sprachcode der Übersetzung, z. B. en", "language code of the translation, "
             "e.g. en", required=True)
FORMAT = Param("format", "query", "string", "json (Standard) oder eine Datei wie „Exportieren“ im Reiter Übersetzung: "
               "xlsx (Excel) oder xliff (XLIFF 1.2); eine Datei braucht die Rolle Bearbeiten", "json (default) or a file "
               "like “Export” on the tab Translation: xlsx (Excel) or xliff (XLIFF 1.2); a file needs the role Edit",
               enum=("json", "xlsx", "xliff"))
TEXTS = Param("scope", "query", "string", "nur bei einer Datei: open (Standard) nur Offenes, all alle Texte",
              "with a file only: open (default) only what is open, all every text", enum=("open", "all"))
DRY_RUN = Param("dry_run", "query", "integer", "nur bei einer Datei: 1 zeigt, was sie ändern würde, und speichert nichts",
                "with a file only: 1 shows what it would change and stores nothing", enum=(0, 1))
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLIFF = "application/x-xliff+xml"
FILE_TYPES = {XLSX: "api.xlsx", XLIFF: "api.xlf", "application/xliff+xml": "api.xlf"}  # media type -> a file name
RID = Param("rid", "path", "integer", "Nummer des Interviews", "number of the interview", required=True)


def _send_back(response, status=200):
    """The answer of a route of this module, stored with the request's transaction (as the other parts of app/api)."""
    db.session.commit()
    return response, status


@bp.post("/surveys")
@doc("surveys", "surveys:create", "Eine Befragungsdatei (JSON) oder eine ZIP-Datei mit Befragungsdateien als neue Entwürfe "
     "einlesen, wie „Befragung aus Datei“; auch Interviewleitfäden und Fragebögen anderer Programme als .lss, .qsf "
     "oder .xml, die übersetzt werden (was sich nicht genau übernehmen ließ, steht in „notes“ und als "
     "Kommentar am Element). Braucht das Recht, Befragungen anzulegen, und ein Token ohne Beschränkung auf einzelne "
     "Befragungen", "Read in a survey file (JSON) or a ZIP of survey files as new drafts, as “Survey from file”; "
     "interview guides too, and questionnaires of other programs as .lss, .qsf or .xml, which "
     "are translated (what could not be taken over exactly is in “notes” and a comment on the element). Needs the right "
     "to create surveys and a token not limited to single surveys",
     (Param("title", "query", "string", "ein anderer Titel (nur bei einer Befragung)",
            "another title (only for one survey)"),),
     survey=False, methods=("POST",), body=("application/json", "application/zip", "application/xml"))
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
@doc("surveys", "surveys:read", "Die Texte einer Übersetzung: je Text Quelle, Übersetzung und Stand; mit format=xlsx "
     "oder xliff als Datei für Übersetzerinnen, Übersetzer und Übersetzungsprogramme",
     "The texts of a translation: per text source, translation and state; with format=xlsx or xliff as a file for "
     "translators and translation programs", (SURVEY_ID, LANG, FORMAT, TEXTS),
     media=("application/json", XLSX, XLIFF), mcp=Mcp("get_translation", "Übersetzung lesen", "Read translation"))
def translations(survey_id, lang):
    from app import api_queries

    kind = request.args.get("format", "json")
    if kind in ("xlsx", "xliff"):
        return _translation_file(survey_id, lang, kind)
    found = api.survey(survey_id)
    try:
        items = api_queries.translation(found, lang)
    except LookupError:
        raise api.Problem(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                     "This survey has no translation into “{l}”.", l=lang)) from None
    return _send_back(jsonify({"language": lang, "items": items}))


@bp.put("/surveys/<sid:survey_id>/translations/<lang>")
@doc("surveys", "surveys:write", "Übersetzungen eines Entwurfs schreiben: {\"items\": [{\"unit\", \"path\", \"text\"}]} "
     "(unit und path wie beim Lesen); ein leerer Text löscht die Übersetzung. Oder eine Datei aus format=xlsx/xliff "
     "zurück (Content-Type der Datei), wie „Einlesen“: eine leere Zelle ändert nichts, die Antwort nennt je Zeile, was "
     "geschieht; mit dry_run=1 nur das, auch bei laufenden Befragungen", "Write translations of a draft: "
     "{\"items\": [{\"unit\", \"path\", \"text\"}]} (unit and path as when reading); an empty text removes the "
     "translation. Or a file of format=xlsx/xliff back (with the file's Content-Type), as “Read in”: an empty cell "
     "changes nothing, the answer names per row what happens; with dry_run=1 only that, also for running surveys",
     (SURVEY_ID, LANG, DRY_RUN), methods=("PUT",), body=("application/json", XLSX, XLIFF),
     mcp=Mcp("set_translation", "Übersetzung schreiben", "Write translation"))
def translations_write(survey_id, lang):
    if request.mimetype in FILE_TYPES:
        return _translation_file_back(survey_id, lang)
    found = api.survey(survey_id)
    entries = api.json_items(("unit", "path", "text"))
    try:
        items = api_writes.write_translations(found, lang, entries, api.token_user())
    except api_writes.Refused as e:
        raise api.Problem(e.status, e.detail) from None
    return _send_back(jsonify({"items": items}))


def _translation_file(survey_id, lang, kind):
    """The texts of `lang` as a file, as "Exportieren" makes it (role "Bearbeiten", E11 of the concept)."""
    found = api.survey(survey_id, "editor")
    if lang == found.default_language or lang not in (found.languages or []):
        raise api.Problem(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                     "This survey has no translation into “{l}”.", l=lang))
    scope = "all" if request.args.get("scope") == "all" else "open"
    data, name = translation_files.EXPORTS[kind](found, lang, scope, LANGUAGE_NAMES)
    return _send_back(send_file(io.BytesIO(data), mimetype=XLIFF if kind == "xliff" else XLSX, as_attachment=True,
                                download_name=name))


def _translation_file_back(survey_id, lang):
    """A file of "Exportieren" back, read as on the tab "Übersetzung" (translation_files): what it would change, row
    by row, and without dry_run also taken, into drafts only, as one undo step. Here and not in app/api_writes.py,
    which the tools of the agents import: translation_files would join the largest import cycle there."""
    found = api.survey(survey_id)
    dry_run = request.args.get("dry_run") in ("1", "true")
    if lang == found.default_language or lang not in (found.languages or []):
        raise api.Problem(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                     "This survey has no translation into “{l}”.", l=lang))
    if not dry_run and not api_writes.is_draft(found):
        raise api.Problem(409, de_en("Übersetzungen schreibt die Schnittstelle nur in Entwürfe; mit dry_run=1 zeigt "
                                     "sie, was die Datei ändern würde.", "The interface writes translations into drafts "
                                     "only; with dry_run=1 it shows what the file would change."))
    if (request.content_length or 0) > translation_files.MAX_FILE:
        raise api.Problem(413, de_en("Die Datei ist zu groß.", "The file is too large."))
    user = api.token_user()
    try:
        rows = translation_files.read_file(request.get_data(cache=False), FILE_TYPES[request.mimetype], found, lang)
    except translation_files.Refused as e:
        raise api.Problem(422, str(e)) from None
    plan = translation_files.plan(found, lang, rows, user)
    taken = 0 if dry_run else translation_files.apply(found, lang, rows, user, "API", LANGUAGE_NAMES)
    return _send_back(jsonify({
        "dry_run": dry_run, "counts": plan.counts, "taken": taken,
        "items": [{"row": x.line, "place": x.where, "outcome": x.outcome, "to_check": x.stale, "text": x.text,
                   **({"reason": x.reason} if x.reason else {}), **({"hints": x.hints} if x.hints else {})}
                  for x in plan.lines if x.outcome != "same"]}))


@bp.post("/surveys/<sid:survey_id>/interviews/<int:rid>/transcript")
@doc("interviews", "interviews:write", "Ein Transkript (Text, Word oder Untertitel, als Formularfeld „file“) ersetzt den Text "
     "des Interviews, wie „Transkript hochladen“", "A transcript (text, Word or subtitles, as form field “file”) replaces "
     "the text of the interview, as “Upload transcript”", (SURVEY_ID, RID), methods=("POST",), body="multipart/form-data")
def transcript_upload(survey_id, rid):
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


@bp.post("/surveys/<sid:survey_id>/interviews/texts")
@doc("interviews", "interviews:write", "Einen Text aus einem früheren Projekt hochladen (PDF mit Text, Word, Text oder "
     "Untertitel, als Formularfeld „file“), wie „Texte hochladen“: ein neues Interview mit geprüftem Transkript, die "
     "Kennung aus dem Dateinamen. basis=confirmed bestätigt, dass eine Rechtsgrundlage vorliegt und der Text "
     "pseudonymisiert ist", "Upload a text from an earlier project (PDF with text, Word, plain text or subtitles, as "
     "form field “file”), as “Upload texts”: a new interview with a checked transcript, its identifier from the file "
     "name. basis=confirmed confirms that there is a legal basis and that the text is pseudonymised",
     (SURVEY_ID, Param("basis", "query", "string", "Rechtsgrundlage und Pseudonymisierung bestätigt",
                       "legal basis and pseudonymisation confirmed", required=True, enum=("confirmed",))),
     methods=("POST",), body="multipart/form-data")
def text_upload(survey_id):
    found = api.survey(survey_id)
    if found.interview is None:
        raise api.Problem(404, de_en("Kein Interviewleitfaden.", "Not an interview guide."))
    if request.args.get("basis") != "confirmed":
        raise api.Problem(403, de_en("Bitte mit basis=confirmed bestätigen, dass eine Rechtsgrundlage vorliegt und der "
                                     "Text pseudonymisiert ist.", "Please confirm with basis=confirmed that there is a "
                                     "legal basis and that the text is pseudonymised."))
    f = request.files.get("file")
    added, refused = interview_texts.add(found, api.token_user(),
                                         [(f.filename or "", f.read(interview_transcribe.UPLOAD_MAX + 1))] if f else [],
                                         True)
    if refused:
        raise api.Problem(422, refused[0][1])
    db.session.commit()
    interview_transcribe.transcript_ready(found.id)  # after the commit: a program told may fetch it at once
    return _send_back(jsonify({"id": added[0].id, "label": (added[0].interview or {}).get("label"),
                               "transcript": "done"}), 201)


CODING_NAME = Param("name", "query", "string", "Name der Auswertung", "name of the analysis", required=True)
CODING_QUESTION = Param("question", "query", "string", "Forschungsfrage", "research question")


@bp.post("/surveys/<sid:survey_id>/codings")
@doc("interviews", "interviews:write", "Eine neue Auswertung „Interviews kodieren“ anlegen, wie „Neue Auswertung“: "
     "start=guide mit den Themenblöcken des Leitfadens als Hauptkategorien, start=empty leer", "Create a new analysis "
     "“Coding interviews”, as “New analysis”: start=guide with the topic blocks of the guide as main categories, "
     "start=empty empty", (SURVEY_ID, CODING_NAME, CODING_QUESTION,
                           Param("start", "query", "string", "womit sie beginnt", "what it starts with",
                                 enum=("guide", "empty"))), methods=("POST",))
def coding_create(survey_id):
    found = api.survey(survey_id)
    if found.interview is None:
        raise api.Problem(404, de_en("Kein Interviewleitfaden.", "Not an interview guide."))
    start = "empty" if request.args.get("start") == "empty" else "guide"
    project, problem = transcript_coding.create_project(found, request.args.get("name", ""),
                                                        request.args.get("question", ""), start, by=api.token_user())
    return _coding_made(project, problem)


@bp.post("/surveys/<sid:survey_id>/codings/qdc")
@doc("interviews", "interviews:write", "Eine neue Auswertung mit dem Kategoriensystem einer REFI-QDA-Datei (.qdc, als "
     "Formularfeld „file“) anlegen, etwa aus MAXQDA, ATLAS.ti oder NVivo", "Create a new analysis with the category "
     "system of a REFI-QDA file (.qdc, as form field “file”), e.g. from MAXQDA, ATLAS.ti or NVivo",
     (SURVEY_ID, CODING_NAME, CODING_QUESTION), methods=("POST",), body="multipart/form-data")
def coding_create_qdc(survey_id):
    found = api.survey(survey_id)
    if found.interview is None:
        raise api.Problem(404, de_en("Kein Interviewleitfaden.", "Not an interview guide."))
    f = request.files.get("file")
    project, problem = transcript_coding_qdc.create_from(found, request.args.get("name", ""),
                                                        request.args.get("question", ""),
                                                        f.read(transcript_coding_qdc.MAX_BYTES + 1) if f else b"",
                                                        api.token_user())
    return _coding_made(project, problem)


def _coding_made(project, problem):
    """The answer to a new analysis: its number and name, or the reason it was not made."""
    if problem:
        db.session.rollback()
        raise api.Problem(422, problem)
    return _send_back(jsonify({"id": project.id, "name": project.name,
                               "categories": len(transcript_coding.live(project))}), 201)


@bp.post("/surveys/<sid:survey_id>/interviews/<int:rid>/audio")
@doc("interviews", "audio:write", "Ein Stück einer Tonaufnahme hochladen (Rumpf: die Bytes, höchstens 4 MB je Stück, "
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

