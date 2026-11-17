"""
Independence of the units is a matter of the design. It is not tested from the row order.

Until v1.3.0 the lag-1 autocorrelation check ran under the name "independence" for every test type
that listed it, whenever the caller declared the row order sequential. A t-test, an ANOVA or a rank
test was then blocked or cleared by how the rows happened to follow one another.

The lag-1 check is now one named assumption, ``serial_independence``, of linear regression only.
For every other test a sequential declaration is reported as not used. And when the check cannot
be made (a series of fewer than 10 points) that is "not evaluable": it used to answer "no
significant autocorrelation detected".
"""

import numpy as np
from django.test import Client, SimpleTestCase, override_settings

from core.guardian import procedures as P
from core.guardian.guardian_core import GuardianCore, IndependenceValidator

T = np.arange(40.0)
DRIFT = 0.5 * T + np.sin(T / 3.0)                      # each value close to the one before it
NOISE = np.random.default_rng(1).normal(0.0, 1.0, 40)
NOT_USED = "The row order was declared sequential. This test has no check for serial dependence"


def _audit(report):
    return {e.assumption: e.result for e in report.audit_trail}


@override_settings(SECURE_SSL_REDIRECT=False)
class UnitRuleComputesNothingTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_the_series_would_fail_a_lag_1_check(self):
        # Guard for the tests below: on these data the lag-1 check does find dependence.
        result = IndependenceValidator().validate([DRIFT], sequential_order=True)
        self.assertTrue(result["violated"])
        self.assertEqual(result["severity"], "critical")

    def test_no_test_but_regression_runs_the_lag_1_check(self):
        two, three = [DRIFT, DRIFT + NOISE + 3.0], [DRIFT, DRIFT + NOISE + 3.0, DRIFT - NOISE]
        requests = [("t_test", two), ("welch_t", two), ("paired_t", two), ("one_sample_t", [DRIFT]), ("anova", three),
                    ("mann_whitney", two), ("kruskal_wallis", three), ("pearson", two), ("spearman", two),
                    ("mixed_model", [DRIFT + NOISE]), ("bayesian_t_test", two)]
        outside_the_registry = ("mixed_model", "bayesian_t_test")
        for name, data in requests:
            with self.subTest(test_type=name):
                # a paired test runs only on rows that were declared matched
                declared = {"matched": True} if name == "paired_t" else {}
                report = self.guardian.check(data, name, observation_order="sequential", **declared)
                self.assertNotIn("independence", [v.assumption for v in report.violations])
                self.assertNotIn("serial_independence", report.assumptions_checked)
                # The unit of analysis is settled by a declaration and by nothing computed from the
                # row order: declared, it is a pass; not declared, it was not assessed. (The test
                # types outside the registry still say "not applicable", as v1.2.0 did.)
                expected = "not_applicable" if name in outside_the_registry else "pass" if declared else "not_evaluable"
                self.assertEqual(_audit(report)["independence"], expected)
                messages = [i["message"] for i in report.information if i["assumption"] == "serial_independence"]
                self.assertEqual(len(messages), 1, report.information)
                self.assertTrue(messages[0].startswith(NOT_USED))

    def test_without_the_declaration_nothing_is_said_about_it(self):
        report = self.guardian.check([DRIFT, DRIFT + NOISE + 3.0], "t_test")
        self.assertEqual([i for i in report.information if i["assumption"] == "serial_independence"], [])

    def test_a_declared_table_says_so_too(self):
        report = self.guardian.check({"observed": [[30, 10], [10, 30]]}, "chi_square", observation_order="sequential")
        self.assertEqual([i["assumption"] for i in report.information], ["serial_independence"])
        self.assertTrue(any(note.startswith("For information: the row order was declared sequential.") for note in report.notes))
        fisher = self.guardian.check({"observed": [[30, 10], [10, 30]]}, "fisher_exact", observation_order="time_series")
        self.assertEqual([i["assumption"] for i in fisher.information], ["serial_independence"])
        quiet = self.guardian.check({"observed": [[30, 10], [10, 30]]}, "chi_square")
        self.assertEqual(quiet.information, [])

    def test_the_check_endpoint_returns_the_line(self):
        body = Client().post(
            "/api/guardian/check/",
            {"data": {"a": DRIFT.tolist(), "b": (DRIFT + NOISE + 3.0).tolist()}, "test_type": "t_test",
             "observation_order": "sequential"},
            content_type="application/json",
        ).json()
        # "t_test" is Welch's t-test: the variance check is information too
        self.assertEqual([i["assumption"] for i in body["information"]], ["variance_homogeneity", "serial_independence"])
        self.assertNotIn("independence", [v["assumption"] for v in body["violations"]])


class SerialIndependenceIsRegressionsTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()
        self.data = [T, DRIFT + NOISE]

    def test_only_linear_regression_lists_it(self):
        listing = [key for key in P.REGISTRY if "serial_independence" in P.requirements(key)]
        self.assertEqual(listing, ["linear_regression"])
        self.assertEqual([key for key in P.UNREGISTERED if "serial_independence" in P.requirements(key)], [])

    def test_declared_sequential_it_runs_and_is_reported_under_its_own_name(self):
        report = self.guardian.check(self.data, "linear_regression", observation_order="sequential")
        self.assertIn(("serial_independence", "critical"), [(v.assumption, v.severity) for v in report.violations])
        audit = _audit(report)
        self.assertEqual(audit["serial_independence"], "violation")
        self.assertEqual(audit["independence"], "not_evaluable")      # one row per unit: nobody declared it
        self.assertEqual([i for i in report.information if i["assumption"] == "serial_independence"], [])

    def test_not_declared_it_does_not_apply(self):
        report = self.guardian.check(self.data, "linear_regression")
        self.assertNotIn("serial_independence", [v.assumption for v in report.violations])
        self.assertEqual(_audit(report)["serial_independence"], "not_applicable")
        self.assertEqual([(e["assumption"], e["reason"]) for e in report.not_evaluable], [("independence", "design_not_declared")])
        declared = self.guardian.check(self.data, "linear_regression", declared_independent=True)
        self.assertEqual(declared.not_evaluable, [])

    def test_a_series_too_short_for_the_check_is_not_evaluable(self):
        report = self.guardian.check([T[:9], (DRIFT + NOISE)[:9]], "linear_regression", observation_order="sequential")
        self.assertIn(("serial_independence", "too_few_observations"),
                      [(e["assumption"], e["reason"]) for e in report.not_evaluable])
        self.assertEqual(_audit(report)["serial_independence"], "not_evaluable")
        ten = self.guardian.check([T[:10], (DRIFT + NOISE)[:10]], "linear_regression", observation_order="sequential")
        self.assertNotIn("serial_independence", [e["assumption"] for e in ten.not_evaluable])


class LagOneValidatorTest(SimpleTestCase):
    def test_nothing_tested_is_not_a_pass(self):
        result = IndependenceValidator().validate([T[:5], T[:9]], sequential_order=True)
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "too_few_observations")
        self.assertNotIn("statistic", result)

    def test_one_series_long_enough_is_tested(self):
        result = IndependenceValidator().validate([T[:5], NOISE], sequential_order=True)
        self.assertNotIn("not_evaluable", result)
        self.assertFalse(result["violated"])
        self.assertIsNotNone(result["p_value"])

    def test_a_correlation_that_cannot_be_computed_is_not_a_pass(self):
        result = IndependenceValidator().validate([np.full(20, 3.0)], sequential_order=True)   # constant series
        self.assertTrue(result["not_evaluable"])
        self.assertEqual(result["reason"], "diagnostic_error")


class NothingIsLeftUnevaluatedTest(SimpleTestCase):
    def test_every_diagnostic_of_the_registry_is_evaluated(self):
        """Until the check answered from the router this test was marked as an expected failure:
        five diagnostics were listed as not evaluated yet. That list is gone, and the router
        evaluates every diagnostic a procedure names."""
        from core.guardian import router

        self.assertFalse(hasattr(P, "PENDING"))
        self.assertEqual(set(P.active_diagnostics()) - set(router.DIAGNOSTICS), set())
        self.assertEqual(len(P.active_diagnostics()), len(set(P.active_diagnostics())))
