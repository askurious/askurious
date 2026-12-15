"""Two indices of careless answering over the statements of the scales of a data pool (Meade & Craig, 2012), for the
quality assurance (app/quality.py): both need the whole pool, not only the participation itself.

Mahalanobis distance: D² of a person's answers to the statements from the means of the pool, with the inverse of
their covariance matrix (Moore-Penrose inverse where it is singular, df its rank). Under multivariate normality D² is
χ²-distributed with df = number of statements; conspicuous at p < .001 (Meade & Craig, 2012). Only persons who
answered every statement, and only from MIN_EXTRA more such persons than statements on (a covariance matrix of fewer
is too unstable).

Psychometric synonyms: the pairs of statements that correlate above SYNONYM_R across the pool (complete answers to
both); per person the correlation of the first and the second statement over these pairs. Only from MIN_PAIRS pairs
on. Near 0 or negative: answers that do not follow the content.

Written from the descriptions in the paper with numpy; no code of other programs.
"""
import math

import numpy as np
import numpy.typing as npt

MEADE_CRAIG = ("Meade, A. W., & Craig, S. B. (2012). Identifying careless responses in survey data. Psychological "
               "Methods, 17(3), 437–455. https://doi.org/10.1037/a0028085")
MAHAL_P = 0.001     # conspicuous below this p of the χ² distribution (Meade & Craig, 2012)
MIN_EXTRA = 10      # complete persons needed beyond the number of statements
SYNONYM_R = 0.60    # a pair of statements is a synonym above this correlation across the pool (Meade & Craig, 2012)
MIN_PAIRS = 5       # synonyms needed for a correlation per person
SYNONYM_LOW = 0.0   # conspicuous below: no positive relation over the synonyms (a cautious limit of Askurious)
Matrix = npt.NDArray[np.float64]


def mahalanobis(rows: list[list[float | None]]) -> tuple[list[tuple[float, float] | None], int, int] | None:
    """([(D², p) or None per row], df, complete persons) over rows of statement values (None = no answer); None when
    there are fewer complete persons than statements + MIN_EXTRA."""
    if not rows:
        return None
    k = len(rows[0])
    complete = [i for i, row in enumerate(rows) if all(v is not None for v in row)]
    if k < 2 or len(complete) < k + MIN_EXTRA:
        return None
    data: Matrix = np.array([[float(v) for v in rows[i] if v is not None] for i in complete], dtype=np.float64)
    centred = data - data.mean(axis=0)
    cov = np.cov(data, rowvar=False)
    inverse = np.linalg.pinv(cov, hermitian=True)
    df = int(np.linalg.matrix_rank(cov, hermitian=True))
    if df < 1:
        return None
    d2 = np.einsum("ij,jk,ik->i", centred, inverse, centred)
    out: list[tuple[float, float] | None] = [None] * len(rows)
    for i, value in zip(complete, d2, strict=True):
        p = chi2_sf(float(value), df)
        out[i] = (float(value), 1.0 if p is None else float(p))
    return out, df, len(complete)


def _r(x: Matrix, y: Matrix) -> float | None:
    if len(x) < 2:
        return None
    sx, sy = float(np.std(x)), float(np.std(y))
    if sx == 0 or sy == 0:
        return None
    return float(np.mean((x - x.mean()) * (y - y.mean())) / (sx * sy))


def synonym_pairs(rows: list[list[float | None]], least: float = SYNONYM_R) -> list[tuple[int, int, float]]:
    """[(a, b, r)] of the statement pairs a < b that correlate above `least` over the persons who answered both."""
    if not rows:
        return []
    k = len(rows[0])
    data = np.array([[math.nan if v is None else float(v) for v in row] for row in rows], dtype=float)
    out = []
    for a in range(k):
        for b in range(a + 1, k):
            both = ~np.isnan(data[:, a]) & ~np.isnan(data[:, b])
            r = _r(data[both, a], data[both, b])
            if r is not None and r > least:
                out.append((a, b, r))
    return out


def synonyms(rows: list[list[float | None]]) -> tuple[list[float | None], int] | None:
    """([correlation over the synonyms or None per row], number of synonyms); None below MIN_PAIRS synonyms. A person
    needs MIN_PAIRS synonyms answered and variation on both sides."""
    pairs = synonym_pairs(rows)
    if len(pairs) < MIN_PAIRS:
        return None
    out: list[float | None] = []
    for row in rows:
        given = [(row[a], row[b]) for a, b, _r_ in pairs if row[a] is not None and row[b] is not None]
        if len(given) < MIN_PAIRS:
            out.append(None)
            continue
        x = np.array([float(v) for v, _ in given])  # type: ignore[arg-type]
        y = np.array([float(w) for _, w in given])  # type: ignore[arg-type]
        r = _r(x, y)
        out.append(None if r is None else round(r, 3))
    return out, len(pairs)


def chi2_sf(x: float, df: int) -> float:
    """P(χ² > x) for whole degrees of freedom in closed form (Abramowitz & Stegun, 1964, 26.4.4 and 26.4.5), the
    terms in logarithms so that many statements and large distances do not overflow. Own code: app.group_tests sits
    in a large import cycle that this module must not join."""
    if x <= 0:
        return 1.0
    half = x / 2
    log_half = math.log(half)
    if df % 2 == 0:
        total = sum(math.exp(i * log_half - math.lgamma(i + 1) - half) for i in range(df // 2))
    else:
        total = math.erfc(math.sqrt(half)) + sum(math.exp((i - 0.5) * log_half - math.lgamma(i + 0.5) - half)
                                                 for i in range(1, (df + 1) // 2))
    return min(1.0, total)


def chi2_critical(df: int, p: float) -> float:
    """The value of the χ² distribution with df degrees of freedom above which p of it lies (bisection)."""
    lo, hi = 0.0, float(df) + 10.0
    while (chi2_sf(hi, df) or 0.0) > p:
        lo, hi = hi, hi * 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if (chi2_sf(mid, df) or 0.0) > p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
