"""The list experiment (item counting technique; Miller, 1984): half of the participants count how many of J innocuous
statements apply to them, the other half how many of the same J and one sensitive statement. The share of the
sensitive trait is the difference of the means; its standard error and interval are Welch's (Welch, 1947), with
weights through Kish's effective n per half.

The test of a design effect follows Blair and Imai (2012, section 3.1): without one, every share
π(y, 1) = P(Y ≤ y | control) − P(Y ≤ y | treated) and π(y, 0) = P(Y ≤ y | treated) − P(Y ≤ y − 1 | control) is not
negative; each estimate is tested one-sided against 0 with the standard error of a difference of two independent
shares, and the smallest p is multiplied by the number of tests (Bonferroni). Ceiling and floor: the share of the
control half that names none or all J innocuous statements; those treated with the trait would give themselves
away there (Blair & Imai, 2012, section 2.3).

Only numbers: no Flask, no database (computing core, tests/layers_rest.json)."""
import math
from collections.abc import Sequence

from app.evidence import t_upper  # Student's t from the incomplete beta function, outside the import cycle

MILLER_1984 = ("Miller, J. D. (1984). A new survey technique for studying deviant behavior [Doctoral dissertation, "
               "The George Washington University].")
BLAIR_IMAI_2012 = ("Blair, G., & Imai, K. (2012). Statistical analysis of list experiments. Political Analysis, "
                   "20(1), 47–77. https://doi.org/10.1093/pan/mpr048")
GLYNN_2013 = ("Glynn, A. N. (2013). What can we learn with statistical truth serum? Design and analysis of the list "
              "experiment. Public Opinion Quarterly, 77(S1), 159–172. https://doi.org/10.1093/poq/nfs070")
WELCH_1947 = ("Welch, B. L. (1947). The generalization of 'Student's' problem when several different population "
              "variances are involved. Biometrika, 34(1–2), 28–35. https://doi.org/10.1093/biomet/34.1-2.28")
MIN_ITEMS, MAX_ITEMS = 3, 6
EDGE = 0.10  # share of the control half at 0 or at J above which the page warns of floor or ceiling (own limit)
ALPHA = 0.05


def _half(counts: Sequence[float], weights: Sequence[float] | None) -> tuple[float, float, float, int] | None:
    """(mean, variance of one answer, effective n, number of answers) of one half; None under two answers."""
    if weights is None:
        pairs = [(float(c), 1.0) for c in counts]
    else:
        pairs = [(float(c), float(w)) for c, w in zip(counts, weights, strict=True) if w and w > 0]
    total = sum(w for _c, w in pairs)
    if len(pairs) < 2 or total <= 0:
        return None
    mean = sum(c * w for c, w in pairs) / total
    n_eff = total * total / sum(w * w for _c, w in pairs)
    if n_eff <= 1:
        return None
    var = sum(w * (c - mean) ** 2 for c, w in pairs) / total * n_eff / (n_eff - 1)
    return mean, var, n_eff, len(pairs)


def t_quantile(p: float, df: float) -> float:
    """The quantile of Student's t for p > 0.5 (bisection on the upper tail)."""
    lo, hi = 0.0, 4.0
    while t_upper(hi, df) > 1 - p:
        lo, hi = hi, hi * 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_upper(mid, df) > 1 - p:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-12 * max(1.0, hi):
            break
    return (lo + hi) / 2


