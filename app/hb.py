"""Hierarchical Bayes multinomial logit (HB-MNL), numpy only.

Works on the same data as the pooled logit in app/choice_model.py: every observed choice is a
choice_model.ChoiceSet (alternatives x parameters, index of the chosen one), here grouped by person.
Model: beta_n ~ MVN(mu, Sigma) for every person n, choices given beta_n a conditional logit.
Priors: mu ~ N(0, MU_PRIOR_SD^2 * prior_cov), far wider than any utility the data can show, so it leaves
estimates alone and only matters where the data set no limit (a level or statement everyone always or never
chose: with a flat prior the posterior has no finite mass there and the chain drifts for as long as it runs);
Sigma ~ inverse Wishart with df = k + 5 and a scale chosen so that the prior mean of Sigma is `prior_cov`
(default I). The prior on Sigma counts like four persons whose utilities vary with variance 1: it barely
moves the individual utilities, but for weakly identified parameters and small samples it pulls the
reported spread between persons towards 1 (Festlegung von Askurious: a proper prior that keeps
Sigma stable with few persons; not a weak prior in that respect).

Optional hierarchical prior on Sigma (prior="hw"; Huang & Wand, 2013): instead of the fixed scale the scale has its own
level, Sigma | a ~ IW(nu + k - 1, 2 nu blockdiag(P_g / a_g)) with a_g ~ IG(1/2, 1/A^2) (inverse gamma, shape and rate),
nu = HW_NU = 2, A = HW_SCALE = 2.5. With every parameter its own group this is the prior of Huang & Wand: correlations
uniform on (-1, 1), standard deviations half-t with nu degrees of freedom and scale A, each with its own a_j, so the data
decide the spread per parameter and a small spread is not raised towards a fixed value. Generalised to blocks
(Festlegung von Askurious): the k parameters fall into groups g (`prior_groups`), each with the block P_g of `prior_cov`
and one a_g, so the levels of an effects-coded attribute keep one common spread and stay symmetric (P_g = I - 11'/L
for L levels); for m_g = 1 and P_g = 1 the steps below are those of Huang & Wand. Gibbs steps:
  a_g   | Sigma           ~ IG(1/2 + m_g (nu + k - 1) / 2, nu trace(P_g (Sigma^-1)_gg) + 1 / A^2)
  Sigma | a, betas, mu    ~ IW(nu + k - 1 + N, 2 nu blockdiag(P_g / a_g) + sum (beta_n - mu)(beta_n - mu)')
The first HW_WARM share of the burn-in runs with the fixed prior instead (Sigma ~ IW(k + 5 + N, 4 prior_cov + D'D), the
joint scaling with that scale and df), a | Sigma is not drawn there: the chain starts with all betas at mu (D = 0), and
with the hierarchical scale from the start Sigma | D = 0 falls to about S0 / N, which gives a large a, an even smaller
S0 and so on; Sigma collapsed to 1e-3 to 1e-6 within the first iterations, before the betas could spread, and the
chain did not leave it (seen on real ACBC data with k = 19 and 252 persons: different starts, different results).
The warm-up is discarded with the rest of the burn-in, so the kept draws are those of the hierarchical prior
(Festlegung von Askurious, 2026-11-24).
The warm-up only delayed the collapse: after it a_g ran up for single groups (the constant first; 63, 490, 1e4), S0 went
towards 0 and that variance fell to 1e-4 and stayed there; with 5000 + 20 000 iterations almost every parameter
collapsed (simulated data, true variances 0.6 and 0.8; the fixed prior stable). So a_g is bounded above,
a_g <= HW_A_MAX = 4: the prior of a_g is IG(1/2, 1/A^2) truncated to (0, HW_A_MAX] (Festlegung von Askurious,
2026-11-24: it rules out degenerate scales). The scale of the prior then stays at least a quarter of that of the fixed
prior (2 nu P_g / a_g >= P_g instead of 4 P_g). The Gibbs step stays exact: a_g | Sigma is the inverse gamma above
truncated to a_g <= HW_A_MAX, drawn as rate / x with x ~ Gamma(shape, 1) truncated to x >= rate / HW_A_MAX
(_gamma_above). Below the bound the steps are those of Huang & Wand. The price: a small spread now stays small only in
part. On the simulated CBC data of tests/analysis/test_hb_prior.py (true variance 0.0067) the hierarchical prior gives
0.15 to 0.17 with the bound, 0.03 to 0.05 without it, the fixed prior 0.215 (Festlegung von Askurious, 2026-11-24:
stability first).
The default (prior="iw") is the fixed prior above, unchanged and with the same random numbers.

Optional wide prior on Sigma (prior="wide"): the same inverse Wishart with df = k + 5, but the scale df x prior_cov
instead of (df - k - 1) x prior_cov, the convention "scale = degrees of freedom x unit variance" of Rossi, Allenby &
McCulloch (2005). Its prior mean of Sigma is df / (df - k - 1) = (k + 5) / 4 times prior_cov (3.5 times for k = 9): it
allows larger differences between persons and shrinks the individual values less towards the mean; with few tasks per
person it tends to overfit (Hein, Kurz & Steiner, 2019). Only the scale changes; the prior of mu, the start values, the
proposals and the joint scaling (with this scale) stay as with the default.

Sampler (Allenby & Rossi; Train 2009, ch. 12), one iteration:
  mu    | betas, Sigma    ~ N(V N Sigma^-1 mean of the betas, V), V = (prior^-1 + N Sigma^-1)^-1   (Gibbs)
  Sigma | betas, mu       ~ IW(df + N, scale + sum (beta_n - mu)(beta_n - mu)')    (Gibbs)
  beta_n | mu, Sigma, data: one Metropolis step per person, all persons at once (vectorised). The proposal is a
  preconditioned Langevin step (MALA; Roberts & Rosenthal, 1998): beta_n + eps_n^2 / 2 * C_n g_n + eps_n * C_n^1/2 z
  with g_n the gradient of the person's log posterior and C_n = (H_n + Sigma^-1)^-1, H_n the person's logit
  information (the proposal shape of Rossi et al., 2005, ch. 5). Every person has an own step size eps_n,
  adapted during burn-in towards TARGET acceptance (the optimum of Roberts & Rosenthal for MALA; 0.23 to 0.3
  for a random walk, Roberts, Gelman & Gilks, 1997); step sizes and C_n are fixed after burn-in so the kept
  draws come from a valid chain. Adaptation: every ADAPT_EVERY iterations from the acceptance of that window
  until the last SETTLE share of the burn-in; there C_n stays fixed and log eps_n moves after every iteration by
  1 / sqrt(t + SETTLE_OFFSET) times (acceptance probability - TARGET), a Robbins-Monro step with decreasing gain
  (Andrieu & Thoms, 2008), and the step size kept is exp of the mean of log eps_n over that phase (Festlegung von
  Askurious: the mean of the iterates is steadier than the last one, Polyak & Juditsky, 1992). Before (audit 2026-10-05, H-5) the last window of 50 tries fixed it: the
  acceptance per person after burn-in spread from 0.05 to 0.84. The same for the shift and the scaling.
  shift: mu and all betas moved together by one proposed translation (a group move in the sense of Liu & Sabatti,
  2000), proposed as a Langevin step too, its metric the summed information of all persons, its step size adapted
  towards TARGET. The deviations beta_n - mu stay, so only the likelihood and the prior of mu decide. The Gibbs
  steps alone move mu slowly where the data say little per person (e.g. the constant of "none"): each person's
  beta waits for mu and mu for the betas.
  scale: the deviations beta_n - mu and Sigma stretched together per parameter (beta_n - mu -> c (beta_n - mu),
  Sigma -> c Sigma c; a random-walk Metropolis step on log c, the same kind of group move): the spread of the betas
  and Sigma also wait for each other in the Gibbs steps. Its step size is adapted towards SCALE_TARGET.
The random walk with one common step size used before (FORMAT 3/4 results) reached an ESS of 15 to 250 of
1000 kept draws on healthy simulated data, even 8 times longer never 400 (audit 2026-10-05, W-2). On the same data
this sampler reaches 170 to 440 at the default length and passes the rule of app/hb_convergence.py at twice the
default length (ESS 670 to 920 over mu, the log-likelihood and the shown means). It evaluates the likelihood three
times per iteration instead of once; with the shorter default burn-in (5000 instead of 10 000, maxdiff_hb.settings)
a run of the default length took about twice as long as before. The default then (10 000 iterations) passed the
rule in 0 of 8 runs on healthy CBC data (N = 200; audit 2026-10-05, H-2): since then 20 000 iterations, and with the
settled step sizes (H-5) the rule passed there in 8 of 8 runs (ESS min. 740 to 950 of 2000 kept draws).
Starts from the pooled logit (all persons equal). After `burn` iterations every `thin`-th of the next
`draws` iterations is kept. Reported: posterior mean betas per person, mean of mu and of the diagonal of
Sigma (and of spread(Sigma)), acceptance rate, RLH per person (root likelihood: geometric mean of the choice probabilities at the
posterior mean betas) and a convergence check (Geweke-type z of the log-likelihood and of mu, first vs
second half of the kept draws, standard errors from batch means; Geweke, 1992, with batch means instead of
spectral densities; limits in geweke_limits: t-corrected for the log-likelihood, which only gives a hint, Bonferroni
for the means). The traces of mu and of the log-likelihood are returned for the split-R-hat and ESS of
app/hb_convergence.py, and `keep` of the kept draws of all betas, evenly spaced, for predictions that average
over the posterior (app/choice_predict.py). Since 2026-11-23 also the trace of the diagonal of Sigma (part of the
convergence rule) and the classic split-R-hat of every person's betas from running sums over the two halves of the
kept draws (person_rhat; only a hint, no draws of all persons stored). The seed makes a run reproducible.

Optional parameters common to all persons (`fixed`, 2026-11-24): some columns of the design, e.g. the interaction of
two attributes (app/conjoint_interactions.py), get one value gamma for everyone instead of one per person; they are
no part of mu and Sigma. A model with fixed and random coefficients (Train, 2009, ch. 12.7; Rossi et al., 2005,
ch. 5). Prior gamma ~ N(0, MU_PRIOR_SD^2 * fixed_prior), as the prior of mu (fixed_prior: the prior covariance of
their coding, default I). Each iteration one random-walk Metropolis step on gamma with the joint log-likelihood of all
persons (Train, 2009, ch. 12.7), its proposal shaped by the inverse of the summed logit information of these columns
(recomputed with the proposal shapes of the betas) and its step size adapted like the joint scaling towards
SCALE_TARGET. Their kept draws are returned with mean and 95 % interval and enter the Geweke-type check like mu.
Without `fixed` nothing changes: the same steps, the same random numbers, the same settings.

Used for MaxDiff (app/maxdiff_hb.py), CBC and ACBC (app/conjoint_hb.py) and the paired comparison
(app/paired_hb.py); the ratings-based conjoint has its own Gibbs sampler (app/cva_hb.py) with the same checks.
"""
import math
import time
from collections.abc import Callable, Sequence
from typing import Any, cast, overload

