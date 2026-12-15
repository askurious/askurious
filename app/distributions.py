"""Distributions without scipy, for every module that needs them: the continued fraction of Lentz, the regularized
incomplete beta function and Student's t from it (cdf, quantile, two-sided p). Moved here from app/scales.py and
app/intervals.py so that a module of the computing core can use them without importing those (import cycles,
tests/platform/test_import_cycles.py); scales._betainc, intervals.t_cdf, intervals.t_quantile and group_tests.t_sf2
stay as names."""
import math
from collections.abc import Callable

TINY = 1e-300


def fraction(part: Callable[[int], tuple[float, float]], steps: int, tol: float) -> float:
    """Value of the continued fraction 1 / (b(1) + a(2) / (b(2) + a(3) / (b(3) + ...))), part(n) = (a(n), b(n)), by
    the modified Lentz method (Lentz, 1976; Thompson & Barnett, 1986), until a step changes it by less than tol.
    The same helper as fraction() in static/samplesize.js (rights review 2026-10-09)."""
    value, num, den = TINY, TINY, 0.0
    for n in range(1, steps + 1):
        a_n, b_n = (1.0, part(1)[1]) if n == 1 else part(n)
        den = b_n + a_n * den
        den = 1.0 / (TINY if abs(den) < TINY else den)
        num = b_n + a_n / num
        if abs(num) < TINY:
            num = TINY
        step = num * den
        value *= step
        if abs(step - 1) < tol:
            break
    return value


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) by its continued fraction (Abramowitz & Stegun, 1964, 26.5.8),
    which converges fast below x = (a + 1) / (a + b + 2); above it I_x(a, b) = 1 - I_(1-x)(b, a).
    Mathematical definitions: https://dlmf.nist.gov/8.17.E22 (fraction), .E23 (coefficients), .E4 (symmetry).
    """
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x < (a + 1) / (a + b + 2):
        return _betafraction(a, b, x)
    return 1.0 - _betafraction(b, a, 1 - x)


def _betafraction(a: float, b: float, x: float) -> float:
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))

    # the partial numerators: d(2k) = k(b - k)x / ((a + 2k - 1)(a + 2k)), d(2k + 1) = -(a + k)(a + b + k)x / ((a + 2k)(a + 2k + 1))
    def coefficient(j: int) -> float:
        k = j // 2
        if j == 0:  # only b(1) of the first step is used
            return 0.0
        if j % 2:
            return -(a + k) * (a + b + k) * x / ((a + 2 * k) * (a + 2 * k + 1))
        return k * (b - k) * x / ((a + 2 * k - 1) * (a + 2 * k))

    return front / a * fraction(lambda n: (coefficient(n - 1), 1.0), 6001, 1e-15)


def bisect(cdf: Callable[[float], float], p: float, lo: float, hi: float) -> float:
    """x with cdf(x) = p for an increasing cdf, between lo and hi (hi is widened until it is above)."""
    while cdf(hi) < p:
        lo, hi = hi, hi * 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if cdf(mid) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-12 * max(1.0, hi):
            break
    return (lo + hi) / 2


def t_cdf(t: float, df: float) -> float:
    tail = 0.5 * betainc(df / 2, 0.5, df / (df + t * t))
    return 1 - tail if t >= 0 else tail


def t_quantile(p: float, df: float) -> float:
    """Quantile of Student's t for p > 0.5."""
    return bisect(lambda x: t_cdf(x, df), p, 0.0, 4.0)


def t_sf2(t: float, df: float) -> float | None:
    """Two-sided p of a t value with df (also fractional) degrees of freedom."""
    if df <= 0 or not math.isfinite(t):
        return None
    return betainc(df / 2, 0.5, df / (df + t * t))
