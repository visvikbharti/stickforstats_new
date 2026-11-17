"""
Runs the statistical test that was requested, if the router lets it run
=======================================================================
`AutonomousCascadeEngine.execute_with_cascade()` asks the router (core/guardian/router.py) whether
the requested procedure runs on these data and this declared design, runs it, and returns the
result together with the decision.

The names are historical. Until v1.3.0 this engine cascaded: when Guardian found a critical
violation it moved to another test, checked that one, moved on again, and when no alternative was
left it ran the current test anyway. A test that raised was turned into an empty result. None of
that remains. The test that runs is the test that was requested; a request that does not fit the
declared design is stopped, and the decision names the test that fits.
"""

import functools
import math
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from typing import Any, Dict, List, Optional, Sequence, Tuple
from dataclasses import dataclass, field
import logging

from ..guardian.guardian_core import (
    GuardianCore,
    GuardianInputError,
    UnknownTestTypeError,
)
from ..guardian import procedures, router
from ..guardian.outcomes import Status
from ..guardian.router import GuardianExecutionError

logger = logging.getLogger(__name__)


@dataclass
class TestResult:
    """Result from executing a single statistical test."""

    test_name: str
    statistic: float
    p_value: float
    effect_size: Optional[float] = None
    effect_size_name: Optional[str] = None
    confidence_interval: Optional[Tuple[float, float]] = None
    degrees_of_freedom: Optional[float] = None
    additional: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CascadeStep:
    """Record of one step in the cascade process."""

    test_attempted: str
    guardian_passed: bool
    violations: List[str]
    alternatives_suggested: List[str]


@dataclass
class CascadeResult:
    """Complete result from cascade execution."""

    original_test: str
    final_test: str
    cascade_path: List[CascadeStep]
    n_cascades: int
    # None when no critical violation was found but a check that applies could not be evaluated:
    # neither satisfied nor violated. confidence_score is None in the same case.
    assumptions_satisfied: Optional[bool]
    guardian_report: Optional[Dict[str, Any]]
    result: Optional[TestResult]
    confidence_score: Optional[float]


def welch_anova(groups: Sequence[np.ndarray]) -> Tuple[float, float, float]:
    k = len(groups)
    n = np.array([g.size for g in groups], dtype=float)
    m = np.array([g.mean() for g in groups])
    v = np.array([g.var(ddof=1) for g in groups])
    w = n / v
    grand = (w * m).sum() / w.sum()
    lam = (((1 - w / w.sum()) ** 2) / (n - 1)).sum()
    f = ((w * (m - grand) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) * lam / (k ** 2 - 1))
    df2 = (k ** 2 - 1) / (3 * lam)
    return float(f), float(stats.f.sf(f, k - 1, df2)), float(df2)


def one_way_anova(groups: Sequence[np.ndarray]) -> Tuple[float, float, float]:
    """The classic F test, with the within-group sum of squares computed from the deviations
    inside each group. scipy.stats.f_oneway takes it as total minus between, which cancels when
    groups far apart have very little spread: for one tight group near 1e6 between two constant
    groups scipy 1.17.1 returns F = -2.5e16 and no p-value. On ordinary data the two agree."""
    k, n = len(groups), sum(g.size for g in groups)
    grand = float(np.concatenate(groups).mean())
    between = sum(g.size * (float(g.mean()) - grand) ** 2 for g in groups)
    within = sum(float(((g - g.mean()) ** 2).sum()) for g in groups)
    f = (between / (k - 1)) / (within / (n - k))
    return float(f), float(stats.f.sf(f, k - 1, n - k)), float(n - k)


