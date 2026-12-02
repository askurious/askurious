"""The screen and speaker view: results, texts, audience questions, moderation."""
from collections import Counter

from app import units
from app.extensions import db
from app.live.base import (
    BINS,
    CONTENT,
    MAX_MARKS,
    MAX_WORDS,
    WALL_MAX,
    _responses,
    block_questions,
    blocks,
    by_blocks,
    is_slide,
    moderated,
    options,
    qa_status,
    questions,
    state,
    type_label,
)
from app.live.scores import _bad, _key, _slide_image, quiz_of


def audience_questions(survey, run_name="", shown_only=False):
    """The questions from the audience of all runs (or of the run with that name), oldest first: [{run, text, votes,
    status, label, at}] (export, results page). shown_only: only those the phones see too (open, answered), for
    "Ansehen"."""
    from app.models import LiveQuestion

    st = state(survey)
    names = {r["id"]: r["name"] for r in st["runs"] + [st["run"]]}
    gone = {int(k): v for k, v in (st.get("merged") or {}).items()}  # runs merged into another one (control._merge_run)
    places = {i.id: n for n, i in enumerate(questions(survey), start=1)}  # the slide's place: "folie" in the CSV
    out = []
    for r in db.session.scalars(db.select(LiveQuestion).filter_by(survey_id=survey.id).order_by(LiveQuestion.id)):
        name = names.get(r.run_id, "")
        if (run_name and name != run_name) or (shown_only and r.status not in ("open", "answered")):
            continue
        origin = r.origin_run_id if r.origin_run_id is not None else r.run_id
        out.append({"run": name, "origin": gone.get(origin) or names.get(origin, ""), "origin_id": origin, "text": r.text, "votes": r.votes, "status": r.status, "label": qa_status().get(r.status, r.status),
                    "at": r.created_at, "slide": places.get(r.item_id, "")})
    return out


