"""The pages of app/monitoring_feed.py (the blueprint "monitoring_feed"). Its logic stays in app/monitoring_feed.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import time

from flask import Blueprint, abort, current_app, jsonify

from app import monitoring_feed


bp = Blueprint("monitoring_feed", __name__, url_prefix="/api/monitoring")


@bp.route("/<given>")
def feed(given):
    from app import limits

    if not limits.allow_secret_try(count=False):  # wrong tokens are counted per sender, like other secrets
        abort(404)
    if not monitoring_feed._allowed(given):
        limits.allow_secret_try()
        abort(404)
    kept = current_app.extensions.get("monitoring_feed")
    if kept is None or time.monotonic() - kept[0] > monitoring_feed.KEPT_SECONDS:
        kept = current_app.extensions["monitoring_feed"] = (time.monotonic(), monitoring_feed._figures())
    response = jsonify(kept[1])
    response.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"})
    return response
