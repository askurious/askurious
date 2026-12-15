"""The request side of app/duration_count.py: the browser's User-Agent header, which the runtime turns into the coarse
device of the count (paradata.collect). Nothing of the app is imported here, so this module stays out of the
runtime's import cycle (tests/platform/test_import_cycles.py)."""
from flask import has_request_context, request


def user_agent() -> str:
    """The User-Agent header of the request, or "" outside a request."""
    if not has_request_context():
        return ""
    return request.headers.get("User-Agent", "")
