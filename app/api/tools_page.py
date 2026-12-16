"""The tools of the MCP endpoint and the requests of /api/v1 as one list (Ralf 2026-12-12: "Es sollte keinen
Unterschied in den Fähigkeiten zwischen REST und MCP geben"). Both ways run the same function with the same checks:

  a tool as a request   every tool of app/agent_tools.py with `rest=(method, path)` is a route here: one entry gives
                        the tool, the route and its registry entry (OpenAPI, handbook). The arguments of the path and
                        the JSON body (GET: the query) together are the tool's arguments. Only the rule on the wording
                        of licensed instruments holds for MCP alone (Agent.door).
  a request as a tool   every request of the registry that no tool answers yet becomes a tool (install, from
                        app/factory/pages.py once every part of the interface is loaded): the tool runs the request's
                        own view in an inner request of this process, for the token of the agent, so that the view's
                        checks (the token's scope and list of surveys, the role) are the ones of /api/v1. A file
                        comes back as an embedded resource of the result (MCP "resource" content); one too large for a
                        message (MOST_BYTES) as a link the token fetches once (app/tool_downloads.py).

tests/platform/test_mcp_registry.py refuses a request without its tool and a tool without its request."""
import base64
import csv
import io
import re
import zipfile
from datetime import datetime, timezone
from io import BytesIO

from flask import current_app, g, has_request_context, jsonify, request, url_for
from werkzeug.exceptions import HTTPException

from app import (
    agent_tools,
    agent_tools_more,  # noqa: F401  its tools, before their requests are made below
    agent_tools_plan,  # noqa: F401  the tools of the study plan, likewise
    ai_access,
    ai_privacy,
    api_queries,
    api_tokens,
    coding,
    edit_guard,
    experimental,
    export,
    external,
    geoip,
    paradata,
    report_jobs,
    seal,
    tool_downloads,
    webservice,
)
from app.api import base as api
from app.api.base import bp
from app.api.registry import DOCS, SURVEY_ID, Doc, Mcp, Param
from app.extensions import db
from app.interview import data as interview_data
from app.lang import de_en
from app.models import ApiToken, Response, Survey
from app.transcript_coding import ai as coding_ai_t
from app.transcript_coding import base as transcript_coding
from app.transcript_coding import export as coding_export

# --- a tool as a request -----------------------------------------------------------------------------------------------

PATH_NAMES = {  # the parts of a path besides the survey
    "block_id": ("Nummer des Blocks (Themenblocks)", "number of the block (topic block)"),
    "item_id": ("Nummer des Elements (der Frage)", "number of the element (question)"),
    "node_id": ("Kennung des Ablaufelements", "id of the flow element"),
    "asset_id": ("Nummer des Bildes", "number of the image"),
    "construct_key": ("Schlüssel des Konstrukts", "key of the construct"),
    "key": ("Schlüssel der Spalte mit offenen Antworten", "key of the column of open answers"),
    "project_id": ("Nummer der Auswertung", "number of the analysis"),
    "comment_id": ("Nummer des Kommentars", "number of the comment"),
    "quota_id": ("Nummer der Quote", "number of the quota"),
    "webhook_id": ("Nummer des Webhooks", "number of the webhook"),
    "hid": ("Kennung der Hypothese im Studienplan", "id of the hypothesis in the research plan"),
    "dashboard_id": ("Nummer des Dashboards", "number of the dashboard"),
}


DRY_RUN = Param("dry_run", "query", "boolean", "true: die Änderung nur probieren – dieselben Prüfungen und dieselbe "
                "Funktion, danach wird alles zurückgerollt (kein Rückgängig-Schritt, nichts gestartet); die Antwort "
                "zeigt, was die Änderung ergäbe, und unter „changes“ die geänderten Stellen des Fragebogens",
                "true: only try the change – the same checks and the same function, then everything is rolled back (no "
                "undo step, nothing started); the answer shows what the change would give and, under “changes”, the "
                "places of the questionnaire that would change")


IF_MATCH = Param("If-Match", "header", "string", "die Version, auf der die Änderung aufbaut (ETag eines Lesens oder der "
                 "letzten Änderung); hat sich das Genannte inzwischen geändert, ändert sich nichts und die Antwort ist "
                 "412 mit der aktuellen Version", "the version the change builds on (ETag of a read or of the last "
                 "change); if what it names changed in the meantime, nothing changes and the answer is 412 with the "
                 "current version")


IDEMPOTENCY_KEY = Param("Idempotency-Key", "header", "string", "ein selbst gewählter Schlüssel für genau diese Änderung "
                        "(etwa eine UUID): derselbe Schlüssel mit denselben Angaben innerhalb von 24 Stunden gibt die "
                        "erste Antwort noch einmal („replayed“: true), ohne erneut zu ändern; mit anderen Angaben 422",
                        "a key of your choice for this one change (e.g. a UUID): the same key with the same arguments "
                        "within 24 hours gives the first answer again (“replayed”: true) without changing anything "
                        "again; with other arguments 422")


