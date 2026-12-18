"""
The p-value of a repeated-measures ANOVA is the Greenhouse-Geisser corrected one, in every case.

The route of this test (POST /api/v1/stats/anova/ with anova_type "repeated_measures") used to run
Mauchly's test of sphericity and let it choose the p-value to report: the uncorrected one when the
test passed, the corrected one when it did not. A preliminary test chose the p-value. The test it
used (pingouin 0.5) also dropped small eigenvalues by an absolute limit, so the same scores written
in another unit could pass or fail it; and when it could not be computed, sphericity was recorded
as met, with W = 1.

No test of sphericity is made now. The corrected p-value is `p_value`; the uncorrected one is kept
for the record under its own name. The computation is the engine's
(core.services.cascade_engine.rm_anova_greenhouse_geisser): one place for the platform.
"""

import ast
import inspect
import json
import textwrap
from pathlib import Path

import numpy as np
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from scipy import linalg, stats

from core import hp_anova_comprehensive
from core.hp_anova_comprehensive import HighPrecisionANOVA
from core.services import cascade_engine
from tests.saved_answers import differences

URL = "/api/v1/stats/anova/"
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "repeated-measures-test"}}


def by_contrasts(conditions):
    """F, the Greenhouse-Geisser epsilon and the two p-values, computed another way than the
    platform does: the sums of squares by subtraction from the total, and epsilon from the
    covariance of orthonormal contrasts (Box's formula) where the platform centres the covariance
    matrix twice."""
    y = np.column_stack([np.asarray(c, float) for c in conditions])
    n, k = y.shape
    grand = y.mean()
    ss_conditions = n * ((y.mean(axis=0) - grand) ** 2).sum()
    ss_error = ((y - grand) ** 2).sum() - k * ((y.mean(axis=1) - grand) ** 2).sum() - ss_conditions
    df1, df2 = k - 1, (k - 1) * (n - 1)
    f = (ss_conditions / df1) / (ss_error / df2)
    contrasts = linalg.helmert(k)                       # k - 1 orthonormal rows, each summing to zero
    m = contrasts @ np.cov(y, rowvar=False) @ contrasts.T
    epsilon = min(1.0, max(float(np.trace(m) ** 2 / (df1 * np.trace(m @ m))), 1.0 / df1))
    return f, epsilon, float(stats.f.sf(f, df1 * epsilon, df2 * epsilon)), float(stats.f.sf(f, df1, df2))


def spherical(rng, n, k):
    """Conditions whose differences all have one variance: a subject effect and independent noise of one size."""
    subject = rng.normal(0, 2, n)
    return [subject + rng.normal(0.4 * c, 1.0, n) for c in range(k)]


def not_spherical(rng, n, k):
    """Conditions with very different spreads, the later ones built on the earlier: far from sphericity."""
    subject = rng.normal(0, 2, n)
    conditions = [subject + rng.normal(0, 0.2, n)]
    for c in range(1, k):
        conditions.append(conditions[-1] + rng.normal(0.4, 0.3 * 3 ** c, n))
    return conditions


