"""
Differential expression: one test for every gene, and one decision for the whole matrix.

Until v1.3.0 the genomics module chose a test for each gene from that gene's own Shapiro-Wilk and
Levene tests at p < 0.05 (Student's t, Welch's t or Mann-Whitney U; one-way ANOVA or
Kruskal-Wallis for three or more groups), with a score of its own, and took no information about
which samples came from the same subject. The rest of the platform graded normality by another
rule, so the same data were judged twice, differently.

Now Guardian's router decides once for the matrix, from what the request declares. Welch's t-test
runs for every gene, or for none. These tests hold that in place: at the service, at the two
routes, and in the source of the module.
"""

import ast
import json
import math
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase, TestCase, override_settings
from scipy import stats
from statsmodels.stats.multitest import multipletests

from core.guardian import router
from core.guardian.guardian_core import GuardianInputError
from core.services.genomics import differential_expression as genomics
from core.services.genomics.differential_expression import DifferentialExpressionService

URL = "/api/v1/genomics/differential-expression/"
VOLCANO = "/api/v1/genomics/volcano-plot/"

# What the module's own rule produced. Nothing of it is left in an answer.
FIELDS_OF_THE_OLD_RULE = (
    "guardian_confidence", "assumptions_passed", "cascaded", "violations", "n_cascaded",
    "n_genes_cascaded", "cascade_rate", "mean_confidence", "min_confidence",
    "n_normality_violations", "n_variance_violations",
)


def welch_by_hand(a, b):
    """Welch's t-test from its formula: the statistic, the Welch-Satterthwaite degrees of freedom
    and the two-sided p-value. Shares no code with the service."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    va, vb = a.var(ddof=1) / a.size, b.var(ddof=1) / b.size
    t = (a.mean() - b.mean()) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (a.size - 1) + vb ** 2 / (b.size - 1))
    return t, 2 * stats.t.sf(abs(t), df)


def patients():
    """Identifiers with the structure of a study in which patients gave several samples: 91 samples
    of 55 patients in two groups of 55 and 36; 17 patients gave more than one sample (one of them
    9), and 10 gave samples to both groups."""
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


def every_key(value):
    """Every key of a nested answer."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from every_key(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from every_key(inner)


