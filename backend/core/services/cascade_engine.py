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
from scipy import stats
from typing import Any, Dict, List, Optional, Sequence, Tuple
from dataclasses import dataclass, field
import logging

from ..guardian.guardian_core import (
    GuardianCore,
    UnknownTestTypeError,
    read_groups,
)
from ..guardian import procedures, published_client, router
from ..guardian.outcomes import Status
from ..guardian.router import GuardianExecutionError, GuardianInputError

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
    statistic_note: str = ""   # why the statistic is not a finite number, when it is not

    def to_dict(self) -> Dict[str, Any]:
        """The result as strict JSON, which has no infinity.

        One statistic here can be infinite: the odds ratio of a 2 x 2 table with a zero cell. It is
        written as null, and `statistic_note` says why. Written as it is, the response could not be
        encoded, and the request ended in a server error."""

        def written(value):
            return None if value is None or not math.isfinite(value) else float(value)

        note = self.statistic_note
        if written(self.statistic) is None and not note:
            note = "not a finite number"
        return {
            "test_name": self.test_name,
            "statistic": written(self.statistic),
            "statistic_note": note,
            "p_value": float(self.p_value),
            "effect_size": written(self.effect_size),
            "effect_size_name": self.effect_size_name,
            "degrees_of_freedom": written(self.degrees_of_freedom),
            "additional": self.additional,
        }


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
    # The value that one column of values was tested against: the request's "mu0", or 0 when the
    # request sent none. None when the test compares columns with each other, or did not run.
    null_value: Optional[float] = None


# A request that sends no null value. (None is not it: a null value of None is refused by the router.)
NO_NULL_VALUE = object()


