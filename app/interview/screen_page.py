"""The pages of the interviewee's own screen: the link, connecting, the state and the answers. The pairing and what is
shown stand in app/interview/screen.py, which has no pages (architecture review 2026-11-29, E5)."""
import base64
import hmac
import secrets

from flask import Blueprint, abort, jsonify, redirect, render_template, request, session, url_for

from app.extensions import db
from app.interview import screen as interview_screen
from app.interviewer import interviewer_or_signed_in
from app.models import Response


bp = Blueprint("interview_screen", __name__, url_prefix="/guide")  # the interview view (researchers' side)


public_bp = Blueprint("interview_screen_public", __name__, url_prefix="/screen")  # the device (participants' side)


def link(survey, key):
    from app.hosts import participant_base

    return participant_base() + url_for("interview_screen_public.page", code=survey.code) + "#" + key


@bp.route("/<code>/interviews/<int:rid>/screen/connect", methods=["POST"])
@interviewer_or_signed_in
def connect_view(code, rid):
    """A new link and its QR code (shown once). A link made again ends the device of the old one."""
    from flask_login import current_user

    from app import interviewer, security_log
    from app.interview import audio as interview_audio
    from app.links import qr

    survey, row = interview_screen._row(code, rid)
    if row.status == Response.COMPLETED:
        abort(409)
    access = interviewer.actor(survey)
    by = access.created_by_id if access is not None else current_user.id
    key = interview_audio.retried(lambda: interview_screen.connect(row, by))
    url = link(survey, key)
    security_log.event("interview_screen_link", target=survey.code)
    return jsonify(ok=True, link=url, qr="data:image/svg+xml;base64," + base64.b64encode(qr(url)).decode(),
                   **interview_screen.status(survey, row))


@bp.route("/<code>/interviews/<int:rid>/screen/disconnect", methods=["POST"])
@interviewer_or_signed_in
def disconnect_view(code, rid):
    from app.interview import audio as interview_audio

    survey, row = interview_screen._row(code, rid)
    interview_audio.retried(lambda: interview_screen.disconnect(row))
    return jsonify(ok=True, **interview_screen.status(survey, row))


@bp.route("/<code>/interviews/<int:rid>/screen/release", methods=["POST"])
@interviewer_or_signed_in
def release_view(code, rid):
    """Show a task on the screen ("task": its id) or take it back ("task" empty)."""
    from app.interview import audio as interview_audio
    from app.interview import tasks as interview_tasks

    survey, row = interview_screen._row(code, rid)
    if not interview_screen.valid(row):
        return jsonify(ok=False, error="gone", **interview_screen.status(survey, row)), 409
    data = request.get_json(silent=True)
    wanted = str(data.get("task") or "") if isinstance(data, dict) else request.form.get("task", "")
    item = None
    if wanted == interview_screen.SHORT:  # the Kurzfragebogen as a whole (Ralf 2026-10-22, A)
        if not interview_screen.short_items(survey):
            abort(404)
        item = interview_screen.SHORT
    elif wanted:
        item = next((i for i in interview_tasks.tasks(survey) if str(i.id) == wanted), None)
        if item is None:
            abort(404)
    interview_audio.retried(lambda: interview_screen.release(survey, row, item))
    return jsonify(ok=True, **interview_screen.status(survey, row))


@bp.route("/<code>/interviews/<int:rid>/screen/state")
@interviewer_or_signed_in
def state_view(code, rid):
    survey, row = interview_screen._row(code, rid)
    return jsonify(interview_screen.status(survey, row))


@bp.route("/<code>/interviews/<int:rid>/screen/task/short")
@interviewer_or_signed_in
def edit_short_view(code, rid):
    """The Kurzfragebogen to change in the interview view after the screen sent it (E2), drawn fresh in a frame."""
    from app.interview import data as interview_data

    survey, row = interview_screen._row(code, rid)
    items = interview_screen.short_items(survey)
    if not items:
        abort(404)
    return render_template("interview/screen_edit.html", survey=survey, row=row, items=items, part=interview_screen.SHORT, task=None,
                           form_answers=interview_data.form_answers(survey, row))


@bp.route("/<code>/interviews/<int:rid>/screen/task/<int:iid>")
@interviewer_or_signed_in
def edit_view(code, rid, iid):
    """The result of one task to change in the interview view (E8), drawn fresh in a frame of the task's card: the
    form of the interview view would still hold what it held before the screen sent its result."""
    from app.interview import data as interview_data
    from app.interview import tasks as interview_tasks

    survey, row = interview_screen._row(code, rid)
    item = next((i for i in interview_tasks.tasks(survey) if i.id == iid), None)
    if item is None:
        abort(404)
    return render_template("interview/screen_edit.html", survey=survey, row=row, items=[item], part="task", task=item,
                           form_answers=interview_data.form_answers(survey, row))


# --- the device (participants' side) --------------------------------------------------------------------------------


def _guide(code):
    from app.models import Survey

    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.interview is None or survey.archived:
        abort(404)
    return survey


def _bound(survey):
    """The interview this device is bound to, or None (no session, the link renewed or ended, another device)."""
    mine = (session.get(interview_screen.SESSION_KEY) or {}).get(str(survey.id))
    if not isinstance(mine, dict) or not isinstance(mine.get("r"), int):
        return None
    row = db.session.get(Response, mine["r"])
    if row is None or row.survey_id != survey.id or row.interview is None:
        return None
    s = interview_screen.entry(row)
    if not (s.get("d") and isinstance(mine.get("d"), str) and hmac.compare_digest(s["d"], mine["d"])
            and isinstance(mine.get("h"), str) and hmac.compare_digest(s.get("h", "")[:16], mine["h"]) and interview_screen.valid(row)):
        return None
    return row


