"""Dashboards, quality control and the timeline (UI/UX audit 2026-10-05, package I: V76 to V82)."""
from werkzeug.datastructures import MultiDict

from app import boards, timeline
from app.extensions import db
from app.models import Survey
from tests.conftest import add
from tests.dashboards.test_boards import D, _board, study  # noqa: F401  (fixture)


def test_timeline_marks_today_and_midnights_and_says_when_empty(app, survey):
    with app.app_context():
        tl = timeline.build(db.session.get(Survey, 1))
    svg = str(tl["svg"])
    assert ">heute</span>" in svg and "noch keine Teilnahmen" in svg and 'class="tl-tick"' in svg
    assert "tl-hatch" in svg
    # day labels as "4.10.", no "04.10.26"
    import re

    assert re.search(r">\d{1,2}\.\d{1,2}\.(\d\d)?</span>", svg) and not re.search(r">\d\d\.\d\d\.\d\d</span>", svg)


def test_ring_only_for_few_answers_with_gaps_and_dark_colours(app, client, survey):
    add(client, "single_choice")
    with app.app_context():
        from app.models import Item

        item = db.session.get(Item, 2)
        item.config = {**item.config, "options": [{"id": f"o{n}", "code": str(n)} for n in range(1, 8)]}
        db.session.commit()
        rows = [r for g in boards.candidates(db.session.get(Survey, 1)) for r in g["rows"] if r["key"] == "item:2"]
    assert rows and "donut" not in [v for v, _ in rows[0]["views"]]
    parts = boards.donut([{"share": 0.5}, {"share": 0.5}])
    assert parts[0][1] < 50                                            # a white gap between the parts
    assert "#e69f00" not in boards.PALETTE and boards.MAX_RING == 5


def test_designer_warns_of_equal_headings_and_preview_says_preview(app, client, study):  # noqa: F811
    _board(client)
    page = client.get(f"{D}/1").data.decode()
    assert "data-board-box" in page
    frame = client.get(f"{D}/1/view?beispiel=1").data.decode()
    # two tiles under one heading: the designer says so
    client.post(f"{D}/1", headers={"X-Requested-With": "fetch"}, data=MultiDict([
        ("autosave", "1"), ("name", "A"), ("order", "item:2,item:5"), ("pick", "item:2"), ("pick", "item:5"),
        ("view-item:2", "bars"), ("view-item:5", "number"), ("title-item:2", "Kauf"), ("title-item:5", "Kauf")]))
    page = client.get(f"{D}/1").data.decode()
    assert "dieselbe Überschrift" in page
    assert "Vorschau" in frame or "Preview" in frame


def test_timeline_bar_parts_tell_running_from_broken_off_and_ended_by_the_flow(app, survey):
    """A day's bar in four parts (Ralf 2026-12-15: a dashed bar of a participation still running read as broken off):
    completed, still running (a page in the last 24 hours), broken off (24 hours or more without a new page, exactly
    24 included), ended by the flow; the tooltip names each number, the ended ones by kind."""
    import re
    from datetime import datetime, timedelta

    from app.models import Response

    now = datetime(2026, 12, 15, 12, 0)
    day = datetime(2026, 12, 14, 11, 0)                     # all begun or completed on one local day
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.created_at = datetime(2026, 12, 13, 9, 0)
        rows = [(Response.COMPLETED, day, day + timedelta(minutes=10)),
                (Response.ACTIVE, day, now - timedelta(hours=23, minutes=59)),   # last page under 24 hours ago: runs
                (Response.ACTIVE, day, now - timedelta(hours=24)),               # exactly 24 hours: broken off
                (Response.ACTIVE, day, None),                                    # no page since its start, 25 hours
                (Response.SCREENOUT, day, None), (Response.QUOTAFULL, day, None),
                (Response.EXCLUDED, day, None), (Response.DECLINED, day, None)]
        for status, started, last in rows:
            done = status == Response.COMPLETED
            db.session.add(Response(survey_id=1, source="real", status=status, started_at=started,
                                    completed_at=last if done else None, last_active_at=None if done else last))
        # a test run and a dummy do not count
        db.session.add(Response(survey_id=1, source="dummy", status=Response.ACTIVE, started_at=day))
        db.session.add(Response(survey_id=1, source="real", is_preview=True, status=Response.ACTIVE, started_at=day))
        db.session.commit()
        svg = str(timeline.build(s, now=now)["svg"])
    assert "14.12.2026: 1 abgeschlossen, 1 läuft noch, 2 abgebrochen, 1 Screen-out, 1 Quote voll, 1 Ausschluss, " \
           "1 Einwilligung abgelehnt" in svg
    heights = {css: float(h) for css, h in re.findall(r'<rect class="(tl-bar[\w-]*)" x="[\d.]+" y="[\d.]+" '
                                                        r'width="[\d.]+" height="([\d.]+)"', svg)}
    assert set(heights) == {"tl-bar", "tl-bar-running", "tl-bar-other", "tl-bar-ended"}
    assert heights["tl-bar-other"] == 2 * heights["tl-bar"] and heights["tl-bar-ended"] == 4 * heights["tl-bar"]


