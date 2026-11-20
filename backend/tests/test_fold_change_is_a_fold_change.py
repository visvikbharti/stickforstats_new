"""
A log2 fold change must actually be a log2 fold change.

The genomics service used to compute ``log2(mean2 / mean1)`` unconditionally. That is the
fold change only when the matrix is on a LINEAR scale. Fed an already-log2-transformed
matrix -- which is what every RNA-seq workflow in this repository feeds it, including
Case Study 4 -- it returned ``log2`` of a ratio of log-scale means: a quantity with no
fold-change interpretation, reported to users, exported to CSV, and plotted as the x-axis
of the volcano plot.

On a log scale the fold change is the DIFFERENCE of the group means, because
log2(A/B) = log2(A) - log2(B). The size of the error is not cosmetic: on the real
GSE271517 matrix the marker gene MKI67 read +0.23 under the ratio form and +0.97 under
the correct difference.

The bug survived because the scale was an unstated assumption. The fix makes it a
required constructor argument with no default, so a caller that has not decided cannot
silently get the wrong convention.
"""

import numpy as np
from django.test import TestCase

from core.services.genomics import differential_expression


class DifferentialExpressionService(differential_expression.DifferentialExpressionService):
    """The service, given one more gene than a test names. The genes of these tests are flat within
    each group, so that their fold change can be read by eye; the service refuses a matrix in which
    no gene can be tested, and a gene that varies makes these matrices ones it answers. The fold
    change of a flat gene is computed all the same: it is not a test."""

    def analyze(self, expression_matrix, gene_names, group_labels, **more):
        matrix = np.asarray(expression_matrix, dtype=float)
        varies = 3.0 + (np.arange(matrix.shape[1]) * 37 % 11) / 4.0
        return super().analyze(expression_matrix=np.vstack([matrix, varies]), gene_names=list(gene_names) + ["a gene that varies"],
                               group_labels=group_labels, **more)


def _two_group_labels(n_per_group=6):
    return ["control"] * n_per_group + ["treatment"] * n_per_group


