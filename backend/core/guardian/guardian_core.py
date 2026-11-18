"""
Statistical Guardian Core System
================================
Automatic assumption validation system that helps prevent statistical errors.
Validates assumptions before analysis and provides actionable recommendations.
"""

import numpy as np
import pandas as pd
from scipy import stats
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import getcontext
import warnings

# Import visualization and effect size modules
from .visualization_generator import VisualizationGenerator
from .outcomes import Reason, Status, CheckOutcome, outcome_from_legacy
from . import procedures
from .p_values import p_clause
from .effect_size_calculator import EffectSizeCalculator

# Set precision for high-accuracy calculations
getcontext().prec = 50

# Input guards for the assumption checks. The guard is on the INPUT, not on what SciPy returns
# for degenerate data: `shapiro` on a constant sample gives (1.0, 1.0) on SciPy 1.17 and
# (nan, nan) on 1.18, and W = 0.75 with p = 0 for a triplicate that contains one tie.
MIN_N_NORMALITY = 3          # Shapiro-Wilk is undefined below 3
MIN_DISTINCT_NORMALITY = 3   # below this, W reflects the tie pattern and not the shape
MIN_N_VARIANCE = 3           # the median-centred Levene test is degenerate at n = 2
MIN_N_LINEARITY = 3          # a line fits two points exactly
MIN_N_HOMOSCEDASTICITY = 10  # the Breusch-Pagan test is not run below this
MIN_N_LAG1 = 10              # the lag-1 autocorrelation is not computed on a shorter series


def _normality_guard(values) -> Optional[Tuple[Reason, str]]:
    """Why normality cannot be assessed on this sample, or None when it can."""
    x = np.asarray(values, dtype=float).ravel()
    if x.size < MIN_N_NORMALITY:
        return Reason.TOO_FEW_OBSERVATIONS, f"n = {x.size} is below {MIN_N_NORMALITY}"
    # One rule for "no variation" and for "how many different values": a tolerance, never an exact
    # comparison. 0.1 + 0.2 and 0.3 are one value.
    from .router import _distinct, _flat

    if _flat(x):
        return Reason.ZERO_VARIANCE, "all values are identical"
    distinct = _distinct(x)
    if distinct < MIN_DISTINCT_NORMALITY:
        return Reason.HEAVILY_TIED, f"only {distinct} distinct values"
    return None


class GuardianInputError(ValueError):
    """
    The data handed to the Guardian cannot be validated at all.

    Raised instead of returning a GuardianReport, because a report is a
    *certificate*: it carries ``can_proceed`` and ``confidence_score``, and
    every consumer in this repo reads those two fields without asking whether
    the underlying checks were computable. There is no honest value for either
    field when a group has fewer than two observations -- the sample variance,
    the IQR and the z-score are all undefined or 0/0 -- so the only way to keep
    a caller from acting on a confident-looking report built on unvalidatable
    data is to produce no report at all.

    Subclasses ValueError so existing ``except ValueError`` / ``except
    Exception`` handlers keep working.
    """


class UnknownTestTypeError(ValueError):
    """
    The Guardian was asked to validate a test it does not recognise.

    Previously an unrecognised ``test_type`` produced an empty requirement
    list, which meant zero assumption checks, zero violations and
    ``confidence_score = 1.0`` -- the platform's most damaging possible failure
    mode, since "validation is the default, not an opt-in" is the whole claim.
    A plausible-looking but unmapped string (``"correlation"``,
    ``"pearson_correlation"``) must therefore fail loudly.

    Subclasses ValueError so existing handlers keep working.
    """


# Severity-based penalty weights for confidence scoring
# Critical violations are penalized 3x, warnings 2x, minor issues 1x
# This reflects the relative impact of each violation type on analysis validity
SEVERITY_WEIGHTS = {
    "critical": 3.0,  # Severe violations that invalidate results
    "warning": 2.0,  # Moderate issues requiring attention
    "minor": 1.0,  # Small concerns, usually acceptable
}

# Methodological citations for Guardian assumption checks and recommendations.
# Each entry maps to a seminal paper or textbook that justifies the check.
GUARDIAN_CITATIONS = {
    "normality_robust_large_n": {
        "text": (
            "Lumley, T., Diehr, P., Emerson, S., & Chen, L. (2002). "
            "The importance of the normality assumption in large public "
            "health data sets."
        ),
        "journal": "Annual Review of Public Health, 23, 151-169",
        "key_finding": (
            "For N>30, parametric tests are robust to non-normality "
            "due to CLT"
        ),
    },
    "anova_robust_balanced": {
        "text": (
            "Box, G. E. P. (1954). Some theorems on quadratic forms "
            "applied in the study of analysis of variance problems."
        ),
        "journal": "Annals of Mathematical Statistics, 25(3), 290-302",
        "key_finding": (
            "ANOVA is robust to variance heterogeneity with balanced "
            "group sizes"
        ),
    },
    "welch_vs_student": {
        "text": (
            "Delacre, M., Lakens, D., & Leys, C. (2017). Why "
            "psychologists should by default use Welch's t-test "
            "instead of Student's t-test."
        ),
        "journal": (
            "International Review of Social Psychology, 30(1), 92-101"
        ),
        "key_finding": (
            "Welch's t-test should be the default as it performs "
            "well even with equal variances"
        ),
    },
    "boneau_ttest_robust": {
        "text": (
            "Boneau, C. A. (1960). The effects of violations of "
            "assumptions underlying the t test."
        ),
        "journal": "Psychological Bulletin, 57(1), 49-64",
        "key_finding": (
            "t-test is robust to moderate non-normality, especially "
            "with equal sample sizes"
        ),
    },
    "kruskal_alternative": {
        "text": (
            "Kruskal, W. H., & Wallis, W. A. (1952). Use of ranks "
            "in one-criterion variance analysis."
        ),
        "journal": (
            "Journal of the American Statistical Association, "
            "47(260), 583-621"
        ),
        "key_finding": (
            "Non-parametric alternative when ANOVA assumptions are "
            "severely violated"
        ),
    },
    "shapiro_wilk_test": {
        "text": (
            "Shapiro, S. S., & Wilk, M. B. (1965). An analysis of "
            "variance test for normality."
        ),
        "journal": "Biometrika, 52(3-4), 591-611",
        "key_finding": (
            "Gold standard normality test for small to moderate "
            "samples"
        ),
    },
    "levene_test": {
        "text": (
            "Levene, H. (1960). Robust tests for equality of "
            "variances."
        ),
        "journal": (
            "Contributions to Probability and Statistics, 278-292"
        ),
        "key_finding": "Robust test for variance homogeneity",
    },
    "bootstrap_ci": {
        "text": (
            "Efron, B., & Tibshirani, R. J. (1993). An Introduction "
            "to the Bootstrap."
        ),
        "journal": "Chapman & Hall/CRC",
        "key_finding": (
            "Bootstrap provides valid confidence intervals without "
            "distributional assumptions"
        ),
    },
}


@dataclass
class GuardianAuditEntry:
    """Single audit trail entry for a Guardian check."""

    timestamp: str  # ISO 8601 format
    assumption: str
    test_performed: str
    # "pass", "violation", "not_evaluable" (the check applies but could not be computed on these
    # data), "not_applicable", "skipped" (no validator), "not_performed"
    result: str
    severity: str  # "critical", "warning", "minor", "none"
    p_value: Optional[float] = None
    context_adjustment: Optional[str] = None
    citation: Optional[str] = None


@dataclass
class AssumptionViolation:
    """Represents a violation of statistical assumptions"""

    assumption: str
    test_name: str
    severity: str  # 'critical', 'warning', 'minor'
    p_value: Optional[float]
    statistic: Optional[float]
    message: str
    recommendation: str
    visual_evidence: Optional[Dict[str, Any]] = None


@dataclass
class GuardianReport:
    """Complete Guardian assessment report"""

    test_type: str
    data_summary: Dict[str, Any]
    assumptions_checked: List[str]
    violations: List[AssumptionViolation]
    can_proceed: bool
    alternative_tests: List[str]
    # None when a check that applies could not be evaluated: a score over part of the checks would
    # be unearned. `not_evaluable` lists those checks.
    confidence_score: Optional[float]
    visual_evidence: Dict[str, Any]
    effect_size_report: Optional[Dict[str, Any]] = None
    audit_trail: List[GuardianAuditEntry] = field(default_factory=list)
    context_adjustments_applied: bool = False
    # Checks reported for information only, never as violations (Welch's variance check).
    information: List[Dict[str, Any]] = field(default_factory=list)
    # Checks that apply to this analysis but could not be computed on these data (a non-finite
    # p-value or statistic). Never counted as satisfied, never as a violation.
    not_evaluable: List[Dict[str, Any]] = field(default_factory=list)
    # The procedure whose assumptions were checked: a key of core/guardian/procedures.py.
    procedure: Optional[str] = None
    # What the router decided (None for a test type that is not a procedure of the registry).
    # status: "clear", "caveats", "unverified" (the test runs) or "blocked" (it does not).
    status: Optional[str] = None
    requested: Optional[str] = None
    selected: Optional[str] = None
    rerouted: bool = False
    # True only when the test runs, every assumption was assessed and none was violated.
    assumptions_satisfied: Optional[bool] = None
    # Assumptions with a critical finding. The test runs; the finding is shown with the result.
    critical_findings: List[str] = field(default_factory=list)
    # The tests the decision names, each with the reason: [{"test": ..., "because": ...}].
    recommendations: List[Dict[str, str]] = field(default_factory=list)
    # Everything that is shown next to the result, and for a stopped request the reason.
    notes: List[str] = field(default_factory=list)
    # What was declared about the design and where each declaration came from:
    # [{"assumption", "status", "basis", "message"}].
    design: List[Dict[str, Any]] = field(default_factory=list)
    check_assumptions: bool = True
    ruleset: Optional[str] = None

    def verdict(self) -> Dict[str, str]:
        """One sentence on the decision, with a level for the display (success, info, warning,
        danger). The check endpoint and the exports print this sentence, so they cannot say
        different things about the same decision."""
        def not_assessed() -> str:
            n = len(self.not_evaluable)
            return (f"{n} assumption{'s' if n != 1 else ''} could not be assessed, so the assumptions are not "
                    "verified. No violation was found in the checks that ran.")

        if self.status is None:
            # A test type the router does not decide: the v1.2.0 check, said without a promise.
            if self.can_proceed and self.not_evaluable and not self.violations:
                return {"level": "info", "message": not_assessed()}
            if self.can_proceed and not self.violations:
                return {"level": "success", "message": "No violation was found in the checks that ran."}
            if self.can_proceed:
                return {"level": "warning", "message": "Findings were reported by the assumption checks."}
            return {"level": "danger", "message": "Critical findings were reported by the assumption checks."}

        def note_that_says(marker: str, otherwise: str) -> str:
            """The note that states the decision. What was removed for missing values is noted
            before it, and that is not why a test stops."""
            return next((note for note in self.notes if marker in note), self.notes[0] if self.notes else otherwise)

        if self.status == "blocked":
            return {"level": "danger",
                    "message": note_that_says(" does not run: ", "The requested test does not run on this request.")}
        if self.rerouted:
            return {"level": "warning",
                    "message": note_that_says(" was not used: ", "Another test runs in place of the requested one.")}
        if self.critical_findings:
            return {"level": "danger",
                    "message": ("The test runs. A critical finding was reported for: "
                                + ", ".join(self.critical_findings) + ". Read it with the result.")}
        if self.violations:
            return {"level": "warning", "message": "The test runs. Findings were reported by the assumption checks."}
        if self.status == "unverified":
            return {"level": "info", "message": not_assessed()}
        return {"level": "success", "message": "Every assumption was assessed and none was violated."}


