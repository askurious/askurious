"""Brand and price trade-off (items/brand_price.py): the sequence of rounds and its analysis, without Flask.

The researcher sets 2 to 10 brands (codes 1 … n in their order), each with a ladder of 3 to 10 rising prices (one
shared ladder or one per brand). The classic sequence:

  * every brand starts on its lowest step;
  * in every round the person chooses one of the brands still in the game, at its current price;
  * the chosen brand rises one step; a brand chosen on its top step leaves the game (there is no higher price);
  * the sequence ends when only one brand is left ("one"), when the round limit is reached ("limit"; default: the
    sum of the ladders' lengths, more rounds than there can be) or, where the element offers it, when the person
    chooses "keine davon" (code 0; "none").

A person's answer is the list of codes chosen, in order. `play` replays it from the ladders and keeps only the valid
prefix (a code not in the game ends the replay), so the browser, the page without JavaScript and the analysis read
the same rounds.

Analysis per element (analyse), each person once, weighted where the results page weighs:
  first choice        share of the persons choosing each brand (or none) in the first round, 95 % interval
                      (Wilson; weighted with the linearization, gabor_granger_analysis.share)
  choice per step     per brand and step: of the persons who saw the brand at that step, the share who chose it
                      there (it mixes preference and price: a brand nobody likes stays low at every price)
  price threshold     per brand, of the persons who chose it at least once: the step at which they turned to
                      another offer (the step after their last choice of it, where a round followed); a person who
                      chose it on its top step counts as "above the ladder", one whose sequence ended right after
                      choosing it is left out (we do not know); the weighted median of these steps
  switching           how often a choice of one brand was followed in the next round by another brand or by none
                      (from → to, counts of switches, weighted)

The method is known to overstate price sensitivity and willingness: prices only rise, the person learns the
pattern, and the round structure invites trading down (Jedidi & Jagpal, 2009; Breidert et al., 2006); a choice
experiment with brand-specific prices is usually the more accurate choice."""
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app import digits
from app import gabor_granger_analysis as gga

NONE = 0  # code of "keine davon"
MIN_BRANDS, MAX_BRANDS = 2, 10
MIN_STEPS, MAX_STEPS = 3, 10
ENDS = ("one", "limit", "none")
END_CODES = {"one": 1, "limit": 2, "none": 3}

Result = dict[str, Any]


def default_limit(ladders: Sequence[Sequence[float]]) -> int:
    """The most rounds there can be: every brand chosen on every one of its steps."""
    return sum(len(steps) for steps in ladders)


def limit_of(ladders: Sequence[Sequence[float]], limit: int | None) -> int:
    whole = default_limit(ladders)
    return min(limit, whole) if limit and limit > 0 else whole


def play(ladders: Sequence[Sequence[float]], choices: Iterable[int], limit: int | None = None,
         none_allowed: bool = False) -> Result:
    """The rounds of `choices` (brand codes 1 … n, 0 = none): {"rounds": [{"offers": [(code, step)], "choice"}],
    "steps": current step per brand (index 0 … n-1), "active": codes in the game, "end": None or one of ENDS,
    "last": highest step chosen per brand (None: never), "choices": the valid choices}."""
    n = len(ladders)
    most = limit_of(ladders, limit)
    steps = [0] * n
    active = list(range(1, n + 1))
    last: list[int | None] = [None] * n
    rounds: list[Result] = []
    end = "one" if len(active) <= 1 else None
    for code in choices:
        if end is not None:
            break
        if code == NONE and not none_allowed or code != NONE and code not in active:
            break
        rounds.append({"offers": [(b, steps[b - 1]) for b in active], "choice": code})
        if code == NONE:
            end = "none"
            break
        last[code - 1] = steps[code - 1]
        steps[code - 1] += 1
        if steps[code - 1] >= len(ladders[code - 1]):
            active.remove(code)
        if len(active) <= 1:
            end = "one"
        elif len(rounds) >= most:
            end = "limit"
    return {"rounds": rounds, "steps": steps, "active": active, "end": end, "last": last,
            "choices": [r["choice"] for r in rounds]}


