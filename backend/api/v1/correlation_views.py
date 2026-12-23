"""
Correlation API Views
=====================
High-precision correlation analysis: Pearson's, Spearman's or Kendall's correlation, as the request names it.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
import logging

from core import precision_of_an_answer
from core.guardian.guardian_core import GuardianCore, GuardianInputError

from .guardian_first import ask as ask_guardian
from .guardian_first import stopped as stopped_by_guardian
from .serializers import CorrelationRequestSerializer
from .parameter_adapter import parameter_adapter
from .views import FAR_VALUE_ASSUMPTIONS, NORMALITY_ASSUMPTIONS, _json_safe, a_check_as_the_engine_reports_it, the_decision_of_the_engine

logger = logging.getLogger(__name__)



#: The name of each method of this route in Guardian's registry.
PROCEDURE_OF_A_METHOD = {"pearson": "pearson", "spearman": "spearman", "kendall": "kendall"}


def what_guardian_says_of_the_two_columns(method, x, y):
    """The answer of the route to two columns that Guardian refuses or stops, or None where the test runs.

    The route puts to Guardian what it reads and computes with: the procedure and the two columns.
    It hands over no identifiers and no declarations, because it reads none. A request that sends
    them gets the answer of its two columns.

    Guardian refuses the two columns (both take a single value, so nothing varies; or they hold
    values too large for double precision): status 400, with the sentence of the refusal.

    The decision stops (a variable takes a single value, as its values are counted or, for a rank
    correlation, as a rank test reads them): the answer every route gives to a stopped request,
    status 422, "error" with the sentence of the decision, "results" null and "guardian" with the
    decision. Nothing is computed in either case.
    """
    procedure = PROCEDURE_OF_A_METHOD.get(method)
    if procedure is None:
        return None
    # The engine's decision says whether the test runs. Guardian's report, which also draws the
    # diagnostic pictures of the data, is made only for a request that is stopped: the answer to it
    # carries the report. (Until 23 Dec 2026 the report was made for every request and thrown away
    # when the test ran: three pictures, and most of the time of an answer.)
    try:
        decision, _context, _note = GuardianCore().decide([list(x), list(y)], procedure, 0.05)
        if decision.can_proceed is True:
            return None
        asked = ask_guardian(procedure, [list(x), list(y)], {})
    except GuardianInputError as refusal:
        return {"error": str(refusal), "error_type": "GuardianInputError"}, status.HTTP_400_BAD_REQUEST
    if asked.runs:
        return None
    return stopped_by_guardian(asked, method=method)


class HighPrecisionCorrelationView(APIView):
    """
    High-precision correlation analysis.

    Supports:
    - Pearson, Spearman, Kendall's Tau correlations, as the request names one in "method"
    - 50 decimal precision

    The route does not choose among the three. It used to, on request ("auto_select"), from normality
    tests and an outlier rule applied to the two columns; such a request is refused now.

    The interval of a coefficient c ("confidence_interval_lower", "confidence_interval_upper") is
    computed on Fisher's scale, tanh(atanh(c) - z * se) to tanh(atanh(c) + z * se), where z is the
    normal quantile of the confidence level and n the number of pairs:
    - Pearson's r: se = sqrt(1 / (n - 3)), for n > 3
    - Spearman's rho: se = sqrt((1 + rho^2 / 2) / (n - 3)), for n > 3 (Bonett and Wright,
      Psychometrika 2000)
    - Kendall's tau: se = sqrt(0.437 / (n - 4)), for n > 4 (Fieller, Hartley and Pearson,
      Biometrika 1957)
    The two limits are null for fewer pairs and for a coefficient of 1 or -1. For a rank
    correlation c is the coefficient that the answer shows.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Perform the correlation analysis the request names
        """
        from core.hp_correlation_comprehensive import HighPrecisionCorrelation

        # Apply parameter adapter for flexibility
        adapted_data = parameter_adapter.adapt_parameters("correlation", request.data)

        serializer = CorrelationRequestSerializer(data=adapted_data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            validated_data = serializer.validated_data

            # Initialize services
            correlation = HighPrecisionCorrelation(precision=50)

            # Extract data
            x = validated_data["x"]
            y = validated_data["y"]
            method = validated_data["method"]
            confidence_level = validated_data.get("parameters", {}).get("confidence_level", 0.95)
            options = validated_data.get("options", {})

            response_data = {
                "method": method,
                "high_precision_result": {},  # Will store high-precision correlation results
                # Pearson's r and its p-value are computed with 50 digits; a rank correlation takes its
                # coefficient and its p-value from Guardian's router, in double precision.
                "metadata": {
                    "precision": 50 if method == "pearson" else precision_of_an_answer.RANK_CORRELATION,
                    "algorithm": "high_precision_decimal",
                    "version": "1.0.0",
                },
            }

            if options.get("auto_select"):
                return Response(
                    {"error": "This route does not choose a correlation method from the data. Name one in \"method\": "
                              "pearson, spearman or kendall."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Specific correlation method
            logger.info(f"Performing {method} correlation")

            # Guardian is asked before anything is computed, about the two columns this route reads:
            # the procedure and x and y, without identifiers or declarations, which the route does
            # not read. A refusal of the two columns is answered with status 400 and its sentence; a
            # decision that stops them, because a variable takes a single value, with status 422
            # and the sentence of the decision. Such requests were answered in three ways: status
            # 400 for Kendall's tau, status 500 for Pearson's and Spearman's correlation (from the
            # normality check of this route), and status 200 without a coefficient for values that
            # only a rank test reads as one.
            answered = what_guardian_says_of_the_two_columns(method, x, y)
            if answered is not None:
                body, code = answered
                return Response(body, status=code)

            if method in ("spearman", "kendall"):
                # A rank correlation ranks the values. Two different whole numbers that one double
                # holds (2**53 and 2**53 + 1) would be one value and one rank: the router refuses
                # them, and it is asked with each variable as it was sent, before the numbers of the
                # request became doubles.
                from core.guardian import router

                for sent in (adapted_data.get("x"), adapted_data.get("y")):
                    router._refuse_whole_numbers_read_as_one(sent)

            if method == "pearson":
                result = correlation.pearson_correlation(x, y, confidence_level)
            elif method == "spearman":
                result = correlation.spearman_correlation(x, y, confidence_level)
            elif method == "kendall":
                result = correlation.kendall_tau(x, y, confidence_level)
            else:
                return Response(
                    {"error": f"Unknown correlation method: {method}"}, status=status.HTTP_400_BAD_REQUEST
                )

            # Store result in high_precision_result
            response_data["high_precision_result"] = self._serialize_correlation_result(result)
            response_data["primary_result"] = self._serialize_correlation_result(result)

            # Generate interpretation
            response_data["interpretation"] = result.interpretation

            # The checks of the registry for the method that was computed, as the engine's decision
            # reports them: for Pearson's correlation the normality of the two variables, the
            # linearity of their relation and a value that lies far from the others; for the two
            # rank correlations a monotonic relation, for which Guardian has no diagnostic. (Until
            # v1.3.0 this route ran Shapiro-Wilk on each variable for every method and called a
            # value an outlier beyond 1.5 interquartile ranges, under "x_normality",
            # "y_normality", "x_outliers" and "y_outliers": a rule of its own.)
            if options.get("check_assumptions", True):
                logger.info("Checking correlation assumptions")
                procedure = PROCEDURE_OF_A_METHOD.get(method)
                assumptions = {}
                if procedure is not None:
                    columns = [list(x), list(y)]
                    decided = the_decision_of_the_engine(procedure, columns, 0.05)
                    for name, names in (("normality", NORMALITY_ASSUMPTIONS), ("linearity", ("linearity",)),
                                        ("outliers", FAR_VALUE_ASSUMPTIONS), ("monotonic_relationship", ("monotonic_relationship",))):
                        reported = a_check_as_the_engine_reports_it(procedure, columns, 0.05, names, decision=decided)
                        if reported is not None:
                            assumptions[name] = reported
                response_data["assumptions"] = _json_safe(assumptions)

            # Log successful calculation
            logger.info(f"Successfully calculated {method} correlation")

            return Response(response_data, status=status.HTTP_200_OK)

        except GuardianInputError as refusal:
            # The router read the two variables for a rank correlation and refused them, in its own
            # sentence: two different whole numbers that one double holds, a variable of one value,
            # fewer than 3 rows. That is the caller's to correct, and no failure of the server.
            return Response({"error": str(refusal), "error_type": "GuardianInputError"},
                            status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Error: {str(e)}")
            return Response(
                {"error": "Calculation error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _serialize_correlation_result(self, result):
        """Convert CorrelationResult to JSON-serializable dict"""
        if result is None:
            return None

        # Two opposite mistakes were live here at once:
        #   * str(None) emits the STRING "None" into the JSON, which the UI parses into
        #     garbage or prints verbatim where a number belongs;
        #   * `if result.r_squared else None` is a TRUTHINESS test, and Decimal("0") is
        #     falsy -- so a genuine r_squared of exactly 0 (two perfectly uncorrelated
        #     variables) was serialized as null, i.e. "we could not compute it".
        # Both are answered by testing for None explicitly.
        def _s(value):
            return None if value is None else str(value)

        return {
            "correlation_coefficient": _s(result.correlation_coefficient),
            "p_value": _s(result.p_value),
            "confidence_interval_lower": _s(result.confidence_interval_lower),
            "confidence_interval_upper": _s(result.confidence_interval_upper),
            "test_statistic": _s(result.test_statistic),
            "df": result.df,
            "sample_size": result.sample_size,
            "correlation_type": result.correlation_type,
            "r_squared": _s(result.r_squared),
            "standard_error": _s(result.standard_error),
            "interpretation": result.interpretation,
            # for a rank correlation: how its p-value was computed, in the engine's words
            "p_value_method": result.p_value_method,
            "tied_values": result.tied_values,
        }
