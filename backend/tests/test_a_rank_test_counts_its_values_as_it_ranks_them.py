"""A rank test reads a value as it is written, on every route, and stops where nothing is left to rank.

WHAT WAS WRONG.

1. One request had two answers. Guardian's engine ranked values that are equal up to rounding as one
   value (0.1 + 0.2 and 0.3), and the Mann-Whitney, the Kruskal-Wallis and the Friedman route ranked
   the values as they were computed, with a calculator of their own: for one request the engine
   answered U = 11.5 and the Mann-Whitney route U = 12.

2. Two rules said when two values are one value. Where values are counted, they are one when they
   lie within one part in 10^12 of the largest; where they are ranked, they are one when they are
   written alike with 12 significant digits. Nine values between 1.000000000001 and 1.000000000004
   are several values by the first rule and one by the second. A rank test asked the first rule
   whether a variable varies and then ranked by the second.

3. Paired whole numbers of 13 digits or more (times in milliseconds) lost their differences: eight
   pairs that differ by 1, -2, 3, 4, -5, 6, 7 and 8 got p = 0.15625 from the signed-rank test where
   it is 0.1484375, and from 2^52 on every difference was taken for zero.

4. The engine handed the Kruskal-Wallis and the Friedman test to SciPy, which takes each statistic
   as the difference of two numbers of one size. Where the rank sums do not differ at all the
   statistic is 0, SciPy returns a little less, and SciPy 1.17.1 has no p-value for a statistic below
   zero: three groups that each hold 32 times the value 1 and 19 times the value 2 ended in "did
   not return a finite p-value".

5. The correlation route answered a variable that takes a single value in three ways: status 400
   for Kendall's tau, status 500 for Pearson's and Spearman's correlation, and status 200 without a
   coefficient where only a rank test reads one value.

6. Two functions answered one question, whether values differ beyond rounding, by two comparisons.
   For x = 2.000000000003 and 2.000000000005, three times each, the router let a rank correlation
   run and the test function refused it: the request ended in an error of execution.

THE RULE. A value is ranked as it is written with 12 significant digits, and never coarser than whole
numbers. A rank test runs on what varies both as its values are counted and as it ranks them, and
stops with a sentence on what does not. The three rank routes hand their calculator the columns as
Guardian's own rank tests rank them. The differences of whole numbers are taken as they are, at every
size. The Kruskal-Wallis and the Friedman statistic are computed from the ranks, in whole numbers. A
statistic that is no number and a p-value outside 0 to 1 are no result, and a p-value that rounding
put above 1 is 1. The correlation route asks Guardian before it computes, and a variable that takes a
single value is answered with status 422 and the sentence of the decision.
"""

import itertools
import json
import math
import warnings
from decimal import Decimal
from pathlib import Path
from unittest import mock

import numpy as np
from django.conf import settings
from django.test import TestCase, override_settings
from scipy import stats

from api.v1 import guardian_first, nonparametric_views
from core import hp_correlation_comprehensive
from core.guardian import router
from core.guardian.guardian_core import GuardianCore, GuardianInputError
from core.services import cascade_engine

ROOT = Path(settings.BASE_DIR).parent
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "values-as-they-are-ranked"}})
ENGINE, CHECK, CORRELATION = "/api/v1/autonomous/cascade/", "/api/guardian/check/", "/api/v1/stats/correlation/"
MANN_WHITNEY, KRUSKAL_WALLIS, FRIEDMAN = "/api/v1/nonparametric/mann-whitney/", "/api/v1/nonparametric/kruskal-wallis/", "/api/v1/nonparametric/friedman/"
WILCOXON, SIGN = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/sign/"

# Nine values that agree in their first 12 significant digits and lie more than one part in 10^12
# apart: several values as they are counted, one value as a rank test reads it.
ONE_AS_RANKED = [1.0 + k * 1e-12 for k in (1, 3, 2, 4, 1, 2, 4, 3, 2)]
OTHER = [3.1, 4.7, 1.2, 5.9, 2.6, 5.3, 5.8, 9.7, 9.3]
NINE_TIMES_ONE_VALUE = [5.0] * 9
# Two typed values whose range lies within rounding of one part in 10^12 of their size, and are
# written differently with 12 digits: two values for a rank test.
AT_THE_TOLERANCE = [2.000000000003, 2.000000000005, 2.000000000003, 2.000000000005, 2.000000000005, 2.000000000003]
ITS_RANKS = [1.0, 2.0, 1.0, 2.0, 2.0, 1.0]
ONE_TO_SIX = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
# Data as they are computed, and the same data written in tenths. 0.1 + 0.2 is 0.30000000000000004.
FIRST, FIRST_IN_TENTHS = [0.1 + 0.2, 0.5, 0.7, 0.2, 0.9], [3.0, 5.0, 7.0, 2.0, 9.0]
SECOND, SECOND_IN_TENTHS = [0.3, 0.4, 0.6, 0.8, 0.1, 1.1], [3.0, 4.0, 6.0, 8.0, 1.0, 11.0]
THIRD, THIRD_IN_TENTHS = [0.35, 0.45, 0.65, 0.05, 1.3], [3.5, 4.5, 6.5, 0.5, 13.0]
# three conditions on six subjects; the first subject has 0.1 + 0.2 under one condition and 0.3 under another
CONDITIONS = [[0.1 + 0.2, 0.5, 0.2, 0.9, 0.4, 0.6], [0.3, 0.4, 0.7, 0.1, 0.8, 0.5], [0.6, 0.1, 0.5, 0.3, 0.2, 0.9]]
CONDITIONS_IN_TENTHS = [[3.0, 5.0, 2.0, 9.0, 4.0, 6.0], [3.0, 4.0, 7.0, 1.0, 8.0, 5.0], [6.0, 1.0, 5.0, 3.0, 2.0, 9.0]]
# Eight pairs that differ by these steps. The first numbers lie far enough apart for the columns to vary.
STEPS = [1, -2, 3, 4, -5, 6, 7, 8]
SPREAD = [37 * 2 ** 14 * i for i in range(8)]
# Data whose rank sums do not differ at all: the statistic is 0 and the p-value is 1.
SAME = [1.0] * 32 + [2.0] * 19
EVERY_RANK_THREE_TIMES = [[float(v) for v in np.roll(np.arange(1.0, 8.0), shift)] for shift in range(7)] * 3      # one row per unit
ITS_CONDITIONS = [list(column) for column in zip(*EVERY_RANK_THREE_TIMES)]
# Pearson's correlation of these is exactly 0.
FIVE_PAIRS = ([-2.0, -1.0, 0.0, 1.0, 2.0], [1.0, 2.0, 5.0, 2.0, 1.0])
OTHER_PAIRS = ([6.0, 10.0, 3.0, 6.0, 6.0], [6.0, 7.0, 7.0, 8.0, 7.0])


def pairs_at(base):
    first = [base + step for step in SPREAD]
    return [a + d for a, d in zip(first, STEPS)], first


def exact_p_of_the_signed_rank_test(steps):
    """Twice the share of the sign patterns whose smaller rank sum is at most the observed one: counted."""
    ranks = [sorted(abs(s) for s in steps).index(abs(s)) + 1 for s in steps]
    observed = min(sum(r for r, s in zip(ranks, steps) if s > 0), sum(r for r, s in zip(ranks, steps) if s < 0))
    at_most = sum(1 for signs in itertools.product((0, 1), repeat=len(ranks)) if sum(r for r, keep in zip(ranks, signs) if keep) <= observed)
    return min(1.0, 2.0 * at_most / 2 ** len(ranks))


def exact_p_of_the_sign_test(steps):
    fewer = min(sum(s > 0 for s in steps), sum(s < 0 for s in steps))
    return min(1.0, 2.0 * sum(math.comb(len(steps), k) for k in range(fewer + 1)) / 2 ** len(steps))


