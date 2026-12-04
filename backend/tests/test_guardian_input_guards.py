"""
The assumption checks guard their input, and data with no variation is refused.

Three defects of one kind, all reachable before v1.3.0:

* Two constant groups (all 5s against all 7s) returned ``can_proceed = True`` with a full
  confidence score. No test statistic is defined on such data.
* What the normality check said about a constant group depended on the SciPy version:
  ``shapiro`` returns (1.0, 1.0) on SciPy 1.17 and (nan, nan) on 1.18. A triplicate with
  one tie gives W = 0.75 and p = 0.
* At n = 2 the median-centred Levene statistic is infinite whenever the two spreads differ
  at all, and a single group returned a bare ``{"violated": False}``, which the audit trail
  recorded as a passed variance check.

The guard is on the input, so the answer no longer depends on what SciPy returns for
degenerate data. A group that is too small, constant or heavily tied is "not evaluable";
data with no variation anywhere is refused before any validator runs.

Every test runs the real engine. SciPy is replaced only to prove that it is not called.
"""
from unittest import mock

import numpy as np
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.api_views import _result_marked_not_assessed
from core.guardian import guardian_core
from core.guardian.guardian_core import (
    GuardianCore,
    GuardianInputError,
    HomoscedasticityValidator,
    LinearityValidator,
    NormalityValidator,
    VarianceHomogeneityValidator,
)
from core.guardian.outcomes import Reason


def _scores(n, shift=0.0, roll=0):
    """As normal as n points can be; deterministic."""
    return (np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) + shift).tolist()


@override_settings(SECURE_SSL_REDIRECT=False)
class NoVariationIsRefusedTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_two_constant_groups_are_refused_not_certified(self):
        with self.assertRaises(GuardianInputError) as caught:
            self.guardian.check({"a": [5.0] * 8, "b": [7.0] * 8}, "t_test")
        self.assertIn("constant", str(caught.exception))

    def test_one_constant_sample_is_refused(self):
        with self.assertRaises(GuardianInputError):
            self.guardian.check({"a": [3.0] * 10}, "t_test", design="one_sample")

    def test_identical_paired_differences_stop_the_paired_t_test(self):
        # The two columns vary, so the request is read. The t statistic is not defined on a constant
        # difference, so the test does not run and no report certifies it.
        before = _scores(10)
        after = [x + 1.5 for x in before]
        report = self.guardian.check({"before": before, "after": after}, "t_test", design="paired")
        self.assertEqual((report.status, report.can_proceed, report.selected), ("blocked", False, None))
        self.assertIsNone(report.confidence_score)
        self.assertIn("every within-pair difference is identical", report.notes[0])

    def test_one_constant_group_among_others_is_not_refused(self):
        report = self.guardian.check({"a": [5.0] * 8, "b": _scores(8)}, "t_test")
        self.assertEqual(
            [(x["assumption"], x["reason"]) for x in report.not_evaluable if x["assumption"] == "normality"],
            [("normality", "zero_variance")],
        )
        self.assertIsNone(report.confidence_score)

    def test_the_check_endpoint_answers_400_for_constant_groups(self):
        response = Client().post("/api/guardian/check/", {"data": {"a": [5] * 8, "b": [7] * 8}, "test_type": "t_test"},
                                 content_type="application/json")
        self.assertEqual(response.status_code, 400, response.content[:300])

    def test_data_with_variation_is_unaffected(self):
        report = self.guardian.check({"a": _scores(20), "b": _scores(20, shift=0.3, roll=5)}, "t_test", declared_independent=True, outcome_type="continuous")
        self.assertEqual(report.not_evaluable, [])
        self.assertEqual(report.confidence_score, 1.0)


