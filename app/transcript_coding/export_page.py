"""The pages of the exports of "Interviews kodieren" (blueprint "transcript_coding"): the files of an analysis and
of the category system. How the files are built stands in app/transcript_coding/export.py, which has no pages
(architecture review 2026-11-29, E5)."""
import io

from flask import abort, send_file

from app import heavy
from app.transcript_coding import export
from app.transcript_coding.base import _in, may_export, signed_in_or_coder
from app.transcript_coding.pages import bp


def _exporting(code, pid):
    """(survey, project, actor) of an export: the team, an interviewer link where the analysis allows it; else 404."""
    survey, project, who = _in(code, pid)
    if not may_export(project, who):
        abort(404)
    return survey, project, who


@bp.route("/<code>/interviews/coding/<int:pid>/categories.xlsx")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def categories_xlsx(code, pid):
    survey, project, who = _exporting(code, pid)
    return send_file(io.BytesIO(export.build_xlsx(project, survey, who)), as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     download_name=f"kategoriensystem-{survey.code}-{project.id}.xlsx")


@bp.route("/<code>/interviews/coding/<int:pid>/categories.csv")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def categories_csv(code, pid):
    survey, project, who = _exporting(code, pid)
    return send_file(io.BytesIO(export.build_csv(project, survey, who)), as_attachment=True, mimetype="text/csv",
                     download_name=f"kategoriensystem-{survey.code}-{project.id}.csv")


@bp.route("/<code>/interviews/coding/<int:pid>/analysis.qdpx")
@signed_in_or_coder
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def project_file(code, pid):
    survey, project, who = _exporting(code, pid)
    return send_file(io.BytesIO(export.build_qdpx(project, survey, who)), as_attachment=True, mimetype="application/zip",
                     download_name=f"kodieren-{survey.code}-{project.id}.qdpx")


@bp.route("/<code>/interviews/coding/<int:pid>/categories.qdc")
@signed_in_or_coder
def codebook_file(code, pid):
    survey, project, who = _exporting(code, pid)
    return send_file(io.BytesIO(export.build_qdc(project, who)), as_attachment=True, mimetype="application/xml",
                     download_name=f"kategoriensystem-{survey.code}-{project.id}.qdc")
