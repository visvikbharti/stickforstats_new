"""
The router: whether the requested procedure runs, decided from the declared design and from the
procedure's own assumptions (v1.3.0).

`route(name, context)` returns a `Decision`. Three rules hold for every request:

* The test that runs is the test that was requested. Guardian stops a request and names the
  test that fits; it does not substitute one. The single exception is an exact computation of the
  same hypothesis in place of an approximation that failed: Fisher's exact test for a chi-square
  request on a sparse 2 x 2 table.
* What was declared is settled first: the unit of analysis, then the outcome type. Until it is,
  nothing is computed from the data, so an undeclared request gets the same answer whatever the
  data look like.
* Nothing is reported as clear, satisfied or scored unless every assumption of the procedure was
  assessed. A check that could not be made is handled like a violation of the same assumption:
  never as a pass, and never more strictly than the violation it stands in for.

A test is named only after a probe (`route(..., _probe=True)`) has shown that it would itself
run on the same input; a probe computes only what can stop a test.

The procedures and their assumptions are in procedures.py. The distributional checks that
already exist as validators in guardian_core.py are bound to the registry's names at the end of
this file. The tests themselves are run by the engine that calls `route()`.
"""
import hashlib
import json
import math
import numbers
import warnings
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Hashable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from scipy import stats

from .guardian_core import (
    GuardianInputError,
    HomoscedasticityValidator,
    IndependenceValidator,
    LinearityValidator,
    NormalityValidator,
    OutlierDetector,
    SimilarShapesValidator,
)
from .outcomes import SEVERITIES, SEVERITY_CODE, CheckOutcome, Reason, Status, outcome_from_legacy
from .procedures import (
    FAMILIES,
    MATCHED_FAMILIES,
    ONE_SAMPLE_FORM,
    REGISTRY,
    TWO_CONDITION_FORM,
    UNIT_OF_ANALYSIS,
    AssumptionSpec,
    ProcedureSpec,
    resolve,
)


# ---------------------------------------------------------------------------
# 1. Severity policy: every threshold in one object
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SeverityPolicy:
    """Every threshold in one place.

    The grading defaults reproduce NormalityValidator, VarianceHomogeneityValidator
    and ContextualSeverityAdjuster of guardian_core.py for non-degenerate data;
    tests/test_guardian_router.py compares the two on random data. A severity
    does not pick the test. It decides how loudly a violation is reported.
    """
    normality_critical_divisor: float = 10.0  # critical when p < alpha / divisor
    clt_min_n: int = 30                       # smallest group at or above this: downgrade one level
    variance_ratio_warning: float = 2.0
    variance_ratio_critical: float = 4.0
    anova_balance_ratio: float = 1.5          # k groups: max n / min n at or below this: critical -> warning
    borderline_p: float = 0.01                # any critical with p above this: critical -> warning
    min_n_normality: int = 3                  # Shapiro-Wilk is undefined below 3
    min_distinct_normality: int = 3           # below this W reflects the tie pattern, not the shape
    min_n_variance: int = 3                   # median-centred Levene is degenerate at n = 2
    require_declared_unit: bool = True        # strict: the unit of analysis must be declared, for every procedure


DEFAULT_POLICY = SeverityPolicy()
# The alternative that was not adopted: an undeclared design is reported, and does not stop the
# analysis. Kept so that the switch stays tested. The cascade engine uses it until its callers can
# declare the unit of analysis; nothing else should.
SCOPED_POLICY = replace(DEFAULT_POLICY, require_declared_unit=False)


def normality_severity_code(p_min, n_min, alpha: float, policy: SeverityPolicy = DEFAULT_POLICY):
    """Severity code (0 none, 1 minor, 2 warning, 3 critical) for a normality p-value.
    Vectorised, so the simulation and the genomics summary call the same function."""
    p = np.asarray(p_min, dtype=float)
    n = np.asarray(n_min)
    code = np.where(p < alpha, np.where(p < alpha / policy.normality_critical_divisor, 3, 2), 0)
    code = np.where((n >= policy.clt_min_n) & (code > 0), code - 1, code)
    code = np.where((code == 3) & (p > policy.borderline_p), 2, code)
    return code if code.ndim else int(code)


def variance_severity_code(p, ratio, alpha: float, *, k_groups: int = 2, n_max=None, n_min=None,
                           policy: SeverityPolicy = DEFAULT_POLICY):
    """Severity code for a Brown-Forsythe p-value and a max/min variance ratio."""
    p = np.asarray(p, dtype=float)
    r = np.asarray(ratio, dtype=float)
    by_ratio = np.where(r > policy.variance_ratio_critical, 3, np.where(r > policy.variance_ratio_warning, 2, 1))
    code = np.where(p < alpha, by_ratio, 0)
    if k_groups > 2 and n_max is not None and n_min is not None:
        balanced = np.asarray(n_max) / np.asarray(n_min) <= policy.anova_balance_ratio
        code = np.where(balanced & (code == 3), 2, code)
    code = np.where((code == 3) & (p > policy.borderline_p), 2, code)
    return code if code.ndim else int(code)


# ---------------------------------------------------------------------------
# 2. Context and guarded diagnostics
# ---------------------------------------------------------------------------
class GuardianExecutionError(RuntimeError):
    """A selected procedure did not return a finite p-value."""


class UnboundDiagnosticError(RuntimeError):
    """A procedure needs a diagnostic that has not been bound to an existing validator."""


OUTCOME_TYPES = (None, "continuous", "ordinal", "count", "binary")


@dataclass(frozen=True)
class CheckContext:
    groups: Tuple[np.ndarray, ...]
    alpha: float = 0.05
    policy: SeverityPolicy = DEFAULT_POLICY
    unit_ids: Optional[Tuple[Tuple[Hashable, ...], ...]] = None  # one ID per observation, per group
    matched: bool = False               # declared: position i in every group is the same unit
    declared_independent: bool = False  # declared: every row is a different unit
    outcome_type: Optional[str] = None  # declared: continuous | ordinal | count | binary
    sequential: bool = False            # rows are in genuine time or sequence order
    mu0: float = 0.0                    # one-sample null value
    table: Optional[np.ndarray] = None  # contingency table for the categorical procedures
    check_assumptions: bool = True      # False: skip the distributional diagnostics only
    notes: Tuple[str, ...] = ()

    @property
    def sizes(self) -> Tuple[int, ...]:
        return tuple(int(g.size) for g in self.groups)

    def differences(self) -> np.ndarray:
        if len(self.groups) == 1:
            return self.groups[0] - self.mu0
        return self.groups[0] - self.groups[1]