class ContextualSeverityAdjuster:
    """
    Adjusts Guardian violation severity based on statistical context.

    Key principles from the statistical literature:
    - Large samples (N>30/group) make parametric tests robust to
      non-normality (Central Limit Theorem; Lumley et al., 2002)
    - ANOVA is robust to moderate variance inequality when group
      sizes are equal (Box, 1954; Glass et al., 1972)
    - Slight non-normality (|skewness| < 1) has minimal impact on
      t-test validity (Boneau, 1960)
    """

    # Robustness thresholds from statistical literature
    LARGE_SAMPLE_THRESHOLD = 30  # per group
    MODERATE_SKEWNESS = 1.0
    BALANCED_GROUP_TOLERANCE = 0.2  # max ratio difference from 1.0

    @staticmethod
    def adjust_normality_severity(
        violation, sample_sizes, test_type
    ):
        """
        Downgrade normality violations when CLT applies.

        Reference: Lumley et al. (2002). The importance of the
        normality assumption in large public health data sets.
        Annual Review of Public Health, 23, 151-169.
        """
        min_n = min(sample_sizes) if sample_sizes else 0

        if min_n >= 30 and test_type in (
            "t_test", "anova", "pearson",
        ):
            if violation.severity == "critical":
                return replace(
                    violation,
                    severity="warning",
                    message=(
                        violation.message
                        + f" (downgraded: N={min_n} per group; "
                        "CLT provides robustness "
                        "\u2014 Lumley et al., 2002)"
                    ),
                )
            elif violation.severity == "warning":
                return replace(
                    violation,
                    severity="minor",
                    message=(
                        violation.message
                        + f" (downgraded: N={min_n} per group "
                        "provides CLT robustness)"
                    ),
                )
        return violation

    @staticmethod
    def adjust_variance_severity(
        violation, group_sizes, test_type
    ):
        """
        Downgrade variance homogeneity violations for balanced
        designs.

        Reference: Box, G. E. P. (1954). Some theorems on quadratic
        forms applied in the study of analysis of variance problems.
        """
        if not group_sizes or test_type != "anova":
            return violation

        max_n = max(group_sizes)
        min_n = min(group_sizes)
        if min_n > 0 and (max_n / min_n) <= 1.5:
            if violation.severity == "critical":
                return replace(
                    violation,
                    severity="warning",
                    message=(
                        violation.message
                        + " (downgraded: balanced design provides "
                        "robustness \u2014 Box, 1954)"
                    ),
                )
        return violation

    @staticmethod
    def adjust_for_p_value_magnitude(violation):
        """
        Consider the magnitude of the assumption test p-value.
        p=0.04 (borderline) is less concerning than p=0.001
        (clear violation).
        """
        if violation.p_value is None:
            return violation

        if violation.p_value > 0.01:
            # Borderline violation -- downgrade severity
            if violation.severity == "critical":
                return replace(
                    violation,
                    severity="warning",
                    message=(
                        violation.message
                        + f" (borderline: p={violation.p_value:.4f}"
                        ", close to threshold)"
                    ),
                )
        return violation

    def adjust_all(
        self, violations, sample_sizes, group_sizes, test_type
    ):
        """Apply all contextual adjustments to a list of violations.

        Returns a tuple of (adjusted_violations, adjustment_descriptions)
        where adjustment_descriptions is a list of strings describing
        each adjustment made (empty strings for unmodified violations).
        """
        adjusted = []
        descriptions = []
        for v in violations:
            original_severity = v.severity
            desc_parts = []

            if v.assumption in (
                "normality", "shapiro_wilk", "normalcy",
            ):
                v = self.adjust_normality_severity(
                    v, sample_sizes, test_type
                )
                if v.severity != original_severity:
                    desc_parts.append(
                        f"normality {original_severity}->"
                        f"{v.severity} (CLT, N>="
                        f"{min(sample_sizes) if sample_sizes else 0})"
                    )
                    original_severity = v.severity

            if v.assumption in (
                "variance_homogeneity", "levene",
                "homoscedasticity",
            ):
                before = v.severity
                v = self.adjust_variance_severity(
                    v, group_sizes, test_type
                )
                if v.severity != before:
                    desc_parts.append(
                        f"variance {before}->{v.severity} "
                        "(balanced design)"
                    )

            before = v.severity
            v = self.adjust_for_p_value_magnitude(v)
            if v.severity != before:
                desc_parts.append(
                    f"p-value {before}->{v.severity} "
                    f"(borderline p={v.p_value:.4f})"
                )

            adjusted.append(v)
            descriptions.append("; ".join(desc_parts))

        return adjusted, descriptions


def read_groups(data: Any) -> List[np.ndarray]:
    """One array per group. Data that are not numbers are refused, not passed on as an error of the
    conversion; router.make_context checks that each group is one column."""
    try:
        if isinstance(data, dict):
            return [np.array(v, dtype=float) for v in data.values()]
        if isinstance(data, (list, tuple)):
            if all(isinstance(x, (list, tuple, np.ndarray, pd.Series)) for x in data):
                return [np.array(x, dtype=float) for x in data]
            return [np.array(data, dtype=float)]
        if isinstance(data, pd.DataFrame):
            # Missing values are removed by the router, which removes the whole row where columns
            # share rows. Dropping them here, column by column, would misalign the rows.
            return [col.to_numpy(dtype=float) for _, col in data.items()]
        return [np.asarray(data, dtype=float)]
    except (TypeError, ValueError):
        raise GuardianInputError("the data must be columns of numbers") from None


def read_table(data: Any) -> Tuple[np.ndarray, Optional[int]]:
    """The table of counts of a contingency test, and how it was obtained.

    Returns (table, None) for a table that was sent as one: {"observed": [[...], ...]}, a
    two-dimensional array, or a list that holds one table. Returns (table, n) for a table built
    from two columns of n category labels. Anything else is refused.
    """
    sent = data
    if isinstance(data, (list, tuple)) and len(data) == 1 and np.ndim(data[0]) == 2:
        sent = {"observed": data[0]}          # a list that holds one table
    elif isinstance(data, np.ndarray) and data.ndim == 2:
        sent = {"observed": data}
    declared = GuardianCore._extract_contingency(sent)
    if declared is not None:
        return np.asarray(declared, dtype=float), None
    columns = list(data.values()) if isinstance(data, dict) else list(data) if isinstance(data, (list, tuple)) else []
    if len(columns) == 2 and all(np.ndim(c) == 1 for c in columns) and len(columns[0]) == len(columns[1]):
        table = pd.crosstab(pd.Series(list(columns[0])), pd.Series(list(columns[1]))).values.astype(float)
        return table, int(len(columns[0]))
    raise GuardianInputError(
        "A chi-square or Fisher's exact test needs a table of counts, or two columns of category "
        "labels of equal length."
    )


