"""Gabor-Granger beside Van Westendorp (concept E12.6, Ralf 2026-12-15): when a survey asks both about the same product,
the results of the Gabor-Granger element show both on one price axis.

The two measure different things. Gabor-Granger (app/gabor_granger_analysis.py) asks whether a person would buy at a
given price: a stated purchase intention, from which demand and revenue per price follow. Van Westendorp
(app/psm_analysis.py) asks which prices a person finds too cheap, cheap, expensive and too expensive: a perception of
price, from which the acceptable range PMC to PME and the points OPP and IPP follow. Side by side they answer one
question neither answers alone: does the price that brings the most revenue lie in the range people accept?

`compare` takes the kept results of both elements (results.gabor_granger_curves, results.psm_curves) and returns
what the page draws (results._price_pairs makes the charts of it): a shared axis from the lowest to the highest of the ladder's prices and the four price points,
the demand curve and the revenue index of Gabor-Granger on it with the range PMC to PME as a band and OPP and IPP
as lines, a table of the ladder with where each price stands against the range, and the verdict on the price of the
highest revenue (`verdict`: "inside", "below", "above"; None without that price or without PMC and PME). The two
elements are computed as they are anyway: Gabor-Granger with the weights of the page, Van Westendorp unweighted
(K13 of the statistics extensions). Nothing is estimated anew."""
from collections.abc import Mapping, Sequence
from typing import Any

Result = dict[str, Any]
POINTS = ("PMC", "OPP", "IPP", "PME")


def position(price: float, lo: float | None, hi: float | None) -> str | None:
    """Where a price stands against the acceptable range: "below" PMC, "inside" (the limits included), "above" PME."""
    if lo is None or hi is None:
        return None
    if price < lo:
        return "below"
    return "above" if price > hi else "inside"


def axis(prices: Sequence[float], points: Mapping[str, float | None]) -> tuple[float, float]:
    """The shared price axis: from the lowest to the highest of the ladder's prices and the four price points."""
    found = [float(p) for p in prices] + [float(v) for v in points.values() if v is not None]
    return min(found), max(found)


def compare(gg: Mapping[str, Any], psm: Mapping[str, Any] | None, same_unit: bool = True) -> Result:
    """What the section "Neben Van Westendorp" shows; see the module's text. `state` says what can be shown:
    "unit" (the two ask in different currencies or units), "psm_empty" (Van Westendorp has too few consistent
    answers for its curves), "gg_empty" (no Gabor-Granger answers yet) or "ok"."""
    points = {k: (psm or {}).get("points", {}).get(k) for k in POINTS}
    out: Result = {"state": "ok", "points": points, "verdict": None, "best": None, "rows": [],
                   "n_gg": gg.get("n", 0), "n_psm": (psm or {}).get("n", 0), "weighted": bool(gg.get("weighted"))}
    if not same_unit:
        out["state"] = "unit"
        return out
    if not psm or not psm.get("curves"):
        out["state"] = "psm_empty"
        return out
    if not gg.get("n"):
        out["state"] = "gg_empty"
        return out
    lo_ok, hi_ok = points["PMC"], points["PME"]
    usable = [r for r in gg["rows"] if r.get("share") is not None]
    out["rows"] = [{"price": r["price"], "share": r["share"], "revenue": r["revenue"],
                    "position": position(r["price"], lo_ok, hi_ok)} for r in gg["rows"]]
    best = gg.get("best_revenue")
    if best:
        out["best"] = {"price": best["price"], "share": best["share"]}
        out["verdict"] = position(best["price"], lo_ok, hi_ok)
    out["axis"] = axis([r["price"] for r in gg["rows"]], points)
    out["band"] = (lo_ok, hi_ok) if lo_ok is not None and hi_ok is not None and hi_ok >= lo_ok else None
    out["demand"] = ([r["price"] for r in usable], [r["share"] for r in usable])
    out["revenue"] = ([r["price"] for r in usable], [max(r["revenue"], 0.0) for r in usable])
    return out


def pick(choice: str | None, candidates: Sequence[str]) -> str | None:
    """The code of the Van Westendorp element a Gabor-Granger element is shown beside: the one chosen in its editor
    (config "psm_item"), else the first of the survey (the only one, mostly); "none" switches the section off. A chosen
    code that no longer exists falls back to the first."""
    if choice == "none" or not candidates:
        return None
    return choice if choice in candidates else candidates[0]
