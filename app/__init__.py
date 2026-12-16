"""The app: create_app puts it together from the steps in app/factory/, each a module of its own
(architecture review 2026-11-29, E1). Their order is the order of the list below: Flask calls the before_request
functions in the order they were registered and the after_request functions in the reverse one, so a step moved
changes what runs first."""
# imports not sorted by ruff: the steps load in the order written here
# isort: skip_file
import os
import re

from flask import Flask, request

from config import Config, is_local_host, url_host
from app.extensions import csrf, db, login_manager  # noqa: F401 - `from app import db` (app/errors.py)
from app.factory import (checks, database, failures, pages, responses, routing, startup, static,
                         templating)
from app import template_cache
from app.factory.failures import _participant_side  # noqa: F401 - tests/platform/test_stale_data.py
from app.factory.responses import _tile_source  # noqa: F401 - tests/platform/test_csp_sides.py


def _deployed_at(path=None):
    """When the deploy script uploaded this code and which commit it was, for the status page (app/status_node.py):
    {"at": local datetime, "id": "0bdef88f" or "", "skipped": ["tests", "osv"] or [], "release": "2026.12.1" or
    None}; None outside a deploy. deployed_at.txt holds the UTC time, the commit on a second line and, when the deploy
    skipped checks (SKIP_TESTS, SKIP_OSV), a line "skipped=tests,osv" (audit 2026-10-13, SV-5/DP-9); a deploy of a
    release's tag and an update from Administration > Server add a line "release=<version>" (deploy/docker/
    update_service.py). Files without it (from before) read as before, with no release."""
    from datetime import datetime

    from app.timeutil import to_local

    try:
        with open(path or os.path.join(os.path.dirname(__file__), "deployed_at.txt")) as f:  # storage: local (the code and the installation's templates)
            lines = f.read().split()
        stamp = datetime.strptime(lines[0], "%Y-%m-%dT%H:%M:%SZ")
    except (OSError, ValueError, IndexError):
        return None
    commit = lines[1] if len(lines) > 1 and re.fullmatch(r"[0-9a-f]{7,40}", lines[1]) else ""
    skipped = [s for line in lines[2:] if line.startswith("skipped=")
               for s in line[len("skipped="):].split(",") if s in ("tests", "osv", "unmerged")]
    release = next((line[len("release="):] for line in lines[2:] if re.fullmatch(r"release=\d{4}\.\d{2}\.\d+", line)),
                   None)
    return {"at": to_local(stamp), "id": commit, "skipped": skipped, "release": release}


BRIDGE_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "fe80::/10")


def _loopback(address):
    """Whether `address` (text) is this computer: 127.0.0.0/8, ::1, or ::ffff:127.x as a dual-stack socket gives it."""
    import ipaddress

    try:
        ip = ipaddress.ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    return ip.is_loopback or bool(mapped and mapped.is_loopback)


def is_local_request():
    """Whether this request came from the developer's own computer: the only case in which the development
    SECRET_KEY and DEV_LOGIN answer (create_app, auth.dev_login).

    Two things must hold. The name is one of this computer's own (the Host header itself: ProxyFix does not take
    X-Forwarded-Host, x_host=0 in create_app). And the address is this computer: without a proxy (PROXY_COUNT=0)
    the peer of the connection, behind a proxy the entry the own proxy appended to X-Forwarded-For (after
    ProxyFix), which a client cannot choose. The Host header alone is the client's to choose: with PROXY_COUNT=0
    "Host: localhost" from anywhere counted as local before (audit 2026-10-18, CFG-01/AUTH-4).

    A development server in a container or a VM sees its host's bridge address even for a browser on the same
    computer: DEV_TRUST_BRIDGE=1 lets private addresses count as well, without a proxy only, and create_app starts
    with it only under a local PUBLIC_BASE_URL."""
    import ipaddress

    from flask import current_app

    if not is_local_host(url_host("//" + request.host)):
        return False
    if _loopback(request.remote_addr):
        return True
    if current_app.config.get("PROXY_COUNT") or not current_app.config.get("DEV_TRUST_BRIDGE"):
        return False
    try:
        address = ipaddress.ip_address((request.remote_addr or "").split("%")[0])
    except ValueError:
        return False
    # the networks of a bridge or a VM (RFC 1918, unique local, link-local); not is_private, which also counts the
    # documentation ranges such as 203.0.113.0/24
    nets = [ipaddress.ip_network(net) for net in BRIDGE_NETS]
    return any(address in net for net in nets if net.version == address.version)


def _overlay_templates(app):
    """Templates of the installation (INSTANCE_OVERLAY/templates) come first, then the code's own: an operator puts
    their imprint, privacy and accessibility texts there without changing the public code."""
    from jinja2 import ChoiceLoader, FileSystemLoader

    folder = os.path.join(app.config.get("INSTANCE_OVERLAY") or "", "templates")
    if app.config.get("INSTANCE_OVERLAY") and os.path.isdir(folder):  # storage: local (the code and the installation's templates)
        app.jinja_loader = ChoiceLoader([FileSystemLoader(folder), app.jinja_loader])


def create_app(config_class=Config, server=False):
    """The app. server=True for the entry point of a real server (wsgi.py: gunicorn in Docker or another WSGI server),
    which may not take the local default of PUBLIC_BASE_URL for granted (app/factory/checks.py)."""
    app = Flask(__name__)
    app.config.from_object(config_class)
    template_cache.setup(app)  # before anything asks for the Jinja environment
    _overlay_templates(app)
    checks.install(app, server)
    static.install(app)
    routing.install(app)
    database.install(app)
    failures.install(app)
    pages.install(app)
    templating.install(app)
    responses.install(app)
    startup.install(app)
    return app
