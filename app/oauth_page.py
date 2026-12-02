"""The pages of app/oauth.py (the blueprint "oauth"): the consent of a person for a registered program, the token
endpoint of OAuth 2.1 and the description of the server (RFC 8414); the registration of programs by the platform's
admins is a block of Administration > Server (app/admin/oauth_page.py)."""
from flask import Blueprint, jsonify, redirect, render_template, request
from flask_login import current_user, login_required

from app import audit, oauth
from app.extensions import csrf, db
from app.lang import de_en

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


@bp.route("/oauth/authorize", methods=["GET"])
@login_required
def authorize():
    """The page on which the person agrees (or not) that the program reads in their name."""
    from app import accounts_web, api_tokens

    again = accounts_web.need_fresh(request.full_path)
    if again:
        return again
    try:
        found, uri, scopes, state, _challenge = oauth.check_request(request.args)
    except oauth.Refused as e:
        if e.error == "unsafe":
            return render_template("oauth/refused.html", reason=str(e)), 400
        return redirect(oauth.back(request.args.get("redirect_uri"), error=e.error, state=request.args.get("state")))
    if api_tokens.org_off(current_user):
        return redirect(oauth.back(uri, error="access_denied", state=state))
    return render_template("oauth/consent.html", client=found, scopes=[(s, api_tokens.scope_label(s)) for s in scopes],
                           surveys=api_tokens.choosable(current_user), days=oauth.TOKEN_DAYS)


@bp.route("/oauth/authorize", methods=["POST"])
@login_required
def approve():
    """The person's answer: the code for the program, or "access_denied"."""
    from app import accounts_web

    again = accounts_web.need_fresh(request.full_path)
    if again:
        return again
    try:
        found, uri, scopes, state, challenge = oauth.check_request(request.args)
    except oauth.Refused as e:
        return render_template("oauth/refused.html", reason=str(e)), 400
    if request.form.get("answer") != "allow":
        return redirect(oauth.back(uri, error="access_denied", state=state))
    surveys = request.form.getlist("survey", type=int) if request.form.get("limit") == "1" else None
    code = oauth.make_code(found, current_user, uri, scopes, surveys, challenge)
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
