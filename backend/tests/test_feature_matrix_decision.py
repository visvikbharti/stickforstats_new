"""One decision for a matrix of features, and no test chosen feature by feature.

A matrix of features (many genes, two groups of samples) gets one answer from the router: the unit
of analysis and the outcome type are assessed once for the whole matrix, one procedure runs for
every feature or none does, and the distributional checks are counted per feature for reporting
only. The policy that grades one feature here is the policy that grades a single test anywhere
else on the platform.

Until this entry point existed, the genomics module had a rule of its own and chose a test for each
gene from that gene's normality and variance tests.
"""
import numpy as np
from django.test import SimpleTestCase

from core.guardian import router
from core.guardian.guardian_core import GuardianCore


def patients():
    """Identifiers with the structure of a study in which patients gave several samples: 91 samples
    of 55 patients in two groups of 55 and 36; 17 patients gave more than one (one of them 9), and
    10 gave to both groups."""
    first, second = ["P0"], ["P0"] * 8
    for i in range(1, 10):
        first += [f"P{i}"]
        second += [f"P{i}"] * 2
    for i in range(10, 13):
        first += [f"P{i}"] * 3
    for i in range(13, 17):
        second += [f"P{i}"] * 2
    first += [f"P{i}" for i in range(17, 53)]
    second += [f"P{i}" for i in range(53, 55)]
    return first, second


