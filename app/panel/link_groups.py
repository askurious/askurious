"""Links per person in groups with a target (concept anwerbe-links-gruppensoll-konzept.md, Ralf 2026-12-07, E1-E13).

A seminar hands each student a link of their own ("Eigene Links für Personen oder Gruppen" on "Datenerhebung",
app/panel/entry.py); here the students form groups, and each person and each group has a target of usable
participations (completed and not marked by quality assurance, as group_counts counts them):

- survey.panel["value_target"] = {parameter: target per person}; a group's target is its members times that, unless
  the group has a target of its own.
- survey.panel["value_groups"] = {parameter: [{"code", "name", "values", "target"}]}: a value (a link) is in at most
  one group. The values in the links never change, so links handed out keep working whatever the groups do.
- On request a group that reached its target takes nobody more (entry.set_stop): a soft quota with tolerance 0 and a cell
  per group on the URL parameter alone, so whoever opens the link of a full group sees the end "Quote voll" at once
  (quotas.full_at_entry). Its end stands at the start of the flow and its calculation at the end of the survey:
  whoever began before the group was full finishes.

Names of people and of groups stay with the survey, as value_labels: never in a link, the data, a survey file or
a copy (there the groups are "Gruppe 1", "Gruppe 2", ...), and the period "Kennungen und Kontaktangaben" takes them
(entry.forget_names). Nothing here knows the request: the page passes what it read.
"""
import re

from app.lang import de_en

# This module reads and changes survey.panel alone and imports nothing of the app but the words (app/lang.py): the
# entry (app/panel/entry.py), the pages and the period of retention all use it without closing an import cycle
# (tests/platform/test_import_cycles.py). What needs the quotas (the stop, entry.set_stop) and the making of links
# (entry.add_links) is in entry.py.

MAX_GROUPS = 60
MAX_NAME = 100
MAX_TARGET = 100_000
OPEN = 1_000_000  # the target of a cell of the stop while nothing stops the group (no target, or stopping is off)
# the dashboard link "Stand für alle" (concept stand-fuer-alle/konzept.md, Ralf 2026-12-19): a BoardShare with this
# in link_group shows the status of every group and person of the parameter; its value says what it shows of people
ALL = "*"
KINDS = ("names", "anon", "groups")  # with names, as "Person 1", "Person 2", ..., or only the groups (E2)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clean_value(value):
    """A URL parameter as it is kept: one line of at most 100 characters, without control characters (texts
    show the value, and their formatting marks its places with such characters)."""
    return _CONTROL.sub("", value or "").strip()[:100]


def allowed_of(survey, param):
    """The values (the links) of the parameter, in their order."""
    return next((list(p.get("allowed") or []) for p in (survey.panel or {}).get("params") or []
                 if p.get("name") == param), [])


def value_labels(survey):
    """{parameter: {value: name}}: whom a value stands for, e.g. the student a link was made for. Only for the
    people of the survey: never in a link, the data, a survey file or a copy (concept "Werbelinks", 2026-10-08)."""
    return {name: dict(labels) for name, labels in ((survey.panel or {}).get("value_labels") or {}).items()
            if isinstance(labels, dict)}


def value_groups(survey):
    """{parameter: [{"code", "name", "values", "target"}]}: the groups of the links per person (a team of students
    with a target of its own). Their names are names of people's teams: only for the people of the survey, as
    value_labels."""
    out = {}
    for name, groups in ((survey.panel or {}).get("value_groups") or {}).items():
        if isinstance(groups, list):
            out[name] = [dict(g, values=list(g.get("values") or [])) for g in groups
                         if isinstance(g, dict) and g.get("code")]
    return out


def neutral_groups(groups):
    """The groups with their names replaced by "Gruppe 1", "Gruppe 2", ... (codes, values and targets stay): for a
    copy, a survey file and the period "Kennungen und Kontaktangaben" (entry.forget_names)."""
    return {name: [{**g, "name": de_en("Gruppe {n}", "Group {n}", n=k), "neutral": True} for k, g in enumerate(rows, 1)]
            for name, rows in groups.items()}


# --- reading ------------------------------------------------------------------------------------------------------

def groups_of(survey, param):
    """The groups of the parameter, their values limited to the links that exist."""
    allowed = set(allowed_of(survey, param))
    return [{**g, "values": [v for v in g["values"] if v in allowed]} for g in value_groups(survey).get(param, [])]


