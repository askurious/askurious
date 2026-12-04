"""Static files: their address with the content hash, how long a browser keeps them, the icon sprite and the
licence files of vendored code as plain text.

One step of create_app (app/__init__.py), which calls the steps in their order."""
import hashlib
import os
import re

from flask import g, request


STATIC_MAX_AGE = 365 * 24 * 3600

# the pages that carry the installation's own style sheet: those anyone may open without sign-in, every page of the
# blueprint "public" and the news (not the news' pages under Administration)
INSTANCE_CSS_PAGES = ("public.", "blog.index", "blog.post")


def wears_instance_css(endpoint):
    """Whether the page of this endpoint carries the installation's own style sheet (INSTANCE_CSS_PAGES)."""
    return bool(endpoint) and any(endpoint == p or (p.endswith(".") and endpoint.startswith(p)) for p in INSTANCE_CSS_PAGES)

_instance_hashes = {}  # (path, mtime, size) -> short content hash of the installation's style sheet


def instance_css_path(app):
    """INSTANCE_OVERLAY/static/instance.css, or None where the installation has none."""
    folder = app.config.get("INSTANCE_OVERLAY")
    if not folder:
        return None
    path = os.path.join(folder, "static", "instance.css")
    return path if os.path.isfile(path) else None  # storage: local (the installation's files)


def instance_css_version(app):
    """The short content hash of the installation's style sheet (its ?v=), None without one; read again only when
    the file changed."""
    path = instance_css_path(app)
    if path is None:
        return None
    try:
        st = os.stat(path)  # storage: local (the installation's files)
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in _instance_hashes:
            with open(path, "rb") as f:  # storage: local (the installation's files)
                _instance_hashes[key] = hashlib.sha256(f.read()).hexdigest()[:12]
        return _instance_hashes[key]
    except OSError:
        return None


# licence files of vendored code without an extension (LICENSE, LICENSE_CORE_JS): shown as plain text (B-3)
LICENCE_FILE = re.compile(r"(^|/)LICENSE[^/.]*$")


def install(app):

    @app.context_processor
    def _page_assets():
        from jinja2.utils import Namespace

        return {"assets": Namespace(loaded_leaflet=False, loaded_geolocation=False, extra_scripts=[])}

    static_hashes = {}  # (path, mtime, size) -> short content hash; a changed file gets a new entry

    @app.url_defaults
    def _static_version(endpoint, values):
        """?v=<content hash> on static files: a changed app.js/app.css gets a new address at once, an
        unchanged one keeps its address across deploys and checkouts (tar and git reset file times)."""
        if endpoint == "static" and "filename" in values and "v" not in values:
            path = os.path.join(app.static_folder, values["filename"])
            try:
                st = os.stat(path)  # storage: local (the static files of the code)
                key = (path, st.st_mtime_ns, st.st_size)
                if key not in static_hashes:
                    with open(path, "rb") as f:  # storage: local (the static files of the code)
                        static_hashes[key] = hashlib.sha256(f.read()).hexdigest()[:12]
                values["v"] = static_hashes[key]
            except OSError:
                pass

    def _static_max_age(filename):
        """Versioned static files never change under their address: browsers may keep them a year.
        Without ?v= (old links, hand-written URLs) the browser asks again every time."""
        if request.endpoint != "static" or not request.args.get("v"):
            return None
        path = os.path.join(app.static_folder, filename)
        try:
            st = os.stat(path)  # storage: local (the static files of the code)
            key = (path, st.st_mtime_ns, st.st_size)
            if key not in static_hashes:
                with open(path, "rb") as source:  # storage: local (the static files of the code)
                    static_hashes[key] = hashlib.sha256(source.read()).hexdigest()[:12]
            return STATIC_MAX_AGE if request.args["v"] == static_hashes[key] else 0
        except OSError:
            return 0

    app.get_send_file_max_age = _static_max_age

    def _icon_sprite():
        """The address of app/static/icons.svg with its ?v= (tools/icon_sprite.py), once per request: the icon()
        macro of _icons.html points every icon there instead of drawing it inline (audit 2026-10-22, G-05)."""
        from flask import has_request_context, url_for

        if not has_request_context():
            return app.static_url_path + "/icons.svg"
        if "icon_sprite" not in g:
            g.icon_sprite = url_for("static", filename="icons.svg")
        return g.icon_sprite

    app.jinja_env.globals["icon_sprite"] = _icon_sprite

    def _instance_css():
        """The address of the installation's own style sheet (INSTANCE_OVERLAY/static/instance.css,
        instance_overlay/README.md) with the hash of its content, or None without one: base.html links it after the
        code's sheets on the pages without sign-in (INSTANCE_CSS_PAGES), so an installation dresses its
        public pages in its own look without changing a template (RWTH corporate design, Ralf 2026-12-04)."""
        from flask import url_for

        if not wears_instance_css(request.endpoint):
            return None
        version = instance_css_version(app)
        return url_for("public.instance_css", v=version) if version else None

    app.jinja_env.globals["instance_css"] = _instance_css

    @app.after_request
    def _licence_as_text(response):
        """The licence files of the vendored code (static/vendor/*/LICENSE, LICENSE_CORE_JS, ...) have no extension:
        sent as application/octet-stream with nosniff, a browser saves them instead of showing them. As plain text,
        like nginx's locations/*.conf do (licence audit 2026-10-21, B-3)."""
        if request.endpoint == "static" and LICENCE_FILE.search((request.view_args or {}).get("filename", "")):
            response.headers["Content-Type"] = "text/plain; charset=utf-8"
        return response
