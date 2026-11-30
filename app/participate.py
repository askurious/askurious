"""Participant runtime at /s/<uid>.

Anonymous by design: the only thing stored in the browser is a signed session cookie with
the response id (technically necessary to continue a started questionnaire). No IP address,
no user agent, no fingerprinting. The page logic is runtime.step, shared with the preview.
"""
import re
from datetime import datetime, timedelta

from flask import abort, current_app, make_response, redirect, render_template, request, session, url_for
from sqlalchemy.exc import OperationalError, ProgrammingError
from werkzeug.exceptions import RequestEntityTooLarge

from app import runtime
from app.extensions import db
from app.models import Response, Survey, utcnow

DEFAULT_END_TEXTS = {
    "de": {
        "thanks": "**Vielen Dank für Ihre Teilnahme!**\nIhre Antworten wurden gespeichert. Sie können dieses Fenster jetzt schließen.",
        "declined": "**Schade, dass Sie nicht teilnehmen möchten.**\nEs wurden keine Antworten gespeichert. Sie können dieses Fenster jetzt schließen.",
        "closed": "**Diese Befragung ist derzeit nicht geöffnet.**\nVielen Dank für Ihr Interesse.",
        "ended": "**Diese Befragung ist beendet.**\nEine Teilnahme ist nicht mehr möglich. Vielen Dank für Ihr Interesse.",
        "again": "Doch teilnehmen",
        "next_person": "Neue Teilnahme an diesem Gerät",
        "screenout": "**Vielen Dank für Ihr Interesse!**\nDiese Befragung richtet sich leider an eine andere Zielgruppe. "
                     "Sie können dieses Fenster jetzt schließen.",
        "quotafull": "**Vielen Dank für Ihr Interesse!**\nFür Ihre Gruppe haben wir bereits genügend Teilnahmen. "
                     "Sie können dieses Fenster jetzt schließen.",
        "excluded": "**Vielen Dank für Ihre Teilnahme.**\nDie Befragung endet für Sie an dieser Stelle. "
                    "Sie können dieses Fenster jetzt schließen.",
        "badlink": "**Dieser Link ist unvollständig.**\nBitte öffnen Sie die Befragung über den Link, den Sie erhalten haben.",
        "used": "**Mit diesem Link wurde bereits teilgenommen.**\nEine weitere Teilnahme ist nicht möglich. "
                "Vielen Dank für Ihr Interesse.",
        "repeat": "**In diesem Browser wurde bereits teilgenommen.**\nEine weitere Teilnahme ist nicht möglich. "
                  "Vielen Dank für Ihr Interesse.",
        "busy": "**Gerade starten sehr viele Teilnahmen.**\nBitte versuchen Sie es in ein paar Minuten noch einmal.",
    },
    "en": {
        "thanks": "**Thank you for taking part!**\nYour answers have been saved. You can close this window now.",
        "declined": "**We are sorry you do not want to take part.**\nNo answers were stored. You can close this window now.",
        "closed": "**This survey is currently not open.**\nThank you for your interest.",
        "ended": "**This survey has ended.**\nIt is no longer possible to take part. Thank you for your interest.",
        "again": "Take part after all",
        "next_person": "New participation on this device",
        "screenout": "**Thank you for your interest!**\nUnfortunately, this survey is aimed at a different group. "
                     "You can close this window now.",
        "quotafull": "**Thank you for your interest!**\nWe already have enough participants from your group. "
                     "You can close this window now.",
        "excluded": "**Thank you for taking part.**\nThe survey ends here for you. You can close this window now.",
        "badlink": "**This link is incomplete.**\nPlease open the survey with the link you received.",
        "used": "**This link has already been used to take part.**\nIt is not possible to take part again. "
                "Thank you for your interest.",
        "repeat": "**This browser has already been used to take part.**\nIt is not possible to take part again. "
                  "Thank you for your interest.",
        "busy": "**Very many participations are starting right now.**\nPlease try again in a few minutes.",
    },
}


