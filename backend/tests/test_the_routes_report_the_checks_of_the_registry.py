"""Under "check_assumptions" a route reports the checks of the registry, as the engine decides them.

Four routes compute a procedure of Guardian's registry and report checks of the assumptions in their own answer: the
t-test, the one-way ANOVA, the correlation and the regression. Until version 1.3.0 parts of those checks were rules of
the routes: the regression route answered "linearity": true for every request, which nothing computed, and graded the
rest by the Durbin-Watson statistic outside 1.5 to 2.5, a Breusch-Pagan and a Jarque-Bera p-value below 0.05, a variance
inflation factor above 10 and Cook's distance above 4/n; the correlation route called a value an outlier beyond 1.5
interquartile ranges and checked the normality of both variables for the rank correlations too; the t-test route ran
Shapiro-Wilk on each sample of a paired request, where the registry checks the differences, and had a check of the
sample size that the registry does not have. One set of rules: each of these is now the check of the registry for the
test that runs, taken from the engine's decision, with the grade of Guardian's report.

The route of the correlation also asked Guardian for a whole report before it computed, pictures and all, and used of
it only whether the test is stopped; it asks the engine for its decision, and the report is made for a stop.
"""
import csv
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from scipy import stats

from core.guardian.guardian_core import GuardianCore
from core.hp_regression_comprehensive import HighPrecisionRegression

ROOT = Path(settings.BASE_DIR).parent
A = [4.1, 5.3, 4.8, 6.0, 5.5, 4.9, 5.1, 6.2, 5.8, 4.7, 5.0, 5.6]
B = [6.9, 7.4, 6.1, 8.3, 7.7, 6.6, 7.0, 9.1, 7.9, 6.4, 7.2, 18.0]
C = [5.9, 6.4, 6.6, 7.3, 6.7, 6.1, 7.4, 8.1, 6.9, 6.2, 7.0, 7.7]
#: the name under which Guardian's report lists a check, where it is not the name of the route's answer
REPORTED_AS = {"residual_normality": "normality"}
OLD_KEYS = ("normality_data1", "normality_data2", "sample_size", "normality_group_1", "x_normality", "y_normality", "x_outliers", "y_outliers")