def rm_anova_greenhouse_geisser(groups: Sequence[np.ndarray]) -> Dict[str, float]:
    """One-way repeated-measures ANOVA; the Greenhouse-Geisser correction is always applied.

    No preliminary test of sphericity chooses between the corrected and the uncorrected p-value:
    Mauchly's test would be a pretest like any other. `groups[c][u]` is unit u under condition c.
    """
    y = np.column_stack(groups)
    n, k = y.shape
    grand = y.mean()
    residual = y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + grand
    ss_conditions = n * ((y.mean(axis=0) - grand) ** 2).sum()
    ss_error = (residual ** 2).sum()   # from the residuals; total minus the rest cancels on tight data
    df1, df2 = k - 1, (k - 1) * (n - 1)
    if df2 < 1 or float(np.max(np.abs(residual))) <= router.RELATIVE_TOLERANCE * float(np.max(np.abs(y))):
        raise GuardianExecutionError("repeated-measures ANOVA is not defined here: there is no residual "
                                     "variation between units once the condition means are removed")
    f = (ss_conditions / df1) / (ss_error / df2)
    centre = np.eye(k) - np.full((k, k), 1.0 / k)
    cov = centre @ np.cov(y, rowvar=False) @ centre          # double-centred covariance of the conditions
    epsilon = float(np.trace(cov) ** 2 / (df1 * (cov * cov).sum()))
    epsilon = min(1.0, max(epsilon, 1.0 / df1))
    return {"F": float(f), "df1": float(df1), "df2": float(df2), "epsilon": epsilon,
            "p_value": float(stats.f.sf(f, df1 * epsilon, df2 * epsilon)),
            "p_uncorrected": float(stats.f.sf(f, df1, df2))}


