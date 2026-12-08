"""Programs that name themselves by a client-ID metadata document (MCP concept E11; the MCP authorisation of
2025-11-25): an MCP client gives as `client_id` the https address of a JSON document of its own ({"client_id": that
address, "client_name", "redirect_uris": [...]}) instead of being registered by hand. Askurious lets it in only when the
document lies on a domain the platform's admins listed (Administration > Programme, OAuthDomain), fetches it with the
same checks against requests into its own network as web services and webhooks (webservice.fetch_full: https on 443,
public addresses only, limited in time and size, no redirects), keeps it CACHE_SECONDS, and takes the redirect
addresses from it. Such a program becomes a row of oauth_client (metadata_url) the first time a person is sent here,
so its tokens name it on "Konto › Verbindungen" and the admins can switch it off like any other. No request here."""
import hashlib
import json
import time
from urllib.parse import urlsplit

from app.extensions import db
from app.lang import de_en
from app.models import OAuthClient, OAuthDomain, utcnow

CACHE_SECONDS = 300
MAX_DOCUMENT = 20_000  # bytes of a metadata document
_cache = {}  # address -> (time, document)
MAX_URL = 500  # the columns oauth_client.metadata_url and oauth_code.redirect_uri hold 500 characters


class Refused(Exception):
    """The document cannot be taken; the text says why."""


def is_document_id(client_id):
    return isinstance(client_id, str) and client_id.startswith("https://")


def _host(domain):
    return (domain or "").strip().lower().rstrip(".").removeprefix("https://").split("/")[0]


def domains():
    return list(db.session.scalars(db.select(OAuthDomain).order_by(OAuthDomain.domain)))


def add_domain(domain, by):
    """List a domain. Part of the caller's transaction. Raises Refused."""
    name = _host(domain)
    if not name or "." not in name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789.-" for c in name):
        raise Refused(de_en("Bitte eine Domain wie „example.org“ angeben.", "Please give a domain like “example.org”."))
    if db.session.scalar(db.select(OAuthDomain).filter_by(domain=name)) is None:
        db.session.add(OAuthDomain(domain=name, created_by_id=by.id, created_at=utcnow()))
    return name


def remove_domain(row):
    db.session.delete(row)


def allowed(host):
    """Whether a document on `host` may name a program: the host is a listed domain or lies below one."""
    host = _host(host)
    return any(host == d or host.endswith("." + d) for d in db.session.scalars(db.select(OAuthDomain.domain)))


def document(url):
    """The metadata document at `url`, checked. Raises Refused."""
    from app import oauth, webservice

    parts = urlsplit(url)
    if (not is_document_id(url) or len(url) > MAX_URL or not parts.hostname or parts.path in ("", "/") or parts.query or parts.fragment
            or webservice.url_error(url)):
        raise Refused(de_en("Die Kennung des Programms ist keine gültige https-Adresse eines Dokuments.",
                            "The program's identifier is not a valid https address of a document."))
    if not allowed(parts.hostname):
        raise Refused(de_en("Programme von „{host}“ sind auf dieser Plattform nicht zugelassen.",
                            "Programs from “{host}” are not allowed on this platform.", host=parts.hostname))
    kept = _cache.get(url)
    if kept is not None and time.monotonic() - kept[0] < CACHE_SECONDS:
        return kept[1]
    try:
        status, _headers, body = webservice.fetch_full("GET", url, max_bytes=MAX_DOCUMENT)
        found = json.loads(body) if status == 200 else None
    except Exception:  # noqa: BLE001  Blocked, Unreachable, OSError, ValueError: the program is not let in
        found = None
    uris = found.get("redirect_uris") if isinstance(found, dict) else None
    if (not isinstance(found, dict) or found.get("client_id") != url or not isinstance(uris, list) or not uris
            or len(uris) > 10 or not all(isinstance(u, str) and len(u) <= MAX_URL and oauth.redirect_ok(u) for u in uris)):
        raise Refused(de_en("Das Metadaten-Dokument des Programms fehlt oder ist ungültig.",
                            "The program's metadata document is missing or invalid."))
    _cache[url] = (time.monotonic(), found)
    return found


def client_for(url):
    """The oauth_client row of the program whose document is at `url`, made or brought up to date from it; None when
    the admins switched it off. Part of the caller's transaction. Raises Refused."""
    from app import api_tokens

    found = document(url)
    row = db.session.scalar(db.select(OAuthClient).filter_by(metadata_url=url))
    name = " ".join(str(found.get("client_name") or urlsplit(url).hostname).split())[:80]
    if row is None:
        row = OAuthClient(client_id="askm_" + hashlib.sha256(url.encode()).hexdigest()[:40], name=name,
                          redirect_uris=found["redirect_uris"], scopes=[s for s in api_tokens.SCOPES if s not in api_tokens.OWN_ONLY], metadata_url=url,
                          created_at=utcnow())
        db.session.add(row)
    else:
        row.name, row.redirect_uris = name, found["redirect_uris"]
    db.session.flush()
    return row if row.active else None