class FoldChangeOnALogScaleIsADifference(TestCase):
    def test_log2_scale_fold_change_is_the_difference_of_group_means(self):
        # Hand-built so the answer is checkable by eye rather than by re-running the code
        # under test: group 1 is all 2.0, group 2 is all 5.0, on a log2 scale.
        # True log2FC = 5.0 - 2.0 = 3.0  (group 2 is 2^3 = 8x higher on the linear scale).
        # The old ratio form would have given log2(5/2) = 1.3219 -- a plausible-looking
        # number that is not a fold change.
        matrix = np.array([[2.0] * 6 + [5.0] * 6])
        service = DifferentialExpressionService(input_scale="log2")

        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )

        gene = result.gene_results[0]
        self.assertAlmostEqual(gene.log2_fold_change, 3.0, places=10)
        # Guard the specific wrong answer, so reverting the fix fails here loudly.
        self.assertNotAlmostEqual(gene.log2_fold_change, np.log2(5.0 / 2.0), places=3)

    def test_log2_scale_recovers_a_known_fold_change_end_to_end(self):
        # Start on the linear scale with an exact 8-fold difference, apply the same
        # log2(CPM+1)-style transform the genomics pipeline uses, and confirm the service
        # recovers the fold change of the TRANSFORMED values (5.0 - 2.0 = 3.0).
        linear_g1 = np.array([3.0] * 6)       # log2(3+1) = 2.0
        linear_g2 = np.array([31.0] * 6)      # log2(31+1) = 5.0
        matrix = np.log2(np.concatenate([linear_g1, linear_g2]) + 1.0).reshape(1, -1)

        service = DifferentialExpressionService(input_scale="log2")
        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        self.assertAlmostEqual(result.gene_results[0].log2_fold_change, 3.0, places=10)

    def test_log2_scale_fold_change_is_defined_when_a_group_mean_is_zero(self):
        # On a log2 scale a group mean of 0 is ordinary (log2(0+1) = 0 for an unexpressed
        # gene) and the difference is perfectly well defined. The linear-scale guard that
        # returns None for a zero mean must not fire here, or every unexpressed-in-one-arm
        # gene silently loses its fold change and drops off the volcano plot.
        # The second group varies: a gene that is constant in both groups has no test, and so
        # no point on the plot, whatever its fold change.
        matrix = np.array([[0.0] * 6 + [3.5, 4.0, 4.5, 4.0, 3.8, 4.2]])
        service = DifferentialExpressionService(input_scale="log2")

        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        gene = result.gene_results[0]
        self.assertIsNotNone(gene.log2_fold_change)
        self.assertAlmostEqual(gene.log2_fold_change, 4.0, places=10)
        self.assertIn("G1", {p["gene"] for p in result.volcano_data})

    def test_log2_scale_sign_means_higher_in_group_two(self):
        # Direction matters for every "up in metastasis" claim downstream.
        matrix = np.array([
            [7.0] * 6 + [2.0] * 6,   # down in group 2
            [2.0] * 6 + [7.0] * 6,   # up in group 2
        ])
        service = DifferentialExpressionService(input_scale="log2")
        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["DOWN", "UP"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        by_name = {g.gene_name: g for g in result.gene_results}
        self.assertAlmostEqual(by_name["DOWN"].log2_fold_change, -5.0, places=10)
        self.assertAlmostEqual(by_name["UP"].log2_fold_change, +5.0, places=10)


class FoldChangeOnALinearScaleIsStillARatio(TestCase):
    def test_linear_scale_fold_change_is_log2_of_the_ratio_of_means(self):
        # The fix must not change linear-scale behaviour, which is the API's default and
        # what every existing caller uploading counts relies on.
        # log2(40 / 10) = 2.0
        matrix = np.array([[10.0] * 6 + [40.0] * 6])
        service = DifferentialExpressionService(input_scale="linear")

        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        gene = result.gene_results[0]
        self.assertAlmostEqual(gene.log2_fold_change, 2.0, places=10)
        # And it is NOT the difference, which would be 30.
        self.assertNotAlmostEqual(gene.log2_fold_change, 30.0, places=3)

    def test_linear_scale_still_returns_none_for_a_zero_group_mean(self):
        # Preserved from test_undefined_is_not_zero_part2: log2(x/0) does not exist, and
        # clamping at an epsilon invents a fabricated effect whose magnitude comes from the
        # epsilon rather than the data.
        matrix = np.array([[10.0] * 6 + [0.0] * 6])
        service = DifferentialExpressionService(input_scale="linear")

        result = service.analyze(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        self.assertIsNone(result.gene_results[0].log2_fold_change)
        self.assertNotIn("G1", {p["gene"] for p in result.volcano_data})


class TheInputScaleCannotBeLeftUnstated(TestCase):
    def test_constructing_without_an_input_scale_is_a_TypeError(self):
        # No default. A caller that has not decided which scale its matrix is on cannot be
        # given a plausible wrong answer -- this is the whole point of the fix.
        with self.assertRaises(TypeError):
            DifferentialExpressionService()  # noqa: PLE1120 - intentional

    def test_an_unrecognised_input_scale_raises_rather_than_falling_back(self):
        # "log" / "ln" / "log10" are all plausible typos. None of them may quietly behave
        # like one of the two supported scales.
        for bad in ("log", "ln", "log10", "LINEAR", "", None):
            with self.subTest(input_scale=bad):
                with self.assertRaises(ValueError):
                    DifferentialExpressionService(input_scale=bad)

    def test_the_declared_scale_is_echoed_in_the_result(self):
        # A reader of the output must be able to tell which convention produced the numbers.
        matrix = np.array([[2.0] * 6 + [5.0] * 6])
        for scale in ("linear", "log2"):
            with self.subTest(input_scale=scale):
                result = DifferentialExpressionService(input_scale=scale).analyze(
                    expression_matrix=matrix,
                    gene_names=["G1"],
                    group_labels=_two_group_labels(),
                    group1_name="control",
                    group2_name="treatment",
                    declared_independent=True,
                )
                self.assertEqual(result.input_scale, scale)
                self.assertEqual(result.to_dict()["summary"]["input_scale"], scale)

    def test_the_two_scales_disagree_on_the_same_matrix(self):
        # The two conventions are not interchangeable; if this ever passes trivially, the
        # scale parameter has stopped doing anything.
        matrix = np.array([[2.0] * 6 + [5.0] * 6])
        kwargs = dict(
            expression_matrix=matrix,
            gene_names=["G1"],
            group_labels=_two_group_labels(),
            group1_name="control",
            group2_name="treatment",
            declared_independent=True,
        )
        linear = DifferentialExpressionService(input_scale="linear").analyze(**kwargs)
        log2 = DifferentialExpressionService(input_scale="log2").analyze(**kwargs)

        self.assertAlmostEqual(linear.gene_results[0].log2_fold_change, np.log2(2.5), places=10)
        self.assertAlmostEqual(log2.gene_results[0].log2_fold_change, 3.0, places=10)
        self.assertNotAlmostEqual(
            linear.gene_results[0].log2_fold_change,
            log2.gene_results[0].log2_fold_change,
            places=3,
        )


class ThreeGroupsOfSamplesTests(TestCase):
    """Two groups are compared. With three or more groups of samples the two have to be named,
    and the samples of the others take no part.

    Until v1.3.0 a matrix with three or more groups got a one-way ANOVA or a Kruskal-Wallis test
    per gene over all groups, whatever groups the request named; the answer then carried the two
    names, the sizes of two groups and, at first, a fold change and two group means of 0.0.
    """

    def setUp(self):
        rng = np.random.default_rng(5)
        self.matrix = rng.normal(8, 1, (5, 15))
        self.matrix[:2, 10:] += 3.0
        self.labels = ["A"] * 5 + ["B"] * 5 + ["C"] * 5
        self.names = [f"g{i}" for i in range(5)]

    def test_without_the_two_names_the_request_is_refused_and_the_groups_are_listed(self):
        with self.assertRaises(ValueError) as refused:
            differential_expression.DifferentialExpressionService(input_scale="log2").analyze(
                expression_matrix=self.matrix, group_labels=self.labels, gene_names=self.names, declared_independent=True)
        self.assertEqual(str(refused.exception),
                         "The samples carry 3 groups ('A', 'B', 'C'). Two groups are compared: name them as "
                         "group1_name and group2_name.")
        with self.assertRaises(ValueError):       # one name is not enough either
            differential_expression.DifferentialExpressionService(input_scale="log2").analyze(
                expression_matrix=self.matrix, group_labels=self.labels, gene_names=self.names, group1_name="A",
                declared_independent=True)

    def test_the_two_named_groups_are_compared_and_the_third_takes_no_part(self):
        service = differential_expression.DifferentialExpressionService(input_scale="log2")
        result = service.analyze(expression_matrix=self.matrix, group_labels=self.labels, gene_names=self.names,
                                 group1_name="A", group2_name="C", declared_independent=True)
        self.assertEqual((result.n_samples, result.n_group1, result.n_group2, result.n_samples_not_compared), (15, 5, 5, 5))
        self.assertEqual((result.group1_name, result.group2_name), ("A", "C"))
        # the same numbers as a request that holds the samples of A and C only
        only = np.concatenate([self.matrix[:, :5], self.matrix[:, 10:]], axis=1)
        alone = service.analyze(expression_matrix=only, group_labels=["A"] * 5 + ["C"] * 5, gene_names=self.names,
                                declared_independent=True)
        self.assertEqual([g.to_dict() for g in result.gene_results], [g.to_dict() for g in alone.gene_results])
        for i, gene in enumerate(result.gene_results):
            with self.subTest(gene=gene.gene_name):
                self.assertEqual(gene.test_used, "welch_t")
                self.assertAlmostEqual(gene.log2_fold_change, self.matrix[i, 10:].mean() - self.matrix[i, :5].mean(), places=10)
        # changing the samples of the third group changes nothing
        other = self.matrix.copy()
        other[:, 5:10] = 1000.0
        changed = service.analyze(expression_matrix=other, group_labels=self.labels, gene_names=self.names,
                                  group1_name="A", group2_name="C", declared_independent=True)
        self.assertEqual([g.to_dict() for g in changed.gene_results], [g.to_dict() for g in result.gene_results])

    def test_two_groups_need_no_names_and_report_real_means_and_a_real_fold_change(self):
        result = differential_expression.DifferentialExpressionService(input_scale="log2").analyze(
            expression_matrix=self.matrix[:, :10],
            group_labels=["A"] * 5 + ["B"] * 5,
            gene_names=self.names,
            declared_independent=True,
        )
        self.assertEqual((result.group1_name, result.group2_name), ("A", "B"))
        for gene in result.gene_results:
            with self.subTest(gene=gene.gene_name):
                self.assertIsNotNone(gene.log2_fold_change)
                self.assertIsNotNone(gene.mean_group1)
                # Real log2-scale expression means, not zeros.
                self.assertGreater(gene.mean_group1, 1.0)
                self.assertGreater(gene.mean_group2, 1.0)
