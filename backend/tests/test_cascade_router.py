"""
The engine runs the test that was requested, if the router lets it run.

Until v1.3.0 `AutonomousCascadeEngine.execute_with_cascade` cascaded: on a critical violation it
moved to another test, checked that one, moved on again, and when no alternative was left it ran
the current test "anyway". A test that raised was turned into an empty result. It is now a thin
wrapper over the router: the requested test runs or the request is stopped, the decision names
the test that fits, and a test without a finite p-value is an error.

Every test here runs the real engine, the real router and the real validators.
"""
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.guardian_core import GuardianInputError, UnknownTestTypeError
from core.guardian.router import GuardianExecutionError
from core.manuscript.claim_extractor import StatisticalClaim
from core.manuscript.reanalysis_engine import _claims_a_matched_design, verify_claim
from core.manuscript.verdicts import ClaimDataSpec, ClaimVerificationRequest, Verdict
from core.services.autonomous_query_handler import AutonomousQueryHandler
from core.services.cascade_engine import AutonomousCascadeEngine, welch_anova

DECLARED = {"declared_independent": True, "outcome_type": "continuous"}


def _scores(n, shift=0.0, roll=0, scale=1.0):
    """As normal as n points can be; deterministic."""
    return np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) * scale + shift


class NoTestIsSubstitutedTest(SimpleTestCase):
    def setUp(self):
        self.engine = AutonomousCascadeEngine()
        self.narrow, self.wide = _scores(20), _scores(20, shift=0.3, roll=5, scale=4.0)
        self.skewed = np.exp(_scores(20, scale=2.0))

    def test_unequal_variances_do_not_move_the_test_they_name_welchs(self):
        result = self.engine.execute_with_cascade([self.narrow, self.wide], "independent_t", **DECLARED)
        self.assertEqual((result.final_test, result.n_cascades), ("independent_t", 0))
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["independent_t"])
        self.assertEqual(result.result.test_name, "Independent Samples t-test")
        report = result.guardian_report
        self.assertEqual([(v["assumption"], v["severity"]) for v in report["violations"]],
                         [("variance_homogeneity", "critical")])
        self.assertEqual(report["critical_findings"], ["variance_homogeneity"])
        self.assertEqual(report["alternative_tests"], ["welch_t_test"])
        self.assertEqual(result.cascade_path[0].alternatives_suggested, ["welch_t_test"])
        self.assertIs(result.assumptions_satisfied, False)
        self.assertFalse(result.cascade_path[0].guardian_passed)

    def test_welchs_test_with_unequal_variances_is_clear(self):
        result = self.engine.execute_with_cascade([self.narrow, self.wide], "welch_t", **DECLARED)
        report = result.guardian_report
        self.assertEqual((result.final_test, report["status"]), ("welch_t", "clear"))
        self.assertIs(result.assumptions_satisfied, True)
        self.assertEqual(result.confidence_score, 1.0)
        self.assertTrue(result.cascade_path[0].guardian_passed)
        self.assertEqual([i["assumption"] for i in report["information"]], ["variance_homogeneity"])
        expected = stats.ttest_ind(self.narrow, self.wide, equal_var=False).pvalue
        self.assertAlmostEqual(result.result.p_value, expected, places=12)

    def test_non_normal_data_do_not_move_pearson_they_name_spearman(self):
        y = self.skewed ** 2 + 0.01 * _scores(20, roll=7)
        result = self.engine.execute_with_cascade([self.skewed, y], "pearson", declared_independent=True)
        self.assertEqual((result.final_test, result.n_cascades), ("pearson", 0))
        self.assertIn("normality", result.guardian_report["critical_findings"])
        self.assertEqual(result.guardian_report["alternative_tests"], ["spearman"])
        self.assertAlmostEqual(result.result.p_value, stats.pearsonr(self.skewed, y)[1], places=12)

    def test_a_rank_correlation_requested_is_the_rank_correlation_that_runs(self):
        y = self.skewed ** 2 + 0.01 * _scores(20, roll=7)
        for name, reference in (("spearman", stats.spearmanr), ("kendall", stats.kendalltau)):
            result = self.engine.execute_with_cascade([self.skewed, y], name, declared_independent=True)
            self.assertEqual((result.final_test, result.n_cascades), (name, 0))
            self.assertAlmostEqual(result.result.p_value, reference(self.skewed, y)[1], places=12)
            self.assertEqual(result.guardian_report["violations"], [])

    def test_the_engine_keeps_no_table_of_tests_of_its_own(self):
        # Which test a name stands for, and which test is named when one is stopped, come from the
        # registry and the router. The two tables this engine used to keep are gone.
        for name in ("GUARDIAN_TEST_MAP", "CASCADE_ALTERNATIVES", "_guardian_can_check", "_execute_test"):
            self.assertFalse(hasattr(AutonomousCascadeEngine, name), name)

    def test_a_stopped_request_runs_nothing(self):
        result = self.engine.execute_with_cascade(
            [self.narrow, self.wide], "welch_t", declared_independent=True, outcome_type="ordinal")
        self.assertIsNone(result.result)
        self.assertEqual(result.final_test, "welch_t")
        report = result.guardian_report
        self.assertEqual((report["status"], report["selected"], report["can_proceed"]), ("blocked", None, False))
        self.assertEqual(report["alternative_tests"], ["mann_whitney"])
        self.assertEqual(report["recommendations"][0]["test"], "mann_whitney")
        self.assertIn("declared ordinal", report["notes"][0])
        # an assessed assumption (the outcome type) was violated
        self.assertIs(result.assumptions_satisfied, False)
        self.assertIsNone(result.confidence_score)
        self.assertFalse(result.cascade_path[0].guardian_passed)

    def test_the_one_substitution_is_fisher_for_chi_square_on_a_sparse_2_by_2_table(self):
        sparse = [[3, 1], [1, 3]]
        result = self.engine.execute_with_cascade({"observed": sparse}, "chi_square_independence", declared_independent=True)
        self.assertEqual((result.final_test, result.n_cascades), ("fisher_exact", 1))
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["chi_square_independence", "fisher_exact"])
        self.assertFalse(result.cascade_path[0].guardian_passed)
        self.assertEqual(result.result.test_name, "Fisher's Exact Test")
        self.assertAlmostEqual(result.result.p_value, stats.fisher_exact(sparse)[1], places=12)
        # "can proceed" is about the requested test, which did not run
        self.assertFalse(result.guardian_report["can_proceed"])
        self.assertTrue(result.guardian_report["rerouted"])
        adequate = self.engine.execute_with_cascade({"observed": [[30, 20], [25, 35]]}, "chi_square", declared_independent=True)
        self.assertEqual((adequate.final_test, adequate.n_cascades), ("chi_square_independence", 0))

    def test_max_cascades_is_accepted_and_changes_nothing(self):
        answers = [self.engine.execute_with_cascade([self.narrow, self.wide], "independent_t", max_cascades=n, **DECLARED)
                   for n in (0, 3)]
        self.assertEqual(answers[0].final_test, answers[1].final_test)
        self.assertEqual(answers[0].result.p_value, answers[1].result.p_value)
        self.assertEqual(answers[0].guardian_report, answers[1].guardian_report)

    def test_a_name_the_registry_does_not_hold_is_refused(self):
        for name in ("two_way_anova", "mixed_model", "no_such_test"):
            with self.assertRaises(UnknownTestTypeError):
                self.engine.execute_with_cascade([self.narrow, self.wide], name)

    def test_the_procedure_in_the_report_is_the_test_that_produced_the_statistic(self):
        # A name and the computation behind it move together. "t_test" is Welch's t-test and "anova"
        # Welch's ANOVA; until this change both names ran the pooled-variance tests.
        a, b, c = self.narrow, self.wide[:14], _scores(20, 0.1, 9)
        welch_t, student_t = stats.ttest_ind(a, b, equal_var=False), stats.ttest_ind(a, b, equal_var=True)
        welch_f, classic_f = welch_anova([a, b, c]), stats.f_oneway(a, b, c)
        # unequal group sizes, so that the two t statistics differ and a mix-up cannot pass
        self.assertGreater(abs(welch_t.statistic - student_t.statistic), 0.01)
        self.assertGreater(abs(welch_f[0] - classic_f.statistic), 0.01)
        cases = [
            ("t_test", [a, b], "welch_t", welch_t.statistic, welch_t.pvalue),
            ("two_sample_t", [a, b], "welch_t", welch_t.statistic, welch_t.pvalue),
            ("welch_t_test", [a, b], "welch_t", welch_t.statistic, welch_t.pvalue),
            ("student_t", [a, b], "independent_t", student_t.statistic, student_t.pvalue),
            ("student_t_test", [a, b], "independent_t", student_t.statistic, student_t.pvalue),
            ("independent_t", [a, b], "independent_t", student_t.statistic, student_t.pvalue),
            ("anova", [a, b, c], "welch_anova", welch_f[0], welch_f[1]),
            ("welch_anova", [a, b, c], "welch_anova", welch_f[0], welch_f[1]),
            ("classic_anova", [a, b, c], "one_way_anova", classic_f.statistic, classic_f.pvalue),
            ("one_way_anova", [a, b, c], "one_way_anova", classic_f.statistic, classic_f.pvalue),
        ]
        for name, data, procedure, statistic, p_value in cases:
            with self.subTest(name=name):
                result = self.engine.execute_with_cascade(data, name, declared_independent=True, outcome_type="continuous")
                self.assertEqual((result.original_test, result.final_test), (name, procedure))
                self.assertEqual(result.guardian_report["test_type"], name)
                self.assertEqual(result.guardian_report["procedure"], procedure)
                self.assertAlmostEqual(result.result.statistic, statistic, places=9)
                self.assertAlmostEqual(result.result.p_value, p_value, places=12)

    def test_one_column_under_a_two_sample_name_is_stopped_and_the_one_sample_test_is_named(self):
        # v1.2.0 ran one column sent as "t_test" as a one-sample t-test. A name is one test.
        for name in ("t_test", "student_t", "welch_t", "mann_whitney"):
            with self.subTest(name=name):
                result = self.engine.execute_with_cascade([self.narrow + 0.4], name, declared_independent=True,
                                                          outcome_type="continuous")
                self.assertIsNone(result.result)
                self.assertEqual(result.guardian_report["status"], "blocked")
                expected = "wilcoxon_signed_rank" if name == "mann_whitney" else "one_sample_t"
                self.assertEqual(result.guardian_report["alternative_tests"], [expected])
        one_sample = self.engine.execute_with_cascade([self.narrow + 0.4], "one_sample_t", declared_independent=True,
                                                      outcome_type="continuous")
        self.assertEqual(one_sample.final_test, "one_sample_t")
        self.assertAlmostEqual(one_sample.result.statistic, stats.ttest_1samp(self.narrow + 0.4, 0.0).statistic, places=9)

    def test_a_check_for_information_is_not_listed_as_checked_when_it_finds_nothing(self):
        # Equal variances is not an assumption of Welch's test, whether or not the variances differ.
        # The report listed it among the checked assumptions whenever they did not.
        similar = self.engine.execute_with_cascade([self.narrow, _scores(20, 0.4, 3)], "welch_t",
                                                   declared_independent=True, outcome_type="continuous")
        different = self.engine.execute_with_cascade([self.narrow, self.wide], "welch_t",
                                                     declared_independent=True, outcome_type="continuous")
        for result in (similar, different):
            self.assertNotIn("variance_homogeneity", result.guardian_report["assumptions_checked"])
            self.assertEqual(result.guardian_report["assumptions_checked"], ["independence", "outcome_type", "normality", "outliers"])
        self.assertEqual(similar.guardian_report["information"], [])
        self.assertEqual([i["assumption"] for i in different.guardian_report["information"]], ["variance_homogeneity"])

    def test_an_assumption_that_was_not_assessed_is_not_listed_as_checked(self):
        report = self.engine.execute_with_cascade([self.narrow, self.wide], "welch_t").guardian_report
        self.assertEqual(report["assumptions_checked"], ["normality", "outliers"])
        self.assertEqual([e["assumption"] for e in report["not_evaluable"]], ["independence", "outcome_type"])


