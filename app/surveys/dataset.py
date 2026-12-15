"""The page "Datensatz ansehen" below the tab Export: the data set of a data pool as a table, page by page
(app/dataset_view.py). From the role "Bearbeiten" on, like the download (base.DATA_GET_ENDPOINTS)."""
from flask import abort, jsonify, make_response, render_template, request
from flask_login import login_required

from app import dataset_view, heavy, report_jobs_web
from app.surveys.base import bp, data_pool, get_survey, pool_counts


def _extras():
    """The columns the tab Export appends on request (scale scores, KonsortSWD variables), as there."""
    return request.args.get("scales") == "1", request.args.get("standard") == "1"


def _ready(survey, **_):
    """A kept table answers in the request at once; else a large survey is computed in a process of its own."""
    return dataset_view.kept(survey, data_pool(survey), *_extras()) is not None


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<sid:survey_id>/dataset")
@login_required
def dataset(survey_id):
    survey = get_survey(survey_id)
    if survey.kind == "interview":  # an interview guide has transcripts, no data set of answers
        abort(404)
    scales, standard = _extras()
    return _no_store(make_response(render_template(
        "surveys/dataset.html", survey=survey, pool=data_pool(survey), by_source=pool_counts(survey), scales=scales,
        standard=standard, per_page=dataset_view.PER_PAGE)))


@bp.route("/<sid:survey_id>/dataset/rows")
@login_required
@report_jobs_web.background(ready=_ready)
def dataset_rows(survey_id):
    """One page of the table as JSON: q (search), sort and desc, page, n (rows per page), codes=1 (codes instead of
    labels)."""
    survey = get_survey(survey_id)
    if survey.kind == "interview":
        abort(404)
    pool, (scales, standard) = data_pool(survey), _extras()
    found = dataset_view.kept(survey, pool, scales, standard)
    if found is None:
        if not heavy.hold():
            abort(heavy.busy())
        found = dataset_view.table(survey, pool, scales, standard)
    answer = dataset_view.page(found, query=request.args.get("q", "")[:100], sort=request.args.get("sort"),
                               desc=request.args.get("desc") == "1", number=request.args.get("page", 1, type=int),
                               per=request.args.get("n", 20, type=int), labels=request.args.get("codes") != "1")
    return _no_store(jsonify(answer))