def test_one_rule_for_abandoned():
    """The timeline and Administration > Befragungen share Response.abandoned: active with no page for 24 hours."""
    from datetime import datetime, timedelta

    from app.admin import stats
    from app.models import Response

    now = datetime(2026, 12, 15, 12, 0)
    assert stats.ABANDON_HOURS == Response.ABANDON_HOURS == 24
    assert Response.abandoned(Response.ACTIVE, now - timedelta(days=3), now - timedelta(hours=24), now)
    assert not Response.abandoned(Response.ACTIVE, now - timedelta(days=3), now - timedelta(hours=23), now)
    assert Response.abandoned(Response.ACTIVE, now - timedelta(hours=30), None, now)
    assert not Response.abandoned(Response.SCREENOUT, now - timedelta(days=3), None, now)
    assert timeline.kind_of(Response.DECLINED, now, None, now) == "ended"


def test_field_parts_say_small_numbers_as_under_five(app, survey):
    """get_field and /api/v1/…/field: the parts of the timeline, each number under five as "< 5"."""
    from datetime import timedelta

    from app import api_queries
    from app.models import Response, utcnow

    now = utcnow()
    with app.app_context():
        for status, last in [(Response.ACTIVE, now - timedelta(minutes=3))] * 6 + [(Response.SCREENOUT, None)]:
            db.session.add(Response(survey_id=1, source="real", status=status, started_at=now - timedelta(minutes=9),
                                    last_active_at=last))
        db.session.commit()
        parts = api_queries.parts(db.session.get(Survey, 1))
    assert parts["running"] == 6 and parts["abandoned"] == 0 and parts["ended"]["screenout"] == "< 5"


def test_admin_chart_over_time_has_the_parts_of_the_timeline(app):
    """Administration > Befragungen: the bars over time in the four parts and looks of the timeline (Ralf 2026-12-15)."""
    from datetime import datetime

    from app.admin import stats

    t = datetime(2026, 12, 15, 10, 0)
    data = {"window": {"step": "day"}, "buckets": [
        {"start": t, "end": t, "done": 7, "running": 6, "abandoned": 5, "ended": 2}]}
    with app.test_request_context():
        svg = str(stats.chart(data))
    for cls in ("tl-bar", "tl-bar-running", "tl-bar-other", "tl-bar-ended"):
        assert f'class="{cls}"' in svg
    assert 'id="tl-dots"' in svg and 'id="tl-hatch"' in svg
    assert "7 abgeschlossen, 6 läuft noch, 5 abgebrochen, &lt; 5 vom Ablauf beendet" in svg
    assert "abgebrochen (24 Std. ohne neue Seite)" in svg
