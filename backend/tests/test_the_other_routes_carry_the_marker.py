"""Every route of an analysis outside the registry says "not assessed by Guardian" in its answers.

Guardian has rules for the procedures of its registry. The platform also computes Bayesian tests,
p-curves, mixed models, intraclass correlations, causal estimates, survival curves, meta-analyses,
missing-data tests and imputations, normality tests on request and confidence intervals. None of
them is assessed by Guardian, and every answer of theirs says so under the key "guardian".

Thirteen of these views write the marker themselves (core.api_views._result_marked_not_assessed).
The others are given one of the forms of core.guardian.scope. The first test walks the URL
configuration, so a route added to one of these families without the marker fails it.

These are the families that carried the marker first. tests/test_every_route_is_sorted.py sorts
every route of the API, these among them, and holds the other routes that carry it.
"""
import inspect
import json

import numpy as np
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import get_resolver
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView

from core import api_views
from core.guardian import procedures, scope

# The families of routes that compute an analysis outside the registry, by the start of their path.
FAMILIES = (
    "api/bayesian/", "api/pcurve/", "api/mixed/", "api/causal/",
    "api/v1/core/causal/", "api/v1/core/mixed/",
    "api/v1/survival/", "api/v1/meta-analysis/", "api/v1/missing-data/",
    "api/v1/stats/normality/", "api/v1/stats/comparison/",
    "api/v1/confidence-intervals/calculate/",
)


def every_route():
    """(path, callback) for every route of the URL configuration; the path without the anchors of its patterns."""
    found = []

    def walk(patterns, prefix):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            else:
                found.append(((prefix + str(pattern.pattern)).replace("^", "").replace("$", ""), pattern.callback))

    walk(get_resolver().url_patterns, "")
    return found


def of_the_families():
    return [(path, callback) for path, callback in every_route() if path.startswith(FAMILIES)]


def writes_the_marker_itself(callback):
    """One of the thirteen views that call the helper in their own code."""
    view = getattr(callback, "view_class", None)
    return bool(view) and view.__module__ == api_views.__name__ and "_result_marked_not_assessed(" in inspect.getsource(view)


class EveryRouteOfTheseAnalysesIsMarkedTest(SimpleTestCase):
    def test_every_route_of_the_families_carries_the_marker(self):
        routes = of_the_families()
        marked = [(path, scope.marked_analysis(callback)) for path, callback in routes if scope.marked_analysis(callback)]
        themselves = [path for path, callback in routes if writes_the_marker_itself(callback)]
        neither = [path for path, callback in routes if not scope.marked_analysis(callback) and not writes_the_marker_itself(callback)]
        self.assertEqual(neither, [])
        both = [path for path, callback in routes if scope.marked_analysis(callback) and writes_the_marker_itself(callback)]
        self.assertEqual(both, [])           # one source of the marker for a view
        self.assertEqual((len(routes), len(marked), len(themselves)), (82, 69, 13))
        # the confidence-interval routes exist twice, with and without a format suffix
        twice = [path for path, _ in routes if "format" in path]
        self.assertEqual((len(twice), len(routes) - len(twice)), (6, 76))

    def test_no_analysis_that_is_marked_is_a_procedure(self):
        for path, callback in of_the_families():
            analysis = scope.marked_analysis(callback)
            if analysis:
                self.assertFalse(scope.is_procedure(analysis), (path, analysis))
        for key in procedures.REGISTRY:
            with self.assertRaisesRegex(ValueError, "is a procedure of the Guardian registry"):
                scope.not_assessed_view(key)

    def test_the_routes_that_compute_a_procedure_are_outside_the_families(self):
        paths = {path for path, _ in every_route()}
        for path in ("api/v1/stats/ttest/", "api/v1/stats/anova/", "api/v1/stats/correlation/", "api/v1/nonparametric/mann-whitney/",
                     "api/v1/nonparametric/wilcoxon/", "api/v1/categorical/chi-square/independence/", "api/guardian/check/",
                     "api/v1/autonomous/cascade/"):
            self.assertIn(path, paths)
            self.assertFalse(path.startswith(FAMILIES), path)


