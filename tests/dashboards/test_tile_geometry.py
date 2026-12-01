"""The arithmetic of the dashboard tiles is plain Python (app/boards/geometry.py), so it is tested without a page."""
from app.boards import geometry as geo


def test_bars_are_measured_against_the_longest():
    rows = [{"share": 0.5}, {"share": 0.25}, {"share": None}, {"label": "no share"}]
    top = geo.top_share(rows)
    assert top == 0.5
    assert [geo.bar(r.get("share"), top) for r in rows] == [100.0, 50.0, 0.0, 0.0]
    assert geo.top_share([]) == 0 and geo.bar(0.3, 0) == 0


def test_a_dot_and_its_whisker_stay_on_the_axis():
    assert geo.dot(3, 1, 1, 5) == {"at": 50.0, "left": 25.0, "right": 25.0}
    assert geo.dot(9, 2, 1, 5) == {"at": 100.0, "left": 50.0, "right": 0}        # beyond the end: at the end
    assert geo.dot(2, None, 2, 2) == {"at": 0, "left": 0, "right": 100}          # no span: no division by zero


def test_the_axis_of_means_follows_the_bounds_or_the_largest_mean():
    assert geo.mean_bounds({"bounds": [1, 7], "rows": []}) == (1, 7)
    assert geo.mean_bounds({"rows": [{"mean": 10}, {"mean": 50, "few": True}]}) == (0, 12.0)
    assert geo.mean_bounds({"rows": [{"few": True, "mean": None}]}) == (0, 1.2)


def test_the_colours_of_a_map_run_from_the_smallest_answered_share():
    rows = [{"code": "NW", "share": 0.6, "count": 6}, {"code": "BY", "share": 0.4, "count": 4},
            {"code": "HB", "share": 0, "count": 0}]
    assert geo.share_range(rows) == (0.4, 0.6)
    assert geo.by_code(rows)["BY"]["count"] == 4
    assert geo.share_range([]) == (0, 0)


def test_narrow_segments_and_the_pairs_of_quotas():
    segs = [{"count": 1, "share": 0.05}, {"count": 0, "share": 0.0}, {"count": 9, "share": 0.95}]
    assert geo.narrow(segs) == [segs[0]]
    assert geo.pair_top([{"target_share": 0.5, "done_share": 0.7}, {"target_share": 0.5, "done_share": 0.3}]) == 0.7
    assert geo.pair_top([]) == 0.0001
