"""Database, migrations of the development server, sign-in and the CSRF check with the age of a researcher's
token.

One step of create_app (app/__init__.py), which calls the steps in their order."""
from flask import g, request

from app.extensions import csrf, db, login_manager


def install(app):
    db.init_app(app)
    from app import storage_guard  # noqa: F401 -- registers transaction/file gates for consistent volume backups
    from flask_migrate import Migrate

    from app.migrations import DIRECTORY as migrations_folder

    Migrate(app, db, directory=migrations_folder, render_as_batch=True, compare_type=True)  # flask db … (development)
    login_manager.init_app(app)
    csrf.init_app(app)

    @app.before_request
    def _researcher_csrf_age():
        """After the CSRF check (registered after it): a signed-in researcher's token counts CSRF_HOURS, not for the
        whole session (audit 2026-10-18, INJ-4). Participants' pages keep tokens without expiry (a pause of days)."""
        from flask_login import current_user
        from flask_wtf.csrf import CSRFError, validate_csrf
        from wtforms import ValidationError

        from app import hosts

        if not g.get("csrf_valid") or not app.config.get("CSRF_HOURS") or not current_user.is_authenticated:
            return None
        if hosts.side_of(request.endpoint) in (hosts.PARTICIPANT, hosts.SHARED):
            return None
        try:
            validate_csrf(csrf._get_csrf_token(), time_limit=int(app.config["CSRF_HOURS"] * 3600))
        except ValidationError as e:
            raise CSRFError(e.args[0]) from None
        return None
