"""The request's side of the panel entry: the parameters a provider sent, kept for the participation."""
from flask import session

from app.panel import entry as panel_entry


def capture(survey, args, entry=False):
    """Read declared parameters from the entry URL. Returns (values, error message or None). entry: args are those
    of the link as it was opened (request.args); with signed entry links its signature is checked (BIZ-05)."""
    values, problems = {}, []
    if entry and panel_entry.entry_signed(survey):
        from flask import request

        if not panel_entry.entry_ok(survey, request.query_string.decode("latin-1"), request.base_url):
            problems.append(panel_entry.sign_config(survey)["entry_param"])
    for p in panel_entry.config(survey)["params"]:
        raw = panel_entry.clean_value(args.get(p["name"]))
        if not raw:
            if p.get("required"):
                problems.append(p["name"])
            continue
        if p.get("allowed") and raw not in p["allowed"]:
            problems.append(p["name"])
            continue
        values[p["name"]] = raw
    return values, (", ".join(problems) if problems else None)


def remember(survey, values):
    session[panel_entry._key(survey)] = values


def values(survey):
    return dict(session.get(panel_entry._key(survey)) or {})


def values_of(survey, response):
    """The parameters for a link out of the participation `response` (completion link, external section): a
    once-only value counts only while the stored participation still holds it. Another participation may have
    taken it over (entry._release_begun); this browser's session still has it then."""
    out = values(survey)
    if getattr(response, "id", None) is None:
        return out
    held = getattr(response, "params", None) or {}
    for name in panel_entry.once_names(survey):
        if name in out and held.get(name) != out[name]:
            out.pop(name)
    return out