def _forget(survey):
    mine = dict(session.get(interview_screen.SESSION_KEY) or {})
    if mine.pop(str(survey.id), None) is not None:
        session[interview_screen.SESSION_KEY] = mine


@public_bp.route("/<code>")
def page(code):
    survey = _guide(code)
    row = _bound(survey)
    item = interview_screen.released(survey, row) if row is not None else None
    short = row is not None and interview_screen.short_out(row)
    if row is not None:
        interview_screen._seen(row)
    shown = interview_screen.short_items(survey) if short else [item] if item is not None else []
    answers = {i.id: row.answers[str(i.id)] for i in shown if (row.answers or {}).get(str(i.id)) not in (None, "", [], {})}
    return render_template("interview/screen.html", survey=survey, lang=survey.default_language, bound=row is not None,
                           item=item, items=shown, short=short, answers=answers, key=interview_screen._key(survey, row) if row is not None else "open",
                           rev=interview_screen.entry(row).get("rev", 0) if row is not None else 0, poll=interview_screen.POLL_SECONDS,
                           problem=request.args.get("problem", ""))


def _refused(survey, reason):
    from app import security_log

    security_log.event("interview_screen_refused", target=survey.code, reason=reason)
    return redirect(url_for("interview_screen_public.page", code=survey.code, problem=reason))


@public_bp.route("/<code>/open", methods=["POST"])
def open_link(code):
    """The key from the address's "#" (interview-screen.js): binds this device to the interview of the key."""
    from app import limits
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data

    survey = _guide(code)
    if not limits.allow_screen_try(count=False):
        return _refused(survey, "many")
    key = request.form.get("key", "").strip()[:100]
    digest = interview_screen._digest(key) if key else ""
    row = next((r for r in interview_data.interviews(survey)
                if digest and hmac.compare_digest(interview_screen.entry(r).get("h", ""), digest)), None)
    if row is None:
        limits.allow_screen_try()
        return _refused(survey, "unknown")
    if not interview_screen.valid(row):
        return _refused(survey, "ended")
    mine = (session.get(interview_screen.SESSION_KEY) or {}).get(str(survey.id))
    s = interview_screen.entry(row)
    if s.get("d"):  # one device only: the same browser again is welcome, another one is refused
        if isinstance(mine, dict) and mine.get("r") == row.id and isinstance(mine.get("d"), str) and hmac.compare_digest(mine["d"], s["d"]):
            return redirect(url_for("interview_screen_public.page", code=survey.code))
        return _refused(survey, "taken")
    device = secrets.token_urlsafe(16)

    def bind():
        current = interview_screen.entry(row)
        if current.get("h") != digest or current.get("d"):
            return False
        current.update(d=device, seen=interview_screen._now())
        interview_screen._store(row, current)
        return True

    if not interview_audio.retried(bind):
        return _refused(survey, "taken")
    session[interview_screen.SESSION_KEY] = {**(session.get(interview_screen.SESSION_KEY) or {}), str(survey.id): {"r": row.id, "d": device, "h": digest[:16]}}
    from app import security_log

    security_log.event("interview_screen_opened", target=survey.code)
    return redirect(url_for("interview_screen_public.page", code=survey.code))


@public_bp.route("/<code>/state")
def state(code):
    survey = _guide(code)
    row = _bound(survey)
    if row is None:
        _forget(survey)
        return jsonify(key="ended")
    interview_screen._seen(row)
    return jsonify(key=interview_screen._key(survey, row))


@public_bp.route("/<code>/answer", methods=["POST"])
def answer(code):
    """The answer to the task released now, nothing else: stored as a result of the interview, given on the screen."""
    from app import limits
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data
    from app.ui_i18n import tr

    survey = _guide(code)
    row = _bound(survey)
    if row is None:
        return jsonify(ok=False, error="ended"), 409
    short = interview_screen.short_out(row)
    item = interview_screen.released(survey, row)
    wanted = interview_screen.SHORT if short else str(item.id) if item is not None else None
    if wanted is None or request.form.get("task") != wanted or request.form.get("rev") != str(interview_screen.entry(row).get("rev", 0)):
        return jsonify(ok=False, error="closed"), 409  # taken back or another task meanwhile
    if not limits.allow_screen_answer():
        return jsonify(ok=False, error="busy"), 429
    form = request.form.copy()
    if short:  # the Kurzfragebogen: stored as the view stores it; its required questions hold here (E1)
        form["part"] = "short"
        form.pop("task", None)

        def take_short():
            errors = interview_data.save_forms(survey, row, form, by="screen")
            interview_screen.note_short(row, "screen")
            return errors or interview_data.missing_required(survey, row, "short")

        errors = interview_audio.retried(take_short)
        if errors:
            return jsonify(ok=False, error="invalid", errors={str(k): v for k, v in errors.items()}), 400
        return jsonify(ok=True)
    form["part"], form["task"] = "task", str(item.id)

    def take():
        form["t"] = str(interview_audio.clock(row))
        return interview_data.save_forms(survey, row, form, by="screen")

    errors = interview_audio.retried(take)
    if errors:
        return jsonify(ok=False, error="invalid", errors={str(k): v for k, v in errors.items()}), 400
    if (row.answers or {}).get(str(item.id)) in (None, "", [], {}):
        return jsonify(ok=False, error="empty", message=tr(survey.default_language, "Bitte zuerst die Aufgabe bearbeiten.",
                                                           "Please work on the task first.")), 400
    return jsonify(ok=True)
