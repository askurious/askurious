"""The pages of app/transcript_coding/view.py (routes on the blueprint it imports). Its logic stays in app/transcript_coding/view.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import abort, jsonify, render_template, request, url_for

from app.extensions import db
from app.lang import de_en
from app.models import CodingCategory, CodingEvent, Survey, utcnow
from app.transcript_coding import bounds as transcript_coding_bounds
from app.transcript_coding import view as transcript_coding_view
from app.transcript_coding import view_web as transcript_coding_view_web
from app.transcript_coding.base import (
    _in,
    create,
    has_transcript,
    interviews,
    may_edit,
    signed_in_or_coder,
    similar,
    tree,
)
from app.transcript_coding.pages import bp


def reassign(project, who, row, coding_id, start, end):
    """"Neu zuordnen": a new place for a coding (one that can no longer be placed), kept as it is otherwise: its id,
    category, author, memos, anchor and further examples (their quote follows). Its author or the team, and only a
    coding the actor sees (blind double coding). Returns (coding, problem)."""
    from app.transcript_coding import double as transcript_coding_double

    found = next((c for c in transcript_coding_double.visible(project, who, row, transcript_coding_view.codings(row, project.id))
                  if c.get("id") == coding_id), None)
    if found is None:
        abort(404)
    if not transcript_coding_view.may_change(project, who, found):
        abort(403)
    text = transcript_coding_view.transcript(row)
    try:
        span = transcript_coding_view.snap(text, start, end)
    except (TypeError, ValueError):
        span = None
    if span is None:
        return None, de_en("Bitte eine Textstelle markieren.", "Please mark a passage.")
    quote = text[span[0]:span[1]]
    if len(quote) > transcript_coding_view.QUOTE_MAX:
        return None, de_en("Die Stelle ist zu lang (höchstens {n} Zeichen).", "The passage is too long (at most {n} characters).", n=transcript_coding_view.QUOTE_MAX)
    now = utcnow().isoformat(timespec="seconds")
    moved = {**{k: v for k, v in found.items() if k != "adjusted"}, "start": span[0], "end": span[1], "quote": quote,
             "reassigned": now}

    def change(items):
        return [moved if c.get("id") == coding_id and c.get("project") == project.id else c for c in items]

    transcript_coding_view._store(row, change)
    from app.transcript_coding.correction import _follow

    _follow(db.session.get(Survey, project.survey_id), row, {coding_id: quote})
    db.session.commit()
    return moved, None


def recode(project, who, row, coding_id, cat_id, sure=False):
    """"Andere Kategorie …" and dragging a coded passage onto a category (feedback 2026-11-06, P8): the passage goes
    to another category and keeps its place, author, memos and id. Its author or the team, as "Entfernen"; a passage
    of someone else shows in their notices. Was it the anchor or a further example of its category, that goes, so it
    asks first (`sure`). One entry in the history, to be taken back (`recode_back`).
    Returns (coding, event, problem, question)."""
    from app.transcript_coding import double as transcript_coding_double
    from app.transcript_coding.base import _event, resolver

    found = next((c for c in transcript_coding_double.visible(project, who, row, transcript_coding_view.codings(row, project.id))
                  if c.get("id") == coding_id), None)
    if found is None:
        abort(404)
    if not transcript_coding_view.may_change(project, who, found):
        abort(403)
    target = transcript_coding_view._target(project, cat_id)
    if target is None:
        return None, None, de_en("Bitte eine Kategorie wählen.", "Please choose a category."), None
    old = db.session.get(CodingCategory, resolver(project)(found.get("cat")) or 0)
    if old is not None and old.id == target.id:
        return None, None, de_en("Die Stelle hat diese Kategorie schon.", "The passage already has this category."), None
    if any(c.get("cat") == target.id and c.get("start") == found.get("start") and c.get("end") == found.get("end")
           and c.get("by") == found.get("by") for c in transcript_coding_view.codings(row, project.id)):
        return None, None, de_en("Diese Stelle hat diese Kategorie schon.", "This passage already has this category."), None
    anchor_of, example_of = transcript_coding_view._examples_of(project, coding_id)
    if (anchor_of or example_of) and not sure:
        what = (de_en("Ankerbeispiel", "anchor example") if anchor_of else de_en("weiteres Beispiel", "further example"))
        return None, None, None, de_en("Die Stelle ist {what} von „{name}“; das entfällt dort. Trotzdem verschieben?",
                                       "The passage is the {what} of “{name}”; it will no longer be. Move it anyway?",
                                       what=what, name=(anchor_of or example_of)[0].name)
    moved = {**found, "cat": target.id, "recoded": utcnow().isoformat(timespec="seconds")}
    transcript_coding_view._store(row, lambda items: [moved if c.get("id") == coding_id and c.get("project") == project.id else c for c in items])
    for cat in anchor_of:
        cat.anchor = None
    for cat in example_of:
        cat.examples = [e for e in cat.examples if not (isinstance(e, dict) and e.get("coding") == coding_id)] or None
    label = (row.interview or {}).get("label") or str(row.id)
    where = transcript_coding_view.place(transcript_coding_view.transcript(row), found)
    event = _event(project, who, "recoded", target, {
        "interview": row.id, "coding": coding_id, "from": found.get("cat"), "from_name": old.name if old else "",
        "to": target.id, "to_name": target.name, "author": found.get("by"), "author_name": found.get("by_name", ""),
        "quote": (found.get("quote") or "")[:200], "where": transcript_coding_view.spot(label, transcript_coding_view.transcript(row), where[0]) if where else label,
        "anchor": [c.id for c in anchor_of], "examples": [c.id for c in example_of]})
    db.session.commit()
    return moved, event, None, None


def remove_mark(project, who, row, mark_id):
    found = next((h for h in transcript_coding_view.marks(row, project.id) if h.get("id") == mark_id), None)
    if found is None:
        abort(404)
    if not (who.team or found.get("by") == who.key):
        abort(403)
    transcript_coding_view._store_marks(row, lambda items: [h for h in items if not (isinstance(h, dict) and h.get("id") == mark_id)])


def set_anchor(project, who, row, coding_id):
    """Make a coded passage the anchor example of its category (whoever may change the category)."""
    found = next((c for c in transcript_coding_view.codings(row, project.id) if c.get("id") == coding_id), None)
    if found is None:
        abort(404)
    from app.transcript_coding.base import resolver

    cat = db.session.get(CodingCategory, resolver(project)(found.get("cat")) or 0)
    if cat is None or cat.project_id != project.id:
        abort(404)
    if not may_edit(project, cat, who):
        return de_en("Das Ankerbeispiel wählt, wer die Kategorie ändern darf.", "The anchor example is chosen by whoever may change the category.")
    cat.anchor = {"interview": row.id, "coding": coding_id, "quote": found.get("quote", "")[:transcript_coding_view.QUOTE_MAX],
                  "label": (row.interview or {}).get("label", "")}
    cat.updated_at = utcnow()
    db.session.commit()
    return None


def toggle_example(project, who, row, coding_id):
    """Make a coded passage a further example of its category, or no longer one (whoever may change the category);
    at most EXAMPLES. Returns (chosen now, problem)."""
    found = next((c for c in transcript_coding_view.codings(row, project.id) if c.get("id") == coding_id), None)
    if found is None:
        abort(404)
    from app.transcript_coding.base import resolver

    cat = db.session.get(CodingCategory, resolver(project)(found.get("cat")) or 0)
    if cat is None or cat.project_id != project.id:
        abort(404)
    if not may_edit(project, cat, who):
        return False, de_en("Die Beispiele wählt, wer die Kategorie ändern darf.", "The examples are chosen by whoever may change the category.")
    chosen = [e for e in (cat.examples or []) if isinstance(e, dict)]
    if any(e.get("coding") == coding_id for e in chosen):
        cat.examples = [e for e in chosen if e.get("coding") != coding_id] or None
        now = False
    else:
        if len(chosen) >= transcript_coding_view.EXAMPLES:
            return False, de_en("Höchstens {n} weitere Beispiele; bitte erst eines entfernen.",
                                "At most {n} further examples; please remove one first.", n=transcript_coding_view.EXAMPLES)
        cat.examples = chosen + [{"interview": row.id, "coding": coding_id, "quote": found.get("quote", "")[:transcript_coding_view.QUOTE_MAX],
                                  "label": (row.interview or {}).get("label", "")}]
        now = True
    cat.updated_at = utcnow()
    db.session.commit()
    return now, None


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/spots")
@signed_in_or_coder
def category_spots(code, pid, cid):
    """The passages of one category over the interviews the actor sees, for the side of the coding view: a click on a
    category shows them below it (feedback 2026-11-06, "darin arbeiten"); each opens its interview at the passage."""
    from app.transcript_coding.review import all_codings

    survey, project, who = _in(code, pid)
    rows = [(r, c) for r, c in all_codings(project, who) if c.get("cat") == cid]
    out = []
    for r, c in rows[:transcript_coding_view.SPOTS]:
        label = (r.interview or {}).get("label", str(r.id))
        out.append({"rid": r.id, "id": c.get("id"), "start": c.get("start"), "end": c.get("end"),
                    "where": transcript_coding_view.spot(label, transcript_coding_view.transcript(r), c["start"]), "quote": transcript_coding_view.clean_quote(c.get("quote"))[:200],
                    "url": url_for("transcript_coding.page", code=survey.code, pid=project.id, rid=r.id,
                                   at=f"{c['start']}-{c['end']}")})
    return jsonify(ok=True, spots=out, total=len(rows),
                   all_url=url_for("transcript_coding.passages", code=survey.code, pid=project.id, cat=cid))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>")
@signed_in_or_coder
def page(code, pid, rid):
    from app.transcript_coding import ai as transcript_coding_ai
    from app.transcript_coding import double as transcript_coding_double
    from app.transcript_coding import memos as transcript_coding_memos
    from app.transcript_coding import review as transcript_coding_review

    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    memos = transcript_coding_memos.visible(project, who, rid=row.id)
    ok, lost = transcript_coding_view.placed(row, project, who)
    rows = [r for r in interviews(project, who) if has_transcript(r)]
    ids = [r.id for r in rows]
    at = ids.index(row.id) if row.id in ids else -1
    nxt = rows[at + 1] if 0 <= at < len(rows) - 1 else None
    prev = rows[at - 1] if at > 0 else None
    data = transcript_coding_view.page_data(project, who, row)
    names = {c["id"]: c["name"] for c in data["categories"]}
    return render_template("transcript_coding/code.html", survey=survey, project=project, who=who, row=row, tc_data=data,
                           text=data["text"], line_pos=data["pos"], placed=data["codings"],
                           lost=[{**transcript_coding_view.json_coding(c, project, who), "name": names.get(c.get("cat"), "")} for c in lost],
                           nxt=nxt, prev=prev, may_main=who.team or not project.mains_fixed,
                           notices=transcript_coding_review.notices(project, who),
                           ai_on_state=transcript_coding_ai.state(project, who),  # includes ai_on() (app/ai_access.py)
                           ai_checked=transcript_coding_ai.checked(row),
                           sections=len(transcript_coding_ai.sections(transcript_coding_view.transcript(row))),
                           double=transcript_coding_double.assignment(project, row.id),
                           blind=transcript_coding_double.blind_for(project, who, row.id),
                           double_done=transcript_coding_double.finished(transcript_coding_double.assignment(project, row.id)),
                           memos=[transcript_coding_memos.as_json(m, who) for m in memos],
                           memo_counts=transcript_coding_memos.counts(memos))


def _payload():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else request.form


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings", methods=["POST"])
@signed_in_or_coder
def code_passage(code, pid, rid):
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    data = _payload()
    try:
        start, end, cat = int(data.get("start")), int(data.get("end")), int(data.get("cat"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error=de_en("Bitte eine Textstelle markieren.", "Please mark a passage.")), 400
    coding, problem = transcript_coding_view.add(project, who, row, start, end, cat)
    if problem:
        return jsonify(ok=False, error=problem), 400
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(coding, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/delete", methods=["POST"])
@signed_in_or_coder
def uncode(code, pid, rid, cid):
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    transcript_coding_view_web.remove(project, who, row, cid)
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/place", methods=["POST"])
@signed_in_or_coder
def place_again(code, pid, rid, cid):
    """"Neu zuordnen" in the list "Nicht mehr zuzuordnen": the passage marked now becomes the place of the coding."""
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    data = _payload()
    try:
        start, end = int(data.get("start")), int(data.get("end"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error=de_en("Bitte eine Textstelle markieren.", "Please mark a passage.")), 400
    coding, problem = reassign(project, who, row, cid, start, end)
    if problem:
        return jsonify(ok=False, error=problem), 400
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(coding, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/recode", methods=["POST"])
@signed_in_or_coder
def recode_passage(code, pid, rid, cid):
    """"Andere Kategorie …" and dropping a coded passage on a category of the side (JSON)."""
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    data = _payload()
    try:
        cat = int(data.get("cat"))
    except (TypeError, ValueError):
        cat = None
    moved, event, problem, question = recode(project, who, row, cid, cat, sure=bool(data.get("sure")))
    if question:
        return jsonify(ok=False, ask=question)
    if problem:
        return jsonify(ok=False, error=problem), 400
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(moved, project, who), event=event.id,
                   undo_url=url_for("transcript_coding.recode_undo", code=survey.code, pid=project.id, eid=event.id))

@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/bounds", methods=["POST"])
@signed_in_or_coder
def bound_passage(code, pid, rid, cid):
    """The grips at the start and end of a coded passage and Shift+arrow (Drag-and-drop concept, E4): new limits,
    snapped to whole words (JSON, with the address of "Rückgängig")."""
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    found = transcript_coding_bounds.find(project, who, row, cid)
    if found is None:
        abort(404)
    if who.reads or not transcript_coding_view.may_change(project, who, found):
        abort(403)
    data = _payload()
    moved, event, problem = transcript_coding_bounds.resize(project, who, row, found, data.get("start"), data.get("end"))
    if problem:
        return jsonify(ok=False, error=problem), 400
    db.session.commit()
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(moved, project, who),
                   undo_url=url_for("transcript_coding.bound_undo", code=survey.code, pid=project.id, eid=event.id))


@bp.route("/<code>/interviews/coding/<int:pid>/resized/<int:eid>/undo", methods=["POST"])
@signed_in_or_coder
def bound_undo(code, pid, eid):
    """"Rückgängig" in the status line after the limits of a passage were moved (JSON)."""
    survey, project, who = _in(code, pid)
    event = db.session.get(CodingEvent, eid)
    if event is None or event.kind != transcript_coding_bounds.KIND or event.project_id != project.id:
        abort(404)
    if who.reads or not transcript_coding_bounds.may_take_back(who, event):
        abort(403)
    moved, problem = transcript_coding_bounds.back(project, who, event)
    if problem:
        return jsonify(ok=False, error=problem), 400
    db.session.commit()
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(moved, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/highlights", methods=["POST"])
@signed_in_or_coder
def bold_passage(code, pid, rid):
    """"Fett" in the list of a marked passage (JSON)."""
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    data = _payload()
    try:
        start, end = int(data.get("start")), int(data.get("end"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error=de_en("Bitte eine Textstelle markieren.", "Please mark a passage.")), 400
    mark, problem = transcript_coding_view.add_mark(project, who, row, start, end)
    if problem:
        return jsonify(ok=False, error=problem), 400
    return jsonify(ok=True, mark=mark)


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/highlights/<hid>/delete", methods=["POST"])
@signed_in_or_coder
def unbold_passage(code, pid, rid, hid):
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    remove_mark(project, who, row, hid)
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/<code>/interviews/coding/<int:pid>/keys", methods=["POST"])
@signed_in_or_coder
def set_keys(code, pid):
    """"Taste" at a category of the side (JSON): {slot: "1".."9", cat: id or ""}."""
    survey, project, who = _in(code, pid)
    data = _payload()
    try:
        cat = int(data.get("cat")) if data.get("cat") not in (None, "") else None
    except (TypeError, ValueError):
        cat = None
    result = transcript_coding_view.set_key(project, who, str(data.get("slot") or ""), cat)
    if isinstance(result, str):
        return jsonify(ok=False, error=result), 400
    return jsonify(ok=True, keys=result)


@bp.route("/<code>/interviews/coding/<int:pid>/recoded/<int:eid>/undo", methods=["POST"])
@signed_in_or_coder
def recode_undo(code, pid, eid):
    """"Rückgängig" in the status line after a passage was moved (JSON)."""
    survey, project, who = _in(code, pid)
    event = db.session.get(CodingEvent, eid)
    if event is None:
        abort(404)
    moved, problem = transcript_coding_view_web.recode_back(project, who, event)
    if problem:
        return jsonify(ok=False, error=problem), 400
    return jsonify(ok=True, coding=transcript_coding_view.json_coding(moved, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/anchor", methods=["POST"])
@signed_in_or_coder
def anchor(code, pid, rid, cid):
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    problem = set_anchor(project, who, row, cid)
    if problem:
        return jsonify(ok=False, error=problem), 403
    return jsonify(ok=True)


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/codings/<cid>/example", methods=["POST"])
@signed_in_or_coder
def example(code, pid, rid, cid):
    """"Als weiteres Beispiel" / "Kein Beispiel mehr" in the coding view."""
    survey, project, who = _in(code, pid)
    row = transcript_coding_view_web._row(project, who, rid)
    now, problem = toggle_example(project, who, row, cid)
    if problem:
        return jsonify(ok=False, error=problem), 403
    return jsonify(ok=True, chosen=now)


@bp.route("/<code>/interviews/coding/<int:pid>/categories/quick", methods=["POST"])
@signed_in_or_coder
def quick_category(code, pid):
    """A new category from the coding view (JSON): the similar ones first, as in the dialog of the analysis."""
    survey, project, who = _in(code, pid)
    data = _payload()
    name = str(data.get("name") or "")
    alike = similar(project, name)
    if alike and not data.get("anyway"):
        return jsonify(ok=False, similar=[{"id": c.id, "name": c.name} for c, _s in alike],
                       error=de_en("Es gibt schon ähnliche Kategorien.", "There are similar categories already."))
    try:
        parent = int(data.get("parent")) if data.get("parent") not in (None, "") else None
    except (TypeError, ValueError):
        parent = None
    from app.transcript_coding.base import after_value

    cat, problem = create(project, who, str(data.get("kind") or CodingCategory.SUB), name, str(data.get("definition") or ""),
                          str(data.get("delimitation") or ""), parent, after=after_value(data.get("after")))
    if problem:
        db.session.rollback()
        return jsonify(ok=False, error=problem), 400
    db.session.commit()
    from app.transcript_coding.base import MAX_DEPTH

    tree(project)
    parent_cat = db.session.get(CodingCategory, cat.parent_id) if cat.parent_id else None
    level = getattr(cat, "level", 1)
    return jsonify(ok=True, category={"id": cat.id, "name": cat.name, "kind": cat.kind,
                                      "parent": getattr(parent_cat, "path", "") if parent_cat else "", "parent_id": cat.parent_id,
                                      "colour": cat.colour or getattr(parent_cat, "colour", "") or "", "n": 0,
                                      "definition": cat.definition[:300], "level": level, "deeper": level < MAX_DEPTH},
                   categories=transcript_coding_view._categories(project, who))  # in their order: the new one where it was put
