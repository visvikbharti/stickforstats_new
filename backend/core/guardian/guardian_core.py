"""
Statistical Guardian Core System
================================
Automatic assumption validation system that helps prevent statistical errors.
Validates assumptions before analysis and provides actionable recommendations.
"""

import numpy as np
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
    from .router import _flat      # one rule for "no variation": a tolerance, never an exact zero

    if _flat(x):
        return Reason.ZERO_VARIANCE, "all values are identical"
    distinct = int(np.unique(x).size)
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
        self.test_requirements["t_test"] = procedures.requirements(procedures.COLLAPSED["t_test"]["independent"])
        self.test_requirements["anova"] = procedures.requirements(procedures.COLLAPSED["anova"]["between"])

        # Initialize visualization and effect size calculators
        self.viz_generator = VisualizationGenerator()
        self.effect_calculator = EffectSizeCalculator()

        # Context-aware severity adjuster (v2)
        self.severity_adjuster = ContextualSeverityAdjuster()

        self._assert_every_requirement_is_implemented()

    # Requirements that are legitimately absent from ``self.validators``
    # because a dedicated code path evaluates them instead of the generic
    # validator loop. ``expected_frequencies`` is computed inside
    # ``_check_contingency``, which builds its own report from the observed
    # table rather than from ``analysis_arrays``; so is ``table_is_2x2``, the
    # condition of Fisher's exact test.
    _SPECIALLY_DISPATCHED_REQUIREMENTS = frozenset({"expected_frequencies", "table_is_2x2"})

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
        """Fail at construction if a declared assumption has no implementation.

        The validator loop in ``check()`` reads ``if req in self.validators``,
        so a requirement with no registered validator is skipped in silence --
        while ``assumptions_checked`` is populated from the *requirements* list
        and therefore still names it. The result is a report that claims an
        assumption was checked, finds no violation because nothing ran, and
        returns full confidence.

        That is not hypothetical. ``similar_shapes`` sat in ``mann_whitney`` and
        ``kruskal_wallis`` with no validator behind it: normal-versus-exponential
        data, a 100x spread difference and strong bimodality all returned zero
        violations and confidence 1.0, with "similar_shapes" listed as checked.
        The check now exists, and this assertion is what stops the next
        requirement added to the table above from repeating the same silence.
        """
        declared = {
            req
            for requirements in self.test_requirements.values()
            for req in requirements
        }
        missing = sorted(
            {self._REQUIREMENT_VALIDATOR.get(req, req) for req in declared}
            - set(self.validators) - self._SPECIALLY_DISPATCHED_REQUIREMENTS
        )
        if missing:
            raise RuntimeError(
                f"Guardian is misconfigured: test_requirements declares "
                f"{missing}, which no registered validator implements and no "
                f"dedicated code path handles. Guardian would report these as "
                f"checked assumptions while never evaluating them, yielding "
                f"reports with unearned confidence. Either implement a "
                f"validator and register it in self.validators, or remove the "
                f"requirement from test_requirements."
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
        # --- t-tests. The bare names take their design from the request or from the data ---
        "t": "t_test",
        "ttest": "t_test",
        "t_tests": "t_test",
        "students_t": "t_test",
        "student_t": "t_test",
        "student_t_test": "t_test",
        "students_t_test": "t_test",
        "one_sample": "one_sample_t",
        "one_sample_t_test": "one_sample_t",
        "one_sample_ttest": "one_sample_t",
        "paired": "paired_t",
        "paired_t_test": "paired_t",
        "paired_ttest": "paired_t",
        "paired_samples_t_test": "paired_t",
        "two_sample": "independent_t",
        "two_sample_t": "independent_t",
        "two_sample_t_test": "independent_t",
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
            | set(procedures.COLLAPSED)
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
        # The result is a procedure of the registry, one of the two collapsed names
        # ("t_test", "anova"; check() settles those with the design), or a test type the
        # registry does not hold yet.
        if key in self._TEST_TYPE_ALIASES:
            return self._TEST_TYPE_ALIASES[key]
        if key in procedures.COLLAPSED or key in procedures.UNREGISTERED:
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

    def check(
        self,
        data: Any,
        test_type: str,
        alpha: float = 0.05,
        observation_order: Optional[str] = None,
        design: Optional[str] = None,
        welch: bool = False,
    ) -> GuardianReport:
        """
        Main Guardian check - validates all assumptions for a given test

        Parameters:
        -----------
        data : array-like or dict
            The data to validate
        test_type : str
            The statistical test to be performed
        alpha : float
            Significance level for assumption tests
        observation_order : str, optional
            Declares what the row order of the data means. Pass
            ``"sequential"`` (or ``"temporal"``/``"time_series"``/etc.) when
            the rows are a genuine time series or sequence. The declaration is
            used by linear regression only, where it runs the lag-1
            autocorrelation check (``serial_independence``). Every other test
            reports under ``information`` that the declaration was not used:
            independence of the units is a matter of the design and is not
            tested from the row order. (Until v1.3.0 the lag-1 check ran under
            "independence" for every test type that listed it.)
        welch : bool
            Check a t-test that is run as Welch's: equal variances is not an
            assumption, so the variance check goes to ``information`` and is
            never a violation. The same as naming "welch_t": since v1.3.0 that
            name is checked as Welch's test for every caller.

        Returns:
        --------
        GuardianReport : Complete assessment with recommendations
        """

        # Resolve the test_type FIRST. An unrecognised string must never reach
        # the requirement lookup, where `.get(test_type, [])` turned it into a
        # zero-check report with confidence 1.0.
        target = self._canonical_test_type(test_type)
        # Whether the caller declared the rows to be in time or sequence order.
        sequential_order = (
            observation_order is not None
            and str(observation_order).strip().lower()
            in self._SEQUENTIAL_ORDER_VALUES
        )
        # The collapsed name the plotting, effect-size and severity helpers key on
        # ("t_test", "anova", "pearson", ...). It no longer decides which assumptions are checked.
        canonical_test_type = procedures.engine_family(target)
        if design is None:
            design = procedures.implied_design(target)

        # A categorical test hands us a contingency TABLE plus string category
        # labels -- not numeric group arrays. Normality, variance homogeneity and
        # skewness are meaningless on that payload, and _prepare_data would build
        # a 2-D array and two string arrays that took _summarize_data down with
        # "only 0-dimensional arrays can be converted to Python scalars" -- a 500
        # that made the Guardian silently unavailable on every chi-square. Route
        # it instead to the assumption that actually governs a chi-square test:
        # the expected cell frequencies (Cochran's rule).
        contingency_without_table = False
        if canonical_test_type == "chi_square":
            observed = self._extract_contingency(data)
            if observed is not None:
                return self._check_contingency(observed, test_type, target, sequential_declared=sequential_order)
            # No DECLARED table, so Cochran's rule cannot be evaluated. The
            # numeric path below is still the right destination -- the cascade
            # engine legitimately passes two raw 1-D code vectors here, and
            # sniffing them as a table would misread 2x100 observations as a
            # 2x100 contingency table (see _extract_contingency).
            #
            # But `expected_frequencies` must then NOT be reported as checked.
            # It used to be: the dispatch loop skipped it (no registered
            # validator), while assumptions_checked -- built from the
            # requirements list -- still named it. Executed, a table passed as
            # [[[1, 2], [3, 4]]] returned assumptions_checked
            # ['expected_frequencies', 'independence'], zero violations,
            # confidence 1.000 and can_proceed True, with the audit trail
            # recording expected_frequencies as "skipped". The SAME table
            # declared as {"observed": ...} is a critical violation with
            # confidence 0.167. So the more careless the caller, the cleaner the
            # report -- and this is reachable from the manuscript verifier,
            # which certified a grossly Cochran-violating chi-square as
            # assumption-clean.
            contingency_without_table = True

        # Prepare data
        data_arrays = self._prepare_data(data)

        # Refuse to certify data that cannot be validated at all (empty or
        # single-observation groups). Must happen BEFORE any validator runs:
        # np.percentile raised an uncaught IndexError at n=0, and at n=1 Levene
        # and the z-score return NaN, which `if p < alpha` records as a passed
        # assumption -- a confident report on unvalidatable data.
        self._require_checkable_data(data_arrays)

        # Resolve the design (one_sample / paired / independent for t_test;
        # between / repeated for anova) so downstream checks and recommendations
        # are design-correct rather than keyed on the collapsed test_type.
        design = self._normalize_design(canonical_test_type, design, data_arrays)

        # The procedure whose assumptions are checked, and its own list of checks. A paired or
        # one-sample t-test has no variance check and Welch's tests have it as information only,
        # because that is what their entries in the registry say; until v1.3.0 each of those was
        # a special case written here against one shared t-test list.
        procedure = procedures.procedure_for(target, design, welch=welch)
        requirements = procedures.requirements(procedure)

        # See the contingency branch above: without a declared table the
        # expected-frequency rule is unevaluated, so it must leave
        # assumptions_checked rather than sit there looking verified.
        if contingency_without_table:
            requirements = [r for r in requirements if r not in self._SPECIALLY_DISPATCHED_REQUIREMENTS]

        # For a paired design the t-test operates on the differences, so
        # normality and outliers must be assessed on the differences — not on
        # the raw columns. Build the analysis arrays accordingly; independent
        # and one-sample designs analyse the arrays as given.
        analysis_arrays = data_arrays
        pairs_left_out = None
        if design == "paired" and len(data_arrays) >= 2:
            # Position i of one column is the same unit as position i of the other. Columns of
            # different length were cut to the shorter one and subtracted, which pairs different
            # units without a word; they are refused. A pair with a missing value is left out as a pair.
            first = np.asarray(data_arrays[0], dtype=float).ravel()
            second = np.asarray(data_arrays[1], dtype=float).ravel()
            if first.size != second.size:
                raise GuardianInputError(
                    "A paired design needs two columns of the same length: position i of one column is the same "
                    f"unit as position i of the other. The columns hold {first.size} and {second.size} values."
                )
            complete = np.isfinite(first) & np.isfinite(second)
            if int(complete.sum()) < self._MIN_OBSERVATIONS:
                raise GuardianInputError(
                    f"A paired design needs at least {self._MIN_OBSERVATIONS} complete pairs; "
                    f"{int(complete.sum())} of the {first.size} pairs have a value in both columns."
                )
            pairs_left_out = (int((~complete).sum()), int(first.size))
            analysis_arrays = [first[complete] - second[complete]]
            from .router import _flat, _size_of

            # Judged against the size of the two columns: differences that are rounding noise around
            # a constant shift are identical too (10.1 - 0.1 and 20.1 - 10.1 differ in the last bit).
            columns = [first[complete], second[complete]]
            if _flat(np.asarray(analysis_arrays[0], dtype=float), _size_of(*columns)):
                raise GuardianInputError(
                    "Guardian cannot validate data: every within-pair difference is identical, "
                    "so there is no variation to test. No report is produced."
                )

        # Checks the registry lists as information for this procedure: reported, never a
        # violation. Today that is the equality of variances for Welch's two tests.
        information = []
        if pairs_left_out is not None and pairs_left_out[0]:
            information.append({
                "assumption": "paired_design",
                "test_name": "Complete pairs",
                "p_value": None,
                "statistic": None,
                "message": (f"{pairs_left_out[0]} of {pairs_left_out[1]} pairs have a missing value and were left out "
                            "as pairs; the checks were run on the differences of the complete pairs."),
            })
        for name in procedures.informational(procedure):
            if len(analysis_arrays) < 2:
                continue
            checked = self.validators[name].validate(analysis_arrays, alpha)

            def finite(value):
                # Levene's p is NaN when a group is constant; JSON has no NaN.
                return float(value) if value is not None and np.isfinite(value) else None

            information.append({
                "assumption": name,
                "test_name": checked.get("test_name", "Levene's Test"),
                "p_value": finite(checked.get("p_value")),
                "statistic": finite(checked.get("statistic")),
                "message": (
                    "Welch's ANOVA does not assume equal variances" if procedure == "welch_anova"
                    else "Welch's test does not assume equal variances"
                ),
            })

        # A declaration that is not used is said to be not used. The lag-1 check is listed for
        # linear regression only; no other test has a check for serial dependence.
        if sequential_order and "serial_independence" not in requirements:
            information.append(dict(self._SEQUENTIAL_NOT_USED))

        violations = []
        not_evaluable = []
        visual_evidence = {}
        audit_trail = []

        # Check each assumption
        now_iso = datetime.now(timezone.utc).isoformat()
        for req in requirements:
            if self._REQUIREMENT_VALIDATOR.get(req, req) in self.validators:
                validator = self.validators[self._REQUIREMENT_VALIDATOR.get(req, req)]
                try:
                    if req == "independence":
                        # The unit of analysis is a matter of the design. It is not tested from
                        # the row order, whatever was declared about that order.
                        result = validator.validate(analysis_arrays, alpha, sequential_order=False)
                    elif req == "serial_independence":
                        if sequential_order:
                            result = validator.validate(analysis_arrays, alpha, sequential_order=True)
                        else:
                            result = {
                                "violated": False,
                                "not_applicable": True,
                                "test_name": "Lag-1 Autocorrelation (Pearson)",
                                "message": (
                                    "The row order was not declared sequential, so the lag-1 "
                                    "check does not apply."
                                ),
                            }
                    else:
                        result = validator.validate(analysis_arrays, alpha)
                except GuardianInputError as exc:
                    # The check was handed input it is not defined on: the linearity check needs
                    # two variables, and a request can arrive with one. That is not a pass. The
                    # check is reported as not evaluable, with what it needs, and the other
                    # checks of the request are still made.
                    result = {
                        "violated": False,
                        "not_evaluable": True,
                        "reason": Reason.DIAGNOSTIC_ERROR.value,
                        "test_name": f"{req.replace('_', ' ').capitalize()} check",
                        "message": str(exc),
                        "recommendation": "",
                    }

                # One typed outcome per validator result. Until v1.3.0 this read
                # `if result["violated"]`, so a validator that returned a NaN p-value
                # (Levene's test on a constant group) was recorded as a pass:
                # `nan < alpha` is False. A non-finite value is now "not evaluable".
                outcome = self._outcome(req, result)
                if outcome.status is Status.VIOLATED:
                    violations.append(
                        AssumptionViolation(
                            assumption=req,
                            test_name=result["test_name"],
                            severity=result["severity"],
                            p_value=result.get("p_value"),
                            statistic=result.get("statistic"),
                            message=result["message"],
                            recommendation=result["recommendation"],
                            visual_evidence=result.get("visual_data"),
                        )
                    )
                    # Audit: record violation
                    audit_trail.append(
                        GuardianAuditEntry(
                            timestamp=now_iso,
                            assumption=req,
                            test_performed=result["test_name"],
                            result="violation",
                            severity=result["severity"],
                            p_value=result.get("p_value"),
                            citation=self._get_citation_for_assumption(req),
                        )
                    )
                elif outcome.status is Status.NOT_EVALUABLE:
                    # The check applies and could not be computed. Not a pass, not a violation.
                    not_evaluable.append({
                        "assumption": req,
                        "test_name": outcome.diagnostic,
                        "reason": outcome.reason.value,
                        "message": outcome.message,
                    })
                    audit_trail.append(
                        GuardianAuditEntry(
                            timestamp=now_iso,
                            assumption=req,
                            test_performed=outcome.diagnostic,
                            result="not_evaluable",
                            severity="none",
                            p_value=None,
                            citation=self._get_citation_for_assumption(req),
                        )
                    )
                else:
                    # Audit: record pass, or "not_applicable" when a
                    # validator (e.g. independence on non-sequential data)
                    # declined to test rather than passing.
                    audit_trail.append(
                        GuardianAuditEntry(
                            timestamp=now_iso,
                            assumption=req,
                            test_performed=outcome.diagnostic,
                            result=(
                                "not_applicable"
                                if outcome.status is Status.NOT_APPLICABLE
                                else "pass"
                            ),
                            severity="none",
                            p_value=outcome.p_value,
                            citation=self._get_citation_for_assumption(req),
                        )
                    )

                if result.get("visual_data"):
                    visual_evidence[req] = result["visual_data"]
            else:
                # Validator not available for this requirement
                audit_trail.append(
                    GuardianAuditEntry(
                        timestamp=now_iso,
                        assumption=req,
                        test_performed="N/A",
                        result="skipped",
                        severity="none",
                    )
                )

        # Apply context-aware severity adjustments (Guardian v2). Use the
        # analysis arrays (differences for a paired design) so the CLT-based
        # downgrade keys off the effective sample the test actually uses.
        sample_sizes = [len(arr) for arr in analysis_arrays]
        group_sizes = (
            sample_sizes if len(analysis_arrays) > 1 else []
        )
        context_adjusted = False

        if violations:
            adjusted_violations, adj_descriptions = (
                self.severity_adjuster.adjust_all(
                    violations, sample_sizes,
                    group_sizes, canonical_test_type,
                )
            )

            # Update audit trail with context adjustments
            violation_idx = 0
            for entry in audit_trail:
                if entry.result == "violation":
                    if (
                        violation_idx < len(adj_descriptions)
                        and adj_descriptions[violation_idx]
                    ):
                        entry.context_adjustment = (
                            adj_descriptions[violation_idx]
                        )
                        context_adjusted = True
                    # Update severity in audit if it changed
                    if violation_idx < len(adjusted_violations):
                        entry.severity = (
                            adjusted_violations[violation_idx]
                            .severity
                        )
                    violation_idx += 1

            violations = adjusted_violations

        # A chi-square reached here without a declared table, so Cochran's rule
        # was never applied. Dropping it from `requirements` above stops the
        # report claiming it was checked; this says so out loud, because
        # otherwise the response is an empty violation list with confidence
        # 1.000 -- indistinguishable from a table that genuinely passed. Warning,
        # not critical: the caller may legitimately be passing raw code vectors,
        # and blocking them would be wrong. It is added AFTER the contextual
        # severity adjustment so that pass cannot silently downgrade it.
        if contingency_without_table and procedure == "fisher_exact":
            # Fisher's exact test has no expected-count rule. Its one condition is the shape of the
            # table, and no table was declared.
            not_evaluable.append({
                "assumption": "table_is_2x2",
                "test_name": "Table shape",
                "reason": Reason.DESIGN_NOT_DECLARED.value,
                "message": "No table was declared.",
            })
            audit_trail.append(
                GuardianAuditEntry(
                    timestamp=now_iso,
                    assumption="table_is_2x2",
                    test_performed="Table shape",
                    result="not_evaluable",
                    severity="none",
                )
            )
        elif contingency_without_table:
            violations.append(
                AssumptionViolation(
                    assumption="expected_frequencies",
                    test_name="Cochran's expected-frequency rule (not performed)",
                    severity="warning",
                    p_value=None,
                    statistic=None,
                    message=(
                        "The expected-frequency rule was NOT evaluated: no "
                        "contingency table was declared in the request, so the "
                        "expected cell counts could not be computed. This is an "
                        "unchecked assumption, not a satisfied one."
                    ),
                    recommendation=(
                        "Send the counts under an explicit key -- "
                        '{"observed": [[a, b], [c, d]]} -- to have Cochran\'s '
                        "rule applied. Without it, a table with small expected "
                        "counts cannot be distinguished from one without."
                    ),
                    visual_evidence=None,
                )
            )
            audit_trail.append(
                GuardianAuditEntry(
                    timestamp=now_iso,
                    assumption="expected_frequencies",
                    test_performed="Cochran's expected-frequency rule (not performed)",
                    result="not_performed",
                    severity="warning",
                    p_value=None,
                    citation=self._get_citation_for_assumption("expected_frequencies"),
                )
            )

        # Assumptions of this procedure for which no check exists (symmetry of the differences for
        # the signed-rank test, a monotonic relationship for a rank correlation). They are not
        # assessed, on every result, so such a result never carries a score.
        for name in procedures.without_diagnostic(procedure):
            not_evaluable.append({
                "assumption": name,
                "test_name": "No check exists",
                "reason": Reason.NO_DIAGNOSTIC.value,
                "message": f"Guardian has no check for {name.replace('_', ' ')}; it was not assessed.",
            })
            audit_trail.append(
                GuardianAuditEntry(
                    timestamp=now_iso,
                    assumption=name,
                    test_performed="No check exists",
                    result="not_evaluable",
                    severity="none",
                )
            )

        # Determine if we can proceed
        critical_violations = [
            v for v in violations if v.severity == "critical"
        ]
        can_proceed = len(critical_violations) == 0

        # The tests the registry names for the assumptions that were violated
        alternatives = self._get_alternatives(procedure, violations)

        # Calculate confidence score (severity-weighted; see _calculate_confidence)
        # No score when a check that applies could not be evaluated: the score would
        # cover only part of the checks.
        confidence = None if not_evaluable else self._calculate_confidence(violations)

        # Generate publication-ready visualizations
        try:
            # Prepare data for visualization (flatten if needed). Uses the
            # analysis arrays so a paired design plots the differences that the
            # normality check actually assessed.
            viz_data = analysis_arrays[0] if len(analysis_arrays) == 1 else analysis_arrays

            # Convert violations to dict format for visualization generator
            violation_dicts = [
                {"assumption": v.assumption, "severity": v.severity, "test_name": v.test_name} for v in violations
            ]

            # Downstream helpers key on the CANONICAL name ("t_test", "anova",
            # "pearson", "regression"); an alias such as "welch_t" used to match
            # none of their branches and silently produced no diagnostics.
            visual_plots = self.viz_generator.generate_all_diagnostics(
                viz_data, violation_dicts, canonical_test_type
            )
            visual_evidence.update(visual_plots)
        except Exception as e:
            warnings.warn(f"Failed to generate visualizations: {str(e)}")
            visual_evidence["error"] = str(e)

        # Calculate effect sizes
        effect_size_report = None
        try:
            effect_size_report = self.effect_calculator.generate_effect_size_report(
                canonical_test_type, data_arrays
            )
        except Exception as e:
            warnings.warn(f"Failed to calculate effect sizes: {str(e)}")

        return GuardianReport(
            test_type=test_type,
            data_summary=self._summarize_data(data_arrays),
            assumptions_checked=requirements,
            violations=violations,
            can_proceed=can_proceed,
            alternative_tests=alternatives,
            confidence_score=confidence,
            visual_evidence=visual_evidence,
            effect_size_report=effect_size_report,
            audit_trail=audit_trail,
            context_adjustments_applied=context_adjusted,
            information=information,
            not_evaluable=not_evaluable,
            procedure=procedure,
        )

    @staticmethod
    def _outcome(assumption: str, result: Dict[str, Any]) -> CheckOutcome:
        """The typed outcome of one validator result.

        A result the outcome type refuses to hold (a p-value outside [0, 1], an unknown
        severity) is a failed check, not a pass and not a crash: it is reported as not
        evaluable, with the validator's name.
        """
        if result.get("not_evaluable"):
            # A guard in the validator found that the check cannot be computed on this input.
            return CheckOutcome(
                assumption, str(result.get("test_name") or assumption), Status.NOT_EVALUABLE,
                reason=Reason(result["reason"]), message=str(result.get("message") or ""),
                recommendation=str(result.get("recommendation") or ""),
            )
        try:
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
                summary[key] = {
                    "n": int(flat.size),
                    "mean": float(np.mean(flat)),
                    "std": float(np.std(flat, ddof=1)) if flat.size > 1 else 0.0,
                    "median": float(np.median(flat)),
                    "min": float(np.min(flat)),
                    "max": float(np.max(flat)),
                    "skewness": float(stats.skew(flat)),
                    "kurtosis": float(stats.kurtosis(flat)),
                }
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

    def _check_contingency(
        self,
        observed: np.ndarray,
        test_type: str,
        procedure: str = "chi_square_independence",
        sequential_declared: bool = False,
    ) -> GuardianReport:
        """
        Guardian check for a chi-square test of independence.

        The assumption that actually governs the chi-square approximation is the
        expected cell frequency, not normality. Cochran's rule: no expected count
        may fall below 1, and at most 20% of cells may fall below 5 (for a 2x2,
        every cell must reach 5). Violating it is exactly when Fisher's exact test
        should be used instead.

        The rule is a condition of the chi-square APPROXIMATION. Fisher's exact test does
        not use the approximation, so a request for it is not judged by the rule (until
        v1.3.0 it was, and a sparse 2 x 2 table blocked the exact test that exists for
        sparse tables). Its one condition here is the shape of the table.

        Reference: Cochran, W.G. (1954). "Some methods for strengthening the
        common chi-square tests." Biometrics 10(4): 417-451.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        citation = "Cochran (1954), Biometrics 10(4):417-451"
        violations: List[AssumptionViolation] = []
        audit_trail: List[GuardianAuditEntry] = []

        n = float(observed.sum())
        if n > 0:
            row_totals = observed.sum(axis=1, keepdims=True)
            col_totals = observed.sum(axis=0, keepdims=True)
            expected = (row_totals @ col_totals) / n
        else:
            expected = np.zeros_like(observed)

        n_cells = int(expected.size)
        min_expected = float(expected.min()) if n_cells else 0.0
        cells_below_5 = int(np.sum(expected < 5))
        pct_below_5 = (cells_below_5 / n_cells) if n_cells else 0.0
        is_2x2 = observed.shape == (2, 2)

        information = [dict(self._SEQUENTIAL_NOT_USED)] if sequential_declared else []
        data_summary = {
            "table_shape": [int(d) for d in observed.shape],
            "n": int(n),
            "n_cells": n_cells,
            "min_expected_frequency": round(min_expected, 4),
            "cells_below_5": cells_below_5,
        }
        independence_entry = GuardianAuditEntry(
            timestamp=now_iso,
            assumption="independence",
            test_performed="N/A - determined by study design",
            result="not_applicable",
            severity="none",
        )

        if procedure == "fisher_exact":
            if not is_2x2:
                rows, cols = (int(d) for d in observed.shape)
                violations.append(
                    AssumptionViolation(
                        assumption="table_is_2x2",
                        test_name="Table shape",
                        severity="critical",
                        p_value=None,
                        statistic=None,
                        message=(
                            f"Fisher's exact test is implemented for 2 x 2 tables; this one is {rows} x {cols}."
                        ),
                        recommendation="Collapse sparse categories, or use an exact or Monte Carlo test.",
                    )
                )
            audit_trail.append(
                GuardianAuditEntry(
                    timestamp=now_iso,
                    assumption="table_is_2x2",
                    test_performed="Table shape",
                    result="violation" if violations else "pass",
                    severity="critical" if violations else "none",
                )
            )
            audit_trail.append(independence_entry)
            return GuardianReport(
                test_type=test_type,
                data_summary=data_summary,
                assumptions_checked=["table_is_2x2", "independence"],
                violations=violations,
                can_proceed=not violations,
                alternative_tests=[],
                confidence_score=self._calculate_confidence(violations),
                visual_evidence={},
                effect_size_report=None,
                audit_trail=audit_trail,
                context_adjustments_applied=False,
                information=information,
                procedure=procedure,
            )

        if min_expected < 1 or (is_2x2 and min_expected < 5):
            severity = "critical"
        elif pct_below_5 > 0.20:
            severity = "warning"
        else:
            severity = None

        if severity:
            recommendation = (
                "Use Fisher's exact test instead."
                if is_2x2
                else "Collapse sparse categories, or use an exact / Monte-Carlo chi-square test."
            )
            violations.append(
                AssumptionViolation(
                    assumption="expected_frequencies",
                    test_name="Cochran's expected-frequency rule",
                    severity=severity,
                    p_value=None,
                    statistic=round(min_expected, 4),
                    message=(
                        f"{cells_below_5} of {n_cells} cells have an expected frequency "
                        f"below 5 (smallest expected = {min_expected:.2f}). The chi-square "
                        f"approximation is unreliable for this table."
                    ),
                    recommendation=recommendation,
                )
            )

        audit_trail.append(
            GuardianAuditEntry(
                timestamp=now_iso,
                assumption="expected_frequencies",
                test_performed="Cochran's expected-frequency rule",
                result="violation" if severity else "pass",
                severity=severity or "none",
                citation=citation,
            )
        )

        # Independence of observations cannot be recovered from a collapsed
        # contingency table -- it is a property of how the data were collected.
        # Say so, rather than certifying an untested assumption as "satisfied".
        audit_trail.append(independence_entry)

        # The exact test is named where it can run: on a 2 x 2 table.
        alternatives: List[str] = []
        named = procedures.alternative(procedure, "expected_frequencies")
        if violations and named and is_2x2:
            alternatives = [named]

        return GuardianReport(
            test_type=test_type,
            data_summary=data_summary,
            assumptions_checked=["expected_frequencies", "independence"],
            violations=violations,
            can_proceed=not any(v.severity == "critical" for v in violations),
            alternative_tests=alternatives,
            confidence_score=self._calculate_confidence(violations),
            visual_evidence={},
            effect_size_report=None,
            audit_trail=audit_trail,
            context_adjustments_applied=False,
            information=information,
            procedure=procedure,
        )

    def _normalize_design(
        self,
        test_type: str,
        design: Optional[str],
        data_arrays: List[np.ndarray],
    ) -> Optional[str]:
        """
        Resolve the design sub-type for a collapsed test_type.

        Returns one of {one_sample, paired, independent} for t_test and
        {between, repeated} for anova. Honours an explicit `design` (normalizing
        common aliases); when none is given, infers a safe default from the data
        shape (a single array is one-sample; multiple arrays are
        independent/between).
        """
        if design:
            d = str(design).strip().lower().replace("-", "_").replace(" ", "_")
            aliases = {
                "onesample": "one_sample", "single": "one_sample", "one": "one_sample",
                "paired_samples": "paired", "dependent": "paired", "matched": "paired",
                "repeated_measures": "repeated", "within": "repeated",
                "within_subjects": "repeated",
                "independent_samples": "independent", "two_sample": "independent",
                "twosample": "independent", "unpaired": "independent",
                "between_subjects": "between", "one_way": "between",
            }
            d = aliases.get(d, d)
            if test_type == "t_test":
                if d in ("one_sample", "paired", "independent"):
                    return d
                if d == "between":
                    return "independent"
                if d == "repeated":
                    return "paired"
            elif test_type == "anova":
                if d in ("between", "repeated"):
                    return d
                if d == "independent":
                    return "between"
                if d == "paired":
                    return "repeated"

        # Infer a safe default from the data shape.
        if test_type == "t_test":
            return "one_sample" if len(data_arrays) == 1 else "independent"
        if test_type == "anova":
            return "between"
        return None

    def _get_alternatives(self, procedure: str, violations: List[AssumptionViolation]) -> List[str]:
        """
        The tests named for the assumptions that were violated, read from the registry.

        Each assumption of a procedure names at most one alternative, and the registry
        refuses one that depends on the assumption that failed. Until v1.3.0 the names
        came from a table of this function keyed on the collapsed test type, which listed
        tests the platform cannot run ("bootstrap", "permutation_test", "gam") and named
        Welch's test only for the t-test.

        The names are the ones the API has always used ("mann_whitney", "welch_t_test").
        """
        named: List[str] = []
        for violation in violations:
            alternative = procedures.alternative(procedure, violation.assumption)
            if alternative and alternative not in named:
                named.append(alternative)
        return named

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

            # Shapiro-Wilk test (best for small samples)
            if len(arr) <= 5000:
                stat, p_value = stats.shapiro(arr)
                test_name = "Shapiro-Wilk"
            else:
                # Anderson-Darling for large samples. scipy.stats.anderson
                # only returns critical values at 5 fixed significance
                # levels; convert to a continuous p-value via the
                # D'Agostino-Stephens 1986 closed-form approximation so
                # downstream severity logic that compares against
                # non-table thresholds (e.g., alpha/10) still works.
                # See backend/core/utils/anderson_darling.py and
                # docs/CRITICAL_REVIEW_2026-05-06.md §P1-8.
                from core.utils.anderson_darling import (
                    anderson_pvalue_continuous,
                )
                ad_result = stats.anderson(arr, dist="norm")
                stat = float(ad_result.statistic)
                p_value = anderson_pvalue_continuous(stat, len(arr))
                test_name = "Anderson-Darling"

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
            # The message cites the reported p-value, the smallest; it used to cite the first
            # violating group's, which could differ from the p_value field beside it.
            min_p = min(r["p_value"] for r in violations)
            return {
                "violated": True,
                "test_name": violations[0]["test_name"],
                "severity": severity,
                "p_value": min_p,
                "statistic": violations[0]["statistic"],
                "message": f"Normality assumption violated ({p_clause(min_p)})",
                "recommendation": "Consider transformation (log, sqrt) or use non-parametric tests",
                "visual_data": self._generate_visual_data(data_arrays),
            }

        # Return test statistics even when assumption is satisfied
        return {
            "violated": False,
            "test_name": results[0]["test_name"] if results else "Shapiro-Wilk",
            "p_value": max(r["p_value"] for r in results) if results else None,
            "statistic": results[0]["statistic"] if results else None,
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

        # Levene's test (robust to non-normality)
        stat, p_value = stats.levene(*data_arrays, center="median")

        if p_value < alpha:
            # Calculate variance ratio
            variances = [np.var(arr, ddof=1) for arr in data_arrays]
            ratio = max(variances) / min(variances)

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
                "message": f"Variance homogeneity violated (ratio={ratio:.2f}, {p_clause(p_value)})",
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

    def _generate_visual_data(
        self, cleaned: List[np.ndarray], results: List
    ) -> Dict:
        """Per-group shape descriptors plus every pairwise KS comparison."""
        return {
            "group_sizes": [int(a.size) for a in cleaned],
            "medians": [float(np.median(a)) for a in cleaned],
            "iqrs": [float(np.subtract(*np.percentile(a, [75, 25]))) for a in cleaned],
            "skewness": [float(stats.skew(a)) for a in cleaned],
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
                "message": f"Homoscedasticity violated (BP test {p_clause(p_value)}, variance ratio={var_ratio:.2f})",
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
