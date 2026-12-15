"""Data exports: SPSS, jamovi, R, voice messages, comments, Word questionnaire, conjoint, loops; the files of
participants (element "Datei hochladen": a page with the files of the data pool per participation, images as small
pictures, PDF files to download; one file; all of them as a ZIP; editors and admins only, DATA_GET_ENDPOINTS)."""
from urllib.parse import urlencode

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import column_letters, export, heavy, report_jobs_web, results_tables, weights
from app import export_spss as spss_files  # the module (export_spss is the route below)
from app.extensions import db
from app.items import get as item_kind
from app.lang import de_en
from app.surveys.base import bp, data_pool, get_survey, stored_pool
from app.surveys.data import rds_body, with_scales, with_standard


@bp.route("/<sid:survey_id>/export/spss.zip")
@login_required
@report_jobs_web.background
@heavy.limited
def export_spss(survey_id):
    """The data for SPSS: CSV plus a syntax file with variable and value labels (ZIP)."""
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    pool = data_pool(survey)
    body = spss_files.spss_zip(survey, include_incomplete=pool["all"], sources=pool["sources"],
                           speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=with_scales(),
                           standard=with_standard())
    return FlaskResponse(body, mimetype="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "spss")[:-4]}.zip"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/voice-messages.zip")
@login_required
@heavy.limited
def export_voice(survey_id):
    """The recordings of the voice messages (app/items/voice.py) of the data pool, named as in <code>_audio."""
    from flask import send_file

    from app import export
    from app.items import voice

    survey = get_survey(survey_id)
    if not voice.used(survey):
        abort(404)
    pool = data_pool(survey)
    responses = export._responses(survey, pool["all"], pool["sources"])
    response = send_file(voice.zip_file(survey, responses), mimetype="application/zip", as_attachment=True, conditional=False,
                         download_name=f'{export.filename(survey, "sprachnachrichten")[:-4]}.zip')
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<sid:survey_id>/export/comments.csv")
@login_required
@heavy.limited
def export_comments(survey_id):
    """All comments from test runs and how they were handled."""
    from flask import Response as FlaskResponse

    from app import access, comments, export

    survey = get_survey(survey_id)
    if access.showcase_only(current_user, survey):  # the team's notes on an example survey stay with the team (M6)
        abort(404)
    return FlaskResponse(comments.to_csv(survey), mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "comments")}"', "Cache-Control": "no-store"})


@bp.route("/<sid:survey_id>/export/comments.zip")
@login_required
@heavy.limited
def export_comments_zip(survey_id):
    """The comments with their images: comments.csv and bilder/<comment id>.png|jpg."""
    from flask import send_file

    from app import access, comment_shots, comments, export

    survey = get_survey(survey_id)
    if access.showcase_only(current_user, survey):  # the team's notes on an example survey stay with the team (M6)
        abort(404)
    data = comment_shots.zip_file(survey, comments.to_csv(survey), comments.all_for(survey))
    response = send_file(data, mimetype="application/zip", as_attachment=True, conditional=False,
                         download_name=f'{export.filename(survey, "comments")[:-4]}.zip')
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<sid:survey_id>/export/data.sav")
@login_required
@report_jobs_web.background
@heavy.limited
def export_sav(survey_id):
    """The data as an SPSS system file (.sav) with variable and value labels and measurement levels."""
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    pool = data_pool(survey)
    body = spss_files.spss_sav(survey, include_incomplete=pool["all"], sources=pool["sources"],
                           speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=with_scales(),
                           standard=with_standard())
    return FlaskResponse(body, mimetype="application/x-spss-sav", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "spss")[:-4]}.sav"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/data.omv")
