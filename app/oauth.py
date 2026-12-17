"""Programs registered for OAuth 2.1 (api-konzept.md E3, stage 3): a program the platform's admins registered sends a
person to Askurious, the person signs in and agrees on a page of their own (scopes, surveys), and the program gets a
token of the program access for that person (app/api_tokens.py, ApiToken.client_id), never one of its own and never
one of an organisation.

Authorization Code with PKCE (S256) only, public clients without a secret, as OAuth 2.1 asks for programs that cannot
keep one (a script on a laptop, a desktop program). The address the person is sent back to must be one the admins
registered, exactly (https, or http on the computer itself, 127.0.0.1 or localhost, for programs on it; there with any
port, RFC 8252 7.3, redirect_registered). A code lives
CODE_MINUTES minutes and is taken once; only its hash is stored. The token works like one made by hand: the person's
role in each survey is checked at every request, it is listed on "Konto › Verbindungen" with the program's name and
ends as every token does. No refresh tokens: when the token ends, the person agrees again.

MCP clients (MCP concept E11): a program may also name itself by the address of a client-ID metadata document
(app/oauth_clients.py), from a domain the admins listed; the agent scopes may be asked like the others (the person's
organisation decides whether a token gets texts:ai, api_tokens.offered). A request may name the resource the token is
for (RFC 8707: RESOURCES, /mcp or /api/v1); the token keeps it, and each of the two takes only its own tokens or ones
without a resource. The protected resources describe themselves (RFC 9728, resource_metadata)."""
import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from app.api.registry import DOCS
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


LOOPBACK = ("127.0.0.1", "localhost", "::1")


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
    return parts.scheme == "http" and parts.hostname in LOOPBACK


def redirect_registered(uri, registered):
    """Whether `uri` is one of the program's registered redirect addresses: exactly, or for a program on the person's
    computer (http on a loopback address) with any port, as RFC 8252 section 7.3 asks: such programs (Codex CLI and
    others) open a free port only when the person signs in, so their metadata document cannot name it."""
    if uri in (registered or []):
        return True
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "http" or parts.hostname not in LOOPBACK or parts.fragment or port is None:
        return False
    for known in registered or []:
        try:
            other = urlsplit(known)
            other.port  # noqa: B018  a port that is no number makes the address unusable
        except ValueError:
            continue
        if (other.scheme, other.hostname, other.path, other.query) == ("http", parts.hostname, parts.path, parts.query):
            return True
    return False


def register(name, uris, scopes, by):
    """A new program of the platform's admins. Part of the caller's transaction. Raises Refused."""
    from app import api_tokens

    name = " ".join((name or "").split())[:80]
    uris = [u.strip() for u in uris if u.strip()][:10]
    asked = api_tokens.expand(scopes)  # a name of before is stored as today's
    scopes = [s for s in api_tokens.SCOPES if s in asked and s not in api_tokens.OWN_ONLY]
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
    """The active program of a `client_id`: one the admins registered, or one named by its metadata document
    (oauth_clients.client_for, which raises oauth_clients.Refused)."""
    from app import oauth_clients

    if oauth_clients.is_document_id(client_id):
        return oauth_clients.client_for(client_id)
    row = db.session.scalar(db.select(OAuthClient).filter_by(client_id=client_id or ""))
    return row if row is not None and row.active else None


RESOURCES = ("/mcp", "/api/v1")  # the protected resources a token may be bound to (RFC 8707)


def _canonical(value):
    """A resource as stored: without a trailing slash, and the MCP address without its choice of tool groups
    (…/mcp?tools=read stands for …/mcp: the groups are what a client loads, not a right; MCP round 3, E2)."""
    from urllib.parse import parse_qs, urlsplit

    value = (value or "").rstrip("/")
    parts = urlsplit(value)
    if parts.query and parts.path.rstrip("/") == "/mcp" and not parts.fragment             and set(parse_qs(parts.query, keep_blank_values=True)) == {"tools"}:
        return value.split("?", 1)[0].rstrip("/")
    return value


def resource_of(base, value):
    """The resource a request names, checked (None for none); Refused("invalid_target") for another."""
    if not value:
        return None
    if _canonical(value) not in {base + path for path in RESOURCES}:
        raise Refused("invalid_target", de_en("Unbekannte Ressource.", "Unknown resource."))
    return _canonical(value)


def bound_elsewhere(token_row, base, path):
    """The token was asked for another resource than `path` (/mcp or /api/v1)."""
    return bool(token_row.resource) and token_row.resource != base + path


def set_active(row, active):
    """Switch a program on or off. Off, its codes not yet exchanged go, and its tokens no longer hold
    (api_tokens.find) until it is switched on again."""
    row.active = bool(active)
    if not row.active:
        db.session.execute(db.delete(OAuthCode).where(OAuthCode.client_id == row.id))


