"""
High-Precision Correlation Analysis Module
==========================================
Implements Pearson, Spearman, and Kendall's Tau correlations with 50 decimal precision.
The caller names the method; nothing here chooses one from the data.

Author: StickForStats Development Team
Date: September 2025
Version: 1.0.0
"""

from decimal import Decimal, getcontext
from typing import Dict, List, Optional, Union
from dataclasses import dataclass
from enum import Enum
import numpy as np
from scipy import stats
import logging

from core.high_precision_calculator import HighPrecisionCalculator

# Configure high precision
getcontext().prec = 50

logger = logging.getLogger(__name__)


class CorrelationType(Enum):
    """Types of correlation tests"""

    PEARSON = "pearson"
    SPEARMAN = "spearman"
    KENDALL = "kendall"


class DataDistribution(Enum):
    """Data distribution types"""

    NORMAL = "normal"
    NON_NORMAL = "non_normal"
    ORDINAL = "ordinal"
    CONTINUOUS = "continuous"
    MONOTONIC = "monotonic"
    LINEAR = "linear"



def hp_t_sf_two_sided(t_stat: Union[Decimal, float], df: Union[int, float]) -> Decimal:
    """Two-sided p-value of a t-statistic at the module's advertised precision.

    Delegates to the same regularized incomplete beta the t-test uses, so the two agree
    digit for digit. `Decimal(str(2 * stats.t.sf(float(t), df)))` is only correct to ~16
    significant digits, and returns exactly 0 for any p below ~1e-308.
    """
    return HighPrecisionCalculator.t_p_value(t_stat, df, "two-sided")


@dataclass
class CorrelationResult:
    """Comprehensive correlation analysis result"""

    # Optional because these quantities do not always exist. A constant variable has no
    # correlation (0/0, not 0); n = 3 has no Fisher interval (1/sqrt(n-3) divides by zero);
    # a perfect |r| = 1 has an infinite t and no interval. Each used to be reported as a
    # confident number -- r = 0, "not significant", CI = [-0.705, +0.705] -- for data that
    # cannot support any of those claims.
    correlation_coefficient: Optional[Decimal]
    p_value: Optional[Decimal]
    confidence_interval_lower: Optional[Decimal]
    confidence_interval_upper: Optional[Decimal]
    test_statistic: Optional[Decimal]
    df: int
    sample_size: int
    correlation_type: str

    # Additional statistics
    r_squared: Optional[Decimal] = None
    standard_error: Optional[Decimal] = None

    # How the p-value of a rank correlation was computed ("exact", "exact, given the ties",
    # "t approximation", "normal approximation", ...), and whether a value occurs more than once.
    p_value_method: Optional[str] = None
    tied_values: Optional[bool] = None

    # Distribution analysis
    x_distribution: Optional[str] = None
    y_distribution: Optional[str] = None
    relationship_type: Optional[str] = None

    interpretation: Optional[str] = None