@login_required
@report_jobs_web.background
@heavy.limited
def export_omv(survey_id):
    """The data as a jamovi file (.omv) with descriptions, levels and measurement levels."""
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    pool = data_pool(survey)
    body = spss_files.jamovi_omv(survey, include_incomplete=pool["all"], sources=pool["sources"],
                             speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=with_scales(),
                           standard=with_standard())
    return FlaskResponse(body, mimetype="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "jamovi")[:-4]}.omv"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/data.rds")
@login_required
@report_jobs_web.background
@heavy.limited
def export_rds(survey_id):
    """The data as an R file (.rds): a data frame with descriptions and value labels."""
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    body = rds_body(survey, data_pool(survey), with_scales(), with_standard())
    return FlaskResponse(body, mimetype="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "r")[:-4]}.rds"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/data.dta")
@login_required
@report_jobs_web.background
@heavy.limited
def export_dta(survey_id):
    """The data as a Stata file (.dta, Stata 14 and later) with variable labels, value labels and missing values."""
    from flask import Response as FlaskResponse

    survey = get_survey(survey_id)
    pool = data_pool(survey)
    body = spss_files.stata_dta(survey, include_incomplete=pool["all"], sources=pool["sources"],
                                speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=with_scales(),
                                standard=with_standard())
    return FlaskResponse(body, mimetype="application/x-stata-dta", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "stata")[:-4]}.dta"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/model.R")
@login_required
def export_sem_r(survey_id):
    """The structural equation model of the study plan as an R script for the .rds export (lavaan; seminr for PLS),
    app/sem/model.r_script."""
    from flask import Response as FlaskResponse

    from app import export
    from app.sem import r_script as sem_r_script

    survey = get_survey(survey_id)
    rds_name = f'{export.filename(survey, "r")[:-4]}.rds'
    lang = "en" if request.args.get("lang") == "en" else ("en" if _english() else "de")
    script = sem_r_script.r_script(survey, rds_name, lang)
    if script is None:
        abort(404)
    return FlaskResponse(script, mimetype="text/plain; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "sem")[:-4]}.R"',
        "Cache-Control": "no-store",
    })


def _english():
    from app.lang import english

    return english()


@bp.route("/<sid:survey_id>/export/questionnaire.docx")
@bp.route("/<sid:survey_id>/export/questionnaire-<version>.docx")
@login_required
@heavy.limited
def export_docx(survey_id, version="print"):
    """The questionnaire for paper as a Word document (app/questionnaire_docx.py); no answers in it, for every role.
    The version with codebook is no longer offered (2026-11-05): the survey material (PDF) documents the
    questionnaire."""
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    try:
        from app import questionnaire_docx
    except ImportError:  # python-docx is missing on a server whose vendor/ was built before it was needed
        current_app.logger.exception("Word export without python-docx")
        flash(de_en("Der Word-Export geht auf diesem Server gerade nicht: Das Paket python-docx fehlt. Die Python-Pakete "
                    "(vendor/) müssen neu gebaut und hochgeladen werden; /healthz zeigt, welche Pakete fehlen.",
                    "The Word export does not work on this server at the moment: the package python-docx is missing. "
                    "The Python packages (vendor/) must be rebuilt and uploaded; /healthz shows which packages are "
                    "missing."), "error")
        return redirect(url_for("surveys.data", survey_id=survey.id))
    if version != "print":
        abort(404)
    name = "fragebogen-papier"
    from app import transfer

    try:
        body = questionnaire_docx.build(survey, version)
    except transfer.ExportTooLarge as exc:
        abort(413, description=str(exc))
    return FlaskResponse(body, headers={
        "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "Content-Disposition": f'attachment; filename="{export.filename(survey, name)[:-4]}.docx"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/ddi-lifecycle.xml")
@login_required
@heavy.limited
def export_ddi(survey_id):
    """The survey as DDI Lifecycle 4.0 XML (app/ddi.py): study, questionnaire with flow, questions, code lists and
    variables, no answers; for every role, like the codebook."""
    from flask import Response as FlaskResponse

    from app import ddi, export

    survey = get_survey(survey_id)
    body = ddi.build(survey)
    return FlaskResponse(body, mimetype="application/xml", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "ddi-lifecycle-4")[:-4]}.xml"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/ddi-codebook.xml")
@login_required
@heavy.limited
def export_ddi_codebook(survey_id):
    """The survey as DDI Codebook 2.5 XML (app/ddi_codebook.py), the version CESSDA's catalogue, validator and
    European Question Bank read; no answers, for every role like the Lifecycle file."""
    from flask import Response as FlaskResponse

    from app import ddi_codebook, export

    survey = get_survey(survey_id)
    body = ddi_codebook.build(survey)
    return FlaskResponse(body, mimetype="application/xml", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "ddi-codebook-2-5")[:-4]}.xml"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/cdif.jsonld")
