"""Administration > Server › Programme (OAuth): the platform's admins register programs that may ask people for a
token of the programme access (app/oauth.py; api-konzept.md E3). The block links from the tab "Server"."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app import oauth
from app.admin.pages import bp
from app.extensions import db
from app.lang import de_en
from app.models import OAuthClient


@bp.route("/programs", methods=["GET"])
def programs():
    from app import api_tokens

    return render_template("admin/programs.html", clients=oauth.clients(),
                           scopes=[(s, api_tokens.scope_label(s)) for s in api_tokens.SCOPES
                                   if s not in api_tokens.AGENT_SCOPES])


@bp.route("/programs/new", methods=["POST"])
def program_new():
    try:
        row = oauth.register(request.form.get("name"), request.form.get("redirect_uris", "").split(),
                             request.form.getlist("scope"), current_user)
    except oauth.Refused as e:
        flash(str(e), "error")
        return redirect(url_for("admin.programs"))
    db.session.commit()
    flash(de_en("Programm „{name}“ registriert; seine Kennung: {id}", "Program “{name}” registered; its identifier: {id}",
                name=row.name, id=row.client_id), "success")
    return redirect(url_for("admin.programs"))


@bp.route("/programs/<int:client_id>/active", methods=["POST"])
def program_active(client_id):
    row = db.session.get(OAuthClient, client_id)
    if row is None:
        abort(404)
    oauth.set_active(row, request.form.get("active") == "1")
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("admin.programs"))
