"""The pages of the screen of a live session (blueprint "live"): the screen, the speaker view, the results and the
slides. What they show stands in app/live/screen.py, which has no pages (architecture review 2026-11-29, E5)."""
import time

from flask import abort, jsonify, render_template, request
from flask_login import current_user, login_required

from app.live import screen as live_screen
from app.live.base import (
    BOARD_TOP,
    CONTENT,
    POLL_SECONDS,
    _qr,
    _survey,
    block_questions,
    blocks,
    bp,
    by_blocks,
    is_slide,
    join_url,
    options,
    pages,
    qa_status,
    questions,
    state,
)
from app.live.scores import (
    _current,
    _slide_image,
    deadline,
    emoji_counts,
    emoji_rows,
    leaderboard,
    qa_rows,
    quiz_of,
    reactions,
    review,
    shared_places,
    team_board,
)
from app.ui_i18n import tr


@bp.route("/<code>/screen")
@login_required
def screen(code):
    survey = _survey(code)
    return render_template("live/screen.html", survey=survey, join=join_url(survey), qr=_qr(survey), poll=POLL_SECONDS)


@bp.route("/<code>/speaker")
@login_required
def presenter(code):
    """The presenter view for the own laptop (concept, improvement 7): the screen's question and results small, the
    next question, the notes, a clock, the same steering; the projector shows the screen (/screen)."""
    survey = _survey(code)
    return render_template("live/screen.html", survey=survey, join=join_url(survey), qr=_qr(survey), poll=POLL_SECONDS,
                           presenter=True)


@bp.route("/<code>/result.json")
@login_required
def results_json(code):
    survey = _survey(code)
    # the presenter view asks with view=speaker: only it learns what comes next, and only with the right to steer
    # (concept live-naechste-folie-konzept.md, E7: the projector would give away the next quiz question)
    speaker = request.args.get("view") == "speaker" and survey.can(current_user, "editor")
    return jsonify(_screen_state(survey, speaker=speaker))


@bp.route("/<code>/slides")
@login_required
def slides(code):
    """All questions with their results, one per page, to print or save as PDF (package G): the current run, or
    another one (?durchgang=<id>). Drawn by live.js with the views of the screen."""
    from app.items.base import plain

    survey = _survey(code)
    st = state(survey)
    runs = st["runs"] + [st["run"]]
    if not survey.can(current_user, "editor"):
        # one earlier run alone, or two side by side, filters the aggregates as ?durchgang= on the results page does:
        # "Ansehen" sees only the current run, the one the screen shows (AZ-1; Abgleich 2026-10-15, live filter)
        if request.args.get("vergleich") or request.args.get("durchgang", str(st["run"]["id"])) != str(st["run"]["id"]):
            abort(403)
        runs = [st["run"]]
    run = next((r for r in runs if str(r["id"]) == request.args.get("durchgang", "")), st["run"])
    # another run beside it (improvement 4): every slide twice, side by side
    other = next((r for r in runs if str(r["id"]) == request.args.get("vergleich", "") and r["id"] != run["id"]), None)
    lang = survey.default_language
    pages = []
    from app.live.ink import ink_of

    ink = ink_of(survey, run["id"])
    for item in questions(survey):
        if is_slide(item):  # a presentation slide: its picture with the pen notes of this run (live_ink.js, E9)
            pages.append({"question": "", "kind": "slide", "item": item.id, "image": _slide_image(survey, item),
                          "alt": plain(item.text("alt", lang)), "ink": ink.get(item.id, [])})
        elif item.type in CONTENT:
            pages.append({"question": "", "kind": "content", "html": render_template(
                "participant/_item.html", survey=survey, item=item, lang=lang, answers={}, errors={}, variables={})})
        else:
            page = {"question": plain(item.text("question", lang)), **live_screen.results(survey, item, run["id"])}
            if other is not None:
                page["compare"] = live_screen.results(survey, item, other["id"])
            pages.append(page)
    return render_template("live/slides.html", survey=survey, pages=pages, run=run, runs=list(reversed(runs)), other=other,
                           has_slides=any(is_slide(i) for i in questions(survey)), may_edit=survey.can(current_user, "editor"))


@bp.route("/<code>/qa.json")
@login_required
def qa_json(code):
    """All questions from the audience of the current run, with their status, for "Präsentieren" ("Ansehen": only
    those the phones see as well)."""
    survey = _survey(code)
    st = state(survey)
    rows = qa_rows(survey, st["run"]["id"], public=not survey.can(current_user, "editor"))
    return jsonify(enabled=options(survey)["qa"], screen=bool(st.get("qa_screen")),
                   questions=[{**r, "label": qa_status()[r["status"]]} for r in rows])


