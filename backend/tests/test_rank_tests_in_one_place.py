"""The signed-rank and the Mann-Whitney test are computed in one place.

Five files of the backend computed these two tests, and they did not agree. The route of the signed-rank
test ranked the pairs that do not differ with the others unless the request said otherwise, and read the
p-value from the distribution for as many untied ranks as there were pairs: nine pairs that do not differ
and five that rise got p = 0.000122, where five differences cannot give less than 0.0625. Its one-sided
p-value came from the smaller rank sum, so "greater" returned p = 1 for a first sample that lies above the
second in every pair. Two other modules handed SciPy the differences with the zeros left in. And each
chose the method by a rule of its own.

One module (core/utils/rank_tests.py) computes both tests now, through the router's functions: on the
pairs that differ, with differences that are equal up to rounding ranked as ties, the method chosen by the
size of the sample and named in the answer, and the exact p-values counted by the router and not by an
exact method of SciPy. The last tests here keep it in that one place.
"""
import ast
import itertools
import json
import math
import tempfile
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router
from core.hp_nonparametric_comprehensive import HighPrecisionNonParametric
from core.services.cascade_engine import AutonomousCascadeEngine
from core.utils import rank_tests
from tests import rank_counts

BACKEND = Path(settings.BASE_DIR)
ENGINE = AutonomousCascadeEngine()
LOW = [10.1, 11.4, 9.8, 12.3, 10.9, 11.7, 9.5, 12.8, 10.4, 11.1]
# each value above its partner in LOW, and the ten differences have ten sizes (1.1 to 2.9): no ranks are tied
HIGH = [11.2, 12.7, 11.3, 14.0, 12.8, 13.8, 11.8, 15.3, 13.1, 14.0]
BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]              # every pair differs by 0.3 on paper
NINE_SAME = ([3.0] * 9 + [1.0, 2.0, 3.0, 4.0, 5.0], [3.0] * 9 + [2.0, 4.0, 6.0, 8.0, 10.0])
TIED_X, TIED_Y = [1.0, 1.0, 2.0], [3.0, 3.0, 3.0, 4.0]


def counted_tails(sums, observed):
    return (Fraction(sum(s <= observed for s in sums), len(sums)), Fraction(sum(s >= observed for s in sums), len(sums)))


def tails_of_the_signed_rank_test(differences):
    """The two one-sided p-values of the module for these differences: (less, greater)."""
    return tuple(rank_tests.signed_rank(differences, alternative=alternative).pvalue for alternative in ("less", "greater"))


def tails_of_the_mann_whitney_test(x, y):
    """The two one-sided p-values of the module for these two samples: (less, greater)."""
    return tuple(rank_tests.mann_whitney(x, y, alternative).pvalue for alternative in ("less", "greater"))


def signed_rank_tails_by_count(differences):
    ranks = [Fraction(r).limit_denominator(2) for r in stats.rankdata([abs(d) for d in differences])]
    sums = [sum(r for r, s in zip(ranks, signs) if s) for signs in itertools.product((0, 1), repeat=len(ranks))]
    return counted_tails(sums, sum(r for r, d in zip(ranks, differences) if d > 0))


def rank_sum_tails_by_count(x, y):
    ranks = [Fraction(r).limit_denominator(2) for r in stats.rankdata(list(x) + list(y))]
    sums = [sum(ranks[i] for i in chosen) for chosen in itertools.combinations(range(len(ranks)), len(x))]
    return counted_tails(sums, sum(ranks[:len(x)]))


