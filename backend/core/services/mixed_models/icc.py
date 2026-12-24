"""
Intraclass Correlation Coefficient (ICC) Module
================================================

Calculates ICC for multilevel/hierarchical data to assess
the proportion of variance at different levels.

ICC Types (Shrout & Fleiss, 1979):
- ICC(1,1): One-way random effects, single rater
- ICC(1,k): One-way random effects, average of k raters
- ICC(2,1): Two-way random effects, single rater
- ICC(2,k): Two-way random effects, average of k raters
- ICC(3,1): Two-way mixed effects, single rater
- ICC(3,k): Two-way mixed effects, average of k raters

How the coefficient and its interval are computed here:
- The coefficient is built from estimated variance components, and an estimate that comes out
  negative is set to zero. The coefficient is therefore never negative, and ICC(2,1) and ICC(2,k)
  equal ICC(3,1) and ICC(3,k) whenever the raters' means differ by less than chance would make
  them. Shrout and Fleiss's formulas, and packages that follow them, do not do this: where a
  component is negative their coefficient differs from the one returned here.
- The interval is the one Shrout and Fleiss (1979) and McGraw and Wong (1996) give for each form,
  computed from the mean squares. It is the interval of the population coefficient and is not
  truncated: its lower bound can be negative, and for average measures below -1.

Interpretation (Cicchetti, 1994):
- < 0.40: Poor
- 0.40 - 0.59: Fair
- 0.60 - 0.74: Good
- 0.75 - 1.00: Excellent

References:
    Shrout, P. E., & Fleiss, J. L. (1979). Intraclass correlations:
    Uses in assessing rater reliability. Psychological Bulletin, 86(2), 420.

    McGraw, K. O., & Wong, S. P. (1996). Forming inferences about some
    intraclass correlation coefficients. Psychological Methods, 1(1), 30.

    Cicchetti, D. V. (1994). Guidelines, criteria, and rules of thumb for
    evaluating normed and standardized assessment instruments in psychology.
    Psychological Assessment, 6(4), 284.

Created: December 26, 2025
"""

from dataclasses import dataclass
from typing import Dict, Any, Optional, Tuple, Union
import numpy as np
from scipy import stats
import pandas as pd


# ICC type definitions
ICC_TYPES = {
    "ICC(1,1)": {
        "name": "One-way random, single measures",
        "description": "Each subject rated by different random raters",
        "use_case": "Inter-rater reliability with different raters per subject",
    },
    "ICC(1,k)": {
        "name": "One-way random, average measures",
        "description": "Average of k ratings from different random raters",
        "use_case": "Reliability of mean ratings when raters vary",
    },
    "ICC(2,1)": {
        "name": "Two-way random, single measures",
        "description": "Each subject rated by same random raters",
        "use_case": "Absolute agreement, single rater, generalizable",
    },
    "ICC(2,k)": {
        "name": "Two-way random, average measures",
        "description": "Average of ratings from same random raters",
        "use_case": "Absolute agreement, average of k raters, generalizable",
    },
    "ICC(3,1)": {
        "name": "Two-way mixed, single measures",
        "description": "Specific raters, consistency only",
        "use_case": "Consistency of single rater, not generalizable",
    },
    "ICC(3,k)": {
        "name": "Two-way mixed, average measures",
        "description": "Average ratings, specific raters, consistency",
        "use_case": "Consistency of mean ratings, not generalizable",
    },
}

# Interpretation thresholds (Cicchetti, 1994)
ICC_INTERPRETATION = [
    (0.75, "excellent", "Excellent reliability"),
    (0.60, "good", "Good reliability"),
    (0.40, "fair", "Fair reliability"),
    (0.00, "poor", "Poor reliability"),
    (float("-inf"), "negative", "Negative ICC - systematic disagreement"),
]


