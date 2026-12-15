"""The request's side of app/items/file_upload.py: the files sent with the page (multipart). Nothing of the app is
imported here, so this module stays out of the import cycle around the pages (tests/platform/test_import_cycles.py)."""
from flask import has_request_context, request


def sent_files():
    """The files of the request (request.files), or {} outside a request or without files."""
    return request.files if has_request_context() and request.files else {}