def end_text(survey, lang, key):
    custom = ((survey.end_texts or {}).get(lang) or {}).get(key)
    if custom:
        return custom
    from app.ui_i18n import tr

    return tr(lang, DEFAULT_END_TEXTS["de"][key], DEFAULT_END_TEXTS["en"][key])


def closed_text(survey, lang):
    """What someone sees who opens the link of a survey that takes no new participants: the researchers' own
    text if there is one; else "currently not open" for a draft or a pause and "has ended" once it is closed."""
    if survey.start_at is not None and survey.status != Survey.RUNNING:
        # its data collection goes on at a planned moment (lifecycle.plan_start): that moment, before any own text
        from app.timeutil import to_local
        from app.ui_i18n import date_text, tr

        at = to_local(survey.start_at)
        resumes = tr(lang, "Diese Befragung wird am {date} um {time} Uhr fortgesetzt.", "This survey resumes on {date} at {time}.",
                     date=date_text(at.date(), lang), time=at.strftime("%H:%M"))
        return f"**{resumes}**\n" + tr(lang, "Vielen Dank für Ihr Interesse.", "Thank you for your interest.")
    custom = ((survey.end_texts or {}).get(lang) or {}).get("closed")
    over = (survey.status == Survey.CLOSED and survey.close_reason != "paused") or _past_field_end(survey)
    return custom or end_text(survey, lang, "ended" if over else "closed")


def end_node(survey, response):
    """The end in the flow where this participation stopped (screen-out, quota full, exclusion), or None: an end, or a
    "Quotenprüfung" that was full, in a survey started with one (its text and link are those of an end "Quote voll")."""
    if response.status not in Response.ENDED_EARLY or not response.layout:
        return None
    from app import flow

    pages = response.layout.get("pages") or []
    position = response.position or 0
    spec = pages[position] if 0 <= position < len(pages) else {}
    nid = spec.get("end") or spec.get("quota")
    node, _ = flow.find(flow.tree(survey), nid) if nid else (None, None)
    if node is not None and node["t"] == "quota" and response.status != Response.QUOTAFULL:
        return None  # nobody's cell at a "Quotenprüfung": a plain screen-out with the standard text and link
    return node


def finished_text(survey, response, lang, with_code=False):
    """Text for the end of a response: thanks, declined, or the end in the flow (its own text, else the
    standard text of its kind: screen-out or quota full). `with_code`: the page shows a deletion code below the text;
    the standard thanks then do not say yet that the window can be closed, the line under the code does (X45)."""
    from app.diary import base as diary

    if response.status == Response.COMPLETED and diary.short_entry(response):  # a short survey of a diary study
        from app.ui_i18n import tr

        return tr(lang, "**Danke!**\nIhr Eintrag ist gespeichert.", "**Thank you!**\nYour entry has been saved.")
    if response.status == Response.COMPLETED and diary.entry_survey(response):  # the study only begins now
        from app.ui_i18n import tr

        if (survey.sampling or {}).get("start") != "next_day":  # the default: at once (diary.defaults)
            return tr(lang, "**Danke, die Eingangsbefragung ist geschafft!**\nDie Kurzbefragungen kommen ab heute in der App.",
                      "**Thank you, the entry survey is done!**\nThe short surveys come in the app from today.")
        return tr(lang, "**Danke, die Eingangsbefragung ist geschafft!**\nDie Kurzbefragungen kommen ab morgen in der App.",
                  "**Thank you, the entry survey is done!**\nThe short surveys come in the app from tomorrow.")
    if with_code and response.status not in (Response.DECLINED, *Response.ENDED_EARLY) \
            and not ((survey.end_texts or {}).get(lang) or {}).get("thanks"):
        from app.ui_i18n import tr

        return tr(lang, "**Vielen Dank für Ihre Teilnahme!**\nIhre Antworten wurden gespeichert.",
                  "**Thank you for taking part!**\nYour answers have been saved.")
    if response.status == Response.DECLINED:
        return end_text(survey, lang, "declined")
    if response.status in Response.ENDED_EARLY:
        from app import flow, quotas

        node = end_node(survey, response) or {}
        if node.get("t") == "end":  # the text of the trigger that ended the participation
            node = flow.case_for(node, quotas.view(survey, response)) or {}
        custom = (node.get("text") or {}).get(lang)
        return custom or end_text(survey, lang, response.status)
    return end_text(survey, lang, "thanks")