class OneTestForEveryGeneTest(SimpleTestCase):
    def _matrix(self, rng, n1, n2):
        """Genes of five kinds: normal with equal variances, skewed, unequal variances, with an
        outlier, and without variation in one group."""
        rows = [
            np.r_[rng.normal(5, 1, n1), rng.normal(5.8, 1, n2)],
            np.r_[rng.lognormal(0, 1.5, n1), rng.lognormal(0.6, 1.5, n2)],
            np.r_[rng.normal(5, 0.2, n1), rng.normal(5, 6.0, n2)],
            np.r_[rng.normal(5, 1, n1 - 1), 60.0, rng.normal(5, 1, n2)],
            np.r_[np.zeros(n1), rng.normal(5, 1, n2)],
        ]
        return np.array(rows), ["normal", "skewed", "unequal_variances", "outlier", "silent_in_one_group"]

    def test_the_test_is_welch_whatever_the_values_look_like(self):
        rng = np.random.default_rng(20261119)
        for n1, n2 in ((6, 6), (12, 40), (55, 36)):
            with self.subTest(n1=n1, n2=n2):
                matrix, names = self._matrix(rng, n1, n2)
                result = DifferentialExpressionService(input_scale="linear").analyze(
                    matrix, names, ["a"] * n1 + ["b"] * n2, declared_independent=True)
                self.assertEqual(result.test, "welch_t")
                self.assertEqual(result.guardian_summary["procedure_for_all_features"], "welch_t")
                for gene, row in zip(result.gene_results, matrix):
                    self.assertEqual(gene.test_used, "welch_t", gene.gene_name)
                    t, p = welch_by_hand(row[:n1], row[n1:])
                    self.assertAlmostEqual(gene.statistic, t, delta=1e-9 * max(1.0, abs(t)), msg=gene.gene_name)
                    self.assertAlmostEqual(gene.raw_p_value, p, delta=1e-9 * p, msg=gene.gene_name)

    def test_the_result_of_a_gene_does_not_depend_on_the_other_genes(self):
        rng = np.random.default_rng(7)
        gene = np.r_[rng.normal(5, 1, 8), rng.normal(6, 1, 9)]
        among_normal = np.vstack([gene, rng.normal(5, 1, (30, 17))])
        among_skewed = np.vstack([gene, rng.lognormal(0, 2, (30, 17))])
        results = []
        for matrix in (among_normal, among_skewed):
            result = DifferentialExpressionService(input_scale="linear").analyze(
                matrix, [f"g{i}" for i in range(31)], ["a"] * 8 + ["b"] * 9, declared_independent=True)
            results.append((result.gene_results[0].test_used, result.gene_results[0].statistic, result.gene_results[0].raw_p_value))
        self.assertEqual(results[0], results[1])

    def test_the_adjusted_p_values_are_benjamini_hochberg_over_the_genes_that_were_computed(self):
        rng = np.random.default_rng(11)
        matrix = rng.normal(5, 1, (60, 14))
        matrix[:10, 7:] += 2.5
        matrix[20] = 4.0                      # not computed
        matrix[21, :7] = np.nan               # not computed: no value in one group
        result = DifferentialExpressionService(input_scale="log2", alpha=0.05).analyze(
            matrix, [f"g{i}" for i in range(60)], ["a"] * 7 + ["b"] * 7, declared_independent=True)
        computed = [g for g in result.gene_results if g.computed]
        self.assertEqual((len(computed), result.n_tested, result.n_not_computed), (58, 58, 2))
        expected = multipletests([g.raw_p_value for g in computed], method="fdr_bh")[1]
        for gene, adjusted in zip(computed, expected):
            self.assertAlmostEqual(gene.adjusted_p_value, adjusted, delta=1e-12, msg=gene.gene_name)
        self.assertEqual(result.n_significant, int((expected < 0.05).sum()))
        self.assertGreater(result.n_significant, 0)

    def test_the_level_of_the_request_is_the_level_of_the_answer(self):
        # The summary's alpha was the constant 0.05, whatever the request said.
        rng = np.random.default_rng(3)
        matrix = rng.normal(5, 1, (40, 12))
        matrix[:8, 6:] += 2.2
        for alpha in (0.01, 0.05, 0.2):
            result = DifferentialExpressionService(input_scale="log2", alpha=alpha).analyze(
                matrix, [f"g{i}" for i in range(40)], ["a"] * 6 + ["b"] * 6, declared_independent=True)
            written = result.to_dict()
            self.assertEqual(written["summary"]["alpha"], alpha)
            self.assertEqual(written["summary"]["n_significant"],
                             sum(1 for g in written["gene_results"] if g["adjusted_p_value"] < alpha))
        counts = [DifferentialExpressionService(input_scale="log2", alpha=a).analyze(
            matrix, [f"g{i}" for i in range(40)], ["a"] * 6 + ["b"] * 6, declared_independent=True).n_significant
            for a in (0.01, 0.2)]
        self.assertLess(counts[0], counts[1])           # the level does something

    def test_no_field_of_the_old_rule_is_in_the_answer(self):
        rng = np.random.default_rng(5)
        result = DifferentialExpressionService(input_scale="log2").analyze(
            rng.lognormal(0, 1.5, (6, 12)), [f"g{i}" for i in range(6)], ["a"] * 6 + ["b"] * 6, declared_independent=True)
        written = result.to_dict()
        keys = set(every_key(written))
        for name in FIELDS_OF_THE_OLD_RULE:
            self.assertNotIn(name, keys)
        self.assertEqual(set(written["gene_results"][0]), {
            "gene_name", "test_used", "statistic", "raw_p_value", "adjusted_p_value", "log2_fold_change",
            "mean_group1", "mean_group2", "n_group1", "n_group2", "test_failed", "test_failure_reason", "significant"})
        self.assertEqual(set(written["volcano_data"][0]), {"gene", "log2fc", "neg_log10_padj", "significant"})