class TheDesignIsDeclaredTest(SimpleTestCase):
    def setUp(self):
        self.engine = AutonomousCascadeEngine()
        self.a, self.b, self.c = _scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)

    def test_an_undeclared_unit_is_reported_and_there_is_no_score(self):
        result = self.engine.execute_with_cascade([self.a, self.b], "welch_t")
        report = result.guardian_report
        self.assertEqual(report["status"], "unverified")
        self.assertEqual({e["assumption"]: e["reason"] for e in report["not_evaluable"]},
                         {"independence": "design_not_declared", "outcome_type": "design_not_declared"})
        self.assertIsNotNone(result.result)
        self.assertIsNone(result.assumptions_satisfied)
        self.assertIsNone(result.confidence_score)
        self.assertFalse(result.cascade_path[0].guardian_passed)

    @unittest.expectedFailure
    def test_the_engine_uses_the_strict_policy(self):
        """Fails while this engine reports an undeclared unit of analysis instead of stopping.

        Marked as an expected failure until its callers can declare the unit. When the policy is
        the strict one this test passes, the run reports an unexpected success, and the marker
        has to be removed.
        """
        self.assertTrue(AutonomousCascadeEngine().policy.require_declared_unit)

    def test_a_paired_test_does_not_assume_its_own_pairing(self):
        undeclared = self.engine.execute_with_cascade([self.a, self.b], "paired_t")
        self.assertIsNone(undeclared.result)
        self.assertEqual(undeclared.guardian_report["status"], "blocked")
        self.assertIn("not declared as matched", undeclared.guardian_report["notes"][0])
        declared = self.engine.execute_with_cascade([self.a, self.b], "paired_t", matched=True)
        self.assertEqual(declared.result.test_name, "Paired Samples t-test")
        self.assertAlmostEqual(declared.result.p_value, stats.ttest_rel(self.a, self.b).pvalue, places=12)

    def test_rows_are_aligned_by_identifier_before_a_matched_test_runs(self):
        order = list(np.random.default_rng(5).permutation(12))
        data = {"before": self.a, "after": self.b[order]}
        ids = {"before": [f"m{i}" for i in range(12)], "after": [f"m{i}" for i in order]}
        result = self.engine.execute_with_cascade(data, "paired_t", unit_ids=ids)
        self.assertAlmostEqual(result.result.p_value, stats.ttest_rel(self.a, self.b).pvalue, places=12)
        as_given = stats.ttest_rel(self.a, self.b[order]).pvalue
        self.assertNotAlmostEqual(result.result.p_value, as_given, places=6)
        # Identifiers given by name are looked up by name, not by position ...
        by_name = {"after": ids["after"], "before": ids["before"]}
        again = self.engine.execute_with_cascade(data, "paired_t", unit_ids=by_name)
        self.assertEqual(again.result.p_value, result.result.p_value)
        # ... and the names must be the names of the data.
        for wrong in ({"before": ids["before"]}, dict(ids, extra=ids["before"])):
            with self.assertRaises(GuardianInputError):
                self.engine.execute_with_cascade(data, "paired_t", unit_ids=wrong)
        with self.assertRaises(GuardianInputError):
            self.engine.execute_with_cascade([self.a, self.b[order]], "paired_t", unit_ids=ids)

    def test_the_same_units_in_every_group_stop_an_independent_groups_test_and_name_the_blocked_one(self):
        ids = [[f"v{i}" for i in range(12)]] * 3
        result = self.engine.execute_with_cascade([self.a, self.b, self.c], "one_way_anova", unit_ids=ids)
        self.assertIsNone(result.result)
        self.assertEqual(result.guardian_report["alternative_tests"], ["repeated_measures_anova"])
        blocked = self.engine.execute_with_cascade([self.a, self.b, self.c], "repeated_measures_anova", unit_ids=ids)
        self.assertEqual(blocked.final_test, "repeated_measures_anova")
        self.assertIsNotNone(blocked.result)

    def test_missing_values_drop_the_whole_unit_of_a_matched_design(self):
        a = self.a.copy()
        a[3] = np.nan
        keep = np.arange(12) != 3
        expected = stats.ttest_rel(self.a[keep], self.b[keep]).pvalue
        for data in ([a, self.b], pd.DataFrame({"before": a, "after": self.b})):
            result = self.engine.execute_with_cascade(data, "paired_t", matched=True)
            self.assertAlmostEqual(result.result.p_value, expected, places=12)
            self.assertIn("1 unit(s) with a missing value were removed", result.guardian_report["notes"])

    def test_the_switch_skips_the_distributional_checks_only(self):
        skewed = np.exp(_scores(20, scale=2.0))
        off = self.engine.execute_with_cascade([skewed, _scores(20, 0.3, 5)], "welch_t", check_assumptions=False, **DECLARED)
        report = off.guardian_report
        self.assertFalse(report["check_assumptions"])
        self.assertEqual({e["reason"] for e in report["not_evaluable"]}, {"switched_off"})
        self.assertEqual(report["violations"], [])
        self.assertIsNotNone(off.result)
        self.assertIsNone(off.confidence_score)

    def test_the_significance_level_of_the_checks_is_the_one_requested(self):
        skewed = np.exp(_scores(15, scale=0.8))
        self.assertTrue(0.001 < stats.shapiro(skewed).pvalue < 0.05)
        found = {}
        for alpha in (0.05, 0.001):
            result = self.engine.execute_with_cascade([skewed, _scores(15, 0.3, 4)], "welch_t", alpha=alpha, **DECLARED)
            found[alpha] = "normality" in [v["assumption"] for v in result.guardian_report["violations"]]
        self.assertEqual(found, {0.05: True, 0.001: False})

    def test_a_sequential_declaration_that_is_not_used_is_mentioned(self):
        result = self.engine.execute_with_cascade([self.a, self.b], "welch_t", sequential=True, **DECLARED)
        self.assertTrue(any("declaration was not used" in note for note in result.guardian_report["notes"]))


