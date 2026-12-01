"""The pages of app/data_access.py (the blueprint "data_access"). Its logic stays in app/data_access.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import secrets
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, request, url_for
from flask import Response as FlaskResponse
from flask_login import current_user, login_required

from app import audit, data_access, heavy, limits
from app.extensions import db
from app.lang import de_en
from app.models import DataToken, Survey, User, utcnow


bp = Blueprint("data_access", __name__)


def _back(survey):
    return redirect(url_for("surveys.data", survey_id=survey.id) + "#data-access")


@bp.route("/surveys/<sid:survey_id>/data-access/new", methods=["POST"])
@login_required
def create(survey_id):
    """A new token for the person signed in, shown once on the export page (the page is drawn as the answer, so the
    token is never in a session cookie or an address)."""
    from app.surveys import _data_page, get_survey

    survey = get_survey(survey_id, need="editor")  # who may download the data (viewers may not)
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("surveys.data", survey_id=survey.id))
    if again:
        return again
    if not data_access.offered(survey):
        abort(404)
    name = " ".join(request.form.get("name", "").split())[:80]
    if not name:
        flash(de_en("Bitte dem Token einen Namen geben, z. B. „Auswertung Laptop“.",
                    "Please give the token a name, e.g. “analysis laptop”."), "error")
        return _back(survey)
    days = request.form.get("days", data_access.DEFAULT_DAYS, type=int)
    if days is None or not 1 <= days <= data_access.MAX_DAYS:
        flash(de_en("Ein Token gilt 1 bis {n} Tage.", "A token is valid for 1 to {n} days.", n=data_access.MAX_DAYS), "error")
        return _back(survey)
    now = utcnow()
    mine = db.session.scalar(db.select(db.func.count(DataToken.id)).where(
        DataToken.survey_id == survey.id, DataToken.user_id == current_user.id, DataToken.expires_at >= now))
    if mine >= data_access.PER_PERSON:
        flash(de_en("Mehr als {n} gültige Token je Person und Befragung sind nicht möglich; bitte ein altes widerrufen.",
                    "More than {n} valid tokens per person and survey are not possible; please revoke an old one.",
                    n=data_access.PER_PERSON), "error")
        return _back(survey)
    token = data_access.PREFIX + secrets.token_urlsafe(32)
    row = DataToken(survey_id=survey.id, user_id=current_user.id, name=name, token_hash=data_access._hash(token),
                    created_at=now, expires_at=now + timedelta(days=days))
    db.session.add(row)
    db.session.commit()
    audit.done(detail=f"Token „{name}“")
    return _data_page(survey, new_token={"value": token, "name": name, "expires_at": row.expires_at})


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
    return row, owner, survey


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
    row, owner, survey = found
    from app import report_jobs_web

    report = report_jobs_web.api_response(survey, row.id)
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
def api_csv(survey_id):
    return _file(survey_id, "csv")


@bp.route("/api/v1/surveys/<sid:survey_id>/data.rds")
def api_rds(survey_id):
    return _file(survey_id, "rds")


@bp.route("/api/v1/surveys/<sid:survey_id>/codebook.csv")
def api_codebook(survey_id):
    return _file(survey_id, "codebook")


@bp.route("/api/v1/surveys/<sid:survey_id>/results.zip")
def api_results(survey_id):
    """The results tables (app/results_tables.py): aggregates of the saved data pool, as the button beside the report."""
    return _file(survey_id, "results")
