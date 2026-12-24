"""
High-Precision Non-Parametric Tests Views
==========================================
Provides API endpoints for non-parametric statistical tests with 50 decimal precision.
Now with flexible parameter support for backward compatibility.

Author: StickForStats Development Team
Date: September 17, 2025
Version: 1.1.0
"""

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from core import precision_of_an_answer
from core.guardian import scope as guardian_scope
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
import numpy as np
import logging
from typing import Dict, Any

# Import our high-precision non-parametric module
from core.hp_nonparametric_comprehensive import (
    HighPrecisionNonParametric,
    canonical_alternative,
    canonical_ordered_alternative,
)
from core.guardian.guardian_core import GuardianInputError
from core.utils.rank_tests import NotOffered
from .guardian_first import ask as ask_guardian
from .guardian_first import columns_as_ranked
from .guardian_first import stopped as stopped_by_guardian
from .parameter_adapter import parameter_adapter

# Set up logging
logger = logging.getLogger(__name__)

# Initialize calculator
nonparametric_calculator = HighPrecisionNonParametric()

#: What a request can say of a missing value among the groups of the Kruskal-Wallis route.
NAN_POLICIES = ("omit", "raise", "propagate")


class InvalidAlternative(ValueError):
    """Raised when `alternative` cannot be canonicalized -- surfaced as a 400, not a 500."""


def pop_alternative(data: Dict[str, Any], default: str = "two-sided", ordered: bool = False) -> str:
    """
    Read `alternative` off the payload and canonicalize it to the vocabulary the test speaks.

    Two vocabularies exist and they are NOT interchangeable:
      * directional tests (Mann-Whitney, Wilcoxon, sign) -> {"two-sided", "less", "greater"}
      * ordered-alternative tests (Jonckheere, Page)     -> {"increasing", "decreasing", "two-sided"}

    Every view must go through here. Previously two views hand-patched the underscore spelling
    back to scipy's hyphen and the other two did not, so Mann-Whitney 500'd on every request that
    supplied `alternative` -- the rank test that Guardian names beside a t-test of two groups.
    """
    raw = data.get("alternative", default)
    try:
        return canonical_ordered_alternative(raw) if ordered else canonical_alternative(raw)
    except ValueError as exc:
        raise InvalidAlternative(str(exc)) from exc


