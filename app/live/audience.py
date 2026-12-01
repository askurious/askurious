"""The participants' side (blueprint live_public): joining, answering, quiz, Q&A, reactions."""
import time

from flask import abort, request, session

from app.extensions import db
from app.live import devices
from app.live.base import (CONTENT, LEAVE_GRACE, _forget_responses, _in_run, answered_blocks, blocks, by_blocks, is_slide, notes_on,
                           notes_slides, options, pages, questions, state)
from app.live.scores import (_current, deadline, quiz_of)
from app.models import Response, Survey, new_pid, utcnow


# --- participants -----------------------------------------------------------------------------------------------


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
        devices.marker(survey, state(survey), lock=True)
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


DEVICE_LOCK = 4716  # pg_advisory_xact_lock key (app/mailqueue.py lists the others)


def _by_device(survey, st, device):
    return db.session.scalars(db.select(Response).filter(
        Response.survey_id == survey.id, Response.is_preview.is_(False), _in_run(st["run"]["id"]),
        Response.params["live_device"].as_string() == device).order_by(Response.id).limit(1)).first()


def _lock_device(survey, st, device):
    """Until this transaction ends, one first answer of a device in a run at a time, so two at the same moment (a
    second tab, a script with the signed device id) do not make two participations, a double vote (audit
    2026-10-21, F8). PostgreSQL: an advisory lock on the device in this run, no row lock, so the other devices'
    first answers do not wait for each other. SQLite: a write that changes nothing takes the one write lock now, so
    the second waits and then finds what the first committed. No unique index: that would need a migration on a
    JSON field."""
    if db.engine.dialect.name == "postgresql":
        import hashlib

        ident = int.from_bytes(hashlib.sha256(f"{survey.id}:{st['run']['id']}:{device}".encode()).digest()[:4],
                               "big", signed=True)
        db.session.execute(db.text("SELECT pg_advisory_xact_lock(:key, :ident)"), {"key": DEVICE_LOCK, "ident": ident})
    else:
        # SQLite only: never sent under the participants' role, which may not delete participations
        db.session.execute(db.delete(Response).where(db.false()).execution_options(sqlite_only=True))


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
    device = devices._device(survey) if response is None and request.method == "POST" else None
    if response is None and device:
        response = _by_device(survey, st, device)
        if response is None and create:  # look again under the device's lock before making a new one (F8)
            _lock_device(survey, st, device)
            response = _by_device(survey, st, device)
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
    nick = None if extra else session.pop(_nick_key(survey, st), None)  # set before the first answer (nickname)
    if isinstance(nick, dict):
        response.layout = {**(response.layout or {}), "live_nick": nick.get("name", ""), "live_team": nick.get("team", "")}
    return response


def _nick_key(survey, st):
    return f"live-nick:{survey.id}:{st['run']['id']}"


# a quiz starts with a random nickname (Philipp, 2026-10-04): a friendly adjective and an animal, e.g. "Mutiger Fuchs";
# German adjectives take the ending of the animal's gender
NICK_ADJECTIVES = (("mutig", "Brave"), ("klug", "Clever"), ("flink", "Swift"), ("fröhlich", "Cheerful"), ("schlau", "Smart"),
                   ("tapfer", "Bold"), ("munter", "Lively"), ("freundlich", "Friendly"), ("neugierig", "Curious"),
                   ("gelassen", "Calm"), ("pfiffig", "Bright"), ("strahlend", "Shining"))
NICK_ANIMALS = (("Fuchs", "m", "Fox"), ("Eule", "f", "Owl"), ("Otter", "m", "Otter"), ("Panda", "m", "Panda"),
                ("Biber", "m", "Beaver"), ("Libelle", "f", "Dragonfly"), ("Erdmännchen", "n", "Meerkat"),
                ("Pinguin", "m", "Penguin"), ("Igel", "m", "Hedgehog"), ("Möwe", "f", "Gull"), ("Delfin", "m", "Dolphin"),
                ("Zebra", "n", "Zebra"), ("Luchs", "m", "Lynx"), ("Koala", "m", "Koala"), ("Giraffe", "f", "Giraffe"),
                ("Lama", "n", "Llama"))


