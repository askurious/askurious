"""Durations that do not depend on the clock of the test run.

The export counts a participation's duration in whole seconds and marks one far below the median as a speeder. A
test that fills two participations within a moment gets 0 s and 1 s when one of them crosses a second: the shorter
one is a speeder then, in one run of many. level() gives every completed participation the same duration."""
from datetime import timedelta

from app.extensions import db
from app.models import Response


def level(app, seconds=60):
    with app.app_context():
        for r in db.session.scalars(db.select(Response).filter(Response.completed_at.isnot(None))):
            r.started_at = r.completed_at - timedelta(seconds=seconds)
        db.session.commit()