class NormalityGuardTest(SimpleTestCase):
    def test_the_guard_names_the_reason(self):
        self.assertEqual(guardian_core._normality_guard([1.0, 2.0])[0], Reason.TOO_FEW_OBSERVATIONS)
        self.assertEqual(guardian_core._normality_guard([4.0] * 6)[0], Reason.ZERO_VARIANCE)
        self.assertEqual(guardian_core._normality_guard([21.3, 21.3, 21.5])[0], Reason.HEAVILY_TIED)
        self.assertIsNone(guardian_core._normality_guard(_scores(8)))

    def test_the_guard_is_on_the_input_not_on_scipy(self):
        # Whatever SciPy would return for a constant sample, it is not asked.
        for scipy_answer in ((1.0, 1.0), (float("nan"), float("nan"))):
            with mock.patch.object(guardian_core.stats, "shapiro", return_value=scipy_answer) as shapiro:
                result = NormalityValidator().validate([np.array([4.0] * 6)])
            shapiro.assert_not_called()
            self.assertTrue(result["not_evaluable"])
            self.assertEqual(result["reason"], "zero_variance")
            self.assertFalse(result["violated"])

    def test_too_few_observations_is_not_a_critical_violation(self):
        result = NormalityValidator().validate([np.array([1.0, 2.0]), np.array(_scores(12))])
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "too_few_observations")
        self.assertIn("group 1", result["message"])

    def test_a_triplicate_with_a_tie_is_not_assessed(self):
        result = NormalityValidator().validate([np.array([21.3, 21.3, 21.5]), np.array([22.9, 23.1, 23.4])])
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "heavily_tied")

    def test_a_non_finite_test_result_is_not_a_pass(self):
        with mock.patch.object(guardian_core.stats, "shapiro", return_value=(float("nan"), float("nan"))):
            result = NormalityValidator().validate([np.array(_scores(12))])
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "non_finite_result")

    def test_a_critical_violation_outranks_a_group_that_could_not_be_assessed(self):
        skewed = np.random.default_rng(3).lognormal(0.0, 2.0, 40)
        result = NormalityValidator().validate([skewed, np.array([4.0] * 6)])
        self.assertTrue(result["violated"])
        self.assertEqual(result["severity"], "critical")
        self.assertNotIn("not_evaluable", result)

    def test_a_group_that_could_not_be_assessed_outranks_a_lesser_violation(self):
        # One group rejected at the warning level (alpha / 10 <= p < alpha), one constant group.
        rng = np.random.default_rng(0)
        mild = None
        for _ in range(4000):
            candidate = rng.gamma(6.0, 1.0, 20)
            p = stats.shapiro(candidate).pvalue
            if 0.005 < p < 0.05:
                mild = candidate
                break
        self.assertIsNotNone(mild, "no mildly non-normal sample was drawn")
        result = NormalityValidator().validate([mild, np.array([4.0] * 6)])
        self.assertFalse(result["violated"])
        self.assertTrue(result["not_evaluable"])
        self.assertIn("group 2", result["message"])

    def test_normal_data_still_passes_with_its_statistics(self):
        result = NormalityValidator().validate([np.array(_scores(20))])
        self.assertFalse(result["violated"])
        self.assertNotIn("not_evaluable", result)
        self.assertGreater(result["p_value"], 0.05)


class VarianceGuardTest(SimpleTestCase):
    def test_levene_is_not_run_at_n_equals_2(self):
        with mock.patch.object(guardian_core.stats, "levene", side_effect=AssertionError("Levene must not be called")):
            result = VarianceHomogeneityValidator().validate([np.array([1.0, 2.0]), np.array([3.0, 5.0])])
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "too_few_observations")
        self.assertIn("n = 2", result["message"])

    def test_the_smallest_group_decides(self):
        # Ten observations against two: the guard reads the smallest group, not the largest.
        with mock.patch.object(guardian_core.stats, "levene", side_effect=AssertionError("Levene must not be called")):
            result = VarianceHomogeneityValidator().validate([np.array(_scores(10)), np.array([3.0, 5.0])])
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "too_few_observations")
        self.assertIn("n = 2", result["message"])

    def test_a_single_group_is_not_applicable_not_a_pass(self):
        result = VarianceHomogeneityValidator().validate([np.array(_scores(10))])
        self.assertTrue(result["not_applicable"])
        self.assertFalse(result["violated"])

    def test_three_per_group_is_still_tested(self):
        result = VarianceHomogeneityValidator().validate([np.array([1.0, 2.0, 4.0]), np.array([3.0, 5.0, 6.5])])
        self.assertNotIn("not_evaluable", result)
        self.assertIn("p_value", result)


