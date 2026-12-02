"""Who is in a survey right now, for the live picture of the page "Datenerhebung" (surveys.field_live): the
questions it asks the database. No pages."""
from app.extensions import db
from app.models import Response


def active_since(survey, since):
    """(id, last seen) of every real participation still running and seen since `since` (no preview, test or
    dummy); only ids and times, the layouts are the large part."""
    seen_at = db.func.coalesce(Response.last_active_at, Response.started_at)
    return db.session.execute(db.select(Response.id, seen_at).filter(
        Response.survey_id == survey.id, Response.status == Response.ACTIVE, Response.is_preview.is_(False),
        Response.source == "real", seen_at >= since)).all()


def where(ids):
    """{id: (layout, position)} of these participations."""
    if not ids:
        return {}
    return {rid: (layout, position) for rid, layout, position in db.session.execute(
        db.select(Response.id, Response.layout, Response.position).filter(Response.id.in_(ids)))}
