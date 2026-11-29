"""Interviews without a network (offline mode, concept "Konzept Offline-Modus für Interviews", Ralf 2026-10-22, E1-E8
as recommended), switched on per guide (Survey.interview["offline"]); for everyone since 2026-10-27 (experimental
"offline_interviews" before, Ralf).

Before a day in the field, with a network, the device takes a field pack: the server reserves a number of interviews
for it (E1 b, E2 a: 1 to MAX_SLOTS), each with its participation ID, its identifier and its deletion code, so the
server stays the only place that gives numbers and codes. Without a network the device fills these places one after
the other (app/static/interview-offline.js, the data encrypted with a device PIN, E3 a, E4 a); with a network again
it sends each interview as a whole (`sync`), and the recording with the batches of app/interview/audio.py.

Survey.interview[KEY] = [{"id": pack id, "device": device id, "made", "until": ISO times, "by": user id or None,
                          "access": interviewer access id or None, "by_name": name, "withdrawn": bool,
                          "slots": [{"pid", "label", "rid": interview id once synced, "erase": True when its code was
                                     used before the sync}]}]
A place without an interview takes no row: nothing counts in lists, results or exports until it is synced. A pack
lasts DAYS days (E5 b); `run` (housekeeping) drops it with every place never synced. A slot is found again by its
pid when a sync is repeated, so a lost answer never makes a second interview."""
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, flash, jsonify, make_response, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db, json_given
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en
from app.models import Response, new_pid, utcnow

bp = Blueprint("interview_offline", __name__, url_prefix="/guide")

KEY = "offline_packs"
DAYS = 7          # E5 b: how long a pack and the data on the device last
MAX_SLOTS = 20    # E2 a
DEFAULT_SLOTS = 5
# Packs still live at once: each one holds places, pids and deletion codes in the guide's settings (Survey.interview),
# which every page of the guide reads. A field team of a few interviewers with a pack or two each stays far below;
# a person or link asking again and again does not make the guide's settings grow without end.
MAX_LIVE_PACKS = 50       # per guide
MAX_LIVE_PACKS_EACH = 10  # per researcher or interviewer link


# --- who may use it ------------------------------------------------------------------------------------------------


def offered(survey, access=None):
    """The feature for whoever asks: a researcher, an interviewer whose link was made by one who may still edit the
    guide (as the participant screen, app/interview/screen.offered)."""
    from app import interviewer
    from app.models import User

    access = access if access is not None else interviewer.actor(survey)
    if access is None:
        return True
    creator = db.session.get(User, access.created_by_id) if access.created_by_id else None
    return creator is not None and survey.can(creator, "editor")


def switched_on(survey):
    """E6 a: the guide allows it (its switch on the page "Interviews")."""
    return bool((survey.interview or {}).get("offline"))


def usable(survey):
    return switched_on(survey) and offered(survey)


def _who(code):
    """(survey, access): a researcher with "Bearbeiten" (access None) or an interviewer of this guide."""
    from app import interviewer

    survey = interviewer.guide(code)
    if current_user.is_authenticated and survey.can(current_user, "editor"):
        return survey, None
    access = interviewer.current(survey)
    if access is None or not interviewer.usable(access, survey) or not access.may_interview:
        abort(404)
    return survey, access


# --- the packs -----------------------------------------------------------------------------------------------------


def _iso(t):
    return t.isoformat(timespec="seconds")


def _time(text):
    """An ISO time as UTC without a zone, like utcnow() and every stored time: the browser sends Date.toISOString()
    ("...Z"), and a time with a zone cannot be compared with one without."""
    try:
        t = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc).replace(tzinfo=None)
    return t


def packs(survey):
    """Copies: changing the loaded JSON in place would not be stored (SQLAlchemy sees no change)."""
    import copy

    return [copy.deepcopy(p) for p in (survey.interview or {}).get(KEY) or [] if isinstance(p, dict)]


def _store(survey, items):
    survey.interview = {**(survey.interview or {}), KEY: items}


def live(pack, now=None):
    """A pack the device may still fill and sync: not withdrawn, not expired."""
    until = _time(pack.get("until"))
    return not pack.get("withdrawn") and until is not None and until > (now or utcnow())