class GuardianCore:
    """
    The Statistical Guardian - Protector of Scientific Integrity

    This is the core engine that validates all statistical assumptions
    before allowing any test to proceed. It implements the universe's
    mathematical principles to ensure statistical validity.
    """

    def __init__(self):
        self.validators = {
            "normality": NormalityValidator(),
            "variance_homogeneity": VarianceHomogeneityValidator(),
            "independence": IndependenceValidator(),
            "outliers": OutlierDetector(),
            "sample_size": SampleSizeValidator(),
            "modality": ModalityDetector(),
            "linearity": LinearityValidator(),
            "homoscedasticity": HomoscedasticityValidator(),
            "similar_shapes": SimilarShapesValidator(),
        }

        # Which checks run for which test. Read from the registry (procedures.py), where each
        # procedure owns its assumptions; until v1.3.0 this was a table written here by hand,
        # and three other tables had to agree with it. The two collapsed names the interface
        # sends are listed under their default design.
        self.test_requirements = {
            key: procedures.requirements(key)
            for key in list(procedures.REGISTRY) + list(procedures.UNREGISTERED)
        }

        # Initialize visualization and effect size calculators
        self.viz_generator = VisualizationGenerator()
        self.effect_calculator = EffectSizeCalculator()

        # Context-aware severity adjuster (v2)
        self.severity_adjuster = ContextualSeverityAdjuster()

        self._assert_every_requirement_is_implemented()

    # A check that is reported under one name and evaluated by the validator registered under
    # another. The lag-1 autocorrelation check is serial_independence, an assumption of linear
    # regression only; it is the same validator object as "independence", so the validator
    # table (whose length is the number of validators) does not list it twice.
    _REQUIREMENT_VALIDATOR = {"serial_independence": "independence"}

    # Reported under `information` when the row order was declared sequential for a test that has
    # no check for serial dependence.
    _SEQUENTIAL_NOT_USED = {
        "assumption": "serial_independence",
        "test_name": None,
        "p_value": None,
        "statistic": None,
        "message": (
            "The row order was declared sequential. This test has no check for serial dependence, "
            "so that declaration was not used."
        ),
    }

    def _assert_every_requirement_is_implemented(self) -> None:
        """Fail at construction if a listed assumption has nothing that evaluates it.

        A check that is listed and never evaluated is reported as checked, finds no violation
        because nothing ran, and earns a score. ``similar_shapes`` once sat in the lists of the
        Mann-Whitney and Kruskal-Wallis tests with no validator behind it: normal against
        exponential data, a hundredfold difference in spread and strong bimodality all came back
        with no violation and full confidence.

        Two engines, two guards. The procedures of the registry are decided by the router: every
        diagnostic one of them names must be in router.DIAGNOSTICS. The test types outside the
        registry are checked by the loop of `_check_unregistered`: every name in their lists must
        be a validator of this class.
        """
        from . import router

        unbound = sorted(set(procedures.active_diagnostics()) - set(router.DIAGNOSTICS))
        missing = sorted(
            {self._REQUIREMENT_VALIDATOR.get(req, req)
             for key in procedures.UNREGISTERED for req in procedures.requirements(key)}
            - set(self.validators)
        )
        if unbound or missing:
            raise RuntimeError(
                "Guardian is misconfigured. Diagnostics of the registry that the router does not "
                f"evaluate: {unbound}. Checks listed for a test type outside the registry that no "
                f"validator implements: {missing}. Guardian would report these as checked "
                "assumptions while never evaluating them."
            )

    # Values of ``observation_order`` that mean "rows are in genuine
    # time/sequence order", which is the only situation in which the
    # lag-1 autocorrelation independence check is informative.
    _SEQUENTIAL_ORDER_VALUES = frozenset({
        "sequential", "temporal", "time", "timeseries",
        "time_series", "time-series", "ordered", "serial",
    })

    # ------------------------------------------------------------------
    # test_type canonicalisation
    # ------------------------------------------------------------------
    # Names callers use that the registry (procedures.py) does not list itself. Each resolves
    # to a procedure of the registry, to one of the two collapsed names the interface sends
    # ("t_test", "anova"), or to a test type the registry does not hold yet. No name borrows
    # another procedure's assumptions: until v1.3.0 "welch_t" resolved to the list of Student's
    # t-test, "spearman" and "kendall" to Pearson's, "fisher_exact" to the chi-square
    # approximation's, and "wilcoxon_signed_rank" to Mann-Whitney's.
    #
    # Deliberately absent: strings with no defensible equivalent (e.g. "variance_test",
    # "logistic_regression"). They raise UnknownTestTypeError rather than being routed to a
    # list that does not describe them.
    #
    # "wilcoxon" alone is read as the rank-sum test, as in v1.2.0.
    _TEST_TYPE_ALIASES = {
        # --- t-tests. "t_test" is Welch's t-test and "student_t" Student's (the registry's aliases) ---
        "t": "t_test",
        "ttest": "t_test",
        "t_tests": "t_test",
        "students_t": "student_t",
        "students_t_test": "student_t",
        "one_sample": "one_sample_t",
        "one_sample_t_test": "one_sample_t",
        "one_sample_ttest": "one_sample_t",
        "paired": "paired_t",
        "paired_t_test": "paired_t",
        "paired_ttest": "paired_t",
        "paired_samples_t_test": "paired_t",
        "two_sample": "two_sample_t",
        "two_sample_t_test": "two_sample_t",
        "independent": "independent_t",
        "independent_t_test": "independent_t",
        "independent_samples_t_test": "independent_t",
        "welchs_t_test": "welch_t",
        # --- ANOVA ---
        "one_way": "one_way_anova",
        "oneway_anova": "one_way_anova",
        "anova_one_way": "one_way_anova",
        "two_way": "two_way_anova",
        "twoway_anova": "two_way_anova",
        "factorial_anova": "two_way_anova",
        "repeated_measures": "repeated_measures_anova",
        # --- correlation ---
        "correlation": "pearson",
        "pearson_r": "pearson",
        "pearson_correlation": "pearson",
        "correlation_pearson": "pearson",
        "spearman_correlation": "spearman",
        "spearman_rho": "spearman",
        "kendall_tau": "kendall",
        "kendall_correlation": "kendall",
        # --- regression ---
        "multiple_regression": "linear_regression",
        "multiple_linear_regression": "linear_regression",
        "ols": "linear_regression",
        "ols_regression": "linear_regression",
        "simple_linear_regression": "linear_regression",
        "regression": "linear_regression",
        # --- rank-based group comparisons ---
        "mannwhitney": "mann_whitney_u",
        "mann_whitney_wilcoxon": "mann_whitney_u",
        "wilcoxon": "mann_whitney_u",
        "kruskal": "kruskal_wallis",
        "kruskalwallis": "kruskal_wallis",
        "kruskal_wallis_h": "kruskal_wallis",
        # --- contingency tables ---
        "chi_squared": "chi_square_independence",
        "chisquare": "chi_square_independence",
        "chi_square_goodness_of_fit": "chi_square_independence",
        "chi2": "chi_square_independence",
        "chi2_contingency": "chi_square_independence",
        "fishers_exact": "fisher_exact",
        "fisher_exact_test": "fisher_exact",
    }

    def known_test_types(self) -> List[str]:
        """Every test_type string ``check()`` accepts, sorted."""
        return sorted(
            set(procedures.REGISTRY)
            | {alias for spec in procedures.REGISTRY.values() for alias in spec.aliases}
            | set(procedures.UNREGISTERED)
            | set(self._TEST_TYPE_ALIASES)
        )

    def _canonical_test_type(self, test_type: Any) -> str:
        """
        Resolve a caller's test_type to the name of what is checked, or raise.

        An unrecognised test_type must NEVER fall through to an empty
        requirement list: that produced a report with zero checks and
        confidence 1.0, which is indistinguishable from a genuinely clean
        result. See UnknownTestTypeError.
        """
        if test_type is None or not str(test_type).strip():
            raise UnknownTestTypeError(
                "Guardian requires a test_type; none was given. "
                "Valid values: " + ", ".join(self.known_test_types())
            )

        key = (
            str(test_type).strip().lower().replace(" ", "_").replace("-", "_")
        )
        # The result is a procedure of the registry or a test type the registry does not hold yet.
        key = self._TEST_TYPE_ALIASES.get(key, key)
        if key in procedures.UNREGISTERED:
            return key
        try:
            return procedures.resolve(key)
        except KeyError:
            pass

        raise UnknownTestTypeError(
            f"Guardian does not recognise test_type {test_type!r}, so it "
            "cannot validate any assumption for it. Refusing to return a "
            "report: an unchecked test must not be reported as a passed one. "
            "Valid values: " + ", ".join(self.known_test_types())
        )

    # ------------------------------------------------------------------
    # data checkability
    # ------------------------------------------------------------------
    # Two observations is the smallest sample on which the dispersion
    # statistics every validator depends on are defined at all: ddof=1 variance
    # (Levene), the IQR (outliers) and the z-score (outliers) are undefined or
    # 0/0 at n=1, and np.percentile raises IndexError at n=0. At n=2 they are
    # defined. Shapiro-Wilk and the median-centred Levene test are not, so at
    # n=2 the normality and variance checks are reported as "not evaluable"
    # (see _normality_guard and MIN_N_VARIANCE): the report names them and
    # carries no score, without refusing to answer.
    _MIN_OBSERVATIONS = 2

    def _require_checkable_data(
        self, data_arrays: List[np.ndarray], what: str = "data"
    ) -> None:
        """
        Refuse to build a report on data no validator can actually check.

        Raises GuardianInputError for: no groups at all, or any group with
        fewer than ``_MIN_OBSERVATIONS`` finite numeric values.
        """
        if not data_arrays or len(data_arrays) == 0:
            raise GuardianInputError(
                f"Guardian received no {what} to validate (zero groups). "
                "No assumption can be checked, so no report is produced."
            )

        for i, arr in enumerate(data_arrays):
            a = np.asarray(arr)
            try:
                as_float = np.asarray(a, dtype=float).ravel()
                n_usable = int(np.count_nonzero(np.isfinite(as_float)))
                kind = "finite numeric value"
            except (TypeError, ValueError):
                # Non-numeric payload (e.g. string category labels): fall back
                # to the raw element count. _summarize_data already degrades
                # gracefully for these, so only the empty case is refused here.
                n_usable = int(a.size)
                kind = "value"

            if n_usable < self._MIN_OBSERVATIONS:
                label = (
                    f"group_{i + 1}" if len(data_arrays) > 1 else what
                )
                raise GuardianInputError(
                    f"Guardian cannot validate {what}: {label} has "
                    f"{n_usable} {kind}(s), but at least "
                    f"{self._MIN_OBSERVATIONS} are required. With fewer than "
                    f"{self._MIN_OBSERVATIONS} observations the sample "
                    "variance, the IQR and the z-score are all undefined, so "
                    "every assumption check would either raise or record an "
                    "uncomputable result as 'satisfied'. No report is "
                    "produced: refusing to answer is the only honest outcome."
                )

        # No variation anywhere: no test statistic is defined and no assumption can be
        # assessed. (All 5s against all 7s used to return can_proceed = True with a full
        # confidence score.) Category labels are not measurements and are left alone.
        try:
            numeric = [np.asarray(arr, dtype=float).ravel() for arr in data_arrays]
        except (TypeError, ValueError):
            return
        finite = [a[np.isfinite(a)] for a in numeric]
        from .router import _flat      # one rule for "no variation": a tolerance, never an exact zero

        if all(a.size > 0 and _flat(a) for a in finite):
            every = "every group is constant" if len(finite) > 1 else "every value is the same"
            raise GuardianInputError(
                f"Guardian cannot validate {what}: {every}, so there is no variation to "
                "test. No test statistic is defined on such data and no assumption can "
                "be assessed. No report is produced."
            )

    # The severity policy of this entry point; None is the router's scoped policy. Not every caller
    # can declare the unit of analysis yet, so an undeclared unit is reported as not assessed and
    # does not stop the request, here as in the engine that runs the tests. A matched test still does
    # not run on pairs nobody declared. tests/test_cascade_router.py holds the test, marked as an
    # expected failure, which says that both should be the strict policy.
    policy = None

    def decide(
        self,
        data: Any,
        test_type: str,
        alpha: float = 0.05,
        *,
        design: Optional[str] = None,
        welch: bool = False,
        unit_ids: Any = None,
        matched: bool = False,
        declared_independent: bool = False,
        outcome_type: Optional[str] = None,
        sequential: bool = False,
        mu0: float = 0.0,
        check_assumptions: bool = True,
        matched_source: Optional[str] = None,
        policy: Any = None,
    ):
        """
        Read a request and ask the router whether the requested test runs.

        The one place where a request becomes a procedure and a context. The check
        (`check`) and the engine that runs the tests (AutonomousCascadeEngine) both call it,
        so the two cannot read the same request differently.

        Returns (decision, context, note). `note` is None, or says how a table of counts was
        obtained when it was not sent as one.

        Raises UnknownTestTypeError for a name that is not a procedure of the registry and
        GuardianInputError for a request that cannot be read.
        """
        from . import router      # the router binds this module's validators

        target = self._canonical_test_type(test_type)
        if target not in procedures.REGISTRY:
            raise UnknownTestTypeError(
                f"{test_type!r} is not a test the router decides. It decides: " + ", ".join(sorted(procedures.REGISTRY))
            )
        for name, value in (("matched", matched), ("declared_independent", declared_independent),
                            ("check_assumptions", check_assumptions), ("welch", welch), ("sequential", sequential)):
            if not isinstance(value, bool):
                raise GuardianInputError(f"{name} must be true or false")
        try:
            design = procedures.normalise_design(design)
        except ValueError as error:
            raise GuardianInputError(str(error)) from None
        key = procedures.procedure_for(target, design, welch=welch)

        note, table, groups = None, None, []
        if procedures.REGISTRY[key].family == "contingency":
            table, from_labels = read_table(data)
            if from_labels is not None:
                # Two columns can also be a table sent without its key. Say how the input was read.
                note = (
                    f"The table of counts ({table.shape[0]} x {table.shape[1]}) was built from two columns of "
                    f'{from_labels} category labels. A table of counts is sent as {{"observed": [[...], ...]}}.'
                )
        else:
            groups = read_groups(data)
        if isinstance(unit_ids, dict):
            # Identifiers given by group name: the names must be the names of the data.
            if not isinstance(data, dict) or set(unit_ids) != set(data):
                raise GuardianInputError("unit_ids given by name must name exactly the groups of the data")
            unit_ids = [unit_ids[name] for name in data]
        # A paired or repeated design sent with the request is read as the statement that the rows
        # are matched, and the outcome says that it was read from the requested test. Identifiers,
        # where they are supplied, settle the question themselves.
        chosen = design in procedures.MATCHED_DESIGNS and unit_ids is None and not matched
        ctx = router.make_context(
            groups, alpha=alpha, unit_ids=unit_ids, matched=matched or chosen,
            declared_independent=declared_independent, outcome_type=outcome_type, sequential=sequential,
            table=table, check_assumptions=check_assumptions, mu0=mu0,
            matched_source=matched_source or ("requested_test" if chosen else "declared"),
            policy=policy or self.policy or router.SCOPED_POLICY,
        )
        return router.route(key, ctx), ctx, note

    def check(
        self,
        data: Any,
        test_type: str,
        alpha: float = 0.05,
        observation_order: Optional[str] = None,
        design: Optional[str] = None,
        welch: bool = False,
        *,
        unit_ids: Any = None,
        matched: bool = False,
        declared_independent: bool = False,
        outcome_type: Optional[str] = None,
        mu0: float = 0.0,
        check_assumptions: bool = True,
        matched_source: Optional[str] = None,
    ) -> GuardianReport:
        """
        Decide whether the requested test runs on these data, and say what was found.

        The answer comes from the router (router.route), the same one the engine that runs the
        tests asks. A test is stopped for a reason of design (the unit of analysis, the outcome
        type, the shape of the request) or because its statistic is not defined on the data. A
        finding of a distributional check never stops it: the finding is reported with its
        severity, and `can_proceed` stays True.

        Parameters:
        -----------
        data : array-like or dict
            One column per group. For a contingency test: {"observed": [[...], ...]}, or two
            columns of category labels.
        test_type : str
            The test requested. A name is one procedure: "t_test" is Welch's t-test whatever the
            number of columns, and a one-column request under a two-sample name is stopped, with
            the one-sample test named.
        alpha : float
            Significance level of the assumption checks
        observation_order : str, optional
            "sequential" (or "temporal", "time_series", ...) declares that the rows are in time
            or sequence order. Linear regression then runs the lag-1 autocorrelation check;
            every other test reports that the declaration was not used.
        design : str, optional
            one_sample, paired or independent with a t-test name; between or repeated with an
            ANOVA name. It picks the procedure, as it always has. "paired" and "repeated" are
            also read as the statement that the rows are matched, and the report says that this
            was read from the requested test and not declared.
        welch : bool
            Check Student's t-test as Welch's.
        unit_ids, matched, declared_independent, outcome_type :
            What is declared about the design: which unit each observation comes from, that row i
            is the same unit in every column, that every row is a different unit, and the type of
            the outcome ("continuous", "ordinal", "count", "binary").
        mu0 : float
            The null value of a test on one column.
        check_assumptions : bool
            False skips the distributional checks only.

        Returns:
        --------
        GuardianReport. `status` is "clear", "caveats", "unverified" or "blocked"; `notes` holds
        what is shown next to the result and, for a stopped request, the reason.
        """
        # An unrecognised string must never reach a requirement lookup, where it once became a
        # report with no checks and full confidence.
        target = self._canonical_test_type(test_type)
        sequential = (
            observation_order is not None
            and str(observation_order).strip().lower() in self._SEQUENTIAL_ORDER_VALUES
        )
        if target in procedures.UNREGISTERED:
            return self._check_unregistered(data, test_type, target, alpha, sequential)
        decision, ctx, note = self.decide(
            data, test_type, alpha, design=design, welch=welch, unit_ids=unit_ids, matched=matched,
            declared_independent=declared_independent, outcome_type=outcome_type, sequential=sequential,
            mu0=mu0, check_assumptions=check_assumptions, matched_source=matched_source,
        )
        return self._report_from_decision(decision, ctx, test_type, note)

    def _report_from_decision(self, decision: Any, ctx: Any, test_type: str, note: Optional[str]) -> GuardianReport:
        """The router's decision as the report this class has always returned."""
        from . import router

        last = decision.trace[-1]
        spec = procedures.REGISTRY[last.procedure]
        kind = {a.name: a.kind for a in spec.assumptions}
        why = {a.name: a.why for a in spec.assumptions}
        # Reported for information only: decided by the registry, not by what the check found. A
        # variance check under Welch that finds nothing is no more an assumption of Welch's test
        # than one that finds a difference.
        for_information = {a.name for a in spec.assumptions if a.on_violation == "inform"}
        named = {a.name: (procedures.BOUND.get(a.diagnostic, a.name) if a.diagnostic else a.name)
                 for a in spec.assumptions}
        now_iso = datetime.now(timezone.utc).isoformat()
        violations: List[AssumptionViolation] = []
        information: List[Dict[str, Any]] = []
        not_evaluable: List[Dict[str, Any]] = []
        checked: List[str] = []
        design: List[Dict[str, Any]] = []
        audit_trail: List[GuardianAuditEntry] = []
        for outcome, action in zip(last.outcomes, last.actions):
            name = named.get(outcome.assumption, outcome.assumption)
            if kind.get(outcome.assumption) == "declared":
                design.append({
                    "assumption": outcome.assumption,
                    "status": outcome.status.value,
                    "basis": outcome.details.get("basis"),
                    "message": outcome.message,
                })
            entry = {
                "assumption": name,
                "test_name": outcome.diagnostic,
                "p_value": outcome.p_value,
                "statistic": outcome.statistic,
                "message": outcome.message,
            }
            if outcome.assumption in for_information:
                # Reported for information, never as a violation (equal variances under Welch),
                # with the reason why it is not an assumption of this test.
                said = " ".join(part for part in (why.get(outcome.assumption), outcome.message) if part)
                information.append(dict(entry, message=said, status=outcome.status.value))
                result, severity = "information", "none"
            else:
                # "Checked" means assessed. An assumption that could not be assessed is listed
                # under not_evaluable and nowhere else.
                if outcome.status in (Status.SATISFIED, Status.VIOLATED) and name not in checked:
                    checked.append(name)
                if outcome.status is Status.VIOLATED:
                    violations.append(AssumptionViolation(
                        assumption=name,
                        test_name=outcome.diagnostic,
                        severity=outcome.severity,
                        p_value=outcome.p_value,
                        statistic=outcome.statistic,
                        message=outcome.message,
                        recommendation=outcome.recommendation,
                        visual_evidence=outcome.details.get("visual_data"),
                    ))
                    result, severity = "violation", outcome.severity
                elif outcome.status is Status.NOT_EVALUABLE:
                    # Applies and was not assessed. Not a pass, not a violation.
                    not_evaluable.append({
                        "assumption": name,
                        "test_name": outcome.diagnostic,
                        "reason": outcome.reason.value,
                        "message": outcome.message,
                    })
                    result, severity = "not_evaluable", "none"
                else:
                    result = "not_applicable" if outcome.status is Status.NOT_APPLICABLE else "pass"
                    severity = "none"
            audit_trail.append(GuardianAuditEntry(
                timestamp=now_iso,
                assumption=name,
                test_performed=outcome.diagnostic,
                result=result,
                severity=severity,
                p_value=outcome.p_value,
                citation=self._get_citation_for_assumption(name),
            ))

        # A declaration that is not used is said to be not used, here as in the notes: the lag-1
        # check is an assumption of linear regression only.
        if ctx.sequential and decision.selected is not None and "serial_independence" not in named:
            information.append(dict(self._SEQUENTIAL_NOT_USED))

        family = procedures.engine_family(last.procedure)
        visual_evidence: Dict[str, Any] = {}
        effect_size_report = None
        if spec.family == "contingency":
            data_summary = self._summarize_table(ctx.table)
        else:
            # The rows the procedure analyses: complete rows for columns that share rows.
            run = router._prepare(spec, ctx)
            groups = [np.asarray(g, dtype=float) for g in run.groups]
            data_summary = self._summarize_data(groups)
            # A matched test works on the differences, so that is what the plots show.
            shown = [run.differences()] if spec.family == "matched" and len(groups) == 2 else groups
            try:
                visual_evidence.update(self.viz_generator.generate_all_diagnostics(
                    shown[0] if len(shown) == 1 else shown,
                    [{"assumption": v.assumption, "severity": v.severity, "test_name": v.test_name} for v in violations],
                    family,
                ))
            except Exception as e:
                warnings.warn(f"Failed to generate visualizations: {str(e)}")
                visual_evidence["error"] = str(e)
            if decision.selected is not None:
                # No effect size for a test that does not run.
                try:
                    effect_size_report = self.effect_calculator.generate_effect_size_report(family, groups)
                except Exception as e:
                    warnings.warn(f"Failed to calculate effect sizes: {str(e)}")

        notes = list(decision.notes)
        if note:
            notes.append(note)
        # The tests the decision names. When another test runs in place of the requested one (the
        # exact test for a chi-square request on a sparse 2 x 2 table), that test comes first.
        alternatives = [procedures.api_name(k) for k, _why in decision.recommendations]
        if decision.rerouted:
            alternatives.insert(0, procedures.api_name(decision.selected))
        return GuardianReport(
            test_type=test_type,
            data_summary=data_summary,
            assumptions_checked=checked,
            violations=violations,
            can_proceed=decision.can_proceed,
            alternative_tests=list(dict.fromkeys(alternatives)),
            confidence_score=decision.confidence_score,
            visual_evidence=visual_evidence,
            effect_size_report=effect_size_report,
            audit_trail=audit_trail,
            context_adjustments_applied=False,
            information=information,
            not_evaluable=not_evaluable,
            procedure=decision.selected or decision.requested,
            status=decision.status,
            requested=decision.requested,
            selected=decision.selected,
            rerouted=decision.rerouted,
            assumptions_satisfied=decision.assumptions_satisfied,
            critical_findings=[named.get(name, name) for name in decision.critical_findings],
            recommendations=[{"test": procedures.api_name(k), "because": why} for k, why in decision.recommendations],
            notes=notes,
            design=design,
            check_assumptions=decision.check_assumptions,
            ruleset=decision.ruleset,
        )

    def _check_unregistered(self, data: Any, test_type: str, target: str, alpha: float,
                            sequential: bool) -> GuardianReport:
        """
        The v1.2.0 check, for the test types that are not procedures of the registry.

        The router does not decide these: nothing here is a statement about the design, a
        critical finding of a check still sets `can_proceed` to False, and the report carries
        no status. The list of checks of each type is procedures.UNREGISTERED.
        """
        family = procedures.engine_family(target)
        requirements = procedures.requirements(target)
        data_arrays = self._prepare_data(data)
        # Refuse data that no validator can check (empty or single-observation groups, no
        # variation anywhere) before any validator runs.
        self._require_checkable_data(data_arrays)

        information = [dict(self._SEQUENTIAL_NOT_USED)] if sequential else []
        violations: List[AssumptionViolation] = []
        not_evaluable: List[Dict[str, Any]] = []
        visual_evidence: Dict[str, Any] = {}
        audit_trail: List[GuardianAuditEntry] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for req in requirements:
            validator = self.validators[self._REQUIREMENT_VALIDATOR.get(req, req)]
            try:
                if req == "independence":
                    # The unit of analysis is a matter of the design; it is not tested from the row order.
                    result = validator.validate(data_arrays, alpha, sequential_order=False)
                else:
                    result = validator.validate(data_arrays, alpha)
            except GuardianInputError as exc:
                # The check was handed input it is not defined on. That is not a pass.
                result = {
                    "violated": False,
                    "not_evaluable": True,
                    "reason": Reason.DIAGNOSTIC_ERROR.value,
                    "test_name": f"{req.replace('_', ' ').capitalize()} check",
                    "message": str(exc),
                    "recommendation": "",
                }
            # One typed outcome per validator result: a non-finite value is "not evaluable", not a pass.
            outcome = self._outcome(req, result)
            if outcome.status is Status.VIOLATED:
                violations.append(AssumptionViolation(
                    assumption=req,
                    test_name=result["test_name"],
                    severity=result["severity"],
                    p_value=result.get("p_value"),
                    statistic=result.get("statistic"),
                    message=result["message"],
                    recommendation=result["recommendation"],
                    visual_evidence=result.get("visual_data"),
                ))
                logged, severity, p_value = "violation", result["severity"], result.get("p_value")
            elif outcome.status is Status.NOT_EVALUABLE:
                not_evaluable.append({
                    "assumption": req,
                    "test_name": outcome.diagnostic,
                    "reason": outcome.reason.value,
                    "message": outcome.message,
                })
                logged, severity, p_value = "not_evaluable", "none", None
            else:
                logged = "not_applicable" if outcome.status is Status.NOT_APPLICABLE else "pass"
                severity, p_value = "none", outcome.p_value
            audit_trail.append(GuardianAuditEntry(
                timestamp=now_iso,
                assumption=req,
                test_performed=result["test_name"] if logged == "violation" else outcome.diagnostic,
                result=logged,
                severity=severity,
                p_value=p_value,
                citation=self._get_citation_for_assumption(req),
            ))
            if result.get("visual_data"):
                visual_evidence[req] = result["visual_data"]

        # Context-aware severity adjustments, as in v1.2.0.
        sample_sizes = [len(arr) for arr in data_arrays]
        context_adjusted = False
        if violations:
            violations, descriptions = self.severity_adjuster.adjust_all(
                violations, sample_sizes, sample_sizes if len(data_arrays) > 1 else [], family,
            )
            found = [entry for entry in audit_trail if entry.result == "violation"]
            for entry, violation, description in zip(found, violations, descriptions):
                entry.severity = violation.severity
                if description:
                    entry.context_adjustment = description
                    context_adjusted = True

        try:
            visual_evidence.update(self.viz_generator.generate_all_diagnostics(
                data_arrays[0] if len(data_arrays) == 1 else data_arrays,
                [{"assumption": v.assumption, "severity": v.severity, "test_name": v.test_name} for v in violations],
                family,
            ))
        except Exception as e:
            warnings.warn(f"Failed to generate visualizations: {str(e)}")
            visual_evidence["error"] = str(e)
        effect_size_report = None
        try:
            effect_size_report = self.effect_calculator.generate_effect_size_report(family, data_arrays)
        except Exception as e:
            warnings.warn(f"Failed to calculate effect sizes: {str(e)}")

        return GuardianReport(
            test_type=test_type,
            data_summary=self._summarize_data(data_arrays),
            assumptions_checked=requirements,
            violations=violations,
            can_proceed=not any(v.severity == "critical" for v in violations),
            alternative_tests=[],
            # No score when a check that applies could not be evaluated.
            confidence_score=None if not_evaluable else self._calculate_confidence(violations),
            visual_evidence=visual_evidence,
            effect_size_report=effect_size_report,
            audit_trail=audit_trail,
            context_adjustments_applied=context_adjusted,
            information=information,
            not_evaluable=not_evaluable,
            procedure=target,
        )

    @staticmethod
    def _outcome(assumption: str, result: Dict[str, Any]) -> CheckOutcome:
        """The typed outcome of one validator result.

        A result the outcome type refuses to hold (a p-value outside [0, 1], an unknown
        severity) is a failed check, not a pass and not a crash: it is reported as not
        evaluable, with the validator's name.
        """
        try:
            # A validator's own "not evaluable" answer is read there, for every caller.
            return outcome_from_legacy(assumption, result)
        except ValueError as exc:
            name = str(result.get("test_name") or assumption)
            return CheckOutcome(
                assumption, name, Status.NOT_EVALUABLE, reason=Reason.DIAGNOSTIC_ERROR,
                message=f"{name} returned a value that cannot be a result ({exc}), so {assumption} was not assessed.",
            )

    def _prepare_data(self, data) -> List[np.ndarray]:
        """Convert various data formats to numpy arrays"""
        if isinstance(data, dict):
            return [np.array(v) for v in data.values()]
        elif isinstance(data, list) and all(isinstance(x, (list, np.ndarray)) for x in data):
            return [np.array(x) for x in data]
        else:
            return [np.array(data)]

    def _summarize_data(self, data_arrays: List[np.ndarray]) -> Dict[str, Any]:
        """
        Create summary statistics for the data.

        Deliberately defensive: a non-numeric or multi-dimensional array (e.g. the
        string category labels a categorical payload carries alongside its table)
        must never take the whole check down with a 500. Summarise what can be
        summarised and record why the rest could not be.
        """
        summary = {}
        for i, arr in enumerate(data_arrays):
            key = f"group_{i+1}" if len(data_arrays) > 1 else "data"
            try:
                flat = np.asarray(arr, dtype=float).ravel()
                flat = flat[np.isfinite(flat)]
                if flat.size == 0:
                    raise ValueError("no finite numeric values")
                # Skewness and kurtosis are not defined for values that do not vary: SciPy returns
                # NaN for them. NaN is not JSON, so a check of data with one constant group ended in
                # a server error instead of an answer.
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    shape = [float(stats.skew(flat)), float(stats.kurtosis(flat))]
                skewness, kurtosis = (value if np.isfinite(value) else None for value in shape)
                summary[key] = {
                    "n": int(flat.size),
                    "mean": float(np.mean(flat)),
                    "std": float(np.std(flat, ddof=1)) if flat.size > 1 else 0.0,
                    "median": float(np.median(flat)),
                    "min": float(np.min(flat)),
                    "max": float(np.max(flat)),
                    "skewness": skewness,
                    "kurtosis": kurtosis,
                }
                if skewness is None or kurtosis is None:
                    summary[key]["note"] = "skewness and kurtosis are not defined: the values do not vary"
            except (TypeError, ValueError) as exc:
                summary[key] = {
                    "n": int(np.size(arr)),
                    "note": f"not summarisable as numeric data ({exc})",
                }
        return summary

    # Tests whose payload is a contingency table rather than numeric samples.
    # The procedures that are computed on a contingency table.
    _CONTINGENCY_TESTS = frozenset(
        key for key, spec in procedures.REGISTRY.items() if spec.family == "contingency"
    )

    @staticmethod
    def _extract_contingency(data) -> Optional[np.ndarray]:
        """
        Pull a 2-D numeric contingency table out of a categorical payload.

        The frontend sends {observed: [[a, b], [c, d]], categories1: [...],
        categories2: [...]} where the category arrays are strings.

        The table must be DECLARED under an explicit key. A bare list of arrays is
        deliberately NOT accepted: callers such as the cascade engine legitimately
        pass two raw 1-D sample vectors for "chi_square_independence" (e.g. two
        columns of 0/1 codes), and np.asarray([a, b]) on those is a perfectly valid
        2-D array -- so sniffing shape alone would silently misread 2x100 raw
        observations as a 2x100 contingency table. Returns None when there is no
        declared table, so the caller falls back to the numeric path.
        """
        table = None
        if isinstance(data, dict):
            for key in ("observed", "table", "contingency_table", "counts"):
                if key in data:
                    table = data[key]
                    break

        if table is None:
            return None
        try:
            arr = np.asarray(table, dtype=float)
        except (TypeError, ValueError):
            return None
        if arr.ndim != 2 or arr.size == 0:
            return None
        if not np.all(np.isfinite(arr)) or np.any(arr < 0):
            return None
        return arr

    @staticmethod
    def _summarize_table(observed: np.ndarray) -> Dict[str, Any]:
        """What a report says about a table of counts. The expected counts are those of the
        hypothesis of independence, which Cochran's rule is about."""
        n = float(observed.sum())
        if n > 0:
            expected = (observed.sum(axis=1, keepdims=True) @ observed.sum(axis=0, keepdims=True)) / n
        else:
            expected = np.zeros_like(observed)
        return {
            "table_shape": [int(d) for d in observed.shape],
            "n": int(n),
            "n_cells": int(expected.size),
            "min_expected_frequency": round(float(expected.min()) if expected.size else 0.0, 4),
            "cells_below_5": int(np.sum(expected < 5)),
        }

    def _calculate_confidence(self, violations: List[AssumptionViolation]) -> float:
        """
        Calculate confidence score using severity-based weighting.

        Higher penalties for more severe violations:
        - Critical violations: penalty = 3.0 (severe impact on validity)
        - Warning violations: penalty = 2.0 (moderate impact)
        - Minor violations: penalty = 1.0 (minimal impact)

        confidence = max(0, 1 - total_penalty / (max_possible_penalty * 1.2))

        Because both total_penalty and max_possible_penalty scale with the
        violation count, this measures the AVERAGE severity, not the total
        number of violations (one critical and five criticals both give 0.167).
        Actual values for uniform-severity violation sets:
        - all critical -> 0.167
        - all warning  -> 0.444
        - all minor    -> 0.722
        (no violations -> 1.0). This is an internal heuristic, not a named
        statistic; calibrate any thresholds against these real values.

        Returns:
            float: Confidence score between 0 and 1
        """
        if not violations:
            return 1.0

        # Calculate total penalty from all violations
        total_penalty = sum(SEVERITY_WEIGHTS.get(v.severity, 1.0) for v in violations)

        # Maximum possible penalty if all were critical
        max_possible_penalty = len(violations) * SEVERITY_WEIGHTS["critical"]

        # Confidence decreases with the AVERAGE violation severity (the count
        # cancels between numerator and denominator). Anchors: all-critical ->
        # 0.167, all-warning -> 0.444, all-minor -> 0.722.
        confidence = max(0, 1 - (total_penalty / (max_possible_penalty * 1.2)))

        return round(confidence, 3)

    @staticmethod
    def _get_citation_for_assumption(assumption):
        """Map an assumption name to its methodological citation key."""
        _assumption_citation_map = {
            "normality": "shapiro_wilk_test",
            "shapiro_wilk": "shapiro_wilk_test",
            "variance_homogeneity": "levene_test",
            "levene": "levene_test",
            "homoscedasticity": "levene_test",
            "independence": "boneau_ttest_robust",
            "serial_independence": "boneau_ttest_robust",
            "outliers": "bootstrap_ci",
            "sample_size": "normality_robust_large_n",
            "linearity": "boneau_ttest_robust",
            "modality": "kruskal_alternative",
        }
        key = _assumption_citation_map.get(assumption)
        if key and key in GUARDIAN_CITATIONS:
            return GUARDIAN_CITATIONS[key]["text"]
        if assumption == "expected_frequencies":
            return "Cochran (1954), Biometrics 10(4):417-451"
        return None


