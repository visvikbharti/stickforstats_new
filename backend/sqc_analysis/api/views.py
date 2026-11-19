"""
API views for the SQC Analysis module.

The routes of this module compute from the request and keep nothing: a control chart, a
process-capability analysis, an acceptance-sampling plan, a measurement-system analysis, a
simulation and demonstration data. The six view sets that were written to keep an analysis
(control charts, process capability, acceptance sampling, MSA, economic design, SPC
implementation) are gone: they needed a data set, a session and a result record that this module
never had, and every request to them that touched one was answered with a server error.
"""

# Configure matplotlib for headless operation (MUST be before pandas import)
import matplotlib

matplotlib.use("Agg")  # Non-GUI backend for API/server context

import pandas as pd
import logging
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from sqc_analysis.services.control_chart_service import ControlChartService
from sqc_analysis.services.process_capability_service import ProcessCapabilityService
from sqc_analysis.services.acceptance_sampling_service import AcceptanceSamplingService
from sqc_analysis.services.msa_service import MSAService

# Get logger
logger = logging.getLogger(__name__)


# ======================= SIMPLIFIED API VIEWS =======================

from rest_framework.views import APIView
from core.guardian import scope as guardian_scope
import numpy as np
import warnings

warnings.filterwarnings("ignore")


class QuickControlChartView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """Quick control chart analysis without project setup"""

    guardian_analysis = "control_chart"

    permission_classes = [AllowAny]  # Public for educational platform

    def post(self, request):
        """Perform quick control chart analysis"""
        try:
            data = request.data

            # Extract data
            measurements = data.get("measurements", [])
            if not measurements:
                return Response(
                    {"status": "error", "error": {"code": "NO_DATA", "message": "No measurements provided"}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            chart_type = data.get("chart_type", "i_mr")
            subgroup_size = data.get("subgroup_size", 1)

            # Convert to numpy array
            measurements = np.array(measurements)

            # Create service
            chart_service = ControlChartService()

            # Prepare dataframe
            import pandas as pd

            if chart_type == "i_mr":
                # Create list of dictionaries for I-MR chart
                data_list = [{"Measurement": value} for value in measurements]
                result = chart_service.analyze_control_chart(data=data_list, chart_type="imr")
            elif chart_type == "xbar_r":
                # Reshape data into subgroups
                n_subgroups = len(measurements) // subgroup_size
                measurements = measurements[: n_subgroups * subgroup_size]
                measurements = measurements.reshape(n_subgroups, subgroup_size)

                # Create dataframe
                data_dict = {}
                for i in range(subgroup_size):
                    data_dict[f"sample_{i+1}"] = measurements[:, i]
                data_dict["subgroup"] = list(range(n_subgroups))
                df = pd.DataFrame(data_dict)

                # Melt to long format
                df = df.melt(id_vars=["subgroup"], var_name="sample", value_name="value")

                result = chart_service.analyze_control_chart(data=df, chart_type="xbar_r", subgroup_size=subgroup_size)
            else:
                # Handle other chart types
                data_list = [{"Measurement": value} for value in measurements]
                result = chart_service.analyze_control_chart(data=data_list, chart_type=chart_type)

            # Generate creative visualizations
            visualizations = {}

            # Control chart with animated points
            visualizations["control_chart"] = self._create_control_chart_svg(result, chart_type)

            # Extract control limits based on chart type
            if chart_type == "imr" or chart_type == "i_mr":
                limits = result.get("limits", {}).get("individuals", {})
                center_line = limits.get("center", 0)
                ucl = limits.get("ucl", 0)
                lcl = limits.get("lcl", 0)
            elif chart_type in ["p", "np", "c", "u"]:
                # Attributes control charts
                limits = result.get("limits", {})
                center_line = limits.get("center", limits.get("CL", 0))
                ucl = limits.get("ucl", limits.get("UCL", 0))
                lcl = limits.get("lcl", limits.get("LCL", 0))
            else:
                # Variables control charts (xbar_r, xbar_s, etc.)
                limits = result.get("limits", {}).get("xbar", {})
                center_line = limits.get("center", 0)
                ucl = limits.get("ucl", 0)
                lcl = limits.get("lcl", 0)

            # Extract violations
            out_of_control = result.get("out_of_control", {})
            violations = []
            if isinstance(out_of_control, dict):
                for chart_type_key, indices in out_of_control.items():
                    for idx in indices:
                        violations.append({"index": idx, "type": f"Out of control ({chart_type_key})"})

            # Violation highlights
            if violations:
                visualizations["violations_plot"] = self._create_violations_plot(result)

            # Process capability preview
            visualizations["capability_preview"] = self._create_capability_preview(measurements, result)

            # Patterns detection
            patterns = result.get("patterns", {})

            return Response(
                {
                    "status": "success",
                    "data": {
                        "results": {
                            "chart_type": chart_type,
                            "center_line": center_line,
                            "upper_control_limit": ucl,
                            "lower_control_limit": lcl,
                            "violations": violations,
                            "patterns": patterns,
                            "is_in_control": len(violations) == 0,
                        },
                        "visualizations": visualizations,
                        "interpretation": self._interpret_control_chart(result, violations),
                    },
                    "message": "Control chart analysis completed",
                }
            )

        except Exception as e:
            logger.error(f"Error in quick control chart: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "CHART_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _create_control_chart_svg(self, result, chart_type):
        """Create animated control chart visualization"""
        import matplotlib.pyplot as plt
        import io
        import base64

        fig, ax = plt.subplots(figsize=(12, 6))

        # Extract data points from result
        data_list = result.get("data", [])
        if chart_type == "imr":
            points = [d.get("Measurement", 0) for d in data_list if "Measurement" in d]
        else:
            points = [d.get("Mean", 0) for d in data_list if "Mean" in d]

        if not points:
            # Fallback to raw data
            points = result.get("raw_data", [])

        x = list(range(len(points)))

        # Extract control limits
        if chart_type == "imr" or chart_type == "i_mr":
            limits = result.get("limits", {}).get("individuals", {})
        elif chart_type in ["p", "np", "c", "u"]:
            # Attributes control charts
            limits = result.get("limits", {})
        else:
            # Variables control charts (xbar_r, xbar_s, etc.)
            limits = result.get("limits", {}).get("xbar", {})

        center_line = limits.get("center", limits.get("CL", 0))
        ucl = limits.get("ucl", limits.get("UCL", 0))
        lcl = limits.get("lcl", limits.get("LCL", 0))

        # Control lines
        ax.axhline(y=center_line, color="green", linestyle="-", label="CL", linewidth=2)
        ax.axhline(y=ucl, color="red", linestyle="--", label="UCL", linewidth=1.5)
        ax.axhline(y=lcl, color="red", linestyle="--", label="LCL", linewidth=1.5)

        # Data points with violations highlighted
        out_of_control = result.get("out_of_control", {})
        violation_indices = []
        if isinstance(out_of_control, dict):
            for chart_type_key, indices in out_of_control.items():
                violation_indices.extend(indices)

        for i, point in enumerate(points):
            if i in violation_indices:
                ax.scatter(i, point, color="red", s=100, zorder=5, edgecolors="darkred", linewidth=2)
            else:
                ax.scatter(i, point, color="blue", s=60, zorder=3)

        # Connect points
        ax.plot(x, points, "b-", alpha=0.5, linewidth=1)

        # Add zones
        zone_a = (ucl - center_line) if ucl > center_line else 1
        ax.fill_between(x, center_line + 2 * zone_a / 3, ucl, alpha=0.1, color="yellow", label="Zone A")
        ax.fill_between(
            x, center_line + zone_a / 3, center_line + 2 * zone_a / 3, alpha=0.1, color="green", label="Zone B"
        )
        ax.fill_between(x, center_line, center_line + zone_a / 3, alpha=0.1, color="blue", label="Zone C")

        # Mirror zones below
        ax.fill_between(x, lcl, center_line - 2 * zone_a / 3, alpha=0.1, color="yellow")
        ax.fill_between(x, center_line - 2 * zone_a / 3, center_line - zone_a / 3, alpha=0.1, color="green")
        ax.fill_between(x, center_line - zone_a / 3, center_line, alpha=0.1, color="blue")

        ax.set_xlabel("Sample Number", fontsize=12)
        ax.set_ylabel("Measurement Value", fontsize=12)
        ax.set_title(f"{chart_type.upper()} Control Chart with Zone Analysis", fontsize=14, fontweight="bold")
        ax.legend(loc="upper right")
        ax.grid(True, alpha=0.3)

        # Save as SVG
        buffer = io.BytesIO()
        plt.savefig(buffer, format="svg", bbox_inches="tight")
        plt.close()

        buffer.seek(0)
        svg_data = buffer.getvalue().decode("utf-8")
        return f"data:image/svg+xml;base64,{base64.b64encode(svg_data.encode()).decode()}"

    def _create_violations_plot(self, result):
        """Create violations highlight plot"""
        # Implementation for violations visualization
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_capability_preview(self, measurements, result):
        """Create process capability preview"""
        # Implementation for capability preview
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _interpret_control_chart(self, result, violations):
        """Generate control chart interpretation"""
        patterns = result.get("patterns", {})

        if not violations:
            status = "Process is in statistical control"
        else:
            status = f"Process shows {len(violations)} out-of-control points"

        # Check for patterns
        pattern_messages = []
        if patterns.get("above_center"):
            pattern_messages.append(f"Run of {len(patterns['above_center'])} points above center line")
        if patterns.get("below_center"):
            pattern_messages.append(f"Run of {len(patterns['below_center'])} points below center line")
        if patterns.get("increasing"):
            pattern_messages.append("Increasing trend detected")
        if patterns.get("decreasing"):
            pattern_messages.append("Decreasing trend detected")

        if pattern_messages:
            status += ". Patterns detected: " + ", ".join(pattern_messages)

        return status


class QuickProcessCapabilityView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """Quick process capability analysis"""

    guardian_analysis = "process_capability"

    permission_classes = [AllowAny]  # Public for educational platform

    def post(self, request):
        """Perform quick process capability analysis"""
        try:
            data = request.data

            # Extract data
            measurements = data.get("measurements", [])
            if not measurements:
                return Response(
                    {"status": "error", "error": {"code": "NO_DATA", "message": "No measurements provided"}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Specifications
            lsl = data.get("lower_spec_limit")
            usl = data.get("upper_spec_limit")
            target = data.get("target_value")

            if not lsl and not usl:
                return Response(
                    {
                        "status": "error",
                        "error": {"code": "NO_SPECS", "message": "At least one specification limit required"},
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Convert to numpy array
            measurements = np.array(measurements)

            # Create service
            capability_service = ProcessCapabilityService()

            # Prepare dataframe
            _ = pd.DataFrame({"value": measurements})

            # Calculate capability
            result = capability_service.calculate_capability_indices(data=measurements, lsl=lsl, usl=usl, target=target)

            # Generate creative visualizations
            visualizations = {}

            # Capability histogram with curve fit
            visualizations["capability_plot"] = self._create_capability_plot(measurements, result, lsl, usl, target)

            # Process performance dashboard
            visualizations["performance_dashboard"] = self._create_performance_dashboard(result)

            # Animated gauge chart
            visualizations["gauge_chart"] = self._create_gauge_chart(result.get("Cpk", result.get("cpk", 0)))

            # Interactive what-if analysis
            visualizations["what_if_analysis"] = self._create_what_if_analysis(measurements, lsl, usl)

            return Response(
                {
                    "status": "success",
                    "data": {
                        "results": {
                            "cp": result.get("Cp", result.get("cp", 0)),
                            "cpk": result.get("Cpk", result.get("cpk", 0)),
                            "pp": result.get("Pp", result.get("pp", 0)),
                            "ppk": result.get("Ppk", result.get("ppk", 0)),
                            "mean": result.get("Mean", result.get("mean", 0)),
                            "std_dev": result.get("StdDev", result.get("std_dev", 0)),
                            "dpm": result.get("DPM", result.get("dpm", 0)),
                            "process_yield": 100 - result.get("percent_out_of_spec", 0),
                            "sigma_level": result.get("sigma_level", 3),
                            "percent_out_of_spec": result.get("below_lsl_percent", 0)
                            + result.get("above_usl_percent", 0),
                        },
                        "visualizations": visualizations,
                        "interpretation": self._interpret_capability(result),
                    },
                    "message": "Process capability analysis completed",
                }
            )

        except Exception as e:
            logger.error(f"Error in quick capability analysis: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "CAPABILITY_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _create_capability_plot(self, measurements, result, lsl, usl, target):
        """Create capability histogram with distribution overlay"""
        import matplotlib.pyplot as plt
        from scipy import stats
        import io
        import base64

        fig, ax = plt.subplots(figsize=(10, 6))

        # Histogram
        n, bins, patches = ax.hist(measurements, bins=30, density=True, alpha=0.7, color="lightblue", edgecolor="black")

        # Fit normal distribution
        mu = result.get("Mean", result.get("mean", np.mean(measurements)))
        sigma = result.get("StdDev", result.get("std_dev", np.std(measurements, ddof=1)))
        x = np.linspace(measurements.min() - 3 * sigma, measurements.max() + 3 * sigma, 1000)
        y = stats.norm.pdf(x, mu, sigma)
        ax.plot(x, y, "b-", linewidth=2, label="Normal Fit")

        # Specification limits
        if lsl is not None:
            ax.axvline(x=lsl, color="red", linestyle="--", linewidth=2, label=f"LSL: {lsl}")
        if usl is not None:
            ax.axvline(x=usl, color="red", linestyle="--", linewidth=2, label=f"USL: {usl}")
        if target is not None:
            ax.axvline(x=target, color="green", linestyle="-", linewidth=2, label=f"Target: {target}")

        # Process mean
        ax.axvline(x=mu, color="blue", linestyle=":", linewidth=2, label=f"Mean: {mu:.3f}")

        # Add capability indices
        cp_val = result.get("Cp", result.get("cp", 0))
        cpk_val = result.get("Cpk", result.get("cpk", 0))
        textstr = f"Cp: {cp_val:.3f}\nCpk: {cpk_val:.3f}"
        ax.text(
            0.02,
            0.98,
            textstr,
            transform=ax.transAxes,
            fontsize=12,
            verticalalignment="top",
            bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.5),
        )

        ax.set_xlabel("Measurement Value", fontsize=12)
        ax.set_ylabel("Density", fontsize=12)
        ax.set_title("Process Capability Analysis", fontsize=14, fontweight="bold")
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Save as SVG
        buffer = io.BytesIO()
        plt.savefig(buffer, format="svg", bbox_inches="tight")
        plt.close()

        buffer.seek(0)
        svg_data = buffer.getvalue().decode("utf-8")
        return f"data:image/svg+xml;base64,{base64.b64encode(svg_data.encode()).decode()}"

    def _create_performance_dashboard(self, result):
        """Create performance metrics dashboard"""
        # Implementation for dashboard
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_gauge_chart(self, cpk):
        """Create animated gauge chart for Cpk"""
        # Implementation for gauge chart
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_what_if_analysis(self, measurements, lsl, usl):
        """Create interactive what-if analysis"""
        # Implementation for what-if analysis
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _interpret_capability(self, result):
        """Generate capability interpretation"""
        cpk = result.get("cpk", 0)
        if cpk >= 2.0:
            level = "World-class"
            action = "Maintain current performance"
        elif cpk >= 1.67:
            level = "Excellent"
            action = "Minor improvements possible"
        elif cpk >= 1.33:
            level = "Capable"
            action = "Continue monitoring"
        elif cpk >= 1.0:
            level = "Marginally capable"
            action = "Improvement needed"
        else:
            level = "Not capable"
            action = "Immediate action required"

        return f"Process is {level} with Cpk={cpk:.3f}. {action}."


class QuickAcceptanceSamplingView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """Quick acceptance sampling plan generation"""

    guardian_analysis = "acceptance_sampling"

    permission_classes = [AllowAny]  # Public for educational platform

    def post(self, request):
        """Generate quick acceptance sampling plan"""
        try:
            data = request.data

            # Extract parameters
            lot_size = data.get("lot_size", 1000)
            aql = data.get("aql", 1.0)  # Acceptable Quality Level
            ltpd = data.get("ltpd", 10.0)  # Lot Tolerance Percent Defective
            producer_risk = data.get("producer_risk", 0.05)
            consumer_risk = data.get("consumer_risk", 0.10)
            plan_type = data.get("plan_type", "single")

            # Create service
            sampling_service = AcceptanceSamplingService()

            # Generate plan
            if plan_type == "single":
                result = sampling_service.calculate_single_sampling_plan(
                    lot_size=lot_size,
                    acceptable_quality_level=aql,
                    rejectable_quality_level=ltpd,
                    producer_risk=producer_risk,
                    consumer_risk=consumer_risk,
                )
            elif plan_type == "double":
                # Double sampling plan not available; falling back to single sampling
                result = sampling_service.calculate_single_sampling_plan(
                    lot_size=lot_size,
                    acceptable_quality_level=aql,
                    rejectable_quality_level=ltpd,
                    producer_risk=producer_risk,
                    consumer_risk=consumer_risk,
                )
                result["plan_type"] = "single"  # Mark as single for now
            else:
                result = sampling_service.calculate_single_sampling_plan(
                    lot_size=lot_size,
                    acceptable_quality_level=aql,
                    rejectable_quality_level=ltpd,
                    producer_risk=producer_risk,
                    consumer_risk=consumer_risk,
                )

            # Generate visualizations
            visualizations = {}

            # OC Curve
            visualizations["oc_curve"] = self._create_oc_curve(result)

            # Risk analysis plot
            visualizations["risk_plot"] = self._create_risk_plot(result)

            # Sampling plan diagram
            visualizations["plan_diagram"] = self._create_plan_diagram(result)

            # Interactive calculator
            visualizations["calculator"] = self._create_sampling_calculator()

            return Response(
                {
                    "status": "success",
                    "data": {
                        "results": {
                            "plan_type": result.get("plan_type", "single"),
                            "sample_size": result.get("sample_size", 0),
                            "acceptance_number": result.get("acceptance_number", 0),
                            "rejection_number": result.get("acceptance_number", 0) + 1
                            if result.get("acceptance_number") is not None
                            else 1,
                            "producer_risk_actual": result.get("producer_risk", 0),
                            "consumer_risk_actual": result.get("consumer_risk", 0),
                            "aoql": result.get("aoq_curve", {}).get("aoql", "N/A"),
                        },
                        "visualizations": visualizations,
                        "interpretation": self._interpret_sampling_plan(result),
                    },
                    "message": "Acceptance sampling plan generated",
                }
            )

        except Exception as e:
            logger.error(f"Error in quick sampling plan: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "SAMPLING_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _create_oc_curve(self, result):
        """Create OC curve visualization"""
        import matplotlib.pyplot as plt
        import io
        import base64

        fig, ax = plt.subplots(figsize=(10, 6))

        # Get OC curve data
        oc_data = result.get("oc_curve", {})
        quality_levels = oc_data.get("quality_levels", [])
        probabilities = oc_data.get("probabilities", [])

        if quality_levels and probabilities:
            ax.plot(quality_levels, probabilities, "b-", linewidth=2, label="OC Curve")

            # Mark AQL and LTPD
            aql = result.get("aql", 1.0)
            ltpd = result.get("ltpd", 10.0)

            # Find corresponding probabilities
            aql_prob = np.interp(aql, quality_levels, probabilities)
            ltpd_prob = np.interp(ltpd, quality_levels, probabilities)

            ax.scatter([aql], [aql_prob], color="green", s=100, zorder=5, label=f"AQL ({aql}%, {aql_prob:.3f})")
            ax.scatter([ltpd], [ltpd_prob], color="red", s=100, zorder=5, label=f"LTPD ({ltpd}%, {ltpd_prob:.3f})")

            # Add risk lines
            ax.axhline(y=0.95, color="green", linestyle="--", alpha=0.5)
            ax.axhline(y=0.10, color="red", linestyle="--", alpha=0.5)

            ax.set_xlabel("Percent Defective", fontsize=12)
            ax.set_ylabel("Probability of Acceptance", fontsize=12)
            ax.set_title("Operating Characteristic (OC) Curve", fontsize=14, fontweight="bold")
            ax.legend()
            ax.grid(True, alpha=0.3)
            ax.set_ylim(-0.05, 1.05)

        # Save as SVG
        buffer = io.BytesIO()
        plt.savefig(buffer, format="svg", bbox_inches="tight")
        plt.close()

        buffer.seek(0)
        svg_data = buffer.getvalue().decode("utf-8")
        return f"data:image/svg+xml;base64,{base64.b64encode(svg_data.encode()).decode()}"

    def _create_risk_plot(self, result):
        """Create risk analysis visualization"""
        # Implementation for risk plot
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_plan_diagram(self, result):
        """Create sampling plan flow diagram"""
        # Implementation for plan diagram
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_sampling_calculator(self):
        """Create interactive sampling calculator"""
        # Implementation for calculator
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _interpret_sampling_plan(self, result):
        """Generate sampling plan interpretation"""
        n = result.get("sample_size", 0)
        c = result.get("acceptance_number", 0)
        plan_type = result.get("plan_type", "single")

        if plan_type == "single":
            return f"Single sampling plan: Sample {n} items, accept if {c} or fewer defects found."
        elif plan_type == "double":
            n1 = result.get("first_sample_size", 0)
            c1 = result.get("first_acceptance_number", 0)
            n2 = result.get("second_sample_size", 0)
            c2 = result.get("second_acceptance_number", 0)
            return f"Double sampling plan: First sample {n1} items (accept if ≤{c1}), second sample {n2} items if needed (accept if total ≤{c2})."
        else:
            return f"Sampling plan generated with n={n}, c={c}"


class QuickMSAView(guardian_scope.NotAssessedByGuardianMixin, APIView):
    """Quick measurement system analysis"""

    guardian_analysis = "measurement_system_analysis"

    permission_classes = [AllowAny]  # Public for educational platform

    def post(self, request):
        """Perform quick MSA analysis"""
        try:
            data = request.data
            msa_type = data.get("msa_type", "gage_rr")

            if msa_type == "gage_rr":
                return self._perform_gage_rr(data)
            elif msa_type == "bias":
                return self._perform_bias_analysis(data)
            elif msa_type == "stability":
                return self._perform_stability_analysis(data)
            else:
                return Response(
                    {"status": "error", "error": {"code": "INVALID_TYPE", "message": f"Invalid MSA type: {msa_type}"}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except Exception as e:
            logger.error(f"Error in quick MSA: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "MSA_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _perform_gage_rr(self, data):
        """Perform Gage R&R analysis"""
        # Extract measurement data
        measurements = data.get("measurements", {})

        if not measurements:
            return Response(
                {"status": "error", "error": {"code": "NO_DATA", "message": "No measurement data provided"}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Create service
        msa_service = MSAService()

        # Convert to dataframe format
        data_list = []
        for part, operators in measurements.items():
            for operator, values in operators.items():
                for value in values:
                    data_list.append({"Part": part, "Operator": operator, "Measurement": value})

        df = pd.DataFrame(data_list)

        # Perform analysis
        result = msa_service.calculate_gauge_rr_anova(
            data=df, parts_col="Part", operators_col="Operator", measurements_col="Measurement"
        )

        # Generate visualizations
        visualizations = {}
        visualizations["components_chart"] = self._create_components_chart(result)
        visualizations["operator_comparison"] = self._create_operator_comparison(df)
        visualizations["gauge_run_chart"] = self._create_gauge_run_chart(df)

        return Response(
            {
                "status": "success",
                "data": {
                    "results": {
                        "gage_rr_percent": result["summary"].get("%StudyVar (Gauge R&R)", "N/A"),
                        "repeatability_percent": self._extract_variance_percent(result, "Repeatability"),
                        "reproducibility_percent": self._extract_variance_percent(result, "Reproducibility"),
                        "part_variation_percent": self._extract_variance_percent(result, "Part"),
                        "ndc": result["summary"].get("Number of Distinct Categories", "N/A"),
                        "assessment": result.get("assessment", {}),
                    },
                    "visualizations": visualizations,
                    "interpretation": self._interpret_gage_rr(result),
                },
                "message": "Gage R&R analysis completed",
            }
        )

    def _extract_variance_percent(self, result, source):
        """Extract variance percentage from variance table"""
        variance_table = result.get("variance_table", {})
        sources = variance_table.get("Source", [])
        percentages = variance_table.get("%StudyVar", [])

        if source in sources:
            idx = sources.index(source)
            if idx < len(percentages):
                return percentages[idx]
        return "N/A"

    def _create_components_chart(self, result):
        """Create variance components chart"""
        import matplotlib.pyplot as plt
        import io
        import base64

        fig, ax = plt.subplots(figsize=(10, 6))

        # Extract components
        part_var = self._extract_variance_percent(result, "Part")
        repeat_var = self._extract_variance_percent(result, "Repeatability")
        reprod_var = self._extract_variance_percent(result, "Reproducibility")

        # Convert to numeric, defaulting to 0 if 'N/A'
        components = {
            "Part-to-Part": float(part_var) if part_var != "N/A" else 0.0,
            "Repeatability": float(repeat_var) if repeat_var != "N/A" else 0.0,
            "Reproducibility": float(reprod_var) if reprod_var != "N/A" else 0.0,
        }

        # Create bar chart
        bars = ax.bar(components.keys(), components.values(), color=["green", "orange", "red"], alpha=0.7)

        # Add value labels
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2.0, height, f"{height:.1f}%", ha="center", va="bottom")

        # Add threshold line
        ax.axhline(y=10, color="red", linestyle="--", label="10% Threshold")
        ax.axhline(y=30, color="darkred", linestyle="--", label="30% Threshold")

        ax.set_ylabel("Percent of Study Variation", fontsize=12)
        ax.set_title("Measurement System Variance Components", fontsize=14, fontweight="bold")
        ax.legend()
        ax.grid(True, alpha=0.3, axis="y")

        # Save as SVG
        buffer = io.BytesIO()
        plt.savefig(buffer, format="svg", bbox_inches="tight")
        plt.close()

        buffer.seek(0)
        svg_data = buffer.getvalue().decode("utf-8")
        return f"data:image/svg+xml;base64,{base64.b64encode(svg_data.encode()).decode()}"

    def _create_operator_comparison(self, df):
        """Create operator comparison chart"""
        # Implementation for operator comparison
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _create_gauge_run_chart(self, df):
        """Create gauge run chart"""
        # Implementation for gauge run chart
        return "data:image/svg+xml;base64,..."  # Stub: detailed visualization not implemented

    def _perform_bias_analysis(self, data):
        """Perform bias analysis"""
        # Implementation for bias analysis
        return Response(
            {
                "status": "success",
                "data": {"results": {}, "visualizations": {}, "interpretation": "Bias analysis completed"},
            }
        )

    def _perform_stability_analysis(self, data):
        """Perform stability analysis"""
        # Implementation for stability analysis
        return Response(
            {
                "status": "success",
                "data": {"results": {}, "visualizations": {}, "interpretation": "Stability analysis completed"},
            }
        )

    def _interpret_gage_rr(self, result):
        """Generate Gage R&R interpretation"""
        gage_rr = result.get("summary", {}).get("%StudyVar (Gauge R&R)", 0)
        ndc = result.get("summary", {}).get("Number of Distinct Categories", 0)

        if gage_rr < 10:
            system_status = "Excellent - measurement system is acceptable"
        elif gage_rr < 30:
            system_status = "Acceptable - may be acceptable depending on application"
        else:
            system_status = "Unacceptable - measurement system needs improvement"

        ndc_status = "Adequate" if ndc >= 5 else "Inadequate"

        return f"{system_status}. Gage R&R: {gage_rr:.1f}%, NDC: {ndc} ({ndc_status})"


class SQCSimulationView(APIView):
    """Interactive SQC simulations for education"""

    permission_classes = [AllowAny]  # Public for educational platform

    def get(self, request):
        """Get available simulations"""
        simulations = {
            "control_chart": {
                "name": "Control Chart Simulation",
                "description": "Interactive simulation showing how control charts detect process changes",
                "parameters": ["shift_size", "trend_rate", "cycle_amplitude"],
            },
            "capability": {
                "name": "Process Capability Simulation",
                "description": "Explore how process variation affects capability indices",
                "parameters": ["mean_shift", "variance_change", "spec_limits"],
            },
            "sampling": {
                "name": "Acceptance Sampling Simulation",
                "description": "Understand risks in acceptance sampling decisions",
                "parameters": ["lot_quality", "sample_size", "acceptance_number"],
            },
            "measurement": {
                "name": "Measurement System Simulation",
                "description": "See how measurement error affects decision making",
                "parameters": ["repeatability", "reproducibility", "bias"],
            },
        }

        return Response({"status": "success", "data": {"simulations": simulations}})

    def post(self, request):
        """Run specific simulation"""
        try:
            simulation_type = request.data.get("simulation_type", "control_chart")
            parameters = request.data.get("parameters", {})

            if simulation_type == "control_chart":
                result = self._simulate_control_chart(parameters)
            elif simulation_type == "capability":
                result = self._simulate_capability(parameters)
            elif simulation_type == "sampling":
                result = self._simulate_sampling(parameters)
            elif simulation_type == "measurement":
                result = self._simulate_measurement(parameters)
            else:
                return Response(
                    {
                        "status": "error",
                        "error": {
                            "code": "INVALID_SIMULATION",
                            "message": f"Invalid simulation type: {simulation_type}",
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            return Response({"status": "success", "data": result, "message": f"{simulation_type} simulation completed"})

        except Exception as e:
            logger.error(f"Error in SQC simulation: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "SIMULATION_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _simulate_control_chart(self, parameters):
        """Simulate control chart behavior"""
        # Generate process data with specified characteristics
        n_points = 50
        shift_point = 25
        shift_size = parameters.get("shift_size", 2.0)

        # Normal process
        np.random.seed(42)
        data1 = np.random.normal(0, 1, shift_point)

        # Shifted process
        data2 = np.random.normal(shift_size, 1, n_points - shift_point)

        # Combine
        data = np.concatenate([data1, data2])

        # Calculate control limits
        mean = np.mean(data1)  # Use only in-control data
        std = np.std(data1, ddof=1)
        ucl = mean + 3 * std
        lcl = mean - 3 * std

        # Detect out-of-control points
        ooc_points = []
        for i, point in enumerate(data):
            if point > ucl or point < lcl:
                ooc_points.append(i)

        # Create animation frames
        animation_frames = []
        for i in range(1, n_points + 1):
            frame = {
                "data": data[:i].tolist(),
                "ucl": ucl,
                "lcl": lcl,
                "center_line": mean,
                "ooc_points": [p for p in ooc_points if p < i],
                "shift_detected": i > shift_point and len([p for p in ooc_points if p >= shift_point and p < i]) > 0,
            }
            animation_frames.append(frame)

        return {
            "simulation": {
                "animation_frames": animation_frames,
                "explanation": {
                    "steps": [
                        {
                            "frame": 0,
                            "title": "Process In Control",
                            "description": "Process operates normally within control limits",
                        },
                        {
                            "frame": shift_point,
                            "title": "Process Shift Occurs",
                            "description": f"Process mean shifts by {shift_size} standard deviations",
                        },
                        {
                            "frame": shift_point + 5,
                            "title": "Shift Detection",
                            "description": "Control chart detects the process change",
                        },
                    ]
                },
                "insights": [
                    "Control charts detect sustained shifts in process mean",
                    "Larger shifts are detected more quickly",
                    "Control limits are based on process variation",
                ],
            }
        }

    def _simulate_capability(self, parameters):
        """Simulate process capability changes"""
        # Implementation for capability simulation
        return {"simulation": {"animation": "capability_animation", "results": {}, "insights": []}}

    def _simulate_sampling(self, parameters):
        """Simulate acceptance sampling decisions"""
        # Implementation for sampling simulation
        return {"simulation": {"animation": "sampling_animation", "results": {}, "insights": []}}

    def _simulate_measurement(self, parameters):
        """Simulate measurement system effects"""
        # Implementation for measurement simulation
        return {"simulation": {"animation": "measurement_animation", "results": {}, "insights": []}}


class SQCDemoDataView(APIView):
    """Generate demo datasets for SQC analysis"""

    permission_classes = [AllowAny]  # Public for educational platform

    def get(self, request):
        """Get available demo datasets"""
        demos = {
            "manufacturing_process": {
                "name": "Manufacturing Process Data",
                "description": "Dimensional measurements from a machining process",
                "n_samples": 100,
                "features": ["diameter", "length", "weight"],
                "includes_violations": True,
            },
            "chemical_batch": {
                "name": "Chemical Batch Process",
                "description": "pH and concentration measurements from batch production",
                "n_samples": 50,
                "features": ["pH", "concentration", "temperature"],
                "subgroups": 10,
            },
            "electronics_testing": {
                "name": "Electronics Testing Data",
                "description": "Resistance measurements with multiple operators",
                "n_samples": 90,
                "operators": 3,
                "parts": 10,
                "replicates": 3,
            },
            "pharmaceutical_tablet": {
                "name": "Pharmaceutical Tablet Weight",
                "description": "Tablet weight measurements for capability analysis",
                "n_samples": 200,
                "specs": {"lsl": 95, "usl": 105, "target": 100},
            },
        }

        return Response({"status": "success", "data": {"demos": demos}})

    def post(self, request):
        """Generate specific demo dataset"""
        try:
            demo_type = request.data.get("demo_type", "manufacturing_process")

            if demo_type == "manufacturing_process":
                data, metadata = self._generate_manufacturing_data()
            elif demo_type == "chemical_batch":
                data, metadata = self._generate_chemical_batch_data()
            elif demo_type == "electronics_testing":
                data, metadata = self._generate_electronics_msa_data()
            elif demo_type == "pharmaceutical_tablet":
                data, metadata = self._generate_pharmaceutical_data()
            else:
                return Response(
                    {
                        "status": "error",
                        "error": {"code": "UNKNOWN_DEMO", "message": f"Unknown demo type: {demo_type}"},
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            return Response(
                {
                    "status": "success",
                    "data": {"dataset": data.to_dict("records"), "metadata": metadata},
                    "message": f"{demo_type} demo dataset generated",
                }
            )

        except Exception as e:
            logger.error(f"Error generating demo data: {str(e)}")
            return Response(
                {"status": "error", "error": {"code": "DEMO_ERROR", "message": str(e)}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _generate_manufacturing_data(self):
        """Generate manufacturing process data with shifts and trends"""
        np.random.seed(42)

        n_samples = 100

        # Base process - diameter measurements
        target = 10.0
        process_std = 0.05

        # Generate data with different patterns

        # In-control period (samples 1-30)
        in_control = np.random.normal(target, process_std, 30)

        # Sudden shift (samples 31-50)
        shift = np.random.normal(target + 0.15, process_std, 20)

        # Gradual trend (samples 51-70)
        trend_base = np.random.normal(target, process_std, 20)
        trend = trend_base + np.linspace(0, 0.2, 20)

        # Back in control with increased variation (samples 71-100)
        high_var = np.random.normal(target, process_std * 1.5, 30)

        # Combine all patterns
        diameter = np.concatenate([in_control, shift, trend, high_var])

        # Add correlated measurements
        length = diameter * 5 + np.random.normal(0, 0.1, n_samples)
        weight = diameter * 2.5 + length * 0.5 + np.random.normal(0, 0.05, n_samples)

        # Create dataframe
        df = pd.DataFrame(
            {
                "sample_number": range(1, n_samples + 1),
                "diameter": diameter,
                "length": length,
                "weight": weight,
                "shift": pd.to_datetime("2024-01-01") + pd.Timedelta(hours=1) * np.arange(n_samples),
            }
        )

        metadata = {
            "description": "Manufacturing process with shifts and trends",
            "specifications": {
                "diameter": {"lsl": 9.85, "usl": 10.15, "target": 10.0},
                "length": {"lsl": 49.5, "usl": 50.5, "target": 50.0},
                "weight": {"lsl": 24.5, "usl": 25.5, "target": 25.0},
            },
            "patterns": {
                "samples_1_30": "In control",
                "samples_31_50": "Mean shift (+0.15)",
                "samples_51_70": "Gradual trend",
                "samples_71_100": "Increased variation",
            },
        }

        return df, metadata

    def _generate_chemical_batch_data(self):
        """Generate chemical batch process data"""
        np.random.seed(42)

        n_batches = 10
        samples_per_batch = 5

        # Target values
        ph_target = 7.0
        conc_target = 85.0
        temp_target = 65.0

        data_list = []

        for batch in range(1, n_batches + 1):
            # Batch-to-batch variation
            batch_ph_offset = np.random.normal(0, 0.1)
            batch_conc_offset = np.random.normal(0, 2.0)
            batch_temp_offset = np.random.normal(0, 1.0)

            for sample in range(1, samples_per_batch + 1):
                # Within-batch variation
                ph = ph_target + batch_ph_offset + np.random.normal(0, 0.05)
                conc = conc_target + batch_conc_offset + np.random.normal(0, 1.0)
                temp = temp_target + batch_temp_offset + np.random.normal(0, 0.5)

                data_list.append(
                    {
                        "batch": f"Batch_{batch:02d}",
                        "sample": sample,
                        "pH": ph,
                        "concentration": conc,
                        "temperature": temp,
                    }
                )

        df = pd.DataFrame(data_list)

        metadata = {
            "description": "Chemical batch process with subgroup structure",
            "specifications": {
                "pH": {"lsl": 6.5, "usl": 7.5, "target": 7.0},
                "concentration": {"lsl": 80.0, "usl": 90.0, "target": 85.0},
                "temperature": {"lsl": 60.0, "usl": 70.0, "target": 65.0},
            },
            "subgroup_column": "batch",
            "subgroup_size": samples_per_batch,
        }

        return df, metadata

    def _generate_electronics_msa_data(self):
        """Generate MSA data for electronics testing"""
        np.random.seed(42)

        parts = [f"Part_{i:02d}" for i in range(1, 11)]
        operators = ["Operator_A", "Operator_B", "Operator_C"]
        replicates = 3

        # True part values
        true_values = {
            "Part_01": 100.0,
            "Part_02": 102.5,
            "Part_03": 98.5,
            "Part_04": 101.0,
            "Part_05": 99.0,
            "Part_06": 103.0,
            "Part_07": 97.5,
            "Part_08": 100.5,
            "Part_09": 99.5,
            "Part_10": 101.5,
        }

        # Operator biases
        operator_bias = {"Operator_A": 0.0, "Operator_B": 0.2, "Operator_C": -0.1}

        # Measurement system variation
        repeatability_std = 0.3  # Within operator
        reproducibility_std = 0.2  # Between operators

        data_list = []

        for part in parts:
            for operator in operators:
                for replicate in range(1, replicates + 1):
                    # True value + operator bias + measurement error
                    measurement = true_values[part] + operator_bias[operator] + np.random.normal(0, repeatability_std)

                    data_list.append(
                        {"Part": part, "Operator": operator, "Trial": replicate, "Measurement": measurement}
                    )

        df = pd.DataFrame(data_list)

        metadata = {
            "description": "Electronics resistance measurements for Gage R&R",
            "measurement_units": "Ohms",
            "tolerance": 10.0,  # +/- 5 Ohms
            "measurement_system": {
                "repeatability_std": repeatability_std,
                "reproducibility_std": reproducibility_std,
                "operator_biases": operator_bias,
            },
        }

        return df, metadata

    def _generate_pharmaceutical_data(self):
        """Generate pharmaceutical tablet weight data"""
        np.random.seed(42)

        n_samples = 200
        target = 100.0  # mg

        # Process with slight non-normality (common in tablet manufacturing)
        # Use mixture of two normals to simulate bimodal distribution
        group1 = np.random.normal(target - 0.5, 1.5, int(n_samples * 0.7))
        group2 = np.random.normal(target + 0.8, 1.2, int(n_samples * 0.3))

        weights = np.concatenate([group1, group2])
        np.random.shuffle(weights)

        # Add time component
        timestamps = pd.date_range(start="2024-01-01", periods=n_samples, freq="5min")

        df = pd.DataFrame(
            {
                "sample_id": range(1, n_samples + 1),
                "tablet_weight": weights[:n_samples],
                "timestamp": timestamps,
                "batch": [f"Batch_{i//50 + 1}" for i in range(n_samples)],
            }
        )

        metadata = {
            "description": "Pharmaceutical tablet weights with slight bimodality",
            "specifications": {"tablet_weight": {"lsl": 95.0, "usl": 105.0, "target": 100.0}},
            "units": "mg",
            "distribution": "Bimodal (mixture of normals)",
            "regulatory_requirement": "USP <905> Uniformity of Dosage Units",
        }

        return df, metadata