@login_required
@heavy.limited
def export_cdif(survey_id):
    """The survey as CDIF JSON-LD (app/cdif.py): the data set and its columns for catalogues, no answers; for every
    role, like the codebook."""
    from flask import Response as FlaskResponse

    from app import cdif, export

    survey = get_survey(survey_id)
    return FlaskResponse(cdif.build(survey), mimetype="application/ld+json", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "cdif")[:-4]}.jsonld"',
        "Cache-Control": "no-store",
    })


def _report_kept(survey, **_):
    """The report can answer in the request: the results of the saved pool are kept and current."""
    from app import results as res
    from app import results_store

    f = {**data_pool(survey, values={}, drop=True), "drop": True, "speed_real": True, "weighted": False}
    kept = results_store.load(survey, results_store.fingerprint(survey, f), f)
    return kept is not None and not res.refresh_estimates(kept[0], survey)


@bp.route("/<sid:survey_id>/export/ergebnisbericht.pdf")
@login_required
@report_jobs_web.background(ready=_report_kept)
def export_results_pdf(survey_id):
    """All results of the saved data pool as one PDF after APA 7 (app/results_pdf.py), for every role that sees the
    results; aggregates only, no free texts, in the language of the person downloading (Ralf, 2026-10-26)."""
    from flask import Response as FlaskResponse

    from app import results_pdf

    survey = get_survey(survey_id)
    body = results_pdf.build(survey)
    return FlaskResponse(body, headers={
        "Content-Type": "application/pdf",
        "Content-Disposition": f'attachment; filename="{results_pdf.filename(survey)}"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/results-tables.zip")
@login_required
@report_jobs_web.background(ready=_report_kept)
def export_results_tables(survey_id):
    """The results of the report as tables for programs: a ZIP of CSV files (app/results_tables.py), for every role
    that gets the report; aggregates only, no free texts, the separator as chosen on the export page."""
    from flask import Response as FlaskResponse

    survey = get_survey(survey_id)
    sep = "semicolon" if request.args.get("sep") == "semicolon" else "comma"
    body = results_tables.build(survey, separator=sep)
    return FlaskResponse(body, headers={
        "Content-Type": "application/zip",
        "Content-Disposition": f'attachment; filename="{results_tables.filename(survey)}"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/results-tables.xlsx")
@login_required
@report_jobs_web.background(ready=_report_kept)
def export_results_xlsx(survey_id):
    """The same tables as one Excel file, a sheet per table (results_tables.build_xlsx; Ralf, 2026-11-26); roles and
    content as the ZIP."""
    from flask import Response as FlaskResponse

    survey = get_survey(survey_id)
    return FlaskResponse(results_tables.build_xlsx(survey), headers={
        "Content-Type": results_tables.XLSX_MIME,
        "Content-Disposition": f'attachment; filename="{results_tables.filename_xlsx(survey)}"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/kreuztabellen.xlsx")
@login_required
@report_jobs_web.background
@heavy.limited
def export_crosstabs(survey_id):
    """Cross tables with significance letters as one Excel file (app/results_tables.py, decision E4.1): up to three group
    variables (gruppen, repeated) side by side with "Gesamt", the level of the letters (niveau: 90, 95, 99), weighted
    with gewichtet=1 when a weighting is set; from the saved data pool without the marked ones."""
    from flask import Response as FlaskResponse

    survey = get_survey(survey_id)
    f = {**stored_pool(survey, drop=True), "speed_real": True,
         "weighted": request.args.get("gewichtet") == "1" and weights.active(survey)}
    keys = [k for k in request.args.getlist("gruppen") if k][:results_tables.CROSSTAB_VARS]
    body = results_tables.crosstabs_xlsx(survey, f, keys, column_letters.level(request.args.get("niveau")))
    return FlaskResponse(body, headers={
        "Content-Type": results_tables.XLSX_MIME,
        "Content-Disposition": f'attachment; filename="{results_tables.filename_crosstabs(survey)}"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/survey-material.pdf")
@login_required
@heavy.limited
def export_study_material(survey_id):
    """The survey material as PDF (app/study_material.py): the questionnaire as participants see it and with notes on
    logic, randomisation and checks; no answers in it, for every role, in the language of the person downloading."""
    from flask import Response as FlaskResponse

    from app import experimental_web, export, study_conditions, study_material

    survey = get_survey(survey_id)
    wanted = request.args.get("compare")  # how part 3 shows the conditions; only a known one counts
    compare = wanted if wanted in study_conditions.MODES else study_conditions.DOWNLOAD
    if request.args.get("variants") == "1":  # ticked on the export page: the ZIP with one PDF per variant
        experimental_web.require("material_variants")
        count = study_material.variants_of(survey)
        if not 2 <= count <= study_material.VARIANTS_MAX:
            flash(de_en("Diese Befragung hat {n} Varianten; der Download aller Varianten geht bis {m}.",
                        "This survey has {n} variants; the download of all variants goes up to {m}.",
                        n=count, m=study_material.VARIANTS_MAX), "error")
            return redirect(url_for("surveys.data", survey_id=survey.id))
        return FlaskResponse(study_material.variants_zip(survey, compare=compare), headers={
            "Content-Type": "application/zip",
            "Content-Disposition": f'attachment; filename="{export.filename(survey, "befragungsmaterial-varianten")[:-4]}.zip"',
            "Cache-Control": "no-store",
        })
    body = study_material.build(survey, compare=compare)
    return FlaskResponse(body, headers={
        "Content-Type": "application/pdf",
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "befragungsmaterial")[:-4]}.pdf"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/datenfluss.docx")
@login_required
@heavy.limited
def export_data_flow(survey_id):
    """The data flow of the survey as a Word table, filled from its settings (app/data_flow_docx.py); no answers in
    it, for every role (comparison with the RWTH example table of data flows 2026-10-20, F)."""
    from flask import Response as FlaskResponse

    from app import data_flow_docx, export

    survey = get_survey(survey_id)
    return FlaskResponse(data_flow_docx.build(survey), headers={
        "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "datenfluss")[:-4]}.docx"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/constructs.md")
@login_required
def export_constructs(survey_id):
    from flask import Response as FlaskResponse

    from app import export

    survey = get_survey(survey_id)
    return FlaskResponse(export.constructs_md(survey), mimetype="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "constructs")[:-4]}.md"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/references.<fmt>")
@login_required
def export_references(survey_id, fmt):
    """The references of the survey's constructs for a reference manager (app/bibliography.py): BibTeX or RIS."""
    from flask import Response as FlaskResponse

    from app import bibliography, export

    if fmt not in ("bib", "ris"):
        abort(404)
    survey = get_survey(survey_id)
    items = bibliography.collect(c for c, _ in export.used_constructs(survey))
    body = bibliography.bibtex(items) if fmt == "bib" else bibliography.ris(items)
    return FlaskResponse(body, mimetype=("application/x-bibtex" if fmt == "bib" else "application/x-research-info-systems")
                         + "; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, "literatur")[:-4]}.{fmt}"',
        "Cache-Control": "no-store",
    })


@bp.route("/<sid:survey_id>/export/conjoint/<int:item_id>.csv")
@login_required
def export_conjoint(survey_id, item_id):
    from flask import Response as FlaskResponse

    from app import export, export_long
    from app.models import Item

    survey = get_survey(survey_id)
    item = db.session.get(Item, item_id)
    if item is None or not item.kind.long_export or item.block.survey_id != survey.id:
        abort(404)
    pool = data_pool(survey)
    body = export_long.long_csv(survey, item, include_incomplete=pool["all"],
                           separator="semicolon" if request.args.get("sep") == "semicolon" else "comma",
                           sources=pool["sources"], drop_speeders=pool["drop"])
    return FlaskResponse(body, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{export.filename(survey, f"{item.kind.long_export}-{item.code}")}"',
        "Cache-Control": "no-store"})


@bp.route("/<sid:survey_id>/export/vignettes/<nid>.csv")
@login_required
def export_vignettes(survey_id, nid):
    """Long format of a vignette loop (app/vignettes.py)."""
    from flask import Response as FlaskResponse

    from app import export, export_long, flow, vignettes

    survey = get_survey(survey_id)
    node, _ = flow.find(flow.tree(survey), nid)
    if not vignettes.is_vignettes(node):
        abort(404)
    pool = data_pool(survey)
    body = export_long.vignettes_long_csv(survey, node, include_incomplete=pool["all"],
                                     separator="semicolon" if request.args.get("sep") == "semicolon" else "comma",
                                     sources=pool["sources"], drop_speeders=pool["drop"])
    name = export.filename(survey, "vignetten-" + str(node.get("code") or nid))
    return FlaskResponse(body, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store"})


@bp.route("/<sid:survey_id>/export/looplong/<nid>.csv")
@login_required
def export_loop_long(survey_id, nid):
    """Long format of a loop with a table (export_long.loop_long_csv): one row per person and pass."""
    from flask import Response as FlaskResponse

    from app import export, export_long, flow

    survey = get_survey(survey_id)
    node, _ = flow.find(flow.tree(survey), nid)
    if node is None or node.get("id") not in {n["id"] for n in export_long.loop_long_nodes(survey)}:
        abort(404)
    pool = data_pool(survey)
    body = export_long.loop_long_csv(survey, node, include_incomplete=pool["all"],
                                separator="semicolon" if request.args.get("sep") == "semicolon" else "comma",
                                sources=pool["sources"], drop_speeders=pool["drop"])
    name = export.filename(survey, "schleife-" + str(node.get("code") or nid) + "-lang")
    return FlaskResponse(body, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store"})


@bp.route("/<sid:survey_id>/export/loop/<nid>.csv")
@login_required
def export_loop_table(survey_id, nid):
    """The table of a loop: one row per pass, a column per column of the table (export_long.loop_table_rows). Holds no
    answers, so every role may download it, like the codebook."""
    from flask import Response as FlaskResponse

    from app import export, export_long, flow

    survey = get_survey(survey_id)
    node, _ = flow.find(flow.tree(survey), nid)
    if node is None or node.get("t") != "loop":
        abort(404)
    body = export_long.loop_table_csv(survey, node, separator="semicolon" if request.args.get("sep") == "semicolon" else "comma")
    name = export.filename(survey, export_long.loop_table_name(node)[:-4])  # "…-loop1_table-<date>.csv", as the codebook names it
    return FlaskResponse(body, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store"})


# --- the files of participants (element "Datei hochladen") -------------------------------------------------------

PER_PAGE = 25  # participations per page of the list


def _files():
    """The files of participants (app/items/file_upload.py), reached through the registry."""
    return item_kind("file_upload").files


def _pool_responses(survey):
    pool = data_pool(survey)
    return export.participations(survey, pool["all"], pool["sources"])


@bp.route("/<sid:survey_id>/participant-files")
@login_required
def participant_files(survey_id):
    survey = get_survey(survey_id)
    if not _files().used(survey):
        abort(404)
    found = _files().listing(survey, _pool_responses(survey))
    page = max(1, request.args.get("page", 1, type=int) or 1)
    pages = max(1, -(-len(found) // PER_PAGE))
    page = min(page, pages)
    keep = urlencode([(k, v) for k, v in request.args.items(multi=True) if k != "page"])
    return render_template("surveys/participant_files.html", survey=survey, page=page, pages=pages, keep=keep,
                           total=len(found), rows=found[(page - 1) * PER_PAGE:page * PER_PAGE])


@bp.route("/<sid:survey_id>/participant-files/<pid>/<name>")
@login_required
def participant_file(survey_id, pid, name):
    """One file: an image shown in the page, a PDF only downloaded (never shown embedded)."""
    survey = get_survey(survey_id)
    found = _files().find(survey, pid, name)
    full = _files().path(survey.uid, pid, name) if found else None
    if not full:
        abort(404)
    pdf = name.endswith(".pdf")
    mime = "application/pdf" if pdf else ("image/png" if name.endswith(".png") else "image/jpeg")
    sent = send_file(full, mimetype=mime, as_attachment=pdf, download_name=_files().export_name(*found),
                     conditional=False)
    sent.headers["Cache-Control"] = "no-store"
    sent.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return sent


@bp.route("/<sid:survey_id>/export/participant-files.zip")
@login_required
@heavy.limited
def export_participant_files(survey_id):
    """All files of the data pool, named as in the column <code>_dateien."""
    survey = get_survey(survey_id)
    if not _files().used(survey):
        abort(404)
    sent = send_file(_files().zip_file(survey, _pool_responses(survey)), mimetype="application/zip",
                     as_attachment=True, conditional=False,
                     download_name=f'{export.filename(survey, "dateien")[:-4]}.zip')
    sent.headers["Cache-Control"] = "no-store"
    return sent
