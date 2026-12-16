"""The pages of "Interviews kodieren" that are not a part of their own (blueprint "transcript_coding"): the projects,
their members and settings, the category system and its proposals. The analyses, the category system and the rights
stand in app/transcript_coding/base.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app import autosave
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en, de_en_n
from app.models import CodingCategory, CodingEvent, CodingMember, CodingMemo, CodingProject
from app.transcript_coding import base as transcript_coding
from app.transcript_coding import qdc_import as transcript_coding_qdc

bp = Blueprint("transcript_coding", __name__, url_prefix="/guide")


def promote(project, cat, who):
    """The team takes a candidate on as a main category."""
    if not who.team or cat.kind != CodingCategory.CANDIDATE:
        abort(404)
    before = transcript_coding._state(cat)
    cat.kind = CodingCategory.MAIN
    transcript_coding._event(project, who, "promoted", cat, {"before": before, "after": transcript_coding._state(cat)})


def decide(project, event, who, accept):
    """Take on or decline a proposal: the team, with `coders_decide` also the author (transcript_coding.may_decide)."""
    cat = db.session.get(CodingCategory, event.category_id) if event.category_id else None
    if cat is None or cat.project_id != project.id or event.kind != "proposal" or event.status != "open":
        abort(404)
    if not transcript_coding.may_decide(project, cat, who, event):
        abort(403)
    if accept:
        data = event.data or {}
        if cat.removed_at is not None or cat.merged_into is not None:
            problem = de_en("Die Kategorie gibt es nicht mehr.", "The category no longer exists.")
        elif data.get("remove"):  # with the passages of others, proposed by the author
            problem = transcript_coding.remove(project, cat, who, passages=True)
        elif data.get("move"):  # a proposed move (setting `guarded`)
            problem = transcript_coding.move(project, cat, who, data["move"].get("parent"))
        elif data.get("merge"):  # a proposed merge
            from app.transcript_coding.review_web import merge

            target = db.session.get(CodingCategory, data["merge"].get("target") or 0)
            if target is None or target.project_id != project.id or target.removed_at or target.merged_into:
                return de_en("Die Zielkategorie gibt es nicht mehr.", "The target category no longer exists.")
            problem = merge(project, cat, target, who, event.reason,
                            dict(data["merge"].get("values") or {}) or None)
        else:
            problem = transcript_coding.change(project, cat, who, dict(data.get("proposed") or {}))
        if problem:
            return problem
    event.status = "accepted" if accept else "declined"
    transcript_coding._event(project, who, "accepted" if accept else "declined", cat, reply_to=event.id)
    return None


def add_member(project, kind, by, user=None, group=None, access=None, role=CodingMember.CODER):
    """A person or a group as member with the role "Kodieren" or "Lesen", or an interviewer link (always
    "Kodieren"); returns a problem or None."""
    role = role if role in transcript_coding.ROLES and kind != CodingMember.INTERVIEWER else CodingMember.CODER
    if kind == CodingMember.PERSON:
        if user is None:
            return de_en("Diese Person ist nicht bekannt.", "This person is not known.")
        if db.session.scalar(db.select(CodingMember.id).filter_by(project_id=project.id, kind=kind, user_id=user.id)):
            return de_en("{name} ist hier schon Mitglied.", "{name} is already a member here.", name=user.display_name)
        row = CodingMember(project_id=project.id, kind=kind, user_id=user.id)
    elif kind == CodingMember.GROUP:
        if group is None:
            return de_en("Diese Gruppe ist nicht bekannt.", "This group is not known.")
        if db.session.scalar(db.select(CodingMember.id).filter_by(project_id=project.id, kind=kind, group_id=group.id)):
            return de_en("Die Gruppe {name} ist hier schon Mitglied.", "The group {name} is already a member here.", name=group.name)
        row = CodingMember(project_id=project.id, kind=kind, group_id=group.id)
    elif kind == CodingMember.INTERVIEWER:
        if access is None or access.survey_id != project.survey_id:
            abort(404)
        if transcript_coding.interviewer_member(project, access) is not None:
            return None
        row = CodingMember(project_id=project.id, kind=kind, access_id=access.id)
    else:
        abort(400)
    row.role = role
    row.added_by_id, row.added_by_name = by.id, (by.name or "")[:200]
    db.session.add(row)
    return None


@bp.route("/<code>/interviews/coding")
@transcript_coding.signed_in_or_coder
def index(code):
    """The analyses of a guide: the team sees all and makes new ones; a member is led to their analysis."""
    survey = transcript_coding.guide(code)
    if not transcript_coding.team(survey):
        mine = transcript_coding.projects_for(survey, current_user) if current_user.is_authenticated else []
        if len(mine) == 1:
            return redirect(transcript_coding._project_url(survey, mine[0]))
        if not mine:
            abort(404)
        return render_template("transcript_coding/mine.html", survey=survey, projects=mine)
    survey = transcript_coding._team_survey(code)
    rows = transcript_coding.projects(survey)
    counts = {p.id: (len([c for c in transcript_coding.live(p) if c.kind == CodingCategory.MAIN]), len([c for c in transcript_coding.live(p) if c.kind == CodingCategory.SUB]),
                     len(transcript_coding.members(p)))
              for p in rows}
    from app.interview import base as interview

    return render_template("transcript_coding/index.html", survey=survey, projects=rows, counts=counts,
                           texts_only=interview.texts_only(survey),
                           blocks=interview.guide_blocks(survey), n_interviews=len(transcript_coding.interviews_all(survey)))


@bp.route("/<code>/interviews/coding/new", methods=["POST"])
@transcript_coding.signed_in_or_coder
def new(code):
    survey = transcript_coding._team_survey(code)
    start = request.form.get("start", "guide")
    blocks = request.form.getlist("blocks", type=int) if request.form.get("which") == "some" else None
    if blocks is not None and not blocks:
        flash(de_en("Bitte mindestens einen Themenblock wählen.", "Please choose at least one topic block."), "error")
        return redirect(url_for("transcript_coding.index", code=survey.code))
    if start == "qdc":  # the category system of a REFI-QDA codebook (.qdc) from another program
        file = request.files.get("qdc")
        project, problem = transcript_coding_qdc.create_from(survey, request.form.get("name"), request.form.get("question"),
                                                            file.read() if file else b"", current_user)
    else:
        project, problem = transcript_coding.create_project(survey, request.form.get("name"), request.form.get("question"),
                                                            start, blocks, request.form.get("copy_of", type=int), current_user)
    if problem:
        db.session.rollback()
        flash(problem, "error")
        return redirect(url_for("transcript_coding.index", code=survey.code))
    db.session.commit()
    flash(de_en("Auswertung „{name}“ angelegt.", "Analysis “{name}” created.", name=project.name), "success")
    return redirect(transcript_coding._project_url(survey, project))


@bp.route("/<code>/interviews/coding/<int:pid>")
@transcript_coding.signed_in_or_coder
def project(code, pid):
    survey, project, who = transcript_coding._in(code, pid)
    from app import interviewer
    from app.transcript_coding import double as transcript_coding_double
    from app.transcript_coding import review as transcript_coding_review

    view = request.args.get("view") if request.args.get("view") in transcript_coding.VIEWS else "interviews"
    if view == "settings" and not who.team:
        abort(404)  # the settings are the team's (checked here, not only hidden)
    from app.groups import of as groups_of

    mains, candidates = transcript_coding.tree(project)
    names = {c.id: c.name for c in transcript_coding.live(project)}
    proposals = transcript_coding.open_proposals(project)
    # the category system as a list (the default) or as a map (from "Übersicht" until 2026-10-28)
    if view == "categories" and request.args.get("show") == "map":  # the name of before (Ralf 2026-10-28: "Diagramm")
        return redirect(url_for("transcript_coding.project", code=survey.code, pid=project.id, view="categories", show="diagram",
                                **({"merge": request.args["merge"]} if request.args.get("merge") else {})))
    show = "map" if view == "categories" and request.args.get("show") == "diagram" else "list"
    # "Richtung", "Balken und Zahlen", "Linien unscharfer Paare", "Färben nach": as last chosen in this analysis
    # unless the address says otherwise; a choice made here is kept for the next visit (Ralf 2026-11-20)
    map_opts = transcript_coding_review.map_options(
        request.args, transcript_coding_review.map_view(project, who) if show == "map" else None)
    if show == "map" and request.args.get("o"):
        transcript_coding_review.save_map_view(project, who, map_opts)
    context = dict(survey=survey, project=project, who=who, mains=mains, candidates=candidates, view=view, show=show,
                   nums=transcript_coding.numbers(mains), levels={c.id: c.level for m, subs in mains for c in [m] + subs},
                   max_depth=transcript_coding.MAX_DEPTH, may_move=lambda c: transcript_coding.may_move(project, c, who),
                   drop_data=transcript_coding.drop_data(project, who, mains, candidates) if view == "categories" and not who.reads else None,
                   move_ids=lambda c, main=True: transcript_coding.move_ids(project, c, who, mains, main),
                   map_opts=map_opts,  # the downloads take the same choice; nothing in the address while all is shown
                   map_query=transcript_coding_review.map_query(map_opts),
                   # what the diagram can be coloured by (Ralf 2026-11-20): characteristics of the interviews
                   map_groupers=transcript_coding_review.map_groupers(survey) if show == "map" else [],
                   cat_colours=transcript_coding.CAT_COLOURS, colour_name=transcript_coding.colour_name,
                   map_svg=transcript_coding_review.map_svg(project, who, survey, interactive=True, **map_opts) if show == "map" else "",
                   proposals=proposals, may_edit=lambda c: transcript_coding.may_edit(project, c, who),
                   may_main=transcript_coding.may_create_main(project, who), undo_event=transcript_coding.undoable(project, who), undo_label=transcript_coding.undo_label,
                   member_roles=transcript_coding.ROLES,
                   history=transcript_coding.history(project), event_text=lambda e: transcript_coding.event_text(e, names),
                   interviews=transcript_coding.interviews(project, who), has_transcript=transcript_coding.has_transcript,
                   own_proposal=lambda c: bool(transcript_coding.open_proposals(project, c.id, who.key)),
                   proposals_of=lambda c: [e for e in proposals if e.category_id == c.id and transcript_coding.may_decide(project, c, who, e)],
                   may_merge_some=lambda c: transcript_coding.may_merge_some(c, who, mains),
                   notices=transcript_coding_review.notices(project, who),
                   ai_switch=who.team and transcript_coding._ai_on(), ai_mask=transcript_coding._ai_mask(project) if who.team else [],
                   double_of=lambda rid: transcript_coding_double.assignment(project, rid),
                   double_finished=transcript_coding_double.finished,
                   double_people=transcript_coding_double.assignable(project, survey) if who.team else [],
                   coded=lambda r: len(transcript_coding_double.visible(project, who, r, [
                       c for c in ((r.interview or {}).get("codings") or []) if c.get("project") == project.id])))
    from app.transcript_coding import memos as transcript_coding_memos

    context.update(guarded=transcript_coding.guarded(project), coders_decide=transcript_coding.coders_decide(project), coder_exports=transcript_coding.coder_exports(project),
                   coder_names_hidden=transcript_coding.coder_names_hidden(project), may_export=transcript_coding.may_export(project, who),
                   may_propose_move=lambda c: transcript_coding.may_propose_move(project, c, who),
                   siblings=transcript_coding.sibling_lists(project))
    cat_memos = transcript_coding_memos.visible(project, who, kind=CodingMemo.CATEGORY)
    context.update(memos=[transcript_coding_memos.as_json(m, who) for m in cat_memos],
                   memo_counts=transcript_coding_memos.counts(cat_memos))
    if who.team:
        accesses = interviewer.accesses(survey)
        context.update(members=transcript_coding.members(project), member_name=transcript_coding.member_name, accesses=accesses,
                       coders=[a for a in accesses if transcript_coding.may_code(a)], coder_mode=transcript_coding.coder_mode(project),
                       ticked={m.access_id for m in transcript_coding.members(project) if m.kind == CodingMember.INTERVIEWER},
                       groups=groups_of(current_user, within=survey), people=_people(survey, project),
                       access_names={a.id: a.name for a in accesses},
                       others=[p for p in transcript_coding.projects(survey) if p.id != project.id])
        if view == "settings":  # the mutual check by the plan (app/transcript_coding/review.py, Ralf 2026-11-05)
            context.update(check_mode=transcript_coding_review.check_mode(project),
                           plan_rows=transcript_coding_review.plan_rows(project, survey),
                           check_blocks=transcript_coding_review.blocks(project),
                           all_interviews=transcript_coding.interviews_all(survey))
    if view == "interviews":  # the search of the material (app/transcript_coding/search.py)
        from app.transcript_coding import search as transcript_coding_search

        context["search"] = transcript_coding_search.results(project, who, request.args) if request.args.get("q") else None
    context["anchor_hidden"] = transcript_coding.anchors_hidden(project, who)
    return render_template("transcript_coding/project.html", **context)


def _people(survey, project):
    """Whom the team can add as a person: the survey's people without "Bearbeiten" and the colleagues of the groups of
    the one asking, without those already in: [(key, name)]."""
    from app import people_keys
    from app.groups import colleagues

    taken = {m.user_id for m in transcript_coding.members(project) if m.kind == CodingMember.PERSON}
    out = {}
    for m in survey.members:
        if m.user_id and m.user_id not in taken and m.role == "viewer" and m.user is not None:
            out[m.user_id] = (people_keys.key_for(m.user), m.display_name)
    editors = {m.user_id for m in survey.members if m.role != "viewer"}
    for key, name in colleagues(current_user):
        user = people_keys.account(key, create=False)
        if user is not None and user.id not in taken and user.id not in editors:
            out.setdefault(user.id, (key, name))
    return sorted(out.values(), key=lambda kv: kv[1].casefold())


@bp.route("/<code>/interviews/coding/<int:pid>/settings", methods=["POST"])
@transcript_coding.signed_in_or_coder
@autosave.aware
def settings(code, pid):
    """Name, research question, which interviews members see, "Hauptkategorien festgelegt" (the team)."""
    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    name = transcript_coding._clean(request.form.get("name"), transcript_coding.NAME_MAX)
    if not name:
        flash(de_en("Bitte einen Namen angeben.", "Please enter a name."), "error")
        return redirect(transcript_coding._project_url(survey, project))
    if any(p.id != project.id and p.name.casefold() == name.casefold() for p in transcript_coding.projects(survey)):
        flash(de_en("Eine Auswertung „{name}“ gibt es schon.", "There is already an analysis “{name}”.", name=name), "error")
        return redirect(transcript_coding._project_url(survey, project))
    form, switches = request.form, {}
    if form.get("has_guarded"):  # a form of before without the field leaves the setting as it is
        switches["guarded"] = bool(form.get("guarded"))
    if form.get("has_coders_decide"):
        switches["coders_decide"] = bool(form.get("coders_decide"))
    if form.get("has_coder_exports"):  # likewise for the interviewers' downloads
        switches.update(coder_exports=bool(form.get("coder_exports")), coder_names_hidden=bool(form.get("coder_names_hidden")))
    transcript_coding.change_settings(project, name, transcript_coding._text(form.get("question"), transcript_coding.QUESTION_MAX),
                                      form.get("visibility") == CodingProject.OWN, bool(form.get("mains_fixed")), switches)
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(transcript_coding._project_url(survey, project))


@bp.route("/<code>/interviews/coding/<int:pid>/delete", methods=["POST"])
@transcript_coding.signed_in_or_coder
def delete(code, pid):
    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    name = project.name
    transcript_coding.delete_project(project)
    db.session.commit()
    flash(de_en("Auswertung „{name}“ gelöscht.", "Analysis “{name}” deleted.", name=name), "success")
    return redirect(url_for("transcript_coding.index", code=survey.code))


@bp.route("/<code>/interviews/coding/<int:pid>/similar")
@transcript_coding.signed_in_or_coder
def similar_names(code, pid):
    """The categories like a name being typed, for the dialog "Neue Kategorie" (shown before anything is made)."""
    survey, project, who = transcript_coding._in(code, pid)
    transcript_coding.tree(project)  # sets `path`
    names = {c.id: getattr(c, "path", c.name) for c in transcript_coding.live(project)}
    return jsonify([{"id": c.id, "name": c.name, "kind": c.kind, "parent": names.get(c.parent_id, ""),
                     "definition": c.definition[:300], "author": c.author_name,
                     "former": list(c.former_names or [])} for c, _score in transcript_coding.similar(project, request.args.get("q", ""))])


@bp.route("/<code>/interviews/coding/<int:pid>/categories/new", methods=["POST"])
@transcript_coding.signed_in_or_coder
def add(code, pid):
    survey, project, who = transcript_coding._in(code, pid)
    name = request.form.get("name", "")
    # the similar ones first: a new one only once they were shown (the dialog shows them while typing)
    if transcript_coding.similar(project, name) and not request.form.get("anyway"):
        flash(de_en("Es gibt schon ähnliche Kategorien: {names}. Bitte prüfen, ob eine davon passt, sonst „Trotzdem neu anlegen“.",
                    "There are similar categories already: {names}. Please check whether one of them fits, else “Create anyway”.",
                    names=", ".join(f"„{c.name}“" for c, _s in transcript_coding.similar(project, name))), "error")
        return redirect(transcript_coding._project_url(survey, project, "kategorien"))
    cat, problem = transcript_coding.create(project, who, request.form.get("kind", CodingCategory.SUB), name, request.form.get("definition"),
                          request.form.get("delimitation"), request.form.get("parent", type=int),
                          after=transcript_coding.after_value(request.form.get("after")))
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("„{name}“ angelegt.", "“{name}” created.", name=cat.name) if cat.kind != CodingCategory.CANDIDATE else
              de_en("„{name}“ als Kandidat für eine neue Hauptkategorie angelegt.", "“{name}” created as a candidate for a new main category.", name=cat.name),
              "success")
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}" if cat else "kategorien"))


def _category(project, cat_id):
    cat = db.session.get(CodingCategory, cat_id)
    if cat is None or cat.project_id != project.id or cat.removed_at is not None or cat.merged_into is not None:
        abort(404)
    return cat


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>", methods=["POST"])
@transcript_coding.signed_in_or_coder
@autosave.aware
def edit(code, pid, cid):
    """Name, definition and delimitation of one category, as the page saves them while typing."""
    survey, project, who = transcript_coding._in(code, pid)
    cat = _category(project, cid)
    problem = transcript_coding.change(project, cat, who, transcript_coding._values(request.form), merge=autosave.merge(f"cat{cat.id}"))
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}"))


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/move", methods=["POST"])
@transcript_coding.signed_in_or_coder
def move_category(code, pid, cid):
    """"Verschieben nach …" and drag & drop in the list: `parent` the category to put it under, empty for a main
    category; `json=1` answers with JSON for the list's script."""
    survey, project, who = transcript_coding._in(code, pid)
    cat = _category(project, cid)
    raw = str(request.form.get("parent", ""))
    proposed = transcript_coding.may_propose_move(project, cat, who)
    if proposed:  # setting "only team and author": a proposal instead (Ralf 2026-10-29)
        problem = transcript_coding.propose_move(project, cat, who, int(raw) if is_whole(raw) else None, request.form.get("reason", ""))
    else:
        problem = transcript_coding.move(project, cat, who, int(raw) if is_whole(raw) else None)
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Vorschlag gesendet: „{name}“ umhängen.", "Proposal sent: move “{name}”.", name=cat.name) if proposed else
              de_en("„{name}“ umgehängt.", "“{name}” moved.", name=cat.name), "success")
    if request.form.get("json"):
        return jsonify(ok=not problem, error=str(problem or ""), **({"proposed": True} if proposed and not problem else {}))
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}", view="categories"))


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/order", methods=["POST"])
@transcript_coding.signed_in_or_coder
def order_category(code, pid, cid):
    """Dragging between siblings (list and map): `before` the sibling to stand before, empty for the end; "Einordnen"
    in the fold "Bearbeiten" sends `after` instead, as the dialog "Neue Kategorie" does (Drag-and-drop concept, E1)."""
    survey, project, who = transcript_coding._in(code, pid)
    cat = _category(project, cid)
    if "after" in request.form:
        before = transcript_coding.before_for(project, cat, transcript_coding.after_value(request.form.get("after")))
    else:
        raw = str(request.form.get("before", ""))
        before = int(raw) if is_whole(raw) else None
    problem = transcript_coding.reorder(project, cat, who, before)
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        if not request.form.get("json"):
            flash(de_en("„{name}“ eingeordnet.", "“{name}” repositioned.", name=cat.name), "success")
    if request.form.get("json"):
        return jsonify(ok=not problem, error=str(problem or ""))
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}", view="categories"))


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/remove", methods=["POST"])
@transcript_coding.signed_in_or_coder
def remove_category(code, pid, cid):
    """Remove a category; `passages=1` with its coded passages, `propose=1` proposes that to the team. `json=1` answers
    with JSON for the page's script: with passages and without `passages` {"ask": {...}}, what its dialog says."""
    survey, project, who = transcript_coding._in(code, pid)
    cat = _category(project, cid)
    as_json, propose, name = request.form.get("json"), request.form.get("propose"), cat.name
    beside = transcript_coding.beside(project, cat)
    if as_json and not propose and not request.form.get("passages") and transcript_coding.may_edit(project, cat, who) and not (
            transcript_coding._has_kids(project, cat)):
        n, others = transcript_coding.passages_in(project, cat.id, who.key)
        if n:
            return jsonify(ok=False, ask={"name": name, "n": n, "others": others, "may": who.team or not others,
                                          "open": bool(transcript_coding.open_proposals(project, cat.id, who.key)), "text": _asking(name, n, others)})
    problem = (transcript_coding.propose_remove(project, cat, who, request.form.get("reason")) if propose else
               transcript_coding.remove(project, cat, who, passages=bool(request.form.get("passages"))))
    if problem:
        db.session.rollback()
    else:
        db.session.commit()
    message = problem or (de_en("Vorschlag gesendet: „{name}“ entfernen.", "Proposal sent: remove “{name}”.", name=name) if propose else
                          de_en("„{name}“ entfernt.", "“{name}” removed.", name=name))
    if as_json:
        step = transcript_coding.undoable(project, who) if not problem and not propose else None
        return jsonify(ok=not problem, error=str(problem or ""), message=message, removed=not problem and not propose,
                       beside=beside, step=step.id if step is not None and step.category_id == cid else None)
    flash(message, "error" if problem else "success")
    shown = cid if problem or propose else beside  # the page stays where it was: beside the category that is gone
    return redirect(transcript_coding._project_url(survey, project, f"k{shown}" if shown else "kategorien"))


