"""The Anderson-Darling p-value is computed in one place, and its smallest value is reported as a bound.

Above 5,000 values the backend computes the Anderson-Darling statistic where it computes Shapiro-Wilk for a
smaller sample. scipy.stats.anderson returns the statistic and a table of critical values; the p-value comes
from an approximation (core/utils/anderson_darling.py) that returns nothing below 1e-12.

Four places returned that smallest value as the p-value, with nothing that told a reader it was a bound: the
normality endpoint, the profile of a column, the transformation wizard's engine and the assumption service.
A fifth, the residual check of a mixed model, returned 0.05 or 0.10 as the p-value, according to whether the
statistic was above the 5% critical value. For a strongly skewed set of residuals the answer then read
"normal: false" next to "No significant deviation from normality".

One helper (core/utils/normality_statistic.py) computes the statistic on centred and scaled values, takes the
p-value from the approximation and says whether it is a bound. Every answer carries that statement, and a
sentence writes the bound "p < 1e-12". The last tests here keep the p-value in that one place.
"""
import ast
import math
import types
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router
from core.utils import normality_statistic as helper
from core.utils.anderson_darling import anderson_pvalue_continuous

BACKEND = Path(settings.BASE_DIR)
SCORES = stats.norm.ppf((np.arange(1, 6001) - 0.5) / 6000)
STRONGLY_SKEWED = np.exp(SCORES * 0.5)       # its p-value is at the smallest value of the approximation
MILDLY_SKEWED = np.exp(SCORES * 0.06)        # rejected, with a p-value above that smallest value
NORMAL = SCORES.copy()
FLOOR = helper.ANDERSON_DARLING_SMALLEST_P


