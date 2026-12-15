"""Significance letters of the columns of a cross table ("Kreuztabellen mit Signifikanz", decisions E4.3 to E4.7).

Each group of a group variable is a column with a letter (A, B, C …, after Z: AA, AB …). Within a row the groups are
compared pairwise: shares with the z test of two proportions, means with Welch's t, ordered answers with Mann-Whitney U
(app/group_tests.py, pairs_of_shares and the like; this module imports nothing of the app). The family of a row is its pairwise tests; their p values are adjusted after Holm (1979). A cell
carries the letters of the columns it lies significantly above at the chosen level (90, 95 or 99 %).

What is kept with a comparison (compare.compute) is the pairs, not the letters: [code of i, code of j, adjusted p, sign]
with sign 1 when i lies above j, -1 below, 0 without a difference in the direction; the letters follow for any level
when the page or the file is drawn (letters). Weighted comparisons have no pairs (the tests need unweighted data), and
neither have groups below MIN_GROUP (compare._kept). The overall test of the page stays uncorrected (decision K9)."""
from collections.abc import Callable, Mapping, Sequence
from itertools import combinations
from typing import Any

LEVELS = (90, 95, 99)  # in per cent; one level for a page or a file (E4.5)
DEFAULT_LEVEL = 95
Pair = list[Any]  # [code i, code j, Holm-adjusted p, sign]
Test = Callable[[int, int], tuple[float, float] | None]  # (p, direction) of the groups i and j, None: no test

FLEISS = ("Fleiss, J. L., Levin, B., & Paik, M. C. (2003). Statistical methods for rates and proportions (3rd ed.). "
          "Wiley. https://doi.org/10.1002/0471445428")
HOLM = ("Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian Journal of Statistics, "
        "6(2), 65–70.")


def level(value: Any) -> int:
    """The level a request names (90, 95 or 99), else DEFAULT_LEVEL."""
    try:
        found = int(str(value).strip().rstrip("%").strip())
    except (TypeError, ValueError):
        return DEFAULT_LEVEL
    return found if found in LEVELS else DEFAULT_LEVEL


def alpha(percent: int) -> float:
    """The error level of a level in per cent: 95 -> 0.05."""
    return round(1 - percent / 100, 4)


def letter(n: int) -> str:
    """The letter of the n-th column from 0: A … Z, AA, AB …"""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def holm(ps: Sequence[float | None]) -> list[float | None]:
    """Holm's (1979) adjusted p values of one family of tests: the j-th smallest of the m tests done times (m - j + 1),
    never smaller than the one before, at most 1. None (a test that could not be done) stays None and does not count
    in m."""
    done = sorted((p, i) for i, p in enumerate(ps) if p is not None)
    out: list[float | None] = [None] * len(ps)
    m, last = len(done), 0.0
    for j, (p, i) in enumerate(done):
        last = min(1.0, max(last, (m - j) * p))
        out[i] = last
    return out


def _sign(direction: float) -> int:
    return 1 if direction > 0 else -1 if direction < 0 else 0


def pairwise(codes: Sequence[str], test: Test) -> list[Pair]:
    """Every pair of the groups (in the order of codes) tested, the p values adjusted after Holm within this family;
    pairs without a test are left out."""
    pairs = list(combinations(range(len(codes)), 2))
    found = [test(i, j) for i, j in pairs]
    adjusted = holm([None if f is None else f[0] for f in found])
    return [[codes[i], codes[j], p, _sign(f[1])]
            for (i, j), f, p in zip(pairs, found, adjusted, strict=True) if f is not None and p is not None]


def letters(pairs: Sequence[Pair] | None, names: Mapping[str, str], percent: int) -> dict[str, str]:
    """{group code: the letters of the columns it lies significantly above} at the level (in per cent); names: {group
    code: its letter}. Groups without a letter are left out."""
    if not pairs:
        return {}
    limit = alpha(percent)
    out: dict[str, list[str]] = {}
    for i, j, p, sign in pairs:
        if p is None or p >= limit or not sign:
            continue
        high, low = (i, j) if sign > 0 else (j, i)
        if low in names:
            out.setdefault(str(high), []).append(names[low])
    return {code: "".join(sorted(found, key=lambda s: (len(s), s))) for code, found in out.items()}


def names_of(codes: Sequence[str], start: int = 0) -> dict[str, str]:
    """{group code: letter} of the groups of one variable in their order, the first with the letter of `start` (a
    second variable beside the first in one table continues the letters)."""
    return {str(c): letter(start + n) for n, c in enumerate(codes)}
