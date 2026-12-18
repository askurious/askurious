"""Around every request and answer: closing due surveys, the terms of use, the error pages, the content
security policy and the other headers, the session cookie, the feedback dialog.

One step of create_app (app/__init__.py), which calls the steps in their order."""
import secrets

from flask import g, request

from app.factory.routing import PARTICIPANT_BLUEPRINTS
from app import twofactor_web
from app.factory.static import STATIC_MAX_AGE


# blueprints whose files a browser may keep for signed-in people too: images by random name, public map data
CACHEABLE_BLUEPRINTS = ("media", "geo")


# forms anyone can open: sign-in, "Passwort vergessen?" and the check of a cited state; never kept either (audit
# 2026-10-09b, O4)
NO_STORE_ENDPOINTS = ("auth.sign_in", "auth.forgot_password", "public.verify")


PERMISSIONS = ("camera=(), microphone=(), geolocation=(), display-capture=(), payment=(), usb=(), serial=(), bluetooth=(), "
               "interest-cohort=(), publickey-credentials-get=(), publickey-credentials-create=()")


def _tile_source(url):
    """The origin of a tile server for img-src, a sub-domain placeholder ({s}.tile.example) as a wildcard."""
    from urllib.parse import urlsplit

    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    host = ".".join("*" if "{" in label else label for label in parts.netloc.split("."))
    return f"{parts.scheme}://{host}"


# stands in the policies for the nonce of each response (page_helpers.csp_nonce, which templates put on <style>)
NONCE = "__CSP_NONCE__"