def _query_params(found, names):
    """The arguments of a reading tool besides those of the path, as parameters of the query."""
    out = []
    for name, spec in found.schema["properties"].items():
        if name in names:
            continue
        kind = spec.get("type") if spec.get("type") in ("integer", "boolean", "number") else "string"
        text = spec.get("description", name)
        out.append(Param(name, "query", kind, text, text, required=name in found.schema.get("required", []),
                         enum=tuple(spec.get("enum", ())), many=spec.get("type") == "array"))
    return tuple(out)


def _tool_doc(found, endpoint):
    """The registry entry of the request of a tool."""
    method, path = found.rest
    names = re.findall(r"<(?:\w+:)?(\w+)>", path)
    params = tuple(SURVEY_ID if n == "survey_id" else
                   Param(n, "path", "integer" if f"<int:{n}>" in path else "string", *PATH_NAMES[n], required=True)
                   for n in names)
    de, en = found.titles()
    tag = "interviews" if found.scope == "texts:ai" else "surveys"
    if method == "GET":
        return Doc(endpoint, tag, found.scope, de, en, params + _query_params(found, names),
                   survey="survey_id" in names, extra={"description": found.description}, mcp=Mcp(found.name, de, en))
    props = {k: v for k, v in found.schema["properties"].items() if k not in names}
    body = {"type": "object", "properties": props, "additionalProperties": False,
            **({"required": [k for k in found.schema.get("required", []) if k in props]} if props else {})}
    made = method == "POST" and (found.name.startswith("add_") or found.name in ("insert_construct", "create_survey"))
    if "dry_run" in found.schema["properties"]:  # API concept E6: also as ?dry_run=true (a DELETE has no body)
        params += (DRY_RUN,)
    if "if_version" in found.schema["properties"]:  # API concept E3: the version as the header If-Match
        params += (IF_MATCH,)
    if "idempotency_key" in found.schema["properties"]:  # API concept E4: a repeated call answers once
        params += (IDEMPOTENCY_KEY,)
    return Doc(endpoint, tag, found.scope, de, en, params, survey="survey_id" in names, methods=(method,),
               body="application/json" if props else None, extra={"description": found.description},
               mcp=Mcp(found.name, de, en), body_schema=body if props else None, status="201" if made else "200")


def _from_query(found, names):
    """The arguments of a reading tool from the query, in the types of its schema."""
    out = {}
    for name in request.args:
        spec = found.schema["properties"].get(name)
        if name in names or spec is None:
            out[name] = request.args.get(name)  # the tool names what it does not know
            continue
        kind, value = spec.get("type"), request.args.get(name)
        if kind == "array":
            out[name] = request.args.getlist(name)
            if (spec.get("items") or {}).get("type") == "integer":
                if not all(re.fullmatch(r"-?\d{1,15}", v) for v in out[name]):
                    raise api.Problem(400, de_en("„{name}“ muss ganze Zahlen nennen.", "“{name}” must name whole "
                                                 "numbers.", name=name))
                out[name] = [int(v) for v in out[name]]
        elif kind == "integer":
            if not re.fullmatch(r"-?\d{1,15}", value or ""):
                raise api.Problem(400, de_en("„{name}“ muss eine ganze Zahl sein.", "“{name}” must be a whole number.",
                                             name=name))
            out[name] = int(value)
        elif kind == "number":
            if not re.fullmatch(r"-?\d{1,15}(\.\d{1,15})?", value or ""):
                raise api.Problem(400, de_en("„{name}“ muss eine Zahl sein.", "“{name}” must be a number.", name=name))
            out[name] = float(value)
        elif kind == "boolean":
            out[name] = value in ("1", "true")
        else:
            out[name] = value
    return out


def _arguments(found, path):
    if found.rest[0] == "GET":
        return _from_query(found, path)
    body = request.get_json(silent=True) if request.get_data(cache=True) else {}
    if not isinstance(body, dict):
        raise api.Problem(400, de_en("Der Rumpf muss ein JSON-Objekt sein.", "The body must be a JSON object."))
    if "dry_run" in request.args and "dry_run" in found.schema["properties"]:
        body = {**body, "dry_run": request.args["dry_run"] in ("1", "true")}
    key = request.headers.get("Idempotency-Key")
    if key is not None and "idempotency_key" in found.schema["properties"]:  # API concept E4
        body = {**body, "idempotency_key": key}
    wanted = request.headers.get("If-Match", "").strip()
    if wanted and wanted != "*" and "if_version" in found.schema["properties"]:  # API concept E3
        body = {**body, "if_version": edit_guard.version_plain(wanted)}
    return body


