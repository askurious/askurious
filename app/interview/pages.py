"""The pages of an interview guide (blueprint "interview"): creating one, the guide, its settings, conducting, printing, the
exports and the versions. What a guide is (its state, blocks, tasks and outline) stands in app/interview/base.py, which
has no pages: the other parts, the exports and the documents read it from there (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import autosave, hosts, settings_page
from app.extensions import db
from app.interview import base as interview
from app.interview import base_web as interview_web
from app.interviewer import interviewer_or_signed_in
from app.lang import de_en, english
from app.models import Survey


bp = Blueprint("interview", __name__, url_prefix="/guide")


# --- creating --------------------------------------------------------------------------------------------------


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    """One page: title, language, research question, target group, mode, template, order (concept 4.1)."""
    from app import surveys
    from app import kind_access_web
    from app.models import utcnow

    refused = kind_access_web.creation_refused(current_user, "interview")  # says why
    if refused:
        return refused
    if request.method == "POST":
        lang = request.form.get("language", "de")
        lang = lang if lang in surveys.LANGUAGE_NAMES else "de"
        key = request.form.get("template") if request.form.get("template") in interview.TEMPLATES else "leer"
        from app.timeutil import fmt

        # unnamed: named in the researcher's language (UI/UX audit 2026-10-07, W116)
        title = (" ".join(request.form.get("title", "").split())[:300]
                 or de_en("Interviewleitfaden {d}", "Interview guide {d}", d=fmt(utcnow(), False, "en" if english() else "de")))
        order = request.form.get("order") if request.form.get("order") in interview.ORDERS else "free"
        st = {**interview.DEFAULTS, "template": key, "order": order,
              "target": request.form.get("target") if request.form.get("target") in interview.TARGETS else "",
              "mode": request.form.get("mode") if request.form.get("mode") in interview.MODES else "praesenz"}
        survey = Survey(title=title, created_by_id=current_user.id,
                        languages=[lang], default_language=lang, language_choice=False, interview=st,
                        research_question=request.form.get("research_question", "").strip()[:3000],
                        erase_code=False, retention=None, setup_step="studienplan")  # on into the setup wizard
        from app import study_plan
        from app.diary.base import _project_fields

        survey.study_plan = study_plan.start_plan(request.form, lang)  # the country from the language (DDI)
        _project_fields(survey, request.form)
        db.session.add(survey)
        surveys._add_member(survey, current_user, current_user.name)
        db.session.flush()
        short_when = interview.build_template(survey, key)
        survey.interview = {**st, "short": short_when}
        interview.reflow(survey)
        db.session.commit()
        flash(de_en("Interviewleitfaden angelegt.", "Interview guide created."), "success")
        # on into the setup wizard; its overview offers the AI assistant (concept 7.3; Ralf 2026-10-27: no AI exit
        # halfway, so "then=ki" of an old page also continues in the wizard)
        return redirect(url_for("wizard.step", survey_id=survey.id, key="studienplan"))
    from app import wizard
    from app import wizard_web

    return render_template("interview/new.html", templates=interview.template_names(), orders=interview.orders(), targets=interview.targets(), modes=interview.modes(),
                           languages=surveys.LANGUAGE_NAMES, sources=interview.template_sources(), starts=wizard.starts("leitfaden"),
                           start=wizard_web.start_of(), steps=wizard.steps("interview"), index=0, survey=None,
                           form=request.form)


# --- the guide -------------------------------------------------------------------------------------------------


@bp.route("/<code>")
@login_required
def guide(code):
    survey = interview_web._survey(code)
    chosen = request.args.get("item", type=int)
    items = {i.id: i for b in survey.blocks for i in b.items}
    from app.interview import gate as interview_gate
    from app.interview import tasks as interview_tasks

    return render_template("interview/guide.html", survey=survey, st=interview.state(survey), rows=interview.ordered_blocks(survey), gate=interview_gate,
                           outline=interview.outline, subs_of=interview.subs_of, task_owner=interview.task_owner, members_of=interview.members_of, is_task=interview.is_task,
                           task_kind=interview_tasks.kind_name, task_at=interview.task_at, task_types=interview.task_types(),
                           parts=interview.parts(), addable=interview.addable, planned=interview.planned_minutes, selected=items.get(chosen),
                           total=sum(interview.planned_minutes(b) for b in interview.guide_blocks(survey)),
                           editable=survey.can(current_user, "editor") and survey.is_editable)


@bp.route("/<code>/control", methods=["POST"])
@login_required
def control(code):
    """Themenblöcke: add, rename, move up or down or by dragging (place); Kurzfragebogen and Postskript removed
    (remove_part). Elements are added, moved and deleted by the element editor's
    routes (editor.add_item, place_item, delete_item), blocks deleted by editor.delete_block."""
    from app import undo

    survey = interview_web._survey(code, need="editor")
    if not survey.is_editable:
        abort(400)
    action = request.form.get("action", "")
    block = next((b for b in survey.blocks if b.id == request.form.get("block", type=int)), None)
    guide_block = block is not None and interview.part(block) == "guide"
    step = undo.begin(survey)
    if action == "add_block":
        return _block_added(survey, step)
    if action == "rename_block" and block is not None:
        return _block_renamed(survey, block, step)
    if action == "block_gate" and guide_block:
        return _block_gate(survey, block, step)
    if action == "remove_part" and request.form.get("part") in ("short", "post"):
        return _part_removed(survey, request.form["part"], step)
    if action in interview.SUB_ACTIONS:
        return _item_of_guide(survey, action, step)
    if action in ("up", "down") and guide_block:
        return _block_moved(survey, block, action == "up", step)
    if action == "place" and guide_block:
        return _block_placed(survey, block, step)
    abort(400)


def _guide(survey, block=None):
    """Back to the guide, at a block if one is named."""
    return url_for("interview.guide", code=survey.code) + (f"#block-{block.id}" if block is not None else "")


def _block_added(survey, step):
    from app import undo

    new, n = interview.add_guide_block(survey)
    step.done(undo.both("Themenblock {n} hinzugefügt", "Topic block {n} added", n=n), block=new.id)
    db.session.commit()
    return redirect(_guide(survey, new))


def _block_renamed(survey, block, step):
    from app import undo

    title = " ".join(request.form.get("title", "").split())[:200]
    if title:
        interview.rename_block(survey, block, title)
        step.done(undo.both("Block in „{title}“ umbenannt", "Block renamed to “{title}”", title=title), block=block.id)
    db.session.commit()
    return redirect(_guide(survey))


def _block_gate(survey, block, step):
    """ "Nur stellen, wenn …" of a Themenblock (app/interview/gate.py): a concrete question of a Leitfrage of an
    earlier block or the Kurzfragebogen before the conversation; anything else is refused."""
    from app import undo
    from app.interview import gate as interview_gate

    gate, refused = interview_gate.read(survey, block, request.form.get("gate", ""))
    if refused:
        flash(interview_gate.refused_text(), "error")
    else:
        interview_gate.keep(block, gate)
        step.done(undo.both("Filter von „{title}“ geändert", "Filter of “{title}” changed", title=block.title()), block=block.id)
    db.session.commit()
    return redirect(_guide(survey, block))


def _part_removed(survey, which, step):
    """The Kurzfragebogen or the Postskript removed from the guide as a whole (user feedback 2026-11-10: every
    template brings both, and only their questions could be deleted). The same as switching it off under
    "Einstellungen": its block stays hidden with its questions, switching it on again shows them again;
    "Rückgängig" takes it back at once."""
    from app import undo

    if interview.shown_form(survey, which) is not None:
        interview.switch_off(survey, which)
        step.done(undo.both("{part} entfernt", "{part} removed", part=undo.Label(interview.PARTS[which], interview.PARTS_EN[which])))
        db.session.commit()
        flash(de_en("„{part}“ entfernt. Unter „Einstellungen“ lässt er sich wieder einschalten, mit seinen Fragen.",
                    "“{part}” removed. It can be switched on again under “Settings”, with its questions.",
                    part=interview.parts()[which]), "undo")
        return redirect(_guide(survey))
    db.session.commit()
    return redirect(_guide(survey))


def _item_of_guide(survey, action, step):
    item = next((i for b in survey.blocks for i in b.items if i.id == request.form.get("item", type=int)), None)
    if item is None or interview.part(item.block) != "guide":
        abort(400)
    return _item_action(survey, item, action, step)


def _block_moved(survey, block, up, step):
    from app import undo

    if interview.move_block(survey, block, up):
        step.done(undo.both("Themenblock „{title}“ verschoben", "Topic block “{title}” moved", title=block.title()),
                  block=block.id)
    db.session.commit()
    return redirect(_guide(survey, block))


def _block_placed(survey, block, step):
    """Dragged by its handle (live_manage.js): before or after another Themenblock. editor.place_block stays closed
    to a guide (CLOSED_EDITOR_PAGES); the drag went there and was refused with 404 (Ralf, 2026-10-20)."""
    from app import undo

    blocks = interview.guide_blocks(survey)
    target = next((b for b in blocks if b.id == request.form.get("target", type=int)), None)
    if target is None:
        abort(400)
    if target is not block:
        interview.place_block(survey, block, target, before=request.form.get("mode") == "before")
        step.done(undo.both("Themenblock „{title}“ verschoben", "Topic block “{title}” moved", title=block.title()),
                  block=block.id)
    db.session.commit()
    return redirect(_guide(survey, block))


def _item_action(survey, item, action, step):
    """An element of a Themenblock: indent as an Unterfrage or back, move with its Unterfragen, add an Unterfrage to
    it, delete it (its Unterfragen stand as Leitfragen then, E4). The list of the guide shows the buttons."""
    from app import trash, undo

    block, back = item.block, url_for("interview.guide", code=survey.code, item=item.id)
    rows = [i for i in block.items if i.type != "page_break"]
    breaks = [i for i in block.items if i.type == "page_break"]
    above = dict(interview.outline(block))
    if action == "indent":
        at = rows.index(item)
        if item.type == "guide_question" and above[item] is None and at > 0 and rows[at - 1].type == "guide_question":
            interview._set_sub(item, True)
            step.done(undo.both("„{code}“ als Unterfrage eingerückt", "“{code}” indented as a sub-question", code=item.code),
                      item=item.id)
    elif action == "outdent":
        if interview.is_sub(item):
            interview._set_sub(item, False)
            step.done(undo.both("„{code}“ ausgerückt", "“{code}” outdented", code=item.code), item=item.id)
    elif action in ("item_up", "item_down"):
        groups = interview.units(block)
        if above[item] is not None or item.id in interview.task_owner(block):
            # an Unterfrage moves among the Unterfragen of its Leitfrage, a task among them and its other tasks
            group = next(u for u in groups if item in u)
            at = group.index(item)
            other = at - 1 if action == "item_up" else at + 1
            if 1 <= other < len(group):
                group[at], group[other] = group[other], group[at]
        else:
            at = next(n for n, u in enumerate(groups) if u[0] is item)
            other = at - 1 if action == "item_up" else at + 1
            if 0 <= other < len(groups):
                groups[at], groups[other] = groups[other], groups[at]
        interview._arrange({block: [i for u in groups for i in u] + breaks})
        step.done(undo.both("„{code}“ verschoben", "“{code}” moved", code=item.code), item=item.id)
    elif action == "add_sub":
        main = above[item] or item
        if main.type != "guide_question":
            abort(400)
        new = interview.add_sub(survey, main)
        step.done(undo.both("Unterfrage zu „{code}“ hinzugefügt", "Sub-question to “{code}” added", code=main.code), item=new.id)
        back = url_for("interview.guide", code=survey.code, item=new.id, neu=1)
        item = new
    elif action == "delete_item":
        for sub in interview.subs_of(block).get(item.id, []):  # E4: they stand as Leitfragen of their own
            interview._set_sub(sub, False)
        kept = trash.put(item)
        block.items.remove(item)
        for n, row in enumerate(block.items):
            row.position = n
        step.done(undo.both("„{code}“ gelöscht", "“{code}” deleted", code=item.code), item=item.id, block=block.id)
        if kept:
            flash(de_en("„{code}“ ist gelöscht; „Rückgängig“ bringt es zurück.", "“{code}” is deleted; “Undo” brings it back.",
                        code=item.code), "undo")
        interview.settle(block)
        db.session.commit()
        return redirect(url_for("interview.guide", code=survey.code))
    interview.settle(block)
    db.session.commit()
    return redirect(back + f"#item-{item.id}")


@bp.route("/<code>/items/<int:item_id>/place", methods=["POST"])
@login_required
def place_item(code, item_id):
    """Drag and drop in the guide's list: an element to `position` (among the other rows) of block `block_id`. A
    Leitfrage takes its Unterfragen along; a Leitfrage dropped between a Leitfrage and its Unterfragen or between two
    Unterfragen becomes an Unterfrage, one dropped elsewhere a Leitfrage (Ralf 2026-10-18)."""
    from app import undo

    survey = interview_web._survey(code, need="editor")
    if not survey.is_editable:
        abort(400)
    item = next((i for b in survey.blocks for i in b.items if i.id == item_id), None)
    target = next((b for b in survey.blocks if b.id == request.form.get("block_id", type=int)), None)
    if item is None or target is None:
        abort(404)
    if not interview.may_add(survey, target, item.type):
        flash(de_en("„{kind}“ gehört nicht in „{block}“.", "“{kind}” does not belong in “{block}”.", kind=item.kind.label,
                    block=target.title() or de_en("diesen Block", "this block")), "error")
        return redirect(url_for("interview.guide", code=survey.code))
    source = item.block
    unit = next(u for u in interview.units(source) if item in u) if interview.part(source) == "guide" else [item]
    if unit[0] is not item:
        unit = [item]  # an Unterfrage moves alone
    onto = request.form.get("onto", type=int)
    if onto:
        return _place_onto(survey, item, unit, source, target, onto)
    shown = [i for i in target.items if i.type != "page_break" and i is not item]
    pos = max(0, min(request.form.get("position", type=int) or 0, len(shown)))
    before, after = (shown[pos - 1] if pos else None), (shown[pos] if pos < len(shown) else None)
    if before in unit[1:]:  # dropped among its own Unterfragen: nothing changes
        return redirect(url_for("interview.guide", code=survey.code, item=item.id) + f"#item-{item.id}")
    step = undo.begin(survey)
    belongs = dict(interview.outline(target))
    if item.type == "guide_question" and interview.part(target) == "guide":
        interview._set_sub(item, bool(before is not None and before.type == "guide_question" and after is not None
                            and after not in unit and belongs.get(after) is not None))
    rest = [i for i in target.items if i.type != "page_break" and i not in unit]
    at = rest.index(before) + 1 if before is not None else 0
    plan = {target: rest[:at] + unit + rest[at:] + [i for i in target.items if i.type == "page_break"]}
    if source is not target:
        plan[source] = [i for i in source.items if i not in unit]
    interview._arrange(plan)
    for block in plan:
        if interview.part(block) == "guide":
            interview.settle(block)
    step.done(undo.both("„{code}“ verschoben", "“{code}” moved", code=item.code), item=item.id)
    db.session.commit()
    return redirect(url_for("interview.guide", code=survey.code, item=item.id) + f"#item-{item.id}")


def _place_onto(survey, item, unit, source, target, onto):
    """A Leitfrage dropped onto the middle of another one (`onto`, Ralf 2026-10-18): it becomes an Unterfrage of it,
    after its last Unterfrage; dropped onto an Unterfrage, an Unterfrage of the same Leitfrage right after that one. Its
    own Unterfragen come along as Unterfragen of the new Leitfrage too (one level only, as with → Einrücken)."""
    from app import undo

    back = url_for("interview.guide", code=survey.code, item=item.id) + f"#item-{item.id}"
    rows = [i for i in target.items if i.type != "page_break"]
    on = next((i for i in rows if i.id == onto), None)
    if on is None or on in unit or item.type != "guide_question" or interview.part(target) != "guide":
        abort(400)
    belongs = dict(interview.outline(target))
    main = belongs.get(on) or on
    if main.type != "guide_question" or main in unit:
        abort(400)
    group = next(u for u in interview.units(target) if u[0] is main)
    last = on if belongs.get(on) is not None else group[-1]
    if last in unit:  # its own Unterfrage was the last one: place after the one before it
        last = [i for i in group if i not in unit][-1]
    step = undo.begin(survey)
    for moved in unit:
        interview._set_sub(moved, True)
    rest = [i for i in rows if i not in unit]
    at = rest.index(last) + 1
    plan = {target: rest[:at] + unit + rest[at:] + [i for i in target.items if i.type == "page_break"]}
    if source is not target:
        plan[source] = [i for i in source.items if i not in unit]
    interview._arrange(plan)
    for block in plan:
        if interview.part(block) == "guide":
            interview.settle(block)
    step.done(undo.both("„{code}“ als Unterfrage zu „{main}“ verschoben", "“{code}” moved as a sub-question to “{main}”",
                        code=item.code, main=main.code), item=item.id)
    db.session.commit()
    return redirect(back)


# --- settings --------------------------------------------------------------------------------------------------


@bp.route("/<code>/settings", methods=["GET", "POST"])
@login_required
@autosave.aware
def settings(code):
    from app import edit_guard, surveys

    survey = interview_web._survey(code)
    if request.method == "GET":
        q = request.args.get("q", "").strip()  # co-owners invited by ORCID iD, as for a survey (surveys/_members.html)
        results = surveys._search_people(q, survey) if q and survey.can(current_user, "admin") else None
        return render_template("interview/settings.html", survey=survey, st=interview.state(survey), q=q, results=results,
                               sums=settings_page.basic_summaries(survey),
                               targets=interview.targets(), modes=interview.modes(), orders=interview.orders(), shorts=interview.shorts(), audio_keep=interview.audio_keeps(),
                               data_keep=interview.data_keeps(), short_items=interview._short_items(survey), prefixes=__import__("app.interview.data", fromlist=["prefixes"]).prefixes())
    survey = interview_web._survey(code, need="admin")  # settings are the admins' (concept 5, decision I12)
    which = request.form.get("part", "")
    section = {"titel": "meta", "interview": "interview"}.get(which)
    if section is None:
        abort(400)
    conflict = surveys._settings_conflict(survey, section)
    back = redirect(url_for("interview.settings", code=survey.code) + f"#{which}")
    if which == "titel":
        title = " ".join(request.form.get("title", "").split())[:300]
        if not title:
            db.session.rollback()
            flash(de_en("Der Titel darf nicht leer sein.", "The title must not be empty."), "error")
            return back
        survey.title = title
        survey.research_question = request.form.get("research_question", "").strip()[:3000]
    else:
        st = interview.state(survey)
        form = request.form
        st.update(target=form.get("target") if form.get("target") in interview.TARGETS else "",
                  mode=form.get("mode") if form.get("mode") in interview.MODES else st["mode"],
                  order=form.get("order") if form.get("order") in interview.ORDERS else st["order"],
                  short=form.get("short") if form.get("short") in interview.SHORT else st["short"],
                  post=bool(form.get("post")), audio=bool(form.get("audio")),
                  audio_keep=form.get("audio_keep") if form.get("audio_keep") in interview.AUDIO_KEEP else st["audio_keep"],
                  data_keep=form.get("data_keep") if form.get("data_keep") in interview.DATA_KEEP else st["data_keep"],
                  prefix=form.get("prefix") if form.get("prefix") in ("I", "E", "P", "B") else st["prefix"])
        if "head_title" in form:
            codes = {i.code for i in __import__("app.interview.data", fromlist=["form_items"]).form_items(survey, "short")}
            st.update(head_title=" ".join(form.get("head_title", "").split())[:120],
                      **{k: form.get(k) if form.get(k) in codes else "" for k in ("head_job", "head_age", "head_gender")})
        survey.interview = st
        last = max((b.position for b in survey.blocks), default=-1)
        if st["short"] != "off" and interview.form_block(survey, "short") is None:  # switched on again: an empty part
            interview._add_block(survey, "Kurzfragebogen", "short", last + 1)
            last += 1
        if st["post"] and interview.form_block(survey, "post") is None:
            interview._add_block(survey, "Postskript", "post", last + 1)
        interview.reflow(survey)
    if conflict:
        return edit_guard.show_again(lambda: settings(survey.code))
    from app import undo

    surveys._settings_saved(survey, section, name={"titel": undo.both("Titel und Forschungsfrage", "Title and research question"),
                                                   "interview": undo.both("Interview", "Interview")}[which])
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


@bp.route("/<code>/export")
@login_required
def export(code):
    from app import qdc
    from app.interview import versions as interview_versions

    from app.interview import tasks as interview_tasks

    survey = interview_web._survey(code)
    trials = request.args.get("probe") == "1"  # the interviews' downloads with the trial interviews too
    return render_template("interview/export.html", survey=survey, documents=interview.documents(survey), day=interview.day_text,
                           trials=trials, has_tasks=bool(interview_tasks.tasks(survey)),
                           versions=interview_versions.listing(survey), notes=interview_versions.notes(),
                           material_licenses=interview_versions.MATERIAL_LICENSES,
                           editable=survey.can(current_user, "editor"), zenodo_targets=_zenodo_targets(survey),
                           may_delete=survey.can(current_user, "admin"),
                           sources=[(de_en("Kategoriensystem", "Category system"), [qdc.KUCKARTZ, qdc.REFI])],
                           coding_projects=interview._coding_projects(survey))


@bp.route("/<code>/print")
@login_required
def print_view(code):
    """The guide to print or save as PDF from the browser (Ralf, 2026-10-04: "auch als pdf"); no PDF library."""
    from app.models import utcnow
    from app.timeutil import to_local

    survey = interview_web._survey(code)
    st = interview.state(survey)
    return render_template("interview/print.html", survey=survey, rows=interview.ordered_blocks(survey), runs=interview.guide_runs, parts=interview.parts(),
                           gate=__import__("app.interview.gate", fromlist=["line"]),
                           leads=__import__("app.interview.gate", fromlist=["numbers"]).numbers(survey),
                           outline=interview.outline, task_item_types=interview.TASK_ITEM_TYPES,
                           task_kind=__import__("app.interview.tasks", fromlist=["kind_name"]).kind_name,
                           planned=interview.planned_minutes, total=sum(interview.planned_minutes(b) for b in interview.guide_blocks(survey)),
                           order=interview.orders()[st["order"]][0], today=interview.day_text(f"{to_local(utcnow()):%Y-%m-%d}"), sources=interview.guide_sources(survey))


def _zenodo_targets(survey):
    """[(target, label)] the admin may send a version to: only connected accounts (no block for a service not set up)."""
    from app import zenodo_auth

    if not survey.can(current_user, "admin"):
        return []
    return [(t, label) for t, label in (("zenodo", "Zenodo"), ("sandbox", de_en("Zenodo-Sandbox (Test)", "Zenodo sandbox (test)")))
            if zenodo_auth.available(t) and zenodo_auth.connection(current_user, t) is not None]


@bp.route("/<code>/export/category-system.qdc")
@login_required
def export_qdc(code):
    import io

    from app import qdc

    survey = interview_web._survey(code)
    return send_file(io.BytesIO(qdc.build(survey)), as_attachment=True, mimetype="application/xml",
                     download_name=f"kategoriensystem-{survey.code}.qdc")


@bp.route("/<code>/versions", methods=["POST"])
@login_required
def version_new(code):
    """Fassung festhalten (app/interview/versions.py): the role "Bearbeiten" may (concept 5)."""
    from app.interview import versions as interview_versions

    survey = interview_web._survey(code, need="editor")
    try:
        entry = interview_versions.freeze(survey, request.form.get("note", ""), request.form.get("text", ""),
                                          current_user.name or "unbekannt",
                                          licence=request.form.get("material_license", ""),
                                          confirmed=request.form.get("material_rights_confirm") == "1",
                                          third_party=request.form.get("material_third_party", ""))
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("interview.export", code=survey.code) + "#fassungen")
    db.session.commit()
    flash(de_en("Fassung {n} festgehalten.", "Revision {n} recorded.", n=entry["n"]), "success")
    from app import coscine

    done = coscine.auto_store(survey, f"fassung:{entry['name']}")  # optional, off unless ticked
    if done:
        flash(done[1], "success" if done[0] else "warning")
    return redirect(url_for("interview.export", code=survey.code) + "#fassungen")


@bp.route("/<code>/versions/<name>/zenodo", methods=["POST"])
@login_required
def version_zenodo(code, name):
    """A version as a draft on Zenodo (decision I10): the admins, through their connected account; Askurious never
    publishes, the researchers publish on Zenodo, which issues the DOI ("Stand abrufen" reads it back)."""
    from app import zenodo, zenodo_auth
    from app.interview import versions as interview_versions

    survey = interview_web._survey(code, need="admin")
    back = redirect(url_for("interview.export", code=survey.code) + "#fassungen")
    st = interview.state(survey)
    version = next((v for v in st["versions"] if v.get("name") == name), None)
    found = interview_versions.path(survey, name)
    if version is None or found is None:
        abort(404)
    target = request.form.get("target") if request.form.get("target") in zenodo.URLS else "zenodo"
    if request.form.get("action") != "refresh":
        try:
            zenodo.guide_metadata(survey, version)  # no OAuth refresh or draft replacement before validation
            interview_versions.verify_material_license(version, found)
        except zenodo.ZenodoError as e:
            flash(str(e), "error")
            return back
    token = zenodo_auth.access_token(current_user, target) if zenodo_auth.available(target) else None
    if not token:
        flash(de_en("Bitte zuerst unter „Konto › Verbindungen“ „Mit Zenodo verbinden“.", "Please first choose “Connect to Zenodo” under “Account › Connections”."),
              "error")
        return back
    try:
        client = zenodo.Client(token, target)
        if request.form.get("action") == "refresh":
            got = zenodo.refresh_guide(client, version)
            flash(de_en("Auf Zenodo veröffentlicht. DOI: {doi}", "Published on Zenodo. DOI: {doi}", doi=got.get("doi"))
                  if got["state"] == "published" else de_en("Auf Zenodo noch ein Entwurf.", "Still a draft on Zenodo."), "success")
        else:
            got = zenodo.upload_guide(survey, client, version, found)
            flash(de_en("Fassung {n} als Entwurf auf Zenodo angelegt. Bitte dort prüfen und veröffentlichen; erst dann wird "
                        "die DOI vergeben.", "Revision {n} created as a draft on Zenodo. Please check and publish it there; "
                        "only then is the DOI assigned.", n=version["n"]), "success")
    except zenodo.ZenodoError as e:
        flash(str(e), "error")
        return back
    survey.interview = {**st, "versions": [{**v, "zenodo": got} if v.get("name") == name else v for v in st["versions"]]}
    db.session.commit()
    return back


@bp.route("/<code>/versions/<name>")
@login_required
def version_file(code, name):
    from app.interview import versions as interview_versions

    survey = interview_web._survey(code)
    found = interview_versions.path(survey, name)
    if found is None:
        abort(404)
    return send_file(found, as_attachment=True, mimetype="application/zip", download_name=f"{survey.code}-{name}")


@bp.route("/<code>/export/<kind>.docx")
@login_required
def export_docx(code, kind):
    import re
    import io

    from app.interview import docx as interview_docx

    survey = interview_web._survey(code)
    if kind not in interview.documents(survey):
        abort(404)
    data = interview_docx.build(survey, kind)
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", survey.code)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"{kind}-{name}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@bp.route("/interview-sw.js")
@hosts.link_page
def interview_sw():
    """The service worker of the interview view (app/static/interview-sw.js, offline G): served from /guide/ so that
    its scope may be the page of one interview (/guide/<code>/conversation); the browser asks for it again on every
    visit (no-cache), so a new version takes over at once. Code only, nothing of an interview."""
    import os

    from flask import current_app

    res = send_file(os.path.join(current_app.static_folder, "interview-sw.js"), mimetype="text/javascript", max_age=0)
    res.headers["Cache-Control"] = "no-cache"
    return res


@bp.route("/<code>/conversation")
@interviewer_or_signed_in
def conduct(code):
    """Without ?interview: nothing is stored (the ticks live in the browser tab). With ?interview=<id> (
    "Interviews erheben", app/interview/data.py) the view saves that interview as it goes. An interviewer with a
    personal link (app/interviewer.py) opens only an interview of their own."""
    from app import interviewer
    from app.interview import data as interview_data
    from app.interview import data_web as interview_data_web

    rid = request.args.get("interview", type=int)
    row = record = None
    survey = interviewer.guide(code)
    if current_user.is_authenticated and survey.can(current_user, "viewer"):
        survey = interview_web._survey(code)
        if rid and survey.can(current_user, "editor"):
            row = interview_data_web._interview(survey, rid)
    elif rid and interviewer.current(survey) is not None:
        survey, row = interviewer.row_for(code, rid)
    elif current_user.is_authenticated:
        survey = interview_web._survey(code)  # the refusal a researcher without a role got before
    else:
        abort(404)
    if row is not None:
        record = interview_data.record(survey, row)
    return interview.conduct_page(survey, row, record)


@bp.before_app_request
def _guard():
    return interview_web.guard()
