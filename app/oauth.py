"""Programs registered for OAuth 2.1 (api-konzept.md E3, stage 3): a program the platform's admins registered sends a
person to Askurious, the person signs in and agrees on a page of their own (scopes, surveys), and the program gets a
token of the programme access for that person (app/api_tokens.py, ApiToken.client_id), never one of its own and never
one of an organisation.

Authorization Code with PKCE (S256) only, public clients without a secret, as OAuth 2.1 asks for programs that cannot
keep one (a script on a laptop, a desktop program). The address the person is sent back to must be one the admins
registered, exactly (https, or http on the computer itself, 127.0.0.1 or localhost, for programs on it). A code lives
CODE_MINUTES minutes and is taken once; only its hash is stored. The token works like one made by hand: the person's
role in each survey is checked at every request, it is listed on "Konto › Verbindungen" with the program's name and
ends as every token does. No refresh tokens: when the token ends, the person agrees again."""
import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from app.extensions import db
from app.lang import de_en
from app.models import OAuthClient, OAuthCode, once_hash, utcnow

CODE_MINUTES = 10
TOKEN_DAYS = 90


class Refused(Exception):
    """A request of the flow that cannot be granted: `error` is the OAuth error code, the text says why."""

    def __init__(self, error, text):
        super().__init__(text)
        self.error = error


def redirect_ok(uri):
    """Whether an address may be registered to send people back to."""
    try:
        parts = urlsplit(uri or "")
    except ValueError:
        return False
    if parts.fragment or not parts.hostname:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")


def register(name, uris, scopes, by):
    """A new program of the platform's admins. Part of the caller's transaction. Raises Refused."""
    from app import api_tokens

    name = " ".join((name or "").split())[:80]
    uris = [u.strip() for u in uris if u.strip()][:10]
    scopes = [s for s in api_tokens.SCOPES if s in set(scopes or ()) and s not in api_tokens.AGENT_SCOPES]
    if not name or not uris or not scopes:
        raise Refused("invalid_request", de_en("Bitte Name, mindestens eine Rücksprungadresse und einen Bereich angeben.",
                                               "Please give a name, at least one redirect address and a scope."))
    bad = [u for u in uris if not redirect_ok(u)]
    if bad:
        raise Refused("invalid_request", de_en("Rücksprungadressen nur mit https (oder http auf 127.0.0.1/localhost): {u}",
                                               "Redirect addresses only with https (or http on 127.0.0.1/localhost): {u}",
                                               u=", ".join(bad)))
    row = OAuthClient(client_id="askc_" + secrets.token_urlsafe(16), name=name, redirect_uris=uris, scopes=scopes,
                      created_by_id=by.id, created_at=utcnow())
    db.session.add(row)
    return row


def clients():
    return list(db.session.scalars(db.select(OAuthClient).order_by(OAuthClient.id)))


def client(client_id):
    row = db.session.scalar(db.select(OAuthClient).filter_by(client_id=client_id or ""))
    return row if row is not None and row.active else None


def set_active(row, active):
    row.active = bool(active)


def check_request(args):
    """(client, redirect_uri, scopes, state, challenge) of an authorisation request. Raises Refused; with
    error "unsafe" when the program or the address is unknown, so the person must not be sent back there."""
    found = client(args.get("client_id"))
    uri = args.get("redirect_uri") or ""
    if found is None or uri not in (found.redirect_uris or []):
        raise Refused("unsafe", de_en("Unbekanntes Programm oder nicht registrierte Rücksprungadresse.",
                                      "Unknown program or redirect address not registered."))
    if args.get("response_type") != "code":
        raise Refused("unsupported_response_type", "response_type=code")
    challenge = args.get("code_challenge") or ""
    if args.get("code_challenge_method") != "S256" or not 43 <= len(challenge) <= 128:
        raise Refused("invalid_request", "PKCE with code_challenge_method=S256 is required")
    asked = (args.get("scope") or "").split()
    scopes = [s for s in found.scopes if s in asked] if asked else list(found.scopes)
    if not scopes or (asked and set(asked) - set(found.scopes)):
        raise Refused("invalid_scope", de_en("Dieser Bereich ist für das Programm nicht freigegeben.",
                                             "This scope is not allowed for the program."))
    return found, uri, scopes, (args.get("state") or "")[:500], challenge


def back(uri, **values):
    """The address to send the person back to, with the values (code and state, or the error)."""
    query = urlencode({k: v for k, v in values.items() if v})
    return uri + ("&" if "?" in uri else "?") + query


def make_code(found, user, uri, scopes, surveys, challenge):
    """The code for the program after the person agreed. Part of the caller's transaction."""
    code = secrets.token_urlsafe(32)
    now = utcnow()
    db.session.add(OAuthCode(code_hash=once_hash(code), client_id=found.id, user_id=user.id, redirect_uri=uri,
                             scopes=scopes, surveys=surveys, challenge=challenge, created_at=now,
                             expires_at=now + timedelta(minutes=CODE_MINUTES)))
    return code


def _pkce(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def exchange(form):
    """The token for a code (grant_type=authorization_code): (ApiToken row, token). The code is used up either way.
    Part of the caller's transaction. Raises Refused."""
    from app import api_tokens
    from app.models import User

    if form.get("grant_type") != "authorization_code":
        raise Refused("unsupported_grant_type", "grant_type=authorization_code")
    row = db.session.scalar(db.select(OAuthCode).filter_by(code_hash=once_hash(form.get("code") or "")))
    if row is None:
        raise Refused("invalid_grant", "unknown or used code")
    db.session.delete(row)
    found = db.session.get(OAuthClient, row.client_id)
    verifier = form.get("code_verifier") or ""
    if (found is None or not found.active or found.client_id != form.get("client_id")
            or row.redirect_uri != form.get("redirect_uri") or row.expires_at < utcnow()
            or not 43 <= len(verifier) <= 128 or not secrets.compare_digest(_pkce(verifier), row.challenge)):
        raise Refused("invalid_grant", "code, client, redirect_uri or code_verifier do not match")
    user = db.session.get(User, row.user_id)
    refused = api_tokens.owner_refusal(user)
    if refused:
        raise Refused("invalid_grant", refused)
    try:
        token_row, token = api_tokens.make(user, found.name, row.scopes, row.surveys, TOKEN_DAYS)
    except api_tokens.Refused as e:
        raise Refused("invalid_grant", str(e)) from None
    token_row.client_id = found.id
    return token_row, token


def sweep():
    """Codes that ran out go (housekeeping)."""
    gone = db.session.execute(db.delete(OAuthCode).where(OAuthCode.expires_at < utcnow())).rowcount
    if gone:
        db.session.commit()  # commit: job


def metadata(base):
    """The description of the authorisation server (RFC 8414)."""
    from app import api_tokens

    return {"issuer": base, "authorization_endpoint": base + "/oauth/authorize", "token_endpoint": base + "/oauth/token",
            "response_types_supported": ["code"], "grant_types_supported": ["authorization_code"],
            "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [s for s in api_tokens.SCOPES if s not in api_tokens.AGENT_SCOPES]}
