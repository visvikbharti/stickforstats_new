"""
Autonomous Intelligence Layer — API Views
==========================================
REST API endpoints for the autonomous analysis pipeline.

Endpoints:
- POST /api/v1/autonomous/profile/    — Smart data profiling
- POST /api/v1/autonomous/query/      — Full autonomous query pipeline
- POST /api/v1/autonomous/cascade/    — Guardian cascade execution
- POST /api/v1/autonomous/translate/  — Plain language translation
- POST /api/v1/autonomous/next-step/  — Next step recommendations

Author: StickForStats Development Team
Created: February 2026
"""

import io
import pandas as pd
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
import logging

from core.services.smart_profiler import SmartProfiler
from core.guardian.guardian_core import GuardianCore, GuardianInputError, UnknownTestTypeError, read_yes_or_no_fields
from core.guardian.router import GuardianExecutionError
from core.services.cascade_engine import AutonomousCascadeEngine
from core.services.plain_language_translator import PlainLanguageTranslator, OutputMode
from core.services.autonomous_query_handler import AutonomousQueryHandler
from core.services.suggestions_engine import SuggestionsEngine
from core.services.analysis_context import AnalysisContext
from core.services.followup_resolver import FollowUpResolver

logger = logging.getLogger(__name__)


def _parse_dataframe(request) -> pd.DataFrame:
    """
    Parse a DataFrame from the request.
    Supports: CSV file upload, JSON body with data, or inline arrays.
    """
    # Option 1: File upload (CSV/Excel)
    if "file" in request.FILES:
        uploaded = request.FILES["file"]
        name = uploaded.name.lower()
        if name.endswith(".csv"):
            return pd.read_csv(uploaded)
        elif name.endswith((".xls", ".xlsx")):
            return pd.read_excel(uploaded)
        else:
            raise ValueError(f"Unsupported file type: {name}. Use CSV or Excel.")

    # Option 2: JSON body with 'data' key (list of dicts or dict of lists)
    data = request.data
    if isinstance(data, dict):
        raw = data.get("data")
        if raw:
            if isinstance(raw, list):
                return pd.DataFrame(raw)
            elif isinstance(raw, dict):
                return pd.DataFrame(raw)
            elif isinstance(raw, str):
                return pd.read_csv(io.StringIO(raw))

    # Option 3: Full body is the data
    if isinstance(data, list):
        return pd.DataFrame(data)

    raise ValueError(
        "No data found. Send a CSV file as 'file', or JSON with a 'data' key "
        "(list of row dicts or dict of column arrays)."
    )


