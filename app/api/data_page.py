"""/api/v1/surveys/<id>/data: the data set as JSON page by page and as SPSS and Stata file (scope "data:read", from the role
"Bearbeiten" on, like the download buttons; api-konzept.md E6 to E8). The CSV, .rds, codebook and results files of the
read tokens of before keep their addresses in app/data_access_page.py and take these tokens too.

A large survey is computed as a job: the answer is 202 with "Prefer: respond-async" (its Location is asked again
until the file is there), otherwise the request waits a while (app/report_jobs_web.py, api_response)."""
from flask import jsonify, request

from app import api_queries, export, export_spss
from app.api import base as api
from app.api.base import bp
from app.api.registry import PAGING, POOL, SURVEY_ID, Mcp, Param, doc
from app.extensions import db


def _send_back(response):
    """The answer of a route of this module: the token's last use and the request counted against its limits
    (api.base._guard) are stored with it, at the end of the request's transaction."""
    db.session.commit()
    return response


@bp.get("/surveys/<sid:survey_id>/data")
@doc("data", "data:read", "Der Datensatz als JSON, seitenweise: Spalten mit Beschriftung und je Teilnahme eine Zeile "
     "(dieselben Werte wie die CSV-Datei)", "The data set as JSON, page by page: columns with labels and one row per "
     "participation (the same values as the CSV file)", (SURVEY_ID, *PAGING, *POOL), paged=True, large=True)
def data(survey_id):
    found = api.survey(survey_id)
    waiting = api.heavy_answer()
    if waiting is not None:
        return _send_back(waiting)
    position, size = api.cursor(), api.limit()
    columns, rows, more = api_queries.data_page(found, api.pool(), position, size)
    return _send_back(jsonify({"columns": columns, "items": rows, "next": api.next_cursor(position + size) if more else None}))


@bp.get("/surveys/<sid:survey_id>/results/summary")
@doc("data", "data:read", "Die Ergebnisse je Frage zusammengefasst, wie die Seite „Ergebnisse“ sie für den gespeicherten "
     "Datenpool rechnet: n, Häufigkeiten mit Anteilen, Median, Mittelwert und Streuung; Zahlen unter 5 als „< 5“, nie "
     "Texte oder einzelne Werte", "The results summarised per question, as the page “Results” computes them for the "
     "saved data pool: n, frequencies with shares, median, mean and spread; numbers under 5 as “< 5”, never texts or "
     "single values", (SURVEY_ID,), mcp=Mcp("get_results", "Ergebnisse lesen", "Read results"))
def results_summary(survey_id):
    return _send_back(jsonify(api_queries.results_summary(api.survey(survey_id))))


CROSSTAB_PARAMS = (
    Param("groups", "query", "string", "Gruppenvariable (Schlüssel aus „group_variables“), bis zu drei; ohne Angabe nur "
          "die Gruppenvariablen zur Auswahl", "group variable (a key of “group_variables”), up to three; without it "
          "only the group variables to choose from", many=True),
    Param("level", "query", "integer", "Niveau der Signifikanzbuchstaben in Prozent (Standard 95)",
          "level of the significance letters in per cent (default 95)", enum=(90, 95, 99)))


@bp.get("/surveys/<sid:survey_id>/results/crosstabs")
@doc("data", "data:read", "Kreuztabellen mit Signifikanzbuchstaben für den gespeicherten Datenpool (ungewichtet): je "
     "Frage Basis, Anzahl und Spaltenprozent je Antwort, n, M und SD, eine Spalte „Gesamt“ und die Gruppen von bis zu "
     "drei Gruppenvariablen; die Buchstaben nennen die Gruppen, über denen ein Wert signifikant liegt (z-Test, Welch-t, "
     "Mann-Whitney, Holm je Zeile); Zahlen unter 5 als „< 5“", "Cross tables with significance letters for the saved "
     "data pool (unweighted): per question base, count and column percentage per answer, n, M and SD, a column “Total” "
     "and the groups of up to three group variables; the letters name the groups a value lies significantly above (z "
     "test, Welch t, Mann-Whitney, Holm per row); numbers under 5 as “< 5”", (SURVEY_ID, *CROSSTAB_PARAMS),
     mcp=Mcp("get_crosstabs", "Kreuztabellen lesen", "Read cross tables"))
def results_crosstabs(survey_id):
    return _send_back(jsonify(api_queries.crosstabs_of(api.survey(survey_id), request.args.getlist("groups"),
                                                       request.args.get("level"))))


@bp.get("/surveys/<sid:survey_id>/results/models")
@doc("data", "data:read", "Die Modellergebnisse in Zahlen, soweit die Seite „Ergebnisse“ sie berechnet hat: Teilnutzen "
     "und Wichtigkeiten der Hierarchical-Bayes-Schätzungen (CBC, ACBC, MaxDiff), die Güte des aktuellen "
     "Strukturgleichungsmodells und die Zahlen der Qualitätssicherung; nichts wird neu berechnet, unter 5 Personen „< 5“ "
     "ohne Werte", "The model results in numbers, as far as the page “Results” computed them: part-worths and "
     "importances of the hierarchical Bayes estimates (CBC, ACBC, MaxDiff), the fit of the current structural equation "
     "model and the counts of the quality assurance; nothing is computed anew, under 5 persons “< 5” without values",
     (SURVEY_ID,), mcp=Mcp("get_model_estimates", "Modellergebnisse lesen", "Read model results"))
def model_results(survey_id):
    return _send_back(jsonify(api_queries.model_results(api.survey(survey_id))))


@bp.get("/surveys/<sid:survey_id>/data.sav")
@doc("data", "data:read", "Der Datensatz als SPSS-Datei (.sav) mit Variablen- und Wertelabels",
     "The data set as SPSS file (.sav) with variable and value labels", (SURVEY_ID, *POOL),
     media=("application/x-spss-sav",), large=True)
def data_sav(survey_id):
    found = api.survey(survey_id)
    waiting = api.heavy_answer()
    if waiting is not None:
        return _send_back(waiting)
    pool = api.pool()
    body = export_spss.spss_sav(found, include_incomplete=pool["all"], sources=pool["sources"],
                                speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=pool["scales"],
                                standard=pool["standard"])
    return _send_back(api.file(body, "application/x-spss-sav", export.filename(found, "spss")[:-4] + ".sav"))


@bp.get("/surveys/<sid:survey_id>/data.dta")
@doc("data", "data:read", "Der Datensatz als Stata-Datei (.dta, ab Stata 14) mit Variablen- und Wertelabels und "
     "Fehlend-Codes als .a, .b, …", "The data set as Stata file (.dta, Stata 14 and later) with variable and value "
     "labels and missing codes as .a, .b, …", (SURVEY_ID, *POOL), media=("application/x-stata-dta",), large=True)
def data_dta(survey_id):
    found = api.survey(survey_id)
    waiting = api.heavy_answer()
    if waiting is not None:
        return _send_back(waiting)
    pool = api.pool()
    body = export_spss.stata_dta(found, include_incomplete=pool["all"], sources=pool["sources"],
                                 speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=pool["scales"],
                                 standard=pool["standard"])
    return _send_back(api.file(body, "application/x-stata-dta", export.filename(found, "stata")[:-4] + ".dta"))