def leave(survey, outcome, values, node=None, view=None):
    """(redirect response or None, what the end page needs to offer the completion link). The link is the one
    the admins of the survey stored (panel.target); "now" redirects at once, otherwise the end page shows its
    text first, with a button, and with "auto" moves on by itself. view: what link rules may test; without
    it, the URL parameters among the values."""
    from app.panel import entry as panel

    if view is None:
        view = {f"p:{k}": v for k, v in values.items()}
    url, mode = panel.target(survey, outcome, values, node, view)
    if url and mode == "now":
        return redirect(url), {}
    return None, {"forward": url, "forward_after": panel.AUTO_SECONDS if url and mode == "auto" else None}


def _commit_keeping_loaded():
    """Commit without expiring what the session has loaded (Session.expire_on_commit for this one commit)."""
    sess = db.session()
    keep = sess.expire_on_commit
    sess.expire_on_commit = False
    try:
        sess.commit()
    finally:
        sess.expire_on_commit = keep


START_TRY_SECONDS = 60  # per process and survey: how often a participant's request may try a planned start
_start_tried = {}  # survey id -> time.monotonic() of the last try in this process


def _start_if_due(survey):
    """The planned start has come, and the housekeeping (at most once a minute) has not run yet: it runs now for this
    one survey, so that whoever opens the link at 8:00 sharp does not read "begins at 8:00". At most once in
    START_TRY_SECONDS per process and survey: a start that fails is not tried again in every participant's request;
    the housekeeping tries again (audit 2026-10-10, T3). A busy database leaves it to the next round."""
    import time

    from sqlalchemy.orm.exc import StaleDataError

    from app import lifecycle

    survey_id = survey.id
    now = time.monotonic()
    if now - _start_tried.get(survey_id, -START_TRY_SECONDS) < START_TRY_SECONDS:
        return survey
    if len(_start_tried) > 1000:  # only recent tries matter
        _start_tried.clear()
    _start_tried[survey_id] = now
    try:
        lifecycle.start_due_surveys(survey_id=survey_id)
    except (OperationalError, StaleDataError) as e:
        db.session.rollback()
        current_app.logger.warning("Planned start put off: %s", str(e).splitlines()[0])
    except ProgrammingError as e:
        if getattr(getattr(e, "orig", None), "sqlstate", None) != "42501":
            raise
        # the participants' own database role may not start a survey (start_at, start_plan, data_pool, ...: app/
        # participant_grants.py): the housekeeping starts it at its next round
        db.session.rollback()
        current_app.logger.info("Planned start of survey %s left to the housekeeping (participants' role)", survey_id)
    return db.session.get(Survey, survey_id) or survey


RELEASE_TRY_SECONDS = 30  # per process and survey: how often turning someone away at the door gives back places
_release_tried = {}  # survey id -> time.monotonic() of the last try in this process


def _release_due(survey):
    """Whether a visit turned away at the door may first give back the places of people who left long ago
    (quotas.release_expired). At most once in RELEASE_TRY_SECONDS per process and survey: a full cell with a panel
    or a crawler behind it would otherwise read all running participations of the survey on every visit; the
    housekeeping does the same once a minute anyway (code review 2026-10-15, F3)."""
    import time

    now = time.monotonic()
    if now - _release_tried.get(survey.id, -RELEASE_TRY_SECONDS) < RELEASE_TRY_SECONDS:
        return False
    if len(_release_tried) > 1000:  # only recent tries matter
        _release_tried.clear()
    _release_tried[survey.id] = now
    return True


PRETEST_KEY = "pv-drafts"  # surveys whose pretest link this browser opened (app/editor/share.py preview_share.run)