def _asking(name, n, others):
    """What the dialog of removing a category with passages says."""
    if not others:
        return de_en_n(n, ("„{name}“ hat {n} Stelle.", "„{name}“ hat {n} Stellen."),
                       ("“{name}” has {n} passage.", "“{name}” has {n} passages."), name=name)
    return de_en_n(n, ("„{name}“ hat {n} Stelle, davon {m} von anderen.", "„{name}“ hat {n} Stellen, davon {m} von anderen."),
                   ("“{name}” has {n} passage, {m} of them by others.", "“{name}” has {n} passages, {m} of them by others."),
                   name=name, m=others)


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/promote", methods=["POST"])
@transcript_coding.signed_in_or_coder
def promote_category(code, pid, cid):
    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    cat = _category(project, cid)
    promote(project, cat, who)
    db.session.commit()
    flash(de_en("„{name}“ ist jetzt eine Hauptkategorie.", "“{name}” is now a main category.", name=cat.name), "success")
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}"))


@bp.route("/<code>/interviews/coding/<int:pid>/categories/<int:cid>/propose", methods=["POST"])
@transcript_coding.signed_in_or_coder
def propose_change(code, pid, cid):
    survey, project, who = transcript_coding._in(code, pid)
    cat = _category(project, cid)
    problem = transcript_coding.propose(project, cat, who, transcript_coding._values(request.form), request.form.get("reason", ""))
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Vorschlag gesendet.", "Proposal sent."), "success")
    return redirect(transcript_coding._project_url(survey, project, f"k{cat.id}"))


