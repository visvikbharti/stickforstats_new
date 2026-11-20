"""
The F test of a least-squares fit, as the regression routes report it.

The p-value of the F test is the first p-value of the answer. It was computed as one minus the
distribution function, in double precision: a p-value below about 1e-16 was reported as 0, and
between about 1e-16 and 1e-10 it lost digits, the more the smaller it was. A fit without residual variation was
reported as F = 0 with p = 1. The p-values of the coefficients had been corrected before; the F
test had not.

The p-value is now the upper tail itself, at the working precision of the module, and a model
that has no F test reports none.
"""

import ast
import json
from pathlib import Path

import mpmath
import numpy as np
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from scipy import stats

from core.hp_regression_comprehensive import HighPrecisionRegression

URL = "/api/v1/stats/regression/"
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "regression-f-test"}}
MODULE = Path(settings.BASE_DIR) / "core" / "hp_regression_comprehensive.py"
NOTES = Path(settings.BASE_DIR).parent / "docs" / "RELEASE_NOTES_v1.3.0.md"


def least_squares(columns, y):
    """R squared, F and its degrees of freedom, from the residuals of numpy's least-squares
    solution. Shares no code with the platform's module."""
    y = np.asarray(y, float)
    design = np.column_stack([np.ones(len(y))] + [np.asarray(c, float) for c in columns])
    fitted = design @ np.linalg.lstsq(design, y, rcond=None)[0]
    residual, total = float(((y - fitted) ** 2).sum()), float(((y - y.mean()) ** 2).sum())
    df1, df2 = design.shape[1] - 1, len(y) - design.shape[1]
    return 1 - residual / total, ((total - residual) / df1) / (residual / df2), df1, df2


class TheUpperTailTest(SimpleTestCase):
    def setUp(self):
        self.regression = HighPrecisionRegression(precision=50)

    def test_it_is_the_upper_tail_of_the_f_distribution(self):
        for f in (0.01, 0.5, 1.0, 3.7, 25.0, 400.0, 9000.0):
            for df1, df2 in ((1, 4), (1, 37), (2, 9), (3, 60), (7, 12)):
                with self.subTest(f=f, df1=df1, df2=df2):
                    expected = float(stats.f.sf(f, df1, df2))
                    self.assertAlmostEqual(float(self.regression._f_sf(mpmath.mpf(f), df1, df2)), expected,
                                           delta=1e-10 * expected)

    def test_a_tail_far_below_what_a_double_can_subtract_from_one_is_not_zero(self):
        # F = 9000 on 1 and 37 degrees of freedom: the distribution function is 1.0 in double
        # precision, and one minus it is exactly 0.
        self.assertEqual(1.0 - float(stats.f.cdf(9000.0, 1, 37)), 0.0)
        tail = self.regression._f_sf(mpmath.mpf(9000), 1, 37)
        expected = float(stats.f.sf(9000.0, 1, 37))
        self.assertGreater(expected, 0.0)
        self.assertLess(expected, 1e-40)
        self.assertAlmostEqual(float(tail), expected, delta=1e-10 * expected)
        # and far beyond what a double can hold at all
        beyond = self.regression._f_sf(mpmath.mpf(10) ** 40, 2, 900)
        self.assertGreater(beyond, 0)
        self.assertLess(beyond, mpmath.mpf(10) ** -400)

    def test_the_ends(self):
        self.assertEqual(self.regression._f_sf(mpmath.mpf(0), 2, 9), 1)
        self.assertTrue(mpmath.isnan(self.regression._f_sf(mpmath.mpf(-1), 2, 9)))

    def test_a_model_without_an_f_test_reports_none(self):
        one = mpmath.mpf(1)
        cases = {"no residual variation": (one, 10, 2), "no residual degrees of freedom": (one / 2, 3, 2),
                 "no predictor": (one / 2, 10, 0), "more than every row explains": (one * 2, 10, 2)}
        for what, (r_squared, n, p) in cases.items():
            with self.subTest(what):
                self.assertEqual(self.regression._calculate_f_statistic(r_squared, n, p), (None, None))
        f, p_value = self.regression._calculate_f_statistic(one / 2, 10, 2)
        self.assertAlmostEqual(float(f), 3.5, places=12)                 # (0.5 / 2) / (0.5 / 7)
        self.assertAlmostEqual(float(p_value), float(stats.f.sf(3.5, 2, 7)), places=12)

    def test_no_p_value_of_the_module_is_one_minus_a_distribution_function(self):
        """`1 - cdf(...)` in code (not in a comment), anywhere in the module that the regression
        routes compute with."""
        found = []
        for node in ast.walk(ast.parse(MODULE.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub) and isinstance(node.left, ast.Constant)
                    and node.left.value == 1 and isinstance(node.right, ast.Call)):
                called = node.right.func
                name = called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", "")
                if name.endswith("cdf") or name in ("betainc", "gammainc"):
                    found.append((node.lineno, name))
        self.assertEqual(found, [])
        self.assertNotIn("def _f_cdf", MODULE.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)
