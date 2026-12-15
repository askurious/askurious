"""Missing values over a data pool: Little's (1988) test whether values are missing completely at random (MCAR).

The means and the covariance matrix of the variables are estimated by maximum likelihood under a multivariate normal
distribution with the EM algorithm (Dempster, Laird & Rubin, 1977; the steps as in Little & Rubin, 2019, ch. 11):
in the E step the missing values of a row are replaced by their conditional expectation given its observed values,
and their conditional covariance is added; the M step takes the means and the covariance (divisor n) of the
completed data. Little's statistic sums over the patterns of missingness j: n_j (ȳ_j − μ_j)ᵀ Σ_j⁻¹ (ȳ_j − μ_j), the
observed means of the rows of the pattern against the estimates for the variables they observed; under MCAR it is
approximately χ² with Σ p_j − p degrees of freedom (p_j the variables observed in pattern j). Rows without any value
are left out. No imputation is kept or exported: the estimates only serve the test.

Written from the formulas of the papers with numpy; no code of other programs.
"""
import math

import numpy as np
import numpy.typing as npt

from app.careless import chi2_sf  # own closed form, outside the import cycle of app.group_tests

LITTLE_1988 = ("Little, R. J. A. (1988). A test of missing completely at random for multivariate data with missing "
               "values. Journal of the American Statistical Association, 83(404), 1198–1202. "
               "https://doi.org/10.1080/01621459.1988.10478722")
DEMPSTER_1977 = ("Dempster, A. P., Laird, N. M., & Rubin, D. B. (1977). Maximum likelihood from incomplete data via the "
                 "EM algorithm. Journal of the Royal Statistical Society: Series B (Methodological), 39(1), 1–22. "
                 "https://doi.org/10.1111/j.2517-6161.1977.tb01600.x")
MAX_STEPS = 2000
TOLERANCE = 1e-10
Matrix = npt.NDArray[np.float64]


def em_normal(data: Matrix) -> tuple[Matrix, Matrix] | None:
    """(means, covariance) by maximum likelihood with the EM algorithm; data with NaN for missing values, rows
    without any value left out by the caller. None when a variable has fewer than two values or no variation."""
    n, p = data.shape
    seen = ~np.isnan(data)
    if (seen.sum(axis=0) < 2).any():
        return None
    mu = np.array([np.nanmean(data[:, j]) for j in range(p)])
    var = np.array([np.nanvar(data[:, j]) for j in range(p)])
    if (var <= 0).any():
        return None
    sigma = np.diag(var)
    groups = _patterns(seen)
    for _ in range(MAX_STEPS):
        total = np.zeros(p)
        cross = np.zeros((p, p))
        for mask, rows in groups:
            block = data[np.ix_(rows, np.arange(p))].copy()
            o, m = np.flatnonzero(mask), np.flatnonzero(~mask)
            extra = np.zeros((p, p))
            if m.size:
                inv = np.linalg.pinv(sigma[np.ix_(o, o)])
                gain = sigma[np.ix_(m, o)] @ inv
                block[:, m] = mu[m] + (block[:, o] - mu[o]) @ gain.T
                extra[np.ix_(m, m)] = (sigma[np.ix_(m, m)] - gain @ sigma[np.ix_(o, m)]) * len(rows)
            total += block.sum(axis=0)
            cross += block.T @ block + extra
        new_mu = total / n
        new_sigma = cross / n - np.outer(new_mu, new_mu)
        done = (np.max(np.abs(new_mu - mu)) < TOLERANCE * (1 + np.max(np.abs(mu)))
                and np.max(np.abs(new_sigma - sigma)) < TOLERANCE * (1 + np.max(np.abs(sigma))))
        mu, sigma = new_mu, new_sigma
        if done:
            break
    return mu, sigma


def _patterns(seen: npt.NDArray[np.bool_]) -> list[tuple[npt.NDArray[np.bool_], npt.NDArray[np.intp]]]:
    """[(mask of the observed variables, row numbers)] per pattern of missingness, in the order first met."""
    found: dict[bytes, tuple[npt.NDArray[np.bool_], list[int]]] = {}
    for i, row in enumerate(seen):
        found.setdefault(row.tobytes(), (row, []))[1].append(i)
    return [(mask, np.array(rows, dtype=np.intp)) for mask, rows in found.values()]


def little(rows: list[list[float | None]]) -> dict[str, float] | None:
    """{"chi2", "df", "p", "patterns", "n"} of Little's MCAR test over rows of values (None = missing); None when it
    cannot be computed (no row, fewer than two variables, no missing value, a variable without variation)."""
    if not rows or len(rows[0]) < 2:
        return None
    data = np.array([[math.nan if v is None else float(v) for v in row] for row in rows], dtype=float)
    data = data[~np.isnan(data).all(axis=1)]
    n, p = data.shape
    if n < 2 or not np.isnan(data).any():
        return None
    found = em_normal(data)
    if found is None:
        return None
    mu, sigma = found
    groups = _patterns(~np.isnan(data))
    statistic, df = 0.0, -p
    for mask, members in groups:
        o = np.flatnonzero(mask)
        if not o.size:
            continue
        diff = data[np.ix_(members, o)].mean(axis=0) - mu[o]
        statistic += len(members) * float(diff @ np.linalg.pinv(sigma[np.ix_(o, o)]) @ diff)
        df += o.size
    if df < 1:
        return None
    p_value = chi2_sf(statistic, df)
    return {"chi2": statistic, "df": float(df), "p": 1.0 if p_value is None else float(p_value),
            "patterns": float(len(groups)), "n": float(n)}
