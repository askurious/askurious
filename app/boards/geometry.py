"""The arithmetic of the dashboard tiles (boards/_tiles.html): how long a bar is, where a dot sits on its axis, which
ends a scale has. Plain functions on the rows of a tile (dicts), without the request or the database; the template
writes the numbers into the markup."""
from numbers import Number


def _of(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def top_share(rows):
    """The largest share of the rows (0 without one): the longest bar fills its place."""
    return max([_of(r, "share") for r in rows if isinstance(_of(r, "share"), Number)] + [0])


def bar(share, top):
    """The length of a bar in percent of the longest."""
    return round((share or 0) / top * 100, 1) if top else 0


def dot(mean, sd, lo, hi):
    """A mean on the axis from lo to hi: {"at": its place in percent, "left", "right": where the whisker of one
    standard deviation to each side starts and ends (percent from each edge)}."""
    span = (hi - lo) or 1
    at = min([max([(mean - lo) / span, 0]), 1]) * 100
    spread = (sd or 0) / span * 100
    return {"at": round(at, 1), "left": round(max([at - spread, 0]), 1), "right": round(max([100 - at - spread, 0]), 1)}


def mean_bounds(tile):
    """(lo, hi) of the axis of means: the bounds of the question, else 0 to a fifth above the largest mean."""
    bounds = _of(tile, "bounds")
    if bounds:
        return bounds[0], bounds[1]
    return 0, max([_of(r, "mean") for r in _of(tile, "rows") if not _of(r, "few")] + [1]) * 1.2


def share_range(rows):
    """(low, top) of the shares for the colours of a map: the smallest share of a row with answers and the largest."""
    top = max([_of(r, "share") for r in rows] + [0])
    return min([_of(r, "share") for r in rows if _of(r, "count")] + [top]), top


def by_code(rows):
    return {_of(r, "code"): r for r in rows}


def narrow(segments):
    """The segments of a stacked bar too narrow for their number (under 9 %), which the row names beside it (V78)."""
    return [s for s in segments if _of(s, "count") and _of(s, "share") < 0.09]


def pair_top(rows):
    """The largest share of target and reached, for the bars of the comparison of quotas."""
    return max([_of(r, "target_share") for r in rows] + [_of(r, "done_share") for r in rows] + [0.0001])
