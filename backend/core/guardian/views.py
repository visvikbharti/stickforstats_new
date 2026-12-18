"""
Guardian API Views
==================
RESTful API endpoints for the Statistical Guardian system.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator
from django.http import HttpResponse
import numpy as np
from typing import Dict, Any
import traceback

from . import procedures, published_client
from . import scope as guardian_scope
from .guardian_core import (
    GuardianCore,
    GuardianInputError,
    GuardianReport,
    NotAssessedByGuardian,
    UnknownTestTypeError,
    read_yes_or_no_fields,
)
from .report_generator import GuardianReportGenerator
from .transformation_engine import TransformationEngine


# The yes/no fields of a request. Each is read strictly, by read_yes_or_no_fields: a field that is
# present holds true or false, and anything else is refused, null included. Nothing is guessed
# ("false" as a text would otherwise count as yes) and no text is turned into a yes or a no.
YES_NO_FIELDS = ("matched", "declared_independent", "check_assumptions", "welch")


def report_for_request(payload) -> GuardianReport:
    """The Guardian report for one request body.

    The check and the two exports all call this, so that an export is the decision the check
    returned for the same request: same data, same test, same declarations.

    Fields: data, test_type, alpha, observation_order, design, and what is declared about the
    design: unit_ids, matched, declared_independent, outcome_type; mu0 (the null value of a test on
    one column); check_assumptions; welch.

    Raises GuardianInputError or UnknownTestTypeError for a request that cannot be read, and
    NotAssessedByGuardian for a request that names an analysis outside the registry. The name is
    read first: for such an analysis nothing in the request is assessed, so nothing in it is a
    reason to refuse.
    """
    test_type = payload.get("test_type", "t_test")
    canonical = GuardianCore()._canonical_test_type(test_type)
    if canonical in procedures.UNREGISTERED:
        raise NotAssessedByGuardian(canonical)
    # What is declared with a yes or a no is read before the data, as the engine reads it: a
    # declaration that cannot be read is named even when the data cannot be read either.
    declared = read_yes_or_no_fields(payload, YES_NO_FIELDS)
    data = payload.get("data")
    if data is None or (hasattr(data, "__len__") and len(data) == 0):
        raise GuardianInputError("Data is required")
    if not isinstance(data, (list, dict)):
        raise GuardianInputError("Data must be a list or dictionary of lists")
    return GuardianCore().check(
        data,
        test_type,
        payload.get("alpha", 0.05),
        observation_order=payload.get("observation_order"),
        design=payload.get("design"),
        unit_ids=payload.get("unit_ids"),
        outcome_type=payload.get("outcome_type"),
        mu0=payload.get("mu0", 0.0),
        **declared,
    )


def answer_not_assessed(payload, error: NotAssessedByGuardian) -> Dict[str, Any]:
    """What the check and the JSON export answer for an analysis outside the registry: the name
    that was sent and the marker. No list of checks, no finding, no score, no verdict."""
    from . import scope

    return {"test_type": payload.get("test_type"), **scope.not_assessed(error.analysis)}


class GuardianCheckView(APIView):
    """
    Main Guardian endpoint: does the requested test run on these data, and what was found

    POST /api/guardian/check/
    """

    permission_classes = [AllowAny]  # Public endpoint - Guardian is freely accessible

    def post(self, request):
        """
        Decide whether the requested test runs, and report the assumption checks

        Expected JSON payload:
        {
            "data": [...] or {"group1": [...], "group2": [...]},
            "test_type": "welch_t_test" | "paired_t" | "one_sample_t" | "pearson" | etc.,
            "alpha": 0.05 (optional),
            "design": "paired" | "one_sample" | "independent" | "between" | "repeated" (optional),
            "matched": true (optional; row i is the same unit in every column),
            "declared_independent": true (optional; every row is a different unit),
            "unit_ids": [[...], [...]] (optional; which unit each observation comes from),
            "outcome_type": "continuous" | "ordinal" | "count" | "binary" (optional),
            "mu0": 0 (optional; the null value of a test on one column),
            "observation_order": "sequential" (optional)
        }

        A name is one test: "t_test" is Welch's t-test. A request that does not fit its test (one
        column under a two-sample name, a paired test on rows nobody declared matched) is answered
        200 with "status": "blocked", the reason in "notes" and the test to request in
        "recommendations". A request that cannot be read is answered 400.

        A request that names an analysis Guardian has no rules for (a mixed model, a Bayesian
        test, a MANOVA, ...) is answered 200 with
        "guardian": {"assessed": false, "status": "not assessed by Guardian", ...} and none of the
        fields of a report.
        """
        try:
            return Response(self._serialize_report(report_for_request(request.data)), status=status.HTTP_200_OK)

        except NotAssessedByGuardian as e:
            return Response(answer_not_assessed(request.data, e), status=status.HTTP_200_OK)

        except (GuardianInputError, UnknownTestTypeError) as e:
            # These two mean the REQUEST was unusable -- data no validator can
            # compute on, or a test_type Guardian does not know. That is a 400,
            # not a 500: a 500 tells the caller the server is broken and tells
            # the client developer nothing about what to change, and it puts
            # avoidable noise into error monitoring. Both messages are written
            # to be actionable, so they are passed through verbatim; the
            # unknown-test-type message enumerates the accepted values.
            return Response(
                {"error": str(e), "error_type": type(e).__name__},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception as e:
            print(f"Guardian error: {str(e)}")
            print(traceback.format_exc())
            return Response({"error": f"Guardian check failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def _serialize_report(self, report: GuardianReport) -> Dict[str, Any]:
        """Convert GuardianReport to JSON-serializable dictionary"""
        return report_as_json(report)

    _EMOJI = {"success": "🛡️", "info": "🔍", "warning": "🔍", "danger": "⛔"}

    def _get_status_message(self, report: GuardianReport) -> Dict[str, str]:
        """One sentence on the decision, with a level for the display: GuardianReport.verdict()."""
        said = report.verdict()
        return {**said, "emoji": self._EMOJI[said["level"]]}


def labels_of_the_tests(report: GuardianReport) -> Dict[str, str]:
    """Every test that an answer names, with its name in words: the label of the registry. A page
    prints these words, and keeps no list of tests of its own. (`alternative_tests` names the tests of
    the recommendations, and the one that runs in place of the requested one.)"""
    named = [report.procedure, report.requested, report.selected, *(each["test"] for each in report.recommendations)]
    return {name: procedures.label(procedures.resolve(name)) for name in dict.fromkeys(named) if name}


def report_as_json(report: GuardianReport) -> Dict[str, Any]:
    """A Guardian report as the check answers it. A route that puts its request to Guardian itself
    returns the decision in this form, so that it is the answer the check gives for that request."""
    said = report.verdict()
    # "passed" and "confidence" are put beside these for the client that is published (published_client).
    return published_client.with_its_fields({
        "test_type": report.test_type,
        "data_summary": report.data_summary,
        "assumptions_checked": report.assumptions_checked,
        "violations": [
            {
                "assumption": v.assumption,
                "test_name": v.test_name,
                "severity": v.severity,
                "p_value": v.p_value,
                "statistic": v.statistic,
                "message": v.message,
                "recommendation": v.recommendation,
                "visual_evidence": v.visual_evidence,
            }
            for v in report.violations
        ],
        "can_proceed": report.can_proceed,
        "alternative_tests": report.alternative_tests,
        "confidence_score": report.confidence_score,
        "visual_evidence": report.visual_evidence,
        "information": report.information,
        "not_evaluable": report.not_evaluable,
        "procedure": report.procedure,
        # What the router decided.
        "status": report.status,
        "requested": report.requested,
        "selected": report.selected,
        "rerouted": report.rerouted,
        "assumptions_satisfied": report.assumptions_satisfied,
        "critical_findings": report.critical_findings,
        "recommendations": report.recommendations,
        "test_labels": labels_of_the_tests(report),
        "notes": report.notes,
        "design": report.design,
        "check_assumptions": report.check_assumptions,
        "ruleset": report.ruleset,
        "guardian_status": {**said, "emoji": GuardianCheckView._EMOJI[said["level"]]},
    })


class GuardianValidateNormalityView(APIView):
    """A normality check of one column. A diagnostic, not a decision about a test."""

    permission_classes = [AllowAny]  # ✅ FIXED: Allow public access like other Guardian endpoints

    def post(self, request):
        """
        Check the normality of one column

        POST /api/guardian/validate/normality/
        {"data": [...], "alpha": 0.05 (optional)}

        The answer is the typed outcome of the check: "status" is "satisfied", "violated" or
        "not_evaluable" (too few observations, no variation, heavily tied values: then "reason"
        says which). It names no test, makes no decision and carries no score. A page that wants
        to know whether a column looks normal asks here; it does not send the column to
        /api/guardian/check/ under the name of a test it is not going to run.
        """
        from . import router
        from .guardian_core import read_groups

        try:
            data = request.data.get("data")
            if data is None or (hasattr(data, "__len__") and len(data) == 0):
                raise GuardianInputError("Data is required")
            alpha = request.data.get("alpha", 0.05)
            if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not 0.0 < alpha < 1.0:
                raise GuardianInputError("alpha must be a number between 0 and 1")
            columns = read_groups(data)
            if len(columns) != 1 or columns[0].ndim != 1:
                raise GuardianInputError("A normality check takes one column of numbers.")
            supplied = columns[0]
            values = supplied[np.isfinite(supplied)]
            # The guards of the check itself decide what can be assessed (fewer than 3 values, no
            # variation, heavily tied values): each is an answer here, not an error of the request.
            ctx = router.CheckContext(groups=(values,), alpha=float(alpha))
            outcome = router._normality_outcome("normality", [values], ["the column"], ctx)
        except (GuardianInputError, UnknownTestTypeError) as e:
            return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        assessed = outcome.status.value in ("satisfied", "violated")
        return Response(
            {
                "assumption": "normality",
                "status": outcome.status.value,
                # Three answers, not two: a sample on which the test cannot be computed is neither
                # normal nor non-normal.
                "is_normal": (outcome.status.value == "satisfied") if assessed else None,
                "assessed": assessed,
                "test_name": outcome.diagnostic,
                "statistic": outcome.statistic,
                "p_value": outcome.p_value,
                "severity": outcome.severity,
                "reason": None if outcome.reason is None else outcome.reason.value,
                "message": outcome.message,
                "n": int(values.size),
                "missing_removed": int(supplied.size - values.size),
            },
            status=status.HTTP_200_OK,
        )


class GuardianDetectOutliersView(APIView):
    """Dedicated endpoint for outlier detection"""

    permission_classes = [AllowAny]  # ✅ FIXED: Allow public access like other Guardian endpoints

    def post(self, request):
        """
        Detect outliers in given data

        POST /api/guardian/detect/outliers/
        """
        from . import router

        try:
            data = request.data.get("data", [])

            if not data:
                return Response({"error": "Data is required"}, status=status.HTTP_400_BAD_REQUEST)

            # The gate of the router says what a number is. A number written as text, a word and
            # true or false are refused with its sentences; they are the caller's to correct.
            try:
                arr = router._as_numbers(data)
            except GuardianInputError as e:
                return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)
            # The detector compares every value with quartiles and with a z-score. With a missing
            # value in the column both are undefined, and it would report that nothing is far.
            if not np.all(np.isfinite(arr)):
                return Response(
                    {"error": "the data hold a missing or an infinite value; remove it first",
                     "error_type": "GuardianInputError"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Detect outliers
            from .guardian_core import OutlierDetector

            detector = OutlierDetector()
            result = detector.validate([arr])

            return Response({"has_outliers": result["violated"], "details": result}, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GuardianTestRequirementsView(APIView):
    """Get requirements for a specific statistical test"""

    @method_decorator(cache_page(60 * 60))  # Cache for 1 hour
    def get(self, request, test_type=None):
        """
        Get assumption requirements for a test

        GET /api/guardian/requirements/{test_type}/
        """
        guardian = GuardianCore()

        if test_type:
            # Canonicalise first. Reading test_requirements directly made this
            # endpoint 404 for every alias that check() itself accepts -- so
            # `welch_t` or `students_t` would report "unknown test type" here
            # while running perfectly well through the check endpoint. The two
            # must agree on what a valid test_type is.
            try:
                canonical = guardian._canonical_test_type(test_type)
            except UnknownTestTypeError as e:
                return Response(
                    {"error": str(e), "error_type": type(e).__name__},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if canonical in procedures.UNREGISTERED:
                # An analysis Guardian has no rules for has no list of checks.
                from . import scope

                return Response(
                    {"test_type": test_type, "canonical_test_type": canonical, **scope.not_assessed(canonical)},
                    status=status.HTTP_200_OK,
                )

            requirements = guardian.test_requirements[canonical]

            # What the registry says beyond the list of checks: the test named when a check
            # fails, the assumptions for which no check exists, and what is reported as
            # information only. A name is one procedure ("t_test" is Welch's t-test).
            procedure = canonical
            alternatives = {
                name: procedures.alternative(procedure, name)
                for name in requirements
                if procedures.alternative(procedure, name)
            }

            return Response(
                {
                    "test_type": test_type,
                    "canonical_test_type": canonical,
                    "requirements": requirements,
                    "alternatives": alternatives,
                    "not_assessed": procedures.without_diagnostic(procedure),
                    "information": procedures.informational(procedure),
                    "description": self._get_test_description(canonical),
                },
                status=status.HTTP_200_OK,
            )
        else:
            # The procedures of the registry with their checks, and the names that are recognised
            # and answered "not assessed by Guardian".
            return Response(
                {
                    "available_tests": list(guardian.test_requirements.keys()),
                    "requirements": guardian.test_requirements,
                    "not_assessed_by_guardian": guardian.names_not_assessed(),
                },
                status=status.HTTP_200_OK,
            )

    def _get_test_description(self, test_type: str) -> str:
        """Get human-readable description of test"""
        descriptions = {
            "t_test": "Compare means between two groups",
            "anova": "Compare means across multiple groups",
            "pearson": "Measure linear correlation between variables",
            "regression": "Model relationship between variables",
            "chi_square": "Test independence of categorical variables",
            "mann_whitney": "Non-parametric alternative to t-test",
            "kruskal_wallis": "Non-parametric alternative to ANOVA",
        }
        if test_type in descriptions:
            return descriptions[test_type]
        if procedures.is_procedure(test_type):
            return procedures.REGISTRY[test_type].label
        return "Statistical test"


class GuardianHealthCheckView(APIView):
    """Health check endpoint for Guardian system"""

    permission_classes = [AllowAny]  # Allow public access to health check

    def get(self, request):
        """
        Check if Guardian system is operational

        GET /api/guardian/health/
        """
        try:
            # A request that runs: two groups, declared to hold different units. A request that is
            # stopped would prove only that the gate works.
            guardian = GuardianCore()
            report = guardian.check(
                [[4.1, 5.0, 5.6, 6.2, 6.9, 7.4], [5.9, 6.4, 7.1, 7.7, 8.2, 9.0]], "welch_t",
                declared_independent=True, outcome_type="continuous",
            )
            if report.selected != "welch_t":
                raise RuntimeError("the health request did not run: " + "; ".join(report.notes))

            return Response(
                {
                    "status": "operational",
                    "message": "Guardian system is protecting your statistics",
                    "golden_ratio": "1.618033988749895",
                    # The checks that at least one procedure has, by the names they have in reports.
                    # Until v1.3.0 this listed nine validators, two of which were run for no test.
                    "validators_available": sorted({
                        procedures.BOUND.get(assumption.diagnostic, assumption.name)
                        for spec in procedures.REGISTRY.values()
                        for assumption in spec.assumptions if assumption.diagnostic
                    }),
                    "tests_supported": list(guardian.test_requirements.keys()),
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class GuardianExportPDFView(APIView):
    """
    Export Guardian validation report as PDF

    POST /api/guardian/export/pdf/
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Generate PDF validation report from Guardian check results

        Expected JSON payload:
        {
            "data": [...] or {"group1": [...], "group2": [...]},
            "test_type": "t_test" | "anova" | "pearson" | etc.,
            "alpha": 0.05 (optional)
        }

        Returns: PDF file as binary response. For an analysis Guardian has no rules for there is
        no report to print: the answer is 400 with the marker "not assessed by Guardian".
        """
        try:
            # The same reader as the check: the export is the decision the check returned for
            # this request. Send the body that was sent to /api/guardian/check/.
            test_type = request.data.get("test_type", "t_test")
            report = report_for_request(request.data)

            # Generate PDF report
            report_generator = GuardianReportGenerator()
            pdf_bytes = report_generator.generate_pdf(report)

            # Create HTTP response with PDF
            response = HttpResponse(pdf_bytes, content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="guardian_validation_report_{test_type}.pdf"'
            response["Content-Length"] = len(pdf_bytes)

            return response

        except NotAssessedByGuardian as e:
            return Response(
                {
                    "error": "Guardian did not assess this analysis, so there is no report to print.",
                    "error_type": type(e).__name__,
                    **answer_not_assessed(request.data, e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except (GuardianInputError, UnknownTestTypeError) as e:
            return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            print(f"PDF export error: {str(e)}")
            print(traceback.format_exc())
            return Response({"error": f"PDF generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GuardianExportJSONView(APIView):
    """
    Export Guardian validation report as JSON

    POST /api/guardian/export/json/
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Generate JSON validation report from Guardian check results

        Expected JSON payload:
        {
            "data": [...] or {"group1": [...], "group2": [...]},
            "test_type": "t_test" | "anova" | "pearson" | etc.,
            "alpha": 0.05 (optional)
        }

        Returns: JSON response with complete validation report. For an analysis Guardian has no
        rules for, the same answer as the check: the marker "not assessed by Guardian".
        """
        try:
            # The same reader as the check: the export is the decision the check returned for
            # this request. Send the body that was sent to /api/guardian/check/.
            report = report_for_request(request.data)

            # Generate JSON report
            report_generator = GuardianReportGenerator()
            json_report = report_generator.generate_json(report)

            return Response(json_report, status=status.HTTP_200_OK)

        except NotAssessedByGuardian as e:
            return Response(answer_not_assessed(request.data, e), status=status.HTTP_200_OK)

        except (GuardianInputError, UnknownTestTypeError) as e:
            return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            print(f"JSON export error: {str(e)}")
            print(traceback.format_exc())
            return Response(
                {"error": f"JSON generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


# ============================================================================
# TRANSFORMATION WIZARD ENDPOINTS
# ============================================================================


class TransformationSuggestView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """
    Suggest best transformation for data with assumption violations

    POST /api/guardian/transformation/suggest/

    The answer holds the p-value of a normality test of the column. That makes it an analysis, and
    it says that Guardian did not assess it, as the answer of the validation below does.
    """

    guardian_analysis = "normality_test"

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Analyze data and suggest transformation

        Expected JSON:
        {
            "data": [...],
            "violation_type": "normality"
        }

        Returns:
        {
            "recommended": "log",
            "alternatives": ["sqrt", "boxcox"],
            "reason": "...",
            "expected_improvement": 85.0,
            ...
        }
        """
        try:
            data = request.data.get("data")
            violation_type = request.data.get("violation_type", "normality")

            if not data:
                return Response({"error": "No data provided"}, status=status.HTTP_400_BAD_REQUEST)

            # Convert to numpy array
            data_array = np.array(data, dtype=float)

            # Get transformation suggestion
            engine = TransformationEngine()
            suggestion = engine.suggest_transformation(data_array, violation_type)

            return Response(suggestion, status=status.HTTP_200_OK)

        except Exception as e:
            print(f"Transformation suggestion error: {str(e)}")
            print(traceback.format_exc())
            return Response({"error": f"Suggestion failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class TransformationApplyView(APIView):
    """
    Apply transformation to data

    POST /api/guardian/transformation/apply/
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Apply specified transformation

        Expected JSON:
        {
            "data": [...],
            "transformation": "log",
            "parameters": {"add_constant": 1.0}
        }

        Returns:
        {
            "transformed_data": [...],
            "transformation": "log",
            "parameters": {...},
            "inverse_formula": "exp(y) - 1",
            "success": true
        }
        """
        try:
            data = request.data.get("data")
            transformation = request.data.get("transformation")
            parameters = request.data.get("parameters", {})

            if not data or not transformation:
                return Response({"error": "Missing data or transformation type"}, status=status.HTTP_400_BAD_REQUEST)

            # Convert to numpy array
            data_array = np.array(data, dtype=float)

            # Apply transformation
            engine = TransformationEngine()
            result = engine.apply_transformation(data_array, transformation, **parameters)

            # Convert numpy array to list for JSON serialization
            if result["success"]:
                result["transformed_data"] = result["transformed_data"].tolist()

            return Response(result, status=status.HTTP_200_OK)

        except Exception as e:
            print(f"Transformation apply error: {str(e)}")
            print(traceback.format_exc())
            return Response({"error": f"Transformation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class TransformationValidateView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """
    Validate transformation effectiveness

    POST /api/guardian/transformation/validate/
    """

    guardian_analysis = "normality_test"

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Check if transformation improved normality

        Expected JSON:
        {
            "original_data": [...],
            "transformed_data": [...]
        }

        Returns:
        {
            "original_p_value": 0.001,
            "transformed_p_value": 0.15,
            "improvement": true,
            "improvement_score": 92.5,
            ...
        }
        """
        try:
            original_data = request.data.get("original_data")
            transformed_data = request.data.get("transformed_data")

            if not original_data or not transformed_data:
                return Response({"error": "Missing original or transformed data"}, status=status.HTTP_400_BAD_REQUEST)

            # Convert to numpy arrays
            original_array = np.array(original_data, dtype=float)
            transformed_array = np.array(transformed_data, dtype=float)

            # Validate transformation
            engine = TransformationEngine()
            validation = engine.validate_transformation(original_array, transformed_array)

            return Response(validation, status=status.HTTP_200_OK)

        except Exception as e:
            print(f"Transformation validation error: {str(e)}")
            print(traceback.format_exc())
            return Response({"error": f"Validation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class TransformationCodeExportView(APIView):
    """
    Export transformation code (Python or R)

    POST /api/guardian/transformation/export-code/
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Generate code for transformation

        Expected JSON:
        {
            "transformation": "log",
            "parameters": {"constant": 1.0},
            "language": "python"
        }

        Returns:
        {
            "code": "import numpy as np\n...",
            "language": "python"
        }
        """
        try:
            transformation = request.data.get("transformation")
            parameters = request.data.get("parameters", {})
            language = request.data.get("language", "python")

            if not transformation:
                return Response({"error": "No transformation specified"}, status=status.HTTP_400_BAD_REQUEST)

            # Generate code
            engine = TransformationEngine()
            code = engine.generate_code(transformation, parameters, language)

            return Response({"code": code, "language": language}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f"Code export error: {str(e)}")
            print(traceback.format_exc())
            return Response(
                {"error": f"Code generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