# What people see instead of a bare error page (errors below). "retry" opens the survey link again.
ERROR_TEXTS = {
    "de": {
        "session": ("Ihre Sitzung konnte nicht fortgesetzt werden.",
                    "Das passiert, wenn die Seite sehr lange geöffnet war oder wenn Ihr Browser Cookies blockiert. "
                    "Die Befragung braucht ein technisch notwendiges Cookie, das nur Ihren Fortschritt festhält. "
                    "Bitte erlauben Sie Cookies für diese Seite und laden Sie die Befragung neu.",
                    # what happened to the answers, so nobody thinks all is lost (UI/UX audit 2026-10-16, 106)
                    "Ihre bisherigen Antworten sind gespeichert. Diese Teilnahme lässt sich leider nicht weiterführen; "
                    "„Befragung neu laden“ beginnt von vorn."),
        "missing": ("Diese Befragung wurde nicht gefunden.",
                    "Bitte prüfen Sie den Link, den Sie erhalten haben."),
        "busy": ("Der Server ist gerade stark ausgelastet.",
                 "Ihre Angaben auf der letzten Seite konnten noch nicht gespeichert werden; alles davor ist gespeichert. "
                 "Bitte senden Sie die Seite gleich noch einmal. Ihr Browser fragt dabei nach, ob die Angaben erneut "
                 "gesendet werden sollen: bitte bestätigen."),
        "toolarge": ("Diese Seite konnte nicht angenommen werden.",
                     "Es wurde mehr gesendet, als eine Seite der Befragung enthalten kann. Bitte laden Sie die Befragung "
                     "neu; Ihre bisherigen Antworten sind gespeichert."),
        "codes": ("Zu viele unbekannte Links.",
                  "Von Ihrer Verbindung wurden in kurzer Zeit viele Links geöffnet, die zu keiner Befragung führen. Bitte "
                  "versuchen Sie es in einigen Minuten noch einmal."),
        "draft": ("Diese Befragung ist derzeit nicht geöffnet.", "Vielen Dank für Ihr Interesse."),
        "retry": "Befragung neu laden",
        "resend": "Seite erneut senden",
    },
    "en": {
        "session": ("Your session could not be continued.",
                    "This happens when the page was open for a very long time or when your browser blocks cookies. "
                    "The survey needs one technically necessary cookie that only keeps track of your progress. "
                    "Please allow cookies for this page and reload the survey.",
                    "Your answers so far are saved. Unfortunately, this participation cannot be continued; “Reload the "
                    "survey” starts again from the beginning."),
        "missing": ("This survey was not found.",
                    "Please check the link you received."),
        "busy": ("The server is very busy right now.",
                 "Your answers on the last page could not be saved yet; everything before is saved. Please send the "
                 "page again in a moment. Your browser will ask whether to send the answers again: please confirm."),
        "toolarge": ("This page could not be accepted.",
                     "More was sent than a page of the survey can hold. Please reload the survey; your answers so far "
                     "are saved."),
        "codes": ("Too many unknown links.",
                  "Many links that lead to no survey were opened from your connection in a short time. Please try "
                  "again in a few minutes."),
        "draft": ("This survey is currently not open.", "Thank you for your interest."),
        "retry": "Reload the survey",
        "resend": "Send the page again",
    },
}


def _error_page(kind, status):
    """A participant-styled page for errors that would otherwise show the web server's bare text."""
    from app import links

    uid = (request.view_args or {}).get("uid")
    # nothing of the survey on the page for an unknown code, too many of them or a draft (S19)
    survey = links.resolve(uid) if uid and kind not in ("missing", "codes", "draft") else None
    from app.surveys import LANGUAGE_NAMES
    from app.ui_i18n import tr

    if survey is not None:
        lang = _pick_language(survey)
    else:
        lang = request.accept_languages.best_match(list(LANGUAGE_NAMES)) or "de"
    texts = {k: (tuple(tr(lang, d, e) for d, e in zip(v, ERROR_TEXTS["en"][k])) if isinstance(v, tuple)
                 else tr(lang, v, ERROR_TEXTS["en"][k])) for k, v in ERROR_TEXTS["de"].items()}
    retry = url_for("participate.page", uid=uid) if survey is not None else None
    # a page that was sent and not stored: the button sends it again (reloading repeats the request with its
    # form); without JavaScript the browser's own reload does the same
    resend = texts["resend"] if kind == "busy" and request.method == "POST" else None
    return render_template("participant/error.html", survey=survey, lang=lang, heading=texts[kind][0],
                           text=" ".join(texts[kind][1:]), retry=retry, retry_label=texts["retry"], resend=resend), status