class NormalityValidator:
    """Validates normality assumption using multiple tests"""

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """Check normality using Shapiro-Wilk and Anderson-Darling tests.

        The input is guarded before SciPy is called (`_normality_guard`): a group that is too
        small, constant or heavily tied is "not evaluable", whatever SciPy would return for it.
        Across groups the order of precedence is: a critical violation, then "not evaluable",
        then a lesser violation, then satisfied.
        """
        results = []
        not_assessed = []  # (reason, why, group number)

        for index, arr in enumerate(data_arrays, start=1):
            guard = _normality_guard(arr)
            if guard is not None:
                not_assessed.append((guard[0], guard[1], index))
                continue

            # Shapiro-Wilk, and above 5,000 observations the Anderson-Darling statistic with a
            # continuous p-value (scipy.stats.anderson gives critical values at five fixed levels
            # only; see backend/core/utils/anderson_darling.py). The router's one function computes
            # both, on the values after centring and scaling to a range of 1: neither statistic
            # depends on the unit of measurement, but SciPy's Shapiro-Wilk code does, and returned
            # W = 1, p = 1 for a skewed sample whose range was below 1e-19.
            from .router import _normality_p_text, _normality_test_for, _shapiro

            values = np.asarray(arr, dtype=float).ravel()
            stat, p_value = _shapiro(values)
            test_name = _normality_test_for(int(values.size))[0]

            if not (np.isfinite(stat) and np.isfinite(p_value)):
                not_assessed.append((Reason.NON_FINITE_RESULT, f"{test_name} returned a non-finite value", index))
                continue
            results.append({"p_value": p_value, "statistic": stat, "test_name": test_name})

        # Check if any group violates normality
        violations = [r for r in results if r["p_value"] < alpha]

        critical = any(r["p_value"] < alpha / 10 for r in violations)
        if not_assessed and not critical:
            reason, why, index = not_assessed[0]
            label = f"group {index}" if len(data_arrays) > 1 else "the sample"
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": reason.value,
                "test_name": results[0]["test_name"] if results else "Shapiro-Wilk",
                "message": f"Normality was not assessed for {label}: {why}.",
                "recommendation": "",
            }

        if violations:
            # Severity keys off the VIOLATING groups, not every group. Using
            # all()-across-all-groups demoted a single catastrophically
            # non-normal group to a mere 'warning' whenever any co-group was
            # normal, letting can_proceed stay True on grossly non-normal data.
            severity = "critical" if any(r["p_value"] < alpha / 10 for r in violations) else "warning"
            # The name of the test, its statistic, its p-value and the message all describe one
            # group: the one with the smallest p-value. The name and the statistic were those of
            # the first violating group, next to the p-value of another.
            worst = min(violations, key=lambda r: r["p_value"])
            min_p = worst["p_value"]
            return {
                "violated": True,
                "test_name": worst["test_name"],
                "severity": severity,
                "p_value": min_p,
                "statistic": worst["statistic"],
                "message": f"Normality assumption violated ({_normality_p_text(worst['test_name'], min_p)})",
                "recommendation": "Consider transformation (log, sqrt) or use non-parametric tests",
                "visual_data": self._generate_visual_data(data_arrays),
            }

        # Satisfied: the group that came closest to a violation is reported, name, statistic and
        # p-value together. (The largest p-value was reported next to the first group's statistic.)
        if not results:
            return {"violated": False, "test_name": "Shapiro-Wilk", "p_value": None, "statistic": None}
        closest = min(results, key=lambda r: r["p_value"])
        return {
            "violated": False,
            "test_name": closest["test_name"],
            "p_value": closest["p_value"],
            "statistic": closest["statistic"],
        }

    def _generate_visual_data(self, data_arrays: List[np.ndarray]) -> Dict:
        """Generate data for Q-Q plot and histogram (lightweight version)"""
        visual_data = {}

        for i, arr in enumerate(data_arrays):
            # Q-Q plot data
            theoretical_quantiles = stats.norm.ppf(np.linspace(0.01, 0.99, len(arr)))
            sample_quantiles = np.sort(arr)

            visual_data[f"group_{i+1}"] = {
                "qq_plot": {"theoretical": theoretical_quantiles.tolist(), "sample": sample_quantiles.tolist()},
                "histogram": {"values": arr.tolist(), "bins": 30}
                # KDE removed for performance - can be generated client-side if needed
            }

        return visual_data


