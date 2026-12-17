"""What a request meets before any page: old addresses, the side of the address (app/hosts.py), the proxies in
front, the converters of the addresses and the size of forms anyone may send.

One step of create_app (app/__init__.py), which calls the steps in their order."""
from flask import g, request
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config


# The pages of participants: the participant pages, the live phones, the device of an interview, the diary app and
# shared previews. The one list for three things: a StaleDataError there is dropped without a word
# (failures, participate._sent_twice: the page sent twice), their answers are never stored by a browser or proxy
# (responses, Cache-Control: no-store), and the feedback picture is not offered there (below).
PARTICIPANT_BLUEPRINTS = ("participate", "live_public", "interview_screen_public", "diary_api", "preview_share")


def _feedback_capture():
    """Called where base.html puts the feedback dialog (for signed-in researchers): "Seite aufnehmen" may take a
    picture of this tab (Permissions-Policy display-capture=(self), app/feedback_shots.py, E1); never on a page of
    participants. Not on the pages of interviews either: there the page may share a screen only for the sound of a
    video conference with consent to the recording (interview.conduct_page, tests/interview/test_interview_conference_audio.py);
    feedback_shot.js then offers "Bild wählen" only."""
    blueprint = request.blueprint or ""
    if blueprint not in PARTICIPANT_BLUEPRINTS and not blueprint.startswith("interview"):
        g.display_capture = True
    return ""


MCP_PATH = "/mcp"  # the agent interface (app/mcp.py): a token as well, never a cookie
API_PATH = "/api/v1/"  # the public interface for programs (app/api/) and the token downloads before it
# fields of a form of the research plan (page and wizard step): about 15 per hypothesis, study_plan.MAX_HYPOTHESES = 100
# of them and the settings of the model, against Flask's 1000 (Ralf 2026-12-17)
PLAN_FORM_PARTS = 20_000


