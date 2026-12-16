"""The page "Suche in Transkripten" (blueprint of app/interview/search.py before the split). The search itself stands
in app/interview/search.py, which has no pages (architecture review 2026-11-29, E5)."""
from flask import Blueprint, render_template, request
from flask_login import login_required

from app.interview import data as interview_data
from app.interview import search as interview_search
from app.lang import de_en

bp = Blueprint("interview_search", __name__, url_prefix="/guide")


@bp.route("/<code>/interviews/search")
@login_required
def page(code):
    from app.interview.results import DRESING_PEHL
    from app.qdc import KUCKARTZ

    survey = interview_data.survey_of(code, need="editor")
    query = " ".join(request.args.get("q", "").split())[:120]
    speaker = request.args.get("sprecher", "") if request.args.get("sprecher", "") in interview_search.SPEAKERS else ""
    texts = interview_search.transcripts(survey)  # read once for the search, the word counts and their number (I10)
    found = interview_search.search(survey, query, speaker, texts) if query else None
    top, each = interview_search.frequencies(survey, speaker, texts)
    return render_template("interview/search.html", survey=survey, query=query, speaker=speaker, speakers=interview_search.speakers(),
                           found=found, top=top, each=each, n=len(texts), highlight=interview_search.highlight, max_hits=interview_search.MAX_HITS,
                           sources=[(de_en("Zeitmarken und Sprecherkürzel", "Time marks and speaker labels"), [DRESING_PEHL]),
                                    (de_en("Zählen ersetzt nicht das Kodieren", "Counting does not replace coding"), [KUCKARTZ])])
