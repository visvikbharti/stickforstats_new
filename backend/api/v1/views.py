"""
High-Precision Statistical API Views
====================================
Version 1 API implementing high-precision calculations
"""

from rest_framework.views import APIView
from stickforstats.version import VERSION as SOFTWARE_VERSION
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from core.guardian import procedures as guardian_procedures
from core.guardian import scope as guardian_scope
from core.guardian.guardian_core import GuardianCore, GuardianInputError, UnknownTestTypeError
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator

from core.high_precision_calculator import HighPrecisionCalculator
from core.assumption_checker import AssumptionChecker
from core.validation_framework import StatisticalValidator
from .cache_utils import cache_statistical_result  # Import cache decorator
from rest_framework.exceptions import ValidationError as DRFValidationError
from .serializers import (
    TTestRequestSerializer,
    ComparisonRequestSerializer,
    ANOVARequestSerializer,
)
import math
import pandas as pd
import numpy as np
from decimal import Decimal
import logging

logger = logging.getLogger(__name__)


def _json_safe(value):
    """Recursively replace non-finite floats with None.

    JSON has no representation for NaN or +/-Inf, and DRF's renderer raises
    "Out of range float values are not JSON compliant" -- so a single NaN turns
    an otherwise successful response into an HTTP 500. Assumption dictionaries
    are assembled field by field in the views below rather than through
    AssumptionResult.to_dict(), so its NaN guard does not protect them; this is
    the one place every such dictionary passes through.

    Executed example of the failure this prevents: a two-sample t-test on
    data1=[5]*5, data2=[7]*5 (zero within-group variance) produced
    assumptions.equal_variance.test_statistic = nan and the whole endpoint
    500'd. null is the honest JSON encoding of "this statistic does not exist";
    the accompanying warning field says why.
    """
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    return value


# The procedure of the Guardian registry that a t-test request computes. A two-sample request is
# Welch's t-test unless it asks for equal variances.
T_TEST_PROCEDURES = {"one_sample": "one_sample_t", "paired": "paired_t"}


def equal_variance_as_the_engine_reports_it(procedure, groups, alpha):
    """The equal-variance check of a test on independent groups, taken from the engine's decision
    for that procedure and worded by the registry.

    For Welch's t-test and Welch's ANOVA equal variances are no assumption: the check is reported
    for information, with the registry's reason, and it is neither met nor unmet. For Student's
    t-test and the classical one-way ANOVA it is an assumption: unmet, it is the registry's
    warning, with its reason and the procedure the registry names beside it. A check that could
    not be made says so; it is never counted as met.
    """
    entry = next(a for a in guardian_procedures.REGISTRY[procedure].assumptions if a.name == "equal_variance")
    an_assumption = entry.on_violation != "inform"
    reported = {
        "procedure": procedure,
        "reported_as": "assumption" if an_assumption else "information",
        "reason": entry.why,
        "counterpart": entry.alternative,
        "status": "not_evaluated", "is_met": None, "severity": None,
        "test_name": None, "test_statistic": None, "p_value": None, "message": None,
    }
    try:
        decision, _context, _note = GuardianCore().decide(groups, procedure, alpha)
    except (GuardianInputError, UnknownTestTypeError) as refusal:
        reported["message"] = f"The check was not made: {refusal}"
        return reported
    outcome = next((o for o in decision.trace[-1].outcomes if o.assumption == "equal_variance"), None)
    if outcome is None:
        reported["message"] = "The check was not made: " + ("; ".join(decision.notes) if getattr(decision, "notes", None) else "the request was stopped before it.")
        return reported
    status_of_the_check = outcome.status.value
    evaluated = status_of_the_check in ("satisfied", "violated")
    reported.update({
        "status": status_of_the_check if evaluated else "not_evaluated",
        "is_met": (status_of_the_check == "satisfied") if an_assumption and evaluated else None,
        "severity": outcome.severity if an_assumption and status_of_the_check == "violated" else None,
        "test_name": outcome.diagnostic, "test_statistic": outcome.statistic, "p_value": outcome.p_value,
        "message": outcome.message,
    })
    return reported


#: The names under which the registry lists the check for one value that lies far from the others.
FAR_VALUE_ASSUMPTIONS = ("outliers", "outliers_of_differences", "outliers_of_residuals")


#: The names under which the registry lists its check of normality: of each sample, of the differences
#: of a paired design, of the residuals within the blocks of a repeated design, of the residuals of a regression.
NORMALITY_ASSUMPTIONS = ("normality", "normality_of_differences", "normality_of_block_residuals", "residual_normality")


def a_check_as_the_engine_reports_it(procedure, groups, alpha, names, design=None, decision=None, **declared):
    """One check of the registry for the procedure, taken from the engine's decision and worded by the engine.

    `names` are the names under which the registry may list the check; the procedure has one of
    them. The grade is the engine's: a finding has the severity that Guardian's report gives it,
    and a check that could not be made says so; it is never counted as met. An assumption for
    which the registry names no diagnostic is reported as not evaluated, with that reason. A
    procedure that does not list the check gets None.

    A caller that reports several checks of one request hands over the `decision` that
    `the_decision_of_the_engine` returned for it, so that the engine decides once.
    """
    entry = next((a for a in guardian_procedures.REGISTRY[procedure].assumptions if a.name in names), None)
    if entry is None:
        return None
    reported = {
        "procedure": procedure,
        "assumption": entry.name,
        "reported_as": "assumption" if entry.on_violation != "inform" else "information",
        "reason": entry.why,
        "status": "not_evaluated", "is_met": None, "severity": None,
        "test_name": None, "test_statistic": None, "p_value": None, "message": None,
        "recommendation": None, "details": None,
    }
    if entry.diagnostic is None:
        reported["message"] = "Guardian has no diagnostic for this assumption; it is for the analyst to judge."
        return reported
    if decision is None:
        decision = the_decision_of_the_engine(procedure, groups, alpha, design=design, **declared)
    if isinstance(decision, str):
        reported["message"] = decision
        return reported
    outcome = next((o for o in decision.trace[-1].outcomes if o.assumption == entry.name), None)
    if outcome is None:
        reported["message"] = "The check was not made: " + ("; ".join(decision.notes) if getattr(decision, "notes", None) else "the request was stopped before it.")
        return reported
    status_of_the_check = outcome.status.value
    evaluated = status_of_the_check in ("satisfied", "violated")
    reported.update({
        "status": status_of_the_check if evaluated else "not_evaluated",
        "is_met": (status_of_the_check == "satisfied") if evaluated else None,
        "severity": outcome.severity if status_of_the_check == "violated" else None,
        "test_name": outcome.diagnostic, "test_statistic": outcome.statistic, "p_value": outcome.p_value,
        "message": outcome.message or None, "recommendation": outcome.recommendation or None,
        "details": outcome.details,
    })
    return reported