import numpy as np
import numpy.typing as npt

from app.choice_model import TRAIN, ChoiceSet

Array = npt.NDArray[np.float64]
Index = npt.NDArray[np.int_]
Blocks = list[tuple[Index, Array]]  # (indices of a group, its block of prior_cov), hw_blocks

GEWEKE_ALPHA = 0.05  # level of the Geweke-type comparison of the halves (limits in geweke_limits)
MU_PRIOR_SD = 5.0   # prior sd of the population means, in units of prior_cov (logit scale)
MIN_PERSONS = 10    # fewer persons say nothing about a distribution of utilities across persons
BATCHES = 10        # batch means per half for the standard error of the half means
TARGET = 0.57       # acceptance the step sizes per person are adapted to (MALA, Roberts & Rosenthal, 1998)
SCALE_TARGET = 0.3  # acceptance of the joint scaling (a random walk: 0.23 to 0.3, Roberts et al., 1997)
ACCEPT_OK = (0.35, 0.85)  # outside: the page warns that the chain mixes badly (Festlegung von Askurious)
ADAPT_EVERY = 50    # burn-in iterations per adaptation of the step sizes (until the settling phase)
SETTLE = 0.25       # last share of the burn-in: step sizes settle with a decreasing gain and are averaged (H-5)
SETTLE_OFFSET = 10  # gain 1 / sqrt(t + SETTLE_OFFSET) in the t-th iteration of the settling phase
KEEP_DRAWS = 100    # kept draws of all betas returned for predictions over the posterior (W-1)
PRIORS = ("iw", "hw", "wide")  # prior on Sigma: fixed inverse Wishart (default), hierarchical (Huang & Wand, 2013) or
#                                 wide (scale df x prior_cov, Rossi et al., 2005)
HW_NU = 2           # nu of Huang & Wand: correlations uniform on (-1, 1)
HW_SCALE = 2.5      # A of Huang & Wand: scale of the half-t prior of the standard deviations (logit scale)
HW_WARM = 0.25      # first share of the burn-in of prior="hw" that runs with the fixed prior (see the module text)
HW_A_MAX = 4.0      # upper bound of a_g of prior="hw": its prior truncated there (see the module text)
GEWEKE = ("Geweke, J. (1992). Evaluating the accuracy of sampling-based approaches to the calculation of posterior "
          "moments. In J. M. Bernardo, J. O. Berger, A. P. Dawid, & A. F. M. Smith (Eds.), Bayesian statistics 4 "
          "(pp. 169–193). Oxford University Press.")
