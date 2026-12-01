"""The pages of the audience of a live session (blueprints "live_public" and "live"): joining, the state, the name,
the votes, questions and reactions. What a vote, a name and a question are stands in app/live/audience.py, which
has no pages (architecture review 2026-11-29, E5)."""
import time
import unicodedata
from flask import jsonify, redirect, render_template, request, session, url_for
from app.extensions import db
from app.live import devices
from app.live import devices_web
from app.live.base import (CONTENT, LEAVE_GRACE, POLL_SECONDS, QA_PER_DEVICE, REACTION_BURST, REACTION_GAP,
                           _forget_responses, _in_run, blocks, by_blocks, notes_on,
                           notes_slides, options, pages, public_bp, questions, reaction_set, state)
from app.live.scores import (_bad, _current, _key, _slide_image, deadline, leaderboard, points, qa_rows,
                             quiz_of, shared_places)
from app.models import Response, Survey, utcnow
from app.ui_i18n import tr
from app.live import audience
from app.live import audience_web


def _busy(survey):
    """The answer when a new participation is refused (too many from one sender, or the run is full)."""
    return jsonify(ok=False, error=tr(survey.default_language, "Gerade kommen sehr viele Antworten an. Bitte versuchen "
                                      "Sie es gleich noch einmal.", "Very many answers are coming in right now. Please "
                                      "try again in a moment.")), 429


def _may_join(survey, st):
    """Whether one more participation may start in the current run: per sender (limits.allow_live) and per sender in
    this run (limits.allow_live_run). The run as a whole (LIVE_RUN_PARTICIPATIONS, counted by the database) turns
    nobody away: reaching it is reported on "Präsentieren" and in Slack (S5 of the audit 2026-10-06)."""
    from flask import current_app

    from app import limits

    if not limits.allow_live("join") or not limits.allow_live_run("join", survey, st["run"]["id"]):
        return False
    cap = current_app.config["LIVE_RUN_PARTICIPATIONS"]
    if cap and db.session.scalar(db.select(db.func.count(Response.id)).filter(
            Response.survey_id == survey.id, Response.is_preview.is_(False), _in_run(st["run"]["id"]))) >= cap:
        limits.note_cap(survey, "live_join", st["run"])  # counted, not read (T-40)
    return True


def _stale_run(st):
    """A request from a page of an earlier run: the phone sends the run its page was drawn for (data-live-run,
    live.js). After "Neuer Durchgang" or "Alles zurück" (control.py) a new run id is current, and an answer, a word,
    a question, a vote, a reaction or a nickname from the old page landed in the new run (audit 2026-10-23, DS-06).
    Refused with 409 "stale" and run, so the phone loads the page anew. A request without the field (a page from
    before this change) is taken as before."""
    sent = request.form.get("run")
    if sent is not None and sent.strip() != str(st["run"]["id"]):
        return jsonify(ok=False, error="stale", run=True), 409
    return None


def _nick_form(survey, st, field, team_field):
    """(name, team) from the form, as the leaderboard keeps them: (None, None) for a name the filter refuses."""
    # NFKC: the name the board shows is the one the filter checked, without full-width or other look-alike letters
    # (Abgleich 2026-10-15, TN-13)
    name = " ".join(unicodedata.normalize("NFKC", request.form.get(field, "")).split())[:30]
    if options(survey)["filter"] and _bad(name):
        return None, None
    team = request.form.get(team_field, "")
    return name, (team if team in (st.get("teams") or []) else "")


def _keep_nick(survey, st, response):
    """The nickname an answer carries (the field on the phone, live.js): kept with the participation. A name typed
    without the tick was lost with the next load of the page, and the leaderboard named a random one (Ralf,
    2026-10-08); sent with the answer it also never races the participation's first cookie."""
    if "live_nick" not in request.form:
        return
    name, team = _nick_form(survey, st, "live_nick", "live_team")
    layout = response.layout or {}
    if name is not None and (layout.get("live_nick"), layout.get("live_team") or "") != (name, team):
        response.layout = {**layout, "live_nick": name, "live_team": team}


