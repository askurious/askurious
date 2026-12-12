"""The pages of app/oauth.py (the blueprint "oauth"): the consent of a person for a registered program, the token
endpoint of OAuth 2.1 and the description of the server (RFC 8414); the registration of programs by the platform's
admins is a block of Administration > Server (app/admin/oauth_page.py)."""
from flask import Blueprint, g, jsonify, redirect, render_template, request
from flask_login import current_user, login_required

from app import api_tokens, audit, oauth
from app.extensions import csrf, db

bp = Blueprint("oauth", __name__)


def _plain(body, status=200):
    response = jsonify(body)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/.well-known/oauth-authorization-server")
def server_metadata():
    from app import brand

    return _plain(oauth.metadata(brand.public_base()))


@bp.route("/.well-known/oauth-protected-resource")
@bp.route("/.well-known/oauth-protected-resource/mcp")
def resource_metadata_mcp():
    """RFC 9728 for /mcp (also at the address without a path, which the MCP clients ask first)."""
    from app import brand

    return _plain(oauth.resource_metadata(brand.public_base(), "/mcp"))


@bp.route("/.well-known/oauth-protected-resource/api/v1")
def resource_metadata_api():
    from app import brand

    return _plain(oauth.resource_metadata(brand.public_base(), "/api/v1"))


@bp.route("/oauth/authorize", methods=["GET"])
@login_required
def authorize():
    """The page on which the person agrees (or not) that the program reads in their name."""
    from app import accounts_web, brand

    again = accounts_web.need_fresh(request.full_path)
    if again:
        return again
    try:
        found, uri, scopes, state, _challenge, resource = oauth.check_request(request.args, brand.public_base())
    except oauth.Refused as e:
        if e.error == "unsafe":
            return render_template("oauth/refused.html", reason=str(e)), 400
        return redirect(oauth.back(request.args.get("redirect_uri"), error=e.error, state=request.args.get("state")))
    if api_tokens.org_off(current_user):
        return redirect(oauth.back(uri, error="access_denied", state=state))
    db.session.commit()  # a program named by its metadata document is kept as a row (oauth_clients.client_for)
    # the answer of this page's form redirects to the program (claude.ai, a local port): the browser follows that
    # redirect only to a place the page's form-action names, else "Zulassen" does nothing (Ralf, 2026-12-12)
    g.form_to = uri
    asked = [s for s in scopes if s in api_tokens.offered(current_user, oauth=True)]
    # the same table as the dialog (E9), with a tick only where the program asked; answer texts unticked
    return render_template("oauth/consent.html", client=found, scopes=asked,
                           matrix=api_tokens.matrix(asked, ticked=asked), extras=api_tokens.extras(asked),
                           surveys=api_tokens.choosable(current_user), days=oauth.TOKEN_DAYS, resource=resource,
                           origin=oauth.origin_of(found))


@bp.route("/oauth/authorize", methods=["POST"])
@login_required
def approve():
    """The person's answer: the code for the program, or "access_denied"."""
    from app import accounts_web, brand

    again = accounts_web.need_fresh(request.full_path)
    if again:
        return again
    try:
        found, uri, scopes, state, challenge, resource = oauth.check_request(request.args, brand.public_base())
    except oauth.Refused as e:
        return render_template("oauth/refused.html", reason=str(e)), 400
    scopes = oauth.chosen(scopes, api_tokens.expand(request.form.getlist("scope")))
    if request.form.get("answer") != "allow" or not scopes:
        return redirect(oauth.back(uri, error="access_denied", state=state))
    surveys = request.form.getlist("survey", type=int) if request.form.get("limit") == "1" else None
    code = oauth.make_code(found, current_user, uri, scopes, surveys, challenge, resource)
    db.session.commit()
    audit.done(detail=f"{found.name}: {' '.join(scopes)}")
    return redirect(oauth.back(uri, code=code, state=state))


@bp.route("/oauth/token", methods=["POST"])
@csrf.exempt
def token():
    """The token for a code: {"access_token", "token_type", "expires_in", "scope"} or {"error"} (RFC 6749 5.2)."""
    try:
        row, value = oauth.exchange(request.form)
    except oauth.Refused as e:
        db.session.commit()  # the code is used up also when it was refused
        return _plain({"error": e.error, "error_description": str(e)}, 400)
    db.session.commit()
    return _plain({"access_token": value, "token_type": "Bearer", "scope": " ".join(row.scopes),
                   "expires_in": int((row.expires_at - row.created_at).total_seconds())})
