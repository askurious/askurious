"""The pages of app/data_access.py (the blueprint "data_access"). Its logic stays in app/data_access.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, request, url_for
from flask import Response as FlaskResponse
from flask_login import current_user, login_required

from app import api_tokens, audit, data_access, heavy, limits
from app.api.registry import POOL, SEP, SURVEY_ID, Param, doc
from app.extensions import db
from app.lang import de_en
from app.models import DataToken, Survey, User, utcnow


bp = Blueprint("data_access", __name__)


def _back(survey):
    return redirect(url_for("surveys.data", survey_id=survey.id) + "#data-access")


@bp.route("/surveys/<sid:survey_id>/data-access/<int:token_id>/revoke", methods=["POST"])
@login_required
def revoke(survey_id, token_id):
    """Revoke a token: its person, or an admin of the survey (any token of it). It stops working at once."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="viewer")  # a person who lost the right to the data still revokes their own
    row = db.session.get(DataToken, token_id)
    if row is None or row.survey_id != survey.id or (row.user_id != current_user.id and not survey.can(current_user, "admin")):
        abort(404)
    name = row.name
    db.session.delete(row)
    db.session.commit()
    audit.done(detail=f"Token „{name}“")
    flash(de_en("Token „{name}“ widerrufen; es funktioniert nicht mehr.", "Token “{name}” revoked; it no longer works.",
                name=name), "success")
    return _back(survey)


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
    """(token row, its person, the survey) for the token of this request, or a response that refuses it."""
    if any(name in request.args for name in data_access.QUERY_NAMES):
        return _refuse(400, de_en("Das Token gehört in den Header „Authorization: Bearer …“, nie in die Adresse.",
                                  "The token belongs in the header “Authorization: Bearer …”, never in the address."))
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    value = value.strip()
    if scheme.lower() == "bearer" and value.startswith(api_tokens.PREFIX):
        return _programme_access(survey_id, value)  # a token of the programme access (app/api_tokens.py)
    row = None
    if scheme.lower() == "bearer" and value:
        row = db.session.scalar(db.select(DataToken).filter_by(token_hash=data_access._hash(value)))
    if row is None or row.survey_id != survey_id:
        # only wrong tokens are counted and refused per sender: a valid token behind the same address (a shared
        # network, NAT) goes through however many wrong ones others sent from there (as the diary app, diary_api)
        if not limits.allow_token_try(count=False):
            return _refuse(429, de_en("Zu viele falsche Token; bitte später erneut versuchen.",
                                      "Too many wrong tokens; please try again later."))
        limits.allow_token_try()
        return _refuse(401, de_en("Kein gültiges Token für diese Befragung (Header „Authorization: Bearer …“).",
                                  "No valid token for this survey (header “Authorization: Bearer …”)."))
    owner = db.session.get(User, row.user_id)
    if owner is not None:
        from app.lang import of

        g.ui_lang = of(owner)  # messages, labels and codebook in the language of its person, as at the button
    if row.expires_at < utcnow():
        return _refuse(401, de_en("Das Token ist abgelaufen; im Reiter „Export“ lässt sich ein neues anlegen.",
                                  "The token has expired; a new one can be created on the tab “Export”."))
    survey = db.session.get(Survey, survey_id)
    if not data_access.owner_may(owner, survey):
        return _refuse(403, de_en("Die Person dieses Tokens darf die Daten dieser Befragung nicht mehr herunterladen.",
                                  "The person of this token may no longer download the data of this survey."))
    from app import terms

    if owner.terms_version != terms.version():  # as for agent tokens (agent_access.owner_may; code review 2026-10-15, H8)
        return _refuse(403, de_en("Die Person dieses Tokens muss zuerst die geänderten Nutzungsbedingungen annehmen "
                                  "(nach der nächsten Anmeldung); danach funktioniert das Token wieder.",
                                  "The person of this token must first accept the changed terms of use (after the next "
                                  "sign-in); then the token works again."))
    g.token_known = True
    if not limits.allow_token(row.id):
        return _refuse(429, de_en("Zu viele Abrufe mit diesem Token; bitte später erneut versuchen.",
                                  "Too many downloads with this token; please try again later."))
    return row, owner, survey, row.id


def _programme_access(survey_id, value):
    """(token row, its person, the survey, its key for the jobs) for a token of the programme access with the scope
    "data:read" (api-konzept.md E4: these addresses take both kinds), or a response that refuses it."""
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
    refused = api_tokens.owner_refusal(owner)
    if refused:
        return _refuse(403, refused)
    if "data:read" not in (row.scopes or ()):
        return _refuse(403, de_en("Diesem Token fehlt der Bereich „data:read“.", "This token lacks the scope “data:read”."))
    survey = db.session.get(Survey, survey_id)
    if survey is None or not data_access.offered(survey):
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
    elif kind == "rds":
        body, mimetype, name = rds_body(survey, pool, scales, standard), "application/octet-stream", export.filename(survey, "r")[:-4] + ".rds"
    else:
        sep = "semicolon" if request.args.get("sep") == "semicolon" else "comma"
        what = "data" if kind == "csv" else "codebook"
        mimetype, name = "text/csv; charset=utf-8", export.filename(survey, what)
        body = export.csv_file(survey, include_incomplete=pool["all"], separator=sep, sources=pool["sources"],
                               speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=scales,
                               standard=standard) if kind == "csv" else csv_body(survey, what, pool, sep, scales, standard)
    row.last_used_at = utcnow()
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
