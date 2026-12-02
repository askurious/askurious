"""The request's side of terms: the gate before every page until the terms are accepted."""
from flask import redirect, request, url_for
from flask_login import current_user

from app import terms


def gate():
    """before_request: logged-in researchers must accept the current terms first."""
    endpoint = request.endpoint or ""
    if not terms.needs_acceptance(current_user) or any(endpoint == e or endpoint.startswith(e) for e in terms.OPEN_ENDPOINTS):
        return None
    return redirect(url_for("terms.show", next=request.full_path.rstrip("?") if request.method == "GET" else None))