@dataclass
class ICCResult:
    """Result of ICC calculation."""

    icc_type: str
    icc_value: Optional[float]
    ci_lower: Optional[float]
    ci_upper: Optional[float]
    f_value: Optional[float]
    df_between: Optional[int]
    df_within: Optional[int]
    p_value: Optional[float]

    # Variance components
    variance_between: Optional[float]
    variance_within: Optional[float]
    variance_total: Optional[float]

    # Interpretation
    interpretation: str
    interpretation_label: str

    # Design effect
    design_effect: Optional[float]
    effective_sample_size: Optional[float]

    # Raw data info
    n_subjects: int
    n_raters: int

    # Why there is no coefficient, when there is none ("not evaluated: ..."); None otherwise.
    not_evaluated: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API response."""

        def rounded(value, digits):
            return None if value is None else round(value, digits)

        return {
            "icc_type": self.icc_type,
            "icc_value": rounded(self.icc_value, 4),
            "confidence_interval": {"lower": rounded(self.ci_lower, 4), "upper": rounded(self.ci_upper, 4), "level": 0.95},
            "f_test": {
                "f_value": rounded(self.f_value, 4),
                "df_between": self.df_between,
                "df_within": self.df_within,
                "p_value": None if self.p_value is None else float(self.p_value),
            },
            "variance_components": {
                "between_groups": rounded(self.variance_between, 6),
                "within_groups": rounded(self.variance_within, 6),
                "total": rounded(self.variance_total, 6),
                "proportion_between": rounded(self.icc_value, 4),
            },
            "interpretation": {"label": self.interpretation_label, "description": self.interpretation},
            "design_effect": rounded(self.design_effect, 4),
            "effective_sample_size": rounded(self.effective_sample_size, 2),
            "sample_info": {"n_subjects": self.n_subjects, "n_raters": self.n_raters},
            "not_evaluated": self.not_evaluated,
        }


def _icc_not_evaluated(icc_type: str, n_subjects: int, n_raters: int, reason: str) -> ICCResult:
    """The result for ratings on which the coefficient cannot be computed: no number anywhere."""
    return ICCResult(
        icc_type=icc_type,
        icc_value=None,
        ci_lower=None,
        ci_upper=None,
        f_value=None,
        df_between=None,
        df_within=None,
        p_value=None,
        variance_between=None,
        variance_within=None,
        variance_total=None,
        interpretation=f"Not evaluated: {reason}",
        interpretation_label="not_evaluated",
        design_effect=None,
        effective_sample_size=None,
        n_subjects=int(n_subjects),
        n_raters=int(n_raters),
        not_evaluated=f"not evaluated: {reason}",
    )


def calculate_icc(
    data: Union[np.ndarray, pd.DataFrame],
    icc_type: str = "ICC(2,1)",
    confidence_level: float = 0.95,
    subjects_col: str = None,
    raters_col: str = None,
    values_col: str = None,
) -> ICCResult:
    """
    Calculate Intraclass Correlation Coefficient.

    Args:
        data: Either a 2D array (subjects x raters) or DataFrame with
              subjects, raters, and values columns
        icc_type: Type of ICC ('ICC(1,1)', 'ICC(2,1)', 'ICC(3,1)', etc.)
        confidence_level: Confidence level for CI (default: 0.95)
        subjects_col: Column name for subjects (if DataFrame)
        raters_col: Column name for raters (if DataFrame)
        values_col: Column name for values (if DataFrame)

    Returns:
        ICCResult with ICC value and related statistics

    Raises:
        ValueError: If invalid ICC type or data format
    """
    if icc_type not in ICC_TYPES:
        valid_types = ", ".join(ICC_TYPES.keys())
        raise ValueError(f"Invalid ICC type: {icc_type}. Valid types: {valid_types}")

    # Convert data to matrix format
    if isinstance(data, pd.DataFrame):
        if subjects_col and raters_col and values_col:
            # Pivot to matrix format
            matrix = data.pivot(index=subjects_col, columns=raters_col, values=values_col).values
        else:
            matrix = data.values
    else:
        matrix = np.asarray(data)

    # A rating that is absent, empty or not a number is a missing rating.
    matrix = pd.DataFrame(matrix).apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    n, k = matrix.shape  # n subjects, k raters/measurements

    # The mean squares below need every subject rated by every rater. With one rating missing
    # they are NaN, and the coefficient was reported as NaN inside an interval of [1, 1].
    missing = int(np.isnan(matrix).sum())
    if missing:
        return _icc_not_evaluated(
            icc_type,
            n,
            k,
            f"{missing} of the {matrix.size} ratings are missing or not numbers; "
            "this coefficient needs every subject rated by every rater",
        )
    if n < 2 or k < 2:
        return _icc_not_evaluated(
            icc_type, n, k, f"the coefficient needs two or more subjects and two or more raters ({n} and {k} given)"
        )

    # Calculate mean squares
    grand_mean = np.mean(matrix)
    subject_means = np.mean(matrix, axis=1)
    rater_means = np.mean(matrix, axis=0)

    # Sum of squares
    ss_total = np.sum((matrix - grand_mean) ** 2)
    ss_between = k * np.sum((subject_means - grand_mean) ** 2)
    ss_within = ss_total - ss_between

    # For two-way models, partition within-subject variance
    ss_raters = n * np.sum((rater_means - grand_mean) ** 2)
    ss_residual = ss_within - ss_raters

    # Degrees of freedom
    df_between = n - 1
    df_within = n * (k - 1)
    df_raters = k - 1
    df_residual = (n - 1) * (k - 1)

    # Mean squares
    ms_between = ss_between / df_between
    ms_within = ss_within / df_within
    ms_raters = ss_raters / df_raters if df_raters > 0 else 0
    ms_residual = ss_residual / df_residual if df_residual > 0 else 0

    # Calculate ICC based on type
    if icc_type.startswith("ICC(1"):
        # One-way random effects
        icc, f_value, var_between, var_within = _icc_one_way(ms_between, ms_within, n, k, icc_type.endswith("k)"))
        df1, df2 = df_between, df_within

    elif icc_type.startswith("ICC(2"):
        # Two-way random effects (absolute agreement)
        icc, f_value, var_between, var_within = _icc_two_way_random(
            ms_between, ms_residual, ms_raters, n, k, icc_type.endswith("k)")
        )
        df1, df2 = df_between, df_residual

    else:  # ICC(3,*)
        # Two-way mixed effects (consistency)
        icc, f_value, var_between, var_within = _icc_two_way_mixed(
            ms_between, ms_residual, n, k, icc_type.endswith("k)")
        )
        df1, df2 = df_between, df_residual

    if not np.isfinite(icc):
        return _icc_not_evaluated(icc_type, n, k, "the coefficient is not defined on these ratings (they do not vary)")

    # Calculate p-value
    p_value = stats.f.sf(f_value, df1, df2)

    # Calculate confidence interval
    ci_lower, ci_upper = _calculate_icc_ci(icc_type, n, k, confidence_level, ms_between, ms_within, ms_raters, ms_residual)

    # Interpretation
    interpretation_label, interpretation = _interpret_icc(icc)

    # Design effect (Kish, 1965)
    avg_cluster_size = k
    design_effect = 1 + (avg_cluster_size - 1) * icc if icc > 0 else 1
    effective_n = (n * k) / design_effect if design_effect > 0 else n * k

    return ICCResult(
        icc_type=icc_type,
        icc_value=float(icc),
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        f_value=float(f_value),
        df_between=int(df1),
        df_within=int(df2),
        p_value=float(p_value),
        variance_between=float(var_between),
        variance_within=float(var_within),
        variance_total=float(var_between + var_within),
        interpretation=interpretation,
        interpretation_label=interpretation_label,
        design_effect=float(design_effect),
        effective_sample_size=float(effective_n),
        n_subjects=int(n),
        n_raters=int(k),
    )


def _icc_one_way(
    ms_between: float, ms_within: float, n: int, k: int, average: bool
) -> Tuple[float, float, float, float]:
    """Calculate one-way random effects ICC."""
    # Variance components
    var_within = ms_within
    var_between = (ms_between - ms_within) / k
    var_between = max(0, var_between)  # Can't be negative

    if average:
        # ICC(1,k)
        icc = var_between / (var_between + var_within / k)
    else:
        # ICC(1,1)
        icc = var_between / (var_between + var_within)

    f_value = ms_between / ms_within

    return icc, f_value, var_between, var_within


def _icc_two_way_random(
    ms_between: float, ms_residual: float, ms_raters: float, n: int, k: int, average: bool
) -> Tuple[float, float, float, float]:
    """Calculate two-way random effects ICC (absolute agreement)."""
    # Variance components
    var_residual = ms_residual
    var_between = (ms_between - ms_residual) / k
    var_between = max(0, var_between)
    var_raters = (ms_raters - ms_residual) / n
    var_raters = max(0, var_raters)

    if average:
        # ICC(2,k)
        icc = var_between / (var_between + (var_raters + var_residual) / k)
    else:
        # ICC(2,1)
        icc = var_between / (var_between + var_raters + var_residual)

    f_value = ms_between / ms_residual

    return icc, f_value, var_between, var_residual


def _icc_two_way_mixed(
    ms_between: float, ms_residual: float, n: int, k: int, average: bool
) -> Tuple[float, float, float, float]:
    """Calculate two-way mixed effects ICC (consistency)."""
    # Variance components
    var_residual = ms_residual
    var_between = (ms_between - ms_residual) / k
    var_between = max(0, var_between)

    if average:
        # ICC(3,k)
        icc = var_between / (var_between + var_residual / k)
    else:
        # ICC(3,1)
        icc = var_between / (var_between + var_residual)

    f_value = ms_between / ms_residual

    return icc, f_value, var_between, var_residual


def _calculate_icc_ci(
    icc_type: str, n: int, k: int, confidence_level: float,
    ms_between: float, ms_within: float, ms_raters: float, ms_residual: float,
) -> Tuple[Optional[float], Optional[float]]:
    """The interval of one ICC form, from the mean squares (Shrout and Fleiss 1979; McGraw and Wong 1996).

    Every form has its own interval. (All six used to get the single-measures interval of the
    one-way or of the mixed model: an average-measures coefficient of 0.95 was printed with an
    interval of [0.62, 0.97], and on Shrout and Fleiss's own table ICC(2,1) = 0.29 was printed
    with [0.34, 0.95], an interval that does not contain it.)

    A bound that cannot be computed is None.
    """
    alpha = 1 - confidence_level
    average = icc_type.endswith("k)")
    try:
        with np.errstate(all="ignore"):
            if icc_type.startswith("ICC(2"):
                # Two-way random, absolute agreement. The denominator's degrees of freedom are
                # Satterthwaite's, which need the coefficient as Shrout and Fleiss define it.
                rho = (ms_between - ms_residual) / (ms_between + (k - 1) * ms_residual + k * (ms_raters - ms_residual) / n)
                f_raters = ms_raters / ms_residual
                b = n * (1 + (k - 1) * rho) - k * rho
                v = ((k - 1) * (n - 1) * (k * rho * f_raters + b) ** 2
                     / ((n - 1) * k ** 2 * rho ** 2 * f_raters ** 2 + b ** 2))
                f_u = stats.f.ppf(1 - alpha / 2, n - 1, v)
                f_l = stats.f.ppf(1 - alpha / 2, v, n - 1)
                other = k * ms_raters + (k * n - k - n) * ms_residual
                lower = n * (ms_between - f_u * ms_residual) / (f_u * other + n * ms_between)
                upper = n * (f_l * ms_between - ms_residual) / (other + n * f_l * ms_between)
                if average:
                    lower, upper = lower * k / (1 + lower * (k - 1)), upper * k / (1 + upper * (k - 1))
            else:
                # One-way random: against the within-subject mean square. Two-way mixed: against the residual.
                error, df_error = (ms_within, n * (k - 1)) if icc_type.startswith("ICC(1") else (ms_residual, (n - 1) * (k - 1))
                f_value = ms_between / error
                f_l = f_value / stats.f.ppf(1 - alpha / 2, n - 1, df_error)
                f_u = f_value * stats.f.ppf(1 - alpha / 2, df_error, n - 1)
                if average:
                    lower, upper = 1 - 1 / f_l, 1 - 1 / f_u
                else:
                    lower, upper = (f_l - 1) / (f_l + k - 1), (f_u - 1) / (f_u + k - 1)
    except ZeroDivisionError:
        return None, None

    # A bound that is not a number stays missing. (`max(-1, min(1, nan))` is 1, so an interval that
    # could not be computed used to come out as [1, 1].) A bound is not cut off at -1 either: for
    # average measures the formula goes below it, and -1 would be a number nobody computed.
    def number(value):
        return float(value) if np.isfinite(value) else None

    return number(lower), number(upper)


def _interpret_icc(icc: float) -> Tuple[str, str]:
    """Interpret ICC value using Cicchetti (1994) guidelines."""
    for threshold, label, description in ICC_INTERPRETATION:
        if icc >= threshold:
            return label, description
    return "unknown", "Unable to interpret"


def icc_one_way_random(data: np.ndarray, average: bool = False, confidence_level: float = 0.95) -> ICCResult:
    """
    Convenience function for one-way random effects ICC.

    Args:
        data: Matrix of ratings (subjects x raters)
        average: If True, calculate ICC(1,k); otherwise ICC(1,1)
        confidence_level: Confidence level for CI

    Returns:
        ICCResult
    """
    icc_type = "ICC(1,k)" if average else "ICC(1,1)"
    return calculate_icc(data, icc_type=icc_type, confidence_level=confidence_level)


def icc_two_way_random(data: np.ndarray, average: bool = False, confidence_level: float = 0.95) -> ICCResult:
    """
    Convenience function for two-way random effects ICC (absolute agreement).

    Args:
        data: Matrix of ratings (subjects x raters)
        average: If True, calculate ICC(2,k); otherwise ICC(2,1)
        confidence_level: Confidence level for CI

    Returns:
        ICCResult
    """
    icc_type = "ICC(2,k)" if average else "ICC(2,1)"
    return calculate_icc(data, icc_type=icc_type, confidence_level=confidence_level)


def icc_two_way_mixed(data: np.ndarray, average: bool = False, confidence_level: float = 0.95) -> ICCResult:
    """
    Convenience function for two-way mixed effects ICC (consistency).

    Args:
        data: Matrix of ratings (subjects x raters)
        average: If True, calculate ICC(3,k); otherwise ICC(3,1)
        confidence_level: Confidence level for CI

    Returns:
        ICCResult
    """
    icc_type = "ICC(3,k)" if average else "ICC(3,1)"
    return calculate_icc(data, icc_type=icc_type, confidence_level=confidence_level)


def calculate_design_effect(icc: float, cluster_size: float) -> Dict[str, float]:
    """
    Calculate design effect for clustered data.

    The design effect (DEFF) indicates how much larger a sample
    needs to be compared to simple random sampling.

    DEFF = 1 + (n_cluster - 1) * ICC

    Args:
        icc: Intraclass correlation coefficient
        cluster_size: Average cluster size

    Returns:
        Dictionary with design effect and effective sample size info
    """
    if icc < 0:
        icc = 0  # Treat negative ICC as 0 for design effect

    deff = 1 + (cluster_size - 1) * icc

    return {
        "design_effect": round(deff, 4),
        "icc": round(icc, 4),
        "cluster_size": cluster_size,
        "variance_inflation": round(deff, 4),
        "effective_sample_ratio": round(1 / deff, 4),
        "interpretation": _interpret_design_effect(deff),
    }


def _interpret_design_effect(deff: float) -> str:
    """Interpret design effect value."""
    if deff < 1.2:
        return "Minimal clustering effect - standard methods may be appropriate"
    elif deff < 2.0:
        return "Moderate clustering - consider multilevel analysis"
    elif deff < 4.0:
        return "Substantial clustering - multilevel analysis recommended"
    else:
        return "Strong clustering - multilevel analysis essential"


def icc_for_multilevel_decision(data: np.ndarray, grouping: np.ndarray = None) -> Dict[str, Any]:
    """
    Calculate ICC to help decide if multilevel modeling is needed.

    Rule of thumb: ICC > 0.05-0.10 suggests multilevel modeling is appropriate.

    Args:
        data: Outcome variable values
        grouping: Group membership for each observation

    Returns:
        Dictionary with ICC and decision guidance
    """
    if grouping is None:
        raise ValueError("grouping variable required for multilevel ICC")

    # Create matrix format from long data
    unique_groups = np.unique(grouping)
    n_groups = len(unique_groups)

    # Calculate between and within variance
    grand_mean = np.mean(data)

    ss_between = 0
    ss_within = 0
    total_n = 0

    group_sizes = []
    for group in unique_groups:
        group_data = data[grouping == group]
        group_mean = np.mean(group_data)
        group_n = len(group_data)
        group_sizes.append(group_n)

        ss_between += group_n * (group_mean - grand_mean) ** 2
        ss_within += np.sum((group_data - group_mean) ** 2)
        total_n += group_n

    # Mean squares
    ms_between = ss_between / (n_groups - 1)
    ms_within = ss_within / (total_n - n_groups)

    # Harmonic mean of group sizes
    n_harmonic = n_groups / np.sum(1 / np.array(group_sizes))

    # Variance components
    var_within = ms_within
    var_between = (ms_between - ms_within) / n_harmonic
    var_between = max(0, var_between)

    # ICC. With zero total variance -- every observation identical -- this is 0/0. It used to
    # be reported as 0, which is the specific claim "there is no clustering whatsoever", i.e.
    # that observations within a group are no more alike than observations across groups. From
    # data in which every observation is the same number, and which therefore says nothing about
    # clustering either way.
    total_variance = var_between + var_within
    if total_variance <= 0:
        raise ValueError(
            "The intraclass correlation is undefined here: the total variance is zero (every "
            "observation is identical), so ICC = 0/0."
        )

    icc = var_between / total_variance

    # Decision guidance
    if icc < 0.05:
        decision = "Low ICC suggests single-level analysis may be sufficient"
        recommendation = "Consider standard regression, but verify with LRT"
    elif icc < 0.10:
        decision = "Moderate ICC suggests borderline need for multilevel"
        recommendation = "Fit both models and compare with likelihood ratio test"
    elif icc < 0.25:
        decision = "Substantial ICC indicates multilevel modeling appropriate"
        recommendation = "Use multilevel model to account for clustering"
    else:
        decision = "High ICC strongly indicates nested structure"
        recommendation = "Multilevel modeling essential - ignoring clustering would inflate Type I error"

    avg_cluster_size = np.mean(group_sizes)
    design_effect = 1 + (avg_cluster_size - 1) * icc

    return {
        "icc": round(icc, 4),
        "variance_between": round(var_between, 6),
        "variance_within": round(var_within, 6),
        "n_groups": n_groups,
        "n_observations": total_n,
        "avg_group_size": round(avg_cluster_size, 2),
        "design_effect": round(design_effect, 4),
        "decision": decision,
        "recommendation": recommendation,
        "multilevel_needed": icc >= 0.05,
    }
