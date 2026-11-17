"""
The statistical procedures Guardian knows, and the assumptions each one has (v1.3.0).

One table. Until v1.3.0 four tables had to agree by hand, and they did not:

    GuardianCore.test_requirements                  which assumptions are checked for a test
    GuardianCore._get_alternatives                  which tests are named when one fails
    AutonomousCascadeEngine.GUARDIAN_TEST_MAP       which requirement list a test borrows
    AutonomousCascadeEngine.CASCADE_ALTERNATIVES    which test replaces which

Borrowing is what went wrong. Welch's t-test was checked against the equal-variance requirement of
Student's t-test, the test it exists to replace. Spearman's and Kendall's correlations were checked
for normality and linearity, which are Pearson's assumptions. Fisher's exact test was checked against
the expected-count rule of the chi-square approximation, which it does not use. The Wilcoxon
signed-rank test was checked against the Mann-Whitney list, on the two raw columns, and a paired
t-test that came through the cascade engine was checked as two independent groups.

Here each procedure owns its assumptions (`REGISTRY`), a name resolves to a procedure and never to
another procedure's list (`resolve`), and `validate_registry()`, run at import, refuses the wirings
behind those defects: an alternative that depends on the assumption that failed, a diagnosed
assumption that replaces the test, an alias that names two procedures.

What this module does not do. It does not decide what happens when an assumption fails: the engine
still blocks on a critical violation, and the cascade engine still moves to a named alternative.
Of `on_violation`, only "inform" is read so far. It runs no test: `executable` says only that the
platform has an executor. And not every diagnostic of the registry is evaluated yet: the second half
of this file (`BOUND`, `PENDING`, `HELD_BACK`, `UNREGISTERED`) states, name by name, what the engine
evaluates today and what it does not, and `validate_wiring()` refuses a diagnostic that is in neither
list.
"""
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from .outcomes import SEVERITY_CODE

__all__ = [
    "AssumptionSpec", "ProcedureSpec", "REGISTRY", "resolve", "validate_registry", "active_diagnostics",
    "TWO_CONDITION_FORM", "ONE_SAMPLE_FORM", "MATCHED_FAMILIES", "UNIT_OF_ANALYSIS", "FAMILIES", "APPROXIMATION_EXITS",
    "BOUND", "PENDING", "HELD_BACK", "UNREGISTERED", "COLLAPSED", "API_NAMES", "validate_wiring",
    "is_procedure", "engine_family", "implied_design", "procedure_for", "requirements", "informational",
    "without_diagnostic", "alternative", "api_name", "label",
]

# ---------------------------------------------------------------------------
# 1. The registry: each procedure owns its assumptions
# ---------------------------------------------------------------------------
ON_VIOLATION = ("stop", "reroute", "warn", "inform")
COMPARES = ("means", "ranks", "other")


@dataclass(frozen=True)
class AssumptionSpec:
    """One assumption of one procedure.

    kind          declared (a design fact), diagnosed (computed from the data),
                  or structural (follows from the sample sizes or table shape)
    on_violation  stop     the analysis does not run. For a design or outcome-type
                           contradiction the message names the test that fits
                           (the procedure's blocked, independent or rank
                           counterpart)
                  reroute  an exact computation of the same hypothesis runs in
                           place of a failed approximation (chi-square to
                           Fisher). The only automatic substitution there is.
                  warn     the requested test runs and the violation is reported;
                           `alternative` is named if it is usable at this n
                  inform   reported, and not an assumption of this procedure
    diagnostic None: a DIAGNOSED assumption a statistician would list but Guardian
    has no check for (symmetry of the differences, a monotonic relationship).
    It is reported as 'not assessed' on every result, and a procedure that has
    one is therefore never reported as clear. A DECLARED assumption always has a
    diagnostic, because a declaration settles it: validate_registry() refuses a
    declared assumption without one.
    """
    name: str
    diagnostic: Optional[str]
    kind: str
    on_violation: str
    alternative: Optional[str] = None
    gate_at: str = "critical"
    why: str = ""


@dataclass(frozen=True)
class ProcedureSpec:
    key: str
    label: str
    family: str
    estimand: str
    assumptions: Tuple[AssumptionSpec, ...]
    # True where the platform has an executor for the procedure, so that it can be named as an
    # alternative. The executors are not in this module.
    executable: bool = False
    # Counterparts are NAMED when the design or the outcome type contradicts the request.
    # They are never run automatically.
    blocked_counterpart: Optional[str] = None  # the same comparison for units measured in every group
    independent_counterpart: Optional[str] = None  # the same comparison for groups of different units
    rank_counterpart: Optional[str] = None     # the rank-based test for a declared ordinal outcome
    aliases: Tuple[str, ...] = ()
    compares: str = "other"                    # means | ranks | other
    # Data on which the statistic cannot be computed (a variable or a group without variation, an
    # empty row of a table): the name of the rule, one of UNDEFINED_RULES. Such a request is stopped
    # with the reason before any check is computed, so a test that is let run or named returns a result.
    undefined: Optional[str] = None


