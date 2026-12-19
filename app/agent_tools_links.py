"""The own links of a survey through both doors (concept "Teilnahmelinks und Gruppen über MCP", Ralf 2026-12-17, "rest
wie empfohlen"): "Eigene Links für Personen oder Gruppen" on "Datenerhebung" (app/panel/entry.py,
app/panel/link_groups.py), each tool one entry of app/agent_tools.py's registry with `rest=`, so app/api/tools_page.py
makes its request of /api/v1 from it.

- One scope of its own, links:write ("Teilnahmelinks verwalten"), and the role admin of the survey, as every button
  of that part of the page: the links work while the survey runs, and the names stand for people.
- Every change goes through the view of its button (agent_tools.editor_call): the same checks, the same undo step, the
  same entry in the course of a running survey. Removing a link stays on the page (E4): whoever holds it would see
  "unvollständig" at once.
- The names of the people (value_labels) go to the program, as the person gave them to it (E5; licence.md says so).
- The link "Stand für alle" (concept stand-fuer-alle, Ralf 2026-12-19, E12) through set_overview_link, its address with
  the list.
- Counts per link and per group follow the rule of small cells ("< 5", app/small_cells.py); the dashboards of the
  links and of the groups show each person and each group their own state (E7, E8, Ralf 2026-12-17 to E9): their
  addresses come with the list.
"""
from app import links, small_cells
from app.agent_tools import ARR, INT, MESSAGES, SURVEY_ID, TOOLS, ToolError, answer, editor_call, tool, with_controls
from app.agent_tools import _survey as survey_of
from app.api_tokens import LINKS_SCOPE
from app.boards import render as board_render
from app.extensions import db
from app.lang import de_en
from app.panel import entry as panel
from app.panel import link_groups

PARAM = {"type": "string", "description": "The URL parameter of the links (as list_participant_links names it); "
         "new links: default \"w\", 1 to 20 small letters, digits or _."}
NAME_LIMIT = 100


def _params(survey):
    """The stored URL parameters that have own links."""
    return [p for p in panel.config(survey)["params"] if p.get("mode") == "store" and p.get("allowed")]


def _param(survey, name):
    found = next((p for p in _params(survey) if p["name"] == name), None)
    if found is None:
        raise ToolError(de_en("Diese Befragung hat keine eigenen Links mit dem Parameter „{p}“.",
                              "This survey has no own links with the parameter “{p}”.", p=name or ""))
    return found


def _count(n):
    return small_cells.small_cell(n) if isinstance(n, int) else n


def _sum(rows, key):
    if any(r[key] is None for r in rows):
        return None
    return sum(r[key] for r in rows)


def _state(survey, only=None):
    """{"survey_id", "parameters": [...]}: per parameter its links (value, name, group, address, dashboard address,
    started, completed, usable), its groups with their sums and targets, the target per person, whether a full group
    stops, the maximum per link and the participations without an own link."""
    rows = panel.group_counts(survey)
    shares = board_render.value_share_urls(survey)
    group_shares = board_render.group_share_urls(survey)
    overviews = board_render.overview_shares(survey)
    out = []
    for p in _params(survey):
        name = p["name"]
        if only is not None and name != only:
            continue
        own = [r for r in rows if r["name"] == name]
        groups = link_groups.groups_of(survey, name)
        group_of = {v: g["code"] for g in groups for v in g["values"]}
        per = link_groups.per_person(survey, name)
        linked = [r for r in own if not r["rest"]]
        rest = next((r for r in own if r["rest"]), {"started": 0, "completed": 0})
        out.append({
            "name": name, "per_person": per or None, "stop_full_groups": link_groups.stop_on(survey, name),
            "limit": panel.cap_of(survey, name) or None,
            "links": [{"value": r["value"], "name": r["label"], "group": group_of.get(r["value"]),
                       "url": links.participant_url(survey, [(name, r["value"])]),
                       "dashboard_url": shares.get((name, r["value"])),
                       "started": _count(r["started"]), "completed": _count(r["completed"]),
                       "usable": _count(r["usable"])} for r in linked],
            "groups": [{"code": g["code"], "name": g["name"], "members": g["values"],
                        "target": link_groups.group_target(g, per) or None, "own_target": g.get("target") or None,
                        "dashboard_url": group_shares.get((name, g["code"])),
                        **{k: _count(_sum([r for r in linked if r["value"] in g["values"]], k))
                           for k in ("started", "completed", "usable")}} for g in groups],
            "without_own_link": {"started": _count(rest["started"]), "completed": _count(rest["completed"])},
            "overview": _overview(overviews.get(name)),
        })
    return {"survey_id": survey.id, "parameters": out}


