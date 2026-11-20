"""
Differential expression between two groups of samples
======================================================

One test for every gene, and one decision for the whole matrix.

    1. Guardian's router decides once, for the matrix (router.summarise_feature_checks). What the
       request declares settles the unit of analysis (which patient, animal or culture each sample
       comes from) and the outcome type. Either Welch's t-test runs for every gene, or no gene is
       tested and the answer says why and names what to request instead.
    2. Welch's t-test for every gene. No gene is moved to another test by a normality or a
       variance test. The normality of each gene is graded by the policy that grades a single
       test, and the grades are counted in the answer, for information.
    3. A gene whose values the platform would refuse for a single test (fewer than two values in
       a group, no variation in either group, values beyond double precision) is not tested, and
       says why. The router lists such genes for the matrix, and the answer counts them by the
       reason. Such a gene gets no p-value, is not called significant or not significant, and is
       not part of the correction. A matrix in which no gene can be tested is refused.
    4. Benjamini-Hochberg over the genes that were computed.
    5. The fold change, on the scale the caller declared.

Until v1.3.0 this module had a rule of its own: it chose a test for each gene (Student's t,
Welch's t or Mann-Whitney U; one-way ANOVA or Kruskal-Wallis for three or more groups) from that
gene's Shapiro-Wilk and Levene tests at p < 0.05, and took no information about which samples
came from the same subject.
"""

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Dict, Hashable, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats

from core.guardian import router
from core.guardian.guardian_core import GuardianInputError

logger = logging.getLogger(__name__)

# The one test of this module: its name in Guardian's registry.
TEST = "welch_t"

# The router's three lists of genes that are not to be tested. A gene on one of them is refused by
# the gate of a single test, in the gate's own sentence; these words are for a gene that is listed
# and passes that gate all the same, which the tests of the router say does not happen.
NOT_TESTED = {
    "too_few_values": "fewer than two usable values in a group",
    "beyond_double_precision": "the values are too large or too small in magnitude for double-precision arithmetic",
    "no_variation": "no group varies",
}

# Said with an answer in which nothing was tested because the unit of analysis was not declared.
HOW_TO_DECLARE = (
    'Send "unit_ids": one identifier for every sample, in the order of the columns, naming the '
    "patient, animal or culture the sample comes from. If every sample comes from a different "
    'one, send "declared_independent": true instead.'
)


