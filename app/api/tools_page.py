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
                        comes back as an embedded resource of the result (MCP "resource" content).

tests/platform/test_mcp_registry.py refuses a request without its tool and a tool without its request."""
import base64
import re
from io import BytesIO

from flask import current_app, g, has_request_context, jsonify, request, url_for
from werkzeug.exceptions import HTTPException

from app import agent_tools, api_tokens
from app.api import base as api
from app.api.base import bp
from app.api.registry import DOCS, SURVEY_ID, Doc, Mcp, Param
from app.extensions import db
from app.lang import de_en
from app.models import ApiToken

# --- a tool as a request -----------------------------------------------------------------------------------------------

PATH_NAMES = {  # the parts of a path besides the survey
    "block_id": ("Nummer des Blocks (Themenblocks)", "number of the block (topic block)"),
    "item_id": ("Nummer des Elements (der Frage)", "number of the element (question)"),
    "node_id": ("Kennung des Ablaufelements", "id of the flow element"),
    "asset_id": ("Nummer des Bildes", "number of the image"),
    "construct_key": ("Schlüssel des Konstrukts", "key of the construct"),
    "key": ("Schlüssel der Spalte mit offenen Antworten", "key of the column of open answers"),
    "project_id": ("Nummer der Auswertung", "number of the analysis"),
}


def _query_params(found, names):
    """The arguments of a reading tool besides those of the path, as parameters of the query."""
    out = []
    for name, spec in found.schema["properties"].items():
        if name in names:
            continue
        kind = spec.get("type") if spec.get("type") in ("integer", "boolean") else "string"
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
        elif kind == "integer":
            if not re.fullmatch(r"-?\d{1,15}", value or ""):
                raise api.Problem(400, de_en("„{name}“ muss eine ganze Zahl sein.", "“{name}” must be a whole number.",
                                             name=name))
            out[name] = int(value)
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
    except agent_tools.ToolError as e:
        db.session.rollback()
        raise api.Problem(422, str(e)) from None
    g.pop("agent_note", None)
    return result


def _answer(result, endpoint):
    picture = result.get("_picture")  # get_image: the picture itself, as the tool shows it to a model
    if picture is not None:
        return current_app.response_class(base64.b64decode(picture["data"]), mimetype=picture["mimeType"])
    return jsonify({k: v for k, v in result.items() if not k.startswith("_")}), 201 if DOCS[endpoint].status == "201" else 200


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
}

# the requests with data about persons: their tools follow with the rules for an AI agent (masked, only with
# texts:ai and where participants were told); until then they are requests only (tests/platform/test_mcp_registry.py)
PERSONAL = frozenset({"api.data", "api.data_sav", "data_access.api_csv", "data_access.api_rds",
                      "data_access.api_results", "data_access.api_codebook", "api.transcript", "api.transcript_txt",
                      "api.transcript_docx", "api.audio_part", "api.coding", "api.coding_qdpx",
                      "api.coding_qdc"})  # the category system holds anchor examples: quotes of interviews

# a request with a body: the arguments that carry it (the file as base64; its kind)
BODIES = {
    "api.create_survey": {"content_base64": {"type": "string", "description": "The survey file (JSON) or a ZIP of "
                                             "survey files, base64-encoded."},
                          "content_type": {"type": "string", "enum": ["application/json", "application/zip"]}},
    "api.transcript_upload": {"content_base64": {"type": "string", "description": "The transcript file, base64."},
                              "file_name": {"type": "string", "description": "Its name with extension (.txt, .docx, "
                                            ".srt, .vtt …), which says its format."}},
    "api.audio_upload": {"content_base64": {"type": "string", "description": "This piece of the recording, base64, "
                                            "at most 4 MB."},
                         "content_type": {"type": "string", "description": "audio/webm, audio/mp4, audio/mpeg, "
                                          "audio/wav or audio/ogg."}},
}

MOST_BYTES = 8 * 1024 * 1024  # of a file a tool gives back (MCP sends it base64 in one message)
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
    body = response.get_data()
    if len(body) > MOST_BYTES:
        raise agent_tools.ToolError(de_en("Die Datei ist für eine Antwort über MCP zu groß; bitte über /api/v1 laden.",
                                          "The file is too large for an answer through MCP; please fetch it through "
                                          "/api/v1."))
    mime = response.mimetype or "application/octet-stream"
    name = re.search(r'filename="([^"]+)"', response.headers.get("Content-Disposition", ""))
    name = name.group(1) if name else entry.endpoint.split(".", 1)[1]
    resource = {"uri": "askurious://files/" + name, "mimeType": mime}
    if mime.startswith(TEXTS):
        resource["text"] = body.decode("utf-8", "replace")
    else:
        resource["blob"] = base64.b64encode(body).decode("ascii")
    return {"file": {"name": name, "mime": mime, "bytes": len(body)}, "_resource": resource}


def _request_tool(entry):
    """The function of the tool of the request `entry`: its view, run for the agent's token."""
    def run(agent, args):
        row = _token_of(agent)
        address, method, data, kind = _inner_request(entry, args)
        kept = {k: g.get(k) for k in ("api_token", "api_scope", "coding_user")}
        with current_app.test_request_context(address, method=method, data=data, content_type=kind,
                                              base_url=request.host_url if has_request_context() else None):
            g.api_token, g.api_scope, g.coding_user = row, entry.scope, agent.user
            try:
                view = current_app.view_functions[request.endpoint]
                response = current_app.make_response(view(**request.view_args))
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
        return _result(response, entry)

    return run


def install(app):
    """Every request of the registry without a tool becomes one (and is named in its entry). Runs once the parts of
    the interface are loaded (as the blueprint is registered); again for a second app of the same process, without
    change."""
    rules = {r.endpoint: r.rule for r in app.url_map.iter_rules()}
    for endpoint, entry in list(DOCS.items()):
        if endpoint in PERSONAL or endpoint not in NAMES:
            continue
        name, de, en = NAMES[endpoint]
        entry.mcp = Mcp(name, de, en)
        if name in agent_tools.TOOLS:
            continue
        reading = entry.methods[0] == "GET"
        scope = entry.scope if entry.scope not in (None,) else "any"
        agent_tools.TOOLS[name] = agent_tools.Tool(
            name, entry.en + ". The same as the request " + entry.methods[0] + " /api/v1"
            + re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rules[endpoint].removeprefix("/api/v1")) + ".", _schema(entry),
            api_tokens.SCOPES.get(entry.scope) or "viewer", reading, _request_tool(entry),
            untrusted=reading and entry.survey, title=(de, en), scope=scope, api=endpoint, output=_output(entry))


bp.record_once(lambda state: install(state.app))  # after the routes of every part (tools_page joins last)