# The design families, and what each is defined on.
FAMILIES: Dict[str, str] = {
    "two_independent": "two groups of observations",
    "k_independent": "two or more groups of observations",
    "one_sample": "one group of observations",
    "matched": "one column of values, or two columns of equal length measured on the same units",
    "blocked": "three or more conditions of equal length measured on the same units",
    "correlation": "two variables of equal length",
    "regression": "an outcome and one or more predictors of equal length",
    "contingency": "a contingency table of counts",
}

# The only automatic substitution: a condition may replace the requested test only when the target is
# an exact computation of the SAME hypothesis on the same data.
APPROXIMATION_EXITS = frozenset({"expected_frequencies"})

# Every diagnostic a procedure may name. validate_wiring() checks that each is either evaluated by
# the engine (BOUND) or listed as not evaluated yet (PENDING).
DIAGNOSTIC_NAMES = frozenset({
    "unit_independence", "row_independence", "matching_complete", "outcome_type",
    "normality_per_group", "normality_of_differences", "normality_of_block_residuals", "equal_variance",
    "rank_resolution_two_sample", "rank_resolution_paired", "expected_frequencies", "table_is_2x2",
    "outliers", "outliers_of_differences", "outliers_of_residuals", "similar_shapes", "linearity",
    "homoscedasticity", "residual_normality", "serial_independence",
})


# The rules a procedure may name in `undefined`. The router holds the rule itself for each name.
UNDEFINED_RULES = frozenset({
    "variable_without_variation",   # a correlation: a variable takes a single value in the rows analysed
    "group_without_variation",      # Welch's ANOVA weights every group by the inverse of its variance
    "identical_differences",        # paired t-test: every within-pair difference is the same
    "no_nonzero_difference",        # signed-rank and sign test: nothing to rank or count
    "no_residual_variation",        # repeated measures: the conditions differ by the same amount in every unit
    "units_without_variation",      # Friedman: every unit has the same value under all conditions
    "empty_row_or_column",          # a table: no expected counts
})


def _a(name, diagnostic, kind, on_violation, alternative=None, why="", gate_at="critical") -> AssumptionSpec:
    return AssumptionSpec(name, diagnostic, kind, on_violation, alternative, gate_at, why)


_DESIGN = "Dependent observations invalidate the standard error of every test in this family."
_TYPE = "A test of means needs an outcome on which a mean is meaningful."
_NO_CHECK = "Listed for completeness; Guardian has no diagnostic for it."
_UNIT = _a("unit_independence", "unit_independence", "declared", "stop", why=_DESIGN)
_OUTCOME = _a("outcome_type", "outcome_type", "declared", "stop", why=_TYPE)
_MATCH = _a("matching_complete", "matching_complete", "declared", "stop",
            why="The test is defined on within-unit differences or ranks.")
# One row is one unit: one-sample tests, correlation, regression, contingency tables.
_ROWS = _a("independence", "row_independence", "declared", "stop",
           why="Rows that share a unit make the standard error too small.")
# The assumptions that state the unit of analysis. Every procedure in the registry has exactly one.
UNIT_OF_ANALYSIS = frozenset({"unit_independence", "independence", "matching_complete"})