COWLES_CARLIN = ("Cowles, M. K., & Carlin, B. P. (1996). Markov chain Monte Carlo convergence diagnostics: A comparative "
                 "review. Journal of the American Statistical Association, 91(434), 883–904. "
                 "https://doi.org/10.1080/01621459.1996.10476956")
DUNN = ("Dunn, O. J. (1961). Multiple comparisons among means. Journal of the American Statistical Association, 56(293), "
        "52–64. https://doi.org/10.1080/01621459.1961.10482090")
GEWEKE_SOURCES = (GEWEKE, COWLES_CARLIN, DUNN)
GEWEKE_STORED = ("geweke_ll_limit", "geweke_mu_limit", "geweke_ll_hint")  # stored with a result since 2026-11-23
ROBERTS_ROSENTHAL = ("Roberts, G. O., & Rosenthal, J. S. (1998). Optimal scaling of discrete approximations to Langevin "
                     "diffusions. Journal of the Royal Statistical Society: Series B, 60(1), 255–268. "
                     "https://doi.org/10.1111/1467-9868.00123")
ROBERTS_GELMAN_GILKS = ("Roberts, G. O., Gelman, A., & Gilks, W. R. (1997). Weak convergence and optimal scaling of random "
                        "walk Metropolis algorithms. The Annals of Applied Probability, 7(1), 110–120. "
                        "https://doi.org/10.1214/aoap/1034625254")
ANDRIEU_THOMS = ("Andrieu, C., & Thoms, J. (2008). A tutorial on adaptive MCMC. Statistics and Computing, 18(4), "
                 "343–373. https://doi.org/10.1007/s11222-008-9110-y")
LIU_SABATTI = ("Liu, J. S., & Sabatti, C. (2000). Generalised Gibbs sampler and multigrid Monte Carlo for Bayesian "
               "computation. Biometrika, 87(2), 353–369. https://doi.org/10.1093/biomet/87.2.353")
SAMPLER_SOURCES = (ROBERTS_ROSENTHAL, ROBERTS_GELMAN_GILKS, LIU_SABATTI, ANDRIEU_THOMS)
ROSSI = ("Rossi, P. E., Allenby, G. M., & McCulloch, R. (2005). Bayesian statistics and marketing. Wiley. "
         "https://doi.org/10.1002/0470863692")
ALLENBY = ("Allenby, G. M., & Rossi, P. E. (1998). Marketing models of consumer heterogeneity. Journal of Econometrics, "
           "89(1–2), 57–78. https://doi.org/10.1016/S0304-4076(98)00055-4")
SOURCES = (ROSSI, ALLENBY, TRAIN)
HUANG_WAND = ("Huang, A., & Wand, M. P. (2013). Simple marginally noninformative prior distributions for covariance "
              "matrices. Bayesian Analysis, 8(2), 439–452. https://doi.org/10.1214/13-BA815")
HEIN = ("Hein, M., Kurz, P., & Steiner, W. J. (2019). On the effect of HB covariance matrix prior settings: A simulation "
        "study. Journal of Choice Modelling, 31, 51–72. https://doi.org/10.1016/j.jocm.2019.02.001")


class Data:
    """Choice sets of all persons, stacked by number of alternatives. Design matrices are kept as
    their non-zero entries, so a utility costs one multiplication per non-zero cell (MaxDiff rows have
    one, effects-coded conjoint rows a few)."""

    def __init__(self, person_sets: Sequence[Sequence[ChoiceSet]], k: int) -> None:
        # a choice outside its set (an index past the alternatives) would be read as another alternative, or
        # wrap around to the last one: left out (code review 2026-10-15, C5)
        person_sets = [[s for s in sets if 0 <= s.chosen < len(s.X)] for sets in person_sets]
        self.n, self.k = len(person_sets), k
        self.sets_per_person = np.array([len(sets) for sets in person_sets], dtype=float)
        by_size: dict[int, list[tuple[int, ChoiceSet]]] = {}
        for p, sets in enumerate(person_sets):
            for s in sets:
                by_size.setdefault(len(s.X), []).append((p, s))
        self.groups: list[dict[str, Any]] = []
        for size, group in sorted(by_size.items()):
            X = np.stack([s.X for _, s in group])                    # sets x alternatives x params
            owner = np.array([p for p, _ in group])
            chosen = np.array([s.chosen for _, s in group])
            s_idx, j_idx, c_idx = np.nonzero(X)
            self.groups.append({"size": size, "sets": len(group), "owner": owner, "chosen": chosen,
                                "cell": s_idx * size + j_idx, "row_owner": owner[s_idx], "col": c_idx,
                                "val": X[s_idx, j_idx, c_idx], "grad_at": owner[s_idx] * k + c_idx,
                                "chosen_at": np.arange(len(group)) * size + chosen})

    def _probabilities(self, g: dict[str, Any], B: Array) -> tuple[Array, Array, Array]:
        """Utilities (shifted by the row maximum), choice probabilities and the sums of exp of one group of sets."""
        # float: bincount with weights (its stub says integers)
        v = cast(Array, np.bincount(g["cell"], weights=g["val"] * B.ravel()[g["grad_at"]],
                                    minlength=g["sets"] * g["size"]).reshape(g["sets"], g["size"]))
        v -= v.max(axis=1, keepdims=True)
        e = np.exp(v)
        total = e.sum(axis=1)
        return v, e / total[:, None], total

    def loglik_grad(self, B: Array) -> tuple[Array, Array]:
        """Log-likelihood per person (N) and its gradient (N x k) for the betas B."""
        n, k = B.shape
        ll, G = np.zeros(n), np.zeros(n * k)
        for g in self.groups:
            v, p, total = self._probabilities(g, B)
            ll += np.bincount(g["owner"], weights=v.ravel()[g["chosen_at"]] - np.log(total), minlength=n)
            p = p.ravel()
            p[g["chosen_at"]] -= 1.0                         # minus (observed - expected) per alternative
            G -= np.bincount(g["grad_at"], weights=g["val"] * p[g["cell"]], minlength=n * k)
        return ll, G.reshape(n, k)

    def information(self, B: Array) -> Array:
        """Logit information per person at the betas B (N x k x k): sum over sets of sum_j p_j (x_j - xbar)(x_j - xbar)'."""
        n, k = B.shape
        H = np.zeros((n, k, k))
        for g in self.groups:
            _, p, _ = self._probabilities(g, B)
            X = np.zeros((g["sets"] * g["size"], k))
            np.add.at(X, (g["cell"], g["col"]), g["val"])
            X = X.reshape(g["sets"], g["size"], k)
            D = X - np.matmul(p[:, None, :], X)
            np.add.at(H, g["owner"], np.matmul(np.transpose(D * p[:, :, None], (0, 2, 1)), D))
        return H

    def loglik(self, B: Array) -> Array:
        """Log-likelihood per person (length N) for the betas B (N x k)."""
        ll = np.zeros(self.n)
        for g in self.groups:
            v = np.bincount(g["cell"], weights=g["val"] * B.ravel()[g["grad_at"]],
                            minlength=g["sets"] * g["size"]).reshape(g["sets"], g["size"])
            v -= v.max(axis=1, keepdims=True)
            lp = v[np.arange(g["sets"]), g["chosen"]] - np.log(np.exp(v).sum(axis=1))
            ll += np.bincount(g["owner"], weights=lp, minlength=self.n)
        return ll

    def chance_loglik(self) -> Array:
        """Log-likelihood per person if every alternative were equally likely."""
        ll = np.zeros(self.n)
        for g in self.groups:
            ll -= np.bincount(g["owner"], minlength=self.n) * math.log(g["size"])
        return ll