@bp.route("/<code>/audience-questions.csv")
@login_required
def qa_csv(code):
    """The questions from the audience of all runs, as CSV (UTF-8 with BOM, semicolons, for Excel). From
    "Bearbeiten" on: it holds the waiting and hidden ones too."""
    import csv
    import io

    from flask import Response as FlaskResponse

    from app.export import safe_text

    survey = _survey(code, need="editor")
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["durchgang", "durchgang_ursprung", "frage", "stimmen", "status", "zeit", "folie"])
    for q in live_screen.audience_questions(survey):
        writer.writerow([safe_text(q["run"]), safe_text(q["origin"]), safe_text(q["text"]), q["votes"], q["status"],
                         q["at"].isoformat(timespec="minutes"), q["slide"]])
    return FlaskResponse("\ufeff" + out.getvalue(), mimetype="text/csv; charset=utf-8",
                         headers={"Content-Disposition": f'attachment; filename="fragen-publikum-{survey.code}.csv"'})


@bp.route("/<code>/reactions.csv")
@login_required
def reactions_csv(code):
    """The emojis of all runs counted per slide, as CSV (UTF-8 with BOM, semicolons): one row per run, slide and
    emoji; "folie" is the place in the list, empty before any slide (Ralf, 2026-10-16). Former taps on "Unklar"
    count as 😕."""
    import csv
    import io

    from flask import Response as FlaskResponse

    from app.export import safe_text

    survey = _survey(code, need="editor")
    st = state(survey)
    places = {i.id: n for n, i in enumerate(questions(survey), start=1)}
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["durchgang", "folie", "emoji", "anzahl"])
    for run in st["runs"] + [st["run"]]:
        per = emoji_counts(survey, run["id"])
        for item_id in sorted(per, key=lambda i: places.get(i, 0)):
            for emoji, n in emoji_rows(per[item_id]):
                writer.writerow([safe_text(run["name"]), places.get(item_id, ""), emoji, n])
    return FlaskResponse("\ufeff" + out.getvalue(), mimetype="text/csv; charset=utf-8",
                         headers={"Content-Disposition": f'attachment; filename="reaktionen-{survey.code}.csv"'})


@bp.route("/<code>/moderation.json")
@login_required
def moderation_json(code):
    """The short texts of the question on the screen with their status, for the moderation on "Präsentieren"
    ("Ansehen": only the shown ones, not the waiting, hidden or filtered texts)."""
    from app.items.base import plain

    survey = _survey(code)
    st = state(survey)
    item = _current(survey, st)
    if not live_screen.has_texts(item):
        return jsonify(item=None)
    entries = live_screen.texts(survey, item, st["run"]["id"])
    if not survey.can(current_user, "editor"):
        entries = [e for e in entries if e["status"] == "shown"]
    return jsonify(item=item.id, question=plain(item.text("question", survey.default_language)), wall=item.id in st.get("wall", []),
                   premod=options(survey)["premod"], entries=entries)