def make_context(groups: Sequence[Any] = (), *, alpha: float = 0.05, unit_ids=None, matched: bool = False,
                 declared_independent: bool = False, outcome_type: Optional[str] = None,
                 sequential: bool = False, mu0: float = 0.0, table=None, check_assumptions: bool = True,
                 policy: SeverityPolicy = DEFAULT_POLICY) -> CheckContext:
    """Clean the input once, loudly. Diagnostics never see NaN or infinity.

    Whatever cannot be read as what it was declared to be is refused with GuardianInputError: it
    is not converted, flattened or skipped, and it does not surface as some other exception.
    """
    if outcome_type not in OUTCOME_TYPES:
        raise GuardianInputError(f"outcome_type must be one of {OUTCOME_TYPES[1:]}")
    if matched and declared_independent:
        raise GuardianInputError("declare the design as matched or the rows as independent, not both")
    if not isinstance(alpha, numbers.Real) or not 0.0 < alpha < 1.0:
        raise GuardianInputError("alpha must be a number between 0 and 1")
    arrays = []
    for i, g in enumerate(groups):
        try:
            a = np.asarray(g, dtype=float)
        except (TypeError, ValueError):
            raise GuardianInputError(f"group {i + 1} must be one column of numbers") from None
        # A column or a row vector is one column of numbers. A table is not: flattening it would
        # make one group of what the caller sent as several.
        if a.size != max(a.shape, default=0):
            raise GuardianInputError(f"group {i + 1} must be one column of numbers")
        arrays.append(a.ravel())
    notes: List[str] = []
    ids = None
    if unit_ids is not None:
        problem = "unit_ids must give exactly one identifier per observation in every group"
        try:
            ids = [None if isinstance(u, (str, bytes, Mapping)) else tuple(u) for u in unit_ids]
        except TypeError:
            raise GuardianInputError(problem) from None
        if len(ids) != len(arrays) or any(u is None or len(u) != a.size for u, a in zip(ids, arrays)):
            raise GuardianInputError(problem)
        for group_ids in ids:
            for identifier in group_ids:
                # An identifier says which unit a row is. One that is missing, or that cannot be
                # compared with another, does not say it.
                missing = identifier is None or (isinstance(identifier, numbers.Real) and identifier != identifier)
                if missing or isinstance(identifier, (list, dict, set, np.ndarray)):
                    raise GuardianInputError("every identifier in unit_ids must be a text or a number; "
                                             "none may be missing")
    if any(np.isinf(a).any() for a in arrays):
        raise GuardianInputError("infinite values in the data; no assumption can be assessed")
    if matched:
        if len(arrays) < 2 or len({a.size for a in arrays}) != 1:
            raise GuardianInputError("a matched design needs two or more groups of equal length")
        keep = np.all([np.isfinite(a) for a in arrays], axis=0)
        if not keep.all():
            notes.append(f"{int((~keep).sum())} unit(s) with a missing value were removed")
            arrays = [a[keep] for a in arrays]
            if ids is not None:
                ids = [tuple(u for u, k in zip(group_ids, keep) if k) for group_ids in ids]
    else:
        for i, a in enumerate(arrays):
            keep = np.isfinite(a)
            if not keep.all():
                notes.append(f"{int((~keep).sum())} missing value(s) were removed from group {i + 1}")
                arrays[i] = a[keep]
                if ids is not None:
                    ids[i] = tuple(u for u, k in zip(ids[i], keep) if k)
    for i, a in enumerate(arrays):
        if a.size < 2:
            raise GuardianInputError(f"group {i + 1} has {a.size} usable observation(s); at least 2 are required")
    # No variation anywhere: no test statistic is defined and nothing can be assessed. Refuse, as
    # GuardianCore._require_checkable_data already does for n < 2. (All 5s against all 7s used
    # to return can_proceed = True with a confidence score of 1.0.)
    if matched and len(arrays) == 2:
        if np.ptp(arrays[0] - arrays[1]) == 0:
            raise GuardianInputError("every within-pair difference is identical; there is no variation to test")
    elif arrays and all(np.ptp(a) == 0 for a in arrays):
        raise GuardianInputError("every group is constant; there is no within-group variation to test")
    tab = None
    if table is not None:
        try:
            tab = np.asarray(table, dtype=float)
        except (TypeError, ValueError):
            raise GuardianInputError("a contingency table must be 2-D, at least 2 x 2, finite and "
                                     "non-negative") from None
        if tab.ndim != 2 or min(tab.shape) < 2 or not np.isfinite(tab).all() or (tab < 0).any():
            raise GuardianInputError("a contingency table must be 2-D, at least 2 x 2, finite and non-negative")
    if not arrays and tab is None:
        raise GuardianInputError("no data to validate")
    return CheckContext(groups=tuple(arrays), alpha=alpha, policy=policy,
                        unit_ids=None if ids is None else tuple(ids), matched=matched,
                        declared_independent=declared_independent, outcome_type=outcome_type,
                        sequential=sequential, mu0=mu0, table=tab, check_assumptions=bool(check_assumptions),
                        notes=tuple(notes))


def _not_evaluable(assumption: str, diagnostic: str, reason: Reason, message: str, **details) -> CheckOutcome:
    return CheckOutcome(assumption, diagnostic, Status.NOT_EVALUABLE, reason=reason, message=message, details=details)


def _normality_guard(x: np.ndarray, policy: SeverityPolicy) -> Optional[Tuple[Reason, str]]:
    """Guard the INPUT. Do not rely on what scipy returns for degenerate data:
    shapiro on a constant sample gives (1.0, 1.0) on scipy 1.17 and (nan, nan) on
    1.18, and W = 0.75 with p = 0 for a triplicate that contains one tie."""
    if x.size < policy.min_n_normality:
        return Reason.TOO_FEW_OBSERVATIONS, f"n = {x.size} is below {policy.min_n_normality}"
    if np.ptp(x) == 0:
        return Reason.ZERO_VARIANCE, "all values are identical"
    if np.unique(x).size < policy.min_distinct_normality:
        return Reason.HEAVILY_TIED, f"only {np.unique(x).size} distinct values"
    return None


