"""The pages of app/transcript_coding/memos.py (routes on the blueprint it imports). Its logic stays in app/transcript_coding/memos.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import abort, flash, jsonify, redirect, request, url_for

from app.extensions import db
from app.lang import de_en
from app.models import CodingMemo
from app.transcript_coding import memos as transcript_coding_memos
from app.transcript_coding import memos_web as transcript_coding_memos_web
from app.transcript_coding.base import _in, signed_in_or_coder
from app.transcript_coding.pages import bp


def _memo(project, who, mid, include_deleted=False):
    memo = db.session.get(CodingMemo, mid)
    if memo is None or memo.project_id != project.id:
        abort(404)
    if memo.id not in {m.id for m in transcript_coding_memos.visible(project, who, include_deleted=include_deleted)}:
        abort(404)
    if not transcript_coding_memos.may_change(who, memo):
        abort(403)
    return memo


# --- routes --------------------------------------------------------------------------------------------------------


def _payload():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else request.form


def _answer(ok, survey, project, memo=None, who=None, error="", status=200):
    if request.is_json or request.headers.get("X-Requested-With") == "fetch":
        if not ok:
            return jsonify(ok=False, error=error), status
        return jsonify(ok=True, memo=transcript_coding_memos.as_json(memo, who) if memo is not None else None)
    if not ok:
        flash(error, "error")
    back = request.form.get("back") or url_for("transcript_coding.overview", code=survey.code, pid=project.id)
    if not back.startswith("/") or back.startswith(("//", "/\\")):  # only an address of this server
        back = url_for("transcript_coding.overview", code=survey.code, pid=project.id)
    return redirect(back)


@bp.route("/<code>/interviews/coding/<int:pid>/memos", methods=["POST"])
@signed_in_or_coder
def add_memo(code, pid):
    survey, project, who = _in(code, pid)
    data = _payload()
    transcript_coding_memos.purge()
    memo, problem = transcript_coding_memos_web.create(project, who, str(data.get("kind") or ""), data.get("text"), rid=transcript_coding_memos._int(data.get("rid")),
                           coding_id=data.get("coding") or None, cat_id=transcript_coding_memos._int(data.get("cat")))
    if problem:
        return _answer(False, survey, project, error=problem, status=400)
    return _answer(True, survey, project, memo, who)


@bp.route("/<code>/interviews/coding/<int:pid>/memos/<int:mid>", methods=["POST"])
@signed_in_or_coder
def edit_memo(code, pid, mid):
    survey, project, who = _in(code, pid)
    memo = _memo(project, who, mid)
    text = transcript_coding_memos._clean(_payload().get("text"))
    if not text:
        return _answer(False, survey, project, error=de_en("Bitte einen Text eingeben.", "Please enter a text."), status=400)
    if text != memo.text:
        transcript_coding_memos.rewrite(memo, text)
        db.session.commit()
    return _answer(True, survey, project, memo, who)


@bp.route("/<code>/interviews/coding/<int:pid>/memos/<int:mid>/delete", methods=["POST"])
@signed_in_or_coder
def delete_memo(code, pid, mid):
    survey, project, who = _in(code, pid)
    memo = _memo(project, who, mid)
    transcript_coding_memos.delete(memo)
    transcript_coding_memos.purge()
    db.session.commit()
    return _answer(True, survey, project, memo, who)


@bp.route("/<code>/interviews/coding/<int:pid>/memos/<int:mid>/restore", methods=["POST"])
@signed_in_or_coder
def restore_memo(code, pid, mid):
    """"Rückgängig" after deleting: the memo comes back while its day has not passed."""
    survey, project, who = _in(code, pid)
    memo = _memo(project, who, mid, include_deleted=True)
    transcript_coding_memos.restore(memo)
    db.session.commit()
    return _answer(True, survey, project, memo, who)
