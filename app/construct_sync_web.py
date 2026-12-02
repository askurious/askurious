"""The request's side of construct_sync: the nightly call."""
from datetime import timedelta

from flask import current_app

from app import construct_sync
from app.extensions import db
from app.models import ConstructSync, utcnow


def nightly(now=None):
    """Once a night (NIGHT_FROM to NIGHT_TO o'clock, Europe/Berlin): sync(); only in the housekeeping process or the
    cron route. Failures are recorded, never raised."""
    from flask import has_request_context, request

    if has_request_context() and request.blueprint != "cron":
        return None
    if construct_sync.is_off():
        return None
    from zoneinfo import ZoneInfo

    now = now or utcnow()
    local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Europe/Berlin"))
    if not construct_sync.NIGHT_FROM <= local.hour < construct_sync.NIGHT_TO:
        return None
    done = db.session.scalar(db.select(ConstructSync.id).filter(ConstructSync.trigger == "auto",
                                                                ConstructSync.created_at > now - timedelta(hours=20)).limit(1))
    if done is not None:
        return None
    try:
        return construct_sync.sync("auto")
    except construct_sync.SyncError as e:
        current_app.logger.warning("construct catalogue: nightly sync failed: %s", e)
        return None
