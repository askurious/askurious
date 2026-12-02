"""The request's side of memos: a new memo from the form."""
from flask import abort

from app.extensions import db
from app.lang import de_en
from app.models import CodingCategory, CodingMemo
from app.transcript_coding import memos
from app.transcript_coding.view import codings


def create(project, who, kind, text, rid=None, coding_id=None, cat_id=None):
    """A new memo; returns (memo, problem)."""
    text = memos._clean(text)
    if not text:
        return None, de_en("Bitte einen Text eingeben.", "Please enter a text.")
    if kind not in memos.KINDS:
        abort(400)
    memo = CodingMemo(project_id=project.id, kind=kind, text=text, author_key=who.key, author_id=who.user_id,
                      author_name=(who.name or "")[:200])
    if kind == CodingMemo.CATEGORY:
        cat = db.session.get(CodingCategory, cat_id) if isinstance(cat_id, int) else None
        if cat is None or cat.project_id != project.id or cat.removed_at is not None:
            abort(404)
        memo.category_id = cat.id
    else:
        rows = memos._rows(project, who)
        row = rows.get(rid) if isinstance(rid, int) else None
        if row is None:
            abort(404)
        memo.response_id = row.id
        if kind == CodingMemo.PASSAGE:
            from app.transcript_coding.double import visible as visible_codings

            found = [c for c in visible_codings(project, who, row, codings(row, project.id)) if c.get("id") == coding_id]
            if not found:
                abort(404)
            memo.coding_id = str(coding_id)[:24]
    db.session.add(memo)
    db.session.commit()
    return memo, None
