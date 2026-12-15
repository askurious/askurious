"""Reach (TURF, total unduplicated reach and frequency) of a selection of statements or options: the computing core.

A person is reached by a selection when at least one of its statements reaches them (Miaoulis, Free & Parsons, 1990);
the frequency is the number of statements of the selection that reach them. Both are taken per person and then
averaged over the persons (weighted when the results page weights).

Input: a matrix X of draws x persons x statements with the probability (0 to 1) that the statement reaches the person
in that draw. MaxDiff (app/turf_view.py): the kept draws of the individual HB utilities (app/maxdiff_hb.py), as the
market simulator uses them (app/simulator.py), and per draw "reached" as
  anchor  the utility lies above the person's threshold of the anchor question ("wirklich wichtig"),
  top     the statement is among the person's k highest utilities (k 1 to 3),
  prob    a weighted probability, the logit share of the statement against the threshold (with the anchor question)
          or against a statement of average utility (without it; the utilities are zero-centred), Festlegung von
          Askurious;
then per person the share of their draws (the posterior expectation of the indicator), then the mean over persons.
Multiple choice: one "draw", 1 where the person ticked the option (a person who saw the question and answered it).
With probabilities the reach of a selection is 1 - prod(1 - p) per draw (the statements reach independently given the
utilities), the frequency the sum of the p; with 0/1 the two are "at least one" and the count.

The best selection of a size: every combination of the free statements while there are at most MAX_COMBOS (statements
held are always in it, excluded ones never), otherwise step by step (always the statement that adds most) followed by
exchanges (one statement of the selection for one outside it, while the reach grows), the usual heuristic for larger
problems (Krieger & Green, 2000). The search runs on at most SEARCH_COLUMNS person draws (draws thinned evenly per
person; 0/1 columns that are equal are counted once), the numbers shown are computed over all draws again. 95 %
intervals: percentile bootstrap over persons (as choice_predict.mean_shares does for the simulator), only the sampling spread over
persons; the best selection itself is chosen on the same sample and tends to look better than it is.
"""
import itertools
import math
from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]
Selection = tuple[int, ...]

MODES = ("anchor", "top", "prob")
MIN_K, MAX_K, DEFAULT_K = 1, 3, 2
MAX_SIZE = 10            # the ladder: best selections of 1 to MAX_SIZE statements
MAX_COMBOS = 200_000     # combinations computed for one size; above: step by step with exchanges
SEARCH_COLUMNS = 5_000   # person draws the search uses (0/1)
PROB_COLUMNS = 2_000     # person draws the search uses (probabilities: each combination is a product over them)
CHUNK = 4_000_000        # cells of one block of the search (columns x combinations)
DRAWS = 1000  # bootstrap samples of persons for the intervals, as choice_predict.DRAWS
SEED = 1
BLOCK = 1_000_000  # numbers of the count matrix drawn at once in the bootstrap, as in choice_predict
TOLERANCE = 0.01         # "fast gleiche Reichweite": at most one percentage point below the best
ALTERNATIVES = 5
MAX_PASSES = 50          # exchange rounds of the heuristic


# --- reached per draw -------------------------------------------------------------------------------------------

def reached(U: Array, mode: str, k: int = DEFAULT_K, threshold: Array | None = None) -> Array:
    """Probability (0 to 1) that statement i reaches the person in draw d: draws x persons x statements, from the
    utilities U (draws x persons x statements, zero-centred) and the threshold of the anchor question (draws x
    persons) where there is one. "anchor" without a threshold is "top"."""
    U = np.asarray(U, dtype=float)
    if mode == "anchor" and threshold is not None:
        return (np.asarray(threshold, dtype=float)[:, :, None] < U).astype(float)
    if mode == "prob":
        ref = np.asarray(threshold, dtype=float)[:, :, None] if threshold is not None else 0.0
        return 1.0 / (1.0 + np.exp(-(U - ref)))
    k = min(max(int(k), MIN_K), MAX_K, U.shape[2])
    ranks = (-U).argsort(axis=2, kind="stable").argsort(axis=2, kind="stable")
    return (ranks < k).astype(float)