def _build_registry() -> Dict[str, ProcedureSpec]:
    specs = [
        # ---- two independent groups -------------------------------------
        ProcedureSpec(
            "welch_t", "Welch's t-test", "two_independent", "difference in means",
            (_UNIT, _OUTCOME,
             _a("normality", "normality_per_group", "diagnosed", "warn", "mann_whitney_u",
                "Small-sample t distribution of the statistic."),
             _a("equal_variance", "equal_variance", "diagnosed", "inform",
                why="Not an assumption of Welch's test."),
             _a("outliers", "outliers", "diagnosed", "warn", why="Means and variances are not resistant.")),
            executable=True,
            blocked_counterpart="paired_t", rank_counterpart="mann_whitney_u",
            aliases=("welch", "welch_t_test"), compares="means",
        ),
        ProcedureSpec(
            "independent_t", "Student's t-test (equal variances)", "two_independent", "difference in means",
            (_UNIT, _OUTCOME,
             _a("normality", "normality_per_group", "diagnosed", "warn", "mann_whitney_u",
                "Small-sample t distribution of the statistic."),
             _a("equal_variance", "equal_variance", "diagnosed", "warn", "welch_t",
                "The pooled variance is wrong when variances differ, most of all with unequal n."),
             _a("outliers", "outliers", "diagnosed", "warn", why="Means and variances are not resistant.")),
            executable=True,
            blocked_counterpart="paired_t", rank_counterpart="mann_whitney_u",
            compares="means",
        ),
        ProcedureSpec(
            "mann_whitney_u", "Mann-Whitney U test", "two_independent",
            "P(X < Y) + 0.5 P(X = Y); a shift in location only if the two shapes agree",
            (_UNIT,
             _a("rank_resolution", "rank_resolution_two_sample", "structural", "warn",
                why="An exact rank test has a smallest attainable p-value."),
             _a("similar_shapes", "similar_shapes", "diagnosed", "warn",
                why="Needed for the location-shift reading, not for the test itself.")),
            executable=True,
            blocked_counterpart="wilcoxon_signed_rank", aliases=("mann_whitney", "wilcoxon_rank_sum"),
            compares="ranks",
        ),
        # ---- matched pairs and one sample -------------------------------
        ProcedureSpec(
            "paired_t", "Paired t-test", "matched", "mean of the within-pair differences",
            (_MATCH, _OUTCOME,
             _a("normality_of_differences", "normality_of_differences", "diagnosed", "warn",
                "wilcoxon_signed_rank", "Assessed on the differences, not on the two raw columns."),
             _a("outliers_of_differences", "outliers_of_differences", "diagnosed", "warn",
                why="Assessed on the differences.")),
            executable=True, independent_counterpart="welch_t", rank_counterpart="wilcoxon_signed_rank",
            compares="means",
            undefined="identical_differences",
        ),
        ProcedureSpec(
            "wilcoxon_signed_rank", "Wilcoxon signed-rank test", "matched",
            "pseudomedian of the differences (of the sample, in one-sample use)",
            (_MATCH,
             _a("rank_resolution", "rank_resolution_paired", "structural", "warn",
                why="An exact rank test has a smallest attainable p-value."),
             _a("symmetry_of_differences", None, "diagnosed", "warn", "sign_test",
                _NO_CHECK + " The sign test does not need it.")),
            executable=True, independent_counterpart="mann_whitney_u", compares="ranks",
            undefined="no_nonzero_difference",
        ),
        ProcedureSpec(
            "sign_test", "Sign test", "matched", "median of the differences",
            (_MATCH,
             _a("rank_resolution", "rank_resolution_paired", "structural", "warn",
                why="An exact test has a smallest attainable p-value.")),
            executable=True, independent_counterpart="mann_whitney_u", compares="ranks",
            undefined="no_nonzero_difference",
        ),
        ProcedureSpec(
            "one_sample_t", "One-sample t-test", "one_sample", "mean",
            (_ROWS,
             _a("normality", "normality_per_group", "diagnosed", "warn", "wilcoxon_signed_rank",
                "Small-sample t distribution of the statistic."),
             _a("outliers", "outliers", "diagnosed", "warn", why="The mean is not resistant.")),
            executable=True, compares="means",
        ),
        # ---- three or more groups ---------------------------------------
        ProcedureSpec(
            "welch_anova", "Welch's ANOVA", "k_independent", "equality of the group means",
            (_UNIT, _OUTCOME,
             _a("normality", "normality_per_group", "diagnosed", "warn", "kruskal_wallis",
                "Small-sample F distribution of the statistic."),
             _a("equal_variance", "equal_variance", "diagnosed", "inform",
                why="Not an assumption of Welch's ANOVA."),
             _a("outliers", "outliers", "diagnosed", "warn", why="Means and variances are not resistant.")),
            executable=True,
            blocked_counterpart="repeated_measures_anova", rank_counterpart="kruskal_wallis",
            compares="means",
            undefined="group_without_variation",
        ),
        ProcedureSpec(
            "one_way_anova", "One-way ANOVA (equal variances)", "k_independent", "equality of the group means",
            (_UNIT, _OUTCOME,
             _a("normality", "normality_per_group", "diagnosed", "warn", "kruskal_wallis",
                "Small-sample F distribution of the statistic."),
             _a("equal_variance", "equal_variance", "diagnosed", "warn", "welch_anova",
                "The pooled error variance is wrong when variances differ. Kruskal-Wallis does not fix that."),
             _a("outliers", "outliers", "diagnosed", "warn", why="Means and variances are not resistant.")),
            executable=True,
            blocked_counterpart="repeated_measures_anova", rank_counterpart="kruskal_wallis",
            aliases=("classic_anova",), compares="means",
        ),
        ProcedureSpec(
            "kruskal_wallis", "Kruskal-Wallis test", "k_independent",
            "stochastic equality of the groups; equal locations only if the shapes agree",
            (_UNIT,
             _a("similar_shapes", "similar_shapes", "diagnosed", "warn",
                why="Needed for the location reading, not for the test itself.")),
            executable=True, blocked_counterpart="friedman", compares="ranks",
        ),
        ProcedureSpec(
            "friedman", "Friedman test", "blocked",
            "equality of the conditions within units (rank-based, complete blocks)",
            (_MATCH,),
            executable=True, independent_counterpart="kruskal_wallis", compares="ranks",
            undefined="units_without_variation",
        ),
        ProcedureSpec(
            "repeated_measures_anova", "Repeated-measures ANOVA (Greenhouse-Geisser corrected)", "blocked",
            "equality of the condition means within units",
            (_MATCH, _OUTCOME,
             _a("normality_of_residuals", "normality_of_block_residuals", "diagnosed", "warn", "friedman",
                "Assessed on the residuals of the unit + condition model, not on the raw columns."),
             _a("outliers_of_residuals", "outliers_of_residuals", "diagnosed", "warn",
                why="Assessed on the same residuals.")),
            executable=True, independent_counterpart="welch_anova", rank_counterpart="friedman",
            aliases=("rm_anova", "within_subjects_anova"), compares="means",
            undefined="no_residual_variation",
        ),
        # ---- correlation -------------------------------------------------
        ProcedureSpec(
            "pearson", "Pearson correlation", "correlation", "linear correlation",
            (_ROWS,
             _a("normality", "normality_per_group", "diagnosed", "warn", "spearman",
                "Small-sample distribution of r."),
             _a("linearity", "linearity", "diagnosed", "warn", "spearman", "r measures linear association only."),
             _a("outliers", "outliers", "diagnosed", "warn", why="r is not resistant.")),
            executable=True,
            undefined="variable_without_variation",
        ),
        ProcedureSpec(
            "spearman", "Spearman rank correlation", "correlation", "monotone association (rank correlation)",
            (_ROWS,
             _a("monotonic_relationship", None, "diagnosed", "warn", why=_NO_CHECK)),
            executable=True,
            undefined="variable_without_variation",
        ),
        ProcedureSpec(
            "kendall", "Kendall's tau", "correlation", "monotone association (concordance)",
            (_ROWS,
             _a("monotonic_relationship", None, "diagnosed", "warn", why=_NO_CHECK)),
            executable=True,
            undefined="variable_without_variation",
        ),
        # ---- contingency tables -----------------------------------------
        ProcedureSpec(
            "chi_square_independence", "Chi-square test of independence", "contingency",
            "association between two categorical variables",
            (_ROWS,
             _a("expected_frequencies", "expected_frequencies", "structural", "reroute", "fisher_exact",
                "The chi-square approximation needs adequate expected counts; the exact test does not.")),
            executable=True, aliases=("chi_square",),
            undefined="empty_row_or_column",
        ),
        ProcedureSpec(
            "fisher_exact", "Fisher's exact test", "contingency",
            "association between two categorical variables",
            (_ROWS,
             _a("table_is_2x2", "table_is_2x2", "structural", "stop", why="Implemented for 2 x 2 tables.")),
            executable=True,
            undefined="empty_row_or_column",
        ),
        # ---- regression (execution stays in the existing service) -------
        ProcedureSpec(
            "linear_regression", "Ordinary least squares", "regression", "regression coefficients",
            (_ROWS,
             _a("linearity", "linearity", "diagnosed", "warn",
                why="A rank correlation is not a substitute for a regression."),
             _a("homoscedasticity", "homoscedasticity", "diagnosed", "warn",
                why="Heteroscedasticity-robust (HC3) standard errors are the usual remedy."),
             _a("residual_normality", "residual_normality", "diagnosed", "warn",
                why="Concerns the residuals. The marginal distributions of x and y are not assumptions."),
             _a("serial_independence", "serial_independence", "diagnosed", "warn",
                why="Assessed only for sequential data.")),
        ),
    ]
    return {s.key: s for s in specs}


