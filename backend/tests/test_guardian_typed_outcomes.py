"""
A check that could not be computed is not a pass.

Until v1.3.0 the engine read each validator's result with ``if result["violated"]``.
A validator that returns a NaN p-value -- Levene's test on a constant group, for
example -- was therefore recorded as a pass, because ``nan < alpha`` is False, and
the report went out with a full confidence score.

Every validator result now goes through one typed outcome
(``core.guardian.outcomes``): satisfied, violated, not evaluable, or not applicable.
A non-finite value is "not evaluable". It is never counted as satisfied, it is
not a violation, and when it occurs the report carries no confidence score,
because a score would cover only part of the checks.

The tests call the real engine. Where a validator has to return NaN, its
``validate`` method is replaced for the duration of one test; nothing else is
stubbed.
"""
from unittest import mock

import numpy as np
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian.guardian_core import GuardianCore, NormalityValidator, VarianceHomogeneityValidator
from core.guardian.outcomes import CheckOutcome, Reason, Status, outcome_from_legacy

NAN = float("nan")
NAN_LEVENE = {"violated": False, "test_name": "Levene's Test", "p_value": NAN, "statistic": NAN}


def _two_normal_groups(n=40):
    """Two groups that are as normal as n points can be, with equal spread and no outlier
    (normal scores, the second group shifted and in another order). Deterministic."""
    scores = stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n)
    return {"group1": scores.tolist(), "group2": (np.roll(scores, 7) + 0.2).tolist()}


class OutcomeInvariantsTest(SimpleTestCase):
    """An unsafe outcome cannot be built."""

    def test_a_satisfied_outcome_cannot_carry_a_non_finite_value(self):
        for bad in (NAN, float("inf")):
            with self.assertRaises(ValueError):
                CheckOutcome("normality", "Shapiro-Wilk", Status.SATISFIED, p_value=bad)
            with self.assertRaises(ValueError):
                CheckOutcome("variance_homogeneity", "Levene's Test", Status.SATISFIED, p_value=0.4, statistic=bad)

    def test_not_evaluable_must_say_why(self):
        with self.assertRaises(ValueError):
            CheckOutcome("normality", "Shapiro-Wilk", Status.NOT_EVALUABLE)

    def test_a_violation_needs_a_severity_and_a_pass_has_none(self):
        with self.assertRaises(ValueError):
            CheckOutcome("normality", "Shapiro-Wilk", Status.VIOLATED, p_value=0.001)
        with self.assertRaises(ValueError):
            CheckOutcome("normality", "Shapiro-Wilk", Status.SATISFIED, severity="warning", p_value=0.2)

    def test_a_p_value_outside_zero_to_one_is_refused(self):
        with self.assertRaises(ValueError):
            CheckOutcome("normality", "Shapiro-Wilk", Status.SATISFIED, p_value=1.7)


class LegacyResultsBecomeOutcomesTest(SimpleTestCase):
    """outcome_from_legacy() wraps what the existing validators return."""

    def test_nan_from_a_validator_becomes_not_evaluable(self):
        outcome = outcome_from_legacy("variance_homogeneity", NAN_LEVENE)
        self.assertIs(outcome.status, Status.NOT_EVALUABLE)
        self.assertIs(outcome.reason, Reason.NON_FINITE_RESULT)
        self.assertIsNone(outcome.p_value)

    def test_an_infinite_statistic_becomes_not_evaluable(self):
        outcome = outcome_from_legacy(
            "variance_homogeneity",
            {"violated": True, "severity": "critical", "test_name": "Levene's Test", "p_value": 0.0,
             "statistic": float("inf"), "message": "m", "recommendation": "r"},
        )
        self.assertIs(outcome.status, Status.NOT_EVALUABLE)

    def test_a_finite_pass_and_a_finite_violation_keep_their_meaning(self):
        passed = outcome_from_legacy(
            "normality", {"violated": False, "test_name": "Shapiro-Wilk", "p_value": 0.41, "statistic": 0.97}
        )
        self.assertIs(passed.status, Status.SATISFIED)
        self.assertEqual(passed.p_value, 0.41)
        violated = outcome_from_legacy(
            "normality",
            {"violated": True, "severity": "warning", "test_name": "Shapiro-Wilk", "p_value": 0.02, "statistic": 0.9,
             "message": "m", "recommendation": "r"},
        )
        self.assertIs(violated.status, Status.VIOLATED)
        self.assertEqual(violated.severity, "warning")

    def test_a_check_the_validator_declined_stays_not_applicable(self):
        outcome = outcome_from_legacy("independence", {"violated": False, "not_applicable": True,
                                                       "test_name": "Independence (study design)"})
        self.assertIs(outcome.status, Status.NOT_APPLICABLE)


