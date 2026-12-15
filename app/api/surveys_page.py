"""/api/v1/surveys: the surveys the token reaches, one survey, its questionnaire as survey file, codebook, metadata
(DDI, CDIF), the state of fieldwork and the participation link (scope "surveys:read"; api-konzept.md E6)."""
from flask import Response, g, jsonify, request, send_file

from app import api_queries, edit_guard, export, prereg
from app.api import base as api
from app.api.base import bp
from app.api.registry import PAGING, SURVEY_ID, Mcp, Param, doc
from app.extensions import db
from app.lang import de_en


def _send_back(response, version=None):
    """The answer of a route of this module: the token's last use and the request counted against its limits
    (api.base._guard) are stored with it, at the end of the request's transaction. With a version it carries the
    ETag a later If-Match names (API concept E3)."""
    db.session.commit()
    if version is not None:
        response.headers["ETag"] = edit_guard.version_etag(version)
    return response


@bp.get("/surveys")
@doc("surveys", "surveys:read", "Die Befragungen und Leitfäden, die das Token erreicht, neueste zuerst, seitenweise",
     "The surveys and interview guides the token reaches, newest first, page by page", PAGING, paged=True, survey=False,
     mcp=Mcp("list_surveys", "Befragungen auflisten", "List surveys"))
def surveys():
    position, size = api.cursor(), api.limit()
    items, more = api_queries.survey_list(g._login_user, g.api_token, position, size)
    return _send_back(api.page(items, position + size, more))


@bp.get("/surveys/<sid:survey_id>")
@doc("surveys", "surveys:read", "Eine Befragung: Angaben, Feldzeit, Teilnahmen je Herkunft und Stand",
     "One survey: details, fieldwork period, participations per origin and state", (SURVEY_ID,))
def survey(survey_id):
    return _send_back(jsonify(api_queries.detail(api.survey(survey_id), g._login_user)))


@bp.get("/surveys/<sid:survey_id>/questionnaire")
@doc("surveys", "surveys:read", "Der Fragebogen als Befragungsdatei (JSON, wie „Befragung als Datei“); ab Rolle "
     "„Bearbeiten“", "The questionnaire as survey file (JSON, as “Survey as file”); from the role “Edit” on",
     (SURVEY_ID, Param("files", "query", "integer", "0: ohne Bilder", "0: without images", enum=(0, 1))),
     mcp=Mcp("get_survey", "Fragebogen lesen", "Read questionnaire"))
def questionnaire(survey_id):
    from app import transfer

    found = api.survey(survey_id, need="editor")  # as the button (access.may_copy_out)
    try:
        body = api_queries.questionnaire(found, with_files=request.args.get("files") != "0")
    except transfer.Refused as e:
        raise api.Problem(413 if isinstance(e, transfer.ExportTooLarge) else 409, str(e))
    return _send_back(Response(body, mimetype="application/json"), edit_guard.version_of_survey(found))


@bp.get("/surveys/<sid:survey_id>/codebook")
@doc("surveys", "surveys:read", "Die Spalten des Datensatzes mit ihren Beschriftungen", "The columns of the data set with "
     "their labels", (SURVEY_ID, Param("scales", "query", "integer", "1: mit Skalenwerten", "1: with scale scores",
                                       enum=(0, 1)),
                      Param("standard", "query", "integer", "1: mit den Standardvariablen x_…",
                            "1: with the standard variables x_…", enum=(0, 1))),
     mcp=Mcp("get_codebook", "Codebuch lesen", "Read codebook"))
def codebook(survey_id):
    api.survey(survey_id)
    return _send_back(jsonify({"columns": api_queries.codebook(g.audit_survey, api.pool())}))


@bp.get("/surveys/<sid:survey_id>/field")
@doc("surveys", "surveys:read", "Der Stand der Datenerhebung in Zahlen, die echten Teilnahmen auch in den Teilen des "
     "Zeitverlaufs (`parts`: abgeschlossen, läuft noch, abgebrochen, vom Ablauf beendet)", "The state of fieldwork in "
     "numbers, the real participations also in the parts of the timeline (`parts`: completed, running, abandoned, ended "
     "by the flow)", (SURVEY_ID,),
     mcp=Mcp("get_field", "Feldstand lesen", "Read fieldwork state"))
def field(survey_id):
    return _send_back(jsonify(api_queries.field(api.survey(survey_id))))


@bp.get("/surveys/<sid:survey_id>/check")
@doc("surveys", "surveys:read", "Die Prüfung vor dem Start: ob etwas den Start verhindert, und jeder Befund (auch fehlende "
     "Übersetzungen)", "The check before the start: whether something stops the start, and every finding (missing "
     "translations as well)", (SURVEY_ID,), mcp=Mcp("check_survey", "Befragung prüfen", "Check survey"))
def check(survey_id):
    return _send_back(jsonify(api_queries.check(api.survey(survey_id))))