def rlh(data: Data, B: Array) -> Array:
    """Root likelihood per person: geometric mean of the probabilities of the chosen alternatives."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.exp(data.loglik(B) / data.sets_per_person)


def _inv_wishart(rng: np.random.Generator, df: float, scale: Array) -> Array:
    """One draw of Sigma ~ IW(df, scale): Sigma^-1 ~ Wishart(df, scale^-1) by the Bartlett decomposition."""
    k = len(scale)
    L = np.linalg.cholesky(np.linalg.inv(scale))
    A = np.zeros((k, k))
    A[np.diag_indices(k)] = np.sqrt(rng.chisquare(df - np.arange(k)))
    A[np.tril_indices(k, -1)] = rng.standard_normal(k * (k - 1) // 2)
    LA = L @ A
    return np.linalg.inv(LA @ LA.T)


def hw_blocks(prior_cov: npt.ArrayLike, groups: Sequence[npt.ArrayLike] | None = None) -> Blocks:
    """[(index array, block P_g of prior_cov)] of the hierarchical prior; groups None: every parameter its own group.
    The groups must cover every parameter once and prior_cov must be zero between them (block diagonal)."""
    prior_cov = np.asarray(prior_cov, dtype=float)
    k = len(prior_cov)
    index = [np.array([j]) for j in range(k)] if groups is None else [np.asarray(g, dtype=int).ravel() for g in groups]
    every = np.sort(np.concatenate(index)) if index else np.array([], dtype=int)
    if len(every) != k or np.any(every != np.arange(k)):
        raise ValueError("prior_groups must cover every parameter exactly once")
    inside = np.zeros((k, k), dtype=bool)
    for g in index:
        inside[np.ix_(g, g)] = True
    if np.any(np.abs(prior_cov[~inside]) > 1e-12):
        raise ValueError("prior_cov must be block diagonal along prior_groups")
    return [(g, prior_cov[np.ix_(g, g)]) for g in index]


def fixed_scale(prior_cov: npt.ArrayLike, df: float, wide: bool = False) -> Array:
    """Scale of the inverse Wishart prior of Sigma with df degrees of freedom: (df - k - 1) prior_cov, so that its mean is
    prior_cov (default), or df prior_cov ("wide", Rossi et al., 2005), whose mean is df / (df - k - 1) prior_cov."""
    prior_cov = np.asarray(prior_cov, dtype=float)
    return (df if wide else df - len(prior_cov) - 1) * prior_cov


def hw_df(k: int, nu: int = HW_NU) -> int:
    """Degrees of freedom of the inverse Wishart of Sigma | a (Huang & Wand, 2013): nu + k - 1."""
    return nu + k - 1


def hw_scale(blocks: Blocks, a: Array, k: int, nu: float = HW_NU) -> Array:
    """Scale of the inverse Wishart of Sigma | a: 2 nu blockdiag(P_g / a_g)."""
    S = np.zeros((k, k))
    for (g, P), a_g in zip(blocks, a, strict=True):
        S[np.ix_(g, g)] = 2 * nu * P / a_g
    return S


def hw_conditional(Si: Array, blocks: Blocks, df: float, nu: float = HW_NU,
                   scale: float = HW_SCALE) -> tuple[Array, Array]:
    """(shapes, rates) of a_g | Sigma ~ IG(1/2 + m_g df / 2, nu trace(P_g (Sigma^-1)_gg) + 1 / scale^2), Si = Sigma^-1.
    The density of Sigma | a carries |S0(a)|^(df/2), which is prod a_g^(-m_g df/2) times constants, and
    exp(-tr(S0(a) Si) / 2) = exp(-sum_g nu trace(P_g Si_gg) / a_g); the prior IG(1/2, 1/scale^2) adds 1/2 and 1/scale^2.
    For m_g = 1, P_g = 1 and df = nu + k - 1: IG((nu + k) / 2, nu (Sigma^-1)_jj + 1/A^2), the step of Huang & Wand
    (2013)."""
    shapes = np.array([0.5 + len(g) * df / 2 for g, _ in blocks])
    rates = np.array([nu * float(np.sum(P * Si[np.ix_(g, g)])) + 1 / scale ** 2 for g, P in blocks])
    return shapes, rates


def _gamma_above(rng: np.random.Generator, shapes: Array, lower: Array) -> Array:
    """One draw per entry of Gamma(shape, 1) truncated to values of at least `lower` (exact): plain rejection where the
    bound lies at or below the shape, else rejection from an exponential shifted to the bound, its rate the optimal
    one for the truncated gamma (Dagpunar, 1978); for a shape of at most 1 the rate 1."""
    out = np.empty(len(shapes))
    for i, (alpha, low) in enumerate(zip(shapes, lower, strict=True)):
        alpha, low = float(alpha), float(low)
        if low <= alpha:
            x = rng.gamma(alpha)
            while x < low:
                x = rng.gamma(alpha)
        else:
            lam = min(1.0, (low - alpha + math.sqrt((low - alpha) ** 2 + 4 * low)) / (2 * low))
            peak = max(low, (alpha - 1) / (1 - lam)) if lam < 1 else low
            top = (alpha - 1) * math.log(peak) - (1 - lam) * peak
            while True:
                x = low + rng.exponential() / lam
                if math.log(rng.random()) <= (alpha - 1) * math.log(x) - (1 - lam) * x - top:
                    break
        out[i] = x
    return out


def _draw_mu(rng: np.random.Generator, mean: Array, Sigma: Array, n: int, prior_prec: Array) -> Array:
    """One draw of mu | betas, Sigma for the prior mu ~ N(0, prior_prec^-1): N(V n Sigma^-1 mean, V) with
    V = (prior_prec + n Sigma^-1)^-1; `mean` is the mean of the n betas."""
    s_inv = np.linalg.inv(Sigma)
    V = np.linalg.inv(prior_prec + n * s_inv)
    V = (V + V.T) / 2
    return V @ (n * s_inv @ mean) + np.linalg.cholesky(V) @ rng.standard_normal(len(mean))


def person_rhat(sums: Array, squares: Array, h: int) -> Array:
    """Classic split-R-hat (Gelman et al., 2013; Vehtari et al., 2021, eq. 1 to 4, without rank normalisation) of
    every person's betas from the sums and sums of squares of the two halves of the kept draws (arrays 2 x n x k,
    h draws per half): persons x parameters, nan where a half does not vary or fewer than 4 draws per half."""
    n, k = sums.shape[1:]
    if h < 4:
        return np.full((n, k), np.nan)
    means = sums / h
    variances = np.maximum((squares - h * means ** 2) / (h - 1), 0.0)
    W = variances.mean(axis=0)
    between = h * (means[0] - means[1]) ** 2 / 2          # h times the variance (ddof 1) of the two half means
    with np.errstate(divide="ignore", invalid="ignore"):
        value = np.sqrt(((h - 1) / h * W + between / h) / W)
    return np.where(W > 0, value, np.nan)


def geweke(x: npt.ArrayLike, batches: int = BATCHES) -> float | None:
    """z for "the mean of the first half equals the mean of the second half" of a chain (1-d), with the
    variance of each half mean from batch means (robust to autocorrelation). None if too short."""
    x = np.asarray(x, dtype=float)
    h = len(x) // 2
    if h < 2 * batches:
        return None

    def var_of_mean(y: Array) -> float:
        means = np.array([c.mean() for c in np.array_split(y, batches)])
        return means.var(ddof=1) / batches

    se = math.sqrt(var_of_mean(x[:h]) + var_of_mean(x[-h:]))
    return float((x[:h].mean() - x[-h:].mean()) / se) if se > 0 else 0.0


def geweke_limits(k: int, batches: int = BATCHES) -> tuple[float, float]:
    """(limit for the log-likelihood, limit for each of the k population means) of the Geweke-type comparison
    (Ralf, 2026-11-23; before a fixed 3.5 for both, one mean allowed beyond it).
    Each z divides by a standard error from only `batches` batch means per half, so it follows Student's t with
    2 (batches - 1) degrees of freedom rather than the normal distribution of Geweke (1992). Log-likelihood, one
    quantity: two-sided GEWEKE_ALPHA (about 2.10 at 10 batches). Means, k quantities: Bonferroni (Dunn, 1961), the
    quantile at 1 - GEWEKE_ALPHA / (2k), so that a healthy chain flags any mean with chance GEWEKE_ALPHA at most
    (about 3.5 at k = 20, 4.2 at k = 100); with the normal quantile instead it was about 11 % at k = 20 in simulations."""
    from app.intervals import t_quantile

    df = 2 * (batches - 1)
    return t_quantile(1 - GEWEKE_ALPHA / 2, df), t_quantile(1 - GEWEKE_ALPHA / (2 * max(int(k), 1)), df)


def geweke_check(lls: npt.ArrayLike, mus: npt.ArrayLike) -> dict[str, Any]:
    """The Geweke-type comparison of the halves of the kept draws, JSON-ready: z of the log-likelihood and of every
    population mean (columns of mus), the limits of geweke_limits, the number of means beyond theirs. Passed
    ("converged") when it could be checked and no mean is beyond its limit; a log-likelihood beyond its limit is
    only a hint ("geweke_ll_hint": the chain may still drift a little), R-hat and ESS decide the convergence
    (app/hb_convergence.py)."""
    lls = np.asarray(lls, dtype=float)
    mus = np.asarray(mus, dtype=float)
    k = mus.shape[1] if mus.ndim == 2 else 0
    z_ll = geweke(lls)
    z_mu = [geweke(mus[:, j]) for j in range(k)] if len(mus) else []
    ll_limit, mu_limit = geweke_limits(k)
    flagged = sum(1 for z in z_mu if z is not None and abs(z) > mu_limit)
    checked = z_ll is not None
    return {"checked": checked, "converged": checked and flagged == 0, "geweke_ll": z_ll, "geweke_mu": z_mu,
            "geweke_mu_flagged": flagged, "geweke_ll_limit": round(ll_limit, 3), "geweke_mu_limit": round(mu_limit, 3),
            "geweke_ll_hint": bool(z_ll is not None and abs(z_ll) > ll_limit)}


def acceptance_warning(acc: float | None) -> str | None:
    """The note for an acceptance rate outside ACCEPT_OK, None inside."""
    if acc is None or ACCEPT_OK[0] <= acc <= ACCEPT_OK[1]:
        return None
    from app.lang import de_en
    from app.units import number, page_lang

    # the decimal mark of the page (Mathe-Audit 2026-10-06, Z-7)
    return de_en("Akzeptanzrate {a} weit vom Ziel {t}; die Kette mischt schlecht.",
                 "Acceptance rate {a} far from the target {t}; the chain mixes poorly.",
                 a=number(acc, 2, page_lang()), t=number(TARGET, 2, page_lang()))


def pack_draws(draws: npt.ArrayLike | None) -> dict[str, Any] | None:
    """Kept draws of the betas (draws x persons x parameters) for the stored JSON result: float16 (three significant
    digits, plenty for shares), base64. About 100 draws x 1000 persons x 10 parameters = 2.7 MB of text."""
    import base64

    if draws is None:
        return None
    a = np.asarray(draws, dtype="<f2")
    return {"shape": list(a.shape), "dtype": "<f2", "data": base64.b64encode(a.tobytes()).decode("ascii")}


def unpack_draws(packed: dict[str, Any] | None) -> Array | None:
    """The array of pack_draws (float64), None for a result without draws."""
    import base64

    if not packed:
        return None
    a = np.frombuffer(base64.b64decode(packed["data"]), dtype=packed.get("dtype", "<f2"))
    return a.astype(float).reshape(packed["shape"])


def _quad(D: Array, P: Array) -> Array:
    """d' P d per row of D (N x k); P one k x k matrix or one per row (N x k x k)."""
    if P.ndim == 2:
        return ((D @ P) * D).sum(axis=1)
    return (np.matmul(P, D[:, :, None])[:, :, 0] * D).sum(axis=1)


