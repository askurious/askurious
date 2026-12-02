"""The request's side of study_plan: applying what the form sent."""
from flask import flash
from flask_login import current_user

from app import study_plan


def apply(survey, form):
    """Store what the form sent; after the start, note the change as a deviation (S7)."""
    if "research_question" in form:
        survey.research_question = (form.get("research_question") or "").strip()[:2000]
    before = study_plan.plan_of(survey)
    after = study_plan.from_form(survey, form)
    after["deviations"] = before["deviations"]
    if survey.status != "draft":
        changed = study_plan._changes(before, after)
        if changed:
            after["deviations"] = before["deviations"] + [{
                "at": study_plan._today(), "what": ", ".join(changed),
                "by": getattr(current_user, "name", "") or "", "by_id": getattr(current_user, "id", None)}]
    survey.study_plan = after
    # the design lays out the questionnaire once: conditions in a randomisation, a vignette loop (user test 2026-10-27)
    from app import design_layout

    laid_out = design_layout.lay_out(survey, before["design"], after["design"])
    if laid_out:
        flash(laid_out, "info")
