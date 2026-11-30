"""The pages of the interviewers without an account (blueprint "interviewer"): the links, their rights, opening one,
the interviewer's home and signing out. What a link may do and who holds it stands in app/interviewer.py, which has no
pages (architecture review 2026-11-29, E5)."""
import secrets
from datetime import timedelta

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, session,
                   url_for)
from flask_login import current_user, login_required

from app import autosave, interviewer
from app.extensions import db
from app.lang import de_en
from app.models import InterviewerAccess, Response, new_pid, utcnow


bp = Blueprint("interviewer", __name__)


def _code_right(survey):
    """The right "darf kodieren" sent with the form."""
    value = request.form.get("may_code")
    if value not in interviewer.CODE_RIGHTS:
        return None
    return value


def _see_right():
    """"sieht" of the form (Ralf 2026-11-05): own interviews, all to read, or also the results; a form of before
    without the field keeps "own"."""
    value = request.form.get("may_see")
    return value if value in interviewer.SEE_RIGHTS else InterviewerAccess.SEE_OWN


def _learning_right():
    """"Lernhilfen zeigen" of the form; a form of before without the field ("has_learning") keeps them on."""
    return bool(request.form.get("show_learning")) if request.form.get("has_learning") else True


def _interview_right():
    """"darf Interviews führen": sent by the forms that show it (the field `has_interview` says so); a form of before
    without it keeps the right, as every link had it until 2026-10-28."""
    return bool(request.form.get("may_interview")) if request.form.get("has_interview") else True


@bp.app_context_processor
def _helpers():
    return {"interviews_url": interviewer.list_url, "interviewer_of": interviewer.actor, "interviewer_batch": interviewer.batch_token}


def _back(survey):
    return redirect(url_for("interview_data.index", code=survey.code) + "#interviewende")


def _number(name, default, low, high):
    try:
        return max(low, min(int(request.form.get(name, default)), high))
    except (TypeError, ValueError):
        return default


@bp.route("/guide/<code>/interviewers/new", methods=["POST"])
@login_required
def add(code):
    """One or more interviewers at once. One: its link once on the page "Interviews" (show_once). Several: a page
    with every link and QR code, as cards to print and cut apart, shown only in the answer to this form."""
    from app import security_log

    survey = interviewer._manage(code)
    batch = str(request.form.get("batch", ""))[:20]
    if batch and batch in session.get(interviewer.BATCH_KEY, []):
        flash(de_en("Diese Liste ist schon angelegt; ihre Links stehen nicht noch einmal da. Für eine Person: „Neuer Link“.",
                    "This list has already been created; its links are not shown again. For one person: “New link”."), "error")
        return _back(survey)
    names, skipped, error = interviewer._names(survey, request.form)
    if not names:
        error = error or (de_en("Für „{name}“ gibt es schon einen Zugang.", "There is already an access for “{name}”.", name=skipped[0])
                          if len(skipped) == 1 else
                          de_en("Für alle diese Namen gibt es schon einen Zugang.", "There is already an access for all these names."))
    if error:
        flash(error, "error")
        return _back(survey)
    days = _number("days", interviewer.DEFAULT_DAYS, 1, 365)
    devices = _number("devices", interviewer.DEFAULT_DEVICES, 1, interviewer.MAX_DEVICES)
    made = [interviewer.create(survey, name, days, devices, bool(request.form.get("may_record")),
                   bool(request.form.get("may_transcribe")), current_user,
                   _code_right(survey) or InterviewerAccess.CODE_NONE, _interview_right(), _learning_right(), _see_right())
            for name in names]
    db.session.commit()
    for _ in made:
        security_log.event("interviewer_access_created", account=current_user.id, target=survey.code)
    if batch:
        session[interviewer.BATCH_KEY] = (session.get(interviewer.BATCH_KEY, []) + [batch])[-5:]
    if skipped:
        flash(de_en("Schon vorhanden, nicht noch einmal angelegt: {names}", "Already there, not created again: {names}",
                    names=", ".join(skipped)), "error")
    if len(made) == 1:
        access, key = made[0]
        _keep_once(access, key)  # shown once on the next page (show_once)
        return _back(survey)
    from app.links import qr

    rows = [{"name": a.name, "url": interviewer.link(survey, k)} for a, k in made]
    for row in rows:
        row["qr"] = qr(row["url"]).decode()
    response = current_app.make_response(render_template("interviewer/links.html", survey=survey, rows=rows, days=days))
    response.headers["Cache-Control"] = "no-store"  # the keys stand only in this answer
    return response