def run_tool(found, path):
    """A request of a tool: its arguments from path and body (or query), the tool run for the token's person."""
    args = _arguments(found, path)
    if set(args) & set(path):
        raise api.Problem(400, de_en("Angaben des Pfads gehören nicht in den Rumpf.",
                                     "What the path names does not belong in the body."))
    if "survey_id" in path:
        api.survey(path["survey_id"], need=found.role if found.role != "viewer" else None)
    row = g.api_token
    agent = agent_tools.Agent(api.token_user(), f"{api_tokens.AGENT_KEY}{row.id}", row.name, surveys=row.surveys,
                              scopes=tuple(row.scopes), door="rest")
    try:
        result = agent_tools.call(agent, found.name, {**args, **path})
    except KeyError:
        raise api.Problem(403, de_en("Dieses Token darf das nicht (eine Liste von Befragungen legt keine neue an, und "
                                     "das Konto braucht das Recht dazu).", "This token may not do this (a token with "
                                     "a list of surveys creates no new one, and the account needs the right to).")) from None
    except agent_tools.VersionConflict as e:  # changed since the version of If-Match: 412 with the current one (E3)
        db.session.rollback()
        raise api.Problem(412, str(e), headers={"ETag": edit_guard.version_etag(e.current)},
                          extra={"version": e.current}) from None
    except agent_tools.ToolError as e:
        db.session.rollback()
        raise api.Problem(422, str(e)) from None
    g.pop("agent_note", None)
    return result


def _answer(result, endpoint):
    picture = result.get("_picture")  # get_image: the picture itself, as the tool shows it to a model
    if picture is not None:
        return current_app.response_class(base64.b64decode(picture["data"]), mimetype=picture["mimeType"])
    made = DOCS[endpoint].status == "201" and not result.get("dry_run")  # a dry run made nothing (E6)
    response = jsonify({k: v for k, v in result.items() if not k.startswith("_")})
    if isinstance(result.get("version"), str):  # the version of what was read or changed, for If-Match (E3)
        response.headers["ETag"] = edit_guard.version_etag(result["version"])
    return response, 201 if made else 200


def _tool_route(found, endpoint):
    """The route of a tool; what it changed is stored with the request's transaction."""
    @bp.route(found.rest[1], endpoint=endpoint.split(".", 1)[1], methods=[found.rest[0]])
    def view(**path):
        result = run_tool(found, path)
        db.session.commit()
        return _answer(result, endpoint)

    return view


for _found in agent_tools.TOOLS.values():
    if _found.rest:
        DOCS[_found.endpoint()] = _tool_doc(_found, _found.endpoint())
        _tool_route(_found, _found.endpoint())


# --- a request as a tool -----------------------------------------------------------------------------------------------

# the name and title of the tool of each request that had none (the names stay: an agent's prompt may name them)
NAMES = {
    "api.me": ("get_token_info", "Token ansehen", "Show the token"),
    "api.survey": ("get_survey_details", "Befragung ansehen", "Show a survey"),
    "api.link": ("get_participation_link", "Teilnahmelink lesen", "Read the participation link"),
    "api.qr": ("get_qr_code", "QR-Code lesen", "Read the QR code"),
    "api.ddi_lifecycle": ("get_ddi_lifecycle", "DDI Lifecycle lesen", "Read DDI Lifecycle"),
    "api.ddi_codebook": ("get_ddi_codebook", "DDI Codebook lesen", "Read DDI Codebook"),
    "api.cdif": ("get_cdif", "CDIF lesen", "Read CDIF"),
    "api.interviews": ("list_interviews", "Interviews auflisten", "List interviews"),
    "api.audio": ("list_audio_parts", "Teile einer Tonaufnahme auflisten", "List the parts of a recording"),
    "api.codings": ("list_codings", "Auswertungen auflisten", "List analyses"),
    "api.monitoring": ("get_monitoring", "Monitoring lesen", "Read monitoring"),
    "api.openapi": ("get_api_description", "Beschreibung der Schnittstelle lesen", "Read the description of the API"),
    "api.create_survey": ("import_survey_file", "Befragungsdatei einlesen", "Read in a survey file"),
    "api.transcript_upload": ("upload_transcript", "Transkript hochladen", "Upload a transcript"),
    "api.audio_upload": ("upload_audio_piece", "Stück einer Tonaufnahme hochladen", "Upload a piece of a recording"),
    "api.text_upload": ("upload_text", "Text hochladen", "Upload a text"),
    "api.coding_create": ("create_coding", "Auswertung anlegen", "Create an analysis"),
    "api.coding_create_qdc": ("create_coding_from_qdc", "Auswertung aus .qdc anlegen", "Create an analysis from a .qdc file"),
}