REGISTRY: Dict[str, ProcedureSpec] = _build_registry()
MATCHED_FAMILIES = ("matched", "blocked")
# A blocked test for three or more conditions, and the test that is named in its place when the
# request has two groups.
TWO_CONDITION_FORM: Dict[str, str] = {"repeated_measures_anova": "paired_t", "friedman": "wilcoxon_signed_rank"}
# A two-group test, and the test that is named in its place when the request has one column.
# One name means one procedure: a one-column request is not to be run as a one-sample test under
# a two-sample name. (GuardianCore.check still does that for the collapsed name "t_test" and its
# aliases; see COLLAPSED below.)
ONE_SAMPLE_FORM: Dict[str, str] = {"welch_t": "one_sample_t", "independent_t": "one_sample_t",
                                   "mann_whitney_u": "wilcoxon_signed_rank"}


def resolve(key: str, registry: Mapping[str, ProcedureSpec] = REGISTRY) -> str:
    """An alias names a procedure. It never names another procedure's requirement set."""
    k = str(key).strip().lower().replace("-", "_").replace(" ", "_")
    if k in registry:
        return k
    for spec in registry.values():
        if k in spec.aliases:
            return spec.key
    raise KeyError(f"unknown procedure {key!r}; known: {sorted(registry)}")