def parse_sequence(raw: Any) -> list[int]:
    """"2,1,0" (or a list) as codes; anything else as an empty list."""
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    elif isinstance(raw, str):
        parts = [p for p in raw.replace(" ", "").split(",") if p]
    elif isinstance(raw, int) and not isinstance(raw, bool):
        parts = [str(raw)]
    else:
        return []
    out = []
    for p in parts:
        code = digits.whole(p, most=3)
        if code is None:
            break
        out.append(code)
    return out


def sequence_text(choices: Sequence[int]) -> str:
    return ",".join(str(c) for c in choices)


def cases(table: Iterable[Mapping[str, Any]], code: str, passes: Iterable[Any] = (),
          weights: Sequence[float] | None = None) -> list[Result]:
    """[{"choices": [...], "weight"}] of the rows with at least one choice, from the column <code>_folge."""
    suffixes = [f"_{n}" for n in passes] or [""]
    out = []
    for i, row in enumerate(table):
        w = 1.0 if weights is None else float(weights[i])
        if w <= 0:
            continue
        for suffix in suffixes:
            seq = parse_sequence(row.get(f"{code}_folge{suffix}"))
            if seq:
                out.append({"choices": seq, "weight": w})
    return out


def weighted_median(values: Sequence[tuple[float, float]]) -> float | None:
    """The median of (value, weight) pairs: the smallest value at which half the weight is reached (the mean of the
    two middle values where exactly half lies below, as the unweighted median of an even count)."""
    pairs = sorted((v, w) for v, w in values if w > 0)
    whole = sum(w for _, w in pairs)
    if not pairs or whole <= 0:
        return None
    acc = 0.0
    for i, (v, w) in enumerate(pairs):
        acc += w
        if math.isclose(acc, whole / 2) and i + 1 < len(pairs):
            return (v + pairs[i + 1][0]) / 2
        if acc > whole / 2:
            return v
    return pairs[-1][0]


def _first_choice(games: Sequence[tuple[Result, float]], n: int, none_allowed: bool, weighted: bool) -> list[Result]:
    codes = list(range(1, n + 1)) + ([NONE] if none_allowed else [])
    out = []
    for code in codes:
        values = [(1.0 if g["choices"][0] == code else 0.0, w) for g, w in games]
        out.append({"code": code, **gga.share(values, True, weighted)})
    return out


def _seen_and_chosen(game: Result, brand: int) -> tuple[set[int], set[int]]:
    seen = {step for r in game["rounds"] for b, step in r["offers"] if b == brand}
    chosen = {step for r in game["rounds"] for b, step in r["offers"] if b == brand and r["choice"] == brand}
    return seen, chosen


def _curve(games: Sequence[tuple[Result, float]], brand: int, prices: Sequence[float], weighted: bool) -> list[Result]:
    rows = []
    for k, price in enumerate(prices):
        values = []
        for g, w in games:
            seen, chosen = _seen_and_chosen(g, brand)
            if k in seen:
                values.append((1.0 if k in chosen else 0.0, w))
        row: Result = {"step": k, "price": price, "n": len(values), "share": None, "ci": None}
        if values:
            row.update(gga.share(values, True, weighted))
        rows.append(row)
    return rows


def switch_step(game: Result, brand: int, top: int) -> float | None:
    """The step at which the person turned away from `brand` (index; `top` = above the ladder), None: never chosen,
    or the sequence ended right after its last choice."""
    last = game["last"][brand - 1]
    if last is None:
        return None
    if last + 1 >= top:
        return float(top)
    picks = [i for i, r in enumerate(game["rounds"]) if r["choice"] == brand]
    return float(last + 1) if picks[-1] + 1 < len(game["rounds"]) else None


def _threshold(games: Sequence[tuple[Result, float]], brand: int, prices: Sequence[float]) -> Result:
    top = len(prices)
    values = [(s, w) for g, w in games if (s := switch_step(g, brand, top)) is not None]
    median = weighted_median(values)
    out: Result = {"n": len(values), "above": sum(1 for s, _ in values if s >= top), "step": median,
                   "price": None, "beyond": False}
    if median is None:
        return out
    if median >= top:
        out["beyond"] = True
    elif median.is_integer():
        out["price"] = prices[int(median)]
    else:  # between two steps (an even count): the mean of their prices
        lo = int(math.floor(median))
        out["price"] = (prices[lo] + prices[min(lo + 1, top - 1)]) / 2
    return out


