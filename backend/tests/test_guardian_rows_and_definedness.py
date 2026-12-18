"""
Three rules of the router, each with the defect it replaces.

Rows that belong together are removed together. Missing values were removed column by column unless
the design was declared matched. For a correlation that pairs values of different rows: on 40 rows
with r = 0.96, one missing value in each of two columns gave r = 0.48, reported as clear.

A test the router lets run, or names, returns a result. Whether a statistic can be computed on
the data was known to the executor only, so the router selected or named a test and the executor
then refused it (a correlation with a constant variable, Welch's ANOVA with a constant group,
repeated measures without residual variation).

"No variation" is judged with a tolerance. The range was compared with exactly zero: 10.1 - 0.1
and 20.1 - 10.1 differ in the last bit, some constant shifts were therefore not seen as constant,
and a paired t-test on such "differences" returned t = -4e15.

Every test here runs the real router, the real validators and the real engine.
"""
import math
import warnings

import numpy as np
from django.test import SimpleTestCase
from scipy import stats

from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.guardian_core import GuardianInputError
from core.guardian.outcomes import CheckOutcome, Reason, Status
from core.guardian.router import GuardianExecutionError
from core.services.cascade_engine import AutonomousCascadeEngine, one_way_anova, rm_anova_greenhouse_geisser

ENGINE = AutonomousCascadeEngine()


def normal_scores(n, sd=1.0, mean=0.0):
    """A sample that is as normal as n points can be (deterministic)."""
    return mean + sd * stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n)


def decide(requested, groups=(), **context):
    """Route a request with the unit of analysis and the outcome type declared, as an interface does."""
    if not context.get("matched") and context.get("unit_ids") is None:
        context.setdefault("declared_independent", True)
    context.setdefault("outcome_type", "continuous")
    ctx = R.make_context(groups, **context)
    return R.route(requested, ctx), ctx


def run(decision, ctx):
    """The result of the selected test, or None when nothing runs."""
    return None if decision.selected is None else ENGINE._execute(decision, ctx)


def outcome(decision, assumption):
    return next(o for o in decision.trace[-1].outcomes if o.assumption == assumption)


def forty_rows():
    rng = np.random.default_rng(5)
    x = rng.normal(0, 1, 40)
    y = x + rng.normal(0, 0.25, 40)
    xm, ym = x.copy(), y.copy()
    xm[3], ym[17] = np.nan, np.nan
    return rng, y, xm, ym


