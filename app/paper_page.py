"""The pages of app/paper.py (the blueprint "paper"). Its logic stays in app/paper.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import io

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import autosave, heavy, paper, paper_pdf, paper_scan
from app.extensions import db
from app.lang import de_en
from app.models import PaperPage, PaperRun, PaperSheet, Response, utcnow
from app import storage


bp = Blueprint("paper", __name__, url_prefix="/surveys")


# --- routes --------------------------------------------------------------------------------------


def _survey(survey_id):
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="editor")
    if survey.live is not None or survey.interview is not None:
        abort(404)
    return survey


def _is_admin(survey):
    from app.models import SurveyMember

    role = survey.role_of(current_user)
    return role is not None and SurveyMember.LEVEL[role] >= SurveyMember.LEVEL["admin"]


def _back(survey):
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#paper")


def _sheet(survey, sheet_id):
    sheet = db.session.get(PaperSheet, sheet_id)
    if sheet is None or sheet.survey_id != survey.id:
        abort(404)
    return sheet


@bp.route("/<sid:survey_id>/paper/settings", methods=["POST"])
@login_required
@autosave.aware
def save_settings(survey_id):
    survey = _survey(survey_id)
    review, keep = request.form.get("review"), request.form.get("keep")
    # merged: the confirmation of the AI reading (ai_ok) stays (code review 2026-10-15, J3)
    survey.paper = {**(survey.paper or {}), "review": review if review in paper.REVIEW else "all",
                    "keep": keep if keep in paper.KEEP else "30"}
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/paper/runs", methods=["POST"])
@login_required
@heavy.limited  # up to MAX_SHEETS layouts and their PDF in the request (audit 2026-10-11, M11)
def new_run(survey_id):
    survey = _survey(survey_id)
    lang = request.form.get("language")
    count = request.form.get("count", type=int) or 0
    if lang not in paper.languages(survey):
        flash(de_en("Diese Sprache gibt es auf Papier noch nicht.", "This language is not available on paper yet."), "error")
        return _back(survey)
    if not 1 <= count <= paper.MAX_SHEETS:
        flash(de_en("Bitte 1 bis {n} Bögen.", "Please 1 to {n} sheets.", n=paper.MAX_SHEETS), "error")
        return _back(survey)
    from app import design

    errors = design.blocking(design.check(survey))
    if errors:
        flash(de_en("Der Fragebogen hat noch Fehler; erst danach lässt er sich drucken: {e}",
                    "The questionnaire still has errors; it can be printed only after that: {e}",
                    e="; ".join(f.message for f in errors[:3]) + (" …" if len(errors) > 3 else "")), "error")
        return _back(survey)
    size = request.form.get("size") if request.form.get("size") in paper_pdf.SCALES else "large"
    run = paper.create_run(survey, lang, count, current_user, duplex=request.form.get("duplex") == "1", size=size)
    db.session.commit()
    flash(de_en("{n} Bögen angelegt. Das PDF steht unter „1 · Drucken“.", "{n} sheets created. The PDF is under “1 · Print”.",
                n=count), "success")
    return redirect(url_for("surveys.field", survey_id=survey.id) + f"#paper-run-{run.id}")


@bp.route("/<sid:survey_id>/paper/runs/<int:run_id>.pdf")
@login_required
def run_pdf(survey_id, run_id):
    survey = _survey(survey_id)
    run = db.session.get(PaperRun, run_id)
    if run is None or run.survey_id != survey.id or not storage.isfile(paper.run_pdf_path(survey, run)):
        abort(404)
    return send_file(paper.run_pdf_path(survey, run), mimetype="application/pdf", as_attachment=True,
                     download_name=f"papierfragebogen-{survey.code}-{run.id}.pdf", max_age=0)


@bp.route("/<sid:survey_id>/paper/upload", methods=["POST"])
@login_required
def upload(survey_id):
    survey = _survey(survey_id)
    files = [f for f in request.files.getlist("scans") if f and f.filename]
    if not files:
        flash(de_en("Bitte eine Datei wählen.", "Please choose a file."), "error")
        return _back(survey)
    try:
        n = paper.accept_upload(survey, files, current_user)
    except ValueError as e:
        flash(str(e), "error")
        return _back(survey)
    flash(de_en("{n} Datei(en) werden gelesen.", "{n} file(s) are being read.", n=n), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/paper/find", methods=["POST"])
@login_required
def find(survey_id):
    survey = _survey(survey_id)
    key = paper_pdf.parse_number(request.form.get("number"))
    sheet = db.session.scalar(db.select(PaperSheet).filter_by(key=key, survey_id=survey.id)) if key else None
    if sheet is None:
        flash(de_en("Keinen Bogen mit dieser Nummer gefunden.", "No sheet with this number found."), "error")
        return _back(survey)
    return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>")
@login_required
def sheet_page(survey_id, sheet_id):
    survey = _survey(survey_id)
    sheet = _sheet(survey, sheet_id)
    # a sheet taken over is shown as it was read and checked, read-only, as long as its scans are kept
    found = paper.evaluate(survey, sheet) if sheet.state in ("scanned", "review", "done") else None
    if found is not None and sheet.state == "done" and not found["pages"]:
        found = None
    show_all = paper.settings(survey)["review"] == "all" or request.args.get("all") == "1" or sheet.state == "done"
    from app import ai_access

    own = ai_access.active() is not None if paper.ai_available() else False
    return render_template("surveys/paper_sheet.html", survey=survey, sheet=sheet, found=found, show_all=show_all,
                           paper_ai_on=paper.ai_available(), ai_ok=paper.ai_confirmed(survey), ai_own=own,
                           ai_notice=paper.ai_notice(own) if paper.ai_available() else None, ai_to=ai_access.recipient(),
                           ai_may_confirm=ai_access.may_confirm(survey),
                           ai_pending=paper.ai_pending(survey) if paper.ai_available() else [], ai_needs_own=paper.ai_needs_own(),
                           number=paper_pdf.sheet_number(sheet.key), run=db.session.get(PaperRun, sheet.run_id),
                           next_id=_next_open(survey, sheet), may_erase=_is_admin(survey))


def _next_open(survey, sheet, mine=False):
    """The next sheet to check; mine: in the four-eyes check, one this person did not check first."""
    query = db.select(PaperSheet.id).where(PaperSheet.survey_id == survey.id, PaperSheet.state == "review",
                                           PaperSheet.id != sheet.id)
    if mine or paper.settings(survey)["review"] == "four":
        query = query.where(db.or_(PaperSheet.checked_by.is_(None), PaperSheet.checked_by != current_user.id))
    return db.session.scalar(query.order_by(PaperSheet.id).limit(1))


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>", methods=["POST"])
@login_required
def sheet_save(survey_id, sheet_id):
    survey = _survey(survey_id)
    _sheet(survey, sheet_id)
    with paper._LOCK:  # two people (or a double click, or an upload) taking the same sheet over: only one does (P-S3)
        sheet = paper._locked(sheet_id, ("scanned", "review"))
        if sheet is None:
            db.session.rollback()
            abort(409)
        return _save_sheet(survey, sheet)


def _save_sheet(survey, sheet):
    found = paper.evaluate(survey, sheet)
    values = dict(sheet.values or {})
    for g in found["groups"].values():
        boxes = [e for e in g["fields"] if e["k"] == "box"]
        key = f"g_{g['key']}"
        if boxes and key in request.form:
            chosen = set(request.form.getlist(key))
            for e in boxes:
                want = "x" if e["v"] in chosen else "o"
                if want != e["state"] or str(e["i"]) in values:
                    values[str(e["i"])] = want
        for e in g["fields"]:
            if e["k"] == "write" and f"w_{e['i']}" in request.form:
                typed = request.form.get(f"w_{e['i']}", "").strip()[:2000]
                if typed != (values.get(str(e["i"])) or ""):
                    values["_ai"] = [i for i in values.get("_ai") or [] if i != e["i"]]  # changed by hand
                values[str(e["i"])] = typed
    sheet.values = values
    action = request.form.get("action")
    if action == "take":
        found = paper.evaluate(survey, sheet)
        if found["missing"] and not request.form.get("without_missing"):
            flash(de_en("Es fehlen noch Seiten dieses Bogens.", "Pages of this sheet are still missing."), "error")
            db.session.commit()
            return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))
        open_groups = [g for g in found["groups"].values() if g["issues"]
                       and not all("Handschrift" in i or "handwriting" in i for i in g["issues"])]
        if open_groups:
            flash(de_en("Noch {n} Stellen sind offen.", "{n} places are still open.", n=len(open_groups)), "error")
            db.session.commit()
            return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))
        if paper.settings(survey)["review"] == "four" and paper._consent_state(survey, found) != "no":
            if sheet.checked_by is None:  # the first check: a second person takes it over
                sheet.checked_by, sheet.checked_at = current_user.id, utcnow()
                db.session.commit()
                flash(de_en("Erste Prüfung gespeichert. Übernommen wird der Bogen, wenn eine zweite Person ihn prüft.",
                            "First check saved. The sheet is accepted once a second person checks it."), "success")
                nxt = _next_open(survey, sheet, mine=True)
                return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=nxt) if nxt else
                                url_for("surveys.field", survey_id=survey.id) + "#paper")
            if sheet.checked_by == current_user.id:
                flash(de_en("Die zweite Prüfung macht eine andere Person.", "The second check is done by another person."),
                      "error")
                db.session.commit()
                return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))
            values = dict(sheet.values or {})
            values["_second"] = True  # who checked second is not kept, only that someone else did
            sheet.values = values
        sheet.checked_at = utcnow()
        try:
            response = paper.take_over(survey, sheet, found, current_user if sheet.checked_by is None else None)
        except paper.Changed as e:  # raised before anything of a participation was made: the typed values are kept
            flash(str(e), "error")
            db.session.commit()
            return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))
        db.session.commit()
        flash(de_en("Bogen übernommen.", "Sheet accepted.") if response is not None else
              de_en("Ohne Einwilligung: Der Bogen wurde nicht gespeichert.", "No consent: the sheet was not stored."),
              "success")
        nxt = _next_open(survey, sheet)
        if nxt:
            return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=nxt))
        return _back(survey)
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))


@bp.route("/<sid:survey_id>/paper/ai-informed", methods=["POST"])
@login_required
def ai_informed(survey_id):
    """The tick before the first AI reading: the participants were told their handwriting may go to the AI service."""
    from app import ai_access

    survey = _survey(survey_id)
    team = {r["key"]: r for r in ai_access.team_recipients(survey) if r["own"]}  # own accesses only (2026-10-21)
    to = team.get(request.form.get("to") or ai_access.recipient_key())
    if not ai_access.may_confirm(survey):  # P-S6, decision 6a: the owner or an admin of the survey, not "Bearbeiten"
        flash(de_en("Diese Bestätigung gibt, wem die Befragung gehört, oder ein Admin der Befragung.",
                    "This confirmation is given by the owner or an admin of the survey."), "error")
    elif not request.form.get("informed"):
        flash(de_en("Bitte bestätigen Sie, dass die Teilnehmenden informiert wurden.",
                    "Please confirm that the participants were told."), "error")
    elif to is None:
        flash(de_en("Diesen KI-Dienst nutzt keine beteiligte Person mehr.", "No one involved uses this AI service any more."),
              "error")
    else:  # K3: the confirmation names its recipient
        survey.paper = {**(survey.paper or {}), "ai_ok": ai_access.confirm(paper.settings(survey)["ai_ok"], to["key"],
                                                                           to["name"], current_user.id)}
        db.session.commit()
    return redirect(paper._local(request.form.get("back")) or url_for("surveys.field", survey_id=survey.id) + "#paper")


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>/read", methods=["POST"])
@login_required
def sheet_read(survey_id, sheet_id):
    """Read the handwriting of a sheet with AI (violet): a suggestion in every field until someone takes it over."""
    from app import ai

    survey = _survey(survey_id)
    sheet = _sheet(survey, sheet_id)
    if sheet.state not in ("scanned", "review") or not paper.ai_available() or not paper.ai_confirmed(survey):
        abort(404)
    try:
        n = paper.read_with_ai(survey, sheet)
        if n is None:
            flash(de_en("Der Bogen wurde inzwischen gelöscht, verworfen oder übernommen; nichts gelesen.",
                        "The sheet was deleted, thrown away or accepted in the meantime; nothing was read."), "error")
            return _back(survey)
        flash(de_en("{n} Felder gelesen: bitte prüfen, erst „Übernehmen“ macht sie gültig.",
                    "{n} fields read: please check them; only “Accept” makes them count.", n=n), "success")
    except ai.AIError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id))


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>/discard", methods=["POST"])
@login_required
def sheet_discard(survey_id, sheet_id):
    """Throw a sheet away before it is taken over (e.g. a sheet filled in for practice)."""
    survey = _survey(survey_id)
    _sheet(survey, sheet_id)
    with paper._LOCK:
        sheet = paper._locked(sheet_id, ("printed", "scanned", "review"))
        if sheet is None:
            db.session.rollback()
            abort(409)
        if sheet.state in ("scanned", "review") and not survey.can(current_user, "admin"):
            db.session.rollback()
            abort(403)
        paper.drop_scans(survey, sheet)
        sheet.state = "discarded"
        db.session.commit()
    flash(de_en("Bogen verworfen.", "Sheet discarded."), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>/erase", methods=["POST"])
@login_required
def sheet_erase(survey_id, sheet_id):
    """A deletion request without a code, by the sheet's number: its participation, scans and typed values go; a sheet
    not yet scanned is refused when it comes. As a deletion online (surveys.erase_request): only admins of the survey,
    with a fresh sign-in and, for a participation, a reason for the seal chain (audit 2026-10-10, P-S4)."""
    from app import erasure, seal
    from app import accounts_web
    from app.surveys import get_survey

    get_survey(survey_id, need="admin")
    survey = _survey(survey_id)
    sheet = _sheet(survey, sheet_id)
    page = url_for("paper.sheet_page", survey_id=survey.id, sheet_id=sheet.id)
    reason = seal.request_reason(request.form.get("why") or "wish", request.form.get("why_text", ""))
    if sheet.response_id and reason is None:
        flash(de_en("Bitte einen Grund wählen; „anderer Rechtsgrund“ braucht {a} bis {b} Zeichen.",
                    "Please pick a reason; “another legal ground” needs {a} to {b} characters.",
                    a=seal.WHY_MIN, b=seal.WHY_MAX), "error")
        return redirect(page)
    again = accounts_web.need_fresh(page)
    if again:
        return again
    with paper._LOCK:
        sheet = paper._locked(sheet_id)
        if sheet is None or sheet.state == "erased":
            db.session.rollback()
            return _back(survey)
        if sheet.response_id:
            response = db.session.get(Response, sheet.response_id)
            # only the sheet's own participation: on SQLite the number of a participation deleted with the period
            # "answers" (sheets from before that cleared it) can belong to a stranger's by now (audit 2026-10-21, B1)
            if response is not None and response.survey_id == survey.id and response.channel == "paper":
                erasure.erase(survey, [response], "request", reason=reason)  # commits
                sheet = paper._locked(sheet_id)
        paper.drop_scans(survey, sheet)
        paper._drop_doubles(survey, sheet)
        sheet.state, sheet.destroy, sheet.response_id = "erased", True, None
        db.session.commit()
    flash(de_en("Bogen {n} gelöscht. Bitte vernichten Sie auch das Papier.", "Sheet {n} deleted. Please destroy the paper too.",
                n=paper_pdf.sheet_number(sheet.key)), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>/destroyed", methods=["POST"])
@login_required
def sheet_destroyed(survey_id, sheet_id):
    """The note "destroy the paper" goes: only for admins of the survey, who alone may delete a sheet (code review
    2026-10-15, J4)."""
    from app.surveys import get_survey

    get_survey(survey_id, need="admin")
    survey = _survey(survey_id)
    sheet = _sheet(survey, sheet_id)
    sheet.destroy = False
    db.session.commit()
    return _back(survey)


@bp.route("/<sid:survey_id>/paper/pages/<int:page_id>/remove", methods=["POST"])
@login_required
def page_remove(survey_id, page_id):
    survey = _survey(survey_id)
    page = db.session.get(PaperPage, page_id)
    if page is None or page.survey_id != survey.id or page.state == "read":
        abort(404)
    if not survey.can(current_user, "admin"):
        abort(403)
    paper._remove_file(survey, page.filename)
    db.session.delete(page)
    db.session.commit()
    return _back(survey)


def _image_response(img, fmt="PNG"):
    out = io.BytesIO()
    img.save(out, fmt, quality=80) if fmt == "JPEG" else img.save(out, fmt)
    out.seek(0)
    resp = send_file(out, mimetype="image/png" if fmt == "PNG" else "image/jpeg", max_age=0)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _open_scan(survey, page):
    from PIL import Image

    path = paper.scan_path(survey, page.filename)
    if not path or not storage.isfile(path):
        abort(404)
    return Image.open(path)


@bp.route("/<sid:survey_id>/paper/pages/<int:page_id>.jpg")
@login_required
def page_image(survey_id, page_id):
    """A whole scanned page, smaller; for a page of a sheet with its fields drawn in (green ticked, amber uncertain)."""
    from PIL import ImageDraw

    survey = _survey(survey_id)
    page = db.session.get(PaperPage, page_id)
    if page is None or page.survey_id != survey.id:
        abort(404)
    img = _open_scan(survey, page).convert("RGB")
    if page.sheet_id and page.reading and page.reading.get("H"):
        sheet = db.session.get(PaperSheet, page.sheet_id)
        found = paper.evaluate(survey, sheet)
        draw = ImageDraw.Draw(img)
        import numpy as np

        H = np.asarray(page.reading["H"])
        for e in found["fields"]:
            if e["p"] != page.page:
                continue
            xs, ys = paper_scan.apply(H, [e["x"], e["x"] + e["w"]], [e["y"], e["y"] + e["h"]])
            colour = {"x": (0, 150, 60), "?": (230, 140, 0), "f": (120, 120, 120), "ink": (40, 90, 200)}.get(e["state"])
            if colour:
                draw.rectangle([xs[0] - 3, ys[0] - 3, xs[1] + 3, ys[1] + 3], outline=colour, width=4)
    img.thumbnail((1400, 1980))
    return _image_response(img, "JPEG")


@bp.route("/<sid:survey_id>/paper/sheets/<int:sheet_id>/part/<int:index>.png")
@login_required
def part_image(survey_id, sheet_id, index):
    """The part of the scan around a field, or around all fields of its group (`?group=1`), straightened."""
    survey = _survey(survey_id)
    sheet = _sheet(survey, sheet_id)
    plan = paper.plan_of(sheet)
    if not 0 <= index < len(plan["fields"]):
        abort(404)
    field = plan["fields"][index]
    page = paper.pages_of(sheet).get(field["p"])
    if page is None or not (page.reading or {}).get("H"):
        abort(404)
    area = field
    if request.args.get("group") and field.get("g"):
        same = [f for f in plan["fields"] if f.get("g") == field["g"] and f["p"] == field["p"]]
        x0, y0 = min(f["x"] for f in same), min(f["y"] for f in same)
        x1, y1 = max(f["x"] + f["w"] for f in same), max(f["y"] + f["h"] for f in same)
        area = {"x": max(paper_pdf.LEFT - 2, x0 - 60 if x1 - x0 < 30 else x0), "y": y0,
                "w": 0, "h": y1 - y0}
        area["w"] = max(x1, area["x"] + 40) - area["x"] + (100 if x1 - x0 < 30 else 0)
        area["w"] = min(area["w"], paper_pdf.RIGHT + 2 - area["x"])
    img = paper_scan.snippet(_open_scan(survey, page), page.reading["H"], area, pad=2.5,
                             scale=5.0 if area["w"] > 100 else 7.0)
    return _image_response(img)