def _nick(survey, st, response):
    """(nickname, team) of this device in the current run: with its participation, or waiting in the session. In a
    quiz a device without a name gets a random one (it can change it)."""
    if response is not None:
        name = (response.layout or {}).get("live_nick") or ""
        if not name and any(quiz_of(st, i) for i in questions(survey)):
            name = audience.random_nick(survey.default_language)
            response.layout = {**(response.layout or {}), "live_nick": name}
            db.session.commit()
        return name, (response.layout or {}).get("live_team") or ""
    kept = session.get(audience._nick_key(survey, st))
    if not isinstance(kept, dict) and any(quiz_of(st, i) for i in questions(survey)):
        audience_web._drop_old_runs(survey, st)
        kept = session[audience._nick_key(survey, st)] = {"name": audience.random_nick(survey.default_language), "team": ""}
    return (kept.get("name", ""), kept.get("team", "")) if isinstance(kept, dict) else ("", "")


def _my_words(survey, st, response, item):
    """[(participation, text)] this device sent to a word cloud with several answers, oldest first: its participation
    and the further words that name it (live_main), so the phone lists them and can take one back (Ralf, 2026-10-16)."""
    if response is None:
        return []
    rows = [response] + list(db.session.scalars(db.select(Response).filter(
        Response.survey_id == survey.id, _in_run(st["run"]["id"]),
        Response.params["live_main"].as_string() == response.pid).order_by(Response.id)))
    return [(r, str((r.answers or {}).get(str(item.id)))) for r in rows
            if (r.answers or {}).get(str(item.id)) not in (None, "", [])]


def _block_answer(survey, st):
    """The answers to a page of the running block (flow "In Blöcken"): every question of the page is checked first;
    then they are stored and the phone moves on to the first page not answered yet. Also taken: a page of the
    block just left, for LEAVE_GRACE seconds (T-16), and a changed answer to a page of the running block answered
    already (a second tap while the first was on its way, T-21). A quiz question answered after its countdown is
    left out, as in "Frage für Frage" (T-22)."""
    from app.items.base import AnswerError

    response = audience_web._response(survey, st)
    ref, sent = request.form.get("ref", ""), request.form.get("page")
    key, _, items = audience._block_phone(survey, st, response)
    block_id = st.get("block")
    if key.startswith("p-") and ref == key:
        if sent is not None and sent != audience._page_ids(items):  # another page at this place: the block changed
            return jsonify(ok=False, error="moved"), 409
    else:
        items = None
        left = st.get("left_block") or {}
        if left.get("id") and time.time() - (left.get("at") or 0) <= LEAVE_GRACE and ref.startswith(f"p-{left['id']}-"):
            k, _, page = audience._block_phone(survey, st, response, left["id"])
            if k == ref and sent in (None, audience._page_ids(page)):
                items, block_id = page, left["id"]
        if items is None and sent and response is not None:  # a page of the running block, answered already
            block = next((b for b in blocks(survey) if b.id == st.get("block")), None)
            block_pages = pages(block) if block is not None else []
            done = audience._done(response, block, block_pages) if block is not None else set()
            items = next((page for page in block_pages if audience._page_ids(page) == sent and all(i.id in done for i in page)), None)
        if items is None:
            running = st.get("block") and ref.startswith(f"p-{st['block']}-")
            return jsonify(ok=False, error="moved" if running else "closed"), 409
    values, errors = {}, {}
    for item in items:
        try:
            values[str(item.id)] = item.kind.parse_answer(item, request.form, survey.default_language)
        except AnswerError as e:
            errors[str(item.id)] = str(e)
    if errors:
        return jsonify(ok=False, error="invalid", errors=errors), 400
    now, late, times = time.time(), [], {}
    shown = audience._page_shown(survey, st, block_id, items)
    for item in items:
        if audience._seconds(st, item) and shown:
            if now > shown + audience._seconds(st, item) + 1:  # the countdown has run out (a second's grace, as in answer())
                values.pop(str(item.id), None)
                late.append(item.id)
            elif values.get(str(item.id)) not in (None, "", []):
                times[str(item.id)] = round(now - shown, 2)  # the answer time of the quiz's points
    if response is None and not _may_join(survey, st):
        return _busy(survey)
    new_page = response is None or any(str(i.id) not in (response.answers or {}) for i in items)
    if new_page and not devices.allow_sender(survey, st, "p-" + audience._page_ids(items)):  # BIZ-02: per network and page
        return _busy(survey)
    response = response or audience_web._response(survey, st, create=True)
    _keep_nick(survey, st, response)
    # a page sent again (after _rejoin it shows what was given): an answer emptied there is gone, not the old one
    # kept (audit 2026-10-10, T-5); a question whose countdown ran out is not in `values` and keeps its answer
    stored = dict(response.answers or {})
    emptied = [k for k, v in values.items() if v in (None, "", [])]
    for k in emptied:
        stored.pop(k, None)
    response.answers = {**stored, **{k: v for k, v in values.items() if v not in (None, "", [])}}
    layout = dict(response.layout or {})
    if emptied and layout.get("live_times"):
        layout["live_times"] = {k: v for k, v in layout["live_times"].items() if k not in emptied}
    block = next((b for b in blocks(survey) if b.id == block_id), None)
    block_pages = pages(block) if block is not None else []
    done = (audience._done(response, block, block_pages) if block is not None else set()) | {i.id for i in items}
    layout["live_done"] = {**(layout.get("live_done") or {}), str(block_id): sorted(done)}
    # the number of pages answered, as before
    layout["live_pages"] = {**(layout.get("live_pages") or {}),
                            str(block_id): sum(all(i.id in done for i in page) for page in block_pages)}
    # a page sent again with the same answer keeps the answer time it had (the points); a changed one takes the
    # new time (Ralf, audit 2026-10-23, DS-05)
    old_times = layout.get("live_times") or {}
    times = {k: t for k, t in times.items() if not (k in old_times and stored.get(k) == values.get(k))}
    if times:
        layout["live_times"] = {**old_times, **times}
    response.layout = layout
    response.completed_at = utcnow()
    db.session.commit()
    return jsonify(ok=True, **({"late": late} if late else {}))


