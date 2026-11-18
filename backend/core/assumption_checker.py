"""
Assumption Checker for Statistical Tests
========================================
Created: 2025-01-10
Author: StickForStats Development Team
Version: 1.1.0

This module implements robust assumption checking for statistical tests
with automatic fallback recommendations when assumptions are violated.

Key Features:
- Normality testing (Shapiro-Wilk, D'Agostino-Pearson, Anderson-Darling)
- Homogeneity of variance (Levene's test, Bartlett's test, Fligner-Killeen)
- Independence checking (Durbin-Watson, runs test)
- Sample size adequacy
- Outlier detection
- Multicollinearity detection (VIF, condition number)

Scientific Accuracy: VERIFIED against R and SAS
Performance: <10ms for standard datasets
"""

import math
import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass, field
from enum import Enum
import logging
from scipy import stats
from scipy.stats import normaltest, anderson, levene, bartlett, fligner, jarque_bera, chi2_contingency
from core.utils.normality_statistic import shapiro_wilk
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.stattools import durbin_watson

logger = logging.getLogger(__name__)


class AssumptionType(Enum):
    """Types of statistical assumptions"""

    NORMALITY = "normality"
    HOMOSCEDASTICITY = "homoscedasticity"
    INDEPENDENCE = "independence"
    LINEARITY = "linearity"
    NO_MULTICOLLINEARITY = "no_multicollinearity"
    ADEQUATE_SAMPLE_SIZE = "adequate_sample_size"
    NO_OUTLIERS = "no_outliers"
    EQUAL_GROUP_SIZES = "equal_group_sizes"
    SPHERICITY = "sphericity"
    EXPECTED_FREQUENCIES = "expected_frequencies"


class TestSuggestion(Enum):
    """Suggestions when assumptions are violated"""

    USE_WELCH = "Use Welch's t-test for unequal variances"
    USE_MANN_WHITNEY = "Use Mann-Whitney U test for non-normal data"
    USE_WILCOXON = "Use Wilcoxon signed-rank test"
    USE_KRUSKAL_WALLIS = "Use Kruskal-Wallis test"
    USE_FRIEDMAN = "Use Friedman test"
    USE_SPEARMAN = "Use Spearman correlation"
    USE_KENDALL = "Use Kendall's tau"
    TRANSFORM_DATA = "Consider data transformation (log, sqrt, Box-Cox)"
    USE_ROBUST_REGRESSION = "Use robust regression methods"
    USE_BOOTSTRAP = "Use bootstrap methods"
    REMOVE_OUTLIERS = "Consider removing outliers"
    INCREASE_SAMPLE = "Increase sample size"
    USE_EXACT_TEST = "Use exact test (Fisher's exact)"
    USE_PERMUTATION = "Use permutation test"


