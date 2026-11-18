"""Shapiro-Wilk does not depend on the unit of measurement, wherever the backend calls it.

SciPy's Shapiro-Wilk code returns W = 1, p = 1 when the range of the data is below 1e-19 (SciPy 1.11.3 and
1.17.1). A skewed sample recorded in small units was therefore reported as normal by every place that handed
its values to scipy.stats.shapiro as they were: the assumption block of the t-test and ANOVA endpoints, the
normality endpoint, the test recommender, the data profile, the control-chart helper and others.

One helper (core/utils/normality_statistic.py) centres and scales the values first. The Guardian router has
its own function, which does the same. No other file calls scipy.stats.shapiro, and the last test here keeps
it so.
"""
import ast
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router
from core.utils.normality_statistic import shapiro_wilk

BACKEND = Path(settings.BASE_DIR)
SKEWED = np.array([1.0, 1.1, 1.2, 1.3, 1.5, 1.8, 2.4, 3.9, 7.5, 19.0, 44.0, 120.0])
SECOND = SKEWED[::-1] * 1.3 + 0.5
SMALL = 1e-25           # the range of SKEWED * SMALL is far below 1e-19
ALLOWED = {"core/utils/normality_statistic.py", "core/guardian/router.py"}


class TheHelperTest(SimpleTestCase):
    def setUp(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.w, self.p = (float(v) for v in stats.shapiro(SKEWED))

    def test_at_ordinary_scale_it_is_scipy_s_answer(self):
        w, p = shapiro_wilk(SKEWED)
        self.assertLess(self.w, 0.6)
        self.assertLess(abs(w - self.w), 1e-9)
        self.assertLess(abs(p - self.p), 1e-9 * self.p + 1e-15)
        normal = stats.norm.ppf((np.arange(1, 31) - 0.5) / 30)
        self.assertLess(abs(shapiro_wilk(normal)[0] - stats.shapiro(normal)[0]), 1e-9)

    def test_the_unit_and_the_origin_do_not_matter(self):
        for unit in (1e-10, 1e-19, 1e-20, 1e-25, 1e-30, 1e-45, 2.0 ** -120, 1e20, 1e44):
            with self.subTest(unit=unit):
                w, p = shapiro_wilk(SKEWED * unit)
                self.assertLess(abs(w - self.w), 1e-6 * self.w)
                self.assertLess(abs(p - self.p), 1e-4 * self.p)
        self.assertLess(abs(shapiro_wilk(SKEWED + 1e6)[0] - self.w), 1e-6 * self.w)

    def test_it_takes_what_scipy_takes_and_returns_what_scipy_returns(self):
        for values in (list(SKEWED), tuple(SKEWED), pd.Series(SKEWED), SKEWED.reshape(3, 4)):
            w, p = shapiro_wilk(values)
            self.assertLess(abs(w - self.w), 1e-9)
        result = shapiro_wilk(SKEWED)
        self.assertLess(abs(result.statistic - self.w), 1e-9)
        self.assertLess(abs(result.pvalue - self.p), 1e-9 * self.p + 1e-15)

    def test_values_that_cannot_be_scaled_are_scipy_s_to_answer(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            constant, with_nan, two_values = [5.0, 5.0, 5.0, 5.0], [1.0, 2.0, float("nan"), 4.0], [1.0, 2.0]
            for values in (constant, with_nan, two_values):
                # whatever SciPy answers for these (it differs between versions), the helper answers the same
                try:
                    expected = np.asarray(stats.shapiro(values), dtype=float)
                except ValueError as error:
                    with self.assertRaisesRegex(ValueError, str(error)[:20]):
                        shapiro_wilk(values)
                    continue
                np.testing.assert_array_equal(np.asarray(shapiro_wilk(values), dtype=float), expected)

    def test_the_router_s_function_gives_the_same_statistic(self):
        for unit in (1.0, SMALL, 1e30):
            w, p = router._shapiro(SKEWED * unit)
            self.assertLess(abs(w - float(shapiro_wilk(SKEWED * unit)[0])), 1e-12)
            self.assertLess(abs(p - float(shapiro_wilk(SKEWED * unit)[1])), 1e-15)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ThePlacesThatCallItTest(SimpleTestCase):
    """A skewed sample is reported as not normal in small units too."""

    def post(self, url, body):
        return Client().post(url, body, content_type="application/json")

    def test_the_assumption_block_of_the_t_test_endpoint(self):
        for unit in (1.0, SMALL):
            with self.subTest(unit=unit):
                response = self.post("/api/v1/stats/ttest/", {"test_type": "two_sample", "data1": list(SKEWED * unit),
                                                              "data2": list(SECOND * unit)})
                self.assertEqual(response.status_code, 200, response.content[:300])
                normality = response.json()["assumptions"]["normality_data1"]
                self.assertIs(normality["is_met"], False)
                self.assertLess(abs(normality["test_statistic"] - 0.5411089), 1e-6)

    def test_the_assumption_block_of_the_anova_endpoint(self):
        for unit in (1.0, SMALL):
            with self.subTest(unit=unit):
                response = self.post("/api/v1/stats/anova/", {"anova_type": "one_way", "groups": [
                    list(SKEWED * unit), list(SECOND * unit), list(SKEWED * 2.0 * unit)]})
                self.assertEqual(response.status_code, 200, response.content[:300])
                self.assertIs(response.json()["assumptions"]["normality_group_1"]["is_met"], False)

    def test_the_normality_endpoint_does_not_call_small_values_identical(self):
        at_one = self.post("/api/v1/stats/normality/", {"data": list(SKEWED)}).json()
        small = self.post("/api/v1/stats/normality/", {"data": list(SKEWED * SMALL)}).json()
        self.assertIs(at_one["is_normal"], False)
        self.assertIs(small["is_normal"], False)
        self.assertNotIn("identical", small["summary"])
        w = {t["name"]: t["statistic"] for t in small["tests"]}["Shapiro-Wilk"]
        self.assertLess(abs(w - {t["name"]: t["statistic"] for t in at_one["tests"]}["Shapiro-Wilk"]), 1e-6)
        # a sample that is constant is still said to be constant, with its mean
        constant = self.post("/api/v1/stats/normality/", {"data": [2.5e-20] * 8}).json()
        self.assertIsNone(constant["is_normal"])
        self.assertEqual((constant["tests"], constant["descriptives"]["mean"]), ([], 2.5e-20))
        noisy = self.post("/api/v1/stats/normality/", {"data": [0.1 + 0.2, 0.3, 0.3, 0.1 + 0.2, 0.3, 0.3]}).json()
        self.assertIsNone(noisy["is_normal"])

    def test_the_functions_that_decide_or_describe(self):
        from core.assumption_checker import AssumptionChecker
        from core.automatic_test_selector import AutomaticTestSelector
        from core.comprehensive_visualization_system import ComprehensiveVisualizationSystem
        from core.data_profiler import DataProfiler
        from core.guardian.transformation_engine import TransformationEngine
        from core.hp_correlation_comprehensive import HighPrecisionCorrelation
        from core.services.assumption_service import AssumptionCheckingService
        from probability_distributions.services.distribution_service import DistributionService
        from sqc_analysis.services.utils_service import is_normal

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for unit in (1.0, SMALL):
                x = SKEWED * unit
                with self.subTest(unit=unit):
                    self.assertFalse(AssumptionChecker().check_normality(x, "shapiro").is_met)
                    self.assertFalse(AutomaticTestSelector()._check_normality(x))
                    self.assertFalse(ComprehensiveVisualizationSystem()._check_normality(x)["overall_normal"])
                    self.assertFalse(HighPrecisionCorrelation()._test_normality(x)["is_normal"])
                    self.assertFalse(is_normal(x, 0.05)[0])
                    self.assertLess(DataProfiler().profile_dataset(pd.DataFrame({"x": x})).variables["x"].normality_p_value, 0.001)
                    self.assertLess(TransformationEngine().suggest_transformation(x, "normality")["current_p_value"], 0.001)
                    self.assertFalse(AssumptionCheckingService().check_normality(pd.DataFrame({"x": x}), "x", "shapiro").is_met)
                    fit = DistributionService._fit_single_distribution(x, "NORMAL")
                    self.assertLess(abs(fit["goodness_of_fit"]["sw_statistic"] - 0.5411089), 1e-6)


class NoOtherFileCallsScipyDirectlyTest(SimpleTestCase):
    @staticmethod
    def _calls(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
                if name == "shapiro":
                    found.append(node.lineno)
        return found

    def test_only_the_helper_and_the_router_call_scipy_stats_shapiro(self):
        direct = {}
        for path in BACKEND.rglob("*.py"):
            rel = path.relative_to(BACKEND).as_posix()
            parts = set(path.relative_to(BACKEND).parts)
            if parts & {"tests", "migrations", "node_modules", "staticfiles"} or any(p.startswith(".") or "venv" in p for p in parts):
                continue
            if path.name.startswith("test_") or path.name == "tests.py":
                continue
            lines = self._calls(path)
            if lines:
                direct[rel] = lines
        self.assertEqual(set(direct), ALLOWED,
                         "scipy.stats.shapiro is called directly; use core.utils.normality_statistic.shapiro_wilk: "
                         f"{ {k: v for k, v in direct.items() if k not in ALLOWED} }")

    def test_the_scan_finds_a_direct_call(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            for text, expected in (("from scipy import stats\nw, p = stats.shapiro([1, 2, 3])\n", [2]),
                                   ("from scipy.stats import shapiro\nw, p = shapiro([1, 2, 3])\n", [2]),
                                   ("import scipy\nscipy.stats.shapiro(x)\n", [2]),
                                   ("from core.utils.normality_statistic import shapiro_wilk\nshapiro_wilk(x)\n", [])):
                path = Path(folder) / "example.py"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self._calls(path), expected, text)
