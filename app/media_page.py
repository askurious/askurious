"""The address /media/<survey>/<file>: images, logos, video and sound of a survey, for both sides. What is stored,
checked and deleted stands in app/media.py, which has no pages, so that exports, copies and the storage read it
without importing one (architecture review 2026-11-29, E5)."""
import os

from flask import Blueprint, abort, current_app, send_from_directory

from app import media

bp = Blueprint("media", __name__, url_prefix="/media")


@bp.route("/<survey_uid>/<filename>")
def serve(survey_uid, filename):
    if not survey_uid.replace("-", "").replace("_", "").isalnum():
        abort(404)
    # images only: other things lie next to the survey folders (progress notes, the settings of an institution's
    # logo) and are nobody's to fetch
    ext = os.path.splitext(filename)[1].lower()
    if ext not in media.SERVED and ext not in media.MEDIA_TYPES:
        abort(404)
    folder = os.path.join(current_app.config["UPLOAD_FOLDER"], survey_uid)
    # media go in ranges (Safari asks for them; seeking loads from the place sought): send_file answers 206
    response = send_from_directory(folder, filename, max_age=media.MEDIA_MAX_AGE, mimetype=media.MEDIA_TYPES.get(ext), conditional=True)
    # private: the browser keeps it a day, no shared cache or CDN keeps it at all, so an image withdrawn (its rights,
    # a logo) is gone from the address once it is deleted; until 2026-10-18 public, a year and immutable (audit
    # 2026-10-18, INJ-3). The ETag keeps asking again cheap.
    response.cache_control.public = False
    response.cache_control.private = True
    if current_app.config.get("MEDIA_X_ACCEL") and response.status_code in (200, 206):
        from urllib.parse import quote

        response.close()
        response.response = []
        response.direct_passthrough = False
        response.headers.pop("Content-Length", None)
        response.headers["X-Accel-Redirect"] = "/_protected_media/" + quote(survey_uid, safe="") + "/" + quote(filename, safe="")
    response.headers["X-Content-Type-Options"] = "nosniff"
    if filename.lower().endswith(".svg"):
        # an SVG is a document: opened by its address it must not run or load anything (logos are cleaned on
        # upload and shown with <img>, where nothing runs anyway; this is the last line)
        response.headers["Content-Type"] = "image/svg+xml"
        response.headers["Content-Security-Policy"] = ("default-src 'none'; style-src 'unsafe-inline'; sandbox; "
                                                       "frame-ancestors 'self'")
    return response
