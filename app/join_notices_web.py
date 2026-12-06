"""The request's side of join_notices: on the next page a researcher opens, the message that someone else added them
to a group or a survey (app/join_notices.py)."""
from flask import flash, request
from flask_login import current_user

from app import hosts, join_notices
from app.extensions import db

# pages that never show it: files, signing in, the terms, public and participants' pages, machines, the assistant
SKIP = ("static", "auth.", "terms.", "public.", "account_setup.", "participate.", "media.", "geo.", "healthz",
        "cron.", "api.", "mcp.", "data_access.api_", "board_share.", "quota_share.", "preview_share.", "live_public.",
        "interview_screen_public.", "diary_api.", "twofactor.", "status")


def _page_opened():
    """A page the person opened in the tab, not what a script fetches, a frame or an embedded page."""
    if request.method != "GET" or request.args.get("embed") == "1":
        return False
    if request.headers.get("Sec-Fetch-Mode", "navigate") != "navigate":
        return False
    if request.headers.get("Sec-Fetch-Dest", "document") != "document":
        return False
    return not request.is_json and (not request.headers.get("Accept") or request.accept_mimetypes.accept_html)


def show():
    """before_request (after the terms and the setup assistant): the notice once, as a message that leaves by itself."""
    endpoint = request.endpoint or ""
    if not endpoint or any(endpoint == e or endpoint.startswith(e) for e in SKIP):
        return None
    if not getattr(current_user, "is_authenticated", False) or getattr(current_user, "pending", False):
        return None
    if hosts.on_participant_side() or hosts.on_interviewer_side() or not _page_opened():
        return None
    user = current_user._get_current_object()
    before = user.display
    items = join_notices.take(user)
    reset = join_notices.take_reset(user)
    if user.display == before:
        return None
    # its own step before the page: nothing of the request's work is in the session yet, and the mark must hold
    # whether the page itself commits or not
    db.session.commit()  # commit: job
    text = join_notices.message(items)
    if text:
        flash(text, "info")
    if reset:
        flash(reset, "warning")
    return None
