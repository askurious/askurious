"""The pages of the AI help for an interview guide (blueprint "interview_ai"): developing, checking and extending
a guide and proposing categories. The prompts, the calls and what is done with the answers stand in
app/interview/ai.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from app import ai
from app.extensions import db
from app.ids import db_id
from app.lang import de_en
from app.interview import ai as interview_ai
from app.interview import ai_web as interview_ai_web


bp = Blueprint("interview_ai", __name__, url_prefix="/guide")


def subsume(survey, groups, questions):
    prompt = "\n\n".join(f"Block {n}: {g['title']}\n" + "\n".join(f"- {questions[q]}" for q in g["questions"])
                         for n, g in enumerate(groups, start=1))
    data = interview_ai._call(survey, interview_ai.SUBSUME, prompt, "interview_subsume")
    from app.items.guide_question import round_minutes

    out = [interview_ai.plain_block(g, questions) for g in groups]
    for raw in ai.as_list(data.get("blocks")):
        if not isinstance(raw, dict) or not isinstance(raw.get("n"), int) or not 1 <= raw["n"] <= len(groups):
            continue
        minutes = round_minutes(raw.get("minutes"))
        out[raw["n"] - 1].update(prompt=interview_ai._t(raw.get("prompt"), 1000) or out[raw["n"] - 1]["prompt"],
                                 aspects=interview_ai._lines(raw.get("aspects")), keep=interview_ai._lines(raw.get("keep"), 4),
                                 probe=interview_ai._lines(raw.get("probe")), minutes=minutes)
    return out


@bp.route("/<code>/ai/develop", methods=["GET", "POST"])
@login_required
def develop(code):
    """A1: the four steps on one page, one after the other; the state goes along in the form."""
    survey = interview_ai_web._survey(code)
    if request.method == "GET":
        return _develop_page(survey, "sammeln", questions=[], own="")
    action = request.form.get("action", "")
    st = interview_ai._state(request.form)
    if action == "collect":
        return _develop_collect(survey, st)
    if action in ("to_check", "to_check_skip"):
        return _develop_check(survey, st, by_ai=action == "to_check")
    if action in ("to_sort", "to_sort_skip"):
        return _develop_sort(survey, st, by_ai=action == "to_sort")
    if action in ("to_subsume", "to_subsume_skip"):
        return _develop_subsume(survey, st, by_ai=action == "to_subsume")
    if action == "apply":
        return _develop_apply(survey, st)
    abort(400)


def _develop_page(survey, step, **kw):
    from app.items.guide_question import MINUTES

    steps = (("sammeln", de_en("Sammeln", "Collect")), ("pruefen", de_en("Prüfen", "Check")),
             ("sortieren", de_en("Sortieren", "Sort")), ("subsumieren", de_en("Subsumieren", "Subsume")))
    return render_template("interview/ai_develop.html", survey=survey, step=step, issues=interview_ai.issues(),
                           sources=interview_ai._sources(), steps=steps, minute_choices=MINUTES, **kw)


def _develop_failed(error, survey, step, **kw):
    """An AI error shows the page that sent the action again, with what was sent on it (I4), not "Sammeln" anew."""
    flash(str(error), "error")
    return _develop_page(survey, step, **kw)


def _collected(st):
    """What the step "Sammeln" sent: the own questions and the AI's questions that were kept."""
    form = request.form
    own = [interview_ai._t(line) for line in form.get("own", "").splitlines() if interview_ai._t(line)][:interview_ai.MAX_QUESTIONS]
    kept = [q for n, q in enumerate(st["questions"]) if q["src"] == "ai" and str(n) in form.getlist("keep_ai")]
    return own, [{"text": q, "src": "own", "why": ""} for q in own] + kept


def _develop_collect(survey, st):
    own, questions = _collected(st)
    try:
        added = interview_ai.collect(survey, [q["text"] for q in questions])
    except ai.AIError as e:
        return _develop_failed(e, survey, "sammeln", questions=questions, own="\n".join(own))
    return _develop_page(survey, "sammeln", questions=questions + added, own="\n".join(own), fresh=len(added))


def _develop_check(survey, st, by_ai):
    own, questions = _collected(st)
    if not questions:
        flash(de_en("Bitte zuerst Fragen eintragen oder von der KI vorschlagen lassen.",
                    "Please first enter questions or let the AI suggest some."), "error")
        return _develop_page(survey, "sammeln", questions=[], own="")
    texts = [q["text"] for q in questions]
    try:
        checks = interview_ai.check(survey, texts) if by_ai else [{"issues": [], "suggestion": "", "why": ""} for _ in texts]
    except ai.AIError as e:
        return _develop_failed(e, survey, "sammeln", questions=questions, own="\n".join(own))
    return _develop_page(survey, "pruefen", questions=questions, checks=checks)


