"""The pages of the Studienplan (tab "Studienplan"): the page itself, saving, the state of the data collection
against the power analysis, the pilot, and the buttons that take a number over. What the plan is and means stands
in app/study_plan.py, which has no pages: the questionnaire, the results, the exports and the estimations read the
plan from there (architecture review 2026-11-29, E5)."""
import copy

from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import autosave, study_plan
from app.extensions import db
from app.ids import db_id
from app.lang import de_en

bp = Blueprint("study_plan", __name__, url_prefix="/surveys")


@bp.route("/<sid:survey_id>/researchdesign")
@login_required
def page(survey_id):
    """The study plan as a page of its own between "Einstellungen" and "Fragebogen" (Ralf, 2026-10-06): everybody
    on the survey reads it, editors and admins change it."""
    from flask import render_template

    from app import settings_page, surveys

    survey = surveys.get_survey(survey_id)
    if survey.live is not None or survey.interview is not None:
        abort(404)
    from app import waves

    return render_template("surveys/plan.html", survey=survey, summary=settings_page.summaries(survey)["studienplan"],
                           **waves.form_context(current_user, survey))


@bp.route("/<sid:survey_id>/researchdesign", methods=["POST"])
@login_required
@autosave.aware
def update(survey_id):
    """The page "Studienplan" (people with the role "Bearbeiten" or "Admin")."""
    from app import surveys

    from app import edit_guard

    survey = surveys.get_survey(survey_id)
    if not survey.can(current_user, "editor"):
        abort(403)
    # two people at the plan: a save based on an outdated page is not applied, as on the settings page (code review
    # 2026-10-15, I3); after the start the change would also be a deviation from the pre-registration nobody noticed
    edit_guard.lock(survey)  # overlapping saves one after the other (audit 2026-10-23, S-02)
    conflict = edit_guard.check(survey, "settings:plan", edit_guard.settings_state(survey, "plan"), request.form)
    study_plan.apply(survey, request.form)
    if conflict:
        return edit_guard.show_again(lambda: page(survey.id))
    edit_guard.saved(survey, "settings:plan")
    autosave.base_later(lambda: edit_guard.settings_state(survey, "plan"))
    db.session.commit()
    if survey.status != "draft":
        flash(de_en("Studienplan gespeichert. Die Änderung steht als Abweichung von der Präregistrierung im Plan.",
                    "Research plan saved. The change is listed in the plan as a deviation from the pre-registration."),
              "success")
    else:
        flash(de_en("Studienplan gespeichert.", "Research plan saved."), "success")
    return redirect(url_for("study_plan.page", survey_id=survey.id))


