"""
The router: the test that runs is the test that was requested.

Guardian stops a request and names the test that fits. It does not substitute one, with a single
exception: Fisher's exact test for a chi-square request on a sparse 2 x 2 table, which is an exact
computation of the same hypothesis. What was declared (the unit of analysis, the outcome type) is
settled before anything is computed from the data. Nothing is reported as clear, satisfied or
scored unless every assumption of the procedure was assessed. A test is named only after a probe
has shown that it would itself run on the same input.

The specific tests run the real validators. The random-request tests replace the eight bound
validators by stand-ins that answer "satisfied", so that thousands of requests stay fast; every
rule they check concerns the declared design, the input shape and the naming, not those checks.
"""
from dataclasses import replace
from unittest import mock

import numpy as np
from django.test import SimpleTestCase
from scipy import stats

from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.guardian_core import GuardianCore, GuardianInputError, SimilarShapesValidator
from core.guardian.outcomes import CheckOutcome, Status

DECLARED = {a.diagnostic for s in P.REGISTRY.values() for a in s.assumptions if a.kind == "declared"}
CAN_STOP = {a.diagnostic for s in P.REGISTRY.values() for a in s.assumptions
            if a.on_violation in ("stop", "reroute") and a.diagnostic}
BOUND_VALIDATORS = sorted(set(R.EXTERNAL_DIAGNOSTICS))


def _scores(n, shift=0.0, roll=0, scale=1.0):
    """As normal as n points can be; deterministic."""
    return np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) * scale + shift


def _stand_ins(calls=None):
    """The diagnostics table with the bound validators replaced by 'satisfied', optionally recording calls."""
    table = dict(R.DIAGNOSTICS)
    table.update({name: (lambda ctx, _n=name: CheckOutcome(_n, f"stand-in:{_n}", Status.SATISFIED))
                  for name in BOUND_VALIDATORS})
    if calls is None:
        return table
    return {name: (lambda ctx, _n=name, _f=fn: (calls.append(_n), _f(ctx))[1]) for name, fn in table.items()}


def _independent(groups, **kw):
    return R.make_context(groups, declared_independent=True, outcome_type="continuous", **kw)


def _ids(n, prefix="u"):
    return [f"{prefix}{i}" for i in range(n)]


class TheRequestedTestRunsTest(SimpleTestCase):
    def setUp(self):
        self.narrow, self.wide = _scores(20), _scores(20, shift=0.3, roll=5, scale=4.0)
        self.skewed = np.exp(_scores(20, scale=2.0))

    def test_welch_is_never_blocked_by_unequal_variances(self):
        decision = R.route("welch_t", _independent([self.narrow, self.wide]))
        self.assertEqual((decision.selected, decision.status), ("welch_t", "clear"))
        self.assertTrue(any(note.startswith("For information") for note in decision.notes))
        self.assertEqual(decision.violated, ())

    def test_unequal_variances_do_not_move_students_test_they_name_welchs(self):
        decision = R.route("independent_t", _independent([self.narrow, self.wide]))
        self.assertEqual((decision.selected, decision.status), ("independent_t", "caveats"))
        self.assertEqual(decision.critical_findings, ("equal_variance",))
        self.assertEqual([k for k, _ in decision.recommendations], ["welch_t"])
        self.assertTrue(decision.can_proceed)
        self.assertFalse(decision.rerouted)

    def test_a_critical_finding_travels_with_the_result_and_asks_for_nothing(self):
        decision = R.route("welch_t", _independent([self.skewed, _scores(20, 0.3, 5)]))
        self.assertEqual(decision.selected, "welch_t")
        self.assertEqual(decision.status, "caveats")
        self.assertIn("normality", decision.critical_findings)
        self.assertTrue(decision.can_proceed)
        self.assertIs(decision.assumptions_satisfied, False)
        self.assertNotIn("acknowledge", decision.to_dict())

    def test_a_rank_correlation_is_not_judged_by_pearsons_assumptions(self):
        ctx = _independent([self.skewed, self.skewed ** 2 + 0.01 * _scores(20, roll=7)])
        pearson = R.route("pearson", ctx)
        self.assertIn("normality", pearson.violated)
        self.assertEqual({k for k, _ in pearson.recommendations}, {"spearman"})
        for name in ("spearman", "kendall"):
            decision = R.route(name, ctx)
            self.assertEqual((decision.selected, decision.status), (name, "unverified"))
            self.assertEqual(decision.not_checked, ("monotonic_relationship",))
            self.assertIsNone(decision.confidence_score)

    def test_a_rank_test_that_cannot_reject_is_never_named_as_the_alternative(self):
        # Three against three: the smallest two-sided exact p-value of Mann-Whitney is 0.1.
        self.assertEqual(R.min_attainable_p_mann_whitney(3, 3), 0.1)
        small = [np.array([1.0, 1.2, 9.0]), np.array([2.0, 2.1, 2.3])]
        with mock.patch.object(R, "_shapiro", return_value=(0.5, 1e-6)):
            decision = R.route("welch_t", _independent(small))
        self.assertIn("normality", decision.critical_findings)
        self.assertEqual(decision.recommendations, ())
        rank = R.route("mann_whitney_u", _independent(small))
        self.assertEqual(rank.selected, "mann_whitney_u")
        self.assertIn("rank_resolution", rank.critical_findings)

    def test_fisher_exact_is_never_blocked_by_expected_counts(self):
        sparse = R.make_context((), table=[[3, 1], [1, 3]], declared_independent=True)
        fisher = R.route("fisher_exact", sparse)
        self.assertEqual((fisher.selected, fisher.status), ("fisher_exact", "clear"))
        self.assertNotIn("expected_frequencies", {o.assumption for o in fisher.trace[-1].outcomes})

    def test_the_only_substitution_is_fisher_for_chi_square_on_a_sparse_2_by_2_table(self):
        sparse = R.make_context((), table=[[3, 1], [1, 3]], declared_independent=True)
        decision = R.route("chi_square", sparse)
        self.assertEqual(decision.selected, "fisher_exact")
        self.assertTrue(decision.rerouted)
        # "can proceed" is a statement about the requested test, and that one did not run
        self.assertFalse(decision.can_proceed)
        self.assertEqual([step.verdict for step in decision.trace], ["left", "selected"])
        # Not on a larger table: the exact test here is for 2 x 2. With an expected count below 1
        # the chi-square request stops, and names nothing ...
        larger = R.make_context((), table=[[1, 0, 3], [0, 1, 3]], declared_independent=True)
        stopped = R.route("chi_square", larger)
        self.assertEqual((stopped.selected, stopped.status), (None, "blocked"))
        self.assertEqual(stopped.recommendations, ())
        # It stops as itself, with its own reason: the exact test was probed, never entered.
        self.assertEqual([step.procedure for step in stopped.trace], ["chi_square_independence"])
        self.assertTrue(stopped.notes[0].startswith("Chi-square test of independence does not run"), stopped.notes)
        # ... and with small expected counts that are not below 1 it runs, with the finding reported
        small = R.route("chi_square", R.make_context((), table=[[3, 1, 1], [1, 3, 1]], declared_independent=True))
        self.assertEqual((small.selected, small.status), ("chi_square_independence", "caveats"))
        self.assertEqual(small.violated, ("expected_frequencies",))
        # ... and an adequate table is not touched
        fine = R.route("chi_square", R.make_context((), table=[[30, 20], [25, 35]], declared_independent=True))
        self.assertEqual((fine.selected, fine.status), ("chi_square_independence", "clear"))


