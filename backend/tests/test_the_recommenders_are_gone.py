"""The two modules that recommended a test from a test of the data are gone.

Version 1.2.0 had a module that took a set of values, ran a normality test on them and recommended a
t-test or its rank counterpart by the outcome (core/automatic_test_selector.py, served at
/api/v1/stats/recommend/). No page called the route; the profiler of an upload ran the module and
returned what it said under "recommendations". The module, its route and that call are gone.

A second module (core/test_recommender.py) ranked tests for an uploaded table by normality and variance tests of its
columns. Three routes under /api/test-recommender/ served it, and no page called them. They are gone with it.
"""
import importlib
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.test import APITestCase

BACKEND = Path(settings.BASE_DIR)
ROOT = BACKEND.parent
HERE = Path(__file__).name


def sources(folder, pattern):
    return [path for path in folder.rglob(pattern)
            if "node_modules" not in path.parts and "__pycache__" not in path.parts and path.name != HERE]


class TheFirstRecommenderIsGoneTest(SimpleTestCase):
    def test_its_route_does_not_exist(self):
        with self.assertRaises(Resolver404):
            resolve("/api/v1/stats/recommend/")

    def test_its_module_does_not_exist_and_nothing_names_it(self):
        self.assertFalse((BACKEND / "core/automatic_test_selector.py").exists())
        with self.assertRaises(ImportError):
            importlib.import_module("core.automatic_test_selector")
        naming = [str(path.relative_to(BACKEND)) for path in sources(BACKEND, "*.py")
                  if re.search(r"automatic_test_selector|AutomaticTestSelector", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])

    def test_no_file_of_the_client_names_the_route(self):
        client = ROOT / "frontend/src"
        naming = [str(path.relative_to(client)) for pattern in ("*.js", "*.jsx") for path in sources(client, pattern)
                  if re.search(r"stats/recommend|getTestRecommendation\b", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])

    def test_the_release_notes_say_so(self):
        notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.assertIn("`POST /api/v1/stats/recommend/` is removed, with the module behind it.", notes)
        self.assertIn("keeps the key `recommendations`, which that module filled: it is an empty list now", notes)
        self.assertIn('With `"auto_select": true` among its options it used to run normality tests and an outlier rule', notes)
        self.assertIn('Such a request is answered 400 now: "This route does not choose a correlation method from the data."', notes)


