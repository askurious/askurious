"""What the audience's side of a live vote needs of the request: the public survey of an address, the device and the
participation of this browser. The votes themselves: app/live/audience.py."""
from flask import abort, request, session
from app.extensions import db
from app.live import devices
from app.live import devices_web
from app.live.base import (_forget_responses, state)
from app.models import Response, Survey, new_pid, utcnow
from app.live import audience


def _public(code):
    """The live vote of a phone's address. A code that leads to no live vote counts as a wrong code of the sender, as
    on the code page (limits.allow_code_try; S19 of the audit 2026-10-06); once there are too many, 429 for a while
    to a browser without a device id (the phones in the room that joined before go on)."""
    from app import limits

    blocked = not limits.allow_code_try(count=False)
    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.live is None:
        if blocked:
            abort(429)
        limits.allow_code_try()
        abort(404)
    if blocked and not devices.DEVICE_RE.fullmatch(str(session.get("live-device") or "")):
        abort(429)
    if survey.archived:  # archived: over, nothing to see or send
        abort(404)
    if request.method == "POST":
        devices_web.marker(survey, state(survey), lock=True)
    else:
        device_token()
    return survey


def device_token():
    """This browser's device id for the live votes (T-17): issued and signed by the server (devices.issue, BIZ-02),
    kept in the (permanent) session, so a phone without localStorage keeps one too; live.js keeps it in
    localStorage too, which outlives a lost cookie."""
    session.permanent = True
    if not devices.DEVICE_RE.fullmatch(str(session.get("live-device") or "")):
        session["live-device"] = devices.issue()
    return session["live-device"]


def _drop_old_runs(survey, st):
    """Take the keys of earlier runs of this vote out of the session: the participation, its pid and the nickname are
    only ever read for the current run, and the cookie session grew with every run until the browser dropped it
    silently past 4 KB (code review 2026-10-15, I9)."""
    run = str(st["run"]["id"])
    for prefix in (f"live:{survey.id}:", f"live-nick:{survey.id}:"):
        for key in [k for k in session if k.startswith(prefix)]:
            if key[len(prefix):].split(":", 1)[0] != run:
                session.pop(key, None)


def _response(survey, st, create=False):
    """This browser's participation in the current run: kept in the session, else found by the device id of the
    answer (T-17: the cookie was lost, or the answer to the first vote never reached the phone and it sends again),
    else None (or a new one with create)."""
    key = f"live:{survey.id}:{st['run']['id']}"
    rid = session.get(key)
    response = db.session.get(Response, rid) if rid else None
    # the row id alone does not name a participation for good: one deleted by its deletion code may give its id to
    # the next one (SQLite); the pid noted with it must fit, as in participate._current_response (audit 2026-10-12, E-11)
    if response is not None and (response.survey_id != survey.id
                                 or (session.get(key + ":pid") and response.pid != session.get(key + ":pid"))):
        response = None
    device = devices_web._device(survey) if response is None and request.method == "POST" else None
    if response is None and device:
        response = audience._by_device(survey, st, device)
        if response is None and create:  # look again under the device's lock before making a new one (F8)
            audience._lock_device(survey, st, device)
            response = audience._by_device(survey, st, device)
        if response is not None:
            session.permanent = True
            _drop_old_runs(survey, st)
            session[key], session[key + ":pid"] = response.id, response.pid
    if response is None and create:
        response = _new_response(survey, st, device=device)
        session.permanent = True  # a phone that closes the browser between two questions keeps its participation
        _drop_old_runs(survey, st)
        session[key], session[key + ":pid"] = response.id, response.pid
    return response


def _new_response(survey, st, extra=False, device=None, main=None):
    """A participation in the current run. extra: a further word of the device whose participation is `main` (T-19:
    marked in the export with its pid). A run marked as a trial ("Probe", T-23) gives test participations."""
    response = Response(survey_id=survey.id, language=survey.default_language, status=Response.COMPLETED, answers={},
                        pid=new_pid(survey.code), started_at=utcnow(), completed_at=utcnow(),
                        source="test" if st["run"].get("test") else "real",
                        params={"live_run": st["run"]["id"], "live_run_name": st["run"]["name"],
                                **({"live_extra": True, "live_main": main.pid if main is not None else ""} if extra else {}),
                                **({"live_device": device} if device and not extra else {})})
    db.session.add(response)
    db.session.flush()
    _forget_responses()
    nick = None if extra else session.pop(audience._nick_key(survey, st), None)  # set before the first answer (nickname)
    if isinstance(nick, dict):
        response.layout = {**(response.layout or {}), "live_nick": nick.get("name", ""), "live_team": nick.get("team", "")}
    return response