class TheDecisionForTheMatrixTest(SimpleTestCase):
    def setUp(self):
        self.matrix = np.random.default_rng(4).normal(8, 1, size=(30, 91))
        self.first, self.second = patients()
        self.labels = ["primary"] * 55 + ["metastasis"] * 36
        self.names = [f"g{i}" for i in range(30)]

    def _result(self, matrix=None, **declared):
        return DifferentialExpressionService(input_scale="log2").analyze(
            self.matrix if matrix is None else matrix, self.names, self.labels, "primary", "metastasis", **declared)

    def assert_nothing_was_tested(self, result):
        self.assertFalse(result.tested)
        self.assertIsNone(result.guardian_summary["procedure_for_all_features"])
        written = result.to_dict()
        self.assertIsNone(written["gene_results"])
        self.assertIsNone(written["volcano_data"])
        for count in ("test", "n_tested", "n_not_computed", "n_significant"):
            self.assertIsNone(written["summary"][count], count)
        json.dumps(written, allow_nan=False)
        return written

    def test_samples_of_the_same_patients_are_not_tested(self):
        # 91 samples of 55 patients, 17 of them sampled more than once, 10 in both groups
        result = self._result(unit_ids=self.first + self.second)
        written = self.assert_nothing_was_tested(result)
        summary = written["guardian_summary"]
        self.assertEqual(summary["independence"], "violated")
        self.assertEqual((summary["design"]["n_observations"], summary["design"]["n_units"]), (91, 55))
        self.assertEqual(summary["design"]["n_units_with_several_observations"], 17)
        self.assertEqual(summary["design"]["n_units_in_several_groups"], 10)
        self.assertIn("91 observations come from 55 units", summary["reason"])
        self.assertIn("not independent", summary["reason"])
        self.assertIsNone(summary["request_instead"])
        self.assertIsNone(written["how_to_declare"])         # it was declared: by the identifiers

    def test_a_different_patient_for_every_sample_is_tested(self):
        result = self._result(unit_ids=[f"S{i}" for i in range(91)])
        self.assertEqual(result.test, "welch_t")
        self.assertEqual((result.guardian_summary["independence"], result.guardian_summary["independence_basis"]),
                         ("satisfied", "identifiers"))
        self.assertEqual(len(result.gene_results), 30)

    def test_nothing_declared_nothing_tested_and_the_answer_says_how_to_declare(self):
        written = self.assert_nothing_was_tested(self._result())
        self.assertEqual(written["guardian_summary"]["independence"], "not_evaluable")
        self.assertIn("Independence was not assessed", written["guardian_summary"]["reason"])
        self.assertEqual(written["how_to_declare"], genomics.HOW_TO_DECLARE)
        for argument in ('"unit_ids"', '"declared_independent"'):
            self.assertIn(argument, written["how_to_declare"])

    def test_declared_counts_are_not_tested_and_a_count_model_is_named(self):
        counts = np.random.default_rng(6).poisson(40, size=(30, 91)).astype(float)
        written = self.assert_nothing_was_tested(self._result(counts, declared_independent=True, outcome_type="count"))
        self.assertIn("count model", written["guardian_summary"]["reason"])
        self.assertIn("edgeR or DESeq2", written["guardian_summary"]["reason"])
        self.assertIsNone(written["guardian_summary"]["request_instead"])
        self.assertIsNone(written["how_to_declare"])

    def test_a_declared_ordinal_outcome_names_the_rank_test_and_runs_none(self):
        written = self.assert_nothing_was_tested(self._result(declared_independent=True, outcome_type="ordinal"))
        self.assertEqual(written["guardian_summary"]["request_instead"], "mann_whitney_u")

    def test_one_sample_of_each_patient_in_each_group_names_the_paired_test_and_runs_none(self):
        identifiers = [f"P{i}" for i in range(12)] * 2
        result = DifferentialExpressionService(input_scale="log2").analyze(
            self.matrix[:, :24], self.names, ["before"] * 12 + ["after"] * 12, "before", "after", unit_ids=identifiers)
        written = self.assert_nothing_was_tested(result)
        self.assertEqual(written["guardian_summary"]["request_instead"], "paired_t")

    def test_the_decision_is_the_router_s_and_nothing_is_added_or_left_out(self):
        for declared in ({"declared_independent": True}, {"unit_ids": self.first + self.second}, {},
                         {"declared_independent": True, "outcome_type": "count"}):
            with self.subTest(declared=sorted(declared)):
                result = self._result(**declared)
                direct = router.summarise_feature_checks(self.matrix, range(55), range(55, 91), alpha=0.05,
                                                         policy=router.DEFAULT_POLICY, **declared)
                self.assertEqual(result.guardian_summary, direct)
                self.assertEqual(result.guardian_summary["ruleset"], router.ruleset_hash(policy=router.DEFAULT_POLICY))

    def test_the_unit_of_analysis_has_to_be_declared(self):
        # the policy of this module is the router's strict one: an undeclared unit stops the request
        self.assertIs(DifferentialExpressionService.policy, router.DEFAULT_POLICY)
        self.assertTrue(router.DEFAULT_POLICY.require_declared_unit)

    def test_the_values_do_not_decide(self):
        rng = np.random.default_rng(8)
        matrices = (self.matrix, rng.lognormal(0, 2.0, size=(30, 91)),
                    self.matrix * np.r_[np.ones(55), np.full(36, 25.0)], rng.poisson(3, size=(30, 91)).astype(float))
        for declared, expected in (({"declared_independent": True}, "welch_t"), ({}, None),
                                   ({"unit_ids": self.first + self.second}, None)):
            for matrix in matrices:
                self.assertEqual(self._result(matrix, **declared).test, expected)

    def test_the_level_grades_the_normality_counts_as_it_grades_a_single_test(self):
        skewed = np.random.default_rng(9).lognormal(0, 1.5, size=(120, 22))
        labels = ["a"] * 10 + ["b"] * 12
        for alpha in (0.01, 0.05):
            result = DifferentialExpressionService(input_scale="linear", alpha=alpha).analyze(
                skewed, [f"g{i}" for i in range(120)], labels, declared_independent=True)
            one_by_one = sum(
                router.diag_normality_per_group(router.make_context([row[:10], row[10:]], alpha=alpha)).severity == "critical"
                for row in skewed)
            self.assertEqual(result.guardian_summary["normality"]["critical"], one_by_one)
            self.assertGreater(one_by_one, 0)


