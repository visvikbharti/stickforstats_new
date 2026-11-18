"""The Wilcoxon signed-rank test and the Mann-Whitney test, computed in one place.

Every part of the backend that reports one of these two tests calls a function of this module, and
the computation is the router's (core/guardian/router.py):

- the signed-rank test runs on the non-zero differences, which is Wilcoxon's own method;
- differences that are equal up to rounding are ranked as ties, so the result does not depend on
  the unit the data were typed in;
- the method is chosen by the data alone and named in the result;
- with ties the p-value is exact when the sample has at most 10,000 arrangements, and the normal
  approximation with the correction for ties otherwise.

scipy.stats.wilcoxon and scipy.stats.mannwhitneyu are called here and in the router and nowhere
else: tests/test_rank_tests_in_one_place.py fails on a new call. Before this module five files of the
backend computed these tests, and they did not agree on the zero differences or on the method.

A one-sided p-value is taken from the distribution the two-sided one was taken from: the same exact
distribution, the same count of arrangements, or the same normal approximation. "greater" asks
whether the first sample tends to be the larger one, and "less" whether it tends to be the smaller.
"""
import itertools
from typing import Any, NamedTuple, Optional, Tuple

import numpy as np
from scipy import stats

from core.guardian import router

ALTERNATIVES = ("two-sided", "less", "greater")
EXACT = "exact"
EXACT_TIED = "exact, given the ties"
NORMAL = "normal approximation"
NORMAL_TIED = "normal approximation with the correction for ties"
METHODS = (EXACT, EXACT_TIED, NORMAL, NORMAL_TIED)


class NotDefined(ValueError):
    """The test cannot be computed on these data. The message says why."""


class NotOffered(ValueError):
    """The request names an option that would change the computation, and it is not offered. A route answers
    400 with the message: an option that is accepted and then not used answers another question than the one asked."""


class SignedRank(NamedTuple):
    statistic: float              # two-sided: the smaller rank sum; one-sided: the sum of the positive ranks
    pvalue: float
    method: str                   # one of METHODS
    tied: bool                    # two non-zero differences of one size
    n_pairs: int
    n_nonzero: int
    w_plus: float
    w_minus: float
    differences: np.ndarray       # the non-zero differences as they were ranked


class MannWhitney(NamedTuple):
    statistic: float              # U of the first sample
    pvalue: float
    method: str                   # one of METHODS
    tied: bool                    # two values of the pooled sample are equal
    n1: int
    n2: int


def _column(values: Any, name: str) -> np.ndarray:
    try:
        column = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise ValueError(f"{name} holds values that are not numbers") from None
    if column.ndim != 1:
        raise ValueError(f"{name} is not one column of numbers")
    if not np.all(np.isfinite(column)):
        raise ValueError(f"{name} holds a missing or an infinite value; remove the incomplete rows first")
    return column


def _alternative(alternative: str) -> str:
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}")
    return alternative


def _tails(sums: np.ndarray, observed: int) -> Tuple[float, float]:
    """The share of arrangements at or below the observed sum, and at or above it. Twice the
    smaller of the two, at most 1, is the router's two-sided p-value."""
    return (float(np.count_nonzero(sums <= observed)) / int(sums.size),
            float(np.count_nonzero(sums >= observed)) / int(sums.size))


def signed_rank_tails(d: np.ndarray) -> Tuple[float, float]:
    """For non-zero differences `d`, ties included: every pattern of signs, counted on the midranks.
    (lower, upper) tails of the sum of the positive ranks."""
    d = np.asarray(d, dtype=float)
    doubled = router._doubled_midranks(np.abs(d))
    patterns = (np.arange(2 ** d.size, dtype=np.int64)[:, None] >> np.arange(d.size, dtype=np.int64)) & 1
    return _tails(patterns @ doubled, int(doubled[d > 0].sum()))


