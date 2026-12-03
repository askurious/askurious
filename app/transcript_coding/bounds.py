"""Interviews kodieren: the limits of a coded passage moved (Drag-and-drop concept, E4).

A click on a coded passage of one's own (the team: every one) shows a grip at its start and at its end; dragging one
moves that limit, snapped to whole words (`view.snap`), and Shift+arrow / Shift+Alt+arrow does the same by keyboard
(app/static/transcript_coding_code.js). The passage keeps its id, category, author, memos and its use as anchor or
further example, whose quote follows (as after a correction, `correction._follow`). The limits are those of the
transcript as it stands: a passage that was adjusted after a correction loses that note, now it was set by hand.
Each change is one entry "resized" in the history of the analysis, which "Rückgängig" in the status line takes back
while the passage is still where it was put (`back`). Reading members see no grips; the route refuses them as well
(view.may_change). In blind double coding only one's own passages are visible, so only they can be changed."""
from app.extensions import db
from app.lang import de_en
from app.models import CodingCategory, Response, Survey, utcnow
from app.transcript_coding import view
from app.transcript_coding.base import _event
from app.transcript_coding.correction import _follow
from app.transcript_coding.view import _store

KIND = "resized"


def find(project, who, row, coding_id):
    """The coding as the page shows it (placed in the current transcript, visible to `who`), or None."""
    shown, _ = view.placed(row, project, who)
    return next((c for c in shown if c.get("id") == coding_id), None)


def _span(text, start, end):
    try:
        return view.snap(text, start, end)
    except (TypeError, ValueError):
        return None


def _put(project, row, coding_id, start, end, quote, stamp):
    """Store the passage at start:end with `quote`; the anchors and examples that quote it follow."""
    def change(items):
        out = []
        for c in items:
            if c.get("id") == coding_id and c.get("project") == project.id:
                c = {**{k: v for k, v in c.items() if k not in ("adjusted", "resized")}, "start": start, "end": end,
                     "quote": quote, **({"resized": stamp} if stamp else {})}
            out.append(c)
        return out

    _store(row, change)
    _follow(db.session.get(Survey, project.survey_id), row, {coding_id: quote})


def resize(project, who, row, found, start, end):
    """New limits for the coding `found` (from `find`). Returns (coding, event, problem); the caller commits."""
    text = view.transcript(row)
    span = _span(text, start, end)
    if span is None:
        return None, None, de_en("Bitte eine Textstelle markieren.", "Please mark a passage.")
    if span == (found["start"], found["end"]):
        return None, None, de_en("Die Grenzen sind unverändert.", "The limits are unchanged.")
    quote = text[span[0]:span[1]]
    if len(quote) > view.QUOTE_MAX:
        return None, None, de_en("Die Stelle ist zu lang (höchstens {n} Zeichen).", "The passage is too long (at most {n} characters).",
                                 n=view.QUOTE_MAX)
    cat_id = found.get("orig", found.get("cat"))
    if any(c.get("id") != found["id"] and c.get("cat") == cat_id and c.get("by") == found.get("by")
           and (c.get("start"), c.get("end")) == span for c in view.codings(row, project.id)):
        return None, None, de_en("Diese Stelle hat diese Kategorie schon.", "This passage already has this category.")
    now = utcnow().isoformat(timespec="seconds")
    _put(project, row, found["id"], span[0], span[1], quote, now)
    cat = db.session.get(CodingCategory, found.get("cat") or 0)
    label = (row.interview or {}).get("label") or str(row.id)
    event = _event(project, who, KIND, cat, {
        "interview": row.id, "coding": found["id"], "name": cat.name if cat else "",
        "from": [found["start"], found["end"], found.get("quote") or ""], "to": [span[0], span[1], quote],
        "author": found.get("by"), "author_name": found.get("by_name", ""),
        "where": view.spot(label, text, span[0])})
    moved = {**found, "start": span[0], "end": span[1], "quote": quote, "resized": now}
    moved.pop("adjusted", None)
    return moved, event, None


def may_take_back(who, event):
    """Its changer (from the status line), the author of the passage or the team."""
    return who.team or who.key in (event.actor_key, (event.data or {}).get("author"))


def back(project, who, event):
    """Take back new limits (`resize`) while the passage is still where they put it. Returns (coding, problem); the
    caller checks the event and the rights first and commits."""
    data = event.data or {}
    if data.get("undone"):
        return None, de_en("Schon zurückgenommen.", "Already taken back.")
    row = db.session.get(Response, data.get("interview") or 0)
    found = find(project, who, row, data.get("coding")) if row is not None else None
    after, before = data.get("to") or [], data.get("from") or []
    if found is None or len(before) != 3 or [found["start"], found["end"], found.get("quote")] != after:
        return None, de_en("Die Stelle wurde seither geändert.", "The passage was changed since.")
    text = view.transcript(row)
    if text[before[0]:before[1]] != before[2]:
        return None, de_en("Der Text an der alten Stelle wurde seither geändert.", "The text at the old place was changed since.")
    _put(project, row, found["id"], before[0], before[1], before[2], None)
    event.data = {**data, "undone": True}
    moved = {**found, "start": before[0], "end": before[1], "quote": before[2]}
    moved.pop("resized", None)
    return moved, None