def install(app):
    @app.before_request
    def _redirect_old_hosts():
        """Old addresses (REDIRECT_HOSTS) move permanently to PUBLIC_BASE_URL, keeping path and query."""
        from flask import redirect, request

        if app.config["REDIRECT_HOSTS"] and request.host.split(":")[0].lower() in app.config["REDIRECT_HOSTS"]:
            target = app.config["PUBLIC_BASE_URL"] + request.full_path.rstrip("?")
            return redirect(target, code=308 if request.method not in ("GET", "HEAD") else 301)

    from app.url_names import redirect_german

    app.before_request(redirect_german)  # German addresses of before -> English, before the side's guard
    from app import hosts

    if app.config["SIDE"] not in ("", hosts.PARTICIPANT, hosts.RESEARCHER, hosts.INTERVIEWER):
        raise RuntimeError(f"SIDE is {app.config['SIDE']!r}; allowed: participant, researcher, interviewer, or leave it out")
    if app.config["SIDE"] == hosts.INTERVIEWER and not app.config.get("INTERVIEWER_BASE_URL"):
        # its other pages move to PUBLIC_BASE_URL: without an own address that may be this very process
        raise RuntimeError("SIDE=interviewer needs INTERVIEWER_BASE_URL (the interviewers' own address)")
    from config import url_host

    if app.config.get("INTERVIEWER_BASE_URL") and url_host(app.config["INTERVIEWER_BASE_URL"]) in (
            url_host(app.config["PUBLIC_BASE_URL"]), url_host(app.config.get("PARTICIPANT_BASE_URL") or "")):
        raise RuntimeError("INTERVIEWER_BASE_URL has to be a host name of its own (not PUBLIC_BASE_URL's or PARTICIPANT_BASE_URL's)")
    if app.config["SIDE"] == hosts.PARTICIPANT and not app.config.get("PARTICIPANT_BASE_URL"):
        # its public pages move to PUBLIC_BASE_URL: without an own address that may be this very process (H5)
        raise RuntimeError("SIDE=participant needs PARTICIPANT_BASE_URL (the participants' own address)")
    for name in ("PARTICIPANT_HANDOVER_UNTIL", "PARTICIPANT_OLD_COOKIE_UNTIL", "INTERVIEWER_MAIN_UNTIL"):
        try:
            hosts.day_setting(app.config.get(name))
        except ValueError:  # else every old participation link on the main address would answer 500 (H5)
            raise RuntimeError(f"{name} is {app.config.get(name)!r}; allowed: a day as YYYY-MM-DD, or empty") from None
    from app import compute

    if app.config.get("COMPUTE_URL") and not compute.url_ok(app.config["COMPUTE_URL"]):
        # plain http to an outside host: the estimations stay on this server (audit 2026-10-13, IN-6)
        app.logger.warning("COMPUTE_URL ignored: plain http only inside the own network; use https")
    for url_key, credit_key in (("MAP_TILE_URL", "MAP_TILE_ATTRIBUTION"), ("MAP_TILE_URL_DARK", "MAP_TILE_ATTRIBUTION_DARK")):
        # another tile service needs its own credit for its map style; the OSM line alone does not give it
        # (copyright audit 2026-10-16, U34)
        url = app.config.get(url_key) or ""
        credit = app.config.get(credit_key) or app.config.get("MAP_TILE_ATTRIBUTION") or ""  # dark falls back
        if url and "openstreetmap.org" not in url and (not credit or credit == Config.MAP_TILE_ATTRIBUTION):
            app.logger.warning("%s is not OpenStreetMap's: set %s to the credit its provider asks for",
                               url_key, credit_key)
    # each side answers its own paths (own address for participants, app/hosts.py); before the CSRF check below
    @app.before_request
    def _programme_access_without_cookies():
        """/api/v1 reads no cookie (api-konzept.md E14): nobody is signed in by the session or the "stay signed in"
        cookie of a browser, so the gates of the pages see nobody; the token of the request names the person
        (app/api/base.py). The session cookie is not opened either (app/cookies.py)."""
        from flask import g, request

        if request.path.startswith(API_PATH) or request.path == MCP_PATH:
            from app.extensions import login_manager

            g._login_user = login_manager.anonymous_user()

    app.before_request(hosts.guard)
    app.jinja_env.globals["url_for"] = hosts.url_for
    app.jinja_env.globals["participant_base"] = hosts.participant_base
    from app import notify
    from app import webhooks  # noqa: F401  its kinds of background work (both sides leave events, app/webhooks.py)

    app.jinja_env.globals["feedback_capture"] = _feedback_capture
    app.jinja_env.globals["slack_full"] = notify.full  # what goes to Slack, for the privacy texts (app/notify.py)

    # PROXY_COUNT is the number of proxies in front of the app (one nginx in front: 1; no proxy: no line),
    # checked on Administration -> IP-Region. ProxyFix takes the client address and the scheme from the entries
    # those proxies appended. X-Forwarded-Host is not taken (x_host=0): every absolute address is built from
    # PUBLIC_BASE_URL, and the host name only serves the local checks above (is_local_request) and the redirect of
    # REDIRECT_HOSTS, which read the Host header as nginx passes it on (the name the browser asked for). Trusting
    # the forwarded name let "X-Forwarded-Host: localhost" pass for a local request (audit 2026-10-03, S4/H12).
    if app.config["PROXY_COUNT"]:
        n = app.config["PROXY_COUNT"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=0)
    else:
        _warn_unannounced_proxy(app)

    from app.ids import IdConverter

    app.url_map.converters["int"] = IdConverter  # a number too large for the database: 404, not 500 (C2)
    from app.links import SurveyIdConverter

    app.url_map.converters["sid"] = SurveyIdConverter  # /surveys/<code>/...
    from app.url_names import StepConverter

    app.url_map.converters["step"] = StepConverter  # /surveys/<code>/setup/<step>: English in the address
    @app.before_request
    def _small_forms_for_participants():
        """Pages anyone can send to without signing in take small forms only. Registered before the CSRF check,
        which is the first to read the form."""
        if request.blueprint in ("participate", "preview_share", "live_public", "diary_api") and app.config.get("PARTICIPANT_FORM_BYTES"):
            request.max_content_length = app.config["PARTICIPANT_FORM_BYTES"]
            if request.mimetype == "multipart/form-data" and request.blueprint == "participate":
                from app import page_files

                # a page that carries voice messages or files: room for them (T-9)
                request.max_content_length += page_files.records((request.view_args or {}).get("uid"))
        elif request.endpoint == "wizard.import_file":  # a survey file holds its images (app/transfer.py)
            request.max_content_length = app.config["IMPORT_MAX_BYTES"]
        elif request.endpoint == "paper.upload":  # scanned paper questionnaires (app/paper.py)
            from app import paper

            request.max_content_length = paper.UPLOAD_BYTES
        elif request.endpoint == "compute.result":  # a signed estimate from the Rechenknecht (app/compute.py)
            request.max_content_length = 64 * 1024 * 1024

    app.before_request(_plan_forms)  # also before the CSRF check


def _plan_forms():
    """The forms of the research plan (page and wizard step) take PLAN_FORM_PARTS fields, not Flask's 1000."""
    if request.endpoint in ("study_plan.update", "wizard.step"):
        request.max_form_parts = PLAN_FORM_PARTS


def _warn_unannounced_proxy(app):
    """Once per process a warning in the log when a request comes from this computer with X-Forwarded-For but
    PROXY_COUNT is not set: then a proxy stands in front of the app unannounced, and the limits per sender
    (app/limits.py) hold for nobody (security check 2026-12-16, E1)."""
    warned = []

    @app.before_request
    def _unannounced_proxy():
        if warned or not request.headers.get("X-Forwarded-For") or request.remote_addr not in ("127.0.0.1", "::1"):
            return
        warned.append(True)
        app.logger.warning("Requests come through a proxy (X-Forwarded-For) but PROXY_COUNT is not set: the limits "
                           "per sender do not hold. Set PROXY_COUNT to the number of proxies (one nginx: 1).")