class Posts:
    def post(self, url, body):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def stopped(self, url, body):
        """The answer every route gives to a request that the decision stops."""
        status, answer = self.post(url, body)
        self.assertEqual(status, 422, answer)
        self.assertIsNone(answer["results"])
        self.assertIs(answer["guardian"]["can_proceed"], False)
        self.assertIn(answer["error"], answer["guardian"]["notes"])        # the sentence of the decision
        return answer

    def engine(self, test, data, **declared):
        return self.post(ENGINE, {"test": test, "data": data, **declared})


@override_settings(**SETTINGS)
class TheThreeRankRoutesRankAsTheEngineTest(Posts, TestCase):
    """One request has one answer: the route's calculator is handed the columns as a rank test ranks them."""

    REQUESTS = {
        MANN_WHITNEY: (lambda a, b, c: {"group1": a, "group2": b, "declared_independent": True}, "mann_whitney_u", dict(declared_independent=True)),
        KRUSKAL_WALLIS: (lambda a, b, c: {"groups": [a, b, c], "declared_independent": True}, "kruskal_wallis", dict(declared_independent=True)),
    }

    def test_the_data_as_computed_are_two_numbers_and_one_value_on_paper(self):
        self.assertNotEqual(FIRST[0], SECOND[0])
        self.assertEqual(repr(FIRST[0]), "0.30000000000000004")
        self.assertEqual([list(column) for column in router.as_ranked(FIRST, SECOND)][0][0], 0.3)

    def test_the_mann_whitney_and_the_kruskal_wallis_route_answer_as_for_the_same_data_in_tenths(self):
        for url, (body, test, declared) in self.REQUESTS.items():
            with self.subTest(route=url):
                status, computed = self.post(url, body(FIRST, SECOND, THIRD))
                self.assertEqual(status, 200, computed)
                status, tenths = self.post(url, body(FIRST_IN_TENTHS, SECOND_IN_TENTHS, THIRD_IN_TENTHS))
                self.assertEqual(status, 200, tenths)
                for key in ("test_statistic", "p_value"):
                    self.assertEqual(computed["results"][key], tenths["results"][key], key)
                # and it is the engine's answer for the same request
                columns = [FIRST, SECOND] if test == "mann_whitney_u" else [FIRST, SECOND, THIRD]
                status, engine = self.engine(test, {f"g{i}": column for i, column in enumerate(columns)}, **declared)
                self.assertEqual(status, 200, engine)
                self.assertAlmostEqual(float(computed["results"]["test_statistic"]), engine["result"]["statistic"], places=9)
                self.assertAlmostEqual(float(computed["results"]["p_value"]), engine["result"]["p_value"], places=12)

    def test_the_values_as_computed_would_be_ranked_otherwise(self):
        """What the routes answered before: the statistic of the values as two ranks. It is another number."""
        calculator = nonparametric_views.nonparametric_calculator
        as_computed = calculator.mann_whitney_u(np.array(FIRST), np.array(SECOND))
        on_paper = calculator.mann_whitney_u(*router.as_ranked(FIRST, SECOND))
        self.assertEqual(abs(float(as_computed.test_statistic) - float(on_paper.test_statistic)), 0.5)
        status, answer = self.post(MANN_WHITNEY, {"group1": FIRST, "group2": SECOND, "declared_independent": True})
        self.assertEqual(float(answer["results"]["test_statistic"]), float(on_paper.test_statistic))

    def test_the_friedman_route_answers_as_for_the_same_data_in_tenths(self):
        status, computed = self.post(FRIEDMAN, {"groups": CONDITIONS})
        self.assertEqual(status, 200, computed)
        status, tenths = self.post(FRIEDMAN, {"groups": CONDITIONS_IN_TENTHS})
        self.assertEqual(status, 200, tenths)
        for key in ("test_statistic", "p_value"):
            self.assertEqual(computed["results"][key], tenths["results"][key], key)
        status, engine = self.engine("friedman", {f"c{i}": column for i, column in enumerate(CONDITIONS)}, matched=True)
        self.assertEqual(status, 200, engine)
        self.assertAlmostEqual(float(computed["results"]["test_statistic"]), engine["result"]["statistic"], places=9)
        # ranked as computed, the first subject has three ranks and no tie: another statistic
        self.assertNotAlmostEqual(float(stats.friedmanchisquare(*CONDITIONS).statistic), float(stats.friedmanchisquare(*CONDITIONS_IN_TENTHS).statistic), places=3)
        self.assertAlmostEqual(float(computed["results"]["test_statistic"]), float(stats.friedmanchisquare(*CONDITIONS_IN_TENTHS).statistic), places=9)

    def test_each_route_hands_its_calculator_the_columns_as_they_are_ranked(self):
        calculator, seen = nonparametric_views.nonparametric_calculator, []
        kind = type(calculator)

        def keep(name):
            return lambda *columns, **named: seen.append([np.array(c, dtype=float) for c in columns]) or getattr(kind, name)(calculator, *columns, **named)

        with mock.patch.object(calculator, "mann_whitney_u", side_effect=keep("mann_whitney_u")):
            self.post(MANN_WHITNEY, {"group1": FIRST, "group2": SECOND, "declared_independent": True})
        with mock.patch.object(calculator, "kruskal_wallis", side_effect=keep("kruskal_wallis")):
            self.post(KRUSKAL_WALLIS, {"groups": [FIRST, SECOND, THIRD], "declared_independent": True})
        with mock.patch.object(calculator, "friedman", side_effect=keep("friedman")):
            self.post(FRIEDMAN, {"groups": CONDITIONS})
        self.assertEqual(len(seen), 3)
        self.assertEqual([column.tolist() for column in seen[0]], [list(c) for c in router.as_ranked(FIRST, SECOND)])
        self.assertEqual([column.tolist() for column in seen[1]], [list(c) for c in router.as_ranked(FIRST, SECOND, THIRD)])
        self.assertEqual(seen[2][0].tolist(), np.column_stack(router.as_ranked(*CONDITIONS)).tolist())
        for handed in (seen[0][0], seen[1][0]):
            self.assertEqual(handed[0], 0.3)                    # 0.1 + 0.2 was sent
        self.assertEqual(seen[2][0][0].tolist(), [0.3, 0.3, 0.6])

    def test_results_cached_under_the_older_rule_are_not_served(self):
        from api.v1.cache_utils import CACHE_SCHEMA_VERSION

        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 11)

    def test_the_bridge_gives_the_columns_of_the_decision_as_they_are_ranked(self):
        asked = guardian_first.ask("mann_whitney_u", [FIRST, SECOND], {"declared_independent": True})
        self.assertEqual([list(c) for c in guardian_first.columns_as_ranked(asked)], [list(c) for c in router.as_ranked(*asked.groups)])
        self.assertEqual(list(asked.groups[0])[0], 0.1 + 0.2)   # the decision read the values as they were sent

    def test_values_that_a_rank_test_reads_as_one_value_stop_each_route(self):
        x = ONE_AS_RANKED
        self.assertFalse(router._flat(x))                                             # several values as they are counted
        self.assertEqual(len(set(router.as_ranked(x)[0].tolist())), 1)                # one value as it is ranked
        calculator = nonparametric_views.nonparametric_calculator
        requests = {MANN_WHITNEY: ({"group1": x[:4], "group2": x[4:], "declared_independent": True}, "mann_whitney_u"),
                    KRUSKAL_WALLIS: ({"groups": [x[:3], x[3:6], x[6:]], "declared_independent": True}, "kruskal_wallis"),
                    FRIEDMAN: ({"groups": [x[:3], x[3:6], x[6:]]}, "friedman")}
        for url, (body, method) in requests.items():
            with self.subTest(route=url), mock.patch.object(calculator, method, side_effect=AssertionError("nothing is computed")):
                answer = self.stopped(url, body)
                self.assertIn(router.READ_AS_ONE_VALUE, answer["error"])


