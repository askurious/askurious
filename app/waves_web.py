"""The request's side of waves: the report of the page."""
from flask import request
from app import heavy
from app.wave_list import MAX_LABEL, of  # noqa: F401 - waves.of: the list of waves, kept apart from the pages
from app import waves


def page_report(user, survey):
    """The matching report for the Export page (?waves=report), or None. Counted from the codes alone, in a place for
    heavy evaluations (audit 2026-10-10, A2 and P3); {"busy": True} when none became free."""
    if request.args.get("waves") != "report" or not of(survey) or not waves.may_download(user, survey):
        return None
    rows = [r for r in waves.view(user, survey)["rows"] if not r["problem"]]
    if len(rows) < 2:
        return None
    if not heavy.hold():
        return {"busy": True}
    tolerant = request.args.get("tolerant") == "1"
    persons = waves.link([waves._codes(r["survey"]) for r in rows], list(waves.scheme(rows[0]["survey"])), tolerant)
    return {"report": waves.report(persons, len(rows)), "waves": rows, "tolerant": tolerant}