class WhatIsSaidAboutAnOutcomeTypeNobodyDeclaredTest(SimpleTestCase):
    LABELS = ["a"] * 6 + ["b"] * 6

    def _note(self, matrix, **declared):
        return DifferentialExpressionService(input_scale="linear").analyze(
            matrix, [f"g{i}" for i in range(len(matrix))], self.LABELS, declared_independent=True, **declared).outcome_type_note

    def test_whole_numbers_are_pointed_out(self):
        counts = np.random.default_rng(1).poisson(30, size=(20, 12)).astype(float)
        note = self._note(counts)
        self.assertEqual(note, "The outcome type was not declared; it is treated as continuous. All values are "
                               "non-negative whole numbers; if they are counts, declare it.")
        # the sentence a single test of such values gets
        single = router.diag_outcome_type(router.make_context([counts[0, :6], counts[0, 6:]]))
        self.assertEqual(note, single.message)

    def test_it_reads_every_gene_and_not_the_first(self):
        counts = np.random.default_rng(1).poisson(30, size=(20, 12)).astype(float)
        counts[13, 4] += 0.5                 # one value of one gene is not a whole number
        self.assertEqual(self._note(counts), "The outcome type was not declared; it is treated as continuous.")
        counts[13, 4] -= 0.5
        counts[0] = np.random.default_rng(2).normal(5, 1, 12)        # the first gene is not whole numbers
        self.assertEqual(self._note(counts), "The outcome type was not declared; it is treated as continuous.")

    def test_a_declared_outcome_type_gets_no_note(self):
        values = np.random.default_rng(3).normal(5, 1, (5, 12))
        self.assertIsNone(self._note(values, outcome_type="continuous"))

    def test_the_samples_outside_the_comparison_are_not_read(self):
        counts = np.random.default_rng(1).poisson(30, size=(20, 18)).astype(float)
        counts[:, 12:] += 0.25               # a third group, not whole numbers
        result = DifferentialExpressionService(input_scale="linear").analyze(
            counts, [f"g{i}" for i in range(20)], self.LABELS + ["c"] * 6, "a", "b", declared_independent=True)
        self.assertIn("whole numbers", result.outcome_type_note)


class WhatARequestMayDeclareTest(SimpleTestCase):
    """A declaration is read by the gate that reads every other request of the platform."""

    def setUp(self):
        self.matrix = np.random.default_rng(12).normal(5, 1, (4, 10))
        self.labels = ["a"] * 5 + ["b"] * 5
        self.service = DifferentialExpressionService(input_scale="linear")

    def _refused(self, **arguments):
        with self.assertRaises(GuardianInputError) as refused:
            self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], self.labels, **arguments)
        return str(refused.exception)

    def test_an_outcome_type_the_router_does_not_know(self):
        self.assertEqual(self._refused(declared_independent=True, outcome_type="banana"),
                         "outcome_type must be one of ('continuous', 'ordinal', 'count', 'binary')")

    def test_identifiers(self):
        ids = [f"S{i}" for i in range(10)]
        self.assertEqual(self._refused(unit_ids=ids[:9]),
                         "unit_ids gives 9 identifier(s) for 10 samples; it must give one for every sample, in the order "
                         "of the columns")
        self.assertIn("for 10 samples", self._refused(unit_ids=ids + ["extra"]))
        self.assertEqual(self._refused(unit_ids="abcdefghij"), "unit_ids must be a list with one identifier for every sample")
        self.assertEqual(self._refused(unit_ids={i: i for i in range(10)}),
                         "unit_ids must be a list with one identifier for every sample")
        for missing in (None, "", "  ", float("nan")):
            with self.subTest(missing=missing):
                self.assertEqual(self._refused(unit_ids=[missing] + ids[1:]),
                                 "group 1 has 1 row(s) without an identifier; give every row an identifier, or declare "
                                 "the design instead")
        self.assertIn("group 2 has 2 row(s) without an identifier", self._refused(unit_ids=ids[:8] + [None, None]))

    def test_a_missing_identifier_of_a_sample_outside_the_comparison_does_not_matter(self):
        matrix = np.random.default_rng(13).normal(5, 1, (4, 15))
        ids = [f"S{i}" for i in range(10)] + [None] * 5
        result = self.service.analyze(matrix, ["g0", "g1", "g2", "g3"], self.labels + ["c"] * 5, "a", "b", unit_ids=ids)
        self.assertEqual(result.test, "welch_t")

    def test_the_yes_or_no_and_the_level(self):
        self.assertEqual(self._refused(declared_independent="true"), "declared_independent must be true or false")
        for alpha in (0, 1, 5, -0.05):
            with self.subTest(alpha=alpha):
                with self.assertRaises(GuardianInputError) as refused:
                    DifferentialExpressionService(input_scale="linear", alpha=alpha).analyze(
                        self.matrix, ["g0", "g1", "g2", "g3"], self.labels, declared_independent=True)
                self.assertEqual(str(refused.exception), "alpha must be a number strictly between 0 and 1")

    def test_a_group_of_one_sample(self):
        with self.assertRaises(GuardianInputError) as refused:
            self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], ["a"] * 9 + ["b"], declared_independent=True)
        self.assertEqual(str(refused.exception), "group 2 has 1 usable observation(s); at least 2 are required")