def _overview(found):
    """The link "Stand für alle" of a parameter (concept stand-fuer-alle, E12): {"url", "show", "valid_until"} or None."""
    if found is None:
        return None
    until = found["expires"]
    return {"url": found["url"], "show": found["kind"], "valid_until": until.isoformat() if until.year < 9999 else None}


def _changed(survey, result, name=None):
    db.session.expire(survey)
    return {**_state(survey, name), **({"messages": result.notes()} if result.notes() else {})}


@tool("list_participant_links", "The own links of a survey (\"Eigene Links für Personen oder Gruppen\" on "
      "\"Datenerhebung\"): per URL parameter each link with the name of its person, its group, its participation "
      "address, the address of its dashboard (if any) and its participations (started, completed, usable: completed "
      "and not marked by quality assurance; small numbers as \"< 5\"); the groups with members, target, sums and "
      "the address of their dashboard (if any); "
      "the link \"Stand für alle\" (overview: address, what it shows, valid until; null if there is none); "
      "the target per person, whether a group that reached its target takes nobody more, the maximum per link. "
      "Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM}, ["survey_id"], role="admin", scope=LINKS_SCOPE, editor=True,
      untrusted=True, title=("Teilnahmelinks auflisten", "List participation links"),
      rest=("GET", "/surveys/<sid:survey_id>/participant-links"))
def list_participant_links(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    if args.get("param"):
        _param(survey, args["param"])
    return _state(survey, args.get("param") or None)


def _people(args):
    people = args.get("people") or []
    if not isinstance(people, list) or not all(isinstance(p, dict) and isinstance(p.get("name"), str) for p in people):
        raise ToolError(de_en("„people“: eine Liste von Personen mit „name“ und optional „group“.",
                              "“people”: a list of people with “name” and optionally “group”."))
    return "\n".join(link_groups.clean_value(p["name"]).replace(";", ",")
                     + ("\t" + link_groups.clean_value(p["group"]) if isinstance(p.get("group"), str) and p["group"].strip()
                        else "") for p in people)


@tool("add_participant_links", "Make own links as \"Links anlegen\" on \"Datenerhebung\": one per person of `people` "
      "(name, optional group: made if new) or `count` links without names (at most " + str(panel.MAX_ALLOWED) + " per "
      "parameter). Each link carries a random value of the URL parameter; the name stays with the survey. "
      "dashboards true: each link also gets a dashboard link that shows its person how many took part through it, "
      "and each group one with the sum of its links against its target (\"Für jede Person und Gruppe einen "
      "Dashboard-Link anlegen\"; with neither people nor count only that, for the links and groups there are). "
      "Works while the survey runs. Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM,
       "people": {"type": "array", "items": {"type": "object", "properties": {
           "name": {"type": "string"}, "group": {"type": "string"}}, "required": ["name"]}},
       "count": {"type": "integer"}, "dashboards": {"type": "boolean"}},
      ["survey_id"], role="admin", read_only=False, scope=LINKS_SCOPE,
      title=("Teilnahmelinks anlegen", "Create participation links"),
      rest=("POST", "/surveys/<sid:survey_id>/participant-links"))
