"""The pages of the review of a coding project: overview, matrix, statistics and the decisions on codings (routes on
the blueprint "transcript_coding"). What is counted and compared stands in app/transcript_coding/review.py, which has
no pages (architecture review 2026-11-29, E5)."""
import csv
import io

from flask import Response as HttpResponse
from flask import abort, flash, jsonify, redirect, render_template, request, send_file, url_for

from app import autosave, heavy
from app.extensions import db
from app.lang import de_en
from app.links import local_path
from app.models import CodingCategory, CodingEvent, Response, utcnow
from app.transcript_coding import review as transcript_coding_review
from app.transcript_coding import review_web as transcript_coding_review_web
from app.transcript_coding.base import _event, _in, interviews, live, numbers, signed_in_or_coder, tree
from app.transcript_coding.pages import bp
from app.transcript_coding.view import clean_quote, codings, has_transcript, spotter, transcript


def undo_move(project, event, who, force=False):
    """Put a moved category back where it stood; with `force` also when it was changed since (the page asks first)."""
    if not transcript_coding_review.may_take_back_move(project, event, who):
        abort(403)
    if transcript_coding_review.changed_since(project, event) and not force:
        return de_en("Die Kategorie wurde seither weiter geändert; bitte bestätigen.", "The category was changed since; please confirm.")
    from app.transcript_coding.base import MAX_DEPTH, _event, height, level_of, live, subtree, utcnow

    cat = db.session.get(CodingCategory, event.category_id)
    before = (event.data or {}).get("before") or {}
    back = before.get("parent")
    cats = {c.id: c for c in live(project)}
    if back is not None and (back not in cats or back in subtree(project, cat)
                             or level_of(cats[back], cats) + height(project, cat) > MAX_DEPTH):
        return de_en("Der alte Platz ist nicht mehr frei.", "The old place is no longer free.")
    cat.parent_id, cat.kind = back, before.get("kind") or cat.kind
    cat.updated_at = utcnow()
    event.data = {**(event.data or {}), "undone": True}
    _event(project, who, "undone", cat, {"after": {"parent": cat.parent_id, "kind": cat.kind, "name": cat.name}}, reply_to=event.id)
    return None


def undo_merge(project, event, who):
    data = event.data or {}
    if event.kind != "merged" or data.get("undone"):
        abort(404)
    if not (who.team or event.actor_key == who.key):
        abort(403)
    source = db.session.get(CodingCategory, data.get("source"))
    target = db.session.get(CodingCategory, data.get("target"))
    if source is None or target is None or source.merged_into != target.id:
        return de_en("Das lässt sich nicht mehr zurücknehmen.", "This can no longer be taken back.")
    source.merged_into = None
    if data.get("before"):  # merged and harmonised: the target exactly as it was
        for k, v in data["before"].items():
            setattr(target, k, v)
    else:
        target.former_names = [n for n in (target.former_names or []) if n != source.name] or None
    for cid in data.get("moved") or []:
        c = db.session.get(CodingCategory, cid)
        if c is not None and c.parent_id == target.id:
            c.parent_id = source.id
    event.data = {**data, "undone": True}
    _event(project, who, "unmerged", target, {"source": source.id, "source_name": source.name}, reply_to=event.id)
    return None


def undo_remove(project, event, who):
    """A category removed with its passages, back with them."""
    from app.transcript_coding.base import _state, may_edit, put_back

    if not transcript_coding_review.may_put_back(event, who):
        abort(403)
    cat = db.session.get(CodingCategory, event.category_id)
    if not may_edit(project, cat, who):  # e.g. the main categories were fixed since
        return de_en("Diese Kategorie ändern inzwischen nur die Forschenden.", "Only the researchers change this category now.")
    problem = put_back(project, cat)
    if problem:
        return problem
    event.data = {**(event.data or {}), "undone": True}
    _event(project, who, "restored", cat, {"after": _state(cat)}, reply_to=event.id)
    return None