def _shapiro(x: np.ndarray) -> Tuple[float, float]:
    """The normality statistic and its p-value: Shapiro-Wilk, and above 5,000 observations the
    Anderson-Darling statistic with a continuous p-value, as NormalityValidator has always done
    (SciPy's Shapiro-Wilk p-value is not reliable there)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if x.size > 5000:
            from core.utils.anderson_darling import anderson_pvalue_continuous

            statistic = float(stats.anderson(x, dist="norm").statistic)
            return statistic, float(anderson_pvalue_continuous(statistic, x.size))
        w, p = stats.shapiro(x)
    return float(w), float(p)


def _normality_outcome(assumption: str, samples: Sequence[np.ndarray], labels: Sequence[str],
                       ctx: CheckContext, n_for_grading: Optional[int] = None) -> CheckOutcome:
    diagnostic = "Shapiro-Wilk"
    per_sample: Dict[str, Any] = {}
    evaluable: List[Tuple[float, float, str]] = []
    blocked: List[Tuple[Reason, str, str]] = []
    for x, label in zip(samples, labels):
        guard = _normality_guard(x, ctx.policy)
        if guard is not None:
            blocked.append((guard[0], guard[1], label))
            per_sample[label] = {"status": "not_evaluable", "reason": guard[0].value}
            continue
        try:
            w, p = _shapiro(x)
        except Exception as exc:  # a diagnostic that raises has not passed
            blocked.append((Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}", label))
            per_sample[label] = {"status": "not_evaluable", "reason": Reason.DIAGNOSTIC_ERROR.value}
            continue
        if not (math.isfinite(w) and math.isfinite(p)):
            blocked.append((Reason.NON_FINITE_RESULT, "Shapiro-Wilk returned a non-finite value", label))
            per_sample[label] = {"status": "not_evaluable", "reason": Reason.NON_FINITE_RESULT.value}
            continue
        evaluable.append((p, w, label))
        per_sample[label] = {"status": "assessed", "p_value": p, "statistic": w, "n": int(x.size)}
    # The n that decides the large-sample downgrade is the number of independent units, which is
    # not the length of the vector tested when that vector holds model residuals.
    n_min = min(int(x.size) for x in samples) if n_for_grading is None else int(n_for_grading)
    details = {"per_sample": per_sample, "n_min": n_min}
    code = 0
    if evaluable:
        p_min, w_at_min, worst = min(evaluable)
        code = normality_severity_code(p_min, n_min, ctx.alpha, ctx.policy)
    # Precedence: critical violation > not evaluable > lesser violation > satisfied.
    if code == 3 or (code > 0 and not blocked):
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity=SEVERITIES[code], p_value=p_min,
            statistic=w_at_min, details=details,
            message=f"Normality rejected in {worst} (W = {w_at_min:.4f}, p = {p_min:.3g}); smallest n = {n_min}.",
            recommendation="Consider a transformation, or a rank-based test if a rank-based question is acceptable.")
    if blocked:
        reason, why, label = blocked[0]
        return _not_evaluable(assumption, diagnostic, reason,
                              f"Normality was not assessed for {label}: {why}.", **details)
    p_min, w_at_min, _ = min(evaluable)
    return CheckOutcome(assumption, diagnostic, Status.SATISFIED, p_value=p_min, statistic=w_at_min, details=details)


def diag_normality_per_group(ctx: CheckContext) -> CheckOutcome:
    labels = [f"group {i + 1}" for i in range(len(ctx.groups))]
    return _normality_outcome("normality", ctx.groups, labels, ctx)


def diag_normality_of_differences(ctx: CheckContext) -> CheckOutcome:
    return _normality_outcome("normality_of_differences", [ctx.differences()], ["the differences"], ctx)


def block_residuals(ctx: CheckContext) -> np.ndarray:
    """Residuals of the unit + condition model for a complete-block design (units x conditions)."""
    y = np.column_stack(ctx.groups)
    return y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + y.mean()


def diag_normality_of_block_residuals(ctx: CheckContext) -> CheckOutcome:
    """Repeated-measures ANOVA: normality is assessed on the residuals, not on the raw columns,
    and graded by the number of units."""
    residuals = block_residuals(ctx).ravel()
    pooled = np.concatenate(ctx.groups)
    if not float((residuals ** 2).sum()) > 1e-12 * float(((pooled - pooled.mean()) ** 2).sum()):
        # Guard the input: Shapiro-Wilk on rounding noise returns a p-value that means nothing.
        return _not_evaluable("normality_of_residuals", "Shapiro-Wilk", Reason.ZERO_VARIANCE,
                              "Normality of the residuals was not assessed: the conditions differ by the same "
                              "amount in every unit, so there is no residual variation.")
    return _normality_outcome("normality_of_residuals", [residuals],
                              ["the residuals of the unit + condition model"], ctx,
                              n_for_grading=int(ctx.groups[0].size))


def diag_equal_variance(ctx: CheckContext) -> CheckOutcome:
    assumption, diagnostic = "equal_variance", "Brown-Forsythe (median-centred Levene)"
    groups, sizes = ctx.groups, ctx.sizes
    if len(groups) < 2:
        return CheckOutcome(assumption, diagnostic, Status.NOT_APPLICABLE, message="Fewer than two groups.")
    if min(sizes) < ctx.policy.min_n_variance:
        # At n = 2 the absolute deviations from the median are equal within a group, so the
        # statistic is infinite and p = 0 whenever the two spreads differ at all.
        return _not_evaluable(assumption, diagnostic, Reason.TOO_FEW_OBSERVATIONS,
                              f"Equality of variances was not assessed: smallest group has n = {min(sizes)}.")
    variances = [float(np.var(g, ddof=1)) for g in groups]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            f, p = stats.levene(*groups, center="median")
        f, p = float(f), float(p)
    except Exception as exc:
        return _not_evaluable(assumption, diagnostic, Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}")
    if not (math.isfinite(f) and math.isfinite(p)):
        return _not_evaluable(assumption, diagnostic, Reason.NON_FINITE_RESULT,
                              "The variance test returned a non-finite value.")
    ratio = math.inf if min(variances) == 0 else max(variances) / min(variances)
    code = variance_severity_code(p, ratio, ctx.alpha, k_groups=len(groups), n_max=max(sizes),
                                  n_min=min(sizes), policy=ctx.policy)
    details = {"variance_ratio": None if math.isinf(ratio) else ratio,
               "a_group_is_constant": math.isinf(ratio), "variances": variances, "sizes": list(sizes)}
    if code == 0:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, p_value=p, statistic=f, details=details)
    shown = "infinite (one group is constant)" if math.isinf(ratio) else f"{ratio:.2f}"
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity=SEVERITIES[code], p_value=p,
                        statistic=f, details=details, message=f"Variances differ (ratio {shown}, p = {p:.3g}).")


def unit_structure(unit_ids: Sequence[Sequence[Hashable]]) -> Dict[str, Any]:
    """Describe how observations map onto units. Pure bookkeeping, no statistics."""
    per_group = [dict() for _ in unit_ids]
    for g, ids in enumerate(unit_ids):
        for u in ids:
            per_group[g][u] = per_group[g].get(u, 0) + 1
    all_units = set().union(*[set(d) for d in per_group]) if per_group else set()
    repeated_within = [u for u in all_units if any(d.get(u, 0) > 1 for d in per_group)]
    in_several = [u for u in all_units if sum(u in d for d in per_group) > 1]
    totals = {u: sum(d.get(u, 0) for d in per_group) for u in all_units}
    return {
        "n_observations": int(sum(len(i) for i in unit_ids)),
        "n_units": len(all_units),
        "n_units_with_several_observations": int(sum(1 for v in totals.values() if v > 1)),
        "max_observations_per_unit": int(max(totals.values())) if totals else 0,
        "n_units_repeated_within_a_group": len(repeated_within),
        "n_units_in_several_groups": len(in_several),
        "complete_blocks": (len(unit_ids) >= 2 and not repeated_within
                            and all(set(d) == set(per_group[0]) for d in per_group)),
        "aggregation_possible": bool(repeated_within) and not in_several,
    }


def _design_conflict(ctx: CheckContext, assumption: str, diagnostic: str) -> Optional[CheckOutcome]:
    """A declaration and the identifiers that disagree, for a comparison of groups.

    The description of the design contradicts itself, so no test fits it and none is named:
    Guardian does not choose which of the two statements to believe. The user corrects the
    description, and the request is then judged against a design that says one thing.
    """
    if ctx.unit_ids is None or len(ctx.groups) < 2:
        return None
    s = unit_structure(ctx.unit_ids)
    if ctx.declared_independent and s["n_units_with_several_observations"]:
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details={**s, "conflict": True},
            message=(f"The rows were declared independent, but {s['n_units_with_several_observations']} of the "
                     f"{s['n_units']} units in the identifiers appear more than once."),
            recommendation="If the same units were measured more than once, remove the declaration. If the "
                           "identifiers were reused for different units, give every unit its own identifier or "
                           "leave the identifiers out.")
    first = tuple(ctx.unit_ids[0])
    if ctx.matched and (len(set(first)) != len(first) or any(tuple(g) != first for g in ctx.unit_ids)):
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details={**s, "conflict": True},
            message="The design was declared as matched, but the identifiers do not line up row by row across "
                    "the groups.",
            recommendation="Remove the declaration to have the rows aligned by identifier, or correct the "
                           "identifiers.")
    return None


def diag_unit_independence(ctx: CheckContext) -> CheckOutcome:
    """Independence of observations, from the declared design.

    Dependence cannot be read off the numbers. Without a declaration the
    outcome is NOT_EVALUABLE, never 'not applicable': the report says that
    independence was not assessed. Whether that stops the analysis is decision
    SeverityPolicy.require_declared_unit (strict by default).
    """
    assumption, diagnostic = "unit_independence", "Unit of analysis (declared design)"
    conflict = _design_conflict(ctx, assumption, diagnostic)
    if conflict is not None:
        return conflict
    if ctx.matched:
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={"redirect": "blocked", "basis": "declared"},
                            message="The design was declared as matched, and this test assumes independent groups.")
    if ctx.unit_ids is None:
        if ctx.declared_independent:
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"},
                                message="Independence was declared by the user; it was not verified.")
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "Independence was not assessed: no subject or sample identifier was supplied "
                              "and the rows were not declared independent.")
    s = unit_structure(ctx.unit_ids)
    if s["n_units_with_several_observations"] == 0:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={**s, "basis": "identifiers"},
                            message=f"{s['n_observations']} observations from {s['n_units']} distinct units.")
    summary = (f"{s['n_observations']} observations come from {s['n_units']} units; "
               f"{s['n_units_with_several_observations']} units contribute more than one "
               f"(maximum {s['max_observations_per_unit']}); "
               f"{s['n_units_in_several_groups']} appear in more than one group.")
    if s["complete_blocks"]:
        # The test asked for assumes independent groups, and the identifiers pair the groups up.
        # Identifiers that repeat between groups may be the same units, or labels that were reused
        # ("replicate 1" in each condition). Guardian cannot know which, so nothing runs and both
        # ways out are named.
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={**s, "redirect": "blocked", "basis": "identifiers"},
                            message=summary + " Every unit appears exactly once in each group.",
                            recommendation="If the identifiers only repeat between groups and the units are "
                                           "different, give every unit its own identifier, or leave the "
                                           "identifiers out and declare the rows independent.")
    advice = ("Reduce the data to one value per unit (aggregate_by_unit) and say what that discards, or use "
              "a model with the unit as a random or blocking factor." if s["aggregation_possible"] else
              "Use a model with the unit as a random or blocking factor; some units appear in more than one "
              "group, so per-unit averaging does not remove the dependence.")
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical", details=s,
                        message=summary + " Observations are not independent.", recommendation=advice)


def diag_row_independence(ctx: CheckContext) -> CheckOutcome:
    """Independence of the rows, for procedures in which one row is one unit:
    one-sample tests, correlation, regression and contingency tables.

    Settled by the same two inputs as the group comparisons: one identifier per
    row, or a declaration. A contingency table carries no identifiers, so it can
    only be declared. Without either the outcome is NOT_EVALUABLE, and under the
    strict policy the analysis does not run.
    """
    assumption, diagnostic = "independence", "Unit of analysis (declared design)"
    if ctx.unit_ids:
        rows = tuple(ctx.unit_ids[0])
        if any(tuple(g) != rows for g in ctx.unit_ids[1:]):
            return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                                message="The identifiers of the variables do not line up row by row.",
                                recommendation="Give one identifier per row, the same for every variable.")
        counts: Dict[Hashable, int] = {}
        for u in rows:
            counts[u] = counts.get(u, 0) + 1
        repeated = sum(1 for c in counts.values() if c > 1)
        details = {"n_observations": len(rows), "n_units": len(counts),
                   "n_units_with_several_observations": repeated,
                   "max_observations_per_unit": max(counts.values())}
        if repeated == 0:
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={**details, "basis": "identifiers"},
                                message=f"{len(rows)} rows from {len(counts)} distinct units.")
        also = " The rows were also declared independent; the identifiers contradict that." \
            if ctx.declared_independent else ""
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details=details,
            message=(f"{len(rows)} rows come from {len(counts)} units; {repeated} units contribute more than "
                     f"one row (maximum {max(counts.values())}). Rows are not independent." + also),
            recommendation="Reduce the data to one row per unit and say what that discards, or use a model "
                           "with the unit as a random factor.")
    if ctx.declared_independent:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"},
                            message="Independence was declared by the user; it was not verified.")
    return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                          "Independence was not assessed: no subject or sample identifier was supplied "
                          "and the rows were not declared independent.")


def diag_matching_complete(ctx: CheckContext) -> CheckOutcome:
    """The unit of analysis of a paired or blocked test: the same units under every condition.

    Settled by a declaration (row i is the same unit in every group) or by identifiers that form
    complete blocks (the router aligns the rows by identifier). Rows declared independent, or
    identifiers that never repeat, describe independent groups: the test stops and the
    independent-groups test is named, the mirror image of diag_unit_independence.
    """
    assumption, diagnostic = "matching_complete", "Matching (declared design)"
    if len(ctx.groups) == 1:
        # One-sample use of a matched-family test (signed-rank or sign test on one column): there is
        # nothing to match, and the unit of analysis is settled by the one-row-per-unit rule.
        return diag_row_independence(ctx)
    conflict = _design_conflict(ctx, assumption, diagnostic)
    if conflict is not None:
        return conflict
    if ctx.matched:
        if ctx.unit_ids is None:
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"},
                                message="Matching was declared by the user; it was not verified.")
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "identifiers"},
                            message=f"{len(ctx.unit_ids[0])} complete units.")
    if ctx.unit_ids is None:
        if ctx.declared_independent:
            return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                                details={"redirect": "independent", "basis": "declared"},
                                message="The rows were declared independent, and this test compares the "
                                        "same units under every condition.")
        # Nothing declared and nothing supplied: a missing declaration, not an observed violation.
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "Matching was not assessed: the design was not declared as matched and no "
                              "identifiers were supplied.")
    s = unit_structure(ctx.unit_ids)
    if s["n_units_with_several_observations"] == 0:
        # Every identifier appears once. Either the groups hold different units, or the rows were
        # labelled per sample ("S1_before", "S1_after") instead of per unit. Guardian cannot know.
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={**s, "redirect": "independent", "basis": "identifiers"},
                            message=(f"{s['n_observations']} observations come from {s['n_units']} units: "
                                     "no unit appears in more than one group, and this test compares the "
                                     "same units under every condition."),
                            recommendation="If the same units were measured in every group, give each unit "
                                           "the same identifier in every group, or leave the identifiers "
                                           "out and declare the design as matched.")
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical", details=s,
                        message="A paired or blocked test was requested, but the identifiers do not form "
                                "complete blocks: the same units do not appear exactly once in every group.",
                        recommendation="Use a model with the unit as a random or blocking factor.")


def diag_outcome_type(ctx: CheckContext) -> CheckOutcome:
    """Declared outcome type. A declaration, not a test of the data. A declared type that
    contradicts a test of means stops it; for an ordinal outcome the rank test is named."""
    assumption, diagnostic = "outcome_type", "Outcome type (declared)"
    kind = ctx.outcome_type
    if kind is None:
        pooled = np.concatenate(ctx.groups)
        hint = ""
        if np.unique(pooled).size == 2:
            hint = " The data take two values only; if the outcome is binary, declare it."
        elif np.all(pooled >= 0) and np.all(pooled == np.round(pooled)):
            hint = " All values are non-negative whole numbers; if they are counts, declare it."
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "The outcome type was not declared; it is treated as continuous." + hint)
    if kind == "continuous":
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"})
    if kind == "ordinal":
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={"redirect": "rank"},
                            message="The outcome was declared ordinal, and a test of means needs an "
                                    "interval scale.")
    advice = {"count": "Use a count model (for sequencing counts a negative binomial model such as edgeR or "
                       "DESeq2; otherwise Poisson or negative binomial regression).",
              "binary": "Use a test for proportions (chi-square or Fisher's exact test on the 2 x 2 table)."}
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        message=f"The outcome was declared as {kind}; a test of means does not apply.",
                        recommendation=advice[kind])


def min_attainable_p_mann_whitney(n1: int, n2: int) -> float:
    """Smallest two-sided exact p-value a Mann-Whitney test can return (no ties)."""
    return min(1.0, 2.0 / math.comb(n1 + n2, n1))


def min_attainable_p_signed_rank(n_nonzero: int) -> float:
    """Smallest two-sided exact p-value of the Wilcoxon signed-rank and sign tests."""
    return min(1.0, 2.0 / 2 ** n_nonzero) if n_nonzero > 0 else 1.0


def _resolution_outcome(p_floor: float, alpha: float, what: str) -> CheckOutcome:
    assumption, diagnostic = "rank_resolution", "Smallest attainable exact p-value"
    if p_floor <= alpha:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, statistic=p_floor)
    return CheckOutcome(
        assumption, diagnostic, Status.VIOLATED, severity="critical", statistic=p_floor,
        message=(f"With {what} the smallest p-value this test can return is {p_floor:.3g}, above "
                 f"alpha = {alpha:g}. It cannot reject at this sample size."))


def diag_rank_resolution_two_sample(ctx: CheckContext) -> CheckOutcome:
    n1, n2 = ctx.sizes[:2]
    return _resolution_outcome(min_attainable_p_mann_whitney(n1, n2), ctx.alpha, f"n = {n1} and {n2}")


def diag_rank_resolution_paired(ctx: CheckContext) -> CheckOutcome:
    n = int(np.count_nonzero(ctx.differences()))
    return _resolution_outcome(min_attainable_p_signed_rank(n), ctx.alpha, f"{n} non-zero difference(s)")


def diag_expected_frequencies(ctx: CheckContext) -> CheckOutcome:
    """Cochran's rule: an accuracy condition of the chi-square APPROXIMATION only."""
    assumption, diagnostic = "expected_frequencies", "Cochran's expected-frequency rule"
    if ctx.table is None:
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "No contingency table was declared, so expected counts were not computed.")
    if ctx.table.sum() <= 0:
        return _not_evaluable(assumption, diagnostic, Reason.ZERO_VARIANCE, "The table is empty.")
    t = ctx.table
    expected = t.sum(axis=1, keepdims=True) @ t.sum(axis=0, keepdims=True) / t.sum()
    smallest, share_below_5 = float(expected.min()), float((expected < 5).mean())
    details = {"min_expected": smallest, "share_below_5": share_below_5}
    if smallest < 1 or (t.shape == (2, 2) and smallest < 5):
        severity = "critical"
    elif share_below_5 > 0.20:
        severity = "warning"
    else:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, statistic=smallest, details=details)
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity=severity, statistic=smallest,
                        details=details, message=f"Smallest expected count is {smallest:.2f}.",
                        recommendation="Collapse sparse categories, or use an exact or Monte Carlo test.")


