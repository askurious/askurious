"""Randomized response techniques: the estimators behind the element "Heikle Frage (Kreuzmodell)".

Crosswise model (Yu, Tian & Tang, 2008; Jann, Jerke & Krumpal, 2012): a person reads a sensitive statement A and an
innocuous statement B whose share p in the population is known, and says only whether "both or neither" or "exactly
one" applies. With λ the share of "both or neither", P(both or neither) = π p + (1 − π)(1 − p), so

    π = (λ + p − 1) / (2p − 1),   Var(π) = λ (1 − λ) / ((n − 1) (2p − 1)²)

(Yu et al., 2008, eq. 3 and 4, with the unbiased n − 1 of Jann et al., 2012). The estimate can fall outside [0, 1]
by chance; the interval is then clipped and the raw value named. With weights λ is the weighted share and n the
effective number after Kish (1965), as the shares of the results page are weighted (app/weights.py).

A zero-prevalence control statement in place of A estimates the share of false "both or neither" answers
(Höglinger & Diekmann, 2017): with no false hits its estimate is 0.

Only numbers: no Flask, no database (computing core, tests/layers_rest.json)."""
import math
from collections.abc import Sequence

from app.careless import chi2_sf  # whole degrees of freedom in closed form, outside the import cycle of group_tests

YU_2008 = ("Yu, J.-W., Tian, G.-L., & Tang, M.-L. (2008). Two new models for survey sampling with sensitive "
           "characteristic: Design and analysis. Metrika, 67(3), 251–263. https://doi.org/10.1007/s00184-007-0131-x")
JANN_2012 = ("Jann, B., Jerke, J., & Krumpal, I. (2012). Asking sensitive questions using the crosswise model: An "
             "experimental survey measuring plagiarism. Public Opinion Quarterly, 76(1), 32–49. "
             "https://doi.org/10.1093/poq/nfr036")
HOEGLINGER_2017 = ("Höglinger, M., & Diekmann, A. (2017). Uncovering a blind spot in sensitive question research: "
                   "False positives undermine the crosswise-model RRT. Political Analysis, 25(1), 131–137. "
                   "https://doi.org/10.1017/pan.2016.5")
KISH_1965 = "Kish, L. (1965). Survey sampling. Wiley."

Z95 = 1.959963984540054  # the 97.5 % point of the standard normal distribution
MIN_DISTANCE = 0.15  # |p − 0.5| below this: the estimate gets very imprecise (editor warning)
FEW = 30  # under this many answers the page says "Schätzung sehr unsicher"


def norm_sf2(z: float) -> float:
    """Two-sided p of a standard normal z."""
    return math.erfc(abs(z) / math.sqrt(2))


def _share(flags: Sequence[bool], weights: Sequence[float] | None) -> tuple[float, float, int] | None:
    """(share of True, the n for the variance, the number of answers): unweighted n, weighted Kish's n_eff."""
    if weights is None:
        n = len(flags)
        return (sum(1 for f in flags if f) / n, float(n), n) if n else None
    pairs = [(f, w) for f, w in zip(flags, weights, strict=True) if w and w > 0]
    total = sum(w for _f, w in pairs)
    if not pairs or total <= 0:
        return None
    n_eff = total * total / sum(w * w for _f, w in pairs)
    return sum(w for f, w in pairs if f) / total, n_eff, len(pairs)


def crosswise(same: Sequence[bool], p: float, weights: Sequence[float] | None = None) -> dict[str, float | int | bool] | None:
    """The share π of the sensitive trait from the answers ("both or neither" = True) and the known share p of the
    innocuous statement: {"n", "n_eff", "lam", "raw", "pi", "se", "low", "high", "outside"}; None without at least
    two answers or with p = 0.5 (no information)."""
    found = _share(same, weights)
    if found is None or abs(2 * p - 1) < 1e-12:
        return None
    lam, n_eff, n = found
    if n_eff <= 1:
        return None
    raw = (lam + p - 1) / (2 * p - 1)
    se = math.sqrt(lam * (1 - lam) / ((n_eff - 1) * (2 * p - 1) ** 2))
    return {"n": n, "n_eff": n_eff, "lam": lam, "raw": raw, "pi": min(1.0, max(0.0, raw)), "se": se,
            "low": min(1.0, max(0.0, raw - Z95 * se)), "high": min(1.0, max(0.0, raw + Z95 * se)),
            "outside": raw < 0 or raw > 1}


def direct(yes: Sequence[bool], weights: Sequence[float] | None = None) -> dict[str, float | int | bool] | None:
    """The share of "yes" asked directly, with the same form of standard error (q (1 − q) / (n − 1))."""
    found = _share(yes, weights)
    if found is None or found[1] <= 1:
        return None
    q, n_eff, n = found
    se = math.sqrt(q * (1 - q) / (n_eff - 1))
    return {"n": n, "n_eff": n_eff, "raw": q, "pi": q, "se": se, "low": max(0.0, q - Z95 * se),
            "high": min(1.0, q + Z95 * se), "outside": False}


def difference(a: dict[str, float | int | bool] | None, b: dict[str, float | int | bool] | None) -> dict[str, float] | None:
    """z test of the difference of two independent estimates (raw values and their standard errors):
    {"diff", "se", "z", "p", "low", "high"}."""
    if not a or not b:
        return None
    se = math.sqrt(float(a["se"]) ** 2 + float(b["se"]) ** 2)
    diff = float(a["raw"]) - float(b["raw"])
    if se <= 0:
        return None
    z = diff / se
    return {"diff": diff, "se": se, "z": z, "p": norm_sf2(z), "low": diff - Z95 * se, "high": diff + Z95 * se}


def crosswise_n(pi: float, p: float, margin: float, z: float = Z95) -> int | None:
    """Answers needed for a crosswise estimate of π ± margin (half the width of the normal interval) at the known
    share p: n − 1 = z² λ (1 − λ) / ((2p − 1)² margin²) with λ = π (2p − 1) + 1 − p."""
    if not (0 <= pi <= 1 and 0 < p < 1 and margin > 0) or abs(2 * p - 1) < 1e-12:
        return None
    lam = pi * (2 * p - 1) + 1 - p
    return math.ceil(z * z * lam * (1 - lam) / ((2 * p - 1) ** 2 * margin * margin) + 1 - 1e-9)


def crosswise_factor(pi: float, p: float) -> float | None:
    """How many times the answers of a direct question the crosswise model needs for the same precision:
    λ (1 − λ) / ((2p − 1)² π (1 − π))."""
    if not (0 < pi < 1 and 0 < p < 1) or abs(2 * p - 1) < 1e-12:
        return None
    lam = pi * (2 * p - 1) + 1 - p
    return lam * (1 - lam) / ((2 * p - 1) ** 2 * pi * (1 - pi))


def equal_shares(estimates: Sequence[dict[str, float | int | bool]]) -> dict[str, float] | None:
    """Wald test that several independent estimates share one value: χ² = Σ (π_g − π̄)² / V_g with π̄ the mean
    weighted by 1 / V_g, df = groups − 1: {"chi2", "df", "p"}."""
    found = [(float(e["raw"]), float(e["se"]) ** 2) for e in estimates if e and float(e["se"]) > 0]
    if len(found) < 2:
        return None
    weight = sum(1 / v for _x, v in found)
    mean = sum(x / v for x, v in found) / weight
    chi2 = sum((x - mean) ** 2 / v for x, v in found)
    return {"chi2": chi2, "df": float(len(found) - 1), "p": chi2_sf(chi2, len(found) - 1)}
