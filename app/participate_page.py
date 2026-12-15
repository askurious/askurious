"""The pages of app/participate.py (the blueprint "participate"). Its logic stays in app/participate.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from datetime import datetime

from flask import Blueprint, abort, current_app, g, make_response, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import IntegrityError, OperationalError

from app import feedback, participate, participate_web, runtime
from app.extensions import csrf, db
from app.items import get as item_kind
from app.items.base import AnswerError
from app.models import Response, Survey, new_pid, utcnow

bp = Blueprint("participate", __name__, url_prefix="/s")


def _survey(uid):
    """The survey of a participant address, for every page under /s/<uid>. A code that leads nowhere counts as a wrong
    code of the sender (limits.allow_code_try, as on the code page /live/); once there are too many, these addresses
    answer 429 for a while to a browser that holds nothing of the survey (a participation under way in a class
    behind the same address goes on). A draft that never started shows a neutral page: no title, no people, no
    contact address (S19 of the audit 2026-10-06), except to its researchers and to the test persons of a pretest
    link. A survey opened for editing again after its start is no such draft: its participants may go on, look up
    the privacy page and delete their answers."""
    from app import limits, links

    blocked = not limits.allow_code_try(count=False)
    survey = links.resolve(uid)  # label or code
    if survey is None:
        if blocked:
            abort(make_response(participate_web._error_page("codes", 429)))
        limits.allow_code_try()
        abort(404)
    if blocked and not any(key(survey) in session for key in (participate._session_key, participate._pending_key, participate._declined_key, participate._pid_key)):
        abort(make_response(participate_web._error_page("codes", 429)))
    if survey.interview is not None:  # an interview guide has no participant link (app/interview/base.py)
        abort(404)
    if survey.start_at is not None and survey.start_at <= utcnow() and survey.status != Survey.RUNNING:
        survey = participate._start_if_due(survey)
    if survey.status == Survey.DRAFT and survey.opened_at is None and survey.live is None and not _may_see_draft(survey):
        # a planned start (lifecycle.plan_start): when it begins, and still nothing else of the survey (S19)
        abort(make_response(_waiting_page(survey) if survey.start_at else participate_web._error_page("draft", 200)))
    return survey


def _waiting_page(survey):
    """Before a planned start: only the date and time it begins, in a language of the survey; no title, no people, no
    contact address (as the page of a draft, S19)."""
    from app.timeutil import to_local
    from app.ui_i18n import date_text, tr

    lang = participate_web._pick_language(survey)
    at = to_local(survey.start_at)
    heading = tr(lang, "Diese Befragung beginnt am {date} um {time} Uhr.", "This survey begins on {date} at {time}.",
                 date=date_text(at.date(), lang), time=at.strftime("%H:%M"))
    return render_template("participant/error.html", survey=None, lang=lang, heading=heading,
                           text=tr(lang, "Vielen Dank für Ihr Interesse.", "Thank you for your interest."), retry=None,
                           retry_label=""), 200


def _may_see_draft(survey):
    """Its researchers, and whoever opened a pretest or phone link of it in this browser (the footer of the preview
    leads to the privacy page). On the participants' own address no sign-in is read: there the researchers' right
    comes along with the redirect from the main address (app/hosts.py, E6)."""
    from flask_login import current_user

    from app.hosts import on_participant_side

    if not on_participant_side() and current_user.is_authenticated and survey.can(current_user, "viewer"):
        return True
    return survey.id in (session.get(participate.PRETEST_KEY) or [])


@bp.errorhandler(CSRFError)
def _session_lost(e):
    # no session cookie came back with the page: blocked cookies, or the session ran out in an open tab
    return participate_web._error_page("session", 400)


@bp.errorhandler(404)
def _not_found(e):
    return participate_web._error_page("missing", 404)


@bp.errorhandler(413)
def _too_large(e):
    # more than a page of a questionnaire can hold (config PARTICIPANT_FORM_BYTES): never sent by our pages
    return participate_web._error_page("toolarge", 413)


@bp.before_request
def _remember_session():
    """What the session cookie held when the request came in, for _database_busy."""
    from flask import g

    g.session_before = dict(session)


@bp.errorhandler(OperationalError)
def _database_busy(e):
    """The database could not take the page (locked for longer than it waits, or not reachable): nothing of this
    request is kept, also not in the cookie. A participation id noted there would point at a row that was
    never stored, and the database gives that id to the next person. The page asks to send again."""
    from flask import g

    db.session.rollback()
    g.pop("direct_page", None)  # this page is sent again by reloading it (error.html)
    before = g.get("session_before")
    if before is not None:
        session.clear()
        session.update(before)
    current_app.logger.warning("Participant page not stored: %s", str(e).splitlines()[0])
    try:
        body, status = participate_web._error_page("busy", 503)
    except OperationalError:  # not even the survey can be read: the plain text of the page
        db.session.rollback()
        lang = request.accept_languages.best_match(["de", "en"]) or "de"
        body, status = " ".join(participate.ERROR_TEXTS[lang]["busy"]), 503
    return body, status, {"Retry-After": "10"}


@bp.after_request
def _trim_page(response):
    """The questionnaire pages leave without the indentation of their templates (trim_html)."""
    if (request.endpoint == "participate.page" and response.mimetype == "text/html" and not response.direct_passthrough
            and response.status_code in (200, 400)):
        response.set_data(participate.trim_html(response.get_data(as_text=True)))
    return response


def _halted_page(survey, lang, kept=None):
    """A participation under way while its survey is open for editing again (a draft after "Zur Bearbeitung öffnen"):
    nothing is shown until the survey runs again; its answers stay, and it goes on then. kept: a page was sent
    (_keep_halted), True if its valid answers were kept, False if not. The page keeps what the tab holds of the
    inputs (data-keep-inputs, participant.js): the person goes on later on the same page (audit data storage
    2026-10-21, A2)."""
    from app.ui_i18n import tr

    if kept is False:
        text = tr(lang, "**Diese Befragung ist gerade nicht geöffnet.**\nIhre Antworten auf den Seiten davor bleiben "
                        "gespeichert; die Angaben auf dieser Seite konnten nicht gespeichert werden. Bitte versuchen "
                        "Sie es später erneut.",
                  "**This survey is not open at the moment.**\nYour answers on the previous pages remain saved; the "
                  "answers on this page could not be saved. Please try again later.")
    elif kept:
        text = tr(lang, "**Diese Befragung ist gerade nicht geöffnet.**\nIhre bisherigen Antworten bleiben "
                        "gespeichert, auch die gültigen Angaben auf dieser Seite. Bitte versuchen Sie es später erneut.",
                  "**This survey is not open at the moment.**\nYour answers so far remain saved, including the valid "
                  "answers on this page. Please try again later.")
    else:
        text = tr(lang, "**Diese Befragung ist gerade nicht geöffnet.**\nIhre bisherigen Antworten bleiben gespeichert. "
                        "Bitte versuchen Sie es später erneut.",
                  "**This survey is not open at the moment.**\nYour answers so far remain saved. Please try again later.")
    return render_template("participant/end.html", survey=survey, lang=lang, text=text, status="closed",
                           waiting=True), 200


def _keep_halted(survey, response, lang, form_lang):
    """A page sent while its survey is open for editing again: its valid answers are kept as "Back" keeps them,
    without moving on, as long as the questionnaire is still the one the page belongs to (runtime.layout_matches).
    Once it was changed the page is dropped: the person starts again on the changed questionnaire (T-7). True if
    the answers were kept (audit data storage 2026-10-21, A2)."""
    from app.panel import entry_web as panel_web

    db.session.rollback()  # nothing of this request before the page itself
    if not runtime.layout_matches(survey, response.layout):
        return False
    position, status = response.position, response.status
    result = runtime.step(survey, response, request.form, lang, "POST", params=panel_web.values(survey),
                          ext_barrier=participate_web._returned(survey, response), form_lang=form_lang, hold=True)
    if result.stale or result.finished or result.external or response.position != position \
            or response.status != status:
        # an older page, or not a plain page of the questionnaire (an external section, an entry that no longer
        # applies): nothing of it is kept
        db.session.rollback()
        return False
    db.session.commit()
    return True


def _current_response(survey):
    rid = session.get(participate._session_key(survey))
    response = db.session.get(Response, rid) if rid else None
    if response is None or response.survey_id != survey.id or response.is_preview:
        return None
    # the row id alone does not name a participation for good: a declined one is deleted, and the database gives
    # its id to the next person. The pid noted with it must fit (cookies from before it was noted have none)
    known = session.get(participate._pid_key(survey))
    if known and response.pid != known:
        return None
    if response.enrolment_id:
        from app.diary import access_web as diary_access_web

        if not diary_access_web.current(survey, response):
            return None
    return response


def _too_late_page(survey, lang):
    """The friendly end for a participation that may no longer go on (_too_late): nothing of this request is
    stored."""
    db.session.rollback()
    return render_template("participant/end.html", survey=survey, lang=lang, text=participate.closed_text(survey, lang),
                           status="closed"), 200


def _resume_stored(survey, response, uid):
    """This browser goes on with the participation its first page was stored as: the page it is on now."""
    db.session.rollback()  # nothing of this request not committed yet is kept (see browser_receipts.assignment)
    session.pop(participate._pending_key(survey), None)
    session[participate._session_key(survey)] = response.id
    session[participate._pid_key(survey)] = response.pid
    return redirect(url_for("participate.page", uid=uid), code=303)


def _prune_ended(survey):
    """Forget the keys of ended participations in other surveys, all but the newest KEEP_ENDED. A browser that takes
    part in many surveys (a lab computer) kept them all, and the session cookie grew past what browsers keep (about
    4 KB): then nobody could start at it any more. Opening such an old link again starts afresh, unless the survey
    marks the browser (setting repeat_marker). A participation whose separated section is open is kept."""
    import re

    _prune_waiting(survey)
    others = {}
    for key, value in session.items():
        found = re.fullmatch(r"r(\d+)", key)
        if found and int(found.group(1)) != survey.id and isinstance(value, int) and f"x{found.group(1)}" not in session:
            others[int(found.group(1))] = value
    if len(others) <= participate.KEEP_ENDED:
        return
    active = set(db.session.scalars(db.select(Response.id).filter(Response.id.in_(list(others.values())),
                                                                  Response.status == Response.ACTIVE)))
    ended = sorted((rid, sid) for sid, rid in others.items() if rid not in active)
    for _, sid in ended[:max(0, len(ended) - participate.KEEP_ENDED)]:
        for key in (f"r{sid}", f"rp{sid}", f"pp{sid}", f"xr{sid}", f"xd{sid}", f"da{sid}"):
            session.pop(key, None)


def _prune_waiting(survey):
    """Forget the keys of other surveys whose link this browser only opened (n<id>: the first page waiting with its
    seed, pid and times), declined (d<id>) or came to with URL parameters (pp<id>), all but the newest KEEP_ENDED
    (waiting ones by when they were opened). A computer in a seminar room where many links are only looked at
    kept them all, the cookie never expired (each request renews it) and grew past what browsers keep. Keys of a
    survey with a participation (r<id>) are left to _prune_ended."""
    import re

    waiting = {}
    for key, value in list(session.items()):
        found = re.fullmatch(r"(n|d|pp)(\d+)", key)
        if not found:
            continue
        sid = int(found.group(2))
        if sid == survey.id or f"r{sid}" in session:
            continue
        at = value.get("at") if found.group(1) == "n" and isinstance(value, dict) else None
        waiting[sid] = max(waiting.get(sid, ""), str(at or ""))
    if len(waiting) <= participate.KEEP_ENDED:
        return
    for sid in sorted(waiting, key=lambda s: (waiting[s], s))[:len(waiting) - participate.KEEP_ENDED]:
        for key in (f"n{sid}", f"d{sid}", f"pp{sid}"):
            session.pop(key, None)


def _marked(survey):
    """This browser carries the mark of an ended participation, and nothing else of it (the session is gone)."""
    return participate._marker_on(survey) and request.cookies.get(participate._marker_name(survey)) == "1"


def _start_split(survey, response):
    """The main part is finalized; the separated section starts as its own, unlinked session. The orders drawn
    for its statements, rows and options (built with the main part's layout) go with it, as in the main part."""
    from app import contact
    from app.models import SplitSession

    inside = {str(i.id) for i in contact.separated_items(survey)}
    orders = {k: v for k, v in ((response.layout or {}).get("stmt") or {}).items() if k.split("#")[0] in inside}
    layout = {"pages": response.layout.get("after_split", []), "stmt": orders, "conditions": {}, "cj": {}, "loops": {},
              "sig": response.layout.get("sig")}
    split = SplitSession(survey_id=survey.id, language=response.language, layout=layout, answers={}, position=0)
    db.session.add(split)
    db.session.commit()
    session[participate._split_key(survey)] = split.id
    return split


def _run_split(survey, response, lang):
    from app.models import SplitSession

    split = db.session.get(SplitSession, session.get(participate._split_key(survey), ""))
    if split is None or split.survey_id != survey.id or split.status == SplitSession.COMPLETED:  # ended, waits (K11)
        if request.method == "POST" and str(request.form.get("pos") or "").startswith("x"):
            # a page of the separated section sent again with the cookie from before its end (no answer reached the
            # browser): its session is gone and its answers are stored; a new one only starts on the page itself,
            # or the entry was stored twice (code review 2026-10-07, T2)
            return redirect(url_for("participate.page", uid=survey.public_key))
        split = _start_split(survey, response)
    g.participation = split  # see page()
    from app import contact

    # a comparison or placement in the section whose source question is in the main part reads that answer: it is
    # lent to this page in memory and taken out again before anything is stored (runtime.step does not commit)
    lent = contact.borrowed(survey, response)
    if lent:
        split.answers = {**(split.answers or {}), **lent}
    result = runtime.step(survey, split, request.form, lang, request.method)  # no URL parameters here
    if lent:
        split.answers = {k: v for k, v in (split.answers or {}).items() if k not in lent}
    if split.status == SplitSession.COMPLETED:
        participate_web._finish_split(survey, split)
        return participate_web._end_page_of(survey, response, lang)  # marked by the caller
    db.session.commit()
    if result.redirect:
        return redirect(url_for("participate.page", uid=survey.public_key))
    return render_template("participant/page.html", survey=survey, lang=lang, separated=True, **result.context)


@bp.route("/<uid>/privacy")
def privacy(uid):
    """Privacy notice for participants of this survey: who is responsible, what is stored. No links except
    the way back into the survey (`back`: a local path, e.g. the preview; default: the survey link)."""
    from app.items.consent import _construct_names, _has_split
    from app.panel import entry as panel

    survey = _survey(uid)
    lang = request.args.get("lang") if request.args.get("lang") in survey.languages else participate_web._pick_language(survey)
    from app.links import local_path

    back = local_path(request.args.get("back")) or url_for("participate.page", uid=survey.public_key)
    consent = survey.consent_item
    people = consent.kind.researchers(consent) if consent else []
    own = _current_response(survey)
    if participate_web._returned(survey, own) or not participate._recent_erase(own):
        own = None  # came in through a return link: what this browser holds is not to be deleted or named from here
    return render_template(
        "participant/privacy.html", survey=survey, lang=lang, back=back,
        own=own is not None, erase_code=None, erase_on=bool(getattr(survey, "erase_code", False)),
        keep=__import__("app.retention", fromlist=["of"]).of(survey),
        people=people or list(survey.members),
        # a live vote has no consent: its own contact address (app/live/, Einstellungen → Teilnahme)
        email=(consent.config.get("contact_email") if consent else (
            __import__("app.live", fromlist=["contact_email"]).contact_email(survey) if survey.live is not None else "")) or "",
        stored_ids=panel.stored_names(survey), separated=_has_split(survey), link_hosts=panel.link_hosts(survey),
        link_cell=panel.passes_cell(survey), external_hosts=__import__("app.external", fromlist=["hosts"]).hosts(survey),
        webservice_hosts=__import__("app.webservice", fromlist=["privacy_hosts"]).privacy_hosts(survey),
        technical=bool(survey.paradata), voice=__import__("app.items.voice", fromlist=["used"]).used(survey),
        participant_files=item_kind("file_upload").files.used(survey),
        ai_chat=bool(__import__("app.ai_chat", fromlist=["chat_items"]).chat_items(survey)),
        media=any(i.type == "media" for b in survey.blocks for i in b.items), page_times=bool(getattr(survey, "page_timing", False)),
        focus_paste=bool(getattr(survey, "focus_paste", False)),
        focus_inputs=bool(getattr(survey, "focus_paste", False) and getattr(survey, "focus_inputs", False)), ai_bait=bool(getattr(survey, "ai_bait", False)),
        repeat_marker=participate.MARKER_DAYS if getattr(survey, "repeat_marker", False) else None,
        ip_region=bool(getattr(survey, "geo_ip", False)),
        scheme=__import__("app.theme", fromlist=["is_auto"]).is_auto(__import__("app.theme", fromlist=["of"]).of(survey)),
        has_map=any(i.type == "map_marker" or (i.type == "geolocation" and i.kind.correct(i)) for b in survey.blocks for i in b.items),
        marker_map=any(i.type == "map_marker" for b in survey.blocks for i in b.items),
        location=__import__("app.items.geolocation", fromlist=["finest"]).finest(survey),
        location_ip=__import__("app.items.geolocation", fromlist=["ip_fallback"]).ip_fallback(survey),
        location_personal=bool(__import__("app.items.geolocation", fromlist=["personal_items"]).personal_items(survey)),
        pooled=bool(_construct_names(survey)), map_hosts=participate._map_hosts(), live_quiz=participate._live_quiz(survey),
        live_feedback=survey.live is not None and any((survey.live or {}).get(k, k == "reactions") for k in ("reactions", "qa")),
        live_notes=survey.live is not None and __import__("app.live.base", fromlist=["notes_on"]).notes_on(survey),
        ai_coding=__import__("app.coding", fromlist=["ai_informed"]).ai_informed(survey),  # audit 2026-10-10, B-1
        ai_coding_text=__import__("app.items.consent", fromlist=["ai_coding_sentence"]).ai_coding_sentence(lang, survey),
        # Art. 13 GDPR (comparison with the RWTH template 2026-10-20): the controller and the data protection officer
        # the researchers entered, else the installation's (participant/_controller.html, _dpo.html)
        consented=consent is not None, controller=(consent.config.get("controller") or "") if consent else "",
        dpo=(consent.config.get("dpo") or "") if consent else "",
        special=bool(consent.config.get("special_categories")) if consent else False,  # Art. 9 GDPR (L8)
        joint=bool(consent and consent.kind.joint(consent)))  # Art. 26 GDPR


@bp.route("/<uid>/no-mail/<token>", methods=["GET", "POST"])
@csrf.exempt  # the one-click POST of a mail program (RFC 8058) has no form; the token is the proof
def no_mail(uid, token):
    """The link at the end of every invitation mail (also List-Unsubscribe): no further mails about this survey.
    A GET only asks (mail programs open links to check them); the button, or a one-click POST, opts out."""
    from app import survey_invites
    from app.ui_i18n import tr

    survey = _survey(uid)
    lang = participate_web._pick_language(survey)
    invite = survey_invites.find(survey, token)
    if invite is None or invite.status == "optout" or request.method == "POST":
        if invite is not None and invite.status != "optout":
            survey_invites.opt_out(invite)
            db.session.commit()
        text = tr(lang, "Sie bekommen zu dieser Befragung keine weiteren E-Mails.", "You will get no further emails about this survey.")
        return render_template("participant/end.html", survey=survey, lang=lang, text=text, status="closed")
    return render_template("participant/no_mail.html", survey=survey, lang=lang, token=token)


@bp.route("/<uid>/accessibility")
def accessibility(uid):
    """Accessibility statement (BGG NRW, BITV NRW) for the pages of this survey: how far they meet WCAG 2.1 AA, what
    is known not to, whom to tell, and the conciliation body. In the survey's language, linked from the footer of
    every participant page (accessibility concept D9, decision E7). No links except the way back, the contacts (the
    survey's contact address and the provider, X51) and the form for complaints."""
    from datetime import date

    from app.links import local_path
    from app.ui_i18n import date_text

    survey = _survey(uid)
    lang = request.args.get("lang") if request.args.get("lang") in survey.languages else participate_web._pick_language(survey)
    back = local_path(request.args.get("back")) or url_for("participate.page", uid=survey.public_key)
    consent = survey.consent_item
    return render_template(
        "participant/accessibility.html", survey=survey, lang=lang, back=back,
        made=date_text(date(*participate.ACCESSIBILITY_STATEMENT), lang),
        operator_email=current_app.config.get("IMPRINT_EMAIL", ""),
        email=(consent.config.get("contact_email") if consent else "") or "")


@bp.route("/<uid>/delete", methods=["GET", "POST"])
def erase(uid):
    """Participants delete their own answers (app/erasure.py): in the browser that took part without a code, else
    with the deletion code from the end page. Reachable from the privacy page, also once the survey is closed.
    Nothing is asked and nothing is kept: no reason, no contact, no trace of who deleted what."""
    from app import erasure, limits
    from app.links import local_path
    from app.models import SplitSession
    from app.timeutil import fmt
    from app.ui_i18n import tr

    survey = _survey(uid)
    lang = request.args.get("lang") if request.args.get("lang") in survey.languages else participate_web._pick_language(survey)
    back = local_path(request.args.get("back")) or url_for("participate.page", uid=survey.public_key)
    privacy_url = url_for("participate.privacy", uid=survey.public_key, lang=lang, back=back)
    own = _current_response(survey)
    if participate_web._returned(survey, own) or not participate._recent_erase(own):
        own = None  # came in through a return link (_returned): only the deletion code deletes from here
    error, status, done = None, 200, False
    if request.method == "POST":
        here, target = bool(request.form.get("here")), None
        if not limits.allow_erase():
            # also "here": a script that starts and deletes participations in a loop (S18 of the audit 2026-10-06)
            status = 429
            error = tr(lang, "Zu viele Versuche. Bitte versuchen Sie es in einigen Minuten noch einmal.",
                       "Too many attempts. Please try again in a few minutes.")
        elif not request.form.get("sure"):
            # the tick is asked for by the server, in the survey's language (the form has novalidate; UI/UX audit
            # 2026-10-16, 101)
            error = tr(lang, "Bitte bestätigen Sie, dass Ihre Antworten endgültig gelöscht werden sollen.",
                       "Please confirm that your answers are to be deleted for good.")
        elif not here and not (request.form.get("code") or "").strip():
            error = tr(lang, "Bitte geben Sie den Löschcode ein.", "Please enter the deletion code.")
        elif here:
            target = own
            if target is None:
                error = tr(lang, "In diesem Browser liegt keine Teilnahme an dieser Befragung mehr vor.",
                           "This browser no longer holds a participation in this survey.")
        else:
            target = erasure.by_code(survey, request.form.get("code"))
            from app import paper
            from app.interview import offline as interview_offline

            if target is None and paper.erase_unscanned(request.form.get("code"), survey) is not None:
                done = True  # a paper sheet not taken over yet: marked deleted (app/paper.py)
            elif target is None and interview_offline.erase_pending(request.form.get("code"), survey) is not None:
                done = True  # an interview still on the device of a field pack: never synced (app/interview/offline.py)
            elif target is None:
                error = tr(lang, "Zu diesem Code gibt es keine Teilnahme an dieser Befragung. Bitte prüfen Sie die Eingabe.",
                           "There is no participation in this survey for this code. Please check what you entered.")
        if target is not None:
            in_browser = own is not None and own.id == target.id
            # a separated section this browser is still in belongs to the same person; a finished one cannot be
            # told from the others any more (models.ContactEntry)
            split = db.session.get(SplitSession, session.get(participate._split_key(survey), "")) if in_browser else None
            from app import participant_erase

            # what the database checks before it deletes (app/participant_erase.py): the code typed, or the
            # participation this browser holds
            if here:
                participant_erase.prove("browser", target.pid)
            else:
                participant_erase.prove("code", erasure.normalise(request.form.get("code")))
            erasure.erase(survey, [target], "self", [split] if split is not None and split.survey_id == survey.id else [])
            if in_browser:
                for key in (participate._session_key(survey), participate._pid_key(survey), participate._pending_key(survey), participate._split_key(survey),
                            participate._split_done_key(survey), participate._returned_key(survey)):
                    session.pop(key, None)
            own, done = None, True
    return render_template("participant/erase.html", survey=survey, lang=lang, back=back, privacy_url=privacy_url,
                           done=done, error=error, example=participate._ltr(erasure.example(survey)), codes=bool(getattr(survey, "erase_code", False)),
                           own_since=fmt(own.started_at, with_time=False) if own is not None else None,
                           # the code of the participation in this browser, from its first stored page on: with it the
                           # person deletes later too, after closing the browser (Ralf 2026-11-12)
                           own_code=erasure.code_for(survey, own) if own is not None and not done else None), status


@bp.app_template_global("web_service_wait")
def web_service_wait(survey):
    """See webservice.wait_seconds: for the send note of participant/page.html."""
    from app import webservice

    return webservice.wait_seconds(survey)


@bp.route("/<uid>/complaint", methods=["GET", "POST"])
def complaint(uid):
    """A complaint about this survey (copyright, data protection, content) to the operators of the platform, not
    to its researchers: it is listed first on /feedback/ and announced in Slack (app/notify.py). No account
    needed; reachable from the privacy page, also once the survey is closed."""
    from app import limits, notify
    from app.links import local_path
    from app.ui_i18n import tr

    survey = _survey(uid)
    lang = request.args.get("lang") if request.args.get("lang") in survey.languages else participate_web._pick_language(survey)
    back = local_path(request.args.get("back")) or url_for("participate.page", uid=survey.public_key)
    privacy_url = url_for("participate.privacy", uid=survey.public_key, lang=lang, back=back)
    # the link of a failed redirect (participant/external.html) names the kind, so nobody has to find it
    form, error = request.form if request.method == "POST" else {"kind": request.args.get("kind", "")}, None
    if request.method == "POST":
        kind, message = form.get("kind", ""), form.get("message", "").strip()
        if form.get("website"):  # the field people do not see: filled in by scripts only
            return render_template("participant/complaint.html", survey=survey, lang=lang, sent=True,
                                   privacy_url=privacy_url, back=back)
        name = " ".join(form.get("name", "").split())[:80]
        email = "".join(form.get("email", "").split())[:110]
        if kind not in participate.COMPLAINT_KINDS or not message:
            error = tr(lang, "Bitte wählen Sie die Art und beschreiben Sie kurz, worum es geht.",
                       "Please choose the kind and briefly describe the issue.")
        elif form.get("good_faith") != "1":  # Art. 16(2)(d) DSA (copyright audit 2026-10-16, U11)
            error = tr(lang, "Bitte bestätigen Sie, dass Ihre Angaben nach bestem Wissen richtig und vollständig sind.",
                       "Please confirm that your details are accurate and complete to the best of your knowledge.")
        elif email and not participate.EMAIL_LIKE.match(email):
            error = tr(lang, "Bitte prüfen Sie die E-Mail-Adresse.", "Please check the email address.")
        elif not limits.allow_complaint(survey):
            error = tr(lang, "Sie haben heute schon mehrere Beschwerden zu dieser Befragung gesendet. Bitte versuchen Sie es "
                       "morgen noch einmal.", "You have already sent several complaints about this survey today. Please "
                       "try again tomorrow.")
        else:
            # over the daily cap of the survey a complaint is still kept (a flood from many senders must not lock
            # real ones out), but Slack hears only once that more are waiting in Askurious
            cap, before = current_app.config["COMPLAINTS_PER_DAY"], limits.complaints_today(survey)
            item = feedback.add_complaint(survey, participate.COMPLAINT_KINDS[kind][0], message,
                                          f"{name} <{email}>" if name and email else name or email,
                                          url_for("participate.page", uid=survey.public_key))
            # The confirmation of receipt (Art. 16(4) DSA) goes to an address nobody confirmed, so the form must not
            # be a way to mail strangers (audit 2026-10-18, BIZ-03): a fixed text with only the survey's code and the
            # case number (never the title, which researchers set freely and which could carry spam), at most
            # COMPLAINT_MAILS_PER_ADDRESS mails per address and day from all senders and surveys, and none once the
            # survey is over its daily cap. The complaint itself is always kept and listed on /feedback/, and the
            # page confirms it with the case number: the limits cut the flood of mails, never a real complaint.
            mail_ok = bool(email) and (not cap or before < cap) and limits.allow_complaint_mail(email)
            db.session.commit()
            if mail_ok:
                from app import mail

                mail.send(email, tr(lang, "Ihre Beschwerde ist eingegangen", "Your complaint has been received"),
                          tr(lang, "Ihre Beschwerde zur Befragung mit dem Code {code} ist bei den Betreibern der "
                                   "Plattform eingegangen (Vorgangsnummer {number}). Sie erhalten eine Nachricht, sobald "
                                   "darüber entschieden ist.",
                             "Your complaint about the survey with the code {code} has reached the operators of the "
                             "platform (case number {number}). You will hear from them once it has been decided.",
                             code=survey.code, number=item.id) + mail.signature())
            if not cap or before < cap:
                notify.feedback(item)
            elif before == cap:
                notify.slack(f":rotating_light: Befragung `{survey.code}`: {cap} Beschwerden in 24 Stunden, weitere "
                             "Beschwerden heute nur in Askurious.")
            return render_template("participant/complaint.html", survey=survey, lang=lang, sent=True,
                                   privacy_url=privacy_url, back=back, number=item.id)
    return render_template("participant/complaint.html", survey=survey, lang=lang, sent=False, form=form, error=error,
                           kinds=participate.COMPLAINT_KINDS, privacy_url=privacy_url, back=back)


def _declined_page(survey, lang):
    """The end after declining: the completion link for it, else the end page; while the survey runs that page
    offers the way back (a slip of the finger on "I do not want to take part" would otherwise lock this browser
    out for the life of the cookie)."""
    from app.panel import entry_web as panel_web

    away, forward = participate_web.leave(survey, "declined", {**panel_web.values(survey), "lang": lang})
    if away:
        return away
    again = participate.end_text(survey, lang, "again") if survey.status == Survey.RUNNING else None
    return render_template("participant/end.html", survey=survey, lang=lang, text=participate.end_text(survey, lang, "declined"),
                           status="declined", again=again, **forward)


@bp.route("/<uid>/after-all", methods=["POST"])
def again(uid):
    """"Doch teilnehmen" on the page after declining: forget the decline and open the survey afresh.
    Nothing of the declined participation exists any more; the count of declines goes down by this one again (a
    slip of the finger is no decline; audit 2026-10-10, T-3).
    Also "Neue Teilnahme an diesem Gerät" after a finished participation, where the survey allows it."""
    survey = _survey(uid)
    from app import browser_receipts
    from app.panel import entry as panel
    from app.panel import entry_web as panel_web

    if browser_receipts.undo_decline(survey, session.pop(participate._declined_key(survey), None)):
        participate.count_decline(survey, -1)
        db.session.commit()
    session.pop(participate._pending_key(survey), None)
    response = _current_response(survey)
    if response is not None and response.status != Response.ACTIVE and panel.multi(survey):
        # "Neue Teilnahme an diesem Gerät": the finished participation stays stored, this browser lets go of it.
        # A participation that is still running is never dropped this way.
        for key in (participate._session_key(survey), participate._pid_key(survey), participate._split_key(survey), participate._split_done_key(survey),
                    participate._returned_key(survey)):
            session.pop(key, None)
        once = panel.once_names(survey)
        panel_web.remember(survey, {k: v for k, v in panel_web.values(survey).items() if k not in once})
    return redirect(url_for("participate.page", uid=uid))


def _external_page(survey, response, lang, step):
    """At an external section (app/external.py): the short page that sends the person on, or, once that page was
    sent, the way to the web app itself. An unsaved participation (the link was just opened and the section comes
    before every page) is stored by the page being sent, like by any first page."""
    from app import external

    node = step["node"]
    if step["go"]:
        url = external.target(survey, response, node, participate._external_values(survey, response), row=step.get("row"))
        if url:
            return redirect(url, code=303)
    entry = external.entry(response, node["id"], step.get("row"))
    return render_template("participant/external.html", survey=survey, lang=lang, page_token=step["token"],
                           text=(node.get("text") or {}).get(lang) or "", been_out=bool(entry.get("n")),
                           auto_after=external.delay(node) if not entry.get("n") else None)


@bp.route("/<uid>/back")
def come_back(uid):
    """The return link of an external section ({{return}}, app/external.py): sealed by this server, good for one
    return within external.MAX_SECONDS. It resumes the participation right behind the section, in whatever tab or
    browser it is opened, and keeps the declared values the web app appended. Opened again, it only leads back into
    the participation of this browser, and stores nothing. A browser other than the one that left holds the
    participation from the section on only (_returned)."""
    from app import external, flow
    from app.panel import entry_web as panel_web
    from app.ui_i18n import tr

    survey = _survey(uid)
    data = external.read_token(request.args.get("t"))
    response = participate.response_of_pid(survey, data[0]) if data else None
    node = flow.find(flow.tree(survey), data[1])[0] if data else None
    mine = _current_response(survey)
    if response is None or response.is_preview or node is None or node.get("t") != external.NODE:
        lang = participate_web._pick_language(survey, mine)
        text = tr(lang, "**Dieser Rückkehrlink ist nicht gültig.**\nBitte öffnen Sie den Link so, wie Sie ihn erhalten haben.",
                  "**This return link is not valid.**\nPlease open the link exactly as you received it.")
        return render_template("participant/end.html", survey=survey, lang=lang, text=text, status="closed"), 400
    if response.status == Response.ACTIVE and participate._too_late(survey):
        return _too_late_page(survey, participate_web._pick_language(survey, response))
    now = utcnow()
    held = external.held_params(response)  # the URL parameters of the start, held while the person was outside
    if response.status == Response.ACTIVE and external.come_back(response, node, data[2], request.args, now, data[3]):
        participate.seen(response, now)
        db.session.commit()
        # this browser continues the participation: the one that left, or another one (the web app opened elsewhere)
        session.permanent = True
        if mine is None or mine.id != response.id:
            # another browser: whoever has the link (it may have leaked from the web app's log, a referrer or a
            # shared computer) gets the rest of the participation, not what came before the section
            kept = session.get(participate._returned_key(survey))
            before = list(kept.get("nodes") or []) if isinstance(kept, dict) and kept.get("pid") == response.pid else []
            session[participate._returned_key(survey)] = {"pid": response.pid, "nodes": before + [node["id"]]}
        session[participate._session_key(survey)] = response.id
        session[participate._pid_key(survey)] = response.pid
        for key in (participate._pending_key(survey), participate._declined_key(survey)):
            session.pop(key, None)
        if mine is None or mine.id != response.id or not panel_web.values(survey):
            # the URL parameters of the start, for texts, conditions and the completion link: those stored with the
            # participation and those only held while it was outside (mode "nur weiterleiten", external.leave)
            panel_web.remember(survey, {**(response.params or {}), **held})
        return redirect(url_for("participate.page", uid=uid))
    if mine is not None and mine.id == response.id:
        return redirect(url_for("participate.page", uid=uid))  # used before, in this browser: on with the survey
    lang = participate_web._pick_language(survey, mine)
    text = tr(lang, "**Dieser Rückkehrlink wurde bereits verwendet.**\nBitte setzen Sie die Befragung in dem Fenster fort, "
              "in dem Sie zurückgekehrt sind.", "**This return link has already been used.**\nPlease continue the survey "
              "in the window in which you returned.")
    return render_template("participant/end.html", survey=survey, lang=lang, text=text, status="closed"), 200


def _used_page(survey, lang, key="used", values=None):
    """Taken part already (a once-only ID, or the mark of this browser): nothing new is stored or counted; the
    completion link "Duplikat" sends the person back to the panel if there is one (Ralf, 2026-10-08)."""
    from app.panel import entry_web as panel_web

    values = panel_web.values(survey) if values is None else values
    away, forward = participate_web.leave(survey, "duplicate", {**values, "lang": lang})
    if away:
        return away
    return render_template("participant/end.html", survey=survey, lang=lang,
                           text=participate.end_text(survey, lang, key), status="closed", **forward), 200


def _direct(response):
    """participant.js sent the page (field "_direct"): the next page may come in the answer to the POST itself. Only for
    a stored participation; the pages before it (not stored yet) keep the redirect."""
    return request.method == "POST" and request.form.get("_direct") == "1" and response.id is not None


def _needs_split(survey, response):
    """The main part is completed and its separated section is still to come (participate._run_split)."""
    return bool(response.status == Response.COMPLETED and (response.layout or {}).get("after_split")
                and not session.get(participate._split_done_key(survey)))


@bp.route("/<uid>/block", methods=["POST"])
def block_page(uid):
    """A page of a block loaded at once, sent in the background by participant.js (app/blockload.py): only stored,
    nothing shown; the answer is JSON with the page's errors and notes. 409 when the participation is not at that
    block (any more): the browser loads the page the server is at."""
    from flask import jsonify

    from app import blockload
    from app.panel import entry_web as panel_web

    survey = _survey(uid)
    response = _current_response(survey)
    if (request.content_length or 0) > blockload.MAX_BODY:
        return jsonify(error="large"), 413
    data = request.get_json(silent=True)
    if response is None or response.status != Response.ACTIVE or not isinstance(data, dict) or participate._too_late(survey) or (
            survey.status == Survey.DRAFT and not (response.enrolment_id and response.source == "test")):
        return jsonify(error="stale"), 409
    positions = blockload.run(survey, response, response.position)
    if not positions or str(data.get("start")) != str(positions[0]):
        return jsonify(error="stale"), 409
    if str(data.get("pos")) != runtime.page_token(response, response.position):
        # a page of another participation (a tab still open from the person before on this device) or of an older
        # version of the block, or a send without the token: never stored here; "gone" lets the tab drop it from
        # its queue (audit 2026-10-23, DS-01)
        return jsonify(error="stale", gone=True), 409
    # numbers as the page that was sent writes them ("1.000" typed in German is 1000), also when the language was
    # switched in another tab meanwhile; else as the page form does (audit 2026-10-23, DS-02)
    sent_lang = data.get("page_lang")
    if sent_lang not in survey.languages:
        sent_lang = response.language if response.language in survey.languages else participate_web._pick_language(survey, response)
    try:
        out = blockload.store(survey, response, positions, data, sent_lang, panel_web.values(survey))
    except ValueError:  # a form no page of ours sends (offline_answers.fields)
        db.session.rollback()
        return jsonify(error="invalid"), 400
    if out is None:
        db.session.rollback()
        return jsonify(error="stale"), 409
    db.session.commit()
    return jsonify(out)


def _finish_block(survey, response, lang, positions, meta, note_post, sent_lang):
    """The last page of a block loaded at once was sent, with the whole block (app/blockload.py): every page is
    checked once more, in order, as if each had been sent by itself (runtime.step), with the time the browser
    measured on it (decision 4a; cut to the server's clock where the sum is longer). The first page that is not
    complete stops it: the block is shown again on that page. Returns the result of the last step."""
    from datetime import timedelta

    from app import blockload, pagetime
    from app.panel import entry_web as panel_web

    now = utcnow()
    added, cut, total, server, measured = blockload.browser_times(response, positions, meta, now)
    timing = bool(getattr(survey, "page_timing", False))
    result, counted = None, []
    while response.status == Response.ACTIVE and response.position in positions:
        k = response.position
        page_meta = meta["pages"].get(k) or {}
        at = (now - timedelta(milliseconds=added.get(k, 0))).isoformat()
        data = dict(response.paradata or {})
        if timing:
            data["_shown"] = {"pos": k, "at": at}  # paradata.page_left adds the time of this visit
        block, items = runtime.page_at(survey, response, k)
        if block is not None and pagetime.page_times(response, block, items):
            # a minimum or maximum counts all the time on the page, also of an earlier visit (the block was left with
            # "Back" from the next block and is sent again): what was counted before plus this visit
            held = (now - timedelta(milliseconds=blockload.counted_ms(response, positions, k) + added.get(k, 0))).isoformat()
            before = data.get("_hold") or {}
            data["_hold"] = {"pos": k, "at": held, **({"more": before["more"]} if before.get("pos") == k and before.get("more") else {})}
        response.paradata = data
        result = runtime.step(survey, response, blockload.page_form(request.form, runtime.page_token(response, k), page_meta),
                              lang, "POST", params=panel_web.values(survey), ext_barrier=participate_web._returned(survey, response),
                              on_post=note_post if not counted else None, form_lang=sent_lang)
        counted.append(k)
        if not result.redirect or result.stale or response.position == k:
            break
    blockload.note_times(response, positions, measured, now, cut, total, server, counted, added)
    if response.status != Response.ACTIVE or response.position not in positions:
        blockload.leave(response)
    return result


def _block_page(survey, response, lang, result, positions, **page):
    """The block loaded at once: every page of it in one document (participant/_bpage.html), the one to show first
    visible (blockload.resume_at), the others for participant.js to switch to."""
    from jinja2.utils import Namespace
    from markupsafe import Markup

    from app import blockload
    from app.panel import entry_web as panel_web

    active = blockload.resume_at(response, positions)
    assets = Namespace(loaded_leaflet=False, loaded_geolocation=False, extra_scripts=[])
    contexts = []
    for k in positions:
        ctx = result.context if k == response.position else runtime.render_page(
            survey, response, k, lang, panel_web.values(survey), participate_web._returned(survey, response))
        if ctx:
            contexts.append((k, ctx))
    shown_at = [k for k, _ in contexts]
    if active not in shown_at:
        active = response.position if response.position in shown_at else shown_at[0]
    sections = [Markup(render_template("participant/_bpage.html", survey=survey, lang=lang, assets=assets, position=k,
                                       active=k == active, ai_bait=page.get("ai_bait"), **ctx))
                for k, ctx in contexts]
    shown = dict(next(ctx for k, ctx in contexts if k == active))
    # the token of the page the server is at (without JavaScript the block goes page by page, as always); the inputs
    # are kept in the tab under the name of the block
    shown.update(page_token=runtime.page_token(response, response.position), keep_key=runtime.keep_key(response, positions[0]))
    return render_template("participant/page.html", survey=survey, lang=lang, assets=assets, block_sections=sections,
                           block_first=positions[0], block_url=url_for("participate.block_page", uid=survey.public_key),
                           **page, **shown)


@bp.route("/<uid>/crowd/<int:item_id>", methods=["POST"])
def crowd(uid, item_id):
    """"Antwort festlegen" of a crowd on the page of its question (app/feedback_lock.py; audit 2026-10-11, N8/TN4):
    the answer sent is checked, stored and fixed, and only then the figures of the others come back as JSON. Before,
    they stood in the page already, and the server took a changed answer as long as the page was not sent."""
    from flask import jsonify

    from app import feedback_lock

    survey = _survey(uid)
    response = _current_response(survey)
    if response is None or response.status != Response.ACTIVE or participate._too_late(survey) or (
            survey.status == Survey.DRAFT and not (response.enrolment_id and response.source == "test")):
        return jsonify(error="page"), 409
    out = feedback_lock.fix_on_page(survey, response, request.form, item_id, participate_web._pick_language(survey, response))
    if out is None:
        db.session.rollback()
        return jsonify(error="page"), 409
    if "error" in out:
        db.session.rollback()
        return jsonify(out), 400
    participate.seen(response)
    db.session.commit()
    return jsonify(out)


@bp.route("/<uid>/chat/<int:item_id>", methods=["POST"])
def chat(uid, item_id):
    """One message of the element "KI-Chat" (app/ai_chat.py): the server asks the model of the survey and stores both
    messages; JSON back. Only for a participation under way, as "Antwort festlegen" above."""
    from flask import jsonify

    from app import ai_chat
    from app.models import Item

    survey = _survey(uid)
    response = _current_response(survey)
    if response is None or response.status != Response.ACTIVE or participate._too_late(survey) or (
            survey.status == Survey.DRAFT and not (response.enrolment_id and response.source == "test")):
        return jsonify(error="page"), 409
    item = db.session.get(Item, item_id)
    if item is None or item.type != "ai_chat" or item.block is None or item.block.survey_id != survey.id:
        return jsonify(error="page"), 404
    if not ai_chat.on_page(survey, response, item):  # only the chat of the page the person is on
        return jsonify(error="page"), 409
    lang = participate_web._pick_language(survey, response)
    from app import limits

    if not limits.allow_ai_chat(survey):
        return jsonify(error=ai_chat._texts(lang)["busy"]), 429
    body = request.get_json(silent=True) if request.is_json else None
    message = (body or {}).get("message") if isinstance(body, dict) else request.form.get("message")
    out, status = ai_chat.send(survey, response, item, message if isinstance(message, str) else "", lang)
    if status != 410:  # 410: the participation was deleted while the model answered, there is nothing to mark
        participate.seen(response)
    db.session.commit()
    return jsonify(out), status


@bp.route("/<uid>", methods=["GET", "POST"])
def page(uid):
    survey = _survey(uid)
    response = _current_response(survey)
    if response is not None:
        return _take_step(survey, response, uid)
    if session.get(participate._declined_key(survey)):
        # this browser declined before; nothing about that participation was stored
        return _declined_page(survey, participate_web._pick_language(survey))

    if survey.sampling is not None:
        # a diary study (app/diary/base.py): every participation comes from the app (an entry address, app/diary/api.py);
        # the plain link leads to the join page, never to the whole questionnaire (review 2026-10-11, B1)
        return redirect(url_for("diary_api.join_page", code=survey.code))

    lang = participate_web._pick_language(survey)
    pending = session.get(participate._pending_key(survey))
    if request.method == "GET" and pending and pending.get("lang") in survey.languages \
            and request.args.get("lang") not in survey.languages:
        lang = pending["lang"]  # picked on the first page with the language switch (below), or before
    stored = participate._stored_first_page(survey, pending) if request.method == "POST" and pending else None
    if stored is not None:
        # the first page was stored, but the answer never reached the browser (no signal, a gateway timeout):
        # it sends the page again with the cookie from before. The stored participation goes on
        return _resume_stored(survey, stored, uid)
    if request.method == "POST" and pending and pending.get("q") not in (None, survey.qversion) \
            and participate._accepting(survey):
        # the first page was shown from an earlier version of the questionnaire (changed and started again in
        # the meantime): its answers would be stored under the new one with another meaning (a 5 of five steps
        # read as 5 of seven). The current first page is shown instead, and says so
        session.pop(participate._pending_key(survey), None)
        session[participate._stale_key(survey)] = True
        return redirect(url_for("participate.page", uid=uid), code=303)
    if request.method == "POST" and pending and participate._accepting(survey) \
            and (request.form.get("set_lang") or request.form.get("nav") == "back"):
        # the language switch (or "Back") on a page that is not stored yet: nothing is stored or counted, there
        # is no consent yet. The page is shown again, in the language picked
        wanted = request.form.get("set_lang")
        if survey.language_choice and wanted in survey.languages:
            session[participate._pending_key(survey)] = {**pending, "lang": wanted}
        return redirect(url_for("participate.page", uid=uid))
    if request.method == "POST" and pending and participate._accepting(survey):
        return _store_first_page(survey, uid, lang, pending)
    return _open_link(survey, uid, lang, pending)


def _store_first_page(survey, uid, lang, pending):
    """Part of page(): the first "Next" or decline. Only now is the participation stored, with the layout shown
    before; then the step is taken as for any page sent."""
    from app import limits
    from app.panel import entry as panel

    if not limits.allow_start() or not limits.allow_survey_sender(survey):
        # too many new participations from one sender in a short time (a script); real groups stay below
        page = render_template("participant/end.html", survey=survey, lang=lang,
                               text=participate.end_text(survey, lang, "busy"), status="closed")
        return page, 429, {"Retry-After": str(current_app.config["START_WINDOW"])}
    if limits.survey_start_flood(survey):
        # very many starts from all senders together: nobody is turned away, the researchers are told (S5 of
        # the audit 2026-10-06; it used to lock real participants out together with the script)
        limits.note_cap(survey, "starts")
    if _marked(survey):  # took part in another tab since this page was opened
        session.pop(participate._pending_key(survey), None)
        return _used_page(survey, lang, "repeat")
    unsure = _without_consent(survey, lang, pending)
    if unsure is not None:
        # a first page with the consent sent without agreeing or declining: nothing is stored, not even the URL
        # parameters or the paradata, and a once-only ID is not taken; the page is shown again with its note
        # (security check 2026-12-13)
        return _take_step(survey, unsure, uid)
    response = participate.new_response(survey, pending.get("lang") or lang, pending, stored=True)
    # the page that was shown: not the first entry of the layout if that one did not apply to this person
    participate.store_first(response, participate.shown_position(response, pending))
    try:
        db.session.flush()
    except IntegrityError:
        # the same page sent twice at the same moment: the other request stored it (pid is unique)
        db.session.rollback()
        stored = participate._stored_first_page(survey, pending)
        if stored is None:
            raise
        return _resume_stored(survey, stored, uid)
    if panel.claim(survey, response):
        # a once-only ID that started elsewhere since the link was opened here. Claimed after the insert,
        # so of two first pages sent at the same moment only one stays.
        db.session.rollback()
        session.pop(participate._pending_key(survey), None)
        return _used_page(survey, lang)
    from app import survey_invites_web

    if not survey_invites_web.started(survey):
        # only invited people, each link once (BIZ-09): the link began a participation elsewhere meanwhile
        db.session.rollback()
        session.pop(participate._pending_key(survey), None)
        return _used_page(survey, lang)
    from app import balance

    balance.note(survey, response.layout)  # the next start in this process sees it at once
    shown_at = datetime.fromisoformat(pending["shown"])
    if getattr(survey, "page_timing", False):
        from app import paradata

        paradata.page_shown(response, response.position, shown_at)  # the page that was shown, from then
    from app import pagetime

    pages = response.layout.get("pages") or []
    if response.position < len(pages) and not runtime.is_marker(pages[response.position]):
        block, all_items = runtime.page_at(survey, response, response.position)
        if block is not None and pagetime.page_times(response, block, all_items):
            pagetime.shown(response, response.position, shown_at)  # the clock of a held or timed first page
    session.pop(participate._pending_key(survey), None)
    _prune_ended(survey)
    session[participate._session_key(survey)] = response.id
    session[participate._pid_key(survey)] = response.pid
    ended = participate_web._catch_up(survey, response, lang)
    if ended is not None:
        return ended
    return _take_step(survey, response, uid)


def _without_consent(survey, lang, pending):
    """Part of _store_first_page: the unsaved participation at the first page when that page holds the consent and
    the form neither agrees (with every confirmation) nor declines; else None."""
    if survey.consent_item is None:
        return None
    response = participate.new_response(survey, pending.get("lang") or lang, pending)
    position = participate.shown_position(response, pending)
    pages = response.layout.get("pages") or []
    if position >= len(pages) or runtime.is_marker(pages[position]):
        return None
    _, items = runtime.page_at(survey, response, position)
    for item in items:
        if item.type != "consent":
            continue
        try:
            item.kind.parse_answer(item, request.form, lang)
        except AnswerError:
            participate.set_position(response, position)
            return response
    return None


def _open_link(survey, uid, lang, pending):
    """Part of page(): the link opened without a stored participation. Turns away who may not start, or shows the
    first page from an unsaved participation."""
    from app.panel import entry as panel
    from app.panel import entry_web as panel_web

    values, problem = panel_web.capture(survey, request.args, entry=True)  # signed entry links (BIZ-05)
    from app import survey_invites_web

    if request.method == "GET":
        survey_invites_web.capture(survey, request.args)  # a personal link of an invitation mail
    declared = [p["name"] for p in panel.config(survey)["params"]]
    if panel_web.values(survey) and not any(name in request.args for name in declared):
        # the link again without its parameters ("Doch teilnehmen", a new participation at this device, the
        # language link of a page without JavaScript): the values this browser came with still hold
        values, problem = panel_web.capture(survey, panel_web.values(survey))
    if request.method == "POST":
        # a page was sent, but its participation is not in this browser (any more): open the survey afresh
        return redirect(url_for("participate.page", uid=uid))
    # New participants only while the survey runs; started responses may finish after closing
    if not participate._accepting(survey):
        # closed because the quotas let nobody in any more: the link for "quota full" if there is one
        full = survey.status == Survey.CLOSED and survey.close_reason == "quota" \
            and panel.config(survey)["redirects"].get("quotafull")
        away, forward = participate_web.leave(survey, "quotafull" if full else "closed", {**values, "lang": lang})
        if away:
            return away
        return render_template("participant/end.html", survey=survey, lang=lang,
                               text=participate.closed_text(survey, lang), status="closed", **forward), 200
    refused = survey_invites_web.refusal(survey)  # only invited people, each link once (BIZ-09)
    if problem or refused == "missing":
        return render_template("participant/end.html", survey=survey, lang=lang,
                               text=participate.end_text(survey, lang, "badlink"), status="closed"), 400
    if refused == "used":
        return _used_page(survey, lang, values=values)
    if panel.taken(survey, values):
        mine = panel.resumable(survey, values, pid=session.get(participate._pid_key(survey)))
        if mine is not None:
            # The signed browser session proves ownership; the public panel ID alone never does.
            panel_web.remember(survey, values)
            return _resume_stored(survey, mine, uid)
        # an ID that may take part only once and has a stored participation that ended: nothing new is
        # stored or counted; the first participation was reported to the panel already, this one goes to
        # the link "Duplikat" if there is one
        return _used_page(survey, lang, values=values)
    if _marked(survey):
        # the mark of an ended participation in this browser (setting "repeat_marker"): nothing new is
        # stored or counted; only the link "Duplikat", if there is one
        return _used_page(survey, lang, "repeat", values=values)
    from app import quotas

    full = quotas.full_at_entry(survey, values) if survey.quotas else None
    if full is not None and participate._release_due(survey) and quotas.release_expired(survey=survey):
        # places held by people who left long ago are given back first: they would turn this person away
        # until the next housekeeping (once a minute with traffic or by the cron job; audit 2026-10-05, T-37)
        db.session.commit()
        full = quotas.full_at_entry(survey, values)
    if full is not None:
        # a quota on URL parameters whose cell is full already: turned away before the first page;
        # nothing is stored or counted for this visit
        away, forward = participate_web.leave(survey, Response.QUOTAFULL, {**values, "pid": "", "lang": lang}, full,
                              {**{f"p:{k}": v for k, v in values.items()}, **quotas.door_view(survey, full, values)})
        if away:
            return away
        from app import flow

        case = flow.case_for(full, quotas.door_view(survey, full, values)) if full["t"] == "end" else full
        custom = ((case or {}).get("text") or {}).get(lang)
        return render_template("participant/end.html", survey=survey, lang=lang, status=Response.QUOTAFULL,
                               text=custom or participate.end_text(survey, lang, "quotafull"), **forward), 200
    panel_web.remember(survey, values)
    # Opening the link creates no participation (crawlers, link previews in messengers): the first page is
    # shown from an unsaved participation; its seed follows from the pid (browser_receipts.assignment), pid/times
    # are in the cookie, nothing is written to the database. The limit on new participations and the count per
    # network apply when one is stored (first submit), so crawlers neither use them up nor leave rows.
    now = utcnow().isoformat()
    if not pending or pending.get("q") != survey.qversion:
        pending = {"pid": new_pid(survey.code), "at": now, "shown": now,
                   "q": survey.qversion}
    elif participate._restart_due(pending):
        # the link opened again long after it was first opened (days later, from the same browser): the
        # participation starts now, and so does the clock of its first page. Seed, pid and the counts of
        # the draw stay: the same page as before (audit 2026-10-10, T-1)
        pending = {**pending, "at": now, "shown": now}
    else:
        # the same page again soon after (reloaded, back from the privacy page of the consent): start and
        # page clock stay at the first opening; moving the start made those who read the privacy notes look
        # faster than they were (audit 2026-10-12, T-1)
        pending = {**pending, "at": pending.get("at") or now, "shown": pending.get("shown") or now}
    pending = {**pending, "lang": lang}  # the language picked now (browser, ?lang=) also for the stored one
    response = participate.new_response(survey, lang, pending)  # notes the counts it was drawn from in `pending`
    session.permanent = True
    session[participate._pending_key(survey)] = pending
    _prune_waiting(survey)
    return _take_step(survey, response, uid)


def _post_notes(survey, response, active):
    """What runtime.step calls for the page that was sent (on_post)."""
    def note_post():
        """Paradata of the page that was sent: only for the current page (runtime.step calls this after checking
        the page token), so a page sent twice or from an older tab counts nothing twice. Only while the
        participation runs: an ended one (also on the pages of the separated section, which come after the end)
        stays as it is."""
        if not active:
            return
        if survey.paradata and not (response.paradata or {}).get("device") and request.form.get("_pd_vw"):
            from app import paradata

            response.paradata = {**(response.paradata or {}),
                                 **paradata.collect(request.headers.get("User-Agent", ""), request.form)}
        if request.form.get("_scheme") in ("light", "dark"):
            from app import theme

            if theme.is_auto(theme.of(survey)):  # the look follows the device: keep which one this person saw
                seen, now = (response.paradata or {}).get("_scheme"), request.form["_scheme"]
                if seen != now and seen != "mixed":
                    response.paradata = {**(response.paradata or {}), "_scheme": now if seen is None else "mixed"}
        if getattr(survey, "focus_paste", False):
            from app import paradata

            paradata.note_focus(response, request.form, getattr(survey, "focus_inputs", False))  # how often the page was left, how often text was pasted
        from app import quality

        quality.note_trap(response, request.form)  # the field people do not see: filled in by scripts only
        if getattr(survey, "ai_bait", False):
            quality.note_bait(survey, response, request.form)  # the code word of the note to AI systems came back

    return note_post


def _take_step(survey, response, uid):
    """Part of page(): the page sent (or asked for) of a participation, stored or not yet, and the answer to it."""
    from app.panel import entry_web as panel_web

    stale_note = session.pop(participate._stale_key(survey), None) if request.method == "GET" else None
    relayout_note = session.pop(participate._relayout_key(survey), None) if request.method == "GET" else None
    shown_in = response.language  # the language the page that was sent was shown in (before a switch)
    lang = participate_web._pick_language(survey, response)
    active = response.status == Response.ACTIVE  # an ended participation stays as it is, whoever opens its link again
    if active and response.id is not None and survey.status == Survey.DRAFT             and not (response.enrolment_id and response.source == "test"):  # a test person of a diary study answers the draft
        # the survey was opened for editing while this participation was under way: it waits and goes on once the
        # survey runs again, on the questionnaire as it is then. A page sent now keeps its valid answers while the
        # questionnaire is unchanged (A2); nothing else of this request is stored
        if request.method != "POST":
            db.session.rollback()
            return _halted_page(survey, lang)
        sent = request.form.get("page_lang")
        if sent not in survey.languages:
            sent = shown_in if shown_in in survey.languages else lang
        return _halted_page(survey, lang, kept=_keep_halted(survey, response, lang, sent))
    if active and response.id is not None and participate._too_late(survey):
        return _too_late_page(survey, lang)
    if lang != response.language and active:
        if response.id is not None:  # a stored participation changes its language: kept with where (audit 2026-10-12, T-5)
            from app import paradata

            paradata.note_language(response, lang)
        participate.set_language(response, lang)
    sent_lang = request.form.get("page_lang") if request.method == "POST" else None
    if sent_lang not in survey.languages:
        sent_lang = shown_in if shown_in in survey.languages else lang
    note_post = _post_notes(survey, response, active)
    g.participation = response  # for elements that store what they computed from the answers so far (score_band)
    from app import blockload

    block_meta = blockload.read_meta(request.form) if request.method == "POST" and active and response.id is not None else None
    block_run = blockload.run(survey, response, block_meta["start"]) if block_meta else None
    if block_run and (response.position not in block_run
                      or request.form.get("pos") != runtime.page_token(response, response.position)):
        block_run = None  # an older block or another tab: the page sent is handled as any other (stale)
    form = request.form
    if block_run:
        participate.set_position(response, block_run[0])  # the whole block came along: "Back", the language and the end start there
        # the page token then names that first page, or "Back" and the language switch after a page of the block
        # failed its check would be taken for a page sent twice (code review 2026-10-15, F2)
        form = form.copy()
        form["pos"] = runtime.page_token(response, block_run[0])
    if request.method == "POST" and active and response.id is not None and request.form.get("set_lang"):
        # the language link sends the whole form of a block loaded at once, mostly without "_block": what was typed on
        # the block's other pages is kept too, not only on the page the server is at (audit 2026-10-23, DS-04)
        lang_run = block_run or (blockload.run(survey, response, response.position)
                                 if request.form.get("pos") == runtime.page_token(response, response.position) else None)
        if lang_run:
            blockload.keep_for_language(survey, response, [k for k in lang_run if k != response.position], form,
                                        sent_lang, panel_web.values(survey))
    if block_run and request.form.get("nav", "next") == "next" and not request.form.get("set_lang"):
        result = _finish_block(survey, response, lang, block_run, block_meta, note_post, sent_lang)
    else:
        result = runtime.step(survey, response, form, lang, request.method, params=panel_web.values(survey),
                              ext_barrier=participate_web._returned(survey, response), on_post=note_post, form_lang=sent_lang)
    if response.id is None:
        # not stored yet (the link was just opened): a first entry that does not apply to this person (a condition
        # on a URL parameter above the first page) moved the participation on. A redirect would start from the
        # same unsaved state again, so the step is taken here, up to the page to show or to an end
        for _ in range(len(response.layout["pages"])):
            if not result.redirect or response.status != Response.ACTIVE:
                break
            result = runtime.step(survey, response, request.form, lang, "GET", params=panel_web.values(survey))
        if response.status == Response.ACTIVE:
            session[participate._pending_key(survey)] = {**session[participate._pending_key(survey)], "pos": response.position}
        else:
            return participate_web._end_page(survey, response, lang)  # ended before the first page: nothing is stored or counted
    if response.status == Response.DECLINED:
        return _drop_declined(survey, response, lang)
    return _answer_step(survey, response, uid, lang, result, stale_note, relayout_note)


def _drop_declined(survey, response, lang):
    """Part of page(): declined participations are not stored at all: delete the response, keep only a count."""
    from app import quotas

    quotas.release(response)  # a place reserved at a quota calculation is free again
    if response.id is not None:
        from app import participant_erase

        participant_erase.prove("declined")  # the function deletes declined participations only
    participate.drop(response)
    from app import balance

    balance.unnote(survey, response.layout)  # its assignment no longer counts (taken away, not all read again)
    participate.count_decline(survey, 1)
    session.pop(participate._session_key(survey), None)
    session.pop(participate._pid_key(survey), None)
    from app import browser_receipts

    session[participate._declined_key(survey)] = browser_receipts.decline(survey)
    _prune_waiting(survey)
    db.session.commit()
    return _declined_page(survey, lang)


def _answer_step(survey, response, uid, lang, result, stale_note, relayout_note):
    """Part of page(): ends the transaction of the step taken and answers with the page, an end or a redirect."""
    from app import blockload

    relaid = getattr(response, "relaid", False) and response.id is not None
    from app import webservice

    if result.redirect and _direct(response) and not webservice.queued(response):
        # the page sent by participant.js (field "_direct"): the page the participation is on now comes in the answer
        # to this POST, without the redirect and the second request (block-load concept 2026-10-15, stage c). The
        # page itself turns its history entry into a GET (participant.js), so reloading never sends the form again.
        # Committed keeping what is loaded, as for a page shown again after an error (N-3 of the audit 2026-10-09)
        participate._commit_keeping_loaded()
        stale_note = stale_note or (result.stale and not relaid)
        relayout_note = relayout_note or relaid
        result = participate_web._walk_to_page(survey, response, lang)
        if result is None or (result.finished and _needs_split(survey, response)):
            # still on the way (it should not be), or the separated section, which reads the form of its own pages:
            # the redirect as without the script, with its notes
            if relayout_note:
                session[participate._relayout_key(survey)] = True
            elif stale_note:
                session[participate._stale_key(survey)] = True
            db.session.commit()
            return redirect(url_for("participate.page", uid=uid), code=303)
        relaid = False
    elif relaid:
        # a new layout for the changed questionnaire: back to the first page, which says so (also after a redirect)
        session[participate._relayout_key(survey)] = True
    elif result.stale and response.id is not None:
        session[participate._stale_key(survey)] = True  # the current page says that the one sent was dropped
    block_show = None
    if not (result.external or result.redirect or result.finished) and response.id is not None:
        block_show = blockload.run(survey, response, response.position)
        if block_show:
            blockload.shown(response, block_show, utcnow())  # the server's clock for the block (decision 4a)
    if result.external or result.redirect or result.finished:
        db.session.commit()
    else:
        # the page is rendered from what this request has loaded and written: kept over the commit. Expired, every
        # block and item of the questionnaire was read again after it (voice.used, geolocation.used, the items of
        # the page), one query per block or item (N-3 of the audit 2026-10-09)
        participate._commit_keeping_loaded()
    if _direct(response):
        # whatever this POST answers with (the next page, the same page with its notes, an end): its history entry
        # becomes a GET (base.html data-replace, participant.js), so a reload asks for the current page
        g.direct_page = True
    if result.external:
        return _external_page(survey, response, lang, result.external)
    if result.redirect:
        return redirect(url_for("participate.page", uid=uid))
    if result.finished:
        needs_split = _needs_split(survey, response)
        if needs_split and survey.status == Survey.DRAFT:  # its separated section waits as the main part would
            return _halted_page(survey, lang)
        if needs_split:  # the participation has ended, whatever becomes of the separated section
            return participate._mark(survey, response, _run_split(survey, response, lang))
        return participate_web._end_page(survey, response, lang)
    from app.items import geolocation, voice

    if voice.used(survey):
        voice.allow_microphone()
    if geolocation.used(survey) or any(i.type == "map_marker" for b in survey.blocks for i in b.items):
        geolocation.allow()  # the page may ask the browser for the position (on a tap only; the map: "Meine Position")
    from app.diary import base as diary
    from app.ui_i18n import tr

    if relaid or relayout_note:
        session.pop(participate._relayout_key(survey), None)
        note = participate._relayout_note(lang)
    else:
        note = tr(lang, *participate.STALE_NOTE) if stale_note else None
    # a crowd that fixes the answer to a question on the same page gets its figures only from crowd() below, once the
    # answer is fixed there (app/feedback_lock.py); a participation not stored yet (its first page) cannot fix one
    crowd_url = url_for("participate.crowd", uid=uid, item_id=0)[:-1] if response.id is not None else None
    in_app = getattr(response, "enrolment_id", None) is not None
    # "Meine Angaben löschen" at the foot from the first stored page on (Ralf 2026-11-12): the deletion page shows the
    # code then, so stopping and closing the browser still leaves a way to delete (not in the diary app: one code per
    # person on the end of its entry part)
    erase_link = (url_for("participate.erase", uid=uid, lang=lang, back=request.full_path)
                  if getattr(survey, "erase_code", False) and response.id is not None and not response.is_preview
                  and response.pid and not in_app else None)
    page = dict(stale_note=note, crowd_url=crowd_url, in_app=in_app, erase_link=erase_link,
                short_entry=diary.short_entry(response),
                ai_bait=__import__("app.quality", fromlist=["bait"]).bait(survey) if getattr(survey, "ai_bait", False) else None)
    if block_show:
        return _block_page(survey, response, lang, result, block_show, **page)
    return render_template("participant/page.html", survey=survey, lang=lang, **page, **result.context)