NAMES["data_access.api_codebook"] = ("get_codebook_csv", "Codebuch als CSV lesen", "Read the codebook as CSV")
NAMES["api.preregistration_file"] = ("get_preregistration_file", "Präregistrierung herunterladen",
                                     "Download a pre-registration")
# the requests whose file a tool gives only as a link fetched once, never in the message itself (concept "Studienplan
# über API und MCP", E8: the ZIP of a pre-registration through REST only)
LINK_ONLY = frozenset({"api.preregistration_file"})

# the requests with data about persons (Ralf 2026-12-12, "Ja, mit Haken Weitergabe"): their tools give the same files,
# but only with the tick texts:ai, only where the participants were told about the transfer to an AI agent (surveys:
# coding.ai_informed; interviews: an analysis that allows AI suggestions, a checked transcript), only real
# participations, without the numbers of a participation and with the texts masked. A recording cannot be masked: it
# goes as it is, under the same conditions (said in the tick, licence.md and the privacy texts).
DATA = {
    "api.data": ("get_data_rows", "Datensatz lesen (geschwärzt)", "Read the data set (masked)"),
    "data_access.api_csv": ("get_data_csv", "Datensatz als CSV lesen (geschwärzt)", "Read the data set as CSV (masked)"),
    "data_access.api_rds": ("get_data_rds", "Datensatz als R-Datei lesen (geschwärzt)",
                            "Read the data set as R file (masked)"),
    "api.data_sav": ("get_data_spss", "Datensatz als SPSS-Datei lesen (geschwärzt)",
                     "Read the data set as SPSS file (masked)"),
    "api.data_dta": ("get_data_stata", "Datensatz als Stata-Datei lesen (geschwärzt)",
                     "Read the data set as Stata file (masked)"),
    "data_access.api_results": ("get_results_tables", "Ergebnistabellen lesen (geschwärzt)",
                                "Read the results tables (masked)"),
    "data_access.api_report": ("get_results_report", "Ergebnisbericht als PDF lesen",
                               "Read the results report as PDF"),
}
TRANSCRIPTS = {
    "api.transcript": ("get_transcript", "Transkript lesen (geschwärzt)", "Read a transcript (masked)"),
    "api.transcript_txt": ("get_transcript_text", "Transkript als Text lesen (geschwärzt)",
                           "Read a transcript as text (masked)"),
    "api.transcript_docx": ("get_transcript_docx", "Transkript als Word-Datei lesen (geschwärzt)",
                            "Read a transcript as Word file (masked)"),
    "api.audio_part": ("get_audio_part", "Teil einer Tonaufnahme lesen (nicht geschwärzt)",
                       "Read a part of a recording (not masked)"),
}
CODINGS = {
    "api.coding": ("get_coding", "Auswertung lesen (geschwärzt)", "Read an analysis (masked)"),
    "api.coding_qdpx": ("get_coding_qdpx", "Auswertung als REFI-QDA-Projekt lesen (geschwärzt)",
                        "Read an analysis as REFI-QDA project (masked)"),
    "api.coding_qdc": ("get_category_system_qdc", "Kategoriensystem als REFI-QDA-Codebuch lesen (geschwärzt)",
                       "Read the category system as REFI-QDA codebook (masked)"),
}
PERSONAL = frozenset({*DATA, *TRANSCRIPTS, *CODINGS})
# what in a row of the data set points to a person: left empty for an AI agent (besides the columns of the element
# types of PERSONAL_TYPES, the URL parameters and those of paradata, IP, seals, external sections and web services)
HIDDEN = {"pid", "assignment_network_starts", "started", "finished", "last_active", "hauptteilnahme", "person"}
PERSONAL_TYPES = {"crosswise", "file_upload", "list_experiment", "geolocation", "map_marker", "personal_code", "postal_code", "voice"}  # crosswise, list_experiment: the half asked directly

# a request with a body: the arguments that carry it (the file as base64; its kind)
BODIES = {
    "api.create_survey": {"content_base64": {"type": "string", "description": "The survey file (JSON) or a ZIP of "
                                             "survey files, or a questionnaire of another program as .lss, .qsf "
                                             "(JSON) or .xml, base64-encoded."},
                          "content_type": {"type": "string",
                                           "enum": ["application/json", "application/zip", "application/xml"]}},
    "api.transcript_upload": {"content_base64": {"type": "string", "description": "The transcript file, base64."},
                              "file_name": {"type": "string", "description": "Its name with extension (.txt, .docx, "
                                            ".srt, .vtt …), which says its format."}},
    "api.text_upload": {"content_base64": {"type": "string", "description": "The text file, base64."},
                        "file_name": {"type": "string", "description": "Its name with extension (.pdf, .docx, .txt, "
                                      ".srt, .vtt), which says its format and gives the identifier."}},
    "api.coding_create_qdc": {"content_base64": {"type": "string", "description": "The REFI-QDA codebook (.qdc), "
                                                 "base64."},
                              "file_name": {"type": "string", "description": "Its name, e.g. categories.qdc."}},
    "api.audio_upload": {"content_base64": {"type": "string", "description": "This piece of the recording, base64, "
                                            "at most 4 MB."},
                         "content_type": {"type": "string", "description": "audio/webm, audio/mp4, audio/mpeg, "
                                          "audio/wav or audio/ogg."}},
}

