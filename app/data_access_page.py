"""The token downloads under /api/v1 (the blueprint "data_access"): the data set as CSV and .rds, the codebook and the
results tables, the same files as the buttons of the export page (surveys.csv_body, surveys.rds_body), with the
choices of the export page as parameters of the address (sep=semicolon, source=real|test|dummy, all=1, drop=1,
scales=1, standard=1). They take a token of the program access with the scope "data:read" (app/api_tokens.py); the
read tokens of one survey that came before it went on 2026-12-02 (api-konzept.md E4). The token goes in the header
"Authorization: Bearer …", never in the address; every download is in the access log with the token's name. The
addresses keep their endpoint names, which the description of the interface names (app/api/registry.py)."""
from flask import Blueprint, current_app, g, jsonify, request
from flask import Response as FlaskResponse

from app import api_tokens, audit, brand, heavy, limits, oauth, results_pdf
from app.api.registry import POOL, SEP, SURVEY_ID, Param, doc
from app.extensions import db
from app.lang import de_en
from app.models import Survey, utcnow

bp = Blueprint("data_access", __name__)


# --- the downloads -----------------------------------------------------------------------------------------------


def _refuse(status, message):
    response = jsonify(error=message)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    if status == 401:
        response.headers["WWW-Authenticate"] = 'Bearer realm="data"'
    if status == 429:
        response.headers["Retry-After"] = str(current_app.config["TOKEN_WINDOW"] if g.get("token_known")
                                              else current_app.config["TOKEN_TRY_WINDOW"])
    return response


def _authorised(survey_id):
    """(token row, its person, the survey, its key for the jobs) for the token of this request, or a response that
    refuses it."""
    if any(name in request.args for name in api_tokens.QUERY_NAMES):
        return _refuse(400, de_en("Das Token gehört in den Header „Authorization: Bearer …“, nie in die Adresse.",
                                  "The token belongs in the header “Authorization: Bearer …”, never in the address."))
    origin = request.headers.get("Origin")
    if origin and _origin_of(origin) != _origin_of(request.host_url):  # as the rest of /api/v1 (app/api/base.py)
        return _refuse(403, de_en("Abrufe von Seiten anderer Adressen sind nicht erlaubt.",
                                  "Requests from pages of other addresses are not allowed."))
    tool = g.get("tool_token")  # an MCP tool runs this request for its agent's token (app/api/tools_page.py)
    if tool is not None:
        return _token_checks(survey_id, tool, api_tokens.owner_of(tool))
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    return _programme_access(survey_id, value.strip() if scheme.lower() == "bearer" else "")


def _origin_of(address):
    from urllib.parse import urlsplit

    parts = urlsplit(address)
    return parts.scheme, parts.netloc


def _programme_access(survey_id, value):
    """(token row, its person, the survey, its key for the jobs) for a token of the program access with the scope
    "data:read", or a response that refuses it. Only wrong tokens are counted and refused per sender: a valid token
    behind the same address (a shared network, NAT) goes through however many wrong ones others sent from there."""
    row = api_tokens.find(value)
    if row is None:
        if not limits.allow_token_try(count=False):
            return _refuse(429, de_en("Zu viele falsche Token; bitte später erneut versuchen.",
                                      "Too many wrong tokens; please try again later."))
        limits.allow_token_try()
        return _refuse(401, de_en("Kein gültiges Token für diese Befragung (Header „Authorization: Bearer …“).",
                                  "No valid token for this survey (header “Authorization: Bearer …”)."))
    owner = api_tokens.owner_of(row)
    if owner is not None:
        from app.lang import of

        g.ui_lang = of(owner)
    if row.expires_at < utcnow():
        return _refuse(401, de_en("Das Token ist abgelaufen; unter „Konto › Verbindungen“ lässt sich ein neues anlegen.",
                                  "The token has expired; a new one can be created under “Account › Connections”."))
    if oauth.bound_elsewhere(row, brand.public_base(), "/api/v1"):
        # a token a program asked for /mcp only (RFC 8707): there its tools give the data set masked (tools_page)
        return _refuse(401, de_en("Dieses Token gilt nicht für /api/v1.", "This token does not hold for /api/v1."))
    return _token_checks(survey_id, row, owner)


def _token_checks(survey_id, row, owner):
    """What a token of the program access must have for a download of this survey, by either way."""
    refused = api_tokens.owner_refusal(owner)
    if refused:
        return _refuse(403, refused)
    if not api_tokens.has(row.scopes, "data:read"):
        return _refuse(403, de_en("Diesem Token fehlt der Bereich „data:read“.", "This token lacks the scope “data:read”."))
    survey = db.session.get(Survey, survey_id)
    if survey is None or survey.live is not None:  # a live vote has an export of its own
        return _refuse(404, de_en("Keine Befragung mit dieser Nummer, die dieses Token erreicht.",
                                  "No survey with this number that this token reaches."))
    found = api_tokens.reaches(row, owner, survey, "data:read")
    if found:
        return _refuse(*found)
    g.token_known = True
    if not limits.allow_api(row.id, owner.id) or not limits.allow_token(f"p{row.id}"):
        return _refuse(429, de_en("Zu viele Abrufe mit diesem Token; bitte später erneut versuchen.",
                                  "Too many downloads with this token; please try again later."))
    return row, owner, survey, f"p{row.id}"


def _pool(survey):
    """The survey's saved data pool (as the export page starts with it), changed only by what the address names."""
    from app import export
    from app.surveys import stored_pool

    pool = stored_pool(survey)
    args = request.args
    if "source" in args:
        pool["sources"] = [x for x in export.SOURCES if x in args.getlist("source")] or ["real"]
    if "all" in args:
        pool["all"] = args.get("all") == "1"
    if "drop" in args:
        pool["drop"] = args.get("drop") == "1"
    return pool


