"""The description of the interface /api/v1, made from its registry (app/api/registry.py) and the app's routes
(api-konzept.md E11 and E15): the OpenAPI 3.1 file /api/v1/openapi.json and the reference in the handbook (/docs/api,
the line "{api:reference}" of app/data/handbook/<lang>/api.md). Nothing is written twice: a request has its
entry once, and both are made from it."""
import re

from flask import current_app

from app.api.registry import DOCS, TAGS, VERSION

STANDARD_ERRORS = {
    "400": ("Ungültige Angabe, oder ein Token in der Adresse", "Invalid value, or a token in the address"),
    "401": ("Kein gültiges Token", "No valid token"),
    "403": ("Bereich oder Rolle fehlt, Konto gesperrt, Abruf von einer fremden Seite",
            "Scope or role missing, account blocked, request from a page of another site"),
    "404": ("Nicht da, oder außerhalb dessen, was das Token erreicht", "Not there, or outside what the token reaches"),
    "429": ("Zu viele Abrufe (Retry-After nennt die Sekunden)", "Too many requests (Retry-After names the seconds)"),
}


def _path(rule):
    """/api/v1/surveys/<sid:survey_id> -> /surveys/{survey_id}"""
    path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule)
    return path[len("/api/v1"):] if path.startswith("/api/v1") else path


def operations(app=None):
    """[(path, method, Doc)] of every request in the registry that has a route, in the order of the registry."""
    app = app or current_app
    rules = {}
    for rule in app.url_map.iter_rules():
        rules.setdefault(rule.endpoint, rule)
    out = []
    for name, spec in DOCS.items():
        rule = rules.get(name)
        if rule is None:
            continue
        for method in spec.methods:
            out.append((_path(rule.rule), method.lower(), spec))
    return out


def _schema(p):
    if p.many:
        item = {"type": p.kind, **({"enum": list(p.enum)} if p.enum else {})}
        return {"type": "array", "items": item}
    return {"type": p.kind, **({"enum": list(p.enum)} if p.enum else {})}


def _operation_id(name):
    return name.split(".", 1)[1] if name.startswith("api.") else name.replace(".", "_")


def openapi(base):
    """The OpenAPI 3.1 document of the interface, with `base` (the address of this site) as its server."""
    from app import brand

    paths, used = {}, set()
    for path, method, spec in operations():
        used.add(spec.tag)
        responses = {"200": {"description": "OK", "content": {m: {} for m in spec.media}}}
        if spec.large:
            responses["202"] = {"description": "Accepted: computed as a job; ask the Location again "
                                               "(with “Prefer: respond-async”)"}
        if spec.status == "200" and spec.body:
            responses["200"]["content"] = {"application/json": {}}
        elif spec.body:
            responses = {"201": {"description": "Created", "content": {"application/json": {}}}, **responses}
            responses.pop("200", None)
        for code, (_de, en) in STANDARD_ERRORS.items():
            if spec.scope is None and code in ("401", "403", "429"):
                continue
            responses[code] = {"description": en, "content": {"application/problem+json": {
                "schema": {"$ref": "#/components/schemas/Problem"}}}}
        op = {"operationId": _operation_id(spec.endpoint), "summary": spec.en, "tags": [spec.tag],
              "parameters": [{"name": p.name, "in": p.where, "required": p.required or p.where == "path",
                              "description": p.en, "schema": _schema(p),
                              **({"explode": True} if p.many else {})} for p in spec.params],
              "responses": responses}
        if spec.body_schema is not None:  # the arguments of the writing tool, without those of the path
            op["requestBody"] = {"required": bool(spec.body_schema.get("required")),
                                 "content": {"application/json": {"schema": spec.body_schema}}}
        elif spec.body:
            kinds = spec.body if isinstance(spec.body, tuple) else (spec.body,)
            op["requestBody"] = {"required": True, "content": {m: {} for m in kinds}}
        if spec.extra.get("description"):
            op["description"] = spec.extra["description"]
        if spec.scope is None:
            op["security"] = []
        else:
            op["x-scope"] = spec.scope
        if spec.paged:
            op["x-paged"] = True
        if spec.mcp is not None:
            op["x-mcp-tool"] = spec.mcp.name
        paths.setdefault(path, {})[method] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": f"{brand.name()} API", "version": VERSION,
                 "description": "Read and, with the writing scopes, add and edit drafts in the name of the person of "
                                "a personal token. A scope says what a token may (surveys:read, surveys:write, "
                                "surveys:create, data:read, interviews:read, interviews:write, audio:read, "
                                "audio:write, images, texts:ai); the names of before (agent:read, agent:edit, "
                                "agent:create, agent:images, agent:data, drafts:write) still hold. Version 1 only adds; a request that goes away is announced with the "
                                "headers Deprecation and Sunset at least six months before."},
        "servers": [{"url": base.rstrip("/") + "/api/v1"}],
        "security": [{"bearer": []}],
        "tags": [{"name": t, "description": TAGS[t][1]} for t in TAGS if t in used],
        "paths": paths,
        "components": {
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer",
                                           "description": "A personal token askpt_… (Account › Connections)"}},
            "schemas": {"Problem": {"type": "object", "description": "Problem details (RFC 9457)", "properties": {
                "type": {"type": "string"}, "title": {"type": "string"}, "status": {"type": "integer"},
                "detail": {"type": "string"}}}},
        },
    }


def _cell(text):
    return str(text).replace("|", "\\|")


def reference(lang):
    """The reference of every request as Markdown of the handbook (app/handbook_md.py), in `lang`."""
    de = lang == "de"
    lines = []
    for tag, names in TAGS.items():
        ops = [(path, method, spec) for path, method, spec in operations() if spec.tag == tag]
        if not ops:
            continue
        lines += [f"### {names[0] if de else names[1]}", ""]
        for path, method, spec in ops:
            scope = spec.scope if spec.scope not in (None, "any") else ("ohne Token" if de and spec.scope is None
                                                                        else "without token" if spec.scope is None
                                                                        else "jedes Token" if de else "any token")
            lines += [f"**`{method.upper()} /api/v1{path}`**", "",
                      (spec.de if de else spec.en) + ". " + ("Bereich" if de else "Scope") + f": `{scope}`"
                      + ("; " + ("seitenweise" if de else "page by page") if spec.paged else "")
                      + ("; " + ("bei großen Befragungen als Auftrag (202)" if de else "for large surveys as a job (202)")
                         if spec.large else "") + ". " + ("Antwort" if de else "Answer") + ": "
                      + ", ".join(f"`{m}`" for m in spec.media) + "."
                      + ((" " + ("Auch als MCP-Werkzeug" if de else "Also as MCP tool") + f" `{spec.mcp.name}`.")
                         if spec.mcp is not None else ""), ""]
            shown = [p for p in spec.params if p.name != "survey_id"]
            if shown:
                lines += [("| Angabe | Ort | Bedeutung |" if de else "| Parameter | In | Meaning |"), "|---|---|---|"]
                for p in shown:
                    where = {"path": "Pfad" if de else "path", "query": "Adresse" if de else "query",
                             "header": "Header"}[p.where]
                    values = (" (" + ", ".join(str(v) for v in p.enum) + ")") if p.enum else ""
                    lines.append(f"| `{p.name}` | {where} | {_cell(p.de if de else p.en)}{_cell(values)} |")
                lines.append("")
    return "\n".join(lines)