class TheFunctionTest(SimpleTestCase):
    def setUp(self):
        self.calc = HighPrecisionANOVA(precision=50)
        self.rng = np.random.default_rng(2911)

    def test_the_p_value_is_the_greenhouse_geisser_one_in_every_case(self):
        epsilons = []
        for make in (spherical, not_spherical):
            for n, k in ((12, 4), (8, 3), (20, 5)):
                conditions = make(self.rng, n, k)
                out = self.calc.repeated_measures_anova(conditions)
                f, epsilon, corrected, uncorrected = by_contrasts(conditions)
                self.assertAlmostEqual(out["f_statistic"], f, delta=1e-9 * abs(f))
                self.assertAlmostEqual(out["greenhouse_geisser"]["epsilon"], epsilon, delta=1e-10)
                self.assertAlmostEqual(out["p_value"], corrected, delta=1e-9 * corrected)
                self.assertAlmostEqual(out["p_value_without_correction"], uncorrected, delta=1e-9 * uncorrected)
                self.assertEqual(out["p_value"], out["greenhouse_geisser"]["p_value"])
                self.assertEqual(out["p_value_method"], "Greenhouse-Geisser corrected")
                epsilons.append((make.__name__, epsilon))
        # the two kinds of data are what their names say (every epsilon of the second kind is below every epsilon of
        # the first), and the corrected p-value was reported for both
        self.assertLess(max(e for name, e in epsilons if name == "not_spherical"),
                        min(e for name, e in epsilons if name == "spherical"))

    def test_the_response_is_unchanged_when_the_data_are_multiplied_by_0_01(self):
        # The pretest that used to choose the p-value read these scores differently in another unit.
        conditions = not_spherical(self.rng, 15, 4)
        out = self.calc.repeated_measures_anova(conditions)
        for unit in (0.01, 10.0, 1000.0):
            other = self.calc.repeated_measures_anova([c * unit for c in conditions])
            self.assertEqual(set(other), set(out))
            for key in ("f_statistic", "p_value", "p_value_without_correction", "generalized_eta_squared"):
                self.assertAlmostEqual(other[key], out[key], delta=1e-9 * abs(out[key]), msg=(unit, key))
            self.assertAlmostEqual(other["greenhouse_geisser"]["epsilon"], out["greenhouse_geisser"]["epsilon"], delta=1e-12)
            for key in ("n_subjects", "n_conditions", "df_between", "df_within", "p_value_method"):
                self.assertEqual(other[key], out[key])

    def test_two_conditions_need_no_correction(self):
        conditions = spherical(self.rng, 10, 2)
        out = self.calc.repeated_measures_anova(conditions)
        self.assertEqual(out["greenhouse_geisser"]["epsilon"], 1.0)
        self.assertEqual(out["p_value"], out["p_value_without_correction"])
        # and it is the paired t-test of the two conditions
        paired = stats.ttest_rel(conditions[0], conditions[1])
        self.assertAlmostEqual(out["p_value"], float(paired.pvalue), delta=1e-10)

    def test_conditions_that_differ_by_a_constant_in_every_subject_are_refused(self):
        base = np.arange(6.0)
        with self.assertRaises(ValueError) as refused:
            self.calc.repeated_measures_anova([base, base + 1.0, base + 3.0])
        self.assertIn("no residual variation", str(refused.exception))

    def test_it_is_the_engine_s_computation(self):
        conditions = not_spherical(self.rng, 9, 3)
        out = self.calc.repeated_measures_anova(conditions)
        engine = cascade_engine.rm_anova_greenhouse_geisser([np.asarray(c, float) for c in conditions])
        self.assertEqual((out["f_statistic"], out["p_value"], out["p_value_without_correction"], out["greenhouse_geisser"]["epsilon"]),
                         (engine["F"], engine["p_value"], engine["p_uncorrected"], engine["epsilon"]))