def reserved_labels(survey):
    """The identifiers of places not synced yet: no new interview takes them."""
    return {s.get("label") for p in packs(survey) if live(p) for s in p.get("slots") or [] if not s.get("rid")}


def _labels(survey, access, n):
    from app import interviewer
    from app.interview import data as interview_data

    taken = {(r.interview or {}).get("label") for r in interview_data.interviews(survey)} | reserved_labels(survey)
    if access is not None:
        prefix, fmt = interviewer.short(access.name), "{p}-{n:02d}"
    else:
        prefix = (survey.interview or {}).get("prefix") if (survey.interview or {}).get("prefix") in interview_data.PREFIXES else "I"
        fmt = "{p}{n:02d}"
    out, k = [], 1
    while len(out) < n:
        label = fmt.format(p=prefix, n=k)
        if label not in taken:
            out.append(label)
        k += 1
    return out


def _mine(pack, access):
    """The pack was made by this interviewer link, or (access None) by the researcher signed in."""
    if access is not None:
        return pack.get("access") == access.id
    return pack.get("access") is None and pack.get("by") == current_user.id


def too_many(survey, access, now=None):
    """Why no further pack is made now (MAX_LIVE_PACKS, MAX_LIVE_PACKS_EACH), or None."""
    now = now or utcnow()
    open_ = [p for p in packs(survey) if live(p, now)]
    if len(open_) >= MAX_LIVE_PACKS:
        return de_en("Für diesen Leitfaden sind schon {n} Feldpakete offen, mehr gehen nicht. Bitte erst abgleichen oder "
                     "nicht mehr gebrauchte Feldpakete auf der Seite „Interviews“ zurückziehen.",
                     "{n} field packs are open for this guide already, no more are possible. Please sync first or "
                     "withdraw field packs no longer needed on the page “Interviews”.", n=MAX_LIVE_PACKS)
    if sum(1 for p in open_ if _mine(p, access)) >= MAX_LIVE_PACKS_EACH:
        return de_en("Sie haben für diesen Leitfaden schon {n} offene Feldpakete, mehr gehen nicht. Bitte erst abgleichen; "
                     "ein Paket endet nach {days} Tagen von selbst.",
                     "You already have {n} open field packs for this guide, no more are possible. Please sync first; "
                     "a pack ends by itself after {days} days.", n=MAX_LIVE_PACKS_EACH, days=DAYS)
    return None


def make_pack(survey, access, n, device=None):
    """Reserve n places (E1 b): pids, identifiers and the deletion codes, which go to the device only. The caller
    holds the survey's row (edit_guard.lock) and has checked `too_many`."""
    from app import erasure

    n = max(1, min(int(n or DEFAULT_SLOTS), MAX_SLOTS))
    now = utcnow()
    labels = _labels(survey, access, n)
    pack = {"id": secrets.token_urlsafe(9), "device": device or secrets.token_urlsafe(12), "made": _iso(now),
            "until": _iso(now + timedelta(days=DAYS)), "by": None if access is not None else current_user.id,
            "access": access.id if access is not None else None,
            "by_name": access.name if access is not None else (current_user.name or ""), "withdrawn": False,
            "slots": [{"pid": new_pid(survey.code), "label": label, "rid": None} for label in labels]}
    if not survey.erase_code:  # interviews get a deletion code to hand over (app/erasure.py)
        survey.erase_code = True
    codes = {}
    for s in pack["slots"]:
        raw = erasure.raw_code(survey, s["pid"])
        # the hash of the code handed to the device is noted with the place: the code is recognised by it, whatever
        # happens to the server's key before the device comes back
        s["erase_hash"] = erasure.digest(raw)
        codes[s["pid"]] = erasure.written(survey, raw)
    _store(survey, packs(survey) + [pack])
    return pack, codes


def _code_fits(survey, slot, raw):
    """Whether `raw` (the twelve characters) is the deletion code of this place: by the hash noted with it, or for a
    place from before by the codes the server's keys make."""
    import hmac

    from app import erasure

    kept = slot.get("erase_hash")
    if kept:
        return hmac.compare_digest(str(kept), erasure.digest(raw))
    return any(hmac.compare_digest(code, raw) for code in erasure.raw_codes(survey, slot.get("pid", "")))