@public_bp.route("/")
def enter_code():
    """The code page (concept package B): a short address to type on any phone, then the code from the screen. A
    live vote's code leads to it, a survey's code or label to its participant link."""
    import re

    from app import links

    from app import limits

    lang = request.accept_languages.best_match(["de", "en"]) or "de"
    raw = request.args.get("code", "")
    error = False
    if raw and not limits.allow_code_try(count=False):
        return render_template("live/code.html", lang=lang, raw=raw, error=False, blocked=True), 429
    if raw:
        key = re.sub(r"[^0-9a-zA-Z_-]", "", raw)[:40]
        survey = links.resolve(key) if key else None
        if survey is not None and survey.live is not None:
            return redirect(url_for("live_public.join", code=survey.code))
        if survey is not None and survey.status == Survey.RUNNING:
            return redirect(links.participant_url(survey))
        error = True
        limits.allow_code_try()
    return render_template("live/code.html", lang=lang, raw=raw, error=error), (404 if error else 200)


@public_bp.route("/<code>")
def join(code):
    from app.participate import end_text

    survey = audience_web._public(code)
    lang = survey.default_language
    st = state(survey)
    audience_web.device_token()
    response = audience_web._response(survey, st)
    if request.args.get("weiter") is None and request.args.get("aendern") is None:
        audience._rejoin(survey, st, response)
    key, item = audience._phone(survey, st, response)
    form = None
    # the question is drawn on its own (_question.html), so the scripts its elements need (participant-mark.js for
    # marking an image, sorting, the text marker, a voice answer, a map) reach the page only through this shared
    # namespace (participant/_scripts.html); without it a heat map took no taps (pre-test 2026-10-16)
    from jinja2.utils import Namespace

    assets = Namespace(loaded_leaflet=False, loaded_geolocation=False, extra_scripts=[])
    if key.startswith("p-"):  # "In Blöcken": a page of the running block, all its questions in one form
        from markupsafe import Markup

        page_items = audience._block_phone(survey, st, response)[2]
        # a page answered in part (a question added to it while the block runs, T-18) shows what was given
        given = {i.id: (response.answers or {}).get(str(i.id)) for i in page_items} if response is not None else {}
        form = Markup(render_template("live/_question.html", survey=survey, items=page_items, ref=key, lang=lang, assets=assets,
                                      answers={k: v for k, v in given.items() if v not in (None, "", [])},
                                      errors={}, variables={}, multi=False, instant=audience._instant(survey, page_items),
                                      page=audience._page_ids(page_items)))
    elif key.startswith("slide-") and item is not None and notes_on(survey):  # with the audience's notes (app/live/notes.py)
        from markupsafe import Markup

        form = Markup(render_template("live/_notes.html", survey=survey, lang=lang, current=item.id))
    elif key.startswith("slide-") and item is not None:  # the presentation slide, drawn on the phone (slide_phone)
        from markupsafe import Markup, escape

        src = _slide_image(survey, item)
        # without an approved picture (a ZIP without its images) the slide's name instead of a broken image
        form = (Markup('<img class="live-phone-slide" src="{}" alt="{}">').format(src, escape(item.text("alt", lang))) if src
                else Markup('<p class="live-phone-slide-missing">{}</p>').format(escape(item.text("alt", lang))))
    elif item is not None and (key.startswith(("q-", "full-")) or (key == "end" or key.startswith("answered-")) and request.args.get("aendern")):
        # drawn here, not loaded into the page: the scripts of sliders, ranking or the 2D field bind on page load
        given = None if audience._multi(survey, item) or response is None else (response.answers or {}).get(str(item.id))
        from markupsafe import Markup

        form = Markup(render_template("live/_question.html", survey=survey, items=[item], ref=f"q-{item.id}", lang=lang, assets=assets,
                               answers={item.id: given} if given not in (None, "", []) else {}, errors={}, variables={},
                               multi=audience._multi(survey, item), instant=audience._instant(survey, [item]),
                               word_left=(audience._word_limit(item) - audience._sent(survey, st, item)) if audience._multi(survey, item) and audience._word_limit(item) else None,
                               full=key.startswith("full-"),
                               words=[(r.id, t) for r, t in _my_words(survey, st, response, item)] if audience._multi(survey, item) else []))
    return render_template("live/join.html", survey=survey, lang=lang, assets=assets, poll=POLL_SECONDS, end=end_text(survey, lang, "thanks"),
                           key=key, form=form, device=audience_web.device_token(), run=st["run"]["id"], quiz=any(quiz_of(st, i) for i in questions(survey)),
                           emojis=reaction_set(survey) if options(survey)["reactions"] and key != "ended" else (),
                           talk=options(survey)["qa"] and not questions(survey),
                           nick=_nick(survey, st, response)[0], teams=st.get("teams") or [], team=_nick(survey, st, response)[1],
                           notes=audience._notes_view(survey, st))