def adapt_nonparametric_params(data: Dict[str, Any], original_data: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Adapt various parameter formats to expected format.
    Handles backward compatibility for all parameter variations.
    """
    if original_data is None:
        original_data = data

    # Use the universal adapter
    adapted = parameter_adapter.adapt_parameters("nonparametric", data)

    # Additional specific adaptations for non-parametric tests

    # For Mann-Whitney U Test ONLY
    # Map data1/data2 to group1/group2 (but NOT x/y, as those are used by Wilcoxon)
    if "data1" in adapted and "group1" not in adapted and "x" not in original_data:
        adapted["group1"] = adapted.get("data1")
    if "data2" in adapted and "group2" not in adapted and "y" not in original_data:
        adapted["group2"] = adapted.get("data2")

    # For Wilcoxon Signed-Rank Test and Sign Test
    # These tests expect x/y, so preserve them if present
    # Map data1/data2, before/after to x/y
    if "data1" in adapted and "x" not in adapted:
        adapted["x"] = adapted.get("data1")
    elif "before" in adapted and "x" not in adapted:
        adapted["x"] = adapted.get("before")

    if "data2" in adapted and "y" not in adapted:
        adapted["y"] = adapted.get("data2")
    elif "after" in adapted and "y" not in adapted:
        adapted["y"] = adapted.get("after")

    # For Kruskal-Wallis Test
    # Map data, samples to groups — but ONLY when they hold an actual list of
    # groups. A nested {"data": {"groups": [...]}} envelope must never be treated
    # as the group list: iterating a dict yields its string keys, which then crash
    # np.isnan() with "ufunc 'isnan' not supported for the input types".
    if "groups" not in adapted:
        if isinstance(adapted.get("data"), list):
            adapted["groups"] = adapted.get("data")
        elif isinstance(adapted.get("samples"), list):
            adapted["groups"] = adapted.get("samples")

    # The Friedman route reads its two fields itself ("measurements", "groups"): a matrix cannot say
    # which way it runs, so no other name is turned into one of them here.

    return adapted


@api_view(["POST"])
@permission_classes([AllowAny])
def mann_whitney_u_test(request):
    """
    The Mann-Whitney U test, with 50 decimal precision.

    Expected JSON payload:
    {
        "group1": [12.5, 14.2, 11.8, 15.3, 13.7],
        "group2": [10.2, 9.8, 11.1, 8.9, 10.5],
        "alternative": "two-sided"
    }

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for the Mann-Whitney test of the two groups. "unit_ids" (one list for each group),
    "matched", "declared_independent", "outcome_type" and "alpha" are read as the check reads them.
    The values are read by Guardian: numbers and missing values. A missing value is left out, and
    the decision says so; a text or a true or false in the place of a number is answered 400.

    Returns, when the test ran, what it returned before ("results", "high_precision_result",
    "precision", "method", "metadata") and with it "procedure", "test_name" and "guardian": the
    decision, as the check answers it.

    When Guardian's decision is that the test does not run (the design was declared as matched, for
    example), the status is 422: "error" holds the sentence of the decision, "results" is null and
    "guardian" holds the decision.
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "group1" not in data or "group2" not in data:
            return Response(
                {"error": "Missing required parameters: group1 and group2"}, status=status.HTTP_400_BAD_REQUEST
            )

        alternative = pop_alternative(data)
        use_continuity = data.get("use_continuity", True)

        # Guardian reads the two groups as they were sent, and is asked before anything is computed.
        asked = ask_guardian("mann_whitney_u", [data.get("group1"), data.get("group2")], request.data)
        if not asked.runs:
            body, code = stopped_by_guardian(asked, method="mann_whitney_u")
            return Response(body, status=code)

        # Perform calculation with 50 decimal precision, on the groups as Guardian read them and as a
        # rank test ranks them: values that are written alike with 12 significant digits are one value
        group1, group2 = columns_as_ranked(asked)
        result = nonparametric_calculator.mann_whitney_u(
            group1, group2, alternative=alternative, use_continuity=use_continuity
        )

        logger.info(f"Mann-Whitney U test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "high_precision_result": result.to_dict(),
                "results": result.to_dict(),
                "precision": precision_of_an_answer.RANK_TEST_OF_THE_ROUTER,
                "method": "mann_whitney_u",
                "procedure": asked.procedure,
                "test_name": asked.test_name,
                "metadata": {"precision": precision_of_an_answer.RANK_TEST_OF_THE_ROUTER, "algorithm": "high_precision_decimal", "version": "1.0.0"},
                "guardian": asked.report,
            },
            status=status.HTTP_200_OK,
        )

    except (InvalidAlternative, NotOffered) as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    except GuardianInputError as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Mann-Whitney U test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def ask_about_one_or_two_columns(procedure, data, body):
    """Put a request of the Wilcoxon route or the sign route to Guardian: "x" and "y", or "x" alone.

    Two columns are the statement that row i is one unit in both: the decision says that this was
    read from the requested test and was neither declared nor verified. One column has nothing to
    match, and no design is read from the request: what the request declares of its rows decides,
    as for a one-sample t-test.
    """
    if data.get("y") is None:
        return ask_guardian(procedure, [data.get("x")], body)
    return ask_guardian(procedure, [data.get("x"), data.get("y")], body, design="paired")


def columns_as_guardian_read_them(asked):
    """The one column, or the two columns of complete pairs, as arrays for the calculator."""
    x = np.asarray(asked.groups[0], dtype=float)
    y = np.asarray(asked.groups[1], dtype=float) if len(asked.groups) > 1 else None
    return x, y