class TheHelperTest(SimpleTestCase):
    def test_it_is_the_engine_s_result(self):
        cases = {"seven pairs": (BEFORE, AFTER), "pairs that do not differ": NINE_SAME, "ten pairs, ten sizes": (HIGH, LOW)}
        for label, (first, second) in cases.items():
            with self.subTest(sample=label):
                helper = rank_tests.signed_rank(first, second)
                engine = ENGINE.execute_with_cascade([np.array(first), np.array(second)], "wilcoxon_signed_rank", matched=True,
                                                     outcome_type="continuous").result
                self.assertEqual((helper.pvalue, helper.statistic, helper.method),
                                 (engine.p_value, engine.statistic, engine.additional["method"]))
                self.assertEqual(helper.n_nonzero, engine.additional["non_zero_differences"])
        for label, (x, y) in {"three against four, tied": (TIED_X, TIED_Y), "ten against ten": (LOW, HIGH)}.items():
            with self.subTest(sample=label):
                helper = rank_tests.mann_whitney(x, y)
                engine = ENGINE.execute_with_cascade([np.array(x), np.array(y)], "mann_whitney_u", declared_independent=True,
                                                     outcome_type="continuous").result
                self.assertEqual((helper.pvalue, helper.statistic, helper.method),
                                 (engine.p_value, engine.statistic, engine.additional["method"]))

    def test_the_values(self):
        seven = rank_tests.signed_rank(BEFORE, AFTER)
        self.assertEqual((seven.pvalue, seven.method, seven.tied, seven.n_pairs, seven.n_nonzero), (58 / 128, rank_tests.EXACT_TIED, True, 7, 7))
        self.assertEqual((seven.statistic, seven.w_plus, seven.w_minus), (8.0, 8.0, 20.0))
        zeros = rank_tests.signed_rank(*NINE_SAME)
        self.assertEqual((zeros.pvalue, zeros.method, zeros.n_pairs, zeros.n_nonzero), (0.0625, rank_tests.EXACT, 14, 5))
        tied = rank_tests.mann_whitney(TIED_X, TIED_Y)
        self.assertEqual((tied.pvalue, tied.statistic, tied.method, tied.tied, tied.n1, tied.n2), (2 / 35, 0.0, rank_tests.EXACT_TIED, True, 3, 4))

    def test_one_column_of_differences(self):
        differences = [0.5, -1.5, 2.0, 3.5, -0.25, 4.0, 1.0]
        one = rank_tests.signed_rank(differences)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            expected = stats.wilcoxon(differences, method="exact")
        self.assertEqual((one.pvalue, one.statistic, one.method), (float(expected.pvalue), float(expected.statistic), rank_tests.EXACT))

    def test_a_one_sided_p_value_follows_the_direction_of_the_data(self):
        for first, second in ((HIGH, LOW), (LOW, HIGH)):
            for alternative in ("less", "greater"):
                with self.subTest(first=first[0], alternative=alternative):
                    # ten pairs, and ten against ten (two values of HIGH are equal, and one stands in LOW too): both are
                    # counted, and a one-sided p-value is one tail of the count
                    differences = [a - b for a, b in zip(first, second)]
                    tail = dict(zip(("less", "greater"), rank_counts.signed_rank_tails(differences)))[alternative]
                    result = rank_tests.signed_rank(first, second, alternative)
                    positive = sum(r for r, d in zip(stats.rankdata([abs(d) for d in differences]), differences) if d > 0)
                    self.assertEqual((result.pvalue, result.statistic, result.method), (float(tail), float(positive), rank_tests.EXACT))
                    tail = dict(zip(("less", "greater"), rank_counts.rank_sum_tails(first, second)))[alternative]
                    result = rank_tests.mann_whitney(first, second, alternative)
                    self.assertEqual((result.pvalue, result.statistic, result.method),
                                     (float(tail), float(rank_counts.u_of_the_first(first, second)), rank_tests.EXACT_TIED))
        self.assertEqual(rank_tests.signed_rank(HIGH, LOW, "greater").pvalue, 1 / 2 ** 10)       # every difference positive
        self.assertEqual(rank_tests.signed_rank(HIGH, LOW, "less").pvalue, 1.0)

    def test_with_ties_a_one_sided_p_value_is_a_tail_of_the_same_count(self):
        differences = [b - a for b, a in zip(np.rint(np.array(BEFORE) * 10), np.rint(np.array(AFTER) * 10))]
        lower, upper = signed_rank_tails_by_count(differences)
        self.assertEqual((rank_tests.signed_rank(BEFORE, AFTER, "less").pvalue, rank_tests.signed_rank(BEFORE, AFTER, "greater").pvalue),
                         (float(lower), float(upper)))
        self.assertEqual(min(1.0, 2 * float(min(lower, upper))), rank_tests.signed_rank(BEFORE, AFTER).pvalue)
        self.assertEqual(rank_tests.signed_rank(BEFORE, AFTER, "less").statistic, 8.0)           # the sum of the positive ranks
        self.assertEqual(rank_tests.signed_rank(AFTER, BEFORE, "less").statistic, 20.0)
        lower, upper = rank_sum_tails_by_count(TIED_X, TIED_Y)
        self.assertEqual((lower, upper), (Fraction(1, 35), Fraction(1)))
        self.assertEqual((rank_tests.mann_whitney(TIED_X, TIED_Y, "less").pvalue, rank_tests.mann_whitney(TIED_X, TIED_Y, "greater").pvalue),
                         (1 / 35, 1.0))
        self.assertEqual(rank_tests.mann_whitney(TIED_Y, TIED_X, "greater").pvalue, 1 / 35)

    def test_the_tails_are_the_ones_the_router_doubles(self):
        rng = np.random.default_rng(5)
        for _ in range(60):
            d = rng.choice([-3.0, -2.0, -1.0, 1.0, 1.0, 2.0, 3.0], int(rng.integers(3, 12)))
            lower, upper = tails_of_the_signed_rank_test(d)
            self.assertEqual(min(1.0, 2 * min(lower, upper)), router.exact_p_signed_rank(d))
            self.assertEqual((lower, upper), tuple(float(tail) for tail in signed_rank_tails_by_count(d.tolist())))
            x = rng.integers(1, 4, int(rng.integers(2, 6))).astype(float)
            y = rng.integers(1, 5, int(rng.integers(2, 7))).astype(float)
            lower, upper = tails_of_the_mann_whitney_test(x, y)
            self.assertEqual(min(1.0, 2 * min(lower, upper)), router.exact_p_rank_sum(x, y))
            self.assertEqual((lower, upper), tuple(float(tail) for tail in rank_sum_tails_by_count(x.tolist(), y.tolist())))

    def test_what_it_refuses(self):
        with self.assertRaisesRegex(rank_tests.NotDefined, "no pair differs"):
            rank_tests.signed_rank([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
        refused = {
            "the first sample holds a missing or an infinite value": lambda: rank_tests.signed_rank([1.0, float("nan"), 3.0], [2.0, 2.5, 3.5]),
            "the second sample holds a missing or an infinite value": lambda: rank_tests.mann_whitney([1.0, 2.0], [2.0, float("inf")]),
            "a paired test needs two samples of the same length": lambda: rank_tests.signed_rank([1.0, 2.0, 3.0], [2.0, 2.5]),
            "the first sample is not one column of numbers": lambda: rank_tests.mann_whitney([[1.0, 2.0], [3.0, 4.0]], [2.0, 2.5]),
            "the second sample is not one column of numbers": lambda: rank_tests.signed_rank([1.0, 2.0], [[2.0, 2.5], [1.0, 3.0]]),
            "the first sample holds values that are not numbers": lambda: rank_tests.mann_whitney(["low", "high"], [2.0, 2.5]),
            "both samples must hold at least one value": lambda: rank_tests.mann_whitney([], [2.0, 2.5]),
            "the samples are empty": lambda: rank_tests.signed_rank([], []),
            "alternative must be one of": lambda: rank_tests.signed_rank([1.0, 2.0, 4.0], [2.0, 2.5, 3.0], "larger"),
        }
        for message, call in refused.items():
            with self.subTest(message):
                with self.assertRaisesRegex(ValueError, message):
                    call()

    def test_the_tails_at_larger_sizes_are_the_ones_of_a_count_in_whole_numbers(self):
        rng = np.random.default_rng(23)
        samples = [rng.choice([-3.0, -2.0, -1.0, 1.0, 1.0, 2.0, 3.0], 40), (rng.permutation(120) + 1.0) * rng.choice([-1.0, 1.0], 120),
                   rng.choice(np.arange(1.0, 9.0), router.SIGNED_RANK_EXACT_UP_TO) * rng.choice([-1.0, 1.0], router.SIGNED_RANK_EXACT_UP_TO)]
        for d in samples:
            with self.subTest(test="signed-rank", n=d.size):
                lower, upper = tails_of_the_signed_rank_test(d)
                counted = rank_counts.signed_rank_tails(d.tolist())
                for mine, theirs in zip((lower, upper), counted):
                    self.assertLessEqual(abs(mine - float(theirs)), 1e-12 * float(theirs))
                self.assertEqual(min(1.0, 2 * min(lower, upper)), router.exact_p_signed_rank(d))
                for alternative, tail in (("less", lower), ("greater", upper)):
                    self.assertEqual(rank_tests.signed_rank(d, alternative=alternative).pvalue, tail)
        groups = [(rng.integers(1, 9, 50).astype(float), rng.integers(2, 10, 50).astype(float)),
                  (rng.permutation(100)[:30] + 0.0, rng.permutation(100)[:45] + 0.5),
                  (rng.integers(1, 30, 1000).astype(float), rng.integers(5, 40, 8).astype(float))]
        for x, y in groups:
            with self.subTest(test="Mann-Whitney", sizes=(x.size, y.size)):
                lower, upper = tails_of_the_mann_whitney_test(x, y)
                counted = rank_counts.rank_sum_tails(x.tolist(), y.tolist())
                for mine, theirs in zip((lower, upper), counted):
                    self.assertLessEqual(abs(mine - float(theirs)), 1e-12 * float(theirs))
                self.assertEqual(min(1.0, 2 * min(lower, upper)), router.exact_p_rank_sum(x, y))
                for alternative, tail in (("less", lower), ("greater", upper)):
                    self.assertEqual(rank_tests.mann_whitney(x, y, alternative).pvalue, tail)

    def test_the_counts_refuse_a_sample_that_is_too_large_to_count(self):
        nearly_equal_sums = np.array([(1.0 if i % 2 else -1.0) * (i + 1) for i in range(5000)])
        for call in (lambda: router.exact_p_signed_rank(nearly_equal_sums, "less"),
                     lambda: router.exact_p_rank_sum(np.arange(8.0) + 0.5, np.arange(20000.0), "greater"),
                     lambda: router.exact_p_rank_sum(np.arange(20000.0), np.arange(8.0) + 0.5, "less")):
            with self.assertRaisesRegex(ValueError, "too large for the exact count"):
                call()
        # the functions that answer a request never get there: outside the sizes they ask for the approximation
        self.assertEqual(rank_tests.signed_rank(nearly_equal_sums, alternative="less").method, rank_tests.NORMAL)
        self.assertEqual(rank_tests.mann_whitney(np.arange(8.0) + 0.5, np.arange(20000.0), "greater").method, rank_tests.NORMAL)

    def test_outside_the_sizes_a_one_sided_p_value_is_scipy_s_approximation_for_that_direction(self):
        rng = np.random.default_rng(29)
        d = (rng.permutation(520) + 1.0) * rng.choice([-1.0, 1.0], 520, p=[0.45, 0.55])
        x, y = rng.normal(0.0, 1.0, 60), rng.normal(0.3, 1.0, 70)
        for alternative in ("less", "greater"):
            with self.subTest(alternative=alternative):
                result = rank_tests.signed_rank(d, alternative=alternative)
                self.assertEqual((result.pvalue, result.method),
                                 (float(stats.wilcoxon(d, method="approx", alternative=alternative).pvalue), rank_tests.NORMAL))
                result = rank_tests.mann_whitney(x, y, alternative)
                self.assertEqual((result.pvalue, result.method),
                                 (float(stats.mannwhitneyu(x, y, alternative=alternative, method="asymptotic").pvalue), rank_tests.NORMAL))

    def test_ten_against_ten_without_overlap_is_counted(self):
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        result = rank_tests.mann_whitney(x, y)
        self.assertEqual((result.pvalue, result.method), (2 / math.comb(20, 10), rank_tests.EXACT))
        self.assertEqual(f"{result.pvalue:.6f}", "0.000011")
        self.assertEqual(f"{float(stats.mannwhitneyu(x, y, method='asymptotic').pvalue):.5f}", "0.00018")
        self.assertEqual(rank_tests.mann_whitney(x, y, "less").pvalue, 1 / math.comb(20, 10))
        self.assertEqual(rank_tests.mann_whitney(x, y, "greater").pvalue, 1.0)
        # nine against nine with ties has 48,620 allocations: counted too
        tied_x, tied_y = [1.0, 2.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0], [2.0, 3.0, 3.0, 5.0, 6.0, 8.0, 9.0, 9.5, 10.0]
        tied = rank_tests.mann_whitney(tied_x, tied_y)
        self.assertEqual((tied.pvalue, tied.method),
                         (float(rank_counts.twice_the_smaller(*rank_counts.rank_sum_tails(tied_x, tied_y))), rank_tests.EXACT_TIED))
        # one table for every caller: there is no size of its own to hand over
        with self.assertRaises(TypeError):
            rank_tests.mann_whitney(x, y, exact_without_ties_below=20)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTwoRoutesTest(SimpleTestCase):
    SIGNED, INDEPENDENT = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/mann-whitney/"

    def _post(self, url, **body):
        return Client().post(url, json.dumps(body), content_type="application/json")

    def _result(self, url, **body):
        response = self._post(url, **body)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["high_precision_result"]

    def test_the_signed_rank_route_leaves_out_the_pairs_that_do_not_differ(self):
        first, second = NINE_SAME
        for sent in ({}, {"zero_method": "wilcox"}, {"correction": False}):
            with self.subTest(sent=sent):
                result = self._result(self.SIGNED, x=first, y=second, **sent)
                self.assertEqual((float(result["p_value"]), result["sample_sizes"], result["p_value_method"]), (0.0625, [14, 5], "exact"))

    def test_the_signed_rank_route_when_no_pair_differs(self):
        # The route asks Guardian before it computes, and Guardian stops a signed-rank test of pairs that do not
        # differ: there is nothing to rank. The answer holds the sentence of the decision and no result.
        same = [1.0, 2.0, 3.0, 4.0]
        response = self._post(self.SIGNED, x=same, y=same)
        self.assertEqual(response.status_code, 422, response.content[:300])
        answer = response.json()
        self.assertEqual((answer["error"], answer["results"]),
                         ("Wilcoxon signed-rank test does not run: every difference is zero; there is nothing to rank or count.", None))
        # the calculator, asked without the route, still answers that there is no evidence of a difference
        result = HighPrecisionNonParametric().wilcoxon_signed_rank(np.array(same), np.array(same), correction=False).to_dict()
        self.assertEqual((float(result["p_value"]), result["sample_sizes"], result["interpretation"]),
                         (1.0, [4], "All differences are zero; no evidence of difference"))
        self.assertNotIn("p_value_method", result)

    def test_the_signed_rank_route_ranks_equal_differences_as_ties(self):
        result = self._result(self.SIGNED, x=BEFORE, y=AFTER)
        self.assertEqual((float(result["p_value"]), result["p_value_method"], result["ties_present"]), (58 / 128, "exact, given the ties", True))
        self.assertEqual((float(result["test_statistic"]), sorted(float(v) for v in result["sum_ranks"].values())), (8.0, [8.0, 20.0]))
        self.assertIs(result["ties_correction_applied"], False)        # an exact count applies no correction

    def test_a_one_sided_request_to_the_signed_rank_route(self):
        for first, second in ((HIGH, LOW), (LOW, HIGH)):
            for alternative in ("less", "greater", "two-sided"):
                with self.subTest(first=first[0], alternative=alternative):
                    result = self._result(self.SIGNED, x=first, y=second, alternative=alternative)
                    expected = stats.wilcoxon(first, second, alternative=alternative, method="exact")
                    self.assertEqual((float(result["p_value"]), float(result["test_statistic"])), (float(expected.pvalue), float(expected.statistic)))

    def test_an_option_that_asks_for_another_computation_is_refused(self):
        refused = (
            (self.SIGNED, dict(x=BEFORE, y=AFTER, zero_method="pratt"), "zero_method 'pratt' is not offered"),
            (self.SIGNED, dict(x=BEFORE, y=AFTER, zero_method="zsplit"), "zero_method 'zsplit' is not offered"),
            (self.SIGNED, dict(x=BEFORE, y=AFTER, correction=True), "correction true is not offered"),
            (self.INDEPENDENT, dict(group1=TIED_X, group2=TIED_Y, use_continuity=False), "use_continuity false is not offered"),
        )
        for url, body, reason in refused:
            with self.subTest(reason=reason):
                response = self._post(url, **body)
                self.assertEqual(response.status_code, 400, response.content[:300])
                self.assertIn(reason, response.json()["error"])

    def test_the_mann_whitney_route(self):
        tied = self._result(self.INDEPENDENT, group1=TIED_X, group2=TIED_Y)
        self.assertEqual((float(tied["p_value"]), tied["p_value_method"], float(tied["test_statistic"])), (2 / 35, "exact, given the ties", 0.0))
        self.assertIs(tied["ties_correction_applied"], False)
        x, y = [1.0, 2.0, 2.0, 3.0, 4.0] * 5, [2.0, 3.0, 3.0, 4.0, 5.0] * 5                # 25 against 25, tied
        counted = self._result(self.INDEPENDENT, group1=x, group2=y, use_continuity=True)
        self.assertEqual((counted["p_value_method"], counted["ties_correction_applied"]), ("exact, given the ties", False))
        self.assertEqual(float(counted["p_value"]), float(rank_counts.twice_the_smaller(*rank_counts.rank_sum_tails(x, y))))
        many = self._result(self.INDEPENDENT, group1=x * 3, group2=y * 3, use_continuity=True)                 # 75 against 75
        self.assertEqual((many["p_value_method"], many["ties_correction_applied"]), ("normal approximation with the correction for ties", True))

    def test_the_mann_whitney_route_and_the_engine_follow_one_table(self):
        # Two untied groups of ten: the route had a range of its own (exact below 20 values a group) while the engine
        # took the normal approximation from 9 values on. Both count now, and both name what they did.
        ten = ([float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)])
        many = ([float(i) for i in range(1, 52)], [float(i) + 0.5 for i in range(20, 71)])          # 51 against 51
        for (x, y), named in ((ten, "exact"), (many, "normal approximation")):
            with self.subTest(sizes=(len(x), len(y))):
                route = self._result(self.INDEPENDENT, group1=x, group2=y)
                engine = ENGINE.execute_with_cascade([np.array(x), np.array(y)], "mann_whitney_u", declared_independent=True,
                                                     outcome_type="continuous").result
                self.assertEqual((route["p_value_method"], engine.additional["method"]), (named, named))
                self.assertEqual(float(route["p_value"]), engine.p_value)
        self.assertEqual(float(self._result(self.INDEPENDENT, group1=ten[0], group2=ten[1])["p_value"]), 2 / math.comb(20, 10))
        self.assertFalse(hasattr(HighPrecisionNonParametric, "EXACT_WITHOUT_TIES_BELOW"))

    def test_the_z_score_of_the_signed_rank_route_is_the_one_its_approximation_uses(self):
        differences = [(i + 1) * 0.25 * (-1 if i % 3 == 0 else 1) for i in range(520)]          # 520 sizes: no ties, above 500
        base = [20.0 + 2.0 * i for i in range(520)]
        first = [b + d for b, d in zip(base, differences)]
        for alternative in ("two-sided", "less", "greater"):
            with self.subTest(alternative=alternative):
                result = self._result(self.SIGNED, x=first, y=base, alternative=alternative)
                self.assertEqual(result["p_value_method"], "normal approximation")
                z = float(result["z_score"])
                from_z = {"two-sided": 2 * stats.norm.sf(abs(z)), "less": stats.norm.cdf(z), "greater": stats.norm.sf(z)}[alternative]
                self.assertAlmostEqual(float(result["p_value"]), float(from_z), places=12)


class TheOtherCallersTest(SimpleTestCase):
    def test_the_analytics_service(self):
        from core.services.analytics.statistical.statistical_tests import StatisticalTestService

        first, second = NINE_SAME
        table = pd.DataFrame({"before": first, "after": second})
        result = StatisticalTestService().run_nonparametric_test(table, "wilcoxon", {"variable1": "before", "variable2": "after"})
        self.assertEqual((result["p_value"], result["p_value_method"], result["n_nonzero_differences"]), (0.0625, "exact", 5))
        groups = pd.DataFrame({"value": TIED_X + TIED_Y, "group": ["a"] * 3 + ["b"] * 4})
        result = StatisticalTestService().run_nonparametric_test(groups, "mann_whitney", {"variable": "value", "group": "group"})
        self.assertEqual((result["p_value"], result["p_value_method"]), (2 / 35, "exact, given the ties"))

    def test_the_nonparametric_service(self):
        from core.services.nonparametric import NonParametricService

        service = NonParametricService()
        first, second = NINE_SAME
        paired = service.wilcoxon_signed_rank_test(np.array(first), np.array(second))
        self.assertEqual((paired.p_value, paired.method_used), (0.0625, "exact"))
        seven = service.wilcoxon_signed_rank_test(np.array(BEFORE), np.array(AFTER))
        self.assertEqual((seven.p_value, seven.method_used), (58 / 128, "exact, given the ties"))
        # the two columns are handed over, not their differences: with 20,000 added the sizes are equal against the
        # size of the data, and not against the size of the differences
        shifted = service.wilcoxon_signed_rank_test(np.array(BEFORE) + 20000, np.array(AFTER) + 20000)
        self.assertEqual((shifted.p_value, shifted.method_used), (58 / 128, "exact, given the ties"))
        one_sample = service.wilcoxon_signed_rank_test(np.array([0.5, -1.5, 2.0, 3.5, -0.25, 4.0, 1.0]))
        self.assertEqual(one_sample.p_value, rank_tests.signed_rank([0.5, -1.5, 2.0, 3.5, -0.25, 4.0, 1.0]).pvalue)
        independent = service.mann_whitney_u_test(np.array(TIED_X), np.array(TIED_Y))
        self.assertEqual((independent.p_value, independent.method_used, independent.exact_p_value), (2 / 35, "exact, given the ties", True))
        with self.assertRaisesRegex(rank_tests.NotOffered, "zero_method 'pratt' is not offered"):
            service.wilcoxon_signed_rank_test(np.array(first), np.array(second), zero_method="pratt")
        with self.assertRaisesRegex(rank_tests.NotOffered, "use_continuity false is not offered"):
            service.mann_whitney_u_test(np.array(TIED_X), np.array(TIED_Y), use_continuity=False)

    def test_groups_of_55_and_36_get_what_scipy_s_default_gives(self):
        # the sizes of the two groups in the RNA-seq case study: more than 10,000 allocations, so a tied gene gets the
        # normal approximation with the correction for ties, which is SciPy's default for a tied sample
        rng = np.random.default_rng(271517)
        for tied in (False, True):
            x, y = rng.normal(5.0, 1.0, 55), rng.normal(5.3, 1.2, 36)
            if tied:
                x, y = np.round(x, 1), np.round(y, 1)
            with self.subTest(tied=tied):
                self.assertEqual(np.unique(np.concatenate([x, y])).size < 91, tied)
                result = rank_tests.mann_whitney(x, y)
                expected = stats.mannwhitneyu(x, y, alternative="two-sided")
                self.assertEqual((result.pvalue, result.statistic), (float(expected.pvalue), float(expected.statistic)))


class TheTwoTestsAreCalledInOnePlaceTest(SimpleTestCase):
    # The module that computes them and the router whose functions it calls. A call anywhere else fails here.
    ALLOWED = {"core/guardian/router.py": 2}
    NAMES = ("wilcoxon", "mannwhitneyu")
    # The one method each of the two functions is asked for by name. The exact p-values are counted by the router.
    APPROXIMATION = {"wilcoxon": "approx", "mannwhitneyu": "asymptotic"}

    @classmethod
    def _calls(cls, path):
        """Lines that call or import scipy's wilcoxon or mannwhitneyu. A file that does not parse is read as text."""
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return [number for number, line in enumerate(text.splitlines(), 1)
                    if any(f"{name}(" in line or f"import {name}" in line for name in cls.NAMES)]
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
                if name in cls.NAMES:
                    found.append(node.lineno)
            elif isinstance(node, ast.alias) and node.name in cls.NAMES:
                found.append(node.lineno)
        return found

    def _source_files(self):
        for path in BACKEND.rglob("*.py"):
            parts = set(path.relative_to(BACKEND).parts)
            if parts & {"tests", "migrations", "node_modules", "staticfiles"} or any(p.startswith(".") or "venv" in p for p in parts):
                continue
            if path.name.startswith("test_") or path.name == "tests.py":
                continue
            yield path.relative_to(BACKEND).as_posix(), path

    def test_no_other_file_calls_scipy_for_these_two_tests(self):
        calls = {}
        for rel, path in self._source_files():
            found = self._calls(path)
            if found:
                calls[rel] = len(found)
        self.assertEqual(calls, self.ALLOWED,
                         "scipy.stats.wilcoxon or mannwhitneyu is called in a new place; use core.utils.rank_tests")

    @classmethod
    def _methods(cls, path):
        """(line, function, the method it names or None) for every call of the two functions in a file."""
        found = []
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
                if name in cls.NAMES:
                    named = next((k.value.value for k in node.keywords if k.arg == "method" and isinstance(k.value, ast.Constant)), None)
                    found.append((node.lineno, name, named))
        return found

    def test_no_call_asks_scipy_for_an_exact_method_or_leaves_the_method_to_it(self):
        for rel in self.ALLOWED:
            calls = self._methods(BACKEND / rel)
            self.assertEqual(len(calls), self.ALLOWED[rel], rel)
            for line, name, named in calls:
                self.assertEqual(named, self.APPROXIMATION[name], f"{rel}:{line} asks for {named!r}")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "module.py"
            path.write_text("from scipy import stats\nstats.wilcoxon(d, method='exact')\nstats.mannwhitneyu(x, y)\n"
                            "stats.mannwhitneyu(x, y, method='auto')\nstats.wilcoxon(d, method='approx')\n", encoding="utf-8")
            self.assertEqual(self._methods(path), [(2, "wilcoxon", "exact"), (3, "mannwhitneyu", None), (4, "mannwhitneyu", "auto"),
                                                   (5, "wilcoxon", "approx")])

    def test_the_scan_finds_a_direct_call(self):
        with tempfile.TemporaryDirectory() as folder:
            for text, expected in (
                ("from scipy import stats\nr = stats.wilcoxon(x, y)\n", [2]),
                ("from scipy.stats import mannwhitneyu\nr = mannwhitneyu(x, y)\n", [1, 2]),
                ("import scipy.stats as st\nr = st.mannwhitneyu(a, b, alternative='less')\n", [2]),
                ("from core.utils import rank_tests\nr = rank_tests.mann_whitney(a, b)\nr = rank_tests.signed_rank(a, b)\n", []),
                ("from scipy import stats\nr = stats.kruskal(a, b)\n", []),
                ("def broken(:\n    r = stats.wilcoxon(x, y)\n", [2]),          # a file that does not parse
            ):
                path = Path(folder) / "module.py"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(sorted(self._calls(path)), expected, text)