def _sent_twice(e):
    """Another request of the same participation stored its page while this one was at work (a page sent twice):
    nothing of this one is kept, also no quota place it took, and the browser gets the page the participation
    is on now. For the whole app (create_app): also the preview and the live pages of the phones (a double tap).
    The address keeps its query (the token of a return link); a request of a script to an address that only takes
    POST (the phones of a live vote) learns it as JSON, and the phone asks for its state again."""
    db.session.rollback()
    rule = request.url_rule
    if request.method != "GET" and rule is not None and "GET" not in (rule.methods or ()):
        from flask import jsonify

        return jsonify(ok=False, error="stale"), 409
    return redirect(request.url, code=303)


# what keeps its line breaks and indentation: text fields, preformatted text and the passage of a highlighting task
# (white-space: pre-wrap, participant.css .p-hl-text)
_KEEP_SPACE = None


def trim_html(html):
    """The page without the indentation of its templates: every run of white space that holds a line break becomes
    one line break. A browser shows the page the same (white space between and inside elements collapses to one
    space), except inside the parts in _KEEP_SPACE, which stay as they are. About a sixth less to load (block-load
    concept 2026-10-15, stage c); the pages are not compressed (no gzip for pages: BREACH, nginx)."""
    import re

    global _KEEP_SPACE
    if _KEEP_SPACE is None:
        _KEEP_SPACE = re.compile(r'(<textarea\b.*?</textarea>|<pre\b.*?</pre>|<p class="p-hl-text".*?</p>)', re.S | re.I)
    parts = _KEEP_SPACE.split(html)
    for n in range(0, len(parts), 2):  # the parts between the kept ones
        parts[n] = re.sub(r"[ \t]*\n\s*", "\n", parts[n])
    return "".join(parts)


def _pick_language(survey, response=None):
    # ?lang= from a link (set by the researchers, also without language_choice); "set_lang" when the switch on a page sends the page along (keeps what was typed)
    # Without language_choice the link decides the language a participation starts in: once it is stored, its
    # language stays (?lang= typed into the address would switch it in the middle)
    stored = response is not None and response.id is not None
    wanted = request.args.get("lang") if survey.language_choice or not stored else None
    if not wanted and survey.language_choice:  # without the choice there is no switch, and the form is not heeded
        try:
            wanted = request.form.get("set_lang")
        except RequestEntityTooLarge:  # the page that says so (_too_large) picks its language without the form
            wanted = None
    if wanted in survey.languages:
        return wanted
    if response is not None and response.language in survey.languages:
        return response.language
    return browser_language(survey)


def browser_language(survey):
    """The survey language the browser prefers. Its settings know German, not the address: German means "Sie"
    if the survey has it, else "du"."""
    langs = survey.languages
    offered = [l for l in langs if l != "de-du"] + (["de"] if "de-du" in langs and "de" not in langs else [])
    best = request.accept_languages.best_match(offered)
    if best == "de" and "de" not in langs:
        best = "de-du"
    return best or survey.default_language


def _session_key(survey):
    return f"r{survey.id}"


def _declined_key(survey):
    return f"d{survey.id}"


def _pending_key(survey):
    return f"n{survey.id}"


def _pid_key(survey):
    return f"rp{survey.id}"


def _returned_key(survey):
    return f"xr{survey.id}"


def _stale_key(survey):
    return f"st{survey.id}"


def _relayout_key(survey):
    return f"rl{survey.id}"


STALE_NOTE = ("Diese Seite war schon abgeschickt; Sie sind jetzt hier.", "This page had already been sent; you are now here.")


def _relayout_note(lang):
    """The questionnaire was changed since this participation began (a new layout, runtime.ensure_layout): it starts
    again from the first page, and the page says why."""
    from app.ui_i18n import tr

    return tr(lang, "Diese Befragung wurde inzwischen geändert. Sie beginnen deshalb wieder auf der ersten Seite; "
                    "Ihre bisherigen Antworten sind, soweit die Fragen noch vorkommen, schon eingetragen.",
              "This survey has been changed in the meantime, so you are starting again from the first page; your "
              "previous answers are already filled in where the questions are still there.")