class ExecutionTest(SimpleTestCase):
    def setUp(self):
        self.engine = AutonomousCascadeEngine()
        self.a, self.b, self.c = _scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7, 1.5)

    def test_every_procedure_the_registry_calls_executable_has_an_executor_here(self):
        for key, spec in P.REGISTRY.items():
            if spec.executable:
                self.assertIsNotNone(self.engine._get_executor(key), key)

    def test_the_same_data_in_any_container_give_the_same_answer(self):
        expected = stats.ttest_ind(self.a, self.b, equal_var=False).pvalue
        containers = ({"a": self.a, "b": self.b}, [self.a, self.b], (self.a, self.b), [list(self.a), tuple(self.b)],
                      [pd.Series(self.a), pd.Series(self.b)], pd.DataFrame({"a": self.a, "b": self.b}))
        for data in containers:
            result = self.engine.execute_with_cascade(data, "welch_t", **DECLARED)
            self.assertAlmostEqual(result.result.p_value, expected, places=12, msg=type(data).__name__)
        one = self.engine.execute_with_cascade(self.a + 0.5, "one_sample_t", declared_independent=True)
        self.assertAlmostEqual(one.result.p_value, stats.ttest_1samp(self.a + 0.5, 0.0).pvalue, places=12)

    def test_data_that_are_not_columns_of_numbers_are_refused(self):
        for data in ({"a": ["x", "y", "z"], "b": self.b}, [self.a, ["x"] * 12], {"a": [self.a, self.b], "b": self.b},
                     {"a": [[1.0, 2.0], [3.0]], "b": self.b}, np.vstack([self.a, self.b])):
            with self.assertRaises(GuardianInputError):
                self.engine.execute_with_cascade(data, "welch_t", **DECLARED)

    def test_a_statistic_that_is_not_defined_stops_the_request_before_it_is_run(self):
        constant = np.full(12, 3.0)
        for name in ("spearman", "kendall", "pearson"):
            with self.subTest(name=name):
                result = self.engine.execute_with_cascade([self.a, constant], name, declared_independent=True)
                self.assertIsNone(result.result)
                self.assertEqual(result.guardian_report["status"], "blocked")
                self.assertTrue(any("variable 2 takes a single value" in n for n in result.guardian_report["notes"]))

    def test_a_test_without_a_finite_p_value_is_an_error_not_a_result(self):
        from core.services.cascade_engine import TestResult

        no_p_value = TestResult(test_name="Pearson Correlation", statistic=0.5, p_value=float("nan"))
        with mock.patch.object(AutonomousCascadeEngine, "_exec_pearson", return_value=no_p_value):
            with self.assertRaisesRegex(GuardianExecutionError, "did not return a finite p-value"):
                AutonomousCascadeEngine().execute_with_cascade([self.a, np.roll(self.a, 4)], "pearson", declared_independent=True)

    def test_an_executor_error_is_not_turned_into_an_empty_result(self):
        with mock.patch.object(AutonomousCascadeEngine, "_exec_welch_t", side_effect=RuntimeError("executor blew up")):
            with self.assertRaises(RuntimeError):
                self.engine.execute_with_cascade([self.a, self.b], "welch_t", **DECLARED)

    def test_data_no_test_is_defined_on_are_refused(self):
        with self.assertRaises(GuardianInputError):
            self.engine.execute_with_cascade([np.full(8, 5.0), np.full(8, 7.0)], "welch_t", **DECLARED)
        with self.assertRaises(GuardianInputError):
            self.engine.execute_with_cascade([self.a, self.b], "welch_t", matched=True, declared_independent=True)

    def test_welchs_anova_on_two_groups_is_welchs_t_test(self):
        anova = self.engine.execute_with_cascade([self.a, self.c], "welch_anova", **DECLARED).result
        t = stats.ttest_ind(self.a, self.c, equal_var=False)
        self.assertAlmostEqual(anova.statistic, t.statistic ** 2, places=10)
        self.assertAlmostEqual(anova.p_value, t.pvalue, places=12)

    def test_the_repeated_measures_p_value_is_the_greenhouse_geisser_one(self):
        result = self.engine.execute_with_cascade([self.a, self.b, self.c], "repeated_measures_anova", matched=True).result
        y = np.column_stack([self.a, self.b, self.c])
        n, k = y.shape
        grand = y.mean()
        ss_conditions = n * ((y.mean(axis=0) - grand) ** 2).sum()
        ss_error = ((y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + grand) ** 2).sum()
        f = (ss_conditions / (k - 1)) / (ss_error / ((k - 1) * (n - 1)))
        self.assertAlmostEqual(result.statistic, f, places=10)
        epsilon = result.additional["greenhouse_geisser_epsilon"]
        self.assertTrue(1.0 / (k - 1) <= epsilon <= 1.0)
        self.assertAlmostEqual(result.p_value, stats.f.sf(f, (k - 1) * epsilon, (k - 1) * (n - 1) * epsilon), places=12)
        self.assertAlmostEqual(result.additional["p_without_correction"], stats.f.sf(f, k - 1, (k - 1) * (n - 1)), places=12)
        self.assertNotEqual(result.p_value, result.additional["p_without_correction"])

    def test_repeated_measures_anova_without_residual_variation_is_stopped_before_it_is_run(self):
        additive = [self.a, self.a + 0.7, self.a + 1.4]
        result = self.engine.execute_with_cascade(additive, "repeated_measures_anova", matched=True)
        self.assertIsNone(result.result)
        self.assertEqual(result.guardian_report["status"], "blocked")
        self.assertTrue(any("no residual variation" in n for n in result.guardian_report["notes"]))
        # the function that computes the test keeps its own refusal
        from core.services.cascade_engine import rm_anova_greenhouse_geisser

        with self.assertRaises(GuardianExecutionError):
            rm_anova_greenhouse_geisser(additive)

    def test_friedman_and_the_sign_test_match_scipy(self):
        friedman = self.engine.execute_with_cascade([self.a, self.b, self.c], "friedman", matched=True).result
        expected = stats.friedmanchisquare(self.a, self.b, self.c)
        self.assertAlmostEqual(friedman.p_value, expected.pvalue, places=12)
        self.assertAlmostEqual(friedman.effect_size, expected.statistic / (12 * 2), places=12)
        sign = self.engine.execute_with_cascade([self.a, self.b], "sign_test", matched=True).result
        positive = int((self.a - self.b > 0).sum())
        self.assertEqual(sign.statistic, float(positive))
        self.assertAlmostEqual(sign.p_value, stats.binomtest(positive, 12, 0.5).pvalue, places=12)
        # pairs that do not differ are left out of the count
        tied = self.b.copy()
        tied[:3] = self.a[:3]
        differences = self.a - tied
        nonzero = differences[differences != 0]
        self.assertEqual(nonzero.size, 9)
        result = self.engine.execute_with_cascade([self.a, tied], "sign_test", matched=True).result
        self.assertEqual(result.additional, {"n_nonzero": 9, "n_zero_diffs": 3})
        self.assertAlmostEqual(result.p_value, stats.binomtest(int((nonzero > 0).sum()), 9, 0.5).pvalue, places=12)

    def test_a_matched_test_on_one_column_tests_that_column(self):
        x = _scores(12, 0.5)
        paired = self.engine.execute_with_cascade([x], "paired_t", declared_independent=True).result
        self.assertAlmostEqual(paired.p_value, stats.ttest_1samp(x, 0.0).pvalue, places=12)
        rank = self.engine.execute_with_cascade([x], "wilcoxon_signed_rank", declared_independent=True).result
        self.assertAlmostEqual(rank.p_value, stats.wilcoxon(x).pvalue, places=12)

    def test_a_table_is_built_from_two_columns_of_labels(self):
        sex = ["male", "female"] * 20
        answer = (["yes"] * 3 + ["no"]) * 10
        result = self.engine.execute_with_cascade({"sex": sex, "answer": answer}, "chi_square_independence", declared_independent=True)
        table = pd.crosstab(pd.Series(sex), pd.Series(answer)).values
        # no continuity correction, and the result names the method
        self.assertAlmostEqual(result.result.p_value, stats.chi2_contingency(table, correction=False)[1], places=12)
        self.assertEqual(result.result.additional, {"method": "Pearson's chi-square, no continuity correction", "continuity_correction": False})
        self.assertEqual(result.result.effect_size_name, "Cramer's V")
        # as a list of two columns too
        as_list = self.engine.execute_with_cascade([sex, answer], "chi_square_independence", declared_independent=True)
        self.assertEqual(as_list.result.p_value, result.result.p_value)
        # The report says how the input was read: two columns can also be a table sent without its key.
        self.assertIn("The table of counts (2 x 2) was built from two columns of 40 category labels.",
                      result.guardian_report["notes"][-1])
        bare = self.engine.execute_with_cascade([[30, 20], [25, 35]], "chi_square_independence", declared_independent=True)
        self.assertIn("built from two columns of 2 category labels", bare.guardian_report["notes"][-1])
        # A table sent as a table, in each form the engine has always taken, is read as that table.
        counts = [[30, 20], [25, 35]]
        expected = stats.chi2_contingency(counts, correction=False)[1]
        for sent in ({"observed": counts}, {"table": counts}, [counts], (counts,), np.array(counts)):
            declared = self.engine.execute_with_cascade(sent, "chi_square_independence", declared_independent=True)
            self.assertFalse(any("built from two columns" in note for note in declared.guardian_report["notes"]))
            self.assertAlmostEqual(declared.result.p_value, expected, places=12, msg=type(sent).__name__)
        for not_a_table in ({"sex": sex}, {"sex": sex, "answer": answer[:-1]}, {"sex": sex, "answer": answer, "more": sex},
                            {"observed": [[3, -1], [2, 5]]}, "a table"):
            with self.assertRaises(GuardianInputError):
                self.engine.execute_with_cascade(not_a_table, "chi_square_independence")

    def test_fishers_exact_test_on_a_larger_table_is_stopped_not_replaced_by_chi_square(self):
        c1 = ["x", "y", "z"] * 3
        c2 = ["p", "q", "r", "q", "r", "p", "r", "p", "q"]
        result = self.engine.execute_with_cascade({"a": c1, "b": c2}, "fisher_exact", declared_independent=True)
        self.assertIsNone(result.result)
        self.assertEqual(result.guardian_report["status"], "blocked")
        self.assertIn("3 x 3", result.guardian_report["notes"][0])
        with self.assertRaises(GuardianExecutionError):
            self.engine._exec_fisher_exact([np.ones((3, 3))], 0.05)

    def test_a_check_that_raises_is_never_reported_as_passed(self):
        with mock.patch.dict(R.DIAGNOSTICS, {"outliers": mock.Mock(side_effect=RuntimeError("validator blew up"))}):
            result = self.engine.execute_with_cascade([self.a, self.b], "welch_t", **DECLARED)
        self.assertIsNone(result.assumptions_satisfied)
        self.assertIsNone(result.confidence_score)
        self.assertTrue(all(not step.guardian_passed for step in result.cascade_path))
        self.assertEqual([(e["assumption"], e["reason"]) for e in result.guardian_report["not_evaluable"]],
                         [("outliers", "diagnostic_error")])
        self.assertIsNotNone(result.result)