MOST_BYTES = 8 * 1024 * 1024  # of a file a tool gives back in the answer (MCP sends it base64 in one message)
TEXTS = ("text/", "application/xml", "application/ld+json", "application/json", "image/svg+xml")


def _schema(entry):
    props, required = {}, []
    for p in entry.params:
        if p.where == "header":
            continue
        spec = {"type": "array", "items": {"type": "string"}} if p.many else {"type": p.kind}
        if p.enum and not p.many:
            spec["enum"] = list(p.enum)
        props[p.name] = {**spec, "description": p.en}
        if p.required or p.where == "path":
            required.append(p.name)
    for name, spec in BODIES.get(entry.endpoint, {}).items():
        props[name] = spec
        required.append(name)
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def _output(entry):
    """The outputSchema of the tool of a request: the JSON the request answers, or a file (or a job still running)."""
    if entry.media[0] == "application/json":
        return {"type": "object", "properties": {}, "required": [], "additionalProperties": True}
    return {"type": "object", "required": [], "additionalProperties": False, "properties": {
        "file": {"type": "object", "description": "name, mime and bytes of the file in the resource content"},
        "download": {"type": "object", "description": "a file too large for one message: url to fetch once with GET "
                     "and the same Authorization header, until expires"},
        "job": {"type": "string"}, "retry_after": {"type": "integer"}, "note": {"type": "string"}}}


def _token_of(agent):
    key = str(agent.token_id or "")
    if not key.startswith(api_tokens.AGENT_KEY) or not key[len(api_tokens.AGENT_KEY):].isdigit():
        raise agent_tools.ToolError(de_en("Dieses Werkzeug braucht ein Token eines Programmzugangs.",
                                          "This tool needs a token of the program access."))
    row = db.session.get(ApiToken, int(key[len(api_tokens.AGENT_KEY):]))
    if row is None:
        raise agent_tools.ToolError(de_en("Unbekanntes Token.", "Unknown token."))
    return row


def _inner_request(entry, args):
    """(address, method, body, content type) of the request that answers `args`."""
    body_args = BODIES.get(entry.endpoint, {})
    path = {p.name: args[p.name] for p in entry.params if p.where == "path"}
    query = {p.name: args[p.name] for p in entry.params if p.where == "query" and args.get(p.name) is not None}
    data, kind = None, None
    if body_args:
        try:
            data = base64.b64decode(args["content_base64"], validate=True)
        except (ValueError, TypeError):
            raise agent_tools.ToolError(de_en("„content_base64“ ist kein Base64.", "“content_base64” is no base64.")) from None
        if "file_name" in body_args:  # a form with the field "file", as the upload of a transcript
            data, kind = {"file": (BytesIO(data), str(args["file_name"])[:200])}, "multipart/form-data"
        else:
            kind = args.get("content_type")
    return url_for(entry.endpoint, **path, **query), entry.methods[0], data, kind


def _result(response, entry):
    """What the view answered as the result of a tool."""
    if response.status_code == 202:
        return {"job": "running", "retry_after": int(response.headers.get("Retry-After") or 5),
                "note": "Computed as a job; call the tool again in a while."}
    if response.status_code >= 400:
        found = response.get_json(silent=True) if response.is_json else None
        raise agent_tools.ToolError((found or {}).get("detail") or de_en("Abgelehnt ({n}).", "Refused ({n}).",
                                                                       n=response.status_code))
    if response.is_json:
        found = response.get_json()
        return found if isinstance(found, dict) else {"items": found}
    response.direct_passthrough = False  # a file sent from disk or a stream: read here, in this request
    try:
        body = response.get_data()
    finally:
        response.close()
    mime = response.mimetype or "application/octet-stream"
    name = re.search(r'filename="([^"]+)"', response.headers.get("Content-Disposition", ""))
    name = name.group(1) if name else entry.endpoint.split(".", 1)[1]
    # the file as it is; _deliver makes it the resource of the answer or, too large for one, a link
    return {"file": {"name": name, "mime": mime, "bytes": len(body)}, "_raw": (body, mime, name)}