@public_bp.route("/<code>/state")
def where(code):
    """What the phone shows now, as a key that changes whenever the page has to change."""
    survey = audience_web._public(code)
    st = state(survey)
    response = audience_web._response(survey, st)
    key, item = audience._phone(survey, st, response)
    out = {"key": key, "at": st.get("at", 0)}
    if notes_on(survey):  # the slides reached so far, for the strip of the audience's notes (E3)
        out["upto"] = len(notes_slides(survey, st))
        if key.startswith("slide-") and not st.get("ink_off"):  # the presenter's strokes on it changed (E6)
            from app.live.ink import _row

            row = _row(survey, st["run"]["id"], item.id)
            out["ink"] = row.rev if row is not None else 0
    end = deadline(st, item) if item is not None else None
    if key.startswith("p-"):  # in blocks: the countdown of a quiz question on the page, from when it was shown (T-22)
        end = audience._page_deadline(survey, st, st.get("block"), audience._block_phone(survey, st, response)[2])
        if end:
            out["left"] = max(0, round(end - time.time()))
    if end and key.startswith(("q-", "answered-")):
        out["left"] = max(0, round(end - time.time()))
    quiz = quiz_of(st, item) if item is not None else None
    if quiz and key.startswith("closed-") and response is not None:  # how it went: right or not, points, place
        board = leaderboard(survey, st)
        place = next((p for p, e in zip(shared_places([e[2] for e in board]), board) if e[0] == response.id), None)
        value = (response.answers or {}).get(str(item.id))
        got = points(item, quiz, value, ((response.layout or {}).get("live_times") or {}).get(str(item.id)))
        out["quiz"] = {"answered": value not in (None, "", []), "right": got > 0, "points": got,
                       "total": next((e[2] for e in board if e[0] == response.id), 0), "place": place, "of": len(board)}
        out["key"] = f"{key}-q{got}-{place}"  # the note changes when the place does
    return jsonify(**out)