@override_settings(SECURE_SSL_REDIRECT=False)
class CallersTest(SimpleTestCase):
    URL = "/api/v1/autonomous/cascade/"

    def _post(self, **body):
        return Client().post(self.URL, body, content_type="application/json")

    def setUp(self):
        self.data = {"a": _scores(12).tolist(), "b": _scores(12, 0.4, 3).tolist()}

    def test_the_endpoint_passes_the_declarations_on(self):
        undeclared = self._post(test="welch_t", data=self.data).json()
        self.assertEqual(undeclared["guardian_report"]["status"], "unverified")
        self.assertIsNone(undeclared["confidence_score"])
        declared = self._post(test="welch_t", data=self.data, declared_independent=True, outcome_type="continuous").json()
        self.assertEqual(declared["guardian_report"]["status"], "clear")
        self.assertEqual(declared["confidence_score"], 1.0)
        paired = self._post(test="paired_t", data=self.data, matched=True).json()
        self.assertEqual(paired["final_test"], "paired_t")
        self.assertIsNotNone(paired["result"])
        ordered = self._post(test="welch_t", data=self.data, declared_independent=True, observation_order="sequential").json()
        self.assertTrue(any("declaration was not used" in note for note in ordered["guardian_report"]["notes"]))
        self.assertTrue(declared["guardian_report"]["check_assumptions"])
        off = self._post(test="welch_t", data=self.data, declared_independent=True, outcome_type="continuous",
                         check_assumptions=False).json()["guardian_report"]
        self.assertFalse(off["check_assumptions"])
        self.assertEqual({entry["reason"] for entry in off["not_evaluable"]}, {"switched_off"})

    def test_a_stopped_request_answers_200_with_no_result_and_the_reason(self):
        response = self._post(test="paired_t", data=self.data)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["result"])
        self.assertEqual(body["guardian_report"]["status"], "blocked")

    def test_a_request_that_cannot_be_assessed_is_the_callers_error(self):
        self.assertEqual(self._post(test="no_such_test", data=self.data).status_code, 400)
        self.assertEqual(self._post(test="welch_t", data=self.data, matched="yes").status_code, 400)
        self.assertEqual(self._post(test="welch_t", data=self.data, matched=True, declared_independent=True).status_code, 400)
        constant = {"a": [5.0] * 8, "b": [7.0] * 8}
        self.assertEqual(self._post(test="welch_t", data=constant).status_code, 400)

    def test_a_malformed_request_is_the_callers_error(self):
        ids = [f"m{i}" for i in range(12)]
        a, b = self.data["a"], self.data["b"]
        malformed = {
            "identifiers by name, a name missing": dict(test="paired_t", data=self.data, unit_ids={"a": ids}),
            "identifiers by name, data without names": dict(test="paired_t", data=[a, b], unit_ids={"a": ids, "b": ids}),
            "identifiers that are a number": dict(test="welch_t", data=self.data, unit_ids=7),
            "a missing identifier": dict(test="welch_t", data=self.data, unit_ids=[[None] + ids[1:], ids]),
            "alpha that is not a number": dict(test="welch_t", data=self.data, alpha="x"),
            "alpha that is a list": dict(test="welch_t", data=self.data, alpha=[0.05]),
            "alpha of 0": dict(test="welch_t", data=self.data, alpha=0),
            "a group of text": dict(test="welch_t", data={"a": ["x", "y", "z"], "b": b}),
            "a table sent as one group": dict(test="welch_t", data={"a": [a, b], "b": b}),
            "an outcome type that does not exist": dict(test="welch_t", data=self.data, outcome_type="interval"),
            "a table with text": dict(test="chi_square", data={"observed": [["a", 1], [2, 5]]}),
        }
        for what, body in malformed.items():
            with self.subTest(what):
                response = self._post(**body)
                self.assertEqual(response.status_code, 400, response.content[:200])
                self.assertEqual(response.json()["error_type"], "GuardianInputError")
        # accepted for older callers and ignored, whatever it holds
        self.assertEqual(self._post(test="welch_t", data=self.data, max_cascades="x").status_code, 200)

    def test_a_statistic_that_is_not_defined_is_a_stopped_request_not_an_error(self):
        data = {"x": _scores(12).tolist(), "y": [3.0] * 12}
        response = self._post(test="spearman", data=data, declared_independent=True)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["result"])
        self.assertEqual(body["guardian_report"]["status"], "blocked")
        self.assertTrue(any("variable 2 takes a single value" in n for n in body["guardian_report"]["notes"]))

    def test_a_test_that_cannot_be_computed_is_422(self):
        data = {"x": _scores(12).tolist(), "y": _scores(12, roll=4).tolist()}
        with mock.patch.object(AutonomousCascadeEngine, "_exec_spearman", side_effect=ZeroDivisionError("division by zero")):
            response = self._post(test="spearman", data=data, declared_independent=True)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error_type"], "GuardianExecutionError")
        self.assertIn("could not be computed: division by zero", response.json()["error"])

    def test_a_question_whose_test_is_stopped_gets_the_reason_not_an_empty_answer(self):
        # Two columns named as a before and an after: the profiler suggests a paired test, and
        # nobody has declared the rows matched.
        rng = np.random.default_rng(8)
        before = rng.normal(50, 8, 30)
        table = pd.DataFrame({"weight_pre": before, "weight_post": before + rng.normal(2, 3, 30)})
        answer = AutonomousQueryHandler().handle_query(query_text="", df=table)
        self.assertEqual(answer.cascade_result["final_test"], "paired_t")
        self.assertIsNone(answer.cascade_result["result"])
        self.assertIsNone(answer.confidence)
        summary = answer.translation["summary"]
        self.assertTrue(summary.startswith("The test was not run. Paired t-test does not run:"), summary)
        self.assertIn("not declared as matched", summary)
        self.assertIn("The test was not run.", answer.warnings)

    def test_the_verifier_reads_a_claimed_paired_test_as_a_declaration_of_matched_rows(self):
        two = [[1.0, 2.0, 3.0], [2.0, 3.5, 3.1]]
        self.assertTrue(_claims_a_matched_design("paired_t", two))
        self.assertTrue(_claims_a_matched_design("wilcoxon_signed_rank", {"a": two[0], "b": two[1]}))
        self.assertFalse(_claims_a_matched_design("wilcoxon_signed_rank", [two[0]]))
        self.assertFalse(_claims_a_matched_design("independent_t", two))
        self.assertFalse(_claims_a_matched_design("no_such_test", two))