def set_plan_row(project, survey, key, rids, block_ids):
    """Put the row of `key` into the plan: `rids` and `block_ids` the ticked ones, None for all (also those added
    later). Unknown interviews and blocks are left out. Returns False if nothing is left to check."""
    from app.interview import data as interview_data
    from app.transcript_coding.double import assignable

    db.session.refresh(project, with_for_update=True)  # one writer of the plan at a time
    known = dict(assignable(project, survey))
    if key not in known:
        abort(400)
    if rids is not None:
        real = {r.id for r in interview_data.interviews(survey, source="real")}
        rids = [r for r in dict.fromkeys(rids) if r in real]
    if block_ids is not None:
        ids = {b for b, _n in transcript_coding_review.blocks(project)}
        block_ids = [b for b in dict.fromkeys(block_ids) if b in ids]
    if rids == [] or block_ids == []:
        return False
    plan = transcript_coding_review.check_plan(project)
    plan[key] = {"name": known[key][:200], "interviews": rids, "blocks": block_ids}
    project.settings = {**(project.settings or {}), "check_plan": plan}
    project.updated_at = utcnow()
    return True


def record_check(project, who, row, coding_id, cat_id):
    if coding_id not in {c.get("id") for c in codings(row, project.id)}:
        abort(404)
    cat = db.session.get(CodingCategory, cat_id) if isinstance(cat_id, int) else None
    if cat is None or cat.project_id != project.id or cat.removed_at is not None or cat.merged_into is not None:
        abort(400)
    entry = {"coding": coding_id, "project": project.id, "cat": cat.id, "by": who.key, "by_name": who.name[:200],
             "at": utcnow().isoformat(timespec="seconds")}

    from app.interview import audio as interview_audio

    def work():
        db.session.refresh(row)
        meta = dict(row.interview or {})
        meta["checks"] = [c for c in (meta.get("checks") or []) if not (isinstance(c, dict) and c.get("coding") == coding_id
                                                                         and c.get("by") == who.key)] + [entry]
        row.interview = meta

    interview_audio.retried(work)
    return entry


