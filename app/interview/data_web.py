"""The request's side of interview data: the interview the request names, saving and the way back."""
from flask import abort, request, url_for

from app.extensions import db
from app.interview import data
from app.models import Response, utcnow


def interview_row(survey, rid):
    """The interview `rid` of the guide, or 404."""
    row = db.session.get(Response, rid)
    if row is None or row.survey_id != survey.id or row.interview is None:
        abort(404)
    return row


def save(survey, row, payload):
    """Store what the interview view sent: states, ticks, notes, the note on the whole interview, time marks and the
    clock. Without "note" (a page or offline copy from before 2026-10-30) the stored note stays."""
    if not isinstance(payload, dict):
        abort(400)
    items = data.guide_items(survey)
    ticks = {t for t in payload.get("ticks") or [] if isinstance(t, str)}
    states = payload.get("states") if isinstance(payload.get("states"), dict) else {}
    notes = payload.get("notes") if isinstance(payload.get("notes"), dict) else {}
    fits = payload.get("fits") if isinstance(payload.get("fits"), dict) else {}
    by = payload.get("by") if isinstance(payload.get("by"), dict) else {}  # "skipped" by a filter (E5)
    answers = dict(row.answers or {})
    for key, item in items.items():
        aspects = [rid for rid in (item.config or {}).get("aspects", []) if f"{key}:aspects:{rid}" in ticks]
        probes = [rid for rid in (item.config or {}).get("probe", []) if f"{key}:probe:{rid}" in ticks]
        note = str(notes.get(key) or "")[:data.MAX_NOTE].strip()
        state = states.get(key) if states.get(key) in data.STATES else None
        fit = {rid: fits[f"{key}:{rid}"] == "yes" for rid in (item.config or {}).get("probe", [])
               if fits.get(f"{key}:{rid}") in ("yes", "no")}
        if state or aspects or probes or note or fit:
            answers[key] = {"state": state, "aspects": aspects, "probes": probes, "note": note, **({"fits": fit} if fit else {}),
                            **({"by": "filter"} if state == "skipped" and by.get(key) == "filter" else {})}
        else:
            answers.pop(key, None)
    marks = []
    for m in (payload.get("marks") or [])[:data.MAX_MARKS]:
        if isinstance(m, dict) and isinstance(m.get("t"), (int, float)) and 0 <= m["t"] < 86400:
            marks.append({"t": int(m["t"]), "item": str(m.get("item") or "") if str(m.get("item") or "") in items else "",
                          "text": " ".join(str(m.get("text") or "").split())[:300]})
    blocks = payload.get("blocks") if isinstance(payload.get("blocks"), dict) else {}
    elapsed = payload.get("elapsed") if data._finite(payload.get("elapsed")) else 0
    row.answers = answers
    row.interview = {**(row.interview or {}), "marks": sorted(marks, key=lambda m: m["t"]),
                     "elapsed": max(0, min(int(elapsed // 1000), 86400)),
                     "blocks": {str(k): max(0, min(int(v // 1000), 86400)) for k, v in blocks.items()
                                if str(k).isdigit() and data._finite(v)},
                     # when the clock was sent and whether it ran: the recording device starts its part from it
                     "clock_at": utcnow().isoformat(timespec="seconds"), "running": bool(payload.get("running"))}
    if "note" in payload:
        note = str(payload.get("note") or "")[:data.MAX_GENERAL_NOTE].strip()
        if note:
            row.interview["note"] = note
        else:
            row.interview.pop("note", None)
    row.last_active_at = utcnow()


def back_url(survey, rid=None):
    """Where an action on a row of "Geführte Interviews" leads back to: the same filters, order and page (the form's
    `back`, _listing.keep, or ?back= on the pages of one row) and the row itself, or the list when the row is gone, so the page does not jump to its top
    (Ralf 2026-11-10)."""
    from app.tables import back_args

    anchor = f"iv-{rid}" if rid else "gefuehrt"
    return url_for("interview_data.index", code=survey.code, **back_args(request.values.get("back")), _anchor=anchor)