@bp.get("/surveys/<sid:survey_id>/guide")
@doc("surveys", "surveys:read", "Ein Interviewleitfaden in der Reihenfolge eines Interviews: Kurzfragebogen, Themenblöcke "
     "mit Leitfragen, Unterfragen, Aspekten und konkreten Fragen, Postskript", "An interview guide in the order of an "
     "interview: short questionnaire, topic blocks with guiding questions, sub-questions, aspects and concrete "
     "questions, postscript", (SURVEY_ID,), mcp=Mcp("get_guide", "Leitfaden lesen", "Read interview guide"))
def guide(survey_id):
    try:
        found = api_queries.guide(api.survey(survey_id))
        return _send_back(jsonify(found), found["version"])
    except LookupError:
        raise api.Problem(404, de_en("Diese Befragung ist kein Interviewleitfaden.",
                                     "This survey is not an interview guide.")) from None


@bp.get("/surveys/<sid:survey_id>/link")
@doc("surveys", "surveys:read", "Der allgemeine Teilnahmelink und die Adressen seines QR-Codes (null bei Leitfäden "
     "und Live-Abstimmungen)", "The general participation link and the addresses of its QR code (null for interview "
     "guides and live votes)", (SURVEY_ID,))
def link(survey_id):
    from flask import url_for

    from app import brand

    found = api.survey(survey_id)
    url = api_queries.link(found)
    base = brand.public_base()
    return _send_back(jsonify({"url": url, "qr_svg": base + url_for("api.qr", survey_id=found.id, fmt="svg") if url else None,
                    "qr_png": base + url_for("api.qr", survey_id=found.id, fmt="png") if url else None}))


@bp.get("/surveys/<sid:survey_id>/qr.<fmt>")
@doc("surveys", "surveys:read", "Der QR-Code des Teilnahmelinks als SVG oder PNG", "The QR code of the participation "
     "link as SVG or PNG", (SURVEY_ID, Param("fmt", "path", "string", "Format", "format", required=True,
                                             enum=("svg", "png"))), media=("image/svg+xml", "image/png"))
def qr(survey_id, fmt):
    from app import links

    url = api_queries.link(api.survey(survey_id))
    if url is None or fmt not in ("svg", "png"):
        raise api.Problem(404, "")
    return _send_back(Response(links.qr(url, fmt), mimetype="image/svg+xml" if fmt == "svg" else "image/png"))


@bp.get("/surveys/<sid:survey_id>/ddi-lifecycle.xml")
@doc("surveys", "surveys:read", "Metadaten als DDI Lifecycle 4.0 (ohne Antworten)", "Metadata as DDI Lifecycle 4.0 "
     "(no answers)", (SURVEY_ID,), media=("application/xml",))
def ddi_lifecycle(survey_id):
    from app import ddi, export

    found = api.survey(survey_id)
    return _send_back(api.file(ddi.build(found), "application/xml", export.filename(found, "ddi-lifecycle-4")[:-4] + ".xml"))


@bp.get("/surveys/<sid:survey_id>/ddi-codebook.xml")
@doc("surveys", "surveys:read", "Metadaten als DDI Codebook 2.5 (ohne Antworten)", "Metadata as DDI Codebook 2.5 "
     "(no answers)", (SURVEY_ID,), media=("application/xml",))
def ddi_codebook(survey_id):
    from app import ddi_codebook as ddi_cb
    from app import export

    found = api.survey(survey_id)
    return _send_back(api.file(ddi_cb.build(found), "application/xml", export.filename(found, "ddi-codebook-2-5")[:-4] + ".xml"))


@bp.get("/surveys/<sid:survey_id>/cdif.jsonld")
@doc("surveys", "surveys:read", "Metadaten als CDIF JSON-LD (ohne Antworten)", "Metadata as CDIF JSON-LD (no answers)",
     (SURVEY_ID,), media=("application/ld+json",))
def cdif(survey_id):
    from app import cdif as cdif_mod
    from app import export

    found = api.survey(survey_id)
    return _send_back(api.file(cdif_mod.build(found), "application/ld+json", export.filename(found, "cdif")[:-4] + ".jsonld"))


@bp.get("/surveys/<sid:survey_id>/preregistrations/<snapshot>")
@doc("surveys", "surveys:read", "Eine Präregistrierung als ZIP, wie beim Start der Feldphase eingefroren (Namen aus "
     "„list_preregistrations“); keine Antworten darin, für jede Rolle", "A pre-registration as ZIP, as frozen at the start "
     "of the fieldwork (names from “list_preregistrations”); no answers in it, for every role",
     (SURVEY_ID, Param("snapshot", "path", "string", "Name der Präregistrierung („name“ der Liste, etwa "
                       "v1_20261215-101500.zip)", "name of the pre-registration (“name” of the list, e.g. "
                       "v1_20261215-101500.zip)", required=True)),
     media=("application/zip",))
def preregistration_file(survey_id, snapshot):
    found = api.survey(survey_id)
    path = prereg.path(found, snapshot)
    if not path:
        raise api.Problem(404, de_en("Keine Präregistrierung mit diesem Namen.", "No pre-registration with this name."))
    return _send_back(send_file(path, as_attachment=True, mimetype="application/zip",
                                download_name=f"{export.slug(found.title)}-preregistration-{snapshot}"))