class TheRouteTest(TestCase):
    def post(self, kind, X, y):
        body = {"type": kind, "X": X, "y": [float(v) for v in y]}
        response = self.client.post(URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_a_strong_relationship_has_a_p_value_and_it_is_not_zero(self):
        rng = np.random.default_rng(64)
        x = rng.normal(0, 1, 38)
        y = 1 + 40 * x + rng.normal(0, 1, 38)
        status, answer = self.post("simple_linear", x.tolist(), y)
        self.assertEqual(status, 200, answer)
        _r_squared, f, df1, df2 = least_squares([x], y)
        expected = float(stats.f.sf(f, df1, df2))
        self.assertLess(expected, 1e-40)
        reported = mpmath.mpf(answer["statistics"]["f_p_value"])
        self.assertGreater(reported, 0)
        self.assertAlmostEqual(float(reported), expected, delta=1e-9 * expected)
        self.assertAlmostEqual(float(answer["statistics"]["f_statistic"]), f, delta=1e-9 * f)

    def test_with_one_predictor_the_f_test_is_the_test_of_the_slope(self):
        rng = np.random.default_rng(65)
        for slope in (0.0, 0.3, 3.0, 40.0):
            with self.subTest(slope=slope):
                x = rng.normal(0, 1, 25)
                y = 1 + slope * x + rng.normal(0, 1, 25)
                status, answer = self.post("simple_linear", x.tolist(), y)
                self.assertEqual(status, 200, answer)
                of_the_model = mpmath.mpf(answer["statistics"]["f_p_value"])
                of_the_slope = mpmath.mpf(answer["p_values"]["X1"])
                # two computations of the module, equal far beyond double precision
                self.assertLess(abs(of_the_model - of_the_slope), of_the_slope * mpmath.mpf(10) ** -30)
                self.assertAlmostEqual(float(of_the_model), float(stats.linregress(x, y).pvalue),
                                       delta=1e-9 * float(of_the_slope))

    def test_several_predictors(self):
        rng = np.random.default_rng(66)
        for n, effect in ((12, 0.0), (30, 0.5), (60, 6.0)):
            with self.subTest(n=n, effect=effect):
                columns = [rng.normal(0, 1, n) for _ in range(3)]
                y = 2 + effect * columns[0] - effect * columns[2] + rng.normal(0, 1, n)
                status, answer = self.post("multiple_linear", np.column_stack(columns).tolist(), y)
                self.assertEqual(status, 200, answer)
                _r_squared, f, df1, df2 = least_squares(columns, y)
                expected = float(stats.f.sf(f, df1, df2))
                self.assertEqual((df1, df2), (3, n - 4))
                self.assertGreater(float(answer["statistics"]["f_p_value"]), 0.0)
                self.assertAlmostEqual(float(answer["statistics"]["f_p_value"]), expected, delta=1e-9 * expected)

    def test_a_fit_without_residual_variation_reports_no_f_test(self):
        # y is an exact function of the two predictors. F divides by a residual variance of zero.
        rows = [[1, 2], [2, 1], [3, 5], [4, 3], [5, 8], [6, 2]]
        status, answer = self.post("multiple_linear", rows, [1 + 2 * a - b for a, b in rows])
        self.assertEqual(status, 200, answer)
        self.assertEqual(float(answer["metrics"]["r_squared"]), 1.0)
        self.assertEqual(answer["statistics"], {"f_statistic": None, "f_p_value": None})

    def test_an_answer_cached_before_the_change_is_not_served(self):
        # The route keeps its answers for an hour under a key made of the request body and a
        # version. The answer to an unchanged body changed, so the version did: an entry written
        # by the code of version 1.2.0 (version 6) is not found by this code.
        from api.v1.cache_utils import CACHE_SCHEMA_VERSION, generate_cache_key

        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 7)
        body = {"type": "simple_linear", "X": [1.0, 2.0, 4.0], "y": [2.0, 3.0, 7.0]}
        self.assertNotEqual(generate_cache_key("HighPrecisionRegressionView.post", body),
                            generate_cache_key("HighPrecisionRegressionView.post", body, version=6))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)