@bp.route("/<code>/interviews/coding/<int:pid>/proposals/<int:eid>/<answer>", methods=["POST"])
@transcript_coding.signed_in_or_coder
def answer_proposal(code, pid, eid, answer):
    survey, project, who = transcript_coding._in(code, pid)
    event = db.session.get(CodingEvent, eid)
    if event is None or event.project_id != project.id or answer not in ("accept", "decline"):
        abort(404)
    problem = decide(project, event, who, answer == "accept")
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Vorschlag übernommen.", "Proposal taken on.") if answer == "accept" else
              de_en("Vorschlag abgelehnt.", "Proposal declined."), "success")
    return redirect(transcript_coding._project_url(survey, project, "kategorien"))


@bp.route("/<code>/interviews/coding/<int:pid>/undo", methods=["POST"])
@transcript_coding.signed_in_or_coder
def undo_step(code, pid):
    """The own last step; `step` (of the message "… entfernt. Rückgängig") only that one, `json=1` answers with JSON."""
    survey, project, who = transcript_coding._in(code, pid)
    problem = transcript_coding.undo(project, who, request.form.get("step", type=int))
    if problem:
        db.session.rollback()
    else:
        db.session.commit()
    message = problem or de_en("Zurückgenommen.", "Taken back.")
    if request.form.get("json"):
        return jsonify(ok=not problem, error=str(problem or ""), message=message)
    flash(message, "error" if problem else "success")
    return redirect(transcript_coding._project_url(survey, project, "kategorien"))


