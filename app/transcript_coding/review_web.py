"""The request's side of the review: merging and the way back."""
from flask import abort, redirect

from app.lang import de_en
from app.models import CodingCategory, utcnow
from app.transcript_coding import review
from app.transcript_coding.base import _event, live


def merge(project, source, target, who, reason, values=None):
    """Merge `source` into `target` at once; returns a problem or None. `values` (the dialog "Zusammenführen und
    vereinheitlichen", Ralf 2026-10-28): the name, definition and delimitation the merged category keeps, and which
    anchor example ("target" or "source"); old names go into "früher auch". Everything before is kept in the history,
    so that taking it back restores both exactly."""
    if not review.may_merge(project, source, target, who):
        return de_en("Diese beiden lassen sich so nicht zusammenführen.", "These two cannot be merged like this.")
    if target.removed_at is not None or target.merged_into is not None or source.merged_into is not None:
        abort(404)
    reason = " ".join(str(reason or "").split())[:1000]
    from app.transcript_coding.base import MAX_DEPTH, height, level_of

    kids = [c for c in live(project) if c.parent_id == source.id]
    if kids and level_of(target, {c.id: c for c in live(project)}) + height(project, source) - 1 > MAX_DEPTH:
        return de_en("Dann stünde etwas tiefer als {n} Ebenen.", "Something would then stand deeper than {n} levels.", n=MAX_DEPTH)
    moved = []
    for c in kids:  # what stood below it goes along under the target, on every level
        c.parent_id = target.id
        moved.append(c.id)
    from app.transcript_coding.base import NAME_MAX, _clean, _key, _text

    before = {k: (list(getattr(target, k)) if isinstance(getattr(target, k), list) else
                  dict(getattr(target, k)) if isinstance(getattr(target, k), dict) else getattr(target, k)) for k in review.UNIFY}
    values = values or {}
    name = _clean(values.get("name"), NAME_MAX) or target.name
    if _key(name) != _key(target.name):
        siblings = [c for c in live(project) if c.id not in (source.id, target.id) and c.parent_id == target.parent_id
                    and (c.kind == CodingCategory.SUB) == (target.kind == CodingCategory.SUB)]
        if any(_key(c.name) == _key(name) for c in siblings):
            return de_en("„{name}“ gibt es dort schon.", "“{name}” already exists there.", name=name)
    ids = review._merged_ids(project, source.id)
    source.merged_into = target.id
    old_names = [target.name] if name != target.name else []
    target.former_names = [n for n in dict.fromkeys((target.former_names or []) + old_names + [source.name]
                                                     + list(source.former_names or [])) if n != name] or None
    target.name = name
    if "definition" in values:
        target.definition = _text(values.get("definition"))
    if "delimitation" in values:
        target.delimitation = _text(values.get("delimitation"))
    if values.get("anchor") == "source" and source.anchor:
        target.anchor = source.anchor
    elif not target.anchor and source.anchor:
        target.anchor = source.anchor
    target.updated_at = source.updated_at = utcnow()
    unified = any(before[k] != getattr(target, k) for k in ("name", "definition", "delimitation"))
    _event(project, who, "merged", target, {"source": source.id, "source_name": source.name, "target": target.id,
                                            "target_name": before["name"], "moved": moved, "before": before,
                                            "unified": unified, "after_name": target.name,
                                            "affected": review.affected(project, ids, but=who.key)}, reason=reason)
    return None


def _back(survey, project, anchor=""):
    from app.transcript_coding.base import _project_url

    return redirect(_project_url(survey, project, anchor))