class VarianceHomogeneityValidator:
    """Validates homogeneity of variance assumption"""

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """Check variance homogeneity using Levene's test"""

        if len(data_arrays) < 2:
            # One group: equality of variances between groups does not apply. (This used to be a
            # bare {"violated": False}, which the audit trail recorded as a passed check.)
            return {
                "violated": False,
                "not_applicable": True,
                "test_name": "Levene's Test",
                "message": "Fewer than two groups.",
            }

        smallest = min(len(arr) for arr in data_arrays)
        if smallest < MIN_N_VARIANCE:
            # At n = 2 the absolute deviations from the median are equal within a group, so the
            # statistic is infinite and p = 0 whenever the two spreads differ at all.
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": Reason.TOO_FEW_OBSERVATIONS.value,
                "test_name": "Levene's Test",
                "message": f"Equality of variances was not assessed: the smallest group has n = {smallest}.",
                "recommendation": "",
            }

        # A group without variation has variance zero and goes to the test as constants. np.var does
        # not say so: six values 0.1 have a computed variance of 2.3e-34, and that noise was
        # compared with the other variances.
        from .router import _flat

        flat = [_flat(arr) for arr in data_arrays]
        tested = [np.full(len(arr), float(np.median(arr))) if is_flat else arr for arr, is_flat in zip(data_arrays, flat)]

        # Levene's test (robust to non-normality)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            stat, p_value = stats.levene(*tested, center="median")

        if not (np.isfinite(stat) and np.isfinite(p_value)):
            # The absolute deviations from the median do not vary inside any group ([1, 1, 3, 3]
            # against [10, 10, 12, 12]): the statistic is 0/0 or x/0. That is not a pass and not a
            # finding. (A statistic that is not a number was returned as "violated: False".)
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": Reason.NON_FINITE_RESULT.value,
                "test_name": "Levene's Test",
                "message": "Equality of variances was not assessed: the variance test returned a non-finite value.",
                "recommendation": "",
            }

        if p_value < alpha:
            # Calculate variance ratio
            variances = [0.0 if is_flat else float(np.var(arr, ddof=1)) for arr, is_flat in zip(data_arrays, flat)]
            ratio = float("inf") if min(variances) == 0 else max(variances) / min(variances)
            shown = "infinite (one group is constant)" if ratio == float("inf") else f"{ratio:.2f}"

            # Severity based on variance ratio using evidence-based thresholds
            # Reference: Box (1954) suggests ANOVA is robust when variance ratio < 4
            # Commonly used thresholds in statistical software: 4 (critical), 2 (warning)
            if ratio > 4.0:
                severity = "critical"
            elif ratio > 2.0:
                severity = "warning"
            else:
                severity = "minor"

            return {
                "violated": True,
                "test_name": "Levene's Test",
                "severity": severity,
                "p_value": p_value,
                "statistic": stat,
                "message": f"Variance homogeneity violated (ratio={shown}, {p_clause(p_value)})",
                "recommendation": "Use Welch's t-test or non-parametric alternatives",
                "visual_data": self._generate_visual_data(data_arrays),
            }

        # Return test statistics even when assumption is satisfied
        return {"violated": False, "test_name": "Levene's Test", "p_value": p_value, "statistic": stat}

    def _generate_visual_data(self, data_arrays: List[np.ndarray]) -> Dict:
        """Generate variance comparison visualization data"""
        return {
            "variances": [float(np.var(arr, ddof=1)) for arr in data_arrays],
            "std_devs": [float(np.std(arr, ddof=1)) for arr in data_arrays],
            "group_sizes": [len(arr) for arr in data_arrays],
        }