@public_bp.route("/<code>/name", methods=["POST"])
def nickname(code):
    """A voluntary nickname for the leaderboard of the quiz (decision L3): kept with this device's participation
    in its layout, never in the export."""
    survey = audience_web._public(code)
    st = state(survey)
    stale = _stale_run(st)
    if stale is not None:
        return stale
    name, team = _nick_form(survey, st, "name", "team")
    if name is None:
        return jsonify(ok=False, error="name"), 400
    response = audience_web._response(survey, st)
    if response is None:
        # no answer yet: the name waits in the session for the first one (_new_response). A device that only sets
        # a name is no participation (it would count as a completed one without answers)
        audience_web._drop_old_runs(survey, st)
        session[audience._nick_key(survey, st)] = {"name": name, "team": team}
        return jsonify(ok=True, name=name)
    response.layout = {**(response.layout or {}), "live_nick": name, "live_team": team}
    db.session.commit()
    return jsonify(ok=True, name=name)


@public_bp.route("/<code>/reaction", methods=["POST"])
def react(code):
    """Emojis for the screen (package G): up to REACTION_BURST in one request (quick clicks, collected by the
    phone), at most one request every REACTION_GAP seconds per device."""
    from datetime import timedelta

    from app.models import LiveFeedback, LiveReaction

    survey = audience_web._public(code)
    stale = _stale_run(state(survey))
    if stale is not None:
        return stale
    emojis = request.form.getlist("e")[:REACTION_BURST]
    if not options(survey)["reactions"] or not emojis or any(e not in reaction_set(survey) for e in emojis):
        return jsonify(ok=False), 400
    now = time.time()
    if now - (devices_web.read(survey, state(survey), "reaction", 0) or 0) < REACTION_GAP:
        return jsonify(ok=False, error="slow"), 429
    from app import limits

    if not limits.allow_live("react"):
        return jsonify(ok=False, error="slow"), 429
    devices_web.write(survey, state(survey), "reaction", now)
    db.session.add_all([LiveReaction(survey_id=survey.id, emoji=e) for e in emojis])
    # counted for the slide on the screen, for the presenter view and the review (no device named, like "Unklar" was)
    st = state(survey)
    db.session.add_all([LiveFeedback(survey_id=survey.id, run_id=st["run"]["id"], item_id=st.get("screen"), kind="e:" + e)
                        for e in emojis])
    db.session.execute(db.delete(LiveReaction).where(LiveReaction.survey_id == survey.id,
                                                     LiveReaction.created_at < utcnow() - timedelta(minutes=2)))
    db.session.commit()
    return jsonify(ok=True)


@public_bp.route("/<code>/qa.json")
def qa_list(code):
    """Q&A on the phone: the questions so far and which of them this device voted for."""
    survey = audience_web._public(code)
    st = state(survey)
    if not options(survey)["qa"]:
        return jsonify(enabled=False)
    voted = set(devices_web.read(survey, st, "votes", []) or [])
    rows = [{**r, "voted": r["id"] in voted} for r in qa_rows(survey, st["run"]["id"], public=True)]
    return jsonify(enabled=True, questions=rows)


@public_bp.route("/<code>/qa", methods=["POST"])
def qa_ask(code):
    """A question from the audience; with "premod" or a swear word it waits for the presenter."""
    from app.models import LiveQuestion

    survey = audience_web._public(code)
    st = state(survey)
    stale = _stale_run(st)
    if stale is not None:
        return stale
    opts = options(survey)
    if not opts["qa"]:
        return jsonify(ok=False, error="closed"), 409
    text = " ".join(request.form.get("text", "").split())[:280]
    if not text:
        return jsonify(ok=False, error="empty"), 400
    if (devices_web.read(survey, st, "asked", 0) or 0) >= QA_PER_DEVICE:
        return jsonify(ok=False, error="many"), 429
    from datetime import timedelta

    from flask import current_app

    from app import limits

    cfg = current_app.config
    in_run = db.select(db.func.count(LiveQuestion.id)).filter(LiveQuestion.survey_id == survey.id,
                                                              LiveQuestion.run_id == st["run"]["id"])
    if not limits.allow_live("qa") or not limits.allow_live_run("qa", survey, st["run"]["id"]):
        return jsonify(ok=False, error="many"), 429
    if cfg["LIVE_RUN_QUESTIONS"] and db.session.scalar(in_run) >= cfg["LIVE_RUN_QUESTIONS"]:
        # turns nobody away (S5 of the audit 2026-10-06): reported; with a flood they wait for the presenter (below)
        limits.note_cap(survey, "live_qa", st["run"])
    # a flood (many questions within a minute, a script or a whole room) waits for the presenter, whatever the setting
    flood = cfg["LIVE_QA_FLOOD"] and db.session.scalar(in_run.filter(
        LiveQuestion.created_at >= utcnow() - timedelta(minutes=1))) >= cfg["LIVE_QA_FLOOD"]
    status = "pending" if opts["premod"] or flood or (opts["filter"] and _bad(text)) else "open"
    db.session.add(LiveQuestion(survey_id=survey.id, run_id=st["run"]["id"], text=text, status=status, item_id=st["screen"]))
    devices_web.write(survey, st, "asked", (devices_web.read(survey, st, "asked", 0) or 0) + 1)
    db.session.commit()
    return jsonify(ok=True, pending=status == "pending")


