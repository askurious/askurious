"""The researchers' pages of a diary study (blueprint "diary"): creating one, the tab "Zeitplan" (blocks to parts,
modules, study period), the offline answers kept for review, the persons with their actions, the invitation and test
codes, and what the blocks "Beitreten" and "Teilnehmende" of "Datenerhebung" show. What a diary study is and
computes stands in app/diary/base.py, which has no pages: the participation, the exports, the results and the
housekeeping read it from there (architecture review 2026-11-29, E5)."""
from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave
from app.diary import base as diary
from app.extensions import db
from app.lang import de_en
from app.models import Block, Enrolment, Response, Survey, utcnow

bp = Blueprint("diary", __name__, url_prefix="/diary")


def _survey(survey_id, need="viewer"):
    from app.surveys import get_survey

    survey = get_survey(survey_id, need=need)
    if survey.sampling is None:
        abort(404)
    return survey


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    """A new diary study: the consent and the demographics as entry part, one module "Moment" with one question."""
    from app import flow, surveys
    from app import kind_access_web
    from app.items.consent import ensure_consent_block
    from app.lang import current
    from app.wizard import add_demographics

    refused = kind_access_web.creation_refused(current_user, "diary")
    if refused:
        return refused
    if request.method == "POST":
        lang = request.form.get("language") or ("en" if current() == "en" else "de")
        lang = lang if lang in surveys.LANGUAGE_NAMES else "de"
        title = " ".join(request.form.get("title", "").split())[:300] or de_en("Tagebuchstudie", "Diary survey")
        chosen = request.form.get("template", "")
        chosen = chosen if chosen in diary.DIARY_TEMPLATES else None  # the card "Aus einer Vorlage"
        survey = Survey(title=title, created_by_id=current_user.id, languages=[lang], default_language=lang,
                        sampling=diary.from_template(chosen, lang) if chosen else diary.defaults(lang), repeat_marker=False,
                        setup_step="studienplan")  # on into the setup wizard (app/wizard.py, Ralf 2026-10-27)
        from app import study_plan

        survey.study_plan = study_plan.start_plan(request.form, lang)  # the country from the language (DDI)
        diary._project_fields(survey, request.form)
        if "join" in request.form:  # the question "Beitreten" of the blank form; a template joins with the shared code
            survey.sampling = {**survey.sampling, **diary.join_settings(request.form, survey.sampling)}
        db.session.add(survey)
        surveys._add_member(survey, current_user, current_user.name)
        ensure_consent_block(survey, current_user)
        # two ticks on the page, both on (Ralf, 2026-10-11): age and gender once in the entry survey, and an exit
        # survey with one open question; the short survey "Moment" asks only how the person feels
        if request.form.get("demographics") or chosen:
            add_demographics(survey)
        block = Block(position=len(survey.blocks), titles={lang: "Moment"}, settings={"part": "m1"})
        block.items = [diary._mood_item(survey, lang)]
        survey.blocks.append(block)
        if request.form.get("exit") or chosen:
            closing = Block(position=len(survey.blocks), titles={lang: diary._EXIT_TITLE.get(lang, diary._EXIT_TITLE["en"])},
                            settings={"part": diary.EXIT})
            closing.items = [diary._exit_item(survey, lang)]
            survey.blocks.append(closing)
        db.session.flush()
        flow.normalize(survey)
        codes = diary.make_invites(survey, diary._int(request.form.get("persons"), 20, 1, 500)) if diary.invite_only(survey) else []
        db.session.commit()
        if codes:
            flash(de_en("{n} persönliche Codes angelegt; Sie finden sie mit ihren QR-Codes im Reiter „Datenerhebung“.",
                        "{n} personal codes created; you find them with their QR codes on the tab “Data collection”.",
                        n=len(codes)), "success")
        if chosen:
            flash(de_en("Die Tagebuchstudie „{name}“ ist angelegt, mit Eingangsbefragung, der Kurzbefragung „Moment“ und "
                        "Abschlussbefragung; Zeitplan und Fragen lassen sich ändern.",
                        "The diary survey “{name}” is created, with entry survey, the short survey “Moment” and exit survey; "
                        "you can change the schedule and the questions.",
                        name=diary.diary_templates()[chosen][0]), "success")
        else:
            flash(de_en("Die Tagebuchstudie ist angelegt: Eingangsbefragung, Kurzbefragung „Moment“ und Abschlussbefragung "
                        "stehen im Reiter „Fragebogen“ je für sich.",
                        "The diary survey is created: entry survey, short survey “Moment” and exit survey each stand on "
                        "their own on the tab “Questionnaire”."), "success")

        return redirect(url_for("wizard.step", survey_id=survey.id, key="studienplan"))
    from app import wizard
    from app import wizard_web

    return render_template("diary/new.html", languages=surveys.LANGUAGE_NAMES, starts=wizard.starts("tagebuch"),
                           start=wizard_web.start_of(), templates=diary.diary_templates(), bolger=diary.BOLGER,
                           steps=wizard.steps("diary"), index=0, survey=None, form=request.form)