class SimilarShapesValidator:
    """Validates the equal-shape assumption of the rank-based location tests.

    Mann-Whitney U and Kruskal-Wallis are frequently described, including in
    much of the applied literature, as "non-parametric tests of the median".
    They are not. Both test stochastic dominance -- broadly, P(X < Y) != 1/2 --
    and only become tests *of location* under the additional assumption that
    the groups' distributions share a common shape and differ, if at all, by a
    shift. When the shapes differ (unequal spread, opposite skew, one bimodal
    and one not), a significant result still means "these samples do not come
    from the same distribution", but it no longer licenses the conclusion the
    user almost always wants to draw, which is "the groups differ in location".
    Since the shapes can differ while the medians are identical, the direction
    of the reported effect can be the opposite of the direction of the medians.

    Method
    ------
    The assumption is about shape *net of location*, so each group is first
    centred on its own median -- removing exactly the shift the test is about,
    and doing so robustly, which matters because these are rank tests chosen
    precisely when the data are skewed or heavy-tailed. The centred samples are
    then compared with the two-sample Kolmogorov-Smirnov test, whose statistic
    D = sup|F1 - F2| is the largest discrepancy between the two empirical
    distribution functions. For k > 2 groups every pair is compared and alpha
    is Bonferroni-corrected across the k(k-1)/2 pairs.

    Both D and p are used to grade the result. p alone is not enough in either
    direction: at large n a negligible shape difference attains a tiny p, and
    at small n a gross one attains none.

    Severity is deliberately capped at "warning" and never reaches "critical"
    ---------------------------------------------------------------------------
    Two reasons, and the cap is load-bearing in both.

    1. Statistically, differing shapes do not invalidate these tests. The test
       remains a valid test of stochastic dominance; what fails is the *median*
       interpretation of it. Blocking the analysis would overstate the problem.
    2. Structurally, Guardian's own normality and variance validators recommend
       Mann-Whitney and Kruskal-Wallis as the fallback when a parametric
       assumption fails. If this validator could emit a critical violation it
       would set can_proceed = False on the very test Guardian just recommended,
       leaving the user with no test that Guardian permits -- a dead end of the
       kind this project has shipped before. A warning informs without trapping.
    """

    # Below this many observations in a group the empirical distribution
    # function has too few steps for a shape comparison to carry information.
    MIN_N_FOR_SHAPE = 5

    # Grading threshold on D, calibrated rather than guessed.
    #
    # D has no conventional small/medium/large scale, so it was anchored to the
    # thresholds this codebase already uses for the closely related unequal-
    # spread problem: VarianceHomogeneityValidator grades a variance ratio > 2
    # as a warning and > 4 as critical, after Box (1954). Measuring D between
    # median-centred distributions at n = 10^6 per group gives the equivalent
    # points on the D scale, alongside reference shape differences:
    #
    #     D = 0.002   two identical normals
    #     D = 0.031   normal vs t(5)              (heavier tails)
    #     D = 0.055   SD ratio 1.25
    #     D = 0.057   normal vs uniform
    #     D = 0.097   SD ratio 1.5
    #     D = 0.162   SD ratio 2                  <-- Box's warning cut
    #     D = 0.174   normal vs lognormal(0, 1)
    #     D = 0.244   normal vs exponential
    #     D = 0.291   SD ratio 4                  <-- Box's "not robust" cut
    #     D = 0.500   unimodal vs strongly bimodal
    #
    # These are the figures printed by Part 6 of
    # paper/replication/guardian_validator_evidence.py, which measures them on
    # each run and asserts that the constant below still matches the ratio-2
    # row. They are Monte-Carlo estimates and move in the third decimal from
    # seed to seed, so the assertion allows 0.01 rather than demanding equality.
    #
    # The cut is therefore placed at Box's warning equivalent. Anything the
    # variance validator would call a warning or worse, this one calls a
    # warning too; the milder differences that Box's work says these tests
    # tolerate are graded minor. Note that a violation is only raised at all
    # when the KS p-value clears the Bonferroni-corrected alpha, so a trivial
    # difference detected at very large n still grades as minor rather than
    # being escalated by sample size alone.
    D_SUBSTANTIAL = 0.161

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        test_name = "Kolmogorov-Smirnov (median-centred)"

        if data_arrays is None or len(data_arrays) < 2:
            # One group: there is no second shape to compare against.
            #
            # `not_applicable` is load-bearing, not decoration. Without it the
            # audit trail records this as result="pass" and the report comes
            # back with confidence 1.0 -- which is the very defect this
            # validator was written to remove, reintroduced in its own
            # no-op branch. Reachable two ways: a single-group rank-test
            # payload, and any paired design, where analysis_arrays has
            # already collapsed to the one array of differences before the
            # dispatch loop runs. IndependenceValidator sets the same flag.
            return {
                "violated": False,
                "not_applicable": True,
                "test_name": test_name,
                "details": "Fewer than two groups; no shape comparison applies.",
            }

        # Drop non-finite values rather than letting them propagate. A NaN
        # reaching stats.ks_2samp yields a NaN p-value, and `if p < alpha` is
        # False for NaN -- which would read as "assumption satisfied" on data
        # that was never actually compared.
        cleaned = [np.asarray(a, dtype=float) for a in data_arrays]
        cleaned = [a[np.isfinite(a)] for a in cleaned]
        sizes = [int(a.size) for a in cleaned]

        too_small = [i for i, n in enumerate(sizes) if n < self.MIN_N_FOR_SHAPE]
        if too_small:
            # Fail loud, but as a warning, not a block. Reporting this as a
            # clean pass is what the absent validator used to do; reporting it
            # as critical would block small-sample rank tests, which are the
            # main legitimate use of these tests in the first place.
            return {
                "violated": True,
                "test_name": test_name,
                "severity": "warning",
                "message": (
                    f"Equal-shape assumption could NOT be checked: group sizes "
                    f"{sizes} include a group below n={self.MIN_N_FOR_SHAPE}. "
                    f"This is an unverified assumption, not a satisfied one."
                ),
                "recommendation": (
                    # Deliberately free of '<', '>' and '&'. Violation messages
                    # and recommendations are passed to reportlab's Paragraph
                    # mini-XML parser by the PDF report generator, which treats
                    # a bare '<' as an unclosed tag and made
                    # /api/guardian/export/pdf/ return HTTP 500 for every rank
                    # test with a group below MIN_N_FOR_SHAPE. Prose rather
                    # than an escaped entity, so it stays safe in every
                    # renderer this string reaches.
                    "Interpret the result as a test of stochastic dominance -- "
                    "whether values from one group tend to exceed values from "
                    "the other -- rather than as a comparison of medians, since "
                    "the shift-only assumption that makes it a median test is "
                    "unverified here."
                ),
                "visual_data": {"group_sizes": sizes, "checked": False},
            }

        centred = [a - np.median(a) for a in cleaned]

        pairs = [
            (i, j) for i in range(len(centred)) for j in range(i + 1, len(centred))
        ]
        alpha_adj = alpha / len(pairs)  # Bonferroni across pairwise comparisons

        results = []
        for i, j in pairs:
            stat, p_value = stats.ks_2samp(centred[i], centred[j])
            results.append((float(stat), float(p_value), i, j))

        if any(not np.isfinite(p) for _, p, _, _ in results):
            return {
                "violated": True,
                "test_name": test_name,
                "severity": "warning",
                "message": (
                    "Equal-shape assumption could NOT be checked: the "
                    "Kolmogorov-Smirnov comparison returned a non-finite "
                    "p-value. This is an unverified assumption, not a "
                    "satisfied one."
                ),
                "recommendation": (
                    "Inspect the group distributions directly before "
                    "interpreting this test as a comparison of medians."
                ),
                "visual_data": {"group_sizes": sizes, "checked": False},
            }

        # Report the worst pair, ranked by D. D is the effect size of the shape
        # discrepancy; p only says whether it is distinguishable from sampling
        # noise at these sample sizes.
        d_stat, p_value, gi, gj = max(results, key=lambda r: r[0])
        violating = [r for r in results if r[1] < alpha_adj]

        if violating:
            d_stat, p_value, gi, gj = max(violating, key=lambda r: r[0])
            severity = "warning" if d_stat > self.D_SUBSTANTIAL else "minor"

            iqrs = [float(np.subtract(*np.percentile(a, [75, 25]))) for a in cleaned]
            nonzero = [v for v in iqrs if v > 0]
            spread_ratio = (max(nonzero) / min(nonzero)) if len(nonzero) == len(iqrs) and nonzero else None
            spread_note = (
                f" Interquartile spread differs by {spread_ratio:.2f}x."
                if spread_ratio is not None and spread_ratio > 1.5
                else ""
            )

            return {
                "violated": True,
                "test_name": test_name,
                "severity": severity,
                "p_value": p_value,
                "statistic": d_stat,
                "message": (
                    f"Groups {gi + 1} and {gj + 1} have different distribution "
                    f"shapes after median-centring (D={d_stat:.3f}, "
                    f"p={p_value:.4g}).{spread_note} A rank test on these groups "
                    f"tests whether one group's values tend to exceed the "
                    f"other's, which is not the same as a difference in medians."
                ),
                "recommendation": (
                    "Report the result as stochastic dominance rather than as a "
                    "median difference, and give a Hodges-Lehmann shift estimate "
                    "with its confidence interval, or compare the distributions "
                    "directly (e.g. quantile comparison) instead of summarising "
                    "them by one location number."
                ),
                "visual_data": self._generate_visual_data(cleaned, results),
            }

        return {
            "violated": False,
            "test_name": test_name,
            "p_value": p_value,
            "statistic": d_stat,
        }

    @staticmethod
    def _finite_or_none(value) -> Optional[float]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            value = float(value)
        return value if np.isfinite(value) else None

    def _generate_visual_data(
        self, cleaned: List[np.ndarray], results: List
    ) -> Dict:
        """Per-group shape descriptors plus every pairwise KS comparison."""
        return {
            "group_sizes": [int(a.size) for a in cleaned],
            "medians": [float(np.median(a)) for a in cleaned],
            "iqrs": [float(np.subtract(*np.percentile(a, [75, 25]))) for a in cleaned],
            # not defined for a group that does not vary: null, since NaN is not JSON
            "skewness": [self._finite_or_none(stats.skew(a)) for a in cleaned],
            "pairwise_ks": [
                {"groups": [i + 1, j + 1], "D": d, "p_value": p}
                for d, p, i, j in results
            ],
            "checked": True,
        }


