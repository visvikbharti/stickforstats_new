"""
A gene that could not be tested says so. It is never reported as "not significant".

The history of this file is the history of one mistake made three ways. A test that raised
was once replaced by (statistic, p) = (0.0, 1.0): thousands of genes of a real matrix could
read "not significant" without having been tested. A normality or variance check that raised
was once counted as passed. And a gene whose t-test returned no p-value (no variation in
either group) was reported with ``test_failed`` false, an empty reason, "significant: false"
and a point on the volcano plot at p = 1.

The contract now, for the one test this module runs (Welch's t-test for every gene):

  * The values of a gene pass the gate that the values of a single test pass. What the gate
    refuses for one test (fewer than two values in a group, no variation in either group, a
    value that is not finite) is not computed for that gene, and the gene carries the gate's
    reason.
  * A gene that was not computed has no p-value, no adjusted p-value, no point on the volcano
    plot, and its significance is neither true nor false.
  * It takes no part in the Benjamini-Hochberg correction of the other genes.
"""

from __future__ import annotations

import json
import math

import numpy as np
from django.test import SimpleTestCase
from scipy import stats

from core.guardian import router
from core.guardian.guardian_core import GuardianInputError
from core.services.genomics.differential_expression import (
    DifferentialExpressionService,
    GeneResult,
)


def gate_reason(first, second):
    """What the gate says about these two groups when they are sent as a single test."""
    try:
        router.make_context([first, second], declared_independent=True)
    except GuardianInputError as refused:
        return str(refused)
    return None


class AGeneTheGateRefusesIsNotComputed(SimpleTestCase):
    def setUp(self):
        self.svc = DifferentialExpressionService(input_scale="linear")

    def test_no_variation_in_either_group(self):
        for first, second in ((np.zeros(20), np.zeros(20)), (np.ones(15), np.ones(15) * 2.0)):
            with self.subTest(first=first[0], second=second[0]):
                gene = self.svc._compare("g", first, second)
                self.assertTrue(gene.test_failed)
                self.assertFalse(gene.computed)
                self.assertTrue(math.isnan(gene.raw_p_value) and math.isnan(gene.statistic))
                self.assertEqual(gene.test_failure_reason, "every group is constant; there is no within-group variation to test")
                self.assertEqual(gene.test_failure_reason, gate_reason(first, second))
                self.assertIsNone(gene.significance())
                # what describes the values is still reported
                self.assertEqual((gene.mean_group1, gene.mean_group2), (float(first[0]), float(second[0])))
                self.assertEqual((gene.n_group1, gene.n_group2), (first.size, second.size))

    def test_fewer_than_two_values_in_a_group_once_its_missing_values_are_gone(self):
        first = np.array([4.0, np.nan, np.nan, np.nan])
        second = np.array([5.0, 6.0, 7.5, 6.1])
        gene = self.svc._compare("g", first, second)
        self.assertTrue(gene.test_failed)
        self.assertEqual(gene.test_failure_reason, "group 1 has 1 usable observation(s); at least 2 are required")
        self.assertEqual(gene.test_failure_reason, gate_reason(first, second))
        self.assertEqual((gene.n_group1, gene.n_group2), (1, 4))
        self.assertEqual(gene.mean_group1, 4.0)
        # no value at all in a group: no mean, and so no fold change
        gene = self.svc._compare("g", np.full(4, np.nan), second)
        self.assertTrue(gene.test_failed)
        self.assertIsNone(gene.mean_group1)
        self.assertIsNone(gene.log2_fold_change)
        self.assertEqual(gene.n_group1, 0)

    def test_a_value_that_is_not_finite(self):
        first = np.array([4.0, 5.0, np.inf, 4.5])
        second = np.array([5.0, 6.0, 7.5, 6.1])
        gene = self.svc._compare("g", first, second)
        self.assertTrue(gene.test_failed)
        self.assertEqual(gene.test_failure_reason, "infinite values in the data; no assumption can be assessed")
        self.assertEqual(gene.test_failure_reason, gate_reason(first, second))

    def test_the_serialised_gene_has_null_where_nothing_was_computed(self):
        gene = self.svc._compare("g", np.zeros(6), np.zeros(6))
        gene.adjusted_p_value = float("nan")
        written = gene.to_dict()
        self.assertIsNone(written["raw_p_value"])
        self.assertIsNone(written["adjusted_p_value"])
        self.assertIsNone(written["statistic"])
        self.assertIsNone(written["significant"])        # not False: it was not tested
        self.assertTrue(written["test_failed"])
        self.assertEqual(written["test_failure_reason"], "every group is constant; there is no within-group variation to test")
        json.dumps(written, allow_nan=False)             # strict JSON: no NaN is left in it

    def test_a_result_built_without_a_p_value_is_not_a_result_either(self):
        # whatever built the object: NaN in, null out, and no significance
        gene = GeneResult(gene_name="g1", test_used="welch_t", statistic=float("nan"), raw_p_value=float("nan"))
        written = gene.to_dict()
        self.assertTrue(written["test_failed"])
        self.assertIsNone(written["raw_p_value"])
        self.assertIsNone(written["adjusted_p_value"])
        self.assertIsNone(written["significant"])
        # and an adjusted p-value that was never set is not 1.0
        self.assertTrue(math.isnan(gene.adjusted_p_value))