def rank_sum_tails(x: np.ndarray, y: np.ndarray) -> Tuple[float, float]:
    """Ties included: every allocation of the pooled midranks to the first sample.
    (lower, upper) tails of the rank sum of the first sample."""
    pooled = np.concatenate([np.asarray(x, dtype=float), np.asarray(y, dtype=float)])
    n1 = int(np.asarray(x).size)
    doubled = router._doubled_midranks(pooled)
    chosen = np.array(list(itertools.combinations(range(pooled.size), n1)), dtype=np.intp)
    return _tails(doubled[chosen].sum(axis=1), int(doubled[:n1].sum()))


def signed_rank(first: Any, second: Optional[Any] = None, alternative: str = "two-sided") -> SignedRank:
    """The signed-rank test of `first - second`, or of `first` when it already holds the differences.

    Raises NotDefined when no pair differs: the test has nothing to rank.
    """
    alternative = _alternative(alternative)
    x = _column(first, "the first sample")
    if second is None:
        groups: Tuple[np.ndarray, ...] = (x,)
    else:
        y = _column(second, "the second sample")
        if x.size != y.size:
            raise ValueError("a paired test needs two samples of the same length")
        groups = (x, y)
    if x.size == 0:
        raise ValueError("the samples are empty")
    ctx = router.CheckContext(groups=groups)
    d = router.signed_differences(ctx)
    d = d[d != 0]
    if d.size == 0:
        raise NotDefined("no pair differs, so the signed-rank test has nothing to rank")
    statistic, p, _, details = router._run_wilcoxon(ctx)
    method = details["method"]
    ranks = stats.rankdata(np.abs(d))
    w_plus, w_minus = float(ranks[d > 0].sum()), float(ranks[d < 0].sum())
    if alternative != "two-sided":
        if method == EXACT_TIED:
            lower, upper = signed_rank_tails(d)
            p = upper if alternative == "greater" else lower
        else:
            scipy_method = "exact" if method == EXACT else "approx"
            p = float(stats.wilcoxon(d, method=scipy_method, alternative=alternative).pvalue)
        statistic = w_plus
    return SignedRank(statistic=float(statistic), pvalue=float(p), method=method, tied=bool(details["tied_differences"]),
                      n_pairs=int(x.size), n_nonzero=int(d.size), w_plus=w_plus, w_minus=w_minus, differences=d)


def mann_whitney(first: Any, second: Any, alternative: str = "two-sided",
                 exact_without_ties_below: Optional[int] = None) -> MannWhitney:
    """The Mann-Whitney test of two independent samples. The statistic is U of the first sample.

    `exact_without_ties_below`: the router uses the exact distribution without ties when a group has
    at most 8 values, and the normal approximation when both are larger. A caller that computed
    the exact distribution for larger groups before keeps doing so by naming the size below which
    both groups must lie; the method is then "exact". (For two untied groups of 10 values that do
    not overlap the normal approximation returns 0.00018 and the exact distribution 0.000011.)
    """
    alternative = _alternative(alternative)
    x, y = _column(first, "the first sample"), _column(second, "the second sample")
    if x.size == 0 or y.size == 0:
        raise ValueError("both samples must hold at least one value")
    statistic, p, _, details = router._run_mann_whitney(router.CheckContext(groups=(x, y)))
    method = details["method"]
    if method == NORMAL and exact_without_ties_below is not None and max(x.size, y.size) < exact_without_ties_below:
        method = EXACT
        p = float(stats.mannwhitneyu(x, y, alternative="two-sided", method="exact").pvalue)
    if alternative != "two-sided":
        if method == EXACT_TIED:
            lower, upper = rank_sum_tails(x, y)
            p = upper if alternative == "greater" else lower
        else:
            scipy_method = "exact" if method == EXACT else "asymptotic"
            p = float(stats.mannwhitneyu(x, y, alternative=alternative, method=scipy_method).pvalue)
    return MannWhitney(statistic=float(statistic), pvalue=float(p), method=method, tied=bool(details["tied_values"]),
                       n1=int(x.size), n2=int(y.size))
