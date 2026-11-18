"""
Two rank tests name their method, and three rules about rows and checks.

The signed-rank test ranks the sizes of differences, and it computes those differences itself. In the
machine 5.4 - 5.1 is 0.3000000000000007 and 6.3 - 6.0 is 0.2999999999999998, so seven pairs that each
differ by 0.3 on paper got more than one rank: SciPy 1.17.1 returned p = 0.17 for the data as typed and
p = 0.45 for the same data in tenths. Differences that are equal up to rounding are ranked as ties now,
and the result is the same in every unit.

With ties, the method SciPy chooses for the signed-rank test depends on its version, and for the
Mann-Whitney test it is the normal approximation at any size: [1, 1, 2] against [3, 3, 3, 4] got
p = 0.0416, where no allocation of seven midranks to groups of three and four gives less than
2/35 = 0.0571. The router chooses the method by the data alone, counts every arrangement when there are
at most 10,000 of them, and names the method in the result.

Rows and checks. A request whose rows, once the incomplete ones are gone, hold no variation stops with
that reason whichever way the design was conveyed. An equal-variance check whose statistic has no
denominator is "not evaluable". So is a check that returns something that is not an outcome.

Every test here runs the real router and the real engine. The exact p-values are compared with a count
written here, which shares no code with the router.
"""
import itertools
import json
import warnings
from fractions import Fraction
from unittest import mock

import numpy as np
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.guardian_core import GuardianInputError
from core.services.cascade_engine import AutonomousCascadeEngine

ENGINE = AutonomousCascadeEngine()
BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]          # every pair differs by 0.3 on paper: five rise, two fall
EXACT_TIED = "exact, given the ties"
APPROXIMATE_TIED = "normal approximation with the correction for ties"