def counts_for(only, params):
    """Whether a participation with these URL parameters counts for `only`, (parameter, value) of a dashboard link:
    the value itself, or for the link of a group (E8) a tuple of the values of its links."""
    value = (params or {}).get(only[0])
    return value in only[1] if isinstance(only[1], tuple) else value == only[1]


def group_values(survey, param, code):
    """The values (links) of a group as a tuple, for the `only` of its dashboard link; None if the group is gone."""
    group = next((g for g in groups_of(survey, param) if g["code"] == code), None)
    return tuple(group["values"]) if group is not None else None


def group_status(survey, param, code, rows):
    """For the dashboard link of a group (E8): {"name", "members", "sum", "target"}: the usable participations of all
    its links against its target, never a name or a number of one member; None if the group is gone."""
    group = next((g for g in groups_of(survey, param) if g["code"] == code), None)
    if group is None:
        return None
    usable = {r["value"]: r["usable"] or 0 for r in rows if r["name"] == param and not r["rest"]}
    return {"name": group["name"], "members": len(group["values"]),
            "target": group_target(group, per_person(survey, param)),
            "sum": sum(usable.get(v, 0) for v in group["values"])}


def overview(survey, param, rows, kind):
    """For the link "Stand für alle" (E1-E14 of the concept): {"groups": [{"name", "members", "started", "completed",
    "usable", "target", "people": [...]}], "loose": [...], "total": {"started", "completed", "usable", "target",
    "groups", "reached"}}, a person {"name" (None without names), "number", "started", "completed", "usable",
    "target"}. In the order of the table on "Datenerhebung"; never the code of a link (a participation link can be
    built from it, E7) and never the row of the link for everyone. kind "anon" numbers the people across all groups,
    "groups" leaves them out (only the sums of the groups)."""
    own = {r["value"]: r for r in rows if r["name"] == param and not r["rest"]}
    labels = value_labels(survey).get(param, {}) if kind == "names" else {}
    per = per_person(survey, param)
    number = 0

    def person(value):
        nonlocal number
        number += 1
        row = own[value]
        return {"name": labels.get(value) or None, "number": number, "started": row["started"],
                "completed": row["completed"], "usable": row["usable"] or 0, "target": per}

    groups, placed = [], set()
    for group in groups_of(survey, param):
        values = [v for v in group["values"] if v in own]
        placed.update(values)
        people = [person(v) for v in values]
        groups.append({"name": group["name"], "members": len(values), "target": group_target(group, per),
                       **{k: sum(own[v][k] or 0 for v in values) for k in ("started", "completed", "usable")},
                       "people": people if kind != "groups" else []})
    loose = [person(v) for v in allowed_of(survey, param) if v in own and v not in placed]
    every = list(own.values())
    total = {k: sum(r[k] or 0 for r in every) for k in ("started", "completed", "usable")}
    total.update(target=sum(g["target"] for g in groups) + per * len(loose), groups=len(groups),
                 reached=sum(1 for g in groups if g["target"] and g["usable"] >= g["target"]))
    return {"groups": groups, "loose": loose if kind != "groups" else [], "total": total, "per": per}


def per_person(survey, param):
    """The target per person (usable participations), 0 for none."""
    raw = ((survey.panel or {}).get("value_target") or {}).get(param)
    return raw if isinstance(raw, int) and raw > 0 else 0


def group_target(group, per):
    """The target of a group: its own, else members times the target per person; 0 for none."""
    own = group.get("target")
    if isinstance(own, int) and own > 0:
        return own
    return len(group["values"]) * per


def stop_on(survey, param):
    """True if a group that reached its target takes nobody more."""
    return bool(((survey.panel or {}).get("value_stop") or {}).get(param))


def split_line(line):
    """("name", "group" or "") of a line of "Für wen?": a tab or a semicolon separates the group, as a table copied
    from a spreadsheet gives it."""
    for sep in ("\t", ";"):
        if sep in line:
            name, _, group = line.partition(sep)
            return clean_value(name), clean_value(group.split(sep)[0])[:MAX_NAME]
    return clean_value(line), ""


# --- the table on "Datenerhebung" (E6) ----------------------------------------------------------------------------