class TheDesignIsSettledFirstTest(SimpleTestCase):
    def test_nothing_is_computed_until_the_unit_of_analysis_is_settled(self):
        clean = [_scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)]
        wild = [np.exp(_scores(12, scale=2.0)), _scores(12, 0.4, 3, 9.0), np.round(_scores(12, 0.2, 7))]
        for spec in P.REGISTRY.values():
            if spec.family == "contingency":
                contexts = [R.make_context((), table=[[30, 20], [25, 35]]), R.make_context((), table=[[3, 1], [1, 3]])]
            else:
                k = {"one_sample": 1, "two_independent": 2, "matched": 2, "correlation": 2, "regression": 2}.get(spec.family, 3)
                contexts = [R.make_context(clean[:k]), R.make_context(wild[:k])]
            answers = []
            for ctx in contexts:
                calls = []
                decision = R.route(spec.key, ctx, diagnostics=_stand_ins(calls))
                self.assertEqual((decision.status, decision.selected), ("blocked", None), spec.key)
                self.assertLessEqual(set(calls), DECLARED, spec.key)
                self.assertIsNone(decision.assumptions_satisfied)
                self.assertIsNone(decision.confidence_score)
                answers.append((decision.status, decision.not_checked, decision.violated))
            self.assertEqual(answers[0], answers[1], f"{spec.key}: the answer depends on the data")

    def test_the_other_policy_reports_an_undeclared_unit_and_does_not_stop(self):
        ctx = R.make_context([_scores(12), _scores(12, 0.4, 3)], outcome_type="continuous", policy=R.SCOPED_POLICY)
        decision = R.route("welch_t", ctx)
        self.assertEqual((decision.selected, decision.status), ("welch_t", "unverified"))
        self.assertEqual(decision.not_checked, ("unit_independence",))
        self.assertIsNone(decision.confidence_score)
        self.assertIsNone(decision.assumptions_satisfied)
        # a matched test never assumes its own pairing, under either policy
        paired = R.route("paired_t", ctx)
        self.assertEqual(paired.status, "blocked")

    def test_a_declared_outcome_type_stops_a_test_of_means_and_names_the_rank_test(self):
        groups = [_scores(12), _scores(12, 0.4, 3)]
        calls = []
        ctx = R.make_context(groups, declared_independent=True, outcome_type="ordinal")
        decision = R.route("welch_t", ctx, diagnostics=_stand_ins(calls))
        self.assertEqual(decision.status, "blocked")
        self.assertEqual([k for k, _ in decision.recommendations], ["mann_whitney_u"])
        self.assertLessEqual(set(calls), CAN_STOP)
        for kind in ("count", "binary"):
            stopped = R.route("welch_t", R.make_context(groups, declared_independent=True, outcome_type=kind))
            self.assertEqual((stopped.status, stopped.recommendations), ("blocked", ()))
        # a rank test has no outcome-type rule
        rank = R.route("mann_whitney_u", ctx)
        self.assertEqual(rank.selected, "mann_whitney_u")

    def test_complete_blocks_name_a_blocked_test_of_the_same_kind(self):
        two = [_scores(12), _scores(12, 0.4, 3)]
        three = two + [_scores(12, 0.2, 7)]
        expected = [("welch_t", two, "paired_t"), ("independent_t", two, "paired_t"),
                    ("mann_whitney_u", two, "wilcoxon_signed_rank"), ("one_way_anova", three, "repeated_measures_anova"),
                    ("welch_anova", three, "repeated_measures_anova"), ("kruskal_wallis", three, "friedman"),
                    ("one_way_anova", two, "paired_t"), ("kruskal_wallis", two, "wilcoxon_signed_rank")]
        for requested, groups, named in expected:
            with self.subTest(requested=requested, groups=len(groups)):
                ctx = R.make_context(groups, unit_ids=[_ids(12) for _ in groups], outcome_type="continuous")
                decision = R.route(requested, ctx)
                self.assertEqual((decision.status, decision.selected), ("blocked", None))
                self.assertEqual([k for k, _ in decision.recommendations], [named])
                # the named test, requested on the same input, runs
                self.assertEqual(R.route(named, ctx).selected, named)

    def test_a_matched_test_given_independent_groups_names_the_independent_test(self):
        two = [_scores(12), _scores(12, 0.4, 3)]
        three = two + [_scores(12, 0.2, 7)]
        expected = [("paired_t", two, "welch_t"), ("wilcoxon_signed_rank", two, "mann_whitney_u"),
                    ("sign_test", two, "mann_whitney_u"), ("repeated_measures_anova", three, "welch_anova"),
                    ("friedman", three, "kruskal_wallis")]
        for requested, groups, named in expected:
            with self.subTest(requested=requested):
                ctx = R.make_context(groups, declared_independent=True, outcome_type="continuous")
                decision = R.route(requested, ctx)
                self.assertEqual(decision.status, "blocked")
                self.assertEqual([k for k, _ in decision.recommendations], [named])

    def test_a_design_that_contradicts_itself_stops_every_request_and_names_nothing(self):
        two = [_scores(12), _scores(12, 0.4, 3)]
        with self.assertRaises(GuardianInputError):
            R.make_context(two, matched=True, declared_independent=True)
        # declared independent, with identifiers in which every unit appears in both groups
        clash = R.make_context(two, declared_independent=True, unit_ids=[_ids(12), _ids(12)], outcome_type="continuous")
        for requested in ("welch_t", "independent_t", "mann_whitney_u", "paired_t", "wilcoxon_signed_rank"):
            decision = R.route(requested, clash)
            self.assertEqual((decision.status, decision.recommendations), ("blocked", ()), requested)

    def test_units_in_more_than_one_group_but_not_in_all_stop_the_request(self):
        a, b = _scores(12), _scores(12, 0.4, 3)
        partly = [_ids(12), _ids(6) + _ids(6, "v")]
        for requested in ("welch_t", "paired_t"):
            decision = R.route(requested, R.make_context([a, b], unit_ids=partly, outcome_type="continuous"))
            self.assertEqual((decision.status, decision.recommendations), ("blocked", ()), requested)

    def test_the_wrong_number_of_groups_names_a_form_only_if_that_form_would_run(self):
        two = [_scores(12), _scores(12, 0.4, 3)]
        cases = [
            ("repeated_measures_anova", dict(matched=True, outcome_type="continuous"), ["paired_t"]),
            ("friedman", dict(matched=True), ["wilcoxon_signed_rank"]),
            ("repeated_measures_anova", dict(), []),                       # nothing declared: the form would stop too
            ("repeated_measures_anova", dict(matched=True, outcome_type="ordinal"), ["wilcoxon_signed_rank"]),
            ("friedman", dict(declared_independent=True), ["mann_whitney_u"]),
        ]
        for requested, declared, named in cases:
            with self.subTest(requested=requested, declared=sorted(declared)):
                decision = R.route(requested, R.make_context(two, **declared))
                self.assertEqual(decision.status, "blocked")
                self.assertEqual([k for k, _ in decision.recommendations], named)
        one = R.make_context([_scores(12, 0.5)], declared_independent=True, outcome_type="continuous")
        for requested, named in (("welch_t", "one_sample_t"), ("independent_t", "one_sample_t")):
            decision = R.route(requested, one)
            self.assertEqual(decision.status, "blocked")
            self.assertEqual([k for k, _ in decision.recommendations], [named])
        self.assertEqual(R.route("one_sample_t", one).selected, "one_sample_t")

    def test_a_request_that_does_not_fit_the_test_is_refused_not_certified(self):
        table_only = R.make_context((), table=[[30, 20], [25, 35]], declared_independent=True)
        decision = R.route("welch_t", table_only)
        self.assertEqual(decision.status, "blocked")
        self.assertIn("needs two groups of observations", decision.notes[0])
        no_table = R.route("chi_square", _independent([_scores(12), _scores(12, 0.4, 3)]))
        self.assertEqual(no_table.status, "blocked")
        self.assertIn("a contingency table of counts", no_table.notes[0])