def _step(survey, name):
    """Begin a step for "Rückgängig" around a change of the structure (adding or removing a module)."""
    from app import undo

    step = undo.begin(survey)
    return lambda: step.done(name, page="settings", node="diary")


@bp.route("/<sid:survey_id>/schedule", methods=["GET", "POST"])
@login_required
@autosave.aware
def schedule(survey_id):
    """The tab "Zeitplan". The form saves by itself (data-autosave-form), with "Rückgängig" as on the settings page
    (section "diary", edit_guard.SETTINGS)."""
    from app import edit_guard, surveys

    survey = _survey(survey_id, need="editor" if request.method == "POST" else "viewer")
    lang = survey.default_language
    if request.method == "POST":
        conflict = surveys._settings_conflict(survey, "diary")
        refused = diary._save(survey, request.form, lang)
        if conflict:
            return edit_guard.show_again(lambda: _page(survey))
        surveys._settings_saved(survey, "diary")
        db.session.commit()
        if autosave.wanted():  # the week preview below the form and the prompts a day, drawn anew: the saved times at once
            autosave.part("diary-week", render_template("diary/_week.html", **_week_context(survey)))
            for m in diary.modules(survey):  # "Etwa n Abfragen am Tag" in the form
                autosave.part(f"diary-per-day-{m['key']}", render_template("diary/_per_day.html", m=m, per_day=diary.per_day))
        if refused:
            flash(de_en("Zeitplan gespeichert, die Uhrzeiten aber nicht: Sie wurden schon {n}-mal geändert. Jede "
                        "frühere Fassung zählt weiter für die Abfragen ihrer Tage, deshalb sind keine weiteren "
                        "Änderungen der Uhrzeiten möglich.",
                        "Schedule saved, but not the times: they have already been changed {n} times. Every earlier "
                        "version still counts for the prompts of its days, so the times cannot be changed again.",
                        n=diary.MAX_EARLIER), "warning")
        else:
            flash(de_en("Zeitplan gespeichert.", "Schedule saved."), "success")
        return redirect(url_for("diary.schedule", survey_id=survey.id))
    return _page(survey)


@bp.route("/<sid:survey_id>/join-mode", methods=["POST"])
@login_required
@autosave.aware
def join_mode(survey_id):
    """How people join (one shared code or personal codes), from the block "Beitreten" of "Datenerhebung"; changeable
    at any time like on "Zeitplan" before (concept "Befragungstypen im Vergleich" 2026-10-17, T5)."""
    survey = _survey(survey_id, need="editor")
    survey.sampling = {**(survey.sampling or {}), **diary.join_settings(request.form, survey.sampling)}
    db.session.commit()
    flash(de_en("Beitreten gespeichert.", "Joining saved."), "success")
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#links")