def find_slot(survey, pack_id, pid):
    for p in packs(survey):
        if p.get("id") == pack_id:
            for s in p.get("slots") or []:
                if s.get("pid") == pid:
                    return p, s
            return p, None
    return None, None


def erase_pending(code, survey=None):
    """A deletion code of a place not synced yet (the interviewed person asks before the device came back online): the
    place is marked, the sync then refuses it and the device deletes its copy. Returns the survey or None."""
    from app import erasure
    from app.models import Survey

    raw = erasure.normalise(code)
    if raw is None:
        return None
    surveys = [survey] if survey is not None else db.session.scalars(
        db.select(Survey).filter(json_given(Survey.interview))).all()

    def mark(s):
        items = packs(s)
        for p in items:
            for slot in p.get("slots") or []:
                if not slot.get("rid") and not slot.get("erase") and _code_fits(s, slot, raw):
                    slot["erase"] = True
                    _store(s, items)
                    return True
        return False

    from app import participant_cleanup

    for s in surveys:
        open_slots = [slot for p in packs(s) for slot in p.get("slots") or []
                      if not slot.get("rid") and not slot.get("erase") and _code_fits(s, slot, raw)]
        if not open_slots:
            continue
        if participant_cleanup.deferred():
            # the participants' own database role does not write the guide's field packs: the place is noted, the
            # sync refuses it from now on (sync, below), and the housekeeping marks it (app/participant_cleanup.py)
            pid = str(open_slots[0].get("pid") or "")
            if pid not in participant_cleanup.offline_erased(s.id):
                participant_cleanup.queue(participant_cleanup.OFFLINE, s.id, {"pid": pid})
                db.session.commit()
            return s
        _hold(s)  # the packs read anew under the survey's row: a sync or a new pack at the same time is kept
        if mark(s):
            db.session.commit()
            return s
        db.session.rollback()
    return None


def mark_erased(survey, pid):
    """The housekeeping's half of erase_pending on the participants' side: the place with this participation id is
    marked, unless its interview was synced or marked meanwhile. The caller commits."""
    if not pid:
        return False
    _hold(survey)
    items = packs(survey)
    for p in items:
        for slot in p.get("slots") or []:
            if slot.get("pid") == pid and not slot.get("rid") and not slot.get("erase"):
                slot["erase"] = True
                _store(survey, items)
                return True
    return False


def run(now=None):
    """Housekeeping: packs past their time go, and with them every place never synced (E5 b). Returns how many."""
    from app.models import Survey

    now, gone = now or utcnow(), 0
    for survey in db.session.scalars(db.select(Survey).filter(json_given(Survey.interview))).all():
        if all((_time(p.get("until")) or now) > now for p in packs(survey)):
            continue
        _hold(survey)  # read anew under the row: a pack made or synced meanwhile is kept
        items = packs(survey)
        keep = [p for p in items if (_time(p.get("until")) or now) > now]
        if len(keep) != len(items):
            gone += len(items) - len(keep)
            _store(survey, keep)
        db.session.commit()  # one survey at a time: its row is held only for this
    return gone


def _hold(survey):
    """Hold the survey's row until commit and read its packs anew: two devices syncing, a new pack and a withdrawal at
    the same time each write the whole list (Survey.interview), and none may put back a list read before another's
    commit."""
    from app import edit_guard

    return edit_guard.lock(survey)


# --- the sync ------------------------------------------------------------------------------------------------------


