"""The request's side of links: a path of this site."""
from app import links


def same_site_path(address):
    """The path (with its query) of `address` if it is a page of this very host (the Referer of a form sent from
    here), else "": a redirect "back" never leaves the site."""
    from urllib.parse import urlsplit

    from flask import request

    if not address:
        return ""
    try:
        parts = urlsplit(address)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or parts.netloc != request.host:
        return ""
    return links.local_path((parts.path or "/") + ("?" + parts.query if parts.query else ""))