REVIEW_PAGE = 20  # offline review cases shown on one page


@bp.route("/<sid:survey_id>/offline-reviews", methods=["GET", "POST"])
@login_required
def offline_review(survey_id):
    """Preserved originals, visible to data editors only; correct compatible cases before accepting them."""
    from app import offline_answers, runtime

    survey = _survey(survey_id, need="editor")
    pending, validation_errors = {}, {}
    if request.method == "POST":
        rid = request.form.get("response", type=int)
        row = db.session.get(Response, rid) if rid else None
        if row is None or row.survey_id != survey.id or row.status != offline_answers.REVIEW:
            abort(404)
        original = (row.occasion or {}).get("review") or {}
        note = request.form.get("clarification", "").strip()
        pending[row.id] = {key: request.form.getlist(key) for key in request.form if key.startswith("i")}
        can_accept = (request.form.get("action") == "check" or bool(note)) and len(note) <= 2000
        if not can_accept:
            flash(de_en("Bitte dokumentieren Sie die Klärung (höchstens 2000 Zeichen).",
                        "Please document the clarification (at most 2000 characters)."), "error")
        receipt = offline_answers.review_page(survey, row)
        items = offline_answers.frozen_items(survey, receipt) if receipt else []
        if can_accept and receipt is None:
            flash(de_en("Ohne gespeicherten Seitenstand lässt sich diese Antwort nicht übernehmen: Der Fragebogen hat "
                        "sich seit dem Senden geändert. Die Originalantwort bleibt zur Prüfung erhalten.",
                        "Without a kept page this answer cannot be accepted: the questionnaire has changed since it was "
                        "sent. The original answer is retained for review."), "error")
        elif can_accept and (not items or not offline_answers.compatible(survey, items)):
            flash(de_en("Diese Fassung passt nicht zum aktuellen Fragebogen. Die Originalantwort bleibt zur Prüfung erhalten.",
                        "This version does not fit the current questionnaire. The original answer is retained for review."), "error")
        elif can_accept:
            from werkzeug.datastructures import MultiDict

            prefixes = [f"i{item.id}" for item in items]
            fields = MultiDict([(key, v) for key in request.form if any(
                key == p or key.startswith(p + "_") for p in prefixes) for v in request.form.getlist(key)])
            result = runtime.evaluate(items, fields, receipt["language"], nudge_acknowledged=True)
            validation_errors[row.id] = {str(k): str(v) for k, v in result.errors.items()}
            if result.errors:
                flash(de_en("Die Antworten sind noch ungültig; das Original bleibt erhalten.",
                            "The answers are still invalid; the original is retained."), "error")
            elif request.form.get("action") == "check":
                flash(de_en("Die vorgeschlagenen Werte sind gültig. Dokumentieren Sie die Klärung und übernehmen Sie die Werte.",
                            "The proposed values are valid. Document the clarification and accept the values."), "success")
            else:
                row.answers = {str(k): v for k, v in result.answers.items()}
                row.status = Response.COMPLETED
                row.completed_at = row.last_active_at
                row.occasion = {**row.occasion, "review": {**original, "resolved_at": utcnow().isoformat(),
                                                          "resolved_by": current_user.id, "clarification": note,
                                                          "accepted_form": fields.to_dict(flat=False)}}
                db.session.commit()
                flash(de_en("Die geprüfte Antwort wurde übernommen.", "The reviewed answer has been accepted."), "success")
        if row.status == Response.COMPLETED:
            return redirect(url_for("diary.offline_review", survey_id=survey.id,
                                    page=request.args.get("page", type=int) or None))
    # a page of REVIEW_PAGE cases at a time: the cases of a whole study at once could take the worker's memory and
    # time (audit 2026-10-15, NB-3)
    open_cases = db.select(Response).filter_by(survey_id=survey.id, status=offline_answers.REVIEW)
    total = db.session.scalar(db.select(db.func.count()).select_from(open_cases.subquery()))
    pages = max(1, -(-total // REVIEW_PAGE))
    page_no = min(max(1, request.args.get("page", 1, type=int)), pages)
    rows = list(db.session.scalars(open_cases.order_by(Response.received_at, Response.id)
                                   .offset((page_no - 1) * REVIEW_PAGE).limit(REVIEW_PAGE)))
    labels, fields, definitions, unpageable = _review_cases(survey, rows, pending)
    return render_template("diary/offline_review.html", survey=survey, rows=rows, labels=labels, fields=fields,
                           definitions=definitions, validation_errors=validation_errors, part_label=diary.part_label,
                           unpageable=unpageable,
                           page_no=page_no, pages=pages, total=total)


def _review_cases(survey, rows, pending):
    """What the page shows of each open case: the names of its fields, their values and the questions as they were."""
    from app import offline_answers
    from app.models import Item

    labels, fields, definitions, unpageable = {}, {}, {}, set()
    for row in rows:
        receipt = offline_answers.review_page(survey, row)
        if receipt is None:
            unpageable.add(row.id)
        receipt = receipt or {}
        names = {}
        definitions[row.id] = []
        for definition in receipt.get("items") or []:
            item = offline_answers.frozen_items(survey, {"items": [definition]})[0]
            names[f"i{item.id}"] = f"{item.code} · {item.text('question', row.language)}"
            current = db.session.get(Item, item.id)
            if current is not None and current.block.survey_id != survey.id:
                current = None
            options = []
            for group in ("options", "rows", "statements", "pairs", "levels"):
                for option in item.cfg.get(group) or []:
                    if not isinstance(option, dict):
                        continue
                    labels_of = item.text(group, row.language) or {}
                    oid = option.get("id", "")
                    options.append({"label": labels_of.get(oid, "") if isinstance(labels_of, dict) else "",
                                    "id": oid, "code": option.get("code", "")})
            definitions[row.id].append({"code": item.code, "question": item.text("question", row.language),
                "type": item.type, "options": options, "shape": item.kind.answer_shape(item),
                "current_question": current.text("question", row.language) if current else None,
                "current_shape": current.kind.answer_shape(current) if current else None,
                "bounds": list(item.kind.bounds(item)) if item.type == "rating" else
                          ([1, item.cfg["points"]] if item.type in ("likert", "semantic") else None),
                "scale_labels": list(enumerate(item.kind.labels(item, row.language), start=1)) if item.type == "likert" else []})
            for key in ("rows", "statements", "pairs", "options"):
                for n, field in enumerate(item.cfg.get(key) or []):
                    names[f"i{item.id}_{field['id']}"] = f"{item.code} · " + str(
                        (item.text(key, row.language) or {}).get(field["id"]) or field.get("code") or n + 1)
        labels[row.id] = names
        fields[row.id] = {key: value if isinstance(value, list) else [value]
                          for key, value in ((row.occasion or {}).get("review", {}).get("form") or {}).items()}
        for key in names:
            fields[row.id].setdefault(key, [""])
        if row.id in pending:
            fields[row.id].update(pending[row.id])
    return labels, fields, definitions, unpageable


@bp.route("/<sid:survey_id>/schedule/module", methods=["POST"])
@login_required
def add_module(survey_id):
    """A new module (by the participants, five a day), as long as the structure may change."""
    from app import undo

    survey = _survey(survey_id, need="editor")
    if not diary.locked(survey) and len(diary.modules(survey)) < diary.MAX_MODULES:
        lang = survey.default_language
        done = _step(survey, undo.both("Zeitplan: Kurzbefragung hinzugefügt", "Schedule: short survey added"))
        key = diary._new_key(survey)
        survey.sampling = {**survey.sampling, "modules": diary.modules(survey) + [
            {"key": key, "name": {lang: "Meldung" if lang.startswith("de") else "Report"},
             "trigger": {"t": "self", "label": {}, "max_per_day": 5}, "expires": 0, "days": [1, None], "notify": {}}]}
        done()
        db.session.commit()
    return redirect(url_for("diary.schedule", survey_id=survey.id) + "#modules")


@bp.route("/<sid:survey_id>/schedule/module/<key>/remove", methods=["POST"])
@login_required
def remove_module(survey_id, key):
    """Remove a module; its blocks go to the entry part. Only while the structure may change."""
    from app import undo

    survey = _survey(survey_id, need="editor")
    if not diary.locked(survey) and diary.module(survey, key) is not None:
        done = _step(survey, undo.both("Zeitplan: Kurzbefragung entfernt", "Schedule: short survey removed"))
        survey.sampling = {**survey.sampling, "modules": [m for m in diary.modules(survey) if m["key"] != key]}
        diary.fix_parts(survey)
        done()
        db.session.commit()
    return redirect(url_for("diary.schedule", survey_id=survey.id) + "#modules")


@bp.route("/<sid:survey_id>/block/<int:block_id>/part", methods=["POST"])
@login_required
def block_part(survey_id, block_id):
    """The tab "Fragebogen": put a block into another part (the select in its head), one step for "Rückgängig"."""
    from app import undo

    survey = _survey(survey_id, need="editor")
    block = next((b for b in survey.blocks if b.id == block_id), None)
    if block is None:
        abort(404)
    part = request.form.get("part", "")
    if survey.is_editable and part in diary.part_keys(survey) and part != diary.part_of(block):
        step = undo.begin(survey)
        if diary.set_part(survey, block, part):
            step.done(undo.both("Block in „{part}“ verschoben", "Block moved to “{part}”", part=diary.part_label(part, survey)),
                      block=block.id)
            db.session.commit()
        else:
            flash(de_en("Die Einwilligung bleibt in der Eingangsbefragung.", "The consent stays in the entry survey.")
                  if not diary.locked(survey) else de_en("Die Tagebuchstudie läuft oder hat echte Antworten: Die Teile sind fest.",
                                                   "The diary survey runs or has real answers: the parts are fixed."), "warning")
    return redirect(url_for("editor.index", survey_id=survey.id) + f"#block-{block.id}")


@bp.route("/<sid:survey_id>/take-over", methods=["POST"])
@login_required
def take_over_page(survey_id):
    """The tab "Fragebogen": copy the blocks of a questionnaire into the entry or the exit survey."""
    from app import constructs, undo
    from app.surveys import get_survey

    from app import access

    # the source first: the access log notes the survey checked last, and that is the one changed; taking blocks out
    # needs what duplicating needs (access.may_copy_out; audit 2026-10-18, AUTHZ-05)
    source_id = request.form.get("source", type=int) or 0
    found = db.session.get(Survey, source_id)
    source = get_survey(source_id, need="viewer" if found is not None and access.showcase_only(current_user, found)
                        else "editor")
    survey = _survey(survey_id, need="editor")
    part = request.form.get("part", "")
    if not survey.is_editable or diary.locked(survey) or part not in (diary.ENTRY, diary.EXIT) or source.kind != "survey":
        abort(400)
    if any(not constructs.permitted_copy(item, survey, current_user) for block in source.blocks for item in block.items):
        flash(constructs.permission_notice(), "error")
        return redirect(url_for("editor.index", survey_id=survey.id) + f"#part-{part}")
    step = undo.begin(survey)
    made, notes = diary.take_over(source, survey, part, current_user)
    if made:
        step.done(undo.both("„{title}“ in „{part}“ übernommen", "“{title}” copied into “{part}”", title=source.title[:60],
                            part=diary.part_label(part, survey)))
        db.session.commit()
        flash(" ".join([de_en("{n} Blöcke aus „{title}“ stehen jetzt in der {part}.", "{n} blocks from “{title}” are now in the {part}.",
                              n=made, title=source.title, part=diary.part_label(part, survey))] + notes), "success")
    else:
        db.session.rollback()
        flash(de_en("„{title}“ hat außer der Einwilligung keine Fragen, die sich übernehmen lassen.",
                    "“{title}” has no questions besides the consent that can be copied.", title=source.title), "warning")
    return redirect(url_for("editor.index", survey_id=survey.id) + f"#part-{part}")


@bp.route("/<sid:survey_id>/person/<int:person_id>/<action>", methods=["POST"])
@login_required
def person_action(survey_id, person_id, action):
    """Pause, resume or end the study of one person (role "Bearbeiten")."""
    survey = _survey(survey_id, need="editor")
    person = db.session.get(Enrolment, person_id)
    if person is None or person.survey_id != survey.id or action not in ("pause", "resume", "end"):
        abort(404)
    if action == "end" and not survey.can(current_user, "admin"):
        abort(403)
    from app.diary import access as diary_access

    if diary_access.lock_person(person) is None:
        abort(404)
    diary.refresh(survey, person)
    done = {"pause": diary.pause, "resume": diary.resume, "end": diary.end}[action](person)
    shown_pid = person.pid[-6:]
    db.session.commit()
    if done:
        flash({"pause": de_en("{pid} ist pausiert: keine Abfragen, bis Sie fortsetzen.", "{pid} is paused: no prompts until you resume."),
               "resume": de_en("{pid} geht weiter, ab jetzt wieder mit Abfragen.", "{pid} goes on, with prompts again from now."),
               "end": de_en("Für {pid} ist die Tagebuchstudie beendet.", "The diary survey has ended for {pid}.")}[action].format(pid=shown_pid),
              "success")
    return redirect(url_for("diary.schedule", survey_id=survey.id) + "#persons")


@bp.route("/<sid:survey_id>/end-all", methods=["POST"])
@login_required
def end_all(survey_id):
    """End the study for every person who is still in it (role "Admin": it cannot be taken back)."""
    survey = _survey(survey_id, need="admin")
    n = 0
    from app.diary import access as diary_access

    for person in db.session.scalars(db.select(Enrolment).filter_by(survey_id=survey.id).order_by(Enrolment.id)).all():
        if diary_access.lock_person(person) is None:
            continue
        diary.refresh(survey, person)
        n += diary.end(person)
    db.session.commit()
    flash(de_en("Die Tagebuchstudie ist für {n} Personen beendet. Neue Beitritte beenden Sie auf „Datenerhebung“.",
                "The diary survey has ended for {n} people. You stop new joins on “Data collection”.", n=n), "success")
    return redirect(url_for("diary.schedule", survey_id=survey.id) + "#persons")


@bp.route("/<sid:survey_id>/invites", methods=["POST"])
@login_required
def add_invites(survey_id):
    """New personal invitation codes (each joins one person)."""
    survey = _survey(survey_id, need="editor")
    new = diary.make_invites(survey, diary._int(request.form.get("n"), 10, 1, 500))
    db.session.commit()
    flash(de_en("{n} Einladungscodes angelegt.", "{n} invitation codes created.", n=len(new)), "success")
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#invites")


@bp.route("/<sid:survey_id>/invites/<code>/release", methods=["POST"])
@login_required
def release(survey_id, code):
    """Let a used personal code connect its person's participation once more (rejoin "release"), e.g. on a new phone,
    or take that back ("on" = 0). Whoever types the code next within RELEASE_TIME takes the participation over, so
    only "Bearbeiten"."""
    survey = _survey(survey_id, need="editor")
    on = request.form.get("on") != "0"
    if not diary.release_invite(survey, code, on):
        abort(404)
    db.session.commit()
    if on:
        flash(de_en("Der Code {code} verbindet die Teilnahme in den nächsten {h} Stunden einmal wieder. Das bisherige "
                    "Gerät verliert dann den Zugang.",
                    "The code {code} connects the participation once more within the next {h} hours. The earlier "
                    "device then loses access.", code=f"{survey.code}-{code}", h=int(diary.RELEASE_TIME.total_seconds() // 3600)),
              "success")
    else:
        flash(de_en("Freigabe für {code} zurückgenommen.", "Release of {code} taken back.", code=f"{survey.code}-{code}"),
              "success")
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#invites")


@bp.route("/<sid:survey_id>/test-codes", methods=["POST"])
@login_required
def renew_test_codes(survey_id):
    """New test codes (with and without fast forward): the earlier ones lead nowhere from now; test persons who
    joined with them stay (audit 2026-10-11, N2, decision 6a)."""
    import secrets as random_codes

    survey = _survey(survey_id, need="editor")
    survey.sampling = {**survey.sampling, "test_salt": random_codes.token_hex(8)}
    db.session.commit()
    flash(de_en("Neue Testcodes erzeugt; die bisherigen gelten nicht mehr.",
                "New test codes generated; the earlier ones no longer work."), "success")
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#links")


def show_test_codes(survey, user):
    """Whether the page shows the test codes: only to "Bearbeiten", and never on an example survey, where they would
    let anyone add test persons to someone else's study (audit 2026-10-11, N3, decision 6a)."""
    from app import access

    return survey.can(user, "editor") and not access.showcased(survey, user)


@bp.route("/<sid:survey_id>/invites/print")
@login_required
def print_invites(survey_id):
    """The unused invitation codes with their QR codes, to print and cut (one card per person). Each joins a person,
    so only "Bearbeiten" sees them."""
    survey = _survey(survey_id, need="editor")
    cards = [(f"{survey.code}-{i['c']}", diary.qr_svg(diary.join_url(survey, f"{survey.code}-{i['c']}"), mask=0))
             for i in diary.invites(survey) if not i.get("used")]
    return render_template("diary/invites.html", survey=survey, cards=cards, lang=survey.default_language,
                           rejoin_mode=diary.rejoin_mode(survey))


def join_context(survey):
    """What the block "Beitreten" of "Datenerhebung" shows (diary/_join.html): the join link with its QR code, the test
    codes for those who may see them (computed only then: nothing of them in the page otherwise) and the invitation
    codes. On "Datenerhebung" since 2026-10-12, where a questionnaire has its participation link."""
    codes = {}
    if show_test_codes(survey, current_user):
        test, fast = diary.test_code(survey), diary.test_code(survey, fast=True)
        codes = {"test_code": test, "test_qr": diary.qr_svg(diary.join_url(survey, test)), "fast_code": fast,
                 "fast_qr": diary.qr_svg(diary.join_url(survey, fast))}
    return {"join_url": diary.join_url(survey), "qr": diary.qr_svg(diary.join_url(survey)), "show_tests": bool(codes), **codes,
            "invites": diary.invites(survey), "rejoin_mode": diary.rejoin_mode(survey), "may_edit": survey.can(current_user, "editor"),
            "personal": bool((survey.sampling or {}).get("invite_only")), **persons_context(survey)}


def persons_context(survey):
    """The block "Teilnehmende" (diary/_persons.html) on "Datenerhebung", beside "Beitreten": the persons with status,
    period, entries and answered prompts (moved from "Zeitplan", concept "Befragungstypen im Vergleich" 2026-10-17,
    T5). The counts, not the individual persons, for viewers (AZ-61, audit 2026-10-13).
    In pages of the database (app/tables.py), with the entries of the page's persons only, and without writing: the
    page read every person with every entry and its answers, 1.5 s and 1.4 MB at 1240 persons, and stored the status
    of persons whose entry part had been completed (performance audit 2026-10-18, PERF-05). That status is shown as
    it is now and stored where it changes: by the app's requests and the housekeeping (sweep)."""
    from app.tables import ROW_SIZES
    from app.tables_web import Listing

    review_count = db.session.scalar(db.select(db.func.count(Response.id)).filter_by(
        survey_id=survey.id, status="review")) or 0
    listing = Listing("dp", {"id": [Enrolment.id]}, "id", anchor="persons", sizes=ROW_SIZES)
    persons = [row[0] for row in listing.rows(db.select(Enrolment).filter_by(survey_id=survey.id))]
    by_person = diary._entries_by_person(survey, with_answers=True, persons=[e.id for e in persons])
    # The counts, not the individual persons, for viewers (AZ-61, audit 2026-10-13).
    persons_shown = survey.can(current_user, "editor")
    rows = []
    with db.session.no_autoflush:
        for e in persons:
            entries = by_person.get(e.id, [])
            status = diary.refresh(survey, e, entries=entries)
            answered, due, in_review = diary.compliance(survey, e, entries=entries, with_review=True)
            flags, last = diary.person_quality(e, status, entries, answered, due, diary.local_today(e))
            rows.append({"id": e.id, "fast": bool((e.settings or {}).get("clock")),
                         "pid": e.pid, "source": e.source, "status": status, "first": e.first_day, "last": e.last_day,
                         "entries": sum(1 for r in entries if r.status == Response.COMPLETED), "answered": answered,
                         "due": due, "in_review": in_review, "flags": flags, "last_entry": last})
            if e in db.session.dirty:
                db.session.expire(e)  # what refresh changed is shown, not stored by a GET
    # "Für alle beenden" while anyone is still in the study, on every page
    still_in = db.session.scalar(db.select(Enrolment.id).filter(
        Enrolment.survey_id == survey.id, Enrolment.status.in_((Enrolment.ACTIVE, Enrolment.PAUSED, Enrolment.PENDING)),
        db.or_(Enrolment.last_day.is_(None), Enrolment.last_day >= utcnow().date() - timedelta(days=1))).limit(1))
    return {"persons_shown": persons_shown, "review_count": review_count, "diary_rows": rows, "diary_list": listing,
            "may_edit": survey.can(current_user, "editor"), "diary_still_in": still_in is not None,
            "flagged": sum(1 for r in rows if r["flags"] and r["source"] == "real"),
            "diary_sources": [diary.VAN_BERKEL, diary.WRZUS, diary.JASO]}


def _weekdays():
    return [(1, de_en("Mo", "Mon")), (2, de_en("Di", "Tue")), (3, de_en("Mi", "Wed")), (4, de_en("Do", "Thu")),
            (5, de_en("Fr", "Fri")), (6, de_en("Sa", "Sat")), (7, de_en("So", "Sun"))]


def _week_context(survey):
    """What diary/_week.html needs on its own: after an autosave of the schedule it is drawn without the page."""
    return {"survey": survey, "lang": survey.default_language, "week": diary.week_preview(survey), "weekdays": _weekdays(),
            "modules": diary.modules(survey), "self_start": diary.self_start, "text_of": diary.text_of}


def _page(survey):
    lang = survey.default_language
    weekdays = _weekdays()
    return render_template("diary/schedule.html",
                           exit=(survey.sampling or {}).get("exit") or {}, exit_days=diary.EXIT_DAYS, survey=survey, lang=lang, modules=diary.modules(survey), part_of=diary.part_of,
                           text_of=diary.text_of, weekdays=weekdays,
                           per_day=diary.per_day, self_start=diary.self_start, open_end=diary.open_end(survey), summary_max=diary.SUMMARY_MAX, rejoin_mode=diary.rejoin_mode(survey),
                           locked=diary.locked(survey), max_modules=diary.MAX_MODULES,
                           week=diary.week_preview(survey), offline={m["key"]: diary.offline_ok(survey, m["key"]) for m in diary.modules(survey)},
                           may_edit=survey.can(current_user, "editor"), sources=[diary.VAN_BERKEL, diary.WRZUS], jaso=diary.JASO)