def validate_registry(registry: Mapping[str, ProcedureSpec] = REGISTRY,
                      known_diagnostics: Optional[Iterable[str]] = None) -> None:
    """Structural checks, run at import. Each one refuses a wiring that has shipped at least once."""
    known = set(DIAGNOSTIC_NAMES if known_diagnostics is None else known_diagnostics)
    names_seen: Dict[str, str] = {}
    for spec in registry.values():
        for name in (spec.key,) + spec.aliases:
            if names_seen.setdefault(name, spec.key) != spec.key:
                raise RuntimeError(f"{name!r} names both {names_seen[name]} and {spec.key}")
        listed = [a.name for a in spec.assumptions]
        if len(listed) != len(set(listed)):
            raise RuntimeError(f"{spec.key}: an assumption is declared twice")
        if spec.family not in FAMILIES:
            raise RuntimeError(f"{spec.key}: unknown design family {spec.family!r}")
        if spec.compares not in COMPARES:
            raise RuntimeError(f"{spec.key}: compares must be one of {COMPARES}")
        if spec.undefined is not None and spec.undefined not in UNDEFINED_RULES:
            raise RuntimeError(f"{spec.key}: {spec.undefined!r} is not a rule of UNDEFINED_RULES")
        # The unit of analysis is settled before anything else is assessed (the unit gate), so
        # every procedure states it exactly once, first, as a declared assumption that stops.
        units = [a for a in spec.assumptions if a.name in UNIT_OF_ANALYSIS]
        if len(units) != 1 or spec.assumptions[0] is not units[0]:
            raise RuntimeError(f"{spec.key}: exactly one unit-of-analysis assumption, listed first")
        if units[0].kind != "declared" or units[0].on_violation != "stop":
            raise RuntimeError(f"{spec.key}: the unit-of-analysis assumption is declared and stops")
        kinds = [a.kind for a in spec.assumptions]
        n_declared = kinds.count("declared")
        if kinds[:n_declared] != ["declared"] * n_declared:
            raise RuntimeError(f"{spec.key}: declared assumptions are listed before the others (the design gate)")
        for field_name, family_ok in (("blocked_counterpart", MATCHED_FAMILIES),
                                      ("rank_counterpart", (spec.family, "matched"))):
            target = getattr(spec, field_name)
            if target is not None and (target not in registry or registry[target].family not in family_ok
                                       or not registry[target].executable):
                raise RuntimeError(f"{spec.key}.{field_name}: {target!r} is not a usable procedure")
        # A design counterpart changes the design and nothing else: a comparison of means names a
        # comparison of means. (A blocked ANOVA request must not be answered with the Friedman test,
        # a rank test: that changes the hypothesis as well as the design.)
        blocked = spec.blocked_counterpart
        if blocked is not None:
            forms = [blocked] + ([TWO_CONDITION_FORM.get(blocked)] if registry[blocked].family == "blocked" else [])
            for form in forms:
                if form is None or form not in registry or registry[form].family not in MATCHED_FAMILIES:
                    raise RuntimeError(f"{spec.key}.blocked_counterpart: {blocked!r} has no usable two-condition form")
                if registry[form].compares != spec.compares:
                    raise RuntimeError(f"{spec.key}.blocked_counterpart: {form} compares {registry[form].compares}, "
                                       f"{spec.key} compares {spec.compares}")
        if spec.rank_counterpart is not None and not (
                spec.compares == "means" and registry[spec.rank_counterpart].compares == "ranks"):
            raise RuntimeError(f"{spec.key}.rank_counterpart: a test of means names a rank test")
        for forms, family_from, accepts in ((TWO_CONDITION_FORM, ("blocked",), ("matched",)),
                                            (ONE_SAMPLE_FORM, ("two_independent",), ("one_sample", "matched"))):
            form = forms.get(spec.key)
            if form is not None and (spec.family not in family_from or form not in registry
                                     or not registry[form].executable or registry[form].family not in accepts
                                     or registry[form].compares != spec.compares):
                raise RuntimeError(f"{spec.key}: {form!r} is not a usable form for another number of groups")
        apart = spec.independent_counterpart
        if apart is not None:
            fits = ("k_independent",) if spec.family == "blocked" else ("two_independent", "k_independent")
            if (spec.family not in MATCHED_FAMILIES or apart not in registry or not registry[apart].executable
                    or registry[apart].family not in fits):
                raise RuntimeError(f"{spec.key}.independent_counterpart: {apart!r} is not a usable procedure")
            if registry[apart].compares != spec.compares:
                raise RuntimeError(f"{spec.key}.independent_counterpart: {apart} compares "
                                   f"{registry[apart].compares}, {spec.key} compares {spec.compares}")
        for a in spec.assumptions:
            where = f"{spec.key}.{a.name}"
            if a.kind not in ("declared", "diagnosed", "structural") or a.on_violation not in ON_VIOLATION \
                    or a.gate_at not in SEVERITY_CODE:
                raise RuntimeError(f"{where}: bad kind, on_violation or gate_at")
            if a.diagnostic is not None and a.diagnostic not in known:
                raise RuntimeError(f"{where}: diagnostic {a.diagnostic!r} does not exist")
            # A design fact is settled by a declaration, so "no check exists" is never true of it.
            if a.kind == "declared" and a.diagnostic is None:
                raise RuntimeError(f"{where}: a declared assumption needs a diagnostic that reads the declaration")
            # Nothing replaces the requested test except an exact computation of the same
            # hypothesis. A diagnosed assumption may warn or stop; a declared one stops.
            if a.kind == "diagnosed" and a.on_violation == "reroute":
                raise RuntimeError(f"{where}: a diagnosed assumption may warn or stop, never reroute")
            if a.on_violation == "reroute":
                if a.kind != "structural" or a.diagnostic not in APPROXIMATION_EXITS:
                    raise RuntimeError(f"{where}: only a listed approximation exit may reroute")
                if a.alternative is None or a.alternative not in registry \
                        or registry[a.alternative].estimand != spec.estimand:
                    raise RuntimeError(f"{where}: an approximation exit must keep the hypothesis tested")
            if a.on_violation in ("stop", "inform") and a.alternative is not None:
                raise RuntimeError(f"{where}: '{a.on_violation}' cannot name an alternative")
            if a.alternative is None:
                continue
            if a.alternative not in registry:
                raise RuntimeError(f"{where}: alternative {a.alternative!r} is not a registered procedure")
            target = registry[a.alternative]
            if not target.executable:
                raise RuntimeError(f"{where}: alternative {target.key} has no executor")
            if target.family != spec.family and not (spec.family == "one_sample" and target.family == "matched"):
                raise RuntimeError(f"{where}: alternative {target.key} belongs to another design family")
            # The procedure named BECAUSE assumption x failed must not itself depend on x.
            # (Welch re-checked for equal variances, Spearman for
            # normality and linearity, Fisher for expected counts.)
            if a.diagnostic is not None and any(
                    t.diagnostic == a.diagnostic and t.on_violation != "inform" for t in target.assumptions):
                raise RuntimeError(f"{spec.key} names {target.key} when {a.name} fails, but {target.key} "
                                   f"depends on the same diagnostic ({a.diagnostic})")
    for start in registry:  # no cycles among the automatic substitutions
        seen, stack = set(), [start]
        while stack:
            spec = registry[stack.pop()]
            nexts = [a.alternative for a in spec.assumptions if a.on_violation == "reroute" and a.alternative]
            for nxt in nexts:
                if nxt == start:
                    raise RuntimeError(f"cycle in the routing graph through {start}")
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)


