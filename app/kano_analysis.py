"""Kano analysis of a Kano element (items/kano.py): categories per attribute, the modal category with Fong's test,
the satisfaction and dissatisfaction coefficients and the figures of the results page.

Every attribute is asked twice on the same five-point scale (1 = like, 2 = must-be, 3 = neutral, 4 = live with,
5 = dislike): once as present (functional) and once as absent (dysfunctional). The pair of answers gives one category
by the Kano evaluation table (Berger et al., 1993, figure 4; rows: functional, columns: dysfunctional):

              1  2  3  4  5
    1 like    Q  A  A  A  O
    2 must-be R  I  I  I  M
    3 neutral R  I  I  I  M
    4 live    R  I  I  I  M
    5 dislike R  R  R  R  Q

A attractive (Begeisterung), O one-dimensional (Leistung), M must-be (Basis), I indifferent (gleichgültig),
R reverse (ablehnend), Q questionable (fragwürdig).

Per attribute: the counts and shares of all six categories (Q and R shown and counted), the modal category (ties
broken by the order M > O > A > I that Berger et al., 1993, p. 11, suggest, then R, Q) and the category that counts:
the modal one only if it differs clearly from the second most frequent by Fong's test (Fong, 1996),
|a − b| ≥ 1.65 · √((a + b)(2n − a − b) / (2n)) with n all classified answers, else "mixed". Coefficients (Berger et
al., 1993, p. 18): Better = (A + O) / (A + O + M + I), Worse = −(O + M) / (A + O + M + I); R and Q are not in the
denominator. The scatter plot puts |Worse| on x and Better on y; its quadrants split at 0.5 (Festlegung von Askurious,
common practice): top left attractive, top right one-dimensional, bottom right must-be, bottom left indifferent.

No Flask, no database: the rows of the export table come in, numbers and figure geometry go out."""
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

CATEGORIES = ("A", "O", "M", "I", "R", "Q")
MIXED = "mixed"
# Berger et al. (1993, p. 11): with a tie take the category with the greatest impact, M > O > A > I
TIE_ORDER = ("M", "O", "A", "I", "R", "Q")
EVALUATION = ("QAAAO", "RIIIM", "RIIIM", "RIIIM", "RRRRQ")  # rows: functional 1 … 5, columns: dysfunctional 1 … 5
FONG_Z = 1.65  # Fong (1996): the critical value of the test
QUADRANT = 0.5  # where the scatter plot splits (Festlegung von Askurious, common practice)
POINTS = 5  # answers of the functional and the dysfunctional question
IMPORTANCE_POINTS = 9  # the self-stated importance, 1 = not at all … 9 = extremely important (Berger et al., 1993, p. 12)

Table = Sequence[Mapping[str, Any]]
Result = dict[str, Any]


def answer(value: Any, top: int = POINTS) -> int | None:
    """A stored answer 1 … top as a whole number, else None (also "", text, a number outside the scale)."""
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(number) or number != int(number) or not 1 <= number <= top:
        return None
    return int(number)


def category(functional: Any, dysfunctional: Any) -> str | None:
    """The Kano category of one pair of answers (evaluation table above), None when one of them is missing."""
    f, d = answer(functional), answer(dysfunctional)
    if f is None or d is None:
        return None
    return EVALUATION[f - 1][d - 1]


def counts(found: Iterable[str | None]) -> dict[str, int]:
    """{category: count} of all six categories; None (no pair) is not counted."""
    out = dict.fromkeys(CATEGORIES, 0)
    for c in found:
        if c in out:
            out[c] += 1
    return out


def coefficients(tally: Mapping[str, int]) -> tuple[float | None, float | None]:
    """(Better, Worse) after Berger et al. (1993): R and Q are left out of the denominator; None without A, O, M, I."""
    base = tally["A"] + tally["O"] + tally["M"] + tally["I"]
    if not base:
        return None, None
    return (tally["A"] + tally["O"]) / base, -(tally["O"] + tally["M"]) / base


def fong(a: int, b: int, n: int) -> tuple[float, float]:
    """(|a − b|, critical value) of Fong's test for the two most frequent categories with a and b answers out of n."""
    if n <= 0:
        return 0.0, 0.0
    return float(abs(a - b)), FONG_Z * math.sqrt((a + b) * (2 * n - a - b) / (2 * n))