def _switches(games: Sequence[tuple[Result, float]], n: int) -> Result:
    codes = list(range(1, n + 1)) + [NONE]
    counts = {a: dict.fromkeys(codes, 0.0) for a in range(1, n + 1)}
    for g, w in games:
        seq = g["choices"]
        for a, b in zip(seq, seq[1:], strict=False):
            if a != b and a != NONE:
                counts[a][b] += w
    rows = []
    for a in range(1, n + 1):
        whole = sum(counts[a].values())
        rows.append({"from": a, "total": whole,
                     "cells": [{"to": b, "count": counts[a][b], "share": counts[a][b] / whole if whole else None}
                               for b in codes if b != a]})
    return {"rows": rows, "codes": codes}


def analyse(found: Sequence[Result], ladders: Sequence[Sequence[float]], limit: int | None = None,
            none_allowed: bool = False, weighted: bool = False) -> Result:
    """First choice, choice per step, price thresholds and switching of the persons in `found` (see the module)."""
    n = len(ladders)
    games = [(g, float(case.get("weight", 1.0))) for case in found
             if (g := play(ladders, case["choices"], limit, none_allowed))["choices"]]
    out: Result = {"n": len(games), "weighted": weighted, "none_allowed": none_allowed, "first": [], "brands": [],
                   "switches": None, "ends": {}}
    if not games:
        return out
    out["first"] = _first_choice(games, n, none_allowed, weighted)
    for b in range(1, n + 1):
        out["brands"].append({"code": b, "curve": _curve(games, b, ladders[b - 1], weighted),
                              "threshold": _threshold(games, b, ladders[b - 1])})
    out["switches"] = _switches(games, n)
    whole = sum(w for _, w in games)
    out["ends"] = {e: sum(w for g, w in games if g["end"] == e) / whole for e in ENDS}
    out["ends"]["open"] = sum(w for g, w in games if g["end"] is None) / whole
    return out


# --- chart geometry (the template draws, results.brand_price_view fills the labels) ---------------------------

W, H = 640, 300
PAD = {"l": 44, "r": 120, "t": 16, "b": 36}  # room on the right for the brands' names


def curves_chart(series: Sequence[tuple[int, Sequence[float | None]]], steps: int) -> Result:
    """Polylines of the share per step (x: step 1 … steps, y: 0 … 1) for every brand: {"lines": [{"code", "points",
    "label_x", "label_y"}], "x_ticks": [(x, step number)], "y_ticks": [(y, value)], ...}."""
    iw, ih = W - PAD["l"] - PAD["r"], H - PAD["t"] - PAD["b"]

    def x(k: int) -> float:
        return PAD["l"] + (k / (steps - 1) if steps > 1 else 0.5) * iw

    def y(v: float) -> float:
        return PAD["t"] + ih - v * ih

    lines: list[dict[str, Any]] = []
    for code, values in series:
        pts = [(x(k), y(v)) for k, v in enumerate(values) if v is not None]
        if not pts:
            continue
        lines.append({"code": code, "points": " ".join(f"{a:.1f},{b:.1f}" for a, b in pts),
                      "label_x": pts[-1][0] + 6, "label_y": pts[-1][1] + 4})
    last = None
    for ln in sorted(lines, key=lambda ln: ln["label_y"]):  # names at the right ends, pushed apart
        if last is not None and ln["label_y"] < last + 13:
            ln["label_y"] = last + 13
        last = ln["label_y"]
    return {"w": W, "h": H, "pad": PAD, "lines": lines, "x_lo": PAD["l"], "x_hi": W - PAD["r"], "top_y": PAD["t"],
            "base_y": H - PAD["b"], "x_ticks": [(x(k), k + 1) for k in range(steps)],
            "y_ticks": [(y(v), v) for v in (0, 0.25, 0.5, 0.75, 1.0)]}