def active_diagnostics(registry: Mapping[str, ProcedureSpec] = REGISTRY) -> List[str]:
    """Diagnostics that at least one procedure uses. The validator count in the
    manuscript is len() of this, so a validator nothing calls is not counted."""
    return sorted({a.diagnostic for s in registry.values() for a in s.assumptions if a.diagnostic})


validate_registry(REGISTRY)


# ---------------------------------------------------------------------------
# 2. What the engine evaluates today
# ---------------------------------------------------------------------------
# The engine (GuardianCore.check) has one validator per kind of check and names an assumption in
# its reports after that validator. BOUND maps a diagnostic of the registry to the validator that
# evaluates it. Three notes:
#   * The three unit-of-analysis diagnostics are settled by a declaration, and the engine does not
#     accept one yet. Until it does they are reported as "not applicable, a matter of study
#     design" under the name "independence", and nothing is computed from the data for them. The
#     lag-1 autocorrelation check is not part of the unit rule: it is serial_independence, which
#     only linear regression lists, and it runs only when the rows are declared sequential.
#   * residual_normality still runs on the raw variables, as in v1.2.0, not on the residuals.
#   * expected_frequencies and table_is_2x2 are evaluated on the declared table, not by a validator.
BOUND: Dict[str, str] = {
    "unit_independence": "independence",
    "row_independence": "independence",
    "matching_complete": "independence",
    "serial_independence": "serial_independence",
    "normality_per_group": "normality",
    "normality_of_differences": "normality",
    "residual_normality": "normality",
    "equal_variance": "variance_homogeneity",
    "outliers": "outliers",
    "outliers_of_differences": "outliers",
    "similar_shapes": "similar_shapes",
    "linearity": "linearity",
    "homoscedasticity": "homoscedasticity",
    "expected_frequencies": "expected_frequencies",
    "table_is_2x2": "table_is_2x2",
}

