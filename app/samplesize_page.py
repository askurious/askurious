"""The pages of app/samplesize.py (the blueprint "samplesize"). Its logic stays in app/samplesize.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, render_template, request
from flask_login import current_user, login_required

from app import samplesize
from app.extensions import db
from app.models import Survey


bp = Blueprint("samplesize", __name__, url_prefix="/sample-size")


def _survey():
    sid = request.args.get("survey", type=int)
    s = db.session.get(Survey, sid) if sid else None
    return s if s is not None and s.role_of(current_user) is not None else None


@bp.route("/")
@login_required
def index():
    survey = _survey()
    conjoint = maxdiff = paired = None
    if survey:
        items = [i for b in survey.blocks for i in b.items]
        cj = next((i for i in items if i.type == "conjoint"), None)
        if cj:
            levels = cj.kind.level_counts(cj)
            conjoint = {"code": cj.code, "tasks": cj.config.get("tasks", 8), "alternatives": cj.config.get("alternatives", 2),
                        "levels": max(levels or [3])}
        md = next((i for i in items if i.type == "maxdiff"), None)
        if md and md.kind.n_items(md) >= 4:
            maxdiff = {"code": md.code, "statements": md.kind.n_items(md), "set_size": md.config.get("set_size", 4),
                       "sets": md.kind.n_sets(md)}
        pc = next((i for i in items if i.type == "paired"), None)
        if pc and pc.kind.n_items(pc) >= 3:
            paired = {"code": pc.code, "options": pc.kind.n_items(pc), "pairs": pc.kind.n_pairs(pc)}
    default = "conjoint" if conjoint else "maxdiff" if maxdiff else "pairedcmp" if paired else "groups"
    # the power of the part-worths from the survey's own design (PA7; for everyone since 2026-10-10, before experimental)
    choice_power = {}
    if survey:
        from app import power_choice

        if conjoint:
            choice_power["conjoint"] = power_choice.conjoint(cj)
        if maxdiff:
            choice_power["maxdiff"] = power_choice.maxdiff(md)
        if paired:
            choice_power["pairedcmp"] = power_choice.paired(pc)
    from app.power_choice import DE_BEKKER_GROB, LOUVIERE

    prefill = _prefill()
    # the expected exclusions of the research plan, as its power analysis counts them (UI/UX audit 2026-10-07, W2)
    from app import sample_model, study_plan

    planned = study_plan.plan_of(survey)["sample"].get("exclusions") if survey else None
    exclusions = prefill.get("excl", planned if planned is not None else study_plan.EXCLUSIONS)
    return render_template("samplesize/index.html", survey=survey, conjoint=conjoint, maxdiff=maxdiff, paired=paired, sources=samplesize.sources(),
                           design=request.args.get("design", default), prefill=prefill, holm=samplesize._holm(prefill), choice_power=choice_power,
                           choice_sources=[DE_BEKKER_GROB, LOUVIERE], exclusions=exclusions,
                           exclusions_from_plan="excl" not in prefill and planned is not None,
                           calc=sample_model.for_calculator(survey))


def _prefill():
    out = {}
    for key, (lo, hi) in samplesize.PREFILL.items():
        value = request.args.get(key, type=float)
        if value is not None and lo <= value <= hi:
            out[key] = int(value) if key in ("groups", "rows", "cols", "df", "excl") else value
    return out
