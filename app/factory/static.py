"""Static files: their address with the content hash, how long a browser keeps them, the icon sprite and the
licence files of vendored code as plain text.

One step of create_app (app/__init__.py), which calls the steps in their order."""
import hashlib
import os
import re

from flask import g, request


STATIC_MAX_AGE = 365 * 24 * 3600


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

    @app.after_request
    def _licence_as_text(response):
        """The licence files of the vendored code (static/vendor/*/LICENSE, LICENSE_CORE_JS, ...) have no extension:
        sent as application/octet-stream with nosniff, a browser saves them instead of showing them. As plain text,
        like nginx's locations/*.conf do (licence audit 2026-10-21, B-3)."""
        if request.endpoint == "static" and LICENCE_FILE.search((request.view_args or {}).get("filename", "")):
            response.headers["Content-Type"] = "text/plain; charset=utf-8"
        return response