class HighPrecisionCorrelation:
    """
    High-precision correlation calculator.
    Implements Pearson, Spearman, and Kendall's Tau with 50 decimal precision.
    """

    def __init__(self, precision: int = 50):
        """Initialize with specified decimal precision"""
        getcontext().prec = precision
        self.precision = precision

    def _to_decimal(self, value: Union[float, int, str]) -> Decimal:
        """Convert to high-precision Decimal"""
        return Decimal(str(value))

    def _to_decimal_array(self, arr: Union[List, np.ndarray]) -> List[Decimal]:
        """Convert array to Decimal array"""
        return [self._to_decimal(x) for x in arr]

    def pearson_correlation(
        self, x: Union[List, np.ndarray], y: Union[List, np.ndarray], confidence_level: float = 0.95
    ) -> CorrelationResult:
        """
        Calculate Pearson correlation coefficient with high precision.

        Args:
            x, y: Input arrays
            confidence_level: Confidence level for interval estimation

        Returns:
            CorrelationResult with detailed statistics
        """
        # Convert to Decimal arrays
        x_dec = self._to_decimal_array(x)
        y_dec = self._to_decimal_array(y)
        n = Decimal(len(x_dec))

        # Calculate means
        mean_x = sum(x_dec) / n
        mean_y = sum(y_dec) / n

        # Calculate correlation components
        numerator = Decimal(0)
        sum_x_sq = Decimal(0)
        sum_y_sq = Decimal(0)

        for xi, yi in zip(x_dec, y_dec):
            x_diff = xi - mean_x
            y_diff = yi - mean_y
            numerator += x_diff * y_diff
            sum_x_sq += x_diff**2
            sum_y_sq += y_diff**2

        df = int(n - 2)

        # A constant variable has no correlation with anything: r = 0/0. It is NOT zero.
        # This used to set r = 0, which walked into t = 0 and p = 1.0 and printed
        # "a negligible correlation that is not significant" -- a confident null verdict on
        # data that cannot support one. scipy returns nan and warns (ConstantInputWarning);
        # R's cor.test refuses outright.
        denominator = (sum_x_sq * sum_y_sq).sqrt()
        if denominator == 0:
            return CorrelationResult(
                correlation_coefficient=None,
                p_value=None,
                confidence_interval_lower=None,
                confidence_interval_upper=None,
                test_statistic=None,
                df=df,
                sample_size=int(n),
                correlation_type="Pearson",
                r_squared=None,
                standard_error=None,
                interpretation=(
                    "Correlation undefined: at least one variable is constant, so its standard "
                    "deviation is zero and r = 0/0. There is no linear relationship to estimate "
                    "and no test to run."
                ),
            )

        r = numerator / denominator

        if abs(r) == 1:
            # Exactly collinear. t diverges; under H0 (rho = 0) with continuous data,
            # P(|R| >= 1) = 0, so p = 0 is the limit, not a sentinel (scipy agrees).
            t_stat = None
            p_value = Decimal(0)
        else:
            t_stat = r * ((n - 2) / (1 - r**2)).sqrt()
            # mpmath, not float64. `2 * stats.t.sf(float(t), df)` is correct to ~16 digits
            # and underflows to exactly 0 below ~1e-308 -- in a module that advertises 50.
            p_value = hp_t_sf_two_sided(t_stat, df)

        # Fisher's z interval needs n > 3 (se_z = 1/sqrt(n - 3)) and |r| < 1 (atanh diverges).
        # n = 3 is a VALID request -- the serializer's own min_length is 3 -- and this line
        # used to raise decimal.DivisionByZero, i.e. a 500 on every 3-point correlation.
        if n > 3 and abs(r) < 1:
            z = self._fisher_z_transform(r)
            se_z = Decimal(1) / (n - 3).sqrt()
            z_critical = Decimal(str(stats.norm.ppf((1 + confidence_level) / 2)))
            ci_lower = self._inverse_fisher_z(z - z_critical * se_z)
            ci_upper = self._inverse_fisher_z(z + z_critical * se_z)
        else:
            ci_lower = None
            ci_upper = None

        se_r = ((1 - r**2) / (n - 2)).sqrt() if abs(r) < 1 else None

        result = CorrelationResult(
            correlation_coefficient=r,
            p_value=p_value,
            confidence_interval_lower=ci_lower,
            confidence_interval_upper=ci_upper,
            test_statistic=t_stat,
            df=df,
            sample_size=int(n),
            correlation_type="Pearson",
            r_squared=r**2,
            standard_error=se_r,
            interpretation=self._interpret_correlation(r, p_value),
        )

        return result

    def spearman_correlation(
        self, x: Union[List, np.ndarray], y: Union[List, np.ndarray], confidence_level: float = 0.95
    ) -> CorrelationResult:
        """
        Calculate Spearman's rank correlation coefficient with high precision.

        Returns:
            CorrelationResult with detailed statistics
        """
        from core.guardian import router

        # Convert to numpy arrays for ranking
        x_arr = np.array(x)
        y_arr = np.array(y)

        # rho, the p-value and its method are the ones the engine reports for the same data, from
        # one place (router.spearman_test). rho is computed from the ranks in whole numbers. The
        # p-value counts every ordering up to 9 pairs, ties included, and with tied values up to 49
        # pairs where the orderings that differ can be listed; everywhere else it is the t
        # approximation, never below the smallest value an exact p-value of these data can take.
        # The t distribution alone gives 0 for a perfect correlation of 8 pairs, where the exact
        # value is 2 / 8!.
        # It is asked first, as Kendall's tau is below: what it refuses (fewer than three rows, a
        # variable that takes a single value, as its values are counted or as a rank test reads
        # them) is refused here in its sentence, and nothing is computed from ranks that are all one.
        rho, p, how = router.spearman_test(x_arr, y_arr)

        # The values are ranked as a rank test ranks them, by the router: 0.1 + 0.2 and 0.3
        # are one value and one rank, as 3 and 3 are when the same data are written in tenths.
        x_ranks = self._calculate_ranks(router.as_ranked(x_arr)[0])
        y_ranks = self._calculate_ranks(router.as_ranked(y_arr)[0])

        # Pearson's correlation of the ranks gives the test statistic
        result = self.pearson_correlation(x_ranks, y_ranks, confidence_level)

        # Update the correlation type
        result.correlation_type = "Spearman"

        result.correlation_coefficient = Decimal(repr(rho))
        result.r_squared = result.correlation_coefficient ** 2
        result.p_value = Decimal(repr(p))
        result.p_value_method = how["method"]
        result.tied_values = bool(how["tied_values"])
        result.interpretation = self._interpret_correlation(result.correlation_coefficient, result.p_value)

        # The interval is computed from the coefficient that the answer shows, on Fisher's scale, with
        # the variance of Bonett and Wright (Psychometrika 2000, 65: 23-28): (1 + rho^2 / 2) / (n - 3).
        # The variance of Pearson's r on that scale, 1 / (n - 3), is too small for a coefficient of
        # ranks, and the more so the stronger the correlation. For more than 3 pairs and a rho that
        # is neither 1 nor -1; no interval otherwise.
        rho_shown = result.correlation_coefficient
        result.confidence_interval_lower, result.confidence_interval_upper = self._interval_on_fishers_scale(
            rho_shown, 1 + rho_shown ** 2 / 2, len(x_ranks) - 3, confidence_level,
            self._in_perfect_order(x_ranks, y_ranks),
        )

        return result

    def kendall_tau(
        self, x: Union[List, np.ndarray], y: Union[List, np.ndarray], confidence_level: float = 0.95
    ) -> CorrelationResult:
        """
        Calculate Kendall's Tau correlation coefficient with high precision.

        Returns:
            CorrelationResult with detailed statistics
        """
        from core.guardian import router

        x_arr = np.array(x)
        y_arr = np.array(y)
        n = len(x_arr)

        # tau, the p-value and its method are the ones the engine reports for the same data, from
        # one place (router.kendall_test). tau-b is computed from the ranks of the values as they
        # are on paper, so no value is subtracted from another: the difference of 1.7e308 and
        # -1.7e308 is not a number in double precision, and 0.1 + 0.2 and 0.3 are one value. The
        # p-value is exact below 50 pairs without ties, and with ties where the orderings that
        # differ can be listed; the normal approximation otherwise, never below the smallest exact
        # value. SciPy's own choice between the two depends on the data and on its version.
        tau_router, p_router, how = router.kendall_test(x_arr, y_arr)
        tau = Decimal(repr(tau_router))
        p_value = Decimal(repr(p_router))
        x_arr, y_arr = router.as_ranked(x_arr)[0], router.as_ranked(y_arr)[0]   # the tied groups below are counted so

        # Tie-corrected variance for Kendall's tau-b (Hollander & Wolfe, 1999)
        # Group ties in x and y
        from collections import Counter
        x_tie_counts = list(Counter(x_arr.tolist()).values())
        y_tie_counts = list(Counter(y_arr.tolist()).values())

        n0 = Decimal(n * (n - 1)) / 2

        # Variance components
        t1 = sum(Decimal(t * (t - 1)) * (2 * t + 5) for t in x_tie_counts)
        t2 = sum(Decimal(t * (t - 1)) * (2 * t + 5) for t in y_tie_counts)

        v0 = Decimal(n * (n - 1)) * (2 * n + 5)
        var_num = (v0 - t1 - t2) / 18
        v1_num = sum(Decimal(t * (t - 1)) * (t - 2) for t in x_tie_counts)
        v2_num = sum(Decimal(t * (t - 1)) * (t - 2) for t in y_tie_counts)
        var_num += v1_num * v2_num / (Decimal(9 * n * (n - 1) * (n - 2)))
        v1_2 = sum(Decimal(t * (t - 1)) for t in x_tie_counts)
        v2_2 = sum(Decimal(t * (t - 1)) for t in y_tie_counts)
        var_num += v1_2 * v2_2 / (Decimal(2 * n * (n - 1)))

        se = var_num.sqrt() / n0 if n0 > 0 else Decimal(0)

        # Z-statistic for reporting
        z_stat = tau / se if se > 0 else Decimal(0)

        # The interval is computed from tau on Fisher's scale, with the variance of Fieller, Hartley
        # and Pearson (Biometrika 1957, 44: 470-481): 0.437 / (n - 4). For more than 4 pairs and a
        # tau that is neither 1 nor -1; no interval otherwise. The standard error above is the one
        # under no association. It belongs to the test statistic: an interval of tau plus and minus
        # a multiple of it is as wide at tau = 0.95 as at tau = 0, and its upper limit lay above 1.
        ci_lower, ci_upper = self._interval_on_fishers_scale(
            tau, Decimal("0.437"), n - 4, confidence_level, self._in_perfect_order(x_arr, y_arr)
        )

        result = CorrelationResult(
            correlation_coefficient=tau,
            p_value=p_value,
            confidence_interval_lower=ci_lower,
            confidence_interval_upper=ci_upper,
            test_statistic=z_stat,
            df=n - 2,  # Approximate df
            sample_size=n,
            correlation_type="Kendall's Tau",
            standard_error=se,
            p_value_method=how["method"],
            tied_values=bool(how["tied_values"]),
            interpretation=self._interpret_correlation(tau, p_value),
        )

        return result

    def _interval_on_fishers_scale(
        self, coefficient: Decimal, numerator, denominator, confidence_level: float, in_perfect_order: bool
    ):
        """The limits tanh(atanh(c) - z * se) and tanh(atanh(c) + z * se) of a rank correlation c.

        se is the square root of numerator / denominator, the variance of atanh(c), and z is the
        normal quantile of the confidence level. There is no interval, and (None, None) is returned,
        when the denominator is not positive (too few pairs for this variance) or when the rows are
        in perfect order, where c is 1 or -1 and atanh has no value. A limit computed so cannot
        leave -1 to 1, and the two hold c between them."""
        if in_perfect_order or denominator <= 0:
            return None, None
        z = self._fisher_z_transform(coefficient)
        z_critical = Decimal(str(stats.norm.ppf((1 + confidence_level) / 2)))
        half_width = z_critical * (Decimal(numerator) / Decimal(denominator)).sqrt()
        return self._back_from_fishers_scale(z - half_width), self._back_from_fishers_scale(z + half_width)

    @staticmethod
    def _back_from_fishers_scale(z: Decimal) -> Decimal:
        """tanh(z) to the precision of this module, without a step: (exp(2z) - 1) / (exp(2z) + 1)."""
        doubled = (2 * z).exp()
        return (doubled - 1) / (doubled + 1)

    @staticmethod
    def _in_perfect_order(x: np.ndarray, y: np.ndarray) -> bool:
        """Whether a rank correlation of x and y is 1 or -1, read from the values and not from the coefficient.

        It is 1 when every row has the same place among the distinct values of x as among those of y,
        and -1 when it has the opposite place. Kendall's tau is a quotient of two square roots, and
        for rows in perfect order the division returns 0.9999999999999999 at some sizes (5 and 6
        pairs among them), so the coefficient does not say it."""
        place_x = np.unique(np.asarray(x), return_inverse=True)[1]
        place_y = np.unique(np.asarray(y), return_inverse=True)[1]
        return bool(np.array_equal(place_x, place_y) or np.array_equal(place_x, place_y.max() - place_y))

    def _calculate_ranks(self, data: np.ndarray) -> np.ndarray:
        """Calculate ranks for Spearman correlation, handling ties"""
        n = len(data)
        sorted_indices = np.argsort(data)
        ranks = np.empty(n)

        i = 0
        while i < n:
            j = i
            # Find all tied values
            while j < n - 1 and data[sorted_indices[j]] == data[sorted_indices[j + 1]]:
                j += 1

            # Assign average rank to all tied values
            avg_rank = (i + j + 2) / 2  # +1 for 1-based ranking, +1 for inclusive range
            for k in range(i, j + 1):
                ranks[sorted_indices[k]] = avg_rank

            i = j + 1

        return ranks

    def _fisher_z_transform(self, r: Decimal) -> Decimal:
        """Fisher's z-transformation for correlation coefficient"""
        if abs(r) >= 1:
            return Decimal("Infinity") if r > 0 else Decimal("-Infinity")

        # z = 0.5 * ln((1 + r) / (1 - r))
        return (((1 + r) / (1 - r)).ln()) / 2

    def _inverse_fisher_z(self, z: Decimal) -> Decimal:
        """Inverse Fisher's z-transformation"""
        try:
            # r = (exp(2z) - 1) / (exp(2z) + 1)
            # Handle extreme values
            if abs(z) > 10:
                return Decimal("1") if z > 0 else Decimal("-1")

            exp_2z = (2 * z).exp()
            return (exp_2z - 1) / (exp_2z + 1)
        except:
            # Return bounded value for extreme cases
            return Decimal("0.999") if z > 0 else Decimal("-0.999")

    def _interpret_correlation(self, r: Decimal, p_value: Decimal) -> str:
        """Provide interpretation of correlation strength and significance"""
        abs_r = abs(r)

        # Determine strength
        if abs_r < Decimal("0.1"):
            strength = "negligible"
        elif abs_r < Decimal("0.3"):
            strength = "weak"
        elif abs_r < Decimal("0.5"):
            strength = "moderate"
        elif abs_r < Decimal("0.7"):
            strength = "strong"
        else:
            strength = "very strong"

        # Determine direction
        direction = "positive" if r > 0 else "negative"

        # Determine significance
        if p_value < Decimal("0.001"):
            significance = "highly significant (p < 0.001)"
        elif p_value < Decimal("0.01"):
            significance = "very significant (p < 0.01)"
        elif p_value < Decimal("0.05"):
            significance = "significant (p < 0.05)"
        else:
            significance = "not significant (p ≥ 0.05)"

        return f"A {strength} {direction} correlation that is {significance}"


def create_correlation_comparison_table(results: Dict[str, CorrelationResult]) -> str:
    """Create a formatted comparison table of correlation results"""
    table = "\n" + "=" * 80 + "\n"
    table += "CORRELATION COMPARISON TABLE\n"
    table += "=" * 80 + "\n"
    table += f"{'Method':<15} {'Coefficient':<20} {'P-value':<15} {'95% CI':<30}\n"
    table += "-" * 80 + "\n"

    for method, result in results.items():
        if result is not None:
            coef = str(result.correlation_coefficient)[:18]
            p_val = str(result.p_value)[:13]
            ci = f"[{str(result.confidence_interval_lower)[:12]}, {str(result.confidence_interval_upper)[:12]}]"
            table += f"{method:<15} {coef:<20} {p_val:<15} {ci:<30}\n"

    table += "=" * 80 + "\n"
    return table