class RegressionChecksGuardTest(SimpleTestCase):
    """The linearity and constant-variance checks: the wrong input is an error, too little data is
    "not evaluable". Both used to return a bare {"violated": False}, recorded as a passed check."""

    def setUp(self):
        self.x = np.arange(1.0, 13.0)
        self.y = 2.0 * self.x + np.array(_scores(12))

    def test_the_wrong_number_of_arrays_is_an_input_error(self):
        for validator in (LinearityValidator(), HomoscedasticityValidator()):
            for arrays in ([self.x], [self.x, self.y, self.x]):
                with self.assertRaises(GuardianInputError) as caught:
                    validator.validate(arrays)
                self.assertIn(f"given {len(arrays)} array", str(caught.exception))
                self.assertIn("two variables", str(caught.exception))

    def test_linearity_needs_three_points(self):
        two = LinearityValidator().validate([self.x[:2], self.y[:2]])
        self.assertTrue(two["not_evaluable"])
        self.assertEqual(two["reason"], "too_few_observations")
        self.assertFalse(two["violated"])
        three = LinearityValidator().validate([self.x[:3], self.y[:3]])
        self.assertNotIn("not_evaluable", three)

    def test_constant_variance_needs_ten_points(self):
        nine = HomoscedasticityValidator().validate([self.x[:9], self.y[:9]])
        self.assertTrue(nine["not_evaluable"])
        self.assertEqual(nine["reason"], "too_few_observations")
        self.assertIn("n = 9", nine["message"])
        ten = HomoscedasticityValidator().validate([self.x[:10], self.y[:10]])
        self.assertNotIn("not_evaluable", ten)

    def test_a_regression_on_eight_points_says_which_check_was_not_made(self):
        # The residuals in an order that is no curve: the first eight of twelve normal scores in rising
        # order bend, and the check for linearity would say so (a warning beside this report).
        y = 2.0 * self.x + np.array(_scores(12, roll=5))
        report = GuardianCore().check([self.x[:8], y[:8]], "linear_regression", declared_independent=True)
        # The one check that was not made, and nothing else: the validator's own answer reaches
        # the report. (Through the router it was turned into a pass until this was fixed.)
        self.assertEqual([(e["assumption"], e["reason"]) for e in report.not_evaluable],
                         [("homoscedasticity", "too_few_observations")])
        self.assertNotIn("homoscedasticity", report.assumptions_checked)
        self.assertIn("linearity", report.assumptions_checked)
        self.assertEqual((report.status, report.confidence_score), ("unverified", None))
        self.assertIs(report.assumptions_satisfied, None)
        ten = GuardianCore().check([self.x[:10], self.y[:10]], "linear_regression", declared_independent=True)
        self.assertIn("homoscedasticity", ten.assumptions_checked)

    def test_a_correlation_sent_with_one_variable_is_stopped_and_says_what_it_needs(self):
        # v1.2.0 answered such a request with a report in which the linearity check had passed;
        # the first repair reported that one check as not made and ran the others. A correlation
        # of one variable is not a correlation: the request is stopped, and nothing is assessed.
        report = GuardianCore().check([self.y], "pearson")
        self.assertEqual((report.status, report.selected, report.can_proceed), ("blocked", None, False))
        self.assertIn("needs two variables of equal length", report.notes[0])
        self.assertEqual((report.assumptions_checked, report.violations, report.confidence_score), ([], [], None))
        self.assertIsNone(report.effect_size_report)

    def test_the_endpoints_that_send_one_array_report_no_check_at_all(self):
        # The mixed-model endpoints sent the outcome alone under "lmm", whose list names the
        # constant-variance check. Until v1.3.0 that check was listed as made and passed. A mixed
        # model is not a procedure of the registry: the answer says that Guardian did not assess it.
        response = _result_marked_not_assessed({"statistic": 1.0}, [self.y], "lmm")
        self.assertEqual(response["guardian"]["status"], "not assessed by Guardian")
        self.assertEqual(set(response), {"statistic", "guardian"})


class EngineWithGuardsTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_two_observations_per_group_are_reported_as_not_verified(self):
        report = self.guardian.check({"a": [1.0, 2.0], "b": [3.0, 5.0]}, "student_t", declared_independent=True, outcome_type="continuous")
        reasons = {x["assumption"]: x["reason"] for x in report.not_evaluable}
        self.assertEqual(reasons, {"normality": "too_few_observations", "variance_homogeneity": "too_few_observations",
                                   "outliers": "too_few_observations"})
        self.assertIsNone(report.confidence_score)
        self.assertEqual([v.assumption for v in report.violations], [])
        results = {e.assumption: e.result for e in report.audit_trail}
        self.assertEqual(results["normality"], "not_evaluable")
        self.assertEqual(results["variance_homogeneity"], "not_evaluable")

    def test_triplicates_with_a_tie_are_not_called_non_normal(self):
        report = self.guardian.check({"a": [21.3, 21.3, 21.5], "b": [22.9, 23.1, 23.4]}, "t_test")
        self.assertNotIn("normality", [v.assumption for v in report.violations])
        self.assertIn(("normality", "heavily_tied"), [(x["assumption"], x["reason"]) for x in report.not_evaluable])

    def test_the_answer_for_a_constant_group_does_not_depend_on_scipy(self):
        data = {"a": [5.0] * 8, "b": _scores(8)}
        answers = []
        for scipy_answer in ((1.0, 1.0), (float("nan"), float("nan"))):
            real = stats.shapiro

            def shapiro(x, _answer=scipy_answer, _real=real):
                return _answer if np.ptp(np.asarray(x, dtype=float)) == 0 else _real(x)

            with mock.patch.object(guardian_core.stats, "shapiro", side_effect=shapiro):
                report = self.guardian.check(data, "t_test")
            answers.append(([(x["assumption"], x["reason"]) for x in report.not_evaluable], report.confidence_score,
                            [v.assumption for v in report.violations]))
        self.assertEqual(answers[0], answers[1])

    def test_a_one_sample_check_records_the_variance_check_as_not_applicable_or_absent(self):
        report = self.guardian.check({"a": _scores(15)}, "t_test", design="one_sample")
        results = {e.assumption: e.result for e in report.audit_trail}
        self.assertNotEqual(results.get("variance_homogeneity"), "pass")


@override_settings(SECURE_SSL_REDIRECT=False)
class NormalityEndpointTest(SimpleTestCase):
    URL = "/api/guardian/validate/normality/"

    def _post(self, data):
        return Client().post(self.URL, {"data": data}, content_type="application/json")

    def test_a_constant_sample_is_neither_normal_nor_not(self):
        body = self._post([4.0] * 8).json()
        self.assertIsNone(body["is_normal"])
        self.assertFalse(body["assessed"])

    def test_a_normal_sample_is_still_normal(self):
        body = self._post(_scores(20)).json()
        self.assertIs(body["is_normal"], True)
        self.assertTrue(body["assessed"])