def estimate(treated: Sequence[float], control: Sequence[float], weights_treated: Sequence[float] | None = None,
             weights_control: Sequence[float] | None = None) -> dict[str, float | int | bool] | None:
    """The share of the sensitive trait: {"n_treated", "n_control", "mean_treated", "mean_control", "raw", "pi",
    "se", "df", "low", "high", "t", "p", "outside"}; None without two answers in each half."""
    a, b = _half(treated, weights_treated), _half(control, weights_control)
    if a is None or b is None:
        return None
    va, vb = a[1] / a[2], b[1] / b[2]
    se2 = va + vb
    raw = a[0] - b[0]
    if se2 <= 0:
        return {"n": a[3] + b[3], "n_treated": a[3], "n_control": b[3], "mean_treated": a[0], "mean_control": b[0], "raw": raw,
                "pi": min(1.0, max(0.0, raw)), "se": 0.0, "df": math.nan, "low": raw, "high": raw, "t": math.nan,
                "p": math.nan, "outside": raw < 0 or raw > 1}
    se = math.sqrt(se2)
    df = se2 * se2 / (va * va / (a[2] - 1) + vb * vb / (b[2] - 1))
    q = t_quantile(1 - ALPHA / 2, df)
    t = raw / se
    return {"n": a[3] + b[3], "n_treated": a[3], "n_control": b[3], "mean_treated": a[0], "mean_control": b[0], "raw": raw,
            "pi": min(1.0, max(0.0, raw)), "se": se, "df": df, "low": min(1.0, max(0.0, raw - q * se)),
            "high": min(1.0, max(0.0, raw + q * se)), "t": t, "p": 2 * t_upper(abs(t), df),
            "outside": raw < 0 or raw > 1}


def difference(a: dict[str, float | int | bool] | None, b: dict[str, float | int | bool] | None) -> dict[str, float] | None:
    """z test of the difference of two independent estimates (two groups, or the list against the direct half)."""
    if not a or not b:
        return None
    se = math.sqrt(float(a["se"]) ** 2 + float(b["se"]) ** 2)
    if se <= 0:
        return None
    diff = float(a["raw"]) - float(b["raw"])
    z = diff / se
    return {"diff": diff, "se": se, "z": z, "p": math.erfc(abs(z) / math.sqrt(2)), "low": diff - 1.959963984540054 * se,
            "high": diff + 1.959963984540054 * se}


def _cdf(counts: Sequence[int], y: int) -> float:
    return sum(1 for c in counts if c <= y) / len(counts)


def design_effect(treated: Sequence[int], control: Sequence[int], items: int) -> dict[str, float | int | bool] | None:
    """Blair and Imai's (2012) test of a design effect with Bonferroni's correction: {"p", "tests", "negative",
    "warn"}: the corrected smallest p, the number of shares tested, the number estimated below 0 and whether p is
    under ALPHA. None without answers in both halves."""
    if not treated or not control:
        return None
    n1, n0 = len(treated), len(control)
    smallest, tests, negative = 1.0, 0, 0
    for y in range(items + 1):
        f0, f1, f0_before = _cdf(control, y), _cdf(treated, y), _cdf(control, y - 1)
        for share, var in ((f0 - f1, f0 * (1 - f0) / n0 + f1 * (1 - f1) / n1),
                           (f1 - f0_before, f1 * (1 - f1) / n1 + f0_before * (1 - f0_before) / n0)):
            tests += 1
            negative += share < 0
            if var > 0:
                smallest = min(smallest, 0.5 * math.erfc(-share / math.sqrt(var) / math.sqrt(2)))  # Φ(share / se)
            elif share < 0:
                smallest = 0.0
    p = min(1.0, smallest * tests)
    return {"p": p, "tests": tests, "negative": negative, "warn": p < ALPHA}


def edges(control: Sequence[int], items: int) -> dict[str, float | bool] | None:
    """Floor and ceiling in the control half: {"floor", "ceiling", "warn_floor", "warn_ceiling"}."""
    if not control:
        return None
    floor = sum(1 for c in control if c == 0) / len(control)
    ceiling = sum(1 for c in control if c >= items) / len(control)
    return {"floor": floor, "ceiling": ceiling, "warn_floor": floor > EDGE, "warn_ceiling": ceiling > EDGE}


def list_n(pi: float, var_control: float, margin: float, z: float = 1.959963984540054) -> int | None:
    """Answers needed in all (two equal halves) for the share ± margin: each half needs z² (σ₀² + σ₁²) / margin²
    with σ₁² = σ₀² + π (1 − π), the variance of the treated half when the sensitive statement is independent of the
    count of the innocuous ones (Glynn, 2013)."""
    if not (0 <= pi <= 1 and var_control >= 0 and margin > 0):
        return None
    per_half = z * z * (2 * var_control + pi * (1 - pi)) / (margin * margin)
    return 2 * math.ceil(per_half - 1e-9)