@api_view(["POST"])
@permission_classes([AllowAny])
def wilcoxon_signed_rank_test(request):
    """
    Perform Wilcoxon signed-rank test with 50 decimal precision.

    Expected JSON payload:
    {
        "x": [1.2, 2.3, 3.4, 4.5],
        "y": [1.5, 2.1, 3.6, 4.2],
        "alternative": "two-sided"
    }

    "y" may be left out: "x" is then one column of differences, or of values tested against 0.

    The test is computed on the pairs that differ. "zero_method" may be sent as "wilcox" and
    "correction" as false, which is what is computed; another value is answered 400 with the reason.
    The answer names how the p-value was computed ("p_value_method").

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for the signed-rank test. A request with "x" and "y" is read as the statement that the
    i-th value of "x" and the i-th value of "y" come from one unit. A request with one column has
    nothing to match: unless it declares its rows independent or sends identifiers, it runs with the
    note that independence was not assessed, as a one-sample t-test does. "unit_ids", "matched",
    "declared_independent", "outcome_type" and "alpha" are read as the check reads them. The values
    are read by Guardian: numbers and missing values. A pair with a missing value is left out, and
    the decision says so; a text or a true or false in the place of a number is answered 400.

    Returns, when the test ran, what it returned before and with it "procedure", "test_name" and
    "guardian": the decision, as the check answers it. When Guardian's decision is that the test
    does not run, the status is 422: "error" holds the sentence of the decision, "results" is null
    and "guardian" holds the decision.
    """
    try:
        # For Wilcoxon, we need x/y specifically, so handle this specially
        data = dict(request.data)  # Make a copy

        # Map common variations to x/y
        if "data1" in data and "x" not in data:
            data["x"] = data["data1"]
        if "data2" in data and "y" not in data:
            data["y"] = data["data2"]
        if "before" in data and "x" not in data:
            data["x"] = data["before"]
        if "after" in data and "y" not in data:
            data["y"] = data["after"]
        if "group1" in data and "x" not in data:
            data["x"] = data["group1"]
        if "group2" in data and "y" not in data:
            data["y"] = data["group2"]

        # Validate required parameters
        if "x" not in data:
            return Response(
                {"error": f"Missing required parameter: x. Keys: {list(data.keys())}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        alternative = pop_alternative(data)
        # A pair that does not differ says nothing about the direction of a change, and Wilcoxon's
        # test leaves it out. The default was "pratt": the function then ranks the zero differences
        # with the others and reads the p-value from the distribution for as many untied ranks as
        # there are pairs, so nine pairs without a difference and five that rise got p = 0.000122
        # where five differences cannot give less than 0.0625.
        zero_method = data.get("zero_method", "wilcox")
        correction = data.get("correction", False)

        # Guardian reads the columns as they were sent, and is asked before anything is computed.
        asked = ask_about_one_or_two_columns("wilcoxon_signed_rank", data, request.data)
        if not asked.runs:
            body, code = stopped_by_guardian(asked, method="wilcoxon_signed_rank")
            return Response(body, status=code)

        # Perform calculation, on the columns as Guardian read them: the pairs that are complete
        x, y = columns_as_guardian_read_them(asked)
        result = nonparametric_calculator.wilcoxon_signed_rank(
            x, y, alternative=alternative, zero_method=zero_method, correction=correction
        )

        logger.info(f"Wilcoxon signed-rank test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "high_precision_result": result.to_dict(),
                "results": result.to_dict(),
                "precision": precision_of_an_answer.RANK_TEST_OF_THE_ROUTER,
                "method": "wilcoxon_signed_rank",
                "procedure": asked.procedure,
                "test_name": asked.test_name,
                "metadata": {"precision": precision_of_an_answer.RANK_TEST_OF_THE_ROUTER, "algorithm": "high_precision_decimal", "version": "1.0.0"},
                "guardian": asked.report,
            },
            status=status.HTTP_200_OK,
        )

    except (InvalidAlternative, NotOffered) as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    except GuardianInputError as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Wilcoxon test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["POST"])