def mtcars(*names):
    with open(ROOT / "paper/replication/data/r_datasets/mtcars.csv", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return [[float(row[name]) for row in rows] for name in names]


def of_the_report(data, test_type, **declared):
    """assumption -> (result, p-value) of Guardian's own report for the same data."""
    report = GuardianCore().check(data=data, test_type=test_type, **declared)
    return {entry.assumption: (entry.result, entry.p_value) for entry in report.audit_trail}


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "checks-of-the-registry"}})
class TheRoutesReportTheChecksOfTheRegistryTest(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, url, **body):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def held_to_the_report(self, check, reported):
        result, p_value = reported
        self.assertEqual(check["status"], {"pass": "satisfied", "violation": "violated"}.get(result, "not_evaluated"))
        if p_value is None:
            self.assertIsNone(check["p_value"])
        else:
            self.assertAlmostEqual(check["p_value"], p_value, delta=1e-12)

    def test_the_t_test_of_two_samples(self):
        answer = self.post("/api/v1/stats/ttest/", test_type="two_sample", data1=A, data2=B, options={"check_assumptions": True})["assumptions"]
        self.assertEqual(sorted(answer), ["equal_variance", "normality", "outliers"])
        report = of_the_report({"a": A, "b": B}, "t_test")
        self.held_to_the_report(answer["normality"], report["normality"])
        self.assertEqual((answer["normality"]["test_name"], answer["normality"]["severity"]), ("Shapiro-Wilk", "critical"))
        self.assertAlmostEqual(answer["normality"]["p_value"], stats.shapiro(B).pvalue, delta=1e-12)      # the smaller of the two samples
        self.assertIs(answer["normality"]["is_met"], False)
        for old in OLD_KEYS:
            self.assertNotIn(old, answer)

    def test_a_paired_request_is_checked_on_the_differences(self):
        answer = self.post("/api/v1/stats/ttest/", test_type="paired", data1=A, data2=B, options={"check_assumptions": True})["assumptions"]
        self.assertEqual(sorted(answer), ["normality", "outliers"])
        differences = [a - b for a, b in zip(A, B)]
        self.assertAlmostEqual(answer["normality"]["p_value"], stats.shapiro(differences).pvalue, delta=1e-12)
        self.assertEqual(answer["normality"]["assumption"], "normality_of_differences")
        self.assertIn("in the differences", answer["normality"]["message"])
        # the two samples themselves, which the route used to test, give other p-values
        self.assertNotAlmostEqual(stats.shapiro(A).pvalue, stats.shapiro(differences).pvalue, delta=1e-6)

    def test_a_sample_without_a_finding_is_met_and_carries_no_grade(self):
        answer = self.post("/api/v1/stats/ttest/", test_type="one_sample", data1=A, mu=5, options={"check_assumptions": True})["assumptions"]
        self.assertEqual((answer["normality"]["status"], answer["normality"]["is_met"], answer["normality"]["severity"]), ("satisfied", True, None))

    def test_the_one_way_anova(self):
        answer = self.post("/api/v1/stats/anova/", anova_type="one_way", groups=[A, B, C], options={"check_assumptions": True})["assumptions"]
        self.assertEqual(sorted(answer), ["homogeneity", "normality", "outliers", "sample_sizes"])
        self.held_to_the_report(answer["normality"], of_the_report([A, B, C], "anova")["normality"])
        self.assertEqual(answer["normality"]["severity"], "critical")
        # a design that is no one-way design keeps the check of the route, and says so by its keys
        other = self.post("/api/v1/stats/anova/", anova_type="repeated_measures", groups=[A, B, C], options={"check_assumptions": True})["assumptions"]
        self.assertIn("normality_group_1", other)
        self.assertNotIn("normality", other)

    def test_the_correlations(self):
        wt, mpg = mtcars("wt", "mpg")
        answer = self.post("/api/v1/stats/correlation/", x=wt, y=mpg, method="pearson", options={"check_assumptions": True})["assumptions"]
        self.assertEqual(sorted(answer), ["linearity", "normality", "outliers"])
        report = of_the_report([wt, mpg], "pearson")
        for name in ("normality", "linearity", "outliers"):
            self.held_to_the_report(answer[name], report[name])
        self.assertEqual(answer["outliers"]["test_name"], "Largest studentized residual (Grubbs' test)")
        self.assertEqual((answer["linearity"]["status"], answer["linearity"]["severity"]), ("violated", "warning"))
        for old in OLD_KEYS:
            self.assertNotIn(old, answer)
        # a rank correlation: the registry asks neither normality nor a check for a far value of it
        for method in ("spearman", "kendall"):
            ranked = self.post("/api/v1/stats/correlation/", x=wt, y=mpg, method=method, options={"check_assumptions": True})["assumptions"]
            self.assertEqual(list(ranked), ["monotonic_relationship"])
            self.assertEqual((ranked["monotonic_relationship"]["status"], ranked["monotonic_relationship"]["is_met"]), ("not_evaluated", None))
            self.assertIn("no diagnostic", ranked["monotonic_relationship"]["message"])

    def test_the_regression_of_mtcars_gets_the_values_of_r(self):
        mpg, wt, hp = mtcars("mpg", "wt", "hp")
        answer = self.post("/api/v1/regression/", type="simple_linear", X=wt, y=mpg)
        checks = answer["assumptions"]
        self.assertEqual(sorted(checks), ["homoscedasticity", "independence", "linearity", "residual_normality", "serial_independence"])
        # what R 4.4.1 printed for the same fit (paper/replication/r/mtcars_regression_checks.R)
        printed = dict(line.rsplit(None, 1) for line in (ROOT / "paper/replication/r/mtcars_regression_checks.out.txt").read_text(
            encoding="utf-8").splitlines() if line.endswith(tuple("0123456789")) and "df," not in line and "  " in line)
        for name, line in (("residual_normality", "Shapiro-Wilk p, residuals of mpg ~ wt"), ("homoscedasticity", "Breusch-Pagan (Koenker) p, mpg ~ wt"),
                           ("linearity", "squared term p, mpg ~ wt")):
            in_r = float(printed[line.strip()] if line in printed else next(value for key, value in printed.items() if key.strip() == line))
            self.assertAlmostEqual(checks[name]["p_value"], in_r, delta=5e-5 * max(in_r, 1e-3) + 1e-7, msg=name)
        report = of_the_report([mpg, wt], "linear_regression")
        for name in checks:
            self.held_to_the_report(checks[name], report[REPORTED_AS.get(name, name)])
        self.assertEqual(answer["assumptions_met"], {"independence": None, "linearity": False, "homoscedasticity": True,
                                                     "residual_normality": True, "serial_independence": None})
        for old in ("normality", "no_multicollinearity", "no_influential_outliers"):
            self.assertNotIn(old, answer["assumptions_met"])
        # the flags and the warnings that the route set by rules of its own are gone for least squares; the numbers stay.
        # (For these 32 rows, which nobody declared to be in order, it answered "Autocorrelation detected in residuals", from a
        # Durbin-Watson statistic of 1.25, beside the registry's "the lag-1 check does not apply".)
        diagnostics = answer["diagnostics"]
        self.assertIsNone(diagnostics["autocorrelation"]["detected"])
        self.assertIsNone(diagnostics["heteroscedasticity"]["detected"])
        self.assertIsNone(diagnostics["normality"]["violated"])
        self.assertAlmostEqual(float(diagnostics["autocorrelation"]["durbin_watson"]), 1.2517, delta=5e-4)
        said = json.dumps(answer.get("interpretation") or {})
        for gone in ("Autocorrelation detected", "Heteroscedasticity detected", "may not be normally"):
            self.assertNotIn(gone, said)
        # two predictors: the outcome on both
        two = self.post("/api/v1/regression/", type="multiple_linear", X=[[w, h] for w, h in zip(wt, hp)], y=mpg)
        report = of_the_report([mpg, wt, hp], "linear_regression")
        for name in two["assumptions"]:
            self.held_to_the_report(two["assumptions"][name], report[REPORTED_AS.get(name, name)])
        self.assertIn("columns 2 to 3", two["assumptions"]["homoscedasticity"]["message"])
        self.assertEqual(two["assumptions_met"]["residual_normality"], False)

    def test_a_straight_line_is_not_said_to_be_met_where_nothing_checks_it(self):
        mpg, wt, hp = mtcars("mpg", "wt", "hp")
        # exactly linear data: the registry's check finds nothing, and says so from a computation
        x = [float(i) for i in range(1, 21)]
        y = [2.0 + 3.0 * value + (0.01 if i % 2 else -0.01) for i, value in enumerate(x)]
        straight = self.post("/api/v1/regression/", type="simple_linear", X=x, y=y)
        self.assertIs(straight["assumptions_met"]["linearity"], True)
        self.assertEqual(straight["assumptions"]["linearity"]["test_name"], "F test of a squared term")
        # a kind of regression that is no procedure of the registry: no flag for linearity that nothing computed
        nothing_found = mock.Mock(autocorrelation_detected=False, heteroscedasticity_detected=False, normality_violated=False,
                                  multicollinearity_detected=False, influential_points=[])
        flags = HighPrecisionRegression()._check_assumptions(nothing_found)
        self.assertIsNone(flags["linearity"])
        ridge = self.post("/api/v1/regression/", type="ridge", X=[[w, h] for w, h in zip(wt, hp)], y=mpg)
        self.assertNotIn("assumptions", ridge)
        self.assertIsNot((ridge.get("assumptions_met") or {}).get("linearity"), True)

    def test_a_regression_of_few_rows_is_answered_500_as_the_list_of_known_issues_says(self):
        """Not repaired: the route fits the model again on parts of the rows. The entry of KNOWN_ISSUES.md gives the sizes."""
        import numpy as np

        known = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.assertIn("Status 500, with an empty message or one of the arithmetic, also answers a regression that has few rows for its "
                      "predictors: up to 4 rows with one or two predictors, and up to 9 rows with three", known)
        rng = np.random.default_rng(5)
        for predictors, rows, expected in ((1, 4, 500), (1, 5, 200), (2, 4, 500), (2, 5, 200), (3, 9, 500), (3, 10, 200)):
            x = rng.normal(size=(rows, predictors)).round(3)
            y = (x.sum(axis=1) + rng.normal(size=rows)).round(3)
            body = {"type": "simple_linear" if predictors == 1 else "multiple_linear",
                    "X": x[:, 0].tolist() if predictors == 1 else x.tolist(), "y": y.tolist()}
            cache.clear()
            response = self.client.post("/api/v1/regression/", json.dumps(body), content_type="application/json")
            self.assertEqual(response.status_code, expected, (predictors, rows))
            if expected == 500:
                self.assertEqual(list(response.json()), ["error"])

    def test_the_example_of_the_api_document_for_a_multiple_regression_is_answered(self):
        """The example was a request that the route answered 400 (three fields it does not read, and two rows)."""
        import re

        document = (ROOT / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        example = document[document.index("#### Example: Multiple Regression"):]
        body = json.loads(re.search(r"POST /api/v1/regression/multiple/\n(\{.*?\n\})\n" + chr(96) * 3, example, re.S).group(1))
        self.assertEqual(sorted(body), ["X", "type", "y"])
        answer = self.post("/api/v1/regression/multiple/", **body)
        self.assertEqual(sorted(answer["coefficients"]), ["X1", "X2", "X3"])
        self.assertEqual(sorted(answer["assumptions"]), ["homoscedasticity", "independence", "linearity", "residual_normality", "serial_independence"])
        for name in ("linearity", "homoscedasticity", "residual_normality"):
            self.assertIsNotNone(answer["assumptions"][name]["p_value"], name)

    def test_the_two_sections_of_the_additional_file_say_it_in_the_same_words(self):
        import importlib.util
        import sys

        folder = ROOT / "paper" / "replication"
        sys.path.insert(0, str(folder))
        scripts = {}
        for name in ("routes_that_ask_guardian", "s1_5_from_the_benchmark"):
            spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
            scripts[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(scripts[name])
        sentence = scripts["routes_that_ask_guardian"].IN_THEIR_OWN_ANSWER
        self.assertEqual(scripts["s1_5_from_the_benchmark"].IN_THEIR_OWN_ANSWER, sentence)
        additional = (ROOT / "paper/bmc_bioinformatics/additional_file_1.md").read_text(encoding="utf-8")
        self.assertEqual(additional.count(sentence), 2)
        s15 = additional[additional.index("## S1.5 Performance benchmarks"):additional.index("## S1.6 ")]
        self.assertIn('The condition "guardian" is a request with the option ' + chr(96) + "check_assumptions" + chr(96) + ", and no request to Guardian. "
                      "The 13 routes that compute a procedure of the registry and do not ask Guardian themselves are listed in section S1.1.4. "
                      + sentence, s15)
        self.assertIn("They stop no test, read no declaration of the unit of analysis and make no report of Guardian.", sentence)
        known = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.assertIn("report each check of the registry as Guardian's engine decides it, with its severity. They stop no test and make no report "
                      "of Guardian.", known)

    def test_the_correlation_route_makes_a_report_only_for_a_stop(self):
        wt, mpg = mtcars("wt", "mpg")
        with mock.patch.object(GuardianCore, "report_and_context", side_effect=AssertionError("a report was made")) as made:
            for method in ("pearson", "spearman", "kendall"):
                self.post("/api/v1/stats/correlation/", x=wt, y=mpg, method=method, options={"check_assumptions": False})
            self.assertEqual(made.call_count, 0)
        # a variable of one value is stopped, with Guardian's report in the answer
        stopped = self.client.post("/api/v1/stats/correlation/", json.dumps({"x": [3.0] * 12, "y": A, "method": "pearson"}), content_type="application/json")
        self.assertEqual(stopped.status_code, 422, stopped.content[:300])
        self.assertIn("guardian", stopped.json())