@bp.route("/<code>/interviews/coding/<int:pid>/members", methods=["POST"])
@transcript_coding.signed_in_or_coder
def add_members(code, pid):
    """A person or a group as member, with the role chosen ("Kodieren" unless the form says "Lesen")."""
    from app import people_keys
    from app.models import WorkGroup

    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    kind = request.form.get("kind")
    if kind == CodingMember.GROUP:
        group = db.session.get(WorkGroup, request.form.get("group", type=int) or 0)
        from app.groups import of as groups_of

        if group is not None and group.id not in {g.id for g in groups_of(current_user, within=survey)}:
            group = None  # only a group of the one adding, of the guide's organisation
        problem = add_member(project, kind, current_user, group=group, role=request.form.get("role"))
    else:
        from app import orgs

        key = " ".join(request.form.get("person", "").split())
        known = people_keys.account(key, create=False) if key else None
        already = known is not None and transcript_coding.is_member(project, known)
        # as sharing elsewhere: only a person who can sign in, within what both organisations allow; asked before an
        # account is made for the key
        problem = orgs.sharing_refused(current_user, survey, key, admits=True) if key and not already else None
        if problem is None:
            user = people_keys.account(key) if key else None
            problem = add_member(project, CodingMember.PERSON, current_user, user=user, role=request.form.get("role"))
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        db.session.commit()
        flash(de_en("Mitglied hinzugefügt.", "Member added."), "success")
    return redirect(transcript_coding._project_url(survey, project, "mitglieder"))


