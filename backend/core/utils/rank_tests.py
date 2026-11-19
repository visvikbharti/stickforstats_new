"""The Wilcoxon signed-rank test and the Mann-Whitney test, computed in one place.

Every part of the backend that reports one of these two tests calls a function of this module, and
the computation is the router's (core/guardian/router.py):

- the signed-rank test runs on the non-zero differences, which is Wilcoxon's own method;
- differences that are equal up to rounding are ranked as ties, so the result does not depend on
  the unit the data were typed in;
- the method is chosen by the size of the sample alone and named in the result;
- within the sizes the router names (router.signed_rank_is_exact, router.mann_whitney_is_exact)
  the p-value is exact, with ties given the ties: the arrangements are counted, not listed, and
  no exact method of SciPy is called; outside those sizes it is SciPy's normal approximation with
  the correction for ties, asked for by name.

scipy.stats.wilcoxon and scipy.stats.mannwhitneyu are called here and in the router and nowhere
else, and nowhere with an exact method: tests/test_rank_tests_in_one_place.py fails on a new call.

A two-sided p-value is the router's: twice the smaller tail, at most 1. A one-sided p-value is one
of the two tails of the same distribution: counted here by the router's recurrence when the method
is exact, and SciPy's normal approximation for that direction otherwise. "greater" asks whether
the first sample tends to be the larger one, and "less" whether it tends to be the smaller.
"""
import math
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


def signed_rank_tails(d: np.ndarray) -> Tuple[float, float]:
    """For non-zero differences `d`, ties included: the share of the patterns of signs whose positive
    ranks sum to at most the observed sum, and to at least it. (lower, upper).

    The router's recurrence (router.exact_p_signed_rank), kept up to the smaller of the two rank
    sums: flipping every sign maps a sum s to the total minus s, so the tail at the smaller sum is
    one of the two tails, and the other is its complement plus the share of the smaller sum itself.
    Twice the smaller of the two tails, at most 1, is the router's two-sided p-value.
    """
    d = np.asarray(d, dtype=float)
    doubled = router._in_common_steps(router._doubled_midranks(np.abs(d)))
    observed = int(doubled[d > 0].sum())
    total = int(doubled.sum())
    smaller = min(observed, total - observed)
    if int(doubled.size) * (smaller + 1) > router.EXACT_COUNT_ADDITIONS_AT_MOST:
        raise ValueError(router.TOO_LARGE_TO_COUNT)
    share = np.zeros(smaller + 1)
    share[0] = 1.0
    for rank in np.sort(doubled).tolist():
        share *= 0.5
        if rank <= smaller:
            share[rank:] += share[:smaller + 1 - rank]
    at_the_smaller_sum = float(share.sum())
    other = min(1.0, 1.0 - at_the_smaller_sum + float(share[smaller]))
    return (at_the_smaller_sum, other) if observed <= total - observed else (other, at_the_smaller_sum)


def rank_sum_tails(x: np.ndarray, y: np.ndarray) -> Tuple[float, float]:
    """Ties included: the share of the allocations of the pooled midranks in which the rank sum of
    the first sample is at most the observed one, and at least it. (lower, upper).

    The router's recurrence (router.exact_p_rank_sum): the allocations are counted for the smaller
    group, and a rank sum of at most s in one group is a rank sum of at least (the total - s) in
    the other.
    """
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    doubled = router._in_common_steps(router._doubled_midranks(np.concatenate([x, y])))
    first, second = doubled[:x.size], doubled[x.size:]
    mine = min(first, second, key=lambda ranks: (int(ranks.size), int(ranks.sum())))
    k, observed = int(mine.size), int(mine.sum())
    doubled = np.sort(doubled)
    top = int(doubled[doubled.size - k:].sum())
    if int(doubled.size) * (k + 1) * (top + 1) > router.EXACT_COUNT_ADDITIONS_AT_MOST:
        raise ValueError(router.TOO_LARGE_TO_COUNT)
    count = np.zeros((k + 1, top + 1))
    count[0, 0] = 1.0
    for rank in doubled.tolist():
        count[1:, rank:] += count[:-1, :top + 1 - rank]
    allocations = math.comb(int(doubled.size), k)
    lower = min(1.0, float(count[k, :observed + 1].sum()) / allocations)
    upper = min(1.0, float(count[k, observed:].sum()) / allocations)
    return (lower, upper) if mine is first else (upper, lower)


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
        if method in (EXACT, EXACT_TIED):
            lower, upper = signed_rank_tails(d)
            p = upper if alternative == "greater" else lower
        else:
            p = float(stats.wilcoxon(d, method="approx", alternative=alternative).pvalue)
        statistic = w_plus
    return SignedRank(statistic=float(statistic), pvalue=float(p), method=method, tied=bool(details["tied_differences"]),
                      n_pairs=int(x.size), n_nonzero=int(d.size), w_plus=w_plus, w_minus=w_minus, differences=d)


def mann_whitney(first: Any, second: Any, alternative: str = "two-sided") -> MannWhitney:
    """The Mann-Whitney test of two independent samples. The statistic is U of the first sample."""
    alternative = _alternative(alternative)
    x, y = _column(first, "the first sample"), _column(second, "the second sample")
    if x.size == 0 or y.size == 0:
        raise ValueError("both samples must hold at least one value")
    statistic, p, _, details = router._run_mann_whitney(router.CheckContext(groups=(x, y)))
    method = details["method"]
    if alternative != "two-sided":
        if method in (EXACT, EXACT_TIED):
            lower, upper = rank_sum_tails(x, y)
            p = upper if alternative == "greater" else lower
        else:
            p = float(stats.mannwhitneyu(x, y, alternative=alternative, method="asymptotic").pvalue)
    return MannWhitney(statistic=float(statistic), pvalue=float(p), method=method, tied=bool(details["tied_values"]),
                       n1=int(x.size), n2=int(y.size))