def sync(survey, access, data):
    """One interview from the device, as a whole and as often as needed: the row is made once (found again by its
    pid), then the state of the view and the forms are stored as the online routes store them; "finish" ends it.
    Returns (status, body)."""
    from app.interview import base as interview
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data

    if not isinstance(data, dict):
        return 400, {"ok": False, "error": "bad"}
    _hold(survey)
    pack, slot = find_slot(survey, str(data.get("pack") or ""), str(data.get("pid") or ""))
    if pack is None or slot is None or pack.get("device") != data.get("device"):
        return 404, {"ok": False, "error": "unknown"}
    if access is not None and pack.get("access") != access.id:
        return 404, {"ok": False, "error": "unknown"}
    from app import participant_cleanup

    if slot.get("erase") or slot.get("pid") in participant_cleanup.offline_erased(survey.id):
        return 410, {"ok": False, "error": "erased"}  # its deletion code was used: the device deletes its copy
    row = db.session.scalar(db.select(Response).filter_by(survey_id=survey.id, pid=slot["pid"], is_preview=False))
    if row is None:
        if not live(pack):
            return 409, {"ok": False, "error": "withdrawn" if pack.get("withdrawn") else "expired"}
        consent = data.get("consent") if isinstance(data.get("consent"), dict) else {}
        if not consent.get("all"):
            return 400, {"ok": False, "error": "consent"}  # no interview without the tick (concept I10), also offline
        audio = bool(consent.get("audio")) and (access is None or access.may_record)
        form = {"consent_form": consent.get("form"), "consent": "1"}
        mode = data.get("mode") if data.get("mode") in interview.MODES else interview.state(survey)["mode"]
        started = _time(data.get("started")) or utcnow()
        meta = {"label": slot["label"], "date": str(data.get("date") or "")[:10], "mode": mode,
                "consent": {**interview_data.consent_of(form, audio), "all": str(consent.get("all"))[:25]},
                "marks": [], "elapsed": 0, "blocks": {}, "offline": pack["id"]}
        if access is not None:
            meta.update({"by": None, "by_name": access.name, "access": access.id})
        else:
            meta.update({"by": pack.get("by"), "by_name": pack.get("by_name") or ""})
        row = Response(survey_id=survey.id, language=survey.default_language, source="test" if data.get("trial") else "real",
                       status=Response.ACTIVE, answers={}, pid=slot["pid"], started_at=min(started, utcnow()),
                       last_active_at=utcnow(), interview=meta)
        db.session.add(row)
        db.session.flush()
    if access is not None and (row.interview or {}).get("access") != access.id:
        return 404, {"ok": False, "error": "unknown"}
    if row.status != Response.COMPLETED:
        if isinstance(data.get("state"), dict):
            interview_data.save(survey, row, data["state"])
        for form in data.get("forms") or []:
            if isinstance(form, list):
                from werkzeug.datastructures import MultiDict

                interview_data.save_forms(survey, row, MultiDict([(str(f[0]), str(f[1])) for f in form
                                                                  if isinstance(f, list) and len(f) == 2]))
    missing = {}
    if data.get("finish") and row.status != Response.COMPLETED:
        # E7 a: the browser checked the required questions; the server checks again and names what it finds, but ends
        # the interview all the same: it took place, and the person has the deletion code already
        missing = interview_data.missing_required(survey, row, "short")
        row.status, row.completed_at = Response.COMPLETED, _time(data.get("ended")) or utcnow()
    items = packs(survey)
    for p in items:
        if p.get("id") == pack["id"]:
            for s in p.get("slots") or []:
                if s.get("pid") == slot["pid"]:
                    s["rid"] = row.id
    _store(survey, items)
    from app import erasure

    if slot.get("erase_hash") and not row.erase_hash:
        row.erase_hash = slot["erase_hash"]  # the code the device handed over, as noted when the place was reserved
    erasure.code_for(survey, row)  # notes the hash, so the code given offline deletes this interview from now on
    db.session.commit()
    return 200, {"ok": True, "rid": row.id, "done": row.status == Response.COMPLETED,
                 "audio": url_for("interview_audio.upload", code=survey.code, rid=row.id),
                 "part": interview_audio.next_part(row), "missing": sorted(str(k) for k in missing)}


# --- the routes ----------------------------------------------------------------------------------------------------


@bp.route("/<code>/offline")
@interviewer_or_signed_in
def page(code):
    """The interview view for the field (app/static/interview-offline.js): the guide without an interview of its own;
    the device picks a place of its pack. Kept by the service worker (interview-sw.js), so it opens without a network."""
    from types import SimpleNamespace

    from app.interview import base as interview

    survey, access = _who(code)
    if not usable(survey):
        abort(404)
    placeholder = SimpleNamespace(id=0, pid="", source="real", status=Response.ACTIVE, COMPLETED=Response.COMPLETED,
                                  interview={"label": "", "consent": {"audio": access is None or access.may_record}, "audio": []})
    return interview.conduct_page(survey, placeholder, offline=True, access=access)


