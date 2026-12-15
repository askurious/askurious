"""Gabor-Granger: the direct purchase question at fixed prices (items/gabor_granger.py), its sequence and analysis.

The prices of the ladder are sorted ascending, positions 0 … n-1 (columns `_p1` … `_pn`). Answers per price:

  scale  five-point purchase intention, codes 1 (definitely would not buy) … 5 (definitely would buy), turned into
         purchase probabilities with the weights of the Van Westendorp element's Newton-Miller-Smith questions
         (items/psm.py NMS_WEIGHTS: 0, 10, 30, 50, 70 %; Festlegung von Askurious, common practice weights)
  yesno  1 = would buy, 0 = would not buy (probability 1 or 0)

Sequence (the classic adaptive form, Gabor & Granger, 1966): a binary search over the ladder. The first price is the
middle one (position (n - 1) // 2, the lower of the two middles for an even n); after "buy" the search goes on above
it, after "not buy" below it, until no price is left between a bought and a refused one. "Buy" on the five-point
scale is the top-2 box (codes 4 and 5, "probably" or "definitely would buy"; Festlegung von Askurious); the weights
of the analysis still use all five answers. With n prices at most floor(log2 n) + 1 questions are asked. The browser
runs the same search (participant-gabor.js); the server replays it (`path`) and keeps only the answers on it.

Inferred answers (`infer`): whoever buys at a price would also buy at every lower one, and whoever refuses a price
would also refuse every higher one. An unasked price below a bought one takes the highest code bought above it (a lower
bound of the intention there); an unasked price above a refused one takes the lowest code refused below it (an upper
bound). A price with both (only possible in the list without JavaScript, where every answer is asked) or neither
stays empty. Asked and inferred answers stand in separate columns (`_p<i>`, `_p<i>_erschlossen`).

Analysis (`analyse`): per price the demand, the weighted mean purchase probability over the cases with an asked or
inferred answer there, with its 95 % interval (yes/no: Wilson, 1927; five-point: t interval of the mean; with
weights both with the linearization standard error, as weights.share_n and weights.mean_se do); the revenue index
price × demand and its maximum on the ladder (the lowest price where several tie); the arc elasticity between
neighbouring prices, (Δq / mean q) / (Δp / mean p); with unit costs the profit index (price − costs) × demand and its
maximum. Loop passes are separate cases, as in the Van Westendorp analysis. Direct purchase questions overestimate
the willingness to buy (stated, not real purchases): the levels are an upper bound, the shape of the curve counts."""
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app import digits, intervals

ANSWERS = ("scale", "yesno")
SCALE_CODES = (1, 2, 3, 4, 5)
YESNO_CODES = (0, 1)
TOP_BOX = 4  # five-point scale: codes from here on count as "buy" in the sequence (top-2 box)
MIN_PRICES, MAX_PRICES = 3, 10

Answer = Mapping[str, Any]  # {"1": code, ...}: ladder position (1-based, as text) -> code
Case = dict[str, Any]  # {"asked": {pos: code}, "inferred": {pos: code}}, positions 0-based
Result = dict[str, Any]


def codes(answer_kind: str) -> tuple[int, ...]:
    return YESNO_CODES if answer_kind == "yesno" else SCALE_CODES


def buys(code: int, answer_kind: str) -> bool:
    """Whether an answer counts as "buy" for the sequence: yes, or the top-2 box of the five-point scale."""
    return code == 1 if answer_kind == "yesno" else code >= TOP_BOX


def probability(code: int, answer_kind: str, weights: Sequence[float]) -> float:
    """Purchase probability (0 … 1) of an answer: yes/no as 1 or 0, the five-point scale by its weight in percent."""
    if answer_kind == "yesno":
        return 1.0 if code == 1 else 0.0
    return float(weights[code - 1]) / 100


