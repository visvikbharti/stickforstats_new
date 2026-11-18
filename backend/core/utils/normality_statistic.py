"""Shapiro-Wilk, computed so that the unit of measurement does not matter.

The statistic W does not depend on where the values are centred or on their unit. SciPy's code does:
when the range of the data is below 1e-19, scipy.stats.shapiro returns W = 1 and p = 1 (SciPy 1.11.3
and 1.17.1), so a skewed sample recorded in small units was reported as normal. The values are
therefore centred at their median and scaled to a range of 1 before SciPy sees them.

Every call of Shapiro-Wilk in the backend goes through this function, or through the Guardian
router's own `_shapiro`, which does the same; tests/test_shapiro_wilk_in_one_place.py keeps it so.
"""

import numpy as np
from scipy import stats


def shapiro_wilk(values):
    """scipy.stats.shapiro on the values after centring and scaling. Returns SciPy's result.

    Values that cannot be centred and scaled (fewer than three, a value that is not a finite
    number, no variation at all) are handed to SciPy as they are, so that its answer or its error
    for them is what it was."""
    try:
        x = np.asarray(values, dtype=float).ravel()
    except (TypeError, ValueError):
        return stats.shapiro(values)
    if x.size >= 3 and np.all(np.isfinite(x)):
        spread = float(np.ptp(x))
        if np.isfinite(spread) and spread > 0.0:
            return stats.shapiro((x - float(np.median(x))) / spread)
    return stats.shapiro(values)
