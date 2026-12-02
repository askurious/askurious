"""The request's side of the diary API: the person the request speaks for."""
import secrets

from flask import request

from app.diary import api
from app.diary import base as diary
from app.extensions import db
from app.models import Enrolment, Survey


def _person():
    """(survey, enrolment) of the bearer token, or a refusal. The secret is looked up first: a valid one always goes
    through, whatever other phones behind the same address (mobile networks, university WLAN) sent (audit
    2026-10-11, M4). Only wrong ones count, in a counter of their own; past the limit they answer 429, not 401: the
    app ends a study only on a lasting 401 (review 2026-10-11, B3). Authorised API requests hold the person's
    transaction lock and revalidate the secret after waiting: sync/settings writes cannot restore a revoked
    revision, and an in-flight old credential cannot act after reconnecting."""
    from app import limits

    value = request.headers.get("Authorization", "")
    supplied = api._hash(value[7:].strip()) if value.startswith("Bearer ") else None
    row = db.session.scalar(db.select(Enrolment).filter_by(secret_hash=supplied)) \
        if value.startswith("Bearer ") else None
    survey = db.session.get(Survey, row.survey_id) if row else None
    if row is not None and diary.is_diary(survey):
        from app.diary import access as diary_access

        row = diary_access.lock_person(row)
        if row is None or not secrets.compare_digest(row.secret_hash, supplied):
            # Credentials may have rotated, or the person may have been erased while this request waited.
            return None, api._refuse("unauthorised", 401)
        return survey, row
    if not limits.allow_diary_token_try(count=False):
        return None, api._refuse("limit", 429)
    limits.allow_diary_token_try()
    return None, api._refuse("unauthorised", 401)
