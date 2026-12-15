"""How long a participant takes per element: reading time and answering time (the units of app/duration.py).

Kept apart from app/duration.py, whose estimate walks the flow: app/duration_count.py needs only this part while a
participant goes through the pages, and must not pull the flow into the runtime's imports (tests/platform/
test_import_cycles.py).
"""
import re
from typing import Any

READ_WPM = 200           # survey reading speed (words per minute)
# consent texts are skimmed: 600 instead of 300 since the calibration against real completion times (2026-12-14, E2),
# short surveys were done before the consent alone was estimated to be read
CONSENT_WPM = 600
PAGE_SECONDS = 2         # clicking "Weiter", page load
ANSWER_SECONDS = {       # typical answering time per unit (after reading)
    "single_choice": 2, "multiple_choice": 4, "likert": 2, "semantic": 2.5, "rating": 3,
    "text_short": 6, "text_long": 30, "image": 4, "consent": 5, "conjoint_task": 10, "maxdiff_task": 20,
    "paired_task": 4, "paired_strength": 6,  # one pair: a choice, or a step on the strength scale (Askurious estimate)
    "cva_task": 5,  # one offer (or pair) of the ratings-based conjoint, a point on the scale; the attributes add 0.5 s each
    "sample_compare": 3,
    # a number recalled from memory ("Wie viele Minuten haben Sie heute ...?"): remembering and adding up takes
    # longer than typing a short answer (pre-test 2026-10-23, Ralf: 12 s instead of 6 s)
    "number_recall": 12,
}
PHONE_FACTOR = 1.3  # entries of a diary study are answered on the phone: about a third slower (pre-test 2026-10-23)


def _words(value: Any) -> int:
    if isinstance(value, dict):
        return sum(_words(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return sum(_words(v) for v in value)
    return len(re.findall(r"\w+", str(value or "")))


def item_seconds(item: Any, lang: str) -> float:
    t, c = item.type, item.config or {}
    texts = item.t(lang) if item.block is not None else ((item.texts or {}).get(lang) or next(iter((item.texts or {}).values()), {}))
    read = _words({k: v for k, v in texts.items() if k not in ("validation_message", "alt")}) * 60 / READ_WPM
    if t == "consent":
        return _words(texts) * 60 / CONSENT_WPM + ANSWER_SECONDS["consent"]
    if t == "likert":
        return read + ANSWER_SECONDS["likert"] * len(c.get("statements", []))
    if t == "semantic":
        return read + ANSWER_SECONDS["semantic"] * len(c.get("pairs", []))
    if t == "postal_code":
        return read + ANSWER_SECONDS["text_short"]
    if t == "text_input":
        if c.get("validation") in ("integer", "decimal"):
            return read + ANSWER_SECONDS["number_recall"]
        long = c.get("multiline") and c.get("validation", "none") == "none"
        return read + ANSWER_SECONDS["text_long" if long else "text_short"]
    own = item.kind.seconds(item, read)
    if own is not None:
        return own
    if t == "image_mark":
        return read + 6 + 3 * min(c.get("max") or 3, 10)
    if t == "map_marker":  # finding the place on the map takes a while, then the follow-up questions
        per_marker = 10 + 5 * len(c.get("questions", []))
        return read + 10 + per_marker * max(c.get("min") or 1, min(c.get("max") or 3, 3))
    if t == "slider":
        return read + 3 * max(len(c.get("rows", [])), 1)
    if t == "psm":
        return read + 4 * 6 + (2 * ANSWER_SECONDS["single_choice"] if c.get("nms") else 0)  # four prices to type
    if t == "constant_sum":
        return read + 4 * max(len(c.get("options", [])), 1)
    if t == "position2d":  # choose, place, maybe correct
        return read + 5 * max(len(c.get("options", [])), 1)
    if t == "association":  # thinking of words takes longer than rating them
        return read + 10 * c.get("slots", 3)
    if t == "sample_compare":
        return read + ANSWER_SECONDS["sample_compare"] * max(len(c.get("sources", [])), 1)
    if t in ("info", "page_break"):
        return read
    return read + ANSWER_SECONDS.get(t, 3)