class NothingUnassessedIsCalledClearTest(SimpleTestCase):
    def test_clear_only_when_every_assumption_was_assessed(self):
        decision = R.route("welch_t", _independent([_scores(20), _scores(20, 0.3, 5)]))
        self.assertEqual(decision.status, "clear")
        self.assertIs(decision.assumptions_satisfied, True)
        self.assertEqual(decision.confidence_score, 1.0)
        self.assertEqual(decision.not_checked, ())

    def test_an_undeclared_outcome_type_is_not_assessed(self):
        decision = R.route("welch_t", R.make_context([_scores(20), _scores(20, 0.3, 5)], declared_independent=True))
        self.assertEqual(decision.status, "unverified")
        self.assertEqual(decision.not_checked, ("outcome_type",))
        self.assertIsNone(decision.confidence_score)
        self.assertIsNone(decision.assumptions_satisfied)

    def test_a_check_that_could_not_be_made_gives_no_score_and_does_not_stop(self):
        triplicates = [np.array([21.3, 21.3, 21.5]), np.array([22.9, 23.1, 23.4])]
        decision = R.route("welch_t", _independent(triplicates))
        self.assertEqual((decision.selected, decision.status), ("welch_t", "unverified"))
        self.assertIn("normality", decision.not_checked)
        self.assertIsNone(decision.confidence_score)
        self.assertEqual(decision.critical_findings, ())

    def test_a_violation_that_was_found_outranks_a_check_that_was_not_made(self):
        groups = [np.array([21.3, 21.3, 21.5, 21.3, 21.5, 21.3]), _scores(6, 22.0, scale=9.0)]
        decision = R.route("independent_t", _independent(groups))
        self.assertEqual(decision.status, "caveats")
        self.assertIn("normality", decision.not_checked)
        self.assertIn("equal_variance", decision.violated)
        self.assertIsNone(decision.confidence_score)
        self.assertIs(decision.assumptions_satisfied, False)

    def test_three_procedures_are_never_clear(self):
        never = [s.key for s in P.REGISTRY.values() if any(a.diagnostic is None for a in s.assumptions)]
        self.assertEqual(never, ["wilcoxon_signed_rank", "spearman", "kendall"])
        paired = R.make_context([_scores(12), _scores(12, 0.4, 3)], matched=True, outcome_type="continuous")
        decision = R.route("wilcoxon_signed_rank", paired)
        self.assertEqual(decision.status, "unverified")
        self.assertEqual(decision.not_checked, ("symmetry_of_differences",))

    def test_no_distributional_check_can_stop_a_test(self):
        for spec in P.REGISTRY.values():
            for a in spec.assumptions:
                if a.kind == "diagnosed":
                    self.assertIn(a.on_violation, ("warn", "inform"), f"{spec.key}.{a.name}")

    def test_the_switch_skips_the_distributional_checks_only(self):
        groups = [np.exp(_scores(20, scale=2.0)), _scores(20, 0.3, 5)]
        calls = []
        off = R.make_context(groups, declared_independent=True, outcome_type="continuous", check_assumptions=False)
        decision = R.route("welch_t", off, diagnostics=_stand_ins(calls))
        self.assertEqual((decision.selected, decision.status), ("welch_t", "unverified"))
        self.assertFalse(decision.check_assumptions)
        self.assertEqual(set(calls), {"unit_independence", "outcome_type"})
        # (the variance check is information for Welch's test, so it is not among the unchecked)
        self.assertEqual(decision.not_checked, ("normality", "outliers"))
        self.assertIsNone(decision.confidence_score)
        # the design rules are not switched off
        undeclared = R.make_context(groups, check_assumptions=False)
        self.assertEqual(R.route("welch_t", undeclared).status, "blocked")
        # a test with no distributional check has nothing to skip; the request is still recorded
        table = R.make_context((), table=[[30, 20], [25, 35]], declared_independent=True, check_assumptions=False)
        chi = R.route("chi_square", table)
        self.assertEqual((chi.status, chi.check_assumptions), ("clear", False))

    def test_a_sequential_declaration_is_used_by_regression_only_and_every_other_test_says_so(self):
        x = np.arange(40.0)
        # the outcome first; its errors are a random walk: each follows the one before it
        y = 0.5 * x + np.cumsum(np.random.default_rng(1).normal(0, 1, 40))
        regression = R.route("linear_regression", R.make_context([y, x], declared_independent=True, sequential=True))
        self.assertIn("serial_independence", regression.violated)
        self.assertFalse(any("declaration was not used" in note for note in regression.notes))
        quiet = R.route("linear_regression", R.make_context([y, x], declared_independent=True))
        self.assertNotIn("serial_independence", quiet.violated + quiet.not_checked)
        other = R.route("pearson", R.make_context([x, y], declared_independent=True, sequential=True))
        self.assertTrue(any("declaration was not used" in note for note in other.notes))
        self.assertNotIn("serial_independence", {o.assumption for o in other.trace[-1].outcomes})


