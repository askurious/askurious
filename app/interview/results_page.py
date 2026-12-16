"""The page of the results of the tasks of an interview guide and its downloads. What is counted and written stands in
app/interview/results.py, which has no pages (architecture review 2026-11-29, E5)."""
import io

from flask import Blueprint, abort, current_app, render_template, request, send_file
from flask_login import current_user, login_required

from app import heavy, hosts
from app.interview import base as interview
from app.interview import data as interview_data
from app.interview import results as interview_results
from app.lang import de_en

bp = Blueprint("interview_results", __name__, url_prefix="/guide")


def _results_survey(code):
    """(survey, interviewer access or None) for the results page: a researcher with "Bearbeiten", or an interviewer
    link with the Sichtrecht "alle Interviews und Ergebnisse" (Ralf 2026-11-05); the export, the settings and the
    guide stay closed to such a link."""
    from app import interviewer

    if current_user.is_authenticated:
        survey = interviewer.guide(code)
        if interviewer.actor(survey) is None or survey.can(current_user, "editor"):
            return interview_results._survey(code), None
    else:
        survey = interviewer.guide(code)
    access = interviewer.current(survey)
    if not interviewer.sees_results(access):
        if current_user.is_authenticated:
            return interview_results._survey(code), None  # the refusal a researcher got before
        abort(404)
    return survey, access


@bp.route("/<code>/interviews/analysis")
@hosts.link_page
def page(code):
    from app import interviewer
    from app import results as res
    from app.interview import tasks as interview_tasks
    from app.interview.ai import KRUSE
    from app.items.guide_question import HELFFERICH

    if not (current_user.is_authenticated or interviewer.any_session()):
        return current_app.login_manager.unauthorized()
    survey, access = _results_survey(code)
    trials = request.args.get("probe") == "1"
    interviews = interview_results.rows(survey, trials)
    form_items = interview_results.answer_items(survey)  # the tasks, then the Kurzfragebogen and the Postskript (case overview)
    short = interview_results.short_results(survey, trials)
    short_cited = res.page_sources(short) if short else []  # Wilson, mode etc. of the Kurzfragebogen
    from app.transcript_coding import base as transcript_coding

    # "Kodieren" only where it leads somewhere: the team of the guide, or a member of one of its analyses
    coding_link = access is None and (transcript_coding.team(survey) or bool(transcript_coding.projects_for(survey, current_user)))
    return render_template("interview/results.html", survey=survey, interviews=interviews, trials=trials, coding_link=coding_link,
                           coverage=interview_results.coverage(survey, interviews), durations=interview_results.durations(survey, interviews),
                           general_notes=interview_results.general_notes(interviews), form_items=form_items, short=short, f={"weighted": False}, as_interviewer=access is not None, marks=interview_results.STATE_MARK, words=interview_results.state_words(),
                           has_tasks=bool(interview_tasks.tasks(survey)),
                           answer_text=interview_results.answer_text, source_mark=interview_results.source_mark, stamp=interview_results.stamp, iv_modes=interview.modes(), day=interview.day_text,
                           duration=interview_data.duration_seconds, correction=interview_data.correction, minutes=interview_data.minutes,
                           notes=res.footnotes(short_cited), item_notes=interview_results.notes(survey, interviews),
                           sources=[(de_en("Abdeckung und Anpassen des Leitfadens", "Coverage and adapting the guide"), [HELFFERICH, KRUSE]),
                                    (de_en("Zeitmarken", "Time marks"), [interview_results.DRESING_PEHL])] + short_cited)


@bp.route("/<code>/interviews/cases.csv")
@login_required
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def overview_file(code):
    survey = interview_results._survey(code)
    return send_file(io.BytesIO(interview_results.overview_csv(survey, request.args.get("probe") == "1").encode("utf-8")), as_attachment=True,
                     mimetype="text/csv", download_name=f"fallübersicht-{survey.code}.csv")


@bp.route("/<code>/interviews/project.qdpx")
@login_required
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def project_file(code):
    """Transcripts, category system, case variables and notes as one REFI-QDA project (app/interview/qdpx.py)."""
    from app.interview import qdpx as interview_qdpx

    survey = interview_results._survey(code)
    return send_file(io.BytesIO(interview_qdpx.build(survey)), as_attachment=True, mimetype="application/zip",
                     download_name=f"interviews-{survey.code}.qdpx")


@bp.route("/<code>/interviews/notes.docx")
@login_required
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def notes_word(code):
    survey = interview_results._survey(code)
    return send_file(io.BytesIO(interview_results.notes_docx(survey, request.args.get("probe") == "1")), as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                     download_name=f"notizen-{survey.code}.docx")


@bp.route("/<code>/interviews/notes.zip")
@login_required
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def notes_files(code):
    survey = interview_results._survey(code)
    return send_file(io.BytesIO(interview_results.notes_zip(survey, request.args.get("probe") == "1")), as_attachment=True,
                     mimetype="application/zip", download_name=f"notizen-{survey.code}.zip")


@bp.route("/<code>/interviews/transcripts.zip")
@login_required
@heavy.limited  # a place among the heavy evaluations (performance audit 2026-11-11)
def transcripts_file(code):
    """Every transcript as Word, PDF or both, one file each, in a ZIP (app/transcript_export.py)."""
    from app import transcript_export

    survey = interview_results._survey(code)
    fmt = request.args.get("format", "docx")
    formats = ("docx", "pdf") if fmt == "both" else (fmt,) if fmt in transcript_export.FORMATS else ("docx",)
    # the results of the tasks: in unless switched off (the form sends tasks=0 and, ticked, tasks=1)
    tasks = "1" in request.args.getlist("tasks") or "tasks" not in request.args
    data = transcript_export.zip_all(survey, interview_results.rows(survey, request.args.get("probe") == "1"), formats,
                                     marks=request.args.get("marks") == "1", tasks=tasks)
    return send_file(io.BytesIO(data), as_attachment=True, mimetype="application/zip",
                     download_name=f"transkripte-{survey.code}.zip")
