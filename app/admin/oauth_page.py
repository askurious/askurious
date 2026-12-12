"""Administration > Server › Programme (OAuth): the platform's admins register programs that may ask people for a
token of the program access (app/oauth.py; api-konzept.md E3). The block links from the tab "Server"."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app import oauth, oauth_clients, security_log
from app.admin.pages import bp
from app.extensions import db
from app.lang import de_en
from app.models import OAuthClient, OAuthDomain


@bp.route("/programs", methods=["GET"])
def programs():
    from app import api_tokens

    may = [s for s in api_tokens.SCOPES if s not in api_tokens.OWN_ONLY]
    # the table of the dialog (E9): to tick what a new program may ask, and per program what it may ask (a
    # registration of before with the names of before shown in today's)
    shown = {c.id: (api_tokens.matrix(may, only=api_tokens.expand(c.scopes)),
                    api_tokens.extras(may, only=api_tokens.expand(c.scopes))) for c in oauth.clients()}
    return render_template("admin/programs.html", clients=oauth.clients(), domains=oauth_clients.domains(),
                           matrix=api_tokens.matrix(may), extras=api_tokens.extras(may), shown=shown)


@bp.route("/programs/new", methods=["POST"])
def program_new():
    try:
        row = oauth.register(request.form.get("name"), request.form.get("redirect_uris", "").split(),
                             request.form.getlist("scope"), current_user)
    except oauth.Refused as e:
        flash(str(e), "error")
        return redirect(url_for("admin.programs"))
    db.session.commit()
    security_log.event("oauth_program_new", by=current_user.id, target=f"program {row.id}")
    flash(de_en("Programm „{name}“ registriert; seine Kennung: {id}", "Program “{name}” registered; its identifier: {id}",
                name=row.name, id=row.client_id), "success")
    return redirect(url_for("admin.programs"))


@bp.route("/programs/domains", methods=["POST"])
def program_domain_add():
    """A domain whose programs may sign in by a client-ID metadata document (app/oauth_clients.py)."""
    try:
        name = oauth_clients.add_domain(request.form.get("domain"), current_user)
    except oauth_clients.Refused as e:
        flash(str(e), "error")
        return redirect(url_for("admin.programs") + "#domains")
    db.session.commit()
    security_log.event("oauth_domain_add", by=current_user.id, target=name)
    flash(de_en("Domain „{d}“ zugelassen.", "Domain “{d}” allowed.", d=name), "success")
    return redirect(url_for("admin.programs") + "#domains")


@bp.route("/programs/domains/<int:domain_id>/remove", methods=["POST"])
def program_domain_remove(domain_id):
    row = db.session.get(OAuthDomain, domain_id)
    if row is None:
        abort(404)
    name = row.domain
    oauth_clients.remove_domain(row)
    db.session.commit()
    security_log.event("oauth_domain_remove", by=current_user.id, target=name)
    flash(de_en("Domain entfernt; neue Anmeldungen von dort gehen nicht mehr.",
                "Domain removed; new sign-ins from there no longer work."), "success")
    return redirect(url_for("admin.programs") + "#domains")


@bp.route("/programs/<int:client_id>/active", methods=["POST"])
def program_active(client_id):
    row = db.session.get(OAuthClient, client_id)
    if row is None:
        abort(404)
    oauth.set_active(row, request.form.get("active") == "1")
    db.session.commit()
    security_log.event("oauth_program_on" if row.active else "oauth_program_off", by=current_user.id,
                       target=f"program {row.id}")
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("admin.programs"))