@dataclass
class GeneResult:
    """Result for a single gene.

    A gene that could not be computed has ``test_failed`` True and the reason in
    ``test_failure_reason``; its p-values are NaN here and null in the answer, and its
    significance is neither true nor false. It used to be reported with p = 1.0 and
    "not significant", which marked genes as unchanged that had never been tested.
    """
    gene_name: str
    test_used: str  # the registry's name of the test: "welch_t" for every gene
    statistic: float
    raw_p_value: float
    # NaN until the correction has run, and for a gene that has no p-value. A default of 1.0 was
    # a result nobody had computed.
    adjusted_p_value: float = float("nan")
    # log2(group2 / group1) on a linear input scale, or group2 - group1 on a log2 one --
    # see DifferentialExpressionService._compute_log2_fold_change. None only on a linear
    # scale when a group mean is <= 0: log2(0/x) and log2(x/0) do not exist. On a log2
    # scale it is a difference, so it is always defined.
    log2_fold_change: Optional[float] = None
    # None, not 0.0: a missing quantity must read as missing, not as zero.
    mean_group1: Optional[float] = None
    mean_group2: Optional[float] = None
    # The values of this gene that the test used: the samples of each group less its missing values.
    n_group1: int = 0
    n_group2: int = 0
    test_failed: bool = False
    test_failure_reason: str = ""
    # The alpha this gene was judged at. It used to be hard-coded to 0.05 inside to_dict()
    # while the summary counts and the volcano flags used the caller's alpha -- so a request
    # with alpha = 0.01 got a response containing TWO different alphas, and the per-gene table
    # (the one a user actually reads) used the wrong one.
    alpha: float = 0.05
    # The fold-change cutoff, if the caller set one. It was parsed, echoed back in
    # "thresholds", drawn on the volcano plot as a pair of vertical lines -- and never used to
    # decide anything. Significance was adjusted-p only, so points outside the lines the user
    # drew were still coloured "significant".
    log2fc_threshold: Optional[float] = None

    @property
    def computed(self) -> bool:
        """True when the test returned a p-value for this gene."""
        return not self.test_failed and math.isfinite(self.raw_p_value)

    def significance(self) -> Optional[bool]:
        """The one definition of significance: the per-gene table, the summary count and the
        volcano plot all read it here. None for a gene that was not computed: a test that did
        not run found neither a difference nor the absence of one."""
        if not self.computed or not math.isfinite(self.adjusted_p_value):
            return None
        if self.adjusted_p_value >= self.alpha:
            return False
        if self.log2fc_threshold is not None:
            # A gene with no defined fold change cannot clear a fold-change threshold.
            return self.log2_fold_change is not None and abs(self.log2_fold_change) >= self.log2fc_threshold
        return True

    def to_dict(self) -> Dict[str, Any]:
        # JSON has no NaN: a p-value or a statistic that does not exist is written as null.
        def written(value, digits=None):
            if value is None or not math.isfinite(value):
                return None
            return float(value) if digits is None else round(float(value), digits)

        computed = self.computed
        return {
            "gene_name": self.gene_name,
            "test_used": self.test_used,
            "statistic": written(self.statistic, 6) if computed else None,
            "raw_p_value": written(self.raw_p_value) if computed else None,
            "adjusted_p_value": written(self.adjusted_p_value) if computed else None,
            "log2_fold_change": written(self.log2_fold_change, 4),
            "mean_group1": written(self.mean_group1, 4),
            "mean_group2": written(self.mean_group2, 4),
            "n_group1": self.n_group1,
            "n_group2": self.n_group2,
            "test_failed": not computed,
            "test_failure_reason": self.test_failure_reason,
            "significant": self.significance(),
        }


@dataclass
class DifferentialExpressionResult:
    """Complete result of a differential expression analysis.

    When Guardian's decision for the matrix is that nothing is tested, ``test`` is None, the
    counts and the two lists are None, and ``guardian_summary`` holds the reason.
    """
    n_genes: int
    n_samples: int
    n_group1: int
    n_group2: int
    group1_name: str
    group2_name: str
    # Samples that carry the label of neither compared group. They take no part in anything.
    n_samples_not_compared: int = 0
    # The one test of every gene (the registry's name), or None when no gene was tested.
    test: Optional[str] = None
    n_tested: Optional[int] = None         # genes with a p-value: what the correction is over
    n_not_computed: Optional[int] = None   # genes without one, each with its reason
    # Of those, the genes the router listed as not to be tested, counted by the reason.
    not_tested: Optional[Dict[str, int]] = None
    n_significant: Optional[int] = None
    fdr_method: str = "benjamini_hochberg"
    alpha: float = 0.05
    # The scale the caller declared the input matrix was on. Echoed back because it decides
    # how every log2_fold_change in this result was computed (ratio of means on a linear
    # scale, difference of means on a log2 one), and a reader of the output otherwise has no
    # way to tell which convention produced the numbers they are looking at.
    input_scale: str = "linear"
    log2fc_threshold: Optional[float] = None
    gene_results: Optional[List[GeneResult]] = None
    volcano_data: Optional[List[Dict]] = None
    # The router's answer for the matrix, as the router returns it.
    guardian_summary: Dict[str, Any] = field(default_factory=dict)
    # What the router says about an outcome type nobody declared, once for the matrix; None when
    # the type was declared.
    outcome_type_note: Optional[str] = None
    # How to declare the unit of analysis, when nothing was tested because it was not declared.
    how_to_declare: Optional[str] = None

    @property
    def tested(self) -> bool:
        return self.test is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": {
                "n_genes": self.n_genes,
                "n_samples": self.n_samples,
                "n_group1": self.n_group1,
                "n_group2": self.n_group2,
                "n_samples_not_compared": self.n_samples_not_compared,
                "group1_name": self.group1_name,
                "group2_name": self.group2_name,
                "test": self.test,
                "n_tested": self.n_tested,
                "n_not_computed": self.n_not_computed,
                "not_tested": self.not_tested,
                "n_significant": self.n_significant,
                "fdr_method": self.fdr_method,
                "alpha": self.alpha,
                "log2fc_threshold": self.log2fc_threshold,
                "input_scale": self.input_scale,
            },
            "gene_results": None if self.gene_results is None else [g.to_dict() for g in self.gene_results],
            "volcano_data": self.volcano_data,
            "guardian_summary": self.guardian_summary,
            "outcome_type_note": self.outcome_type_note,
            "how_to_declare": self.how_to_declare,
        }


