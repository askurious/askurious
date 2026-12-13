"""The settings that stop a start: the development key and sign-in outside the developer's own computer,
keys too weak, a mail server without encryption.

One step of create_app (app/__init__.py), which calls the steps in their order."""
import os

from app import storage
from config import DEV_SECRET_KEY, is_local_host, url_host


def _storage_backend(app):
    """The kind of storage of the files (app/storage.py): an unknown one would fail only at the first upload."""
    if (app.config.get("STORAGE_BACKEND") or "local") not in storage.BACKENDS:
        raise RuntimeError(f"STORAGE_BACKEND is {app.config['STORAGE_BACKEND']!r}; allowed: "
                           + ", ".join(sorted(storage.BACKENDS)))


def _token_key(app, local):
    """A server of the researchers keeps its stored secrets (second factors, OAuth tokens, own AI keys) under a key of
    their own, TOKEN_KEY: without it they were locked with a key derived from SECRET_KEY, which every container signs
    sessions with (security check 2026-12-13). The participants' and interviewers' containers have no TOKEN_KEY on
    purpose (compose.yaml) and lock only in the box PARTICIPANT. Secrets locked before TOKEN_KEY was set still open with
    SECRET_KEY (app/secrets_box.py) until `python -m app.key_rotation` has locked them anew."""
    if local or app.config.get("SIDE") in ("participant", "interviewer"):
        return
    if not app.config.get("TOKEN_KEY"):
        raise RuntimeError(f"TOKEN_KEY is missing and PUBLIC_BASE_URL ({app.config['PUBLIC_BASE_URL'] or 'empty'}) is "
                           "not a local address; set a random TOKEN_KEY in .env, e.g. python -c \"import secrets; "
                           "print(secrets.token_urlsafe(48))\", then run python -m app.key_rotation")


def install(app, server):
    from app.request_values import CleanRequest

    app.request_class = CleanRequest  # no NUL or other control characters in form, query or JSON values (PG)
    # Both are for a server on the developer's own computer only. Asked the other way round than before ("is
    # this behind https?"): a server at http://survey.example, or one whose address was mistyped, is not local either.
    local = is_local_host(url_host(app.config["PUBLIC_BASE_URL"]))
    if not local and app.config["SECRET_KEY"] in ("", DEV_SECRET_KEY):
        # a known key would let anyone forge sessions (log in as any researcher) and decrypt stored tokens
        raise RuntimeError("SECRET_KEY is missing or the development default, and PUBLIC_BASE_URL "
                           f"({app.config['PUBLIC_BASE_URL'] or 'empty'}) is not a local address; "
                           "set a random SECRET_KEY in .env")
    if not local and app.config["DEV_LOGIN"]:
        # /auth/dev-login signs in any ORCID iD without a password, admins included
        raise RuntimeError(f"DEV_LOGIN is on and PUBLIC_BASE_URL ({app.config['PUBLIC_BASE_URL'] or 'empty'}) is not a "
                           "local address; remove DEV_LOGIN from .env (local development only)")
    if not local and app.config.get("DEV_TRUST_BRIDGE"):
        # lets private addresses count as this computer (is_local_request): never on a server
        raise RuntimeError(f"DEV_TRUST_BRIDGE is on and PUBLIC_BASE_URL ({app.config['PUBLIC_BASE_URL'] or 'empty'}) is "
                           "not a local address; remove DEV_TRUST_BRIDGE from .env (local development only)")
    if (server and local and "PUBLIC_BASE_URL" not in os.environ
            and (app.config["SECRET_KEY"] in ("", DEV_SECRET_KEY) or app.config["DEV_LOGIN"])):
        # a server whose .env lacks the line PUBLIC_BASE_URL has the local default there, and the checks above let
        # the development key or DEV_LOGIN through (audit 2026-10-18, CFG-01 b). On the developer's computer the app
        # starts through run.py or create_app() itself, never through wsgi.py
        raise RuntimeError("PUBLIC_BASE_URL is not set, and the server would start with "
                           + ("DEV_LOGIN" if app.config["DEV_LOGIN"] else "the development SECRET_KEY")
                           + "; set PUBLIC_BASE_URL and a random SECRET_KEY in .env")
    from app import key_strength

    key_strength.check(app, local)  # a key too short or weak stops the start (KR-5, CFG-02)
    _token_key(app, local)
    from app import mail

    if mail.problem(app):  # MAIL_SECURITY=none with a login: refused at every mail, said once here (CFG-09)
        app.logger.error("Mail: %s (Administration > Server, Mailserver)", mail.problem(app))
    # The check above reads PUBLIC_BASE_URL, and a server whose .env lacks that line has the local default there:
    # it would start with the known key. So the app also looks at each request: with the development key it
    # answers only under this computer's own names and only to this computer (is_local_request).
    @app.before_request
    def _development_key_stays_local():
        from app import is_local_request  # asked at each request: a test replaces app.is_local_request

        if app.config["SECRET_KEY"] in ("", DEV_SECRET_KEY) and not is_local_request():
            return ("Dieser Server läuft mit dem Entwicklungsschlüssel und antwortet deshalb nur unter localhost. "
                    "Bitte in .env einen zufälligen SECRET_KEY und die Adresse des Servers als PUBLIC_BASE_URL "
                    "eintragen.", 503, {"Content-Type": "text/plain; charset=utf-8"})

    storage.makedirs(storage.uploads(app=app), exist_ok=True)
