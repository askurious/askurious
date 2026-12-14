"""Page times against the estimate, counted without the participation (app/duration_count.py, calibration E4)."""
import math
from datetime import datetime, timedelta

from app import duration_count
from app.extensions import db
from app.models import DurationCount, Response, Survey
from tests.conftest import CONSENT_OK, add, fill_consent

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"


def _started(app, client):
    fill_consent(client)
    add(client, "text_input")                                       # item 2 on the page after the consent
    client.post("/surveys/1/editor/items/2", data={"code": "age", "question": "Wie alt sind Sie?"})
    client.post("/surveys/1/meta", data={"title": "Test", "languages": ["de"], "default_language": "de", "allow_back": "1"})
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        return db.session.get(Survey, 1).code


def _wait(app, seconds):
    """Pretend the page on screen has been there for a while."""
    with app.app_context():
        r = db.session.scalar(db.select(Response).filter_by(is_preview=False))
        shown = dict(r.layout[duration_count.SHOWN])
        shown["at"] = (datetime.fromisoformat(shown["at"]) - timedelta(seconds=seconds)).isoformat()
        r.layout = {**r.layout, duration_count.SHOWN: shown}
        db.session.commit()


def test_a_page_counts_once_without_page_times(app, client, survey):
    uid = _started(app, client)
    p = app.test_client()
    p.get(f"/s/{uid}")
    p.post(f"/s/{uid}", data=CONSENT_OK)
    p.get(f"/s/{uid}", headers={"User-Agent": IPHONE}); _wait(app, 30)
    p.post(f"/s/{uid}", data={"nav": "back"})                       # back: not counted yet
    p.get(f"/s/{uid}"); p.post(f"/s/{uid}", data=CONSENT_OK)
    p.get(f"/s/{uid}"); _wait(app, 30)
    p.post(f"/s/{uid}", data={"nav": "next", "i2": "40"}, headers={"User-Agent": IPHONE})
    with app.app_context():
        r = db.session.scalar(db.select(Response).filter_by(is_preview=False))
        assert r.status == Response.COMPLETED
        assert "_t" not in (r.paradata or {}) and duration_count.SHOWN not in r.layout  # no page time kept
        rows = db.session.scalars(db.select(DurationCount).filter_by(item_type="text_input")).all()
        assert [(x.survey_id, x.device, x.n) for x in rows] == [(1, "mobile", 1)]
        from app import duration

        item = db.session.get(Survey, 1).blocks[-1].items[0]
        estimated = duration.item_seconds(item, "de") + duration.PAGE_SECONDS
        assert abs(rows[0].bucket - math.log(30 / estimated) / math.log(duration_count.STEP)) <= 1  # ~30 s on screen
        table = duration_count.table()
        assert any(t["type"] == "text_input" and t["n"] == 1 and t["surveys"] == 1 for t in table)
    assert "gemessen gegen geschätzt" in client.get("/admin/database").data.decode()


def test_test_runs_and_long_pauses_do_not_count(app, client, survey):
    uid = _started(app, client)
    p = app.test_client()
    p.get(f"/s/{uid}"); p.post(f"/s/{uid}", data=CONSENT_OK)
    p.get(f"/s/{uid}"); _wait(app, duration_count.MAX_SECONDS + 5)  # a pause
    p.post(f"/s/{uid}", data={"nav": "next", "i2": "40"})
    with app.app_context():
        assert not db.session.scalars(db.select(DurationCount).filter_by(item_type="text_input")).all()
        r = db.session.scalar(db.select(Response).filter_by(is_preview=False))
        assert duration_count.active(db.session.get(Survey, 1), r)
        r.source = "test"
        assert not duration_count.active(db.session.get(Survey, 1), r)


def test_classes_and_quartiles():
    assert duration_count.bucket(10, 10) == 0 and duration_count.bucket(12.5, 10) == 1
    assert duration_count.bucket(10_000, 1) == duration_count.LIMIT and duration_count.bucket(1, 10_000) == -duration_count.LIMIT
    assert duration_count._quantile({0: 1, 2: 3}, 0.5) == duration_count.STEP ** 2


def test_rows_go_with_the_survey(app, client, survey):
    from app import lifecycle

    with app.app_context():
        db.session.add(DurationCount(survey_id=1, item_type="likert", device="desktop", bucket=0, n=3))
        db.session.commit()
        lifecycle.delete(db.session.get(Survey, 1))
        db.session.commit()
        assert not db.session.scalars(db.select(DurationCount)).all()