def _develop_sort(survey, st, by_ai):
    form = request.form
    texts = []
    for n, q in enumerate(st["questions"]):
        choice = form.get(f"c{n}", "keep")
        if choice == "drop":
            continue
        texts.append(interview_ai._t(form.get(f"s{n}")) if choice == "suggest" and interview_ai._t(form.get(f"s{n}")) else q["text"])
    if not texts:
        flash(de_en("Alle Fragen gestrichen; bitte mindestens eine behalten.", "All questions dropped; please keep at least one."), "error")
        return _develop_page(survey, "sammeln", questions=[], own="")
    questions = [{"text": t, "src": "own", "why": ""} for t in texts]
    try:
        groups = interview_ai.sort(survey, texts) if by_ai else [{"title": "Themenblock 1", "questions": list(range(len(texts)))}]
    except ai.AIError as e:
        return _develop_failed(e, survey, "pruefen", questions=st["questions"], checks=interview_ai._checked_again(form, st))
    return _develop_page(survey, "sortieren", questions=questions, groups=groups)


def _develop_subsume(survey, st, by_ai):
    form = request.form
    texts = [q["text"] for q in st["questions"]]
    titles = [interview_ai._t(t, 200) for t in form.getlist("title")][:20]
    groups = [{"title": t or f"Themenblock {n + 1}", "questions": []} for n, t in enumerate(titles)]
    for n in range(len(texts)):
        g = form.get(f"g{n}", type=int)
        if g is not None and 0 <= g < len(groups):
            groups[g]["questions"].append(n)
    groups = [g for g in groups if g["questions"]]
    if not groups:
        flash(de_en("Keine Frage ist einem Themenblock zugeordnet.", "No question is assigned to a topic block."), "error")
        return _develop_page(survey, "sortieren", questions=st["questions"],
                             groups=[{"title": "Themenblock 1", "questions": list(range(len(texts)))}])
    try:
        blocks = subsume(survey, groups, texts) if by_ai else [interview_ai.plain_block(g, texts) for g in groups]
    except ai.AIError as e:
        return _develop_failed(e, survey, "sortieren", questions=st["questions"], groups=groups)
    return _develop_page(survey, "subsumieren", blocks=blocks)


def _develop_apply(survey, st):
    from app import undo
    from app.items.guide_question import round_minutes

    form = request.form
    blocks = []
    for n in form.getlist("take"):
        prompt = interview_ai._t(form.get(f"b{n}_prompt"), 1000)
        if not prompt:
            continue
        blocks.append({"title": interview_ai._t(form.get(f"b{n}_title"), 200), "prompt": prompt,
                       "aspects": interview_ai._lines(form.get(f"b{n}_aspects", "").splitlines()),
                       "keep": interview_ai._lines(form.get(f"b{n}_keep", "").splitlines(), 6),
                       "probe": interview_ai._lines(form.get(f"b{n}_probe", "").splitlines()),
                       "minutes": round_minutes(form.get(f"b{n}_minutes"))})
    if not blocks:
        flash(de_en("Kein Themenblock ausgewählt; nichts übernommen.", "No topic block selected; nothing accepted."), "warning")
        return redirect(url_for("interview.guide", code=survey.code))
    step = undo.begin(survey)
    try:
        made = interview_ai.apply_blocks(survey, blocks)
    except ai.AIError as e:
        return _develop_failed(e, survey, "sammeln", questions=st["questions"],
                               own="\n".join(q["text"] for q in st["questions"] if q["src"] == "own"))
    if len(made) == 1:
        step.done(undo.both("{n} Themenblock vom KI-Assistenten übernommen", "{n} topic block accepted from the AI assistant",
                            n=len(made)), block=made[0].id)
    else:
        step.done(undo.both("{n} Themenblöcke vom KI-Assistenten übernommen", "{n} topic blocks accepted from the AI assistant",
                            n=len(made)), block=made[0].id)
    db.session.commit()
    flash(de_en("{n} Themenblock mit Leitfragen übernommen.", "{n} topic block with guide questions accepted.", n=len(made))
          if len(made) == 1 else
          de_en("{n} Themenblöcke mit Leitfragen übernommen.", "{n} topic blocks with guide questions accepted.", n=len(made)),
          "success")
    return redirect(url_for("interview.guide", code=survey.code) + f"#block-{made[0].id}")


