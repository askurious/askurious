"""The request's side of coding: where the page goes back to."""
from app import coding


def _target(survey, key):
    from flask import abort

    found = coding.find(survey, key)
    if found is None:
        abort(404)
    return found