def random_nick(lang):
    import random

    (de_adj, en_adj), (animal, gender, en_animal) = random.choice(NICK_ADJECTIVES), random.choice(NICK_ANIMALS)
    if lang in ("de", "de-du"):
        ending = {"m": "er", "f": "e", "n": "es"}[gender]
        return f"{de_adj.capitalize()}{ending} {animal}"
    return f"{en_adj} {en_animal}"


def _instant(survey, items):
    """Whether a tap sends the page (Einstellungen -> Teilnahme): only when every question on it takes one tap."""
    return options(survey)["instant"] and bool(items) and all(i.kind.one_click(i) for i in items)


def _multi(survey, item):
    """Several answers one after the other: set on the word cloud itself ("live_multi", Ralf 2026-10-16); a vote
    from before that keeps the former tick on Einstellungen ("multi")."""
    if item.type != "text_input":
        return False
    return bool((item.config or {}).get("live_multi", options(survey)["multi"]))


def _word_limit(item):
    """At most this many answers per device to a word cloud with several answers ("live_max"), else None."""
    n = (item.config or {}).get("live_max")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None


def _sent(survey, st, item):
    return (devices.read(survey, st, "sent", {}) or {}).get(str(item.id), 0)


def _multi_key(survey, st, item, sent):
    """q-<id>-<sent> for one more word, full-<id> once the limit per device is reached."""
    limit = _word_limit(item)
    return f"full-{item.id}" if limit and sent >= limit else f"q-{item.id}-{sent}"


def _phone(survey, st, response):
    """(key, item): what the phone shows. "wait" (no question on the screen), "closed-<id>" (voting on it has
    ended), "answered-<id>" (this device answered; it may change its answer), "end" (answered the last question:
    the closing text), "q-<id>" (the question to answer; with several answers allowed a counter follows, so the
    form comes back empty after each one). In blocks (by_blocks): see _block_phone."""
    if st.get("ended"):  # "Live-Abstimmung beenden": the closing text, also for a device that joins now
        return "ended", None
    if by_blocks(survey):
        key, item = _block_phone(survey, st, response)[:2]
        # no page to answer (no block running, or it is answered): the presentation slide on the screen shows on the
        # phone too, as in "Frage für Frage" (Ralf, 2026-10-16: the phone said "Gleich geht es los" on slide 3)
        on_screen = _current(survey, st) if key in ("wait", "done", "end") else None
        if is_slide(on_screen) and options(survey)["slide_phone"]:
            return f"slide-{on_screen.id}", on_screen
        if key == "wait" and on_screen is not None and on_screen.type in CONTENT:  # else: "look at the screen"
            return f"look-{on_screen.id}", on_screen
        return key, item
    item = _current(survey, st)
    if item is None:
        return "wait", None
    if is_slide(item) and options(survey)["slide_phone"]:  # the presentation slide on the phone too (Einstellungen)
        return f"slide-{item.id}", item
    if item.type in CONTENT:  # a text or image slide: nothing to answer, the phone points to the screen
        return f"look-{item.id}", item
    if item.id in st["closed"] or (deadline(st, item) and time.time() > deadline(st, item)):
        return f"closed-{item.id}", item
    if _multi(survey, item):
        return _multi_key(survey, st, item, _sent(survey, st, item)), item
    if response is not None and (response.answers or {}).get(str(item.id)) not in (None, "", []):
        ids = [i.id for i in questions(survey)]
        return ("end" if ids[-1] == item.id else f"answered-{item.id}"), item
    return f"q-{item.id}", item


def _page_ids(items):
    """A page of a block as its question ids ("12,13"): the form sends it along (field "page"), so an answer to a
    page that changed under the phone is never stored under other questions (T-18)."""
    return ",".join(str(i.id) for i in items)