def ticks(rows: Sequence[Sequence[float | None]]) -> tuple[Array, list[int]]:
    """X (1 x persons x options) of a multiple choice question from its rows of 0/1 per option (None: not asked),
    and the indices of the rows kept: persons with at least one 0 or 1."""
    kept = [n for n, r in enumerate(rows) if any(v in (0, 1) for v in r)]
    X = np.array([[1.0 if v == 1 else 0.0 for v in rows[n]] for n in kept], dtype=float)
    if not kept:
        X = np.zeros((0, len(rows[0]) if rows else 0))
    return X[None], kept


# --- per person -------------------------------------------------------------------------------------------------

def per_person(X: Array, selection: Iterable[int]) -> tuple[Array, Array]:
    """(reach, frequency) per person of a selection: the mean over the draws of 1 - prod(1 - p) and of sum p."""
    S = list(selection)
    if not S:
        n = X.shape[1]
        return np.zeros(n), np.zeros(n)
    sub = X[:, :, S]
    return (1.0 - np.prod(1.0 - sub, axis=2)).mean(axis=0), sub.sum(axis=2).mean(axis=0)


def _mean_ci(P: Array, weights: Sequence[float] | None, draws: int,
             seed: int = SEED) -> tuple[Array | None, Array | None, Array | None]:
    """(mean, lower, upper) per column of the person values P (persons x columns), weighted if weights are given;
    lower and upper: 2.5th and 97.5th percentile of the mean over `draws` bootstrap samples of persons (the same
    samples for every column), None for a single person or draws=0. Persons without a weight are left out, as in
    choice_predict.mean_shares, which the simulator uses (that module is not imported here: it sits in a cycle of
    imports, tests/platform/test_import_cycles.py)."""
    P = np.asarray(P, dtype=float)
    w = np.ones(len(P)) if weights is None else np.asarray(weights, dtype=float)
    keep = w > 0
    P, w = P[keep], w[keep]
    n = len(P)
    if n == 0 or w.sum() <= 0:
        return None, None, None
    mean = w @ P / w.sum()
    if n < 2 or not draws:
        return mean, None, None
    rng = np.random.default_rng(seed)
    share = np.full(n, 1.0 / n)
    means = []
    step = max(1, BLOCK // n)  # how often each person is drawn, a block of samples at a time
    for start in range(0, draws, step):
        cw = rng.multinomial(n, share, size=min(step, draws - start)) * w
        totals = cw.sum(axis=1)
        ok = totals > 0
        means.append((cw[ok] @ P) / totals[ok, None])
    lo, hi = np.percentile(np.concatenate(means), [2.5, 97.5], axis=0)
    return mean, lo, hi


def summary(X: Array, selection: Iterable[int], weights: Sequence[float] | None = None,
            draws: int = DRAWS) -> dict[str, Any]:
    """Reach and mean frequency of a selection over the persons, each with its 95 % bootstrap interval (None for one
    person or draws=0), and the mean frequency among the persons reached."""
    reach, freq = per_person(X, selection)
    both = np.column_stack([reach, freq])
    mean, lo, hi = _mean_ci(both, weights, draws)
    if mean is None:
        return {"reach": None, "reach_lo": None, "reach_hi": None, "freq": None, "freq_lo": None, "freq_hi": None,
                "freq_reached": None}
    w = np.ones(len(reach)) if weights is None else np.asarray(weights, dtype=float)
    reached_w = float(w @ reach)
    return {"reach": float(mean[0]), "reach_lo": None if lo is None else float(lo[0]),
            "reach_hi": None if hi is None else float(hi[0]), "freq": float(mean[1]),
            "freq_lo": None if lo is None else float(lo[1]), "freq_hi": None if hi is None else float(hi[1]),
            # among those reached: the mean frequency divided by the reach (both weighted alike)
            "freq_reached": float(w @ freq / reached_w) if reached_w > 0 else None}


# --- the search -------------------------------------------------------------------------------------------------

class Columns:
    """The person draws the search counts: a matrix columns x statements and a weight per column (summing to 1).
    0/1 columns that are equal are merged (their weights added)."""

    def __init__(self, X: Array, weights: Sequence[float] | None = None) -> None:
        X = np.asarray(X, dtype=float)
        D, P, n = X.shape
        w = np.ones(P) if weights is None else np.asarray(weights, dtype=float)
        binary = bool(np.isin(X, (0.0, 1.0)).all())
        cap = SEARCH_COLUMNS if binary else PROB_COLUMNS
        keep = min(D, max(1, cap // max(P, 1)))
        idx = np.unique(np.linspace(0, D - 1, keep).round().astype(int))
        M = X[idx].reshape(-1, n)
        cw = np.tile(w / len(idx), len(idx))
        live = cw > 0
        M, cw = M[live], cw[live]
        if binary and len(M):
            M, inverse = np.unique(M, axis=0, return_inverse=True)
            cw = np.bincount(inverse.reshape(-1), weights=cw, minlength=len(M))
        total = cw.sum()
        self.binary = binary
        self.n = n
        self.M = M
        self.w = cw / total if total > 0 else cw
        self.log_miss = None if binary else np.log(np.clip(1.0 - M, 1e-300, 1.0))
        # 0/1 with at most 63 statements: each column as the bits of the statements that reach it
        self.bits = None
        if binary and n <= 63:
            self.bits = (M.astype(np.uint64) << np.arange(n, dtype=np.uint64)).sum(axis=1, dtype=np.uint64)

    def reach(self, combos: npt.NDArray[np.int64]) -> Array:
        """The reach of every row of combos (combinations x size, statement indices)."""
        combos = np.asarray(combos, dtype=np.int64)
        if combos.ndim != 2 or not len(combos) or combos.shape[1] == 0 or not len(self.M):
            return np.zeros(len(combos))
        block = max(1, CHUNK // len(self.M))
        out = np.empty(len(combos))
        for start in range(0, len(combos), block):
            part = combos[start:start + block]
            if self.bits is not None:
                masks = (np.uint64(1) << part.astype(np.uint64)).sum(axis=1, dtype=np.uint64)
                hit = (self.bits[:, None] & masks[None, :]) != 0      # columns x combinations
                out[start:start + block] = self.w @ hit
                continue
            chosen = np.zeros((self.n, len(part)))
            chosen[part.T, np.arange(len(part))[None, :]] = 1.0      # statements x combinations
            if self.binary:
                out[start:start + block] = self.w @ ((self.M @ chosen) > 0)
            else:
                out[start:start + block] = self.w @ (1.0 - np.exp(self.log_miss @ chosen))  # type: ignore[operator]
        return out


def _top(found: list[tuple[float, Selection]], more: Iterable[tuple[float, Selection]], keep: int) -> list[tuple[float, Selection]]:
    """The keep best (highest reach, then the lower statement numbers) of both lists."""
    return sorted([*found, *more], key=lambda x: (-x[0], x[1]))[:keep]


def _all(cols: Columns, size: int, fixed: Selection, free: Sequence[int]) -> list[tuple[float, Selection]]:
    """Every combination of size - len(fixed) free statements with the held ones: the best ALTERNATIVES + 1."""
    r = size - len(fixed)
    found: list[tuple[float, Selection]] = []
    combos = itertools.combinations(free, r)
    batch = max(1000, CHUNK // max(1, len(cols.M)))
    while True:
        part = [tuple(sorted(fixed + c)) for c in itertools.islice(combos, batch)]
        if not part:
            break
        values = cols.reach(np.array(part, dtype=np.int64).reshape(len(part), size))
        best = np.argsort(-values, kind="stable")[:ALTERNATIVES + 1]
        found = _top(found, ((float(values[b]), part[b]) for b in best), ALTERNATIVES + 1)
    return found


def _greedy(cols: Columns, size: int, fixed: Selection, free: Sequence[int],
            start: Sequence[int] = ()) -> list[tuple[float, Selection]]:
    """Step by step, then exchanges while the reach grows; the best selection first, then its best neighbours (one
    statement exchanged). start: statements to begin with (the best selection of the size below)."""
    chosen = list(fixed) + [i for i in start if i in free and i not in fixed][:size - len(fixed)]
    while len(chosen) < size:
        rest = [i for i in free if i not in chosen]
        values = cols.reach(np.array([chosen + [i] for i in rest], dtype=np.int64))
        chosen.append(rest[int(np.argmax(values))])
    current = float(cols.reach(np.array([chosen], dtype=np.int64))[0])
    neighbours: list[tuple[float, Selection]] = []
    for _ in range(MAX_PASSES):
        swaps = [tuple(sorted([x for x in chosen if x != out] + [inn])) for out in chosen if out not in fixed
                 for inn in free if inn not in chosen]
        if not swaps:
            break
        values = cols.reach(np.array(swaps, dtype=np.int64))
        neighbours = sorted(((float(v), s) for v, s in zip(values, swaps, strict=True)), key=lambda x: (-x[0], x[1]))
        if neighbours[0][0] <= current + 1e-12:
            break
        current, chosen = neighbours[0][0], list(neighbours[0][1])
    best = (current, tuple(sorted(chosen)))
    return [best] + [x for x in neighbours if x[1] != best[1]][:ALTERNATIVES]


def combinations(free: int, size: int) -> int:
    return math.comb(free, size) if 0 <= size <= free else 0


def best(cols: Columns, size: int, fixed: Iterable[int] = (), excluded: Iterable[int] = (),
         start: Sequence[int] = ()) -> dict[str, Any] | None:
    """The best selection of `size` statements and the next best ones: {"found": [(reach in the search, selection)],
    "method": "all" | "steps", "combos": combinations counted (all) or the number there would be}. None when the size
    does not fit the held and excluded statements."""
    held = tuple(sorted(set(fixed) - set(excluded)))
    free = [i for i in range(cols.n) if i not in held and i not in set(excluded)]
    r = size - len(held)
    if size < 1 or r < 0 or r > len(free):
        return None
    total = combinations(len(free), r)
    if r == 0:
        return {"found": [(float(cols.reach(np.array([held], dtype=np.int64))[0]), held)], "method": "all", "combos": 1}
    if total <= MAX_COMBOS:
        return {"found": _all(cols, size, held, free), "method": "all", "combos": total}
    return {"found": _greedy(cols, size, held, free, start), "method": "steps", "combos": total}


def ladder(cols: Columns, fixed: Iterable[int] = (), excluded: Iterable[int] = (),
           top: int = MAX_SIZE) -> list[dict[str, Any]]:
    """The best selection of every size from 1 (or the number held) to `top` (at most the free statements):
    [{"size", "selection", "method", "combos"}]; each heuristic search starts from the selection one size below."""
    held = sorted(set(fixed) - set(excluded))
    usable = cols.n - len(set(excluded) - set(held))
    out: list[dict[str, Any]] = []
    previous: Sequence[int] = ()
    for size in range(max(1, len(held)), min(top, usable) + 1):
        found = best(cols, size, held, excluded, previous)
        if found is None:
            continue
        selection = found["found"][0][1]
        out.append({"size": size, "selection": selection, "method": found["method"], "combos": found["combos"]})
        previous = selection
    return out


def near(found: Sequence[tuple[float, Selection]], tolerance: float = TOLERANCE) -> list[Selection]:
    """The next best selections whose reach in the search lies at most `tolerance` below the best."""
    if not found:
        return []
    top = found[0][0]
    return [s for v, s in found[1:] if v >= top - tolerance][:ALTERNATIVES]