class SmartProfileView(APIView):
    """
    POST /api/v1/autonomous/profile/

    Upload data → get complete profile with research question inference,
    test recommendations, and data health card.

    Accepts:
    - File upload: multipart/form-data with 'file' field (CSV/Excel)
    - JSON body: {"data": [...]} with list of row dicts or dict of column arrays
    - Optional: "user_hint" string for guiding inference
    """

    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        try:
            df = _parse_dataframe(request)
        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if df.empty:
            return Response(
                {"error": "Dataset is empty."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_hint = request.data.get("user_hint") if isinstance(request.data, dict) else None

        try:
            profiler = SmartProfiler()
            result = profiler.profile_and_recommend(df, user_hint=user_hint)
        except Exception as e:
            logger.error(f"SmartProfiler failed: {e}", exc_info=True)
            return Response(
                {"error": f"Profiling failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # Serialize the result
        response_data = {
            "profile": {
                "n_rows": result.profile.n_rows,
                "n_columns": result.profile.n_columns,
                "total_missing": result.profile.total_missing,
                "missing_pattern": result.profile.missing_pattern,
            },
            "inferred_questions": [
                {
                    "type": q.question_type.value,
                    "text": q.question_text,
                    "variables": q.variables_involved,
                    "suggested_tests": q.suggested_tests,
                    "confidence": q.confidence,
                    "explanation": q.explanation,
                }
                for q in result.inferred_questions
            ],
            "data_health": {
                "overall_score": result.data_health.overall_score,
                "completeness_score": result.data_health.completeness_score,
                "quality_score": result.data_health.quality_score,
                "suitability_score": result.data_health.suitability_score,
                "issues": result.data_health.issues,
                "strengths": result.data_health.strengths,
            },
            "variables": result.variable_summary,
            "suggested_workflow": result.suggested_workflow,
            # The recommender that filled this list chose a test from a normality test of the data and is
            # gone. The key stays, empty, for one release, so that a client that reads it does not fail.
            "recommendations": [],
        }

        return Response(response_data, status=status.HTTP_200_OK)


class AutonomousQueryView(APIView):
    """
    POST /api/v1/autonomous/query/

    Send a natural language query + data → get full pipeline results
    including Guardian-validated analysis and plain English translation.

    Body:
    {
        "query": "Is there a difference in scores between groups?",
        "data": [...],  // or upload via file
        "mode": "plain_english",  // or "researcher" or "apa_format"
        "alpha": 0.05
    }
    """

    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        try:
            df = _parse_dataframe(request)
        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        query_text = ""
        mode = OutputMode.PLAIN_ENGLISH
        alpha = 0.05

        if isinstance(request.data, dict):
            query_text = request.data.get("query", "")
            mode = request.data.get("mode", OutputMode.PLAIN_ENGLISH)
            try:
                alpha = float(request.data.get("alpha", 0.05))
            except (ValueError, TypeError):
                alpha = 0.05

        if not query_text:
            return Response(
                {"error": 'A "query" field is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            handler = AutonomousQueryHandler()
            result = handler.handle_query(query_text, df, mode=mode, alpha=alpha)
        except Exception as e:
            logger.error(f"AutonomousQueryHandler failed: {e}", exc_info=True)
            return Response(
                {"error": f"Analysis failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        response_data = {
            "query": result.query,
            "parsed_intent": result.parsed_intent,
            "profile_summary": result.profile_summary,
            "cascade_result": result.cascade_result,
            "translation": result.translation,
            "inferred_questions": result.inferred_questions,
            "suggested_next_steps": result.suggested_next_steps,
            "confidence": result.confidence,
            "warnings": result.warnings,
        }

        # Add smart suggestions based on the analysis results
        try:
            suggestions_input = {}
            cascade = result.cascade_result
            if cascade and isinstance(cascade, dict):
                inner = cascade.get("result") or {}
                suggestions_input["test_type"] = cascade.get(
                    "final_test"
                )
                suggestions_input["p_value"] = inner.get("p_value")
                suggestions_input["effect_size"] = inner.get(
                    "effect_size"
                )
                report = cascade.get("guardian_report") or {}
                violations = report.get("violations", [])
                suggestions_input["guardian_violations"] = len(violations)

            engine = SuggestionsEngine()
            response_data["suggestions"] = engine.get_suggestions(
                suggestions_input
            )
        except Exception as e:
            logger.warning(f"Suggestions engine failed: {e}")
            response_data["suggestions"] = []

        return Response(response_data, status=status.HTTP_200_OK)


class CascadeExecuteView(APIView):
    """
    POST /api/v1/autonomous/cascade/

    Execute a specific test with Guardian cascade protection.

    Body:
    {
        "test": "independent_t",
        "data": {"group1": [1,2,3], "group2": [4,5,6]},
        "alpha": 0.05,
        "unit_ids": {"group1": ["m1","m2","m3"], "group2": ["m4","m5","m6"]},
        "matched": false,
        "declared_independent": true,
        "outcome_type": "continuous",
        "observation_order": "sequential",
        "check_assumptions": true,
        "mu0": 0
    }

    The test that runs is the test that was requested. A request that does not fit the declared
    design is not run: "result" is null and "guardian_report" says why and which test to request.
    "max_cascades" is accepted and ignored.

    "mu0" is the value that one column of values is tested against (0 when it is left out), and the
    answer says it ("null_value"). It is a number. A request that sends it with two columns or more,
    or with a table, is answered 400: the test would not use it.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        test_name = request.data.get("test")
        data = request.data.get("data")
        try:
            alpha = float(request.data.get("alpha", 0.05))
        except (TypeError, ValueError, OverflowError):   # OverflowError: a whole number beyond 1.8e308
            return Response(
                {"error": '"alpha" must be a number between 0 and 1', "error_type": "GuardianInputError"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not test_name:
            return Response(
                {"error": '"test" field is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not data:
            return Response(
                {"error": '"data" field is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # What the request declares with a yes or a no reaches the engine as it was sent: true
            # or false. The text "true" was read as a yes here; it is refused now, like every other
            # value that is neither, and a field that is absent has the engine's default.
            declared = read_yes_or_no_fields(request.data, ("matched", "declared_independent", "check_assumptions"))
            if "mu0" in request.data:
                # Passed on as it was sent: the router refuses what is no finite number, null included.
                declared["mu0"] = request.data["mu0"]
            order = str(request.data.get("observation_order") or "").strip().lower()
            engine = AutonomousCascadeEngine()
            result = engine.execute_with_cascade(
                data, test_name, alpha=alpha,
                unit_ids=request.data.get("unit_ids"),
                outcome_type=request.data.get("outcome_type") or None,
                sequential=order in GuardianCore._SEQUENTIAL_ORDER_VALUES,
                **declared,
            )
        except (GuardianInputError, UnknownTestTypeError) as e:
            # The request cannot be assessed: the caller's to correct, not a server error.
            return Response(
                {"error": str(e), "error_type": type(e).__name__},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except GuardianExecutionError as e:
            # The test was run and has no finite p-value on these data.
            return Response(
                {"error": str(e), "error_type": type(e).__name__},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except Exception as e:
            logger.error(f"CascadeEngine failed: {e}", exc_info=True)
            return Response(
                {"error": f"Cascade execution failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        response_data = {
            "original_test": result.original_test,
            "final_test": result.final_test,
            "n_cascades": result.n_cascades,
            "assumptions_satisfied": result.assumptions_satisfied,
            "confidence_score": result.confidence_score,
            "cascade_path": [
                {
                    "test": step.test_attempted,
                    "passed": step.guardian_passed,
                    "violations": step.violations,
                    "alternatives": step.alternatives_suggested,
                }
                for step in result.cascade_path
            ],
            "result": result.result.to_dict() if result.result else None,
            # what one column of values was tested against; null when the test compares columns or did not run
            "null_value": result.null_value,
            "guardian_report": result.guardian_report,
        }

        return Response(response_data, status=status.HTTP_200_OK)


class TranslateResultsView(APIView):
    """
    POST /api/v1/autonomous/translate/

    Translate statistical results into plain English, researcher view, or APA format.

    Body:
    {
        "test_type": "independent_t",
        "results": {"statistic": 2.45, "p_value": 0.023, "effect_size": 0.65},
        "mode": "plain_english",
        "alpha": 0.05
    }
    """

    permission_classes = [AllowAny]

    def post(self, request):
        test_type = request.data.get("test_type")
        results = request.data.get("results")
        mode = request.data.get("mode", OutputMode.PLAIN_ENGLISH)
        alpha = float(request.data.get("alpha", 0.05))

        if not test_type or not results:
            return Response(
                {"error": '"test_type" and "results" fields are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            translator = PlainLanguageTranslator()
            translation = translator.translate(test_type, results, mode=mode, alpha=alpha)
        except Exception as e:
            logger.error(f"Translation failed: {e}", exc_info=True)
            return Response(
                {"error": f"Translation failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(translation, status=status.HTTP_200_OK)


class NextStepView(APIView):
    """
    POST /api/v1/autonomous/next-step/

    Get recommendations for what to do next.

    Body:
    {
        "has_data": true,
        "data_profiled": true,
        "test_executed": false,
        "results_translated": false
    }
    """

    permission_classes = [AllowAny]

    def post(self, request):
        analysis_state = request.data if isinstance(request.data, dict) else {}

        try:
            handler = AutonomousQueryHandler()
            steps = handler.get_next_steps(analysis_state)
        except Exception as e:
            logger.error(f"NextStep failed: {e}", exc_info=True)
            return Response(
                {"error": f"Failed to get next steps: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({"next_steps": steps}, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
def autonomous_followup(request):
    """
    POST /api/v1/autonomous/followup/

    Process a follow-up query using session context.

    Request body:
    {
        "query": "Try without outliers",
        "session_id": "abc123"
    }

    Returns the resolved intent plus session context so the
    frontend can dispatch the appropriate action.
    """
    query = request.data.get("query", "")
    session_id = request.data.get("session_id", "")

    if not query:
        return Response(
            {"error": "Query is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not session_id:
        return Response(
            {"error": "session_id is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    context = AnalysisContext(session_id)
    state = context.get_state()

    resolver = FollowUpResolver()
    resolution = resolver.resolve(query, state)

    return Response({
        "resolution": resolution,
        "session_context": context.get_context_for_query(),
        "history_length": len(state.get("history", [])),
    })