@bp.route("/<code>/ai/guide-question/<int:item_id>", methods=["POST"])
@login_required
def extend_page(code, item_id):
    """A2, from the element editor of a Leitfrage (inside the guide page: embedded, ?embed=1)."""
    from app import undo
    from app.models import Item

    survey = interview_ai_web._survey(code)
    item = db.session.get(Item, item_id)
    if item is None or item.block.survey_id != survey.id or item.type != "guide_question":
        abort(404)
    back = redirect(url_for("editor.edit_item", survey_id=survey.id, item_id=item.id, embed=request.args.get("embed")))
    if request.form.get("action") == "apply":
        chosen = {part: [interview_ai._t(request.form.get(f"{part}{n}"), 300) for n in request.form.getlist(f"take_{part}")
                         if interview_ai._t(request.form.get(f"{part}{n}"), 300)] for part in ("aspects", "keep", "probe")}
        from app.interview import base as interview

        subs = [(interview_ai._t(request.form.get(f"subs{n}"), 300), interview_ai._t(request.form.get(f"subs_when{n}"), 100))
                for n in request.form.getlist("take_subs") if interview_ai._t(request.form.get(f"subs{n}"), 300)]
        if dict(interview.outline(item.block)).get(item) is not None:
            subs = []  # an Unterfrage has none of its own (one level)
        if not any(chosen.values()) and not subs:
            flash(de_en("Nichts ausgewählt; nichts übernommen.", "Nothing selected; nothing accepted."), "warning")
            return back
        step = undo.begin(survey)
        for part, rows in chosen.items():
            if rows:
                interview_ai.add_rows(item, part, rows)
        for text, when in subs:
            interview.add_sub(survey, item, text, when)
        step.done(undo.both("„{code}“ vom KI-Assistenten ergänzt", "“{code}” completed by the AI assistant", code=item.code), item=item.id)
        db.session.commit()
        flash(de_en("Übernommen.", "Accepted."), "success")
        return back
    try:
        found = interview_ai.extend(survey, item)
    except ai.AIError as e:
        flash(str(e), "error")
        return back
    return render_template("interview/ai_extend.html", survey=survey, item=item, found=found, sources=interview_ai._sources())


@bp.route("/<code>/ai/check", methods=["POST"])
@login_required
def review_page(code):
    """A3, from the guide page."""
    from app import undo
    from app.models import Item

    survey = interview_ai_web._survey(code)
    if request.form.get("action") == "apply":
        changes = []
        for n in request.form.getlist("take"):
            item = db.session.get(Item, request.form.get(f"p{n}_item", type=db_id) or 0)
            text = interview_ai._t(request.form.get(f"p{n}_text"), 1000)
            pid = request.form.get(f"p{n}_id", "")
            if item is not None and item.block.survey_id == survey.id and item.type == "guide_question" and text \
                    and interview_ai.part_text(item, pid) is not None:
                changes.append((item, pid, text))
        if not changes:
            flash(de_en("Nichts ausgewählt; nichts übernommen.", "Nothing selected; nothing accepted."), "warning")
            return redirect(url_for("interview.guide", code=survey.code))
        step = undo.begin(survey)
        for item, pid, text in changes:
            interview_ai.set_part(item, pid, text)
        n = len(changes)
        step.done(undo.both("{n} Vorschlag der KI-Prüfung übernommen", "{n} suggestion of the AI check accepted", n=n) if n == 1
                  else undo.both("{n} Vorschläge der KI-Prüfung übernommen", "{n} suggestions of the AI check accepted", n=n),
                  item=changes[0][0].id)
        db.session.commit()
        flash(de_en("{n} Vorschlag übernommen.", "{n} suggestion accepted.", n=n) if n == 1
              else de_en("{n} Vorschläge übernommen.", "{n} suggestions accepted.", n=n), "success")
        return redirect(url_for("interview.guide", code=survey.code))
    try:
        found = interview_ai.review(survey)
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("interview.guide", code=survey.code))
    return render_template("interview/ai_review.html", survey=survey, found=found, sources=interview_ai._sources())


