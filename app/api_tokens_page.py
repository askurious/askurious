"""The pages of app/api_tokens.py (the blueprint "api_tokens"): making and revoking a token of the program access
on the page "Konto › Verbindungen" (api-konzept.md E5, E14). Its logic stays in app/api_tokens.py."""
from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import api_tokens, audit, orgs, twofactor_web
from app.extensions import db
from app.lang import de_en
from app.models import ApiToken

bp = Blueprint("api_tokens", __name__, url_prefix="/account/api-tokens")


def _back():
    return redirect(url_for("accounts.connections") + "#programmzugaenge")


@bp.route("/new", methods=["POST"])
@login_required
def create():
    """A new token for the person signed in, shown once on the page "Verbindungen" (drawn as the answer, so the token
    is never in a session cookie or an address)."""
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("accounts.connections") + "#programmzugaenge")
    if again:
        return again
    if request.form.get("understood") != "1":
        flash(de_en("Bitte bestätigen Sie den Hinweis: Über das Token verlassen Daten die Plattform; für das Programm "
                    "sind Sie verantwortlich.", "Please confirm the note: data leave the platform through this token; "
                    "you are responsible for the program."), "error")
        return _back()
    if api_tokens.MONITORING_SCOPE in request.form.getlist("scope"):
        # the monitoring reads across accounts: only after the second factor the administration asks for (a site admin)
        # or that the management of an organisation asks for (its admins), not with the first factor alone
        again = twofactor_web.gate() if orgs.site_admin(current_user) else twofactor_web.org_gate()
        if again:
            return again
    surveys = request.form.getlist("survey", type=int) if request.form.get("limit") == "1" else None
    try:
        row, token = api_tokens.make(current_user, request.form.get("name", ""), request.form.getlist("scope"), surveys,
                                     request.form.get("days", api_tokens.DEFAULT_DAYS, type=int),
                                     data_understood=request.form.get("data_understood") == "1")
    except api_tokens.Refused as e:
        flash(str(e), "error")
        return _back()
    db.session.commit()
    audit.done(detail=f"Token „{row.name}“, {' '.join(row.scopes)}")
    from app.accounts import connections_page

    return connections_page(new_api_token={"value": token, "name": row.name, "expires_at": row.expires_at,
                                           "agent": api_tokens.for_mcp(row),
                                           "monitoring": api_tokens.MONITORING_SCOPE in row.scopes})


@bp.route("/<int:token_id>/revoke", methods=["POST"])
@login_required
def revoke(token_id):
    """Revoke one of the own tokens; it stops working at once."""
    row = db.session.get(ApiToken, token_id)
    if row is None or row.user_id != current_user.id:
        abort(404)
    name = row.name
    api_tokens.forget(row)
    db.session.commit()
    audit.done(detail=f"Token „{name}“")
    flash(de_en("Token „{name}“ widerrufen; es funktioniert nicht mehr.", "Token “{name}” revoked; it no longer works.",
                name=name), "success")
    return _back()