def _apply(M: Array, X: Array) -> Array:
    """M_n x_n per row: M (N x k x k), X (N x k)."""
    return np.matmul(M, X[:, :, None])[:, :, 0]


@overload
def _adapt(step: float, rate: float, target: float) -> float: ...
@overload
def _adapt(step: Array, rate: Array, target: float) -> Array: ...
def _adapt(step: float | Array, rate: float | Array, target: float) -> float | Array:
    """Step size(s) after a batch of the burn-in: larger when more than `target` was accepted, at most x e^0.6."""
    return step * np.exp(2 * np.clip(rate - target, -0.3, 0.3))


@overload
def _chance(log_ratio: float) -> float: ...
@overload
def _chance(log_ratio: Array) -> Array: ...
def _chance(log_ratio: float | Array) -> float | Array:
    """Acceptance probability min(1, exp(log_ratio)): what the settling phase steers by (less noisy than 0 or 1)."""
    return np.exp(np.minimum(np.nan_to_num(log_ratio, nan=-np.inf), 0.0))


class _Likelihood:
    """The likelihood of estimate() in the betas of the random columns (N x k): with columns common to all persons
    (`fixed`) at their current values gam[0] (a list shared with estimate, which moves them) or at g; without them that of
    Data itself."""

    def __init__(self, data: Data, k: int, gam: list[Array]) -> None:
        self.data, self.k, self.gam = data, k, gam
        self.kf = len(gam[0])

    def full(self, Bm: Array, g: Array | None = None) -> Array:
        return np.hstack([Bm, np.broadcast_to(self.gam[0] if g is None else g, (len(Bm), self.kf))])

    def loglik_grad(self, Bm: Array) -> tuple[Array, Array]:
        if not self.kf:
            return self.data.loglik_grad(Bm)
        ll_, G_ = self.data.loglik_grad(self.full(Bm))
        return ll_, G_[:, :self.k]

    def loglik(self, Bm: Array, g: Array | None = None) -> Array:
        return self.data.loglik(self.full(Bm, g) if self.kf else Bm)

    def information(self, Bm: Array) -> tuple[Array, Array | None]:
        """Information per person in the random columns and, with fixed columns, the summed one of these."""
        if not self.kf:
            return self.data.information(Bm), None
        Ha = self.data.information(self.full(Bm))
        k = self.k
        return Ha[:, :k, :k], Ha[:, k:, k:].sum(axis=0)