def sections(survey, rows, hide=None, names=True):
    """The rows of entry.group_counts as the table shows them: per parameter its groups ({"group": {code, name,
    members, target}, "rows": [...]}), then the links without a group ({"group": None, ...}), then the row of the link
    for everyone. Without groups one section per parameter, as the table was before. hide: what makes the rows fit
    for the person looking (surveys._hide_names), applied after they are sorted by their values; names=False: the
    groups as "Gruppe 1", ... (the role "Ansehen" sees no names)."""
    out = []
    params = []
    for row in rows:
        if row["name"] not in params:
            params.append(row["name"])
    for param in params:
        own = [r for r in rows if r["name"] == param]
        per = per_person(survey, param)
        placed = set()
        for group in groups_of(survey, param):
            members = [r for r in own if not r["rest"] and r["value"] in group["values"]]
            placed.update(group["values"])
            out.append({"group": {"code": group["code"], "name": group["name"], "members": len(members),
                                  "target": group_target(group, per), "own_target": group.get("target") or None,
                                  "values": group["values"], "key": f"{param}:{group['code']}",
                                  "started": sum(r["started"] for r in members),
                                  "completed": sum(r["completed"] for r in members)},
                        "rows": members, "param": param})
        rest = [r for r in own if r["rest"]]
        out.append({"group": None, "rows": [r for r in own if not r["rest"] and r["value"] not in placed], "param": param})
        out.append({"group": None, "rows": rest, "param": param})
    out = [s for s in out if s["rows"] or s["group"]]
    for k, section in enumerate([s for s in out if s["group"]], 1):
        if not names:
            section["group"]["name"] = de_en("Gruppe {n}", "Group {n}", n=k)
    return [{**s, "rows": hide(s["rows"]) if hide else s["rows"]} for s in out]


def people(survey, param):
    """[{"value", "label", "group"}] of the links of the parameter, for the dialog of a group (only for admins)."""
    labels = value_labels(survey).get(param, {})
    group_of = {v: g for g in groups_of(survey, param) for v in g["values"]}
    return [{"value": v, "label": labels.get(v, ""), "group": group_of.get(v)} for v in allowed_of(survey, param)]


def _person_state(usable, per, group_left):
    """What the column "Soll" says of a person: ("reached" | "missing" | "extra" | "covered" | "", n)."""
    if not per:
        return "", 0
    if usable > per:
        return "extra", usable - per
    if usable == per:
        return "reached", 0
    if group_left is not None and group_left <= 0:
        return "covered", 0
    return "missing", per - usable


def progress(survey, rows):
    """The sums and states for the table, from entry.group_counts with usable counts (fetched after the page):
    ({(parameter, value): {"state", "n", "target"}}, {"parameter:code": {"sum", "target", "pct", "state", "n"}})."""
    people, groups = {}, {}
    by_param = {}
    for row in rows:
        by_param.setdefault(row["name"], []).append(row)
    for param, own in by_param.items():
        per = per_person(survey, param)
        usable = {r["value"]: r["usable"] or 0 for r in own if not r["rest"]}
        left_of = {}
        for group in groups_of(survey, param):
            total, target = sum(usable.get(v, 0) for v in group["values"]), group_target(group, per)
            groups[f"{param}:{group['code']}"] = {
                "sum": total, "target": target, "pct": min(100, round(100 * total / target)) if target else 0,
                "state": ("reached" if total >= target else "missing") if target else "", "n": max(0, target - total)}
            for value in group["values"]:
                left_of[value] = target - total if target else None
        for value, n in usable.items():
            state, k = _person_state(n, per, left_of.get(value))
            people[(param, value)] = {"state": state, "n": k, "target": per}
    return people, groups


def person_status(survey, param, value, rows):
    """For the dashboard link of one person (E9): {"own", "target", "group": {"name", "members", "sum", "target"}
    or None}, or None when the person has neither a target nor a group. Only the person's own number and the sum of
    their group, never the names or numbers of the other members."""
    usable = {r["value"]: r["usable"] or 0 for r in rows if r["name"] == param and not r["rest"]}
    if value not in usable:
        return None
    per = per_person(survey, param)
    group = next((g for g in groups_of(survey, param) if value in g["values"]), None)
    if not per and group is None:
        return None
    out = {"own": usable[value], "target": per, "group": None}
    if group is not None:
        out["group"] = {"name": group["name"], "members": len(group["values"]), "target": group_target(group, per),
                        "sum": sum(usable.get(v, 0) for v in group["values"])}
    return out


