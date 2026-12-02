"""The request's side of experimental: a page of a feature that is not open ends with 404."""
from flask import abort

from app import experimental


def require(feature=None, survey=None):
    """Answer 404 to whoever does not have the feature and is not in a survey that uses it."""
    if not experimental.enabled(feature, survey=survey):
        abort(404)