def estimate(person_sets: Sequence[Sequence[ChoiceSet]], k: int, burn: int = 10000, draws: int = 10000, thin: int = 10,
             seed: int | Sequence[int] = 1, prior_cov: npt.ArrayLike | None = None, prior_df: int | None = None,
             init: npt.ArrayLike | None = None, target: float = TARGET,
             summary: Callable[[Array], npt.ArrayLike] | None = None,
             person_stat: Callable[[Array], Array] | None = None, progress: Callable[[float], object] | None = None,
             keep: int = KEEP_DRAWS, spread: Callable[[Array], npt.ArrayLike] | None = None, prior: str = "iw",
             prior_groups: Sequence[npt.ArrayLike] | None = None, prior_scale: float = HW_SCALE,
             fixed: Sequence[int] | None = None, fixed_prior: npt.ArrayLike | None = None) -> dict[str, Any]:
    """Run the sampler. person_sets: [[ChoiceSet]] per person (every person at least one set).
    summary(B) -> 1-d array: evaluated at every kept draw (e.g. the mean scores over persons), returned as
    an array (kept draws x length). person_stat(B) -> array (N x q): averaged over the kept draws (posterior
    mean of a non-linear function of each person's betas, e.g. probability scores). spread(Sigma) -> 1-d array:
    averaged over the kept draws (posterior mean of a measure of the spread between persons in the scale the page
    shows, e.g. the mean variance of the zero-centred utilities; H-3). progress(fraction) is called
    about every 2 %. keep: how many kept draws of all betas to return ("draws", evenly spaced).
    prior: "iw" the fixed inverse Wishart prior on Sigma (default), "hw" the hierarchical one (Huang & Wand, 2013;
    see the module text) with prior_groups (index arrays along which prior_cov is block diagonal, None: every
    parameter alone) and prior_scale (A). fixed: indices of columns common to all persons (see the module text); then
    prior_cov, prior_groups, init, mu and the betas refer to the other columns in their order, and fixed_prior (len(fixed)
    square, default I) is the prior covariance of the fixed ones in units of MU_PRIOR_SD^2. Returns a dict."""
    from app.choice_model import fit

    started = time.monotonic()
    rng = np.random.default_rng(seed)
    fixed = sorted({int(j) for j in fixed}) if fixed is not None and len(fixed) else []
    kf = len(fixed)
    if kf:
        # the random columns first, the fixed ones after them: the hierarchical part sees only the first k
        free = [j for j in range(k) if j not in set(fixed)]
        order = free + fixed
        person_sets = [[ChoiceSet(np.asarray(s.X, dtype=float)[:, order], s.chosen) for s in sets] for sets in person_sets]
        k = len(free)
    data = Data(person_sets, k + kf)
    n = data.n
    gam = [np.zeros(kf)]                     # the current values of the fixed parameters (none without `fixed`)

    lik = _Likelihood(data, k, gam)
    loglik_grad, loglik, information = lik.loglik_grad, lik.loglik, lik.information
    prior_cov = np.eye(k) if prior_cov is None else np.asarray(prior_cov, dtype=float)
    if prior not in PRIORS:
        raise ValueError(f"unknown prior {prior!r}")
    hw = prior == "hw"
    if hw:
        # Huang & Wand: Sigma | a ~ IW(nu + k - 1, 2 nu blockdiag(P_g / a_g)). A start of a with the prior mean of
        # Sigma equal to prior_cov, S0(a) / (df - k - 1) = prior_cov, does not exist: df - k - 1 = nu - 2 = 0 at nu = 2,
        # where the inverse Wishart has no mean. So every iteration draws a | Sigma first, the first one at the start
        # Sigma = prior_cov (a valid Gibbs scan in the order a, mu, Sigma).
        blocks = hw_blocks(prior_cov, prior_groups)
        df_hw = hw_df(k)
        a = a_sum = np.zeros(len(blocks))
        # warm-up with the fixed prior, so that the betas spread before the scale is learnt (HW_WARM, module text)
        warm_until = int(burn * HW_WARM)
        df_warm = k + 5
        S0_warm = fixed_scale(prior_cov, df_warm)
        df0 = df_warm if warm_until else df_hw
        S0 = S0_warm                         # without a warm-up replaced by S0(a) in the first iteration
    else:
        df0 = prior_df or k + 5
        S0 = fixed_scale(prior_cov, df0, wide=prior == "wide")  # prior mean of Sigma = prior_cov (default)
    mu_prec = np.linalg.inv(MU_PRIOR_SD ** 2 * prior_cov)  # prior precision of mu (prior mean 0)
    if init is None:
        init = np.asarray(fit([s for sets in person_sets for s in sets], k + kf, ridge=0.1)[0], dtype=float)
        if kf:
            gam[0] = np.array(init[k:], dtype=float)
            init = init[:k]
    mu = np.array(init, dtype=float)
    B = np.tile(mu, (n, 1))
    Sigma = prior_cov.copy()
    ll, G = loglik_grad(B)
    H, Hf = information(B)                   # recomputed once in the middle of the burn-in, at the betas then
    if kf:
        f_prior = np.eye(kf) if fixed_prior is None else np.asarray(fixed_prior, dtype=float)
        f_prec = np.linalg.inv(MU_PRIOR_SD ** 2 * f_prior)
        f_step = 2.38 / math.sqrt(kf)        # random walk: the optimal scale for a normal target (Roberts et al., 1997)
        f_tally = f_kept = 0
        f_log_sum = 0.0
        f_rows: list[Array] = []            # the fixed parameters of every kept draw
        f_draws: list[Array] = []
    eps = np.ones(n)                         # step size per person
    shift = 1.0                              # step of the joint shift, in units of the summed information
    scale = 0.1 / math.sqrt(k)               # step of the joint scaling, on the log scale
    tally, shift_tally, scale_tally = np.zeros(n), 0, 0
    # proposal shapes, set in the first iteration (below)
    P: Array
    C: Array
    R: Array
    shift_prec: Array
    shift_cov: Array
    shift_chol: Array
    f_chol: Array
    total = burn + draws
    settle = burn - int(burn * SETTLE)       # first iteration of the settling phase of the step sizes
    log_eps_sum, log_shift_sum, log_scale_sum = np.zeros(n), 0.0, 0.0  # sums over the settling phase
    keep_every = max(1, (draws // thin) // keep) if keep else 0
    kept: list[tuple[Array, float, Array]] = []  # (mu, loglik, Sigma diagonal) per kept draw
    kept_draws: list[Array] = []             # the betas of every keep_every-th
    # split-R-hat of every person's betas from running sums over the two halves of the kept draws (first and last
    # `half_kept`, the middle draw dropped for an odd number), so no draws of all persons are stored
    n_keep_total = draws // thin
    half_kept = n_keep_total // 2
    half_sums = np.zeros((2, n, k))
    half_squares = np.zeros((2, n, k))
    sums = np.zeros((n, k))
    stat_sums = None
    summaries = []
    spread_sum = None
    accepted_kept = shifted_kept = 0
    report_every = max(1, total // 50)
    for it in range(total):
        # upper level: (with the hierarchical prior first a | Sigma, then) mu, then Sigma
        if hw and it >= warm_until:
            df0 = df_hw
            shapes, rates = hw_conditional(np.linalg.inv(Sigma), blocks, df0, scale=prior_scale)
            a = rates / _gamma_above(rng, shapes, rates / HW_A_MAX)   # a_g <= HW_A_MAX (module text)
            S0 = hw_scale(blocks, a, k)         # held fixed in the joint scaling below, with df0
        mu = _draw_mu(rng, B.mean(axis=0), Sigma, n, mu_prec)
        D = B - mu
        Sigma = _inv_wishart(rng, df0 + n, S0 + D.T @ D)
        Si = np.linalg.inv(Sigma)
        if it and it == burn // 2:
            H, Hf = information(B)
        if it == 0 or (it < settle and (it % ADAPT_EVERY == 0 or it == burn // 2)):
            # proposal shape per person, fixed after burn-in (it depends on Sigma at that time, not on the betas)
            P = H + Si
            C = np.linalg.inv(P)
            R = np.linalg.cholesky((C + np.transpose(C, (0, 2, 1))) / 2)
            shift_prec = H.sum(axis=0) + mu_prec
            shift_cov = np.linalg.inv(shift_prec)
            shift_chol = np.linalg.cholesky((shift_cov + shift_cov.T) / 2)
            if kf:
                f_cov = np.linalg.inv(cast(Array, Hf) + f_prec)  # Hf is set whenever kf
                f_chol = np.linalg.cholesky((f_cov + f_cov.T) / 2)
        # lower level: one preconditioned Langevin step per person
        half = (0.5 * eps ** 2)[:, None]
        mean_now = B + half * _apply(C, G - D @ Si)
        prop = mean_now + eps[:, None] * _apply(R, rng.standard_normal((n, k)))
        ll_prop, G_prop = loglik_grad(prop)
        D_prop = prop - mu
        mean_back = prop + half * _apply(C, G_prop - D_prop @ Si)
        log_ratio = (ll_prop - 0.5 * _quad(D_prop, Si)) - (ll - 0.5 * _quad(D, Si)) \
            - 0.5 * (_quad(B - mean_back, P) - _quad(prop - mean_now, P)) / eps ** 2
        accept = np.log(rng.random(n)) < log_ratio
        if settle <= it < burn:
            gain = 1 / math.sqrt(it - settle + 1 + SETTLE_OFFSET)
            eps = eps * np.exp(gain * (_chance(log_ratio) - target))
        B[accept], ll[accept], G[accept] = prop[accept], ll_prop[accept], G_prop[accept]
        # joint shift of mu and all betas: the deviations from mu, and so their prior density, stay the same
        # (a Langevin step too, its metric the summed information: nearly a draw from the conditional distribution)
        half_s = 0.5 * shift ** 2
        toward = half_s * (shift_cov @ (G.sum(axis=0) - mu_prec @ mu))
        delta = toward + shift * (shift_chol @ rng.standard_normal(k))
        mu_shift = mu + delta
        ll_shift, G_shift = loglik_grad(B + delta)
        back = half_s * (shift_cov @ (G_shift.sum(axis=0) - mu_prec @ mu_shift))
        f, b = delta - toward, -delta - back
        log_moved = (ll_shift.sum() - ll.sum() - 0.5 * (mu_shift @ mu_prec @ mu_shift - mu @ mu_prec @ mu)
                     - 0.5 * (b @ shift_prec @ b - f @ shift_prec @ f) / shift ** 2)
        moved = bool(math.log(rng.random()) < log_moved)
        if moved:
            B, mu, ll, G = B + delta, mu_shift, ll_shift, G_shift
        # joint scaling of the deviations beta_n - mu and of Sigma, per parameter by c_j: the density of the betas
        # given mu and Sigma stays (its factor prod c^-N cancels the Jacobian of the betas); left are the likelihood,
        # the inverse Wishart prior of Sigma and the Jacobian prod c^(k+1) of Sigma -> c Sigma c
        logc = scale * rng.standard_normal(k)
        c = np.exp(logc)
        B_scaled = mu + (B - mu) * c
        Si_scaled = Si / np.outer(c, c)
        log_scaled = (loglik(B_scaled).sum() - ll.sum() - df0 * logc.sum()
                      - 0.5 * (np.sum(S0 * Si_scaled) - np.sum(S0 * Si)))
        scaled = bool(math.log(rng.random()) < log_scaled)
        if scaled:
            B, Sigma = B_scaled, Sigma * np.outer(c, c)
            ll, G = loglik_grad(B)
        if kf:
            # the fixed parameters: a random walk on the joint log-likelihood of all persons with their normal prior
            g_prop = gam[0] + f_step * (f_chol @ rng.standard_normal(kf))
            log_f = (loglik(B, g_prop).sum() - ll.sum()
                     - 0.5 * (g_prop @ f_prec @ g_prop - gam[0] @ f_prec @ gam[0]))
            f_moved = bool(math.log(rng.random()) < log_f)
            if f_moved:
                gam[0] = g_prop
                ll, G = loglik_grad(B)
        if settle <= it < burn:
            # settling phase (H-5): the next step sizes from this iteration, with a decreasing gain; averaged on the log
            # scale, the averages are the step sizes of the kept draws
            shift *= math.exp(gain * (float(_chance(log_moved)) - target))
            scale *= math.exp(gain * (float(_chance(log_scaled)) - SCALE_TARGET))
            if kf:
                f_step *= math.exp(gain * (float(_chance(log_f)) - SCALE_TARGET))
                f_log_sum += math.log(f_step)
            log_eps_sum += np.log(eps)
            log_shift_sum += math.log(shift)
            log_scale_sum += math.log(scale)
            if it == burn - 1:
                count = burn - settle
                eps = np.exp(log_eps_sum / count)
                shift, scale = math.exp(log_shift_sum / count), math.exp(log_scale_sum / count)
                if kf:
                    f_step = math.exp(f_log_sum / count)
        elif it < burn:
            tally += accept
            shift_tally += moved
            scale_tally += scaled
            if kf:
                f_tally += f_moved
            if (it + 1) % ADAPT_EVERY == 0:
                eps = _adapt(eps, tally / ADAPT_EVERY, target)
                shift = float(_adapt(shift, shift_tally / ADAPT_EVERY, target))
                scale = float(_adapt(scale, scale_tally / ADAPT_EVERY, SCALE_TARGET))
                tally[:], shift_tally, scale_tally = 0, 0, 0
                if kf:
                    f_step = float(_adapt(f_step, f_tally / ADAPT_EVERY, SCALE_TARGET))
                    f_tally = 0
        else:
            accepted_kept += int(accept.sum())
            shifted_kept += moved
            if kf:
                f_kept += f_moved
            if (it - burn + 1) % thin == 0:
                sums += B
                kept.append((mu.copy(), float(ll.sum()), np.diag(Sigma).copy()))
                if hw:
                    a_sum = a_sum + a
                index = len(kept) - 1
                part = 0 if index < half_kept else 1 if index >= n_keep_total - half_kept else None
                if part is not None and half_kept:
                    half_sums[part] += B
                    half_squares[part] += B * B
                if kf:
                    f_rows.append(gam[0].copy())
                if keep_every and (len(kept) - 1) % keep_every == 0 and len(kept_draws) < keep:
                    kept_draws.append(B.copy())
                    if kf:
                        f_draws.append(gam[0].copy())
                if summary is not None:
                    summaries.append(summary(B))
                if spread is not None:
                    value = np.asarray(spread(Sigma), dtype=float)
                    spread_sum = value if spread_sum is None else spread_sum + value
                if person_stat is not None:
                    stat = person_stat(B)
                    stat_sums = stat if stat_sums is None else stat_sums + stat
        if progress and (it + 1) % report_every == 0:
            progress((it + 1) / total)
    n_kept = len(kept)
    beta = sums / max(n_kept, 1)
    mus = np.array([m for m, _, _ in kept])
    lls = np.array([x for _, x, _ in kept])
    # the limit of the means is corrected for their number (Bonferroni), so no "one may pass" rule; the log-likelihood
    # only gives a hint (geweke_check). A mean that drifts because the data set no limit is named by the separation
    # notes of the models.
    if kf:
        f_trace = np.array(f_rows) if n_kept else np.empty((0, kf))
        g_mean = f_trace.mean(axis=0) if n_kept else gam[0]
        gw = geweke_check(lls, np.hstack([mus.reshape(len(mus), k), f_trace]) if n_kept else np.empty((0, k + kf)))
        fit_ll = loglik(beta, g_mean)
    else:
        gw = geweke_check(lls, mus.reshape(len(mus), k) if n_kept else np.empty((0, k)))
        fit_ll = data.loglik(beta)
    middle = n_kept // 2
    out = {
        "beta": beta, "mu": mus.mean(axis=0) if n_kept else mu,
        "sigma_diag": np.array([s for _, _, s in kept]).mean(axis=0) if n_kept else np.diag(Sigma),
        "acceptance": accepted_kept / (draws * n) if draws and n else None, "rho": float(np.median(eps)),
        "shift_acceptance": shifted_kept / draws if draws else None,
        "rlh": rlh(data, beta) if not kf else _rlh_of(fit_ll, data),
        "chance_rlh": np.exp(data.chance_loglik() / data.sets_per_person),
        "loglik": float(fit_ll.sum()), "persons": n, "sets": int(data.sets_per_person.sum()),
        "kept": n_kept, **gw,
        "ll_halves": [float(lls[:middle].mean()), float(lls[-middle:].mean())] if middle else None,
        "ll_trace": lls, "mu_trace": mus,
        "sigma_trace": np.array([s for _, _, s in kept]) if n_kept else np.empty((0, k)),
        "person_rhat": person_rhat(half_sums, half_squares, half_kept), "summaries": np.array(summaries) if summaries else None,
        "person_stat": None if stat_sums is None else stat_sums / n_kept,
        "spread": None if spread_sum is None else spread_sum / n_kept,
        "draws": np.array(kept_draws) if kept_draws else None,
        "settings": {"burn": burn, "draws": draws, "thin": thin, "seed": seed, "prior_df": df0, "target": target,
                     **({"prior": "hw", "prior_scale": prior_scale} if hw else
                        {"prior": "wide"} if prior == "wide" else {})},
        "seconds": time.monotonic() - started,
        # posterior mean of the scales a_g of the hierarchical prior, one per group
        **({"prior_a": a_sum / n_kept if n_kept else a} if hw else {}),
    }
    if kf:
        lo, hi = np.percentile(f_trace, [2.5, 97.5], axis=0) if n_kept else (g_mean, g_mean)
        out["settings"]["fixed"] = kf
        out.update(fixed=g_mean, fixed_lo=lo, fixed_hi=hi, fixed_trace=f_trace,
                   fixed_draws=np.array(f_draws) if f_draws else None,
                   fixed_acceptance=f_kept / draws if draws else None)
    return out


def _rlh_of(ll: Array, data: Data) -> Array:
    """rlh() from a log-likelihood per person already computed."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.exp(ll / data.sets_per_person)
