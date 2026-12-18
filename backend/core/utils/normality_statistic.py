"""Normality statistics, computed in one place, so that the unit of measurement does not matter.

Shapiro-Wilk up to 5,000 values, the Anderson-Darling statistic above. SciPy's documentation says of
scipy.stats.shapiro: "For N > 5000 the W test statistic is accurate, but the p-value may not be."

Neither statistic depends on where the values are centred or on their unit. SciPy's Shapiro-Wilk code
does: when the range of the data is below 1e-19, scipy.stats.shapiro returns W = 1 and p = 1 (SciPy
1.11.3 and 1.17.1), so a skewed sample recorded in small units was reported as normal. The values are
therefore centred at their median and scaled to a range of 1 before SciPy sees them.

scipy.stats.anderson returns the statistic and a table of critical values. The p-value comes from the
approximation in core.utils.anderson_darling, which returns nothing below 1e-12. At that value the
p-value is a bound: `p_is_upper_bound` says so, and a sentence writes it "p < 1e-12".

Every call of Shapiro-Wilk in the backend goes through this module, or through the Guardian router's
own `_shapiro`, which does the same; tests/test_shapiro_wilk_in_one_place.py keeps it so. Every
Anderson-Darling p-value comes from this module or from the router;
tests/test_anderson_darling_in_one_place.py keeps that so.
"""

import warnings
from typing import NamedTuple, Tuple

import numpy as np
from scipy import stats

from core.utils.anderson_darling import anderson_pvalue_continuous

# The largest sample for which Shapiro-Wilk is computed; a larger one gets the Anderson-Darling statistic.
SHAPIRO_WILK_LARGEST_N = 5000
# core.utils.anderson_darling.anderson_pvalue_continuous returns no value below this one.
ANDERSON_DARLING_SMALLEST_P = 1e-12


def _centred_and_scaled(values):
    """The values centred at their median and scaled to a range of 1; None when they cannot be
    (fewer than three, a value that is not a finite number, no variation at all)."""
    try:
        x = np.asarray(values, dtype=float).ravel()
    except (TypeError, ValueError):
        return None
    if x.size >= 3 and np.all(np.isfinite(x)):
        spread = float(np.ptp(x))
        if np.isfinite(spread) and spread > 0.0:
            return (x - float(np.median(x))) / spread
    return None


def shapiro_wilk(values):
    """scipy.stats.shapiro on the values after centring and scaling. Returns SciPy's result.

    Values that cannot be centred and scaled (fewer than three, a value that is not a finite
    number, no variation at all) are handed to SciPy as they are, so that its answer or its error
    for them is what it was."""
    z = _centred_and_scaled(values)
    return stats.shapiro(values if z is None else z)


class AndersonDarling(NamedTuple):
    """The Anderson-Darling statistic for normality, its p-value, and SciPy's table of critical values.

    When `p_is_upper_bound` is true the approximation returned its smallest value: the p-value lies
    below `pvalue`, and is not equal to it."""

    statistic: float
    pvalue: float
    p_is_upper_bound: bool
    significance_level: Tuple[float, ...]
    critical_values: Tuple[float, ...]


def anderson_darling(values) -> AndersonDarling:
    """scipy.stats.anderson (normal distribution) on the values after centring and scaling, with the
    p-value of core.utils.anderson_darling.

    Values that cannot be centred and scaled are handed to SciPy as they are, as shapiro_wilk does.
    A statistic that is not a number has no p-value: the p-value is then not a number either."""
    z = _centred_and_scaled(values)
    x = np.asarray(values, dtype=float).ravel() if z is None else z
    with warnings.catch_warnings():
        # SciPy 1.17 asks the caller for a `method` and, without one, returns the statistic with
        # its table of critical values and a FutureWarning.
        warnings.simplefilter("ignore", FutureWarning)
        result = stats.anderson(x, dist="norm")
    statistic = float(result.statistic)
    p = float(anderson_pvalue_continuous(statistic, int(x.size)))
    return AndersonDarling(
        statistic,
        p,
        bool(p <= ANDERSON_DARLING_SMALLEST_P),
        tuple(float(v) for v in getattr(result, "significance_level", ())),
        tuple(float(v) for v in getattr(result, "critical_values", ())),
    )


class NormalityStatistic(NamedTuple):
    """The normality test computed for a sample of this size: its name, the symbol of its statistic,
    the statistic, the p-value, and whether that p-value is a bound (see AndersonDarling)."""

    test: str
    symbol: str
    statistic: float
    pvalue: float
    p_is_upper_bound: bool


def normality_test_for(n: int) -> Tuple[str, str]:
    """The test computed for a sample of n values, and the symbol of its statistic."""
    return ("Shapiro-Wilk", "W") if n <= SHAPIRO_WILK_LARGEST_N else ("Anderson-Darling", "A²")


def normality_statistic(values) -> NormalityStatistic:
    """Shapiro-Wilk up to SHAPIRO_WILK_LARGEST_N values, the Anderson-Darling statistic above."""
    test, symbol = normality_test_for(int(np.size(values)))
    if test == "Shapiro-Wilk":
        w, p = shapiro_wilk(values)
        return NormalityStatistic(test, symbol, float(w), float(p), False)
    result = anderson_darling(values)
    return NormalityStatistic(test, symbol, result.statistic, result.pvalue, result.p_is_upper_bound)


def p_text(p, is_upper_bound: bool = False) -> str:
    """The p-value of a normality test, alone: "0.0312", "3.20e-9", and "< 1e-12" for a bound."""
    from core.guardian.p_values import format_p

    if is_upper_bound:
        return f"< {float(p):g}"
    return format_p(p)


def p_clause(p, is_upper_bound: bool = False) -> str:
    """The same for a sentence: "p = 0.0312", "p < 1e-12"."""
    text = p_text(p, is_upper_bound)
    return f"p {text}" if text.startswith("<") else f"p = {text}"
