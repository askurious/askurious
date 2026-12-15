"""Answers to what goes wrong in a request: a row saved twice at once, the backup window, the limit of
estimations, a number the database cannot hold.

One step of create_app (app/__init__.py), which calls the steps in their order."""
from flask import request

from app import offline_answers  # noqa: F401  removes the page receipts of a deleted diary person (its listener)
from app import prereg  # noqa: F401  its listeners publish or drop the snapshot frozen at a start (both sides)
from app.extensions import db
from app.factory.routing import PARTICIPANT_BLUEPRINTS


def _participant_side():
    endpoint = request.endpoint or ""
    return request.blueprint in PARTICIPANT_BLUEPRINTS or endpoint.startswith("editor.preview")


def _stale(e):
    """StaleDataError: a participation (or another versioned row) was saved by another request while this one was at
    work, so nothing of this one is kept. On the participants' side a page sent twice (participate._sent_twice). On a
    researcher's page (a coding, a paper correction) the change is gone too, but the researcher learns it: a message,
    and the page to do it again; a request of a script gets 409 with the message (audit 2026-10-21, B7)."""
    from flask import flash, jsonify, redirect, url_for
    from urllib.parse import urlsplit

    from app import participate_web
    from app.extensions import db
    from app.lang import de_en

    if _participant_side():
        return participate_web._sent_twice(e)
    db.session.rollback()
    message = de_en("Die Daten wurden gleichzeitig an anderer Stelle geändert; Ihre Änderung wurde nicht gespeichert. "
                    "Bitte versuchen Sie es noch einmal.",
                    "The data was changed elsewhere at the same time; your change was not saved. Please try again.")
    rule = request.url_rule
    post_only = request.method != "GET" and rule is not None and "GET" not in (rule.methods or ())
    wants_json = request.is_json or request.accept_mimetypes.best == "application/json"
    if post_only and wants_json:
        return jsonify(ok=False, status="stale", error="stale", message=message), 409
    flash(message, "error")
    if not post_only:
        return redirect(request.url, code=303)
    back = urlsplit(request.referrer or "")
    if back.netloc == request.host and back.path.startswith("/") and not back.path.startswith(("//", "/\\")):
        return redirect(back.path + (f"?{back.query}" if back.query else ""), code=303)
    return redirect(url_for("dashboard.index"), code=303)


def install(app):
    from app import storage_guard

    from app.factory.pages import one_side

    # imported here and in this order as before the steps were split: some register listeners when first loaded; the
    # researchers' pages not in a container of the participants (E8), which never loads them
    from app import auth  # noqa: F401
    if not one_side(app):
        from app import constructs_page, dashboard  # noqa: F401
    from app import element_types, feedback, terms, editor, lifecycle, media, participate, public, samplesize  # noqa: F401
    if not one_side(app):
        from app import surveys  # noqa: F401
    from app import timeutil, wizard, zenodo_auth  # noqa: F401
    from app.interview import audio  # noqa: F401  removes the recordings of a deleted interview (its listeners)
    from app import participate_page
    from app import seal  # noqa: F401  its after_flush listener writes the seal chains (experimental)
    from sqlalchemy.orm.exc import StaleDataError

    # a page or answer sent twice (double click, double tap): the participant pages, the preview, the live phones;
    # a researcher's change that met a participation saved at the same moment is named (audit 2026-10-21, B7)
    app.register_error_handler(StaleDataError, _stale)

    def _backup_window(e):
        """A request that waited STORAGE_GATE_WAIT for the backup window (app/storage_guard.py; audit 2026-10-15,
        NB-4): the participants' pages ask to send again, every other address gets 503 with Retry-After."""
        if request.blueprint == "participate":
            return participate_page._database_busy(e)
        from app.lang import de_en

        db.session.rollback()
        return (de_en("Gerade läuft eine Datensicherung. Bitte versuchen Sie es in einigen Sekunden noch einmal.",
                      "A backup is running. Please try again in a few seconds."), 503,
                {"Retry-After": "10", "Content-Type": "text/plain; charset=utf-8"})

    app.register_error_handler(storage_guard.StorageBusy, _backup_window)
    from app import jobs

    def _estimate_limit(e):
        """limits.allow_estimate refused (audit 2026-10-22, D-04): the page says so, as for "already running"."""
        from flask import flash, jsonify, redirect

        from app.lang import de_en
        from app.links import local_path

        db.session.rollback()
        message = de_en("Sie haben in der letzten Stunde schon {n} Schätzungen gestartet. Bitte warten Sie, bis eine "
                        "fertig ist, und starten Sie die nächste etwas später.",
                        "You have started {n} estimations within the last hour. Please wait until one is done and "
                        "start the next a little later.", n=app.config.get("ESTIMATE_LIMIT"))
        if request.headers.get("X-Requested-With") == "fetch" or request.accept_mimetypes.best == "application/json":
            return jsonify(state="limit", message=message, ok=False), 429
        flash(message, "error")
        return redirect(local_path(request.referrer or "") or "/"), 303

    app.register_error_handler(jobs.EstimateLimit, _estimate_limit)
    from sqlalchemy.exc import DataError

    def _number_out_of_range(e):
        """A number the database cannot hold (a huge id in a form or query; SQLite: OverflowError, PostgreSQL:
        DataError): 400 instead of 500, with a line in the log (audit 2026-10-10, C2). Blueprints with their own
        answer (the editor) keep it."""
        from app.lang import de_en

        db.session.rollback()
        app.logger.warning("Number out of range on %s %s: %s", request.method, request.path, type(e).__name__)
        return de_en("Die Zahl ist zu groß. Bitte einen kleineren Wert eingeben.",
                     "The number is too large. Please enter a smaller value."), 400

    app.register_error_handler(OverflowError, _number_out_of_range)
    from app import log_mask

    log_mask.install(app)  # no working token of a link in the log (audit 2026-10-13, KR-9)
    try:
        # every Word export (methods text, manuscript tables, simulator, ...) drops characters XML cannot hold, not
        # only after a questionnaire export ran in this process (questionnaire_docx._only_xml; audit 2026-10-13, DA-9)
        from app import questionnaire_docx  # noqa: F401
    except ImportError:  # a server without python-docx: no Word export at all (app/admin/base.py says so)
        pass
    app.register_error_handler(DataError, _number_out_of_range)