@override_settings(**SETTINGS)
class TheSignedRoutesTakeWholeDifferencesAsTheyAreTest(Posts, TestCase):
    def test_the_two_exact_p_values_are_counted(self):
        self.assertEqual((exact_p_of_the_signed_rank_test(STEPS), exact_p_of_the_sign_test(STEPS)), (0.1484375, 0.2890625))

    def test_eight_pairs_get_the_answer_of_their_steps_at_every_size(self):
        want = {WILCOXON: exact_p_of_the_signed_rank_test(STEPS), SIGN: exact_p_of_the_sign_test(STEPS)}
        for url in (WILCOXON, SIGN):
            answers = {}
            for size, base in (("times in milliseconds", 1733312345678), ("at 2 ** 52", 2 ** 52), ("without their common part", 0)):
                second, first = pairs_at(base)
                self.assertTrue(all(float(int(float(v))) == float(v) and int(float(v)) == v for v in second + first), size)     # each number is a double
                with self.subTest(route=url, size=size):
                    status, answer = self.post(url, {"x": second, "y": first})
                    self.assertEqual(status, 200, answer)
                    self.assertEqual(float(answer["results"]["p_value"]), want[url])
                    answers[size] = (answer["results"]["test_statistic"], answer["results"]["p_value"])
            self.assertEqual(len(set(answers.values())), 1, answers)

    def test_the_engine_gives_the_same_two_p_values(self):
        for test, want in (("wilcoxon_signed_rank", exact_p_of_the_signed_rank_test(STEPS)), ("sign_test", exact_p_of_the_sign_test(STEPS))):
            for base in (1733312345678, 2 ** 52, 0):
                second, first = pairs_at(base)
                with self.subTest(test=test, base=base):
                    status, answer = self.engine(test, {"x": second, "y": first}, matched=True)
                    self.assertEqual(status, 200, answer)
                    self.assertEqual(answer["result"]["p_value"], want)