class RandomRequestsTest(SimpleTestCase):
    """Rules that must hold for every request, checked on 900 random draws (fixed seeds)."""

    NAMES = [(alias, s.key) for s in P.REGISTRY.values() for alias in (s.key,) + s.aliases]

    @staticmethod
    def _ids(rng, groups, style):
        sizes = [len(g) for g in groups]
        if style == "distinct":
            out, c = [], 0
            for m in sizes:
                out.append([f"u{c + j}" for j in range(m)])
                c += m
            return out
        if style == "every unit once in each group":
            m = min(sizes)
            return [[f"u{j}" for j in (list(range(m)) + list(range(100, 100 + k - m)))] for k in sizes]
        if style == "same units, shuffled":
            m = min(sizes)
            return [[f"u{j}" for j in (list(rng.permutation(m)) + list(range(100, 100 + k - m)))] for k in sizes]
        if style == "repeated inside one group":
            return [[f"g{i}u{j // 2}" for j in range(m)] for i, m in enumerate(sizes)]
        if style == "partly shared":
            return [[f"u{j}" if j % 2 == 0 else f"g{i}u{j}" for j in range(m)] for i, m in enumerate(sizes)]
        return [[f"rep{j % 6 + 1}" for j in range(m)] for m in sizes]

    def _request(self, rng):
        alias, key = self.NAMES[int(rng.integers(0, len(self.NAMES)))]
        spec = P.REGISTRY[key]
        k, n = int(rng.integers(1, 6)), int(rng.integers(2, 25))
        equal = rng.random() < 0.7
        groups = [rng.normal(0.3 * i, 1 + (i if rng.random() < 0.3 else 0), n if equal else int(rng.integers(2, 25)))
                  for i in range(k)]
        kw = {}
        r = rng.random()
        if r < 0.30:
            kw["declared_independent"] = True
        elif r < 0.55:
            kw["matched"] = True
        style = [None, None, "distinct", "every unit once in each group", "same units, shuffled",
                 "repeated inside one group", "partly shared", "reused labels"][int(rng.integers(0, 8))]
        if style:
            kw["unit_ids"] = self._ids(rng, groups, style)
        outcome = [None, "continuous", "ordinal", "count", "binary"][int(rng.integers(0, 5))]
        if outcome:
            kw["outcome_type"] = outcome
        if spec.family == "contingency" or rng.random() < 0.05:
            dims = (2, 2) if rng.random() < 0.55 else (int(rng.integers(2, 4)), int(rng.integers(2, 5)))
            kw["table"] = rng.integers(0, 12 if rng.random() < 0.5 else 60, dims).tolist()
            if rng.random() < 0.8:
                groups, kw = [], {a: b for a, b in kw.items() if a != "unit_ids"}
        if rng.random() < 0.25:
            kw["check_assumptions"] = False
        if rng.random() < 0.2:
            kw["policy"] = R.SCOPED_POLICY
        if rng.random() < 0.15:
            kw["sequential"] = True
        return alias, key, groups, kw

    def test_the_rules_hold_for_every_request(self):
        routed = named = stopped = 0
        for seed in (20261117, 7, 12345):
            rng = np.random.default_rng(seed)
            for _ in range(300):
                alias, key, groups, kw = self._request(rng)
                tag = (seed, alias, sorted(kw), [len(g) for g in groups])
                try:
                    ctx = R.make_context(groups, **kw)
                except GuardianInputError:
                    continue
                routed += 1
                calls = []
                full = R.route(alias, ctx, diagnostics=_stand_ins(calls))
                full_calls = list(calls)
                del calls[:]
                probe = R.route(alias, ctx, diagnostics=_stand_ins(calls), _probe=True)
                # the test that runs is the requested one, none, or Fisher for chi-square on a 2 x 2 table
                self.assertIn(full.selected, (None, key, "fisher_exact"), tag)
                if full.selected == "fisher_exact" and key != "fisher_exact":
                    self.assertEqual((key, np.asarray(kw["table"]).shape), ("chi_square_independence", (2, 2)), tag)
                self.assertEqual(full.rerouted, full.selected is not None and full.selected != key, tag)
                self.assertEqual(full.status == "blocked", full.selected is None, tag)
                # a probe agrees with the full run on whether the test stops, and computes only what can stop it
                self.assertEqual(probe.status == "blocked", full.status == "blocked", tag)
                self.assertLessEqual(set(calls), CAN_STOP, tag)
                if probe.status != "blocked":
                    # a probe says that the test would run and nothing else: no finding, no named test
                    self.assertEqual((probe.status, probe.recommendations, probe.critical_findings),
                                     ("unverified", (), ()), tag)
                # nothing of a probe is shown
                shown = {step.procedure for step in full.trace}
                self.assertLessEqual(shown, {key, "fisher_exact"} if key == "chi_square_independence" else {key}, tag)
                # the three summary fields follow one rule
                if full.status == "blocked":
                    stopped += 1
                    self.assertLessEqual(set(full_calls), CAN_STOP, tag)
                    self.assertIsNone(full.confidence_score, tag)
                    self.assertFalse(full.can_proceed, tag)
                    for name, _why in full.recommendations:
                        named += 1
                        self.assertNotEqual(name, key, tag)
                        again = R.route(name, ctx, diagnostics=_stand_ins())
                        self.assertEqual(again.selected, name, tag + (name,))
                else:
                    if full.not_checked:
                        self.assertNotEqual(full.status, "clear", tag)
                        self.assertIsNone(full.confidence_score, tag)
                        self.assertIsNot(full.assumptions_satisfied, True, tag)
                    if full.status == "clear":
                        self.assertEqual((full.violated, full.not_checked), ((), ()), tag)
                        self.assertIs(full.assumptions_satisfied, True, tag)
                    if full.violated:
                        self.assertIs(full.assumptions_satisfied, False, tag)
                # the switch never changes whether a test stops, and is recorded
                self.assertEqual(full.check_assumptions, kw.get("check_assumptions", True), tag)
                flipped = dict(kw, check_assumptions=not kw.get("check_assumptions", True))
                other = R.route(alias, R.make_context(groups, **flipped), diagnostics=_stand_ins())
                self.assertEqual(other.status == "blocked", full.status == "blocked", tag)
        # the draw must exercise the rules, not skip them
        self.assertGreater(routed, 600)
        self.assertGreater(stopped, 300)
        self.assertGreater(named, 30)


