""""Mit Zenodo verbinden": OAuth 2.0 authorization code flow per researcher.

After connecting, uploads run under the researcher's own Zenodo account without handling
tokens. Access tokens are refreshed automatically; "Trennen" deletes the stored tokens.
"""
from datetime import timedelta

import requests
from flask import current_app

from app import bounded, secrets_box
from app.extensions import db
from app.lang import de_en
from app.models import ZenodoConnection, utcnow

BASES = {"sandbox": "https://sandbox.zenodo.org", "zenodo": "https://zenodo.org"}
TOKEN_MAX_ANSWER = 64 * 1024  # bytes of the token answer (app/bounded.py; audit 2026-10-13, IN-7)
SCOPES = "deposit:write"  # drafts only: publishing (and the DOI) is the researchers' step on Zenodo (Philipp, 2026-10-04)


def credentials(target):
    cfg = current_app.config
    if target == "sandbox":
        return cfg.get("ZENODO_SANDBOX_CLIENT_ID"), cfg.get("ZENODO_SANDBOX_CLIENT_SECRET")
    return cfg.get("ZENODO_CLIENT_ID"), cfg.get("ZENODO_CLIENT_SECRET")


def available(target):
    return all(credentials(target))


def connection(user, target):
    return db.session.scalar(db.select(ZenodoConnection).filter_by(user_id=user.id, target=target))


def _token_request(target, data):
    client_id, client_secret = credentials(target)
    try:
        r = bounded.request("POST", f"{BASES[target]}/oauth/token", max_bytes=TOKEN_MAX_ANSWER, seconds=60,
                            via=requests.post, timeout=30,
                            data={**data, "client_id": client_id, "client_secret": client_secret})
    except requests.RequestException as e:
        from app.zenodo import not_responding

        current_app.logger.warning("Zenodo token request (%s) failed: %s", target, e)
        raise RuntimeError(not_responding()) from e
    if r.status_code != 200:
        current_app.logger.warning("Zenodo token request (%s): %s %s", target, r.status_code, r.text[:200])
        raise RuntimeError(de_en("Zenodo lehnt die Anmeldung ab. Bitte noch einmal „Mit Zenodo verbinden“ wählen; bleibt es "
                                 "dabei, die Admins der Plattform benachrichtigen.",
                                 "Zenodo rejects the sign-in. Please choose “Connect with Zenodo” again; if it persists, "
                                 "notify the platform admins."))
    # an answer that is no JSON, or no access token in it, is a refusal too, not an internal error (audit 2026-10-11, AU7)
    try:
        payload = r.json()
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str) or not payload["access_token"]:
        raise RuntimeError(de_en("Zenodo hat keine gültige Antwort geschickt. Bitte später erneut versuchen.",
                                 "Zenodo did not send a valid answer. Please try again later."))
    return payload


def _store(user, target, payload):
    conn = connection(user, target) or ZenodoConnection(user_id=user.id, target=target)
    conn.access_token = secrets_box.encrypt(payload["access_token"])
    if isinstance(payload.get("refresh_token"), str) and payload["refresh_token"]:
        conn.refresh_token = secrets_box.encrypt(payload["refresh_token"])
    try:  # a lifetime that is no number counts as none given (AU7)
        expires = int(payload.get("expires_in") or 0)
    except (TypeError, ValueError, OverflowError):
        expires = 0
    expires = min(max(expires, 0), 10 * 365 * 86400)
    conn.expires_at = utcnow() + timedelta(seconds=expires - 60) if expires else None
    db.session.add(conn)
    return conn


def access_token(user, target):
    """A valid access token for the user's connection, refreshed if needed ("" if none)."""
    conn = connection(user, target)
    if conn is None:
        return ""
    if conn.expires_at and conn.expires_at <= utcnow():
        refresh = secrets_box.decrypt(conn.refresh_token)
        if not refresh:
            return ""
        try:
            _store(user, target, _token_request(target, {"grant_type": "refresh_token", "refresh_token": refresh}))
            db.session.commit()
        except RuntimeError:
            return ""
    return secrets_box.decrypt(conn.access_token)


def disconnect(conn):
    """The connection to Zenodo ends; its stored keys are deleted. The caller commits."""
    db.session.delete(conn)