class AutonomousCascadeEngine:
    """
    Runs the requested test if the router lets it run. It does not substitute a test.

    1. The name resolves to one procedure of the registry.
    2. route() decides. Either the test runs ("clear", "caveats", "unverified"), or it does not
       ("blocked") and the decision names the test to request, if one fits.
    3. The test that runs is the requested one. The single exception is Fisher's exact test for a
       chi-square request on a sparse 2 x 2 table: an exact computation of the same hypothesis.
    4. A test that does not return a finite p-value raises GuardianExecutionError. Nothing is run
       "anyway", and an executor's error is not turned into an empty result.
    """

    # A result can be more than "unverified" only if the unit of analysis was declared. Not every
    # caller of this engine can declare it yet, so an undeclared unit is reported as not assessed
    # and does not stop the request: the router's other policy. A matched test still does not run
    # on pairs nobody declared. tests/test_cascade_router.py has a test, marked as an expected
    # failure, which says that this should be the strict policy.
    policy = router.SCOPED_POLICY

    def __init__(self, policy: Optional[router.SeverityPolicy] = None):
        # GuardianCore is kept for the names callers use: aliases, and "t_test" with its design.
        self.guardian = GuardianCore()
        if policy is not None:
            self.policy = policy

    def procedure_for(self, test_name: str, groups: List[np.ndarray]) -> str:
        """The procedure of the registry that a caller's name stands for."""
        target = self.guardian._canonical_test_type(test_name)
        family = procedures.engine_family(target)
        design = self.guardian._normalize_design(family, procedures.implied_design(target), groups)
        key = procedures.procedure_for(target, design)
        if key not in procedures.REGISTRY:
            raise UnknownTestTypeError(
                f"{test_name!r} is not a test this engine can run. It runs: "
                + ", ".join(sorted(procedures.REGISTRY))
            )
        return key

    def execute_with_cascade(
        self,
        data: Any,
        intended_test: str,
        alpha: float = 0.05,
        max_cascades: int = 3,
        *,
        unit_ids: Any = None,
        matched: bool = False,
        declared_independent: bool = False,
        outcome_type: Optional[str] = None,
        sequential: bool = False,
        check_assumptions: bool = True,
        mu0: float = 0.0,
    ) -> CascadeResult:
        """
        Decide whether the requested test runs, and run it.

        Args:
            data: dict of arrays, list of arrays, or single array. For a contingency test: a table
                of counts ({"observed": [[...], ...]}) or two columns of category labels
            intended_test: the test requested
            alpha: significance level of the assumption checks
            max_cascades: accepted for older callers and ignored; no test is substituted
            unit_ids: which unit each observation comes from, one identifier per observation, per
                group (a list of lists, or a dict with the keys of `data`)
            matched: declared: row i of every group is the same unit
            declared_independent: declared: every row is a different unit
            outcome_type: declared: "continuous", "ordinal", "count" or "binary"
            sequential: declared: the rows are in time or sequence order
            check_assumptions: False skips the distributional checks only
            mu0: the null value of a test on one column (0 unless given)

        Returns:
            CascadeResult. `result` is None when the request was stopped; `guardian_report` then
            says why and, where one fits, which test to request.

        Raises:
            UnknownTestTypeError, GuardianInputError: the request cannot be assessed at all
            GuardianExecutionError: the test did not return a finite p-value
        """
        target = self.guardian._canonical_test_type(intended_test)
        from_labels = None
        if procedures.engine_family(target) == "chi_square":
            groups = []
            table, from_labels = self._contingency_table(data)
        else:
            groups, table = self._prepare_data(data), None
        if isinstance(unit_ids, dict):
            # Identifiers given by group name: the names must be the names of the data.
            if not isinstance(data, dict) or set(unit_ids) != set(data):
                raise GuardianInputError("unit_ids given by name must name exactly the groups of the data")
            unit_ids = [unit_ids[name] for name in data]
        key = self.procedure_for(intended_test, groups)
        ctx = router.make_context(
            groups, alpha=alpha, unit_ids=unit_ids, matched=matched, declared_independent=declared_independent,
            outcome_type=outcome_type, sequential=sequential, table=table, check_assumptions=check_assumptions,
            mu0=mu0, policy=self.policy,
        )
        decision = router.route(key, ctx)
        result = self._execute(decision, ctx) if decision.selected is not None else None
        report = self._report(decision, intended_test)
        if from_labels is not None:
            # Two columns can also be a table sent without its key. Say how the input was read.
            report["notes"].append(
                f"The table of counts ({table.shape[0]} x {table.shape[1]}) was built from two columns of {from_labels} "
                'category labels. A table of counts is sent as {"observed": [[...], ...]}.'
            )
        return CascadeResult(
            original_test=intended_test,
            final_test=decision.selected or key,
            cascade_path=self._path(decision),
            n_cascades=1 if decision.rerouted else 0,
            assumptions_satisfied=decision.assumptions_satisfied,
            guardian_report=report,
            result=result,
            confidence_score=decision.confidence_score,
        )

    def _execute(self, decision: router.Decision, ctx: router.CheckContext) -> TestResult:
        """Run the selected procedure on the cleaned data (aligned by identifier for a matched test)."""
        spec = procedures.REGISTRY[decision.selected]
        executor = self._get_executor(decision.selected)
        if executor is None:
            raise GuardianExecutionError(f"{spec.label} has no executor in this engine")
        run = router._prepare(spec, ctx)
        arrays = [run.table] if spec.family == "contingency" else list(run.groups)
        if decision.selected in ("wilcoxon_signed_rank", "sign_test"):
            # One column that holds the differences. (5.9 + 0.1) - 0.1 is not 5.9 in the last bit, and
            # that is a tie, not a positive difference: the router's rule decides, here as in its checks.
            arrays = [router.signed_differences(run)]
        elif len(run.groups) == 1 and spec.family == "matched":
            # A paired t-test on one column: the column holds the differences (minus the null value).
            arrays = [run.differences()]
        if decision.selected == "one_sample_t":
            # Against the null value itself. Subtracting it first would lose the variation of a column
            # whose values are small next to it.
            executor = functools.partial(executor, mu0=run.mu0)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = executor(arrays, ctx.alpha)
        except GuardianExecutionError:
            raise
        except Exception as error:   # the last line of defence: one kind of error, with the reason
            raise GuardianExecutionError(f"{spec.label} could not be computed: {error}") from error
        if result.p_value is None or not math.isfinite(result.p_value):
            raise GuardianExecutionError(f"{spec.label} did not return a finite p-value")
        return result

    @staticmethod
    def _names(spec: procedures.ProcedureSpec) -> Dict[str, str]:
        """Registry assumption name -> the name the same check has always had in reports."""
        return {a.name: (procedures.BOUND.get(a.diagnostic, a.name) if a.diagnostic else a.name)
                for a in spec.assumptions}

    def _path(self, decision: router.Decision) -> List[CascadeStep]:
        steps = []
        for step in decision.trace:
            found = [o.message for o, action in zip(step.outcomes, step.actions)
                     if o.status is Status.VIOLATED and action in ("warn", "stop", "reroute")]
            if step.verdict != "selected" and step.because and step.because not in found:
                found.append(step.because)
            steps.append(CascadeStep(
                test_attempted=step.procedure,
                # True only when the test ran, every assumption was assessed and none was violated.
                # A check that was not made is not a check that passed.
                guardian_passed=step.verdict == "selected" and decision.assumptions_satisfied is True,
                violations=found,
                alternatives_suggested=[],
            ))
        if steps:
            steps[-1].alternatives_suggested = list(dict.fromkeys(
                procedures.api_name(name) for name, _why in decision.recommendations))
        return steps

    def _report(self, decision: router.Decision, requested_name: str) -> Dict[str, Any]:
        """The decision as the dictionary this engine has always returned, with the router's
        fields added. `violations` keeps its shape: the manuscript verifier reads it."""
        last = decision.trace[-1]
        spec = procedures.REGISTRY[last.procedure]
        names = self._names(spec)
        violations, information, not_evaluable, checked = [], [], [], []
        for outcome, action in zip(last.outcomes, last.actions):
            name = names.get(outcome.assumption, outcome.assumption)
            entry = {
                "assumption": name,
                "test_name": outcome.diagnostic,
                "p_value": outcome.p_value,
                "statistic": outcome.statistic,
                "message": outcome.message,
            }
            if action == "inform":
                if outcome.status in (Status.VIOLATED, Status.NOT_EVALUABLE):
                    information.append(entry)
                continue
            if name not in checked:
                checked.append(name)
            if outcome.status is Status.VIOLATED:
                violations.append(dict(entry, severity=outcome.severity, recommendation=outcome.recommendation))
            elif outcome.status is Status.NOT_EVALUABLE:
                not_evaluable.append({
                    "assumption": name,
                    "test_name": outcome.diagnostic,
                    "reason": outcome.reason.value,
                    "message": outcome.message,
                })
        return {
            "test_type": requested_name,
            "requested": decision.requested,
            "selected": decision.selected,
            "procedure": decision.selected or decision.requested,
            "status": decision.status,
            "rerouted": decision.rerouted,
            "can_proceed": decision.can_proceed,
            "assumptions_satisfied": decision.assumptions_satisfied,
            "confidence_score": decision.confidence_score,
            "assumptions_checked": checked,
            "violations": violations,
            "information": information,
            "not_evaluable": not_evaluable,
            "critical_findings": [names.get(name, name) for name in decision.critical_findings],
            "alternative_tests": list(dict.fromkeys(procedures.api_name(k) for k, _why in decision.recommendations)),
            "recommendations": [{"test": procedures.api_name(k), "because": why} for k, why in decision.recommendations],
            "notes": list(decision.notes),
            "check_assumptions": decision.check_assumptions,
            "ruleset": decision.ruleset,
        }

    @staticmethod
    def _contingency_table(data: Any) -> Tuple[np.ndarray, Optional[int]]:
        """The table of counts of a contingency test, and how it was obtained.

        Returns (table, None) for a table that was sent as one: {"observed": [[...], ...]}, a
        two-dimensional array, or a list that holds one table. Returns (table, n) for a table built
        from two columns of n category labels. Anything else is refused.
        """
        sent = data
        if isinstance(data, (list, tuple)) and len(data) == 1 and np.ndim(data[0]) == 2:
            sent = {"observed": data[0]}          # a list that holds one table
        elif isinstance(data, np.ndarray) and data.ndim == 2:
            sent = {"observed": data}
        declared = GuardianCore._extract_contingency(sent)
        if declared is not None:
            return np.asarray(declared, dtype=float), None
        columns = list(data.values()) if isinstance(data, dict) else list(data) if isinstance(data, (list, tuple)) else []
        if len(columns) == 2 and all(np.ndim(c) == 1 for c in columns) and len(columns[0]) == len(columns[1]):
            table = pd.crosstab(pd.Series(list(columns[0])), pd.Series(list(columns[1]))).values.astype(float)
            return table, int(len(columns[0]))
        raise GuardianInputError(
            "A chi-square or Fisher's exact test needs a table of counts, or two columns of category "
            "labels of equal length."
        )

    def _prepare_data(self, data: Any) -> List[np.ndarray]:
        """One array per group. Data that are not numbers are refused, not passed on as an error
        of the conversion; router.make_context checks that each group is one column."""
        try:
            if isinstance(data, dict):
                return [np.array(v, dtype=float) for v in data.values()]
            elif isinstance(data, (list, tuple)):
                if all(isinstance(x, (list, tuple, np.ndarray, pd.Series)) for x in data):
                    return [np.array(x, dtype=float) for x in data]
                return [np.array(data, dtype=float)]
            elif isinstance(data, np.ndarray):
                return [np.asarray(data, dtype=float)]
            elif isinstance(data, pd.DataFrame):
                # Missing values are removed by router.make_context, which removes the whole unit
                # in a matched design. Dropping them here, column by column, would misalign the rows.
                return [col.to_numpy(dtype=float) for _, col in data.items()]
            return [np.array(data, dtype=float)]
        except (TypeError, ValueError):
            raise GuardianInputError("the data must be columns of numbers") from None

    def _get_executor(self, test_name: str):
        """Get the execution function for a test name."""
        executors = {
            "independent_t": self._exec_independent_t,
            "welch_t": self._exec_welch_t,
            "paired_t": self._exec_paired_t,
            "one_sample_t": self._exec_one_sample_t,
            "mann_whitney_u": self._exec_mann_whitney,
            "wilcoxon_signed_rank": self._exec_wilcoxon,
            "sign_test": self._exec_sign_test,
            "one_way_anova": self._exec_anova,
            "welch_anova": self._exec_welch_anova,
            "kruskal_wallis": self._exec_kruskal_wallis,
            "repeated_measures_anova": self._exec_repeated_measures_anova,
            "friedman": self._exec_friedman,
            "pearson": self._exec_pearson,
            "spearman": self._exec_spearman,
            "kendall": self._exec_kendall,
            "chi_square_independence": self._exec_chi_square,
            "fisher_exact": self._exec_fisher_exact,
            "linear_regression": self._exec_linear_regression,
        }
        return executors.get(test_name)

    # --- Test Executors ---

    def _exec_independent_t(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        stat, p = stats.ttest_ind(arrays[0], arrays[1], equal_var=True)
        n1, n2 = len(arrays[0]), len(arrays[1])
        pooled_std = np.sqrt(
            ((n1 - 1) * np.var(arrays[0], ddof=1) + (n2 - 1) * np.var(arrays[1], ddof=1)) / (n1 + n2 - 2)
        )
        cohens_d = (np.mean(arrays[0]) - np.mean(arrays[1])) / pooled_std if pooled_std > 0 else 0
        return TestResult(
            test_name="Independent Samples t-test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(cohens_d),
            effect_size_name="Cohen's d",
            degrees_of_freedom=float(n1 + n2 - 2),
            additional={
                "mean_group1": float(np.mean(arrays[0])),
                "mean_group2": float(np.mean(arrays[1])),
                "std_group1": float(np.std(arrays[0], ddof=1)),
                "std_group2": float(np.std(arrays[1], ddof=1)),
                "n_group1": n1,
                "n_group2": n2,
            },
        )

    def _exec_welch_t(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        stat, p = stats.ttest_ind(arrays[0], arrays[1], equal_var=False)
        n1, n2 = len(arrays[0]), len(arrays[1])
        pooled_std = np.sqrt((np.var(arrays[0], ddof=1) + np.var(arrays[1], ddof=1)) / 2)
        cohens_d = (np.mean(arrays[0]) - np.mean(arrays[1])) / pooled_std if pooled_std > 0 else 0
        return TestResult(
            test_name="Welch's t-test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(cohens_d),
            effect_size_name="Cohen's d",
            additional={
                "mean_group1": float(np.mean(arrays[0])),
                "mean_group2": float(np.mean(arrays[1])),
                "n_group1": n1,
                "n_group2": n2,
            },
        )

    @staticmethod
    def _differences(arrays: List[np.ndarray]) -> np.ndarray:
        """Within-unit differences: two columns, or one column that already holds them."""
        return arrays[0] - arrays[1] if len(arrays) >= 2 else arrays[0]

    def _exec_paired_t(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # On the differences, so that one column of differences is tested too. For two columns
        # this is scipy.stats.ttest_rel exactly.
        diff = self._differences(arrays)
        stat, p = stats.ttest_1samp(diff, 0.0)
        cohens_d = float(np.mean(diff) / np.std(diff, ddof=1)) if np.std(diff, ddof=1) > 0 else 0
        return TestResult(
            test_name="Paired Samples t-test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=cohens_d,
            effect_size_name="Cohen's d (paired)",
            degrees_of_freedom=float(len(arrays[0]) - 1),
        )

    def _exec_one_sample_t(self, arrays: List[np.ndarray], alpha: float, mu0: float = 0.0) -> TestResult:
        stat, p = stats.ttest_1samp(arrays[0], mu0)
        spread = np.std(arrays[0], ddof=1)
        d = float((np.mean(arrays[0]) - mu0) / spread) if spread > 0 else 0
        return TestResult(
            test_name="One-Sample t-test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=d,
            effect_size_name="Cohen's d",
            degrees_of_freedom=float(len(arrays[0]) - 1),
        )

    def _exec_mann_whitney(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        stat, p = stats.mannwhitneyu(arrays[0], arrays[1], alternative="two-sided")
        n1, n2 = len(arrays[0]), len(arrays[1])
        r = 1 - (2 * stat) / (n1 * n2)  # rank-biserial correlation
        return TestResult(
            test_name="Mann-Whitney U test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(r),
            effect_size_name="Rank-biserial correlation",
            additional={"n_group1": n1, "n_group2": n2},
        )

    def _exec_wilcoxon(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # On the differences: two columns, or one column (the one-sample use of the test).
        stat, p = stats.wilcoxon(self._differences(arrays))
        # scipy.stats.wilcoxon uses zero_method='wilcox' by default, which DROPS
        # pairs with a zero difference before computing W and its p-value. The
        # normal-approximation moments and the effect-size denominator must
        # therefore use the number of NON-ZERO differences (n_eff), not the
        # total pair count. Using the total count over-states mu_W/sigma_W, so
        # the recovered Z (and the reported n_pairs) disagree with the W that
        # scipy actually returned whenever any pair is unchanged. With no
        # zero-difference pairs n_eff == total and the result is unchanged.
        # (audit 2026-06-04, F-03.)
        diffs = np.asarray(self._differences(arrays), dtype=float)
        n_eff = int(np.count_nonzero(diffs))
        n_zero = int(diffs.size - n_eff)
        # Effect size r = |Z| / sqrt(n_eff) (Rosenthal 1991; Fritz, Morris &
        # Richler 2012 J Exp Psychol). Z is recovered from the Wilcoxon test
        # statistic W via the normal approximation over the n_eff non-zero pairs:
        #   mu_W    = n_eff(n_eff+1) / 4
        #   sigma_W = sqrt(n_eff(n_eff+1)(2*n_eff+1) / 24)
        #   Z       = (W - mu_W) / sigma_W
        # Bug history: earlier code computed W / max(W) = W / (n(n+1)/2) and
        # labelled it "r (effect size)" -- not on the Cohen r scale. See
        # docs/CRITICAL_REVIEW_2026-05-06.md §P1-8 and ROBUSTNESS_AUDIT_2026-06-04.md F-03.
        if n_eff > 0:
            mu_w = n_eff * (n_eff + 1) / 4.0
            sigma_w = float(np.sqrt(n_eff * (n_eff + 1) * (2 * n_eff + 1) / 24.0))
            z = (float(stat) - mu_w) / sigma_w if sigma_w > 0 else 0.0
            r = abs(z) / float(np.sqrt(n_eff))
        else:
            z = 0.0
            r = 0.0
        return TestResult(
            test_name="Wilcoxon Signed-Rank test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(r),
            effect_size_name="r (|Z|/sqrt(N), Rosenthal 1991)",
            additional={"z_approx": float(z), "n_pairs": n_eff, "n_zero_diffs": n_zero},
        )

    def _exec_sign_test(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        diffs = np.asarray(self._differences(arrays), dtype=float)
        nonzero = diffs[diffs != 0]
        n_positive = int((nonzero > 0).sum())
        p = stats.binomtest(n_positive, int(nonzero.size), 0.5).pvalue
        return TestResult(
            test_name="Sign test",
            statistic=float(n_positive),
            p_value=float(p),
            additional={"n_nonzero": int(nonzero.size), "n_zero_diffs": int(diffs.size - nonzero.size)},
        )

    def _exec_welch_anova(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        f, p, df2 = welch_anova(arrays)
        return TestResult(
            test_name="Welch's ANOVA",
            statistic=f,
            p_value=p,
            degrees_of_freedom=df2,
            additional={"df1": float(len(arrays) - 1), "df2": df2},
        )

    def _exec_repeated_measures_anova(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # The Greenhouse-Geisser p-value is the p-value, in every case. The uncorrected one is kept
        # for the record only.
        r = rm_anova_greenhouse_geisser(arrays)
        return TestResult(
            test_name="Repeated-measures ANOVA (Greenhouse-Geisser corrected)",
            statistic=r["F"],
            p_value=r["p_value"],
            degrees_of_freedom=r["df2"] * r["epsilon"],
            additional={
                "greenhouse_geisser_epsilon": r["epsilon"],
                "df1_corrected": r["df1"] * r["epsilon"],
                "df2_corrected": r["df2"] * r["epsilon"],
                "df1": r["df1"],
                "df2": r["df2"],
                "p_without_correction": r["p_uncorrected"],
            },
        )

    def _exec_friedman(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        stat, p = stats.friedmanchisquare(*arrays)
        n, k = len(arrays[0]), len(arrays)
        return TestResult(
            test_name="Friedman test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(stat / (n * (k - 1))),
            effect_size_name="Kendall's W",
            degrees_of_freedom=float(k - 1),
        )

    def _exec_anova(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # Not scipy.stats.f_oneway: see one_way_anova().
        stat, p, _df_within = one_way_anova(arrays)
        # Eta-squared
        grand_mean = np.mean(np.concatenate(arrays))
        ss_between = sum(len(a) * (np.mean(a) - grand_mean) ** 2 for a in arrays)
        ss_total = sum(np.sum((a - grand_mean) ** 2) for a in arrays)
        eta_sq = float(ss_between / ss_total) if ss_total > 0 else 0
        k = len(arrays)
        n_total = sum(len(a) for a in arrays)
        return TestResult(
            test_name="One-Way ANOVA",
            statistic=float(stat),
            p_value=float(p),
            effect_size=eta_sq,
            effect_size_name="Eta-squared",
            degrees_of_freedom=float(k - 1),
            additional={
                "df_between": k - 1,
                "df_within": n_total - k,
                "n_groups": k,
                "group_means": [float(np.mean(a)) for a in arrays],
            },
        )

    def _exec_kruskal_wallis(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        stat, p = stats.kruskal(*arrays)
        n_total = sum(len(a) for a in arrays)
        k = len(arrays)
        # Two effect sizes are commonly reported for Kruskal-Wallis
        # (Tomczak & Tomczak 2014; Mangiafico, rcompanion). The default
        # `effect_size` field uses the unbiased eta-squared form:
        #   eta_squared_H = (H - k + 1) / (n - k)     (range [0, 1])
        # The simpler epsilon-squared is also reported alongside:
        #   epsilon_squared = H / (n - 1)             (range [0, 1])
        # Bug history: prior code labelled the unbiased eta-squared
        # formula as "Epsilon-squared" --- numerically defensible (some
        # sources use that name for this expression) but inconsistent
        # with the Tomczak & Tomczak nomenclature now standard in JASP
        # and rcompanion. See docs/CRITICAL_REVIEW_2026-05-06.md §P1-8.
        eta_sq_h = (
            float((stat - k + 1) / (n_total - k)) if (n_total - k) > 0 else 0.0
        )
        epsilon_sq = float(stat / (n_total - 1)) if n_total > 1 else 0.0
        return TestResult(
            test_name="Kruskal-Wallis H test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=eta_sq_h,
            effect_size_name="eta-squared H (unbiased; Tomczak & Tomczak 2014)",
            degrees_of_freedom=float(k - 1),
            additional={"epsilon_squared": epsilon_sq, "n_total": int(n_total)},
        )

    def _exec_pearson(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        r, p = stats.pearsonr(arrays[0], arrays[1])
        n = len(arrays[0])
        return TestResult(
            test_name="Pearson Correlation",
            statistic=float(r),
            p_value=float(p),
            effect_size=float(r**2),
            effect_size_name="R-squared",
            degrees_of_freedom=float(n - 2),
            additional={"r": float(r), "r_squared": float(r**2)},
        )

    def _exec_spearman(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        rho, p = stats.spearmanr(arrays[0], arrays[1])
        return TestResult(
            test_name="Spearman Rank Correlation",
            statistic=float(rho),
            p_value=float(p),
            effect_size=float(rho**2),
            effect_size_name="rho-squared",
            additional={"rho": float(rho)},
        )

    def _exec_kendall(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        tau, p = stats.kendalltau(arrays[0], arrays[1])
        return TestResult(
            test_name="Kendall's Tau",
            statistic=float(tau),
            p_value=float(p),
            effect_size=float(abs(tau)),
            effect_size_name="|tau|",
        )

    def _exec_chi_square(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # arrays[0] is the table of counts the router assessed (declared, or built from two
        # columns of category labels by _contingency_table).
        table = np.asarray(arrays[0], dtype=float)
        chi2, p, dof, expected = stats.chi2_contingency(table)
        n = float(table.sum())
        min_dim = min(table.shape) - 1
        return TestResult(
            test_name="Chi-Square Test of Independence",
            statistic=float(chi2),
            p_value=float(p),
            effect_size=float(np.sqrt(chi2 / (n * min_dim))) if n > 0 and min_dim > 0 else None,
            effect_size_name="Cramer's V",
            degrees_of_freedom=float(dof),
        )

    def _exec_fisher_exact(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        table = np.asarray(arrays[0], dtype=float)
        if table.shape != (2, 2):
            # The router stops this request before it gets here. Until v1.3.0 this executor ran a
            # chi-square test instead and returned it under a longer name.
            raise GuardianExecutionError("Fisher's exact test is implemented for 2 x 2 tables")
        odds_ratio, p = stats.fisher_exact(table)
        return TestResult(
            test_name="Fisher's Exact Test",
            statistic=float(odds_ratio),
            p_value=float(p),
            effect_size=float(odds_ratio),
            effect_size_name="Odds Ratio",
        )

    def _exec_linear_regression(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        x, y = arrays[0], arrays[1]
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
        return TestResult(
            test_name="Simple Linear Regression",
            statistic=float(slope / std_err) if std_err > 0 else 0,
            p_value=float(p_value),
            effect_size=float(r_value**2),
            effect_size_name="R-squared",
            additional={
                "slope": float(slope),
                "intercept": float(intercept),
                "r_value": float(r_value),
                "std_err": float(std_err),
            },
        )
