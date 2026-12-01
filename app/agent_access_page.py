"""The pages of app/agent_access.py (the blueprint "agent_access"). Its logic stays in app/agent_access.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import secrets
from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import agent_access, audit
from app import experimental_web
from app.extensions import db
from app.lang import de_en
from app.models import AgentToken, utcnow


bp = Blueprint("agent_access", __name__, url_prefix="/account/agent-tokens")


def _back():
    return redirect(url_for("accounts.connections") + "#ki-agenten")


@bp.route("/new", methods=["POST"])
@login_required
def create():
    """A new token for the person signed in, shown once on the page "Verbindungen" (drawn as the answer, so the token is
    never in a session cookie or an address)."""
    experimental_web.require(agent_access.FEATURE)
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("accounts.connections") + "#ki-agenten")
    if again:
        return again
    name = " ".join(request.form.get("name", "").split())[:80]
    if not name:
        flash(de_en("Bitte dem Token einen Namen geben, z. B. „Claude Code Laptop“.",
                    "Please give the token a name, e.g. “Claude Code laptop”."), "error")
        return _back()
    if request.form.get("understood") != "1":
        flash(de_en("Bitte bestätigen Sie den Hinweis: Inhalte Ihrer Fragebögen gehen an den KI-Dienst, den Ihr Agent "
                    "nutzt.", "Please confirm the note: the contents of your questionnaires go to the AI service your "
                    "agent uses."), "error")
        return _back()
    wanted = request.form.get("scope")
    scope = wanted if wanted in (AgentToken.EDIT, AgentToken.CREATE) else AgentToken.READ
    surveys = None
    if request.form.get("limit") == "1":
        allowed = {s.id for s in agent_access.choosable(current_user)}
        surveys = sorted({i for i in request.form.getlist("survey", type=int) if i in allowed})
        if not surveys:
            flash(de_en("Bitte mindestens eine Befragung wählen oder „alle meine Befragungen“.",
                        "Please choose at least one survey or “all my surveys”."), "error")
            return _back()
    now = utcnow()
    mine = db.session.scalar(db.select(db.func.count(AgentToken.id)).where(
        AgentToken.user_id == current_user.id, AgentToken.expires_at >= now))
    if mine >= agent_access.PER_PERSON:
        flash(de_en("Mehr als {n} gültige Token je Person sind nicht möglich; bitte ein altes widerrufen.",
                    "More than {n} valid tokens per person are not possible; please revoke an old one.", n=agent_access.PER_PERSON),
              "error")
        return _back()
    token = agent_access.PREFIX + secrets.token_urlsafe(32)
    images = scope != AgentToken.READ and request.form.get("images") == "1"  # generating needs an edit scope
    row = AgentToken(user_id=current_user.id, name=name, token_hash=agent_access.hashed(token), scope=scope, surveys=surveys,
                     images=images, created_at=now, expires_at=now + timedelta(days=agent_access.DAYS))
    db.session.add(row)
    db.session.commit()
    audit.done(detail=f"Token „{name}“, {scope}" + (", Bilder" if images else ""))
    from app.accounts import connections_page

    return connections_page(new_agent_token={"value": token, "name": name, "expires_at": row.expires_at,
                                 "command": agent_access.setup_command(token)})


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