class BoundValidatorsTest(SimpleTestCase):
    def test_every_diagnostic_of_the_registry_is_bound_exactly_once(self):
        self.assertEqual(set(R.DIAGNOSTICS), set(P.active_diagnostics()))
        self.assertEqual(set(R.DIAGNOSTICS), set(P.DIAGNOSTIC_NAMES))

    def test_an_unbound_diagnostic_is_an_error_on_every_request_not_a_skipped_check(self):
        table = {k: v for k, v in R.DIAGNOSTICS.items() if k != "outliers"}
        for kw in ({}, {"declared_independent": True}, {"declared_independent": True, "outcome_type": "ordinal"}):
            with self.assertRaises(R.UnboundDiagnosticError):
                R.route("welch_t", R.make_context([_scores(12), _scores(12, 0.4, 3)], **kw), diagnostics=table)

    def test_a_bound_validator_that_raises_has_not_passed(self):
        with mock.patch.object(SimilarShapesValidator, "validate", side_effect=RuntimeError("validator blew up")):
            decision = R.route("mann_whitney_u", _independent([_scores(20), _scores(20, 0.3, 5)]))
        self.assertEqual(decision.status, "unverified")
        self.assertEqual(decision.not_checked, ("similar_shapes",))
        self.assertIsNone(decision.confidence_score)

    def test_a_check_of_the_router_itself_that_raises_has_not_passed_either(self):
        with mock.patch.dict(R.DIAGNOSTICS, {"outliers": mock.Mock(side_effect=RuntimeError("the check blew up"))}):
            decision = R.route("welch_t", _independent([_scores(20), _scores(20, 0.3, 5)]))
        self.assertEqual((decision.status, decision.not_checked, decision.confidence_score), ("unverified", ("outliers",), None))

    def test_a_regression_handed_three_arrays_is_assessed_by_every_check(self):
        x = np.arange(1.0, 21.0)
        ctx = R.make_context([x, 2 * x + _scores(20), _scores(20, roll=3)], declared_independent=True)
        decision = R.route("linear_regression", ctx)
        self.assertEqual(decision.selected, "linear_regression")
        # the checks of a regression are the router's own and take any number of predictors (the
        # validator that was bound for the spread of the residuals took one, and said so)
        self.assertNotIn("linearity", decision.not_checked)
        self.assertNotIn("homoscedasticity", decision.not_checked)
        self.assertNotIn("residual_normality", decision.not_checked)

    def test_a_borderline_critical_finding_of_the_spread_of_the_residuals_is_a_warning_as_in_the_engine(self):
        """The variance of the residuals differs more than fourfold between the halves in both: the one
        whose p-value is above the borderline of the policy is a warning, the other is critical."""
        def spread(n, seed):
            x = np.linspace(1.0, 10.0, n)
            decision = R.route("linear_regression", _independent([2.0 * x + np.random.default_rng(seed).normal(size=n) * x, x]))
            return decision, next(o for o in decision.trace[-1].outcomes if o.assumption == "homoscedasticity")
        borderline, found = spread(24, 6)
        self.assertTrue(R.DEFAULT_POLICY.borderline_p < found.p_value < 0.05 and found.details["variance_ratio"] > 4.0)
        self.assertEqual((found.severity, "homoscedasticity" in borderline.critical_findings), ("warning", False))
        clear_cut, found = spread(120, 11)
        self.assertTrue(found.p_value < R.DEFAULT_POLICY.borderline_p and found.details["variance_ratio"] > 4.0)
        self.assertEqual((found.severity, "homoscedasticity" in clear_cut.critical_findings), ("critical", True))

    def test_normality_above_five_thousand_observations_uses_anderson_darling_as_the_engine_does(self):
        big = _scores(5001)
        with mock.patch.object(R.stats, "shapiro", side_effect=AssertionError("Shapiro-Wilk must not be called")):
            statistic, p = R._shapiro(big)
        self.assertGreater(p, 0.05)
        with mock.patch.object(R.stats, "anderson", side_effect=AssertionError("Anderson-Darling must not be called")):
            R._shapiro(_scores(5000))


