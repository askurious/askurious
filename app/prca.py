"""Penalty-reward contrast analysis (PRCA): which attributes lower overall satisfaction when rated poorly (penalty)
and which raise it when rated well (reward), from the ratings of one survey (Brandt, 1988; Matzler & Sauerwein, 2002).

Every attribute rating becomes two dummies: low (the lowest steps of its scale, penalty) and high (the highest steps,
reward); the middle steps are the reference. The overall satisfaction is regressed on all dummies at once (ordinary
least squares; with weights of the page weighted least squares). The coefficient of a low dummy says how much lower
the satisfaction is, other things equal, when the attribute is rated poorly instead of in the middle; that of a high
dummy how much higher it is when the attribute is rated well. Standard errors robust to unequal variances (HC1: the
sandwich of White, 1980, with n / (n − p)), 95 % intervals and p values from the t distribution with n − p degrees of
freedom.

Default steps (Festlegung von Askurious): with 3 or 4 steps the lowest and the highest step, with 5 to 7 steps the two
lowest and the two highest (bottom-2 and top-2), with 8 and more steps the three lowest and the three highest; at least
one step stays in the middle as the reference.

Classification (Festlegung von Askurious, two-sided at 5 %): basic factor when only the penalty is significant (and
negative), performance factor when both are, excitement factor when only the reward is significant (and positive),
otherwise unclear. A coefficient significant with the opposite sign also makes the attribute unclear. Reviews doubt
that PRCA classifies attributes reliably (Mikulić & Prebežac, 2011): the dummies of one attribute and of related
attributes are correlated, the thresholds change the result, and cross-sectional data show associations, not effects.

No Flask, no database: the rows of the export table come in, numbers and figure geometry go out."""
import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import numpy.typing as npt

from app import distributions

ALPHA = 0.05
MIN_CELL = 5  # a dummy with fewer people in it (or fewer outside it) is left out of the model
MIN_EXTRA = 10  # at least this many people more than coefficients
VIF_HIGH = 5.0  # a variance inflation factor above it is pointed out (rule of thumb)
CATEGORIES = ("basic", "performance", "excitement", "unclear")

Result = dict[str, Any]
Driver = Mapping[str, Any]  # {"code", "label", "lo", "k", "low", "high", "reverse"}


def default_steps(k: int) -> int:
    """How many steps at each end count as low and high on a scale with k steps (see above)."""
    if k <= 4:
        return 1
    return 2 if k <= 7 else 3


def steps(k: int, wanted: Any) -> int:
    """The steps at one end: `wanted` if it is a whole number that leaves a middle step, else the default."""
    most = (k - 1) // 2
    try:
        n = int(wanted)
    except (TypeError, ValueError):
        n = 0
    return n if 1 <= n <= most else min(default_steps(k), most)