class RowsThatBelongTogetherTest(SimpleTestCase):
    def setUp(self):
        self.rng, self.y, self.xm, self.ym = forty_rows()
        self.keep = np.isfinite(self.xm) & np.isfinite(self.ym)

    def test_a_correlation_is_computed_on_the_complete_rows(self):
        for requested, reference in (("pearson", stats.pearsonr), ("spearman", stats.spearmanr), ("kendall", stats.kendalltau)):
            with self.subTest(requested=requested):
                d, ctx = decide(requested, [self.xm, self.ym])
                result = run(d, ctx)
                expected = reference(self.xm[self.keep], self.ym[self.keep])
                self.assertAlmostEqual(result.statistic, float(expected[0]), places=12)
                self.assertAlmostEqual(result.p_value, float(expected[1]), places=12)
                self.assertTrue(any("2 row(s) with a missing value in any variable were removed" in n for n in d.notes))
                column_by_column = reference(self.xm[np.isfinite(self.xm)], self.ym[np.isfinite(self.ym)])[0]
                self.assertGreater(abs(column_by_column - expected[0]), 0.3)     # the answer this test exists to prevent
        self.assertEqual(round(run(*decide("pearson", [self.xm, self.ym])).statistic, 4), 0.9586)

    def test_the_checks_see_the_rows_the_test_sees(self):
        d, _ = decide("pearson", [self.xm, self.ym])
        self.assertEqual(outcome(d, "normality").details["n_min"], 38)

    def test_lengths_are_judged_as_supplied(self):
        # 40 and 41 values that both shrink to 39 are not 39 rows
        d, _ = decide("pearson", [self.xm, np.append(self.ym, np.nan)])
        self.assertEqual(d.status, "blocked")
        self.assertTrue(any("two variables of equal length" in n and "40, 41" in n for n in d.notes))

    def test_a_paired_design_by_declaration_and_by_identifiers_in_another_order(self):
        paired = stats.ttest_rel(self.xm[self.keep], self.ym[self.keep]).pvalue
        d, ctx = decide("paired_t", [self.xm, self.ym], matched=True)
        self.assertAlmostEqual(run(d, ctx).p_value, paired, places=12)
        ids = [f"S{i}" for i in range(40)]
        order = self.rng.permutation(40)
        shuffled = dict(unit_ids=[ids, [ids[i] for i in order]])
        d, ctx = decide("paired_t", [self.xm, self.ym[order]], **shuffled)
        self.assertEqual(d.selected, "paired_t")
        self.assertAlmostEqual(run(d, ctx).p_value, paired, places=12)
        self.assertTrue(any("2 unit(s) with a missing value were removed" in n for n in d.notes))
        self.assertEqual(outcome(d, "matching_complete").message, "38 complete units.")
        # The design is read from the identifiers as supplied; a missing value does not change it.
        # (Read after cleaning, these identifiers no longer formed complete blocks, and the advice
        # was a mixed model instead of the paired test.)
        d, _ = decide("welch_t", [self.xm, self.ym[order]], **shuffled)
        self.assertEqual((d.status, [k for k, _ in d.recommendations]), ("blocked", ["paired_t"]))

    def test_three_conditions(self):
        ids = [f"S{i}" for i in range(40)]
        order = self.rng.permutation(40)
        zm = self.y + self.rng.normal(0, 0.25, 40)
        zm[29] = np.nan
        complete = self.keep & np.isfinite(zm)
        d, ctx = decide("friedman", [self.xm, self.ym, zm], matched=True)
        expected = stats.friedmanchisquare(self.xm[complete], self.ym[complete], zm[complete]).pvalue
        self.assertAlmostEqual(run(d, ctx).p_value, expected, places=12)
        d, ctx = decide("rm_anova", [self.xm, self.ym[order], zm[order]],
                        unit_ids=[ids, [ids[i] for i in order], [ids[i] for i in order]])
        expected = rm_anova_greenhouse_geisser([self.xm[complete], self.ym[complete], zm[complete]])["p_value"]
        self.assertAlmostEqual(run(d, ctx).p_value, expected, places=12)

    def test_independent_groups_are_still_cleaned_group_by_group(self):
        d, ctx = decide("welch_t", [self.xm, self.ym])
        expected = stats.ttest_ind(self.xm[np.isfinite(self.xm)], self.ym[np.isfinite(self.ym)], equal_var=False).pvalue
        self.assertAlmostEqual(run(d, ctx).p_value, expected, places=12)
        self.assertEqual(sum("missing value(s) were removed from group" in n for n in d.notes), 2)

    def test_too_few_complete_rows(self):
        few = [np.array([1.0, np.nan, 3.0, np.nan, 5.5]), np.array([2.0, 1.0, np.nan, 4.0, 5.0])]
        d, _ = decide("spearman", few)
        self.assertEqual(d.status, "blocked")
        self.assertTrue(any("at least 3 complete rows. 2 remained" in n for n in d.notes))
        d, _ = decide("kendall", [[1.0, 2.0], [2.0, 1.0]])
        self.assertEqual(d.status, "blocked")
        self.assertTrue(any("at least 3 complete rows. 2 were supplied" in n for n in d.notes))

    def test_per_unit_averaging_pairs_each_identifier_with_its_own_value(self):
        repeated = R.make_context([[1.0, np.nan, 3.0, 5.0], [10.0, 12.0, 14.0, np.nan]],
                                  unit_ids=[["a", "a", "b", "b"], ["c", "c", "d", "d"]])
        averaged = R.aggregate_by_unit(repeated)
        self.assertEqual([g.tolist() for g in averaged.groups], [[1.0, 4.0], [11.0, 14.0]])
        self.assertEqual(averaged.unit_ids, (("a", "b"), ("c", "d")))

    def test_the_identifiers_stay_as_supplied_and_the_note_says_what_was_removed(self):
        a = normal_scores(12).copy()
        a[3] = np.nan
        ids = [f"u{i}" for i in range(12)]
        ctx = R.make_context([a, np.roll(normal_scores(12), 5) + 0.4], matched=True, unit_ids=[ids, ids])
        self.assertEqual(ctx.sizes, (11, 11))
        self.assertEqual((len(ctx.unit_ids[0]), len(ctx.unit_ids[1])), (12, 12))
        self.assertEqual(ctx.missing, ("1 unit(s) with a missing value were removed",))
        self.assertEqual([r.size for r in ctx.as_supplied], [12, 12])


def _awkward_column(rng, n, base):
    kind = int(rng.integers(0, 9))
    if kind == 0:
        return rng.normal(0, 1, n)
    if kind == 1:
        return rng.lognormal(0, 1.5, n)
    if kind == 2:
        return np.round(rng.normal(3, 1.5, n))
    if kind == 3:
        return np.full(n, float(rng.integers(1, 9)))                        # a constant column
    if kind == 4 and base is not None and base.size == n:
        return base + float(rng.choice([0.1, 10.1, 1e6, -3.3, 0.0]))        # a constant shift
    if kind == 5 and base is not None and base.size == n:
        return base * float(rng.choice([2.0, -1.0]))
    if kind == 6:
        return rng.normal(1e6, 1e-3, n)                                     # tight values far from zero
    return np.round(rng.normal(0, 1, n), 1)