def _keep_once(access, key):
    """The key of an access just made or renewed, for the next page: locked, since the session cookie is signed, not
    encrypted, and the key opens the access for as long as it is valid."""
    from app import secrets_box

    session["iv_new"] = {"a": access.id, "k": secrets_box.encrypt(key)}


@bp.route("/guide/<code>/interviewers/<int:aid>/rights", methods=["POST"])
@login_required
@autosave.aware
def rights(code, aid):
    """The rights of an interviewer link afterwards (Ralf 2026-10-28): Tonaufnahmen, Transkribieren and, with
    "Interviews kodieren", Kodieren (nein, eigene, alle). The link stays as it is: no new key, no new revision, no
    device signed out; the server reads the rights with the next request. One step for "Rückgängig"."""
    from app import undo

    survey = interviewer._manage(code)
    access = db.session.get(InterviewerAccess, aid)
    if access is None or access.survey_id != survey.id:
        abort(404)
    step = undo.begin(survey)
    access.may_interview = _interview_right()
    access.may_record = access.may_interview and bool(request.form.get("may_record"))
    access.may_transcribe = access.may_interview and bool(request.form.get("may_transcribe"))
    if request.form.get("has_learning"):
        access.show_learning = _learning_right()
    if request.form.get("has_see"):
        access.may_see = _see_right()
    may_code = _code_right(survey)
    if may_code is not None:
        access.may_code = may_code
    step.done(undo.both("Rechte von „{name}“", "Rights of “{name}”", name=access.name), page="interviewers")
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return _back(survey)


@bp.route("/guide/<code>/interviewers/<int:aid>/rights/all", methods=["POST"])
@login_required
def rights_all(code, aid):
    """The rights of this interviewer link for every link of the guide ("Für alle Personen dieses Leitfadens
    übernehmen"): one step for "Rückgängig"; the links themselves stay as they are."""
    from app import undo

    survey = interviewer._manage(code)
    source = db.session.get(InterviewerAccess, aid)
    if source is None or source.survey_id != survey.id:
        abort(404)
    step = undo.begin(survey)
    for access in interviewer.accesses(survey):
        access.may_interview, access.may_record = source.may_interview, source.may_record
        access.may_transcribe = source.may_transcribe
        access.show_learning = source.show_learning
        access.may_see = source.may_see
        access.may_code = source.may_code
    step.done(undo.both("Rechte von „{name}“ für alle", "Rights of “{name}” for everyone", name=source.name), page="interviewers")
    db.session.commit()
    flash(de_en("Die Rechte von {name} gelten jetzt für alle Personen dieses Leitfadens.",
                "The rights of {name} now apply to everyone of this guide.", name=source.name), "success")
    return _back(survey)


@bp.route("/guide/<code>/interviewers/<int:aid>/<action>", methods=["POST"])
@login_required
def change(code, aid, action):
    """One action on one interviewer link. Blocking and unblocking are steps for "Rückgängig" (part blocked:<id> of
    app/undo.py, Ralf 2026-11-27); a new link, signing out, extending and deleting are not."""
    from app import security_log, undo

    survey = interviewer._manage(code)
    access = db.session.get(InterviewerAccess, aid)
    if access is None or access.survey_id != survey.id or action not in interviewer.ACTIONS:
        abort(404)
    name = access.name
    step = undo.begin(survey) if action in ("block", "unblock") else None
    if action == "link":
        _keep_once(access, interviewer.new_key(access))
        message = de_en("Neuer Link für {name}: Der alte öffnet nichts mehr.", "New link for {name}: the old one opens nothing any more.", name=name)
    elif action == "block":
        interviewer.block(access)
        step = step.done(undo.both("Interviewlink von „{name}“ gesperrt", "Interviewer link of “{name}” blocked", name=name), page="interviewers")
        message = de_en("Zugang von {name} gesperrt.", "Access of {name} blocked.", name=name)
    elif action == "unblock":
        interviewer.unblock(access)
        step = step.done(undo.both("Interviewlink von „{name}“ entsperrt", "Interviewer link of “{name}” unblocked", name=name), page="interviewers")
        message = de_en("Zugang von {name} entsperrt. Die Geräte öffnen den Link neu.", "Access of {name} unblocked. The devices open the link again.", name=name)
    elif action == "signout":
        interviewer.sign_out(access)
        message = de_en("Alle Geräte von {name} abgemeldet.", "All devices of {name} signed out.", name=name)
    elif action == "extend":
        days = _number("days", interviewer.DEFAULT_DAYS, 1, 365)
        access.expires_at = max(access.expires_at, utcnow()) + timedelta(days=days)
        message = de_en("Zugang von {name} verlängert.", "Access of {name} extended.", name=name)
    else:  # the interviews stay, with the name (decision C)
        from app.models import CodingKey

        db.session.execute(db.delete(CodingKey).where(CodingKey.actor_key == f"i:{access.id}"))  # its keys 1 to 9
        db.session.delete(access)
        message = de_en("Zugang von {name} gelöscht. Die Interviews bleiben beim Leitfaden.", "Access of {name} deleted. The interviews stay with the guide.", name=name)
    db.session.commit()
    security_log.event(f"interviewer_access_{action}", account=current_user.id, target=survey.code)
    flash(message, "undo" if step is not None else "success")  # "undo": the message carries the button, if a step was kept
    return _back(survey)