def _done(response, block, block_pages):
    """The ids of the questions of a block this device has answered (T-18: a set, so a question added to the
    running block or a page moved does not shift the progress); older progress was a number of pages."""
    layout = (response.layout or {}) if response is not None else {}
    kept = (layout.get("live_done") or {}).get(str(block.id))
    if kept is not None:
        return {int(i) for i in kept}
    count = int((layout.get("live_pages") or {}).get(str(block.id), 0))
    return {i.id for page in block_pages[:count] for i in page}


def _block_phone(survey, st, response, block_id=None):
    """(key, None, page items) in blocks: "p-<block>-<n>" (page n of the running block, the first one with a
    question this device has not answered yet), "wait" (no block running), "done" (the running block is answered,
    another may follow), "end" (the last block is answered). block_id: another block than the running one (the one
    just left, T-16)."""
    wanted = st.get("block") if block_id is None else block_id
    block = next((b for b in blocks(survey) if b.id == wanted), None)
    if block is None or not pages(block):
        return "wait", None, []
    block_pages = pages(block)
    done = _done(response, block, block_pages)
    for n, page in enumerate(block_pages):
        if any(i.id not in done for i in page):
            return f"p-{block.id}-{n}", None, page
    started = answered_blocks(survey)
    return ("end" if started and started[-1] == block.id else "done"), None, []


def _rejoin(survey, st, response):
    """In blocks: a device that comes back (QR code, address, code page or a reload of its own) starts again at the
    first page of the running block; its answers stay and show on the pages (Philipp, 2026-10-07). The phone's own
    loads after a page was sent carry "weiter" (live.js) and keep the progress."""
    block_id = st.get("block")
    if response is None or not block_id or not by_blocks(survey):
        return
    layout = dict(response.layout or {})
    if not ((layout.get("live_done") or {}).get(str(block_id)) or (layout.get("live_pages") or {}).get(str(block_id))):
        return
    layout["live_done"] = {**(layout.get("live_done") or {}), str(block_id): []}
    layout["live_pages"] = {**(layout.get("live_pages") or {}), str(block_id): 0}
    response.layout = layout
    db.session.commit()


def _seconds(st, item):
    """The countdown of a quiz question in seconds, or None."""
    quiz = quiz_of(st, item)
    return quiz.get("seconds") if quiz else None


def _page_shown(survey, st, block_id, items):
    """From when the countdown of a quiz question in blocks runs (T-22): from the start of the block, kept on the
    server as in "Frage für Frage". It ran from when the page was first shown on this device, kept in its cookie:
    a fresh cookie (a second device that only loads the page once the question is read) gave almost full points
    (S21 of the audit 2026-10-06). The block just left (LEAVE_GRACE): the start it had."""
    left = st.get("left_block") or {}
    if block_id is not None and block_id != st.get("block") and left.get("id") == block_id and left.get("start"):
        return left["start"]
    return st.get("block_at")


def _page_deadline(survey, st, block_id, items):
    """When the first countdown of a quiz question on a page of a block runs out for this device, or None."""
    shown = _page_shown(survey, st, block_id, items)
    ends = [shown + _seconds(st, i) for i in items if _seconds(st, i)] if shown else []
    return min(ends) if ends else None


def _notes_view(survey, st):
    """What the phone needs for the audience's notes (app/live/notes.py, live_notes.js), or None when they are off:
    every presentation slide in order as (id, number), and how many of them the audience has reached (E3)."""
    if not notes_on(survey):
        return None
    slides = [i for i in questions(survey) if is_slide(i)]
    return {"slides": [[i.id, n] for n, i in enumerate(slides, start=1)], "upto": len(notes_slides(survey, st))}


def _just_left(survey, st, ref):
    """The question the presenter moved away from within the last LEAVE_GRACE seconds, if the answer is for it (T-16:
    tapped while the slide changed); a question closed on purpose is not."""
    left = st.get("left") or {}
    if not left.get("id") or ref != f"q-{left['id']}" or time.time() - (left.get("at") or 0) > LEAVE_GRACE:
        return None
    return next((i for i in questions(survey) if i.id == left["id"]), None)


