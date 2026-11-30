"""The pages of app/learning.py (the blueprint "learning"). Its logic stays in app/learning.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
# --- the glossary page -------------------------------------------------------------------------------------------
from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app import learning
from app.lang import de_en


bp = Blueprint("learning", __name__, url_prefix="/learn")


@bp.route("/glossary", endpoint="glossary")
@login_required
def glossary_page():
    """Every reading aid with its meaning, an example and its sources; the links of term() point here."""
    return render_template("learning/glossary.html", sections=learning.glossary(), decisions=learning.decisions(),
                           decision_groups=learning.decision_groups())


@bp.route("/why/<key>/hide", methods=["POST"], endpoint="hide")
@login_required
def hide(key):
    """„Nicht mehr zeigen“ in a fold "Warum?": this fold no longer appears for the person (E7)."""
    from flask import abort, jsonify

    from app.extensions import db

    if key not in learning.REASONS:
        abort(404)
    hidden = list(current_user.learning_hidden or [])
    if key not in hidden:
        current_user.learning_hidden = hidden + [key]
        db.session.commit()
    return jsonify(ok=True)


@bp.route("/why/<key>/show", methods=["POST"], endpoint="unhide")
@login_required
def unhide(key):
    """„Rückgängig“ right after „Nicht mehr zeigen“: this one fold appears again (UI/UX audit 2026-10-07, W13)."""
    from flask import abort, jsonify

    from app.extensions import db

    if key not in learning.REASONS:
        abort(404)
    hidden = list(current_user.learning_hidden or [])
    if key in hidden:
        current_user.learning_hidden = [k for k in hidden if k != key] or None
        db.session.commit()
    return jsonify(ok=True)


@bp.route("/why/again", methods=["POST"], endpoint="show_hidden")
@login_required
def show_hidden():
    """„Ausgeblendete Erklärungen wieder zeigen“ on the page "Anzeige und Sprache"."""
    from flask import flash, redirect, url_for

    from app.extensions import db

    current_user.learning_hidden = None
    db.session.commit()
    flash(de_en("Alle Erklärungen „Warum?“ werden wieder gezeigt.", "All “Why?” explanations are shown again."), "success")
    return redirect(url_for("accounts.appearance") + "#lernhilfen")