@bp.route("/<code>/interviews/coding/<int:pid>/members/<int:mid>/role", methods=["POST"])
@transcript_coding.signed_in_or_coder
@autosave.aware
def member_role(code, pid, mid):
    """"Kodieren" or "Lesen" for a person or a group that is a member already (the team). What the member coded
    stays, under their name; with "Lesen" they add nothing to it."""
    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    row = db.session.get(CodingMember, mid)
    role = request.form.get("role")
    if row is None or row.project_id != project.id or row.kind == CodingMember.INTERVIEWER or role not in transcript_coding.ROLES:
        abort(404)
    transcript_coding.set_member_role(row, role)
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(transcript_coding._project_url(survey, project, "mitglieder"))


@bp.route("/<code>/interviews/coding/<int:pid>/members/<int:mid>/remove", methods=["POST"])
@transcript_coding.signed_in_or_coder
def remove_member(code, pid, mid):
    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    row = db.session.get(CodingMember, mid)
    if row is None or row.project_id != project.id:
        abort(404)
    transcript_coding.remove_member(row)
    db.session.commit()
    flash(de_en("Mitglied entfernt. Seine Kategorien bleiben.", "Member removed. Their categories stay."), "success")
    return redirect(transcript_coding._project_url(survey, project, "mitglieder"))