def _deliver(agent, result, survey_id=None, link_only=False):
    """A file of a request as the embedded resource of the answer; one larger than MOST_BYTES is kept once for the
    agent's token and answered with a link (app/tool_downloads.py), the same bytes the resource would have carried;
    link_only (LINK_ONLY): always the link."""
    raw = result.pop("_raw", None)
    if raw is None:
        return result
    body, mime, name = raw
    if len(body) > MOST_BYTES or link_only:
        key, expires = tool_downloads.keep(_token_of(agent).id, body, name, mime, survey_id)
        result["download"] = {
            "url": url_for("mcp.file", key=key, _external=True), "method": "GET",
            "expires": datetime.fromtimestamp(expires, timezone.utc).isoformat(timespec="seconds"),
            "note": ("Given only as a link" if link_only else "Too large for one MCP message")
                    + ": fetch it once, within 15 minutes, with GET and the same header “Authorization: Bearer …” as "
                    "for /mcp. After the first fetch the link is gone."}
        return result
    resource = {"uri": "askurious://files/" + name, "mimeType": mime}
    if mime.startswith(TEXTS):
        resource["text"] = body.decode("utf-8", "replace")
    else:
        resource["blob"] = base64.b64encode(body).decode("ascii")
    result["_resource"] = resource
    return result


# the requests whose files print the wording of the questions (labels, codebook, metadata, the report): the wording of
# licensed instruments goes to an AI model only by name (agent_tools: Agent.door), so these stay with the people of
# such a survey (security check 2026-12-13; the report since 2026-12-12)
WORDING = frozenset({"data_access.api_codebook", "api.ddi_lifecycle", "api.ddi_codebook", "api.cdif",
                     "data_access.api_rds", "api.data_sav", "api.data_dta", "data_access.api_report",
                     "api.preregistration_file"})


def _wording_free(entry, args, row, user):
    """Refuse a request of WORDING about a survey with licensed instruments (export.withheld). Only for a survey the
    token reaches: for any other the view answers as for a survey that is not there, so the refusal tells nothing
    about a survey out of reach."""
    if entry.endpoint not in WORDING:
        return
    survey = db.session.get(Survey, args.get("survey_id"))
    if survey is None or api_tokens.reaches(row, user, survey, entry.scope) is not None:
        return
    if export.withheld(survey):
        _refuse("Diese Befragung enthält lizenzierte Instrumente, deren Wortlaut nicht an KI-Modelle geht; diese Datei "
                "gibt es hier nicht. Die Ergebnisse je Frage liest get_results.", "This survey has licensed instruments "
                "whose wording does not go to AI models; this file is not given here. get_results reads the results "
                "per question.")


def _request_tool(entry, deliver=True):
    """The function of the tool of the request `entry`: its view, run for the agent's token. deliver=False leaves a
    file as it is (`_raw`), for the tools about persons to mask it first."""
    def run(agent, args):
        row = _token_of(agent)
        _wording_free(entry, args, row, agent.user)
        address, method, data, kind = _inner_request(entry, args)
        kept = {k: g.get(k) for k in ("api_token", "api_scope", "coding_user", "tool_token")}
        with current_app.test_request_context(address, method=method, data=data, content_type=kind,
                                              base_url=request.host_url if has_request_context() else None):
            g.api_token, g.api_scope, g.coding_user = row, entry.scope, agent.user
            g.tool_token = row  # the downloads of app/data_access_page.py check this token instead of a header
            try:
                view = current_app.view_functions[request.endpoint]
                response = current_app.make_response(view(**request.view_args))
                found = _result(response, entry)  # read while the request (and a mask of the data set) holds
                return (_deliver(agent, found, args.get("survey_id"), link_only=entry.endpoint in LINK_ONLY)
                        if deliver else found)
            except api.Problem as e:
                db.session.rollback()
                raise agent_tools.ToolError(e.detail or de_en("Nicht gefunden.", "Not found.")) from None
            except HTTPException as e:
                db.session.rollback()
                raise agent_tools.ToolError(e.description or str(e.code)) from None
            finally:
                for k, v in kept.items():
                    if v is None:
                        g.pop(k, None)
                    else:
                        setattr(g, k, v)

    return run


def _hidden(survey):
    """(names, prefixes) of the columns of the data set an AI agent does not get."""
    names = set(HIDDEN) | {c for c, _ in paradata.COLUMNS + paradata.FOCUS_COLUMNS + paradata.INPUT_COLUMNS
                           + geoip.COLUMNS + seal.COLUMNS + external.columns(survey) + webservice.columns(survey)}
    prefixes = ["url_"]
    for block in survey.blocks:
        for item in block.items:
            if item.type in PERSONAL_TYPES:
                for column, _label in item.kind.export_columns(item):
                    names.add(column)
                    prefixes.append(column + "_")
    return names, tuple(prefixes)