@bp.route("/guide/<code>/interviewers/all/<action>", methods=["POST"])
@login_required
def change_all(code, action):
    """Every interviewer link of the guide blocked or unblocked at once (Ralf 2026-11-27), e.g. when a seminar ends
    or goes on. Blocking takes the links not blocked yet and ends their sessions; unblocking takes the blocked ones,
    also those blocked with an account's password change (account_access.block_interviewers). Nothing is deleted:
    keys, rights, expiry and interviews stay, and an expired link stays expired. One step for "Rückgängig", which
    puts every link back to what it was before."""
    from app import security_log, undo

    survey = interviewer._manage(code)
    if action not in ("block", "unblock"):
        abort(404)
    step = undo.begin(survey)
    rows = [a for a in interviewer.accesses(survey) if bool(a.blocked) != (action == "block")]
    for access in rows:
        (interviewer.block if action == "block" else interviewer.unblock)(access)
    if action == "block":
        step.done(undo.both("Alle Interviewlinks gesperrt", "All interviewer links blocked"), page="interviewers")
        message = (de_en("Interviewlinks gesperrt: {n}. Alle Geräte sind abgemeldet.",
                         "Interviewer links blocked: {n}. All devices are signed out.", n=len(rows)) if rows
                   else de_en("Alle Interviewlinks waren schon gesperrt.", "All interviewer links were blocked already."))
    else:
        step.done(undo.both("Alle Interviewlinks entsperrt", "All interviewer links unblocked"), page="interviewers")
        message = (de_en("Interviewlinks entsperrt: {n}. Die Geräte öffnen den Link neu.",
                         "Interviewer links unblocked: {n}. The devices open the link again.", n=len(rows)) if rows
                   else de_en("Kein Interviewlink war gesperrt.", "No interviewer link was blocked."))
    db.session.commit()
    if rows:
        security_log.event(f"interviewer_access_{action}_all", account=current_user.id, target=survey.code, counts=len(rows))
    flash(message, "undo" if rows else "success")  # "undo": the message carries the button (base.html)
    return _back(survey)


def _refused(survey, text, status=400):
    return render_template("interviewer/start.html", survey=survey, problem=text, hints=interviewer.HINTS_VERSION), status


@bp.route("/i/<code>", methods=["GET", "POST"])
def start(code):
    """The link's page: the hints to confirm; the key comes from the address's "#" (interviewer.js)."""
    from app import limits, security_log

    survey = interviewer._guide_for_interviewer(code)
    if request.method == "GET":
        if interviewer.current(survey) is not None:
            return redirect(url_for("interviewer.home", code=survey.code))
        return render_template("interviewer/start.html", survey=survey, problem=None, hints=interviewer.HINTS_VERSION)
    if not limits.allow_interviewer_try(count=False):
        return _refused(survey, de_en("Zu viele Versuche. Bitte später erneut öffnen.", "Too many attempts. Please open it again later."), 429)
    key = request.form.get("key", "").strip()
    access = db.session.scalar(db.select(InterviewerAccess).filter_by(token_hash=interviewer._digest(key))) if key else None
    if access is None or access.survey_id != survey.id:
        limits.allow_interviewer_try()
        security_log.event("interviewer_link_refused", target=survey.code, reason="unknown")
        return _refused(survey, de_en("Dieser Link gilt nicht (mehr). Bitte bei den Forschenden einen neuen erbitten.",
                                      "This link is not (or no longer) valid. Please ask the researchers for a new one."), 404)
    if not interviewer.usable(access, survey):
        security_log.event("interviewer_link_refused", target=survey.code, reason=interviewer.state(access))
        return _refused(survey, de_en("Dieser Zugang ist gesperrt oder abgelaufen. Bitte an die Forschenden wenden.",
                                      "This access is blocked or has expired. Please contact the researchers."), 403)
    if access.hints_version != interviewer.HINTS_VERSION and not request.form.get("hints"):
        return _refused(survey, de_en("Bitte die Hinweise lesen und bestätigen.", "Please read and confirm the notes."))
    return open_link(survey, access)