@bp.route("/<code>/interviews/coding/<int:pid>/overview")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def overview(code, pid):
    from app.transcript_coding.base import history

    survey, project, who = _in(code, pid)
    if request.args.get("view") == "map":  # the map moved to the view "Kategoriensystem" (Ralf 2026-10-28)
        return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id, view="categories", show="diagram"))
    from app.transcript_coding import memos as transcript_coding_memos

    mains, candidates = tree(project)
    pairs = transcript_coding_review.fuzzy(project, who)
    probes = transcript_coding_review.probe(project, who)
    from app.transcript_coding import overlap as transcript_coding_overlap

    # overlaps of categories (app/transcript_coding/overlap.py): level and "im selben Absatz" in the address, a cell too
    ov = transcript_coding_overlap.table(project, transcript_coding_review.all_codings(project, who), level=request.args.get("ov", "main"),
                                         paragraph=request.args.get("ov_para") == "1")
    cell = None
    a, b = request.args.get("ov_a", type=int), request.args.get("ov_b", type=int)
    names = {c.id: c for c in ov["cats"]}
    if a in names and b in names and a != b:
        cell = {"a": names[a], "b": names[b], "pairs": ov["pairs"].get((a, b), [])}
    memo_rows = transcript_coding_memos.memo_list(project, who, request.args)
    all_memos = transcript_coding_memos.visible(project, who)
    from app.transcript_coding.base import may_export, numbers

    return render_template("transcript_coding/overview.html", mains=mains, candidates=candidates, stats=transcript_coding_review.stats(project, who),
                           nums=numbers(mains), may_export=may_export(project, who),
                           memo_rows=memo_rows, memos=[transcript_coding_memos.as_json(m, who) for m in all_memos],
                           memo_kind=transcript_coding_memos.kind_name,
                           probes=probes, pairs=pairs[:12], hidden_pairs=transcript_coding_review.hidden_pairs(project),
                           reasons=transcript_coding_review.reasons, blurred=transcript_coding_review.blurred(project, who, pairs, probes), ov=ov, ov_cell=cell,
                           history=history(project, 8),
                           notices=transcript_coding_review.notices(project, who), n_interviews=len(interviews(project, who)),
                           **transcript_coding_review._context(survey, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/map.png")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def map_png_file(code, pid):
    survey, project, who = _in(code, pid)
    return HttpResponse(transcript_coding_review.map_png(project, who, survey, **transcript_coding_review.map_options(request.args)), mimetype="image/png",
                        headers={"Content-Disposition": f'attachment; filename="kategoriensystem-{survey.code}-{project.id}.png"'})


@bp.route("/<code>/interviews/coding/<int:pid>/map.pdf")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def map_pdf_file(code, pid):
    survey, project, who = _in(code, pid)
    return HttpResponse(transcript_coding_review.map_pdf(project, who, survey, **transcript_coding_review.map_options(request.args)), mimetype="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="kategoriensystem-{survey.code}-{project.id}.pdf"'})


@bp.route("/<code>/interviews/coding/<int:pid>/map.svg")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def map_file(code, pid):
    survey, project, who = _in(code, pid)
    # an SVG is a document: opened by its address it must not run or load anything (as app/media.py for uploaded ones)
    return HttpResponse(transcript_coding_review.map_svg(project, who, survey, **transcript_coding_review.map_options(request.args)), mimetype="image/svg+xml",
                        headers={"Content-Disposition": f'attachment; filename="kategoriensystem-{survey.code}-{project.id}.svg"',
                                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox; "
                                                            "frame-ancestors 'self'",
                                 "X-Content-Type-Options": "nosniff"})


@bp.route("/<code>/interviews/coding/<int:pid>/cases")
@signed_in_or_coder
def cases(code, pid):
    """The thematic case summaries of this analysis for whoever works in it (app/transcript_coding/cases.py): the
    interviews the reader sees with a transcript, the main categories as columns."""
    from app.transcript_coding import cases as tcc
    from app.interview.summaries import author_line, summaries

    survey, project, who = _in(code, pid)
    rows = [r for r in interviews(project, who) if has_transcript(r)]
    mains = [m for m, _subs in tree(project)[0]]
    key = lambda m: f"c{project.id}:{m.id}"  # noqa: E731
    writable = {r.id: all(tcc.writer(survey, r, key(m)) is not None for m in mains[:1]) for r in rows}
    return render_template("transcript_coding/cases.html", survey=survey, project=project, who=who, rows=rows, mains=mains,
                           cells=tcc.cells(project, rows, who), draft=tcc.draft, summaries=summaries,
                           author_line=author_line, writable=lambda r: writable.get(r.id, False))


@bp.route("/<code>/interviews/coding/<int:pid>/passages")
@signed_in_or_coder
def passages(code, pid):
    from app.transcript_coding.base import in_order, menu_groups

    survey, project, who = _in(code, pid)
    mains, candidates = tree(project)
    cats = in_order(mains, candidates)  # the first category of the system is the one shown first
    wanted = request.args.getlist("cat", type=int) or ([cats[0].id] if cats else [])
    rows = [(r, c) for r, c in transcript_coding_review.all_codings(project, who) if c["cat"] in wanted]
    at = spotter()
    where = {c["id"]: at(r, c["start"]) for r, c in rows}
    return render_template("transcript_coding/passages.html", groups=menu_groups(mains, candidates), wanted=wanted, rows=rows, where=where,
                           names={c.id: c.name for c in cats}, **transcript_coding_review._context(survey, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/passages.json")
@signed_in_or_coder
def category_passages_json(code, pid, cid):
    """The passages of one category for its dialog in the diagram (Ralf 2026-11-18), loaded only on a click and a page
    at a time: the definition of the clicked category (shown fixed above the list), quote, interview and place, the subcategory below the clicked one it was coded with, who coded and a
    link to the place in the transcript."""
    survey, project, who = _in(code, pid)
    cats = {c.id: c for c in live(project)}
    if cid not in cats:
        abort(404)
    tree(project)  # gives each category its path
    per = request.args.get("per", type=int)
    per = per if per in transcript_coding_review.PASSAGE_SIZES else transcript_coding_review.PASSAGE_SIZES[0]
    rows = transcript_coding_review.category_passages(project, who, cid)
    pages = max(1, -(-len(rows) // per))
    page = min(max(request.args.get("page", 1, type=int) or 1, 1), pages)
    shown = rows[(page - 1) * per:page * per]
    at = spotter()
    cat = cats[cid]
    top = getattr(cat, "path", cat.name)

    def below(c):  # the path below the clicked category, empty for itself
        path = getattr(cats.get(c["cat"]), "path", "")
        return path[len(top) + 3:] if c["cat"] != cid and path.startswith(top + " › ") else ""

    return jsonify(name=top, definition=cat.definition or "", total=len(rows), page=page, pages=pages, per=per, sizes=list(transcript_coding_review.PASSAGE_SIZES),
                   rows=[{"quote": clean_quote(c.get("quote")), "where": at(r, c["start"]), "by": c.get("by_name") or "",
                          "sub": below(c),
                          "url": url_for("transcript_coding.page", code=survey.code, pid=project.id, rid=r.id,
                                         at=f"{c['start']}-{c['end']}")} for r, c in shown])


@bp.route("/<code>/interviews/coding/<int:pid>/matrix")
@signed_in_or_coder
def matrix(code, pid):
    survey, project, who = _in(code, pid, coder=request.args.get("format") == "csv")  # a reader: the page, no file
    cats, rows, cells = transcript_coding_review._matrix(project, who)
    if request.args.get("format") == "csv":
        from app.export import safe_text

        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow([safe_text(x) for x in [de_en("Kategorie", "category")] + [(r.interview or {}).get("label", "") for r in rows]])
        for cat in cats:
            w.writerow([safe_text(cat.name)] + [cells.get((cat.id, r.id), 0) for r in rows])
        return send_file(io.BytesIO(("﻿" + buf.getvalue()).encode("utf-8")), as_attachment=True, mimetype="text/csv",
                         download_name=f"kategorien-interviews-{survey.code}-{project.id}.csv")
    mains, candidates = tree(project)
    return render_template("transcript_coding/matrix.html", cats=cats, rows=rows, cells=cells, mains=mains,
                           candidates=candidates, nums=numbers(mains), **transcript_coding_review._context(survey, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/history")
@signed_in_or_coder
def full_history(code, pid):
    from app.transcript_coding.base import history

    survey, project, who = _in(code, pid)
    return render_template("transcript_coding/history.html", history=history(project, 1000), **transcript_coding_review._context(survey, project, who))


@bp.route("/<code>/interviews/coding/<int:pid>/merge", methods=["POST"])
@signed_in_or_coder
def merge_categories(code, pid):
    survey, project, who = _in(code, pid)
    source = db.session.get(CodingCategory, request.form.get("source", type=int) or 0)
    target = db.session.get(CodingCategory, request.form.get("target", type=int) or 0)
    if (source is None or target is None or source.removed_at or target.removed_at
            or source.project_id != project.id or target.project_id != project.id):
        abort(404)
    from app.transcript_coding.base import beside, coders_decide

    near = beside(project, source)
    values = {k: request.form.get(k) for k in ("name", "definition", "delimitation", "anchor") if k in request.form}
    names = (source.name, target.name)  # as they were, for the message
    if transcript_coding_review.may_propose_merge(project, source, target, who):  # setting "only team and author" (Ralf 2026-10-29)
        from app.transcript_coding.base import propose_merge

        problem = propose_merge(project, source, target, who, request.form.get("reason"), values)
        message = de_en("Vorschlag gesendet: „{a}“ mit „{b}“ zusammenführen.", "Proposal sent: merge “{a}” with “{b}”.",
                        a=names[0], b=names[1])
        proposed = True
    else:
        problem = transcript_coding_review_web.merge(project, source, target, who, request.form.get("reason"), values)
        message = (de_en("„{a}“ ist mit „{b}“ zusammengeführt.", "“{a}” is merged with “{b}”.", a=names[0], b=names[1])
                   + (de_en(" Wer Stellen darin hat, sieht das und kann seine herauslösen.",
                            " Whoever has passages in it sees this and can take theirs out.") if coders_decide(project) else "")
                   + (de_en(" Neuer Name: „{c}“.", " New name: “{c}”.", c=target.name) if target.name != names[1] else ""))
        proposed = False
    if problem:
        db.session.rollback()
    else:
        db.session.commit()
    if request.form.get("json"):  # "Stellen nach … verschieben" of removing a category (transcript_coding.js)
        return jsonify(ok=not problem, error=str(problem or ""), message=problem or message, removed=not problem and not proposed,
                       beside=near)
    flash(problem or message, "error" if problem else "success")
    return redirect(local_path(request.form.get("back"))
                    or url_for("transcript_coding.overview", code=survey.code, pid=project.id))


@bp.route("/<code>/interviews/coding/<int:pid>/pairs", methods=["POST"])
@signed_in_or_coder
def pair(code, pid):
    """"Passt so" hides a blurring pair (`ok=1`), "Wieder zeigen" brings it back; `json=1` for the diagram's script."""
    survey, project, who = _in(code, pid)
    cats = {c.id: c for c in live(project)}
    a, b = (cats.get(request.form.get(k, type=int)) for k in ("a", "b"))
    if a is None or b is None or a.id == b.id:
        abort(404)
    ok = request.form.get("ok") == "1"
    transcript_coding_review.set_pair_ok(project, who, a, b, ok)
    db.session.commit()
    message = (de_en("Paar ausgeblendet: „{a}“ und „{b}“.", "Pair hidden: “{a}” and “{b}”.", a=a.name, b=b.name) if ok else
               de_en("Paar wieder gezeigt: „{a}“ und „{b}“.", "Pair shown again: “{a}” and “{b}”.", a=a.name, b=b.name))
    if request.form.get("json"):
        return jsonify(ok=True, message=message)
    flash(message, "success")
    return redirect(url_for("transcript_coding.overview", code=survey.code, pid=project.id) + "#unscharf")


@bp.route("/<code>/interviews/coding/<int:pid>/seen", methods=["POST"])
@signed_in_or_coder
def seen(code, pid):
    """"Gesehen" for all changes the page showed (`upto`: the newest of them)."""
    survey, project, who = _in(code, pid)
    transcript_coding_review.mark_seen(project, who, request.form.get("upto", type=int) or 0)
    db.session.commit()
    return _to_where_it_was(survey, project)


def _to_where_it_was(survey, project):
    return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url)
                    else url_for("transcript_coding.overview", code=survey.code, pid=project.id))


@bp.route("/<code>/interviews/coding/<int:pid>/events/<int:eid>/<answer>", methods=["POST"])
@signed_in_or_coder
def answer(code, pid, eid, answer):
    survey, project, who = _in(code, pid)
    event = db.session.get(CodingEvent, eid)
    if event is None or event.project_id != project.id or answer not in transcript_coding_review.ANSWERS:
        abort(404)
    if answer == "comment":
        text = " ".join(request.form.get("text", "").split())[:1000]
        if text:
            _event(project, who, "comment", db.session.get(CodingCategory, event.category_id) if event.category_id else None,
                   reason=text, reply_to=event.id)
            db.session.commit()
        return redirect(url_for("transcript_coding.overview", code=survey.code, pid=project.id) + "#verlauf")
    if answer == "undo":
        if event.kind == "moved":  # a move, taken back from the history (Ralf 2026-10-29)
            problem = undo_move(project, event, who, force=bool(request.form.get("force")))
            done = de_en("Verschieben zurückgenommen.", "Move taken back.")
        elif event.kind == "removed":
            problem = undo_remove(project, event, who)
            done = de_en("Entfernen zurückgenommen.", "Removal taken back.")
        else:
            problem = undo_merge(project, event, who)
            done = de_en("Zusammenführen zurückgenommen.", "Merge taken back.")
        if problem:
            db.session.rollback()
            flash(problem, "error")
        else:
            db.session.commit()
            flash(done, "success")
        return redirect(url_for("transcript_coding.overview", code=survey.code, pid=project.id))
    if event.kind not in transcript_coding_review.ANSWERED or transcript_coding_review._answered(project, event.id, who.key) or (
            event.kind == "removed" and (event.data or {}).get("undone")):
        abort(404)
    from app.transcript_coding.base import coders_decide

    if answer == "split_off" and not (who.team or coders_decide(project)):
        abort(403)  # the changes are information: the team decides
    if event.kind == "recoded" and answer == "split_off":  # "Zurück nach …": the own passage back where it was
        from app.transcript_coding.view_web import recode_back

        _moved, problem = recode_back(project, who, event)
        if problem:
            flash(problem, "error")
        else:
            _event(project, who, "split_off", db.session.get(CodingCategory, event.category_id), {"moved": 1}, reply_to=event.id)
            db.session.commit()
            flash(de_en("Die Stelle steht wieder in „{name}“.", "The passage is back in “{name}”.",
                        name=(event.data or {}).get("from_name", "")), "success")
        return _to_where_it_was(survey, project)
    if answer == "fits":
        _event(project, who, "fits", db.session.get(CodingCategory, event.category_id), reply_to=event.id)
        db.session.commit()
        flash(de_en("Bestätigt.", "Confirmed."), "success")
    else:
        result = transcript_coding_review.split_off(project, event, who)
        if isinstance(result, str):
            db.session.rollback()
            flash(result, "error")
        else:
            db.session.commit()
            flash(de_en("Ihre Stellen stehen jetzt in „{name}“.", "Your passages are now in “{name}”.", name=result.name), "success")
    return _to_where_it_was(survey, project)


@bp.route("/<code>/interviews/coding/<int:pid>/check", methods=["GET", "POST"])
@signed_in_or_coder
def check(code, pid):
    """The mutual check: a passage someone else coded, without its category; the actor chooses one. A step of
    coding: not for the role "Lesen"."""
    survey, project, who = _in(code, pid, coder=True)
    if request.method == "POST":
        row = db.session.get(Response, request.form.get("rid", type=int) or 0)
        if row is None or row.id not in {r.id for r in interviews(project, who)}:
            abort(404)
        if transcript_coding_review.check_mode(project) == transcript_coding_review.CHECK_PLAN and transcript_coding_review.check_plan(project).get(who.key) is None:
            abort(404)  # by the plan only who has a row checks
        record_check(project, who, row, request.form.get("coding", ""), request.form.get("cat", type=int))
        return redirect(url_for("transcript_coding.check", code=survey.code, pid=project.id))
    found = transcript_coding_review.next_check(project, who)
    context = None
    if found is not None:
        row, coding = found
        text = transcript(row)
        context = {"before": text[max(0, coding["start"] - transcript_coding_review.CONTEXT):coding["start"]], "quote": text[coding["start"]:coding["end"]],
                   "after": text[coding["end"]:coding["end"] + transcript_coding_review.CONTEXT], "row": row, "coding": coding}
    done = sum(1 for _c, chk in transcript_coding_review.checks(project, who) if chk.get("by") == who.key)
    mains, candidates = tree(project)
    entry = transcript_coding_review.my_plan(project, who)
    mine = None
    if entry is not None:
        labels, block_names = transcript_coding_review.plan_labels(project, survey, entry)
        checked, total = transcript_coding_review.check_progress(project, who)
        mine = {"labels": labels, "blocks": block_names, "done": checked, "total": total}
    from app.transcript_coding.base import branches

    return render_template("transcript_coding/check.html", item=context, mains=mains, candidates=candidates, done=done,
                           nums=numbers(mains), rows={m.id: branches(subs) for m, subs in mains},
                           by_plan=transcript_coding_review.check_mode(project) == transcript_coding_review.CHECK_PLAN, mine=mine, **transcript_coding_review._context(survey, project, who))


def _back_to_plan(survey, project):
    return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id, view="settings") + "#probe")


@bp.route("/<code>/interviews/coding/<int:pid>/check/mode", methods=["POST"])
@signed_in_or_coder
@autosave.aware
def check_mode_save(code, pid):
    """Zufällig or nach Zuteilung (the team)."""
    survey, project, _who = _in(code, pid, team_only=True)
    transcript_coding_review.set_check_mode(project, request.form.get("mode"))
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return _back_to_plan(survey, project)


def _ticked(name, every, convert):
    """The ticked values of a list of boxes, None when every one is ticked ("alle", also those added later)."""
    values = []
    for raw in request.form.getlist(name):
        try:
            values.append(convert(raw))
        except ValueError:
            continue
    return None if every and set(every) <= set(values) else values


@bp.route("/<code>/interviews/coding/<int:pid>/check/plan", methods=["POST"])
@signed_in_or_coder
def check_plan_save(code, pid):
    """A row of the plan: who checks which interviews and blocks; "copy" takes over those of another row."""
    from app.interview import data as interview_data

    survey, project, _who = _in(code, pid, team_only=True)
    key = request.form.get("who", "")
    other = transcript_coding_review.check_plan(project).get(request.form.get("copy", ""))
    if other is not None:
        rids, block_ids = other.get("interviews"), other.get("blocks")
    else:
        every = [r.id for r in interview_data.interviews(survey, source="real")]
        rids = _ticked("rid", every, int)
        block_ids = _ticked("block", [b for b, _n in transcript_coding_review.blocks(project)], transcript_coding_review._block_id)
    if not set_plan_row(project, survey, key, rids, block_ids):
        db.session.rollback()
        flash(de_en("Bitte mindestens ein Interview und einen Kategorieblock wählen.",
                    "Please choose at least one interview and one category block."), "error")
        return _back_to_plan(survey, project)
    db.session.commit()
    flash(de_en("Probe zugeteilt.", "Check assigned."), "success")
    return _back_to_plan(survey, project)


@bp.route("/<code>/interviews/coding/<int:pid>/check/plan/remove", methods=["POST"])
@signed_in_or_coder
def check_plan_remove(code, pid):
    survey, project, _who = _in(code, pid, team_only=True)
    transcript_coding_review.remove_plan_row(project, request.form.get("who", ""))
    db.session.commit()
    flash(de_en("Zuteilung entfernt.", "Assignment removed."), "success")
    return _back_to_plan(survey, project)


@bp.route("/<code>/interviews/coding/<int:pid>/kodierleitfaden.docx")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def coding_guide(code, pid):
    survey, project, who = _in(code, pid)
    return send_file(io.BytesIO(transcript_coding_review.guide_docx(project, survey, who)), as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                     download_name=f"kodierleitfaden-{survey.code}-{project.id}.docx")