def _returned(survey, response):
    """The external sections this browser came back from through a return link without having left from them (the
    web app opened in another browser, or someone else opened the link): this browser holds the participation from
    there on only. "Back" stops at them, and the privacy page offers neither "delete here" nor the deletion code
    (runtime.previous_index, privacy, erase). Empty for the browser that took part from the start."""
    kept = session.get(_returned_key(survey))
    if response is None or not isinstance(kept, dict) or kept.get("pid") != response.pid:
        return ()
    return tuple(n for n in kept.get("nodes") or [] if isinstance(n, str))


def _new_response(survey, lang, pending, stored=False):
    """A participation built from the pending values in the session; the same seed and the same counts of
    balanced assignment give the same layout on the first page (GET, not stored) and when it is stored on the
    first submit (POST). The counts of the first draw are added to `pending` ("bal"): others who start in between
    must not change the condition this person was shown."""
    import random

    from app import balance
    from app.panel import entry as panel

    # column defaults only apply on insert, so an unsaved participation needs them set explicitly
    response = Response(survey_id=survey.id, language=lang, answers={}, qversion=survey.qversion,
                        params=panel.stored_values(survey, panel.values(survey)) or None, pid=pending["pid"],
                        started_at=datetime.fromisoformat(pending["at"]), status=Response.ACTIVE, position=0,
                        source="real", is_preview=False)
    from app import browser_receipts

    # stored=True on the first submit: only then is the start counted for its network (audit 2026-10-15, T02-NEU-1)
    # a seed in the cookie (participations opened before #985) stays there until the first submit uses it
    assigned = browser_receipts.assignment(survey, pending["pid"], pending.get("seed"), count=stored)
    response.paradata = {"_assignment_network_starts": assigned["earlier"]}
    with balance.frozen(survey, pending.get("bal")) as table:
        runtime.ensure_layout(survey, response, random.Random(assigned["seed"]))
    if pending.get("bal") is None:
        pending["bal"] = balance.keep(table, response.layout, survey)
    return response


RESTART_SECONDS = 3600  # the unsaved first page opened again after this long: the participation begins anew


def _restart_due(pending):
    """Was the unsaved first page first opened more than RESTART_SECONDS ago (decision 4 of the audit 2026-10-12)?
    A start that cannot be read counts as due."""
    try:
        first = datetime.fromisoformat(pending.get("at") or "")
    except (TypeError, ValueError):
        return True
    return (utcnow() - first).total_seconds() > RESTART_SECONDS


def _shown_position(response, pending):
    """The position of the page the unsaved participation showed (kept in the session), if the layout has it."""
    position = pending.get("pos")
    pages = (response.layout or {}).get("pages") or []
    return position if isinstance(position, int) and 0 <= position < len(pages) else 0


def _past_field_end(survey):
    """The field time is over, though the survey is not closed yet (closing runs at most once a minute)."""
    return survey.status == Survey.RUNNING and survey.field_end is not None and survey.field_end <= utcnow()


def _accepting(survey):
    """New participations may start."""
    return survey.status == Survey.RUNNING and not _past_field_end(survey)


def _too_late(survey):
    """A participation begun before the survey stopped taking new ones may no longer go on: the survey is archived,
    or it closed (field end, "Beenden", a pause) more than CLOSE_GRACE_HOURS ago. Within that time people who started
    shortly before the end still finish; later, finishing would change data that were exported and analysed already,
    and a script could prepare many participations before the end and complete them weeks later (audit 2026-10-18,
    BIZ-04). Such a participation stays "begonnen" and shows the page "Befragung beendet"; opened again (a survey
    reopened), it goes on."""
    if survey.status == Survey.DRAFT:
        return False  # opened for editing: the participation waits (_halted_page)
    if survey.archived:
        return True
    if _accepting(survey):
        return False
    hours = current_app.config.get("CLOSE_GRACE_HOURS", 24)
    since = survey.closed_at if survey.status == Survey.CLOSED else survey.field_end
    if hours is None or hours < 0 or since is None:
        return False
    return utcnow() - since > timedelta(hours=hours)