class TheTwoFormsTest(SimpleTestCase):
    """What the mixin and the decorator do to an answer."""

    def _function_view(self, answer, status=200):
        @scope.not_assessed_view("survival")
        @api_view(["POST"])
        @permission_classes([AllowAny])
        def view(request):
            return Response(answer, status=status)

        return view

    def _class_view(self, answer, status=200):
        class View(scope.NotAssessedByGuardianMixin, APIView):
            guardian_analysis = "meta_analysis"
            permission_classes = [AllowAny]

            def post(self, request):
                return Response(answer, status=status)

        return View.as_view()

    def _answer(self, view):
        response = view(APIRequestFactory().post("/", {}, format="json"))
        response.render()
        return response.status_code, json.loads(response.content)

    def test_a_result_gets_the_marker_and_keeps_its_fields(self):
        for build, analysis in ((self._function_view, "survival"), (self._class_view, "meta_analysis")):
            status, body = self._answer(build({"estimate": 1.5, "p_value": 0.2}))
            self.assertEqual(status, 200)
            self.assertEqual(body, {"estimate": 1.5, "p_value": 0.2, **scope.not_assessed(analysis)})
            self.assertEqual(scope.marked_analysis(build({})), analysis)

    def test_an_error_and_a_list_are_left_as_they_are(self):
        for build in (self._function_view, self._class_view):
            self.assertEqual(self._answer(build({"error": "no data"}, status=400)), (400, {"error": "no data"}))
            self.assertEqual(self._answer(build({"error": "it failed"}, status=500)), (500, {"error": "it failed"}))
            self.assertEqual(self._answer(build([1, 2, 3])), (200, [1, 2, 3]))

    def test_nothing_but_the_marker_stands_under_its_key(self):
        for build, analysis in ((self._function_view, "survival"), (self._class_view, "meta_analysis")):
            _, body = self._answer(build({"estimate": 1.5, "guardian": {"assessed": True, "confidence_score": 1.0}}))
            self.assertEqual(body["guardian"], scope.not_assessed(analysis)["guardian"])

    def test_a_procedure_cannot_be_marked(self):
        with self.assertRaisesRegex(ValueError, "is a procedure of the Guardian registry"):
            scope.not_assessed_view("welch_t")
        with self.assertRaisesRegex(ValueError, "is a procedure of the Guardian registry"):
            class Marked(scope.NotAssessedByGuardianMixin, APIView):
                guardian_analysis = "t_test"
        with self.assertRaisesRegex(ValueError, "needs the name of the analysis"):
            class Unnamed(scope.NotAssessedByGuardianMixin, APIView):
                pass
        with self.assertRaisesRegex(ValueError, "needs the name of the analysis"):
            scope.not_assessed_view("  ")

    def test_a_label_without_the_mixin_marks_nothing(self):
        class Labelled(APIView):
            guardian_analysis = "survival"
            permission_classes = [AllowAny]

            def post(self, request):
                return Response({"estimate": 1.5})

        self.assertIsNone(scope.marked_analysis(Labelled.as_view()))
        self.assertEqual(self._answer(Labelled.as_view()), (200, {"estimate": 1.5}))
        # nor does a view that nothing marked
        self.assertIsNone(scope.marked_analysis(api_view(["POST"])(lambda request: Response({}))))

    def test_the_decorator_goes_above_api_view(self):
        with self.assertRaisesRegex(TypeError, "goes above @api_view"):
            @api_view(["POST"])
            @scope.not_assessed_view("survival")
            def view(request):
                return Response({})

    def test_the_mixin_goes_first_among_the_base_classes(self):
        # Behind APIView its finalize_response would never be called. Every marked class has it first.
        for _, callback in of_the_families():
            view = getattr(callback, "cls", None)
            if view is not None and issubclass(view, scope.NotAssessedByGuardianMixin):
                order = view.__mro__
                self.assertLess(order.index(scope.NotAssessedByGuardianMixin), order.index(APIView), view.__name__)


RNG = np.random.default_rng(31)
X = [float(v) for v in RNG.normal(10, 2, 40)]
TREATED = [int(i % 2) for i in range(40)]
AGE = [float(30 + (i * 7) % 25) for i in range(40)]
STUDIES = [{"study_name": f"S{i}", "effect_size": e, "standard_error": s, "subgroup": g}
           for i, (e, s, g) in enumerate([(0.30, 0.10, "a"), (0.42, 0.12, "a"), (0.25, 0.09, "a"),
                                          (0.55, 0.15, "b"), (0.61, 0.11, "b"), (0.48, 0.13, "b")])]
SURVIVAL = [[float(t), int(e), g] for t, e, g in zip(
    [5, 8, 12, 14, 20, 21, 25, 30, 3, 6, 9, 11, 13, 15, 18, 22],
    [1, 1, 0, 1, 1, 0, 1, 1, 1, 1, 1, 0, 1, 1, 1, 0],
    ["a"] * 8 + ["b"] * 8)]
RATINGS = [[9.0, 8.5, 9.2], [6.1, 6.4, 5.9], [7.5, 7.9, 7.4], [4.2, 4.8, 4.4], [8.1, 7.7, 8.3], [5.5, 5.9, 5.2]]