DECLARED = {"declared_independent": True, "outcome_type": "continuous"}


class EngineReadsOutcomesTest(SimpleTestCase):
    """GuardianCore.check() when one check cannot compute its test. Student's t-test, because equal
    variances is an assumption of it; the design is declared, so that nothing else is unassessed."""

    def _report(self, levene=(NAN, NAN)):
        from core.guardian import router

        with mock.patch.object(router.stats, "levene", return_value=levene):
            return GuardianCore().check(_two_normal_groups(), "student_t", **DECLARED)

    def test_a_nan_result_is_recorded_as_not_evaluable_not_as_a_pass(self):
        report = self._report()
        entry = next(e for e in report.audit_trail if e.assumption == "variance_homogeneity")
        self.assertEqual(entry.result, "not_evaluable")
        self.assertIsNone(entry.p_value)
        self.assertEqual([x["assumption"] for x in report.not_evaluable], ["variance_homogeneity"])
        self.assertEqual(report.not_evaluable[0]["reason"], "non_finite_result")
        self.assertIn("Levene", report.not_evaluable[0]["test_name"])

    def test_no_confidence_score_when_a_check_could_not_be_evaluated(self):
        report = self._report()
        self.assertIsNone(report.confidence_score)
        self.assertEqual(report.status, "unverified")
        self.assertIsNone(report.assumptions_satisfied)

    def test_not_evaluable_is_not_a_violation_and_does_not_block_on_its_own(self):
        report = self._report()
        self.assertNotIn("variance_homogeneity", [v.assumption for v in report.violations])
        self.assertTrue(report.can_proceed)

    def test_the_other_checks_are_still_recorded(self):
        report = self._report()
        results = {e.assumption: e.result for e in report.audit_trail}
        self.assertEqual(results["normality"], "pass")
        self.assertIn("normality", report.assumptions_checked)
        # what could not be assessed is not listed as checked
        self.assertNotIn("variance_homogeneity", report.assumptions_checked)

    def test_clean_data_keeps_its_score_and_lists_nothing(self):
        report = GuardianCore().check(_two_normal_groups(), "student_t", **DECLARED)
        self.assertEqual(report.not_evaluable, [])
        self.assertEqual(report.confidence_score, 1.0)
        self.assertIs(report.assumptions_satisfied, True)
        self.assertTrue(all(e.result != "not_evaluable" for e in report.audit_trail))

    def test_a_value_that_cannot_be_a_p_value_is_not_evaluable_not_a_crash(self):
        from core.guardian import router

        with mock.patch.object(router, "_shapiro", return_value=(0.9, 1.7)):
            report = GuardianCore().check(_two_normal_groups(), "student_t", **DECLARED)
        self.assertEqual([x["assumption"] for x in report.not_evaluable], ["normality"])
        self.assertEqual(report.not_evaluable[0]["reason"], "non_finite_result")
        self.assertIn("p = 1.7, which is not a probability", report.not_evaluable[0]["message"])
        self.assertIsNone(report.confidence_score)

    def test_a_real_violation_is_still_a_violation(self):
        rng = np.random.default_rng(5)
        data = {"group1": rng.lognormal(0, 1.5, 25).tolist(), "group2": rng.lognormal(0, 1.5, 25).tolist()}
        report = GuardianCore().check(data, "student_t", **DECLARED)
        self.assertIn("normality", [v.assumption for v in report.violations])
        self.assertEqual(report.not_evaluable, [])
        self.assertIsNotNone(report.confidence_score)
        self.assertIs(report.assumptions_satisfied, False)


class TheOlderLoopReadsOutcomesTooTest(SimpleTestCase):
    """The test types outside the registry (a two-way ANOVA here) are still checked by the loop over
    the validators. A validator that cannot compute its test is recorded there in the same way."""

    DATA = [stats.norm.ppf((np.arange(1, 41) - 0.5) / 40), np.roll(stats.norm.ppf((np.arange(1, 41) - 0.5) / 40), 7) + 0.2,
            np.roll(stats.norm.ppf((np.arange(1, 41) - 0.5) / 40), 13) - 0.1]

    def _report(self, result=NAN_LEVENE, validator=VarianceHomogeneityValidator):
        with mock.patch.object(validator, "validate", return_value=dict(result)):
            return GuardianCore().check(self.DATA, "two_way_anova")

    def test_a_nan_result_is_recorded_as_not_evaluable_not_as_a_pass(self):
        report = self._report()
        self.assertIsNone(report.status)                # not a decision of the router
        entry = next(e for e in report.audit_trail if e.assumption == "variance_homogeneity")
        self.assertEqual(entry.result, "not_evaluable")
        self.assertEqual([(x["assumption"], x["reason"]) for x in report.not_evaluable],
                         [("variance_homogeneity", "non_finite_result")])
        self.assertIsNone(report.confidence_score)
        self.assertTrue(report.can_proceed)

    def test_a_value_that_cannot_be_a_p_value_is_not_evaluable_not_a_crash(self):
        report = self._report({"violated": False, "test_name": "Shapiro-Wilk", "p_value": 1.7, "statistic": 0.9},
                              validator=NormalityValidator)
        self.assertEqual([(x["assumption"], x["reason"]) for x in report.not_evaluable], [("normality", "diagnostic_error")])
        self.assertIsNone(report.confidence_score)

    def test_clean_data_keeps_its_score(self):
        report = GuardianCore().check(self.DATA, "two_way_anova")
        self.assertEqual((report.not_evaluable, report.confidence_score), ([], 1.0))