def install(app):
    from app import feedback
    from app import lifecycle
    from app import terms
    from app import terms_web

    @app.before_request
    def _auto_close():
        if app.config.get("LIFECYCLE_IN_REQUEST", True):
            lifecycle.maybe_close_due_surveys()

    app.before_request(terms_web.gate)
    from app import people_keys  # noqa: F401 - members and shares kept in step with their accounts (before_flush)
    from app import account_setup

    account_setup.init_app(app)  # the setup assistant after the first sign-in, after the terms (konto-einrichtung-konzept.md)
    app.before_request(twofactor_web.org_rule)  # the second factor an organisation asks for, after terms and assistant
    from app import join_notices_web

    app.before_request(join_notices_web.show)  # added by someone else: a notice once, after terms and assistant
    app.jinja_env.globals["terms_pending"] = terms.needs_acceptance  # base.html: no areas in the header until then (X69)
    from app import accounts_web as accounts_mod_web

    app.jinja_env.globals["fresh_refill"] = accounts_mod_web.refill  # base.html: entries back after a fresh sign-in
    from app import errors

    errors.register(app)  # 403/404/500 in the frame of every page (UI/UX audit 2026-10-09, X68)
    from app import heavy

    heavy.register(app)  # the places for heavy evaluations go back at the end of every request (P9)
    from app import storage_room

    storage_room.register(app)

    def _origin(url):
        from urllib.parse import urlsplit

        parts = urlsplit(url or "")
        return f"{parts.scheme}://{parts.netloc}" if parts.scheme in ("http", "https") and parts.netloc else ""

    # What a page may load: everything from this site; images also from the tile servers of the maps (any https
    # address: tile URLs carry sub-domains), requests from scripts also to the place search. No plugins, no <base>
    # to another site, no framing by others. Scripts only as files from this site: no inline script and no
    # inline handler (onclick=...) in any template (tests/audits/test_review2_reste.py), so a script that got into a
    # page does not run. Style attributes stay allowed, style elements only with the nonce of the response.
    content_policy = "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        # style attributes stay allowed (style="..." on many elements, positions and colours of the page); a style
        # element only from this site or with the response's nonce (page_helpers.csp_nonce), so a <style> block
        # that got into a page through text does not apply. "style-src" with 'unsafe-inline' is only what a browser
        # without the two newer directives uses.
        "style-src 'self' 'unsafe-inline'",
        "style-src-elem 'self' 'nonce-" + NONCE + "'",
        "style-src-attr 'unsafe-inline'",
        "img-src 'self' data: blob: https:",
        "font-src 'self' data:",
        "media-src 'self' blob:",  # a voice message plays back in the browser before it is sent (items/voice.py)
        "connect-src " + " ".join(dict.fromkeys(["'self'"] + [o for o in (_origin(app.config.get("MAP_SEARCH_URL")),) if o])),
        "object-src 'none'",
        "base-uri 'self'",
        # forms send to this site; "https:" because a sent page may redirect onward on purpose (completion links of
        # panels, external sections, ORCID). It keeps out javascript: and plain http (security audit 2026-10-04, H2)
        "form-action 'self' https:",
        "frame-ancestors 'self'",
    ])

    # The participants' pages (hosts.PARTICIPANT: survey, live vote, pretest, public dashboards …) load images only
    # from this site and the configured tile servers, not from any https address: markup that got into a survey
    # cannot send what a participant sees to another site through an image (bucket list 2026-10-18; E8 of the
    # participant address, decisions.md). Everything else as for the researchers.
    tiles = dict.fromkeys(t for t in (_tile_source(app.config.get(k)) for k in ("MAP_TILE_URL", "MAP_TILE_URL_DARK")) if t)
    participant_policy = content_policy.replace("img-src 'self' data: blob: https:",
                                                " ".join(["img-src 'self' data: blob:", *tiles]))
    # The researchers' pages (audit 2026-10-18, INJ-1): images likewise only from this site, the tile servers and the
    # status page of the brand (the dot in the footer); forms only to this site and where a sent form of theirs goes
    # on to: ORCID (sign-in, connecting an account), Zenodo (connecting an account) and the participants' address of the brand (a test run). Both
    # depend on the brand of the request (app/brand.py), so they are filled in per request (_researcher_policy).
    researcher_policy = participant_policy.replace("form-action 'self' https:", "form-action 'self'{forms}").replace(
        "img-src 'self' data: blob:", "img-src 'self' data: blob:{images}", 1)

    def _researcher_policy():
        from app import brand, hosts, zenodo_auth

        images = [o for o in (_origin(brand.status_url()),) if o and o not in tiles]
        # "Mit Zenodo verbinden" is a POST form that redirects to Zenodo's sign-in: without its address here the
        # browser stops that redirect and the button does nothing (only targets this server has an application for)
        zenodo = [zenodo_auth.BASES[t] for t in zenodo_auth.BASES if zenodo_auth.available(t)]
        forms = [o for o in dict.fromkeys((_origin(app.config.get("ORCID_BASE_URL")), _origin(brand.public_base()),
                                           _origin(brand.participant_base_url()), _origin(hosts.interviewer_base()),
                                           *zenodo, _origin(g.get("form_to")))) if o]
        return researcher_policy.format(images="".join(" " + o for o in images), forms="".join(" " + o for o in forms))

    from app import audit

    audit.register(app)  # the access log (Administration -> Protokoll)

    from app import cookies

    app.session_interface = cookies.SessionInterface()  # reads the old cookie name for a while (config)
    cookies.install_remember_key()  # the "stay signed in" cookie under RESEARCHER_SESSION_KEY, when set (CFG-04)

    @app.after_request
    def _security_headers(response):
        """No framing by other sites (the editor frames its own previews), no MIME sniffing, no full
        addresses to other sites, and https only once a browser has seen the site over https."""
        from app import hosts

        side = hosts.side_of(request.endpoint)
        # participants' pages (and the shared static files) keep "form-action 'self' https:": completion links of
        # panels and external sections send a participant on to any https address
        policy = participant_policy if side in (hosts.PARTICIPANT, hosts.SHARED) else _researcher_policy()
        # the nonce the page's <style> elements carry (page_helpers.csp_nonce); a fresh one when the page used none
        policy = policy.replace(NONCE, g.setdefault("csp_nonce", secrets.token_urlsafe(18)))
        if g.get("embeddable"):
            # a dashboard at its address for frames (boards.show_embedded): any site may frame this one page
            response.headers["Content-Security-Policy"] = policy.replace("frame-ancestors 'self'", "frame-ancestors *")
        else:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
            response.headers.setdefault("Content-Security-Policy", policy)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # no camera, microphone, position or payment for any page (none uses them), and no window of another
        # site that keeps a handle on this one (security audit 2026-10-04, H2)
        # except the microphone for a page that records and says so (g.microphone: interviews, items/voice.py) and the
        # position for a page with the location element (g.geolocation: items/geolocation.py), and a picture of the
        # page for a comment from a test run (g.display_capture: the preview with its comment box, comment_shot.js) or
        # for the image of a feedback (researchers' pages with the feedback dialog, base.html, feedback_shot.js)
        allowed = PERMISSIONS
        if g.get("microphone"):
            allowed = allowed.replace("microphone=()", "microphone=(self)")
        if g.get("geolocation"):
            allowed = allowed.replace("geolocation=()", "geolocation=(self)")
        if g.get("display_capture"):
            allowed = allowed.replace("display-capture=()", "display-capture=(self)")
        if side == hosts.RESEARCHER:
            # passkeys (app/passkeys.py) on the researchers' pages only, and only for the page itself, never a frame;
            # a participant page cannot ask the browser for one
            allowed = allowed.replace("publickey-credentials-get=()", "publickey-credentials-get=(self)").replace(
                "publickey-credentials-create=()", "publickey-credentials-create=(self)")
        response.headers.setdefault("Permissions-Policy", allowed)
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        # pages and data for signed-in people (results, settings, one-time links, keys) are not kept by the browser
        # or a proxy: a shared computer shows nothing of them after signing out (security audit 2026-10-04, N7)
        from flask_login import current_user

        # downloads with send_file come with "no-cache" (kept, but asked again), which counts as unset here; static
        # files, images (/media) and the public map data (/geo) keep their own (security audit 2026-10-06, S15)
        cache = response.headers.get("Cache-Control")
        if ((cache is None or cache == "no-cache") and current_user.is_authenticated
                and request.endpoint != "static" and request.blueprint not in CACHEABLE_BLUEPRINTS):
            response.headers["Cache-Control"] = "no-store"
        # participant pages (the end page shows the deletion code), shared previews and live pages: nothing of them
        # stays in the browser's cache or history of a lab computer for the next person (S15)
        if request.blueprint in PARTICIPANT_BLUEPRINTS or request.endpoint in NO_STORE_ENDPOINTS:
            response.headers["Cache-Control"] = "no-store"
        if request.endpoint == "static" and response.cache_control.max_age == STATIC_MAX_AGE:
            # a versioned file (?v= its hash) never changes under its address: not even a reload asks again, as behind
            # nginx (static_cache_policy) also where the app serves the files itself (block-load concept, stage c)
            response.cache_control.immutable = True
        if request.is_secure:
            # includeSubDomains only with HSTS_SUBDOMAINS=1, as nginx (audit 2026-10-18, CFG-10; off until the DNS is checked)
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                                        if app.config.get("HSTS_SUBDOMAINS") else "max-age=31536000")
        return response

    @app.after_request
    def _navigate(response):
        """A POST of the scripts that go where the server sends them (app.js postAndGo, header X-Navigate): its
        redirect becomes {"location": ...}, so the target page is drawn once, for the browser, and not first for the
        script as well (code review 2026-10-07, F4). Cookies of the answer stay as they are."""
        if (request.headers.get("X-Navigate") == "1" and request.method == "POST"
                and response.status_code in (301, 302, 303, 307, 308) and response.location):
            import json as json_mod

            target = response.location
            del response.headers["Location"]
            response.status_code = 200
            response.set_data(json_mod.dumps({"location": target}))
            response.mimetype = "application/json"
            response.headers["X-Navigate"] = "1"
        return response

    @app.context_processor
    def _feedback():
        from flask_login import current_user

        from app.models import Feedback

        if not current_user.is_authenticated:
            return {}
        return {"feedback_severities": Feedback.SEVERITIES,
                "feedback_open_count": feedback.open_count() if current_user.is_admin else 0}