class AGeneTheGateLetsThroughIsComputed(SimpleTestCase):
    def setUp(self):
        self.svc = DifferentialExpressionService(input_scale="linear")

    def test_ordinary_values(self):
        rng = np.random.default_rng(0)
        a, b = rng.normal(0, 1, size=30), rng.normal(0.5, 1, size=30)
        gene = self.svc._compare("g", a, b)
        self.assertFalse(gene.test_failed)
        self.assertEqual(gene.test_failure_reason, "")
        expected = stats.ttest_ind(a, b, equal_var=False)
        self.assertEqual((gene.statistic, gene.raw_p_value), (float(expected.statistic), float(expected.pvalue)))
        self.assertIsInstance(gene.to_dict()["raw_p_value"], float)

    def test_one_group_without_variation_is_a_defined_test(self):
        # Welch's statistic needs variation in one group only. This is the gene of an RNA-seq
        # matrix that is not expressed in one condition.
        first, second = np.zeros(3), np.array([4.1, 5.3, 6.0])
        self.assertIsNone(gate_reason(first, second))
        gene = self.svc._compare("g", first, second)
        self.assertFalse(gene.test_failed)
        # by hand: t = (0 - mean) / sqrt(s^2 / n), with n - 1 degrees of freedom
        t = (0.0 - second.mean()) / math.sqrt(second.var(ddof=1) / 3)
        self.assertAlmostEqual(gene.statistic, t, places=10)
        self.assertAlmostEqual(gene.raw_p_value, 2 * stats.t.sf(abs(t), 2), places=12)

    def test_a_missing_value_is_removed_from_its_group_and_the_gene_says_how_many_values_it_used(self):
        first = np.array([4.0, 5.0, np.nan, 4.5, 5.5])
        second = np.array([5.0, 6.0, 7.5, 6.1, 5.9])
        gene = self.svc._compare("g", first, second)
        self.assertFalse(gene.test_failed)
        self.assertEqual((gene.n_group1, gene.n_group2), (4, 5))
        expected = stats.ttest_ind(first[np.isfinite(first)], second, equal_var=False)
        self.assertEqual(gene.raw_p_value, float(expected.pvalue))
        self.assertAlmostEqual(gene.mean_group1, 4.75, places=12)