def add_participant_links(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    name = (args.get("param") or "w").strip()
    lines, count = _people(args), args.get("count") or 0
    if not isinstance(count, int) or count < 0:
        raise ToolError(de_en("„count“: eine ganze Zahl ab 0.", "“count”: a whole number from 0."))
    if not lines and not count and not args.get("dashboards"):
        raise ToolError(de_en("Bitte „people“ oder „count“ angeben.", "Please give “people” or “count”."))
    before = set(link_groups.allowed_of(survey, name))
    result = editor_call("surveys.add_value_links", survey, form={
        "param": name, "names": lines, "count": str(count), **({"board": "1"} if args.get("dashboards") else {})})
    db.session.expire(survey)
    state = _changed(survey, result, name)
    made = [v for v in link_groups.allowed_of(survey, name) if v not in before]
    return {**state, "added": made}


@tool("rename_participant_links", "Change the names of the people of own links (`names`: {value: name}; an empty name "
      "takes it away), as the names in the table on \"Datenerhebung\". Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM, "names": {"type": "object", "additionalProperties": {"type": "string"}}},
      ["survey_id", "param", "names"], role="admin", read_only=False, scope=LINKS_SCOPE,
      title=("Teilnahmelinks umbenennen", "Rename participation links"),
      rest=("PATCH", "/surveys/<sid:survey_id>/participant-links/names"))
def rename_participant_links(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    param = _param(survey, args["param"])
    names = args.get("names")
    if not isinstance(names, dict) or not all(isinstance(v, str) for v in names.values()):
        raise ToolError(de_en("„names“: {Wert: Name}.", "“names”: {value: name}."))
    unknown = [v for v in names if v not in param["allowed"]]
    if unknown:
        raise ToolError(de_en("Diese Links gibt es nicht: {v}", "These links do not exist: {v}", v=", ".join(unknown)))
    form = {f"label:{param['name']}:{value}": text[:NAME_LIMIT] for value, text in names.items()}
    return _changed(survey, editor_call("surveys.name_value_links", survey, form=form), param["name"])


@tool("save_link_group", "Make a group of own links (no `code`) or change one (its `code`): name, members (the values "
      "of its links; a link is in one group at most, so they leave any other) and its own target (usable "
      "participations; null: members times the target per person). As \"+ Gruppe\" on \"Datenerhebung\"; undo takes "
      "it back. Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM, "code": {"type": "string"}, "name": {"type": "string"},
       "members": {"type": "array", "items": {"type": "string"}}, "target": {"type": ["integer", "null"]}},
      ["survey_id", "param", "name"], role="admin", read_only=False, scope=LINKS_SCOPE,
      title=("Gruppe der Links speichern", "Save group of links"),
      rest=("POST", "/surveys/<sid:survey_id>/participant-links/groups"))
def save_link_group(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    param = _param(survey, args["param"])
    members = args.get("members")
    if members is None and args.get("code"):  # left out: the group keeps its members
        members = next((g["values"] for g in link_groups.groups_of(survey, param["name"]) if g["code"] == args["code"]), [])
    if not isinstance(members or [], list) or not all(isinstance(v, str) for v in members or []):
        raise ToolError(de_en("„members“: eine Liste von Werten der Links.", "“members”: a list of values of links."))
    target = args.get("target")
    if target is not None and (not isinstance(target, int) or target < 0):
        raise ToolError(de_en("„target“: eine ganze Zahl ab 0 oder null.", "“target”: a whole number from 0 or null."))
    form = [("param", param["name"]), ("code", args.get("code") or ""), ("name", args.get("name") or ""),
            ("target", str(target) if target else "")] + [("member", v) for v in members or []]
    return _changed(survey, editor_call("surveys.save_value_group", survey, form=form), param["name"])


@tool("delete_link_group", "Delete a group of own links; its people keep their links and stand without a group. "
      "undo takes it back. Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM, "code": {"type": "string"}}, ["survey_id", "param", "code"],
      role="admin", read_only=False, scope=LINKS_SCOPE, title=("Gruppe der Links löschen", "Delete group of links"),
      rest=("DELETE", "/surveys/<sid:survey_id>/participant-links/<param>/groups/<code>"))
def delete_link_group(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    param = _param(survey, args["param"])
    if not any(g["code"] == args["code"] for g in link_groups.groups_of(survey, param["name"])):
        raise ToolError(de_en("Diese Gruppe gibt es nicht.", "This group does not exist."))
    result = editor_call("surveys.delete_value_group", survey, form={"param": param["name"], "code": args["code"]})
    return _changed(survey, result, param["name"])


@tool("set_link_target", "The target per person of own links (usable participations; 0: none) and whether a group "
      "that reached its target takes nobody more (stop_full_groups: then whoever opens a link of a full group sees "
      "the end \"Quote voll\"). Left out: stays. While the survey runs this steers who may take part: it goes into "
      "its course, as on the page; undo takes it back. Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM, "per_person": {"type": "integer"},
       "stop_full_groups": {"type": "boolean"}}, ["survey_id", "param"], role="admin", read_only=False,
      consequential=True, scope=LINKS_SCOPE, title=("Soll der Links setzen", "Set target of links"),
      rest=("PATCH", "/surveys/<sid:survey_id>/participant-links/target"))
def set_link_target(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    name = _param(survey, args["param"])["name"]
    per = args.get("per_person", link_groups.per_person(survey, name))
    if not isinstance(per, int) or per < 0:
        raise ToolError(de_en("„per_person“: eine ganze Zahl ab 0.", "“per_person”: a whole number from 0."))
    stop = args.get("stop_full_groups", link_groups.stop_on(survey, name))
    form = {"param": name, "per_person": str(per) if per else "", **({"stop": "1"} if stop else {})}
    return _changed(survey, editor_call("surveys.value_links_target", survey, form=form), name)


@tool("set_link_limit", "The maximum of completed participations per own link (0: none), as \"Höchstens N je Link\" "
      "on \"Datenerhebung\": a quota whose full links end with \"Quote voll\". While the survey runs this steers who "
      "may take part and goes into its course. Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM, "limit": {"type": "integer"}}, ["survey_id", "param", "limit"],
      role="admin", read_only=False, consequential=True, scope=LINKS_SCOPE,
      title=("Höchstzahl je Link setzen", "Set maximum per link"),
      rest=("PATCH", "/surveys/<sid:survey_id>/participant-links/limit"))
def set_link_limit(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    name = _param(survey, args["param"])["name"]
    limit = args.get("limit")
    if not isinstance(limit, int) or limit < 0:
        raise ToolError(de_en("„limit“: eine ganze Zahl ab 0.", "“limit”: a whole number from 0."))
    return _changed(survey, editor_call("surveys.limit_value_links", survey, form={"param": name, "limit": str(limit)}),
                    name)


@tool("set_overview_link", "The link \"Stand für alle\" of own links, as the button of that name on "
      "\"Datenerhebung\": one read-only dashboard link through which everyone who has it sees, without signing in, "
      "every group against its target and, by `show`, its people with their names (\"names\"), numbered as "
      "\"Person 1\", ... (\"anon\") or not at all (\"groups\"); never participation links or codes. A new one "
      "replaces the one before; \"off\" revokes it. The people must be told beforehand that everyone with the link "
      "sees their status (licence.md). Needs the scope links:write and the role admin.",
      {"survey_id": SURVEY_ID, "param": PARAM,
       "show": {"type": "string", "enum": [*link_groups.KINDS, "off"]}}, ["survey_id", "param", "show"],
      role="admin", read_only=False, consequential=True, scope=LINKS_SCOPE,
      title=("Link „Stand für alle“ setzen", "Set link “Status for everyone”"),
      rest=("PUT", "/surveys/<sid:survey_id>/participant-links/overview"))
def set_overview_link(agent, args):
    survey = survey_of(agent, args["survey_id"], "admin")
    name = _param(survey, args["param"])["name"]
    show = args.get("show")
    if show not in (*link_groups.KINDS, "off"):
        raise ToolError(de_en("„show“: names, anon, groups oder off.", "“show”: names, anon, groups or off."))
    if show == "off":
        return _changed(survey, editor_call("surveys.value_links_overview_withdraw", survey, form={"param": name}), name)
    return _changed(survey, editor_call("surveys.value_links_overview", survey, form={"param": name, "kind": show}),
                    name)


PARAMETERS = {"survey_id": INT, "parameters": ARR}
OUTPUTS = {
    "list_participant_links": answer(PARAMETERS),
    "add_participant_links": answer({**PARAMETERS, "added": ARR}, MESSAGES),
    "rename_participant_links": answer(PARAMETERS, MESSAGES),
    "save_link_group": answer(PARAMETERS, MESSAGES),
    "delete_link_group": answer(PARAMETERS, MESSAGES),
    "set_link_target": answer(PARAMETERS, MESSAGES),
    "set_link_limit": answer(PARAMETERS, MESSAGES),
    "set_overview_link": answer(PARAMETERS, MESSAGES),
}
for _name, _schema in OUTPUTS.items():
    TOOLS[_name].output = with_controls(TOOLS[_name], _schema)

