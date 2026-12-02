"""The pages of app/agent_access.py (the blueprint "agent_access"): revoking a token of the AI agent interface made
before the programme access (app/api_tokens.py), which makes the new ones (api-konzept.md E4). Its logic stays in
app/agent_access.py, which has no pages, so that modules without pages can import it (architecture review 2026-11-29,
E5)."""
from flask import Blueprint, abort, flash, redirect, url_for
from flask_login import current_user, login_required

from app import agent_access, audit
from app.extensions import db
from app.lang import de_en
from app.models import AgentToken


bp = Blueprint("agent_access", __name__, url_prefix="/account/agent-tokens")


def _back():
    return redirect(url_for("accounts.connections") + "#programmzugaenge")


@bp.route("/<int:token_id>/revoke", methods=["POST"])
@login_required
def revoke(token_id):
    """Revoke one of the own tokens; it stops working at once. Also without the feature (a token made before)."""
    row = db.session.get(AgentToken, token_id)
    if row is None or row.user_id != current_user.id:
        abort(404)
    name = row.name
    agent_access.forget(row)
    db.session.commit()
    audit.done(detail=f"Token „{name}“")
    flash(de_en("Token „{name}“ widerrufen; es funktioniert nicht mehr.", "Token “{name}” revoked; it no longer works.",
                name=name), "success")
    return _back()
