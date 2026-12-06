"""The start itself, inside an app context: the schema (migrations), the checks of the participants' database
role and the data steps of the researchers' side.

One step of create_app (app/__init__.py), which calls the steps in their order."""
from app.extensions import db


def install(app):
    from app import hosts

    with app.app_context():
        from app import models  # noqa: F401
        from app import orgs  # noqa: F401  (new surveys, groups, designs go into the home organisation)
        from app import migrations
        from app.extensions import postgres_settings, sqlite_settings, start_up_lock

        sqlite_settings(app)
        postgres_settings(app)
        # the schema: Alembic migrations, one server process at a time; a database from before them is compared
        # with the models and stamped (app/migrations.py)
        migrations.upgrade(app)
        from app.data_revision import validate

        with db.engine.connect() as connection:
            validate(connection)
        if app.config["SIDE"] == hosts.INTERVIEWER:
            # with a role of its own (app/interviewer_grants.py) the container stops when it came up with another
            if app.config.get("INTERVIEWER_ROLE_CHECK") and db.engine.dialect.name == "postgresql":
                from app.interviewer_grants import role_problem

                with db.engine.connect() as connection:
                    problem = role_problem(connection)
                if problem:
                    raise RuntimeError(f"SIDE=interviewer with INTERVIEWER_ROLE_CHECK: {problem}")
            return app  # the data steps below are the researchers' container's, as for the participants' side
        if app.config["SIDE"] == hosts.PARTICIPANT:
            # participations are deleted through the function that checks the proof (app/participant_erase.py)
            from app import participant_erase

            with db.engine.connect() as connection:
                if participant_erase.exists(connection):
                    participant_erase.attach(app, db.engine)
            # the data steps below are the researchers' container's (restart.sh starts it first): the participants'
            # side may run under a role that reads and writes only its own tables (app/participant_grants.py,
            # audit 2026-10-18, CFG-04), and accounts, organisations or the sign-in list are none of them
            if app.config.get("PARTICIPANT_ROLE_CHECK") and db.engine.dialect.name == "postgresql":
                from app.participant_grants import role_problem

                with db.engine.connect() as connection:
                    problem = role_problem(connection)
                if problem:
                    raise RuntimeError(f"SIDE=participant with PARTICIPANT_ROLE_CHECK: {problem}")
            return app
        with start_up_lock():  # PostgreSQL: one server process at a time (several start together after a deploy)
            from app import construct_catalog, constructs

            construct_catalog.invalidate()  # a new app looks the active catalogue up in its own database, now
            construct_catalog.active()      # (not in the middle of the first request that counts its queries)
            constructs.ensure_seed()  # seed constructs and full-text index (data, not schema)
            from app import linked

            if app.config.get("DATABASE_SCHEMA_MODE", "auto") != "check":
                linked.ensure_index()  # runtime roles cannot create even an IF NOT EXISTS index
            from app import quotas

            quotas.upgrade_drafts()  # drafts with a "Quotenprüfung": calculation plus end "Quote voll" (data, not schema)
            from app.items import consent

            consent.upgrade_drafts()  # the former pool paragraph leaves the consent texts of drafts (data)
            from app import boards

            boards.settle_future()  # the old option "also future ones": its questions become fixed tiles (data)
            from app import account_types

            account_types.ensure_seed()  # the five user types, once (data; konzept-nutzertypen-2026-10-15.md)
            from app import orgs

            orgs.ensure_seed()  # the organisation everything started in, once (data; konzept-abteilungen-2026-10-15.md)
            account_types.ensure_per_org()  # each organisation its own types, "Mitarbeitende" at least (2026-10-16)
            orgs.sync_site_admins()  # the mark of site admins as ADMIN_ORCIDS says now, not as at the last sign-in