@override_settings(SECURE_SSL_REDIRECT=False)
class CheckEndpointTest(SimpleTestCase):
    """What a client of /api/guardian/check/ is told."""

    URL = "/api/guardian/check/"
    BODY = {"data": _two_normal_groups(), "test_type": "student_t", "declared_independent": True, "outcome_type": "continuous"}

    def _post(self):
        from core.guardian import router

        with mock.patch.object(router.stats, "levene", return_value=(NAN, NAN)):
            return Client().post(self.URL, self.BODY, content_type="application/json")

    def test_the_response_has_no_score_and_names_the_check(self):
        response = self._post()
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertIsNone(body["confidence_score"])
        self.assertEqual([x["assumption"] for x in body["not_evaluable"]], ["variance_homogeneity"])
        self.assertEqual(body["status"], "unverified")

    def test_the_status_message_does_not_say_all_assumptions_are_satisfied(self):
        status = self._post().json()["guardian_status"]
        self.assertNotIn("none was violated", status["message"])
        self.assertIn("1 assumption could not be assessed", status["message"])
        self.assertEqual(status["level"], "info")

    def test_a_clean_request_says_that_every_assumption_was_assessed(self):
        body = Client().post(self.URL, self.BODY, content_type="application/json").json()
        self.assertEqual(body["not_evaluable"], [])
        self.assertEqual(body["status"], "clear")
        self.assertEqual(body["guardian_status"]["message"], "Every assumption was assessed and none was violated.")

    def test_the_same_request_without_a_declaration_is_not_called_clear(self):
        body = Client().post(self.URL, {"data": _two_normal_groups(), "test_type": "student_t"},
                             content_type="application/json").json()
        self.assertEqual(body["status"], "unverified")
        self.assertIsNone(body["confidence_score"])
        self.assertIn("2 assumptions could not be assessed", body["guardian_status"]["message"])


class CascadeTest(SimpleTestCase):
    """The engine that runs the tests follows the same rule. It asks the router, whose variance
    check calls Levene's test itself."""

    def _run(self, patched):
        from core.guardian import router
        from core.services.cascade_engine import AutonomousCascadeEngine

        declared = {"declared_independent": True, "outcome_type": "continuous"}
        if not patched:
            return AutonomousCascadeEngine().execute_with_cascade(_two_normal_groups(), "independent_t", **declared)
        with mock.patch.object(router.stats, "levene", return_value=(float("nan"), float("nan"))):
            return AutonomousCascadeEngine().execute_with_cascade(_two_normal_groups(), "independent_t", **declared)

    def test_assumptions_are_not_reported_satisfied_when_a_check_could_not_be_evaluated(self):
        result = self._run(patched=True)
        self.assertIsNone(result.assumptions_satisfied)
        self.assertIsNone(result.confidence_score)
        self.assertEqual([x["assumption"] for x in result.guardian_report["not_evaluable"]], ["variance_homogeneity"])
        self.assertIsNotNone(result.result, "the requested test still runs")

    def test_clean_data_is_still_reported_satisfied_with_a_score(self):
        result = self._run(patched=False)
        self.assertIs(result.assumptions_satisfied, True)
        self.assertEqual(result.confidence_score, 1.0)
        self.assertEqual(result.guardian_report["not_evaluable"], [])


@override_settings(SECURE_SSL_REDIRECT=False)
class PdfReportTest(SimpleTestCase):
    """The PDF export must render a report that has no score."""

    def test_the_pdf_renders_when_a_check_could_not_be_evaluated(self):
        with mock.patch.object(VarianceHomogeneityValidator, "validate", return_value=dict(NAN_LEVENE)):
            response = Client().post("/api/guardian/export/pdf/",
                                     {"data": _two_normal_groups(), "test_type": "t_test"},
                                     content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertGreater(len(response.content), 1000, "an empty PDF is not a PDF")