class IndependenceValidator:
    """Validates independence of observations via lag-1 autocorrelation.

    NOTE: This is **not** the Durbin-Watson test. Durbin-Watson is
    defined on regression residuals (DW = sum((e_i - e_{i-1})^2) / sum(e_i^2),
    range 0-4); it is meaningful only after a model has been fit. The
    pre-test independence check below works on the *raw* observations
    via the lag-1 Pearson autocorrelation r_1 = corr(x[1:], x[:-1])
    and tests H0: rho_1 = 0 against H1: rho_1 != 0 using
    scipy.stats.pearsonr's exact t-distribution p-value.

    IMPORTANT ASSUMPTION: this test only makes sense when the data
    rows represent successive time points or sequential measurements.
    If the rows have been shuffled or come from independent units
    in unspecified order, the lag-1 autocorrelation is meaningless.

    Because the lag-1 statistic is a function of *arrangement*, running
    it on cross-sectional/omics data can report a spurious "violation"
    that is an artifact of how the samples happen to be ordered. The
    validator is therefore gated: the caller declares whether the
    observation order is temporal/sequential (``sequential_order``).
    When the order is not declared sequential, the check returns a
    "not applicable -- independence is a matter of study design" result
    rather than a lag-1 verdict. Called directly with no flag
    (``sequential_order=None``) it preserves the original behaviour so
    that unit tests of the lag-1 mathematics remain valid.
    """

    def validate(
        self,
        data_arrays: List[np.ndarray],
        alpha: float = 0.05,
        sequential_order: Optional[bool] = None,
    ) -> Dict:
        """Test for lag-1 serial autocorrelation in each input array.

        Returns a violation if any group's lag-1 autocorrelation is
        statistically significant at the given alpha AND practically
        meaningful (|r| > 0.3 warning / |r| > 0.5 critical).

        ``sequential_order`` gates the check:
          * ``False`` -- the caller has declared the observation order is
            not temporal/sequential (e.g. a cross-sectional or omics
            matrix), so the lag-1 test is not informative and the
            validator returns a non-violating "not applicable" result
            that refers independence to study design.
          * ``True`` / ``None`` -- run the lag-1 autocorrelation test.
            ``None`` (the default when the validator is called directly,
            i.e. order unspecified) preserves the historical behaviour.
        """
        if sequential_order is False:
            return {
                "violated": False,
                "not_applicable": True,
                "test_name": "Independence (study design)",
                "statistic": None,
                "p_value": None,
                "message": (
                    "Independence was not auto-tested: the lag-1 "
                    "autocorrelation check is only informative for data "
                    "in time/sequence order, and the observation order "
                    "was not declared sequential. Independence here is a "
                    "matter of study design (randomisation, clustering, "
                    "repeated measures)."
                ),
                "recommendation": (
                    "Confirm from the study design that observations are "
                    "independent. If the rows are a genuine time series or "
                    "repeated-measures sequence, re-run declaring the "
                    "observation order as sequential to enable the lag-1 "
                    "autocorrelation check."
                ),
            }

        max_autocorr = 0.0
        max_p = 1.0
        tested = 0
        failed = None
        for arr in data_arrays:
            if len(arr) < MIN_N_LAG1:
                continue

            # Lag-1 Pearson autocorrelation with proper p-value.
            # scipy.stats.pearsonr returns (r, two-sided p-value) using
            # the t-distribution under H0: r = 0.
            try:
                r, p = stats.pearsonr(arr[:-1], arr[1:])
            except Exception as exc:
                failed = exc
                continue
            autocorr = float(r)
            p_value = float(p)
            if not (np.isfinite(autocorr) and np.isfinite(p_value)):
                failed = ValueError("the lag-1 correlation is not finite")
                continue
            tested += 1

            if abs(autocorr) > abs(max_autocorr):
                max_autocorr = autocorr
                max_p = p_value

            # Combine practical-significance threshold with statistical
            # significance: an autocorrelation of |r|=0.3 in n=10000 may
            # be statistically significant but practically negligible,
            # while |r|=0.6 in n=12 may not reach significance but is
            # likely a structural problem. Require BOTH p < alpha and
            # |r| > 0.3 to flag a warning, p < alpha and |r| > 0.5 for
            # critical.
            if p_value < alpha and abs(autocorr) > 0.3:
                severity = "critical" if abs(autocorr) > 0.5 else "warning"
                return {
                    "violated": True,
                    "test_name": "Lag-1 Autocorrelation (Pearson)",
                    "severity": severity,
                    "statistic": autocorr,
                    "p_value": p_value,
                    "message": (
                        f"Independence assumption violated "
                        f"(lag-1 r={autocorr:.3f}, {p_clause(p_value)}). "
                        "NOTE: assumes rows are in time/sequence order; "
                        "ignore if data are cross-sectional."
                    ),
                    "recommendation": (
                        "Check for time-series structure or repeated "
                        "measures; if data are cross-sectional, this "
                        "test is not informative — use Expert Mode to "
                        "proceed."
                    ),
                }

        if tested == 0:
            # Nothing was tested: every array is too short, or the correlation could not be
            # computed. That is not "no autocorrelation detected", which this used to report.
            if failed is not None:
                reason, why = Reason.DIAGNOSTIC_ERROR, f"it could not be computed ({failed})"
            else:
                reason, why = Reason.TOO_FEW_OBSERVATIONS, f"it needs at least {MIN_N_LAG1} observations in sequence"
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": reason.value,
                "test_name": "Lag-1 Autocorrelation (Pearson)",
                "message": f"The lag-1 check was not made: {why}.",
                "recommendation": "",
            }

        return {
            "violated": False,
            "test_name": "Lag-1 Autocorrelation (Pearson)",
            "statistic": max_autocorr if abs(max_autocorr) > 0 else None,
            "p_value": max_p if abs(max_autocorr) > 0 else None,
            "message": (
                "No significant lag-1 autocorrelation detected. "
                "(Result assumes rows are in time/sequence order.)"
            ),
        }


class OutlierDetector:
    """Detects and reports outliers in the data"""

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """Detect outliers using IQR and Z-score methods"""

        all_outliers = []

        for i, arr in enumerate(data_arrays):
            # IQR method
            Q1, Q3 = np.percentile(arr, [25, 75])
            IQR = Q3 - Q1
            lower_bound = Q1 - 1.5 * IQR
            upper_bound = Q3 + 1.5 * IQR

            outliers_iqr = arr[(arr < lower_bound) | (arr > upper_bound)]

            # Z-score method (for normally distributed data)
            z_scores = np.abs(stats.zscore(arr))
            outliers_z = arr[z_scores > 3]

            # Combine both methods
            outliers = np.unique(np.concatenate([outliers_iqr, outliers_z]))

            if len(outliers) > 0:
                all_outliers.append(
                    {
                        "group": i + 1,
                        "count": len(outliers),
                        "percentage": len(outliers) / len(arr) * 100,
                        "values": outliers.tolist(),
                    }
                )

        if all_outliers:
            total_percentage = np.mean([o["percentage"] for o in all_outliers])

            # Severity based on percentage of outliers
            if total_percentage > 10:
                severity = "critical"
            elif total_percentage > 5:
                severity = "warning"
            else:
                severity = "minor"

            return {
                "violated": True,
                "test_name": "Outlier Detection (IQR + Z-score)",
                "severity": severity,
                "message": f"{total_percentage:.1f}% of data are outliers",
                "recommendation": "Investigate outliers, consider robust methods or transformation",
                "visual_data": {"outliers": all_outliers},
            }

        return {"violated": False}


class SampleSizeValidator:
    """Validates adequate sample size for the test"""

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """Check if sample size is adequate for the test"""

        min_size = min(len(arr) for arr in data_arrays)

        # Evidence-based sample size thresholds:
        # - n < 3: Cannot compute variance reliably
        # - n < 20: Small sample; CLT approximations may not hold well
        # - n >= 20: Generally adequate for parametric tests (common threshold in literature)
        # Reference: Central Limit Theorem convergence rates improve significantly around n=20-30

        if min_size < 3:
            return {
                "violated": True,
                "test_name": "Sample Size Check",
                "severity": "critical",
                "message": f"Sample size too small (n={min_size})",
                "recommendation": "Minimum n=3 required, n≥20 recommended for parametric tests",
            }
        elif min_size < 20:
            return {
                "violated": True,
                "test_name": "Sample Size Check",
                "severity": "warning",
                "message": f"Small sample size (n={min_size}) may affect test validity",
                "recommendation": "Consider non-parametric tests or collect more data",
            }

        return {"violated": False}


class ModalityDetector:
    """Detects multimodality in distributions"""

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """Detect multimodality using Hartigan's dip test approximation"""

        for arr in data_arrays:
            # Skip if sample too small
            if len(arr) < 20:
                continue

            # Simple peak detection in KDE (optimized with fewer points)
            kde = stats.gaussian_kde(arr)
            x_range = np.linspace(arr.min(), arr.max(), 50)  # Reduced from 200 to 50
            density = kde(x_range)

            # Find peaks
            peaks = []
            for i in range(1, len(density) - 1):
                if density[i] > density[i - 1] and density[i] > density[i + 1]:
                    peaks.append(i)

            if len(peaks) > 1:
                # Check if peaks are significant
                peak_heights = [density[p] for p in peaks]
                max_height = max(peak_heights)
                significant_peaks = [h for h in peak_heights if h > max_height * 0.3]

                if len(significant_peaks) > 1:
                    return {
                        "violated": True,
                        "test_name": "Modality Detection",
                        "severity": "warning",
                        "message": f"Distribution appears multimodal ({len(significant_peaks)} modes)",
                        "recommendation": "Consider analyzing subgroups separately",
                        "visual_data": {"kde_x": x_range.tolist(), "kde_y": density.tolist(), "peaks": peaks},
                    }

        return {"violated": False}