def results(survey, item, run_id):
    """{"kind": "bars" | "words", "n", "rows": [(label, count[, extra])]} of one question in one run."""
    from app.items.base import plain
    from app.items.choice import selected

    lang = survey.default_language
    answers = [(r.answers or {}).get(str(item.id)) for r in _responses(survey, run_id)]
    answers = [a for a in answers if a not in (None, "", [])]
    if item.type in ("single_choice", "multiple_choice"):
        counts = Counter()
        for a in answers:
            chosen = selected(a)
            for code in (chosen if isinstance(chosen, list) else [chosen]):
                counts[code] += 1
        rows = [(plain(o["label"]) or o["code"], counts.get(o["code"], 0)) for o in item.kind.options(item, lang)]
        if not quiz_of(state(survey), item):  # answers without an order: the most frequent first (a quiz keeps its order)
            rows.sort(key=lambda r: -r[1])
        # what was typed at "Anderes, und zwar …": under the bars as posts, moderated like short texts (Ralf, 2026-10-16)
        notes = [(e["text"], e["count"], {"key": e["key"]}) for e in texts(survey, item, run_id) if e["status"] == "shown"]
        return {"kind": "bars", "n": len(answers), "rows": rows, **({"notes": notes[:WALL_MAX]} if notes else {})}
    if item.type == "rating":
        lo, hi = item.kind.bounds(item)
        counts = Counter(a for a in answers if isinstance(a, (int, float)))
        points = [lo + k for k in range(int(hi - lo) + 1)] if item.kind.is_integer(item) else sorted(counts)
        rows = [(str(int(p)) if float(p).is_integer() else str(p), counts.get(p, 0)) for p in points]
        mean = units.round_half_up(sum(a * c for a, c in counts.items()) / max(1, sum(counts.values())), 1) if counts else None
        if len(points) > 11 or not item.kind.is_integer(item):  # e.g. a slider from 0 to 100: ten classes, not a bar per value
            width = (hi - lo) / BINS or 1
            classes = Counter()
            for value, n in counts.items():
                classes[units.class_of(value, lo, width, BINS)] += n  # a value on an edge: the upper class (R-4)
            rows = list(zip(_classes(lo, width, lang), [classes.get(k, 0) for k in range(BINS)]))
            return {"kind": "bars", "n": len(answers), "rows": rows, "mean": mean}
        style = (item.config or {}).get("style")
        if style == "smileys" and len(rows) > 1:  # the faces the participants chose from, as the bars' labels
            rows = [(label, n, {"face": item.kind.smiley(k, len(rows))}) for k, (label, n) in enumerate(rows)]
        elif style == "stars":
            rows = [(label, n, {"stars": k + 1}) for k, (label, n) in enumerate(rows)]
        return {"kind": "bars", "n": len(answers), "rows": rows, "mean": mean}
    if item.type == "semantic":  # per pair: the share of answers on each point between the two poles, and the mean
        points = int(item.config.get("points", 7))
        rows = []
        for pair in item.kind.pairs(item, lang):
            values = [a.get(pair["id"]) for a in answers if isinstance(a, dict)]
            values = [v for v in values if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= points]
            rows.append({"left": plain(pair["left"]), "right": plain(pair["right"]),
                         "counts": [values.count(k) for k in range(1, points + 1)], "mean": _mean(values)[0]})
        return {"kind": "semdiff", "n": len(answers), "points": points, "rows": rows}
    if item.type == "likert":  # the mean of each statement on the scale, the scale's ends as labels
        labels = [plain(l) for l in item.kind.labels(item, lang)]
        rows = [(plain(st["text"]) or st["export_code"], *_mean([a.get(st["id"]) for a in answers if isinstance(a, dict)]))
                for st in item.kind.statements(item, lang)]
        return {"kind": "means", "n": len(answers), "rows": rows, "lo": 1, "hi": item.config["points"],
                "ends": [labels[0], labels[-1]] if labels else ["", ""]}
    if item.type == "ranking":  # the mean rank of each option, the best first
        opts = item.kind.options(item, lang)
        ranks = {o["code"]: [] for o in opts}
        for a in answers:
            for n, code in enumerate(a if isinstance(a, list) else [], start=1):
                if code in ranks:
                    ranks[code].append(n)
        rows = sorted(((plain(o["label"]) or o["code"], *_mean(ranks[o["code"]])) for o in opts),
                      key=lambda r: (r[1] is None, r[1] or 0))
        return {"kind": "ranks", "n": len(answers), "rows": rows, "lo": 1, "hi": max(len(opts), 1)}
    if item.type == "constant_sum":  # the mean points of each option, the most first
        opts = item.kind.options(item, lang)
        rows = sorted(((plain(o["label"]) or o["code"], *_mean([a.get(o["code"]) for a in answers if isinstance(a, dict)]))
                       for o in opts), key=lambda r: -(r[1] or 0))
        total = max([sum(v for v in a.values() if isinstance(v, (int, float))) for a in answers if isinstance(a, dict)] or [100])
        return {"kind": "means", "n": len(answers), "rows": rows, "lo": 0, "hi": total or 100, "ends": ["", ""]}
    if item.type == "slider":
        lo, hi = float(item.config.get("min", 0)), float(item.config.get("max", 100))
        sliders = item.kind.rows(item, lang)
        if len(sliders) > 1:  # several sliders: the mean of each on the slider's range
            rows = [(plain(r["text"]) or r["export_code"], *_mean([a.get(r["id"]) for a in answers if isinstance(a, dict)]))
                    for r in sliders]
            return {"kind": "means", "n": len(answers), "rows": rows, "lo": lo, "hi": hi,
                    "ends": [plain(item.t(lang).get("left", "")), plain(item.t(lang).get("right", ""))]}
        values = [a.get(sliders[0]["id"]) for a in answers if isinstance(a, dict) and sliders] if sliders else []
        values = [v for v in values if isinstance(v, (int, float))]
        width = (hi - lo) / BINS or 1
        counts = Counter(units.class_of(v, lo, width, BINS) for v in values)  # a value on an edge: the upper class (R-4)
        rows = list(zip(_classes(lo, width, lang), [counts.get(k, 0) for k in range(BINS)]))
        mean = _mean(values)[0]
        median = sorted(values)[len(values) // 2] if len(values) % 2 else (
            (sorted(values)[len(values) // 2 - 1] + sorted(values)[len(values) // 2]) / 2 if values else None)
        return {"kind": "bars", "n": len(answers), "rows": rows, "mean": mean,  # _mean: already to one place
                "median": units.round_half_up(median, 1)}
    if item.type == "image_mark":  # all marks over the image: spots as a heat map, lines as faint strokes
        from flask import url_for as link

        asset = item.kind.asset_for(item, {})
        marks = [m for a in answers if isinstance(a, list) for m in a if isinstance(m, list)][:MAX_MARKS]  # no hot spot codes
        return {"kind": "marks", "n": len(answers), "mode": item.config.get("mode", "points"), "marks": marks,
                "color": item.config.get("color") or "#ffd400",
                "image": link("media.serve", survey_uid=survey.uid, filename=asset.filename) if asset else None}
    if item.type == "position2d":  # the mean place of each term in the field, with the axes' words
        t = item.t(lang)
        points = []
        for o in item.kind.options(item, lang):
            places = [a.get(o["code"]) for a in answers if isinstance(a, dict) and isinstance(a.get(o["code"]), list)]
            if places:
                points.append({"label": plain(o["label"]) or o["code"], "n": len(places),
                               "x": units.round_half_up(sum(p[0] for p in places) / len(places), 1),
                               "y": units.round_half_up(sum(p[1] for p in places) / len(places), 1)})
        return {"kind": "points", "n": len(answers), "points": points,
                "axes": {k: plain(t.get(k, "")) for k in ("x_label", "x_low", "x_high", "y_label", "y_low", "y_high")}}
    # short texts: only those the moderation lets through (texts()); as a wall of posts or as a word cloud
    entries = [e for e in texts(survey, item, run_id) if e["status"] == "shown"]
    if item.id in state(survey).get("wall", []):
        return {"kind": "wall", "n": len(answers), "rows": [(e["text"], e["count"], {"key": e["key"]}) for e in entries[:WALL_MAX]]}
    # word cloud: what was typed, as it was typed (lower-cased to count "KI" and "ki" together)
    counts, shown = Counter(), {}
    for e in entries:
        word = e["text"][:60]
        counts[word.casefold()] += e["count"]
        shown.setdefault(word.casefold(), (word, e["key"]))
    return {"kind": "words", "n": len(answers),
            "rows": [(shown[k][0], c, {"key": shown[k][1]}) for k, c in counts.most_common(MAX_WORDS)]}


def texts(survey, item, run_id):
    """The short texts sent to a question in a run, most often first: [{"key", "text", "count", "status"}], status
    "shown", "hidden" (by the presenter), "pending" (waiting for approval, "premod") or "filtered" (swear word)."""
    st, opts = state(survey), options(survey)
    hidden, approved = moderated(st, item.id, run_id)
    counts, shown = Counter(), {}
    for r in _responses(survey, run_id):
        value = (r.answers or {}).get(str(item.id))
        if value in (None, "", []):
            continue
        for text in _typed_texts(item, value):
            text = " ".join(str(text).split())[:280]
            if not text:
                continue
            counts[_key(text)] += 1
            shown.setdefault(_key(text), text)
    return [{"key": key, "text": shown[key], "count": count, "status": _status(key, hidden, approved, opts)}
            for key, count in counts.most_common()]


def _typed_texts(item, value):
    """The texts of one answer: the short text itself, or at a choice what was typed at "Anderes, und zwar …"."""
    if item.type in ("single_choice", "multiple_choice"):
        from app.items.choice import typed

        return list(typed(value).values())
    return [value]


def has_texts(item):
    """Whether the moderation of short texts applies to this question: a short text, or a choice with a typed answer."""
    if item is None:
        return False
    return item.type == "text_input" or (item.type in ("single_choice", "multiple_choice") and bool(item.kind.text_options(item)))


def _status(key, hidden, approved, opts):
    """What the moderation makes of a short text (texts())."""
    if key in hidden:
        return "hidden"
    if key in approved:
        return "shown"
    if opts["filter"] and _bad(key):
        return "filtered"
    return "pending" if opts["premod"] else "shown"


def result_clouds(survey, data, viewer=False, run_id=None):
    """The word clouds of the results page (surveys/results.html, Ralf 2026-10-16): each short-text question of the
    vote that the screen shows as a word cloud (not as a wall) gets column["cloud"] = [(word, count)] beside its
    list, from the answers the page counts (its data pool and run), as the screen draws it: only what the moderation
    lets through, "KI" and "ki" together, at most MAX_WORDS. The role "Ansehen" (viewer) gets only words that at
    least VIEWER_MIN people typed, as with the terms of an association. Changes `data` in place."""
    from app.results import VIEWER_MIN

    st, opts = state(survey), options(survey)
    walls = {str(i) for i in st.get("wall", [])}
    for entry in data.get("items", []):
        item = entry.get("item")
        if getattr(item, "type", None) != "text_input" or str(item.id) in walls:
            continue
        hidden, approved = moderated(st, item.id, run_id)
        for column in entry["columns"]:
            if not (column.get("free") and column.get("texts")):
                continue
            counts, shown = Counter(), {}
            for text, n in column["texts"]["rows"]:
                if _status(_key(text), hidden, approved, opts) != "shown":
                    continue
                word = " ".join(str(text).split())[:60]
                counts[word.casefold()] += n
                shown.setdefault(word.casefold(), word)
            rows = [(shown[k], c) for k, c in counts.most_common(MAX_WORDS) if not viewer or c >= VIEWER_MIN]
            if rows:
                column["cloud"] = rows


def _mean(values):
    """(mean rounded half up to one place, number of values) of the numbers among `values`; (None, 0) without any.
    Half up like everywhere (2 and 2.5: 2.3, not 2.2 as round() gives; audit 2026-10-05, R-5)."""
    nums = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return (units.round_half_up(sum(nums) / len(nums), 1), len(nums)) if nums else (None, 0)


def _classes(lo, width, lang="de"):
    """The BINS classes of a histogram for the screen ("0–10", ...): all borders whole numbers without places, else
    all with one place ("0,0–1,5", "1,5–3,0"), so the classes read alike; written by units.number (a minus sign, the
    language's decimal mark) and with spaces around the dash where a border is negative ("−1,0 – −0,8"; R-4)."""
    borders = [lo + k * width for k in range(BINS + 1)]
    whole = all(abs(v - round(v)) < 1e-9 for v in borders)
    text = [units.number(v, 0 if whole else 1, lang) for v in borders]
    dash = " – " if any(t.startswith("−") for t in text) else "–"
    return [f"{text[k]}{dash}{text[k + 1]}" for k in range(BINS)]


def _next_slide(survey, st, item, lang):
    """The box "Als Nächstes" in the presenter view (concept live-naechste-folie-konzept.md): a presentation slide as
    its picture, a question as its text, type and first answers, the end after the last slide. "later_block": in "In
    Blöcken" the next slide belongs to a block not running yet (E4)."""
    from app.items.base import plain

    if item is None:
        return {"kind": "end"}
    out = {"id": item.id, "type": type_label(survey, item)}
    if by_blocks(survey):
        block = next((b for b in blocks(survey) if any(i.id == item.id for i in block_questions(b))), None)
        out["later_block"] = block is not None and block.id != st.get("block")
    if is_slide(item):
        return {**out, "kind": "slide", "image": _slide_image(survey, item), "alt": plain(item.text("alt", lang))}
    if item.type in CONTENT:
        return {**out, "kind": "content", "question": plain(item.text("question", lang)) or plain(item.text("alt", lang)),
                "image": _slide_image(survey, item)}
    labels = [plain(o.get("label") or "") for o in (item.kind.options(item, lang) if hasattr(item.kind, "options") else [])]
    labels = [label for label in labels if label]
    # every answer option, not only the first three (Ralf, 2026-10-23: the presenter must see them all)
    return {**out, "kind": "question", "question": plain(item.text("question", lang)), "options": labels, "more": 0}