@bp.route("/<code>/ai/part/<which>", methods=["POST"])
@login_required
def form_page(code, which):
    """A4: Kurzfragebogen ("short") or Postskript ("post")."""
    from app import undo
    from app.interview import base as interview

    survey = interview_ai_web._survey(code)
    block = interview.shown_form(survey, which) if which in interview_ai.FORMS else None
    if block is None:
        abort(404)
    if request.form.get("action") == "apply":
        chosen = []
        for n in request.form.getlist("take"):
            kind = request.form.get(f"q{n}_type")
            question = interview_ai._t(request.form.get(f"q{n}_question"))
            options = interview_ai._lines(request.form.get(f"q{n}_options", "").splitlines(), 8)
            if kind in interview_ai.FORM_TYPES and question and not (kind in ("single_choice", "multiple_choice") and len(options) < 2):
                chosen.append({"type": kind, "question": question, "options": options,
                               "left": interview_ai._t(request.form.get(f"q{n}_left"), 80), "right": interview_ai._t(request.form.get(f"q{n}_right"), 80)})
        if not chosen:
            flash(de_en("Nichts ausgewählt; nichts übernommen.", "Nothing selected; nothing accepted."), "warning")
            return redirect(url_for("interview.guide", code=survey.code) + f"#block-{block.id}")
        step = undo.begin(survey)
        interview_ai.add_form_items(survey, block, chosen)
        n = len(chosen)
        step.done(undo.both("{part}: {n} Frage vom KI-Assistenten übernommen", "{part}: {n} question accepted from the AI assistant",
                            part=undo.both(interview.PARTS[which], interview.PARTS_EN[which]), n=n) if n == 1
                  else undo.both("{part}: {n} Fragen vom KI-Assistenten übernommen", "{part}: {n} questions accepted from the AI assistant",
                                 part=undo.both(interview.PARTS[which], interview.PARTS_EN[which]), n=n), block=block.id)
        db.session.commit()
        flash(de_en("{n} Frage übernommen.", "{n} question accepted.", n=n) if n == 1
              else de_en("{n} Fragen übernommen.", "{n} questions accepted.", n=n), "success")
        return redirect(url_for("interview.guide", code=survey.code) + f"#block-{block.id}")
    try:
        found = interview_ai.forms(survey, which)
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("interview.guide", code=survey.code) + f"#block-{block.id}")
    return render_template("interview/ai_forms.html", survey=survey, which=which, part=interview.parts()[which], found=found,
                           sources=interview_ai._sources())


@bp.route("/<code>/ai/categories", methods=["POST"])
@login_required
def categories_page(code):
    """A5, from the export page: definitions for the category system, kept in item.config["category"]."""
    from app import undo
    from app.models import Item

    survey = interview_ai_web._survey(code)
    back = redirect(url_for("interview.export", code=survey.code))
    if request.form.get("action") == "apply":
        changed, step = [], undo.begin(survey)
        for n in request.form.getlist("take"):
            item = db.session.get(Item, request.form.get(f"c{n}_item", type=db_id) or 0)
            if item is None or item.block.survey_id != survey.id or item.type != "guide_question":
                continue
            rids = {rid for rid, _ in item.kind.rows(item, "aspects")}
            aspects = {rid: interview_ai._t(request.form.get(f"c{n}_a_{rid}"), 500) for rid in rids if interview_ai._t(request.form.get(f"c{n}_a_{rid}"), 500)}
            item.config = {**(item.config or {}), "category": {"definition": interview_ai._t(request.form.get(f"c{n}_definition"), 1000),
                                                               "delimit": interview_ai._t(request.form.get(f"c{n}_delimit"), 1000), "aspects": aspects}}
            changed.append(item)
        if not changed:
            flash(de_en("Nichts ausgewählt; nichts übernommen.", "Nothing selected; nothing accepted."), "warning")
            return back
        n = len(changed)
        step.done(undo.both("Kategoriendefinitionen für {n} Leitfrage übernommen", "Category definitions for {n} guide question accepted", n=n)
                  if n == 1 else
                  undo.both("Kategoriendefinitionen für {n} Leitfragen übernommen", "Category definitions for {n} guide questions accepted", n=n),
                  item=changed[0].id)
        db.session.commit()
        flash(de_en("Übernommen; das Kategoriensystem (.qdc) enthält die Definitionen.",
                    "Accepted; the category system (.qdc) contains the definitions."), "success")
        return back
    try:
        found = interview_ai.categories(survey)
    except ai.AIError as e:
        flash(str(e), "error")
        return back
    return render_template("interview/ai_categories.html", survey=survey, found=found, sources=interview_ai._sources())
