"""The pages of app/org_links.py (the blueprint "org_links"). Its logic stays in app/org_links.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import json
import time

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user

from app import brand, org_links, orgs
from app import org_links_web
from app.lang import de_en


bp = Blueprint("org_links", __name__, url_prefix="/joinorg")


@bp.route("/<token>", methods=["GET", "POST"])
def page(token):
    """The link itself: the name of the organisation, then ORCID."""
    from app import limits, secrets_box

    if not limits.allow_invite_try(count=False):
        abort(429)
    link = org_links.valid(token)
    if link is None:
        limits.allow_invite_try()
        org_links_web._invalid()
        return redirect(url_for("public.index"))
    if current_user.is_authenticated:
        flash(org_links._have_account(), "info")
        return redirect(url_for("dashboard.index"))
    form = request.form if request.method == "POST" else (session.pop(org_links.DRAFT_KEY, None) or {})
    orcid_on = bool(current_app.config.get("ORCID_CLIENT_ID"))
    if request.method == "POST" and orcid_on:
        name, long_name = org_links._names(form)
        if not name:
            flash(de_en("Bitte einen Namen für die Organisation angeben.", "Please give the organisation a name."), "error")
        elif orgs.name_taken(name):
            flash(org_links._name_taken(name), "error")
        else:
            held = json.dumps({"token": token, "name": name, "long_name": long_name})
            session[org_links.SESSION_KEY] = {"box": secrets_box.encrypt(held), "at": time.time()}
            return redirect(url_for("auth.login"))
    response = current_app.make_response(render_template(
        "org_links/link.html", link=link, form=form, orcid_on=orcid_on, platform_name=brand.name(),
        max_name=orgs.MAX_NAME))
    response.headers["Cache-Control"] = "no-store"  # the address of the page is the token
    return response
