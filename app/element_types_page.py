"""The pages of app/element_types.py (the blueprint "element_types"). Its logic stays in app/element_types.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, render_template, request
from flask_login import current_user

from app import element_types, items
from app.ainstein_designs import DESIGN_NAMES


bp = Blueprint("element_types", __name__, url_prefix="/itemtypes")


@bp.route("/")
def index():
    """All element types with what each can and is good for. Also without an account (Philipp, 2026-10-09: linked
    from the landing page): then without the counts of one's own surveys and without experimental types."""
    q = (request.args.get("q") or "").strip()[:100]
    design = request.args.get("design") if request.args.get("design") in DESIGN_NAMES else ""
    signed_in = current_user.is_authenticated
    counts = element_types.survey_counts(current_user) if signed_in else {}
    kinds = [k for k in items.all_types() if (element_types.visible(k) if signed_in else not getattr(k, "experimental", None))]
    groups = []
    for g, members in element_types.grouped(kinds):
        shown_entries = [element_types.entry(k, counts.get(k.key, 0)) for k in members
                         if (not design or design in k.fact_sheet.designs)]
        if q:
            shown_entries = [e for e in shown_entries if element_types._matches(e, q)]
        if shown_entries:
            groups.append((g, element_types.shown(element_types.GROUPS[g]), shown_entries))
    return render_template("element_types/index.html", groups=groups, q=q, design=design,
                           designs=[(d, element_types.shown(n)) for d, n in DESIGN_NAMES.items()], total=len(kinds),
                           hits=sum(len(e) for _, _, e in groups))