def _file(survey_id, kind):
    from app import export
    from app.surveys import csv_body, rds_body

    found = _authorised(survey_id)
    if not isinstance(found, tuple):
        return found
    row, owner, survey, key = found
    # the request counted against the token's limits (rate_count) is stored now: a large file runs as a job in a
    # process of its own, which asks the same database while this request waits for it (SQLite has one writer)
    db.session.commit()
    from app import report_jobs_web

    report = report_jobs_web.api_response(survey, key)
    if report is not None:
        return report
    if not heavy.hold(account=owner.id):  # a place for heavy evaluations, as the buttons take (audit 2026-10-10, A2)
        return heavy.busy()
    g.coding_user = owner  # the token's person: what they code blind stays out of the file (coding.hidden, R1)
    pool, scales, standard = _pool(survey), request.args.get("scales") == "1", request.args.get("standard") == "1"
    if kind == "results":
        # the results of the saved data pool as tables (app/results_tables.py): the core files only, since the tables
        # "as shown" are read from the results page of a signed-in person; ?lang=en for an English README
        from app import results_tables

        sep = "semicolon" if request.args.get("sep") == "semicolon" else "comma"
        body = results_tables.build(survey, ui="en" if request.args.get("lang") == "en" else "de", separator=sep, page=False)
        mimetype, name = "application/zip", results_tables.filename(survey)
    elif kind == "report":
        # the results report as PDF (app/results_pdf.py), as the button beside the tables: aggregates of the saved data
        # pool, no free texts; without the parts read from the results page of a signed-in person (page=False)
        body = results_pdf.build(survey, ui="en" if request.args.get("lang") == "en" else "de", page=False)
        mimetype, name = "application/pdf", results_pdf.filename(survey)
    elif kind == "rds":
        body, mimetype, name = rds_body(survey, pool, scales, standard), "application/octet-stream", export.filename(survey, "r")[:-4] + ".rds"
    else:
        sep = "semicolon" if request.args.get("sep") == "semicolon" else "comma"
        what = "data" if kind == "csv" else "codebook"
        mimetype, name = "text/csv; charset=utf-8", export.filename(survey, what)
        body = export.csv_file(survey, include_incomplete=pool["all"], separator=sep, sources=pool["sources"],
                               speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=scales,
                               standard=standard) if kind == "csv" else csv_body(survey, what, pool, sep, scales, standard)
    api_tokens.used(row)
    db.session.commit()
    g.audit_survey = survey  # written down as surveys.export_csv and export_rds are, with the token's name
    audit.done(user=owner, detail=f"Token „{row.name}“")
    if kind == "csv":
        from flask import send_file

        response = send_file(body, mimetype=mimetype, conditional=False, download_name=name)
        response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        response.headers["Cache-Control"] = "no-store"
        response.call_on_close(body.close)
        return response
    return FlaskResponse(body, mimetype=mimetype, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@bp.route("/api/v1/surveys/<sid:survey_id>/data.csv")
@doc("data", "data:read", "Der Datensatz als CSV-Datei, wie der Knopf „CSV“ unter „Export“", "The data set as CSV file, "
     "as the button “CSV” under “Export”", (SURVEY_ID, SEP, *POOL), media=("text/csv",), large=True,
     endpoint="data_access.api_csv")
def api_csv(survey_id):
    return _file(survey_id, "csv")


@bp.route("/api/v1/surveys/<sid:survey_id>/data.rds")
@doc("data", "data:read", "Der Datensatz als R-Datei (.rds) mit Beschriftungen", "The data set as R file (.rds) with "
     "labels", (SURVEY_ID, *POOL), media=("application/octet-stream",), large=True, endpoint="data_access.api_rds")
def api_rds(survey_id):
    return _file(survey_id, "rds")


@bp.route("/api/v1/surveys/<sid:survey_id>/codebook.csv")
@doc("data", "data:read", "Das Codebuch als CSV-Datei", "The codebook as CSV file", (SURVEY_ID, SEP, *POOL),
     media=("text/csv",), endpoint="data_access.api_codebook")
def api_codebook(survey_id):
    return _file(survey_id, "codebook")


@bp.route("/api/v1/surveys/<sid:survey_id>/results.zip")
@doc("data", "data:read", "Die Ergebnistabellen des gespeicherten Datenpools als ZIP mit CSV-Dateien",
     "The results tables of the saved data pool as ZIP of CSV files",
     (SURVEY_ID, SEP, Param("lang", "query", "string", "Sprache der Beschreibung", "language of the README",
                            enum=("de", "en"))), media=("application/zip",), large=True, endpoint="data_access.api_results")
def api_results(survey_id):
    """The results tables (app/results_tables.py): aggregates of the saved data pool, as the button beside the report."""
    return _file(survey_id, "results")


@bp.route("/api/v1/surveys/<sid:survey_id>/results/report.pdf")
@doc("data", "data:read", "Der Ergebnisbericht des gespeicherten Datenpools als PDF nach APA 7: Stichprobe und jede "
     "Frage zusammengefasst, keine Freitexte; eine große Befragung wird als Auftrag berechnet",
     "The results report of the saved data pool as PDF after APA 7: the sample and every question summarised, no free "
     "texts; a large survey is computed as a job",
     (SURVEY_ID, Param("lang", "query", "string", "Sprache des Berichts", "language of the report", enum=("de", "en"))),
     media=("application/pdf",), large=True, endpoint="data_access.api_report")
def api_report(survey_id):
    return _file(survey_id, "report")