@bp.route("/<code>/offline/pack", methods=["POST"])
@interviewer_or_signed_in
def pack_new(code):
    """A field pack for this device (with a network): its places and their deletion codes, once."""
    survey, access = _who(code)
    if not usable(survey):
        abort(404)
    data = request.get_json(silent=True) or {}
    device = str(data.get("device") or "")[:32] or None
    _hold(survey)
    refused = too_many(survey, access)
    if refused:
        db.session.rollback()
        return make_response(jsonify(ok=False, error="limit", message=str(refused)), 429)
    pack, codes = make_pack(survey, access, data.get("n"), device)
    db.session.commit()
    return jsonify(ok=True, pack=pack["id"], device=pack["device"], until=pack["until"],
                   slots=[{"pid": s["pid"], "label": s["label"], "code": codes[s["pid"]]} for s in pack["slots"]])


@bp.route("/<code>/offline/sync", methods=["POST"])
@interviewer_or_signed_in
def sync_view(code):
    survey, access = _who(code)
    if not offered(survey, access):
        abort(404)
    status, body = sync(survey, access, request.get_json(silent=True))
    if status != 200:
        db.session.rollback()
    return make_response(jsonify(body), status)


@bp.route("/<code>/offline/switch", methods=["POST"])
@interviewer_or_signed_in
def switch(code):
    """E6 a: the guide's switch, by a researcher with "Bearbeiten" who has the feature."""
    from app.interview import data as interview_data

    survey = interview_data._survey(code, need="editor")
    if not offered(survey, None):
        abort(404)
    _hold(survey)
    survey.interview = {**(survey.interview or {}), "offline": bool(request.form.get("on"))}
    db.session.commit()
    flash(de_en("Offline-Modus für diesen Leitfaden eingeschaltet.", "Offline mode switched on for this guide.") if switched_on(survey)
          else de_en("Offline-Modus für diesen Leitfaden ausgeschaltet.", "Offline mode switched off for this guide."), "success")
    return redirect(url_for("interview_data.index", code=survey.code))


@bp.route("/<code>/offline/packs/<pack_id>/withdraw", methods=["POST"])
@interviewer_or_signed_in
def withdraw(code, pack_id):
    """A pack taken back (a lost tablet): its places not synced yet are refused from now on."""
    from app.interview import data as interview_data

    survey = interview_data._survey(code, need="editor")
    _hold(survey)
    items = packs(survey)
    for p in items:
        if p.get("id") == pack_id:
            p["withdrawn"] = True
    _store(survey, items)
    db.session.commit()
    flash(de_en("Feldpaket zurückgezogen: Seine noch nicht abgeglichenen Interviews nimmt der Server nicht mehr an.",
                "Field pack withdrawn: the server no longer accepts its interviews not yet synced."), "success")
    return redirect(url_for("interview_data.index", code=survey.code))


def panel(survey, access=None):
    """What the pages "Interviews" and "Meine Interviews" show of it (templates/interview/_offline_panel.html)."""
    offered_ = offered(survey, access)
    may_switch = access is None and current_user.is_authenticated and survey.can(current_user, "editor")
    return {"offered": offered_ and (may_switch or switched_on(survey)), "on": switched_on(survey), "may_switch": may_switch,
            "days": DAYS, "packs": [p for p in summary(survey) if access is None or p["access"] == access.id]}


def summary(survey):
    """For the page "Interviews": the packs with their state (open places, synced ones)."""
    now = utcnow()
    out = []
    for p in packs(survey):
        slots = p.get("slots") or []
        out.append({"id": p.get("id"), "by_name": p.get("by_name") or "", "access": p.get("access"), "made": p.get("made") or "",
                    "until": p.get("until") or "", "live": live(p, now), "withdrawn": bool(p.get("withdrawn")),
                    "slots": len(slots), "synced": sum(1 for s in slots if s.get("rid"))})
    return out