class OneDecisionForTheMatrixTest(SimpleTestCase):
    def test_one_procedure_for_every_feature_and_the_grading_of_a_single_test(self):
        for n1, n2 in ((55, 36), (10, 12), (12, 40)):
            with self.subTest(n1=n1, n2=n2):
                matrix = np.random.default_rng(11).lognormal(0, 1.5, size=(200, n1 + n2))
                summary = router.summarise_feature_checks(matrix, range(n1), range(n1, n1 + n2), declared_independent=True)
                self.assertEqual(summary["procedure_for_all_features"], "welch_t")
                self.assertIsNone(summary["request_instead"])
                self.assertEqual(summary["reason"], "Welch's t-test for every feature. No feature is switched to another test.")
                # the same policy grades a gene here and a single test elsewhere
                one_by_one = sum(
                    router.diag_normality_per_group(router.make_context([row[:n1], row[n1:]])).severity == "critical"
                    for row in matrix)
                self.assertEqual(summary["normality"]["critical"], one_by_one)
                self.assertEqual(sum(summary["normality"].values()), 200)
                if min(n1, n2) >= router.DEFAULT_POLICY.clt_min_n:
                    # with that many samples in the smaller group no feature is graded critical for normality,
                    # and none is expected to be by chance
                    self.assertEqual((one_by_one, summary["expected_critical_by_chance"]), (0, 0.0))
                else:
                    self.assertGreater(one_by_one, 0)
                    by_chance = 200 * (1 - (1 - 0.05 / router.DEFAULT_POLICY.normality_critical_divisor) ** 2)
                    self.assertEqual(summary["expected_critical_by_chance"], round(by_chance, 1))
                    self.assertGreater(summary["expected_critical_by_chance"], 0)

    def test_a_feature_whose_normality_cannot_be_assessed_is_counted_as_such_and_not_as_clean(self):
        matrix = np.random.default_rng(13).normal(size=(30, 20))
        matrix[:4, :10] = 7.0                 # four features without any variation in the first group
        matrix[4:6, 10:] = np.nan             # two features without a value in the second group
        summary = router.summarise_feature_checks(matrix, range(10), range(10, 20), declared_independent=True)
        # The two features without a value in the second group are not tested: they are listed, and not graded.
        self.assertEqual(summary["not_tested"], {"too_few_values": [4, 5], "beyond_double_precision": [], "no_variation": []})
        # The four whose first group does not vary are tested, and their normality cannot be assessed in that group.
        self.assertEqual(summary["normality"]["not_evaluable"], 4)
        self.assertEqual(sum(summary["normality"].values()) + sum(len(rows) for rows in summary["not_tested"].values()), 30)
        self.assertLessEqual(summary["normality"]["none"], 24)

    def test_a_feature_with_missing_values_is_graded_on_the_values_it_has(self):
        # 35 samples a group; in every feature 10 values of the first group are missing. The policy grades one step
        # milder from 30 values on, and that size is the feature's own: 25 here, as for a single test of the feature.
        skewed = np.random.default_rng(20261119).lognormal(0, 1.5, size=(200, 70))
        skewed[:, :10] = np.nan
        summary = router.summarise_feature_checks(skewed, range(35), range(35, 70), declared_independent=True)
        one_by_one = [router.diag_normality_per_group(router.make_context([row[:35], row[35:]])).severity for row in skewed]
        self.assertGreater(one_by_one.count("critical"), 100)
        self.assertEqual({grade: summary["normality"][grade] for grade in ("critical", "warning", "minor")},
                         {grade: one_by_one.count(grade) for grade in ("critical", "warning", "minor")})
        self.assertEqual(summary["features_with_missing_values"], 200)
        # with no value missing the smaller group has 35 values, and no feature is graded critical
        complete = np.random.default_rng(20261119).lognormal(0, 1.5, size=(200, 70))
        summary = router.summarise_feature_checks(complete, range(35), range(35, 70), declared_independent=True)
        self.assertEqual((summary["normality"]["critical"], summary["features_with_missing_values"]), (0, 0))

    def test_the_level_of_the_request_grades_the_features_as_it_grades_a_single_test(self):
        matrix = np.random.default_rng(9).lognormal(0, 1.5, size=(120, 22))
        counts = {}
        for alpha in (0.01, 0.05, 0.2):
            summary = router.summarise_feature_checks(matrix, range(10), range(10, 22), alpha=alpha, declared_independent=True)
            one_by_one = sum(
                router.diag_normality_per_group(router.make_context([row[:10], row[10:]], alpha=alpha)).severity == "critical"
                for row in matrix)
            self.assertEqual(summary["normality"]["critical"], one_by_one, alpha)
            # two tests a feature, each critical by chance with the smaller of alpha / 10 and the largest p-value
            # the policy still grades critical
            by_chance = min(alpha / router.DEFAULT_POLICY.normality_critical_divisor, router.DEFAULT_POLICY.borderline_p)
            self.assertEqual(summary["expected_critical_by_chance"], round(120 * (1 - (1 - by_chance) ** 2), 1))
            counts[alpha] = one_by_one
        self.assertLess(counts[0.01], counts[0.05])
        self.assertLess(counts[0.05], counts[0.2])

    def test_the_samples_of_a_group_need_not_stand_together(self):
        # the two groups are given by the positions of their samples: any positions, in any order
        rng = np.random.default_rng(21)
        first, second = rng.lognormal(0, 1.5, size=(60, 9)), rng.normal(5, 1, size=(60, 11))
        together = np.hstack([first, second])
        where = rng.permutation(20)                  # column j of `together` stands at position where[j]
        mixed = np.empty_like(together)
        mixed[:, where] = together
        ids = [f"S{i}" for i in range(20)]
        ids[3], ids[12] = "twice", "twice"           # one unit in both groups
        mixed_ids = [None] * 20
        for j, position in enumerate(where):
            mixed_ids[position] = ids[j]
        for declared, moved in (({"declared_independent": True}, {"declared_independent": True}),
                                ({"unit_ids": ids}, {"unit_ids": mixed_ids})):
            expected = router.summarise_feature_checks(together, range(9), range(9, 20), **declared)
            found = router.summarise_feature_checks(mixed, list(where[:9]), list(where[9:]), **moved)
            self.assertEqual(found, expected)
        self.assertEqual(expected["design"]["n_units_in_several_groups"], 1)
        # and a third group in the matrix takes no part
        wider = np.hstack([together, rng.normal(100, 50, size=(60, 7))])
        self.assertEqual(router.summarise_feature_checks(wider, range(9), range(9, 20), declared_independent=True),
                         router.summarise_feature_checks(together, range(9), range(9, 20), declared_independent=True))

    def test_the_check_of_one_feature_selects_the_same_test(self):
        matrix = np.random.default_rng(12).lognormal(0, 1.5, size=(40, 22))
        summary = router.summarise_feature_checks(matrix, range(10), range(10, 22), declared_independent=True)
        guardian = GuardianCore()
        for row in matrix:
            decision, _context, _note = guardian.decide([row[:10], row[10:]], "t_test", declared_independent=True,
                                                        policy=router.DEFAULT_POLICY)
            self.assertEqual(decision.selected, summary["procedure_for_all_features"])

    def test_it_carries_the_ruleset_of_its_policy(self):
        matrix = np.random.default_rng(3).normal(size=(5, 20))
        for policy in (router.DEFAULT_POLICY, router.SCOPED_POLICY):
            summary = router.summarise_feature_checks(matrix, range(10), range(10, 20), declared_independent=True, policy=policy)
            self.assertEqual(summary["ruleset"], router.ruleset_hash(policy=policy))
        self.assertNotEqual(router.ruleset_hash(policy=router.DEFAULT_POLICY), router.ruleset_hash(policy=router.SCOPED_POLICY))