class TheReleaseNoteTest(TestCase):
    """The section of the release notes on this change, and its example."""

    X = list(range(1, 13))
    Y = [2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9]

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        self.section = text.split("## The F test of a regression\n", 1)[1].split("\n## ", 1)[0]

    def test_the_example(self):
        self.assertIn("x = 1, 2, ..., 12 and y = " + ", ".join(str(v) for v in self.Y), " ".join(self.section.split()))
        response = self.client.post(URL, data=json.dumps({"type": "simple_linear", "X": self.X, "y": self.Y}),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        f, p_value = float(answer["statistics"]["f_statistic"]), float(answer["statistics"]["f_p_value"])
        self.assertIn(f"F = {f:.1f} on 1 and 10 degrees of freedom", self.section)
        self.assertIn(f"It gives {p_value:.1e} now", self.section)
        self.assertAlmostEqual(p_value, float(answer["p_values"]["X1"]), delta=1e-12 * p_value)
        # what the note says the answer gave: one minus the distribution function, in double precision
        from scipy import special

        self.assertEqual(1 - special.betainc(0.5, 5.0, f / (f + 10)), 0.0)
        self.assertIn("with `f_p_value` 0.", self.section)

    def test_the_second_example_which_lost_its_last_digits(self):
        y = [2.9, 3.1, 7.0, 7.2, 10.9, 11.3, 14.8, 15.1, 18.9, 19.2, 22.8, 23.1]
        said = " ".join(self.section.split())
        self.assertIn("with y = " + ", ".join(str(v) for v in y) + " on the same x the answer gave 2.23265900e-10, and it gives "
                      "2.23265894e-10 now.", said)
        self.assertIn("between about 1e-16 and 1e-10 it lost digits, the more the smaller it was.", said)
        response = self.client.post(URL, data=json.dumps({"type": "simple_linear", "X": self.X, "y": y}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        f = float(answer["statistics"]["f_statistic"])
        self.assertEqual((f'{float(answer["statistics"]["f_p_value"]):.8e}', f'{float(answer["p_values"]["X1"]):.8e}'),
                         ("2.23265894e-10", "2.23265894e-10"))
        # what the answer gave: one minus the distribution function, which was computed in double
        # precision and then read from the digits a double prints
        from decimal import Decimal

        from scipy import special

        self.assertEqual(f"{1 - Decimal(repr(float(special.betainc(0.5, 5.0, f / (f + 10))))):.8e}", "2.23265900e-10")

    def test_the_routes_it_names_are_routes_of_the_regression_view(self):
        from django.urls import resolve

        from api.v1.regression_views import HighPrecisionRegressionView

        for path in ("/api/v1/regression/", "/api/v1/stats/regression/"):
            self.assertIn(f"`POST {path}`", self.section)
            self.assertIs(resolve(path).func.view_class, HighPrecisionRegressionView)

    def test_what_it_says_of_a_fit_without_residual_variation(self):
        said = " ".join(self.section.split())
        self.assertIn("the answer said `f_statistic` 0 and `f_p_value` 1", said)
        self.assertIn("Both are null now.", said)
        self.assertIn("Such a request can also end in an error", said)
        # an exact line is such a request
        response = self.client.post(URL, data=json.dumps({"type": "simple_linear", "X": [1, 2, 3, 4, 5, 6], "y": [3, 5, 7, 9, 11, 13]}),
                                    content_type="application/json")
        self.assertGreaterEqual(response.status_code, 400)