def the_decision_of_the_engine(procedure, groups, alpha, design=None, **declared):
    """The engine's decision for the procedure on these data, or the sentence that says why none was made."""
    try:
        decision, _context, _note = GuardianCore().decide(groups, procedure, alpha, design=design, **declared)
    except (GuardianInputError, UnknownTestTypeError) as refusal:
        return f"The check was not made: {refusal}"
    return decision


def far_value_as_the_engine_reports_it(procedure, groups, alpha, design=None):
    """The check for one value that lies far from the others, taken from the engine's decision for
    the procedure and worded by the engine.

    It is the largest studentized residual of each sample (Grubbs' test), with the level of the
    request shared by the samples: on data without such a value it gives an alarm in that share of
    analyses, at every sample size. A finding is a warning and never more. It stops no test; its
    sentence says which value it is, and its advice what to do with it. A check that could not be
    made says so; it is never counted as met.
    """
    reported = a_check_as_the_engine_reports_it(procedure, groups, alpha, FAR_VALUE_ASSUMPTIONS, design=design)
    del reported["assumption"]
    reported["reported_as"] = "assumption"
    return reported


class HighPrecisionTTestView(APIView):
    """
    High-precision t-test implementation with assumption checking.

    A two-sample request is Welch's t-test. Student's t-test with the pooled variance is computed
    only when the request asks for equal variances ("equal_var": true). The answer names the test
    that ran: "procedure" holds its name in the Guardian registry, "test_name" its label.

    This endpoint provides:
    - 50 decimal place precision
    - Automatic assumption checking
    - Validation against R/Python
    - Comparison with standard precision
    """

    permission_classes = [AllowAny]  # Allow public access for statistical calculations

    @cache_statistical_result(timeout=3600)  # Cache for 1 hour
    def post(self, request):
        """
        Perform high-precision t-test

        Request body:
        {
            "test_type": "one_sample|two_sample|paired",
            "data1": [numbers],
            "data2": [numbers] (optional),
            "parameters": {
                "mu": 0 (for one-sample),
                "equal_var": false (for two-sample; true asks for Student's t-test),
                "confidence": 0.95
            },
            "options": {
                "check_assumptions": true,
                "validate_results": true,
                "compare_standard": true
            }
        }
        """
        serializer = TTestRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            validated_data = serializer.validated_data

            # Initialize services
            calculator = HighPrecisionCalculator(precision=50)
            validator = StatisticalValidator()

            # Extract data
            test_type = validated_data["test_type"]
            data1 = validated_data["data1"]
            data2 = validated_data.get("data2")
            parameters = validated_data.get("parameters", {})
            options = validated_data.get("options", {})

            # Which test a two-sample request computes: Welch's, unless it asks for equal variances.
            # The serializer has read the top-level field; "parameters" comes as it was sent, and
            # there Python's own reading would make the text "no" a yes.
            equal_var = parameters.get("equal_var")
            if equal_var is None:
                equal_var = False
            if not isinstance(equal_var, bool):
                return Response({"error": '"equal_var" must be true or false.'}, status=status.HTTP_400_BAD_REQUEST)
            procedure = T_TEST_PROCEDURES.get(test_type) or ("independent_t" if equal_var else "welch_t")

            response_data = {
                "test_type": test_type,
                "procedure": procedure,
                "test_name": guardian_procedures.REGISTRY[procedure].label,
                "high_precision_result": None,
                "standard_precision_result": None,
                "assumptions": None,
                "validation": None,
                "comparison": None,
                "metadata": {"precision": 50, "algorithm": "high_precision_decimal", "version": "1.0.0"},
            }

            # Step 1: Check assumptions if requested
            if options.get("check_assumptions", True):
                logger.info("Checking assumptions for t-test")
                assumptions = {}

                # Normality: as the engine's decision reports it for the test that runs, which is the
                # check of the registry: of each sample for a test on independent groups and for one
                # sample, of the differences for a paired test, with the grade of Guardian's report.
                # (Until v1.3.0 this route ran Shapiro-Wilk on each sample of every design and
                # answered met or not met at the level, under "normality_data1" and "normality_data2".)
                of_the_request = [data1, data2] if data2 else [data1]
                the_design = "paired" if test_type == "paired" else None
                level = validated_data.get("alpha", 0.05)
                decided = the_decision_of_the_engine(procedure, of_the_request, level, design=the_design)
                assumptions["normality"] = a_check_as_the_engine_reports_it(
                    procedure, of_the_request, level, NORMALITY_ASSUMPTIONS, design=the_design, decision=decided)

                if data2:
                    # Equal variances, for a two-sample test: as the engine's decision reports them for
                    # the test that runs. For Welch's test that is information; for Student's it is
                    # an assumption, and the registry names Welch's test beside it.
                    if test_type == "two_sample":
                        assumptions["equal_variance"] = equal_variance_as_the_engine_reports_it(
                            procedure, [data1, data2], validated_data.get("alpha", 0.05))

                # (A check of the sample size stood here, by a rule of this route. The registry has no
                # such check, and the engine refuses a sample that is too small to assess.)

                # One value that lies far from the others: as the engine's decision reports it for the
                # test that runs. A finding is a warning, with the sentence and the advice of the check.
                # (Until v1.3.0 this route looked at the first sample only, with a rule of its own: a
                # value beyond 1.5 interquartile ranges.)
                assumptions["outliers"] = far_value_as_the_engine_reports_it(
                    procedure, [data1, data2] if data2 else [data1], validated_data.get("alpha", 0.05),
                    design="paired" if test_type == "paired" else None)

                response_data["assumptions"] = _json_safe(assumptions)

            # Step 2: Perform high-precision calculation
            logger.info("Performing high-precision t-test calculation")

            # `alternative` reached this view already validated and canonicalized by the
            # serializer -- and was then dropped on the floor. The calculator was never given
            # it and hard-coded the two-sided p-value, so EVERY one-tailed t-test this app
            # has ever run was silently two-tailed: a p-value off by a factor of two, or
            # pointing at the wrong tail entirely, reported as the test the user selected.
            alternative = validated_data.get("alternative", "two-sided")

            if test_type == "one_sample":
                # The serializer accepts a TOP-LEVEL `mu` (and `hypothesized_mean`, and
                # canonicalizes one to the other) -- and this view read only the NESTED
                # parameters.mu. So `{"test_type": "one_sample", "data1": [...], "mu": 100}`
                # was validated, canonicalized, and then tested against mu = 0. The UI happens
                # to nest it, so this hit SDK and direct-API callers.
                mu_value = parameters.get("mu")
                if mu_value is None:
                    mu_value = validated_data.get("hypothesized_mean")
                if mu_value is None:
                    mu_value = validated_data.get("mu", 0)
                mu = Decimal(str(mu_value))
                hp_result = calculator.t_statistic_one_sample(data1, mu, alternative=alternative)
            elif test_type == "two_sample":
                hp_result = calculator.t_statistic_two_sample(
                    data1, data2, equal_var, alternative=alternative
                )
            elif test_type == "paired":
                if not data2 or len(data1) != len(data2):
                    return Response(
                        {"error": "Paired test requires two arrays of equal length"}, status=status.HTTP_400_BAD_REQUEST
                    )
                # Calculate differences for paired test
                differences = [Decimal(str(a)) - Decimal(str(b)) for a, b in zip(data1, data2)]
                hp_result = calculator.t_statistic_one_sample(
                    differences, Decimal("0"), alternative=alternative
                )
            else:
                return Response({"error": f"Unknown test type: {test_type}"}, status=status.HTTP_400_BAD_REQUEST)

            # Convert Decimal results to strings for JSON serialization
            response_data["high_precision_result"] = {
                key: str(value) if isinstance(value, Decimal) else value for key, value in hp_result.items()
            }

            # The confidence interval for the mean difference and Cohen's d used to be absent from
            # this response entirely, while the UI displayed rows for both -- so a two-sample t-test
            # showed "Confidence Interval (95%): [N/A, N/A]" and "Effect Size (Cohen's d): N/A" on
            # every run. Neither is computed here from scratch: the interval uses the SAME verified
            # high-precision Student-t quantile as the power module (mpmath findroot refined against
            # the 50-digit t CDF), and Cohen's d comes from the existing EffectSizeCalculator rather
            # than a second, unvalidated implementation. A browser-side approximation is exactly the
            # class of shortcut that produced a "95%" interval covering 94.3% elsewhere in this
            # codebase, so neither quantity is computed in the client.
            try:
                hpr = response_data["high_precision_result"]
                if {"mean_diff", "se", "df"} <= set(hpr):
                    from mpmath import mpf

                    from core.hp_power_analysis_comprehensive import HighPrecisionPowerAnalysis

                    # A confidence LEVEL, normalised. This key arrives on two
                    # scales depending on the serializer: TTestRequestSerializer
                    # declares confidence_level as a percent string (default
                    # "95") and derives it from alpha as (1 - alpha) * 100,
                    # while CorrelationRequestSerializer declares it as a
                    # fraction in [0.5, 0.9999]. Read as a fraction, a percent
                    # makes (1 + 99)/2 = 50, and _t_ppf returns NaN for a
                    # probability outside (0, 1) rather than raising -- so the
                    # response carried ci_lower = ci_upper = "NaN" with HTTP 200
                    # and ci_level echoed as 99.0. Accept either scale, and
                    # refuse anything that is not a usable level.
                    raw_level = float(parameters.get("confidence_level", 0.95))
                    conf_level = raw_level / 100.0 if raw_level > 1.0 else raw_level
                    if not 0.0 < conf_level < 1.0:
                        raise ValueError(
                            f"confidence_level must be a fraction in (0, 1) or a "
                            f"percentage in (0, 100); got {raw_level!r}"
                        )

                    # Do NOT report an interval for a test that has no estimate.
                    # On degenerate input (zero within-group variance) the
                    # calculator correctly reports t and p as None, but se is
                    # exactly 0, so the half-width is 0 and this emitted a
                    # zero-width "95% CI" -- an interval of [md, md] that
                    # excludes 0 and would read as a significant result for a
                    # test statistic that does not exist. A fabricated interval
                    # is worse than a missing one. Cohen's d already refuses on
                    # the same input; the CI now matches that behaviour.
                    se = Decimal(str(hpr["se"]))
                    if se <= 0 or hpr.get("t_statistic") is None:
                        hpr["ci_error"] = (
                            "Confidence interval is undefined: the standard error of "
                            "the mean difference is zero (every observation within "
                            "each group is identical), so there is no sampling "
                            "variability to interval-estimate."
                        )
                    else:
                        df_val = Decimal(str(hpr["df"]))
                        t_crit = HighPrecisionPowerAnalysis()._t_ppf(
                            mpf(str((1 + conf_level) / 2)), mpf(str(df_val))
                        )
                        # _t_ppf signals failure by returning NaN rather than
                        # raising, so emitting it unchecked put the string "NaN"
                        # in a field the UI renders as an interval.
                        if not math.isfinite(float(t_crit)):
                            raise ValueError(
                                f"t quantile did not converge for confidence_level="
                                f"{conf_level} and df={df_val}"
                            )
                        md = Decimal(str(hpr["mean_diff"]))
                        half = Decimal(str(t_crit)) * se
                        hpr["ci_lower"] = str(md - half)
                        hpr["ci_upper"] = str(md + half)
                        hpr["ci_level"] = conf_level
                    # Alias for the field name the UI reads; mean_diff is kept for existing callers.
                    hpr["mean_difference"] = hpr["mean_diff"]

                if test_type == "two_sample" and data2:
                    from core.effect_sizes import EffectSizeCalculator

                    es = EffectSizeCalculator().cohens_d(np.array(data1), np.array(data2))
                    hpr["cohens_d"] = es.value
                    hpr["effect_size"] = es.value
                    hpr["effect_size_ci"] = [es.ci_lower, es.ci_upper]
                    hpr["effect_size_interpretation"] = es.interpretation
            except Exception as exc:  # noqa: BLE001 - never fail the primary test for a derived field
                # Report the failure rather than silently emitting a field-less response that the UI
                # would render as "N/A" with no explanation of why.
                logger.warning("Could not derive CI / effect size for t-test: %s", exc)
                response_data["high_precision_result"]["derived_fields_error"] = str(exc)

            # Step 3: Compare with standard precision if requested
            # Skip comparison for extreme precision cases
            skip_comparison = hp_result.get("extreme_precision", False)

            if options.get("compare_standard", True) and not skip_comparison:
                logger.info("Comparing with standard precision")
                from scipy import stats as scipy_stats

                # The same alternative, or the "standard precision" p-value we print beside
                # ours would be a two-sided p compared against a one-sided one -- and the
                # agreement check below would flag a discrepancy that does not exist.
                if test_type == "one_sample":
                    t_stat, p_val = scipy_stats.ttest_1samp(
                        data1, mu_value, alternative=alternative
                    )
                elif test_type == "two_sample":
                    t_stat, p_val = scipy_stats.ttest_ind(
                        data1,
                        data2,
                        equal_var=equal_var,
                        alternative=alternative,
                    )
                elif test_type == "paired":
                    t_stat, p_val = scipy_stats.ttest_rel(data1, data2, alternative=alternative)

                response_data["standard_precision_result"] = {
                    "t_statistic": str(t_stat),
                    "p_value": str(p_val),
                    "precision_info": "numpy/scipy float64 (~15 decimals)",
                }

                # Calculate difference
                hp_t = Decimal(response_data["high_precision_result"]["t_statistic"])
                sp_t = Decimal(str(t_stat))
                difference = abs(hp_t - sp_t)

                response_data["comparison"] = {
                    "absolute_difference": str(difference),
                    "relative_difference": str(difference / abs(sp_t)) if sp_t != 0 else "N/A",
                    "decimal_places_gained": len(str(hp_t).split(".")[-1]) - len(str(t_stat).split(".")[-1]),
                }
            elif skip_comparison:
                logger.info("Skipping standard comparison for extreme precision case")
                response_data["standard_precision_result"] = {
                    "skipped": True,
                    "reason": "Values differ only at extreme decimal precision",
                    "precision_info": "Beyond float64 capabilities",
                }

            # Step 4: Validate against R/Python if requested
            # Skip validation for extreme precision cases (values beyond float range)
            skip_validation = hp_result.get("extreme_precision", False)

            if options.get("validate_results", True) and not skip_validation:
                logger.info("Validating results against R/Python")
                # the validator is told which of the two tests ran: left to its own default it
                # would compare Welch's result with Student's
                validation_suite = validator.validate_t_test(
                    np.array(data1), np.array(data2) if data2 else None, test_type, **dict(parameters, equal_var=equal_var)
                )

                response_data["validation"] = {
                    "passed": validation_suite.passed,
                    "total_tests": validation_suite.total_tests,
                    "average_accuracy": validation_suite.average_accuracy,
                    "summary": f"{validation_suite.passed}/{validation_suite.total_tests} tests passed",
                }
            elif skip_validation:
                logger.info("Skipping validation for extreme precision case")
                response_data["validation"] = {
                    "skipped": True,
                    "reason": "Extreme precision values exceed standard float capabilities",
                    "message": hp_result.get("interpretation", "Values differ only at extreme decimal precision"),
                }

            # Step 5: Generate recommendations
            #
            # Every lookup here used to read a key that does not exist. The assumption dicts
            # built above use "is_met"; this block asked for "is_normal", "equal_variance" and
            # "has_outliers", each with a default that means "fine". So every check missed,
            # every default won, and `recommendations` was ALWAYS an empty list -- including
            # when the assumptions were violated. The Guardian did its work and the answer was
            # thrown away.
            #
            # A normality check that rejects is reported under "assumptions". It is no reason to
            # name another test: choosing between a test and its rank counterpart from a normality
            # test on the same data changes the error rate of the test that is then run. The same
            # holds for the check of equal variances: Welch's test is the default, the check is
            # reported with the test that ran, and no sentence here is made from it. A value that
            # lies far from the others is reported there too, with the advice of the check itself.
            # So the list is empty; the key stays for the callers that read it.
            response_data["recommendations"] = []

            # Log successful calculation
            logger.info(
                f"Successfully calculated {test_type} t-test with {len(str(hp_result['t_statistic']).split('.')[-1])} decimal precision"
            )

            return Response(response_data, status=status.HTTP_200_OK)

        except ValueError as e:
            logger.error(f"Calculation error: {str(e)}")
            return Response(
                {"error": "Calculation error", "message": str(e)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY
            )
        except Exception as e:
            logger.error(f"Internal error: {str(e)}")
            return Response(
                {"error": "Internal server error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ComparisonView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    guardian_analysis = "precision_comparison"

    """
    Compare high-precision vs standard precision calculations.
    Useful for demonstrating the improvement in accuracy.
    """

    permission_classes = [AllowAny]  # Allow public access for statistical calculations

    def post(self, request):
        """
        Compare calculations between high and standard precision
        """
        serializer = ComparisonRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        validated_data = serializer.validated_data
        test_name = validated_data["test_name"]
        validated_data["data"]

        # Perform both calculations and compare
        comparison_results = {"test_name": test_name, "high_precision": {}, "standard_precision": {}, "improvement": {}}

        # Implementation details here...

        return Response(comparison_results, status=status.HTTP_200_OK)


class DataImportView(APIView):
    """
    Import data from various formats (CSV, Excel, JSON)
    """

    permission_classes = [AllowAny]  # Allow public access for statistical calculations
    MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50MB

    def post(self, request):
        """
        Import data file and prepare for analysis

        Supports: CSV, Excel (.xlsx, .xls), JSON
        """
        if "file" not in request.FILES:
            return Response({"error": "No file provided"}, status=status.HTTP_400_BAD_REQUEST)

        file = request.FILES["file"]

        if file.size > self.MAX_UPLOAD_SIZE:
            return Response(
                {"error": f"File too large. Maximum size is {self.MAX_UPLOAD_SIZE // (1024 * 1024)}MB."},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        file_name = file.name.lower()

        try:
            # Determine file type and read accordingly
            if file_name.endswith(".csv"):
                df = pd.read_csv(file)
            elif file_name.endswith((".xlsx", ".xls")):
                df = pd.read_excel(file)
            elif file_name.endswith(".json"):
                df = pd.read_json(file)
            else:
                return Response({"error": f"Unsupported file format: {file_name}"}, status=status.HTTP_400_BAD_REQUEST)

            # Analyze the data
            summary = {
                "rows": len(df),
                "columns": len(df.columns),
                "column_names": df.columns.tolist(),
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "missing_values": df.isnull().sum().to_dict(),
                "numeric_columns": df.select_dtypes(include=[np.number]).columns.tolist(),
                "preview": df.head(10).to_dict("records"),
            }

            # Nothing is kept: the import ends with this response. It used to save the whole
            # table and this summary in the visitor's session, which nothing ever read back and
            # nothing deleted; migration core 0016 deletes the copies already stored.
            return Response(
                {"status": "success", "summary": summary, "message": f"Successfully imported {file_name}"},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Error importing file: {str(e)}")
            return Response(
                {"error": "Failed to import file", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ValidationDashboardView(APIView):
    """
    Describe how StickForStats' statistical methods are validated.

    NOTE: This endpoint returns a static, honest description of the project's
    reproducible validation approach. It does NOT report live/real-time test
    metrics. Earlier versions returned hardcoded literals (overall_accuracy
    "99.999%", tests_validated 127, a frozen last_validation timestamp, and
    canned vs_R/vs_scipy/vs_statsmodels accuracies) presented as live
    measurements -- those fabricated values were removed (audit 2026-05-31,
    SI-3). For actual, runnable validation, use the reproducibility harness
    referenced in the response.
    """

    permission_classes = [AllowAny]  # Public, read-only description

    @method_decorator(cache_page(60))  # Cache for 1 minute
    def get(self, request):
        """Return a description of the reproducible validation approach (not live metrics)."""
        info = {
            "disclaimer": (
                "This endpoint describes how StickForStats is tested; it does not "
                "report live test results. Run the reproducibility harness to check."
            ),
            "high_precision": {
                "enabled": True,
                "engine": (
                    "core.high_precision_calculator (Python decimal, prec=50; "
                    "mpmath for special functions)"
                ),
                "note": (
                    "Point estimates (coefficients, moments, sums of squares) are computed "
                    "at 50-digit precision; p-values are computed via SciPy in float64."
                ),
            },
            "reproducibility": {
                "how_to_run": "python paper/replication/MASTER_VERIFICATION.py",
                "case_studies": [
                    "Case Study 1 -- CRISPR TOPSIS (paper/replication/case_study_1_crispr.py)",
                    "Case Study 2 -- Iris / Wine (paper/replication/verify_case_studies_FINAL.py)",
                    "Case Study 3 -- IV-magnesium meta-analysis vs R metafor "
                    "(paper/replication/verify_meta_analysis_real.py)",
                    "Case Study 4 -- GSE271517 RNA-seq with Guardian "
                    "(paper/replication/case_study_4_genomics.py)",
                ],
                "cross_checks": (
                    "Selected results are compared with SciPy, statsmodels, and R (metafor)."
                ),
            },
            "test_suite": {
                "note": (
                    "Automated test counts are not reported here to avoid drift; "
                    "see the CI pipeline for current, executed results."
                ),
            },
        }

        return Response(info, status=status.HTTP_200_OK)


# The procedure of the Guardian registry that a one-way request computes. "one_way" names the design
# and gets the engine's default, Welch's ANOVA; each of the registry's two names asks for one test.
ONE_WAY_PROCEDURES = {"one_way": "welch_anova", "welch_anova": "welch_anova", "one_way_anova": "one_way_anova"}

# Whether a post-hoc test, as this code computes it, assumes equal variances. The error term of
# Tukey's, Bonferroni's and Scheffe's comparisons is the pooled mean square of the classical table.
POST_HOC_ASSUMES_EQUAL_VARIANCES = {"tukey": True, "bonferroni": True, "scheffe": True, "games_howell": False}

# Said when Welch's ANOVA ran and the request names a post-hoc test that assumes equal variances.
# It follows from the request alone, never from a check of the data, and nothing is refused.
POOLED_POST_HOC_WITH_WELCH = (
    "This post-hoc test assumes equal variances: its error term is the pooled mean square of the classical "
    "one-way table. Welch's ANOVA does not assume them. Two requests are consistent: Welch's ANOVA with the "
    'Games-Howell test ("post_hoc": "games_howell"), or the classical one-way ANOVA '
    '("anova_type": "one_way_anova") with this post-hoc test.'
)
EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE = (
    "Eta squared, omega squared and Cohen's f are computed from the sums of squares of the classical "
    "one-way table, whichever F test ran."
)
NO_OBSERVED_POWER_WITH_WELCH = "Observed power belongs to the classical F test. It is not reported with Welch's ANOVA."
WELCH_TABLE_NOTE = (
    "The sums of squares and the mean squares are those of the classical one-way table. Welch's F is not "
    "their ratio: it weights each group by its size over its variance, and its second degrees of freedom "
    "are estimated from the data."
)


def welch_anova_as_the_engine_computes_it(groups, alpha=0.05):
    """Welch's ANOVA of the groups: (F, p, second degrees of freedom, None), by the function the
    engine runs, or (None, None, None, sentence) when the engine says the test is not defined on
    these data (a group without variation, for one)."""
    from core.services.cascade_engine import welch_anova

    try:
        decision, _context, _note = GuardianCore().decide(groups, "welch_anova", alpha, check_assumptions=False)
    except (GuardianInputError, UnknownTestTypeError) as refusal:
        return None, None, None, str(refusal)
    if decision.selected is None:
        notes = [note for note in getattr(decision, "notes", ()) if note]
        return None, None, None, "; ".join(notes) or "Welch's ANOVA does not run on these data."
    f_statistic, p_value, df2 = welch_anova([np.asarray(group, dtype=float) for group in groups])
    if not (math.isfinite(f_statistic) and math.isfinite(p_value)):
        return None, None, None, "Welch's ANOVA has no finite statistic on these data."
    return f_statistic, p_value, df2, None


class HighPrecisionANOVAView(guardian_scope.MarksItsOtherAnalysesMixin, APIView):
    """
    ANOVA: one-way (Welch's, or the classical F test), two-way, repeated measures, and MANOVA.

    A one-way request ("anova_type": "one_way") is Welch's ANOVA, which does not assume equal
    variances. The classical one-way F test is computed when the request names it ("anova_type":
    "one_way_anova"). The answer names the test that ran: "procedure" holds its name in the
    Guardian registry, "test_name" its label.

    - A post-hoc test (tukey, bonferroni, scheffe, games_howell) runs only when the request names
      one, and as named. The answer names it and says whether it assumes equal variances.
    - Effect sizes come from the sums of squares of the classical table, whichever F test ran.
    - The classical table is computed with 50 decimal digits; Welch's F and its p-value in double
      precision. "metadata" says which.
    """

    permission_classes = [AllowAny]  # Allow public access for statistical calculations

    # Set by a route that is named after one design (anova/repeated-measures/, multivariate/manova/).
    # Such a route computes that design and no other. Left out, the type used to default to one_way
    # there as everywhere: a request to the repeated-measures route without a type got a one-way
    # ANOVA of independent groups.
    route_anova_type = None

    # A one-way and a repeated-measures ANOVA are procedures of the Guardian registry. A two-way
    # design and a MANOVA are not, and an answer to a request for one of them says so.
    guardian_other_analyses = {"two_way": "two_way_anova", "manova": "manova"}

    def guardian_named(self, request):
        """The design a request asks for, read as the serializer reads it. (A route that is named
        after one design has refused, in `initial`, a body that names another or none.)"""
        named = request.data.get("anova_type", "one_way") if hasattr(request.data, "get") else None
        if isinstance(named, str):
            named = ANOVARequestSerializer.ANOVA_TYPE_ALIASES.get(named.lower(), named.lower())
        return named

    def initial(self, request, *args, **kwargs):
        """The refusal stands here, before the handler: the handler's answers are cached by the
        request body alone, and a body cached from the general route must not be served here."""
        super().initial(request, *args, **kwargs)
        if self.route_anova_type is None or request.method != "POST":
            return
        data = request.data if hasattr(request.data, "get") else {}
        named = data.get("anova_type")
        if isinstance(named, str):
            named = ANOVARequestSerializer.ANOVA_TYPE_ALIASES.get(named.lower(), named.lower())
        if named != self.route_anova_type:
            raise DRFValidationError({
                "error": "Invalid input",
                "details": {"anova_type": [
                    f"This route computes the {self.route_anova_type} design only. Send "
                    f'"anova_type": "{self.route_anova_type}", or use /api/v1/stats/anova/ for another design.'
                ]},
            })

    @cache_statistical_result(timeout=3600)  # Cache for 1 hour
    def post(self, request):
        """
        Perform comprehensive high-precision ANOVA

        Request body:
        {
            "anova_type": "one_way|welch_anova|one_way_anova|two_way|repeated_measures|manova",
            "groups": [[1.1, 2.2, ...], [2.1, 3.2, ...], ...],
            "post_hoc": "tukey|bonferroni|scheffe|games_howell",
            "correction": "bonferroni|holm|fdr_bh|fdr_by|sidak|none",
            "options": {
                "check_assumptions": true,
                "calculate_effect_sizes": true,
                "generate_visualizations": true,
                "compare_standard": true
            }
        }
        """
        from core.hp_anova_comprehensive import HighPrecisionANOVA

        serializer = ANOVARequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            validated_data = serializer.validated_data

            # Initialize services
            anova_calculator = HighPrecisionANOVA(precision=50)
            assumption_checker = AssumptionChecker()
            StatisticalValidator()

            # Extract data
            anova_type = validated_data["anova_type"]
            groups = validated_data["groups"]
            post_hoc = validated_data.get("post_hoc")
            correction = validated_data.get("correction", "none")
            options = validated_data.get("options", {})
            validated_data.get("parameters", {})

            response_data = {
                "anova_type": anova_type,
                "high_precision_result": None,
                "assumptions": None,
                "post_hoc_results": None,
                "effect_sizes": None,
                "visualization_data": None,
                "standard_comparison": None,
                "metadata": {"precision": 50, "algorithm": "high_precision_decimal", "version": "1.0.0"},
            }

            # Which test a one-way request computes, by its name in the registry
            procedure = ONE_WAY_PROCEDURES.get(anova_type)
            if procedure is not None:
                response_data["procedure"] = procedure
                response_data["test_name"] = guardian_procedures.REGISTRY[procedure].label

            # Step 1: Check assumptions if requested
            if options.get("check_assumptions", True):
                logger.info(f"Checking assumptions for {anova_type} ANOVA")
                assumptions = {}

                # Normality. For a one-way request: as the engine's decision reports it for the test
                # that runs, which is the check of the registry, with the grade of Guardian's report.
                # The other designs keep the check of this route: Shapiro-Wilk on each group, met or
                # not met at the level.
                if procedure is not None:
                    assumptions["normality"] = a_check_as_the_engine_reports_it(procedure, list(groups), 0.05, NORMALITY_ASSUMPTIONS)
                else:
                    for i, group in enumerate(groups):
                        normality_result = assumption_checker.check_normality(np.array(group))
                        assumptions[f"normality_group_{i+1}"] = {
                            "is_met": normality_result.is_met,
                            "p_value": normality_result.p_value,
                            "test_statistic": normality_result.test_statistic,
                            "confidence": normality_result.confidence,
                            "warning_message": normality_result.warning_message,
                            "details": normality_result.details,
                        }

                # Equal variances. For a one-way request: as the engine's decision reports them for
                # the test that runs. For Welch's ANOVA that is information; for the classical F
                # test it is an assumption, and the registry names Welch's ANOVA beside it. The other
                # designs keep the check of this route.
                if procedure is not None:
                    assumptions["homogeneity"] = equal_variance_as_the_engine_reports_it(procedure, list(groups), 0.05)
                else:
                    homogeneity_result = assumption_checker.check_homoscedasticity(*[np.array(g) for g in groups])
                    assumptions["homogeneity"] = {
                        "is_met": homogeneity_result.is_met,
                        "p_value": homogeneity_result.p_value,
                        "test_statistic": homogeneity_result.test_statistic,
                        "confidence": homogeneity_result.confidence,
                        "warning_message": homogeneity_result.warning_message,
                        "details": homogeneity_result.details,
                    }

                # Check sample sizes
                assumptions["sample_sizes"] = {f"group_{i+1}": len(group) for i, group in enumerate(groups)}

                # One value that lies far from the others. For a one-way request: as the engine's
                # decision reports it for the test that runs: a warning, with the sentence and the
                # advice of the check. The other designs keep the check of this route.
                if procedure is not None:
                    assumptions["outliers"] = far_value_as_the_engine_reports_it(procedure, list(groups), 0.05)
                else:
                    for i, group in enumerate(groups):
                        outliers_result = assumption_checker.check_outliers(np.array(group))
                        assumptions[f"outliers_group_{i+1}"] = {
                            "is_met": outliers_result.is_met,
                            "p_value": outliers_result.p_value,
                            "test_statistic": outliers_result.test_statistic,
                            "confidence": outliers_result.confidence,
                            "warning_message": outliers_result.warning_message,
                            "details": outliers_result.details,
                        }

                response_data["assumptions"] = _json_safe(assumptions)

            # Step 2: Perform high-precision ANOVA
            logger.info(f"Performing high-precision {anova_type} ANOVA")

            # Two-way, repeated-measures, and MANOVA yield MULTIPLE effects /
            # statistics, so they return a structured dict (not the single-effect
            # AnovaResult); serialize it and return early. Every ANOVA type the
            # serializer accepts is now implemented and cross-validated: two-way vs
            # pingouin, repeated-measures vs statsmodels AnovaRM, MANOVA vs R manova
            # (audit 2026-06-04 F-04 build-later item, completed 2026-06-05).
            if anova_type == "two_way":
                factor1_levels = validated_data.get("factor1_levels", [])
                factor2_levels = validated_data.get("factor2_levels", [])
                response_data["high_precision_result"] = anova_calculator.two_way_anova(
                    list(groups), factor1_levels, factor2_levels
                )
                logger.info("Successfully calculated two-way ANOVA")
                return Response(response_data, status=status.HTTP_200_OK)
            elif anova_type == "repeated_measures":
                response_data["high_precision_result"] = anova_calculator.repeated_measures_anova(list(groups))
                logger.info("Successfully calculated repeated-measures ANOVA")
                return Response(response_data, status=status.HTTP_200_OK)
            elif anova_type == "manova":
                dependent_vars = validated_data.get("dependent_variables", [])
                response_data["high_precision_result"] = anova_calculator.manova(list(groups), dependent_vars)
                logger.info("Successfully calculated MANOVA")
                return Response(response_data, status=status.HTTP_200_OK)

            if procedure is None:
                return Response({"error": f"Unknown ANOVA type: {anova_type}"}, status=status.HTTP_400_BAD_REQUEST)
            # The classical one-way table, with 50 decimal digits. Its F test is the answer when the
            # request names the classical test; its sums of squares give the effect sizes always.
            result = anova_calculator.one_way_anova(*groups)
            welch = procedure == "welch_anova"
            if welch:
                welch_f, welch_p, welch_df2, not_defined = welch_anova_as_the_engine_computes_it(list(groups))

            # Convert results to string for JSON serialization
            response_data["high_precision_result"] = {
                "f_statistic": (None if welch_f is None else str(welch_f)) if welch else str(result.f_statistic),
                "p_value": (None if welch_p is None else str(welch_p)) if welch else str(result.p_value),
                "df_between": result.df_between,
                "df_within": welch_df2 if welch else result.df_within,
                "df_total": result.df_total,
                "ss_between": str(result.ss_between),
                "ss_within": str(result.ss_within),
                "ss_total": str(result.ss_total),
                "ms_between": str(result.ms_between),
                "ms_within": str(result.ms_within),
                "eta_squared": str(result.eta_squared),
                "partial_eta_squared": str(result.partial_eta_squared),
                "omega_squared": str(result.omega_squared),
                "cohen_f": str(result.cohen_f),
                "effect_sizes_note": EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE,
                # Observed power is that of the classical F test: absent when Welch's ANOVA ran.
                "observed_power": (
                    None if welch or result.observed_power is None else str(result.observed_power)
                ),
                "observed_power_note": NO_OBSERVED_POWER_WITH_WELCH if welch else (
                    "Observed (post-hoc) power via the non-central F distribution; it is a "
                    "monotone transform of the p-value and is not a substitute for an a-priori "
                    "power analysis."
                ),
            }
            if welch:
                response_data["high_precision_result"]["table_note"] = WELCH_TABLE_NOTE
                if not_defined is not None:
                    response_data["high_precision_result"]["not_defined"] = not_defined
                # What was computed how: only the classical table has 50 digits.
                response_data["metadata"] = {
                    "version": "1.0.0",
                    "f_statistic_and_p_value": {"precision": "double precision (float64)", "algorithm": "Welch's ANOVA"},
                    "sums_of_squares_mean_squares_and_effect_sizes": {"precision": 50, "algorithm": "high_precision_decimal"},
                }

            # Step 3: Effect sizes are already in the result
            if options.get("calculate_effect_sizes", True):
                logger.info("Adding effect sizes from result")
                response_data["effect_sizes"] = {
                    "eta_squared": str(result.eta_squared),
                    "partial_eta_squared": str(result.partial_eta_squared),
                    "omega_squared": str(result.omega_squared),
                    "cohen_f": str(result.cohen_f),
                    "note": EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE,
                }

            # Step 4: Perform post-hoc tests if requested
            if post_hoc and len(groups) >= 3:
                logger.info(f"Performing {post_hoc} post-hoc test")
                post_hoc_results = anova_calculator.post_hoc_test(
                    *groups, method=post_hoc, correction=correction
                )

                # Convert post-hoc results to string format
                formatted_post_hoc = {}
                for comparison, stats in post_hoc_results.items():
                    formatted_post_hoc[comparison] = {
                        key: str(value) if isinstance(value, (Decimal, float)) else value
                        for key, value in stats.items()
                    }
                response_data["post_hoc_results"] = formatted_post_hoc
                # The post-hoc test ran as the request named it. The answer names it and says
                # whether it assumes equal variances; with Welch's ANOVA and such a test it adds one
                # fixed sentence. Nothing is put in the place of the named test, and nothing is refused.
                assumes = POST_HOC_ASSUMES_EQUAL_VARIANCES[post_hoc]
                response_data["post_hoc"] = {"name": post_hoc, "assumes_equal_variances": assumes}
                if welch and assumes:
                    response_data["post_hoc"]["note"] = POOLED_POST_HOC_WITH_WELCH

            # Step 5: Generate visualization data if requested
            if options.get("generate_visualizations", True):
                logger.info("Generating visualization data")
                viz_data = {"group_means": {}, "group_stds": {}, "group_sizes": {}, "group_data": groups}

                for i, group in enumerate(groups):
                    group_label = f"Group_{i+1}"
                    viz_data["group_means"][group_label] = str(np.mean(group))
                    viz_data["group_stds"][group_label] = str(np.std(group, ddof=1))
                    viz_data["group_sizes"][group_label] = len(group)

                response_data["visualization_data"] = viz_data

            # Step 6: Compare with standard precision if requested
            if options.get("compare_standard", True):
                logger.info("Comparing with standard precision")
                from scipy import stats as scipy_stats

                # The comparison is of the classical F test in 50 digits with SciPy's. Welch's F is
                # computed in double precision itself: there is nothing to compare it with.
                if procedure == "one_way_anova":
                    f_stat, p_val = scipy_stats.f_oneway(*groups)
                    response_data["standard_comparison"] = {
                        "f_statistic": str(f_stat),
                        "p_value": str(p_val),
                        "precision_info": "scipy float64 (~15 decimals)",
                    }

                    # Calculate difference
                    hp_f = Decimal(str(result.f_statistic))
                    sp_f = Decimal(str(f_stat))
                    difference = abs(hp_f - sp_f)

                    response_data["comparison"] = {
                        "absolute_difference": str(difference),
                        "relative_difference": str(difference / abs(sp_f)) if sp_f != 0 else "N/A",
                        "decimal_places_gained": len(str(hp_f).split(".")[-1]) - len(str(f_stat).split(".")[-1]),
                    }

            # Step 7: Generate recommendations. Same dead-key bug as the t-test above: the
            # assumption dicts use "is_met", and this block asked for "is_normal" /
            # "equal_variance", so no ANOVA has ever emitted a recommendation.
            #
            # As for the t-test: a normality check that rejects is reported, and names no other test.
            # Nor does the check of equal variances: Welch's ANOVA is the default, the check is
            # reported with the test that ran, and no sentence here is made from it. A value that
            # lies far from the others is reported under "assumptions" with the advice of the check
            # itself. So the list is empty; the key stays for the callers that read it.
            response_data["recommendations"] = []

            # Log successful calculation
            logger.info(
                f"Successfully calculated {anova_type} ANOVA with {len(str(result.f_statistic).split('.')[-1])} decimal precision"
            )

            return Response(response_data, status=status.HTTP_200_OK)

        except ValueError as e:
            logger.error(f"Calculation error: {str(e)}")
            return Response(
                {"error": "Calculation error", "message": str(e)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY
            )
        except NotImplementedError as e:
            # two-way / repeated-measures / MANOVA are accepted by the serializer
            # and routed, but their high-precision implementations are not yet
            # available. Return an honest 501 (Not Implemented) instead of an
            # opaque 500 'Internal server error', so the client can tell the
            # feature is unimplemented rather than broken. (audit 2026-06-04, F-04.)
            logger.warning(f"Unimplemented ANOVA type requested: {str(e)}")
            return Response(
                {
                    "error": "Not implemented",
                    "message": str(e) or "This ANOVA type is not yet supported.",
                },
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )
        except Exception as e:
            logger.error(f"Internal error: {str(e)}")
            return Response(
                {"error": "Internal server error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


# Health Check Endpoint
from rest_framework.decorators import api_view, permission_classes
from django.db import connection
import time


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    """
    Health check endpoint for container orchestration and monitoring.

    Returns system status including:
    - API status
    - Database connectivity
    - Response time
    """
    start_time = time.time()
    health_status = {
        "status": "healthy",
        "api": "operational",
        "database": "unknown",
        "version": SOFTWARE_VERSION,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    # Check database connectivity
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        health_status["database"] = "connected"
    except Exception as e:
        health_status["database"] = "disconnected"
        health_status["status"] = "degraded"
        logger.warning(f"Database health check failed: {str(e)}")

    # Calculate response time
    health_status["response_time_ms"] = round((time.time() - start_time) * 1000, 2)

    http_status = status.HTTP_200_OK if health_status["status"] == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(health_status, status=http_status)