def _stored_first_page(survey, pending):
    """The participation the pending values of this browser were stored as already, or None."""
    pid = (pending or {}).get("pid")
    if not pid:
        return None
    return db.session.scalar(db.select(Response).filter_by(survey_id=survey.id, pid=pid, is_preview=False))


KEEP_ENDED = 10  # ended participations of other surveys whose keys a browser keeps (their link shows the end again)


MARKER_DAYS = 180  # how long a browser stays marked after a participation ended (setting "repeat_marker")
ACCESSIBILITY_STATEMENT = (2026, 10, 7)  # the day the accessibility statement was last reviewed (participant/accessibility.html)


def _marker_name(survey):
    return f"qdone_{survey.code}"


def _marker_on(survey):
    """The survey marks browsers that took part. Not on shared devices ("Mehrere Teilnahmen je Gerät")."""
    from app.panel import entry as panel

    return bool(getattr(survey, "repeat_marker", False)) and not panel.multi(survey)


def _mark(survey, response, page):
    """The page with the cookie that marks this browser, once a stored participation has ended. The cookie says
    only "took part": no identifier, nothing of the answers. A session cookie lasts 7 days, this one MARKER_DAYS."""
    if response.id is not None and not response.is_preview and response.status != Response.ACTIVE:
        from app import survey_invites

        survey_invites.ended(survey)  # the entry of an invitation list: "teilgenommen", no more reminders
    if response.id is None or response.is_preview or response.status == Response.ACTIVE or not _marker_on(survey):
        return page
    page = make_response(page)
    page.set_cookie(_marker_name(survey), "1", max_age=MARKER_DAYS * 86400, httponly=True, samesite="Lax",
                    secure=current_app.config["SESSION_COOKIE_SECURE"], path=url_for("participate.page", uid=""))
    return page


def _end_page(survey, response, lang):
    return _mark(survey, response, _end_page_of(survey, response, lang))


def _end_page_of(survey, response, lang):
    from app.panel import entry as panel

    from app.runtime import builtin_variables, load_answers

    from app import quotas

    params = panel.values(survey)
    away, forward = leave(survey, response.status,
                          {**params, **builtin_variables(response, survey), **panel.extra_values(survey, response)},
                          end_node(survey, response),
                          # what a rule of the links may test: the answers (by question id), the URL parameters, the quotas
                          {**load_answers(response), **{f"p:{k}": v for k, v in params.items()}, **quotas.view(survey, response)})
    if away:
        return away
    # shared devices (setting "Mehrere Teilnahmen je Gerät"): the next person starts from here
    again = end_text(survey, lang, "next_person") if panel.multi(survey) and survey.status == Survey.RUNNING else None
    from app import boards, erasure

    code = erasure.code_for(survey, response) if _recent_erase(response) else None
    return render_template("participant/end.html", survey=survey, lang=lang,
                           text=finished_text(survey, response, lang, bool(code)), status=response.status, again=again,
                           erase_code=code, erase_until=None if code else _erase_until(response, lang),
                           in_app=getattr(response, "enrolment_id", None) is not None,
                           boards=boards.end_links(survey, lang) if response.status == Response.COMPLETED else [], **forward)


def _erase_until(response, lang):
    """Without a deletion code the end page still names the right the consent promised: until when this browser
    can delete the answers on the privacy page (its session, PERMANENT_SESSION_LIFETIME; V43). None in a preview."""
    if response is None or response.id is None or response.is_preview:
        return None
    if not _recent_erase(response) or response.completed_at is None:
        return None
    from app.timeutil import fmt

    return fmt(response.completed_at + timedelta(minutes=15))


def _split_key(survey):
    return f"x{survey.id}"


def _split_done_key(survey):
    return f"xd{survey.id}"


