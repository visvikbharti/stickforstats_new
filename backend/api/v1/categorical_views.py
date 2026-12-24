"""
High-Precision Categorical Analysis Views
==========================================
Provides API endpoints for categorical data analysis with 50 decimal precision.

Author: StickForStats Development Team
Date: September 17, 2025
Version: 1.0.0
"""

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from core import precision_of_an_answer
from core.guardian import router
from core.guardian import scope as guardian_scope
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
import numpy as np
import logging
from typing import Dict, Any

# Import our high-precision categorical module
from core.guardian.guardian_core import GuardianInputError
from core.hp_categorical_comprehensive import (
    FISHER_ALTERNATIVES, FISHER_METHOD, ODDS_RATIO_INTERVAL_LEVEL, HighPrecisionCategorical, TooLargeToCount,
)
from .guardian_first import STATUS_OF_A_STOPPED_REQUEST, ask_about_a_table as ask_guardian_about_a_table
from .guardian_first import stopped as stopped_by_guardian
from .parameter_adapter import parameter_adapter

# Set up logging
logger = logging.getLogger(__name__)

# What the chi-square route calls its test when the request asks for Yates' correction of a 2 x 2 table.
# Without that word in the request the method is the engine's, router.CHI_SQUARE_METHOD.
CHI_SQUARE_WITH_YATES = "Pearson's chi-square, with Yates' continuity correction"

# Initialize calculator
categorical_calculator = HighPrecisionCategorical()


