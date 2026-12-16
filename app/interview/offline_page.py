"""The pages of interviews without a connection: the switch, the packs and their synchronisation. What a pack is stands
in app/interview/offline.py, which has no pages (architecture review 2026-11-29, E5)."""
import secrets
from datetime import timedelta

from flask import Blueprint, abort, flash, jsonify, make_response, redirect, request, url_for
from flask_login import current_user

from app import hosts
from app.extensions import db
from app.interview import offline as interview_offline
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en
from app.models import Response, new_pid, utcnow

bp = Blueprint("interview_offline", __name__, url_prefix="/guide")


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


def make_pack(survey, access, n, device=None):
    """Reserve n places (E1 b): pids, identifiers and the deletion codes, which go to the device only. The caller
    holds the survey's row (edit_guard.lock) and has checked `too_many`."""
    from app import erasure

    n = max(1, min(int(n or interview_offline.DEFAULT_SLOTS), interview_offline.MAX_SLOTS))
    now = utcnow()
    labels = interview_offline._labels(survey, access, n)
    pack = {"id": secrets.token_urlsafe(9), "device": device or secrets.token_urlsafe(12), "made": interview_offline._iso(now),
            "until": interview_offline._iso(now + timedelta(days=interview_offline.DAYS)), "by": None if access is not None else current_user.id,
            "access": access.id if access is not None else None,
            "by_name": access.name if access is not None else (current_user.name or ""), "withdrawn": False,
            # taken on the interviewers' own address (interview_offline.open_on_main does not count it)
            **({"side": hosts.INTERVIEWER} if hosts.on_interviewer_side() else {}),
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
    interview_offline._store(survey, interview_offline.packs(survey) + [pack])
    return pack, codes


# --- the sync ------------------------------------------------------------------------------------------------------


def _refusal(survey, access, data, pack, slot):
    """(status, body) when the device may not sync this place, else None."""
    if pack is None or slot is None or pack.get("device") != data.get("device"):
        return 404, {"ok": False, "error": "unknown"}
    if access is not None and pack.get("access") != access.id:
        return 404, {"ok": False, "error": "unknown"}
    from app import participant_cleanup

    if slot.get("erase") or slot.get("pid") in participant_cleanup.offline_erased(survey.id):
        return 410, {"ok": False, "error": "erased"}  # its deletion code was used: the device deletes its copy
    if pack.get("withdrawn"):
        # a device taken back (lost, stolen) writes nothing more, also not into an interview it began before
        return 409, {"ok": False, "error": "withdrawn"}
    return None


def sync(survey, access, data):
    """One interview from the device, as a whole and as often as needed: the row is made once (found again by its
    pid), then the state of the view and the forms are stored as the online routes store them; "finish" ends it.
    Returns (status, body)."""
    from app.interview import audio as interview_audio
    from app.interview import base as interview
    from app.interview import data as interview_data
    from app.interview import data_web as interview_data_web

    if not isinstance(data, dict):
        return 400, {"ok": False, "error": "bad"}
    interview_offline._hold(survey)
    pack, slot = interview_offline.find_slot(survey, str(data.get("pack") or ""), str(data.get("pid") or ""))
    refused = _refusal(survey, access, data, pack, slot)
    if refused is not None:
        return refused
    row = db.session.scalar(db.select(Response).filter_by(survey_id=survey.id, pid=slot["pid"], is_preview=False))
    if row is None and slot.get("rid"):
        # synced before and deleted since (with its deletion code, by the researchers, by a retention period): never
        # made anew from the device's copy, which it deletes on this answer
        return 410, {"ok": False, "error": "erased"}
    if row is None:
        if not interview_offline.live(pack):
            return 409, {"ok": False, "error": "expired"}
        consent = data.get("consent") if isinstance(data.get("consent"), dict) else {}
        if not consent.get("all"):
            return 400, {"ok": False, "error": "consent"}  # no interview without the tick (concept I10), also offline
        audio = bool(consent.get("audio")) and (access is None or access.may_record)
        form = {"consent_form": consent.get("form"), "consent": "1"}
        mode = data.get("mode") if data.get("mode") in interview.MODES else interview.state(survey)["mode"]
        started = interview_offline._time(data.get("started")) or utcnow()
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
            interview_data_web.save(survey, row, data["state"])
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
        ended = interview_offline._time(data.get("ended")) or utcnow()
        # the device's clock: never before the start, never in the future
        row.status, row.completed_at = Response.COMPLETED, min(max(ended, row.started_at or ended), utcnow())
    items = interview_offline.packs(survey)
    for p in items:
        if p.get("id") == pack["id"]:
            for s in p.get("slots") or []:
                if s.get("pid") == slot["pid"]:
                    s["rid"] = row.id
    interview_offline._store(survey, items)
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
    if not interview_offline.usable(survey):
        abort(404)
    placeholder = SimpleNamespace(id=0, pid="", source="real", status=Response.ACTIVE, COMPLETED=Response.COMPLETED,
                                  interview={"label": "", "consent": {"audio": access is None or access.may_record}, "audio": []})
    return interview.conduct_page(survey, placeholder, offline=True, access=access)


@bp.route("/<code>/offline/pack", methods=["POST"])
@interviewer_or_signed_in
def pack_new(code):
    """A field pack for this device (with a network): its places and their deletion codes, once."""
    survey, access = _who(code)
    if not interview_offline.usable(survey):
        abort(404)
    data = request.get_json(silent=True) or {}
    device = str(data.get("device") or "")[:32] or None
    interview_offline._hold(survey)
    refused = interview_offline.too_many(survey, access)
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
    if not interview_offline.offered(survey, access):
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

    survey = interview_data.survey_of(code, need="editor")
    if not interview_offline.offered(survey, None):
        abort(404)
    interview_offline._hold(survey)
    interview_offline.switch(survey, bool(request.form.get("on")))
    db.session.commit()
    flash(de_en("Offline-Modus für diesen Leitfaden eingeschaltet.", "Offline mode switched on for this guide.") if interview_offline.switched_on(survey)
          else de_en("Offline-Modus für diesen Leitfaden ausgeschaltet.", "Offline mode switched off for this guide."), "success")
    return redirect(url_for("interview_data.index", code=survey.code))


@bp.route("/<code>/offline/packs/<pack_id>/withdraw", methods=["POST"])
@interviewer_or_signed_in
def withdraw(code, pack_id):
    """A pack taken back (a lost tablet): its places not synced yet are refused from now on."""
    from app.interview import data as interview_data

    survey = interview_data.survey_of(code, need="editor")
    interview_offline._hold(survey)
    items = interview_offline.packs(survey)
    for p in items:
        if p.get("id") == pack_id:
            p["withdrawn"] = True
    interview_offline._store(survey, items)
    db.session.commit()
    flash(de_en("Feldpaket zurückgezogen: Seine noch nicht abgeglichenen Interviews nimmt der Server nicht mehr an.",
                "Field pack withdrawn: the server no longer accepts its interviews not yet synced."), "success")
    return redirect(url_for("interview_data.index", code=survey.code))
