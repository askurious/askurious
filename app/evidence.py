"""Bayes factors and equivalence tests beside the tests of the hypotheses (app/hypotheses.py).

Bayes factor BF10 of a t test with the JZS prior (Rouder, Speckman, Sun, Morey & Iverson, 2009): the effect size
δ under H1 follows a Cauchy distribution of scale r (default √2/2), written as a normal with variance g and an
inverse gamma (1/2, 1/2) on g; the integral over g is done numerically (eq. 1 of the paper, by Simpson's rule over log g). One
sample and paired: N = n, ν = n − 1; two groups: N = n1·n2 / (n1 + n2), ν = n1 + n2 − 2 (Student's t, equal
variances).

Bayes factor BF10 of Pearson's r (Ly, Verhagen & Wagenmakers, 2016): the exact sampling distribution of r under a
bivariate normal (Hotelling's form with the Gaussian hypergeometric function) against ρ = 0, integrated over a
stretched beta prior of width κ on ρ (κ = 1: uniform on −1 … 1, the default of the paper).

Equivalence test (two one-sided tests, TOST; Lakens, 2017): against the bounds ±Δ of the smallest effect size of
interest. Two groups as Welch's test with the bound in units of the average standard deviation (δ*, as
group_tests.welch_t reports it); a correlation by Fisher's z. Equivalence at α when both one-sided p are below α;
reported is the larger p with its statistic.

Written from the formulas of the papers with numpy; no code of other programs.
"""
import math

import numpy as np
import numpy.typing as npt

ROUDER_2009 = ("Rouder, J. N., Speckman, P. L., Sun, D., Morey, R. D., & Iverson, G. (2009). Bayesian t tests for "
               "accepting and rejecting the null hypothesis. Psychonomic Bulletin & Review, 16(2), 225–237. "
               "https://doi.org/10.3758/PBR.16.2.225")
LY_2016 = ("Ly, A., Verhagen, J., & Wagenmakers, E.-J. (2016). Harold Jeffreys’s default Bayes factor hypothesis tests: "
           "Explanation, extension, and application in psychology. Journal of Mathematical Psychology, 72, 19–32. "
           "https://doi.org/10.1016/j.jmp.2015.06.004")
LAKENS_2017 = ("Lakens, D. (2017). Equivalence tests: A practical primer for t tests, correlations, and meta-analyses. "
               "Social Psychological and Personality Science, 8(4), 355–362. https://doi.org/10.1177/1948550617697177")

CAUCHY_SCALE = math.sqrt(2) / 2  # "medium", the default of Rouder et al. (2009) as used today
STEPS = 40_000  # Simpson's rule over this many intervals: the peaks are wider than 50 steps in all cases of a survey
Array = npt.NDArray[np.float64]


def _log_simpson(log_f: Array, step: float) -> float:
    """log of the integral of exp(log_f) on an even grid by Simpson's rule, the peak scaled out (no overflow)."""
    peak = float(np.max(log_f))
    if not math.isfinite(peak):
        return -math.inf
    f = np.exp(log_f - peak)
    weights = np.ones(len(f))
    weights[1:-1:2], weights[2:-1:2] = 4.0, 2.0
    return peak + math.log(float(np.dot(weights, f)) * step / 3)


def jzs_log_bf10(t: float, n1: int, n2: int | None = None, r: float = CAUCHY_SCALE) -> float | None:
    """log BF10 of a t statistic: one sample or paired with n1 pairs (n2 None), two independent groups with n1, n2."""
    if n2 is None:
        if n1 < 2:
            return None
        big_n, nu = float(n1), float(n1 - 1)
    else:
        if n1 < 2 or n2 < 2:
            return None
        big_n, nu = n1 * n2 / (n1 + n2), float(n1 + n2 - 2)
    if not (math.isfinite(t) and r > 0):
        return None
    null = -(nu + 1) / 2 * math.log1p(t * t / nu)
    # over u = log g (dg = g du); below u = −12 the prior's exp(−1/(2g)) is below exp(−80 000), above u = 60 the
    # integrand falls like 1/g and is nothing beside its peak
    u = np.linspace(-12.0, 60.0, STEPS + 1)
    g = np.exp(u)
    a = 1 + big_n * g * r * r
    log_f = (-0.5 * np.log(a) - (nu + 1) / 2 * np.log1p(t * t / (a * nu))
             - 0.5 * math.log(2 * math.pi) - 1.5 * u - 1 / (2 * g) + u)
    return _log_simpson(log_f, float(u[1] - u[0])) - null


def jzs_bf10(t: float, n1: int, n2: int | None = None, r: float = CAUCHY_SCALE) -> float | None:
    log_bf = jzs_log_bf10(t, n1, n2, r)
    return None if log_bf is None else math.exp(min(log_bf, 700.0))


def _log_hyp2f1_half(c: float, z: Array) -> Array:
    """log 2F1(1/2, 1/2; c; z) for 0 <= z < 1 by its power series (c >= 2.5: it converges at least like z^k)."""
    total = np.ones_like(z)
    term = np.ones_like(z)
    for k in range(100_000):
        term = term * (k + 0.5) ** 2 / ((c + k) * (k + 1)) * z
        total = total + term
        if float(np.max(term / total)) < 1e-15:
            break
    return np.log(total)