def open_link(survey, access):
    """Open a usable access in this browser: a device of its own (those idle no longer count, this browser's own one is
    replaced), the session, then its page."""
    from app import security_log

    # those idle no longer count, and this browser's own device is replaced, not added once more (K1)
    old = interviewer._entries().get(str(survey.id))
    mine = old.get("d") if isinstance(old, dict) and old.get("a") == access.id and old.get("r") == access.revision else None
    devices = [d for d in (access.devices or []) if not interviewer._stale(d, utcnow()) and (mine is None or d.get("id") != mine)]
    if len(devices) >= access.max_devices:
        security_log.event("interviewer_link_refused", target=survey.code, reason="devices")
        return _refused(survey, de_en("Dieser Link ist schon auf {n} Geräten geöffnet. Die Forschenden können die Geräte abmelden.",
                                      "This link is already open on {n} devices. The researchers can sign the devices out.",
                                      n=len(devices)), 403)
    now = utcnow().isoformat(timespec="seconds")
    device = {"id": secrets.token_urlsafe(12), "kind": interviewer.device_kind(request.headers.get("User-Agent")), "first": now, "last": now}
    access.devices = devices + [device]
    access.hints_version, access.last_used_at = interviewer.HINTS_VERSION, utcnow()
    db.session.commit()
    session.permanent = True
    session[interviewer.SESSION_KEY] = {**interviewer._entries(), str(survey.id): {"a": access.id, "r": access.revision, "d": device["id"], "t": now}}
    if interviewer.ended(survey):
        session[interviewer.ENDED_KEY] = [s for s in session.get(interviewer.ENDED_KEY) or [] if s != survey.id]
    security_log.event("interviewer_link_opened", target=survey.code, kind=device["kind"])
    return redirect(url_for("interviewer.home", code=survey.code))


def _again(survey):
    flash(de_en("Bitte den Link erneut öffnen.", "Please open the link again."), "warning")
    return redirect(url_for("interviewer.start", code=survey.code))


def readable(survey, access, rid):
    """An interview of the guide a link may read (sees_all), else 404: numbers tell nothing."""
    row = db.session.get(Response, rid)
    if not interviewer.sees_all(access) or row is None or row.survey_id != survey.id or row.interview is None:
        abort(404)
    return row


@bp.route("/i/<code>/interviews")
def home(code):
    from app.interview import base as interview
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data
    from app.interview import offline as interview_offline
    from app.interview import transcribe as interview_transcribe

    survey, access = interviewer._mine(code)
    if access is None:
        return _again(survey)
    if not access.may_interview:  # a link that only codes: its analysis at once, if there is just one
        from app.transcript_coding import base as transcript_coding

        coding = transcript_coding.interviewer_projects(survey, access)
        if len(coding) == 1:
            return redirect(url_for("transcript_coding.project", code=survey.code, pid=coding[0].id))
    return render_template("interviewer/home.html", survey=survey, access=access, rows=interviewer.own_interviews(survey, access),
                           others=interviewer.other_interviews(survey, access), sees_results=interviewer.sees_results(access),
                           visible=interviewer.visible, label=interviewer.next_label(survey, access), st=interview.state(survey),
                           modes=interview.modes(), forms=interview_data.consent_forms(), day=interview.day_text,
                           today=f"{utcnow():%Y-%m-%d}", parts=interview_audio.parts,
                           whisper=interview_transcribe.configured() and interviewer.whisper_on(access),
                           transcribing=interview_transcribe.shown_running, transcription_progress=interview_transcribe.progress_info,
                           transcription_error=interview_transcribe.error_info, offline=interview_offline.panel(survey, access))