def _finish_split(survey, split):
    """Move the answers into an unlinked entry (no time, no reference) and forget the session. On PostgreSQL the
    finished session waits for the next bundle of the housekeeping instead (contact.store)."""
    from app import contact

    if split.answers and any(v not in (None, "", [], {}) for v in split.answers.values()):
        contact.store(survey, {**split.answers, **({contact.SEED: split.id} if contact.needs_seed(survey) else {})}, split)
    else:
        db.session.delete(split)
    session.pop(_split_key(survey), None)
    session[_split_done_key(survey)] = True
    db.session.commit()


def _recent_erase(response):
    """A shared browser grants deletion only while answering or shortly after completion (SP13 TN-7)."""
    return response is not None and (response.status == Response.ACTIVE or (
        response.completed_at is not None and 0 <= (utcnow() - response.completed_at).total_seconds() <= 900))


def _map_hosts():
    """The servers a map loads from, for the privacy page: None while they are OpenStreetMap's own (the page names
    them in its usual sentence), else their names (audit 2026-10-10, texts against the code)."""
    from app.hosts import map_hosts

    hosts, osm = map_hosts()
    return None if osm else hosts


def _live_quiz(survey):
    """Whether a live vote asks quiz questions: then a nickname is kept with the participation for the leaderboard
    (app/live/, decision L3), and the privacy page says so."""
    if survey.live is None:
        return False
    from app import live

    st = live.state(survey)
    return any(live.quiz_of(st, i) for i in live.questions(survey))


def _ltr(text):
    """A code inside a sentence, isolated left to right (U+2066 LRI ... U+2069 PDI): on a right-to-left page it is
    not mirrored ("24-9R7J-..." stays as written). Inside a translated sentence there is no element to give dir=ltr
    (UI/UX audit 2026-10-09, X32); erasure.split drops the marks again when the code is copied with them."""
    return chr(0x2066) + text + chr(0x2069)


EMAIL_LIKE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


COMPLAINT_KINDS = {  # key: (German, English); the German name is kept as the tag of the complaint
    "copyright": ("Urheberrecht", "Copyright"),
    "privacy": ("Datenschutz", "Data protection"),
    "content": ("Rechtswidrige oder verletzende Inhalte", "Unlawful or offensive content"),
    "technical": ("Technisches Problem", "Technical problem"),
    "other": ("Sonstiges", "Other"),
}


def _external_values(survey, response):
    """What the address of an external section may be filled with: as for a completion link."""
    from app.panel import entry as panel

    return {**panel.values(survey), **runtime.builtin_variables(response, survey), **panel.extra_values(survey, response)}


def _catch_up(survey, response, lang):
    """The first page was just stored. The link opened showed it from an unsaved participation, and a quota
    calculation or an end on the way there was passed without a place (quotas._place takes none for an unsaved
    one): they are taken now, from the start of the layout, as a GET of a stored participation would. None if the
    participation goes on (usually on the page that was shown), else the end page (a full quota: the end "Quote
    voll" ends it here; it is stored with that status)."""
    from app.panel import entry as panel

    pages = response.layout.get("pages") or []
    shown = response.position or 0
    if not any("quota" in spec or "end" in spec for spec in pages[:shown]):
        return None
    response.position = 0
    runtime.step(survey, response, {}, lang, "GET", params=panel.values(survey), catch_up=True)
    if response.status == Response.ACTIVE:
        # the walk ends on the page that was shown (a branch on what the quota calculation decided may lead
        # elsewhere: then the page that was sent is an older one, and the person sees the page they are on)
        return None
    db.session.commit()
    return _end_page(survey, response, lang)


def _walk_to_page(survey, response, lang):
    """What the GET after the redirect would do, in this request: the steps up to the page to show, an end or an
    external section. None if it does not settle (then the redirect after all)."""
    from app import webservice
    from app.panel import entry as panel

    pages = (response.layout or {}).get("pages") or []
    for _ in range(len(pages) + 1):
        result = runtime.step(survey, response, {}, lang, "GET", params=panel.values(survey),
                              ext_barrier=_returned(survey, response))
        if webservice.queued(response):
            return None  # its values come after this request: the page after the redirect shows them
        if not result.redirect:
            return result
        _commit_keeping_loaded()  # as the request of each redirect would
    return None