class TheTwoGroupsTest(SimpleTestCase):
    """A group that is named has to be one of the labels of the samples."""

    def setUp(self):
        rng = np.random.default_rng(20261119)
        self.matrix = np.abs(rng.normal(5, 1, (4, 10))) + 1
        self.matrix[0, :5] += 6                       # gene g0 is higher in the samples labelled "treated"
        self.labels = ["treated"] * 5 + ["untreated"] * 5
        self.service = DifferentialExpressionService(input_scale="linear")

    def _analyze(self, *names):
        return self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], self.labels, *names, declared_independent=True)

    def test_a_name_that_is_no_label_is_refused(self):
        # It used to be answered: the first label in alphabetical order became "control", so the
        # treated samples were the reference, and the gene that is higher in them was reported as
        # lower in "treatment".
        for names in (("control", "treatment"), ("treated", "treatment"), ("control", "untreated")):
            with self.subTest(names=names):
                with self.assertRaises(ValueError) as refused:
                    self._analyze(*names)
                self.assertIn("is not one of the groups of the samples: 'treated', 'untreated'", str(refused.exception))
        with self.assertRaises(ValueError) as refused:
            self._analyze("treated", "treated")
        self.assertIn("two different groups are compared", str(refused.exception))

    def test_the_answer_names_the_groups_it_compared_in_the_order_it_used(self):
        for names, expected in (((), ("treated", "untreated")), (("untreated", "treated"), ("untreated", "treated")),
                                (("untreated",), ("untreated", "treated")), ((None, "treated"), ("untreated", "treated"))):
            with self.subTest(names=names):
                result = self._analyze(*names)
                self.assertEqual((result.group1_name, result.group2_name), expected)
                gene = result.gene_results[0]
                higher_in_group_one = gene.mean_group1 > gene.mean_group2
                self.assertEqual(higher_in_group_one, expected[0] == "treated")
                self.assertEqual(gene.log2_fold_change < 0, expected[0] == "treated")
                self.assertAlmostEqual(gene.log2_fold_change, math.log2(gene.mean_group2 / gene.mean_group1), places=10)

    def test_the_samples_of_a_group_need_not_stand_together(self):
        together = self._analyze("untreated", "treated")
        order = np.random.default_rng(5).permutation(10)
        ids = [f"S{i}" for i in range(10)]
        mixed = self.service.analyze(self.matrix[:, order], ["g0", "g1", "g2", "g3"], [self.labels[i] for i in order],
                                     "untreated", "treated", unit_ids=[ids[i] for i in order])
        self.assertNotEqual([self.labels[i] for i in order], self.labels)
        for one, other in zip(together.gene_results, mixed.gene_results):
            self.assertAlmostEqual(one.raw_p_value, other.raw_p_value, delta=1e-12 * one.raw_p_value)
            self.assertAlmostEqual(one.log2_fold_change, other.log2_fold_change, places=12)
            self.assertEqual((one.n_group1, one.n_group2), (other.n_group1, other.n_group2))
        # the identifiers follow their samples: one subject in both groups is found wherever its samples stand
        ids[0], ids[9] = "twice", "twice"
        stopped = self.service.analyze(self.matrix[:, order], ["g0", "g1", "g2", "g3"], [self.labels[i] for i in order],
                                       unit_ids=[ids[i] for i in order])
        self.assertFalse(stopped.tested)
        self.assertEqual(stopped.guardian_summary["design"]["n_units_in_several_groups"], 1)

    def test_one_group_only(self):
        with self.assertRaises(ValueError) as refused:
            self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], ["a"] * 10, declared_independent=True)
        self.assertEqual(str(refused.exception), "At least 2 groups required for differential expression")

    def test_labels_of_mixed_kinds_are_read(self):
        result = self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], [0] * 5 + ["KO"] * 5, declared_independent=True)
        self.assertEqual({result.group1_name, result.group2_name}, {0, "KO"})

    def test_what_cannot_be_read_as_a_matrix(self):
        for matrix, names in ((self.matrix[0], ["g0"]), (np.empty((0, 10)), []), ([["a"] * 10], ["g0"]), (self.matrix, ["g0"])):
            with self.assertRaises(ValueError):
                self.service.analyze(matrix, names, self.labels, declared_independent=True)
        with self.assertRaises(ValueError):
            self.service.analyze(self.matrix, ["g0", "g1", "g2", "g3"], self.labels[:9], declared_independent=True)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheRoutesTest(TestCase):
    def setUp(self):
        rng = np.random.default_rng(20261119)
        self.matrix = np.abs(rng.normal(5, 1, (6, 12))) + 1
        self.matrix[0, 6:] += 5
        self.body = {"expression_matrix": self.matrix.tolist(), "gene_names": [f"G{i}" for i in range(6)],
                     "sample_groups": ["control"] * 6 + ["treatment"] * 6, "declared_independent": True}

    def post(self, url=URL, **changes):
        body = {key: value for key, value in {**self.body, **changes}.items() if value is not ...}
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_a_request_with_its_declaration(self):
        status, answer = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(answer["summary"]["test"], "welch_t")
        self.assertEqual((answer["summary"]["group1_name"], answer["summary"]["group2_name"]), ("control", "treatment"))
        self.assertEqual((answer["summary"]["n_tested"], answer["summary"]["n_not_computed"]), (6, 0))
        self.assertEqual({gene["test_used"] for gene in answer["gene_results"]}, {"welch_t"})
        t, p = welch_by_hand(self.matrix[0, :6], self.matrix[0, 6:])
        self.assertAlmostEqual(answer["gene_results"][0]["raw_p_value"], p, delta=1e-9 * p)
        self.assertEqual(answer["guardian_summary"]["ruleset"], router.ruleset_hash(policy=router.DEFAULT_POLICY))
        self.assertIsNone(answer["how_to_declare"])
        self.assertFalse(set(every_key(answer)) & set(FIELDS_OF_THE_OLD_RULE))

    def test_a_request_without_a_declaration_is_answered_and_nothing_is_tested(self):
        for url in (URL, VOLCANO):
            with self.subTest(url=url):
                status, answer = self.post(url, declared_independent=...)
                self.assertEqual(status, 200)
                self.assertIsNone(answer["summary"]["test"])
                self.assertIsNone(answer["summary"]["n_significant"])
                self.assertIsNone(answer["volcano_data"])
                self.assertIsNone(answer["guardian_summary"]["procedure_for_all_features"])
                self.assertIn("Independence was not assessed", answer["guardian_summary"]["reason"])
                self.assertEqual(answer["how_to_declare"], genomics.HOW_TO_DECLARE)
        self.assertIsNone(self.post(declared_independent=...)[1]["gene_results"])

    def test_identifiers_that_repeat(self):
        status, answer = self.post(declared_independent=..., unit_ids=[f"P{i}" for i in range(6)] + ["P0", "P0", "P1", "P7", "P8", "P9"])
        self.assertEqual(status, 200)
        self.assertIsNone(answer["summary"]["test"])
        self.assertEqual(answer["guardian_summary"]["independence"], "violated")
        self.assertEqual(answer["guardian_summary"]["design"]["n_units"], 9)

    def test_what_a_request_cannot_say(self):
        cases = {
            "an outcome type nobody knows": ({"outcome_type": "banana"}, "outcome_type must be one of"),
            "a yes that is a text": ({"declared_independent": "true"}, '"declared_independent" must be true or false.'),
            "identifiers for some samples": ({"unit_ids": ["P1", "P2"]}, "unit_ids gives 2 identifier(s) for 12 samples"),
            "identifiers as a text": ({"unit_ids": "P1P2P3P4P5P6"}, "unit_ids must be a list"),
            "a missing identifier": ({"unit_ids": [None] + [f"P{i}" for i in range(11)]}, "without an identifier"),
            "a level of 5": ({"alpha": 5}, "alpha must be a number strictly between 0 and 1"),
            "a level that is a word": ({"alpha": "five"}, '"alpha" must be a number'),
            "a level that is a yes": ({"alpha": True}, '"alpha" must be a number'),
            "a threshold that is a word": ({"log2fc_threshold": "big"}, '"log2fc_threshold" must be a number'),
            "a scale nobody knows": ({"input_scale": "ln"}, "input_scale must be one of"),
            "a name that is no label": ({"group1_name": "wild type"}, "is not one of the groups of the samples"),
            "one group": ({"sample_groups": ["control"] * 12}, "At least 2 groups required"),
            "labels for some samples": ({"sample_groups": ["control", "treatment"]}, "sample_groups length (2) must match number of samples (12)"),
            "a label that is a list": ({"sample_groups": [["control"]] * 6 + [["treatment"]] * 6}, "every group label must be a text or a number"),
            "an identifier that is a list": ({"unit_ids": [[i] for i in range(12)]}, "every identifier in unit_ids must be a text or a number"),
            "no labels": ({"sample_groups": ...}, "sample_groups is required"),
            "one gene as a flat list": ({"expression_matrix": self.matrix[0].tolist()}, "one row for every gene"),
            "rows of unequal length": ({"expression_matrix": [[1, 2, 3], [1, 2]]}, "rows of numbers of equal length"),
            "no matrix": ({"expression_matrix": ...}, "Provide either 'expression_matrix' or 'csv_data'"),
            "a CSV that is no text": ({"expression_matrix": ..., "csv_data": 7}, "csv_data must be the text of a CSV file"),
        }
        for url in (URL, VOLCANO):
            for name, (changes, message) in cases.items():
                with self.subTest(url=url, case=name):
                    status, answer = self.post(url, **changes)
                    self.assertEqual(status, 400, answer)
                    self.assertIn(message, answer["error"])

    def test_a_missing_value_is_answered(self):
        # null in the matrix: the request used to end in a server error, because the answer held a NaN
        rows = self.matrix.tolist()
        rows[1][2] = None
        status, answer = self.post(expression_matrix=rows)
        self.assertEqual(status, 200)
        gene = answer["gene_results"][1]
        self.assertEqual((gene["n_group1"], gene["n_group2"]), (5, 6))
        self.assertFalse(gene["test_failed"])
        self.assertEqual((answer["gene_results"][0]["n_group1"], answer["gene_results"][0]["n_group2"]), (6, 6))

    def test_three_groups(self):
        rows = np.hstack([self.matrix, self.matrix[:, :4] + 0.5]).tolist()
        labels = ["control"] * 6 + ["treatment"] * 6 + ["other"] * 4
        status, answer = self.post(expression_matrix=rows, sample_groups=labels)
        self.assertEqual(status, 400)
        self.assertIn("The samples carry 3 groups ('control', 'other', 'treatment')", answer["error"])
        status, answer = self.post(expression_matrix=rows, sample_groups=labels, group1_name="control", group2_name="treatment")
        self.assertEqual(status, 200)
        self.assertEqual((answer["summary"]["n_samples"], answer["summary"]["n_group1"], answer["summary"]["n_group2"],
                          answer["summary"]["n_samples_not_compared"]), (16, 6, 6, 4))
        self.assertEqual({gene["test_used"] for gene in answer["gene_results"]}, {"welch_t"})
        # the same genes as the request without the third group
        self.assertEqual(answer["gene_results"],
                         self.post(group1_name="control", group2_name="treatment")[1]["gene_results"])

    def test_the_level_is_reported_as_it_was_sent(self):
        status, answer = self.post(alpha=0.01)
        self.assertEqual((status, answer["summary"]["alpha"]), (200, 0.01))
        status, answer = self.post(VOLCANO, alpha=0.01)
        self.assertEqual((status, answer["thresholds"]["padj_threshold"]), (200, 0.01))

    def test_the_volcano_route_applies_the_threshold_it_reports(self):
        # a small and clear difference: 0.3 on a mean of 5
        rng = np.random.default_rng(77)
        small = rng.normal(5, 0.05, (10, 12))
        small[0, 6:] += 0.3
        status, answer = self.post(VOLCANO, expression_matrix=small.tolist(), gene_names=...)
        self.assertEqual(status, 200)
        self.assertEqual(answer["thresholds"], {"log2fc_threshold": 1.0, "padj_threshold": 0.05})
        point = answer["volcano_data"][0]
        self.assertLess(abs(point["log2fc"]), 1.0)
        self.assertGreater(point["neg_log10_padj"], -math.log10(0.05))     # clear by its p-value
        self.assertFalse(point["significant"])                               # and inside the threshold
        self.assertEqual(answer["summary"]["n_significant"], 0)
        # the threshold that is sent is the threshold that is applied and reported
        status, answer = self.post(VOLCANO, expression_matrix=small.tolist(), gene_names=..., log2fc_threshold=0.05)
        self.assertEqual(answer["thresholds"]["log2fc_threshold"], 0.05)
        self.assertTrue(answer["volcano_data"][0]["significant"])
        self.assertEqual(answer["summary"]["n_significant"], 1)
        # the other route has no threshold unless one is sent, and says so
        status, answer = self.post(expression_matrix=small.tolist(), gene_names=...)
        self.assertIsNone(answer["summary"]["log2fc_threshold"])
        self.assertTrue(answer["gene_results"][0]["significant"])
        status, answer = self.post(expression_matrix=small.tolist(), gene_names=..., log2fc_threshold=1.0)
        self.assertEqual(answer["summary"]["log2fc_threshold"], 1.0)
        self.assertFalse(answer["gene_results"][0]["significant"])

    def test_the_text_of_a_csv_file(self):
        header = "gene," + ",".join(f"s{i}" for i in range(12))
        lines = [header] + [f"G{i}," + ",".join(repr(float(v)) for v in row) for i, row in enumerate(self.matrix)]
        status, answer = self.post(expression_matrix=..., gene_names=..., csv_data="\n".join(lines))
        self.assertEqual(status, 200)
        self.assertEqual([gene["gene_name"] for gene in answer["gene_results"]], [f"G{i}" for i in range(6)])
        self.assertEqual(answer["gene_results"], self.post()[1]["gene_results"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTestAndItsPValueDoNotFollowTheDataTest(TestCase):
    """500 random requests. Whether the values of a gene are normal with equal variances or not,
    the test that runs is the same, and the p-value is that test's."""

    REQUESTS = 500

    def test_the_route(self):
        rng = np.random.default_rng(1811)
        kinds = {"satisfying": 0, "violating": 0}
        genes = 0
        for request in range(self.REQUESTS):
            n1, n2 = int(rng.integers(3, 15)), int(rng.integers(3, 15))
            kind = "satisfying" if request % 2 == 0 else "violating"
            rows = []
            for _gene in range(3):
                if kind == "satisfying":
                    row = np.r_[rng.normal(10, 2, n1), rng.normal(10 + rng.normal(0, 2), 2, n2)]
                else:
                    how = rng.integers(3)
                    if how == 0:       # skewed
                        row = np.r_[rng.lognormal(1, 1.5, n1), rng.lognormal(1.5, 1.5, n2)]
                    elif how == 1:     # unequal variances
                        row = np.r_[rng.normal(10, 0.1, n1), rng.normal(10, 9, n2)]
                    else:              # a far value
                        row = np.r_[rng.normal(10, 1, n1), rng.normal(10, 1, n2)]
                        row[0] = 500.0
                rows.append(row)
            body = {"expression_matrix": [row.tolist() for row in rows], "sample_groups": ["a"] * n1 + ["b"] * n2,
                    "declared_independent": True, "input_scale": "linear"}
            response = self.client.post(URL, data=json.dumps(body), content_type="application/json")
            self.assertEqual(response.status_code, 200, response.content[:300])
            answer = response.json()
            self.assertEqual(answer["summary"]["test"], "welch_t")
            for gene, row in zip(answer["gene_results"], rows):
                self.assertEqual(gene["test_used"], "welch_t")
                t, p = welch_by_hand(row[:n1], row[n1:])
                self.assertAlmostEqual(gene["raw_p_value"], p, delta=1e-8 * p + 1e-300)
                genes += 1
            kinds[kind] += 1
        self.assertEqual(kinds, {"satisfying": self.REQUESTS // 2, "violating": self.REQUESTS // 2})
        self.assertEqual(genes, 3 * self.REQUESTS)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ThePageAndTheServerTest(TestCase):
    """The tests of the genomics page render answers that were captured from the server
    (frontend/src/pages/__tests__/fixtures/genomicsAnswers.json). They are the server's answers still."""

    SRC = Path(genomics.__file__).resolve().parents[4] / "frontend" / "src"

    def setUp(self):
        self.captured = json.loads((self.SRC / "pages/__tests__/fixtures/genomicsAnswers.json").read_text(encoding="utf-8"))
        self.page = (self.SRC / "pages/GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")

    def test_every_captured_request_gets_the_captured_answer(self):
        cases = [name for name in self.captured if name not in ("about", "csv", "subjects")]
        self.assertEqual(cases, ["tested", "shared_subjects", "counts", "not_declared"])
        for name in cases:
            with self.subTest(case=name):
                case = self.captured[name]
                response = self.client.post(URL, data=json.dumps(case["request"]), content_type="application/json")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), case["answer"])
                self.assertEqual(case["request"]["csv_data"], self.captured["csv"])
        # the four are the four kinds of answer
        tests = {name: self.captured[name]["answer"]["summary"]["test"] for name in cases}
        self.assertEqual(tests, {"tested": "welch_t", "shared_subjects": None, "counts": None, "not_declared": None})
        self.assertEqual(self.captured["shared_subjects"]["request"]["unit_ids"], self.captured["subjects"])

    def test_the_page_declares_the_unit_and_reads_nothing_of_the_old_rule(self):
        for sent in ("declared_independent: true", "unit_ids:", "outcome_type:", "sample_groups:", "group1_name:", "group2_name:"):
            self.assertIn(sent, self.page)
        for name in FIELDS_OF_THE_OLD_RULE + ("genomicsConfidence", "cascade"):
            self.assertNotIn(name, self.page)
        self.assertFalse((self.SRC / "utils/genomicsConfidence.js").exists())
        # the page names the test by the registry's key, and has a name for the key the server sends
        names = (self.SRC / "utils/genomicsTestUsed.js").read_text(encoding="utf-8")
        self.assertIn(f"{genomics.TEST}: \"Welch's t-test\"", names)
        self.assertEqual(router.REGISTRY[genomics.TEST].label, "Welch's t-test")


class TheModuleHasNoRuleOfItsOwnTest(SimpleTestCase):
    SOURCE = Path(genomics.__file__)
    # A test or a check of a distribution that this module must not call: the router decides.
    NOT_CALLED_HERE = {
        "shapiro", "shapiro_wilk", "normaltest", "anderson", "anderson_darling", "kstest", "jarque_bera",
        "levene", "bartlett", "fligner", "mannwhitneyu", "mann_whitney", "rank_tests", "ranksums", "wilcoxon",
        "kruskal", "f_oneway", "skew", "kurtosis",
    }

    def setUp(self):
        self.tree = ast.parse(self.SOURCE.read_text(encoding="utf-8"))

    def test_it_calls_no_test_of_normality_or_variance_and_no_other_test(self):
        used = {node.id for node in ast.walk(self.tree) if isinstance(node, ast.Name)}
        used |= {node.attr for node in ast.walk(self.tree) if isinstance(node, ast.Attribute)}
        imported = {alias.name.split(".")[-1] for node in ast.walk(self.tree)
                    if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        self.assertFalse((used | imported) & self.NOT_CALLED_HERE)

    def test_its_one_test_is_welch_and_the_equal_variance_form_is_not_called(self):
        calls = [node for node in ast.walk(self.tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                 and node.func.value.id == "stats"]
        self.assertEqual([call.func.attr for call in calls], ["ttest_ind"])
        keywords = {keyword.arg: keyword.value for keyword in calls[0].keywords}
        self.assertIsInstance(keywords["equal_var"], ast.Constant)
        self.assertIs(keywords["equal_var"].value, False)

    def test_the_decision_is_asked_of_the_router_once_and_not_per_gene(self):
        calls = [node for node in ast.walk(self.tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == "summarise_feature_checks"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(genomics.TEST, "welch_t")
        self.assertIn(genomics.TEST, router.REGISTRY)
        for gone in ("_test_two_groups", "_test_multi_groups", "_is_significant"):
            self.assertFalse(hasattr(DifferentialExpressionService, gone), gone)
        with self.assertRaises(TypeError):       # the level of the module's own pretests is no argument any more
            DifferentialExpressionService(input_scale="linear", normality_alpha=0.05)