class AGeneThatWasNotComputedInTheWholeAnalysis(SimpleTestCase):
    def setUp(self):
        rng = np.random.default_rng(31)
        self.matrix = np.abs(rng.normal(5, 1, (8, 12))) + 1.0
        self.matrix[:3, 6:] += 4.0                 # three genes that differ
        self.matrix[5, :] = 5.0                    # one gene with the same value in every sample
        self.names = [f"G{i}" for i in range(8)]
        self.labels = ["control"] * 6 + ["treatment"] * 6

    def _result(self, matrix=None):
        return DifferentialExpressionService(input_scale="linear", alpha=0.05).analyze(
            self.matrix if matrix is None else matrix, self.names, self.labels, declared_independent=True)

    def test_it_is_counted_and_is_in_neither_the_plot_nor_the_significant_genes(self):
        result = self._result()
        flat = result.gene_results[5]
        self.assertTrue(flat.test_failed)
        # no stand-in on the object either: whoever reads the attribute reads "no value", not 1.0
        self.assertTrue(math.isnan(flat.adjusted_p_value))
        self.assertEqual((result.n_tested, result.n_not_computed), (7, 1))
        self.assertEqual(flat.log2_fold_change, 0.0)                       # the fold change exists: the means are equal
        self.assertNotIn("G5", {point["gene"] for point in result.volcano_data})   # the point does not: it has no p-value
        self.assertEqual(len(result.volcano_data), 7)
        self.assertEqual(result.n_significant, sum(1 for g in result.gene_results if g.significance() is True))
        written = result.to_dict()
        self.assertEqual(written["summary"]["n_not_computed"], 1)
        self.assertEqual([g["significant"] for g in written["gene_results"]].count(None), 1)
        json.dumps(written, allow_nan=False)

    def test_it_takes_no_part_in_the_correction_of_the_other_genes(self):
        # the seven other genes, analysed without it, get the same adjusted p-values
        with_it = {g.gene_name: g.adjusted_p_value for g in self._result().gene_results if g.computed}
        keep = [i for i in range(8) if i != 5]
        without = DifferentialExpressionService(input_scale="linear", alpha=0.05).analyze(
            self.matrix[keep], [self.names[i] for i in keep], self.labels, declared_independent=True)
        self.assertEqual(with_it, {g.gene_name: g.adjusted_p_value for g in without.gene_results})
        self.assertEqual(len(with_it), 7)

    def test_a_matrix_in_which_no_gene_can_be_tested_is_refused(self):
        with self.assertRaisesRegex(GuardianInputError, "no feature of the matrix can be tested"):
            self._result(np.full((8, 12), 3.0))

    def test_a_gene_on_the_router_s_list_is_not_tested_whatever_a_single_test_would_say(self):
        # The list of the router decides which genes are tested. The gate of a single test refuses the same genes
        # today; here a gene that it accepts is put on the list, and the service must leave it untested.
        from unittest import mock

        from core.services.genomics import differential_expression

        self.assertIsNone(gate_reason(self.matrix[0, :6], self.matrix[0, 6:]))
        summarise = router.summarise_feature_checks

        def with_the_first_gene_listed(*args, **kwargs):
            summary = summarise(*args, **kwargs)
            listed = dict(summary["not_tested"])
            listed["beyond_double_precision"] = [0]
            return dict(summary, not_tested=listed)

        untouched = self._result()
        with mock.patch.object(router, "summarise_feature_checks", side_effect=with_the_first_gene_listed):
            result = self._result()
        self.assertTrue(untouched.gene_results[0].computed)
        gene = result.gene_results[0]
        self.assertFalse(gene.computed)
        self.assertEqual((gene.test_failed, gene.test_failure_reason),
                         (True, differential_expression.NOT_TESTED["beyond_double_precision"]))
        self.assertIsNone(gene.to_dict()["raw_p_value"])
        self.assertEqual(gene.to_dict()["log2_fold_change"], untouched.gene_results[0].to_dict()["log2_fold_change"])
        self.assertEqual(result.not_tested, {"too_few_values": 0, "beyond_double_precision": 1, "no_variation": 1})
        self.assertEqual((result.n_tested, untouched.n_tested), (6, 7))

    def test_a_matrix_in_which_one_gene_can_be_tested(self):
        matrix = np.full((8, 12), 3.0)
        matrix[2] = self.matrix[0]
        result = self._result(matrix)
        self.assertEqual((result.test, result.n_tested, result.n_not_computed), ("welch_t", 1, 7))
        self.assertEqual(result.not_tested, {"too_few_values": 0, "beyond_double_precision": 0, "no_variation": 7})
        self.assertEqual(result.guardian_summary["not_tested"]["no_variation"], [0, 1, 3, 4, 5, 6, 7])
        self.assertEqual([g.gene_name for g in result.gene_results if g.computed], ["G2"])
        self.assertTrue(all(g.to_dict()["adjusted_p_value"] is None for g in result.gene_results if not g.computed))
        self.assertTrue(all("no within-group variation" in g.test_failure_reason for g in result.gene_results if not g.computed))
        self.assertLessEqual(len(result.volcano_data), 1)
        json.dumps(result.to_dict(), allow_nan=False)