def path(n: int, known: Mapping[int, bool]) -> tuple[list[int], bool]:
    """The positions the binary search asks, in order, given "buy" (True) or "not buy" (False) per position where
    known; it stops at the first position without an answer. (positions, complete): complete when the search has
    nothing left to ask."""
    lo, hi, out = 0, n - 1, []
    while lo <= hi:
        mid = (lo + hi) // 2
        out.append(mid)
        if mid not in known:
            return out, False
        if known[mid]:
            lo = mid + 1
        else:
            hi = mid - 1
    return out, True


def next_position(n: int, known: Mapping[int, bool]) -> int | None:
    """The position to ask next, or None when the search is done."""
    asked, complete = path(n, known)
    return None if complete else asked[-1]


def infer(n: int, asked: Mapping[int, int], answer_kind: str) -> dict[int, int]:
    """{position: code} for the unasked positions that follow from the asked ones (see the module's text)."""
    out = {}
    for j in range(n):
        if j in asked:
            continue
        above = [c for i, c in asked.items() if i > j and buys(c, answer_kind)]
        below = [c for i, c in asked.items() if i < j and not buys(c, answer_kind)]
        if above and not below:
            out[j] = max(above)
        elif below and not above:
            out[j] = min(below)
    return out


def positions(answer: Any, n: int, answer_kind: str) -> dict[int, int]:
    """{0-based position: code} of a stored answer, only valid positions and codes."""
    if not isinstance(answer, Mapping):
        return {}
    allowed = codes(answer_kind)
    out = {}
    for key, code in answer.items():
        pos = digits.whole(str(key), most=3)
        if pos is not None and 1 <= pos <= n and isinstance(code, int) and not isinstance(code, bool) \
                and code in allowed:
            out[pos - 1] = code
    return out


def _code(value: Any, allowed: tuple[int, ...]) -> int | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "."))
    except ValueError:
        return None
    code = int(number) if number.is_integer() else None
    return code if code in allowed else None


def cases(table: Iterable[Mapping[str, Any]], code: str, n: int, answer_kind: str, passes: Iterable[Any] = (),
          weights: Sequence[float | None] | None = None) -> list[Case]:
    """[{asked, inferred, weight}] from the export rows (columns <code>_p<i> and <code>_p<i>_erschlossen; a loop pass
    is a case of its own). Rows without any answer are left out, and so are rows with weight 0."""
    allowed = codes(answer_kind)
    out = []
    for row_number, row in enumerate(table):
        weight = 1.0 if weights is None else weights[row_number]
        if not weight:
            continue
        for suffix in ([f"_{p}" for p in passes] or [""]):
            asked = {i: c for i in range(n) if (c := _code(row.get(f"{code}_p{i + 1}{suffix}"), allowed)) is not None}
            inferred = {i: c for i in range(n)
                        if (c := _code(row.get(f"{code}_p{i + 1}_erschlossen{suffix}"), allowed)) is not None}
            if asked:
                out.append({"asked": asked, "inferred": inferred, "weight": float(weight)})
    return out


def _share(values: Sequence[tuple[float, float]], binary: bool, weighted: bool) -> Result:
    """Weighted mean of (value, weight) pairs with its 95 % interval."""
    n = len(values)
    whole = sum(w for _, w in values)
    mean = sum(x * w for x, w in values) / whole
    if not weighted:
        if binary:
            ci = intervals.wilson(sum(x for x, _ in values), n)
        else:
            sd = math.sqrt(sum((x - mean) ** 2 for x, _ in values) / (n - 1)) if n > 1 else None
            ci = intervals.mean_ci(mean, sd, n)
        return {"share": mean, "n": n, "n_eff": float(n), "ci": _clip(ci)}
    square = sum(w * w for _, w in values)
    n_eff = whole * whole / square
    var = n / (n - 1) * sum(w * w * (x - mean) ** 2 for x, w in values) / (whole * whole) if n > 1 else 0.0
    if binary:
        n_lin = mean * (1 - mean) / var if var > 0 and 0 < mean < 1 else n_eff
        ci = intervals.wilson(mean * n_lin, n_lin) if n_eff >= intervals.MIN_N else None
    else:
        sd = math.sqrt(sum(w * (x - mean) ** 2 for x, w in values) / whole)
        ci = intervals.mean_ci(mean, sd, int(n_eff), se=math.sqrt(var)) if n > 1 else None
    return {"share": mean, "n": n, "n_eff": n_eff, "ci": _clip(ci)}