class OneGradingPolicyTest(SimpleTestCase):
    """GuardianCore.check() answers from the router, so one policy grades normality and equality of
    variance. Until it did, the validators with their contextual adjuster graded for the check and the
    policy functions of the router for the engine, and the two differed in one case."""

    NAMES = {"normality": "normality", "normality_of_differences": "normality", "equal_variance": "variance_homogeneity"}

    @staticmethod
    def _draw(rng, n):
        kind = int(rng.integers(0, 5))
        if kind == 0:
            return rng.normal(0, 1, n)
        if kind == 1:
            return rng.lognormal(0, rng.choice([0.4, 0.8, 1.5]), n)
        if kind == 2:
            return rng.normal(0, rng.choice([2.0, 3.0, 6.0]), n)
        if kind == 3:
            return rng.standard_t(3, n)
        return np.round(rng.normal(0, 1, n) * 2) / 2

    def _grades(self, which, groups):
        declared = {"matched": True} if which == "paired_t" else {"declared_independent": True}
        decision = R.route(which, R.make_context(groups, outcome_type="continuous", policy=R.SCOPED_POLICY, **declared))
        router = {}
        for outcome, action in zip(decision.trace[-1].outcomes, decision.trace[-1].actions):
            if outcome.assumption in self.NAMES and action != "inform":
                router[self.NAMES[outcome.assumption]] = (
                    "not_evaluable" if outcome.status is Status.NOT_EVALUABLE
                    else outcome.severity if outcome.status is Status.VIOLATED else "none")
        report = GuardianCore().check(groups, which, outcome_type="continuous", **declared)
        check = {name: "none" for name in router}
        check.update({v.assumption: v.severity for v in report.violations if v.assumption in router})
        check.update({e["assumption"]: "not_evaluable" for e in report.not_evaluable if e["assumption"] in router})
        return router, check

    def test_the_check_reports_the_grade_the_router_gives(self):
        rng = np.random.default_rng(20261117)
        sizes = [4, 6, 10, 15, 25, 30, 40, 80]
        compared, graded = 0, set()
        for _ in range(120):
            which = ["independent_t", "one_way_anova", "paired_t", "one_sample_t", "pearson"][int(rng.integers(0, 5))]
            n = int(rng.choice(sizes))
            k = {"independent_t": 2, "paired_t": 2, "pearson": 2, "one_sample_t": 1}.get(which, int(rng.integers(2, 5)))
            equal = which in ("paired_t", "pearson") or rng.random() < 0.6
            groups = [self._draw(rng, n if equal else int(rng.choice(sizes))) for _ in range(k)]
            router, check = self._grades(which, groups)
            self.assertEqual(router, check, (which, [len(g) for g in groups]))
            compared += len(router)
            graded.update(check.values())
        self.assertGreater(compared, 150)
        self.assertEqual(graded, {"none", "minor", "warning", "critical"})   # every grade occurred

    def test_two_balanced_groups_get_one_grade_under_both_names(self):
        # A one-way ANOVA on two groups is the pooled t-test (F = t squared), so the same data get the
        # same grade. v1.2.0 downgraded unequal variances in a balanced design by the NAME of the test:
        # a warning for "anova", critical for the t-test. The downgrade is for three or more groups.
        groups = [_scores(40), _scores(40, roll=11, scale=6.0)]
        guardian = GuardianCore()
        declared = {"declared_independent": True, "outcome_type": "continuous"}
        grade = {}
        for name in ("one_way_anova", "independent_t"):
            report = guardian.check(groups, name, **declared)
            grade[name] = {v.assumption: v.severity for v in report.violations}["variance_homogeneity"]
        self.assertEqual(grade, {"one_way_anova": "critical", "independent_t": "critical"})
        three = guardian.check(groups + [_scores(40, roll=5)], "one_way_anova", **declared)
        self.assertEqual({v.assumption: v.severity for v in three.violations}["variance_homogeneity"], "warning")