@bp.route("/<code>/interviews/coding/<int:pid>/members/<int:mid>/interviews", methods=["POST"])
@transcript_coding.signed_in_or_coder
@autosave.aware
def member_interviews(code, pid, mid):
    """With "jede Gruppe ihre eigenen": the interviewer links whose interviews count as this member's own."""
    from app import interviewer

    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    row = db.session.get(CodingMember, mid)
    if row is None or row.project_id != project.id or row.kind == CodingMember.INTERVIEWER:
        abort(404)
    known = {a.id for a in interviewer.accesses(survey)}
    transcript_coding.set_member_accesses(row, [a for a in request.form.getlist("access", type=int) if a in known])
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(transcript_coding._project_url(survey, project, "mitglieder"))


@bp.route("/<code>/interviews/coding/<int:pid>/interviewers", methods=["POST"])
@transcript_coding.signed_in_or_coder
@autosave.aware
def interviewers(code, pid):
    """Which interviewer links with the right "darf kodieren" code in this analysis (the right itself, own or all
    interviews, is set at the link on the page "Interviews"). Only rows of this module change; the interviewer links
    stay as they are. The assignment of a link without the right stays, unseen, until it gets the right again.
    One step for "Rückgängig"."""
    from app import interviewer, undo

    survey, project, who = transcript_coding._in(code, pid, team_only=True)
    accesses = {a.id: a for a in interviewer.accesses(survey) if transcript_coding.may_code(a)}
    wanted = {a for a in request.form.getlist("access", type=int) if a in accesses}
    step = undo.begin(survey)
    mode = request.form.get("who")
    if mode not in (transcript_coding.CODERS_ALL, transcript_coding.CODERS_SELECTED):
        mode = transcript_coding.coder_mode(project)
    elif mode == transcript_coding.CODERS_SELECTED and transcript_coding.coder_mode(project) == transcript_coding.CODERS_ALL:
        wanted = set(accesses)  # just switched over: everyone who coded here so far stays, then untick
    transcript_coding.set_coders(project, mode, accesses, wanted)
    if mode == transcript_coding.CODERS_SELECTED:
        for aid in wanted:
            add_member(project, CodingMember.INTERVIEWER, current_user, access=accesses[aid])
    step.done(undo.both("Interviewende in „{name}“", "Interviewers in “{name}”", name=project.name), page="coding",
              node=str(project.id))
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(transcript_coding._project_url(survey, project, "mitglieder"))