def classify(tally: Mapping[str, int]) -> Result:
    """The modal category and the one that counts: {"n", "mode", "mode_tied", "second", "category", "diff",
    "critical"}; category is the modal one when Fong's test finds it clearly ahead of the second, else MIXED
    (None without answers)."""
    n = sum(tally.values())
    if not n:
        return {"n": 0, "mode": None, "mode_tied": False, "second": None, "category": None, "diff": None,
                "critical": None}
    ranked = sorted(CATEGORIES, key=lambda c: (-tally[c], TIE_ORDER.index(c)))
    top, second = ranked[0], ranked[1]
    diff, critical = fong(tally[top], tally[second], n)
    return {"n": n, "mode": top, "mode_tied": tally[top] == tally[second], "second": second if tally[second] else None,
            "category": top if diff >= critical and diff > 0 else MIXED, "diff": diff, "critical": critical}


def attribute(pairs: Iterable[tuple[Any, Any]], importance: Iterable[Any] = ()) -> Result:
    """Everything of one attribute from its pairs of answers (functional, dysfunctional) and the importance answers."""
    tally = counts(category(f, d) for f, d in pairs)
    found = classify(tally)
    n = found["n"]
    better, worse = coefficients(tally)
    weights = [w for w in (answer(v, IMPORTANCE_POINTS) for v in importance) if w is not None]
    return {**found, "counts": tally, "shares": {c: (tally[c] / n if n else 0.0) for c in CATEGORIES},
            "better": better, "worse": worse,
            "importance": sum(weights) / len(weights) if weights else None, "importance_n": len(weights)}


def analyse(table: Table, attributes: Sequence[tuple[str, str]], importance: bool = False) -> Result:
    """The analysis of all attributes of one element: attributes as [(column stem, label)], the columns
    <stem>_f, <stem>_d (and <stem>_w) of the export table. {"persons", "attributes", "bars", "chart"}."""
    rows: list[Result] = []
    for number, (stem, label) in enumerate(attributes, start=1):
        found = attribute(((r.get(f"{stem}_f"), r.get(f"{stem}_d")) for r in table),
                          (r.get(f"{stem}_w") for r in table) if importance else ())
        rows.append({"number": number, "code": stem, "label": label, **found})
    persons = sum(1 for r in table if any(category(r.get(f"{s}_f"), r.get(f"{s}_d")) for s, _ in attributes))
    return {"persons": persons, "attributes": rows, "importance": importance, "bars": bars(rows),
            "chart": chart(rows)}


def bars(rows: Sequence[Mapping[str, Any]]) -> list[list[dict[str, Any]]]:
    """Per attribute the segments of its stacked bar on a track of 100 units: [{cat, x, width, share, count}]."""
    out: list[list[dict[str, Any]]] = []
    for row in rows:
        x, parts = 0.0, []
        for c in CATEGORIES:
            share = row["shares"][c]
            if share:
                parts.append({"cat": c, "x": round(100 * x, 3), "width": round(100 * share, 3), "share": share,
                              "count": row["counts"][c]})
                x += share
        out.append(parts)
    return out


# the scatter plot: its size in SVG units and the room for the axes
WIDTH, HEIGHT, LEFT, RIGHT, TOP, BOTTOM = 520, 420, 56, 24, 20, 48


def _px(v: float) -> float:
    return round(LEFT + v * (WIDTH - LEFT - RIGHT), 1)


def _py(v: float) -> float:
    return round(HEIGHT - BOTTOM - v * (HEIGHT - TOP - BOTTOM), 1)


def chart(rows: Sequence[Mapping[str, Any]]) -> Result | None:
    """The geometry of the scatter plot |Worse| × Better, with ticks and the lines of the quadrants; None when no
    attribute has coefficients."""
    points = [{"number": r["number"], "code": r["code"], "label": r["label"], "better": r["better"],
               "worse": r["worse"], "x": _px(-r["worse"]), "y": _py(r["better"]), "category": r["category"]}
              for r in rows if r["better"] is not None]
    if not points:
        return None
    ticks = [round(t / 4, 2) for t in range(5)]
    return {"w": WIDTH, "h": HEIGHT, "x0": _px(0), "x1": _px(1), "y0": _py(0), "y1": _py(1),
            "mid_x": _px(QUADRANT), "mid_y": _py(QUADRANT), "points": points,
            "x_ticks": [(_px(t), t) for t in ticks], "y_ticks": [(_py(t), t) for t in ticks],
            "quadrants": [("A", _px(0.25), _py(0.97)), ("O", _px(0.75), _py(0.97)), ("I", _px(0.25), _py(0.03)),
                          ("M", _px(0.75), _py(0.03))]}