def welch_degrees_of_freedom(first: np.ndarray, second: np.ndarray) -> float:
    """The degrees of freedom of Welch's t-test for two groups (Welch-Satterthwaite). Not a number
    when neither group varies."""
    a, b = first.var(ddof=1) / first.size, second.var(ddof=1) / second.size
    spread = a ** 2 / (first.size - 1) + b ** 2 / (second.size - 1)
    return float((a + b) ** 2 / spread) if spread > 0 else float("nan")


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
    4. A test that does not return a finite p-value raises GuardianExecutionError, and so does one
       that returns a statistic that is no number or a p-value outside 0 to 1. A p-value that
       rounding put above 1 is 1. Nothing is run "anyway", and an executor's error is not turned
       into an empty result.
    """

    # A result can be more than "unverified" only if the unit of analysis was declared. Not every
    # caller of this engine can declare it yet, so an undeclared unit is reported as not assessed
    # and does not stop the request: the router's other policy. A matched test still does not run
    # on pairs nobody declared. tests/test_cascade_router.py has a test, marked as an expected
    # failure, which says that this should be the strict policy.
    policy = router.SCOPED_POLICY

    def __init__(self, policy: Optional[router.SeverityPolicy] = None):
        # GuardianCore reads the request: the names callers use, the data, the declarations.
        self.guardian = GuardianCore()
        if policy is not None:
            self.policy = policy

    def procedure_for(self, test_name: str, groups: Any = None) -> str:
        """The procedure of the registry that a caller's name stands for. A name is one procedure,
        whatever the number of columns; `groups` is accepted for older callers and not read."""
        target = self.guardian._canonical_test_type(test_name)
        if target not in procedures.REGISTRY:
            raise UnknownTestTypeError(
                f"{test_name!r} is not a test this engine can run. It runs: "
                + ", ".join(sorted(procedures.REGISTRY))
            )
        return target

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
        mu0: Any = NO_NULL_VALUE,
        matched_source: Optional[str] = None,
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
            mu0: the null value of a test on one column (0 unless given). A request that gives one
                and has more than one column, or a table, is refused: the test would not use it
            matched_source: where a matched declaration came from, when the caller did not make it
                itself: "reported_test" for a test that a manuscript reports

        Returns:
            CascadeResult. `result` is None when the request was stopped; `guardian_report` then
            says why and, where one fits, which test to request.

        Raises:
            UnknownTestTypeError, GuardianInputError: the request cannot be assessed at all
            GuardianExecutionError: the test did not return a finite p-value
        """
        key = self.procedure_for(intended_test)
        null_given = mu0 is not NO_NULL_VALUE
        decision, ctx, note = self.guardian.decide(
            data, intended_test, alpha, unit_ids=unit_ids, matched=matched,
            declared_independent=declared_independent, outcome_type=outcome_type, sequential=sequential,
            mu0=mu0 if null_given else 0.0, check_assumptions=check_assumptions, matched_source=matched_source,
            policy=self.policy,
        )
        # The null value is what ONE column of values is tested against. With two columns or more the
        # test compares them with each other, and with a table it tests the counts: a null value in
        # the request would change nothing. Such a request is refused. It is never answered as if it
        # had sent none.
        one_column = len(ctx.groups) == 1          # a table of counts has no columns of values at all
        if null_given and not one_column:
            sent = "a table of counts" if ctx.table is not None else f"{len(ctx.groups)} columns of values"
            raise GuardianInputError('"mu0" is the value that one column of values is tested against. The data of this request '
                                     f'are {sent}, so "mu0" would not be used. Leave it out.')
        result = self._execute(decision, ctx) if decision.selected is not None else None
        report = self._report(decision, intended_test)
        if note is not None:
            report["notes"].append(note)
        return CascadeResult(
            original_test=intended_test,
            final_test=decision.selected or key,
            cascade_path=self._path(decision),
            n_cascades=1 if decision.rerouted else 0,
            assumptions_satisfied=decision.assumptions_satisfied,
            guardian_report=report,
            result=result,
            confidence_score=decision.confidence_score,
            null_value=float(ctx.mu0) if result is not None and one_column else None,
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
        if decision.selected in ("wilcoxon_signed_rank", "mann_whitney_u"):
            # The router computes these two tests on the cleaned data: it judges ties against the
            # size of the data the differences came from, chooses the method and names it.
            executor = functools.partial(executor, run=run)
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
        if 1.0 < result.p_value <= 1.0 + router.RELATIVE_TOLERANCE:
            # Rounding above the largest value a p-value takes: on some of its versions and processors
            # SciPy returns 1.0000000000000002 for some correlations of exactly 0. It is 1.
            result.p_value = 1.0
        if not 0.0 <= result.p_value <= 1.0:
            # Any other p-value outside 0 to 1 is no probability. A p-value below 0 is never taken for 0:
            # the result would say that the data cannot occur under the hypothesis.
            raise GuardianExecutionError(f"{spec.label} did not return a p-value between 0 and 1")
        if result.statistic != result.statistic:
            # A statistic that is no number beside a p-value is no result. (One statistic can be infinite,
            # the odds ratio of a 2 x 2 table with a zero cell, and it is a result.)
            raise GuardianExecutionError(f"{spec.label} did not return a statistic")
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
        violations, information, not_evaluable, checked, design = [], [], [], [], []
        kind = {a.name: a.kind for a in spec.assumptions}
        for_information = {a.name for a in spec.assumptions if a.on_violation == "inform"}
        for outcome, action in zip(last.outcomes, last.actions):
            name = names.get(outcome.assumption, outcome.assumption)
            if kind.get(outcome.assumption) == "declared":
                # What was declared about the design, and where the declaration came from.
                design.append({
                    "assumption": outcome.assumption,
                    "status": outcome.status.value,
                    "basis": outcome.details.get("basis"),
                    "message": outcome.message,
                })
            entry = {
                "assumption": name,
                "test_name": outcome.diagnostic,
                "p_value": outcome.p_value,
                "statistic": outcome.statistic,
                "message": outcome.message,
            }
            if outcome.assumption in for_information:
                # Never an assumption of this test, whatever the check found: it is not listed as
                # checked when it finds nothing.
                if outcome.status in (Status.VIOLATED, Status.NOT_EVALUABLE):
                    information.append(entry)
                continue
            # "Checked" means assessed: what could not be assessed is listed under not_evaluable only.
            if outcome.status in (Status.SATISFIED, Status.VIOLATED) and name not in checked:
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
        # "passed" and "confidence" are put beside these for the client that is published (published_client).
        return published_client.with_its_fields({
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
            "design": design,
            "check_assumptions": decision.check_assumptions,
            "ruleset": decision.ruleset,
        })

    @staticmethod
    def _prepare_data(data: Any) -> List[np.ndarray]:
        """One array per group: guardian_core.read_groups, the one reader of a request's data."""
        return read_groups(data)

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
            degrees_of_freedom=welch_degrees_of_freedom(arrays[0], arrays[1]),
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

    @staticmethod
    def _as_context(arrays: List[np.ndarray]) -> router.CheckContext:
        """The columns as the router's rank tests read them, for a caller that has no context."""
        return router.CheckContext(groups=tuple(np.asarray(a, dtype=float) for a in arrays))

    def _exec_mann_whitney(self, arrays: List[np.ndarray], alpha: float,
                           run: Optional[router.CheckContext] = None) -> TestResult:
        # The p-value and its method come from the router: the exact distribution without ties when
        # a group has at most 8 values, every allocation of the midranks counted when there are ties
        # and at most 10,000 allocations, the normal approximation otherwise. The result names it.
        stat, p, _, details = router._run_mann_whitney(run if run is not None else self._as_context(arrays))
        n1, n2 = len(arrays[0]), len(arrays[1])
        r = 1 - (2 * stat) / (n1 * n2)  # rank-biserial correlation
        return TestResult(
            test_name="Mann-Whitney U test",
            statistic=float(stat),
            p_value=float(p),
            effect_size=float(r),
            effect_size_name="Rank-biserial correlation",
            additional={"n_group1": n1, "n_group2": n2, **details},
        )

    def _exec_wilcoxon(self, arrays: List[np.ndarray], alpha: float,
                       run: Optional[router.CheckContext] = None) -> TestResult:
        # On the differences: two columns, or one column (the one-sample use of the test).
        diffs = np.asarray(self._differences(arrays), dtype=float)
        # The router computes the test, on the non-zero differences, which is Wilcoxon's own method.
        # Differences that are equal up to rounding are ranked as ties there, so the result does not
        # depend on the unit the data were typed in; with ties the p-value is exact up to 13
        # differences; and the result names the method. SciPy 1.17.1 called on the differences as
        # computed gave p = 0.17 for seven pairs that each differ by 0.3 on paper, and 0.45 for
        # the same pairs in tenths.
        stat, p, _, details = router._run_wilcoxon(run if run is not None else self._as_context(arrays))
        # The moments of the normal approximation and the denominator of the effect size use the
        # number of non-zero differences as well (n_eff), not the number of pairs.
        n_eff = int(details["non_zero_differences"])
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
            additional={"z_approx": float(z), "n_pairs": n_eff, "n_zero_diffs": n_zero, **details},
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
        # The statistic and its p-value come from the router. The values are ranked within each unit
        # as they are written (0.1 + 0.2 and 0.3 are one value and one rank, as 3 and 3 are when the
        # same data are written in tenths). The rank sums are whole numbers and the statistic is one
        # exact fraction: 0 where the conditions have equal rank sums, and never below. SciPy takes
        # the statistic as the difference of two numbers of one size in double precision: for 21 units
        # that hold every rank of 7 conditions three times it returns -5.7e-14, and SciPy 1.17.1 has
        # no p-value for a statistic below zero.
        stat, p, _ = router._run_friedman(self._as_context(arrays))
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
        # The statistic and its p-value come from the router, like those of every rank test here: the
        # values are ranked as they are written, and H is one exact fraction of whole numbers, 0 where
        # the mean ranks are equal and never below. SciPy's own H is -8.1e-14 for three groups that
        # each hold 32 times one value and 19 times another, and SciPy 1.17.1 has no p-value for it.
        stat, p, _ = router._run_kruskal_wallis(self._as_context(arrays))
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
        # rho, the p-value and its method come from the router. Up to 9 pairs every ordering of one
        # variable against the other is counted, ties included; with tied values the count goes on
        # up to 49 pairs where the orderings that differ can be listed. Everywhere else it is the t
        # approximation, and never below the smallest value an exact p-value of these data can
        # take: SciPy alone gives 0 for a perfect correlation. The result names the method.
        rho, p, details = router.spearman_test(arrays[0], arrays[1])
        return TestResult(
            test_name="Spearman Rank Correlation",
            statistic=float(rho),
            p_value=float(p),
            effect_size=float(rho**2),
            effect_size_name="rho-squared",
            additional={"rho": float(rho), **details},
        )

    def _exec_kendall(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # From the router as well: exact below 50 pairs without ties, and with ties where the
        # orderings that differ can be listed; the normal approximation otherwise, never below the
        # smallest exact value. The method follows from the number of pairs and the ties alone, and
        # the result names it: SciPy's own choice depends on the data and on its version.
        tau, p, details = router.kendall_test(arrays[0], arrays[1])
        return TestResult(
            test_name="Kendall's Tau",
            statistic=float(tau),
            p_value=float(p),
            effect_size=float(abs(tau)),
            effect_size_name="|tau|",
            additional=dict(details),
        )

    def _exec_chi_square(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # arrays[0] is the table of counts the router assessed (declared, or built from two
        # columns of category labels by _contingency_table).
        table = np.asarray(arrays[0], dtype=float)
        # Without the continuity correction, for a table of any size, and the result says so. SciPy
        # applies Yates' correction to a 2 x 2 table unless it is told not to, and its result does
        # not say so. A 2 x 2 table reaches this test only when every expected count is at least 5.
        chi2, p, dof, expected = stats.chi2_contingency(table, correction=False)
        n = float(table.sum())
        min_dim = min(table.shape) - 1
        return TestResult(
            test_name="Chi-Square Test of Independence",
            statistic=float(chi2),
            p_value=float(p),
            effect_size=float(np.sqrt(chi2 / (n * min_dim))) if n > 0 and min_dim > 0 else None,
            effect_size_name="Cramer's V",
            degrees_of_freedom=float(dof),
            additional={"method": router.CHI_SQUARE_METHOD, "continuity_correction": False},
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
            statistic_note="" if math.isfinite(odds_ratio) else "infinite: a cell of the table is zero",
        )

    def _exec_linear_regression(self, arrays: List[np.ndarray], alpha: float) -> TestResult:
        # The first column is the outcome and the second the predictor, as Guardian's checks of a
        # regression read the request. (The fit was that of the second column on the first, so the
        # slope and the intercept were those of the predictor regressed on the outcome.)
        y, x = arrays[0], arrays[1]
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
