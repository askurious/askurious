"""Calibration of the estimated duration (app/duration.py) without page times of any participation (E4, Ralf
2026-12-14: "wie empfohlen"): the setting "Seitenzeiten" stays off, and nothing is kept about a person.

When a real participation sends a page forward for the first time, the time since the page was shown is set against
the page's estimate (duration.item_seconds of its elements plus duration.PAGE_SECONDS). The factor actual ÷
estimated goes into a class (STEP per class, at most LIMIT classes either way) and one is added to the row of the
survey, the kind of element that takes most of the page's estimated time and the coarse device (mobile, tablet,
desktop, from the User-Agent at that moment, not stored). The row has no participation, no moment and no time of its
own. Pages longer than MAX_SECONDS (a pause, a forgotten tab) do not count, nor test runs, dummy data, previews,
paper, live votes, interviews, diary studies and the pages of single choice tasks (their estimate covers all tasks of the element).

What a participation keeps while it runs: in Response.layout (the state of the run, not exported) under SHOWN the
position and moment of the page on screen, gone when the page is left, and under DONE the highest position counted,
so that "Back" and the same page again count once. Administration > Datenbank shows the factor per kind of element
(table()); the constants of duration.py change only by hand.
"""
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from flask import current_app

from app import duration_items as duration
from app.extensions import db

STEP = 1.25        # factor between two classes
LIMIT = 12         # classes either way: 1.25 ** 12 ≈ 14.6
MAX_SECONDS = 600  # a page that took longer is a pause, not a page time
SHOWN, DONE = "_dk", "_dm"
TASK_KEYS = ("task", "holdout", "warmup", "explain", "anchor")


def active(survey: Any, response: Any, paper: bool = False) -> bool:
    """Whether this participation's pages are counted: a real one, online, of a questionnaire."""
    return (not paper and getattr(response, "source", "") == "real" and not getattr(response, "is_preview", False)
            and getattr(survey, "live", None) is None and not getattr(survey, "interview", None)
            and getattr(survey, "sampling", None) is None  # a diary study keeps its pages offline, unchanged
            and not getattr(response, "channel", None))


def shown(response: Any, position: int, now: datetime) -> None:
    """The page at `position` is sent to the browser: its moment, unless the same page is on screen already (a reload)."""
    layout = response.layout or {}
    if (layout.get(SHOWN) or {}).get("pos") == position:
        return
    response.layout = {**layout, SHOWN: {"pos": position, "at": now.isoformat()}}


def bucket(actual: float, estimated: float) -> int:
    return max(-LIMIT, min(LIMIT, round(math.log(actual / estimated) / math.log(STEP))))


def page_estimate(page_items: Sequence[Any], lang: str) -> tuple[float, str] | None:
    """(seconds, kind of element with most of them) of a page, or None when it has no estimate."""
    parts: dict[str, float] = {}
    for item in page_items:
        try:
            seconds = duration.item_seconds(item, lang)
        except Exception:  # noqa: BLE001 - an element without an estimate: the page does not count
            return None
        parts[item.type] = parts.get(item.type, 0.0) + max(seconds, 0.0)
    total = sum(parts.values())
    if not parts or total <= 0:
        return None
    return total + duration.PAGE_SECONDS, max(parts, key=lambda t: parts[t])


def left(survey: Any, response: Any, position: int, page_items: Sequence[Any], spec: Mapping[str, Any], lang: str,
         now: datetime | None, forward: bool, device: str = "") -> None:
    """The page at `position` is sent: count it once if it went forward for the first time. Never raises: the count
    must not cost anyone a page. now: None for the present time."""
    now = now or datetime.now(UTC).replace(tzinfo=None)
    layout = response.layout or {}
    on_screen = layout.get(SHOWN) or {}
    if SHOWN in layout:
        layout = {k: v for k, v in layout.items() if k != SHOWN}
        response.layout = layout
    if not forward or on_screen.get("pos") != position or position <= layout.get(DONE, -1):
        return
    if any(k in spec for k in TASK_KEYS):
        return
    response.layout = {**layout, DONE: position}
    try:
        seconds = (now - datetime.fromisoformat(on_screen["at"])).total_seconds()
        if not 0 < seconds <= MAX_SECONDS:
            return
        found = page_estimate(page_items, lang)
        if found is None:
            return
        estimated, kind = found
        _add(survey.id, kind[:40], (device or "")[:10], bucket(seconds, estimated))
    except Exception as e:  # noqa: BLE001 - see the docstring
        current_app.logger.warning("Duration not counted: %s", type(e).__name__)


def _table() -> Any:
    """The table of app.models.DurationCount, by name: an import of app.models would pull this module into the
    runtime's import cycle (tests/platform/test_import_cycles.py)."""
    return db.metadata.tables["duration_count"]


def _add(survey_id: int, kind: str, device: str, cls: int) -> None:
    from contextlib import nullcontext

    from sqlalchemy.dialects import postgresql, sqlite

    t = _table()
    con = db.session.connection()
    # as researcher_activity.count: a savepoint on PostgreSQL, none on SQLite
    with nullcontext() if con.dialect.name == "sqlite" else con.begin_nested():
        insert = (postgresql if con.dialect.name == "postgresql" else sqlite).insert(t)
        con.execute(insert.values(survey_id=survey_id, item_type=kind, device=device, bucket=cls, n=1).on_conflict_do_update(
            index_elements=["survey_id", "item_type", "device", "bucket"], set_={"n": t.c.n + 1}))


def _quantile(classes: Mapping[int, int], p: float) -> float:
    """The factor at share p of the pages counted in these classes."""
    total, run = sum(classes.values()), 0
    for cls in sorted(classes):
        run += classes[cls]
        if run >= p * total:
            return STEP ** cls
    return STEP ** max(classes)


def table(min_n: int = 1) -> list[dict[str, Any]]:
    """Per kind of element and device, over all surveys: pages counted, surveys, median and quartiles of actual ÷
    estimated (class factors, so in steps of STEP), most pages first."""
    t = _table()
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for survey_id, kind, device, cls, n in db.session.execute(db.select(
            t.c.survey_id, t.c.item_type, t.c.device, t.c.bucket, t.c.n)):
        g = groups.setdefault((kind, device), {"type": kind, "device": device, "n": 0, "surveys": set(), "classes": {}})
        g["n"] += n
        g["surveys"].add(survey_id)
        g["classes"][cls] = g["classes"].get(cls, 0) + n
    out = []
    for g in groups.values():
        if g["n"] < min_n:
            continue
        out.append({"type": g["type"], "device": g["device"], "n": g["n"], "surveys": len(g["surveys"]),
                    "median": _quantile(g["classes"], 0.5), "q1": _quantile(g["classes"], 0.25),
                    "q3": _quantile(g["classes"], 0.75)})
    return sorted(out, key=lambda r: (-r["n"], r["type"], r["device"]))
