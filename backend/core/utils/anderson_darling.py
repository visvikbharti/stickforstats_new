"""
Continuous p-value approximation for the one-sample Anderson-Darling
test of normality.

scipy.stats.anderson() returns the test statistic A^2 plus a fixed
table of critical values at five significance levels (15%, 10%, 5%,
2.5%, 1%). It does not return a continuous p-value. Earlier code in
the Guardian system worked around this by stepping through the critical
values and assigning the p-value to the smallest threshold the
statistic exceeded — producing a categorical p in {0.15, 0.10, 0.05,
0.025, 0.01, 0.001}, or a 2-valued p {0.05, 0.10} for n > 5000. That
appearance of a precise decimal misled downstream severity logic that
compared p-values to non-table thresholds.

This module replaces those stepwise lookups with the closed-form
approximation of D'Agostino & Stephens (1986). It is piecewise in the
statistic modified for the sample size, A* = A^2 * (1 + 0.75/n + 2.25/n^2):

    A* < 0.2            p = 1 - exp(-13.436 + 101.14 A* - 223.73 A*^2)
    0.2 <= A* < 0.34    p = 1 - exp(-8.318 + 42.796 A* - 59.938 A*^2)
    0.34 <= A* < 0.6    p = exp(0.9177 - 4.279 A* - 1.38 A*^2)
    0.6 <= A*           p = exp(1.2937 - 5.709 A* + 0.0186 A*^2)

What the function returns at the joints and at the two ends
(tests/test_anderson_darling_in_one_place.py holds these numbers):

- The pieces do not meet exactly. At A* = 0.2 and at A* = 0.34 the
  p-value steps down by 0.0001 and by 0.0033. At A* = 0.6 it steps up
  by 0.0025: just there, a slightly larger statistic gets a slightly
  larger p-value.
- The largest value returned is 0.9999985, at A* = 0.
- Nothing below 1e-12 is returned. The last piece falls below 1e-12
  just above A* = 5.153; from there on the function returns 1e-12,
  which is then a bound and not a value. Callers go through
  core.utils.normality_statistic.anderson_darling, which says so.
- A statistic that is not a number has no p-value: the function
  returns NaN for it.
- For fewer than 8 values the statistic is used as it is, without the
  modification for the sample size.

References
----------
D'Agostino, R. B., & Stephens, M. A. (1986). *Goodness-of-Fit Techniques*.
    Marcel Dekker.
Stephens, M. A. (1974). EDF statistics for goodness of fit and some
    comparisons. *J Am Stat Assoc*, 69(347), 730-737.
"""

from __future__ import annotations

import math


def anderson_pvalue_continuous(statistic: float, n: int) -> float:
    """Return a continuous-valued p-value for a one-sample
    Anderson-Darling normality test.

    Parameters
    ----------
    statistic
        The A^2 test statistic from ``scipy.stats.anderson(arr, dist="norm").statistic``.
    n
        Sample size (used for the modification of the statistic).

    Returns
    -------
    float
        The approximate p-value, between 1e-12 and 0.9999985; NaN when the
        statistic is not a number. A returned 1e-12 is a bound: the p-value
        lies below it. See the module's documentation for the pieces, their
        joints and the two ends.
    """
    if statistic != statistic:
        # A statistic that is not a number has no p-value. Every comparison below is false for it,
        # so it fell through to the last branch and came back as the smallest p-value there is.
        return float("nan")

    if n < 8:
        # Fewer than 8 values: the statistic as it is, without the
        # modification for the sample size.
        a_star = float(statistic)
    else:
        a_star = float(statistic) * (1.0 + 0.75 / n + 2.25 / (n * n))

    if a_star < 0.2:
        p = 1.0 - math.exp(-13.436 + 101.14 * a_star - 223.73 * a_star * a_star)
    elif a_star < 0.34:
        p = 1.0 - math.exp(-8.318 + 42.796 * a_star - 59.938 * a_star * a_star)
    elif a_star < 0.6:
        p = math.exp(0.9177 - 4.279 * a_star - 1.38 * a_star * a_star)
    elif a_star < 13.0:
        p = math.exp(1.2937 - 5.709 * a_star + 0.0186 * a_star * a_star)
    else:
        p = 0.0  # statistic is well into the tail; effectively zero

    # Nothing below 1e-12 is returned (a logarithm or a comparison downstream
    # would break on 0). At that value the result is a bound, not a value.
    if p < 1e-12:
        p = 1e-12
    if p > 1.0:
        p = 1.0
    return float(p)