class ContextTest(SimpleTestCase):
    def test_the_input_is_cleaned_once_and_refused_loudly(self):
        a, b = _scores(12), _scores(12, 0.4, 3)
        with self.assertRaises(GuardianInputError):
            R.make_context([a, b], unit_ids=[_ids(12), _ids(11)])
        with self.assertRaises(GuardianInputError):
            R.make_context([a, np.append(b[:-1], np.inf)])
        with self.assertRaises(GuardianInputError):
            R.make_context([np.full(8, 5.0), np.full(8, 7.0)])
        with self.assertRaises(GuardianInputError):
            R.make_context([a, b], outcome_type="interval")
        # Two columns that differ by a constant do vary. They are read; whether a statistic is defined
        # on them is the procedure's rule (a paired t-test stops, a sign test runs).
        constant_shift = R.make_context([np.arange(12.0), np.arange(12.0) + 2.0], matched=True)
        self.assertEqual(constant_shift.sizes, (12, 12))
        self.assertEqual(R.route("paired_t", constant_shift).status, "blocked")
        self.assertEqual(R.route("sign_test", constant_shift).selected, "sign_test")
        with self.assertRaises(GuardianInputError):
            R.make_context(())
        ctx = R.make_context([np.append(a, np.nan), b])
        self.assertEqual(ctx.sizes, (12, 12))
        self.assertEqual(ctx.missing, ("1 missing value(s) were removed from group 1",))
        self.assertEqual([r.size for r in ctx.as_supplied], [13, 12])

    def test_input_that_cannot_be_read_is_refused_not_converted(self):
        a, b = _scores(12), _scores(12, 0.4, 3)
        ids = _ids(12)
        refused = {
            "a table sent as one group": dict(groups=[np.vstack([a, b]), b]),
            "a group that is one number": dict(groups=[5.0, b]),
            "a group of text": dict(groups=[["x", "y", "z"], b]),
            "a ragged group": dict(groups=[[[1.0, 2.0], [3.0]], b]),
            "alpha of 0": dict(groups=[a, b], alpha=0),
            "alpha of 1": dict(groups=[a, b], alpha=1),
            "alpha above 1": dict(groups=[a, b], alpha=1.5),
            "alpha that is not a number": dict(groups=[a, b], alpha="0.05"),
            "alpha that is true": dict(groups=[a, b], alpha=True),
            "alpha that is NaN": dict(groups=[a, b], alpha=float("nan")),
            "an outcome type in a list": dict(groups=[a, b], outcome_type=["continuous"]),
            "identifiers that are one text": dict(groups=[a, b], unit_ids="u1"),
            "identifiers that are a number": dict(groups=[a, b], unit_ids=7),
            "identifiers that are numbers, not lists": dict(groups=[a, b], unit_ids=[7, 8]),
            "identifiers by name": dict(groups=[a, b], unit_ids={"a": ids, "b": ids}),
            "a text of the group's length for a group": dict(groups=[a, b], unit_ids=["abcdefghijkl", ids]),
            "a missing identifier": dict(groups=[a, b], unit_ids=[[None] + ids[1:], ids]),
            "an identifier that is NaN": dict(groups=[a, b], unit_ids=[[float("nan")] + ids[1:], ids]),
            "an identifier that is a list": dict(groups=[a, b], unit_ids=[[[1]] + ids[1:], ids]),
            "a table with text": dict(groups=(), table=[["a", 1], [2, 5]]),
            # A group is one column of numbers. A column vector and a row vector have two dimensions:
            # reading them as a column would be flattening what was sent.
            "a column vector for a group": dict(groups=[a.reshape(-1, 1), b]),
            "a row vector for a group": dict(groups=[a, b.reshape(1, -1)]),
        }
        for what, arguments in refused.items():
            with self.subTest(what):
                groups = arguments.pop("groups")
                with self.assertRaises(GuardianInputError):
                    R.make_context(groups, **arguments)
        # Numbers may be identifiers.
        ctx = R.make_context([a, b], unit_ids=[list(range(12)), list(range(12, 24))])
        self.assertEqual(ctx.sizes, (12, 12))
        np.testing.assert_array_equal(ctx.groups[0], a)
        self.assertEqual(R.make_context([a, b], alpha=0.01).alpha, 0.01)

    def test_a_matched_design_drops_the_whole_unit(self):
        a, b = _scores(12), _scores(12, 0.4, 3)
        a = a.copy()
        a[3] = np.nan
        ctx = R.make_context([a, b], matched=True, unit_ids=[_ids(12), _ids(12)])
        self.assertEqual(ctx.sizes, (11, 11))
        self.assertEqual(ctx.missing, ("1 unit(s) with a missing value were removed",))
        # the identifiers stay as supplied: the design is read from them, and a missing value does not change it
        self.assertEqual(ctx.unit_ids[1], tuple(_ids(12)))

    def test_rows_are_aligned_by_identifier_for_a_matched_test(self):
        a, b = _scores(12), _scores(12, 0.4, 3)
        order = list(np.random.default_rng(5).permutation(12))
        ctx = R.make_context([a, b[order]], unit_ids=[_ids(12), [f"u{i}" for i in order]], outcome_type="continuous")
        prepared = R._prepare(P.REGISTRY["paired_t"], ctx)
        np.testing.assert_array_equal(prepared.groups[1], b)
        self.assertEqual(R.route("paired_t", ctx).selected, "paired_t")

    def test_the_fingerprint_follows_the_registry_and_the_policy(self):
        base = R.ruleset_hash()
        self.assertEqual(len(base), 12)
        self.assertNotEqual(R.ruleset_hash(policy=replace(R.DEFAULT_POLICY, clt_min_n=31)), base)
        changed = dict(P.REGISTRY)
        changed["welch_t"] = replace(changed["welch_t"], rank_counterpart=None)
        self.assertNotEqual(R.ruleset_hash(changed), base)
        self.assertEqual(R.route("welch_t", _independent([_scores(12), _scores(12, 0.4, 3)])).ruleset, base)