class TheSecondRecommenderIsGoneTest(SimpleTestCase):
    """core/test_recommender.py ranked tests for an uploaded table by normality and variance tests of its columns.
    It was served by three routes under /api/test-recommender/, which no page called. A fourth route uploaded the
    table for them and kept it in the cache for an hour; with nothing left to read the table back, it is gone too."""

    GONE = ("check-assumptions", "recommend", "run-test", "upload-data")

    def test_its_four_routes_do_not_exist(self):
        from django.urls import get_resolver

        for name in self.GONE:
            with self.assertRaises(Resolver404, msg=name):
                resolve(f"/api/test-recommender/{name}/")
        # no address of the family is left, under any name

        def addresses(patterns, prefix=""):
            for pattern in patterns:
                here = prefix + str(pattern.pattern)
                if hasattr(pattern, "url_patterns"):
                    yield from addresses(pattern.url_patterns, here)
                else:
                    yield here

        every = list(addresses(get_resolver().url_patterns))
        self.assertGreater(len(every), 400)
        self.assertEqual([address for address in every if "recommender" in address], [])

    def test_no_code_keeps_an_uploaded_table_in_the_cache(self):
        # the upload kept the whole table under "data_<id>" for an hour, and the three routes read it back
        keeping = [str(path.relative_to(BACKEND)) for path in sources(BACKEND, "*.py")
                   if "tests" not in path.relative_to(BACKEND).parts
                   and re.search(r"""cache\.(set|get)\(f?["']data_""", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(keeping, [])

    def test_its_modules_do_not_exist_and_nothing_imports_them(self):
        for module in ("core.test_recommender", "core.test_recommender_scenarios", "core.services.profiling_service",
                       "core.api.views", "core.api.serializers", "core.api.urls"):
            self.assertFalse((BACKEND / (module.replace(".", "/") + ".py")).exists(), module)
            with self.assertRaises(ImportError, msg=module):
                importlib.import_module(module)
        importing = [str(path.relative_to(BACKEND)) for path in sources(BACKEND, "*.py")
                     if re.search(r"^\s*(from|import)\s+[\w.]*(test_recommender|profiling_service)\b|TestRecommendationEngine",
                                  path.read_text(encoding="utf-8", errors="replace"), re.M)]
        self.assertEqual(importing, [])

    def test_its_views_and_serializers_are_gone(self):
        from core import api_views, serializers

        for name in ("AssumptionCheckView", "TestRecommendationView", "TestExecutionView"):
            self.assertFalse(hasattr(api_views, name), name)
        for name in ("AssumptionCheckRequestSerializer", "TestRecommendationRequestSerializer", "TestExecutionRequestSerializer",
                     "AssumptionResultSerializer", "RecommendedTestSerializer", "TestResultSerializer"):
            self.assertFalse(hasattr(serializers, name), name)
        self.assertFalse(hasattr(api_views, "DataUploadView"))
        for name in ("DataUploadSerializer", "VariableInfoSerializer", "DataSummarySerializer"):
            self.assertFalse(hasattr(serializers, name), name)

    def test_no_file_of_the_client_names_an_address_of_the_family(self):
        client = ROOT / "frontend/src"
        naming = [str(path.relative_to(client)) for pattern in ("*.js", "*.jsx") for path in sources(client, pattern)
                  if "test-recommender" in path.read_text(encoding="utf-8", errors="replace")]
        self.assertEqual(naming, [])

    def test_no_file_of_the_client_names_it(self):
        client = ROOT / "frontend/src"
        self.assertFalse((client / "components/TestRecommender").exists())
        self.assertFalse((client / "store/slices/testRecommenderSlice.js").exists())
        naming = [str(path.relative_to(client)) for pattern in ("*.js", "*.jsx") for path in sources(client, pattern)
                  if re.search(r"test-recommender/(check-assumptions|recommend|run-test)|testRecommender|TestRecommenderWorkbench",
                               path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])

    def test_the_seeds_of_the_reproducibility_bundle_keep_their_places(self):
        # The name of the module is the label of a seed. Taking it out of the list would give every module after
        # it another seed for the same master seed.
        from core.reproducibility.seed_manager import SeedManager

        source = (BACKEND / "core/reproducibility/seed_manager.py").read_text(encoding="utf-8")
        self.assertRegex(source, r'"sklearn",\n(\s+"torch",[^\n]*\n\s+"tensorflow",[^\n]*\n\s+#[^\n]*\n)?\s+"test_recommender",\n\s+"power_analysis",')
        self.assertTrue(callable(SeedManager))
        bundle = (BACKEND / "core/reproducibility/bundle.py").read_text(encoding="utf-8")
        self.assertRegex(bundle, r'"sklearn",\n\s+"test_recommender",\n\s+"power_analysis",')

    def test_the_release_notes_say_so(self):
        notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        for name in self.GONE:
            self.assertIn(f"`POST /api/test-recommender/{name}/`", notes)
        self.assertIn("The three routes are removed, with the module behind them.", notes)
        self.assertIn("The route that uploaded a table for them, `POST /api/test-recommender/upload-data/`, is removed as well. It kept "
                      "the whole table in the cache for up to one hour, for a caller who was signed in; nothing read the table back any "
                      "more, and no page called the route. The privacy page no longer has the sentence on it.", notes)
        self.assertNotIn("is unchanged", notes[notes.index("**The second recommender of a test.**"):notes.index("## The tests that the profile")])
        self.assertNotIn("Tests of assumptions on request", notes)


class TheClientNamesNoTestFromANormalityCheckTest(SimpleTestCase):
    """services/GuardianService.js had a function, called by nothing, that asked for a normality check of a column
    and named parametric tests when it passed and rank tests when it did not."""

    def test_the_function_is_gone_and_nothing_names_it(self):
        client = ROOT / "frontend/src"
        naming = [str(path.relative_to(client)) for pattern in ("*.js", "*.jsx") for path in sources(client, pattern)
                  if re.search(r"autoDetectTests|suggested_category", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])
        service = (client / "services/GuardianService.js").read_text(encoding="utf-8")
        self.assertNotIn("suggested_tests", service)
        self.assertNotRegex(service, r"is_normal\s*\?")
        # the two requests it made are still there for the pages that make them
        self.assertIn("async checkNormality(", service)
        self.assertIn("async detectOutliers(", service)


@override_settings(SECURE_SSL_REDIRECT=False)
class TheProfileOfAnUploadTest(APITestCase):
    VALUES = {"group": ["a"] * 12 + ["b"] * 12,
              "value": [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.8, 4.7, 6.1,
                        6.9, 7.4, 6.6, 7.8, 7.1, 6.8, 7.5, 7.0, 7.3, 6.7, 7.9, 7.2]}

    def test_the_answer_keeps_the_key_and_the_list_is_empty(self):
        response = self.client.post("/api/v1/autonomous/profile/", {"data": self.VALUES}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        self.assertEqual(answer["recommendations"], [])
        # the profile itself is as it was: the questions it infers and the variables it describes
        self.assertTrue(answer["inferred_questions"])
        self.assertEqual(set(answer["variables"]), {"group", "value"})


@override_settings(SECURE_SSL_REDIRECT=False)
class TheCorrelationRouteTest(APITestCase):
    """The route computed Pearson's, Spearman's or Kendall's correlation as named, and with "auto_select" it chose one
    of the three from normality tests and an outlier rule on the two columns. It does not choose any more."""

    X = [1.2, 2.3, 2.9, 4.1, 5.2, 6.1, 6.8, 8.3, 9.1, 10.4, 11.0, 12.6]
    Y = [2.0, 2.9, 4.2, 4.8, 6.5, 6.9, 8.4, 9.0, 10.8, 11.1, 12.9, 13.2]

    def _post(self, **extra):
        response = self.client.post("/api/v1/stats/correlation/", {"x": self.X, "y": self.Y, **extra}, format="json")
        return response.status_code, response.json()

    def test_correlation_auto_select_is_refused(self):
        for method in ("pearson", "spearman", "kendall"):
            status, answer = self._post(method=method, options={"auto_select": True})
            self.assertEqual(status, 400, answer)
            self.assertEqual(answer, {"error": "This route does not choose a correlation method from the data. Name one in "
                                               '"method": pearson, spearman or kendall.'})
        status, answer = self._post(method="auto")
        self.assertEqual(status, 400, answer)

    def test_each_of_the_three_methods_is_computed_as_it_is_named(self):
        for method in ("pearson", "spearman", "kendall"):
            for options in ({}, {"auto_select": False}):
                status, answer = self._post(method=method, options=options)
                self.assertEqual(status, 200, answer)
                self.assertEqual(answer["method"], method)
                for gone in ("recommendation", "all_results", "comparison"):
                    self.assertNotIn(gone, answer)
        status, answer = self._post()
        self.assertEqual((status, answer["method"]), (200, "pearson"))

    def test_the_functions_that_chose_are_gone(self):
        from core import hp_correlation_comprehensive as module

        for name in ("auto_correlation", "recommend_correlation_test", "analyze_distribution", "_test_normality"):
            self.assertFalse(hasattr(module.HighPrecisionCorrelation, name), name)
        self.assertEqual([kind.value for kind in module.CorrelationType], ["pearson", "spearman", "kendall"])
        self.assertFalse(hasattr(module, "TestRecommendation"))