def progress(survey):
    """The data collection against the power analysis (PA4, concept poweranalyse-konzept.md), None without one:
    {"completed", "marked", "usable" (completed minus what quality assurance marks), "need" (usable participations the
    plan asks for), "missing", "rate" (share left out so far; the planned one while fewer than RATE_FROM are there),
    "more" (completions still to come at that rate), "end" (a larger end of data collection, or None), "short" (the
    rows below their number: "reached" only without them), "rows":
    [{"n" (number of the hypothesis), "p" (power_of), "have", "need", "per_group" (bool), "share"}]}. Counted in the
    data pool of the results page (completed participations); the group sizes are those the planned test takes.
    No test result is shown: whoever looks at p and then goes on or stops raises the error rate (Simmons et al., 2011)."""
    import math

    from app import compare, hypotheses
    from app.surveys import stored_pool

    ps = study_plan.power_summary(survey)
    if not ps:
        return None
    pool = {**stored_pool(survey), "all": False}
    table = compare.table_of(survey, {**pool, "drop": False})
    completed = len(table)
    usable_rows = table.keep(lambda r: r.get("qc_marked") != 1)
    marked = completed - len(usable_rows)
    usable = len(usable_rows)
    rate = marked / completed if completed >= RATE_FROM else ps["exclusions"] / 100
    rate = min(rate, 0.9)
    from app import lang as ui_lang

    found = hypotheses.evaluate(survey, usable_rows, ui_lang.current()) if usable else []
    rows = []
    for (i, p), out in zip(ps["rows"], found or [{}] * len(ps["rows"])):
        if not p["n"]:
            continue
        sizes = out.get("sizes") if out else None
        if p["analysis"] in ("t", "u", "anova", "kw"):
            groups = p["groups"]
            need = math.ceil(p["n"] / max(p["groups"], 1))
            # every planned group counts, also one below MIN_GROUP that the test leaves out, and a group without
            # answers counts 0: 60/60/3 with 53 needed per group is not reached (audit 2026-10-10, B-17)
            ns = sorted((g["n"] for g in (out or {}).get("groups") or []), reverse=True)[:groups]
            have = min(ns + [0] * (groups - len(ns))) if groups else 0
            rows.append({"n": i, "p": p, "have": have, "need": need, "per_group": True, "groups": groups,
                         "share": min(1.0, have / need) if need else 1.0})
        else:
            have = (sizes if isinstance(sizes, int) else sum(sizes)) if sizes else 0
            rows.append({"n": i, "p": p, "have": have, "need": p["n"], "per_group": False, "share": min(1.0, have / p["n"])})
    missing = max(0, ps["n"] - usable)
    more = math.ceil(missing / (1 - rate) - 1e-9) if missing else 0
    end = None
    if missing and survey.max_responses and survey.status in ("draft", "active", "paused") and completed + more > survey.max_responses:
        end = completed + more
    # the total alone is not enough: a hypothesis counts its smallest group or its valid pairs (PA-4)
    short = [row for row in rows if row["share"] < 1]
    return {"completed": completed, "marked": marked, "usable": usable, "need": ps["n"], "missing": missing,
            "short": short, "only_real": list(pool["sources"]) == ["real"],
            "rate": rate, "planned_rate": ps["exclusions"] / 100, "measured": completed >= RATE_FROM, "more": more,
            "end": end, "rows": rows}


RATE_FROM = 20  # completions from which the share left out so far stands for the planned one (Festlegung)


@bp.route("/<sid:survey_id>/researchdesign/state")
@login_required
def progress_part(survey_id):
    """The box "Stand gegen die Poweranalyse" of the page "Datenerhebung", fetched after the page (it reads the data
    pool and the quality assurance)."""
    from flask import render_template

    from app import surveys

    survey = surveys.get_survey(survey_id)
    return render_template("surveys/_power_progress.html", survey=survey, pr=progress(survey))