def diag_table_is_2x2(ctx: CheckContext) -> CheckOutcome:
    assumption, diagnostic = "table_is_2x2", "Table shape"
    if ctx.table is None:
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED, "No table was declared.")
    if ctx.table.shape == (2, 2):
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED)
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        message=f"Fisher's exact test is implemented for 2 x 2 tables; this one is "
                                f"{ctx.table.shape[0]} x {ctx.table.shape[1]}.",
                        recommendation="Collapse sparse categories, or use an exact or Monte Carlo test.")


DIAGNOSTICS: Dict[str, Callable[[CheckContext], CheckOutcome]] = {
    "unit_independence": diag_unit_independence,
    "row_independence": diag_row_independence,
    "matching_complete": diag_matching_complete,
    "outcome_type": diag_outcome_type,
    "normality_per_group": diag_normality_per_group,
    "normality_of_differences": diag_normality_of_differences,
    "normality_of_block_residuals": diag_normality_of_block_residuals,
    "equal_variance": diag_equal_variance,
    "rank_resolution_two_sample": diag_rank_resolution_two_sample,
    "rank_resolution_paired": diag_rank_resolution_paired,
    "expected_frequencies": diag_expected_frequencies,
    "table_is_2x2": diag_table_is_2x2,
}

# Checks that already exist as validators in guardian_core.py. The registry
# names them; bind them at start-up with bridge_legacy_validator.
EXTERNAL_DIAGNOSTICS: Dict[str, str] = {
    "outliers": "OutlierDetector",
    "outliers_of_differences": "OutlierDetector on the paired differences",
    "outliers_of_residuals": "OutlierDetector on the residuals of the unit + condition model",
    "similar_shapes": "SimilarShapesValidator",
    "linearity": "LinearityValidator",
    "homoscedasticity": "HomoscedasticityValidator",
    "residual_normality": "NormalityValidator on the model residuals (today it runs on raw x and y)",
    "serial_independence": "IndependenceValidator (lag-1, sequential data only)",
}