class LinearityValidator:
    """
    Validates linearity assumption for regression and correlation

    Uses residual analysis to detect non-linear relationships:
    - Fits linear regression and examines residuals
    - Applies runs test to detect patterns in residuals
    - Calculates R-squared for polynomial fit comparison
    """

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """
        Check linearity assumption using residual analysis

        For regression: requires exactly 2 arrays (X and Y)
        For correlation: also requires 2 arrays

        Any other number of arrays is an input error. (It used to return a bare
        {"violated": False}, which the report recorded as a passed check.) Fewer
        than 3 points is "not evaluable": a line fits two points exactly, so
        there is nothing to assess, and it used to be graded a critical violation.
        """

        if len(data_arrays) != 2:
            raise GuardianInputError(
                f"The linearity check needs two variables (x and y); it was given {len(data_arrays)} "
                f"array{'s' if len(data_arrays) != 1 else ''}."
            )

        x = data_arrays[0]
        y = data_arrays[1]

        if len(x) < MIN_N_LINEARITY:
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": Reason.TOO_FEW_OBSERVATIONS.value,
                "test_name": "Linearity Check",
                "message": f"Linearity was not assessed: n = {len(x)} is below {MIN_N_LINEARITY}.",
                "recommendation": "",
            }

        # Fit linear regression
        from sklearn.linear_model import LinearRegression
        from sklearn.preprocessing import PolynomialFeatures
        from sklearn.metrics import r2_score

        # Reshape data for sklearn
        X = x.reshape(-1, 1)

        # Fit linear model
        linear_model = LinearRegression()
        linear_model.fit(X, y)
        y_pred_linear = linear_model.predict(X)
        residuals = y - y_pred_linear
        r2_linear = r2_score(y, y_pred_linear)

        # Fit quadratic model to compare
        poly_features = PolynomialFeatures(degree=2)
        X_poly = poly_features.fit_transform(X)
        poly_model = LinearRegression()
        poly_model.fit(X_poly, y)
        y_pred_poly = poly_model.predict(X_poly)
        r2_poly = r2_score(y, y_pred_poly)

        # Calculate improvement in R² with polynomial fit
        r2_improvement = r2_poly - r2_linear

        # Runs test on residuals to detect patterns
        runs_test_result = self._runs_test(residuals)

        # Check sample size - runs test requires n ≥ 20 for adequate statistical power
        # For n < 20, we'll still run tests but warn about low power
        n = len(x)
        low_power_warning = None
        if n < 20:
            low_power_warning = (
                f"Small sample size (n={n}) limits statistical power for linearity testing. "
                f"Runs test may fail to detect non-linearity with fewer than 20 observations. "
                f"Visual inspection of residual plots recommended."
            )

        # Determine if linearity is violated
        # Criteria:
        # 1. Polynomial fit improves R² significantly (> 0.05 for warning, > 0.10 for critical)
        # 2. Runs test detects pattern in residuals (primary indicator, but requires n ≥ 20)
        #
        # Statistical Note: Runs test has low power when n < 20
        # - At n=8, even perfect quadratic patterns may not reach significance (p<0.05)
        # - At n=20+, runs test reliably detects non-linear patterns
        # - We do NOT lower thresholds to compensate - that would be statistically unsound

        violated = False
        severity = "minor"

        # Runs test is primary indicator of non-linearity (reliable for n ≥ 20)
        if runs_test_result["pattern_detected"]:
            violated = True
            severity = "critical"  # Pattern in residuals is serious

        # R² improvement provides additional evidence
        # Thresholds based on standard statistical practice:
        # - 10%+ improvement: Strong evidence of non-linearity
        # - 5-10% improvement: Moderate evidence (warning level)
        if r2_improvement > 0.10:  # Polynomial explains 10%+ more variance
            violated = True
            severity = "critical"
        elif r2_improvement > 0.05:  # Polynomial explains 5-10% more variance
            violated = True
            if severity != "critical":  # Don't downgrade if runs test already critical
                severity = "warning"

        if violated:
            # Build message with low power warning if applicable
            base_message = f"Linearity violated (R² improvement with polynomial: {r2_improvement:.3f})"
            if low_power_warning:
                message = f"{base_message}. NOTE: {low_power_warning}"
            else:
                message = base_message

            return {
                "violated": True,
                "test_name": "Linearity Check (Residual Analysis)",
                "severity": severity,
                "p_value": runs_test_result.get("p_value"),
                "statistic": r2_improvement,
                "message": message,
                "recommendation": "Consider polynomial regression, transformation (log, sqrt), or GAM",
                "visual_data": {
                    "x": x.tolist(),
                    "y": y.tolist(),
                    "y_pred_linear": y_pred_linear.tolist(),
                    "y_pred_poly": y_pred_poly.tolist(),
                    "residuals": residuals.tolist(),
                    "r2_linear": float(r2_linear),
                    "r2_poly": float(r2_poly),
                    "r2_improvement": float(r2_improvement),
                    "sample_size": n,
                    "runs_test_p_value": runs_test_result.get("p_value"),
                },
            }

        # No violation detected, but still warn about low power if applicable
        base_message = f"Linearity assumption satisfied (R² linear: {r2_linear:.3f})"
        if low_power_warning:
            message = f"{base_message}. NOTE: {low_power_warning}"
        else:
            message = base_message

        return {
            "violated": False,
            "test_name": "Linearity Check (Residual Analysis)",
            "statistic": r2_improvement,
            "message": message,
            "visual_data": {"sample_size": n, "runs_test_p_value": runs_test_result.get("p_value")},
        }

    def _runs_test(self, residuals: np.ndarray) -> Dict:
        """
        Wald-Wolfowitz runs test to detect non-random patterns in residuals.

        Residuals are dichotomized about their median and the number of runs is compared
        with the number expected if the signs were in random order. Too few runs means the
        residuals cluster -- the signature of a systematic (e.g. curved) departure from the
        fitted model.

        Where the test is undefined it returns p_value = None. It used to return 0.0 and
        1.0 in those two branches, and the caller reads `pattern_detected` to decide whether
        to raise a CRITICAL linearity violation:

          - `n1 == 0` (every residual on one side of the median) returned p = 0.0 and
            pattern_detected = True. A perfectly CONSTANT response gives residuals that are
            all exactly zero, so all of them equal the median, so n1 = 0 -- and Guardian
            declared a flat line "critically non-linear" with a p-value of zero.
          - `variance_runs == 0` returned p = 1.0 and pattern_detected = False: a clean bill
            of health from a test that could not be computed.

        Neither number was a probability of anything.
        """
        residuals = np.asarray(residuals, dtype=float)
        median = np.median(residuals)

        # Ties with the median carry no directional information. The standard median-based
        # runs test discards them rather than silently lumping them in below (which is what
        # `residuals > median` did, and why constant residuals came out as "all below").
        signs = residuals[residuals != median]
        binary = (signs > median).astype(int)

        n1 = int(np.sum(binary == 1))
        n2 = int(np.sum(binary == 0))
        n = n1 + n2

        undefined = {"pattern_detected": None, "p_value": None, "runs": None, "expected_runs": None}

        if n1 == 0 or n2 == 0:
            return {
                **undefined,
                "reason": (
                    "Every residual lies on the same side of its own median (or all residuals "
                    "are identical), so there is no sequence of signs to count runs in."
                ),
            }

        # Count runs in the tie-free sequence
        runs = 1
        for i in range(1, len(binary)):
            if binary[i] != binary[i - 1]:
                runs += 1

        # Expected runs and variance under the null hypothesis of random order
        expected_runs = (2 * n1 * n2) / n + 1
        variance_runs = (2 * n1 * n2 * (2 * n1 * n2 - n)) / (n**2 * (n - 1)) if n > 1 else 0.0

        if variance_runs <= 0:
            return {
                **undefined,
                "reason": (
                    f"The null distribution of the number of runs has zero variance at "
                    f"n1={n1}, n2={n2}: every ordering gives the same number of runs, so no "
                    f"ordering is more surprising than any other."
                ),
            }

        # Z-score, with the usual continuity correction (runs is a discrete count).
        deviation = runs - expected_runs
        correction = -0.5 if deviation > 0 else 0.5
        z_score = (deviation + correction) / np.sqrt(variance_runs) if abs(deviation) > 0.5 else 0.0

        # Two-tailed p-value
        p_value = 2 * (stats.norm.sf(abs(z_score)))

        # Pattern detected if the run count is surprising in either direction
        pattern_detected = bool(p_value < 0.05)

        return {
            "pattern_detected": pattern_detected,
            "p_value": float(p_value),
            "runs": runs,
            "expected_runs": float(expected_runs),
            "n_tied_with_median": int(len(residuals) - n),
        }


class HomoscedasticityValidator:
    """
    Validates homoscedasticity (constant variance) assumption for regression

    Uses Breusch-Pagan test and visual inspection of residuals
    """

    def validate(self, data_arrays: List[np.ndarray], alpha: float = 0.05) -> Dict:
        """
        Check homoscedasticity using Breusch-Pagan test

        Tests if variance of residuals is constant across predicted values

        Any other number of arrays than two is an input error, and fewer than 10
        points is "not evaluable". (Both used to return a bare {"violated": False},
        which the report recorded as a passed check.)
        """

        if len(data_arrays) != 2:
            raise GuardianInputError(
                f"The constant-variance check needs two variables (x and y); it was given {len(data_arrays)} "
                f"array{'s' if len(data_arrays) != 1 else ''}."
            )

        x = data_arrays[0]
        y = data_arrays[1]

        if len(x) < MIN_N_HOMOSCEDASTICITY:
            return {
                "violated": False,
                "not_evaluable": True,
                "reason": Reason.TOO_FEW_OBSERVATIONS.value,
                "test_name": "Breusch-Pagan Test",
                "message": (
                    f"Constant variance of the residuals was not assessed: n = {len(x)} is below "
                    f"{MIN_N_HOMOSCEDASTICITY}."
                ),
                "recommendation": "",
            }

        # Fit linear regression
        from sklearn.linear_model import LinearRegression

        X = x.reshape(-1, 1)
        model = LinearRegression()
        model.fit(X, y)
        y_pred = model.predict(X)
        residuals = y - y_pred

        # Breusch-Pagan test
        # Regress squared residuals on X to test for heteroscedasticity
        residuals_squared = residuals**2

        bp_model = LinearRegression()
        bp_model.fit(X, residuals_squared)
        r2_bp = bp_model.score(X, residuals_squared)

        # Test statistic: n * R²
        n = len(residuals)
        bp_statistic = n * r2_bp

        # Under null hypothesis, follows chi-square(1) distribution
        p_value = stats.chi2.sf(bp_statistic, df=1)

        if p_value < alpha:
            # Check variance ratio across fitted values
            sorted_indices = np.argsort(y_pred)
            first_half = residuals[sorted_indices[: n // 2]]
            second_half = residuals[sorted_indices[n // 2 :]]

            # The `+ 1e-10` here was not a rounding guard, it was a verdict generator: when the
            # first half has zero variance the ratio becomes ~1e10, which sails past the > 4.0
            # threshold below and is reported as CRITICAL heteroscedasticity. The severity was
            # manufactured by the epsilon rather than measured from the data.
            var_first = np.var(first_half, ddof=1)
            var_second = np.var(second_half, ddof=1)
            var_ratio = var_second / var_first if var_first > 0 else None

            # Determine severity using evidence-based thresholds
            # Variance ratio > 4 or < 0.25 indicates severe heteroscedasticity
            # Variance ratio > 2 or < 0.5 indicates moderate heteroscedasticity
            # Reference: Consistent with Box (1954) and standard regression diagnostics
            if var_ratio is None:
                # One half of the fitted range has no residual variance at all. The Breusch-Pagan
                # test above already rejected homoscedasticity, so the violation is real -- but
                # the ratio that grades its SEVERITY cannot be computed, so it is not graded.
                severity = "warning"
            elif var_ratio > 4.0 or var_ratio < 0.25:
                severity = "critical"
            elif var_ratio > 2.0 or var_ratio < 0.5:
                severity = "warning"
            else:
                severity = "minor"

            return {
                "violated": True,
                "test_name": "Breusch-Pagan Test",
                "severity": severity,
                "p_value": float(p_value),
                "statistic": float(bp_statistic),
                "message": (
                    f"Homoscedasticity violated (BP test {p_clause(p_value)}, "
                    + ("variance ratio not computed: one half of the fitted range has no residual variance)"
                       if var_ratio is None else f"variance ratio={var_ratio:.2f})")
                ),
                "recommendation": "Consider weighted least squares, robust regression, or transformation",
                "visual_data": {
                    "fitted_values": y_pred.tolist(),
                    "residuals": residuals.tolist(),
                    "variance_ratio": None if var_ratio is None else float(var_ratio),
                },
            }

        return {
            "violated": False,
            "test_name": "Breusch-Pagan Test",
            "p_value": float(p_value),
            "statistic": float(bp_statistic),
        }
