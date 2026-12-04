"""
Correlation API Views
=====================
High-precision correlation analysis: Pearson's, Spearman's or Kendall's correlation, as the request names it.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
import numpy as np
import logging

from core.assumption_checker import AssumptionChecker
from core.guardian.guardian_core import GuardianInputError
from .serializers import CorrelationRequestSerializer
from .parameter_adapter import parameter_adapter

logger = logging.getLogger(__name__)


class HighPrecisionCorrelationView(APIView):
    """
    High-precision correlation analysis.

    Supports:
    - Pearson, Spearman, Kendall's Tau correlations, as the request names one in "method"
    - 50 decimal precision

    The route does not choose among the three. It used to, on request ("auto_select"), from normality
    tests and an outlier rule applied to the two columns; such a request is refused now.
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
            assumption_checker = AssumptionChecker()

            # Extract data
            x = validated_data["x"]
            y = validated_data["y"]
            method = validated_data["method"]
            confidence_level = validated_data.get("parameters", {}).get("confidence_level", 0.95)
            options = validated_data.get("options", {})

            response_data = {
                "method": method,
                "high_precision_result": {},  # Will store high-precision correlation results
                "metadata": {"precision": 50, "algorithm": "high_precision_decimal", "version": "1.0.0"},
            }

            if options.get("auto_select"):
                return Response(
                    {"error": "This route does not choose a correlation method from the data. Name one in \"method\": "
                              "pearson, spearman or kendall."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Specific correlation method
            logger.info(f"Performing {method} correlation")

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

            # Check assumptions
            if options.get("check_assumptions", True):
                logger.info("Checking correlation assumptions")
                assumptions = {
                    "x_normality": assumption_checker.check_normality(np.array(x)).to_dict(),
                    "y_normality": assumption_checker.check_normality(np.array(y)).to_dict(),
                    "x_outliers": assumption_checker.check_outliers(np.array(x)).to_dict(),
                    "y_outliers": assumption_checker.check_outliers(np.array(y)).to_dict(),
                }
                response_data["assumptions"] = assumptions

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