class NoTestOfSphericityIsMadeTest(SimpleTestCase):
    def setUp(self):
        self.source = textwrap.dedent(inspect.getsource(HighPrecisionANOVA.repeated_measures_anova))
        self.tree = ast.parse(self.source)

    def test_the_function_runs_no_sphericity_test_and_has_no_except_that_records_one_as_met(self):
        names = {node.attr for node in ast.walk(self.tree) if isinstance(node, ast.Attribute)}
        names |= {node.id for node in ast.walk(self.tree) if isinstance(node, ast.Name)}
        self.assertFalse(names & {"sphericity", "pingouin", "pg", "rm_anova", "mauchly"})
        handlers = [node for node in ast.walk(self.tree) if isinstance(node, ast.ExceptHandler)]
        # one handler: the statistic that is not defined becomes the refusal of the request
        self.assertEqual([ast.unparse(handler.type) for handler in handlers], ["GuardianExecutionError"])
        calls = [node.func.id for node in ast.walk(self.tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        self.assertEqual(calls.count("rm_anova_greenhouse_geisser"), 1)

    def test_the_module_does_not_use_pingouin(self):
        module = ast.parse(Path(hp_anova_comprehensive.__file__).read_text(encoding="utf-8"))
        imported = {alias.name for node in ast.walk(module) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        self.assertNotIn("pingouin", imported)

    def test_the_answer_has_no_field_of_the_choice(self):
        out = HighPrecisionANOVA(precision=50).repeated_measures_anova(spherical(np.random.default_rng(1), 8, 3))
        for gone in ("sphericity", "recommended_p_value", "recommended_p_basis", "partial_eta_squared"):
            self.assertNotIn(gone, out)

    def test_the_two_older_implementations_that_choose_by_sphericity_are_reached_by_no_route(self):
        # Two more repeated-measures functions exist in the backend, and both let a sphericity test decide what is
        # reported (core/services/anova/advanced_anova_service.py, core/services/analytics/statistical/
        # advanced_statistical_analysis.py). No route calls them. This test fails on the day one does.
        backend = Path(settings.BASE_DIR)
        callers = []
        for path in list((backend / "api").rglob("*.py")) + [backend / "core" / "api_views.py"]:
            text = path.read_text(encoding="utf-8")
            if "AdvancedStatisticalAnalysisService" in text or "_run_repeated_measures_anova" in text:
                callers.append(path.name)
            if "AdvancedANOVAService" in text and "repeated_measures_anova" in text:
                callers.append(path.name)
        self.assertEqual(callers, [])
        calls = [str(path.relative_to(backend)) for path in backend.rglob("*.py")
                 if "/tests/" not in str(path) and not path.name.startswith("test_") and ".repeated_measures_anova(" in path.read_text(encoding="utf-8")]
        self.assertEqual(calls, ["api/v1/views.py"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)
class TheRouteTest(TestCase):
    def post(self, conditions):
        body = {"anova_type": "repeated_measures", "groups": [[float(v) for v in c] for c in conditions]}
        response = self.client.post(URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_the_answer_of_the_route(self):
        conditions = not_spherical(np.random.default_rng(7), 12, 4)
        status, answer = self.post(conditions)
        self.assertEqual(status, 200, answer)
        result = answer["high_precision_result"]
        f, epsilon, corrected, uncorrected = by_contrasts(conditions)
        self.assertAlmostEqual(result["p_value"], corrected, delta=1e-9 * corrected)
        self.assertAlmostEqual(result["p_value_without_correction"], uncorrected, delta=1e-9 * uncorrected)
        self.assertEqual(result["p_value_method"], "Greenhouse-Geisser corrected")
        self.assertNotIn("recommended_p_value", json.dumps(answer))
        self.assertNotIn("sphericity", result)

    def test_an_answer_cached_before_the_change_is_not_served(self):
        # The route keeps its answers for an hour under a key made of the request body and a version.
        # The answer to an unchanged body changed, so the version did: an entry written by the code
        # of version 1.2.0 (version 6) is not found by this code.
        from api.v1.cache_utils import CACHE_SCHEMA_VERSION, generate_cache_key

        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 7)
        body = {"anova_type": "repeated_measures", "groups": [[1.0, 2.0], [2.0, 4.0]]}
        self.assertNotEqual(generate_cache_key("HighPrecisionANOVAView.post", body),
                            generate_cache_key("HighPrecisionANOVAView.post", body, version=6))

    def test_data_on_which_the_statistic_is_not_defined_are_refused(self):
        base = np.arange(6.0)
        status, answer = self.post([base, base + 1.0, base + 3.0])
        self.assertEqual(status, 422, answer)
        self.assertIn("no residual variation", answer["message"])

    def test_five_hundred_random_requests(self):
        """Whether the conditions are close to sphericity or far from it, the p-value that is
        reported first is the corrected one."""
        rng = np.random.default_rng(1811)
        seen = {"spherical": [], "not_spherical": []}
        for request in range(500):
            make = spherical if request % 2 == 0 else not_spherical
            n, k = int(rng.integers(5, 16)), int(rng.integers(3, 6))
            conditions = make(rng, n, k)
            status, answer = self.post(conditions)
            self.assertEqual(status, 200, answer)
            result = answer["high_precision_result"]
            _f, epsilon, corrected, uncorrected = by_contrasts(conditions)
            self.assertEqual(result["p_value_method"], "Greenhouse-Geisser corrected")
            self.assertAlmostEqual(result["p_value"], corrected, delta=1e-8 * corrected + 1e-300)
            self.assertAlmostEqual(result["p_value_without_correction"], uncorrected, delta=1e-8 * uncorrected + 1e-300)
            seen[make.__name__].append(epsilon)
        self.assertEqual((len(seen["spherical"]), len(seen["not_spherical"])), (250, 250))
        # the two halves are different kinds of data
        self.assertGreater(float(np.median(seen["spherical"])), float(np.median(seen["not_spherical"])) + 0.2)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)
class TheDesignThatIsComputedIsTheDesignThatWasAskedForTest(TestCase):
    """An unknown type of ANOVA used to be answered with a one-way ANOVA of independent groups, and
    so was a request to the route named after repeated measures that left the type out."""

    GENERAL, REPEATED, MANOVA = URL, "/api/v1/anova/repeated-measures/", "/api/v1/multivariate/manova/"

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.conditions = not_spherical(np.random.default_rng(3), 8, 3)
        self.groups = [[float(v) for v in c] for c in self.conditions]

    def post(self, url, **body):
        response = self.client.post(url, data=json.dumps({"groups": self.groups, **body}), content_type="application/json")
        return response.status_code, response.json()

    def test_a_type_the_route_does_not_know_is_refused(self):
        for name in ("repeated_measures_anova", "welch", "three_way", "friedman"):
            with self.subTest(anova_type=name):
                status, answer = self.post(self.GENERAL, anova_type=name)
                self.assertEqual(status, 400, answer)
                self.assertIn("is not a type of ANOVA this route computes", json.dumps(answer))
                self.assertIn("one_way, welch_anova, one_way_anova, two_way, repeated_measures, manova", json.dumps(answer))
                self.assertNotIn("high_precision_result", answer)

    def test_the_other_spellings_of_repeated_measures_are_still_read(self):
        _f, _epsilon, corrected, _uncorrected = by_contrasts(self.conditions)
        for name in ("repeated_measures", "rm", "repeated", "repeated-measures", "Repeated_Measures"):
            with self.subTest(anova_type=name):
                status, answer = self.post(self.GENERAL, anova_type=name)
                self.assertEqual(status, 200, answer)
                self.assertEqual(answer["high_precision_result"]["anova_type"], "repeated_measures")
                self.assertAlmostEqual(answer["high_precision_result"]["p_value"], corrected, delta=1e-9 * corrected)

    def test_the_general_route_computes_a_one_way_anova_when_no_type_is_named(self):
        status, answer = self.post(self.GENERAL)
        self.assertEqual((status, answer["anova_type"]), (200, "one_way"))

    def test_the_route_named_after_repeated_measures_computes_repeated_measures_only(self):
        # the same body, answered (and cached) by the general route as a one-way ANOVA first
        self.assertEqual(self.post(self.GENERAL)[1]["anova_type"], "one_way")
        status, answer = self.post(self.REPEATED)
        self.assertEqual(status, 400, answer)
        self.assertIn("This route computes the repeated_measures design only", json.dumps(answer))
        self.assertNotIn("high_precision_result", answer)
        for other in ("one_way", "two_way", "manova"):
            self.assertEqual(self.post(self.REPEATED, anova_type=other)[0], 400, other)
        _f, _epsilon, corrected, _uncorrected = by_contrasts(self.conditions)
        for name in ("repeated_measures", "rm"):
            status, answer = self.post(self.REPEATED, anova_type=name)
            self.assertEqual(status, 200, answer)
            self.assertEqual(answer["high_precision_result"]["p_value_method"], "Greenhouse-Geisser corrected")
            self.assertAlmostEqual(answer["high_precision_result"]["p_value"], corrected, delta=1e-9 * corrected)

    def test_the_route_named_after_manova_computes_manova_only(self):
        status, answer = self.post(self.MANOVA)
        self.assertEqual(status, 400, answer)
        self.assertIn("This route computes the manova design only", json.dumps(answer))
        self.assertEqual(self.post(self.MANOVA, anova_type="repeated_measures")[0], 400)

    def test_the_two_routes_are_the_routes_of_the_url_configuration(self):
        from django.urls import resolve

        from api.v1.views import HighPrecisionANOVAView

        self.assertIsNone(HighPrecisionANOVAView.route_anova_type)
        found = {url: resolve(url).func.view_initkwargs.get("route_anova_type") for url in (self.GENERAL, self.REPEATED, self.MANOVA)}
        self.assertEqual(found, {self.GENERAL: None, self.REPEATED: "repeated_measures", self.MANOVA: "manova"})


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)
class ThePageAndTheServerTest(TestCase):
    """The tests of /modules/anova render an answer that was captured from the route
    (frontend/src/modules/__tests__/fixtures/repeatedMeasuresAnswer.json). It is the server's answer still."""

    SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def test_the_captured_request_gets_the_captured_result(self):
        captured = json.loads((self.SRC / "modules/__tests__/fixtures/repeatedMeasuresAnswer.json").read_text(encoding="utf-8"))
        response = self.client.post(URL, data=json.dumps(captured["request"]), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        # number by number: the last digits of a float differ between two processors
        self.assertEqual(differences(response.json()["high_precision_result"], captured["answer"]["high_precision_result"]), [])
        # the fixture is of the kind the page's tests need: the two p-values differ
        result = captured["answer"]["high_precision_result"]
        self.assertGreater(result["p_value"], result["p_value_without_correction"])

    def test_the_page_shows_no_p_value_chosen_by_a_sphericity_test(self):
        for name in ("modules/ANOVACompleteModule.jsx", "modules/anovaResultAdapter.js"):
            source = (self.SRC / name).read_text(encoding="utf-8")
            for gone in ("recommended_p_value", "recommended_p_basis", "mauchly", "Mauchly", "assumption_met", "p (recommended)",
                         "p (uncorrected)"):
                self.assertNotIn(gone, source, name)
        page = (self.SRC / "modules/ANOVACompleteModule.jsx").read_text(encoding="utf-8")
        for shown in ("results.p_value_method", "results.p_value_without_correction", "results.generalized_eta_squared"):
            self.assertIn(shown, page)
        self.assertIn("{anovaResults?.design === 'repeated_measures' && !doesNotRun(guardianReport) && <RepeatedMeasuresResults results={anovaResults} />}", page)