# Diagnostics of the registry that the engine does not evaluate yet, and why. An assumption that has
# one of these is not listed as checked in a report.
PENDING: Dict[str, str] = {
    "rank_resolution_two_sample": "graded critical, and must not block the test; the engine blocks on every critical finding",
    "rank_resolution_paired": "graded critical, and must not block the test; the engine blocks on every critical finding",
    "outcome_type": "read from a declared outcome type, which the engine does not accept yet",
    "normality_of_block_residuals": "needs the residuals of the unit + condition model (see HELD_BACK)",
    "outliers_of_residuals": "needs the residuals of the unit + condition model (see HELD_BACK)",
}


@dataclass(frozen=True)
class HeldBack:
    """A procedure of the registry that the engine still checks against its v1.2.0 list."""
    requirements: Tuple[str, ...]
    alternatives: Mapping[str, str]   # requirement -> the procedure named when it is violated
    why: str


HELD_BACK: Dict[str, HeldBack] = {
    "repeated_measures_anova": HeldBack(
        requirements=("normality", "variance_homogeneity", "independence", "outliers"),
        alternatives={"normality": "friedman"},
        why="Its distributional assumptions concern the residuals of the unit + condition model, which no "
            "validator computes yet. Until one does, a repeated-measures request is checked condition by "
            "condition against the list of the independent-groups ANOVA, as in v1.2.0.",
    ),
}

# Test types the engine accepts that are not procedures of the registry. Their lists are the ones
# v1.2.0 had, and no alternative is named for them.
#
# MANOVA is listed with the UNIVARIATE assumptions only, and that limit is deliberate and must be
# stated wherever the report is shown. Guardian does NOT evaluate the two assumptions specific to the
# multivariate case, multivariate normality of the response vector and equality of the group
# covariance matrices (Box's M), because no validator implements either.
UNREGISTERED: Dict[str, Tuple[str, ...]] = {
    "two_way_anova": ("normality", "variance_homogeneity", "independence", "outliers",),
    "mixed_model": ("normality", "independence", "homoscedasticity",),
    "lmm": ("normality", "independence", "homoscedasticity",),
    "hlm": ("normality", "independence", "homoscedasticity",),
    "multilevel": ("normality", "independence", "homoscedasticity",),
    "difference_in_differences": ("independence",),
    "did": ("independence",),
    "propensity_score": ("independence",),
    "psm": ("independence",),
    "mediation": ("normality", "independence", "linearity",),
    "iv": ("independence",),
    "bayesian_t_test": ("normality", "independence",),
    "bayesian_anova": ("normality", "independence",),
    "bayesian_correlation": ("independence",),
    "survival": ("independence",),
    "cox_regression": ("independence",),
    "factor_analysis": ("normality", "sample_size",),
    "pca": ("sample_size",),
    "manova": ("normality", "variance_homogeneity", "independence", "outliers",),
}
# The collapsed name the plotting, effect-size and severity helpers key on, where it is not the
# test type itself.
_UNREGISTERED_FAMILY: Dict[str, str] = {"two_way_anova": "anova"}


# ---------------------------------------------------------------------------
# 3. Names
# ---------------------------------------------------------------------------
# "t_test" and "anova" are what the interface sends, with a design, for the tests it runs under
# those names: Student's pooled-variance t-test and the classic one-way F test. They are therefore
# not aliases of the Welch procedures here. Giving them to Welch's tests changes which test runs by
# default, and has to change the executors in the same commit.
COLLAPSED: Dict[str, Dict[str, str]] = {
    "t_test": {"one_sample": "one_sample_t", "paired": "paired_t", "independent": "independent_t"},
    "anova": {"between": "one_way_anova", "repeated": "repeated_measures_anova"},
}

# The name under which the API has always returned a procedure, where that is not the registry key.
# Each is an alias of its procedure, so a client can send back what it was given.
API_NAMES: Dict[str, str] = {"mann_whitney_u": "mann_whitney", "welch_t": "welch_t_test"}

_DESIGN_OF_FAMILY = {"one_sample": "one_sample", "matched": "paired", "two_independent": "independent",
                     "k_independent": "between", "blocked": "repeated"}


def is_procedure(key: str) -> bool:
    return key in REGISTRY


def engine_family(key: str) -> str:
    """The collapsed name the plotting, effect-size and severity helpers key on.

    Derived from what the procedure is, so that no second table lists it.
    """
    if key in COLLAPSED:
        return key
    if key in UNREGISTERED:
        return _UNREGISTERED_FAMILY.get(key, key)
    spec = REGISTRY[key]
    if spec.family == "correlation":
        return "pearson"
    if spec.family == "regression":
        return "regression"
    if spec.family == "contingency":
        return "chi_square"
    several = spec.family in ("k_independent", "blocked")
    if spec.compares == "means":
        return "anova" if several else "t_test"
    return "kruskal_wallis" if several else "mann_whitney"


def implied_design(key: str) -> Optional[str]:
    """The design a name states by itself. Read for the t-test and ANOVA families only, as in v1.2.0."""
    if key in _UNREGISTERED_FAMILY:
        return "between"
    if key not in REGISTRY or engine_family(key) not in COLLAPSED:
        return None
    return _DESIGN_OF_FAMILY[REGISTRY[key].family]