@override_settings(**SETTINGS)
class TheCorrelationRouteAsksGuardianFirstTest(Posts, TestCase):
    METHODS = ("pearson", "spearman", "kendall")

    def coefficient_and_p(self, answer):
        return answer["primary_result"]["correlation_coefficient"], answer["primary_result"]["p_value"]

    def test_nine_times_one_value_is_answered_with_the_sentence_of_the_decision(self):
        calculator = hp_correlation_comprehensive.HighPrecisionCorrelation
        for method in self.METHODS:
            for place, (x, y) in enumerate(((NINE_TIMES_ONE_VALUE, OTHER), (OTHER, NINE_TIMES_ONE_VALUE)), start=1):
                with self.subTest(method=method, variable=place):
                    with mock.patch.object(calculator, "pearson_correlation", side_effect=AssertionError("nothing is computed")), \
                         mock.patch.object(calculator, "spearman_correlation", side_effect=AssertionError("nothing is computed")), \
                         mock.patch.object(calculator, "kendall_tau", side_effect=AssertionError("nothing is computed")):
                        answer = self.stopped(CORRELATION, {"x": x, "y": y, "method": method})
                    self.assertEqual(answer.get("method"), method)
                    # the sentence is the one the check gives for the same request
                    status, check = self.post(CHECK, {"data": {"x": x, "y": y}, "test_type": method})
                    self.assertEqual(status, 200, check)
                    self.assertEqual(answer["error"], check["notes"][0])
                    self.assertIn(f"variable {place} ", answer["error"])

    def test_the_route_asks_about_its_two_columns_and_about_nothing_else(self):
        """The route reads no identifiers and no declarations, so it hands none to Guardian: the answer to a request that
        sends them is the answer to its two columns."""
        subjects = [f"s{i}" for i in range(9)]
        sent_with_it = {"a declaration of independence": {"declared_independent": True},
                        "a declaration that is neither true nor false": {"matched": "yes"},
                        "identifiers of which one comes twice": {"unit_ids": [subjects[:8] + subjects[:1]] * 2},
                        "identifiers that do not line up row by row": {"unit_ids": [subjects, subjects[:8] + ["another"]]}}
        for method, label in (("pearson", "Pearson correlation"), ("spearman", "Spearman rank correlation"), ("kendall", "Kendall's tau")):
            alone = self.stopped(CORRELATION, {"x": NINE_TIMES_ONE_VALUE, "y": OTHER, "method": method})
            self.assertEqual(alone["error"],
                             f"{label} does not run: variable 1 takes a single value in the rows analysed, so the correlation is not defined.")
            self.assertEqual((alone["guardian"]["design"][0]["assumption"], alone["guardian"]["design"][0]["basis"]), ("independence", None))
            for what, more in sent_with_it.items():
                with self.subTest(method=method, sent_with_it=what):
                    self.assertEqual(self.stopped(CORRELATION, {"x": NINE_TIMES_ONE_VALUE, "y": OTHER, "method": method, **more}), alone)
        with mock.patch("api.v1.correlation_views.ask_guardian", wraps=guardian_first.ask) as asked:
            self.post(CORRELATION, {"x": OTHER[::-1], "y": OTHER, "method": "pearson", "declared_independent": True, "unit_ids": [subjects, subjects]})
        self.assertEqual(asked.call_args.args, ("pearson", [OTHER[::-1], OTHER], {}))

    def test_the_rule_is_asked_of_the_rows_the_procedure_analyses(self):
        # the last row has no value of the second variable; in the rows that are left the first takes a single value
        for method, label in (("pearson", "Pearson correlation"), ("spearman", "Spearman rank correlation")):
            with self.subTest(method=method):
                asked = guardian_first.ask(method, [[5.0, 5.0, 5.0, 5.0, 9.0], [1.0, 2.0, 3.0, 4.0, None]], {})
                self.assertFalse(asked.runs)
                self.assertEqual(asked.not_defined,
                                 f"{label} does not run: variable 1 takes a single value in the rows analysed, so the correlation is not defined.")
                # the first sentence of this decision is about the row that was left out, and the route gives the rule's
                self.assertEqual(asked.reason, "1 row(s) with a missing value in any variable were removed")
                body, status = guardian_first.stopped(asked, reason=asked.not_defined)
                self.assertEqual((status, body["error"]), (422, asked.not_defined))
                self.assertEqual(guardian_first.stopped(asked)[0]["error"], asked.reason)
        # all five rows of the first variable hold two values: asked of the columns as they were sent, the rule finds nothing
        self.assertIsNone(router._undefined_correlation(router.CheckContext(groups=(np.array([5.0, 5.0, 5.0, 5.0, 9.0]), np.array([1.0, 2.0, 3.0, 4.0, 6.0])))))

    def test_values_that_a_rank_test_reads_as_one_stop_the_two_rank_correlations(self):
        for method in ("spearman", "kendall"):
            for x, y in ((ONE_AS_RANKED, OTHER), (OTHER, ONE_AS_RANKED)):
                with self.subTest(method=method):
                    answer = self.stopped(CORRELATION, {"x": x, "y": y, "method": method})
                    self.assertIn(router.READ_AS_ONE_VALUE, answer["error"])
        # as they are counted the values vary, and Pearson's correlation is computed
        status, answer = self.post(CORRELATION, {"x": ONE_AS_RANKED, "y": OTHER, "method": "pearson"})
        self.assertEqual(status, 200, answer)
        self.assertIsNotNone(answer["primary_result"]["correlation_coefficient"])

    def test_a_variable_at_the_tolerance_gets_the_answer_of_its_ranks(self):
        self.assertFalse(router._flat(AT_THE_TOLERANCE))
        self.assertEqual(router._distinct(AT_THE_TOLERANCE), 2)
        self.assertEqual(sorted(set(router.as_ranked(AT_THE_TOLERANCE)[0].tolist())), [2.0, 2.00000000001])
        for method in ("spearman", "kendall"):
            for x, ranks, y in ((AT_THE_TOLERANCE, ITS_RANKS, ONE_TO_SIX), (ONE_TO_SIX, ONE_TO_SIX, AT_THE_TOLERANCE)):
                with self.subTest(method=method):
                    status, answer = self.post(CORRELATION, {"x": x, "y": y, "method": method})
                    self.assertEqual(status, 200, answer)
                    as_ranks = (ranks, ONE_TO_SIX) if x is AT_THE_TOLERANCE else (ONE_TO_SIX, ITS_RANKS)
                    status, of_the_ranks = self.post(CORRELATION, {"x": as_ranks[0], "y": as_ranks[1], "method": method})
                    self.assertEqual(status, 200, of_the_ranks)
                    self.assertEqual(self.coefficient_and_p(answer), self.coefficient_and_p(of_the_ranks))
                    self.assertEqual(float(answer["primary_result"]["p_value"]), 1.0)
        status, answer = self.post(CORRELATION, {"x": AT_THE_TOLERANCE, "y": ONE_TO_SIX, "method": "spearman"})
        self.assertAlmostEqual(float(answer["primary_result"]["correlation_coefficient"]), 1.0 / math.sqrt(105.0), places=12)

    def test_data_as_computed_get_the_answer_of_the_same_data_in_tenths(self):
        x, x_in_tenths = [0.1 + 0.2, 0.3, 0.1, 0.5, 0.7, 0.2], [3.0, 3.0, 1.0, 5.0, 7.0, 2.0]
        y, y_in_tenths = [0.4, 0.6, 0.3, 0.8, 0.9, 0.1], [4.0, 6.0, 3.0, 8.0, 9.0, 1.0]
        for method in ("spearman", "kendall"):
            with self.subTest(method=method):
                status, computed = self.post(CORRELATION, {"x": x, "y": y, "method": method})
                status_tenths, tenths = self.post(CORRELATION, {"x": x_in_tenths, "y": y_in_tenths, "method": method})
                self.assertEqual((status, status_tenths), (200, 200))
                self.assertEqual(self.coefficient_and_p(computed), self.coefficient_and_p(tenths))
                self.assertIs(computed["primary_result"]["tied_values"], True)

    def test_two_columns_that_guardian_refuses_are_answered_400_with_its_sentence(self):
        """Nothing is computed for them. Left to the route's own computation, these requests ended in status 500."""
        nothing_varies = "every group is constant; there is no within-group variation to test"
        too_large = "the values are too large or too small in magnitude for double-precision arithmetic; express them in another unit"
        huge = [1e308, -1e308, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        refused = {"two variables of one value each": (NINE_TIMES_ONE_VALUE, [7.0] * 9, nothing_varies),
                   "1e308 and -1e308 beside a variable that varies": (OTHER, huge, too_large),
                   "1e308 and -1e308 beside a variable of one value": (NINE_TIMES_ONE_VALUE, huge, too_large),
                   "values near 1e60 beside a variable that varies": ([v * 1e60 for v in OTHER[::-1]], OTHER, too_large),
                   "one value of 1.1e50 among nine": ([1.1e50] + OTHER[:8], OTHER, too_large)}
        calculator = hp_correlation_comprehensive.HighPrecisionCorrelation
        for what, (x, y, sentence) in refused.items():
            for method in self.METHODS:
                for first, second in ((x, y), (y, x)):
                    with self.subTest(refused=what, method=method):
                        with self.assertRaises(GuardianInputError) as refusal:
                            guardian_first.ask(method, [first, second], {})
                        self.assertEqual(str(refusal.exception), sentence)
                        with mock.patch.object(calculator, "pearson_correlation", side_effect=AssertionError("nothing is computed")), \
                             mock.patch.object(calculator, "spearman_correlation", side_effect=AssertionError("nothing is computed")), \
                             mock.patch.object(calculator, "kendall_tau", side_effect=AssertionError("nothing is computed")):
                            status, answer = self.post(CORRELATION, {"x": first, "y": second, "method": method})
                        self.assertEqual((status, answer), (400, {"error": sentence, "error_type": "GuardianInputError"}))
        # the limit is the gate's: the largest value of the two columns above 1e50. At 1e50 the route computes
        self.assertEqual(router.MAGNITUDE_LIMITS[1], 1e50)
        for method in self.METHODS:
            status, answer = self.post(CORRELATION, {"x": [1e50] + OTHER[:8], "y": OTHER, "method": method})
            self.assertEqual(status, 200, answer)
            self.assertIsNotNone(answer["primary_result"]["correlation_coefficient"])
        issues = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.assertIn(f'two variables that each take a single value ("{nothing_varies}"), and values above 1e50 in size ("{too_large}").', issues)

    def test_no_request_of_these_ends_in_a_server_error(self):
        """Every request that ended in status 500 on this route before it asked about its two columns, and its neighbours."""
        subjects = [f"s{i}" for i in range(9)]
        x, y = OTHER[::-1], OTHER
        huge = [1e308, -1e308, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        twice, not_lined_up = {"unit_ids": [subjects[:8] + subjects[:1]] * 2}, {"unit_ids": [subjects, subjects[:8] + ["another"]]}
        requests = {
            "nothing declared": ({"x": x, "y": y}, 200),
            "declared_independent false": ({"x": x, "y": y, "declared_independent": False}, 200),
            "a unit comes twice": ({"x": x, "y": y, **twice}, 200),
            "identifiers that do not line up": ({"x": x, "y": y, **not_lined_up}, 200),
            "a declaration that is neither true nor false": ({"x": x, "y": y, "matched": "yes"}, 200),
            "three pairs": ({"x": [1.0, 2.0, 4.0], "y": [3.0, 5.0, 4.0]}, 200),
            "two pairs": ({"x": [1.0, 2.0], "y": [3.0, 5.0]}, 400),
            "nine values beside eight": ({"x": x, "y": y[:8]}, 400),
            "one value, and a unit comes twice": ({"x": NINE_TIMES_ONE_VALUE, "y": y, **twice}, 422),
            "one value, and identifiers that do not line up": ({"x": NINE_TIMES_ONE_VALUE, "y": y, **not_lined_up}, 422),
            "one value, and a declaration that is neither true nor false": ({"x": NINE_TIMES_ONE_VALUE, "y": y, "matched": "yes"}, 422),
            "both variables are one value": ({"x": NINE_TIMES_ONE_VALUE, "y": [7.0] * 9}, 400),
            "1e308 and -1e308 beside a variable that varies": ({"x": y, "y": huge}, 400),
            "1e308 and -1e308 beside one value": ({"x": NINE_TIMES_ONE_VALUE, "y": huge}, 400),
        }
        for what, (body, expected) in requests.items():
            for method in self.METHODS:
                with self.subTest(request=what, method=method):
                    response = self.client.post(CORRELATION, data=json.dumps({**body, "method": method}), content_type="application/json")
                    self.assertEqual(response.status_code, expected, response.content[:200])

    def test_every_other_stop_of_the_decision_leaves_the_route_as_it_was(self):
        """Asked about a request with its identifiers, Guardian stops a correlation for other reasons than a variable of
        one value. This route reads no identifiers and hands none over: for these requests it answers what it answers
        for the two columns alone, as it did before it asked Guardian."""
        x, y = OTHER[::-1], OTHER
        subjects = [f"s{i}" for i in range(9)]
        stops = {"a unit contributes more than one row": ({"unit_ids": [subjects[:8] + subjects[:1]] * 2}, "9 rows come from 8 units"),
                 "the identifiers do not line up row by row": ({"unit_ids": [subjects, subjects[:8] + ["another"]]}, "do not line up row by row")}
        functions = {"pearson": stats.pearsonr, "spearman": stats.spearmanr, "kendall": stats.kendalltau}
        for what, (declared, said) in stops.items():
            for method in self.METHODS:
                with self.subTest(stop=what, method=method):
                    asked = guardian_first.ask(method, [x, y], declared)
                    self.assertFalse(asked.runs)                         # the decision stops this request
                    self.assertIsNone(asked.not_defined)                 # and not by the rule of the procedure
                    self.assertIn(said, asked.reason)
                    status, answer = self.post(CORRELATION, {"x": x, "y": y, "method": method, **declared})
                    self.assertEqual(status, 200, answer)
                    self.assertNotIn("guardian", answer)
                    self.assertNotIn("error", answer)
                    alone = self.post(CORRELATION, {"x": x, "y": y, "method": method})[1]
                    self.assertEqual(answer["primary_result"], alone["primary_result"])
                    self.assertEqual(answer["high_precision_result"], alone["high_precision_result"])
                    self.assertAlmostEqual(float(answer["primary_result"]["correlation_coefficient"]), float(functions[method](x, y)[0]), places=12)
        issues = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.assertIn("A request that sends them gets the answer of its two columns, also where Guardian's check of the same request would "
                      "stop it (a subject that contributes more than one row, identifiers that do not line up row by row).", issues)

    def test_a_request_that_declares_nothing_is_not_stopped(self):
        """Independence that was not assessed stops no correlation as this route asks: the decision lets the test run
        and says in a note what was not assessed. The route computes."""
        x, y = OTHER[::-1], OTHER
        for method in self.METHODS:
            for declared in ({}, {"declared_independent": False}):
                with self.subTest(method=method, declared=declared):
                    asked = guardian_first.ask(method, [x, y], declared)
                    self.assertTrue(asked.runs)
                    self.assertIsNone(asked.not_defined)
                    self.assertEqual(asked.report["not_evaluable"][0]["assumption"], "independence")
                    status, answer = self.post(CORRELATION, {"x": x, "y": y, "method": method, **declared})
                    self.assertEqual(status, 200, answer)
                    self.assertIsNotNone(answer["primary_result"]["correlation_coefficient"])

    def test_two_pairs_and_unequal_lengths_do_not_reach_the_decision(self):
        """The route reads a request with its own serializer first: at least three values in each variable, as many in
        one as in the other, and every value a number. Such a request is answered before Guardian is asked."""
        with mock.patch("api.v1.correlation_views.ask_guardian", side_effect=AssertionError("Guardian is not asked")):
            for method in self.METHODS:
                with self.subTest(method=method):
                    status, answer = self.post(CORRELATION, {"x": [1.0, 2.0], "y": [3.0, 5.0], "method": method})
                    self.assertEqual((status, answer), (400, {"error": "Invalid input", "details": {
                        "x": ["Ensure this field has at least 3 elements."], "y": ["Ensure this field has at least 3 elements."]}}))
                    status, answer = self.post(CORRELATION, {"x": OTHER, "y": OTHER[:8], "method": method})
                    self.assertEqual((status, answer), (400, {"error": "Invalid input", "details": {"non_field_errors": ["x and y must have the same length"]}}))
                    status, answer = self.post(CORRELATION, {"x": OTHER, "y": OTHER[:8] + [None], "method": method})
                    self.assertEqual((status, answer.get("error")), (400, "Invalid input"))

    def test_a_request_that_guardian_cannot_read_for_another_reason_is_computed_as_before(self):
        body = {"x": OTHER, "y": OTHER[::-1], "matched": "yes"}          # a declaration is true or false
        for method in self.METHODS:
            with self.subTest(method=method):
                with self.assertRaises(GuardianInputError):
                    guardian_first.ask(method, [body["x"], body["y"]], body)
                status, answer = self.post(CORRELATION, {**body, "method": method})
                self.assertEqual(status, 200, answer)
                self.assertIsNotNone(answer["primary_result"]["correlation_coefficient"])

    def test_the_stop_is_known_by_its_check_and_not_by_its_words(self):
        one_value, varies = [5.0, 5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0]
        asked = guardian_first.ask("pearson", [one_value, varies], {})
        self.assertFalse(asked.runs)
        self.assertEqual(asked.not_defined, asked.reason)
        self.assertEqual(asked.not_defined, "Pearson correlation does not run: " + router._undefined_correlation(router.CheckContext(groups=(np.array(one_value), np.array(varies)))))
        # two rows: the decision stops the request for its rows, although a variable takes one value as well
        asked = guardian_first.ask("pearson", [[5.0, 5.0], [1.0, 2.0]], {})
        self.assertFalse(asked.runs)
        self.assertIsNone(asked.not_defined)
        # a request that runs
        asked = guardian_first.ask("pearson", [varies, varies[::-1]], {})
        self.assertTrue(asked.runs)
        self.assertIsNone(asked.not_defined)
        # a procedure whose registry entry names no rule
        asked = guardian_first.ask("welch_t", [varies, [2.0, 4.0, 5.0, 9.0]], {"matched": True})
        self.assertFalse(asked.runs)
        self.assertIsNone(asked.not_defined)

    def test_a_refusal_of_a_rank_correlation_is_answered_400_for_both(self):
        """Never status 200 with no coefficient: what the test function refuses is refused in its sentence."""
        refusal = GuardianInputError("a rank correlation needs at least 3 rows")
        for method, function in (("spearman", "spearman_test"), ("kendall", "kendall_test")):
            with self.subTest(method=method), mock.patch.object(router, function, side_effect=refusal):
                status, answer = self.post(CORRELATION, {"x": OTHER, "y": OTHER[::-1], "method": method})
                self.assertEqual(status, 400, answer)
                self.assertEqual((answer["error"], answer["error_type"]), (str(refusal), "GuardianInputError"))

    def test_spearmans_correlation_asks_the_test_function_before_it_ranks(self):
        calculator = hp_correlation_comprehensive.HighPrecisionCorrelation(precision=50)
        with mock.patch.object(calculator, "pearson_correlation", side_effect=AssertionError("nothing is computed from ranks that are all one")):
            with self.assertRaises(GuardianInputError):
                calculator.spearman_correlation(ONE_AS_RANKED, OTHER)


@override_settings(**SETTINGS)
class TheTwoRankStatisticsComeFromTheRanksTest(Posts, TestCase):
    def test_rank_sums_that_do_not_differ_get_a_statistic_of_zero_from_the_engine(self):
        with mock.patch.object(stats, "kruskal", side_effect=AssertionError("the engine does not hand this test to SciPy")), \
             mock.patch.object(stats, "friedmanchisquare", side_effect=AssertionError("the engine does not hand this test to SciPy")):
            status, answer = self.engine("kruskal_wallis", {"a": SAME, "b": SAME, "c": SAME}, declared_independent=True)
            self.assertEqual(status, 200, answer)
            self.assertEqual((answer["result"]["statistic"], answer["result"]["p_value"]), (0.0, 1.0))
            status, answer = self.engine("friedman", {f"c{j}": column for j, column in enumerate(ITS_CONDITIONS)}, matched=True)
            self.assertEqual(status, 200, answer)
            self.assertEqual((answer["result"]["statistic"], answer["result"]["p_value"]), (0.0, 1.0))

    def test_what_scipy_returns_for_the_two_cases(self):
        """The reason: each statistic is the difference of two numbers of one size, and here it is next to nothing, of either sign."""
        for statistic in (float(stats.kruskal(SAME, SAME, SAME)[0]), float(stats.friedmanchisquare(*ITS_CONDITIONS)[0])):
            self.assertLess(abs(statistic), 1e-12)

    def test_the_two_routes_answer_the_two_cases_without_a_status_500(self):
        status, answer = self.post(KRUSKAL_WALLIS, {"groups": [SAME, SAME, SAME], "declared_independent": True})
        self.assertEqual(status, 200, answer)
        self.assertLess(abs(Decimal(answer["results"]["test_statistic"])), Decimal("1e-40"))
        self.assertEqual(float(answer["results"]["p_value"]), 1.0)
        status, answer = self.post(FRIEDMAN, {"measurements": EVERY_RANK_THREE_TIMES})
        self.assertEqual(status, 200, answer)
        self.assertLess(abs(Decimal(answer["results"]["test_statistic"])), Decimal("1e-40"))
        self.assertEqual(float(answer["results"]["p_value"]), 1.0)

    def test_two_groups_with_one_mean_rank(self):
        five = [1.0, 2.0, 3.0, 4.0, 5.0]
        status, answer = self.engine("kruskal_wallis", {"a": five * 4, "b": five * 3}, declared_independent=True)
        self.assertEqual(status, 200, answer)
        self.assertEqual((answer["result"]["statistic"], answer["result"]["p_value"]), (0.0, 1.0))

    def test_ordinary_data_get_scipys_statistic_up_to_its_last_places_in_any_order(self):
        groups = [[1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 3.0, 4.0, 5.0, 9.0], [5.0, 6.0, 7.0, 8.0, 12.0]]
        want = stats.kruskal(*groups)
        seen = set()
        for order in itertools.permutations(range(3)):
            status, answer = self.engine("kruskal_wallis", {f"g{i}": groups[i] for i in order}, declared_independent=True)
            self.assertEqual(status, 200, answer)
            self.assertAlmostEqual(answer["result"]["statistic"], float(want.statistic), delta=1e-12 * float(want.statistic))
            self.assertAlmostEqual(answer["result"]["p_value"], float(want.pvalue), delta=1e-9)
            seen.add((answer["result"]["statistic"], answer["result"]["p_value"]))
        self.assertEqual(len(seen), 1)                          # no bit depends on the order of the groups
        rows = [[1.0, 3.0, 2.0], [2.0, 4.0, 6.0], [1.5, 2.5, 3.5], [4.0, 5.0, 4.5], [3.0, 7.0, 5.0], [2.0, 2.5, 6.0]]
        conditions = [list(column) for column in zip(*rows)]
        want = stats.friedmanchisquare(*conditions)
        status, answer = self.engine("friedman", {f"c{j}": column for j, column in enumerate(conditions)}, matched=True)
        self.assertAlmostEqual(answer["result"]["statistic"], float(want.statistic), delta=1e-12 * float(want.statistic))
        self.assertAlmostEqual(answer["result"]["p_value"], float(want.pvalue), delta=1e-12)


@override_settings(**SETTINGS)
class AResultIsANumberAndAProbabilityTest(Posts, TestCase):
    PAIRS = {"x": [1.0, 2.0, 3.0, 4.0, 6.0], "y": [2.0, 1.0, 4.0, 3.0, 7.0]}

    def pearson_with(self, coefficient, p):
        with mock.patch.object(cascade_engine.stats, "pearsonr", return_value=(coefficient, p)):
            return self.engine("pearson", self.PAIRS, declared_independent=True)

    def test_a_p_value_that_rounding_put_above_one_is_one(self):
        status, answer = self.pearson_with(0.0, 1.0000000000000002)
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer["result"]["p_value"], 1.0)
        self.assertIsInstance(answer["result"]["p_value"], float)

    def test_any_other_p_value_outside_zero_to_one_is_no_result(self):
        for p in (1.5, 1.0 + 1e-9, -1e-20, -0.5):
            with self.subTest(p=p):
                status, answer = self.pearson_with(0.3, p)
                self.assertEqual(status, 422, answer)
                self.assertEqual(answer["error"], "Pearson correlation did not return a p-value between 0 and 1")

    def test_a_p_value_of_zero_or_one_is_a_result(self):
        for p in (0.0, 1.0, 5e-324):
            with self.subTest(p=p):
                status, answer = self.pearson_with(0.3, p)
                self.assertEqual(status, 200, answer)
                self.assertEqual(answer["result"]["p_value"], p)

    def test_a_statistic_that_is_no_number_is_no_result(self):
        with mock.patch.object(cascade_engine.stats, "ttest_ind", return_value=(float("nan"), 0.5)):
            status, answer = self.engine("welch_t", {"a": [1.0, 2.0, 3.0, 4.0], "b": [2.0, 4.0, 5.0, 9.0]}, declared_independent=True)
        self.assertEqual(status, 422, answer)
        self.assertEqual(answer["error"], "Welch's t-test did not return a statistic")

    def test_an_infinite_odds_ratio_is_still_a_result(self):
        status, answer = self.post(ENGINE, {"test": "fisher_exact", "data": {"observed": [[3, 0], [1, 4]]}, "declared_independent": True})
        self.assertEqual(status, 200, answer)
        self.assertIsNone(answer["result"]["statistic"])
        self.assertTrue(answer["result"]["statistic_note"])

    def test_the_engine_returns_no_p_value_above_one_for_a_correlation_of_zero(self):
        """SciPy returns 1.0000000000000002 for these pairs on some of its versions and processors."""
        for x, y in (FIVE_PAIRS, OTHER_PAIRS):
            with self.subTest(x=x):
                status, answer = self.engine("pearson", {"x": x, "y": y}, declared_independent=True)
                self.assertEqual(status, 200, answer)
                self.assertEqual(answer["result"]["p_value"], 1.0)
                self.assertLess(abs(answer["result"]["statistic"]), 1e-15)


@override_settings(**SETTINGS)
class OneComparisonSaysWhetherValuesDifferTest(Posts, TestCase):
    def test_the_router_and_the_test_function_count_one_way(self):
        """Typed pairs of 13 digits, the second about one part in 10^12 above the first."""
        disagree = two_values = 0
        for digit in range(2, 10):
            for low in range(60):
                for extra in range(-3, 4):
                    a = Decimal(digit) + Decimal(low) * Decimal("1e-12")
                    pair = [float(a), float(a + Decimal(digit + extra) * Decimal("1e-12"))]
                    flat, distinct = router._flat(pair), router._distinct(pair)
                    disagree += flat != (distinct <= 1)
                    two_values += distinct == 2
                    self.assertEqual(router._distinct([-v for v in pair]), distinct)
                    self.assertEqual(len(set(router._as_one_value(pair, max(pair)).tolist())), distinct)
        self.assertEqual(disagree, 0)
        self.assertGreater(two_values, 100)

    def test_a_chain_at_the_tolerance_is_walked_by_differences(self):
        """Three values, each within the tolerance of the next, the last beyond the tolerance of the first by its
        difference and not by a rounded sum. No value stands apart from its neighbour, so nothing is cut and the
        chain is walked: the walk and the question whether a piece is wider than the tolerance compare differences."""
        a, m, b = 2.000000000003, 2.000000000004, 2.000000000005
        tolerance = router.RELATIVE_TOLERANCE * b
        self.assertTrue(m - a <= tolerance and b - m <= tolerance)           # one piece
        self.assertTrue(b - a > tolerance)                                    # two values, by the difference
        self.assertFalse(b > a + tolerance)                                   # one value, by a rounded sum
        for chain in ([a, m, b], [b, a, m, a, b, m], [-a, -m, -b]):
            with self.subTest(chain=chain):
                self.assertIs(router._flat(chain), False)
                self.assertEqual((router._distinct(chain), router._distinct(chain, stop_at=2), router._distinct(chain, stop_at=1)), (2, 2, 1))
                self.assertEqual(len(set(router._as_one_value(chain, max(abs(v) for v in chain)).tolist())), 2)
        self.assertEqual(router._next_beyond(np.array([a, m, b]), 0, 2, tolerance), 2)
        self.assertEqual(router._next_beyond(np.array([a, m, m]), 0, 2, tolerance), 3)     # none beyond: one past the stop

    def test_the_request_gets_the_answer_of_its_ranks_from_the_engine(self):
        for test in ("spearman", "kendall"):
            for data, ranks in (({"x": AT_THE_TOLERANCE, "y": ONE_TO_SIX}, {"x": ITS_RANKS, "y": ONE_TO_SIX}),
                                ({"x": ONE_TO_SIX, "y": AT_THE_TOLERANCE}, {"x": ONE_TO_SIX, "y": ITS_RANKS})):
                with self.subTest(test=test):
                    status, answer = self.engine(test, data, declared_independent=True)
                    self.assertEqual(status, 200, answer)
                    status, of_the_ranks = self.engine(test, ranks, declared_independent=True)
                    self.assertEqual((answer["result"]["statistic"], answer["result"]["p_value"]),
                                     (of_the_ranks["result"]["statistic"], of_the_ranks["result"]["p_value"]))
                    self.assertEqual(answer["result"]["p_value"], 1.0)
                    # and the check says of the same request what the engine does
                    status, check = self.post(CHECK, {"data": data, "test_type": test, "declared_independent": True})
                    self.assertIs(check["can_proceed"], True)

    def test_the_two_functions_answer_as_the_router_decides(self):
        for function in (router.spearman_test, router.kendall_test):
            self.assertEqual(function(AT_THE_TOLERANCE, ONE_TO_SIX)[:2], function(ITS_RANKS, ONE_TO_SIX)[:2])
        with self.assertRaises(GuardianInputError):
            router.spearman_test(NINE_TIMES_ONE_VALUE[:6], ONE_TO_SIX)


class OrdinaryLeastSquaresStopsWhereItReturnsNoTestTest(TestCase):
    """The decision of the check. The regression route follows it when the routes of the registry are brought behind Guardian."""

    X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    Y = [1.0, 3.0, 2.0, 5.0, 4.0, 6.0, 8.0, 7.0]

    def decision(self, columns):
        try:
            return GuardianCore().check(columns, "linear_regression", declared_independent=True)
        except Exception as raised:                             # noqa: BLE001
            self.fail(f"the check made no decision for {columns}: it raised {raised!r}")

    def test_five_stops_and_the_request_that_runs(self):
        stops = {"the outcome takes a single value": [[5.0] * 8, self.X],
                 "predictor 1 takes a single value": [self.Y, [2.0] * 8],
                 "the predictors are linearly dependent": [self.Y, self.X, [2 * v + 3 for v in self.X]],
                 "exact linear function": [[2 * v + 1 for v in self.X], self.X],
                 "at least 4 complete rows": [[1.0, 3.0, 2.0], [1.0, 2.0, 3.0], [2.0, 1.0, 5.0]]}
        for said, columns in stops.items():
            with self.subTest(stop=said):
                report = self.decision(columns)
                self.assertIs(report.can_proceed, False)
                self.assertIn(said, report.notes[0])
        self.assertIs(self.decision([self.Y, self.X]).can_proceed, True)

    def test_a_line_up_to_the_rounding_of_the_data(self):
        x = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
        self.assertIs(self.decision([[3 * v for v in x], x]).can_proceed, False)


@override_settings(**SETTINGS)
class TheDocumentsSayWhatTheCodeDoesTest(Posts, TestCase):
    """The sentences of KNOWN_ISSUES.md and of the release notes on this rule, each beside the number it names. What
    version 1.2.0 answered was read on the code of that version; here it is the test of SciPy that gives the
    same numbers, on the values as they were computed."""

    def setUp(self):
        self.issues = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())

    @staticmethod
    def values(*column):
        return len(set(router.as_ranked(list(column))[0].tolist()))

    def test_the_sentence_of_the_stop(self):
        for text in (self.issues, self.notes):
            self.assertIn(f'"{router.READ_AS_ONE_VALUE}"', text)
        self.assertEqual((repr(min(ONE_AS_RANKED)), repr(max(ONE_AS_RANKED)), self.values(*ONE_AS_RANKED)),
                         ("1.000000000001", "1.000000000004", 1))
        self.assertIs(router._flat(ONE_AS_RANKED), False)
        self.assertIn("Nine values between 1.000000000001 and 1.000000000004 are written alike with 12 significant digits.", self.issues)
        # version 1.2.0 ranked them as they were computed
        before = stats.spearmanr(ONE_AS_RANKED, OTHER)
        self.assertEqual((f"{before.statistic:.3f}", f"{before.pvalue:.3f}"), ("0.575", "0.105"))
        self.assertIn("Spearman's rho of them with nine other values was 0.575 with p = 0.105.", self.issues)
        self.assertIn("| rho = 0.575, p = 0.105 | status 422 and the sentence above (the engine: no result) |", self.notes)
        status, answer = self.engine("spearman", {"x": ONE_AS_RANKED, "y": OTHER}, declared_independent=True)
        self.assertEqual((status, answer["result"], answer["guardian_report"]["can_proceed"]), (200, None, False))

    def test_whole_numbers_are_not_touched(self):
        self.assertEqual((exact_p_of_the_signed_rank_test(STEPS), exact_p_of_the_sign_test(STEPS)), (0.1484375, 0.2890625))
        self.assertIn("Eight pairs of times in milliseconds that differ by 1, -2, 3, 4, -5, 6, 7 and 8 get p = 0.1484375 from the "
                      "signed-rank test and p = 0.2890625 from the sign test, as the same pairs do without their common part and at "
                      "2^52, and as they did in version 1.2.0.", self.issues)
        self.assertIn("| p = 0.1484375 and p = 0.2890625 | the same, also at 2^52 and without their common part |", self.notes)

    def test_the_limits_of_the_rule(self):
        # times in seconds with three decimals have 13 digits
        self.assertEqual((self.values(1733312345.678, 1733312345.679, 1733312345.680),
                          self.values(1733312345678.0, 1733312345679.0, 1733312345680.0)), (1, 3))
        self.assertEqual(self.values(1733312345.674, 1733312345.675, 1733312345.676), 2)        # "can be", not "are"
        self.assertIn("three of them that lie one millisecond apart can be one value (1733312345.678, .679 and .680 are).", self.issues)
        # the boundaries of the rule
        below, above = float(np.nextafter(1.000000000005, 0.0)), float(np.nextafter(1.000000000005, 2.0))
        self.assertEqual((self.values(below, above), router._flat([below, above])), (2, True))
        self.assertIn("Two neighbours in double precision on either side of 1.000000000005 are written as 1 and as 1.00000000001: they "
                      "stay two values.", self.issues)
        # differences of typed values
        self.assertEqual((self.values(1013.2 - 1012.4, 0.8), self.values(1000000.4 - 1000000.1, 0.3)), (1, 2))
        self.assertIn("1013.2 - 1012.4 is 0.8, and 1000000.4 - 1000000.1 is not 0.3.", self.issues)
        self.assertEqual(self.values(0.1 + 0.2 - 0.3, 0.0), 2)
        self.assertIn("A value that should be zero and is not, like 0.1 + 0.2 - 0.3, stays apart from 0.", self.issues)
        # stopped by the count alone: a rank test would see two values
        times = [1733312345678.0, 1733312345679.0]
        self.assertEqual((router._flat(times), self.values(*times)), (True, 2))
        status, answer = self.post(MANN_WHITNEY, {"group1": times * 3, "group2": times * 3, "declared_independent": True})
        self.assertEqual((status, answer["error"]), (400, "every group is constant; there is no within-group variation to test"))
        self.assertIn('(1733312345678 beside 1733312345679)', self.issues)
        self.assertIn('in words that are true of the count and not of the eye ("every group is constant").', self.issues)
        # the paired tests read differences where the Mann-Whitney test stops
        second = [1.0 + k * 1e-12 for k in (4, 1, 4, 1, 3, 4, 1, 1, 4)]
        self.assertEqual(self.post(WILCOXON, {"x": ONE_AS_RANKED, "y": second})[0], 200)
        self.assertEqual(self.post(MANN_WHITNEY, {"group1": ONE_AS_RANKED, "group2": second, "declared_independent": True})[0], 422)
        self.assertIn("So two columns whose values agree in 12 digits can have differences that these tests read, where the "
                      "Mann-Whitney test stops on the same columns.", self.issues)

    def test_a_p_value_of_exactly_zero(self):
        near, far = [0.001 * k for k in range(30)], [1000000.0 + 0.001 * k for k in range(30)]
        said = {}
        for test in ("welch_t", "one_way_anova"):
            status, answer = self.engine(test, {"a": near, "b": far}, declared_independent=True, outcome_type="continuous")
            self.assertEqual(status, 200, answer)
            said[test] = (f"{answer['result']['statistic']:.1e}", answer["result"]["p_value"])
        self.assertEqual(said, {"welch_t": ("-4.4e+08", 0.0), "one_way_anova": ("1.9e+17", 0.0)})
        self.assertIn("Two groups of 30 values, a thousandth apart within each group and a million apart between the groups, get "
                      "t = -4.4e8 with p = 0 from Welch's t-test, and F = 1.9e17 with p = 0 from the one-way ANOVA.", self.issues)
        self.assertEqual(float(np.nextafter(0.0, 1.0)), 5e-324)

    def test_rank_sums_that_do_not_differ(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with np.errstate(all="ignore"):
                h, friedman = stats.kruskal(SAME, SAME, SAME), stats.friedmanchisquare(*ITS_CONDITIONS)
        self.assertEqual((f"{float(h.statistic):.1e}", f"{float(friedman.statistic):.1e}"), ("-8.1e-14", "-5.7e-14"))
        self.assertIn("H = -8.1e-14 for three groups that each hold 32 times the value 1 and 19 times the value 2, and -5.7e-14 for 21 "
                      "subjects that hold every rank of 7 conditions three times.", self.issues)
        self.assertIn("(-8.1e-14 for three groups that each hold 32 times the value 1 and 19 times the value 2)", self.notes)
        self.assertEqual((SAME.count(1.0), SAME.count(2.0), len(EVERY_RANK_THREE_TIMES), len(ITS_CONDITIONS)), (32, 19, 21, 7))
        self.assertEqual(self.post(FRIEDMAN, {"measurements": EVERY_RANK_THREE_TIMES})[1]["results"]["test_statistic"], "2E-47")
        self.assertIn("(the Friedman route writes 2E-47)", self.issues)
        # the same three groups as a one-way ANOVA: their means do not differ at all, SciPy's F is what rounding leaves
        # of an F of zero (its last digits and its sign are a matter of the machine), and the engine computes its own
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with np.errstate(all="ignore"):
                self.assertLess(abs(float(stats.f_oneway(SAME, SAME, SAME).statistic)), 1e-20)
        status, answer = self.engine("one_way_anova", {"a": SAME, "b": SAME, "c": SAME}, declared_independent=True, outcome_type="continuous")
        self.assertEqual((status, answer["result"]["statistic"], answer["result"]["p_value"]), (200, 0.0, 1.0))
        self.assertIn("not because the test is replaced: the means of these groups do not differ at all, and SciPy's one-way ANOVA "
                      "returned F = -1.9e-32 for them, the rounding of an F of zero, with no p-value.", self.issues)
        self.assertIn("The engine computes the one-way ANOVA itself as well, and answers the three groups above with F = 0 and p = 1.",
                      self.issues)
        # two groups of 20 and 15 values whose mean ranks are both 18
        second = [18.0] + [float(v) for k in range(1, 8) for v in (2 * k, 36 - 2 * k)]
        first = [float(v) for v in range(1, 36) if float(v) not in second]
        ranks = stats.rankdata(first + second)
        self.assertEqual((len(first), len(second), float(np.mean(ranks[:20])), float(np.mean(ranks[20:]))), (20, 15, 18.0, 18.0))
        scipys = stats.kruskal(first, second)
        self.assertEqual((f"{float(scipys.statistic):.1e}", f"{float(scipys.pvalue):.8f}"), ("1.4e-14", "0.99999990"))
        status, answer = self.engine("kruskal_wallis", {"a": first, "b": second}, declared_independent=True)
        self.assertEqual((status, answer["result"]["statistic"], answer["result"]["p_value"]), (200, 0.0, 1.0))
        self.assertIn("For two groups of 20 and 15 values whose mean ranks are both 18, SciPy's statistic is 1.4e-14 with "
                      "p = 0.99999990; the engine answers 0 and 1.", self.issues)

    def test_the_correlation_route_and_the_variable_at_the_tolerance(self):
        self.assertIn("### A variable that takes a single value is answered with status 422 on the correlation route", self.issues)
        for method in ("pearson", "spearman", "kendall"):
            self.assertEqual(self.post(CORRELATION, {"x": NINE_TIMES_ONE_VALUE, "y": OTHER, "method": method})[0], 422)
            self.assertEqual(self.post(CORRELATION, {"x": NINE_TIMES_ONE_VALUE, "y": [7.0] * 9, "method": method})[0], 400)
        answers = {}
        for method in ("spearman", "kendall"):
            status, answer = self.engine(method, {"x": AT_THE_TOLERANCE, "y": ONE_TO_SIX}, declared_independent=True)
            self.assertEqual(status, 200, answer)
            answers[method] = (f"{answer['result']['statistic']:.3f}", answer["result"]["p_value"])
        self.assertEqual(answers, {"spearman": ("0.098", 1.0), "kendall": ("0.086", 1.0)})
        self.assertIn("The request is answered with rho = 0.098 and p = 1 (tau = 0.086 and p = 1), the answer of the same data written as "
                      "their ranks, by the engine, by the correlation route and by the check alike.", self.issues)
        self.assertIn("the request gets the answer of its ranks: rho = 0.098, p = 1.", self.notes)
        # version 1.2.0 took the p-value from the t distribution
        before = stats.spearmanr(AT_THE_TOLERANCE, ONE_TO_SIX)
        self.assertEqual((f"{before.statistic:.3f}", f"{before.pvalue:.3f}"), ("0.098", "0.854"))
        self.assertIn("it answers the request below with rho = 0.098 and p = 0.854, from the t distribution.", self.issues)

    def test_a_regression_that_has_no_test(self):
        x = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
        sentences = {
            "a predictor": ([1.0, 2.0, 4.0, 3.0, 6.0, 5.0], [5.0] * 6, "predictor 1 takes a single value in the rows analysed, so its "
                            "coefficient cannot be told from the intercept."),
            "the outcome": ([5.0] * 6, x, "the outcome takes a single value in the rows analysed, so there is nothing for a predictor to "
                            "explain: R-squared and the F statistic are not defined."),
            "a line": ([3 * v for v in x], x, "the outcome is an exact linear function of the predictors in the rows analysed, up to the "
                       "rounding of the data: no residual variation is left, so the standard errors and the t and F statistics are not "
                       "defined."),
        }
        for what, (y, predictor, sentence) in sentences.items():
            with self.subTest(what=what):
                status, answer = self.engine("linear_regression", {"y": y, "x": predictor}, declared_independent=True)
                self.assertEqual(status, 200, answer)
                self.assertIsNone(answer["result"])
                self.assertEqual(answer["guardian_report"]["notes"], ["Ordinary least squares does not run: " + sentence])
                self.assertIn(f'| "{sentence}" |', self.notes)
