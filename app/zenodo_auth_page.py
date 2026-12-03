"""The pages of app/zenodo_auth.py (the blueprint "zenodo_auth"). Its logic stays in app/zenodo_auth.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import secrets
from urllib.parse import urlencode

from flask import Blueprint, abort, flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from app import brand, zenodo_auth
from app.extensions import db
from app.lang import de_en
from app.links import local_path

bp = Blueprint("zenodo_auth", __name__, url_prefix="/zenodo")


def _redirect_uri():
    return brand.public_base() + url_for("zenodo_auth.callback")


@bp.route("/connect/<target>", methods=["POST"])
@login_required
def connect(target):
    """Start the round trip to Zenodo: only as a POST with the page's CSRF token, so another site cannot start it
    (audit 2026-10-22, A-05)."""
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("accounts.connections") + "#zenodo")
    if again:
        return again
    if target not in zenodo_auth.BASES or not zenodo_auth.available(target):
        abort(404)
    from app.auth import _pkce_challenge

    state = secrets.token_urlsafe(24)
    # PKCE (RFC 7636, S256) as with ORCID (auth.py): the verifier stays in the session, Zenodo gets its hash; a
    # server without PKCE ignores both parameters (RFC 6749, 3.1) (audit 2026-10-13, IN-5)
    verifier = secrets.token_urlsafe(48)
    session["zenodo_oauth"] = {"state": state, "target": target, "next": request.form.get("next", ""),
                               "verifier": verifier}
    query = urlencode({"client_id": zenodo_auth.credentials(target)[0], "response_type": "code", "scope": zenodo_auth.SCOPES,
                       "redirect_uri": _redirect_uri(), "state": state, "code_challenge": _pkce_challenge(verifier),
                       "code_challenge_method": "S256"})
    return redirect(f"{zenodo_auth.BASES[target]}/oauth/authorize?{query}")


@bp.route("/callback")
@login_required
def callback():
    pending = session.pop("zenodo_oauth", None) or {}
    nxt = pending.get("next", "")
    back = redirect(local_path(nxt) or url_for("dashboard.index"))
    import hmac

    if not pending or not hmac.compare_digest(str(request.args.get("state") or ""), str(pending.get("state") or "")):
        flash(de_en("Zenodo-Verbindung: ungültiger Zustand, bitte erneut versuchen.", "Zenodo connection: invalid state, please try again."), "error")
        return back
    if "code" not in request.args:
        flash(de_en("Zenodo-Verbindung abgebrochen.", "Zenodo connection cancelled."), "warning")
        return back
    target = pending["target"]
    try:
        payload = zenodo_auth._token_request(target, {"grant_type": "authorization_code", "code": request.args["code"],
                                          "redirect_uri": _redirect_uri(),
                                          **({"code_verifier": pending["verifier"]} if pending.get("verifier") else {})})
    except RuntimeError as e:
        flash(str(e), "error")
        return back
    zenodo_auth._store(current_user, target, payload)
    db.session.commit()
    flash(de_en("Mit der Zenodo-Sandbox verbunden.", "Connected with the Zenodo sandbox.") if target == "sandbox"
          else de_en("Mit Zenodo verbunden.", "Connected with Zenodo."), "success")
    return back


@bp.route("/disconnect/<target>", methods=["POST"])
@login_required
def disconnect(target):
    conn = zenodo_auth.connection(current_user, target)
    if conn is not None:
        zenodo_auth.disconnect(conn)
        db.session.commit()
        flash(de_en("Zenodo-Verbindung getrennt; die gespeicherten Schlüssel wurden gelöscht.",
                    "Zenodo connection removed; the stored keys were deleted."), "success")
    nxt = request.form.get("next", "")
    return redirect(local_path(nxt) or url_for("dashboard.index"))