def procedure_for(target: str, design: Optional[str], welch: bool = False) -> str:
    """The procedure a request names, once its design is known.

    `target` is a registry key, a collapsed name or an unregistered test type. For the t-test and
    ANOVA families `design` (one_sample, paired, independent; between, repeated) decides, and an
    explicit design overrides the one the name states, as in v1.2.0.
    """
    family = engine_family(target)
    if family == "t_test":
        procedure = COLLAPSED["t_test"][design]
        return "welch_t" if procedure == "independent_t" and (welch or target == "welch_t") else procedure
    if family == "anova":
        if design == "repeated":
            return COLLAPSED["anova"]["repeated"]
        return target if target in ("welch_anova", "two_way_anova") else COLLAPSED["anova"]["between"]
    return target


def requirements(key: str) -> List[str]:
    """The checks the engine runs for a procedure, by the names they have in reports."""
    if key in HELD_BACK:
        return list(HELD_BACK[key].requirements)
    if key in UNREGISTERED:
        return list(UNREGISTERED[key])
    out: List[str] = []
    for a in REGISTRY[key].assumptions:
        name = BOUND.get(a.diagnostic) if a.diagnostic else None
        if name and a.on_violation != "inform" and name not in out:
            out.append(name)
    return out


def informational(key: str) -> List[str]:
    """Checks that are reported for a procedure although they are not assumptions of it."""
    if key not in REGISTRY or key in HELD_BACK:
        return []
    return [BOUND[a.diagnostic] for a in REGISTRY[key].assumptions
            if a.on_violation == "inform" and a.diagnostic in BOUND]


def without_diagnostic(key: str) -> List[str]:
    """Assumptions of a procedure for which no check exists. Not assessed, on every result."""
    if key not in REGISTRY or key in HELD_BACK:
        return []
    return [a.name for a in REGISTRY[key].assumptions if a.diagnostic is None]


def alternative(key: str, requirement: str) -> Optional[str]:
    """The test named when `requirement` is violated for `key`, by its API name. None when none is."""
    if key in HELD_BACK:
        named = HELD_BACK[key].alternatives.get(requirement)
    elif key in REGISTRY:
        named = next((a.alternative for a in REGISTRY[key].assumptions
                      if a.alternative and a.diagnostic and BOUND.get(a.diagnostic) == requirement), None)
    else:
        named = None
    return api_name(named) if named else None


def api_name(key: str) -> str:
    return API_NAMES.get(key, key)


def label(key: str) -> str:
    return REGISTRY[key].label if key in REGISTRY else key.replace("_", " ")


def validate_wiring() -> None:
    """Structural checks of this half of the file, run at import."""
    used = set(active_diagnostics())
    if set(BOUND) & set(PENDING):
        raise RuntimeError(f"both evaluated and not evaluated: {sorted(set(BOUND) & set(PENDING))}")
    if set(BOUND) | set(PENDING) != used:
        raise RuntimeError("every diagnostic of the registry is either evaluated (BOUND) or listed as not "
                           f"evaluated yet (PENDING), and neither names one nothing uses: "
                           f"{sorted((set(BOUND) | set(PENDING)) ^ used)}")
    names = set(REGISTRY) | {alias for spec in REGISTRY.values() for alias in spec.aliases}
    for key in list(UNREGISTERED) + list(COLLAPSED):
        if key in names:
            raise RuntimeError(f"{key!r} is the name of a procedure and of something that is not one")
    for key, held in HELD_BACK.items():
        if key not in REGISTRY:
            raise RuntimeError(f"{key!r} is held back and is not a procedure")
        for named in held.alternatives.values():
            if named not in REGISTRY or not REGISTRY[named].executable:
                raise RuntimeError(f"{key}: alternative {named!r} is not a usable procedure")
    for spec in REGISTRY.values():
        # A procedure is held back exactly when a distributional check of its own cannot be evaluated
        # yet. Otherwise it would be reported as checked on a list that leaves that check out.
        unevaluated = [a.name for a in spec.assumptions if a.kind == "diagnosed" and a.diagnostic in PENDING]
        if bool(unevaluated) != (spec.key in HELD_BACK):
            raise RuntimeError(f"{spec.key}: held back = {spec.key in HELD_BACK}, diagnosed assumptions "
                               f"that cannot be evaluated yet = {unevaluated}")
    for key, name in API_NAMES.items():
        if resolve(name) != key:
            raise RuntimeError(f"the API name {name!r} does not resolve to {key}")
    for family, by_design in COLLAPSED.items():
        for procedure in by_design.values():
            if procedure not in REGISTRY or engine_family(procedure) != family:
                raise RuntimeError(f"{family}: {procedure!r} is not a procedure of that family")


validate_wiring()