def bridge_legacy_validator(assumption: str, validator: Any, *, on_differences: bool = False,
                            on_block_residuals: bool = False,
                            not_applicable_reason: Optional[Reason] = None,
                            ) -> Callable[[CheckContext], CheckOutcome]:
    """Turn an existing validator object into a registry diagnostic."""
    def run(ctx: CheckContext) -> CheckOutcome:
        arrays = ([ctx.differences()] if on_differences else
                  [block_residuals(ctx).ravel()] if on_block_residuals else list(ctx.groups))
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = validator.validate(arrays, ctx.alpha)
        except Exception as exc:
            return _not_evaluable(assumption, type(validator).__name__, Reason.DIAGNOSTIC_ERROR,
                                  f"{type(exc).__name__}: {exc}")
        return outcome_from_legacy(assumption, result, not_applicable_reason=not_applicable_reason)
    return run


def aggregate_by_unit(ctx: CheckContext) -> CheckContext:
    """One mean per unit per group. Offered, never applied silently: it discards
    the within-unit replication. Refused when a unit sits in more than one group."""
    if ctx.unit_ids is None or not unit_structure(ctx.unit_ids)["aggregation_possible"]:
        raise GuardianInputError("per-unit aggregation applies only to units repeated within a single group")
    groups, ids = [], []
    for values, units in zip(ctx.groups, ctx.unit_ids):
        order = list(dict.fromkeys(units))
        groups.append(np.array([values[np.array([u == k for u in units])].mean() for k in order]))
        ids.append(tuple(order))
    note = f"{sum(ctx.sizes)} observations were averaged to {sum(g.size for g in groups)} per-unit means"
    return replace(ctx, groups=tuple(groups), unit_ids=tuple(ids), notes=ctx.notes + (note,))


# ---------------------------------------------------------------------------
# 3. What each design family is defined on
# ---------------------------------------------------------------------------
def _equal_length(c: CheckContext, at_least: int) -> bool:
    return len(c.groups) >= at_least and len(set(c.sizes)) == 1


# What each design family is defined on. A request that does not fit is refused before any
# assumption is assessed: nothing can be said about a chi-square test that was given no table.
INPUT_SHAPE: Dict[str, Tuple[Callable[[CheckContext], bool], str]] = {
    "two_independent": (lambda c: len(c.groups) == 2, "two groups of observations"),
    "k_independent": (lambda c: len(c.groups) >= 2, "two or more groups of observations"),
    "one_sample": (lambda c: len(c.groups) == 1, "one group of observations"),
    "matched": (lambda c: len(c.groups) == 1 or (len(c.groups) == 2 and _equal_length(c, 2)),
                "one column of values, or two columns of equal length measured on the same units"),
    "blocked": (lambda c: _equal_length(c, 3), "three or more conditions of equal length measured on the same units"),
    "correlation": (lambda c: len(c.groups) == 2 and _equal_length(c, 2), "two variables of equal length"),
    "regression": (lambda c: _equal_length(c, 2), "an outcome and one or more predictors of equal length"),
    "contingency": (lambda c: c.table is not None, "a contingency table of counts"),
}


def _input_problem(spec: ProcedureSpec, ctx: CheckContext) -> Optional[str]:
    fits, needs = INPUT_SHAPE[spec.family]
    if fits(ctx):
        return None
    sizes = ", ".join(str(n) for n in ctx.sizes)
    given = (f"{len(ctx.groups)} group(s) of observations (n = {sizes})" if ctx.groups else
             "a contingency table and no observations" if ctx.table is not None else "no data")
    return f"This test needs {needs}. It was given {given}."


# The sentence for each family is the registry's (procedures.FAMILIES); the two are one text.
assert {family: needs for family, (_fits, needs) in INPUT_SHAPE.items()} == FAMILIES