@public_bp.route("/<code>/qa/<int:qid>/vote", methods=["POST"])
def qa_vote(code, qid):
    """Vote a question up, or take the vote back: once per device (its server receipt)."""
    from app.models import LiveQuestion

    survey = audience_web._public(code)
    st = state(survey)
    stale = _stale_run(st)
    if stale is not None:
        return stale
    row = db.session.get(LiveQuestion, qid)
    if row is None or row.survey_id != survey.id or row.run_id != st["run"]["id"] or row.status not in ("open", "answered"):
        return jsonify(ok=False), 404
    voted = list(devices_web.read(survey, st, "votes", []) or [])
    from app import limits

    if qid not in voted and not limits.allow_live("vote"):  # taking a vote back is always possible
        return jsonify(ok=False, error="slow"), 429
    if qid not in voted and not devices.allow_sender(survey, st, f"qa-{qid}"):  # BIZ-02: per network and question
        return jsonify(ok=False, error="slow"), 429
    # counted by the database in one step: in a lecture hall many vote for the same question within a second, and
    # two requests that both read n wrote n + 1 (code review 2026-10-07, D3)
    if qid in voted:
        voted.remove(qid)
        change = db.case((LiveQuestion.votes > 0, LiveQuestion.votes - 1), else_=0)
    else:
        voted.append(qid)
        change = LiveQuestion.votes + 1
    db.session.execute(db.update(LiveQuestion).where(LiveQuestion.id == row.id).values(votes=change)
                       .execution_options(synchronize_session=False))
    devices_web.write(survey, st, "votes", voted)
    db.session.commit()  # also expires the row: its count is read again below
    return jsonify(ok=True, votes=row.votes, voted=qid in voted)