def _clip(ci: tuple[float, float] | None) -> tuple[float, float] | None:
    return None if ci is None else (max(0.0, ci[0]), min(1.0, ci[1]))


def arc_elasticity(p0: float, q0: float, p1: float, q1: float) -> float | None:
    """Arc (midpoint) elasticity of demand between two prices; None where both demands are 0 or the prices equal."""
    if q0 + q1 <= 0 or p0 == p1 or p0 + p1 <= 0:
        return None
    return ((q1 - q0) / ((q0 + q1) / 2)) / ((p1 - p0) / ((p0 + p1) / 2))


def _best(prices: Sequence[float], values: Sequence[float]) -> Result | None:
    """The highest value on the ladder and its price (the lowest price where several tie); None if all are <= 0."""
    if not values or max(values) <= 1e-12:
        return None
    top = max(values)
    i = next(i for i, v in enumerate(values) if v >= top - 1e-12)
    return {"index": i, "price": prices[i], "value": values[i]}


def analyse(found: Sequence[Case], prices: Sequence[float], answer_kind: str, weights: Sequence[float],
            unit_cost: float | None = None, weighted: bool = False) -> Result:
    """Demand, revenue, elasticity and (with unit costs) profit per price of the ladder; see the module's text."""
    binary = answer_kind == "yesno"
    rows = []
    for i, price in enumerate(prices):
        values = []
        n_asked = n_inferred = 0
        for case in found:
            code = case["asked"].get(i)
            if code is not None:
                n_asked += 1
            else:
                code = case["inferred"].get(i)
                if code is None:
                    continue
                n_inferred += 1
            values.append((probability(code, answer_kind, weights), case.get("weight", 1.0)))
        row: Result = {"price": price, "asked": n_asked, "inferred": n_inferred, "share": None, "n": len(values),
                       "n_eff": 0.0, "ci": None}
        if values:
            row.update(_share(values, binary, weighted))
        row["revenue"] = price * row["share"] if row["share"] is not None else None
        row["profit"] = ((price - unit_cost) * row["share"]
                         if unit_cost is not None and row["share"] is not None else None)
        rows.append(row)
    for a, b in zip(rows, rows[1:], strict=False):
        a["elasticity"] = (arc_elasticity(a["price"], a["share"], b["price"], b["share"])
                           if a["share"] is not None and b["share"] is not None else None)
    if rows:
        rows[-1]["elasticity"] = None
    usable = [r for r in rows if r["share"] is not None]
    out: Result = {"n": len(found), "rows": rows, "weighted": weighted, "answer": answer_kind,
                   "unit_cost": unit_cost, "best_revenue": None, "best_profit": None}
    if usable:
        revenue = [r["revenue"] for r in usable]
        best = _best([r["price"] for r in usable], revenue)
        out["best_revenue"] = best and {**best, "share": usable[best["index"]]["share"]}
        if unit_cost is not None:
            profit = [r["profit"] for r in usable]
            best = _best([r["price"] for r in usable], profit)
            out["best_profit"] = best and {**best, "share": usable[best["index"]]["share"]}
    return out


def demand_series(result: Result) -> tuple[list[float], list[float]]:
    """(prices, demand) of the prices with a demand, for a chart."""
    rows = [r for r in result["rows"] if r["share"] is not None]
    return [r["price"] for r in rows], [r["share"] for r in rows]


def series_of(result: Result, key: str) -> tuple[list[float], list[float]]:
    rows = [r for r in result["rows"] if r.get(key) is not None]
    return [r["price"] for r in rows], [r[key] for r in rows]


def replay(n: int, given: Mapping[int, int], answer_kind: str) -> tuple[dict[int, int], bool]:
    """The answers on the search path of `given` (the rest dropped) and whether the search is complete."""
    known = {i: buys(c, answer_kind) for i, c in given.items()}
    asked, complete = path(n, known)
    return {i: given[i] for i in asked if i in given}, complete