def _screen_state(survey, speaker=False):
    from app.items.base import plain

    st = state(survey)
    lang = survey.default_language
    item = next((i for i in questions(survey) if i.id == st["screen"]), None)
    out = {"title": survey.title, "current": None, "show": st["show"], "run": st["run"]["name"],
           "wall": item is not None and item.id in st.get("wall", []), "text": item is not None and item.type == "text_input",
           "open": item is not None and item.id not in st["closed"],
           # the presenter's panel: a dot per question, the one on the screen marked, closed ones dimmed
           "outline": [{"id": i.id, "title": plain(i.text("question", lang))[:80], "screen": i.id == st["screen"],
                        "closed": i.id in st["closed"]} for i in questions(survey)]}
    ids = [i for i in questions(survey)]
    at = next((n for n, i in enumerate(ids) if i.id == st["screen"]), None)
    following = ids[at + 1] if at is not None and at + 1 < len(ids) else (ids[0] if at is None and ids else None)
    if speaker:
        out["next"] = live_screen._next_slide(survey, st, following, lang) if ids else None
    elif is_slide(following):  # the projector only loads the picture of a next presentation slide ahead (E8), unseen
        out["preload"] = _slide_image(survey, following)
    if by_blocks(survey):  # the presenter's panel: a box per block (the running one marked) with its questions
        out["blocks"] = [{"id": b.id, "title": b.title(lang), "active": b.id == st.get("block"), "answerable": bool(pages(b)),
                          "questions": [{"id": i.id, "title": plain(i.text("question", lang))[:80], "screen": i.id == st["screen"]}
                                        for i in block_questions(b)]}
                         for b in blocks(survey) if block_questions(b)]
    out["qr"] = bool(st.get("qr"))
    out["notes"] = (st.get("notes") or {}).get(str(st["screen"]), "") if st["screen"] else ""
    out["started"] = st.get("started_at")
    out["position"] = [at + 1 if at is not None else 0, len(ids)]
    out["qa"] = options(survey)["qa"]
    # with Q&A on, its open questions stay beside every slide, the most voted first (Ralf, 2026-10-03: permanently
    # visible, not only in turn with the results)
    out["qa_side"] = [r for r in qa_rows(survey, st["run"]["id"], public=True) if r["status"] == "open"][:8] if out["qa"] else []
    out["reactions"] = reactions(survey) if options(survey)["reactions"] else []
    out["quiz"] = any(quiz_of(st, i) for i in questions(survey))
    out["emojis_on"] = options(survey)["reactions"]
    if out["emojis_on"]:  # the emojis of the slide on the screen, counted: only the presenter view shows them (E5)
        out["emojis"] = emoji_rows(emoji_counts(survey, st["run"]["id"]).get(st["screen"], {}))
    if st.get("review_screen"):  # the review at the end, grouped by slide
        rows = review(survey, st["run"]["id"], by=st.get("review_sort", "slides"))
        out["current"] = {"id": "review", "question": tr(lang, "Rückblick", "Review"), "type": "review", "kind": "review",
                          "n": sum(len(r["questions"]) for r in rows), "rows": rows, "sort": st.get("review_sort", "slides"),
                          "empty": tr(lang, "Noch keine Rückmeldungen.", "No feedback yet.")}
        out["show"] = True
        return out
    if st.get("board_screen"):  # the leaderboard of the quiz
        board = leaderboard(survey, st)
        teams = team_board(board)
        out["current"] = {"id": "board", "question": tr(lang, "Rangliste", "Leaderboard"), "type": "board", "kind": "board", "n": len(board),
                          "rows": [{"name": name, "points": total, "place": place}
                                   for (_, name, total, _), place in zip(board[:BOARD_TOP], shared_places([e[2] for e in board]))],
                          "teams": [{"name": t, "points": p, "members": m, "place": place}
                                    for (t, p, m), place in zip(teams, shared_places([e[1] for e in teams]))]}
        out["show"] = True
        return out
    if st.get("qa_screen"):  # the questions from the audience instead of the slide, the most voted first
        rows = qa_rows(survey, st["run"]["id"], public=True)
        out["current"] = {"id": "qa", "question": tr(lang, "Fragen aus dem Publikum", "Questions from the audience"), "type": "qa", "kind": "qa", "n": len(rows),
                          "rows": rows}
        out["show"] = True
        return out
    if is_slide(item):  # a page of a PDF: the picture over the whole screen, the QR code small in a corner
        from app.live.ink import revisions

        rev, active = revisions(survey, st["run"]["id"]).get(item.id, (0, False))
        out["current"] = {"id": item.id, "question": "", "type": item.type, "kind": "slide", "image": _slide_image(survey, item),
                          "alt": plain(item.text("alt", lang)),
                          # the pen notes (app/live/ink.py): their revision, drawn just now; the audience view shows them
                          # unless switched off in the presenter view
                          "ink": {"rev": rev, "active": active, "screen": not st.get("ink_off")}}
        out["corner"] = item.id not in st.get("corner_off", [])
        return out
    if item is not None and item.type in CONTENT:  # a text or image slide, drawn as the phones would draw it
        out["current"] = {"id": item.id, "question": "", "type": item.type, "kind": "content",  # the text is in the slide
                          "html": render_template("participant/_item.html", survey=survey, item=item, lang=lang, answers={},
                                                  errors={}, variables={})}
        return out
    if item is not None:
        res = live_screen.results(survey, item, st["run"]["id"])
        quiz = quiz_of(st, item)
        if quiz and res.get("kind") == "bars" and item.type != "slider":  # the right answers marked once shown
            codes = [o["code"] for o in item.kind.options(item, lang)]
            res["rows"] = [(*r[:2], {**(r[2] if len(r) > 2 else {}), "right": code in quiz["correct"]})
                           for r, code in zip(res["rows"], codes)]
        if quiz and item.type == "slider":
            res["target"] = quiz["value"]
        end = deadline(st, item)
        if end:
            out["left"] = max(0, round(end - time.time()))
        out["open"] = out["open"] and not (end and time.time() > end)
        out["current"] = {"id": item.id, "question": plain(item.text("question", lang)), "type": item.type,
                          **(res if st["show"] else {"n": res["n"]})}
    return out