# One request for each family that is open to everybody: (method, path, body).
OPEN = (
    ("post", "/api/v1/survival/kaplan-meier/", {"data": SURVIVAL, "column_names": ["time", "event", "arm"],
                                                 "duration_col": "time", "event_col": "event", "group_col": "arm"}),
    ("get", "/api/v1/survival/availability/", None),
    ("post", "/api/v1/meta-analysis/subgroup/", {"studies": STUDIES}),
    ("post", "/api/v1/missing-data/detect/", {"data": [[1.0, 2.0], [None, 3.0], [4.0, None], [5.0, 6.0], [7.0, 8.0], [2.0, 2.5]]}),
    ("get", "/api/v1/missing-data/info/", None),
    ("post", "/api/v1/stats/normality/", {"data": X, "alpha": 0.05}),
    ("post", "/api/v1/stats/comparison/", {"test_name": "t_test", "data": {"a": X[:20], "b": X[20:]}}),
    ("post", "/api/v1/confidence-intervals/calculate/mean/", {"data": X, "confidence_level": 0.95}),
    ("get", "/api/v1/confidence-intervals/calculate/methods/", None),
    ("post", "/api/v1/core/mixed/icc/", {"data": RATINGS, "icc_type": "ICC(2,1)"}),
    ("post", "/api/v1/core/causal/propensity/", {"data": {"t": TREATED, "age": AGE, "x": X}, "treatment": "t", "covariates": ["age", "x"]}),
    ("post", "/api/v1/core/causal/dag/analyze/", {"edges": [["z", "t"], ["z", "y"], ["t", "y"]], "treatment": "t", "outcome": "y"}),
)
# One request for each family that needs a sign-in.
SIGNED_IN = (
    ("get", "/api/bayesian/priors/", None),
    ("post", "/api/bayesian/interpret/", {"bf10": 4.2}),
    ("post", "/api/pcurve/parse/", {"input_string": "t(28) = 2.45"}),
    ("post", "/api/causal/dag/create/", {"edges": [["z", "t"], ["z", "y"], ["t", "y"]], "exposure": "t", "outcome": "y"}),
    ("post", "/api/bayesian/correlation/", {"x": X[:20], "y": X[20:]}),          # one of the thirteen
)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheAnswersCarryTheMarkerTest(TestCase):
    def _send(self, client, method, path, body):
        if method == "get":
            return client.get(path)
        return client.post(path, body, format="json")

    def _check(self, client, method, path, body):
        response = self._send(client, method, path, body)
        self.assertEqual(response.status_code, 200, (path, response.content[:300]))
        answer = response.json()
        route = next(callback for found, callback in of_the_families()
                     if "/" + found.replace("\\.(?P<format>[a-z0-9]+)/?", "/") == path)
        # the four fields of the marker, and "passed": false for the Python client that is published
        self.assertEqual(set(answer["guardian"]), {"assessed", "status", "analysis", "message", "passed"}, path)
        self.assertIs(answer["guardian"]["passed"], False, path)
        self.assertEqual((answer["guardian"]["assessed"], answer["guardian"]["status"]), (False, "not assessed by Guardian"), path)
        if scope.marked_analysis(route):
            self.assertEqual(answer["guardian"], scope.not_assessed(scope.marked_analysis(route))["guardian"], path)
        for field in scope.GUARDIAN_FIELDS:
            self.assertNotIn(field, answer, path)
        self.assertGreater(len(answer), 1, path)          # the result itself is there
        return answer

    def test_one_route_of_each_open_family(self):
        for method, path, body in OPEN:
            with self.subTest(path=path):
                self._check(APIClient(), method, path, body)
        self.assertEqual({path.split("/")[3] if path.startswith("/api/v1/") else path.split("/")[2] for _, path, _ in OPEN},
                         {"survival", "meta-analysis", "missing-data", "stats", "confidence-intervals", "core"})

    def test_one_route_of_each_family_that_needs_a_sign_in(self):
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(
            username="reader@example.invalid", email="reader@example.invalid", password="unused-pw-123"))
        for method, path, body in SIGNED_IN:
            with self.subTest(path=path):
                self.assertEqual(self._send(APIClient(), method, path, body).status_code, 401)
                self._check(client, method, path, body)

    def test_an_answer_from_the_cache_carries_it_too(self):
        body = {"data": [float(v) for v in np.random.default_rng(77).normal(5, 1, 30)], "alpha": 0.05}
        first = self._check(APIClient(), "post", "/api/v1/stats/normality/", body)
        second = self._check(APIClient(), "post", "/api/v1/stats/normality/", body)
        self.assertEqual(first["guardian"], second["guardian"])

    def test_a_request_that_is_refused_carries_no_marker(self):
        for path, body in (("/api/v1/stats/normality/", {"data": []}), ("/api/v1/meta-analysis/subgroup/", {}),
                           ("/api/v1/core/mixed/icc/", {})):
            response = APIClient().post(path, body, format="json")
            self.assertGreaterEqual(response.status_code, 400, path)
            self.assertNotIn("guardian", response.json(), path)