@bp.route("/<sid:survey_id>/researchdesign/pilot", methods=["GET", "POST"])
@login_required
def pilot(survey_id):
    """The expected effect of a hypothesis from an earlier survey (PA6, app/power_pilot.py): the other surveys of the
    person or group that measured both variables, with the effect and its safeguard value; "übernehmen" sets it as the
    expected effect with "Vorstudie oder Pilotdaten" and the survey as the reason."""
    from flask import render_template

    from app import power_pilot, surveys
    from app.models import Survey

    survey = surveys.get_survey(survey_id)
    plan = study_plan.plan_of(survey)
    hid = request.values.get("h", "")
    h = next((x for x in plan["hypotheses"] if x.get("id") == hid), None)
    if h is None:
        abort(404)
    if request.method == "POST":
        if not survey.can(current_user, "editor"):
            abort(403)
        source = db.session.get(Survey, request.form.get("source", type=db_id) or 0)
        if source is None or source.id == survey.id or source.role_of(current_user) is None:
            abort(404)
        found = power_pilot.estimate(source, h, study_plan.power_of(survey, h)["analysis"])
        which = request.form.get("which")
        value = (found or {}).get("safeguard" if which == "safeguard" else "effect")
        from app import power

        if not found or value is None or not power.valid_effect(study_plan.power_of(survey, h)["analysis"], round(value, 3)):
            flash(de_en("Dieser Wert lässt sich nicht übernehmen.", "This value cannot be used."), "error")
            return redirect(url_for("study_plan.pilot", survey_id=survey.id, h=hid))
        before = copy.deepcopy(plan)
        h["effect"], h["basis"] = round(value, 3), "pilot"
        h["basis_note"] = study_plan._text(de_en("Befragung „{t}“ (n = {n}), {how}", "Survey “{t}” (n = {n}), {how}",
                                      t=source.title, n=found["n"],
                                      how=(de_en("untere Grenze des 60-%-Intervalls (Safeguard)",
                                                 "lower end of the 60% interval (safeguard)")
                                           if which == "safeguard" else de_en("Punktschätzer", "point estimate"))), 300)
        if survey.status != "draft" and study_plan._changes(before, plan):
            plan["deviations"].append({"at": study_plan._today(), "what": "Erwarteter Effekt aus Vorstudie",
                                       "by": getattr(current_user, "name", "") or "", "by_id": getattr(current_user, "id", None)})
        survey.study_plan = plan
        db.session.commit()
        flash(de_en("Erwarteten Effekt übernommen.", "Expected effect applied."), "success")
        return redirect(url_for("study_plan.page", survey_id=survey.id))
    number = plan["hypotheses"].index(h) + 1
    return render_template("surveys/power_pilot.html", survey=survey, h=h, number=number, p=study_plan.power_of(survey, h),
                           found=power_pilot.candidates(survey, h, current_user),
                           sources=[(de_en("Erwarteter Effekt aus einer früheren Befragung: Safeguard Power",
                                           "Expected effect from an earlier survey: safeguard power"),
                                     [power_pilot.PERUGINI, power_pilot.ALBERS_LAKENS])])


@bp.route("/<sid:survey_id>/researchdesign/goal", methods=["POST"])
@login_required
def take_target(survey_id):
    """„Als Ziel übernehmen“ of the sample size planner (UI/UX audit 2026-10-05, V10): the number becomes the target
    of the study plan and goes on to the end of the field period (filled in there, saved with the start)."""
    from app import surveys

    survey = surveys.get_survey(survey_id)
    n = study_plan._int(request.form.get("n"))
    if n is None:
        abort(400)
    # the expected exclusions the calculator planned with go along, so that the plan's line of the sample model
    # names the same numbers as the calculator (S3); an empty field leaves the plan's value
    excl = study_plan._percent(request.form.get("excl"))
    if survey.can(current_user, "editor"):
        plan = study_plan.plan_of(survey)
        if plan["sample"]["target"] != n or (excl is not None and plan["sample"]["exclusions"] != excl):
            before = copy.deepcopy(plan)
            plan["sample"]["target"] = n
            if excl is not None:
                plan["sample"]["exclusions"] = excl
            if survey.status != "draft" and study_plan._changes(before, plan):
                plan["deviations"].append({"at": study_plan._today(), "what": "Stichprobe",
                                           "by": getattr(current_user, "name", "") or "", "by_id": getattr(current_user, "id", None)})
            survey.study_plan = plan
            db.session.commit()
            flash(de_en("Stichprobenziel {n} in den Studienplan übernommen.",
                        "Sample target {n} taken into the research plan.", n=n), "success")
    return redirect(url_for("surveys.field", survey_id=survey.id, max_responses=n) + "#status")