def _masked_table(terms):
    """export.AI_MASK: the rows of the data set as an AI agent gets them."""
    def apply(survey, table):
        names, prefixes = _hidden(survey)
        out = []
        for n, row in enumerate(table, start=1):
            kept = {k: (None if k in names or k.startswith(prefixes) else ai_privacy.mask_cell(v, terms))
                    for k, v in row.items()}
            out.append({**kept, "resp_id": f"P{n}"})  # a placeholder of this answer only, never the number
        return export.Table(out)

    return apply


def _refuse(de, en, **values):
    raise agent_tools.ToolError(de_en(de, en, **values))


def _ai_ready(agent, survey, entry):
    """The tick texts:ai, the feature, the organisation and the token's reach (else ToolError)."""
    if survey is None or api_tokens.reaches(_token_of(agent), agent.user, survey, entry.scope, None):
        _refuse("Keine Befragung mit dieser Nummer, die dieses Token erreicht.",
                "No survey with this number that this token reaches.")
    if "texts:ai" not in agent.granted():
        _refuse("Angaben über Personen gibt die Schnittstelle einem KI-Agenten nur mit dem Haken „Antworten und "
                "Interviews an KI weitergeben“ (Bereich texts:ai).", "The interface gives an AI agent data about "
                "persons only with the tick “Pass answers and interviews to AI” (scope texts:ai).")
    if not experimental.enabled(agent_tools.FEATURE, user=agent.user):
        _refuse("Die Weitergabe von Antworten und Interviews an KI ist für dieses Konto nicht freigeschaltet.",
                "Passing answers and interviews to AI is not switched on for this account.")
    if api_tokens.org_data_off(agent.user):
        _refuse("Ihre Organisation gibt KI-Agenten keine Antworten und Interviews.",
                "Your organisation gives AI agents no answers and interviews.")


def _data_ready(survey):
    if not coding.ai_informed(survey, ai_access.AGENT_DATA):
        _refuse("Erst bestätigen, wem die Befragung gehört, oder ein Admin der Befragung, dass die Teilnehmenden über "
                "die Übermittlung des Datensatzes an einen KI-Agenten informiert wurden: unter „Auswerten › "
                "Kategorisieren“ beim KI-Agenten mit dem Datensatz.", "First the owner or an admin of the survey "
                "confirms that the participants were told about the transfer of the data set to an AI agent: under "
                "“Analysis › Categorise”, at the AI agent with the data set.")
    return ()


def _as_job(survey):
    """Whether the data set runs as a job (as for /api/v1): not while the job itself runs it (agent_tools.start_data_job)."""
    if g.get("agent_job"):
        return False
    count = db.session.scalar(db.select(db.func.count(Response.id)).filter_by(survey_id=survey.id))
    return report_jobs.offload(survey, count)


def _interview_ready(survey, args):
    row = api_queries.interview(survey, args.get("rid"))
    if row is None or row.source != "real" or not coding_ai_t.checked(row):
        _refuse("Nur geprüfte Transkripte echter Interviews gehen an einen KI-Agenten.",
                "Only checked transcripts of real interviews go to an AI agent.")
    allowed = [p for p in transcript_coding.projects(survey) if p.ai_allowed]
    if not allowed:
        _refuse("Erst in einer Auswertung „Interviews kodieren“ KI-Vorschläge erlauben.",
                "First allow AI suggestions in an analysis “Coding interviews”.")
    return tuple({t for p in allowed for t in coding_ai_t.mask_terms(p)} | coding_ai_t.head_names(row))


def _coding_ready(survey, args):
    project = api_queries.coding_project(survey, args.get("pid"))
    if project is None or not project.ai_allowed:
        _refuse("Erst in dieser Auswertung KI-Vorschläge erlauben.", "First allow AI suggestions in this analysis.")
    names = set(coding_ai_t.mask_terms(project))
    for row in interview_data.interviews(survey, source="real"):
        names |= coding_ai_t.head_names(row)
    return tuple(names)


def _masked_zip(body, terms, entry):
    """A ZIP (REFI-QDA project, results tables) with its texts masked; the places of coded passages stay right."""
    source, out = zipfile.ZipFile(BytesIO(body)), BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            name = info.filename.lower()
            if name.endswith(".txt"):
                data = ai_privacy.mask_text(data.decode("utf-8", "replace"), terms, keep_length=True).encode("utf-8")
            elif name.endswith((".qde", ".xml", ".qdc")):
                data = ai_privacy.mask_xml(data, terms)
            elif name.endswith(".csv"):
                rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
                text = io.StringIO()
                csv.writer(text).writerows([[ai_privacy.mask_cell(c, terms) for c in r] for r in rows])
                data = text.getvalue().encode("utf-8")
            target.writestr(info, data)
    return out.getvalue()


