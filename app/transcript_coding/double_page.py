"""The pages of app/transcript_coding/double.py (routes on the blueprint it imports). Its logic stays in app/transcript_coding/double.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import csv
import io

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from app.extensions import db
from app.lang import de_en
from app.models import Response, utcnow
from app.transcript_coding import double as transcript_coding_double
from app.transcript_coding.base import _in, interviews, live, signed_in_or_coder
from app.transcript_coding.pages import bp


def report_done(project, who, rid, done=True):
    # two coders who report at the same moment: the second reads the marks of the first (row lock until commit)
    db.session.refresh(project, with_for_update=True)
    entry = transcript_coding_double.assignment(project, rid)
    if entry is None or who.key not in entry["coders"]:
        abort(404)
    marks = set(entry.get("done") or [])
    (marks.add if done else marks.discard)(who.key)
    double = transcript_coding_double._double(project)
    double[str(rid)] = {**entry, "done": sorted(marks)}
    project.settings = {**(project.settings or {}), "double": double}


def decide(row, project, who, diff_id, choice, comment=""):
    from app.interview import audio as interview_audio

    if choice not in transcript_coding_double.CHOICES:
        abort(400)
    entry = {"project": project.id, "diff": diff_id, "choice": choice, "comment": " ".join(str(comment or "").split())[:1000],
             "by": who.key, "by_name": who.name[:200], "at": utcnow().isoformat(timespec="seconds")}

    def work():
        db.session.refresh(row)
        meta = dict(row.interview or {})
        meta["consensus"] = [d for d in (meta.get("consensus") or []) if not (isinstance(d, dict) and d.get("project") == project.id
                                                                            and d.get("diff") == diff_id)] + [entry]
        row.interview = meta

    interview_audio.retried(work)


# --- the pages ------------------------------------------------------------------------------------------------------


def _threshold():
    try:
        value = float(request.args.get("min", transcript_coding_double.OVERLAP * 100)) / 100
    except (TypeError, ValueError):
        value = transcript_coding_double.OVERLAP
    return min(1.0, max(0.1, value))


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/double", methods=["POST"])
@signed_in_or_coder
def assign_coders(code, pid, rid):
    survey, project, who = _in(code, pid, team_only=True)
    row = db.session.get(Response, rid)
    if row is None or row.survey_id != survey.id:
        abort(404)
    transcript_coding_double.assign(project, survey, rid, request.form.getlist("coder"))
    db.session.commit()
    flash(de_en("Doppelkodierung gespeichert.", "Double coding saved."), "success")
    return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id) + "#interviews")


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/done", methods=["POST"])
@signed_in_or_coder
def coding_done(code, pid, rid):
    survey, project, who = _in(code, pid)
    report_done(project, who, rid, done=request.form.get("undo") != "1")
    db.session.commit()
    flash(de_en("Gemeldet: Kodierung abgeschlossen.", "Reported: coding finished.") if request.form.get("undo") != "1"
          else de_en("Wieder offen.", "Open again."), "success")
    return redirect(url_for("transcript_coding.page", code=survey.code, pid=project.id, rid=rid))


def _comparable(survey, project, who, rid):
    from app.transcript_coding.view_web import _row

    row = _row(project, who, rid)
    entry = transcript_coding_double.assignment(project, rid)
    if entry is None or not (who.team or who.reads or who.key in entry["coders"]) or not (who.team or transcript_coding_double.finished(entry)):
        abort(404)
    return row, entry


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/compare")
@signed_in_or_coder
def compare(code, pid, rid):
    survey, project, who = _in(code, pid)
    row, entry = _comparable(survey, project, who, rid)
    keys = entry["coders"]
    a_key = request.args.get("a") if request.args.get("a") in keys else keys[0]
    b_key = request.args.get("b") if request.args.get("b") in keys and request.args.get("b") != a_key else next(k for k in keys if k != a_key)
    threshold = _threshold()
    a_items, b_items = transcript_coding_double.coder_codings(row, project, a_key), transcript_coding_double.coder_codings(row, project, b_key)
    diffs = transcript_coding_double.differences(a_items, b_items, threshold)
    names = {c.id: c.name for c in live(project)}
    text = ((row.interview or {}).get("transcript") or {}).get("text") or ""
    figures = {}
    for cid in names:
        t = transcript_coding_double.word_table(text, a_items, b_items, cid)
        p_o, kappa = transcript_coding_double.table_kappa(*t)
        figures[cid] = {"p_o": p_o, "kappa": kappa, "passages": transcript_coding_double.passage_agreement(a_items, b_items, cid, threshold)}
    return render_template("transcript_coding/compare.html", survey=survey, project=project, who=who, row=row, entry=entry,
                           a_key=a_key, b_key=b_key, diffs=diffs, decisions=transcript_coding_double.decisions(row, project), names=names,
                           figures=figures, finished=transcript_coding_double.finished(entry), threshold=round(threshold * 100),
                           consensus=transcript_coding_double.consensus(row, project, diffs), reading=transcript_coding_double.reading, min_passages=transcript_coding_double.MIN_PASSAGES,
                           sources=[(de_en("Übereinstimmung", "Agreement"), [transcript_coding_double.COHEN, transcript_coding_double.LANDIS_KOCH, transcript_coding_double.KUCKARTZ])])


@bp.route("/<code>/interviews/coding/<int:pid>/i/<int:rid>/compare", methods=["POST"])
@signed_in_or_coder
def compare_decide(code, pid, rid):
    survey, project, who = _in(code, pid)
    row, entry = _comparable(survey, project, who, rid)
    decide(row, project, who, request.form.get("diff", "")[:40], request.form.get("choice"), request.form.get("comment", ""))
    return redirect(url_for("transcript_coding.compare", code=survey.code, pid=project.id, rid=rid,
                            a=request.form.get("a"), b=request.form.get("b")) + "#d-" + request.form.get("anchor", ""))


@bp.route("/<code>/interviews/coding/<int:pid>/agreement")
@signed_in_or_coder
def agreement_page(code, pid):
    survey, project, who = _in(code, pid, coder=request.args.get("format") == "csv")  # a reader: the page, no file
    rows = [r for r in interviews(project, who)]
    threshold = _threshold()
    figures = transcript_coding_double.agreement(project, rows, threshold)
    from app.transcript_coding.base import in_order, numbers, tree

    mains, candidates = tree(project)
    cats = in_order(mains, candidates)  # in the order of the category system, numbered and indented on the page
    if request.args.get("format") == "csv":
        from app.export import safe_text

        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["kategorie", "woerter_beide", "woerter_nur_a", "woerter_nur_b", "woerter_keiner", "p_o", "kappa",
                    "stellen_passend", "stellen_gesamt", "anteil_stellen", "mindestueberlappung"])
        sums = [(f"sum:{c.id}", de_en("{name} mit allem darunter", "{name} with all below it", name=c.name)) for c in cats
                if f"sum:{c.id}" in figures]
        for key, label in [(c.id, c.name) for c in cats] + sums + [("all", de_en("alle Kategorien", "all categories"))]:
            f = figures[key]
            w.writerow([safe_text(label)] + f["words"] + [transcript_coding_double._num(f["p_o"]), transcript_coding_double._num(f["kappa"]), f["passages"][0], f["passages"][1],
                                                         transcript_coding_double._num(f["share"]), round(threshold * 100)])
        return send_file(io.BytesIO(("﻿" + buf.getvalue()).encode("utf-8")), as_attachment=True, mimetype="text/csv",
                         download_name=f"uebereinstimmung-{survey.code}-{project.id}.csv")
    double = [(r, transcript_coding_double.assignment(project, r.id)) for r in rows if transcript_coding_double.assignment(project, r.id)]
    return render_template("transcript_coding/agreement.html", survey=survey, project=project, who=who, cats=cats,
                           nums=numbers(mains),
                           figures=figures, double=double, finished=transcript_coding_double.finished, threshold=round(threshold * 100),
                           reading=transcript_coding_double.reading, min_passages=transcript_coding_double.MIN_PASSAGES,
                           sources=[(de_en("Übereinstimmung", "Agreement"), [transcript_coding_double.COHEN, transcript_coding_double.LANDIS_KOCH, transcript_coding_double.KUCKARTZ])])