def correlation_log_bf10(r: float, n: int, kappa: float = 1.0) -> float | None:
    """log BF10 of Pearson's r with n pairs against ρ = 0, stretched beta prior of width kappa (1: uniform), with the
    exact density of r of a bivariate normal (Hotelling, 1953): p(r | ρ) ∝ (1 − ρ²)^((n−1)/2) (1 − ρr)^(−(n−3/2))
    2F1(1/2, 1/2; n − 1/2; (1 + ρr)/2)."""
    if n < 3 or not math.isfinite(r) or abs(r) >= 1 or kappa <= 0:
        return None
    a = 1 / kappa
    c = n - 0.5
    # over u = atanh ρ: dρ = (1 − ρ²) du, log(1 − ρ²) = −2 log cosh u written without overflow
    u = np.linspace(-15.0, 15.0, STEPS + 1)
    rho = np.tanh(u)
    log_one = -2 * (np.abs(u) + np.log1p(np.exp(-2 * np.abs(u))) - math.log(2))
    z = (1 + rho * r) / 2
    log_ratio = ((n - 1) / 2 * log_one - (n - 1.5) * np.log1p(-rho * r)
                 + _log_hyp2f1_half(c, z) - float(_log_hyp2f1_half(c, np.array([0.5]))[0]))
    log_prior = (1 - 2 * a) * math.log(2) - (2 * math.lgamma(a) - math.lgamma(2 * a)) + (a - 1) * log_one
    return _log_simpson(log_ratio + log_prior + log_one, float(u[1] - u[0]))


def correlation_bf10(r: float, n: int, kappa: float = 1.0) -> float | None:
    log_bf = correlation_log_bf10(r, n, kappa)
    return None if log_bf is None else math.exp(min(log_bf, 700.0))


def _beta_fraction(a: float, b: float, x: float) -> float:
    """The continued fraction of the regularized incomplete beta function (Abramowitz & Stegun, 1964, 26.5.8),
    evaluated by the modified Lentz method."""
    tiny, c, d = 1e-300, 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    out = d
    for m in range(1, 400):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            out *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return out


def _betainc(a: float, b: float, x: float) -> float:
    """I_x(a, b), the regularized incomplete beta function. Kept here and not taken from app.group_tests, so that
    this module stays outside the import cycle of the statistics modules (tests/platform/test_import_cycles.py)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_fraction(a, b, x) / a
    return 1 - front * _beta_fraction(b, a, 1 - x) / b


def t_upper(t: float, df: float) -> float:
    """P(T > t) for Student's t with df degrees of freedom."""
    if not (math.isfinite(t) and df > 0):
        return math.nan
    two = _betainc(df / 2, 0.5, df / (df + t * t))
    return two / 2 if t >= 0 else 1 - two / 2


def student_t(x: list[float], y: list[float]) -> float | None:
    """Student's t of two groups with the pooled variance (what the JZS Bayes factor of two groups takes)."""
    a, b = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    pooled = ((n1 - 1) * a.var(ddof=1) + (n2 - 1) * b.var(ddof=1)) / (n1 + n2 - 2)
    if pooled <= 0:
        return None
    return float((a.mean() - b.mean()) / math.sqrt(pooled * (1 / n1 + 1 / n2)))


def tost_two_groups(x: list[float], y: list[float], bound: float) -> dict[str, float] | None:
    """TOST of two independent groups by Welch's test against ±bound·s, s = √((SD1² + SD2²) / 2) (the scale of δ*).
    {"t", "df", "p", "raw_bound"}: the statistic and p of the one-sided test with the larger p."""
    a, b = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2 or bound <= 0:
        return None
    v1, v2 = a.var(ddof=1), b.var(ddof=1)
    se2 = v1 / n1 + v2 / n2
    if se2 <= 0:
        return None
    se = math.sqrt(se2)
    df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    raw = bound * math.sqrt((v1 + v2) / 2)
    diff = float(a.mean() - b.mean())
    t_low, t_up = (diff + raw) / se, (diff - raw) / se
    p_low, p_up = t_upper(t_low, df), 1 - t_upper(t_up, df)
    t, p = (t_low, p_low) if p_low >= p_up else (t_up, p_up)
    return {"t": float(t), "df": float(df), "p": float(p), "raw_bound": float(raw)}


def tost_correlation(r: float, n: int, bound: float) -> dict[str, float] | None:
    """TOST of Pearson's r against ±bound by Fisher's z with standard error 1/√(n − 3). {"z", "p"}."""
    if n < 4 or not (0 < bound < 1) or abs(r) >= 1:
        return None
    z_r, z_b, se = math.atanh(r), math.atanh(bound), 1 / math.sqrt(n - 3)
    z_low, z_up = (z_r + z_b) / se, (z_r - z_b) / se
    p_low, p_up = 0.5 * math.erfc(z_low / math.sqrt(2)), 0.5 * math.erfc(-z_up / math.sqrt(2))
    z, p = (z_low, p_low) if p_low >= p_up else (z_up, p_up)
    return {"z": float(z), "p": float(p)}