@bp.route("/i/<code>/interviews/new", methods=["POST"])
def new(code):
    """A new interview after the consent step, as the researchers start one (interview_data.new), held by this access."""
    from app.interview import base as interview
    from app.interview import data as interview_data

    survey, access = interviewer._mine(code)
    if access is None:
        return _again(survey)
    if not access.may_interview:
        abort(404)
    back = redirect(url_for("interviewer.home", code=survey.code))
    if not request.form.get("consent"):
        flash(de_en("Ohne Einwilligung beginnt kein Interview: bitte „Einwilligung aller Sprechenden liegt vor“ ankreuzen.",
                    "No interview begins without consent: please tick “Consent of everyone who speaks given”."), "error")
        return back
    label = " ".join(request.form.get("label", "").split())[:20] or interviewer.next_label(survey, access)
    from app.interview import offline as interview_offline

    if label in {(r.interview or {}).get("label") for r in interview_data.interviews(survey)} | interview_offline.reserved_labels(survey):
        flash(de_en("Die Kennung „{label}“ ist schon vergeben.", "The identifier “{label}” is already taken.", label=label), "error")
        return back
    audio = bool(request.form.get("audio")) and access.may_record
    mode = request.form.get("mode") if request.form.get("mode") in interview.MODES else interview.state(survey)["mode"]
    row = Response(survey_id=survey.id, language=survey.default_language, source="test" if request.form.get("trial") else "real",
                   status=Response.ACTIVE, answers={}, pid=new_pid(survey.code), started_at=utcnow(), last_active_at=utcnow(),
                   interview={"label": label, "by": None, "by_name": access.name, "access": access.id,
                              "date": request.form.get("date", "")[:10],
                              "mode": mode, "consent": interview_data.consent_of(request.form, audio),
                              "marks": [], "elapsed": 0, "blocks": {}})
    if not survey.erase_code:  # interviews get a deletion code to hand over (app/erasure.py)
        survey.erase_code = True
    db.session.add(row)
    db.session.commit()
    return redirect(url_for("interview.conduct", code=survey.code, interview=row.id))


@bp.route("/i/<code>/interviews/<int:rid>/delete", methods=["POST"])
def delete(code, rid):
    """Only an own trial interview (decision D); real interviews are deleted by the researchers."""
    from app import erasure

    survey, access = interviewer._mine(code)
    if access is None:
        return _again(survey)
    row = db.session.get(Response, rid)
    if row is None or row.survey_id != survey.id or not interviewer.mine(access, row) or row.source != "test":
        abort(404)
    label = (row.interview or {}).get("label", "")
    erasure.erase(survey, [row], "request")
    flash(de_en("Probeinterview {label} gelöscht.", "Trial interview {label} deleted.", label=label), "success")
    return redirect(url_for("interviewer.home", code=survey.code))


@bp.route("/i/<code>/interviews/<int:rid>/read")
def read(code, rid):
    """One interview to read only (Sichtrecht "alle Interviews", Ralf 2026-11-05): meta data, per Leitfrage stand,
    aspects, notes and time marks, the forms, the transcript. A page of text without a form: nothing of it is saved,
    and the routes that change an interview stay closed (row_for gives only the own ones)."""
    from app.interview import results as interview_results

    survey, access = interviewer._mine(code)
    if access is None:
        return _again(survey)
    row = readable(survey, access, rid)
    lines = interview_results.notes_text(survey, row).splitlines()
    transcript = ((row.interview or {}).get("transcript") or {}).get("text") or ""
    response = current_app.make_response(render_template("interviewer/read.html", survey=survey, access=access, row=row,
                                                         lines=lines, transcript=transcript))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/i/<code>/logout", methods=["POST"])
def logout(code):
    survey = interviewer._guide_for_interviewer(code)
    entry = interviewer._entries().get(str(survey.id))
    if isinstance(entry, dict) and isinstance(entry.get("a"), int):  # the device signs off and frees its place (K1)
        access = db.session.get(InterviewerAccess, entry["a"])
        if access is not None and access.survey_id == survey.id and entry.get("r") == access.revision:
            interviewer._drop_device(access, entry.get("d"))
    interviewer._forget(survey)
    return render_template("interviewer/start.html", survey=survey, problem=None, hints=interviewer.HINTS_VERSION, left=True)
