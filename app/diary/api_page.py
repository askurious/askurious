"""The pages of app/diary/api.py (the blueprint "diary_api"). Its logic stays in app/diary/api.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import json
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for

from app.diary import api as diary_api
from app.diary import api_web as diary_api_web
from app.diary import base as diary
from app.extensions import csrf, db
from app.models import Enrolment, Response, Survey, new_pid, utcnow


bp = Blueprint("diary_api", __name__)


def _body():
    """The JSON body as a dict; {} without a body; None (answered 400) for a body that is no JSON object: a list, a
    number, a text, or JSON nested too deeply (audit 2026-10-11, N9, N10: these gave 500)."""
    data = request.get_json(silent=True)
    if data is None:
        return None if request.get_data(cache=True) else {}
    return data if isinstance(data, dict) else None


@bp.route(diary_api.API + "/join/<code>")
def join(code):
    survey, test = diary.by_code(code)
    if survey is None:
        return diary_api._wrong_code(test)
    if test == "used":  # a personal code someone joined with, which may not connect again now
        return diary_api._refuse("used", 409)
    if not diary.accepting(survey, test):
        return diary_api._refuse("closed", 409)
    return diary_api._ok(**diary.public_json(survey, diary_api._lang(survey, request.args.get("lang"))), test=test in ("test", "fast"),
               **({"rejoin": True} if test == "rejoin" else {}))


@bp.route(diary_api.API + "/enrol", methods=["POST"])
@csrf.exempt
def enrol():
    """A new person. The entry part is its first participation; until it is completed the person is "pending"."""
    from app import limits

    data = _body()
    if data is None:
        return diary_api._refuse("unknown", 400)
    survey, test = diary.by_code(data.get("code") if isinstance(data.get("code"), str) else "")
    if survey is None:
        return diary_api._wrong_code(test)
    if test == "used":
        return diary_api._refuse("used", 409)
    if not diary.accepting(survey, test):
        return diary_api._refuse("closed", 409)
    if not limits.allow_start() or not limits.allow_survey_sender(survey):
        return diary_api._refuse("limit", 429)
    if test == "rejoin":
        return diary_api._rejoin(survey, data["code"])
    secret = secrets.token_urlsafe(32)
    person = Enrolment(survey_id=survey.id, secret_hash=diary_api._hash(secret), pid=new_pid(survey.code),
                       source="test" if test in ("test", "fast") else "real",
                       status=Enrolment.PENDING, language=diary_api._lang(survey, data.get("lang")), tz=diary_api._tz(data.get("tz")),
                       created_at=utcnow())
    if test == "fast":  # a study day in ten minutes, from now (diary.virtual; the app gets the clock with the study)
        person.settings = {"clock": {"t0": utcnow().replace(microsecond=0).isoformat(), "factor": diary.FAST_FACTOR}}
    db.session.add(person)
    db.session.flush()
    if test == "invite" and not diary.use_invite(survey, data["code"], person):  # a personal code joins one person (N4)
        db.session.rollback()
        return diary_api._refuse("used", 409)
    url = diary_api._entry_url(survey, diary_api._new_entry(survey, person, diary.ENTRY))
    db.session.commit()
    return diary_api._ok(secret=secret, url=url)


@bp.route(diary_api.API + "/study", methods=["POST"])
@csrf.exempt
def study():
    survey, person = diary_api_web._person()
    if survey is None:
        return person
    if not diary_api._person_may_sync(person):
        return diary_api._refuse("limit", 429)
    data = _body()
    if data is None:
        return diary_api._refuse("unknown", 400)
    if data.get("tz"):  # from the person's next day (diary.set_tz, decision 2a)
        diary.set_tz(person, diary_api._tz(data["tz"]))
    if data.get("lang"):
        person.language = diary_api._lang(survey, data["lang"])
    if "quiet" in data:  # the quiet hours set in the app, from the person's next day (random prompts keep out of them)
        diary.set_quiet(person, data["quiet"])
    person.last_sync_at = utcnow()
    out = diary.study_json(survey, person, person.language)
    db.session.commit()
    return diary_api._ok(**out)


@bp.route(diary_api.API + "/entry", methods=["POST"])
@csrf.exempt
def entry():
    """A one-time address for one entry. The entry part may be continued until it is completed; a module only while
    the person is active, a prompt only before it expires, a self-started report only up to its daily limit."""
    survey, person = diary_api_web._person()
    if survey is None:
        return person
    data = _body()
    if data is None:
        return diary_api._refuse("unknown", 400)
    if not diary_api._lock_entries(person):
        return diary_api._refuse("unauthorised", 401)
    if not diary_api._person_may_send(person):  # also before a repeated uuid: each answer gives a new address (G6)
        return diary_api._refuse("limit", 429)
    uid = diary_api._uuid(data)
    known = diary_api._by_uuid(person, uid)
    if known is not None:  # retry after a lost reply: same logical entry only
        if not diary_api._same_identity(known, data):
            return diary_api._refuse("unknown", 409)
        from app.diary import access as diary_access

        if not diary_access.allowed(survey, person, known):
            return diary_api._refuse("paused" if person.status == Enrolment.PAUSED else "ended", 409)
        url = diary_api._entry_url(survey, known)
        db.session.commit()
        return diary_api._ok(url=url)
    if survey.status == Survey.CLOSED:  # data collection ended: no new entries (audit 2026-10-11, N7)
        return diary_api._refuse("closed", 409)
    if data.get("tz"):
        diary.set_tz(person, diary_api._tz(data["tz"]))
    status = diary.refresh(survey, person)
    part = data.get("module")
    if part == diary.ENTRY:
        first = diary.entry_part(person)
        if first is not None and first.status == Response.COMPLETED:
            return diary_api._refuse("done", 409)
        if status != Enrolment.PENDING:
            return diary_api._refuse("ended", 409)
        response = first if first is not None and first.status == Response.ACTIVE else \
            diary_api._new_entry(survey, person, diary.ENTRY, uid=uid)
        if response is None:  # the same answer at the same moment from another request
            return diary_api._again(survey, person, uid, None, None)
        url = diary_api._entry_url(survey, response)
        db.session.commit()
        return diary_api._ok(url=url)
    if part == diary.EXIT:  # the exit questionnaire: once, after the period (diary.exit_info)
        info = diary.exit_info(survey, person, status, person.language)
        if not info or not info["open"]:
            return diary_api._refuse("ended", 409)
        open_exit = diary.part_entry(person, diary.EXIT, Response.ACTIVE)
        response = open_exit or diary_api._new_entry(survey, person, diary.EXIT, {"tz": person.tz}, uid=uid)
        if response is None:
            return diary_api._again(survey, person, uid, None, None)
        url = diary_api._entry_url(survey, response)
        db.session.commit()
        return diary_api._ok(url=url)
    checked = diary_api._check_module(survey, person, status, part, data, diary.virtual(person))
    if not isinstance(checked, dict):
        return checked
    if checked["same"] is not None:
        if checked["same"].status != Response.ACTIVE:
            return diary_api._refuse("done", 409)
        url = diary_api._entry_url(survey, checked["same"])
        db.session.commit()
        return diary_api._ok(url=url)
    if checked["due"] is None:  # a report on an event: one still open today is continued, not a new one begun
        open_report = diary_api._open_report(person, part, diary.local_date(person, diary.virtual(person)))
        if open_report is not None:
            url = diary_api._entry_url(survey, open_report)
            db.session.commit()
            return diary_api._ok(url=url)
    response = diary_api._new_entry(survey, person, part, checked["occasion"], uid=uid)
    if response is None:  # the same prompt or answer at the same moment from another request (M2)
        return diary_api._again(survey, person, uid, part, checked["due"])
    url = diary_api._entry_url(survey, response)
    db.session.commit()
    return diary_api._ok(url=url)


@bp.route(diary_api.API + "/offline/<part>", methods=["POST"])
@csrf.exempt
def offline_form(part):
    """The page of a module to keep on the phone for answering without a connection (diary.offline_ok), as the
    participant page draws it, with the version it was drawn from; {"offline": false} for a module that needs the
    server while it is answered. The app sends the filled form later (offline_entry)."""
    from werkzeug.datastructures import MultiDict

    from app import runtime

    survey, person = diary_api_web._person()
    if survey is None:
        return person
    if not diary_api._person_may_sync(person):
        return diary_api._refuse("limit", 429)
    if diary.module(survey, part) is None:
        return diary_api._refuse("unknown", 404)
    if not diary.offline_ok(survey, part) or not diary_api._may_answer(survey, person):
        # a person who left, ended, has not finished the entry part, or a study closed: no page to keep (AN-6)
        return diary_api._ok(offline=False)
    lang = person.language
    import random

    from app import offline_answers

    # drawn once a day per module: fetching again gives the same page and its receipt (audit 2026-10-15, NB-2)
    seed = offline_answers.layout_seed(person, part, survey.qversion, diary.virtual(person).date().isoformat())
    secret = person.secret_hash
    response = diary_api._new_entry(survey, person, part, {"tz": person.tz}, rng=random.Random(seed))  # drawn, never kept (rolled back below)
    try:
        result = runtime.step(survey, response, MultiDict(), lang, "GET")
        html = render_template("participant/page.html", survey=survey, lang=lang, in_app=True, offline=True,
                               **result.context)
        import copy
        drawn = copy.deepcopy(response.layout)
        qversion = response.qversion
    finally:
        db.session.rollback()
    # the rollback ended the transaction and with it the person's lock (_person): take it again before writing, so a
    # pause, an end or a leave set meanwhile is not overwritten, and a secret replaced meanwhile no longer counts
    # (review 2026-10-15, G3)
    from app.diary import access as diary_access

    person = diary_access.lock_person(person)
    if person is None or not secrets.compare_digest(person.secret_hash or "", secret or ""):
        return diary_api._refuse("unauthorised", 401)
    # when the phone last fetched the page: an answer sent later cannot have begun before it (audit 2026-10-11, M1)
    person.settings = {**(person.settings or {}), "offline_at": utcnow().replace(microsecond=0).isoformat()}
    snapshot = SimpleNamespace(part=part, layout=drawn, qversion=qversion, language=lang)
    items = [i for b in survey.blocks if diary.part_of(b) == part for i in b.items]
    version = offline_answers.capture(survey, person, snapshot, items)
    db.session.commit()
    return diary_api._ok(offline=True, html=html, version=version)


@bp.route(diary_api.API + "/offline", methods=["POST"])
@csrf.exempt
def offline_entry():
    """Read an offline entry against its immutable person-scoped page definition and presentation order.
    Compatible valid values become completed answers; invalid, legacy or incompatible values retain their
    originals as excluded review cases. Schedule and time limits still apply, and every refusal leaves the
    Android queue intact. The phone supplies start/end times; received_at records the server's arrival time.
    """
    from app import runtime

    survey, person = diary_api_web._person()
    if survey is None:
        return person
    data = _body()
    if data is None:
        return diary_api._refuse("unknown", 400)
    if not diary_api._lock_entries(person):
        return diary_api._refuse("unauthorised", 401)
    uid = diary_api._uuid(data)
    known = diary_api._by_uuid(person, uid)
    if known is not None:
        if not diary_api._same_identity(known, data):
            return diary_api._refuse("unknown", 409)
        if known.status != Response.ACTIVE:
            return diary_api._ok(status="stored" if known.status == Response.COMPLETED else known.status)
    if not diary_api._person_may_send(person):
        return diary_api._refuse("limit", 429)
    if survey.status == Survey.CLOSED:  # data collection ended: no new entries (N7)
        return diary_api._refuse("closed", 409)
    received = utcnow()
    part, now = data.get("module"), diary.virtual(person, received)  # the app sends the times in the person's time
    started, completed = diary_api._millis(data.get("started")), diary_api._millis(data.get("completed"))
    if not started or not completed or completed < started or completed > now + timedelta(seconds=diary_api.LATE_SECONDS) \
            or now - started > timedelta(days=diary_api.OFFLINE_DAYS):
        return diary_api._refuse("unknown", 400)
    from app import offline_answers

    receipt = offline_answers.page(survey, person, data.get("version"), part)
    # the phone's clock may lag behind the server's by LATE_SECONDS, as in every other time check (audit 2026-10-21, F1)
    if receipt and started < diary.virtual(person, datetime.fromisoformat(receipt["at"])) - timedelta(seconds=diary_api.LATE_SECONDS):
        return diary_api._refuse("expired", 410)
    if receipt is None and not diary.offline_ok(survey, part):
        return diary_api._refuse("unknown", 400)
    if receipt is None and data.get("version") != runtime._signature(survey):
        return diary_api._refuse("changed", 409)  # the questionnaire changed since the page was kept: the app fetches it anew
    checked = diary_api._check_module(survey, person, diary.refresh(survey, person), part, data, started)
    if not isinstance(checked, dict):
        return checked
    due = checked["due"]
    if due is not None:  # begun before the prompt was over (its expiry, or without one the end of its day)
        day = diary.prompt_day(person, due)
        if started > diary.prompt_over(checked["module"], due, day, diary.zone_on(person, day)):
            return diary_api._refuse("expired", 410)
    if checked["same"] is not None and checked["same"].status == Response.COMPLETED:
        return diary_api._refuse("done", 409)
    if checked["same"] is not None and checked["same"].status == offline_answers.REVIEW:
        # A second queued entry for this prompt must not overwrite the preserved original.
        return diary_api._refuse("done", 409)
    if uid is None and due is None and db.session.scalar(db.select(db.exists().where(
            Response.enrolment_id == person.id, diary.part_filter(part), Response.started_at == started,
            Response.completed_at == completed, Response.occasion["offline"].as_boolean().is_(True)))):
        # a self-started entry of an older app without uuid, sent again after a lost reply: no prompt names it, the
        # phone's two times do (audit 2026-10-12, D-6)
        return diary_api._ok(status="stored")
    try:
        fields = offline_answers.fields(data)
    except ValueError:
        return diary_api._refuse("invalid", 422)
    # a report on an event that was opened today and never sent becomes this one, as a new start in the app continues
    # it (entry): left open beside this one it could still be sent off and pass the daily limit
    adopted = diary_api._open_report(person, part, diary.local_date(person, started)) \
        if known is None and checked["same"] is None and due is None else None
    if adopted is not None and uid:
        adopted.uuid = uid  # the phone asks again under its own id after a lost reply
    response = known or checked["same"] or adopted or diary_api._new_entry(survey, person, part, checked["occasion"], uid=uid)
    if response is None:  # the same prompt or answer at the same moment from another request
        db.session.expire_all()
        known = diary_api._by_uuid(person, uid)
        if known is not None:
            return diary_api._ok(status="stored" if known.status == Response.COMPLETED else known.status)
        return diary_api._refuse("done", 409)
    return _keep_offline(survey, person, data, receipt, response, part, fields, uid, started, completed, received)


def _keep_offline(survey, person, data, receipt, response, part, fields, uid, started, completed, received):
    """Store the entry: its answers when they fit the questionnaire, else the original for review."""
    from app import offline_answers, runtime

    items = offline_answers.frozen_items(survey, receipt) if receipt else [
        i for b in survey.blocks if diary.part_of(b) == part for i in b.items]
    result = runtime.evaluate(items, fields, receipt["language"] if receipt else person.language)
    compatible = offline_answers.compatible(survey, items)
    reason = "invalid" if result.errors else "changed" if not compatible else "unverified" if receipt is None else None
    refusal = offline_answers.review_refusal(survey, person, data, receipt) if reason else None
    if refusal:  # too large or too many open review cases (audit 2026-10-15, NB-3): nothing stored, the app keeps it
        db.session.rollback()
        return diary_api._refuse(refusal, 422 if refusal == "invalid" else 429)
    if reason:
        offline_answers.review(response, data, receipt, reason, result.errors)
    else:
        runtime.store_answers(response, result.answers)
    if receipt:
        response.layout = receipt["layout"]
        response.qversion = receipt["qversion"]
        response.language = receipt["language"]
    response.occasion = {**(response.occasion or {}), "offline": True}
    response.started_at, response.last_active_at = started, completed
    response.completed_at = None if reason else completed
    response.received_at = received
    if uid and not response.uuid:
        response.uuid = uid
    response.status = offline_answers.REVIEW if reason else Response.COMPLETED
    db.session.commit()
    return diary_api._ok(status="review" if reason else "stored", errors={str(k): str(v) for k, v in result.errors.items()})


@bp.route(diary_api.API + "/leave", methods=["POST"])
@csrf.exempt
def leave():
    survey, person = diary_api_web._person()
    if survey is None:
        return person
    if not diary_api._person_may_sync(person):
        return diary_api._refuse("limit", 429)
    from app.diary import access as diary_access

    if diary_access.lock_person(person) is None:
        return diary_api._refuse("unauthorised", 401)
    diary.leave(person)  # no prompts from now, no new entries (audit 2026-10-11, N7)
    status = person.status
    db.session.commit()
    return diary_api._ok(status=status)


@bp.route(diary_api.API + "/erase", methods=["POST"])
@csrf.exempt
def erase():
    """"Delete my answers" in the app: every entry of the person and the person, as their deletion code does
    (erasure.erase, counted as deleted by the participants themselves). The secret is unknown afterwards. A new
    phone gets the secret of a participation only with the person's personal code after the researchers released it
    (diary.rejoin), so a card seen by someone else no longer leads here (Abgleich 2026-10-15, NB-1)."""
    from app import erasure

    survey, person = diary_api_web._person()
    if survey is None:
        return person
    if not diary_api._person_may_sync(person):
        return diary_api._refuse("limit", 429)
    entries = diary._entries(person)
    if entries:
        from app import participant_erase

        # the database deletes the entries only for the person whose secret this is (app/participant_erase.py)
        participant_erase.prove("diary", request.headers.get("Authorization", "")[7:].strip())
        erasure.erase(survey, entries, "self")  # takes the person's row along (diary.whole_persons) and commits
    else:
        from app.diary import access as diary_access

        if diary_access.lock_person(person) is not None:
            diary_access.revoke(person)
            db.session.delete(person)
        db.session.commit()
    return diary_api._ok(status="erased")


@bp.route("/s/<uid>/e/<token>")
def open_entry(uid, token):
    """The entry address the app opens in its WebView: this browser continues the participation, then on the usual
    pages of /s/<uid> (participate.page). Good for ENTRY_SECONDS in the browser that opened it first; opened again
    later or in another browser, it shows a neutral page."""
    from app import participate, secrets_box

    # not participate._survey: a test person opens a draft, which that page shows only to whoever may see it (below)
    survey = db.session.scalar(db.select(Survey).filter_by(code=(uid or "").lower()))
    if not diary.is_diary(survey):
        abort(404)
    raw = secrets_box.unseal(diary_api.PURPOSE, token, secrets_box.PARTICIPANT) if len(token) < 400 else None
    try:
        pid, stamp = json.loads(raw) if raw else (None, 0)
    except (ValueError, TypeError):
        pid, stamp = None, 0
    fresh = utcnow().replace(tzinfo=timezone.utc).timestamp() - int(stamp or 0) <= diary_api.ENTRY_SECONDS
    response = db.session.scalar(db.select(Response).filter_by(pid=pid, survey_id=survey.id)) if pid and fresh else None
    if response is None or response.enrolment_id is None:
        abort(404)
    from app.diary import access_web as diary_access_web

    if not diary_access_web.open_link(survey, response, token):
        abort(404)
    db.session.commit()  # the link is now this browser's (diary_access.REOPEN_SECONDS, KR-12)
    if response.source == "test":  # a test person may answer a draft, like whoever opened its pretest link
        session[participate.PRETEST_KEY] = list(dict.fromkeys((session.get(participate.PRETEST_KEY) or []) + [survey.id]))
    session.permanent = True
    session[participate._session_key(survey)] = response.id
    session[participate._pid_key(survey)] = response.pid
    for key in (participate._pending_key(survey), participate._declined_key(survey)):
        session.pop(key, None)
    return redirect(url_for("participate.page", uid=uid))


@bp.route("/.well-known/assetlinks.json")
def assetlinks():
    """Digital Asset Links: the app de.askurious.app may open the join links /j/... of this address (an App Link). Empty
    without DIARY_APP_FINGERPRINTS (config.py); the links then open the join page in the browser."""
    prints = current_app.config.get("DIARY_APP_FINGERPRINTS") or []
    statements = [{"relation": ["delegate_permission/common.handle_all_urls"],
                   "target": {"namespace": "android_app", "package_name": "de.askurious.app",
                              "sha256_cert_fingerprints": prints}}] if prints else []
    out = jsonify(statements)
    out.headers["Cache-Control"] = "public, max-age=3600"
    return out


@bp.route("/j/<code>")
def join_page(code):
    """The join link behind the QR code. With the app installed the phone opens the app instead (App Link); without it,
    this page says how to join: install the app, then scan the code again or type the join code. Wrong codes count
    against the address like on /join (CODE_LIMIT); the title shows only while the study takes this person (not of a
    draft or an ended study; audit 2026-10-11, N1)."""
    from app import limits

    survey, test = diary.by_code(code)
    if survey is None:
        if test == "limit" or not limits.allow_code_try(count=False):
            abort(429)
        limits.allow_code_try()
        abort(404)
    lang = diary_api.participate_lang(survey)
    return render_template("diary/join.html", survey=survey, lang=lang, code=code.strip().lower() if test else survey.code,
                           accepting=diary.accepting(survey, test),
                           store_url=current_app.config["DIARY_APP_URL"],
                           ios_url=current_app.config.get("DIARY_IOS_APP_URL") or "")