class TheDesignAndTheOutcomeTypeDecideForEveryFeatureTest(SimpleTestCase):
    def setUp(self):
        self.matrix = np.random.default_rng(4).normal(size=(50, 91))
        self.first, self.second = patients()

    def _summary(self, matrix=None, **declared):
        return router.summarise_feature_checks(self.matrix if matrix is None else matrix, range(55), range(55, 91), **declared)

    def test_samples_that_share_patients_stop_every_feature(self):
        summary = self._summary(unit_ids=self.first + self.second)
        self.assertIsNone(summary["procedure_for_all_features"])
        self.assertIsNone(summary["request_instead"])
        self.assertIn("not independent", summary["reason"])
        self.assertEqual((len(self.first), len(self.second)), (55, 36))
        self.assertEqual((summary["design"]["n_observations"], summary["design"]["n_units"]), (91, 55))
        self.assertEqual(summary["design"]["n_units_with_several_observations"], 17)
        self.assertEqual(summary["design"]["max_observations_per_unit"], 9)
        self.assertEqual(summary["design"]["n_units_in_several_groups"], 10)

    def test_declared_counts_stop_every_feature_and_no_test_is_run_in_their_place(self):
        summary = self._summary(np.abs(self.matrix).round(), outcome_type="count", declared_independent=True)
        self.assertIsNone(summary["procedure_for_all_features"])
        self.assertIsNone(summary["request_instead"])
        self.assertIn("count model", summary["reason"])

    def test_a_declared_ordinal_outcome_names_the_rank_test_and_runs_none(self):
        summary = self._summary(np.abs(self.matrix).round(), outcome_type="ordinal", declared_independent=True)
        self.assertIsNone(summary["procedure_for_all_features"])
        self.assertEqual(summary["request_instead"], "mann_whitney_u")

    def test_one_sample_of_each_patient_in_each_group_names_the_paired_test_and_runs_none(self):
        identifiers = [f"P{i}" for i in range(12)] * 2
        summary = router.summarise_feature_checks(self.matrix[:, :24], range(12), range(12, 24), unit_ids=identifiers)
        self.assertIsNone(summary["procedure_for_all_features"])
        self.assertEqual(summary["request_instead"], "paired_t")
        self.assertIn("request the paired t-test", summary["reason"])

    def test_with_nothing_declared_the_strict_policy_tests_nothing_and_the_other_says_what_was_not_assessed(self):
        strict = self._summary()
        self.assertEqual((strict["independence"], strict["procedure_for_all_features"]), ("not_evaluable", None))
        self.assertIn("Independence was not assessed", strict["reason"])
        scoped = self._summary(policy=router.SCOPED_POLICY)
        self.assertEqual((scoped["independence"], scoped["procedure_for_all_features"]), ("not_evaluable", "welch_t"))

    def test_the_decision_does_not_look_at_the_values(self):
        # the same declarations, three different matrices: one decision
        skewed = np.random.default_rng(5).lognormal(0, 2.0, size=(50, 91))
        unequal = self.matrix * np.r_[np.ones(55), np.full(36, 25.0)]
        for matrix in (self.matrix, skewed, unequal):
            summary = self._summary(matrix, declared_independent=True, outcome_type="continuous")
            self.assertEqual((summary["procedure_for_all_features"], summary["request_instead"]), ("welch_t", None))
