"""A normality answer names the statistic it carries.

Above 5,000 observations the router computes the Anderson-Darling statistic with a continuous p-value
(SciPy's Shapiro-Wilk p-value is not reliable there). The answer still called the test "Shapiro-Wilk" and
printed the statistic as W: a skewed column of 6,000 values was reported with "W = 147.4", and W cannot
exceed 1. The p-value of that branch comes from an approximation that returns nothing below 1e-12, and it
was printed as "p = 1.00e-12".

The older validator, which other analyses still call, named the test of the first violating group next to
the p-value of another, and for data without a violation the largest p-value next to the first group's
statistic.
"""
import json
import warnings

import numpy as np
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router
from core.guardian.guardian_core import GuardianCore, NormalityValidator

DECLARED = {"declared_independent": True, "outcome_type": "continuous"}


def _scores(n):
    return stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n)


def _skewed(n, scale=0.5):
    """Deterministic and skewed: exponentials of normal scores."""
    return np.exp(_scores(n) * scale)


def _scaled(x):
    return (x - np.median(x)) / np.ptp(x)


def _normality(report):
    return next(v for v in report.violations if v.assumption == "normality")


class TheRouterNamesTheTestItComputedTest(SimpleTestCase):
    def setUp(self):
        warnings.simplefilter("ignore")
        self.ctx = router.CheckContext(groups=(), alpha=0.05)

    def outcome_of(self, *samples):
        labels = [f"group {i + 1}" for i in range(len(samples))]
        return router._normality_outcome("normality", list(samples), labels, self.ctx)

    def test_which_test_for_which_size(self):
        self.assertEqual(router._normality_test_for(3), ("Shapiro-Wilk", "W"))
        self.assertEqual(router._normality_test_for(5000), ("Shapiro-Wilk", "W"))
        self.assertEqual(router._normality_test_for(5001), ("Anderson-Darling", "A²"))
        # the function that computes follows the same limit
        x = _skewed(5001)
        self.assertAlmostEqual(router._shapiro(x)[0], float(stats.anderson(_scaled(x), dist="norm").statistic), places=9)
        self.assertAlmostEqual(router._shapiro(x[:5000])[0], float(stats.shapiro(_scaled(x[:5000]))[0]), places=9)

    def test_up_to_5000_values_it_is_shapiro_wilk_and_w(self):
        x = _skewed(5000)
        outcome = self.outcome_of(x)
        self.assertEqual(outcome.diagnostic, "Shapiro-Wilk")
        self.assertAlmostEqual(outcome.statistic, float(stats.shapiro(_scaled(x))[0]), places=9)
        self.assertLessEqual(outcome.statistic, 1.0)
        self.assertIn(f"(W = {outcome.statistic:.4f}, p = ", outcome.message)
        self.assertEqual(outcome.details["per_sample"]["group 1"]["test"], "Shapiro-Wilk")

    def test_above_5000_values_it_is_anderson_darling_and_says_so(self):
        for n in (5001, 6000, 20000):
            with self.subTest(n=n):
                x = _skewed(n)
                outcome = self.outcome_of(x)
                self.assertEqual(outcome.diagnostic, "Anderson-Darling")
                self.assertAlmostEqual(outcome.statistic, float(stats.anderson(_scaled(x), dist="norm").statistic), places=6)
                self.assertGreater(outcome.statistic, 1.0)          # not a W
                self.assertIn(f"(A² = {outcome.statistic:.4f}, ", outcome.message)
                self.assertNotIn("W =", outcome.message)
                self.assertNotIn("Shapiro", outcome.message)
                self.assertEqual(outcome.details["per_sample"]["group 1"]["test"], "Anderson-Darling")

    def test_a_p_value_at_the_floor_of_the_approximation_is_written_as_a_bound(self):
        outcome = self.outcome_of(_skewed(6000))
        self.assertEqual(outcome.p_value, router.ANDERSON_DARLING_SMALLEST_P)
        self.assertIn("p < 1e-12)", outcome.message)
        self.assertNotIn("p = 1.00e-12", outcome.message)
        # above the floor it is a value, written as every other p-value
        mild = self.outcome_of(_skewed(6000, 0.06))
        self.assertTrue(1e-12 < mild.p_value < 0.01, mild.p_value)
        self.assertEqual(mild.diagnostic, "Anderson-Darling")
        self.assertIn(router._p_text(mild.p_value), mild.message)
        self.assertNotIn("p <", mild.message)
        # and a Shapiro-Wilk p-value below 1e-12 is not a bound: SciPy computed it
        small = self.outcome_of(_skewed(5000))
        self.assertLess(small.p_value, 1e-12)
        self.assertIn(router._p_text(small.p_value), small.message)
        self.assertEqual(router._normality_p_text("Shapiro-Wilk", 1e-12), router._p_text(1e-12))
        self.assertEqual(router._normality_p_text("Anderson-Darling", 2e-12), router._p_text(2e-12))

    def test_a_large_sample_that_looks_normal(self):
        outcome = self.outcome_of(_scores(6000))
        self.assertEqual((outcome.status.value, outcome.diagnostic), ("satisfied", "Anderson-Darling"))
        self.assertLess(outcome.statistic, 0.01)

    def test_groups_of_both_sizes(self):
        small, large = _skewed(4000, 0.2), _skewed(6000, 0.5)
        outcome = self.outcome_of(small, large)
        per_sample = outcome.details["per_sample"]
        self.assertEqual((per_sample["group 1"]["test"], per_sample["group 2"]["test"]), ("Shapiro-Wilk", "Anderson-Darling"))
        # the answer reports the group with the smallest p-value, and names that group's test
        reported = min(per_sample, key=lambda label: per_sample[label]["p_value"])
        self.assertEqual(outcome.diagnostic, per_sample[reported]["test"])
        self.assertEqual(outcome.statistic, per_sample[reported]["statistic"])
        self.assertIn(f"Normality rejected in {reported} ", outcome.message)
        # with the mild group large and the skewed group small, it is the other test
        other = self.outcome_of(_skewed(4000, 0.5), _skewed(6000, 0.06))
        self.assertEqual(other.diagnostic, "Shapiro-Wilk")
        self.assertIn("Normality rejected in group 1 (W = ", other.message)
        # and when the group that is reported is not the first one, it is still that group's test
        second_large = self.outcome_of(_skewed(40, 0.4), _skewed(6000, 0.5))
        self.assertEqual(second_large.diagnostic, "Anderson-Darling")
        self.assertIn("Normality rejected in group 2 (A\u00b2 = ", second_large.message)
        second_small = self.outcome_of(_skewed(6000, 0.06), _skewed(40, 1.5))
        self.assertEqual(second_small.diagnostic, "Shapiro-Wilk")
        self.assertIn("Normality rejected in group 2 (W = ", second_small.message)

    def test_a_large_sample_that_cannot_be_assessed_is_named_by_its_size(self):
        two_values = np.r_[np.zeros(3000), np.ones(3000)]
        outcome = self.outcome_of(two_values)
        self.assertEqual((outcome.status.value, outcome.diagnostic, outcome.reason.value),
                         ("not_evaluable", "Anderson-Darling", "heavily_tied"))
        self.assertEqual(self.outcome_of(np.r_[np.zeros(30), np.ones(30)]).diagnostic, "Shapiro-Wilk")


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ThroughTheEndpointsTest(SimpleTestCase):
    def _post(self, url, body):
        return Client().post(url, json.dumps(body), content_type="application/json")

    def test_the_normality_endpoint(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            large = self._post("/api/guardian/validate/normality/", {"data": [float(v) for v in _skewed(6000)]}).json()
            small = self._post("/api/guardian/validate/normality/", {"data": [float(v) for v in _skewed(5000)]}).json()
        self.assertEqual((large["test_name"], large["status"]), ("Anderson-Darling", "violated"))
        self.assertGreater(large["statistic"], 1.0)
        self.assertIn("A² = ", large["message"])
        self.assertIn("p < 1e-12", large["message"])
        self.assertEqual(small["test_name"], "Shapiro-Wilk")
        self.assertLessEqual(small["statistic"], 1.0)
        self.assertIn("W = ", small["message"])

    def test_the_check_and_its_json_export(self):
        x = _skewed(6000)
        body = {"data": [[float(v) for v in x], [float(v) * 1.1 for v in x]], "test_type": "t_test", **DECLARED}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            check = self._post("/api/guardian/check/", body).json()
            export = self._post("/api/guardian/export/json/", body).json()
        for answer in (check, export):
            finding = next(v for v in answer["violations"] if v["assumption"] == "normality")
            self.assertEqual(finding["test_name"], "Anderson-Darling")
            self.assertGreater(finding["statistic"], 1.0)
            self.assertIn("A² = ", finding["message"])
            self.assertNotIn("W = ", finding["message"])

    def test_the_report_of_the_core(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            report = GuardianCore().check([_skewed(6000), _skewed(6000) * 1.1], "t_test", **DECLARED)
        self.assertEqual(_normality(report).test_name, "Anderson-Darling")


class TheOlderValidatorReportsOneGroupTest(SimpleTestCase):
    """NormalityValidator.validate: the name, the statistic and the p-value of an answer are one group's."""

    def setUp(self):
        warnings.simplefilter("ignore")
        self.validator = NormalityValidator()

    def test_a_violation_is_reported_for_the_group_with_the_smallest_p_value(self):
        mild, strong, normal = _skewed(40, 0.4), _skewed(40, 1.5), _scores(40)
        expected = {label: router._shapiro(x) for label, x in (("mild", mild), ("strong", strong))}
        self.assertLess(expected["strong"][1], expected["mild"][1])
        self.assertLess(expected["mild"][1], 0.05)
        for order in ([mild, strong, normal], [strong, mild, normal], [normal, mild, strong]):
            answer = self.validator.validate(order, 0.05)
            self.assertIs(answer["violated"], True)
            self.assertEqual(answer["test_name"], "Shapiro-Wilk")
            self.assertAlmostEqual(answer["statistic"], expected["strong"][0], places=12)
            self.assertAlmostEqual(answer["p_value"], expected["strong"][1], places=15)
            self.assertIn(router._p_text(expected["strong"][1]), answer["message"])

    def test_the_test_named_is_the_test_of_that_group(self):
        large, small = _skewed(6000, 0.5), _skewed(40, 0.4)
        large_first = self.validator.validate([large, small], 0.05)
        small_first = self.validator.validate([small, large], 0.05)
        for answer in (large_first, small_first):
            # the large group has the smaller p-value (its floor), so it is the one reported
            self.assertEqual(answer["test_name"], "Anderson-Darling")
            self.assertAlmostEqual(answer["statistic"], router._shapiro(large)[0], places=9)
            self.assertEqual(answer["p_value"], 1e-12)
            self.assertIn("p < 1e-12", answer["message"])
            self.assertNotIn("p = 1.00e-12", answer["message"])

    def test_without_a_violation_the_group_closest_to_one_is_reported(self):
        a, b, c = _skewed(20, 0.2), _skewed(20, 0.4), _skewed(20, 0.3)      # the second is the closest to a violation
        each = [router._shapiro(x) for x in (a, b, c)]
        self.assertTrue(all(p > 0.05 for _, p in each), each)
        self.assertEqual(len({round(p, 6) for _, p in each}), 3)
        closest = min(each, key=lambda wp: wp[1])
        self.assertEqual(closest, each[1])
        for order in ([a, b, c], [c, b, a], [b, c, a]):
            answer = self.validator.validate(order, 0.05)
            self.assertIs(answer["violated"], False)
            self.assertEqual(answer["test_name"], "Shapiro-Wilk")
            self.assertAlmostEqual(answer["p_value"], closest[1], places=15)
            self.assertAlmostEqual(answer["statistic"], closest[0], places=12)

    def test_one_group_is_unchanged(self):
        x = _skewed(40, 0.4)
        w, p = router._shapiro(x)
        answer = self.validator.validate([x], 0.05)
        self.assertEqual((answer["test_name"], answer["violated"]), ("Shapiro-Wilk", True))
        self.assertAlmostEqual(answer["statistic"], w, places=12)
        self.assertAlmostEqual(answer["p_value"], p, places=15)