def check_request(args, base):
    """(client, redirect_uri, scopes, state, challenge, resource) of an authorisation request. Raises Refused; with
    error "unsafe" when the program or the address is unknown, so the person must not be sent back there. A program
    named by its metadata document that asks no scope gets "surveys:read". The scopes asked and those the program
    may ask (a registration of before may name the old ones) count in today's names (api_tokens.expand); the answer
    names today's."""
    from app import api_tokens, oauth_clients

    try:
        found = client(args.get("client_id"))
    except oauth_clients.Refused as e:
        raise Refused("unsafe", str(e)) from None
    uri = args.get("redirect_uri") or ""
    if found is None or not redirect_registered(uri, found.redirect_uris):
        raise Refused("unsafe", de_en("Unbekanntes Programm oder nicht registrierte Rücksprungadresse.",
                                      "Unknown program or redirect address not registered."))
    if args.get("response_type") != "code":
        raise Refused("unsupported_response_type", "response_type=code")
    challenge = args.get("code_challenge") or ""
    if args.get("code_challenge_method") != "S256" or not 43 <= len(challenge) <= 128:
        raise Refused("invalid_request", "PKCE with code_challenge_method=S256 is required")
    asked = (args.get("scope") or "").split() or (["surveys:read"] if found.metadata_url else [])
    may = api_tokens.expand(found.scopes)
    wanted = api_tokens.expand(asked)
    unknown = [s for s in asked if s not in api_tokens.SCOPES and s not in api_tokens.ALIASES]
    # texts:ai (answer texts for coding; agent:data before) only when asked by name, never as part of "everything
    # the program may"
    scopes = [s for s in api_tokens.SCOPES if s in may and (s in wanted if asked else s != api_tokens.DATA_SCOPE)]
    if not scopes or unknown or (asked and wanted - may):
        raise Refused("invalid_scope", de_en("Dieser Bereich ist für das Programm nicht freigegeben.",
                                             "This scope is not allowed for the program."))
    return found, uri, scopes, (args.get("state") or "")[:500], challenge, resource_of(base, args.get("resource"))


def chosen(scopes, ticked):
    """The scopes the person left ticked on the consent page, of those the program asked for (probe 2026-12-03: a
    program asks for all, and the person decides). The page expands a former name first (api_tokens.expand)."""
    ticked = set(ticked)
    return [s for s in scopes if s in ticked]


def origin_of(found):
    """Where a program comes from, for the consent page: the host of its metadata document, or None for one the
    admins registered by hand."""
    return urlsplit(found.metadata_url).hostname if found.metadata_url else None


def back(uri, **values):
    """The address to send the person back to, with the values (code and state, or the error)."""
    query = urlencode({k: v for k, v in values.items() if v})
    return uri + ("&" if "?" in uri else "?") + query


def make_code(found, user, uri, scopes, surveys, challenge, resource=None):
    """The code for the program after the person agreed. Part of the caller's transaction."""
    code = secrets.token_urlsafe(32)
    now = utcnow()
    db.session.add(OAuthCode(code_hash=once_hash(code), client_id=found.id, user_id=user.id, redirect_uri=uri,
                             scopes=scopes, surveys=surveys, challenge=challenge, created_at=now,
                             expires_at=now + timedelta(minutes=CODE_MINUTES), resource=resource))
    return code


def _pkce(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def redeem(code):
    """The row of the code (its columns), deleted in one statement: DELETE ... RETURNING, so of two requests with the
    same code at once only the one whose statement deleted the row gets it (PostgreSQL makes the second wait and then
    finds nothing; SQLite writes one after the other). None for an unknown or used code."""
    return db.session.execute(
        db.delete(OAuthCode).where(OAuthCode.code_hash == once_hash(code))
        .returning(*OAuthCode.__table__.columns).execution_options(synchronize_session=False)).first()


def exchange(form):
    """The token for a code (grant_type=authorization_code): (ApiToken row, token). The code is used up either way.
    Part of the caller's transaction. Raises Refused."""
    from app import api_tokens
    from app.models import User

    if form.get("grant_type") != "authorization_code":
        raise Refused("unsupported_grant_type", "grant_type=authorization_code")
    row = redeem(form.get("code") or "")
    if row is None:
        raise Refused("invalid_grant", "unknown or used code")
    found = db.session.get(OAuthClient, row.client_id)
    verifier = form.get("code_verifier") or ""
    if (found is None or not found.active or form.get("client_id") not in (found.client_id, found.metadata_url)
            or row.redirect_uri != form.get("redirect_uri") or row.expires_at < utcnow()
            or (form.get("resource") and _canonical(form.get("resource")) != row.resource)
            or not 43 <= len(verifier) <= 128 or not secrets.compare_digest(_pkce(verifier), row.challenge)):
        raise Refused("invalid_grant", "code, client, redirect_uri or code_verifier do not match")
    user = db.session.get(User, row.user_id)
    refused = api_tokens.owner_refusal(user)
    if refused:
        raise Refused("invalid_grant", refused)
    try:
        # texts:ai was asked by name and shown highlighted on the consent page (check_request)
        token_row, token = api_tokens.make(user, found.name, row.scopes, row.surveys, TOKEN_DAYS, data_understood=True,
                                              oauth=True)
    except api_tokens.Refused as e:
        raise Refused("invalid_grant", str(e)) from None
    token_row.client_id, token_row.resource = found.id, row.resource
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
            "scopes_supported": [s for s in api_tokens.SCOPES if s not in api_tokens.OWN_ONLY],
            "client_id_metadata_document_supported": True}


def resource_metadata(base, path):
    """The description of a protected resource (RFC 9728): /mcp or /api/v1, each with the scopes its tools or its
    requests need (today's names; the names of before are still taken)."""
    from app import api_tokens, brand

    used = {d.scope for d in DOCS.values()}
    scopes = list(api_tokens.MCP_SCOPES) if path == "/mcp" else [s for s in api_tokens.SCOPES if s in used
                                                                  and s not in api_tokens.OWN_ONLY]
    return {"resource": base + path, "authorization_servers": [base], "scopes_supported": scopes,
            "bearer_methods_supported": ["header"],
            "resource_name": f"{brand.name()} " + ("MCP" if path == "/mcp" else "API")}
