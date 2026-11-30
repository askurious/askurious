"""The pages of app/terms.py (the blueprint "terms"). Its logic stays in app/terms.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, redirect, render_template, request, url_for
from flask_login import current_user

from app import terms
from app.extensions import db
from app.links import local_path
from app.models import utcnow


bp = Blueprint("terms", __name__, url_prefix="/terms")


@bp.route("/", methods=["GET", "POST"])
def show():
    if request.method == "POST":
        if not current_user.is_authenticated:
            abort(403)
        if request.form.get("accept") != "1":
            return redirect(url_for("terms.show", error=1, next=request.form.get("next") or None))
        current_user.terms_version = terms.version()
        current_user.terms_accepted_at = utcnow()
        db.session.commit()
        nxt = request.form.get("next", "")
        return redirect(local_path(nxt) or url_for("dashboard.index"))
    pending = terms.needs_acceptance(current_user)
    changes, older = terms.changes_since(current_user.terms_version) if pending else ([], False)
    return render_template("terms.html", body=terms.render_md(terms.source()), version=terms.version(), pending=pending,
                           changes=changes, older_changes=older, nxt=request.args.get("next", ""),
                           error=bool(request.args.get("error")))