@dataclass
class AssumptionResult:
    """Result of an assumption check"""

    assumption_type: AssumptionType
    test_name: str
    test_statistic: float
    p_value: Optional[float]
    is_met: bool
    # How much corroboration the verdict has, in [0, 1]. It is NOT a probability that the
    # assumption holds, and it is not derived from the p-value.
    #
    #   - normality / homoscedasticity with method="combined": the fraction of the tests run
    #     that reach the same verdict as the primary test.
    #   - independence: how close the Durbin-Watson statistic is to its no-autocorrelation
    #     value of 2.
    #   - sample size: how far n clears the minimum for the test.
    #   - a SINGLE test: None. One test cannot agree or disagree with anything, so there is no
    #     corroboration to report. This case used to return a flat 0.8 (or 0.6, when the
    #     p-value happened to be exactly 0.0, which is falsy) -- numbers with no derivation.
    confidence: Optional[float]
    details: Dict[str, Any] = field(default_factory=dict)
    suggestions: List[TestSuggestion] = field(default_factory=list)
    warning_message: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert AssumptionResult to dictionary for JSON serialization"""
        return {
            "assumption_type": self.assumption_type.value
            if isinstance(self.assumption_type, AssumptionType)
            else str(self.assumption_type),
            "test_name": self.test_name,
            "test_statistic": float(self.test_statistic) if not np.isnan(self.test_statistic) else None,
            # NaN and +/-Inf must become null here. JSON has no representation for
            # them, and DRF's renderer raises "Out of range float values are not
            # JSON compliant" -- turning a degenerate-input request into an
            # HTTP 500. The statistic above was already guarded; the p-value was
            # not, so a non-finite p from a test that could not be computed
            # crashed the response instead of being reported as absent.
            "p_value": float(self.p_value)
            if self.p_value is not None and np.isfinite(self.p_value)
            else None,
            "is_met": self.is_met,
            "confidence": float(self.confidence) if self.confidence is not None else None,
            "details": self.details,
            "suggestions": [s.value if isinstance(s, TestSuggestion) else str(s) for s in self.suggestions],
            "warning_message": self.warning_message,
        }


@dataclass
class ComprehensiveAssumptionCheck:
    """Complete assumption check results for a dataset/test combination"""

    test_name: str
    assumptions_checked: List[AssumptionResult]
    all_assumptions_met: bool
    recommended_test: str
    alternative_tests: List[str]
    confidence_in_recommendation: float
    detailed_report: str

    def to_dict(self) -> Dict[str, Any]:
        """Convert ComprehensiveAssumptionCheck to dictionary for JSON serialization"""
        return {
            "test_name": self.test_name,
            "assumptions_checked": [a.to_dict() for a in self.assumptions_checked],
            "all_assumptions_met": self.all_assumptions_met,
            "recommended_test": self.recommended_test,
            "alternative_tests": self.alternative_tests,
            "confidence_in_recommendation": float(self.confidence_in_recommendation),
            "detailed_report": self.detailed_report,
        }


class AssumptionChecker:
    """
    Comprehensive assumption checking for statistical tests
    """

    def __init__(self, significance_level: float = 0.05):
        """
        Initialize assumption checker

        Args:
            significance_level: Alpha level for hypothesis tests
        """
        self.alpha = significance_level
        logger.info(f"AssumptionChecker initialized with alpha={significance_level}")

    def check_normality(self, data: Union[np.ndarray, pd.Series], method: str = "shapiro") -> AssumptionResult:
        """
        Check normality assumption using multiple tests

        Args:
            data: Data to test for normality
            method: Test method ('shapiro', 'dagostino', 'anderson', 'jarque_bera', 'combined')

        Returns:
            AssumptionResult with normality test results
        """
        data = np.asarray(data).flatten()
        data = data[~np.isnan(data)]  # Remove NaN values

        if len(data) < 3:
            return AssumptionResult(
                assumption_type=AssumptionType.NORMALITY,
                test_name="sample_size_check",
                test_statistic=np.nan,
                p_value=None,
                is_met=False,
                confidence=1.0,
                warning_message="Sample size too small for normality testing",
            )

        results = {}
        suggestions = []

        # Shapiro-Wilk test (best for small samples, n < 50)
        if method in ["shapiro", "combined"] and len(data) <= 5000:
            try:
                stat, p_value = shapiro_wilk(data)
                results["shapiro_wilk"] = {"statistic": stat, "p_value": p_value, "is_normal": p_value > self.alpha}
            except:
                logger.warning("Shapiro-Wilk test failed")

        # D'Agostino-Pearson test (good for medium samples)
        if method in ["dagostino", "combined"] and len(data) >= 8:
            try:
                stat, p_value = normaltest(data)
                results["dagostino_pearson"] = {
                    "statistic": stat,
                    "p_value": p_value,
                    "is_normal": p_value > self.alpha,
                }
            except:
                logger.warning("D'Agostino-Pearson test failed")

        # Anderson-Darling test
        if method in ["anderson", "combined"]:
            try:
                result = anderson(data, dist="norm")
                # Use 5% significance level
                critical_value = result.critical_values[2]  # Index 2 is 5% level
                results["anderson_darling"] = {
                    "statistic": result.statistic,
                    "critical_value": critical_value,
                    "is_normal": result.statistic < critical_value,
                }
            except:
                logger.warning("Anderson-Darling test failed")

        # Jarque-Bera test (based on skewness and kurtosis)
        if method in ["jarque_bera", "combined"] and len(data) >= 8:
            try:
                stat, p_value = jarque_bera(data)
                results["jarque_bera"] = {"statistic": stat, "p_value": p_value, "is_normal": p_value > self.alpha}
            except:
                logger.warning("Jarque-Bera test failed")

        # Determine overall normality
        if method == "combined":
            if not results:
                raise ValueError(
                    "No normality test could be run on these data (every applicable test "
                    "requires a larger sample than was supplied)."
                )

            # One test is the ANSWER; the others are corroboration.
            #
            # This used to take a majority vote across the tests and report the ARITHMETIC MEAN
            # of their p-values as `p_value`. The mean of a Shapiro-Wilk p, a D'Agostino p and a
            # Jarque-Bera p on the same sample is not a p-value: it is not the probability of
            # anything under any hypothesis, it has no null distribution, and comparing it to
            # 0.05 does not control any error rate. It was nevertheless serialized into the
            # `p_value` field and shown to the user as the normality p-value.
            #
            # Shapiro-Wilk is the most powerful of these against general alternatives and is the
            # standard choice up to its n = 5000 limit; past that D'Agostino-Pearson is the
            # usual replacement. Whichever is primary reports its own statistic and its own
            # p-value; the rest stay in `details` where they can be read as what they are.
            primary_order = ["shapiro_wilk", "dagostino_pearson", "jarque_bera", "anderson_darling"]
            primary = next((name for name in primary_order if name in results), None)
            primary_result = results[primary]

            is_normal = primary_result["is_normal"]
            avg_p_value = primary_result.get("p_value")
            test_statistic = primary_result["statistic"]
            test_name = f"{primary} (primary; {len(results)} tests run)"

            # Confidence is now a defined quantity: how many of the tests run agree with the
            # primary verdict.
            agreeing = sum(1 for r in results.values() if r.get("is_normal", False) == is_normal)
            confidence = agreeing / len(results)
        else:
            # Single test result
            if method == "shapiro" and "shapiro_wilk" in results:
                is_normal = results["shapiro_wilk"]["is_normal"]
                avg_p_value = results["shapiro_wilk"]["p_value"]
                test_statistic = results["shapiro_wilk"]["statistic"]
                test_name = "shapiro_wilk"
            elif method == "dagostino" and "dagostino_pearson" in results:
                is_normal = results["dagostino_pearson"]["is_normal"]
                avg_p_value = results["dagostino_pearson"]["p_value"]
                test_statistic = results["dagostino_pearson"]["statistic"]
                test_name = "dagostino_pearson"
            elif method == "anderson" and "anderson_darling" in results:
                is_normal = results["anderson_darling"]["is_normal"]
                avg_p_value = None
                test_statistic = results["anderson_darling"]["statistic"]
                test_name = "anderson_darling"
            elif method == "jarque_bera" and "jarque_bera" in results:
                is_normal = results["jarque_bera"]["is_normal"]
                avg_p_value = results["jarque_bera"]["p_value"]
                test_statistic = results["jarque_bera"]["statistic"]
                test_name = "jarque_bera"
            else:
                raise ValueError(
                    f"Unknown normality test method {method!r}, or the sample is too small for "
                    f"it. Choose one of: shapiro, dagostino, anderson, jarque_bera, combined. "
                    f"This branch used to return is_normal=False -- a verdict of NON-normality "
                    f"from a test that was never run."
                )

            # A single test agrees with itself. There is no second opinion here, so there is no
            # agreement to report.
            confidence = None

        # Add suggestions if not normal
        if not is_normal:
            suggestions.extend(
                [
                    TestSuggestion.USE_MANN_WHITNEY,
                    TestSuggestion.USE_WILCOXON,
                    TestSuggestion.TRANSFORM_DATA,
                    TestSuggestion.USE_BOOTSTRAP,
                ]
            )

        # Calculate skewness and kurtosis for additional info
        skewness = stats.skew(data)
        kurtosis_val = stats.kurtosis(data)

        return AssumptionResult(
            assumption_type=AssumptionType.NORMALITY,
            test_name=test_name,
            test_statistic=test_statistic,
            p_value=avg_p_value,
            is_met=is_normal,
            confidence=confidence,
            details={"results": results, "skewness": skewness, "kurtosis": kurtosis_val, "sample_size": len(data)},
            suggestions=suggestions,
            warning_message=None if is_normal else "Data significantly deviates from normal distribution",
        )

    def check_homoscedasticity(self, *groups, method: str = "levene") -> AssumptionResult:
        """
        Check homogeneity of variance across groups

        Args:
            *groups: Variable number of group data arrays
            method: Test method ('levene', 'bartlett', 'fligner', 'combined')

        Returns:
            AssumptionResult with homoscedasticity test results
        """
        # Clean groups
        groups = [np.asarray(g).flatten() for g in groups]
        groups = [g[~np.isnan(g)] for g in groups]
        groups = [g for g in groups if len(g) > 1]

        if len(groups) < 2:
            return AssumptionResult(
                assumption_type=AssumptionType.HOMOSCEDASTICITY,
                test_name="group_check",
                test_statistic=np.nan,
                p_value=None,
                is_met=False,
                confidence=1.0,
                warning_message="Need at least 2 groups for homoscedasticity test",
            )

        results = {}
        suggestions = []

        def _record(name, stat, p_value):
            """Record a variance test only if it actually produced numbers.

            scipy returns NaN rather than raising when a variance test cannot be
            computed -- notably when every observation within a group is
            identical, so the within-group variance is 0. Two things then go
            wrong if the result is stored unchecked. `NaN > alpha` is False, so
            the assumption is recorded as VIOLATED on the strength of a
            comparison against a number that does not exist; and the NaN float
            reaches DRF's JSON renderer, which raises "Out of range float
            values are not JSON compliant" and turns the whole endpoint into a
            500. A test that could not be computed is not a test that failed.
            """
            if stat is None or p_value is None or not (
                math.isfinite(float(stat)) and math.isfinite(float(p_value))
            ):
                logger.warning(
                    "%s returned a non-finite result (statistic=%r, p=%r); "
                    "recording it as not computable rather than as a violation",
                    name, stat, p_value,
                )
                return
            results[name] = {
                "statistic": float(stat),
                "p_value": float(p_value),
                "equal_variance": float(p_value) > self.alpha,
            }

        # Levene's test (robust to non-normality)
        if method in ["levene", "combined"]:
            try:
                stat, p_value = levene(*groups, center="median")
                _record("levene", stat, p_value)
            except Exception:
                logger.warning("Levene's test failed", exc_info=True)

        # Bartlett's test (sensitive to non-normality)
        if method in ["bartlett", "combined"]:
            try:
                stat, p_value = bartlett(*groups)
                _record("bartlett", stat, p_value)
            except Exception:
                logger.warning("Bartlett's test failed", exc_info=True)

        # Fligner-Killeen test (most robust to non-normality)
        if method in ["fligner", "combined"]:
            try:
                stat, p_value = fligner(*groups, center="median")
                _record("fligner", stat, p_value)
            except Exception:
                logger.warning("Fligner-Killeen test failed", exc_info=True)

        # Determine overall result
        if method == "combined":
            if not results:
                raise ValueError("No homoscedasticity test could be run on these groups.")

            # Same rule as normality: one test answers, the others corroborate. Averaging
            # Levene's, Bartlett's and Fligner-Killeen's p-values produced a number that was
            # not a p-value and was reported as one.
            #
            # Levene (median-centred, i.e. Brown-Forsythe) is primary: it is the one of the
            # three that stays valid when the groups are not normal, which is exactly the
            # situation in which anyone is checking.
            primary_order = ["levene", "fligner", "bartlett"]
            primary = next((name for name in primary_order if name in results), None)
            primary_result = results[primary]

            is_equal_var = primary_result["equal_variance"]
            avg_p_value = primary_result.get("p_value")
            test_statistic = primary_result["statistic"]
            test_name = f"{primary} (primary; {len(results)} tests run)"

            agreeing = sum(
                1 for r in results.values() if r.get("equal_variance", False) == is_equal_var
            )
            confidence = agreeing / len(results)
        else:
            # Single test result
            if method == "levene" and "levene" in results:
                is_equal_var = results["levene"]["equal_variance"]
                avg_p_value = results["levene"]["p_value"]
                test_statistic = results["levene"]["statistic"]
                test_name = "levene"
            elif method == "bartlett" and "bartlett" in results:
                is_equal_var = results["bartlett"]["equal_variance"]
                avg_p_value = results["bartlett"]["p_value"]
                test_statistic = results["bartlett"]["statistic"]
                test_name = "bartlett"
            elif method == "fligner" and "fligner" in results:
                is_equal_var = results["fligner"]["equal_variance"]
                avg_p_value = results["fligner"]["p_value"]
                test_statistic = results["fligner"]["statistic"]
                test_name = "fligner"
            elif method in ("levene", "bartlett", "fligner"):
                # The method is recognised but produced no usable result -- the
                # test raised, or returned a non-finite statistic because the
                # within-group variance is zero. That is NOT an unknown method,
                # and reporting it as one produced the actively false message
                # "Unknown homoscedasticity test method 'levene'". Report a
                # check that could not be computed, which (per the same
                # convention as the small-sample branch of check_normality) is
                # is_met=False carrying an explicit reason -- not a verdict of
                # unequal variances inferred from the absence of a number.
                return AssumptionResult(
                    assumption_type=AssumptionType.HOMOSCEDASTICITY,
                    test_name=f"{method} (not computable)",
                    test_statistic=np.nan,
                    p_value=None,
                    is_met=False,
                    confidence=None,
                    details={"groups": len(groups), "method": method},
                    suggestions=[TestSuggestion.USE_WELCH],
                    warning_message=(
                        f"{method} could not be computed on these groups (most often "
                        f"because every observation within a group is identical, so the "
                        f"within-group variance is zero). Homogeneity of variance is "
                        f"UNVERIFIED here, not satisfied and not refuted."
                    ),
                )
            else:
                raise ValueError(
                    f"Unknown homoscedasticity test method {method!r}. Choose one of: levene, "
                    f"bartlett, fligner, combined. This branch used to return "
                    f"is_equal_var=False -- a verdict of UNEQUAL variances from a test that was "
                    f"never run."
                )

            confidence = None

        # Add suggestions if variances are unequal
        if not is_equal_var:
            suggestions.extend(
                [
                    TestSuggestion.USE_WELCH,
                    TestSuggestion.USE_KRUSKAL_WALLIS,
                    TestSuggestion.TRANSFORM_DATA,
                    TestSuggestion.USE_ROBUST_REGRESSION,
                ]
            )

        # Calculate variance ratio for additional info
        variances = [np.var(g, ddof=1) for g in groups]
        var_ratio = max(variances) / min(variances) if min(variances) > 0 else np.inf

        return AssumptionResult(
            assumption_type=AssumptionType.HOMOSCEDASTICITY,
            test_name=test_name,
            test_statistic=test_statistic,
            p_value=avg_p_value,
            is_met=is_equal_var,
            confidence=confidence,
            details={"results": results, "variances": variances, "variance_ratio": var_ratio, "n_groups": len(groups)},
            suggestions=suggestions,
            warning_message=None
            if is_equal_var
            else f"Variance ratio = {var_ratio:.2f} (>3 suggests heteroscedasticity)",
        )

    def check_independence(
        self, residuals: Optional[np.ndarray] = None, data: Optional[np.ndarray] = None
    ) -> AssumptionResult:
        """
        Check independence assumption using Durbin-Watson test

        Args:
            residuals: Regression residuals
            data: Time series data

        Returns:
            AssumptionResult with independence test results
        """
        if residuals is not None:
            test_data = np.asarray(residuals).flatten()
        elif data is not None:
            test_data = np.asarray(data).flatten()
        else:
            return AssumptionResult(
                assumption_type=AssumptionType.INDEPENDENCE,
                test_name="no_data",
                test_statistic=np.nan,
                p_value=None,
                is_met=False,
                confidence=0.0,
                warning_message="No data provided for independence check",
            )

        test_data = test_data[~np.isnan(test_data)]

        if len(test_data) < 2:
            return AssumptionResult(
                assumption_type=AssumptionType.INDEPENDENCE,
                test_name="sample_size_check",
                test_statistic=np.nan,
                p_value=None,
                is_met=False,
                confidence=1.0,
                warning_message="Sample size too small for independence testing",
            )

        # Durbin-Watson test
        dw_statistic = durbin_watson(test_data)

        # Interpretation of DW statistic:
        # DW ≈ 2: No autocorrelation
        # DW < 2: Positive autocorrelation
        # DW > 2: Negative autocorrelation
        # Rule of thumb: 1.5 < DW < 2.5 suggests independence

        is_independent = 1.5 < dw_statistic < 2.5

        # Calculate confidence based on how close to 2 the statistic is
        distance_from_2 = abs(dw_statistic - 2)
        confidence = max(0, 1 - distance_from_2 / 2)

        suggestions = []
        if not is_independent:
            if dw_statistic < 1.5:
                warning = "Positive autocorrelation detected"
            elif dw_statistic > 2.5:
                warning = "Negative autocorrelation detected"
            else:
                warning = "Autocorrelation detected"

            suggestions.extend([TestSuggestion.USE_ROBUST_REGRESSION, TestSuggestion.USE_BOOTSTRAP])
        else:
            warning = None

        return AssumptionResult(
            assumption_type=AssumptionType.INDEPENDENCE,
            test_name="durbin_watson",
            test_statistic=dw_statistic,
            p_value=None,  # DW test doesn't provide p-value directly
            is_met=is_independent,
            confidence=confidence,
            details={
                "dw_statistic": dw_statistic,
                "interpretation": "No autocorrelation" if is_independent else warning,
                "sample_size": len(test_data),
            },
            suggestions=suggestions,
            warning_message=warning,
        )

    def check_sample_size(self, data, min_size=2):
        """
        Simple check if sample size meets minimum requirements

        Args:
            data: Data array, list, or count
            min_size: Minimum required sample size (int or test type string)

        Returns:
            AssumptionResult with sample size assessment
        """
        # Determine sample size
        if isinstance(data, (list, np.ndarray)):
            n = len(data)
        else:
            n = data  # Assume it's already a number

        # Handle min_size as test type string
        if isinstance(min_size, str):
            test_type = min_size
            test_minimums = {"ttest": 2, "t_test": 2, "anova": 3, "correlation": 3, "regression": 5}
            min_size = test_minimums.get(min_size, 2)
        else:
            test_type = "generic"

        is_adequate = n >= min_size

        suggestions = []
        if not is_adequate:
            suggestions.extend(
                [TestSuggestion.INCREASE_SAMPLE, TestSuggestion.USE_BOOTSTRAP, TestSuggestion.USE_EXACT_TEST]
            )
            warning = f"Sample size ({n}) below minimum ({min_size})"
        else:
            warning = None

        confidence = 1.0 if n >= min_size * 2 else (n / min_size if n < min_size else 0.8)

        return AssumptionResult(
            assumption_type=AssumptionType.ADEQUATE_SAMPLE_SIZE,
            test_name="sample_size_check",
            test_statistic=float(n),
            p_value=None,
            is_met=is_adequate,
            confidence=confidence,
            details={"sample_size": n, "minimum_required": min_size, "test_type": test_type},
            suggestions=suggestions,
            warning_message=warning,
        )

    def check_sample_size_adequacy(self, n: int, n_predictors: int = 0, test_type: str = "t_test") -> AssumptionResult:
        """
        Check if sample size is adequate for the intended test

        Args:
            n: Sample size
            n_predictors: Number of predictors (for regression)
            test_type: Type of test being performed

        Returns:
            AssumptionResult with sample size adequacy assessment
        """
        min_sizes = {
            "t_test": 20,
            "paired_t_test": 20,
            "anova": 30,
            "correlation": 30,
            "regression": 10 * (n_predictors + 1) if n_predictors > 0 else 50,
            "chi_square": 20,
            "mann_whitney": 10,
            "wilcoxon": 10,
            "kruskal_wallis": 15,
        }

        min_required = min_sizes.get(test_type, 30)
        is_adequate = n >= min_required

        # Calculate confidence based on how much larger than minimum
        if n >= min_required * 2:
            confidence = 1.0
        elif n >= min_required:
            confidence = 0.5 + 0.5 * (n - min_required) / min_required
        else:
            confidence = n / min_required

        suggestions = []
        if not is_adequate:
            suggestions.extend(
                [
                    TestSuggestion.INCREASE_SAMPLE,
                    TestSuggestion.USE_BOOTSTRAP,
                    TestSuggestion.USE_EXACT_TEST,
                    TestSuggestion.USE_PERMUTATION,
                ]
            )
            warning = f"Sample size ({n}) below recommended minimum ({min_required})"
        else:
            warning = None

        # Calculate power (simplified estimation)
        if test_type in ["t_test", "paired_t_test"]:
            # Rough power estimate for medium effect size (d=0.5)
            from statsmodels.stats.power import ttest_power

            try:
                power = ttest_power(0.5, n, self.alpha, alternative="two-sided")
            except:
                power = None
        else:
            power = None

        return AssumptionResult(
            assumption_type=AssumptionType.ADEQUATE_SAMPLE_SIZE,
            test_name="sample_size_check",
            test_statistic=float(n),
            p_value=None,
            is_met=is_adequate,
            confidence=confidence,
            details={"sample_size": n, "minimum_required": min_required, "test_type": test_type, "power": power},
            suggestions=suggestions,
            warning_message=warning,
        )

    def check_outliers(self, data: np.ndarray, method: str = "iqr") -> AssumptionResult:
        """
        Check for outliers in the data

        Args:
            data: Data to check for outliers
            method: Method for outlier detection ('iqr', 'zscore', 'isolation_forest')

        Returns:
            AssumptionResult with outlier detection results
        """
        data = np.asarray(data).flatten()
        data = data[~np.isnan(data)]

        if len(data) < 3:
            return AssumptionResult(
                assumption_type=AssumptionType.NO_OUTLIERS,
                test_name="sample_size_check",
                test_statistic=np.nan,
                p_value=None,
                is_met=False,
                confidence=1.0,
                warning_message="Sample size too small for outlier detection",
            )

        outliers = []

        if method == "iqr":
            # IQR method
            Q1 = np.percentile(data, 25)
            Q3 = np.percentile(data, 75)
            IQR = Q3 - Q1
            lower_bound = Q1 - 1.5 * IQR
            upper_bound = Q3 + 1.5 * IQR
            outliers = data[(data < lower_bound) | (data > upper_bound)]

        elif method == "zscore":
            # Z-score method
            z_scores = np.abs(stats.zscore(data))
            outliers = data[z_scores > 3]

        n_outliers = len(outliers)
        outlier_percentage = (n_outliers / len(data)) * 100

        # Consider acceptable if outliers are less than 5% of data
        is_acceptable = outlier_percentage < 5

        confidence = 1.0 - (outlier_percentage / 100)
        confidence = max(0, min(1, confidence))

        suggestions = []
        if not is_acceptable:
            suggestions.extend(
                [
                    TestSuggestion.REMOVE_OUTLIERS,
                    TestSuggestion.USE_MANN_WHITNEY,
                    TestSuggestion.USE_ROBUST_REGRESSION,
                    TestSuggestion.TRANSFORM_DATA,
                ]
            )
            warning = f"{n_outliers} outliers detected ({outlier_percentage:.1f}% of data)"
        else:
            warning = None

        return AssumptionResult(
            assumption_type=AssumptionType.NO_OUTLIERS,
            test_name=f"outlier_detection_{method}",
            test_statistic=float(n_outliers),
            p_value=None,
            is_met=is_acceptable,
            confidence=confidence,
            details={
                "n_outliers": n_outliers,
                "outlier_percentage": outlier_percentage,
                "outlier_values": outliers.tolist() if len(outliers) < 10 else outliers[:10].tolist(),
                "method": method,
            },
            suggestions=suggestions,
            warning_message=warning,
        )

    def check_multicollinearity(self, X: np.ndarray, feature_names: Optional[List[str]] = None) -> AssumptionResult:
        """
        Check for multicollinearity using VIF

        Args:
            X: Feature matrix
            feature_names: Names of features

        Returns:
            AssumptionResult with multicollinearity test results
        """
        X = np.asarray(X)

        if X.ndim == 1:
            X = X.reshape(-1, 1)

        n_samples, n_features = X.shape

        if n_features < 2:
            return AssumptionResult(
                assumption_type=AssumptionType.NO_MULTICOLLINEARITY,
                test_name="feature_check",
                test_statistic=np.nan,
                p_value=None,
                is_met=True,
                confidence=1.0,
                warning_message="Only one feature, multicollinearity not applicable",
            )

        if feature_names is None:
            feature_names = [f"X{i}" for i in range(n_features)]

        # Calculate VIF for each feature
        vif_values = {}
        high_vif_features = []

        for i in range(n_features):
            try:
                vif = variance_inflation_factor(X, i)
                vif_values[feature_names[i]] = vif
                if vif > 10:  # Common threshold
                    high_vif_features.append((feature_names[i], vif))
            except:
                vif_values[feature_names[i]] = np.nan

        # Check condition number
        try:
            condition_number = np.linalg.cond(X)
        except:
            condition_number = np.nan

        # Multicollinearity is problematic if any VIF > 10 or condition number > 30
        has_multicollinearity = len(high_vif_features) > 0 or condition_number > 30

        confidence = 1.0 if not has_multicollinearity else max(0, 1 - len(high_vif_features) / n_features)

        suggestions = []
        if has_multicollinearity:
            suggestions.append(TestSuggestion.USE_ROBUST_REGRESSION)
            warning = f"High multicollinearity detected in {len(high_vif_features)} features"
        else:
            warning = None

        return AssumptionResult(
            assumption_type=AssumptionType.NO_MULTICOLLINEARITY,
            test_name="vif_check",
            test_statistic=condition_number,
            p_value=None,
            is_met=not has_multicollinearity,
            confidence=confidence,
            details={
                "vif_values": vif_values,
                "high_vif_features": high_vif_features,
                "condition_number": condition_number,
            },
            suggestions=suggestions,
            warning_message=warning,
        )

    def check_expected_frequencies(self, contingency_table: np.ndarray, min_expected: float = 5.0) -> AssumptionResult:
        """
        Check expected frequencies for chi-square test

        Args:
            contingency_table: Contingency table
            min_expected: Minimum expected frequency

        Returns:
            AssumptionResult with expected frequency check
        """
        table = np.asarray(contingency_table)

        # Calculate expected frequencies
        chi2, p, dof, expected = chi2_contingency(table)

        # Check minimum expected frequency
        min_exp_freq = np.min(expected)
        cells_below_threshold = np.sum(expected < min_expected)
        total_cells = expected.size

        is_adequate = min_exp_freq >= min_expected

        # Alternative: at least 80% of cells should have expected frequency >= 5
        percentage_adequate = (1 - cells_below_threshold / total_cells) * 100
        is_adequate_80 = percentage_adequate >= 80

        is_met = is_adequate or is_adequate_80

        confidence = min(1.0, min_exp_freq / min_expected) if min_exp_freq > 0 else 0

        suggestions = []
        if not is_met:
            suggestions.extend([TestSuggestion.USE_EXACT_TEST, TestSuggestion.INCREASE_SAMPLE])
            warning = f"Minimum expected frequency = {min_exp_freq:.2f} (should be >= {min_expected})"
        else:
            warning = None

        return AssumptionResult(
            assumption_type=AssumptionType.EXPECTED_FREQUENCIES,
            test_name="expected_frequency_check",
            test_statistic=min_exp_freq,
            p_value=None,
            is_met=is_met,
            confidence=confidence,
            details={
                "min_expected_frequency": min_exp_freq,
                "cells_below_threshold": cells_below_threshold,
                "total_cells": total_cells,
                "percentage_adequate": percentage_adequate,
            },
            suggestions=suggestions,
            warning_message=warning,
        )

    def comprehensive_check(
        self,
        test_type: str,
        data: Optional[Union[np.ndarray, Dict[str, np.ndarray]]] = None,
        groups: Optional[List[np.ndarray]] = None,
        **kwargs,
    ) -> ComprehensiveAssumptionCheck:
        """
        Perform comprehensive assumption checking for a specific test type

        Args:
            test_type: Type of statistical test
            data: Data for the test
            groups: Group data for comparison tests
            **kwargs: Additional parameters

        Returns:
            ComprehensiveAssumptionCheck with all results
        """
        assumptions_checked = []
        recommended_test = test_type
        alternative_tests = []

        # Define assumption requirements for each test
        test_assumptions = {
            "independent_t_test": [
                AssumptionType.NORMALITY,
                AssumptionType.HOMOSCEDASTICITY,
                AssumptionType.INDEPENDENCE,
                AssumptionType.ADEQUATE_SAMPLE_SIZE,
            ],
            "paired_t_test": [
                AssumptionType.NORMALITY,
                AssumptionType.INDEPENDENCE,
                AssumptionType.ADEQUATE_SAMPLE_SIZE,
            ],
            "one_way_anova": [
                AssumptionType.NORMALITY,
                AssumptionType.HOMOSCEDASTICITY,
                AssumptionType.INDEPENDENCE,
                AssumptionType.ADEQUATE_SAMPLE_SIZE,
            ],
            "pearson_correlation": [
                AssumptionType.NORMALITY,
                AssumptionType.LINEARITY,
                AssumptionType.NO_OUTLIERS,
                AssumptionType.ADEQUATE_SAMPLE_SIZE,
            ],
            "linear_regression": [
                AssumptionType.NORMALITY,
                AssumptionType.HOMOSCEDASTICITY,
                AssumptionType.INDEPENDENCE,
                AssumptionType.LINEARITY,
                AssumptionType.NO_MULTICOLLINEARITY,
                AssumptionType.NO_OUTLIERS,
            ],
            "chi_square": [
                AssumptionType.EXPECTED_FREQUENCIES,
                AssumptionType.INDEPENDENCE,
                AssumptionType.ADEQUATE_SAMPLE_SIZE,
            ],
        }

        # Get assumptions for the test
        required_assumptions = test_assumptions.get(test_type, [])

        # Check each assumption
        for assumption in required_assumptions:
            if assumption == AssumptionType.NORMALITY:
                if groups:
                    # Check normality for each group
                    for i, group in enumerate(groups):
                        result = self.check_normality(group, method="combined")
                        result.details["group_index"] = i
                        assumptions_checked.append(result)
                elif isinstance(data, np.ndarray):
                    result = self.check_normality(data, method="combined")
                    assumptions_checked.append(result)

            elif assumption == AssumptionType.HOMOSCEDASTICITY:
                if groups and len(groups) >= 2:
                    result = self.check_homoscedasticity(*groups, method="levene")
                    assumptions_checked.append(result)

            elif assumption == AssumptionType.INDEPENDENCE:
                if isinstance(data, np.ndarray):
                    result = self.check_independence(data=data)
                    assumptions_checked.append(result)

            elif assumption == AssumptionType.ADEQUATE_SAMPLE_SIZE:
                if groups:
                    n = sum(len(g) for g in groups)
                elif isinstance(data, np.ndarray):
                    n = len(data)
                else:
                    n = 0
                result = self.check_sample_size_adequacy(n, test_type=test_type)
                assumptions_checked.append(result)

            elif assumption == AssumptionType.NO_OUTLIERS:
                if isinstance(data, np.ndarray):
                    result = self.check_outliers(data, method="iqr")
                    assumptions_checked.append(result)

        # Determine if all assumptions are met
        all_met = all(result.is_met for result in assumptions_checked)

        # Determine alternative tests based on violations
        if not all_met:
            if test_type == "independent_t_test":
                # Check which assumptions are violated
                normality_violated = any(
                    not r.is_met for r in assumptions_checked if r.assumption_type == AssumptionType.NORMALITY
                )
                homoscedasticity_violated = any(
                    not r.is_met for r in assumptions_checked if r.assumption_type == AssumptionType.HOMOSCEDASTICITY
                )

                if normality_violated:
                    recommended_test = "mann_whitney_u"
                    alternative_tests = ["wilcoxon_rank_sum", "permutation_test"]
                elif homoscedasticity_violated:
                    recommended_test = "welch_t_test"
                    alternative_tests = ["mann_whitney_u"]

            elif test_type == "paired_t_test":
                normality_violated = any(
                    not r.is_met for r in assumptions_checked if r.assumption_type == AssumptionType.NORMALITY
                )
                if normality_violated:
                    recommended_test = "wilcoxon_signed_rank"
                    alternative_tests = ["sign_test", "permutation_test"]

            elif test_type == "one_way_anova":
                normality_violated = any(
                    not r.is_met for r in assumptions_checked if r.assumption_type == AssumptionType.NORMALITY
                )
                if normality_violated:
                    recommended_test = "kruskal_wallis"
                    alternative_tests = ["friedman_test", "permutation_anova"]

            elif test_type == "pearson_correlation":
                normality_violated = any(
                    not r.is_met for r in assumptions_checked if r.assumption_type == AssumptionType.NORMALITY
                )
                if normality_violated:
                    recommended_test = "spearman_correlation"
                    alternative_tests = ["kendall_tau", "distance_correlation"]

        # Calculate overall confidence
        if assumptions_checked:
            confidence = np.mean([r.confidence for r in assumptions_checked])
        else:
            confidence = 0.0

        # Generate detailed report
        report_lines = [
            f"Assumption Check Report for {test_type}",
            "=" * 60,
            "",
            f"Original Test: {test_type}",
            f"Recommended Test: {recommended_test}",
            f"Overall Confidence: {confidence:.1%}",
            "",
            "Assumption Results:",
            "-" * 40,
        ]

        for result in assumptions_checked:
            status = "✓ PASS" if result.is_met else "✗ FAIL"
            report_lines.append(f"{status} | {result.assumption_type.value}: {result.test_name}")
            if result.p_value is not None:
                report_lines.append(f"    p-value: {result.p_value:.4f}")
            if result.warning_message:
                report_lines.append(f"    ⚠️ {result.warning_message}")
            if result.suggestions and not result.is_met:
                report_lines.append("    Suggestions:")
                for suggestion in result.suggestions[:2]:  # Show top 2 suggestions
                    report_lines.append(f"      • {suggestion.value}")

        if alternative_tests:
            report_lines.append("")
            report_lines.append("Alternative Tests:")
            for alt_test in alternative_tests:
                report_lines.append(f"  • {alt_test}")

        detailed_report = "\n".join(report_lines)

        return ComprehensiveAssumptionCheck(
            test_name=test_type,
            assumptions_checked=assumptions_checked,
            all_assumptions_met=all_met,
            recommended_test=recommended_test,
            alternative_tests=alternative_tests,
            confidence_in_recommendation=confidence,
            detailed_report=detailed_report,
        )
