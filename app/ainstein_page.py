"""The pages of the AI assistant for planning a study (blueprint "ainstein", experimental): the projects, the
conversation, the canvas, the design and the survey made of it. The projects themselves, the conversation with the
model and the building of the survey stand in app/ainstein.py, which has no pages (architecture review 2026-11-29,
E5)."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from markupsafe import Markup, escape
from app import ai, experimental, people_keys
from app.extensions import db
from app.lang import de_en
from app.models import ResearchProject, User, utcnow
from app import ainstein


bp = Blueprint("ainstein", __name__, url_prefix="/ainstein")


def _get(code, need="edit"):
    """The project, if the signed-in researcher may do `need` with it ("view": open and comment, "edit": talk and
    change, "owner": share and delete); 404 otherwise (also with the feature switched off), so a shared project is
    not given away by a different answer."""
    experimental.require("ainstein")
    project = db.session.scalar(db.select(ResearchProject).filter_by(code=code))
    role = ainstein.role_of(project, current_user) if project is not None else None
    if role is None or (need == "edit" and role == "view") or (need == "owner" and role != "owner"):
        abort(404)
    project.role = role  # for the page
    return project


bp.add_app_template_filter(ainstein.reply_html, "ainstein_reply")


bp.add_app_template_filter(ainstein.box_html, "ainstein_box")


def flash_ai(e, prefix=""):
    """An AI error as a message; its technical reason (e.g. cut off at the length limit) appears on hover over
    "Details"."""
    detail = getattr(e, "detail", "")
    text = escape(prefix + str(e))
    if detail:
        text += Markup(' <abbr class="ai-detail" tabindex="0" title="{}">Details</abbr>').format(detail)
    flash(Markup(text), "error")


def _fetch():
    return request.headers.get("X-Requested-With") == "fetch"


@bp.route("/")
@login_required
def index():
    experimental.require("ainstein")
    return render_template("ainstein/index.html", projects=ainstein.visible_projects(current_user), form={})


@bp.route("/new", methods=["POST"])
@login_required
def create():
    """A new project from a rough idea; the AI opens the conversation right away and gives it a working title (a name
    typed in, e.g. by a script, is kept)."""
    experimental.require("ainstein")
    name, idea = ainstein._line(request.form.get("name"), ainstein.MAX_NAME) or de_en(ainstein.UNTITLED, ainstein.UNTITLED_EN), ainstein._t(request.form.get("idea"), ainstein.MAX_IDEA)
    if len(idea.split()) < ainstein.MIN_IDEA_WORDS:  # a few words give AInstein nothing to work with (Philipp, 2026-10-06)
        flash(de_en("Bitte beschreiben Sie Ihre Projektidee mit mindestens {n} Wörtern; ideal sind über 100.",
                    "Please describe your project idea in at least {n} words; over 100 are ideal.", n=ainstein.MIN_IDEA_WORDS),
              "error")
        return render_template("ainstein/index.html", projects=ainstein.visible_projects(current_user), form=request.form), 400
    project = ResearchProject(user_id=current_user.id, name=name, idea=idea, canvas=None, chat=[], plan=None)
    db.session.add(project)
    db.session.commit()  # saved before the AI is asked: an open write would lock the database meanwhile
    try:
        ainstein._answer(project, ainstein.KICKOFF)
    except ai.AIError as e:
        flash_ai(e, de_en("Das Projekt ist angelegt, AInstein antwortet gerade nicht: ",
                          "The project has been created; AInstein is not answering right now: "))
    return redirect(url_for("ainstein.project", code=project.code))


def _page(project, template, step, **extra):
    """A step of the wizard: the project, its canvas and plan, what the step needs."""
    from app import study_plan

    plan = ainstein.plan_of(project)
    return render_template(f"ainstein/{template}", project=project, step=step, steps=ainstein.steps(), canvas=ainstein.canvas_labels(),
                           boxes=ainstein.canvas_of(project), plan=plan, kinds=ainstein.kinds(), roles=ainstein.roles(), when=ainstein.when_labels(),
                           measures=ainstein.measure_options(plan), toolbox=ainstein._toolbox(page=True), recommended=set(ainstein._recommended()), survey=ainstein.survey_of(project),
                           languages=ainstein.survey_languages(), goals=study_plan.goals(), designs=study_plan.designs(),
                           recruitment=study_plan.recruitment(), reverse=ainstein.reverse_labels(), flags=ainstein.flags,
                           shared_roles=ainstein.shared_roles(), needs=ainstein.sample_needs(plan),
                           minutes=ainstein.plan_minutes(plan), needs_ai=ainstein.needs_ai(plan), **extra)


@bp.route("/<code>")
@login_required
def project(code):
    """Step 1: the conversation with AInstein and the canvas it fills."""
    project = _get(code, "view")
    return _page(project, "project.html", "project", updated=session.pop("ainstein_updated", []))


@bp.route("/<code>/design")
@login_required
def design(code):
    """Step 2: research design, hypotheses, constructs and own scales. The first time (no plan yet) AInstein fills it
    by itself (ainstein.js asks for it as the page opens, with the AI animation); when the canvas has changed since,
    the page says so and offers to fill it anew."""
    project = _get(code, "view")
    plan = ainstein.plan_of(project)
    has_plan = bool(plan["hypotheses"] or plan["constructs"])
    can = project.role != "view" and bool(project.chat or any(b["text"] for b in ainstein.canvas_of(project).values()))
    return _page(project, "design.html", "design", auto_derive=can and not has_plan,
                 stale=can and has_plan and bool(plan["canvas"]) and plan["canvas"] != ainstein.canvas_print(project))


@bp.route("/<code>/completion")
@login_required
def finish(code):
    """Step 3: comments, sharing and the survey."""
    from app import surveys, wizard
    from app.models import WorkGroup, WorkGroupMember

    project = _get(code, "view")
    q = request.args.get("q", "").strip()
    shared = {people_keys.key_for(u) for u in (db.session.get(User, x["user_id"]) for x in project.shares or []
                                                 if x.get("user_id")) if u is not None}
    shared |= {x.get("orcid") for x in project.shares or [] if not x.get("user_id")}
    people = surveys.search_people(q, shared | {people_keys.key_for(current_user)}) \
        if q and project.role == "owner" else None
    from app import orgs

    groups = [g for g in db.session.scalars(db.select(WorkGroup).join(WorkGroupMember).filter(
        WorkGroupMember.user_id == current_user.id).order_by(WorkGroup.name))
        if orgs.same(g, project)] if project.role == "owner" else []  # its organisation's groups only (A8)
    return _page(project, "finish.html", "finish", q=q, people=people, groups=groups,
                 demographics=wizard.demographic_choices())


@bp.route("/<code>/chat", methods=["POST"])
@login_required
def chat(code):
    """The researcher's message and the mentor's answer (JSON for the page's script, else back to the page)."""
    project = _get(code)
    text = ainstein._t(request.form.get("message"), ainstein.MAX_MESSAGE)
    if not text:
        if _fetch():
            return jsonify(error=de_en("Bitte eine Nachricht eingeben.", "Please enter a message.")), 400
        return redirect(url_for("ainstein.project", code=project.code))
    said = ainstein._say(project, "user", text)
    project.updated_at = utcnow()
    db.session.commit()
    try:
        reply, proposals, focus = ainstein._answer(project)
    except ai.AIError as e:
        ainstein._unsay(project, said)  # the page offers the text to send again: stored once only (code review 2026-10-07, G7)
        db.session.commit()
        if _fetch():
            return jsonify(error=str(e), detail=e.detail, messages=len(project.chat or [])), 502
        flash_ai(e)
        return redirect(url_for("ainstein.project", code=project.code) + "#chat")
    ainstein.remember(project)  # every 25 messages, after the answer is stored
    if _fetch():
        return jsonify(reply=str(ainstein.reply_html(reply)), updates=proposals, focus=focus, messages=len(project.chat or []))
    return redirect(url_for("ainstein.project", code=project.code) + "#chat")


@bp.route("/<code>/canvas", methods=["POST"])
@login_required
def canvas(code):
    """Save what the researcher wrote: a box ("box", "text"), and/or what happens to its proposal ("proposal":
    "take" puts it into the box, "drop" discards it); also the project's name and idea."""
    project = _get(code)
    boxes = ainstein.canvas_of(project)
    key = request.form.get("box", "")
    if key in ainstein.BOXES:
        if request.form.get("proposal") == "take":
            boxes[key]["text"] = boxes[key]["proposal"] or boxes[key]["text"]
            boxes[key]["proposal"] = ""
        elif request.form.get("proposal") == "drop":
            boxes[key]["proposal"] = ""
        elif "text" in request.form:
            boxes[key]["text"] = ainstein._t(request.form.get("text"), ainstein.MAX_BOX)
        project.canvas = boxes
    if "name" in request.form and ainstein._line(request.form.get("name"), ainstein.MAX_NAME):
        project.name = ainstein._line(request.form.get("name"), ainstein.MAX_NAME)
    if "idea" in request.form and ainstein._t(request.form.get("idea"), ainstein.MAX_IDEA):
        project.idea = ainstein._t(request.form.get("idea"), ainstein.MAX_IDEA)
    project.updated_at = utcnow()
    db.session.commit()
    if _fetch():
        return jsonify(ok=True, text=boxes[key]["text"] if key in ainstein.BOXES else "")
    return redirect(url_for("ainstein.project", code=project.code) + (f"#box-{key}" if key in ainstein.BOXES else ""))


@bp.route("/<code>/canvas/reconcile", methods=["POST"])
@login_required
def sync(code):
    """A proposal for every box from the whole conversation (the boxes lag behind a long talk); nothing changes
    until the researcher takes a proposal over."""
    project = _get(code)
    if not project.chat:
        flash(de_en("Es gibt noch kein Gespräch, aus dem der Canvas aktualisiert werden könnte.",
                    "There is no conversation yet to update the canvas from."), "warning")
        return redirect(url_for("ainstein.project", code=project.code))
    try:
        data = ainstein._ask(ainstein.SYNC.format(boxes=ainstein._boxes()), ainstein._context(project), purpose="ainstein_chat")
    except ai.AIError as e:
        flash_ai(e)
        return redirect(url_for("ainstein.project", code=project.code))
    proposals = ainstein._proposals(project, data.get("canvas"))
    project.canvas = ainstein._written(ainstein.canvas_of(project), proposals)
    project.updated_at = utcnow()
    db.session.commit()
    if proposals:
        session["ainstein_updated"] = list(proposals)  # the page lights these boxes up once
        flash(de_en("{n} Felder aus dem ganzen Gespräch aktualisiert.", "{n} boxes updated from the whole conversation.",
                    n=len(proposals)), "success")
    else:
        flash(de_en("Der Canvas gibt das Gespräch schon wieder.", "The canvas already reflects the conversation."), "success")
    return redirect(url_for("ainstein.project", code=project.code))


@bp.route("/<code>/plan/derive", methods=["POST"])
@login_required
def derive(code):
    """Hypotheses and constructs from the canvas (replaces the plan; the page asks first if there is one)."""
    project = _get(code)
    if not project.chat and not any(box["text"].strip() for box in ainstein.canvas_of(project).values()):
        if _fetch():
            return jsonify(error=de_en("Bitte zuerst den Canvas füllen.", "Please fill in the canvas first.")), 400
        flash(de_en("Bitte zuerst den Canvas füllen: Die Hypothesen und Konstrukte werden aus ihm abgeleitet.",
                    "Please fill in the canvas first: the hypotheses and constructs are derived from it."), "error")
        return redirect(url_for("ainstein.project", code=project.code))
    toolbox = "\n".join(f"- {key}: {name}: {short}" for key, name, short, _source in ainstein._toolbox()) or "(none)"
    try:
        from app import study_plan

        vocab = lambda d: ", ".join(f'"{k}" ({v})' for k, v in d.items() if k)  # noqa: E731
        instructions = ainstein.PLAN.format(toolbox=toolbox, goals=vocab(study_plan.GOALS), designs=vocab(study_plan.DESIGNS),
                                   recruitment=vocab(study_plan.RECRUITMENT),
                                   iat_rule=ainstein.IAT_RULE)
        data = ainstein._ask(instructions, ainstein._context(project), purpose="ainstein_plan")
    except ai.AIError as e:
        if _fetch():
            return jsonify(error=str(e), detail=e.detail), 502
        flash_ai(e)
        return redirect(url_for("ainstein.design", code=project.code) + "#plan")
    project.plan = {**ainstein._clean_plan(data, {key for key, *_ in ainstein._toolbox()}), "canvas": ainstein.canvas_print(project)}
    project.updated_at = utcnow()
    db.session.commit()
    if _fetch():  # the automatic fill of step 2 (ainstein.js): the page loads anew
        return jsonify(ok=True)
    if not project.plan["hypotheses"] and not project.plan["constructs"]:
        flash(de_en("AInstein hat aus dem Canvas noch keine Hypothesen ableiten können. Bitte Canvas ergänzen oder selbst eintragen.",
                    "AInstein could not derive any hypotheses from the canvas yet. Please add to the canvas or enter them yourself."),
              "warning")
    else:
        flash(de_en("Hypothesen und Konstrukte sind abgeleitet. Bitte prüfen, anpassen und ergänzen.",
                    "Hypotheses and constructs have been derived. Please check, adjust and add to them."), "success")
    return redirect(url_for("ainstein.design", code=project.code) + "#plan")


@bp.route("/<code>/plan", methods=["POST"])
@login_required
def save_plan(code):
    """The edited plan: rows h0, h1 … and c0, c1 …; a row without text is left out, as is one ticked to delete."""
    project = _get(code)
    f = request.form
    toolbox_keys = {key for key, *_ in ainstein._toolbox()}
    before = {c["name"].casefold(): c for c in ainstein.plan_of(project)["constructs"]}  # facets and items stay with the name
    constructs = []
    for n in range(ainstein.MAX_ROWS + 3):
        name = ainstein._line(f.get(f"c{n}_name"), 120)
        if not name or f.get(f"c{n}_delete"):
            continue
        measure = f.get(f"c{n}_measure", "ai")
        try:
            items = min(max(int(f.get(f"c{n}_n", "5")), 3), 10)
        except ValueError:
            items = 5
        spec = ainstein._spec(measure, f.get(f"c{n}_spec"))
        if measure == "agreed" and not spec:
            measure = "ai"
        constructs.append({"name": name, "role": f.get(f"c{n}_role") if f.get(f"c{n}_role") in ainstein.ROLES else "other",
                           "definition": ainstein._line(f.get(f"c{n}_definition"), 400),
                           "when": f.get(f"c{n}_when") if f.get(f"c{n}_when") in ainstein.WHEN else "after",
                           "measure": measure if measure in toolbox_keys or measure in ("", "ai", "agreed", *ainstein.LISTED) else "ai",
                           "spec": spec if measure in ("agreed", *ainstein.LISTED) else "", "n": items,
                           **ainstein.scale_fields(before.get(name.casefold(), {}))})
    hypotheses = []
    for n in range(ainstein.MAX_ROWS + 3):
        text = ainstein._line(f.get(f"h{n}_text"), 600)
        if not text or f.get(f"h{n}_delete"):
            continue
        names = [ainstein._line(x, 120) for x in f.get(f"h{n}_constructs", "").split(",")]
        hypotheses.append({"text": text, "kind": f.get(f"h{n}_kind") if f.get(f"h{n}_kind") in ainstein.KINDS else "correlation",
                           "constructs": [x for x in names if x]})
    project.plan = {"canvas": (project.plan or {}).get("canvas", ""),
                    **ainstein._clean_plan({"goal": f.get("goal"), "design": f.get("design"),
                                   "sample": {"target": f.get("target"), "recruitment": f.get("recruitment"),
                                              "note": f.get("sample_note")}}, toolbox_keys),
                    "intervention": ainstein._line(f.get("intervention"), ainstein.MAX_SPEC), "hypotheses": hypotheses[:ainstein.MAX_ROWS],
                    "constructs": constructs[:ainstein.MAX_ROWS]}
    project.updated_at = utcnow()
    db.session.commit()
    flash(de_en("Plan gespeichert.", "Plan saved."), "success")
    return redirect(url_for("ainstein.design", code=project.code) + "#plan")


@bp.route("/<code>/scales", methods=["POST"])
@login_required
def scales(code):
    """The own scales: save facets, settings and items as edited (s<n>_…), then, with "draft" (a construct's number
    or "all"), word new items: all of a scale that has none, else as many as were deleted or are still missing; the
    items left in the list are kept."""
    project = _get(code)
    plan, f = ainstein.plan_of(project), request.form
    for n, c in enumerate(plan["constructs"]):
        if c["measure"] != "ai" or f"s{n}_points" not in f:
            continue
        items = []
        for i in range(len(c["items"]) + 1):
            text = ainstein._line(f.get(f"s{n}_{i}_text"), 300)
            if text and not f.get(f"s{n}_{i}_delete"):
                items.append({"text": text, "facet": ainstein._line(f.get(f"s{n}_{i}_facet"), 80), "reverse": bool(f.get(f"s{n}_{i}_reverse"))})
        plan["constructs"][n] = {**c, **ainstein.scale_fields({"facets": f.get(f"s{n}_facets", ""), "exclude": f.get(f"s{n}_exclude"),
                                                       "points": f.get(f"s{n}_points"), "reverse": f.get(f"s{n}_reverse"),
                                                       "items": items})}
        try:
            plan["constructs"][n]["n"] = min(max(int(f.get(f"s{n}_n", c["n"])), 3), 10)
        except ValueError:
            pass
    project.plan = plan
    project.updated_at = utcnow()
    db.session.commit()  # saved before the AI is asked
    draft = f.get("draft", "")
    if draft:
        targets = [n for n, c in enumerate(plan["constructs"]) if c["measure"] == "ai" and (draft == "all" or draft == str(n))]
        wanted = {n: max(plan["constructs"][n]["n"] - len(plan["constructs"][n]["items"]), 0) for n in targets}
        names = {n: plan["constructs"][n]["name"] for n in targets}
        try:
            new = ainstein._draft_items(project, plan, wanted)
        except ai.AIError as e:
            flash_ai(e)
            return redirect(url_for("ainstein.design", code=project.code) + "#skalen")
        # the plan as it is now: a co-author may have changed it during the call; only the new items are added, to
        # the construct of the same name (code review 2026-10-15, I6)
        db.session.refresh(project, with_for_update=True)
        plan = ainstein.plan_of(project)
        for n, rows in new.items():
            if n < len(plan["constructs"]) and plan["constructs"][n]["name"] == names[n]:
                have = {i["text"].casefold() for i in plan["constructs"][n]["items"]}
                plan["constructs"][n]["items"] = plan["constructs"][n]["items"] + [r for r in rows if r["text"].casefold() not in have]
        project.plan = plan
        project.updated_at = utcnow()
        db.session.commit()
        if not any(wanted.values()):
            flash(de_en("Die Skalen haben schon so viele Items wie geplant. Zum Ersetzen Items löschen oder die Zahl erhöhen.",
                        "The scales already have as many items as planned. To replace items, delete some or raise the number."),
                  "warning")
        else:
            flash(de_en("{n} neue Items entworfen. Bitte prüfen: nicht validiert, vor dem Start der Feldphase im Pretest erproben.",
                        "{n} new items drafted. Please check them: not validated, try them out in a pretest before fieldwork.",
                        n=sum(len(r) for r in new.values())), "success")
    else:
        flash(de_en("Skalen gespeichert.", "Scales saved."), "success")
    return redirect(url_for("ainstein.design", code=project.code) + "#skalen")


@bp.route("/<code>/survey", methods=["POST"])
@login_required
def make_survey(code):
    """A draft survey from the plan, then on to the editor."""
    from app import constructs, ai_scales, duplicate, flow, items, study_plan, surveys, wizard
    from app.items.base import new_id
    from app.items.consent import ensure_consent_block
    from app.models import Block, Item, Survey

    project = _get(code)
    from app import kind_access

    if not kind_access.may_create(current_user, "survey"):  # the result is a questionnaire
        flash(de_en("Ihr Konto ist für eigene Befragungen nicht freigeschaltet. Bitte wenden Sie sich an einen Admin der Plattform.",
                    "Your account is not enabled for own surveys. Please contact a platform admin."), "error")
        return redirect(url_for("ainstein.finish", code=project.code) + "#befragung")
    plan = ainstein.plan_of(project)
    if any(c.get("measure") in constructs.PERMISSION_REQUIRED for c in plan["constructs"]):
        flash(constructs.permission_notice(), "error")
        return redirect(url_for("ainstein.finish", code=project.code) + "#befragung")
    if not plan["constructs"] and not plan["hypotheses"]:
        flash(de_en("Bitte zuerst Hypothesen und Konstrukte ableiten oder eintragen.",
                    "Please derive or enter hypotheses and constructs first."), "error")
        return redirect(url_for("ainstein.design", code=project.code) + "#plan")
    choice = request.form.get("languages", "de")
    langs = ["de", "en"] if choice == "de+en" else ["en"] if choice == "en" else ["de"]
    try:  # before anything is written: the AI's answers can take a while
        missing_items = {n: max(c["n"] - len(c["items"]), 0) if not c["items"] else 0
                         for n, c in enumerate(plan["constructs"]) if c["measure"] == "ai"}
        for n, rows in ainstein._draft_items(project, plan, missing_items).items():  # scales not worded in AInstein yet
            plan["constructs"][n]["items"] = rows
        agreed = ainstein._build_agreed(project, plan, langs)
        choices = ainstein._build_choices(project, plan)
    except ai.AIError as e:
        flash_ai(e, de_en("Die Fragen konnten nicht entworfen werden: ", "The questions could not be drafted: "))
        return redirect(url_for("ainstein.finish", code=project.code) + "#befragung")

    # the study plan of the survey (app/study_plan.py): goal, design, sample and the hypotheses; which questions
    # measure them is chosen there or in the element editor
    hyps = [{"id": f"a{n}", "text": h["text"], "kind": ainstein.PLAN_KINDS.get(h.get("kind"), h.get("kind"))}
            for n, h in enumerate(plan["hypotheses"], 1)]
    survey = Survey(title=project.name[:300], created_by_id=current_user.id, languages=langs, default_language=langs[0],
                    description=project.idea, research_question=ainstein.research_question(project, plan),
                    study_plan=study_plan.clean({"goal": plan["goal"], "design": plan["design"], "hypotheses": hyps,
                                                 "sample": plan["sample"]}))
    db.session.add(survey)
    surveys._add_member(survey, current_user, current_user.name)
    ensure_consent_block(survey, current_user)
    if survey.consent_item is not None:  # as in the setup wizard: ethics vote ticked
        survey.consent_item.config = {**survey.consent_item.config, "ethics": True}
    chosen = request.form.get("demografie")  # age and sex, or the bundle "Demografie kurz (RatSWD)"
    wizard.add_demographics(survey, chosen if chosen in wizard.DEMOGRAPHIC_CHOICES else "basis")
    missing, used = [], {i.code for b in survey.blocks for i in b.items}
    codes_of = {}  # construct name -> [variable names], for the study plan (also <code>_pre and <code>_post)

    def build(n, c, code):
        """The questions measuring construct c (number n), under the variable name `code`; [] if there are none."""
        if c["measure"] in ainstein.METHODS and n in choices:
            item = ainstein._choice_item(c["measure"], choices[n], langs, code)
        elif c["measure"] == "iat":
            item = ainstein._iat_item(c, langs, code)
        elif c["measure"] in ainstein.METHODS:
            kind = items.get(c["measure"])
            item = Item(type=c["measure"], answer_mode="optional", code=code, config=kind.default_config(),
                        texts={l: kind.default_texts(l) for l in langs})
        elif c["measure"] not in ("", "ai", "agreed") and constructs.get(c["measure"]) is not None:
            kind_key, base, config, texts = constructs.build(c["measure"], langs)
            if code != base:  # _pre, _post or a second copy: its rows take their own variable names
                duplicate.number_rows(kind_key, config, code)
            item = Item(type=kind_key, answer_mode="nudge", config=config, texts=texts, code=code)
        elif c["measure"] == "agreed" and n in agreed:
            made = ainstein._agreed_items(survey, c, agreed[n], code)
            used.update(i.code for i in made)
            return made
        elif c["measure"] == "ai" and c["items"]:
            kind = items.get("likert")
            item = ai_scales.likert_item(survey, f"{c['name']}: {c['definition']}",
                                         [{"reverse": i["reverse"], "text": {l: i["text"] for l in langs}} for i in c["items"]],
                                         code)
            item.config = {**item.config, "points": c["points"], "randomize": c["reverse"] != "none" or item.config["randomize"]}
            for l in langs:
                item.texts[l]["labels"] = kind.default_labels(l, c["points"])
        else:
            return []
        return [item]

    def base_code(c):
        if c["measure"] not in ("", "ai", "agreed", "iat", *ainstein.METHODS) and constructs.get(c["measure"]) is not None:
            return constructs.get(c["measure"]).spec.get("code") or ainstein._code(c["name"], set())
        return ainstein._code(c["name"], set())

    def block(de, en, rows):
        for position, item in enumerate(rows):
            item.position = position
        survey.blocks.append(Block(position=len(survey.blocks), items=rows,
                                   titles={l: de if l.startswith("de") else en for l in langs}))

    order = {role: k for k, (role, *_r) in enumerate(ainstein.BLOCKS)}
    chosen = sorted(enumerate(plan["constructs"]), key=lambda nc: order.get(nc[1]["role"], len(order)))
    # a manipulation is no question: its conditions become blocks, of which each person gets one (a randomization)
    manipulations = [c for _n, c in chosen if c["measure"] == "manipulation" and len(ainstein.conditions_of(c["spec"])) >= 2]
    chosen = [(n, c) for n, c in chosen if c["measure"] != "manipulation"]
    condition_blocks = []  # [(construct, [Block])], wrapped into randomizations after the flush

    def conditions():
        info = items.get("info")
        for c in manipulations:
            made = []
            for name, text in ainstein.conditions_of(c["spec"]):
                note = {l: (f"Bedingung „{name}“: {text}\n\nHier steht, was die Teilnehmenden in dieser Bedingung sehen, "
                            "lesen oder tun (Text, Bild, Video, Link). Bitte ausformulieren." if l.startswith("de") else
                            f"Condition “{name}”: {text}\n\nWhat participants see, read or do in this condition (text, "
                            "image, video, link). Please write it out.") for l in langs}
                block(name, name, [Item(type="info", answer_mode="optional", code=ainstein._unique("stimulus", used),
                                        config=info.default_config(),
                                        texts={l: {**info.default_texts(l), "question": note[l]} for l in langs})])
                made.append(survey.blocks[-1])
            condition_blocks.append((c, made))

    phased = bool(plan["intervention"]) or any(c["when"] == "both" for _n, c in chosen)
    if phased:  # before, the intervention, after: a measure in both gets <code>_pre and <code>_post
        before, after = [], []
        for n, c in chosen:
            base = base_code(c)
            for phase, rows, suffix in (("before", before, "_pre"), ("after", after, "_post")):
                if c["when"] not in (phase, "both"):
                    continue
                made = build(n, c, ainstein._unique(base + suffix if c["when"] == "both" else base, used))
                codes_of.setdefault(c["name"].casefold(), []).extend(i.code for i in made)
                if not made and c["name"] not in missing:
                    missing.append(c["name"])
                rows.extend(made)
        if before:
            block("Vorher", "Before", before)
        if manipulations:  # the conditions take the place of the intervention between the measurements
            conditions()
        kind = items.get("info")
        note = {l: (f"Intervention: {plan['intervention']}\n\n" if plan["intervention"] else "")
                + ("Hier steht, was die Teilnehmenden zwischen den Messungen tun (Anleitung, Link, Hinweis an die "
                   "Versuchsleitung). Bitte ausformulieren." if l.startswith("de") else
                   "Describe here what participants do between the measurements (instructions, link, note for the "
                   "experimenter). Please write it out.") for l in langs}
        if not manipulations:
            block("Intervention", "Intervention",
                  [Item(type="info", answer_mode="optional", code=ainstein._unique("intervention", used), config=kind.default_config(),
                        texts={l: {**kind.default_texts(l), "question": note[l]} for l in langs})])
        if after:
            block("Nachher", "After", after)
    else:  # one block per role; the conditions of a manipulation before the outcomes
        for role, de, en in ainstein.BLOCKS:
            if role == "dv" and manipulations:
                conditions()
            rows = []
            for n, c in chosen:
                if c["role"] != role:
                    continue
                made = build(n, c, ainstein._unique(base_code(c), used))
                codes_of.setdefault(c["name"].casefold(), []).extend(i.code for i in made)
                if not made:
                    missing.append(c["name"])
                rows.extend(made)
            if rows:
                block(de, en, rows)
        if manipulations and not condition_blocks:  # no outcome block came
            conditions()
    if len(survey.blocks) <= 2:  # only consent and demographics: an empty block for the questions, as in the wizard
        survey.blocks.append(Block(position=len(survey.blocks), titles={l: survey.next_block_title() for l in langs}))
    db.session.flush()
    root = flow.normalize(survey)
    rand_codes = {}
    for c, blocks in condition_blocks:  # each person gets one of the conditions, balanced
        ids = {b.id for b in blocks}
        at = next(k for k, child in enumerate(root["children"]) if child.get("block") in ids)
        rand_codes[c["name"].casefold()] = code = ainstein._unique(ainstein._code(c["name"], set()), used)
        node = {"t": "rand", "id": new_id("r"), "code": code, "name": c["name"], "k": 1, "balanced": True,
                "shuffle": False, "children": [{"t": "block", "block": b.id} for b in blocks]}
        root["children"] = [child for child in root["children"] if child.get("block") not in ids]
        root["children"].insert(at, node)
        survey.flow = root
        root = flow.normalize(survey)
    survey.study_plan = ainstein.linked_plan(survey, plan, codes_of, rand_codes)
    survey.setup_step = "sprachen"  # "Einrichtung fortsetzen": languages, team, consent … as for every new survey
    project.survey_id = survey.id
    project.updated_at = utcnow()
    db.session.commit()
    flash(de_en("„{title}“ ist als Entwurf angelegt, mit Forschungsfrage, Hypothesen und Studienplan im Reiter "
                "„Studienplan“. Was die KI formuliert oder nach Absprache gebaut hat, ist als „KI-generiert“ markiert: bitte "
                "jedes Item prüfen. Einwilligung, Sprachen und Beteiligte richten Sie unter „Anlegen fortsetzen“ ein.",
                "“{title}” has been created as a draft, with research question, hypotheses and research plan on the tab “Research plan”. "
                "What the AI worded or built as agreed is marked “AI-generated”: please check every item. You set up "
                "consent, languages and people involved under “Continue setup”.", title=survey.title), "success")
    if len(langs) > 1 and any(c["measure"] == "ai" for c in plan["constructs"]):
        flash(de_en("Die eigenen Skalen stehen in allen Sprachen zunächst im Wortlaut des Gesprächs: bitte unter „Übersetzung“ "
                    "übersetzen.", "The own scales are worded as in the conversation in every language at first: please "
                    "translate them under “Translation”."), "warning")
    if any(c["measure"] in ("conjoint", "acbc", "maxdiff") for c in plan["constructs"]):
        flash(de_en("Wahlexperimente: Merkmale und Stufen (bei MaxDiff die Aussagen) sind aus AInstein übernommen. Den Versuchsplan "
                    "(Aufgaben, Versionen, verbotene Kombinationen) prüfen und erzeugen Sie im Editor.",
                    "Choice experiments: attributes and levels (for MaxDiff the statements) are taken from AInstein. You check "
                    "and generate the experimental design (tasks, versions, prohibited combinations) in the editor."), "warning")
    if condition_blocks:
        flash(de_en("Experiment: Je Bedingung ein Block mit einem Platzhalter für den Stimulus; jede Person bekommt per Zufall eine "
                    "Bedingung (Reiter „Ablauf“). Bitte die Stimuli ausformulieren.",
                    "Experiment: one block per condition with a placeholder for the stimulus; each person gets one condition "
                    "at random (tab “Flow”). Please write out the stimuli."), "warning")
    from app import duration

    flash(de_en("Geschätzte Dauer: {d}.", "Estimated duration: {d}.", d=duration.label(duration.estimate(survey))), "success")
    if missing:
        flash(de_en("Ohne Messung in der Befragung (z. B. eine Gruppe aus der Stichprobe): {names}.",
                    "Without measurement in the survey (e.g. a group from the sample): {names}.",
                    names=", ".join(de_en("„{m}“", "“{m}”", m=m) for m in missing)), "warning")
    return redirect(url_for("editor.index", survey_id=survey.id))


@bp.route("/<code>/share", methods=["POST"])
@login_required
def share(code):
    """Share the project (owner only): with a person ("orcid", "name") or a group of one's own ("group_id"), to read
    and comment ("view") or to work on it ("edit"); "remove" takes a share back by its number."""
    from app.models import WorkGroup, WorkGroupMember

    from app import auth

    project = _get(code, "owner")
    shares, f = list(project.shares or []), request.form
    role = f.get("role") if f.get("role") in ainstein.ROLES_SHARED else "view"
    if f.get("remove", "").isdigit() and int(f["remove"]) < len(shares):
        gone = shares.pop(int(f["remove"]))
        flash(de_en("„{name}“ hat keinen Zugriff mehr.", "“{name}” no longer has access.", name=gone.get("name")), "success")
    elif f.get("orcid"):
        from app import orgs

        orcid = ainstein._line(f.get("orcid"), 19)
        known = people_keys.account(orcid, create=False)
        problem = None if orcid == current_user.orcid else orgs.sharing_refused(current_user, project, orcid)
        # an account for the key only once sharing is allowed: a refused try leaves nothing behind
        person = people_keys.account(orcid, ainstein._line(f.get("name"), 200)) if orcid != current_user.orcid and not problem else None
        if orcid == current_user.orcid or (known is not None and known.id == current_user.id):
            flash(de_en("Das Projekt gehört Ihnen bereits.", "The project already belongs to you."), "warning")
        elif problem or person is None:
            flash(problem or auth.cannot_sign_in(), "error")
        else:
            shares = [x for x in shares if not (x.get("kind") == "person" and people_keys.names(x, person))]
            # an account's name as this person may see it (an organisation that hides names: its label); the name
            # typed only for an iD that has no account yet
            shown = person.display_name if not person.pending else (ainstein._line(f.get("name"), 200) or person.display_name)
            shares.append({"kind": "person", **people_keys.entry_for(person), "name": shown, "role": role})
            flash(de_en("Geteilt mit {name} ({role}).", "Shared with {name} ({role}).", name=shares[-1]["name"],
                        role=ainstein.shared_roles()[role]), "success")
    elif f.get("group_id", "").isdigit():
        group = db.session.get(WorkGroup, int(f["group_id"]))
        mine = db.session.scalar(db.select(WorkGroupMember).filter_by(group_id=int(f["group_id"]), user_id=current_user.id))
        if group is None or mine is None:
            abort(404)
        from app import orgs

        if not orgs.same(group, project):  # only within the project's organisation (app/orgs.py, A8)
            flash(orgs.fenced_out(), "error")
            return redirect(url_for("ainstein.finish", code=project.code) + "#teilen")
        shares = [x for x in shares if not (x.get("kind") == "group" and x.get("group_id") == group.id)]
        shares.append({"kind": "group", "group_id": group.id, "name": group.name, "role": role})
        flash(de_en("Geteilt mit der Gruppe „{name}“ ({role}).", "Shared with the group “{name}” ({role}).", name=group.name,
                    role=ainstein.shared_roles()[role]), "success")
    project.shares = shares or None
    db.session.commit()
    return redirect(url_for("ainstein.finish", code=project.code) + "#teilen")


@bp.route("/<code>/comment", methods=["POST"])
@login_required
def comment(code):
    """A comment on the project or one box of its canvas, by anyone who may open it; "delete" removes one's own (the
    owner may remove any). AInstein sees the comments too."""
    project = _get(code, "view")
    comments, f = list(project.comments or []), request.form
    if f.get("delete"):
        comments = [c for c in comments if not (c.get("id") == f["delete"]
                                                and (people_keys.names(c, current_user) or project.role == "owner"))]
    else:
        text = ainstein._t(f.get("text"), ainstein.MAX_COMMENT)
        if not text:
            flash(de_en("Bitte einen Kommentar eingeben.", "Please enter a comment."), "error")
            return redirect(url_for("ainstein.finish", code=project.code) + "#kommentare")
        import secrets

        comments.append({"id": secrets.token_hex(4), **people_keys.entry_for(current_user), "name": current_user.display_name,
                         "text": text, "box": f.get("box") if f.get("box") in ainstein.BOXES else "", "at": ainstein._now()})
    project.comments = comments[-200:] or None
    db.session.commit()
    return redirect(url_for("ainstein.finish", code=project.code) + "#kommentare")


@bp.route("/<code>/delete", methods=["POST"])
@login_required
def delete(code):
    project = _get(code, "owner")
    name = project.name
    db.session.delete(project)
    db.session.commit()
    flash(de_en("Projekt „{name}“ gelöscht. Eine daraus erstellte Befragung bleibt bestehen.",
                "Project “{name}” deleted. A survey made from it remains.", name=name), "success")
    return redirect(url_for("ainstein.index"))