class TheHelperTest(SimpleTestCase):
    def test_the_statistic_is_scipy_s(self):
        for x in (STRONGLY_SKEWED, MILDLY_SKEWED, NORMAL):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                expected = float(stats.anderson(x, dist="norm").statistic)
            self.assertLess(abs(helper.anderson_darling(x).statistic - expected), 1e-9 * max(expected, 1.0))

    def test_the_unit_of_measurement_does_not_matter(self):
        # Handed the values as they are, scipy.stats.anderson returns an infinite statistic for this sample in
        # units of 1e-200 (the variance underflows) and one a thousand times too large in units of 1e200.
        at_one = helper.anderson_darling(MILDLY_SKEWED)
        for unit in (1e-200, 1e-150, 1e-25, 1e-20, 1e20, 1e150, 1e200):
            with self.subTest(unit=unit):
                scaled = helper.anderson_darling(MILDLY_SKEWED * unit)
                self.assertLess(abs(scaled.statistic - at_one.statistic), 1e-9)
                self.assertLess(abs(scaled.pvalue - at_one.pvalue), 1e-9 * at_one.pvalue)
        shifted = helper.anderson_darling(MILDLY_SKEWED + 1e6)
        self.assertLess(abs(shifted.statistic - at_one.statistic), 1e-6)

    def test_the_p_value_is_the_approximation_s(self):
        for x in (STRONGLY_SKEWED, MILDLY_SKEWED, NORMAL):
            result = helper.anderson_darling(x)
            self.assertEqual(result.pvalue, anderson_pvalue_continuous(result.statistic, x.size))

    def test_at_the_smallest_value_the_p_value_is_a_bound(self):
        strong = helper.anderson_darling(STRONGLY_SKEWED)
        self.assertEqual((strong.pvalue, strong.p_is_upper_bound), (FLOOR, True))
        mild = helper.anderson_darling(MILDLY_SKEWED)
        self.assertGreater(mild.pvalue, FLOOR)
        self.assertLess(mild.pvalue, 0.001)
        self.assertIs(mild.p_is_upper_bound, False)
        normal = helper.anderson_darling(NORMAL)
        self.assertGreater(normal.pvalue, 0.99)
        self.assertIs(normal.p_is_upper_bound, False)

    def test_a_statistic_that_is_not_a_number_has_no_p_value(self):
        # It came back as the smallest p-value there is: every comparison of the approximation is
        # false for it, and the last branch returns 0, which is then raised to 1e-12.
        self.assertTrue(math.isnan(anderson_pvalue_continuous(float("nan"), 6000)))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            result = helper.anderson_darling(np.append(MILDLY_SKEWED, np.nan))
        self.assertTrue(math.isnan(result.statistic))
        self.assertTrue(math.isnan(result.pvalue))
        self.assertIs(result.p_is_upper_bound, False)

    def test_the_table_of_critical_values_is_scipy_s(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            expected = stats.anderson((MILDLY_SKEWED - np.median(MILDLY_SKEWED)) / np.ptp(MILDLY_SKEWED), dist="norm")
        result = helper.anderson_darling(MILDLY_SKEWED)
        self.assertEqual(result.significance_level, tuple(float(v) for v in expected.significance_level))
        self.assertEqual(result.critical_values, tuple(float(v) for v in expected.critical_values))
        self.assertEqual(len(result.critical_values), 5)

    def test_no_warning_reaches_the_caller(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            helper.anderson_darling(MILDLY_SKEWED)

    def test_shapiro_wilk_up_to_5000_values_and_anderson_darling_above(self):
        self.assertEqual(helper.SHAPIRO_WILK_LARGEST_N, 5000)
        self.assertEqual(helper.normality_test_for(5000), ("Shapiro-Wilk", "W"))
        self.assertEqual(helper.normality_test_for(5001), ("Anderson-Darling", "A²"))
        at_the_limit = helper.normality_statistic(STRONGLY_SKEWED[:5000])
        self.assertEqual((at_the_limit.test, at_the_limit.symbol, at_the_limit.p_is_upper_bound), ("Shapiro-Wilk", "W", False))
        self.assertTrue(0.0 < at_the_limit.statistic < 1.0)
        above = helper.normality_statistic(STRONGLY_SKEWED[:5001])
        self.assertEqual((above.test, above.symbol, above.p_is_upper_bound), ("Anderson-Darling", "A²", True))
        self.assertGreater(above.statistic, 1.0)
        self.assertEqual(above.pvalue, FLOOR)

    def test_the_words(self):
        self.assertEqual(helper.p_clause(FLOOR, True), "p < 1e-12")
        self.assertEqual(helper.p_text(FLOOR, True), "< 1e-12")
        self.assertEqual(helper.p_clause(FLOOR, False), "p = 1.00e-12")
        self.assertEqual(helper.p_clause(0.0312), "p = 0.0312")
        self.assertEqual(helper.p_clause(0.0), "p < 2.2e-16")

    def test_the_router_computes_the_same(self):
        self.assertEqual(router.SHAPIRO_WILK_LARGEST_N, helper.SHAPIRO_WILK_LARGEST_N)
        self.assertEqual(router.ANDERSON_DARLING_SMALLEST_P, FLOOR)
        for n in (3, 5000, 5001, 100000):
            self.assertEqual(router._normality_test_for(n), helper.normality_test_for(n))
        for x in (STRONGLY_SKEWED, MILDLY_SKEWED):
            statistic, p = router._shapiro(x)
            result = helper.anderson_darling(x)
            self.assertEqual((statistic, p), (result.statistic, result.pvalue))
        self.assertEqual(router._normality_p_text("Anderson-Darling", FLOOR), helper.p_clause(FLOOR, True))


class TheApproximationTest(SimpleTestCase):
    """The numbers that the documentation of core/utils/anderson_darling.py states."""

    LARGE = 10 ** 12        # a sample so large that the modification for its size changes nothing these tests can see

    def test_the_two_ends(self):
        self.assertEqual(round(anderson_pvalue_continuous(0.0, self.LARGE), 7), 0.9999985)
        self.assertGreater(anderson_pvalue_continuous(5.153, self.LARGE), FLOOR)
        for statistic in (5.154, 12.99, 13.0, 500.0, float("inf")):
            self.assertEqual(anderson_pvalue_continuous(statistic, self.LARGE), FLOOR)
        self.assertEqual(FLOOR, 1e-12)

    def test_the_pieces_do_not_meet_exactly(self):
        def step(joint):
            return anderson_pvalue_continuous(joint + 1e-9, self.LARGE) - anderson_pvalue_continuous(joint - 1e-9, self.LARGE)

        self.assertEqual([round(step(joint), 4) for joint in (0.2, 0.34, 0.6)], [-0.0001, -0.0033, 0.0025])
        for inside_a_piece in (0.1, 0.27, 0.47, 0.9, 3.0):
            self.assertLess(step(inside_a_piece), 0.0)
            self.assertGreater(step(inside_a_piece), -1e-7)

    def test_the_modification_for_the_sample_size(self):
        def third_piece(a_star):
            return math.exp(0.9177 - 4.279 * a_star - 1.38 * a_star * a_star)

        for n in (8, 20, 5001):
            self.assertAlmostEqual(anderson_pvalue_continuous(0.45, n), third_piece(0.45 * (1 + 0.75 / n + 2.25 / n**2)), places=14)
        self.assertAlmostEqual(anderson_pvalue_continuous(0.45, 7), third_piece(0.45), places=14)      # fewer than 8 values


@override_settings(ALLOWED_HOSTS=["testserver"])
class EveryAnswerSaysWhenThePValueIsABoundTest(SimpleTestCase):
    def _normality(self, values):
        response = Client().post("/api/v1/stats/normality/", {"data": [float(v) for v in values], "alpha": 0.05},
                                 content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_the_normality_endpoint(self):
        answer = self._normality(STRONGLY_SKEWED)
        by_name = {t["name"]: t for t in answer["tests"]}
        self.assertEqual(answer["primary_test"], "Anderson-Darling")
        self.assertEqual(by_name["Anderson-Darling"]["statistic"], helper.anderson_darling(STRONGLY_SKEWED).statistic)
        self.assertEqual(by_name["Anderson-Darling"]["p_value"], FLOOR)
        self.assertIs(by_name["Anderson-Darling"]["p_value_is_upper_bound"], True)
        self.assertIn("gives p < 1e-12,", answer["summary"])
        self.assertNotIn("p = 1e-12", answer["summary"])
        self.assertIsNone(by_name["Shapiro-Wilk"]["p_value"])
        self.assertIsNone(by_name["Shapiro-Wilk"]["p_value_is_upper_bound"])       # not run above 5,000 values
        self.assertEqual(len(by_name["Anderson-Darling"]["critical_values"]), 5)
        for test in answer["tests"]:
            self.assertIn("p_value_is_upper_bound", test, test["name"])

        answer = self._normality(MILDLY_SKEWED)
        anderson = [t for t in answer["tests"] if t["name"] == "Anderson-Darling"][0]
        self.assertIs(anderson["p_value_is_upper_bound"], False)
        self.assertEqual(anderson["p_value"], helper.anderson_darling(MILDLY_SKEWED).pvalue)
        self.assertIn(f"gives {helper.p_clause(anderson['p_value'])},", answer["summary"])

    def test_the_normality_endpoint_changes_test_above_5000_values(self):
        at_the_limit = self._normality(STRONGLY_SKEWED[:5000])
        self.assertEqual(at_the_limit["primary_test"], "Shapiro-Wilk")
        self.assertIsNotNone(at_the_limit["tests"][0]["p_value"])
        above = self._normality(STRONGLY_SKEWED[:5001])
        self.assertEqual(above["primary_test"], "Anderson-Darling")
        self.assertIsNone(above["tests"][0]["p_value"])

    def test_the_normality_endpoint_below_5000_values(self):
        answer = self._normality(STRONGLY_SKEWED[:400])
        self.assertEqual(answer["primary_test"], "Shapiro-Wilk")
        for test in answer["tests"]:
            self.assertIs(test["p_value_is_upper_bound"], test["name"] == "Anderson-Darling", test["name"])
        shapiro = answer["tests"][0]
        self.assertIn(f"gives {helper.p_clause(shapiro['p_value'])},", answer["summary"])
        self.assertNotIn("p = 0,", answer["summary"])

    def test_the_profile_of_a_column(self):
        from core.data_profiler import DataProfiler

        profiler = DataProfiler()
        for values, test, bound in ((STRONGLY_SKEWED, "Anderson-Darling", True), (MILDLY_SKEWED, "Anderson-Darling", False),
                                    (STRONGLY_SKEWED[:5001], "Anderson-Darling", True), (STRONGLY_SKEWED[:5000], "Shapiro-Wilk", False)):
            with self.subTest(n=values.size, test=test):
                profile = profiler.profile_dataset(pd.DataFrame({"x": values}))
                variable = profile.variables["x"]
                expected = helper.normality_statistic(values)
                self.assertEqual(variable.normality_test, test)
                self.assertEqual((variable.normality_test_statistic, variable.normality_p_value), (expected.statistic, expected.pvalue))
                self.assertIs(variable.normality_p_value_is_upper_bound, bound)
                line = [text for text in profiler.generate_report(profile).split("\n") if "Normality" in text][0]
                self.assertEqual(line.strip(), f"Normality ({test}) p-value: {helper.p_text(expected.pvalue, bound)}")
        self.assertEqual(helper.p_text(FLOOR, True), "< 1e-12")

    def test_the_transformation_engine(self):
        from core.guardian.transformation_engine import TransformationEngine

        engine = TransformationEngine()
        suggestion = engine.suggest_transformation(STRONGLY_SKEWED, "normality")
        self.assertEqual((suggestion["normality_test"], suggestion["current_p_value"], suggestion["current_p_value_is_upper_bound"]),
                         ("Anderson-Darling", FLOOR, True))
        suggestion = engine.suggest_transformation(MILDLY_SKEWED, "normality")
        self.assertEqual((suggestion["normality_test"], suggestion["current_p_value_is_upper_bound"]), ("Anderson-Darling", False))
        suggestion = engine.suggest_transformation(STRONGLY_SKEWED[:200], "normality")
        self.assertEqual((suggestion["normality_test"], suggestion["current_p_value_is_upper_bound"]), ("Shapiro-Wilk", False))

        validation = engine.validate_transformation(STRONGLY_SKEWED, np.log(STRONGLY_SKEWED))
        self.assertEqual((validation["normality_test_before"], validation["normality_test_after"]), ("Anderson-Darling", "Anderson-Darling"))
        self.assertEqual((validation["original_p_value"], validation["original_p_value_is_upper_bound"]), (FLOOR, True))
        self.assertIs(validation["transformed_p_value_is_upper_bound"], False)        # the logarithm of this sample is normal
        self.assertGreater(validation["transformed_p_value"], 0.99)
        validation = engine.validate_transformation(NORMAL, np.exp(NORMAL))
        self.assertEqual((validation["original_p_value_is_upper_bound"], validation["transformed_p_value_is_upper_bound"]), (False, True))
        self.assertEqual(validation["transformed_p_value"], FLOOR)

    def test_the_residuals_of_a_mixed_model(self):
        from core.services.mixed_models.diagnostics import residual_diagnostics

        def normality_of(residuals):
            fitted = types.SimpleNamespace(resid=residuals - residuals.mean(), fittedvalues=np.linspace(0.0, 1.0, residuals.size))
            return residual_diagnostics(types.SimpleNamespace(_model_result=fitted))["normality"]

        strong = normality_of(STRONGLY_SKEWED)
        self.assertEqual((strong["test"], strong["p_value"], strong["p_value_is_upper_bound"], strong["normal"]),
                         ("Anderson-Darling", FLOOR, True, False))
        self.assertTrue(strong["interpretation"].startswith("Significant deviation from normality"), strong["interpretation"])

        mild = normality_of(MILDLY_SKEWED)
        expected = helper.anderson_darling(MILDLY_SKEWED - MILDLY_SKEWED.mean())
        self.assertEqual((mild["p_value"], mild["p_value_is_upper_bound"], mild["normal"]), (expected.pvalue, False, False))
        self.assertNotIn(mild["p_value"], (0.05, 0.10))
        self.assertTrue(mild["interpretation"].startswith("Significant deviation from normality"), mild["interpretation"])

        normal = normality_of(NORMAL)
        self.assertEqual((normal["test"], normal["p_value_is_upper_bound"], normal["normal"]), ("Anderson-Darling", False, True))
        self.assertGreater(normal["p_value"], 0.99)
        self.assertEqual(normal["interpretation"], "No significant deviation from normality")

        small = normality_of(STRONGLY_SKEWED[:200])
        self.assertEqual((small["test"], small["p_value_is_upper_bound"]), ("Shapiro-Wilk", False))
        too_few = normality_of(STRONGLY_SKEWED[:10])
        self.assertEqual((too_few["test"], too_few["p_value"], too_few["p_value_is_upper_bound"]), ("Sample too small", None, None))

    def test_the_assumption_service(self):
        from core.services.assumption_service import AssumptionCheckingService

        service = AssumptionCheckingService()
        result = service.check_normality(pd.Series(STRONGLY_SKEWED), method="anderson")
        self.assertEqual((result.p_value, result.details["p_value_is_upper_bound"]), (FLOOR, True))
        self.assertEqual(result.test_statistic, helper.anderson_darling(STRONGLY_SKEWED).statistic)
        result = service.check_normality(pd.Series(MILDLY_SKEWED), method="anderson")
        self.assertIs(result.details["p_value_is_upper_bound"], False)
        result = service.check_normality(pd.Series(STRONGLY_SKEWED[:40]), method="shapiro")
        self.assertIs(result.details["p_value_is_upper_bound"], False)


class TheAndersonDarlingPValueIsComputedInOnePlaceTest(SimpleTestCase):
    # The helper computes the p-value, and the router's normality check calls the helper. Three older modules
    # read SciPy's 5% critical value and return no p-value; they are named here with the number of their
    # calls, so that a new call fails.
    P_VALUE = {"core/utils/normality_statistic.py"}
    # (the correlation module called it once, in the function that chose a method from the data; that function is gone)
    STATISTIC = {"core/utils/normality_statistic.py": 1, "core/assumption_checker.py": 1,
                 "core/comprehensive_visualization_system.py": 1}
    DEFINES_IT = {"core/utils/anderson_darling.py", "core/utils/__init__.py"}

    @staticmethod
    def _uses(path):
        """Lines that call scipy's anderson, and lines that name the approximation of the p-value."""
        tree = ast.parse(path.read_text(encoding="utf-8"))
        statistic, p_value = [], []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
                if name == "anderson":
                    statistic.append(node.lineno)
            if isinstance(node, ast.Name) and node.id == "anderson_pvalue_continuous":
                p_value.append(node.lineno)
            elif isinstance(node, ast.Attribute) and node.attr == "anderson_pvalue_continuous":
                p_value.append(node.lineno)
            elif isinstance(node, ast.alias) and node.name == "anderson_pvalue_continuous":
                p_value.append(node.lineno)
        return statistic, p_value

    def _source_files(self):
        for path in BACKEND.rglob("*.py"):
            parts = set(path.relative_to(BACKEND).parts)
            if parts & {"tests", "migrations", "node_modules", "staticfiles"} or any(p.startswith(".") or "venv" in p for p in parts):
                continue
            if path.name.startswith("test_") or path.name == "tests.py":
                continue
            yield path.relative_to(BACKEND).as_posix(), path

    def test_only_the_helper_computes_the_p_value(self):
        statistic, p_value = {}, {}
        for rel, path in self._source_files():
            calls, names = self._uses(path)
            if calls:
                statistic[rel] = len(calls)
            if names and rel not in self.DEFINES_IT:
                p_value[rel] = names
        self.assertEqual(set(p_value), self.P_VALUE,
                         "the Anderson-Darling p-value is computed outside core.utils.normality_statistic.anderson_darling: "
                         f"{ {k: v for k, v in p_value.items() if k not in self.P_VALUE} }")
        self.assertEqual(statistic, self.STATISTIC,
                         "scipy.stats.anderson is called in a new place; use core.utils.normality_statistic.anderson_darling")

    def test_the_scan_finds_a_direct_call(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            for text, expected in (
                ("from scipy import stats\nr = stats.anderson(x, dist='norm')\n", ([2], [])),
                ("from scipy.stats import anderson\nr = anderson(x)\n", ([2], [])),
                ("from core.utils.anderson_darling import anderson_pvalue_continuous\np = anderson_pvalue_continuous(a, n)\n", ([], [1, 2])),
                ("import core.utils.anderson_darling as ad\np = ad.anderson_pvalue_continuous(a, n)\n", ([], [2])),
                ("from core.utils.normality_statistic import anderson_darling\nr = anderson_darling(x)\n", ([], [])),
            ):
                path = Path(folder) / "example.py"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self._uses(path), expected, text)
