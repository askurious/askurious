"""The files of participants (element "Datei hochladen", app/items/file_upload.py) on the tab "Export": a page with
the files of the data pool per participation (images as small pictures, PDF files to download), one file, and all of
them as a ZIP. Response data: editors and admins only (DATA_GET_ENDPOINTS), never for viewers."""
from urllib.parse import urlencode

from flask import abort, render_template, request, send_file
from flask_login import login_required

from app import export, heavy
from app.items import file_upload
from app.surveys.base import bp, data_pool, get_survey

PER_PAGE = 25  # participations per page of the list


def _pool_responses(survey):
    pool = data_pool(survey)
    return export.participations(survey, pool["all"], pool["sources"])


@bp.route("/<sid:survey_id>/participant-files")
@login_required
def participant_files(survey_id):
    survey = get_survey(survey_id)
    if not file_upload.used(survey):
        abort(404)
    found = file_upload.listing(survey, _pool_responses(survey))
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
    found = file_upload.find(survey, pid, name)
    full = file_upload.path(survey.uid, pid, name) if found else None
    if not full:
        abort(404)
    pdf = name.endswith(".pdf")
    mime = "application/pdf" if pdf else ("image/png" if name.endswith(".png") else "image/jpeg")
    sent = send_file(full, mimetype=mime, as_attachment=pdf, download_name=file_upload.export_name(*found),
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
    if not file_upload.used(survey):
        abort(404)
    sent = send_file(file_upload.zip_file(survey, _pool_responses(survey)), mimetype="application/zip",
                     as_attachment=True, conditional=False,
                     download_name=f'{export.filename(survey, "dateien")[:-4]}.zip')
    sent.headers["Cache-Control"] = "no-store"
    return sent
