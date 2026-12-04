"""The pages of app/monitoring_feed.py (the blueprint "monitoring_feed"). Its logic stays in app/monitoring_feed.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, jsonify, make_response

from app import monitoring_feed

bp = Blueprint("monitoring_feed", __name__, url_prefix="/api/monitoring")


def _check(given):
    """404 unless given is the token; wrong tokens are counted per sender, like other secrets."""
    from app import limits

    if not limits.allow_secret_try(count=False):
        abort(404)
    if not monitoring_feed._allowed(given):
        limits.allow_secret_try()
        abort(404)


def _private(response):
    response.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"})
    return response


@bp.route("/<given>")
def feed(given):
    _check(given)
    return _private(jsonify(monitoring_feed.figures()))


@bp.route("/<given>.jpg")
def picture(given):
    """The same as a picture for a small desk display (app/monitoring_picture.py)."""
    _check(given)
    response = make_response(monitoring_feed.picture())
    response.mimetype = "image/jpeg"
    return _private(response)