def number(value: Any) -> float | None:
    """A stored answer as a finite number, else None."""
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        x = float(str(value).replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def rating(value: Any, lo: int, k: int, reverse: bool = False) -> int | None:
    """The step 0 … k − 1 of a rating on the scale lo … lo + k − 1 (reversed when the statement is), else None."""
    x = number(value)
    if x is None or x != int(x) or not lo <= x <= lo + k - 1:
        return None
    step = int(x) - lo
    return k - 1 - step if reverse else step


def dummies(value: Any, d: Driver) -> tuple[int, int] | None:
    """(low, high) of one rating of the driver d, None when it is missing."""
    k = int(d["k"])
    step = rating(value, int(d["lo"]), k, bool(d.get("reverse")))
    if step is None:
        return None
    low, high = steps(k, d.get("low")), steps(k, d.get("high"))
    return int(step < low), int(step >= k - high)


def fit(y: npt.NDArray[np.float64], X: npt.NDArray[np.float64],
        w: npt.NDArray[np.float64] | None = None) -> Result | None:
    """Least squares of y on X (X with its constant), weighted with w; HC1 standard errors. None when X is singular."""
    n, p = X.shape
    w = np.ones(n) if w is None else w * (n / w.sum())
    Xw = X * w[:, None]
    xtx = X.T @ Xw
    if np.linalg.matrix_rank(xtx) < p or n <= p:
        return None
    A = np.linalg.inv(xtx)
    beta = A @ (Xw.T @ y)
    e = y - X @ beta
    meat = (X * (w * e)[:, None]).T @ (X * (w * e)[:, None])
    cov = A @ meat @ A * (n / (n - p))
    mean = float((w * y).sum() / w.sum())
    total = float((w * (y - mean) ** 2).sum())
    r2 = 1 - float((w * e ** 2).sum()) / total if total > 0 else None
    return {"beta": beta, "se": np.sqrt(np.maximum(np.diag(cov), 0.0)), "df": n - p, "n": n, "r2": r2,
            "adj_r2": 1 - (1 - r2) * (n - 1) / (n - p) if r2 is not None else None}


def vif(X: npt.NDArray[np.float64]) -> list[float | None]:
    """Variance inflation factor of every column of X (without its constant): 1 / (1 − R²) from the others."""
    out: list[float | None] = []
    for j in range(X.shape[1]):
        others = np.column_stack([np.ones(X.shape[0]), np.delete(X, j, axis=1)])
        beta, *_ = np.linalg.lstsq(others, X[:, j], rcond=None)
        e = X[:, j] - others @ beta
        total = float(((X[:, j] - X[:, j].mean()) ** 2).sum())
        r2 = 1 - float((e ** 2).sum()) / total if total > 0 else 1.0
        out.append(1 / (1 - r2) if r2 < 1 - 1e-12 else None)
    return out


def coefficient(b: float, se: float, df: int) -> Result:
    """{"b", "se", "ci", "p", "sig"} of one coefficient."""
    q = distributions.t_quantile(1 - ALPHA / 2, df)
    p = distributions.t_sf2(b / se, df) if se > 0 else None
    return {"b": b, "se": se, "ci": (b - q * se, b + q * se), "p": p, "sig": p is not None and p < ALPHA}


def classify(penalty: Mapping[str, Any] | None, reward: Mapping[str, Any] | None) -> str:
    """basic, performance, excitement or unclear (see above)."""
    pen = bool(penalty and penalty["sig"])
    rew = bool(reward and reward["sig"])
    if (pen and penalty["b"] > 0) or (rew and reward["b"] < 0):  # type: ignore[index]
        return "unclear"
    if pen and rew:
        return "performance"
    if pen:
        return "basic"
    return "excitement" if rew else "unclear"


def _complete(rows: Sequence[Mapping[str, Any]], target: str, drivers: Sequence[Driver],
              weights: Sequence[float] | None) -> tuple[list[float], list[list[int]], list[float]]:
    """y, the dummies (low and high of every driver) and the weights of the rows with every answer."""
    ys: list[float] = []
    xs: list[list[int]] = []
    ws: list[float] = []
    for i, r in enumerate(rows):
        y = number(r.get(target))
        pairs = [dummies(r.get(d["code"]), d) for d in drivers]
        w = 1.0 if weights is None else float(weights[i] or 0.0)
        if y is None or w <= 0 or any(pair is None for pair in pairs):
            continue
        ys.append(y)
        xs.append([v for pair in pairs for v in pair])  # type: ignore[union-attr]
        ws.append(w)
    return ys, xs, ws


def analyse(rows: Sequence[Mapping[str, Any]], target: str, drivers: Sequence[Driver],
            weights: Sequence[float] | None = None) -> Result:
    """The PRCA of `target` on `drivers` over the rows of the export table (weights: one per row, or None).
    {"n", "r2", "adj_r2", "intercept", "attributes": [...], "max_vif", "error"}."""
    ys, xs, ws = _complete(rows, target, drivers, weights)
    n = len(ys)
    out: Result = {"n": n, "incomplete": len(rows) - n, "weighted": weights is not None, "attributes": [],
                   "error": None, "r2": None, "adj_r2": None, "intercept": None, "max_vif": None}
    if not drivers:
        out["error"] = "no_drivers"
        return out
    X = np.array(xs, dtype=float).reshape(n, 2 * len(drivers))
    counts = X.sum(axis=0) if n else np.zeros(2 * len(drivers))
    kept = [j for j in range(X.shape[1]) if MIN_CELL <= counts[j] <= n - MIN_CELL]
    if n < len(kept) + 1 + MIN_EXTRA or not kept:
        out["error"] = "too_few"
        return out
    found = fit(np.array(ys), np.column_stack([np.ones(n), X[:, kept]]), np.array(ws) if weights is not None else None)
    if found is None:
        out["error"] = "singular"
        return out
    factors = vif(X[:, kept]) if len(kept) > 1 else [1.0]
    coef = {j: coefficient(float(found["beta"][i + 1]), float(found["se"][i + 1]), found["df"]) | {"vif": factors[i]}
            for i, j in enumerate(kept)}
    for m, d in enumerate(drivers):
        pen, rew = coef.get(2 * m), coef.get(2 * m + 1)
        k = int(d["k"])
        out["attributes"].append({"number": m + 1, "code": d["code"], "label": d.get("label") or d["code"],
                                  "penalty": pen, "reward": rew, "category": classify(pen, rew),
                                  "n_low": int(counts[2 * m]), "n_high": int(counts[2 * m + 1]),
                                  "low": steps(k, d.get("low")), "high": steps(k, d.get("high")), "k": k})
    out.update(r2=found["r2"], adj_r2=found["adj_r2"], intercept=float(found["beta"][0]), df=found["df"],
               max_vif=max((v for v in factors if v is not None), default=None))
    out["vif_high"] = out["max_vif"] is not None and out["max_vif"] > VIF_HIGH
    out["chart"] = chart(out["attributes"])
    return out


# the figure: one row per attribute, the penalty to the left of zero, the reward to the right, with their intervals
WIDTH, LEFT, RIGHT, ROW, TOP = 640, 220, 24, 30, 26


def chart(attributes: Sequence[Mapping[str, Any]]) -> Result | None:
    """The geometry of the bar chart: per attribute the bar and interval of the penalty and of the reward on one axis."""
    ends = [abs(v) for a in attributes for c in (a["penalty"], a["reward"]) if c for v in (c["ci"][0], c["ci"][1], c["b"])]
    if not ends:
        return None
    top = _nice(max(ends))
    x0, x1 = LEFT, WIDTH - RIGHT

    def px(v: float) -> float:
        return round(x0 + (v + top) / (2 * top) * (x1 - x0), 1)

    rows = []
    for i, a in enumerate(attributes):
        y = TOP + i * ROW
        bars = []
        for key, part in (("penalty", a["penalty"]), ("reward", a["reward"])):
            if part:
                lo, hi = sorted((px(0), px(part["b"])))
                bars.append({"key": key, "x": lo, "w": round(hi - lo, 1), "ci0": px(part["ci"][0]),
                             "ci1": px(part["ci"][1]), "sig": part["sig"], "y": y + (2 if key == "penalty" else 12)})
        rows.append({"label": a["label"], "number": a["number"], "y": y + 11, "bars": bars})
    ticks = [round(top * t / 2, 6) for t in (-2, -1, 0, 1, 2)]
    return {"w": WIDTH, "h": TOP + len(attributes) * ROW + 30, "x0": x0, "x1": x1, "zero": px(0),
            "label_x": LEFT - 8, "rows": rows, "ticks": [(px(t), t) for t in ticks],
            "axis_y": TOP + len(attributes) * ROW + 4}


def _nice(v: float) -> float:
    """The next round bound above v (1, 2 or 5 times a power of ten)."""
    if v <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(v))
    for step in (1, 2, 5, 10):
        if v <= step * power:
            return float(step * power)
    return float(10 * power)
