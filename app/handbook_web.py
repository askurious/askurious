"""The request's side of the handbook: the help of the page shown."""
from flask import g, request, url_for

from app import handbook
from app.lang import current


def help_url():
    """The address of the handbook section on the page being shown, or None when there is none."""
    kind, tab = g.get("help_tab") or (None, None)
    pair = handbook.TAB_ANCHORS.get(kind, {}).get(tab) if kind else handbook.PAGE_ANCHORS.get(request.blueprint)
    if not pair:
        return None
    anchor = pair[0] if current() == "de" else pair[1]
    return url_for("handbook.page", name=handbook.page_of(anchor) or "dialogs") + "#" + anchor