def adapt_categorical_params(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Adapt various parameter formats to expected format.
    Handles backward compatibility for all parameter variations.
    """
    # Use the universal adapter
    adapted = parameter_adapter.adapt_parameters("categorical", data)

    # Additional specific adaptations for categorical tests
    # For Chi-square: Map to contingency_table
    if "table" in adapted and "contingency_table" not in adapted:
        adapted["contingency_table"] = adapted.get("table")
    if "data" in adapted and "contingency_table" not in adapted:
        adapted["contingency_table"] = adapted.get("data")

    # For Fisher's: Map contingency_table to table
    if "contingency_table" in adapted and "table" not in adapted:
        adapted["table"] = adapted.get("contingency_table")

    # Map observed/expected for goodness of fit
    if "obs" in adapted and "observed" not in adapted:
        adapted["observed"] = adapted.get("obs")
    if "exp" in adapted and "expected" not in adapted:
        adapted["expected"] = adapted.get("exp")

    # For Binomial: Map various parameter names to what the test expects (successes, n)
    # Map trials → n
    if "trials" in adapted and "n" not in adapted:
        adapted["n"] = adapted.get("trials")
    # Keep successes as is, but also map k → successes
    if "k" in adapted and "successes" not in adapted:
        adapted["successes"] = adapted.get("k")
    # Map probability → p
    if "probability" in adapted and "p" not in adapted:
        adapted["p"] = adapted.get("probability")
    if "prob" in adapted and "p" not in adapted:
        adapted["p"] = adapted.get("prob")

    return adapted


@api_view(["POST"])
@permission_classes([AllowAny])
def chi_square_independence_test(request):
    """
    Perform chi-square test of independence with 50 decimal precision.

    Expected JSON payload:
    {
        "contingency_table": [[10, 20, 30], [15, 25, 35]],
        "alpha": 0.05,
        "yates_correction": false
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "contingency_table" not in data:
            return Response(
                {"error": "Missing required parameter: contingency_table"}, status=status.HTTP_400_BAD_REQUEST
            )

        contingency_table = np.array(data.get("contingency_table"))
        # alpha was parsed and thrown away here, while the interpretation string hard-coded
        # p < 0.05. A caller setting alpha = 0.01 got "statistically significant" printed next
        # to a p-value of 0.03.
        alpha = float(data.get("alpha", 0.05))
        yates_correction = data.get("yates_correction", False)
        # True or false, and nothing else: to Python the text "no" is true, and the correction
        # would be applied for a caller who wrote that it should not be.
        if not isinstance(yates_correction, bool):
            return Response({"error": '"yates_correction" must be true or false.'}, status=status.HTTP_400_BAD_REQUEST)

        # Perform calculation with 50 decimal precision
        calculator = HighPrecisionCategorical(alpha=alpha)
        result = calculator.chi_square_independence(contingency_table, correction=yates_correction)

        logger.info(f"Chi-square test completed for user {request.user.id}")

        # The answer names its method, in the words of the engine. Without a word in the request
        # the test has no continuity correction, as the engine's has none: one table, one p-value.
        results = result.to_dict()
        results["method"] = (CHI_SQUARE_WITH_YATES if results.get("yates_correction") else router.CHI_SQUARE_METHOD)
        results["continuity_correction"] = bool(results.get("yates_correction"))

        return Response(
            {
                "success": True,
                "results": results,
                "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE,
                "method": "chi_square_independence",
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in chi-square test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("goodness_of_fit_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def chi_square_goodness_of_fit(request):
    """
    Perform chi-square goodness of fit test with 50 decimal precision.

    Expected JSON payload:
    {
        "observed": [10, 15, 20, 25],
        "expected": [12, 13, 22, 23],
        "alpha": 0.05
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "observed" not in data:
            return Response({"error": "Missing required parameter: observed"}, status=status.HTTP_400_BAD_REQUEST)

        observed = np.array(data.get("observed"))
        expected = data.get("expected", None)
        alpha = float(data.get("alpha", 0.05))

        if expected is not None:
            expected = np.array(expected)

        # Perform calculation. alpha was parsed and discarded here too.
        result = HighPrecisionCategorical(alpha=alpha).chi_square_goodness_of_fit(observed, expected=expected)

        logger.info(f"Goodness of fit test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "high_precision_result": result.to_dict(),
                "results": result.to_dict(),
                "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE,
                "method": "chi_square_goodness_of_fit",
                "metadata": {"precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "algorithm": "high_precision_decimal", "version": "1.0.0"},
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in goodness of fit test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["POST"])
@permission_classes([AllowAny])
def fishers_exact_test(request):
    """
    Fisher's exact test of a 2 x 2 table of counts, with 50 decimal precision.

    Expected JSON payload:
    {
        "table": [[8, 2], [1, 9]],
        "alternative": "two-sided"
    }
    The table may be sent as "contingency_table" as well. "alternative" is "two-sided" (also when
    it is left out), "greater" or "less"; another value is answered 400.

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for Fisher's exact test of this table. "declared_independent" and "alpha" are read as the
    check reads them. The table is read by Guardian: counts, which are whole numbers that are not
    negative; a text, a true or false, a missing value or a number with decimals in the place of a
    count is answered 400.

    Returns, when the test ran, what it returned before ("results", "high_precision_result",
    "precision", "method", "metadata") and with it "procedure", "test_name" and "guardian": the
    decision, as the check answers it. "results" names how its p-value was computed ("method"), the
    level of the test ("alpha"), which the interpretation uses, and the level of the interval of the
    odds ratio ("odds_ratio_ci_level").

    When Guardian's decision is that the test does not run (the table is not 2 x 2; a row or a
    column holds no observations), the status is 422: "error" holds the sentence of the decision,
    "results" is null and "guardian" holds the decision. A table too large for the exact count of
    this route is answered 422 as well, with the sentence that says how large it is.
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "table" not in data:
            return Response({"error": "Missing required parameter: table"}, status=status.HTTP_400_BAD_REQUEST)

        # One of three words, and nothing else: any other value used to be computed as "less".
        alternative = data.get("alternative", "two-sided")
        if not isinstance(alternative, str) or alternative not in FISHER_ALTERNATIVES:
            return Response(
                {"error": '"alternative" must be "two-sided", "greater" or "less".'}, status=status.HTTP_400_BAD_REQUEST
            )

        # Guardian reads the table as it was sent, and is asked before anything is computed.
        asked = ask_guardian_about_a_table("fisher_exact", data.get("table"), request.data)
        if not asked.runs:
            body, code = stopped_by_guardian(asked, method="fishers_exact")
            return Response(body, status=code)

        # Perform calculation, on the table as Guardian read it, at the level Guardian was asked at
        alpha = float(request.data.get("alpha", 0.05))
        try:
            result = HighPrecisionCategorical(alpha=alpha).fisher_exact_test(asked.table, alternative=alternative)
        except TooLargeToCount as e:
            return Response(
                {"success": False, "error": str(e), "results": None, "method": "fishers_exact",
                 "procedure": asked.procedure, "test_name": asked.test_name, "guardian": asked.report},
                status=STATUS_OF_A_STOPPED_REQUEST,
            )

        logger.info(f"Fisher's exact test completed for user {request.user.id}")

        results = result.to_dict()
        results["method"] = FISHER_METHOD
        results["alternative"] = alternative
        results["alpha"] = alpha
        if "odds_ratio_ci" in results:
            results["odds_ratio_ci_level"] = ODDS_RATIO_INTERVAL_LEVEL

        return Response(
            {
                "success": True,
                "high_precision_result": results,
                "results": results,
                "precision": precision_of_an_answer.FIFTY_DIGITS,
                "method": "fishers_exact",
                "procedure": asked.procedure,
                "test_name": asked.test_name,
                "metadata": {"precision": precision_of_an_answer.FIFTY_DIGITS, "algorithm": "high_precision_decimal", "version": "1.0.0"},
                "guardian": asked.report,
            },
            status=status.HTTP_200_OK,
        )

    except GuardianInputError as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Fisher's exact test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("mcnemar_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def mcnemar_test(request):
    """
    Perform McNemar's test with 50 decimal precision.

    Expected JSON payload:
    {
        "table": [[10, 5], [2, 20]],
        "exact": false,
        "correction": true
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "table" not in data:
            return Response({"error": "Missing required parameter: table"}, status=status.HTTP_400_BAD_REQUEST)

        table = np.array(data.get("table"))
        alpha = float(data.get("alpha", 0.05))
        # `exact` was read and discarded, so a request for the exact binomial test silently ran
        # the asymptotic chi-square. They differ materially at small discordant counts, which
        # is exactly the case McNemar's test exists for.
        exact = data.get("exact")
        correction = data.get("correction", True)

        # Validate table is 2x2
        if table.shape != (2, 2):
            return Response(
                {"error": "McNemar test requires a 2x2 contingency table"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Perform calculation
        calculator = HighPrecisionCategorical(alpha=alpha)
        result = calculator.mcnemar_test(table, correction=correction, exact=exact)

        logger.info(f"McNemar test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "method": "mcnemar"},
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in McNemar test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("cochran_q_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def cochrans_q_test(request):
    """
    Perform Cochran's Q test with 50 decimal precision.

    Expected JSON payload:
    {
        "data": [[1, 0, 1], [1, 1, 0], [0, 1, 1]],
        "alpha": 0.05
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "data" not in data:
            return Response({"error": "Missing required parameter: data"}, status=status.HTTP_400_BAD_REQUEST)

        test_data = np.array(data.get("data"))
        alpha = data.get("alpha", 0.05)

        # Perform calculation
        result = categorical_calculator.cochrans_q(test_data, alpha=alpha)

        logger.info(f"Cochran's Q test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "method": "cochrans_q"},
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in Cochran's Q test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("g_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def g_test(request):
    """
    Perform G-test (likelihood ratio test) with 50 decimal precision.

    Expected JSON payload:
    {
        "observed": [[10, 20], [30, 40]],
        "alpha": 0.05,
        "williams_correction": true
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "observed" not in data:
            return Response({"error": "Missing required parameter: observed"}, status=status.HTTP_400_BAD_REQUEST)

        observed = np.array(data.get("observed"))
        _ = data.get("alpha", 0.05)  # Keep for potential future use
        # williams_correction is applied automatically by g_test when n < 200

        # Perform calculation (g_test doesn't accept alpha/williams_correction params)
        result = HighPrecisionCategorical(alpha=float(data.get("alpha", 0.05))).g_test(observed)

        logger.info(f"G-test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "method": "g_test"},
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in G-test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("binomial_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def binomial_test(request):
    """
    Perform binomial test with 50 decimal precision.

    Expected JSON payload:
    {
        "successes": 7,
        "n": 10,
        "p": 0.5,
        "alternative": "two-sided"
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        required = ["successes", "n"]
        for param in required:
            if param not in data:
                return Response({"error": f"Missing required parameter: {param}"}, status=status.HTTP_400_BAD_REQUEST)

        successes = data.get("successes")
        n = data.get("n")
        p = data.get("p", 0.5)
        alternative = data.get("alternative", "two-sided")

        # Perform calculation
        result = categorical_calculator.binomial_test(successes, n, p, alternative=alternative)

        logger.info(f"Binomial test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.BINOMIAL, "method": "binomial_test"},
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in binomial test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("multinomial_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def multinomial_test(request):
    """
    Perform multinomial test with 50 decimal precision.

    Expected JSON payload:
    {
        "observed": [10, 20, 30, 40],
        "expected_probs": [0.2, 0.3, 0.3, 0.2],
        "alpha": 0.05
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "observed" not in data:
            return Response({"error": "Missing required parameter: observed"}, status=status.HTTP_400_BAD_REQUEST)

        observed = np.array(data.get("observed"))
        expected_probs = data.get("expected_probs", None)
        alpha = data.get("alpha", 0.05)

        if expected_probs is not None:
            expected_probs = np.array(expected_probs)

        # Perform calculation
        result = categorical_calculator.multinomial_test(observed, expected_probs=expected_probs, alpha=alpha)

        logger.info(f"Multinomial test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "results": result.to_dict(),
                "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE,
                "method": "multinomial_test",
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in multinomial test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("effect_size")
@api_view(["POST"])
@permission_classes([AllowAny])
def categorical_effect_sizes(request):
    """
    Calculate effect sizes for categorical data with 50 decimal precision.

    Expected JSON payload:
    {
        "contingency_table": [[10, 20], [30, 40]],
        "effect_sizes": ["cramers_v", "phi", "odds_ratio", "risk_ratio"]
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_categorical_params(request.data)

        # Validate required parameters
        if "contingency_table" not in data:
            return Response(
                {"error": "Missing required parameter: contingency_table"}, status=status.HTTP_400_BAD_REQUEST
            )

        contingency_table = np.array(data.get("contingency_table"))
        requested_sizes = data.get("effect_sizes", ["cramers_v", "phi", "odds_ratio"])

        # Calculate all effect sizes
        result = categorical_calculator.calculate_effect_sizes(contingency_table, requested_sizes)

        logger.info(f"Effect sizes calculated for user {request.user.id}")

        # Convert Decimal values to strings for JSON serialization
        results_serialized = {k: str(v) for k, v in result.items()}

        return Response(
            {
                "success": True,
                "results": results_serialized,
                "precision": precision_of_an_answer.EFFECT_SIZES_OF_A_TABLE,
                "method": "effect_sizes",
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error calculating effect sizes: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