def csv_columns(survey, rows):
    """{(parameter, value): [group, target per person, own usable, group usable, group target, reached]} for the
    list of links (E10); "reached" says "ja"/"nein" for the group if there is one, else for the person."""
    _, sums = progress(survey, rows)
    out = {}
    for param in {r["name"] for r in rows}:
        per = per_person(survey, param)
        group_of = {v: g for g in groups_of(survey, param) for v in g["values"]}
        for row in rows:
            if row["name"] != param or row["rest"]:
                continue
            group = group_of.get(row["value"])
            done = sums[f"{param}:{group['code']}"] if group else None
            target = done["target"] if done else per
            reached = (done["sum"] if done else row["usable"] or 0) >= target if target else None
            out[(param, row["value"])] = [
                group["name"] if group else "", per or "", row["usable"] or 0, done["sum"] if done else "",
                done["target"] or "" if done else "",
                "" if reached is None else de_en("ja", "yes") if reached else de_en("nein", "no")]
    return out


# --- changing (the caller commits) --------------------------------------------------------------------------------

def _store(survey, param, groups):
    stored = value_groups(survey)
    stored[param] = groups
    survey.panel = {**(survey.panel or {}), "value_groups": {k: v for k, v in stored.items() if v}}


def _new_code(groups):
    taken = {g["code"] for g in groups}
    return next(f"g{k}" for k in range(1, MAX_GROUPS + 2) if f"g{k}" not in taken)


def _group_named(groups, name):
    wanted = name.casefold()
    return next((g for g in groups if (g.get("name") or "").casefold() == wanted), None)


def assign(survey, param, codes, names):
    """The links just made (codes, in the order of the lines) into the groups their lines named (made if new; E3 of
    the concept; entry.add_links). Returns an error or None."""
    groups = value_groups(survey).get(param, [])
    for code, name in zip(codes, names, strict=False):
        if not name:
            continue
        group = _group_named(groups, name)
        if group is None:
            if len(groups) >= MAX_GROUPS:
                return de_en("Höchstens {n} Gruppen.", "At most {n} groups.", n=MAX_GROUPS)
            group = {"code": _new_code(groups), "name": name, "values": [], "target": None}
            groups.append(group)
        group["values"].append(code)
    _store(survey, param, groups)
    return None


def _target(raw):
    raw = (raw or "").strip()
    return min(int(raw), MAX_TARGET) if raw.isascii() and raw.isdigit() and len(raw) < 7 and int(raw) > 0 else None


def save_group(survey, param, code, name, values, target):
    """A group made ("+ Gruppe", code empty) or changed ("bearbeiten"): its name, its members (taken out of any other
    group) and its own target (text; empty: members times the target per person). Returns (group, error)."""
    name = clean_value(name)[:MAX_NAME]
    if not name:
        return None, de_en("Bitte einen Namen für die Gruppe angeben.", "Please enter a name for the group.")
    allowed = allowed_of(survey, param)
    if not allowed:
        return None, de_en("Diese Links gibt es nicht (mehr).", "These links do not exist (any more).")
    groups = value_groups(survey).get(param, [])
    group = next((g for g in groups if g["code"] == code), None) if code else None
    if code and group is None:
        return None, de_en("Diese Gruppe gibt es nicht mehr.", "This group no longer exists.")
    other = _group_named([g for g in groups if g is not group], name)
    if other is not None:
        return None, de_en("Eine Gruppe „{name}“ gibt es schon.", "There is a group “{name}” already.", name=name)
    if group is None:
        if len(groups) >= MAX_GROUPS:
            return None, de_en("Höchstens {n} Gruppen.", "At most {n} groups.", n=MAX_GROUPS)
        group = {"code": _new_code(groups), "values": []}
        groups.append(group)
    members = [v for v in allowed if v in set(values)]
    for g in groups:
        if g is not group:
            g["values"] = [v for v in g["values"] if v not in members]
    group.pop("neutral", None)  # named again after the period took the name (entry.forget_names)
    group.update(name=name, values=members, target=_target(target))
    _store(survey, param, groups)
    return group, None


def delete_group(survey, param, code):
    """Take a group away; its people keep their links and stand without a group. Returns its name, or None."""
    groups = value_groups(survey).get(param, [])
    group = next((g for g in groups if g["code"] == code), None)
    if group is None:
        return None
    _store(survey, param, [g for g in groups if g is not group])
    return group.get("name") or code


def set_per_person(survey, param, raw):
    """"Soll je Person" (E4): text, empty or 0 for none."""
    stored = dict((survey.panel or {}).get("value_target") or {})
    n = _target(raw)
    if n:
        stored[param] = n
    else:
        stored.pop(param, None)
    survey.panel = {**(survey.panel or {}), "value_target": stored}