def _random_design(rng, n_groups, n):
    """A random combination of declarations and identifiers for groups of equal length n."""
    kind = int(rng.integers(0, 7))
    units = [f"U{i}" for i in range(n)]
    if kind == 0:
        return dict()
    if kind == 1:
        return dict(declared_independent=True)
    if kind == 2:
        return dict(matched=True)
    if kind == 3:   # complete blocks, each group in its own order
        return dict(unit_ids=[[units[i] for i in rng.permutation(n)] for _ in range(n_groups)])
    if kind == 4:   # every unit once
        return dict(unit_ids=[[f"g{g}_{u}" for u in units] for g in range(n_groups)])
    if kind == 5:   # partly overlapping
        return dict(unit_ids=[units] + [units[: n // 2] + [f"x{g}_{i}" for i in range(n - n // 2)]
                                        for g in range(1, n_groups)])
    return dict(unit_ids=[units for _ in range(n_groups)], declared_independent=True)


class ASelectedOrNamedTestReturnsAResultTest(SimpleTestCase):
    def setUp(self):
        self.a, self.c = normal_scores(10), np.roll(normal_scores(10), 6) + 2.0
        self.seven = np.full(10, 7.0)
        self.ids = [f"S{i}" for i in range(10)]
        self.order = np.random.default_rng(1).permutation(10)
        self.by_ids = dict(unit_ids=[self.ids, [self.ids[i] for i in self.order]])

    def test_a_statistic_that_is_not_defined_stops_the_request_with_the_reason(self):
        a, c, seven, ids, order = self.a, self.c, self.seven, self.ids, self.order
        stops = [("pearson", [a, seven], {}, "variable 2 takes a single value"),
                 ("spearman", [seven, a], {}, "variable 1 takes a single value"),
                 ("kendall", [a, seven], {}, "variable 2 takes a single value"),
                 ("welch_anova", [a, seven, c], {}, "group 2 has no variation"),
                 ("rm_anova", [a, a + 1.5, a - 4.0], dict(matched=True), "no residual variation"),
                 ("friedman", [a, a + 0.0, a.copy()], dict(unit_ids=[ids, ids, ids]), "nothing to rank"),
                 ("paired_t", [a, (a + 10.1)[order]], self.by_ids, "every within-pair difference is identical"),
                 ("wilcoxon_signed_rank", [a, a[order]], self.by_ids, "every difference is zero"),
                 ("sign_test", [a, a[order]], self.by_ids, "every difference is zero")]
        for requested, groups, design, why in stops:
            with self.subTest(requested=requested):
                d, ctx = decide(requested, groups, **design)
                self.assertEqual((d.status, d.selected), ("blocked", None))
                self.assertTrue(any(why in n for n in d.notes), d.notes)
                self.assertIsNone(d.assumptions_satisfied)
                self.assertEqual(d.recommendations, ())
                # no check is reported for a test that cannot run
                self.assertTrue(all(o.assumption in ("independence", "matching_complete", "unit_independence", "outcome_type")
                                    for o in d.trace[-1].outcomes))

    def test_a_table_with_an_empty_row_or_column_stops(self):
        for table, where in (([[12, 7], [0, 0]], "row 2"), ([[0, 9], [0, 4]], "column 1"),
                             ([[5, 0, 8], [6, 0, 3], [4, 0, 9]], "column 2"), ([[0, 0], [0, 0]], "row 1")):
            for requested in ("chi_square", "fisher_exact"):
                with self.subTest(table=table, requested=requested):
                    ctx = R.make_context(table=table, declared_independent=True)
                    d = R.route(requested, ctx)
                    self.assertEqual((d.status, d.selected, d.recommendations), ("blocked", None, ()))
                    self.assertTrue(any(f"{where} of the table holds no observations" in n for n in d.notes))

    def test_a_zero_cell_is_not_an_empty_category(self):
        ctx = R.make_context(table=[[9, 0], [3, 6]], declared_independent=True)
        d = R.route("chi_square", ctx)
        self.assertEqual(d.selected, "fisher_exact")
        self.assertAlmostEqual(run(d, ctx).p_value, stats.fisher_exact([[9, 0], [3, 6]])[1], places=12)

    def test_not_every_degenerate_input_is_undefined_for_every_test(self):
        a, c, seven, ids, order = self.a, self.c, self.seven, self.ids, self.order
        d, ctx = decide("classic_anova", [a, seven, c])
        self.assertEqual(d.selected, "one_way_anova")
        self.assertAlmostEqual(run(d, ctx).p_value, stats.f_oneway(a, seven, c).pvalue, places=12)
        d, ctx = decide("sign_test", [a + 10.1, a[order]], unit_ids=[ids, [ids[i] for i in order]])
        self.assertEqual(d.selected, "sign_test")
        self.assertAlmostEqual(run(d, ctx).p_value, 2 * 0.5 ** 10, places=15)
        d, ctx = decide("welch_t", [a, seven])
        with warnings.catch_warnings():          # scipy warns about the constant group; the value is right
            warnings.simplefilter("ignore")
            welch = stats.ttest_ind(a, seven, equal_var=False).pvalue
        self.assertEqual(d.selected, "welch_t")
        self.assertAlmostEqual(run(d, ctx).p_value, welch, places=12)

    def test_a_test_that_would_not_return_a_result_is_not_named(self):
        a, ids, order = self.a, self.ids, self.order
        d, _ = decide("welch_t", [a, (a + 10.1)[order]], **self.by_ids)
        self.assertEqual((d.status, d.recommendations), ("blocked", ()))
        d, _ = decide("welch_anova", [a, a + 1.5, a - 4.0], unit_ids=[ids, ids, ids])
        self.assertEqual((d.status, d.recommendations), ("blocked", ()))

    def test_on_awkward_data_every_selected_and_every_named_test_returns_a_result(self):
        # constant columns, constant shifts, tight values far from zero, ties, missing values, any number of groups
        rng = np.random.default_rng(20261117)
        specs = [s for s in P.REGISTRY.values() if s.executable and s.family != "contingency"
                 and ENGINE._get_executor(s.key) is not None]
        selected = named = stopped_undefined = 0
        for trial in range(2500):
            spec = specs[trial % len(specs)]
            n_groups = {"one_sample": 1, "k_independent": 3, "blocked": 3}.get(spec.family, 2)
            if trial % 6 == 0:
                n_groups = int(rng.integers(1, 5))
            n = int(rng.integers(3, 13))
            groups = []
            for g in range(n_groups):
                groups.append(_awkward_column(rng, n, groups[0] if groups else None) + (g if rng.random() < 0.5 else 0.0))
            if trial % 4 == 0:
                for g in groups:
                    g[rng.random(n) < 0.12] = np.nan
            design = _random_design(rng, n_groups, n)
            design["outcome_type"] = [None, "continuous"][int(rng.integers(0, 2))]
            try:
                ctx = R.make_context(groups, **design)
            except GuardianInputError:
                continue
            d = R.route(spec.key, ctx)
            if d.status == "blocked":
                stopped_undefined += any("single value" in n_ or "no variation" in n_ or "is zero" in n_
                                         or "identical" in n_ or "nothing to rank" in n_ for n_ in d.notes)
                for key, _ in d.recommendations:
                    again = R.route(key, ctx)
                    self.assertEqual(again.selected, key, (spec.key, key, design))
                    if ENGINE._get_executor(key) is not None:
                        result = run(again, ctx)
                        self.assertTrue(0.0 <= result.p_value <= 1.0, (spec.key, key, design))
                        named += 1
                continue
            result = run(d, ctx)          # raises if the router selected a test that cannot be computed
            self.assertTrue(0.0 <= result.p_value <= 1.0 and math.isfinite(result.statistic), (spec.key, design))
            selected += 1
        self.assertGreater(selected, 400)
        self.assertGreater(named, 150)
        self.assertGreater(stopped_undefined, 20)

    def test_an_executor_that_fails_raises_one_kind_of_error_with_the_reason(self):
        from unittest import mock

        d, ctx = decide("welch_t", [self.a, self.c])
        with mock.patch.object(AutonomousCascadeEngine, "_exec_welch_t", side_effect=ZeroDivisionError("division by zero")):
            with self.assertRaisesRegex(GuardianExecutionError, "could not be computed: division by zero"):
                AutonomousCascadeEngine()._execute(d, ctx)


class NoVariationIsJudgedWithATolerance(SimpleTestCase):
    def test_a_constant_shift_stops_the_paired_t_test_whatever_its_last_bit(self):
        base = np.array([0.1, 0.2, 0.3, 0.7, 1.1, 1.9, 2.3, 3.1])
        shifts = (0.1, 0.3, 1.1, 10.1, 100.3, 1e6 + 0.1, -7.7, 1.0 / 3.0)
        exact = [float(np.ptp((base + shift) - base)) == 0.0 for shift in shifts]
        self.assertFalse(all(exact))        # an exact comparison misses some of these
        ids = [f"S{i}" for i in range(8)]
        for shift in shifts:
            with self.subTest(shift=shift):
                # However the pairing is conveyed: declared, or by identifiers in another order.
                declared = decide("paired_t", [base + shift, base], matched=True)
                by_identifier = decide("paired_t", [base + shift, base[::-1]], unit_ids=[ids, ids[::-1]])
                for d, ctx in (declared, by_identifier):
                    self.assertEqual(d.status, "blocked")
                    self.assertTrue(any("every within-pair difference is identical" in n for n in d.notes), d.notes)
                    self.assertIsNone(run(d, ctx))
                # The two columns do vary, so the request is not refused, and the sign test is
                # defined on them: every difference has the same sign.
                for d, ctx in (decide("sign_test", [base + shift, base], matched=True),
                               decide("sign_test", [base + shift, base[::-1]], unit_ids=[ids, ids[::-1]])):
                    self.assertEqual(d.selected, "sign_test")
                    self.assertEqual(run(d, ctx).p_value, 2 * 0.5 ** 8)

    def test_differences_that_are_rounding_noise_are_identical_and_are_ties(self):
        base = np.array([0.1, 0.2, 0.3, 0.7, 1.1, 1.9, 2.3, 3.1])
        ids = [f"S{i}" for i in range(8)]
        noise = (base + 0.1) - 0.1
        self.assertTrue(np.any(noise != base))
        self.assertGreater(float(np.ptp(noise - base)), 0.0)
        for requested, why in (("paired_t", "every within-pair difference is identical"),
                               ("wilcoxon_signed_rank", "every difference is zero"),
                               ("sign_test", "every difference is zero")):
            for d, ctx in (decide(requested, [noise, base], matched=True),
                           decide(requested, [noise, base[::-1]], unit_ids=[ids, ids[::-1]])):
                self.assertEqual(d.status, "blocked", requested)
                self.assertTrue(any(why in n for n in d.notes), (requested, d.notes))
                self.assertIsNone(run(d, ctx))

    def test_for_the_signed_tests_a_difference_that_is_zero_up_to_rounding_is_a_tie(self):
        before = np.array([0.1, 0.4, 0.5, 0.7, 1.1, 1.9, 2.3, 3.1, 4.3, 0.2, 0.3, 7.7])
        after = before + np.array([1.0, -2.0, 3.0, 4.0, 5.0, 6.0, -7.0, 8.0, 9.0, 0.0, 0.0, 0.0])
        after[9:] = [(0.2 + 0.1) - 0.1, (0.3 + 0.1) - 0.1, (7.7 + 1.1) - 1.1]
        self.assertEqual(np.count_nonzero(after - before), 12)      # the last three differ from zero in the last bit only
        self.assertEqual(np.count_nonzero(R.signed_differences(R.make_context([after, before], matched=True))), 9)
        d, ctx = decide("sign_test", [after, before], matched=True)
        result = run(d, ctx)
        self.assertEqual(result.statistic, 7)
        self.assertAlmostEqual(result.p_value, stats.binomtest(7, 9, 0.5).pvalue, places=15)
        self.assertAlmostEqual(outcome(d, "rank_resolution").statistic, 2 / 2 ** 9, places=15)
        d, ctx = decide("wilcoxon_signed_rank", [after, before], matched=True)
        exact_ties = np.array([1.0, -2.0, 3.0, 4.0, 5.0, 6.0, -7.0, 8.0, 9.0, 0.0, 0.0, 0.0])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with_ties = stats.wilcoxon(exact_ties).pvalue
            without_the_rule = stats.wilcoxon(after - before).pvalue
        self.assertAlmostEqual(run(d, ctx).p_value, with_ties, places=12)
        self.assertGreater(abs(with_ties - without_the_rule), 1e-6)      # the tolerance changes the answer here
        one = R.make_context([np.array([5.0, 5.0 + 1e-15, 6.0, 4.0, 7.5])], mu0=5.0)
        self.assertEqual(R.signed_differences(one).tolist(), [0.0, 0.0, 1.0, -1.0, 2.5])

    def test_the_rule_is_relative_to_the_size_of_the_numbers(self):
        x = np.array([0.31, 0.29, 0.33, 0.30])
        for scale in (1.0, 1e-9, 1e9):
            self.assertFalse(R._flat(x * scale))
            self.assertTrue(R._flat(np.full(4, 0.3) * scale))
        self.assertTrue(R._flat([1e6, 1e6 + 1e-9]))
        self.assertFalse(R._flat([1e6, 1e6 + 1e-3]))
        self.assertTrue(R._flat([0.0, 0.0, 0.0]) and R._flat([]))
        self.assertFalse(R._flat([0.0, 1e-140]))
        # A spread whose square underflows is a variance of exactly zero, whatever stands next to it.
        self.assertTrue(R._flat([0.0, 1e-300]))
        self.assertEqual(float(np.var([0.0, 1e-300, 0.0])), 0.0)
        tiny = np.array([0.0, 1e-300, 0.0, 2e-300, 1e-300, 0.0])
        ordinary = np.array([1.2, 0.7, 1.9, 1.4, 0.3, 1.1])
        d, _ = decide("pearson", [tiny, ordinary])
        self.assertEqual(d.status, "blocked")
        self.assertTrue(any("variable 1 takes a single value" in n for n in d.notes))
        d, _ = decide("welch_anova", [tiny, ordinary, ordinary[::-1] + 1.0])
        self.assertEqual(d.status, "blocked")
        self.assertTrue(any("group 1 has no variation" in n for n in d.notes))
        d, ctx = decide("welch_t", [tiny, ordinary])
        expected = stats.ttest_1samp(ordinary, 0.0).pvalue
        self.assertLess(abs(run(d, ctx).p_value - expected), 1e-6 * expected)

    def test_the_same_rule_for_the_residuals_of_a_blocked_design(self):
        units = np.array([1.0, 2.0, 4.0, 8.0, 9.5])
        wobble = np.array([0.0, 1e-9, -1e-9, 2e-9, 0.0])
        for scale in (1.0, 1e-9, 1e9):
            with self.subTest(scale=scale):
                same_shift = [units * scale, (units + 1.0) * scale, (units + 3.0) * scale]
                self.assertTrue(R._no_residual_variation(R.make_context(same_shift, matched=True)))
                real = R.make_context([units * scale, (units + 1.0 + wobble) * scale, (units + 3.0) * scale], matched=True)
                self.assertFalse(R._no_residual_variation(real))
                d = R.route("rm_anova", real)
                self.assertEqual(d.selected, "repeated_measures_anova")
                self.assertGreater(run(d, real).statistic, 1e15)
        with self.assertRaises(GuardianExecutionError):       # the executor keeps its own refusal
            rm_anova_greenhouse_geisser([units, units + 1.0, units + 3.0])

    def test_values_outside_double_precision_for_squares_are_refused_in_words(self):
        x = np.array([0.31, 0.29, 0.33, 0.30])
        for scale in (1e51, 1e-51, 1e200, 1e-200):
            with self.assertRaisesRegex(GuardianInputError, "another unit"):
                R.make_context([x * scale, x * scale + scale])
        other = np.array([0.5, 0.45, 0.61, 0.52])
        expected = stats.ttest_ind(x, other, equal_var=False).pvalue
        for scale in (1e49, 1e-49):
            d, ctx = decide("welch_t", [x * scale, other * scale])
            self.assertLess(abs(run(d, ctx).p_value - expected), 1e-9 * expected)

    def test_the_same_helper_guards_the_normality_check_and_the_refusal_of_constant_groups(self):
        noisy_constant = np.full(6, 0.1) + np.array([0, 1, -1, 2, 0, 1]) * 1e-17
        guard = R._normality_guard(noisy_constant, R.DEFAULT_POLICY)
        self.assertIsNotNone(guard)
        self.assertIs(guard[0], Reason.ZERO_VARIANCE)
        with self.assertRaisesRegex(GuardianInputError, "every group is constant"):
            R.make_context([noisy_constant, np.full(5, 7.0) + 1e-16])


class OneWayAnovaKeepsItsWithinGroupVariation(SimpleTestCase):
    def test_it_agrees_with_scipy_on_ordinary_data(self):
        rng = np.random.default_rng(3)
        for _ in range(300):
            groups = [rng.normal(rng.normal(0, 2), rng.uniform(0.2, 3), int(rng.integers(2, 20)))
                      for _ in range(int(rng.integers(2, 6)))]
            f, p_value, df = one_way_anova(groups)
            reference = stats.f_oneway(*groups)
            self.assertLess(abs(f - reference.statistic), 1e-9 * abs(reference.statistic))
            self.assertLess(abs(p_value - reference.pvalue), 1e-9 * max(reference.pvalue, 1e-300))
            self.assertEqual(df, sum(g.size for g in groups) - len(groups))

    def test_tight_groups_far_apart(self):
        # scipy.stats.f_oneway takes the within-group sum of squares as total minus between; on scipy
        # 1.17.1 that gives a negative F and no p-value here. Whatever scipy returns, ours is positive.
        tight = np.random.default_rng(0).normal(1e6, 1e-3, 4)
        f, p_value, _ = one_way_anova([np.full(4, 3.0), tight, np.full(4, -1.0)])
        self.assertGreater(f, 1e15)
        self.assertTrue(0.0 <= p_value < 1e-20)
        d, ctx = decide("classic_anova", [np.full(4, 3.0), tight, np.full(4, -1.0)])
        self.assertLess(abs(run(d, ctx).statistic - f), 1e-9 * f)


class TheInputGateTest(SimpleTestCase):
    def setUp(self):
        self.a, self.b = normal_scores(8), normal_scores(8, mean=1.0)

    def test_alpha(self):
        for alpha in (0, 1, -0.1, 1.5, "0.05", None, True, float("nan")):
            with self.subTest(alpha=alpha):
                with self.assertRaisesRegex(GuardianInputError, "alpha"):
                    R.make_context([self.a, self.b], alpha=alpha)
        self.assertEqual(R.make_context([self.a, self.b], alpha=0.01).alpha, 0.01)

    def test_values_and_identifiers(self):
        with self.assertRaisesRegex(GuardianInputError, "the data hold text, not numbers; send every value as a number"):
            R.make_context([["low", "high", "low"], [1, 2, 3]])
        # a number written as a text is a text: the gate does not guess what the sender meant
        with self.assertRaisesRegex(GuardianInputError, "the data hold text, not numbers; send every value as a number"):
            R.make_context([["1.5", "2.5", "4"], [1, 2, 3]])
        with self.assertRaisesRegex(GuardianInputError, "the data hold True and False, not numbers"):
            R.make_context([[True, False, True], [1, 2, 3]])
        with self.assertRaisesRegex(GuardianInputError, "the data hold values that are not numbers"):
            R.make_context([[1.0, 2.0, object()], [1, 2, 3]])
        with self.assertRaisesRegex(GuardianInputError, "group 1 is not one column of numbers"):
            R.make_context([[[1.0, 2.0], [3.0, 4.0]], [1, 2, 3]])            # a table sent as one group
        with self.assertRaisesRegex(GuardianInputError, "group 2 is not one column of numbers"):
            R.make_context([[1, 2, 3], 4.0])                                 # a single number
        with self.assertRaisesRegex(GuardianInputError, "unit_ids"):
            R.make_context([self.a, self.b], unit_ids=[[["x"]] * 8, [["y"]] * 8])      # identifiers that cannot be compared
        with self.assertRaisesRegex(GuardianInputError, "unit_ids"):
            R.make_context([self.a, self.b], unit_ids=5)

    def test_a_contingency_table_holds_whole_counts(self):
        # Percentages and means in a table are a classic misuse, and Fisher's exact test would truncate them.
        for table in ([[45.5, 54.5], [30.0, 70.0]], [[0.2, 0.8], [0.6, 0.4]]):
            with self.assertRaisesRegex(GuardianInputError, "not whole numbers"):
                R.make_context(table=table)
        with self.assertRaisesRegex(GuardianInputError, "cannot be held exactly"):
            R.make_context(table=[[3, 4], [5, 2.0 ** 60]])
        self.assertEqual(R.make_context(table=[[3.0, 4.0], [5.0, 6.0]]).table.tolist(), [[3.0, 4.0], [5.0, 6.0]])


class NamingEndsTest(SimpleTestCase):
    def test_when_two_tests_name_each_other(self):
        """The list of tests already tried, in route(). With the registry and the checks of this platform two tests
        never name each other, so nothing else exercises it; a check bound from outside could."""
        def always(assumption, redirect):
            def check(ctx):
                return CheckOutcome(assumption, "stand-in", Status.VIOLATED, severity="critical",
                                    details={"redirect": redirect, "basis": "identifiers"}, message="stand-in")
            return check
        table = dict(R.DIAGNOSTICS, unit_independence=always("unit_independence", "blocked"),
                     matching_complete=always("matching_complete", "independent"))
        ids = [f"S{i}" for i in range(8)]
        ctx = R.make_context([normal_scores(8), normal_scores(8, mean=1.0)], unit_ids=[ids, ids])
        for requested in ("welch_t", "paired_t", "mann_whitney_u", "wilcoxon_signed_rank"):
            with self.subTest(requested=requested):
                d = R.route(requested, ctx, diagnostics=table)       # without the list this never returns
                self.assertEqual((d.status, d.recommendations), ("blocked", ()))


class TheFingerprintCoversTheNewRulesTest(SimpleTestCase):
    def test_the_ruleset_and_the_rules(self):
        self.assertEqual(R.ruleset_hash(), "a935e5ee8a6f")
        self.assertEqual(set(R.NOT_DEFINED_WHEN), set(P.UNDEFINED_RULES))
        with_a_rule = sorted(s.key for s in P.REGISTRY.values() if s.undefined is not None)
        self.assertEqual(with_a_rule, ["chi_square_independence", "fisher_exact", "friedman", "kendall", "kruskal_wallis",
                                       "linear_regression", "mann_whitney_u", "paired_t", "pearson", "repeated_measures_anova",
                                       "sign_test", "spearman", "welch_anova", "wilcoxon_signed_rank"])


class TheNullValueOfATestOnOneColumnTest(SimpleTestCase):
    """The engine could not be given a null value, and its one-sample t-test was computed against 0."""

    def setUp(self):
        self.x = normal_scores(14, sd=2.0, mean=5.3)

    def test_the_one_sample_t_test_is_computed_against_the_null_value(self):
        for mu0 in (0.0, 5.0, -1.25):
            with self.subTest(mu0=mu0):
                result = ENGINE.execute_with_cascade([self.x], "one_sample_t", declared_independent=True,
                                                     outcome_type="continuous", mu0=mu0).result
                expected = stats.ttest_1samp(self.x, mu0)
                self.assertAlmostEqual(result.statistic, float(expected.statistic), places=10)
                self.assertAlmostEqual(result.p_value, float(expected.pvalue), places=12)
                self.assertAlmostEqual(result.effect_size, float((self.x.mean() - mu0) / self.x.std(ddof=1)), places=12)

    def test_it_is_not_computed_on_the_column_minus_the_null_value(self):
        # values near 1e-40 next to a null value of 1: the subtraction would lose every bit of their variation
        tiny = normal_scores(12, sd=1e-40, mean=3e-40)
        result = ENGINE.execute_with_cascade([tiny], "one_sample_t", declared_independent=True, outcome_type="continuous", mu0=1.0).result
        self.assertTrue(math.isfinite(result.statistic))
        expected = float(stats.ttest_1samp(tiny, 1.0).statistic)
        self.assertLess(abs(result.statistic - expected), 1e-9 * abs(expected))

    def test_a_paired_t_test_on_one_column_of_differences_uses_it_too(self):
        differences = normal_scores(12, sd=0.5, mean=0.3)
        result = ENGINE.execute_with_cascade([differences], "paired_t", declared_independent=True, outcome_type="continuous", mu0=0.4).result
        expected = stats.ttest_1samp(differences - 0.4, 0.0)
        self.assertAlmostEqual(result.statistic, float(expected.statistic), places=10)
        self.assertAlmostEqual(result.p_value, float(expected.pvalue), places=12)

    def test_a_null_value_that_is_not_a_finite_number_is_refused(self):
        for mu0 in ("5", None, float("nan"), float("inf"), True, [5.0]):
            with self.subTest(mu0=mu0):
                with self.assertRaisesRegex(GuardianInputError, "null value"):
                    R.make_context([self.x], mu0=mu0)
        self.assertEqual(R.make_context([self.x], mu0=5).mu0, 5)


class TheChecksOutsideTheRouterUseTheSameRuleTest(SimpleTestCase):
    """GuardianCore.check() judges "no variation" as the router does: with a tolerance, and never by comparing
    a range with exactly zero."""

    def setUp(self):
        from core.guardian.guardian_core import GuardianCore

        self.guardian = GuardianCore()

    def test_a_constant_shift_stops_the_paired_t_test_whatever_its_last_bit(self):
        before = np.random.default_rng(1).normal(10, 2, 12)
        shifts = (1.5, 0.1, 0.3, 2.0, 0.7, 1.1, 5.0, 0.25)
        self.assertFalse(all(float(np.ptp(before - (before + s))) == 0.0 for s in shifts))    # an exact comparison misses some
        for shift in shifts:
            with self.subTest(shift=shift):
                report = self.guardian.check(data=[before, before + shift], test_type="paired_t", design="paired")
                self.assertEqual((report.status, report.can_proceed, report.selected), ("blocked", False, None))
                self.assertIn("every within-pair difference is identical", report.notes[0])
                # The sign test is defined on the same two columns, and the check says so.
                sign = self.guardian.check(data=[before, before + shift], test_type="sign_test", design="paired")
                self.assertEqual((sign.status, sign.can_proceed, sign.selected), ("clear", True, "sign_test"))

    def test_groups_that_are_constant_up_to_rounding_are_refused(self):
        noisy = np.full(8, 0.1) + np.array([0, 1, -1, 2, 0, 1, 0, -1]) * 1e-17
        self.assertGreater(float(np.ptp(noisy)), 0.0)
        with self.assertRaisesRegex(GuardianInputError, "every group is constant"):
            self.guardian.check(data=[noisy, np.full(8, 7.0)], test_type="welch_t")

    def test_normality_is_not_assessed_on_a_group_that_is_constant_up_to_rounding(self):
        from core.guardian.guardian_core import _normality_guard

        noisy = np.full(8, 0.1) + np.array([0, 1, -1, 2, 0, 1, 0, -1]) * 1e-17
        self.assertEqual(_normality_guard(noisy), (Reason.ZERO_VARIANCE, "all values are identical"))
        self.assertIsNone(_normality_guard(normal_scores(8)))


class TheRegistryNamesKnownRulesTest(SimpleTestCase):
    def test_a_rule_name_that_does_not_exist_is_refused_at_import(self):
        from dataclasses import replace

        broken = dict(P.REGISTRY)
        broken["pearson"] = replace(broken["pearson"], undefined="no_such_rule")
        with self.assertRaisesRegex(RuntimeError, "pearson: 'no_such_rule' is not a rule"):
            P.validate_registry(broken)
        P.validate_registry(P.REGISTRY)