class TheManuscriptVerifierTest(SimpleTestCase):
    """The verifier re-runs the authors' test through the same engine."""

    @staticmethod
    def _verify(statistic, test_name, claim_type="t_statistic", **spec):
        claim = StatisticalClaim(location="Results", claim_id="C1", claim_type=claim_type, statistic_value=round(statistic, 2),
                                 statistic_raw=f"{statistic:.2f}", p_value=0.01, test_name=test_name)
        return verify_claim(ClaimVerificationRequest(claim=claim, data_spec=ClaimDataSpec(**spec)))

    def test_a_claimed_paired_test_is_re_run_as_a_paired_test(self):
        a, b = _scores(20), _scores(20, 0.4, 3)
        expected = stats.ttest_rel(a, b)
        verdict = self._verify(float(expected.statistic), "paired t-test", intended_test="paired_t", groups=[list(a), list(b)])
        self.assertEqual(verdict.recomputed_test, "paired_t")
        self.assertAlmostEqual(verdict.recomputed_p_value, expected.pvalue, places=12)
        self.assertTrue(verdict.statistic_match)
        self.assertNotEqual(verdict.verdict, Verdict.INSUFFICIENT_DATA)

    def test_a_re_analysis_that_is_stopped_says_why(self):
        counts = [[4, 2, 1], [1, 5, 2], [2, 1, 6]]
        verdict = self._verify(1.0, "Fisher's exact test", claim_type="chi_square", intended_test="fisher_exact", table=counts)
        self.assertEqual(verdict.verdict, Verdict.INSUFFICIENT_DATA)
        self.assertTrue(verdict.test_failed)
        self.assertTrue(verdict.test_failure_reason.startswith("test not run: "), verdict.test_failure_reason)
        self.assertIn("3 x 3", verdict.test_failure_reason)

    def test_a_table_of_counts_is_re_run_as_that_table(self):
        counts = [[30, 20], [25, 35]]
        expected = stats.chi2_contingency(counts, correction=False)
        verdict = self._verify(float(expected[0]), "chi-square test", claim_type="chi_square",
                               intended_test="chi_square_independence", table=counts)
        self.assertAlmostEqual(verdict.recomputed_statistic, expected[0], places=10)
        self.assertAlmostEqual(verdict.recomputed_p_value, expected[1], places=12)

    def test_the_declared_row_order_of_a_claim_reaches_the_engine(self):
        x = _scores(40)                      # in increasing order: each value close to the one before it
        y = 2.0 * x + _scores(40, roll=7, scale=0.5)
        statistic = float(AutonomousCascadeEngine().execute_with_cascade([x, y], "linear_regression").result.statistic)
        found = {}
        for sequential in (True, False):
            verdict = self._verify(statistic, "linear regression", claim_type="f_statistic", intended_test="linear_regression",
                                   x=list(x), y=list(y), rows_sequential=sequential)
            found[sequential] = any("lag-1" in message for message in verdict.assumption_violations)
        self.assertEqual(found, {True: True, False: False})
