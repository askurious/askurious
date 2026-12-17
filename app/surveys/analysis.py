"""Pages below the tab Ergebnisse: one page per analysis (restructuring of the results part, stage 1).

A question of the conjoint family (CBC, ACBC, ACA, ratings-based conjoint, MaxDiff, paired comparison) has its whole
analysis on a page of its own: importance and part-worths, the market simulator, the segments, the model quality, the
details and the downloads. The results page keeps a short summary per question and lists the analyses in its section
"Analysen". The numbers are those of the results page (results.compute, the kept results under their fingerprint);
only where they are shown changed.

Reach (TURF) on the results: the section of a MaxDiff analysis (fetched by static/turf.js as `turf_part` of the
analysis page), the dialog of a multiple choice question on the results page, the CSV of a computed selection and the
saved scenarios (app/turf_view.py and simulator.turf_section, the computation in app/turf.py).

The penalty-reward contrast analysis: the page that lists the saved analyses and starts a new one, the page of one
analysis (settings, coefficients, figure, groups), saving, deleting and undoing its settings (editors, in every state
of the survey: no change of the questionnaire) and its CSV (app/prca_view.py, the computation in app/prca.py).
"""
from urllib.parse import parse_qsl

from flask import (
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app import compare, heavy, prca_view, results_store, results_tables, simulator, turf_view, units, weights
from app import results as res
from app.extensions import db
from app.items.base import plain
from app.lang import de_en
from app.models import Item, utcnow
from app.surveys.base import analysis_url, bp, data_pool, get_survey
from app.surveys.estimates import _hb_part, _lc_part, _sim_part

# the part of an entry of results.compute per kind of question, and the type of its item
KINDS = ("cbc", "acbc", "aca", "cva", "maxdiff", "paired")
ITEM_TYPES = {"conjoint": "cbc", "acbc": "acbc", "aca": "aca", "cva": "cva", "maxdiff": "maxdiff", "paired": "paired"}
# the arguments of the results page that say what the numbers rest on: they go along to the page of an analysis
POOL_ARGS = ("source", "all", "drop", "markierte", "gewichtet")


def kind_of(entry):
    """"cbc", "acbc", ... for an entry of results.compute with an analysis of the conjoint family, else None."""
    return next((k for k in KINDS if entry and entry.get(k)), None)


def method_name(kind):
    """How the procedure is called in the head of its page and in the list "Analysen" (docs/glossar.md)."""
    return {"maxdiff": "MaxDiff", "paired": de_en("Paarvergleich", "Paired comparison")}.get(kind, "Conjoint")


def pool_args(values=None):
    """The arguments of an address that name the data pool and the view, as lists (for url_for)."""
    values = request.args if values is None else values
    return {k: values.getlist(k) for k in POOL_ARGS if values.get(k)}


def rows(survey, data):
    """The lines of the section "Analysen" of the results page: one per question of the conjoint family, with the
    state of its HB estimation and the number of its segments."""
    out = []
    for entry in (data or {}).get("items") or []:
        kind = kind_of(entry)
        item = entry.get("item")
        if kind is None or item is None:
            continue
        part = entry[kind]
        hb, lc = part.get("hb") or None, part.get("lc") or None
        state = None
        if hb:
            state = "running" if hb.get("state") == "running" else \
                "current" if hb.get("state") == "current" and hb.get("result") else \
                "stale" if hb.get("state") == "stale" else "none"
        segments = (lc.get("result") or {}).get("K") if lc and lc.get("state") == "current" and lc.get("result") else None
        out.append({"item": item, "kind": kind, "method": method_name(kind), "label": item.kind.label,
                    "question": entry.get("question"), "hb": state, "segments": segments,
                    "lc_running": bool(lc and lc.get("state") == "running"),
                    "url": analysis_url(survey, item.id, **pool_args())})
    return out


@bp.route("/<sid:survey_id>/results/analysis/<int:item_id>")
@login_required
def results_analysis(survey_id, item_id):
    """The page of one analysis of the conjoint family, below "Ergebnisse". The data pool and the view are those of
    the results page (the same arguments in the address); the results come from the kept ones when they are current,
    else they are computed and kept as the results page does. The parts the scripts fetch (static/hb.js, segments.js,
    simulator.js: hb_part, lc_part, sim_part) are answered here too, so an estimation touches this page only."""
    from app import progress, results_store, simulator, weights
    from app.models import Item
    from app.surveys.results import PROGRESS_COOKIE

    survey = get_survey(survey_id)  # access as on the results page
    item = db.session.get(Item, item_id)
    if item is None or item.block.survey_id != survey.id or item.type not in ITEM_TYPES:
        abort(404)
    first = not any(key in request.args for key in ("source", "all", "drop"))  # the survey's saved data pool
    with_marked = request.args.get("markierte") == "1"
    f = {**data_pool(survey, drop=True), "drop": not with_marked, "speed_real": True}
    f["weighted"] = request.args.get("gewichtet") == "1" and weights.active(survey)
    keep = first
    key = results_store.fingerprint(survey, f) if keep else None
    kept = results_store.load(survey, key, f) if keep else None
    fetched = request.headers.get("X-Requested-With") == "fetch"
    # the parts in the order of the results page: the segments before refresh_estimates (they bring themselves up to date)
    lc_part = request.args.get("lc_part", type=int)
    if lc_part is not None and fetched:
        return _lc_part(survey, lc_part, key, kept, "", f)
    if kept is not None and res.refresh_estimates(kept[0], survey):
        kept = None
    hb_part = request.args.get("hb_part", type=int)
    if hb_part is not None and fetched:
        return _hb_part(survey, hb_part, kept, "", f)
    sim_part = request.args.get("sim_part", type=int)
    if sim_part is not None and fetched:
        return _sim_part(survey, sim_part, kept, "", f)
    if request.args.get("turf_part", type=int) is not None and fetched:
        return _turf_part(survey, request.args.get("turf_part", type=int), kept, f)
    if kept is None and not request.args.get("go") and current_app.config.get("RESULTS_WAIT_PAGE", True):
        # something to compute: the page with the bar opens at once and asks again by itself (go=1)
        return render_template("surveys/results_wait.html", survey=survey, f=f, first=first, by=None)
    if kept is None and not heavy.hold():
        return heavy.busy()
    token = request.cookies.get(PROGRESS_COOKIE)
    try:
        if kept is not None:
            data, computed_at = kept
        else:
            # the saved pool: everything, kept for the results page too; another pool: this question alone
            data = res.compute(survey, f["sources"], f["all"], f["drop"], f["speeder"], f["speed_real"],
                               progress=progress.reporter(token, current_user.id), weighted=f["weighted"],
                               **({} if keep else {"only": {item.id}}))
            computed_at = utcnow()
            if keep:
                results_store.save(survey, key, data, f, basis=key)
        entry = next((e for e in data.get("items") or [] if e.get("item") is not None and e["item"].id == item.id), None)
        kind = kind_of(entry)
        if kind is None:
            abort(404)
        editor = survey.can(current_user, "editor")
        if not editor:
            res.for_viewers(data)
        one = {**data, "items": [entry]}
        # the scenario the simulator opens with is kept under the fingerprint of the results, as on the results page
        opening = None
        if keep:
            opened = results_store.load(survey, key, f, name="sim")
            opening = dict(opened[0]) if opened is not None else {}
        marks = {k: v[0] for k, v in (opening or {}).items()}
        sims = simulator.page(one, request.args, f["weighted"], editor, kept=opening)
        if opening is not None and {k: v[0] for k, v in opening.items()} != marks:
            results_store.save(survey, key, opening, f, name="sim", basis=key)
        cited = res.with_sampling_note(res.page_sources(one) + simulator.sources(sims))
        return render_template("surveys/analysis.html", survey=survey, r=data, e=entry, kind=kind, item=item,
                               method=method_name(kind), f=f, pool=f, first=first, sims=sims,
                               turf=_turf_section_of(survey, entry, data, f, editor),
                               cited=cited, notes=res.footnotes(cited), weighting_on=weights.active(survey),
                               computed_at=computed_at, part_url=request.path,
                               back_args=pool_args())
    finally:
        progress.clear(token, current_user.id)


# --- the models with a page of their own (stage 2): structural equation model, panel models, vignettes ------------

def model_rows(survey, data, sem=None, sem_job=None, longitudinal=None):
    """The lines of the section "Analysen" for the structural equation model, the models over the waves of a panel
    and the vignettes, as far as the survey has them; each with its state as badges."""
    out = []
    args = pool_args()
    if sem or sem_job:
        from app.sem import versions as sem_versions

        badges = []
        if sem_job and not sem:
            badges.append((de_en("läuft", "running"), ""))
        elif sem.get("error"):
            badges.append((de_en("ohne Lösung", "no solution"), "badge-pending"))
        else:
            head = sem_versions.page(survey) if sem.get("fit") and not sem.get("weighted") else None
            if head and head.get("current"):
                badges.append((de_en("Version {k} · aktuell", "Version {k} · current", k=head["current"].number),
                               "badge-approved"))
            else:
                badges.append((de_en("geschätzt", "estimated"), "badge-approved"))
        measurement = bool(sem and sem.get("mode") == "measurement")
        out.append({"key": "sem", "method": de_en("Messmodell aller Skalen", "Measurement model of all scales")
                    if measurement else de_en("Strukturgleichungsmodell", "Structural equation model"),
                    "question": "", "hint": "", "badges": badges,
                    "url": url_for("surveys.results_model", survey_id=survey.id,
                                   **({"gewichtet": args["gewichtet"]} if "gewichtet" in args else {}))})
    if longitudinal:
        result, job = longitudinal.get("result"), longitudinal.get("job") or {}
        if longitudinal.get("missing"):
            badge = (de_en("Leserecht fehlt", "read access missing"), "badge-pending")
        elif not result and job.get("state") == "running":
            badge = (de_en("läuft", "running"), "")
        elif not result:
            badge = (de_en("noch nicht geschätzt", "not estimated yet"), "")
        elif result.get("error"):
            badge = (de_en("ohne Lösung", "no solution"), "badge-pending")
        else:
            badge = (de_en("geschätzt", "estimated"), "badge-approved")
        out.append({"key": "panel", "method": de_en("Längsschnitt über die Wellen", "Longitudinal analysis over the waves"),
                    "question": "", "hint": " · ".join((result or {}).get("waves") or []), "badges": [badge],
                    "url": url_for("surveys.results_longitudinal", survey_id=survey.id)})
    vignettes = (data or {}).get("vignettes") or []
    if vignettes:
        n = sum(len(v.get("questions") or []) for v in vignettes)
        out.append({"key": "vignettes", "method": de_en("Vignetten", "Vignettes"),
                    "question": ", ".join(str(v.get("name") or v.get("code")) for v in vignettes), "hint": "",
                    "badges": [(de_en("1 Frage ausgewertet", "1 question analysed") if n == 1
                                else de_en("{n} Fragen ausgewertet", "{n} questions analysed", n=n), "")],
                    "url": url_for("surveys.results_vignettes", survey_id=survey.id, **args)})
    return out + _prca_rows(survey, args)


def _prca_rows(survey, args):
    """The saved penalty-reward contrast analyses (app/prca_view.py) and, for editors of a survey with rating scales,
    the line that starts a new one."""
    out = [{**row, "url": url_for("surveys.results_prca", survey_id=survey.id, item_id=row["item_id"], **args)}
           for row in prca_view.rows(survey)]
    if survey.can(current_user, "editor") and sum(1 for c in compare.rating_columns(survey) if c["driver"]) >= 2:
        out.append({"key": "prca", "method": de_en("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis"),
                    "question": "", "hint": de_en("Basis-, Leistungs- und Begeisterungsfaktoren aus Bewertungen",
                                                  "basic, performance and excitement factors from ratings"),
                    "badges": [(de_en("neu anlegen", "create new"), "")],
                    "url": url_for("surveys.results_prca_list", survey_id=survey.id, **args)})
    return out


def _page_pool(survey):
    """(f, key, kept, first) of a page below "Ergebnisse": the pool and view of the address as on the results page."""
    from app import results_store, weights

    first = not any(key in request.args for key in ("source", "all", "drop"))
    f = {**data_pool(survey, drop=True), "drop": request.args.get("markierte") != "1", "speed_real": True}
    f["weighted"] = request.args.get("gewichtet") == "1" and weights.active(survey)
    key = results_store.fingerprint(survey, f) if first else None
    kept = results_store.load(survey, key, f) if first else None
    return f, key, kept, first


@bp.route("/<sid:survey_id>/results/model")
@login_required
def results_model(survey_id):
    """The page of the structural equation model (or the measurement model of all scales) below "Ergebnisse": the
    model as the results page keeps and judges it (results._sem_result, the saved pool without what quality
    assurance marks, weighted with "gewichtet"); estimated in the background, the page shows the bar."""
    from flask import g

    from app.sem import bootstrap as sem_bootstrap
    from app.sem import diagram as sem_diagram
    from app.sem import versions as sem_versions
    from app.surveys import results as page

    survey = get_survey(survey_id)
    if survey.sampling is not None:  # a diary study has no model over its entries (results._sem_result)
        abort(404)
    sem, f = page._sem_of_page(survey)
    job = g.get("sem_job")
    if sem is None and not job:
        abort(404)
    boot = None
    if sem is not None:
        boot = sem_bootstrap.boot_state(survey, sem)
        if not f.get("weighted") and not sem.get("error"):
            try:  # keeping a version never costs the page (as on the results page)
                sem_versions.record(survey, sem, (boot or {}).get("result"))
            except Exception:
                db.session.rollback()
                current_app.logger.exception("version of the model of survey %s not kept", survey.id)
    cited = sem_diagram.sources(sem)
    measurement = bool(sem and sem.get("mode") == "measurement")
    from app.sem import page as sem_page

    return render_template("surveys/analysis_model.html", survey=survey, what="sem", sem=sem, sem_boot=boot, sem_job=job,
                           sv=sem_page.View(survey, sem, boot) if sem is not None else None,
                           f=f, cited=cited, notes=res.footnotes(cited),
                           title=de_en("Messmodell aller Skalen", "Measurement model of all scales") if measurement
                           else de_en("Strukturgleichungsmodell", "Structural equation model"),
                           back_args={"gewichtet": "1"} if f.get("weighted") else {})


@bp.route("/<sid:survey_id>/results/longitudinal")
@login_required
def results_longitudinal(survey_id):
    """The page of the models over the waves of a panel below "Ergebnisse" (app/panel/models.py): kept ones only,
    computed on their button."""
    from app.panel import models as panel_models

    survey = get_survey(survey_id)
    longitudinal = panel_models.page(current_user, survey)
    if not longitudinal:
        abort(404)
    cited = panel_models.sources(longitudinal)
    return render_template("surveys/analysis_model.html", survey=survey, what="panel", longitudinal=longitudinal,
                           cited=cited, notes=res.footnotes(cited), f=None, back_args={},
                           title=de_en("Längsschnitt über die Wellen", "Longitudinal analysis over the waves"))


@bp.route("/<sid:survey_id>/results/vignettes")
@login_required
def results_vignettes(survey_id):
    """The page of the vignettes below "Ergebnisse" (app/vignettes.py): the effect of the factors per loop and
    question, from the results of the pool and view of the address, kept as the results page keeps them."""
    from app import progress, results_store
    from app.surveys.results import PROGRESS_COOKIE

    survey = get_survey(survey_id)
    f, key, kept, first = _page_pool(survey)
    if kept is not None and res.refresh_estimates(kept[0], survey):
        kept = None
    if kept is None and not request.args.get("go") and current_app.config.get("RESULTS_WAIT_PAGE", True):
        return render_template("surveys/results_wait.html", survey=survey, f=f, first=first, by=None)
    if kept is None and not heavy.hold():
        return heavy.busy()
    token = request.cookies.get(PROGRESS_COOKIE)
    try:
        if kept is not None:
            data = kept[0]
        else:
            data = res.compute(survey, f["sources"], f["all"], f["drop"], f["speeder"], f["speed_real"],
                               progress=progress.reporter(token, current_user.id), weighted=f["weighted"])
            if first:
                results_store.save(survey, key, data, f, basis=key)
        if not data.get("vignettes"):
            abort(404)
        cited = res.with_sampling_note(res.page_sources(data))
        return render_template("surveys/analysis_model.html", survey=survey, what="vignettes", r=data, f=f,
                               cited=cited, notes=res.footnotes(cited), back_args=pool_args(),
                               title=de_en("Vignetten", "Vignettes"))
    finally:
        progress.clear(token, current_user.id)


# --- reach (TURF) ---------------------------------------------------------------------------------------------

TURF_TYPES = ("maxdiff", "multiple_choice")


def _turf_keep(view):
    """The view with the parameters of the page that are not the reach's (pool, weighting): the forms carry them."""
    if view is not None:
        view["keep"] = [(k, v) for k, v in request.args.items(multi=True)
                        if not k.startswith("turf") and k not in ("go", "sim_part", "hb_part", "lc_part")]
    return view


def _turf_pool(survey):
    """The data pool of the page as the page of the analysis reads it from the address."""
    f = {**data_pool(survey, drop=True), "drop": request.args.get("markierte") != "1", "speed_real": True}
    f["weighted"] = request.args.get("gewichtet") == "1" and weights.active(survey)
    return f


def _turf_entry(survey, item_id, kept, f):
    """The results entry of a MaxDiff question: from the kept results of the page, else this question alone."""
    data = kept[0] if kept is not None else res.compute(survey, f["sources"], f["all"], f["drop"], f["speeder"],
                                                         f["speed_real"], only={item_id}, weighted=f["weighted"])
    entry = next((e for e in data.get("items") or [] if e.get("item") is not None and e["item"].id == item_id), None)
    if entry is None or entry["item"].type != "maxdiff":
        abort(404)
    return entry, (data.get("weighting") if f["weighted"] else None)


def _maxdiff_view(survey, item_id, kept, f):
    entry, weighting = _turf_entry(survey, item_id, kept, f)
    return _turf_keep(simulator.turf_section(entry["item"], simulator.part_of(entry), request.args, survey.default_language,
                                       weighting, survey.can(current_user, "editor"), units.page_lang()))


def _turf_section_of(survey, entry, data, f, editor):
    """The section of a MaxDiff question on the page of its analysis (nothing computed until it is asked), None for
    another kind."""
    item = entry.get("item")
    if item is None or item.type != "maxdiff":
        return None
    return _turf_keep(simulator.turf_section(item, simulator.part_of(entry), request.args, survey.default_language,
                                       data.get("weighting") if f["weighted"] else None, editor, units.page_lang()))


def _turf_part(survey, item_id, kept, f):
    """The section of a MaxDiff question alone, for static/turf.js (the page is not loaded again)."""
    t = _maxdiff_view(survey, item_id, kept, f)
    response = make_response(render_template("surveys/_turf.html", survey=survey, part_url=request.path, t=t))
    response.headers["Cache-Control"] = "no-store"
    return response


def _turf_item(survey, item_id):
    item = db.session.get(Item, item_id)
    if item is None or item.block.survey_id != survey.id or item.type not in TURF_TYPES:
        abort(404)
    return item


def _multi_view(survey, item):
    f = _turf_pool(survey)
    table = compare.table_of(survey, {**f, "drop": False})
    rows, row_weights = table, None
    if f["weighted"]:
        found = weights.compute(survey, table)
        if found is not None:
            rows = table.keep(lambda r: r.get("resp_id") in found["weights"])
            row_weights = [found["weights"][r["resp_id"]] for r in rows]
    if f["drop"] and row_weights is None:
        rows = rows.keep(lambda r: r.get("qc_marked") != 1)
    labels = [plain(o["label"]) for o in item.kind.options(item, survey.default_language) if not o.get("missing")]
    return _turf_keep(turf_view.multi_view(item, labels, list(rows), row_weights, request.args, units.page_lang()))


@bp.route("/<sid:survey_id>/results/turf/<int:item_id>")
@login_required
def results_turf(survey_id, item_id):
    """Reach of a multiple choice question: the content of its dialog (fetched by static/turf.js), without the script
    a page of its own."""
    survey = get_survey(survey_id)
    item = _turf_item(survey, item_id)
    if item.type != "multiple_choice":
        abort(404)
    t = _multi_view(survey, item)
    fetched = request.headers.get("X-Requested-With") == "fetch"
    response = make_response(render_template("surveys/_turf.html" if fetched else "surveys/turf.html", survey=survey,
                                             part_url=request.path, t=t, item=item))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<sid:survey_id>/results/turf/<int:item_id>/reach.csv")
@login_required
def results_turf_csv(survey_id, item_id):
    """The computed selection as CSV: own selection, best one, next best ones and the ladder (shares from 0 to 1)."""
    survey = get_survey(survey_id)
    item = _turf_item(survey, item_id)
    if item.type == "maxdiff":
        f = _turf_pool(survey)
        kept = results_store.load(survey, results_store.fingerprint(survey, f), f)
        if kept is not None and res.refresh_estimates(kept[0], survey):  # the HB estimate as it is now
            kept = None
        t = _maxdiff_view(survey, item.id, kept, f)
    else:
        t = _multi_view(survey, item)
    result = (t or {}).get("result") or {}
    if not result or result.get("error"):
        abort(404)
    return Response(turf_view.csv_bytes(result), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="reichweite_{item.code}.csv"'})


def _turf_back(survey, item, message=None, error=False, load=None):
    """Back to the section on the page of the analysis; from the script {"message", "error", "load"}."""
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(message=message, error=error, load=load)
    if message:
        flash(message, "error" if error else "success")
    args = {}
    for k, v in parse_qsl(request.form.get("back", "")):
        if k in ("source", "all", "drop", "gewichtet", "markierte"):
            args.setdefault(k, []).append(v)
    extra = {"turf": item.id, "turf_load": load} if load is not None else {}
    return redirect(analysis_url(survey, item.id, f"turf-{item.id}", **args, **extra))


def _saved_item(survey_id, item_id):
    survey = get_survey(survey_id, need="editor")
    item = _turf_item(survey, item_id)
    if item.type != "maxdiff":
        abort(404)
    return survey, item


@bp.route("/<sid:survey_id>/results/turf/<int:item_id>/save", methods=["POST"])
@login_required
def results_turf_save(survey_id, item_id):
    """Save the selection under a name: no change of the questionnaire, allowed in every state of the survey."""
    survey, item = _saved_item(survey_id, item_id)
    index, problem = turf_view.save(item, request.form)
    if problem:
        return _turf_back(survey, item, problem, error=True)
    name = turf_view.saved(item)[index]["name"]
    db.session.commit()
    return _turf_back(survey, item, de_en("Szenario „{name}“ gespeichert.", "Scenario “{name}” saved.", name=name), load=index)


@bp.route("/<sid:survey_id>/results/turf/<int:item_id>/delete", methods=["POST"])
@login_required
def results_turf_delete(survey_id, item_id):
    survey, item = _saved_item(survey_id, item_id)
    name = turf_view.delete(item, request.form.get("turf_delete", type=int))
    if name is not None:
        db.session.commit()
    return _turf_back(survey, item, de_en("Szenario „{name}“ gelöscht.", "Scenario “{name}” deleted.", name=name)
                 if name is not None else None)


@bp.route("/<sid:survey_id>/results/turf/<int:item_id>/undo", methods=["POST"])
@login_required
def results_turf_undo(survey_id, item_id):
    survey, item = _saved_item(survey_id, item_id)
    done = turf_view.undo_last(item)
    if done:
        db.session.commit()
    return _turf_back(survey, item, de_en("Letzte Änderung der Szenarien zurückgenommen.", "Last change of the scenarios undone.")
                 if done else None)


# --- penalty-reward contrast analysis (app/prca.py, app/prca_view.py) --------------------------------------------

def _prca_holder(survey, item_id):
    item = db.session.get(Item, item_id)
    if item is None or item.block.survey_id != survey.id or item.type not in prca_view.TARGET_TYPES:
        abort(404)
    return item


@bp.route("/<sid:survey_id>/results/prca")
@login_required
def results_prca_list(survey_id):
    """The saved analyses and, for editors, the choice of a target for a new one (?ziel=<column> goes to its page)."""
    survey = get_survey(survey_id)
    cols = compare.rating_columns(survey)
    target = next((c for c in cols if c["code"] == request.args.get("ziel")), None)
    if target is not None:
        return redirect(url_for("surveys.results_prca", survey_id=survey.id, item_id=target["item"].id,
                                ziel=target["code"], **pool_args()))
    return render_template("surveys/prca.html", survey=survey, p=None, cols=cols, saved=prca_view.rows(survey),
                           editor=survey.can(current_user, "editor"), back_args=pool_args(), f=_turf_pool(survey),
                           cited=[], title=de_en("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis"))


@bp.route("/<sid:survey_id>/results/prca/<int:item_id>")
@login_required
def results_prca(survey_id, item_id):
    """One analysis: its settings, the coefficients with their intervals, the figure and the groups."""
    survey = get_survey(survey_id)
    item = _prca_holder(survey, item_id)
    f = _turf_pool(survey)
    by = compare.chosen(survey, request.args.get("gruppen"))
    p = prca_view.view(item, compare.rating_columns(survey), lambda: compare.rows_and_weights(survey, f), by,
                       request.args.get("ziel"), survey.can(current_user, "editor"), bool(f["weighted"]))
    if not p["targets"]:
        abort(404)
    cited = [(de_en("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis"), list(prca_view.SOURCES))]
    return render_template("surveys/prca.html", survey=survey, p=p, cols=None, saved=None, editor=p["editor"],
                           back_args=pool_args(), f=f, cited=cited, choices=compare.choices(survey),
                           defaults_text=prca_view.defaults_text(),
                           title=de_en("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis"))


@bp.route("/<sid:survey_id>/results/prca/<int:item_id>/prca.csv")
@login_required
def results_prca_csv(survey_id, item_id):
    """The coefficients of the saved analysis as CSV (one row per attribute)."""
    survey = get_survey(survey_id)
    item = _prca_holder(survey, item_id)
    f = _turf_pool(survey)
    p = prca_view.view(item, compare.rating_columns(survey), lambda: compare.rows_and_weights(survey, f), None, None,
                       False, bool(f["weighted"]))
    result = p.get("result") or {}
    if not result.get("attributes"):
        abort(404)
    body = results_tables.csv_bytes(prca_view.CSV_HEAD, prca_view.csv_rows(p["target"], result))
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="prca_{item.code}.csv"'})


def _prca_back(survey, item, message=None, error=False):
    if message:
        flash(message, "error" if error else "success")
    keep = {k: request.form.getlist(k) for k in ("source", "all", "drop", "markierte", "gewichtet", "gruppen")
            if request.form.get(k)}
    return redirect(url_for("surveys.results_prca", survey_id=survey.id, item_id=item.id, **keep))


def _prca_editable(survey_id, item_id):
    survey = get_survey(survey_id, need="editor")
    return survey, _prca_holder(survey, item_id)


@bp.route("/<sid:survey_id>/results/prca/<int:item_id>/save", methods=["POST"])
@login_required
def results_prca_save(survey_id, item_id):
    """Save the settings: target, attributes, low and high steps."""
    survey, item = _prca_editable(survey_id, item_id)
    problem = prca_view.save(item, request.form, compare.rating_columns(survey))
    if problem:
        return _prca_back(survey, item, problem, error=True)
    db.session.commit()
    return _prca_back(survey, item, de_en("Analyse gespeichert.", "Analysis saved."))


@bp.route("/<sid:survey_id>/results/prca/<int:item_id>/delete", methods=["POST"])
@login_required
def results_prca_delete(survey_id, item_id):
    survey, item = _prca_editable(survey_id, item_id)
    done = prca_view.delete(item)
    if done:
        db.session.commit()
    return _prca_back(survey, item, de_en("Analyse gelöscht.", "Analysis deleted.") if done else None)


@bp.route("/<sid:survey_id>/results/prca/<int:item_id>/undo", methods=["POST"])
@login_required
def results_prca_undo(survey_id, item_id):
    survey, item = _prca_editable(survey_id, item_id)
    done = prca_view.undo_last(item)
    if done:
        db.session.commit()
    return _prca_back(survey, item, de_en("Letzte Änderung zurückgenommen.", "Last change undone.") if done else None)
