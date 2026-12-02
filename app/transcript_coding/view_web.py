"""The request's side of the coding view: the row the request names, removing and recoding."""
from flask import abort

from app.extensions import db
from app.lang import de_en
from app.models import Response
from app.transcript_coding import view
from app.transcript_coding.base import has_transcript, live


def _row(project, who, rid):
    row = db.session.get(Response, rid)
    if row is None or row.survey_id != project.survey_id or row.interview is None:
        abort(404)
    from app.transcript_coding.base import sees

    if not sees(project, who, row) or not has_transcript(row):  # this row only, not the list of all (sees)
        abort(404)
    return row


def remove(project, who, row, coding_id):
    """Remove a coding: its author or the team. The category's anchor goes with it."""
    found = next((c for c in view.codings(row, project.id) if c.get("id") == coding_id), None)
    if found is None:
        abort(404)
    if not view.may_change(project, who, found):
        abort(403)
    view._store(row, lambda items: [c for c in items if c.get("id") != coding_id])
    from app.transcript_coding import memos as transcript_coding_memos

    transcript_coding_memos.forget_coding(project, row, coding_id)  # its memos go with it
    view.forget_moves([project.id], coding=coding_id)
    for cat in live(project):
        if (cat.anchor or {}).get("coding") == coding_id:
            cat.anchor = None
        if any(isinstance(e, dict) and e.get("coding") == coding_id for e in cat.examples or []):
            cat.examples = [e for e in cat.examples if e.get("coding") != coding_id] or None


def recode_back(project, who, event):
    """Take back a passage moved (`recode`): it goes back to its old category while that still stands and the passage
    is still where it was moved to; an anchor or example slot it had comes back when it is still free. Its mover (from
    the status line), the author of the passage (from the notices) or the team. Returns (coding, problem)."""
    from app.transcript_coding.base import resolver

    data = event.data or {}
    if event.kind != "recoded" or event.project_id != project.id:
        abort(404)
    if data.get("undone"):
        return None, de_en("Schon zurückgenommen.", "Already taken back.")
    if not (who.team or who.key in (event.actor_key, data.get("author"))):
        abort(403)
    row = db.session.get(Response, data.get("interview") or 0)
    found = next((c for c in view.codings(row, project.id) if c.get("id") == data.get("coding")), None) if row is not None else None
    if found is None or found.get("cat") != data.get("to"):
        return None, de_en("Die Stelle wurde seither geändert.", "The passage was changed since.")
    back = view._target(project, resolver(project)(data.get("from")))
    if back is None:
        return None, de_en("Die alte Kategorie gibt es nicht mehr.", "The old category no longer exists.")
    moved = {**{k: v for k, v in found.items() if k != "recoded"}, "cat": back.id}
    view._store(row, lambda items: [moved if c.get("id") == found["id"] and c.get("project") == project.id else c for c in items])
    quote = {"interview": row.id, "coding": found["id"], "quote": (found.get("quote") or "")[:view.QUOTE_MAX],
             "label": (row.interview or {}).get("label", "")}
    if back.id in (data.get("anchor") or []) and not back.anchor:
        back.anchor = quote
    if back.id in (data.get("examples") or []) and len(back.examples or []) < view.EXAMPLES:
        back.examples = list(back.examples or []) + [quote]
    event.data = {**data, "undone": True}
    db.session.commit()
    return moved, None