def _masked_docx(body, terms):
    """A Word file with the texts of its runs masked."""
    source, out = zipfile.ZipFile(BytesIO(body)), BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.startswith("word/") and info.filename.endswith(".xml"):
                text = data.decode("utf-8")
                data = re.sub(r"(<w:t(?: [^>]*)?>)([^<]*)(</w:t>)",
                              lambda m: m.group(1) + ai_privacy.mask_xml_text(m.group(2), terms) + m.group(3),
                              text).encode("utf-8")
            target.writestr(info, data)
    return out.getvalue()


def _masked(result, terms, entry):
    """The answer of a request about persons, its texts masked (a recording as it is)."""
    if "_raw" not in result:
        return ai_privacy.mask_values(result, terms) if entry.endpoint not in DATA else result
    body, mime, name = result["_raw"]
    if mime.startswith(TEXTS) and entry.endpoint not in DATA:
        text = body.decode("utf-8", "replace")
        body = (ai_privacy.mask_xml(text.encode("utf-8"), terms).decode("utf-8") if mime.endswith("xml")
                else ai_privacy.mask_text(text, terms)).encode("utf-8")
    elif not mime.startswith(TEXTS) and entry.endpoint in ("api.coding_qdpx", "data_access.api_results",
                                                            "api.transcript_docx"):
        body = _masked_docx(body, terms) if entry.endpoint == "api.transcript_docx" else _masked_zip(body, terms, entry)
    result["_raw"] = (body, mime, name)
    result["file"]["bytes"] = len(body)
    return result


def _personal_tool(entry):
    """The function of the tool of a request about persons: the conditions, then the request's view with the rows of
    the data set masked (export.AI_MASK), then its answer masked."""
    plain = _request_tool(entry, deliver=False)

    def run(agent, args):
        survey = db.session.get(Survey, args.get("survey_id"))
        _ai_ready(agent, survey, entry)
        if entry.endpoint in DATA:
            terms = _data_ready(survey)
            if _as_job(survey):  # computed by the container "jobs" with the same checks and masks, then a link
                found = agent_tools.start_data_job(agent, _token_of(agent).id, entry.mcp.name, args, survey)
                if "download" in found:
                    g.agent_note = "Angaben über Personen übertragen (Auftrag)"
                return found
            args = {**args, "source": ["real"]}  # only real participations
        elif entry.endpoint in TRANSCRIPTS:
            terms = _interview_ready(survey, args)
        else:
            terms = _coding_ready(survey, args)
        mark = export.AI_MASK.set(_masked_table(terms))
        checked_only = coding_export.FOR_AI.set(True)  # only checked transcripts in the files of an analysis
        try:
            result = plain(agent, args)
        finally:
            coding_export.FOR_AI.reset(checked_only)
            export.AI_MASK.reset(mark)
        g.agent_note = "Angaben über Personen übertragen" + (" (Tonaufnahme, nicht geschwärzt)"
                                                             if entry.endpoint == "api.audio_part" else "")
        result = _masked(result, terms, entry)
        if g.get("agent_job"):  # in the job: the file as it is, kept for the token there (agent_tools.start_data_job)
            return result
        return _deliver(agent, result, survey.id)  # masked first, then inline or as a link

    return run


def install(app):
    """Every request of the registry without a tool becomes one (and is named in its entry). Runs once the parts of
    the interface are loaded (as the blueprint is registered); again for a second app of the same process, without
    change."""
    rules = {r.endpoint: r.rule for r in app.url_map.iter_rules()}
    every = {**NAMES, **DATA, **TRANSCRIPTS, **CODINGS}
    for endpoint, entry in list(DOCS.items()):
        if endpoint not in every:
            continue
        name, de, en = every[endpoint]
        entry.mcp = Mcp(name, de, en)
        if name in agent_tools.TOOLS:
            continue
        reading = entry.methods[0] == "GET"
        scope = entry.scope if entry.scope not in (None,) else "any"
        agent_tools.TOOLS[name] = agent_tools.Tool(
            name, entry.en + ". The same as the request " + entry.methods[0] + " /api/v1"
            + re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rules[endpoint].removeprefix("/api/v1")) + ".", _schema(entry),
            api_tokens.SCOPES.get(entry.scope) or "viewer", reading,
            _personal_tool(entry) if endpoint in PERSONAL else _request_tool(entry),
            untrusted=reading and entry.survey, title=(de, en), scope=scope, api=endpoint, output=_output(entry))


bp.record_once(lambda state: install(state.app))  # after the routes of every part (tools_page joins last)