def midranks(values):
    """Midranks as fractions: tied values share the mean of the ranks they occupy."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks, i = [None] * len(values), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = Fraction(i + j + 2, 2)
        i = j + 1
    return ranks


def twice_the_smaller_tail(sums, observed):
    lower, upper = sum(s <= observed for s in sums), sum(s >= observed for s in sums)
    return min(Fraction(1), Fraction(2 * min(lower, upper), len(sums)))


def signed_rank_by_count(differences):
    """Exact two-sided p of the signed-rank test: every pattern of signs, on the midranks of the sizes."""
    ranks = midranks([abs(Fraction(d).limit_denominator(1000)) for d in differences])
    sums = [sum(r for r, s in zip(ranks, signs) if s) for signs in itertools.product((0, 1), repeat=len(ranks))]
    return twice_the_smaller_tail(sums, sum(r for r, d in zip(ranks, differences) if d > 0))


def rank_sum_by_count(x, y):
    """Exact two-sided p of the Mann-Whitney test: every allocation of the pooled midranks to the first group."""
    ranks = midranks([Fraction(v).limit_denominator(1000) for v in list(x) + list(y)])
    sums = [sum(ranks[i] for i in chosen) for chosen in itertools.combinations(range(len(ranks)), len(x))]
    return twice_the_smaller_tail(sums, sum(ranks[:len(x)]))


def signed_rank(first, second):
    out = ENGINE.execute_with_cascade([np.asarray(first, dtype=float), np.asarray(second, dtype=float)],
                                      "wilcoxon_signed_rank", matched=True, outcome_type="continuous")
    return out.result


def mann_whitney(x, y):
    out = ENGINE.execute_with_cascade([np.asarray(x, dtype=float), np.asarray(y, dtype=float)], "mann_whitney_u",
                                      declared_independent=True, outcome_type="continuous")
    return out.result


def pairs_with_differences(differences):
    """Two columns that vary and whose differences, computed in the machine, are `differences` exactly."""
    base = 20.0 + 2.0 * np.arange(len(differences))
    return base + np.asarray(differences, dtype=float), base


class DifferencesThatAreEqualOnPaperAreTiesTest(SimpleTestCase):
    def test_the_seven_pairs_get_one_answer_in_every_unit(self):
        before, after = np.array(BEFORE), np.array(AFTER)
        forms = {"as typed": (before, after), "in tenths": (np.rint(before * 10), np.rint(after * 10)),
                 "divided by 1000": (before / 1000, after / 1000), "in inches": (before / 2.54, after / 2.54),
                 # here the sizes as computed differ by more than 1e-12 of a difference, and by less than 1e-12 of the data
                 "with 20,000 added": (before + 20000, after + 20000)}
        for label, (first, second) in forms.items():
            with self.subTest(form=label):
                result = signed_rank(first, second)
                self.assertEqual(result.p_value, 58 / 128)
                self.assertEqual(result.statistic, 8.0)             # two differences fall: 2 x the shared rank 4
                self.assertEqual({k: result.additional[k] for k in ("non_zero_differences", "tied_differences", "method")},
                                 {"non_zero_differences": 7, "tied_differences": True, "method": EXACT_TIED})
        self.assertEqual(signed_rank_by_count([b - a for b, a in zip(np.rint(before * 10), np.rint(after * 10))]), Fraction(58, 128))

    def test_the_differences_as_computed_are_not_all_equal(self):
        # what the rule is for: the same seven differences, as the machine computes them
        computed = np.array(BEFORE) - np.array(AFTER)
        self.assertEqual(len(set(np.abs(np.rint(np.array(BEFORE) * 10) - np.rint(np.array(AFTER) * 10)))), 1)
        self.assertGreater(len(set(np.abs(computed).tolist())), 1)
        ctx = R.make_context([np.array(BEFORE), np.array(AFTER)], matched=True, outcome_type="continuous")
        self.assertEqual(len(set(np.abs(R.signed_differences(ctx)).tolist())), 1)
        self.assertEqual(np.sign(R.signed_differences(ctx)).tolist(), np.sign(computed).tolist())

    def test_differences_that_differ_on_paper_stay_apart(self):
        # 0.3 and 0.4 next to values near 10: nothing that differs on paper is merged
        first, second = pairs_with_differences([0.3, -0.4, 0.3, 0.4, -0.3, 0.5, 0.4])
        ctx = R.make_context([first, second], matched=True, outcome_type="continuous")
        sizes = sorted(set(np.round(np.abs(R.signed_differences(ctx)), 6).tolist()))
        self.assertEqual(sizes, [0.3, 0.4, 0.5])

    def test_the_sizes_are_judged_once_against_the_size_of_the_data(self):
        # One difference is larger than every value, and another is 1.5e-12. Against the data (largest value 1) that
        # is a difference; judged a second time against the largest difference (2) it would be a zero.
        first, second = [1.0, 0.5 + 1.5e-12, 0.3, -0.2], [-1.0, 0.5, 0.1, 0.4]
        result = signed_rank(first, second)
        self.assertEqual((result.additional["non_zero_differences"], result.additional["n_zero_diffs"]), (4, 0))
        self.assertEqual(result.p_value, float(signed_rank_by_count([4, 1, 2, -3])))      # the ranks of the four sizes

    def test_a_sample_in_the_middle_of_the_distribution_gets_one(self):
        result = signed_rank(*pairs_with_differences([1.0, -1.0, 2.0, -2.0]))
        self.assertEqual((result.p_value, result.statistic, result.additional["method"]), (1.0, 5.0, EXACT_TIED))

    def test_a_pair_that_does_not_differ_is_left_out_and_counted(self):
        first, second = pairs_with_differences([0.0, 0.0, 1.0, 1.0, -1.0, 2.0, 2.0, 3.0])
        result = signed_rank(first, second)
        self.assertEqual((result.additional["non_zero_differences"], result.additional["n_zero_diffs"]), (6, 2))
        self.assertEqual(Fraction(result.p_value).limit_denominator(10 ** 6), signed_rank_by_count([1, 1, -1, 2, 2, 3]))


class TheMethodIsChosenByTheDataAndNamedTest(SimpleTestCase):
    @staticmethod
    def _untied(n):
        return [(i + 1) * 0.25 * (-1 if i % 3 == 0 else 1) for i in range(n)]

    @staticmethod
    def _tied(n):
        return [(0.5, -1.0, 1.5, 0.5, 1.0)[i % 5] * (-1 if i % 4 == 0 else 1) for i in range(n)]

    def test_the_signed_rank_test(self):
        cases = [(self._untied(50), "exact", "exact"), (self._untied(51), "normal approximation", "approx"),
                 (self._tied(13), EXACT_TIED, None), (self._tied(14), APPROXIMATE_TIED, "approx"),
                 (self._tied(60), APPROXIMATE_TIED, "approx")]
        for differences, named, scipy_method in cases:
            with self.subTest(n=len(differences), named=named):
                sizes = [abs(d) for d in differences]
                self.assertEqual(len(set(sizes)) < len(sizes), "ties" in named)      # the sample is what the case says
                result = signed_rank(*pairs_with_differences(differences))
                self.assertEqual(result.additional["method"], named)
                self.assertEqual(result.additional["tied_differences"], "ties" in named)
                if scipy_method is None:
                    self.assertEqual(Fraction(result.p_value).limit_denominator(10 ** 9), signed_rank_by_count(differences))
                else:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        expected = stats.wilcoxon(np.array(differences), method=scipy_method)
                    self.assertEqual((result.p_value, result.statistic), (float(expected.pvalue), float(expected.statistic)))

    def test_the_mann_whitney_test(self):
        def spread(n, start, step):
            return [start + step * i for i in range(n)]

        untied_small = (spread(8, 1.0, 1.0), spread(30, 0.37, 0.71))            # a group of 8: exact
        untied_large = (spread(9, 1.0, 1.0), spread(9, 0.25, 1.5))              # both of 9: the normal approximation
        tied_few = ([1.0, 2.0, 2.0, 3.0, 4.0], [2.0, 3.0, 3.0, 4.0, 4.0, 5.0, 5.0, 5.0, 6.0, 6.0, 7.0, 7.0, 8.0])      # 5 against 13
        tied_many = (tied_few[0], tied_few[1] + [8.0])                            # 5 against 14
        cases = [(untied_small, "exact", "exact"), (untied_large, "normal approximation", "asymptotic"),
                 (tied_few, EXACT_TIED, None), (tied_many, APPROXIMATE_TIED, "asymptotic")]
        for (x, y), named, scipy_method in cases:
            with self.subTest(sizes=(len(x), len(y)), named=named):
                self.assertEqual(len(set(x + y)) < len(x + y), "ties" in named)      # the sample is what the case says
                result = mann_whitney(x, y)
                self.assertEqual(result.additional["method"], named)
                self.assertEqual(result.additional["tied_values"], "ties" in named)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    asymptotic = stats.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic")
                self.assertEqual(result.statistic, float(asymptotic.statistic))
                if scipy_method is None:
                    self.assertEqual(Fraction(result.p_value).limit_denominator(10 ** 9), rank_sum_by_count(x, y))
                else:
                    expected = stats.mannwhitneyu(x, y, alternative="two-sided", method=scipy_method)
                    self.assertEqual(result.p_value, float(expected.pvalue))

    def test_the_limits_are_the_ones_in_the_fingerprint(self):
        self.assertEqual((R.EXACT_ARRANGEMENTS, R.SIGNED_RANK_EXACT_UP_TO, R.MANN_WHITNEY_EXACT_UP_TO), (10_000, 50, 8))
        self.assertTrue(2 ** 13 <= R.EXACT_ARRANGEMENTS < 2 ** 14)                 # 13 tied differences, not 14
        self.assertTrue(R._allocations_at_most(5, 13, R.EXACT_ARRANGEMENTS))       # 8,568 allocations
        self.assertFalse(R._allocations_at_most(5, 14, R.EXACT_ARRANGEMENTS))      # 11,628
        self.assertFalse(R._allocations_at_most(4000, 4000, R.EXACT_ARRANGEMENTS))

    def test_three_against_four_with_ties(self):
        x, y = [1.0, 1.0, 2.0], [3.0, 3.0, 3.0, 4.0]
        result = mann_whitney(x, y)
        self.assertEqual((result.p_value, result.additional["method"]), (2 / 35, EXACT_TIED))
        self.assertEqual(result.p_value, R.min_attainable_p_mann_whitney(3, 4))
        self.assertEqual(rank_sum_by_count(x, y), Fraction(2, 35))
        # the normal approximation, which a tied sample got at any size, lies below that smallest value
        self.assertLess(float(stats.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic").pvalue), 2 / 35)

    def test_an_exact_p_value_is_never_below_the_smallest_one_the_sample_can_give(self):
        rng = np.random.default_rng(11)
        checked = 0
        for _ in range(60):
            n1, n2 = int(rng.integers(2, 6)), int(rng.integers(2, 7))
            x = rng.integers(1, 4, n1).astype(float)
            y = (rng.integers(1, 4, n2) + int(rng.integers(0, 3))).astype(float)
            if np.ptp(x) == 0 and np.ptp(y) == 0 or np.unique(np.concatenate([x, y])).size == n1 + n2:
                continue
            result = mann_whitney(x, y)
            if result is None:
                continue
            self.assertEqual(result.additional["method"], EXACT_TIED)
            self.assertGreaterEqual(result.p_value, R.min_attainable_p_mann_whitney(n1, n2))
            self.assertEqual(Fraction(result.p_value).limit_denominator(10 ** 9), rank_sum_by_count(x.tolist(), y.tolist()))
            checked += 1
        self.assertGreater(checked, 40)

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
    def test_the_answer_of_the_engine_s_route_names_the_method(self):
        body = {"test": "wilcoxon_signed_rank", "data": {"before": BEFORE, "after": AFTER}, "matched": True,
                "outcome_type": "continuous"}
        response = Client().post("/api/v1/autonomous/cascade/", json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        result = response.json()["result"]
        self.assertEqual((result["p_value"], result["additional"]["method"]), (58 / 128, EXACT_TIED))
        body = {"test": "mann_whitney_u", "data": {"a": [1.0, 1.0, 2.0], "b": [3.0, 3.0, 3.0, 4.0]},
                "declared_independent": True, "outcome_type": "continuous"}
        response = Client().post("/api/v1/autonomous/cascade/", json.dumps(body), content_type="application/json")
        result = response.json()["result"]
        self.assertEqual((result["p_value"], result["additional"]["method"]), (2 / 35, EXACT_TIED))


class RowsThatRemainAndChecksThatAnswerNothingTest(SimpleTestCase):
    NAN = float("nan")

    def test_nothing_varies_in_the_rows_that_remain(self):
        first, second = [5.0, 5.0, 5.0, 5.0, 1.0], [7.0, 7.0, 7.0, 7.0, self.NAN]
        ids = list("abcde")
        for label, context in (("declared", dict(matched=True)), ("by identifiers", dict(unit_ids=[ids, ids]))):
            with self.subTest(design=label):
                ctx = R.make_context([first, second], outcome_type="continuous", **context)
                decision = R.route("paired_t", ctx)
                self.assertEqual((decision.status, decision.selected), ("blocked", None))
                self.assertEqual(decision.notes[-1], f"Paired t-test does not run: {R.NOTHING_VARIES}")
        self.assertEqual(R.NOTHING_VARIES, "every group is constant in the rows analysed; there is no within-group variation to test.")
        # as supplied, the same columns without the fifth row are refused when the request is read
        with self.assertRaisesRegex(GuardianInputError, "every group is constant"):
            R.make_context([first[:4], second[:4]], matched=True, outcome_type="continuous")

    def test_what_was_supplied_is_judged_the_same_for_every_design(self):
        first, second = [1.0, 2.0, 3.0, 4.0, 1e60], [1.5, 2.5, 2.9, 4.4, self.NAN]
        ids = list("abcde")
        for label, context in (("declared", dict(matched=True)), ("by identifiers", dict(unit_ids=[ids, ids])),
                               ("independent", dict(declared_independent=True))):
            with self.subTest(design=label):
                with self.assertRaisesRegex(GuardianInputError, "too large or too small in magnitude"):
                    R.make_context([first, second], outcome_type="continuous", **context)

    def test_an_equal_variance_statistic_without_a_denominator(self):
        # the distances from the group medians do not vary within either group
        ctx = R.make_context([[1.0, 1.0, 3.0, 3.0], [10.0, 10.0, 20.0, 20.0]], declared_independent=True, outcome_type="continuous")
        decision = R.route("independent_t", ctx)
        found = next(o for o in decision.trace[-1].outcomes if o.assumption == "equal_variance")
        self.assertEqual((found.status.value, found.reason.value), ("not_evaluable", "non_finite_result"))
        self.assertEqual((decision.status, decision.selected), ("unverified", "independent_t"))
        # one unit in the last place does not change that
        moved = R.make_context([[1.0, 1.0, 3.0, np.nextafter(3.0, 4.0)], [10.0, 10.0, 20.0, 20.0]], declared_independent=True,
                               outcome_type="continuous")
        again = next(o for o in R.route("independent_t", moved).trace[-1].outcomes if o.assumption == "equal_variance")
        self.assertEqual((again.status.value, again.reason.value), ("not_evaluable", "non_finite_result"))

    def test_a_check_that_returns_no_outcome_is_not_evaluable(self):
        normality = next(a for a in P.REGISTRY["welch_t"].assumptions if a.name == "normality")
        x, y = np.linspace(1.0, 9.0, 12), np.linspace(2.0, 11.0, 12) ** 1.1
        for returned in (None, "fine", 0.3, {"violated": False}, True):
            with self.subTest(returned=repr(returned)):
                table = dict(R.DIAGNOSTICS)
                table[normality.diagnostic] = lambda ctx, returned=returned: returned
                ctx = R.make_context([x, y], declared_independent=True, outcome_type="continuous")
                decision = R.route("welch_t", ctx, diagnostics=table)
                found = next(o for o in decision.trace[-1].outcomes if o.assumption == "normality")
                self.assertEqual((found.status.value, found.reason.value), ("not_evaluable", "diagnostic_error"))
                self.assertEqual((decision.status, decision.selected), ("unverified", "welch_t"))


class TheFingerprintCoversTheRulesInTheCodeTest(SimpleTestCase):
    def test_a_rule_or_a_limit_that_changes_gives_another_ruleset(self):
        before = R.ruleset_hash()
        self.assertEqual((len(R.CODE_RULES), len(R.RESULT_RULES)), (3, 3))
        changes = {
            "CODE_RULES": R.CODE_RULES[:-1], "RESULT_RULES": R.RESULT_RULES[:-1],
            "MATCHED_SOURCES": dict(R.MATCHED_SOURCES, reported_test=("declared", R.MATCHED_SOURCES["reported_test"][1])),
            "EXACT_ARRANGEMENTS": 20_000, "SIGNED_RANK_EXACT_UP_TO": 25, "MANN_WHITNEY_EXACT_UP_TO": 20,
        }
        for name, value in changes.items():
            with self.subTest(changed=name):
                with mock.patch.object(R, name, value):
                    self.assertNotEqual(R.ruleset_hash(), before)
        self.assertEqual(R.ruleset_hash(), before)