@public_bp.route("/<code>/answer", methods=["POST"])
def answer(code):
    """The answer to the question on the screen, while voting on it is open. A second one replaces the first,
    except for a short text where several are allowed: each further one is a participation of its own."""
    from app.items.base import AnswerError

    survey = audience_web._public(code)
    st = state(survey)
    stale = _stale_run(st)
    if stale is not None:
        return stale
    if by_blocks(survey):
        return _block_answer(survey, st)
    item = _current(survey, st)
    if item is None or request.form.get("ref") != f"q-{item.id}":
        item = audience._just_left(survey, st, request.form.get("ref", ""))
    if item is None or item.type in CONTENT or item.id in st["closed"]:
        return jsonify(ok=False, error="closed"), 409  # the phone says that voting on it was over (T-16)
    if deadline(st, item) and time.time() > deadline(st, item) + 1:  # the countdown has run out (a second's grace)
        return jsonify(ok=False, error="closed"), 409
    try:
        value = item.kind.parse_answer(item, request.form, survey.default_language)
    except AnswerError as e:
        return jsonify(ok=False, error="invalid", errors={str(item.id): str(e)}), 400
    if value in (None, "", []):
        return jsonify(ok=False, error="empty"), 400
    multi = audience._multi(survey, item)
    sent = audience._sent(survey, st, item) if multi else 0
    if multi and audience._word_limit(item) and sent >= audience._word_limit(item):  # as many as allowed per device were sent
        return jsonify(ok=False, error="full", key=f"full-{item.id}"), 409
    response = audience_web._response(survey, st)
    if multi and any(_key(text) == _key(value) for _, text in _my_words(survey, st, response, item)):
        # the same word again from the same device does not push it up the cloud (Ralf, 2026-10-16)
        return jsonify(ok=False, error="invalid", errors={str(item.id): tr(
            survey.default_language, "Dieses Wort haben Sie schon gesendet.", "You have already sent this word.")}), 400
    extra = response is not None and audience._multi(survey, item) and (response.answers or {}).get(str(item.id)) not in (None, "", [])
    if (response is None or extra) and not _may_join(survey, st):
        return _busy(survey)
    first = response is None or extra or (response.answers or {}).get(str(item.id)) in (None, "", [])
    if first and not devices.allow_sender(survey, st, f"q-{item.id}"):  # one more device on it from this network
        return _busy(survey)
    if response is None:
        response = audience_web._response(survey, st, create=True)
    _keep_nick(survey, st, response)  # with the participation, not with a further word
    if extra:
        response = audience_web._new_response(survey, st, extra=True, main=response)
    before = (response.answers or {}).get(str(item.id))
    response.answers = {**(response.answers or {}), str(item.id): value}
    response.completed_at = utcnow()
    opened = (st.get("opened") or {}).get(str(item.id))
    kept = ((response.layout or {}).get("live_times") or {}).get(str(item.id))
    # seconds from the question coming up to this answer (points of the quiz). The same answer sent again (a retry
    # after a lost reply, a second tap) keeps the time it had: it lowered the points; an answer changed on purpose
    # takes the new time (Ralf, audit 2026-10-23, DS-05)
    if quiz_of(st, item) and opened and not (kept is not None and before == value):
        layout = dict(response.layout or {})
        layout["live_times"] = {**(layout.get("live_times") or {}), str(item.id): round(time.time() - opened, 2)}
        response.layout = layout
    if multi:
        devices_web.write(survey, st, "sent", {**(devices_web.read(survey, st, "sent", {}) or {}), str(item.id): sent + 1})
    db.session.commit()
    if multi:  # the phone empties the field and keeps the cursor in it, without loading the page anew
        limit = audience._word_limit(item)
        return jsonify(ok=True, key=audience._multi_key(survey, st, item, sent + 1), left=limit - sent - 1 if limit else None,
                       word={"id": response.id, "text": str(value)})
    return jsonify(ok=True)


@public_bp.route("/<code>/withdraw", methods=["POST"])
def withdraw(code):
    """Take back one of this device's words to the word cloud on the screen while voting on it is open (Ralf,
    2026-10-16): a further word goes with its row, the first one leaves the participation without this answer; the
    word no longer counts towards the limit per device."""
    survey = audience_web._public(code)
    st = state(survey)
    stale = _stale_run(st)
    if stale is not None:
        return stale
    item = _current(survey, st)
    if (item is None or by_blocks(survey) or request.form.get("ref") != f"q-{item.id}" or not audience._multi(survey, item)
            or item.id in st["closed"] or (deadline(st, item) and time.time() > deadline(st, item) + 1)):
        return jsonify(ok=False, error="closed"), 409
    mine = {r.id: r for r, _ in _my_words(survey, st, audience_web._response(survey, st), item)}
    row = mine.get(request.form.get("word", type=int))
    if row is None:
        return jsonify(ok=False, error="gone"), 404
    if (row.params or {}).get("live_extra"):
        from app.live.base import _flush_deleted

        pid = row.pid
        from app import participant_erase

        participant_erase.prove("live_word")  # the function deletes further words only (app/participant_erase.py)
        db.session.delete(row)
        _flush_deleted("live_word")
    else:
        pid = None
        row.answers = {k: v for k, v in (row.answers or {}).items() if k != str(item.id)}
    _forget_responses()
    sent = max(0, audience._sent(survey, st, item) - 1)
    devices_web.write(survey, st, "sent", {**(devices_web.read(survey, st, "sent", {}) or {}), str(item.id): sent})
    db.session.commit()
    if pid:  # kept results and states of the dashboards counted it too (as for a deleted run)
        from app import erasure

        try:
            erasure._forget_in_files(survey, {pid})
        except OSError:
            pass
    limit = audience._word_limit(item)
    return jsonify(ok=True, key=audience._multi_key(survey, st, item, sent), left=limit - sent if limit else None)