def ruleset_hash(registry: Mapping[str, ProcedureSpec] = REGISTRY, policy: SeverityPolicy = DEFAULT_POLICY) -> str:
    """Short fingerprint of the routing rules. Stamp it on every result and in the paper."""
    payload = {
        "policy": {k: getattr(policy, k) for k in sorted(policy.__dataclass_fields__)},
        "registry": {s.key: [s.blocked_counterpart, s.independent_counterpart, s.rank_counterpart, s.compares] + [
            (a.name, a.diagnostic, a.kind, a.on_violation, a.alternative, a.gate_at) for a in s.assumptions]
            for s in sorted(registry.values(), key=lambda s: s.key)},
        "two_condition_form": dict(sorted(TWO_CONDITION_FORM.items())),
        "one_sample_form": dict(sorted(ONE_SAMPLE_FORM.items())),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 4. Router
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TraceStep:
    procedure: str
    outcomes: Tuple[CheckOutcome, ...]
    actions: Tuple[str, ...]   # one per outcome: ok | inform | warn | unverified | not_assessed | stop | reroute
    verdict: str               # "selected" | "left" | "stopped"
    because: str = ""


@dataclass(frozen=True)
class Decision:
    """What Guardian will run, and what it found.

    status
      clear       the procedure runs; EVERY assumption of the procedure was
                  assessed and none was violated
      caveats     the procedure runs; at least one assumption was assessed and
                  violated (other assumptions may also be unassessed: see
                  `not_checked`)
      unverified  the procedure runs; nothing was found violated, but at least
                  one assumption was not assessed: it could not be computed on
                  these data (too few observations, zero variance, ties), it
                  was not declared (outcome type; the unit of analysis under
                  the scoped policy), or Guardian has no check for it
      blocked     nothing runs: the unit of analysis is not settled, the declared
                  design or outcome type contradicts the requested test, the
                  input does not fit the test, or the test is not usable on
                  this table. `recommendations` then names the test to request.

    The test that runs is the test that was requested. The one exception is an
    exact computation of the same hypothesis in place of a failed approximation
    (Fisher's exact test for chi-square on a sparse 2 x 2 table); `rerouted`
    is True only then.

    One rule covers the three summary fields (`status`, `assumptions_satisfied`,
    `confidence_score`): nothing is reported as satisfied, clear or scored unless
    it was assessed. `not_assessed` holds the messages for the assumptions that no
    data could settle; `not_checked` names every unassessed assumption, whatever
    the reason. A procedure with an assumption Guardian has no check for
    (Wilcoxon signed-rank, Spearman, Kendall) is therefore never 'clear'. Word
    that state neutrally in the interface ("Guardian checks 2 of the 3
    assumptions of this test"): it describes Guardian, not the user's data.
    """
    requested: str
    selected: Optional[str]
    status: str
    estimand: Optional[str]
    caveats: Tuple[str, ...]
    not_assessed: Tuple[str, ...]
    recommendations: Tuple[Tuple[str, str], ...]   # (procedure key, why it was named)
    # Assumptions with a critical-grade finding. They are shown first, next to the result and in
    # every export. There is no acknowledgement step: the interface and the API behave the same.
    critical_findings: Tuple[str, ...]
    trace: Tuple[TraceStep, ...]
    ruleset: str
    # What was asked, for the record. With the switch off, a procedure that has distributional
    # checks is never 'clear'. A procedure that has none (sign test, Friedman, chi-square,
    # Fisher's exact) is not affected by the switch, and this field is the only trace of it.
    check_assumptions: bool = True

    @property
    def rerouted(self) -> bool:
        return self.selected is not None and self.selected != self.requested

    @property
    def notes(self) -> Tuple[str, ...]:
        """Everything the user is shown next to the result."""
        out = list(self.caveats)
        out.extend(f"Not assessed: {m}" for m in self.not_assessed)
        return tuple(out)

    # ---- fields the existing API consumers read ----
    @property
    def can_proceed(self) -> bool:
        """True only when the REQUESTED test is the one that runs."""
        return self.status != "blocked" and self.selected == self.requested

    @property
    def violated(self) -> Tuple[str, ...]:
        """Assumptions of the last procedure considered that were assessed and violated.
        A check reported for information only (equal variances under Welch) is not one."""
        if not self.trace:
            return ()
        last = self.trace[-1]
        return tuple(o.assumption for o, act in zip(last.outcomes, last.actions)
                     if o.status is Status.VIOLATED and act in ("warn", "stop", "reroute"))

    @property
    def not_checked(self) -> Tuple[str, ...]:
        """Assumptions of the last procedure considered that were NOT assessed, whatever the
        reason: no diagnostic, no declaration, or not computable on these data."""
        if not self.trace:
            return ()
        last = self.trace[-1]
        return tuple(o.assumption for o, act in zip(last.outcomes, last.actions)
                     if o.status is Status.NOT_EVALUABLE and act != "inform")

    @property
    def assumptions_satisfied(self) -> Optional[bool]:
        """True only when the procedure runs, every assumption was assessed and none was violated.
        False when an assessed assumption was violated, at any severity.
        None otherwise: something was not assessed, or nothing ran and nothing was found violated."""
        if not self.trace:
            return None
        if self.violated:
            return False
        if self.not_checked or self.selected is None:
            return None
        return True

    @property
    def confidence_score(self) -> Optional[float]:
        """The existing display heuristic. None unless the procedure runs and every one of its
        assumptions was assessed: a score over part of the checks would be unearned."""
        if self.status == "blocked" or not self.trace or self.not_checked:
            return None
        weights = {"critical": 3.0, "warning": 2.0, "minor": 1.0}
        last = self.trace[-1]
        found = [o for o, act in zip(last.outcomes, last.actions) if act == "warn"]
        if not found:
            return 1.0
        return round(max(0.0, 1 - sum(weights[o.severity] for o in found) / (len(found) * 3.0 * 1.2)), 3)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe form for the API."""
        return {
            "requested": self.requested, "selected": self.selected, "status": self.status,
            "rerouted": self.rerouted, "estimand": self.estimand,
            "can_proceed": self.can_proceed, "assumptions_satisfied": self.assumptions_satisfied,
            "confidence_score": self.confidence_score,
            "violated": list(self.violated), "not_checked": list(self.not_checked), "notes": list(self.notes),
            "recommendations": [{"procedure": k, "because": why} for k, why in self.recommendations],
            "critical_findings": list(self.critical_findings), "ruleset": self.ruleset,
            "check_assumptions": self.check_assumptions,
            "trace": [{
                "procedure": t.procedure, "verdict": t.verdict, "because": t.because,
                "checks": [{
                    "assumption": o.assumption, "diagnostic": o.diagnostic, "status": o.status.value,
                    "severity": o.severity, "p_value": o.p_value, "statistic": o.statistic,
                    "reason": None if o.reason is None else o.reason.value, "message": o.message,
                    "action": act,
                } for o, act in zip(t.outcomes, t.actions)],
            } for t in self.trace],
        }


def _evaluate_one(spec: ProcedureSpec, a: AssumptionSpec, ctx: CheckContext,
                  diagnostics: Mapping[str, Any]) -> CheckOutcome:
    if a.diagnostic is None:
        return _not_evaluable(a.name, "none", Reason.NO_DIAGNOSTIC,
                              f"{a.name.replace('_', ' ')}: Guardian has no check for this assumption.")
    if a.kind == "diagnosed" and not ctx.check_assumptions:
        # The declared and structural rules are not affected by the switch.
        return _not_evaluable(a.name, "switched off", Reason.SWITCHED_OFF,
                              f"{a.name.replace('_', ' ')}: assumption checks were switched off for this request.")
    outcome = diagnostics[a.diagnostic](ctx)
    return outcome if outcome.assumption == a.name else replace(outcome, assumption=a.name)


def _action(a: AssumptionSpec, o: CheckOutcome, policy: SeverityPolicy) -> str:
    """What one outcome does to the analysis.

    One rule in one function: a check that could not be evaluated is handled
    like a violation of the same assumption. It is never 'ok', and it is never
    stricter than the violation it stands in for.
    """
    if o.status in (Status.SATISFIED, Status.NOT_APPLICABLE):
        return "ok"
    if a.on_violation == "inform":
        return "inform"
    if o.status is Status.VIOLATED:
        return a.on_violation if o.code >= SEVERITY_CODE[a.gate_at] else "warn"
    if o.reason in (Reason.NO_DIAGNOSTIC, Reason.SWITCHED_OFF):
        return "not_assessed"
    if o.reason is Reason.DESIGN_NOT_DECLARED:
        # A matched test is defined on within-unit differences, so it never runs on pairs nobody
        # declared, under either policy. For the other unit rules the policy decides.
        strict = a.name == "matching_complete" or (policy.require_declared_unit and a.name in UNIT_OF_ANALYSIS)
        return "stop" if strict else "not_assessed"
    return "unverified" if a.on_violation == "warn" else "stop"


def _as_blocked(ctx: CheckContext) -> CheckContext:
    """Re-align every group to the unit order of the first (identifiers form complete blocks)."""
    if ctx.matched:
        return ctx
    first = ctx.unit_ids[0]
    groups = [ctx.groups[0]]
    for values, ids in zip(ctx.groups[1:], ctx.unit_ids[1:]):
        position = {u: i for i, u in enumerate(ids)}
        groups.append(values[np.array([position[u] for u in first])])
    return replace(ctx, groups=tuple(groups), unit_ids=tuple(first for _ in ctx.groups), matched=True,
                   declared_independent=False)


def _prepare(spec: ProcedureSpec, ctx: CheckContext) -> CheckContext:
    """A matched procedure asked for directly, with identifiers that form complete blocks: the rows
    are aligned by identifier. Not when the rows were also declared independent; that is a
    contradiction, and diag_matching_complete reports it."""
    if (spec.family in MATCHED_FAMILIES and not ctx.matched and not ctx.declared_independent
            and ctx.unit_ids is not None and len(ctx.groups) >= 2
            and unit_structure(ctx.unit_ids)["complete_blocks"]):
        return _as_blocked(ctx)
    return ctx


_COMMON_FIRST_WORDS = ("Paired", "Repeated-measures", "One-sample", "One-way", "Sign", "Chi-square", "Ordinary")


def _in_sentence(label: str) -> str:
    """A procedure label inside a sentence: 'the paired t-test', "Welch's ANOVA", 'the Friedman test'."""
    if label.split(" ", 1)[0] in _COMMON_FIRST_WORDS:
        label = label[0].lower() + label[1:]
    return label if "'s " in label else f"the {label}"


def _named_counterpart(spec: ProcedureSpec, o: CheckOutcome, ctx: CheckContext,
                       registry: Mapping[str, ProcedureSpec]) -> Tuple[Optional[str], str, CheckContext]:
    """The test a design or outcome-type stop names, the sentence that names it, and the context
    in which to try it. It is named, never run."""
    redirect, declared = o.details.get("redirect"), o.details.get("basis") == "declared"
    if redirect == "blocked":
        # With two groups the blocked test (three or more conditions) does not fit; its probe
        # stops on the number of groups and names its two-condition form, which is passed on.
        how = ("Request {label}, or remove the matched declaration." if declared
               else "If the same units were measured in every group, request {label}.")
        return spec.blocked_counterpart, how, _as_blocked(ctx)
    if redirect == "independent":
        how = ("Request {label}, or declare the design as matched." if declared
               else "If the groups hold different units, request {label}.")
        return spec.independent_counterpart, how, ctx
    if redirect == "rank":
        return (spec.rank_counterpart,
                "Request {label}, or declare the outcome continuous if the scale is to be treated as interval.", ctx)
    return None, "", ctx


def _require_bound(spec: ProcedureSpec, diagnostics: Mapping[str, Any]) -> None:
    """A diagnostic the procedure lists and nothing provides is a wiring error. It is raised on
    every request, whatever the data and the declarations, so it cannot hide behind a stop."""
    for a in spec.assumptions:
        if a.diagnostic is not None and a.diagnostic not in diagnostics:
            raise UnboundDiagnosticError(
                f"{spec.key} needs diagnostic {a.diagnostic!r} "
                f"({EXTERNAL_DIAGNOSTICS.get(a.diagnostic, 'unknown')}); bind it with bridge_legacy_validator")


def route(requested: str, ctx: CheckContext, *, registry: Mapping[str, ProcedureSpec] = REGISTRY,
          diagnostics: Mapping[str, Any] = DIAGNOSTICS, _seen: Tuple[str, ...] = (),
          _probe: bool = False) -> Decision:
    """Decide whether the requested procedure runs, from the declared design and the procedure's
    own assumptions. The requested procedure is the only one that can be selected, apart from an
    exact computation of the same hypothesis.

    `_seen` and `_probe` are internal. A probe answers one question, "would this test stop on
    this input?", and computes only what can stop it: the input shape and the assumptions whose
    violation stops or reroutes. In this registry those are the declared assumptions and the
    table rules, so a probe computes no distributional diagnostic. Every test is probed before
    it is named, and the exact test is probed before it replaces an approximation.
    """
    origin = resolve(requested, registry)
    current, seen, trace, caveats = origin, list(_seen), [], list(ctx.notes)
    rules = ruleset_hash(registry, ctx.policy)

    def decision(selected, status, estimand, not_assessed=(), recommendations=(), critical=()):
        return Decision(origin, selected, status, estimand, tuple(dict.fromkeys(caveats)), tuple(not_assessed),
                        tuple(recommendations), tuple(critical), tuple(trace), rules, ctx.check_assumptions)

    def probe(key, probe_ctx):
        return route(key, probe_ctx, registry=registry, diagnostics=diagnostics, _seen=tuple(seen), _probe=True)

    def named_after_probe(key, probe_ctx, reason):
        """The test to name: `key` if it would run on this input; otherwise whatever it names
        itself (an ordinal outcome, say); otherwise nothing."""
        if key is None or key in seen:
            return ()
        trial = probe(key, probe_ctx)
        return ((key, reason),) if trial.status != "blocked" else trial.recommendations

    def labels(recommendations):
        return " or ".join(_in_sentence(registry[k].label) for k, _ in recommendations)

    def stopped(spec, outcomes, actions, a, o):
        reason = o.message or f"{a.name.replace('_', ' ')} could not be evaluated"
        target, how, probe_ctx = _named_counterpart(spec, o, ctx, registry)
        recommendations = named_after_probe(target, probe_ctx, reason)
        said = " " + how.format(label=labels(recommendations)) if recommendations else ""
        trace.append(TraceStep(spec.key, outcomes, actions, "stopped", reason))
        caveats.append(f"{spec.label} does not run: {reason}{said} {o.recommendation}".strip())
        return decision(None, "blocked", None, recommendations=recommendations)

    while True:
        spec = registry[current]
        seen.append(current)
        _require_bound(spec, diagnostics)
        problem = _input_problem(spec, ctx)
        if problem is not None:   # nothing was assessed, so nothing is reported as assessed
            # The wrong number of groups for this test. The form for the number that was given is
            # named, after a probe like any other named test: a form named unchecked would not
            # run in about one case in five.
            form, count = ((TWO_CONDITION_FORM.get(spec.key), "two conditions") if len(ctx.groups) == 2 else
                           (ONE_SAMPLE_FORM.get(spec.key), "one sample") if len(ctx.groups) == 1 else (None, ""))
            recommendations = named_after_probe(form, ctx, problem)
            if recommendations:
                problem += f" For {count} request {labels(recommendations)}."
            trace.append(TraceStep(current, (), (), "stopped", problem))
            caveats.append(f"{spec.label} does not run: {problem}")
            return decision(None, "blocked", None, recommendations=recommendations)
        ctx = _prepare(spec, ctx)
        # The design gate. What was declared is settled first, in the order listed: the unit of
        # analysis, then the outcome type. Until it is, no diagnostic is computed from the data.
        # A check on rows whose pairing or independence nobody has stated says nothing, and an
        # undeclared request must give the same answer whatever the data look like.
        assessed: List[AssumptionSpec] = []
        outcomes_so_far: List[CheckOutcome] = []
        actions_so_far: List[str] = []
        for a in spec.assumptions:
            if a.kind != "declared":
                break
            o = _evaluate_one(spec, a, ctx, diagnostics)
            act = _action(a, o, ctx.policy)
            assessed.append(a)
            outcomes_so_far.append(o)
            actions_so_far.append(act)
            if act == "stop":
                return stopped(spec, tuple(outcomes_so_far), tuple(actions_so_far), a, o)
        for a in spec.assumptions[len(assessed):]:
            if _probe and a.on_violation not in ("stop", "reroute"):
                continue   # it cannot stop the test, so a probe does not compute it
            o = _evaluate_one(spec, a, ctx, diagnostics)
            assessed.append(a)
            outcomes_so_far.append(o)
            actions_so_far.append(_action(a, o, ctx.policy))
        outcomes, actions = tuple(outcomes_so_far), tuple(actions_so_far)
        hit = next(((a, o, act) for a, o, act in zip(assessed, outcomes, actions)
                    if act in ("stop", "reroute")), None)
        if hit is None:
            break
        a, o, act = hit
        if act == "reroute" and a.alternative not in seen:   # an approximation exit; nothing else reroutes
            # The exact computation replaces the approximation only where it can itself run
            # (Fisher's exact test: 2 x 2 tables). Otherwise the requested test stops with its own reason.
            if probe(a.alternative, ctx).status != "blocked":
                reason = o.message or f"{a.name.replace('_', ' ')} could not be evaluated"
                trace.append(TraceStep(current, outcomes, actions, "left", reason))
                caveats.append(f"{spec.label} was not used: {reason} {registry[a.alternative].label} is an "
                               "exact computation of the same hypothesis.")
                current = a.alternative
                continue
        return stopped(spec, outcomes, actions, a, o)

    if _probe:   # it would run; what it would report is not a probe's business
        trace.append(TraceStep(current, outcomes, actions, "selected"))
        return decision(current, "unverified", spec.estimand)

    recommendations, critical = [], []
    for a, o, act in zip(spec.assumptions, outcomes, actions):
        if act == "inform" and o.status is Status.VIOLATED:
            caveats.append(f"For information ({a.why}): {o.message}")
        elif act == "warn":
            caveats.append(f"{o.severity.capitalize()}: {o.message}")
            if o.code >= SEVERITY_CODE[a.gate_at]:
                critical.append(a.name)
        elif act == "unverified":
            caveats.append(f"Not verified: {o.message}")
        serious = (act == "warn" and o.code >= SEVERITY_CODE[a.gate_at]) or act == "unverified"
        if serious and a.alternative and a.alternative not in seen:
            # Name an alternative only if it would itself run cleanly on these data. This is a full
            # trial, not a probe: the requested test has already been assessed, and "cleanly" is a
            # statement about the alternative's own checks.
            trial = route(a.alternative, ctx, registry=registry, diagnostics=diagnostics, _seen=tuple(seen))
            # "Cleanly" means: it runs, nothing critical, and every check it has could be computed on
            # these data. An assumption Guardian has no check for (symmetry) does not rule it out.
            if (trial.selected == a.alternative and not trial.critical_findings
                    and "unverified" not in trial.trace[-1].actions):
                recommendations.append((a.alternative, o.message))
    if ctx.sequential and not any(a.name == "serial_independence" for a in spec.assumptions):
        # A declaration that is not used is said to be not used. (v1.2.0 ran a lag-1 autocorrelation
        # check for six requirement lists when the order was declared sequential. Here independence
        # is the declared unit of analysis, and the lag-1 check is kept for regression residuals.)
        caveats.append("For information: the row order was declared sequential. This test has no check for "
                       "serial dependence, so that declaration was not used.")
    not_assessed = tuple(o.message for o, act in zip(outcomes, actions) if act == "not_assessed")
    trace.append(TraceStep(current, outcomes, actions, "selected"))
    # Nothing is "clear" unless every assumption was assessed. A violation that was found outranks a
    # check that was not made; `not_checked` still lists the latter.
    unchecked = "unverified" in actions or "not_assessed" in actions
    status = "caveats" if "warn" in actions else "unverified" if unchecked else "clear"
    return decision(current, status, spec.estimand, not_assessed, recommendations, critical)


# ---------------------------------------------------------------------------
# 5. The checks that already exist as validators, under the names the registry uses
# ---------------------------------------------------------------------------
def _graded_like_the_engine(outcome: CheckOutcome, policy: SeverityPolicy) -> CheckOutcome:
    """A critical finding whose p-value is above `borderline_p` is reported as a warning.

    GuardianCore applies this to every violation that carries a p-value
    (ContextualSeverityAdjuster.adjust_for_p_value_magnitude). The normality and variance
    diagnostics above have it built in; a bound validator gets it here, so that the two
    engines grade the same finding the same way.
    """
    if (outcome.status is Status.VIOLATED and outcome.severity == "critical"
            and outcome.p_value is not None and outcome.p_value > policy.borderline_p):
        return replace(outcome, severity="warning")
    return outcome


def _bound(assumption: str, validator: Any, **where) -> Callable[[CheckContext], CheckOutcome]:
    run = bridge_legacy_validator(assumption, validator, **where)
    return lambda ctx: _graded_like_the_engine(run(ctx), ctx.policy)


def diag_serial_independence(ctx: CheckContext) -> CheckOutcome:
    """Lag-1 autocorrelation, for rows declared to be in time or sequence order only."""
    assumption, diagnostic = "serial_independence", "Lag-1 Autocorrelation (Pearson)"
    if not ctx.sequential:
        return CheckOutcome(assumption, diagnostic, Status.NOT_APPLICABLE,
                            message="The row order was not declared sequential, so the lag-1 check does not apply.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            result = IndependenceValidator().validate(list(ctx.groups), ctx.alpha, sequential_order=True)
    except Exception as exc:  # a diagnostic that raises has not passed
        return _not_evaluable(assumption, diagnostic, Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}")
    if result.get("not_evaluable"):
        return _not_evaluable(assumption, diagnostic, Reason(result["reason"]), str(result.get("message") or ""))
    return _graded_like_the_engine(outcome_from_legacy(assumption, result), ctx.policy)


def _guarded(run: Callable[[CheckContext], CheckOutcome]) -> Callable[[CheckContext], CheckOutcome]:
    """A validator that guards its own input says "not_evaluable" in its result. The bridge reads
    the legacy keys only, so that answer is translated here."""
    return run


# Bound once, at import. residual_normality still runs on the raw variables, as in v1.2.0, and not
# yet on the residuals of the fitted line.
DIAGNOSTICS.update({
    "outliers": _bound("outliers", OutlierDetector()),
    "outliers_of_differences": _bound("outliers_of_differences", OutlierDetector(), on_differences=True),
    "outliers_of_residuals": _bound("outliers_of_residuals", OutlierDetector(), on_block_residuals=True),
    "similar_shapes": _bound("similar_shapes", SimilarShapesValidator()),
    "linearity": _bound("linearity", LinearityValidator()),
    "homoscedasticity": _bound("homoscedasticity", HomoscedasticityValidator()),
    "residual_normality": _bound("residual_normality", NormalityValidator()),
    "serial_independence": diag_serial_independence,
})
assert set(DIAGNOSTICS) == set(EXTERNAL_DIAGNOSTICS) | {
    "unit_independence", "row_independence", "matching_complete", "outcome_type", "normality_per_group",
    "normality_of_differences", "normality_of_block_residuals", "equal_variance", "rank_resolution_two_sample",
    "rank_resolution_paired", "expected_frequencies", "table_is_2x2",
}, "every diagnostic of the registry is bound exactly once"