class DifferentialExpressionService:
    """Welch's t-test for every gene of a matrix, or for none.

    Guardian's router decides once for the whole matrix, from what the request declares about
    the samples (see the module's description). The test is the same for every gene: no
    normality or variance test moves a gene to another one.
    """

    #: The scales this service knows how to compute a fold change on.
    VALID_INPUT_SCALES = ("linear", "log2")

    # The unit of analysis must be declared: identifiers of the subjects, or the statement that
    # every sample comes from a different one. Without either, no gene is tested.
    policy = router.DEFAULT_POLICY

    def __init__(
        self,
        input_scale: str,
        alpha: float = 0.05,
        log2fc_threshold: Optional[float] = None,
    ):
        """
        Args:
            input_scale: REQUIRED. The scale ``expression_matrix`` is already on --
                ``"linear"`` (counts, CPM, TPM, intensities) or ``"log2"`` (values that
                have already been log2-transformed, e.g. log2(CPM+1)).

                This has no default on purpose. It used to be an unstated assumption --
                the service always computed log2(mean2/mean1), which is only a fold
                change on a linear scale. Fed log2(CPM+1) it silently returned log2 of a
                ratio of log-scale means: a number with no fold-change interpretation,
                reported to users and plotted on the volcano plot as though it were one.
                A caller that has not decided which scale its matrix is on cannot get a
                correct fold change, so it is made to decide here rather than be given a
                plausible wrong answer.
            alpha: the level of the Benjamini-Hochberg correction, and the level at which
                Guardian grades the normality of each gene (as for a single test).
            log2fc_threshold: None for no fold-change filter. When set, a gene must clear
                BOTH the adjusted p-value and the fold-change cutoff to be called significant.
        """
        if input_scale not in self.VALID_INPUT_SCALES:
            raise ValueError(
                f"input_scale must be one of {self.VALID_INPUT_SCALES}, got {input_scale!r}. "
                "Pass 'linear' for counts/CPM/TPM or 'log2' for an already-log2-transformed "
                "matrix -- the fold change is computed differently on each and there is no "
                "safe default."
            )
        self.input_scale = input_scale
        self.alpha = alpha
        self.log2fc_threshold = log2fc_threshold

    def _compute_log2_fold_change(self, mean1: float, mean2: float) -> Optional[float]:
        """The log2 fold change of group 2 relative to group 1, on the declared input scale.

        One rule, one place: every fold change this service reports comes from here.

        On a **linear** scale the fold change is the RATIO of the group means, so
        log2FC = log2(mean2 / mean1). It is undefined when either mean is <= 0: the ratio
        is 0/x or x/0. This used to clamp both means at 1e-10, which does not make the
        quantity defined -- it invents one. The magnitude then comes from the EPSILON
        rather than the data: with mean1 = 1 and mean2 = 0 the clamp yields a log2 fold
        change of -33.2, an enormous, entirely fabricated effect, which then sits at the
        far edge of the volcano plot looking like the most compelling gene in the
        experiment. Change the epsilon to 1e-20 and the "effect" doubles.

        On a **log2** scale the values are already logarithms, so the fold change is the
        DIFFERENCE of the group means: log2FC = mean2 - mean1. It is always defined --
        there is no division, so zero and negative group means are fine.
        """
        if self.input_scale == "log2":
            return float(mean2 - mean1)
        if mean1 > 0 and mean2 > 0:
            return float(np.log2(mean2 / mean1))
        return None

    @staticmethod
    def _groups_to_compare(labels: Sequence[Any], group1_name: Optional[str], group2_name: Optional[str]):
        """The two groups of samples, each with its label and the positions of its samples.

        A group that is named must be one of the labels. This used to fall back on the first two
        labels in alphabetical order, under the names of the request: samples labelled "treated"
        and "untreated" were then compared as "control" (the treated ones) against "treatment",
        and every fold change had the opposite sign of the one the names promised.
        """
        try:
            present = sorted(set(labels), key=str)
        except TypeError:       # a label that is a list or an object: it names no group
            raise ValueError("every group label must be a text or a number") from None
        listed = ", ".join(repr(label) for label in present)
        if len(present) < 2:
            raise ValueError("At least 2 groups required for differential expression")
        for which, name in (("group1_name", group1_name), ("group2_name", group2_name)):
            if name is not None and name not in present:
                raise ValueError(f"{which} {name!r} is not one of the groups of the samples: {listed}")
        if group1_name is not None and group1_name == group2_name:
            raise ValueError(f"group1_name and group2_name are both {group1_name!r}; two different groups are compared")
        if group1_name is None or group2_name is None:
            if len(present) > 2:
                raise ValueError(
                    f"The samples carry {len(present)} groups ({listed}). Two groups are compared: "
                    "name them as group1_name and group2_name."
                )
            # Two groups and at most one name: the other name follows. With no name, the order of
            # the labels decides which is group 1, and the answer says which it was.
            if group1_name is None and group2_name is None:
                group1_name, group2_name = present
            elif group1_name is None:
                group1_name = next(label for label in present if label != group2_name)
            else:
                group2_name = next(label for label in present if label != group1_name)
        first = [i for i, label in enumerate(labels) if label == group1_name]
        second = [i for i, label in enumerate(labels) if label == group2_name]
        return (group1_name, first), (group2_name, second)

    def _check_the_declarations(self, n_samples: int, first: List[int], second: List[int],
                                unit_ids: Optional[Sequence[Hashable]], declared_independent: bool,
                                outcome_type: Optional[str]) -> None:
        """What a request declares is read by the gate that reads every other request of the
        platform (router.make_context): the outcome types it knows, a level between 0 and 1, an
        identifier for every sample. The gate is asked about the declarations only, so it gets
        placeholders of the two groups' sizes in place of the values of a gene."""
        if not isinstance(declared_independent, bool):
            raise GuardianInputError("declared_independent must be true or false")
        by_group = None
        if unit_ids is not None:
            if isinstance(unit_ids, (str, bytes, bytearray, Mapping)) or not hasattr(unit_ids, "__len__"):
                raise GuardianInputError("unit_ids must be a list with one identifier for every sample")
            if len(unit_ids) != n_samples:
                raise GuardianInputError(
                    f"unit_ids gives {len(unit_ids)} identifier(s) for {n_samples} samples; it must give "
                    "one for every sample, in the order of the columns"
                )
            try:
                hash(tuple(unit_ids))
            except TypeError:
                raise GuardianInputError("every identifier in unit_ids must be a text or a number") from None
            by_group = [[unit_ids[i] for i in first], [unit_ids[i] for i in second]]
        router.make_context(
            [np.arange(float(len(first))), np.arange(float(len(second)))],
            alpha=self.alpha, unit_ids=by_group, declared_independent=declared_independent,
            outcome_type=outcome_type, policy=self.policy,
        )

    def analyze(
        self,
        expression_matrix: np.ndarray,
        gene_names: List[str],
        group_labels: List[str],
        group1_name: Optional[str] = None,
        group2_name: Optional[str] = None,
        *,
        unit_ids: Optional[Sequence[Hashable]] = None,
        declared_independent: bool = False,
        outcome_type: Optional[str] = None,
    ) -> DifferentialExpressionResult:
        """
        Compare two groups of samples, gene by gene.

        Args:
            expression_matrix: numpy array of shape (n_genes, n_samples)
            gene_names: list of gene names (length = n_genes)
            group_labels: list of group labels per sample (length = n_samples)
            group1_name: label of the reference group
            group2_name: label of the comparison group. The two may be left out when the samples
                carry exactly two labels; samples that carry another label take no part.
            unit_ids: one identifier per sample (length = n_samples) of the subject the sample
                comes from: the patient, the animal, the culture.
            declared_independent: the statement that every sample comes from a different subject.
            outcome_type: what the values are: "continuous", "ordinal", "count" or "binary".

        Returns:
            DifferentialExpressionResult. When Guardian's decision is that nothing is tested
            (the unit of analysis is not declared, samples share subjects, the outcome was
            declared a count), it holds the decision and no result for any gene.

        Raises:
            ValueError: the matrix, the names or the labels cannot be read.
            GuardianInputError: a declaration cannot be read.
        """
        # The gate of the router says what a number is, in its own sentences: a number written as
        # text, True and False, a date and a complex number are none.
        matrix = router._as_numbers(expression_matrix)
        if matrix.ndim != 2 or 0 in matrix.shape:
            raise ValueError("the expression matrix must have one row for every gene and one column for every sample")
        n_genes, n_samples = matrix.shape
        gene_names = list(gene_names)
        if len(gene_names) != n_genes:
            raise ValueError(f"gene_names gives {len(gene_names)} name(s) for {n_genes} genes")
        labels = list(group_labels)
        if len(labels) != n_samples:
            raise ValueError(f"the samples have {len(labels)} group label(s) for {n_samples} samples")

        (group1_name, g1_idx), (group2_name, g2_idx) = self._groups_to_compare(labels, group1_name, group2_name)
        self._check_the_declarations(n_samples, g1_idx, g2_idx, unit_ids, declared_independent, outcome_type)

        # One decision for the matrix. It is taken from what was declared, never from the values.
        guardian = router.summarise_feature_checks(
            matrix, g1_idx, g2_idx, alpha=self.alpha, unit_ids=unit_ids,
            declared_independent=declared_independent, outcome_type=outcome_type, policy=self.policy,
        )
        result = DifferentialExpressionResult(
            n_genes=n_genes,
            n_samples=n_samples,
            n_group1=len(g1_idx),
            n_group2=len(g2_idx),
            group1_name=group1_name,
            group2_name=group2_name,
            n_samples_not_compared=n_samples - len(g1_idx) - len(g2_idx),
            alpha=self.alpha,
            log2fc_threshold=self.log2fc_threshold,
            input_scale=self.input_scale,
            guardian_summary=guardian,
        )
        result.outcome_type_note = guardian["outcome_type_note"]

        procedure = guardian["procedure_for_all_features"]
        if procedure is None:
            # Nothing is tested, and nothing is computed from the values of a gene.
            if guardian["independence"] == "not_evaluable":
                result.how_to_declare = HOW_TO_DECLARE
            return result
        if procedure != TEST:
            raise RuntimeError(f"the router named {procedure!r} for the matrix; this module runs {TEST!r} only")

        # A gene the router lists as not to be tested is not tested.
        listed = {row: reason for reason, rows in guardian["not_tested"].items() for row in rows}
        gene_results = [self._compare(gene_names[i], matrix[i, g1_idx], matrix[i, g2_idx], listed.get(i)) for i in range(n_genes)]

        # Benjamini-Hochberg over the genes that have a p-value.
        adjusted = self._benjamini_hochberg(np.array([g.raw_p_value for g in gene_results]))
        for gene, value in zip(gene_results, adjusted):
            gene.adjusted_p_value = float(value)
            gene.alpha = self.alpha
            gene.log2fc_threshold = self.log2fc_threshold

        volcano_data = []
        for g in gene_results:
            # A point needs both coordinates. A gene with no fold change has no x (it is not
            # plotted at the -33.2 an epsilon used to give it), and a gene that was not computed
            # has no y (it is not plotted at p = 1, as a gene that was tested and unchanged).
            if g.log2_fold_change is None or not g.computed:
                continue
            volcano_data.append({
                "gene": g.gene_name,
                "log2fc": round(g.log2_fold_change, 4),
                "neg_log10_padj": round(float(-np.log10(max(g.adjusted_p_value, 1e-300))), 4),
                "significant": g.significance(),
            })

        result.test = TEST
        result.gene_results = gene_results
        result.volcano_data = volcano_data
        result.n_tested = sum(1 for g in gene_results if g.computed)
        result.n_not_computed = n_genes - result.n_tested
        result.not_tested = {reason: len(rows) for reason, rows in guardian["not_tested"].items()}
        result.n_significant = sum(1 for g in gene_results if g.significance() is True)
        return result

    def _compare(self, gene_name: str, group1: np.ndarray, group2: np.ndarray, not_tested: Optional[str] = None) -> GeneResult:
        """Welch's t-test for one gene.

        The values pass the gate that the values of a single test pass (router.make_context): a
        missing value is removed from its group, and a gene the gate refuses (fewer than two
        values in a group, no variation in either group, values beyond double precision) is not
        tested and carries the gate's reason. `not_tested` is the list the router put the gene
        on, if it put it on one: such a gene is not tested.
        """
        finite = [values[np.isfinite(values)] for values in (group1, group2)]
        means = [float(np.mean(values)) if values.size else None for values in finite]
        gene = GeneResult(
            gene_name=gene_name, test_used=TEST, statistic=float("nan"), raw_p_value=float("nan"),
            mean_group1=means[0], mean_group2=means[1], n_group1=int(finite[0].size), n_group2=int(finite[1].size),
        )
        if means[0] is not None and means[1] is not None:
            gene.log2_fold_change = self._compute_log2_fold_change(means[0], means[1])
        try:
            context = router.make_context([group1, group2], alpha=self.alpha, policy=self.policy)
        except GuardianInputError as refused:
            gene.test_failed, gene.test_failure_reason = True, str(refused)
            return gene
        if not_tested is not None:
            gene.test_failed, gene.test_failure_reason = True, NOT_TESTED[not_tested]
            return gene
        statistic, p_value = stats.ttest_ind(context.groups[0], context.groups[1], equal_var=False)
        if not (math.isfinite(statistic) and math.isfinite(p_value)):
            gene.test_failed = True
            gene.test_failure_reason = "Welch's t-test has no finite p-value on these values"
            return gene
        gene.statistic, gene.raw_p_value = float(statistic), float(p_value)
        return gene

    @staticmethod
    def _benjamini_hochberg(p_values: np.ndarray) -> np.ndarray:
        """Benjamini-Hochberg adjusted p-values. A gene without a p-value (NaN) is not part of
        the correction and gets no adjusted p-value: NaN, where it used to get 1.0."""
        n = len(p_values)
        adjusted = np.full(n, np.nan)
        if n == 0:
            return adjusted

        valid = ~np.isnan(p_values)
        if valid.sum() == 0:
            return adjusted

        # Sort valid p-values
        valid_p = p_values[valid]
        sorted_idx = np.argsort(valid_p)
        sorted_p = valid_p[sorted_idx]

        # BH adjustment
        ranks = np.arange(1, len(sorted_p) + 1)
        adjusted_sorted = sorted_p * len(sorted_p) / ranks

        # Enforce monotonicity (step-up)
        for i in range(len(adjusted_sorted) - 2, -1, -1):
            adjusted_sorted[i] = min(adjusted_sorted[i], adjusted_sorted[i + 1])

        # Clip to [0, 1]
        adjusted_sorted = np.clip(adjusted_sorted, 0, 1)

        # Map back to original indices
        result = np.ones(len(valid_p))
        result[sorted_idx] = adjusted_sorted
        adjusted[valid] = result

        return adjusted

    @staticmethod
    def parse_expression_matrix(csv_content: str) -> Tuple[np.ndarray, List[str], List[str]]:
        """
        Parse a CSV expression matrix.

        Expected format:
            gene,sample1,sample2,...
            GENE_001,123.4,456.7,...

        Returns:
            (expression_matrix, gene_names, sample_names)
        """
        lines = csv_content.strip().split("\n")
        header = lines[0].split(",")
        sample_names = header[1:]

        gene_names = []
        rows = []
        for line in lines[1:]:
            parts = line.split(",")
            gene_names.append(parts[0])
            rows.append([float(x) for x in parts[1:]])

        expression_matrix = np.array(rows)
        return expression_matrix, gene_names, sample_names
