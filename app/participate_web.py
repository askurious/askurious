"""What a participation needs of the request: the language of this browser, the pages that end or leave a participation
and the walk to the page to show. The participation itself: app/participate.py."""
from flask import redirect, render_template, request, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from app import participate, runtime
from app.extensions import db
from app.models import Response, Survey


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
    texts = {k: (tuple(tr(lang, d, e) for d, e in zip(v, participate.ERROR_TEXTS["en"][k])) if isinstance(v, tuple)
                 else tr(lang, v, participate.ERROR_TEXTS["en"][k])) for k, v in participate.ERROR_TEXTS["de"].items()}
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


def _returned(survey, response):
    """The external sections this browser came back from through a return link without having left from them (the
    web app opened in another browser, or someone else opened the link): this browser holds the participation from
    there on only. "Back" stops at them, and the privacy page offers neither "delete here" nor the deletion code
    (runtime.previous_index, privacy, erase). Empty for the browser that took part from the start."""
    kept = session.get(participate._returned_key(survey))
    if response is None or not isinstance(kept, dict) or kept.get("pid") != response.pid:
        return ()
    return tuple(n for n in kept.get("nodes") or [] if isinstance(n, str))


def _end_page(survey, response, lang):
    return participate._mark(survey, response, _end_page_of(survey, response, lang))


def _end_page_of(survey, response, lang):
    from app import quotas
    from app.panel import entry as panel
    from app.panel import entry_web as panel_web
    from app.runtime import builtin_variables, load_answers

    params = panel_web.values_of(survey, response)
    away, forward = leave(survey, response.status,
                          {**params, **builtin_variables(response, survey), **panel.extra_values(survey, response)},
                          participate.end_node(survey, response),
                          # what a rule of the links may test: the answers (by question id), the URL parameters, the quotas
                          {**load_answers(response), **{f"p:{k}": v for k, v in params.items()}, **quotas.view(survey, response)})
    if away:
        return away
    # shared devices (setting "Mehrere Teilnahmen je Gerät"): the next person starts from here
    again = participate.end_text(survey, lang, "next_person") if panel.multi(survey) and survey.status == Survey.RUNNING else None
    from app import boards, erasure

    code = erasure.code_for(survey, response) if participate._recent_erase(response) else None
    return render_template("participant/end.html", survey=survey, lang=lang,
                           text=participate.finished_text(survey, response, lang, bool(code)), status=response.status, again=again,
                           completion_code=panel.completion_code(survey, response),
                           erase_code=code, erase_until=None if code else participate._erase_until(response, lang),
                           in_app=getattr(response, "enrolment_id", None) is not None,
                           boards=boards.end_links(survey, lang) if response.status == Response.COMPLETED else [], **forward)


def _finish_split(survey, split):
    """Move the answers into an unlinked entry (no time, no reference) and forget the session. On PostgreSQL the
    finished session waits for the next bundle of the housekeeping instead (contact.store)."""
    from app import contact

    if split.answers and any(v not in (None, "", [], {}) for v in split.answers.values()):
        contact.store(survey, {**split.answers, **({contact.SEED: split.id} if contact.needs_seed(survey) else {})}, split)
    else:
        db.session.delete(split)
    session.pop(participate._split_key(survey), None)
    session[participate._split_done_key(survey)] = True
    db.session.commit()


def _catch_up(survey, response, lang):
    """The first page was just stored. The link opened showed it from an unsaved participation, and a quota
    calculation or an end on the way there was passed without a place (quotas._place takes none for an unsaved
    one): they are taken now, from the start of the layout, as a GET of a stored participation would. None if the
    participation goes on (usually on the page that was shown), else the end page (a full quota: the end "Quote
    voll" ends it here; it is stored with that status)."""
    from app.panel import entry_web as panel_web

    pages = response.layout.get("pages") or []
    shown = response.position or 0
    if not any("quota" in spec or "end" in spec for spec in pages[:shown]):
        return None
    response.position = 0
    runtime.step(survey, response, {}, lang, "GET", params=panel_web.values(survey), catch_up=True)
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
    from app.panel import entry_web as panel_web

    pages = (response.layout or {}).get("pages") or []
    for _ in range(len(pages) + 1):
        result = runtime.step(survey, response, {}, lang, "GET", params=panel_web.values(survey),
                              ext_barrier=_returned(survey, response))
        if webservice.queued(response):
            return None  # its values come after this request: the page after the redirect shows them
        if not result.redirect:
            return result
        participate._commit_keeping_loaded()  # as the request of each redirect would
    return None