@permission_classes([AllowAny])
def kruskal_wallis_test(request):
    """
    The Kruskal-Wallis test, with 50 decimal precision.

    Expected JSON payload:
    {
        "groups": [[12, 14, 11], [15, 17, 16], [9, 10, 8]],
        "nan_policy": "omit"
    }
    "groups" holds one list for each group, or the groups by name.

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for the Kruskal-Wallis test of these groups. "unit_ids" (one list for each group),
    "matched", "declared_independent", "outcome_type" and "alpha" are read as the check reads them.
    The values are read by Guardian: numbers and missing values; a text or a true or false in the
    place of a number is answered 400.

    A missing value is left out, and the decision says so: that is "nan_policy" "omit", which is also
    what a request gets that names no policy. With "raise", a request whose groups hold a missing
    value is answered 400. "propagate" is not offered for such a request: a result that is no number
    is not returned.

    Returns, when the test ran, what it returned before ("results", "high_precision_result",
    "precision", "method", "metadata") and with it "procedure", "test_name" and "guardian": the
    decision, as the check answers it.

    When Guardian's decision is that the test does not run (one group; the design was declared as
    matched), the status is 422: "error" holds the sentence of the decision, "results" is null and
    "guardian" holds the decision.
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "groups" not in data:
            return Response({"error": "Missing required parameter: groups"}, status=status.HTTP_400_BAD_REQUEST)

        nan_policy = data.get("nan_policy", "omit")
        if nan_policy not in NAN_POLICIES:
            return Response({"error": '"nan_policy" must be "omit", "raise" or "propagate".'}, status=status.HTTP_400_BAD_REQUEST)

        # Guardian reads the groups as they were sent, and is asked before anything is computed.
        sent = data.get("groups")
        asked = ask_guardian("kruskal_wallis", sent, request.data)

        # Guardian leaves a missing value out. A request that asked for another policy is told so.
        missing = sum(len(group) for group in (sent.values() if isinstance(sent, dict) else sent)) - sum(len(group) for group in asked.groups)
        if missing and nan_policy == "raise":
            return Response(
                {"error": f'The groups hold {missing} missing value(s), and "nan_policy" is "raise".'}, status=status.HTTP_400_BAD_REQUEST
            )
        if missing and nan_policy == "propagate":
            return Response(
                {"error": f'The groups hold {missing} missing value(s). "nan_policy" "propagate" is not offered for them: a result that is '
                          'no number is not returned. Send "omit" to have them left out, or "raise" to have such a request refused.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not asked.runs:
            body, code = stopped_by_guardian(asked, method="kruskal_wallis")
            return Response(body, status=code)

        # Perform calculation, on the groups as Guardian read them (they hold no missing value) and as
        # a rank test ranks them: values that are written alike with 12 significant digits are one value
        result = nonparametric_calculator.kruskal_wallis(*columns_as_ranked(asked), nan_policy="omit")

        logger.info(f"Kruskal-Wallis test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "high_precision_result": result.to_dict(),
                "results": result.to_dict(),
                "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE,
                "method": "kruskal_wallis",
                "procedure": asked.procedure,
                "test_name": asked.test_name,
                "metadata": {"precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "algorithm": "high_precision_decimal", "version": "1.0.0"},
                "guardian": asked.report,
            },
            status=status.HTTP_200_OK,
        )

    except GuardianInputError as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Kruskal-Wallis test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class NotAFriedmanRequest(ValueError):
    """A request to the Friedman route whose data cannot be read. Answered 400 with its sentence."""


def conditions_of_a_friedman_request(body):
    """The data of a request to the Friedman route: one list per condition, and the field they came in.

    "measurements" holds one row per subject. "groups" holds one list per condition, and the i-th
    value of each list belongs to the i-th subject. A matrix cannot say which way it runs, so the
    name of the field says it, and a request sends one of the two. "data" names neither: the route
    read it as rows, and Guardian's own routes read a field of that name as columns.
    """
    one_of = '"measurements" (one row per subject) or "groups" (one list per condition)'
    if "data" in body:
        raise NotAFriedmanRequest(f'"data" does not say whether its lists are subjects or conditions. Send {one_of}.')
    sent = [name for name in ("measurements", "groups") if name in body]
    if len(sent) == 2:
        raise NotAFriedmanRequest(f"Send {one_of}, not both.")
    if not sent:
        raise NotAFriedmanRequest(f"Missing required parameter: {one_of}.")
    name = sent[0]
    lists = body[name]
    if not isinstance(lists, list) or not lists or not all(isinstance(one, list) for one in lists):
        raise NotAFriedmanRequest(f'"{name}" must be a list of lists of numbers.')
    if name == "groups":
        return lists, name
    lengths = sorted({len(row) for row in lists})
    if len(lengths) != 1:
        raise NotAFriedmanRequest(
            'Every row of "measurements" holds one value for each condition. The rows of this request have '
            f"{' and '.join(str(length) for length in lengths)} values."
        )
    return [list(condition) for condition in zip(*lists)], name


@api_view(["POST"])
@permission_classes([AllowAny])
def friedman_test(request):
    """
    The Friedman test, with 50 decimal precision.

    The data are sent in one of two fields:
    {
        "measurements": [[7.0, 5.3, 4.9], [9.9, 5.7, 7.6], ...]   // one row per subject
    }
    or
    {
        "groups": [[7.0, 9.9, ...], [5.3, 5.7, ...], [4.9, 7.6, ...]]   // one list per condition;
                                                                      // the i-th value of each list
                                                                      // belongs to the i-th subject
    }
    A request that sends both is answered 400, and so is "data".

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for the Friedman test. The request to this route is read as the statement that the values
    of one subject stand in one row; "unit_ids" (one list per condition), "matched",
    "declared_independent", "outcome_type" and "alpha" are read as the check reads them.

    Returns, when the test ran:
    {
        "success": true, "results": {...}, "precision": "50 decimal places", "method": "friedman",
        "procedure": "friedman", "test_name": "Friedman test",
        "read": {"field": "groups", "conditions": 3, "subjects": 6},
        "guardian": {...}        // the decision, as the check answers it
    }
    The test is computed on the subjects that Guardian read: one with a missing value is left out,
    and the decision says so.

    When Guardian's decision is that the test does not run (two conditions, no subject whose values
    differ), the status is 422: "error" holds the sentence of the decision, "results" is null and
    "guardian" holds the decision. A request that cannot be read (a text among the values,
    conditions of unlike length, no variation at all) is answered 400.
    """
    try:
        conditions, field = conditions_of_a_friedman_request(request.data)
        asked = ask_guardian("friedman", conditions, request.data, design="repeated")
    except (NotAFriedmanRequest, GuardianInputError) as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(f"Error in Friedman test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    named = {"method": "friedman", "procedure": asked.procedure, "test_name": asked.test_name}
    if not asked.runs:
        body, code = stopped_by_guardian(asked, method="friedman")
        return Response(body, status=code)
    try:
        # One row per subject, as Guardian read them (the units that are complete) and as a rank test
        # ranks them: values that are written alike with 12 significant digits are one value.
        measurements = np.column_stack([np.asarray(condition, dtype=float) for condition in columns_as_ranked(asked)])
        result = nonparametric_calculator.friedman(measurements)
    except Exception as e:
        logger.error(f"Error in Friedman test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    logger.info(f"Friedman test completed for user {request.user.id}")
    return Response(
        {
            "success": True, "results": result.to_dict(), "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, **named,
            "read": {"field": field, "conditions": int(measurements.shape[1]), "subjects": int(measurements.shape[0])},
            "guardian": asked.report,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def sign_test(request):
    """
    Perform sign test with 50 decimal precision.

    Expected JSON payload:
    {
        "x": [1.2, 2.3, 3.4, 4.5],
        "y": [1.5, 2.1, 3.6, 4.2],
        "alternative": "two-sided"
    }
    "y" may be left out: "x" is then one column of differences, or of values tested against 0.

    The route puts the request to Guardian before it computes, as POST /api/guardian/check/ would be
    asked for the sign test, and reads the request as the Wilcoxon route does: two columns are the
    statement that their i-th values come from one unit; one column runs with the note that
    independence was not assessed unless the request declares its rows independent or sends
    identifiers. The answer holds "procedure", "test_name" and "guardian", the decision; a request
    that the decision stops is answered 422, and one that cannot be read 400.
    """
    try:
        # For Sign test, we need x/y specifically, handle like Wilcoxon
        data = dict(request.data)  # Make a copy

        # Map common variations to x/y
        if "data1" in data and "x" not in data:
            data["x"] = data["data1"]
        if "data2" in data and "y" not in data:
            data["y"] = data["data2"]
        if "before" in data and "x" not in data:
            data["x"] = data["before"]
        if "after" in data and "y" not in data:
            data["y"] = data["after"]
        if "group1" in data and "x" not in data:
            data["x"] = data["group1"]
        if "group2" in data and "y" not in data:
            data["y"] = data["group2"]

        # Validate required parameters
        if "x" not in data:
            return Response({"error": "Missing required parameter: x"}, status=status.HTTP_400_BAD_REQUEST)

        alternative = pop_alternative(data)

        # Guardian reads the columns as they were sent, and is asked before anything is computed.
        asked = ask_about_one_or_two_columns("sign_test", data, request.data)
        if not asked.runs:
            body, code = stopped_by_guardian(asked, method="sign_test")
            return Response(body, status=code)

        # Perform calculation, on the columns as Guardian read them: the pairs that are complete
        x, y = columns_as_guardian_read_them(asked)
        result = nonparametric_calculator.sign_test(x, y, alternative=alternative)

        logger.info(f"Sign test completed for user {request.user.id}")

        return Response(
            {
                "success": True, "results": result.to_dict(), "precision": precision_of_an_answer.DOUBLE, "method": "sign_test",
                "procedure": asked.procedure, "test_name": asked.test_name, "guardian": asked.report,
            },
            status=status.HTTP_200_OK,
        )

    except InvalidAlternative as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    except GuardianInputError as e:
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in sign test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("mood_median_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def moods_median_test(request):
    """
    Perform Mood's median test with 50 decimal precision.

    Expected JSON payload:
    {
        "groups": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
        "ties": "average",
        "nan_policy": "omit"
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "groups" not in data:
            return Response({"error": "Missing required parameter: groups"}, status=status.HTTP_400_BAD_REQUEST)

        groups = [np.array(g) for g in data.get("groups")]
        ties = data.get("ties", "average")
        nan_policy = data.get("nan_policy", "omit")

        # Perform calculation
        result = nonparametric_calculator.moods_median(*groups, ties=ties, nan_policy=nan_policy)

        logger.info(f"Mood's median test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.DOUBLE, "method": "moods_median"},
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in Mood's median test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("jonckheere_terpstra_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def jonckheere_terpstra_test(request):
    """
    Perform Jonckheere-Terpstra test with 50 decimal precision.

    Expected JSON payload:
    {
        "groups": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
        "alternative": "increasing"
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "groups" not in data:
            return Response({"error": "Missing required parameter: groups"}, status=status.HTTP_400_BAD_REQUEST)

        groups = [np.array(g) for g in data.get("groups")]
        alternative = pop_alternative(data, default="increasing", ordered=True)

        # Perform calculation
        result = nonparametric_calculator.jonckheere_terpstra(groups, alternative=alternative)

        logger.info(f"Jonckheere-Terpstra test completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "results": result.to_dict(),
                "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE,
                "method": "jonckheere_terpstra",
            },
            status=status.HTTP_200_OK,
        )

    except InvalidAlternative as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Jonckheere-Terpstra test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("page_trend_test")
@api_view(["POST"])
@permission_classes([AllowAny])
def pages_trend_test(request):
    """
    Perform Page's trend test with 50 decimal precision.

    Expected JSON payload:
    {
        "data": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
        "ranked": false,
        "alternative": "increasing"
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        # ✅ FIXED: Accept both 'data' and 'groups' (adapter transforms data → groups)
        if "data" not in data and "groups" not in data:
            return Response({"error": "Missing required parameter: data"}, status=status.HTTP_400_BAD_REQUEST)

        # Get data from either 'data' or 'groups' (adapter may have transformed it)
        test_data = np.array(data.get("data") if "data" in data else data.get("groups"))
        ranked = data.get("ranked", False)
        alternative = pop_alternative(data, default="increasing", ordered=True)

        # Perform calculation
        result = nonparametric_calculator.pages_trend(test_data, ranked=ranked, alternative=alternative)

        logger.info(f"Page's trend test completed for user {request.user.id}")

        return Response(
            {"success": True, "results": result.to_dict(), "precision": precision_of_an_answer.STATISTIC_DECIMAL_P_DOUBLE, "method": "pages_trend"},
            status=status.HTTP_200_OK,
        )

    except InvalidAlternative as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        logger.error(f"Error in Page's trend test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("nonparametric_post_hoc")
@api_view(["POST"])
@permission_classes([AllowAny])
def nonparametric_post_hoc(request):
    """
    Perform post-hoc tests for non-parametric analyses with 50 decimal precision.

    Expected JSON payload:
    {
        "groups": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
        "test_type": "dunn",
        "p_adjust": "bonferroni"
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "groups" not in data:
            return Response({"error": "Missing required parameter: groups"}, status=status.HTTP_400_BAD_REQUEST)

        groups = [np.array(g) for g in data.get("groups")]
        test_type = data.get("test_type", "dunn")
        p_adjust = data.get("p_adjust", "bonferroni")

        # Perform calculation based on test type
        if test_type == "dunn":
            result = nonparametric_calculator.dunn_test(
                *groups,  # ✅ FIXED: Unpack groups as *args
                method=p_adjust,  # ✅ FIXED: Parameter name is 'method', not 'p_adjust'
            )
        elif test_type == "nemenyi":
            result = nonparametric_calculator.nemenyi_test(groups)
        elif test_type == "conover":
            result = nonparametric_calculator.conover_test(groups, p_adjust=p_adjust)
        else:
            return Response({"error": f"Unknown post-hoc test type: {test_type}"}, status=status.HTTP_400_BAD_REQUEST)

        logger.info(f"Post-hoc test ({test_type}) completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "results": result.to_dict(),
                "precision": precision_of_an_answer.DOUBLE,
                "method": f"post_hoc_{test_type}",
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error in post-hoc test: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@guardian_scope.not_assessed_view("effect_size")
@api_view(["POST"])
@permission_classes([AllowAny])
def nonparametric_effect_sizes(request):
    """
    Calculate effect sizes for non-parametric tests with 50 decimal precision.

    Expected JSON payload:
    {
        "test_type": "mann_whitney",
        "data": {
            "group1": [1, 2, 3],
            "group2": [4, 5, 6]
        }
    }
    """
    try:
        # Apply parameter adapter for flexibility
        data = adapt_nonparametric_params(request.data, request.data)

        # Validate required parameters
        if "test_type" not in data or "data" not in data:
            return Response(
                {"error": "Missing required parameters: test_type and data"}, status=status.HTTP_400_BAD_REQUEST
            )

        test_type = data.get("test_type")
        test_data = data.get("data")

        # Calculate effect size based on test type
        if test_type == "mann_whitney":
            group1 = np.array(test_data.get("group1"))
            group2 = np.array(test_data.get("group2"))
            result = nonparametric_calculator.rank_biserial_correlation(group1, group2)
        elif test_type == "kruskal_wallis":
            groups = [np.array(g) for g in test_data.get("groups")]
            result = nonparametric_calculator.epsilon_squared(groups)
        elif test_type == "friedman":
            measurements = np.array(test_data.get("measurements"))
            result = nonparametric_calculator.kendalls_w(measurements)
        else:
            return Response(
                {"error": f"Unknown test type for effect size: {test_type}"}, status=status.HTTP_400_BAD_REQUEST
            )

        logger.info(f"Effect size calculation completed for user {request.user.id}")

        return Response(
            {
                "success": True,
                "results": result.to_dict(),
                "precision": precision_of_an_answer.FIFTY_DIGITS,
                "method": f"effect_size_{test_type}",
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Error calculating effect size: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