@bp.route("/<sid:survey_id>/researchdesign/panel-power", methods=["POST"])
@login_required
def panel_power(survey_id):
    """„Power per Simulation prüfen“ of the hypotheses "Wirkung über die Zeit" (app/panel/models.start_power)."""
    from flask import current_app

    from app import surveys
    from app.panel import models as panel_models

    survey = surveys.get_survey(survey_id)
    state = panel_models.start_power(survey, background=not current_app.config.get("HB_SYNC"))
    if state == "started":
        flash(de_en("Simulation gestartet; sie läuft im Hintergrund, die Seite zeigt das Ergebnis beim nächsten Laden.",
                    "Simulation started; it runs in the background, the page shows the result when loaded again."),
              "success")
    elif state == "running":
        flash(de_en("Die Simulation läuft bereits.", "The simulation is already running."), "info")
    elif state == "nothing":
        flash(de_en("Für die Simulation fehlen ein erwarteter Effekt oder eine Fallzahl.",
                    "The simulation needs an expected effect and a sample size."), "error")
    elif state == "too_large":
        flash(de_en("Effekte zu groß für die Planungsannahmen: Die Varianz bliebe nicht bei 1, simuliert würde ein "
                    "anderer Effekt. Bitte die erwarteten Effekte prüfen.",
                    "Effects too large for the planning assumptions: the variance would not stay at 1, another effect "
                    "would be simulated. Please check the expected effects."), "error")
    return redirect(url_for("study_plan.page", survey_id=survey.id) + "#plan-panel-power")


@bp.route("/<sid:survey_id>/researchdesign/sem-power", methods=["POST"])
@login_required
def sem_power(survey_id):
    """„Power per Simulation prüfen“ (SEM extensions 2026-10-17, point 16): start the simulation of the planned model
    in the background, like the bootstrap (app/sem/model.start_power)."""
    from flask import current_app

    from app import surveys
    from app.sem import model as sem_model
    from app.sem import planning as sem_planning

    survey = surveys.get_survey(survey_id)
    state = sem_planning.start_power(survey, background=not current_app.config.get("HB_SYNC"))
    if state == "started":
        flash(de_en("Simulation gestartet; sie läuft im Hintergrund, die Seite zeigt das Ergebnis beim nächsten Laden.",
                    "Simulation started; it runs in the background, the page shows the result when loaded again."),
              "success")
    elif state == "running":
        flash(de_en("Die Simulation läuft bereits.", "The simulation is already running."), "info")
    elif state == "nothing":
        flash(de_en("Für die Simulation fehlen ein kovarianzbasiertes Modell, ein erwarteter Effekt oder eine Fallzahl.",
                    "The simulation needs a covariance-based model, an expected effect and a sample size."), "error")
    return redirect(url_for("study_plan.page", survey_id=survey.id) + "#plan-sem-power")


@bp.route("/<sid:survey_id>/researchdesign/assign", methods=["POST"])
@login_required
@autosave.aware
def assign(survey_id):
    """From the element editor: this element measures what explains or what is explained in a hypothesis."""
    from app import surveys

    survey = surveys.get_survey(survey_id)
    if not survey.can(current_user, "editor"):
        abort(403)
    code = request.form.get("code", "")
    if study_plan._item(survey, code) is None:
        abort(404)
    plan = study_plan.plan_of(survey)
    # one row per hypothesis with a box for each role (UI/UX audit 2026-10-05, V3): only the roles of the rows the
    # page showed change, and only where the box differs from the plan; other roles of this element stay
    shown = set(request.form.getlist("h"))
    ticked = set(request.form.getlist("role"))  # "<hypothesis id>:iv" | "<hypothesis id>:dv"
    changed = False
    for h in plan["hypotheses"]:
        if h["id"] not in shown:
            continue
        for role in study_plan.role_keys(h.get("kind")):  # the boxes the row showed
            want = f"{h['id']}:{role}" in ticked
            if want and h.get(role) != code:
                h[role], changed = code, True
            elif not want and h.get(role) == code:
                h[role], changed = "", True
    if changed and survey.status != "draft":
        plan["deviations"].append({"at": study_plan._today(),
                                   "what": f"Zuordnung von {code} geändert",
                                   "by": getattr(current_user, "name", "") or "", "by_id": getattr(current_user, "id", None)})
    survey.study_plan = plan
    db.session.commit()
    flash(de_en("Zuordnung gespeichert.", "Assignment saved."), "success")
    from app.links import local_path

    # only a page of this site ("/\host" too would lead elsewhere; security audit 2026-10-06, H4)
    back = local_path(request.form.get("back")) or url_for("study_plan.page", survey_id=survey.id)
    return redirect(back)
