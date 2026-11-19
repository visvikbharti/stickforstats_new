"""
Correlation and Test Selection API Views
========================================
High-precision correlation analysis and automatic test selection endpoints.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
import numpy as np
import logging

from core.assumption_checker import AssumptionChecker
from .serializers import CorrelationRequestSerializer
from .parameter_adapter import parameter_adapter

logger = logging.getLogger(__name__)


class HighPrecisionCorrelationView(APIView):
    """
    High-precision correlation analysis with automatic test selection.

    Supports:
    - Pearson, Spearman, Kendall's Tau correlations
    - Automatic test selection based on data distribution
    - Comprehensive user guidance
    - 50 decimal precision
    """

    permission_classes = [AllowAny]

    def post(self, request):
        """
        Perform correlation analysis with automatic test selection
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
            method = validated_data.get("method", "auto")
            confidence_level = validated_data.get("parameters", {}).get("confidence_level", 0.95)
            options = validated_data.get("options", {})

            response_data = {
                "method": method,
                "high_precision_result": {},  # Will store high-precision correlation results
                "metadata": {"precision": 50, "algorithm": "high_precision_decimal", "version": "1.0.0"},
            }

            # Auto correlation with all methods
            if method == "auto" or options.get("auto_select", False):
                logger.info("Performing automatic correlation test selection")

                # Get automatic test selection
                result = correlation.auto_correlation(x, y, confidence_level)

                # Store primary result in high_precision_result
                response_data["high_precision_result"] = self._serialize_correlation_result(result["primary_result"])

                response_data.update(
                    {
                        "recommendation": result["recommendation"],
                        "primary_result": self._serialize_correlation_result(result["primary_result"]),
                        "all_results": {
                            k: self._serialize_correlation_result(v) if v else None
                            for k, v in result["all_results"].items()
                        },
                        "comparison": result["comparison"],
                        "interpretation_guide": result["interpretation_guide"],
                        "visualization_data": result["visualization_data"],
                    }
                )

            else:
                # Specific correlation method
                logger.info(f"Performing {method} correlation")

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
        }
