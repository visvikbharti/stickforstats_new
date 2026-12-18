"""Fisher's route puts its request to Guardian before it computes, and its p-value is counted.

WHAT WAS WRONG. POST /api/v1/categorical/fishers/ handed its table to numpy as it came, and computed
Fisher's exact test with a tolerance that was added to the probability of the observed table: every
table with a probability below 1e-10 was counted as "as unlikely as the observed one". So a p-value
below about 1e-9 came out near 1e-10, whatever it was: the table 30, 2 / 3, 40 was answered with
p = 1.1e-10, where the p-value is 3.0e-15. A table with a zero in its first or in its last cell
ended the request with status 500. A value of "alternative" that the route does not know, a null
among them, was computed as "less". True in the place of a count was tested as the count 1. The
level of the request was not read, and the interpretation called a p-value significant at 0.05
whatever "alpha" said. In a thread other than the one that loaded the module, the p-value had 28
digits under an answer that says 50. The time grew with the square of the number of observations.
What a request declared of its design was not read.

THE RULE. The route asks Guardian first, as the check would be asked for Fisher's exact test of the
table. Guardian reads the table: counts. The answer holds the decision, and the test is computed on
the table as Guardian read it. A request that the decision stops gets the sentence of the decision
and no result. The p-value is counted: every table with the margins of the observed one is weighted
by the number of ways in which it arises, a whole number, and the weights are compared and added
without rounding. A table that would take too long to count is answered with a sentence that says
how large it is.
"""

import itertools
import json
import math
import threading
from decimal import Decimal, localcontext
from fractions import Fraction
from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase, override_settings
from scipy import stats

from api.v1 import categorical_views
from core import hp_categorical_comprehensive as calculator_module
from core.guardian.guardian_core import GuardianCore, GuardianInputError
from core.hp_categorical_comprehensive import FISHER_METHOD, HighPrecisionCategorical, TooLargeToCount
from tests import test_every_route_is_sorted as sorted_routes

URL, CHECK = "/api/v1/categorical/fishers/", "/api/guardian/check/"
SPARSE, LARGE, THREE_ROWS = [[3, 1], [1, 3]], [[30, 20], [18, 32]], [[3, 1], [1, 3], [2, 2]]
ALTERNATIVES = ("two-sided", "greater", "less")
NOT_A_RECTANGLE = "the table cannot be read as a rectangle of numbers"
NOT_COUNTS = "a contingency table holds counts; these values are not whole numbers (percentages and means cannot be tested this way)"
NOT_A_TABLE = "a contingency table must be 2-D, at least 2 x 2, finite and non-negative"
NEEDS_A_TABLE = "A chi-square or Fisher's exact test needs a table of counts, or two columns of category labels of equal length."
ONE_OF_THREE = '"alternative" must be "two-sided", "greater" or "less".'
NOT_A_LEVEL = "alpha must be a number strictly between 0 and 1"
NOT_ASSESSED = ("Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared "
                "independent.")
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "fishers-route"}})


def counted_as_a_fraction(table, alternative="two-sided"):
    """The p-value by its definition, as a fraction: the probability of each table with the margins
    of this one is C(r1, x) C(r2, c1 - x) / C(n, c1), and the p-value is the sum of those of the
    tables in the tail, or of those that are no more probable than the observed one."""
    (a, b), (c, d) = table
    first_row, second_row, first_column = a + b, c + d, a + c
    every = math.comb(first_row + second_row, first_column)
    probability = {x: Fraction(math.comb(first_row, x) * math.comb(second_row, first_column - x), every)
                   for x in range(max(0, first_column - second_row), min(first_row, first_column) + 1)}
    assert sum(probability.values()) == 1
    in_the_tail = {"two-sided": lambda x: probability[x] <= probability[a], "greater": lambda x: x >= a, "less": lambda x: x <= a}[alternative]
    return sum(p for x, p in probability.items() if in_the_tail(x))


def probabilities_of(table):
    """The probability of each table with the margins of this one, by the value of its first cell, and that value in this table."""
    (a, b), (c, d) = table
    first_row, second_row, first_column = a + b, c + d, a + c
    every = math.comb(first_row + second_row, first_column)
    return {x: Fraction(math.comb(first_row, x) * math.comb(second_row, first_column - x), every)
            for x in range(max(0, first_column - second_row), min(first_row, first_column) + 1)}, a


def as_version_1_2_0_computed(table):
    """The two-sided p-value by the rule of version 1.2.0: a table counted as "as unlikely as the observed one" when its
    probability was at most that of the observed table plus 1e-10."""
    probability, observed = probabilities_of(table)
    return sum(p for p in probability.values() if p <= probability[observed] + Fraction(1, 10 ** 10))


def ended_with_an_error_in_version_1_2_0(table):
    """The interval of the odds ratio divided by each cell, and was computed unless the second or the third cell was zero."""
    (a, b), (c, d) = table
    return b * c != 0 and a * d == 0


def random_tables(seed=4107, wanted=4000):
    """Random 2 x 2 tables with cells of 0 to 79 and no empty margin; every second one with a strong association, so that
    small p-values are among them."""
    rng = np.random.default_rng(seed)
    made = 0
    while made < wanted:
        if made % 2:
            a, d = (int(v) for v in rng.integers(20, 80, 2))
            b, c = (int(v) for v in rng.integers(0, 12, 2))
        else:
            a, b, c, d = (int(v) for v in rng.integers(0, 80, 4))
        if 0 in (a + b, c + d, a + c, b + d):
            continue
        made += 1
        yield [[a, b], [c, d]]


_comb = math.comb


def only_small_numbers(n, k):
    """math.comb for a count that should not need a large number: it fails where one is asked for, and does not wait for it."""
    assert min(k, n - k) <= 1000, f"the count asks for the number of ways to choose {k:,} of {n:,}"
    return _comb(n, k)


def to_fifty_digits(fraction):
    with localcontext() as context:
        context.prec = 50
        return Decimal(fraction.numerator) / Decimal(fraction.denominator)


def tables_of_small_counts(largest):
    """Every 2 x 2 table with cells from 0 to `largest` in which no row and no column is empty."""
    for a, b, c, d in itertools.product(range(largest + 1), repeat=4):
        if 0 not in (a + b, c + d, a + c, b + d):
            yield [[a, b], [c, d]]


class Posts:
    def post(self, body, url=URL):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def ran(self, body):
        status, answer = self.post(body)
        self.assertEqual(status, 200, answer)
        for key in ("success", "results", "high_precision_result", "guardian", "procedure", "test_name", "method", "precision", "metadata"):
            self.assertIn(key, answer)
        self.assertIs(answer["success"], True)
        self.assertEqual(answer["results"], answer["high_precision_result"])
        self.assertEqual((answer["procedure"], answer["test_name"], answer["method"]), ("fisher_exact", "Fisher's exact test", "fishers_exact"))
        for key in ("design", "notes", "can_proceed", "status", "procedure"):       # the decision, as the check answers it
            self.assertIn(key, answer["guardian"])
        return answer

    def is_the_p_value_of(self, answer, table, alternative="two-sided"):
        """To the 50 digits of the answer, and SciPy's value beside it."""
        self.assertEqual(Decimal(answer["results"]["p_value"]), to_fifty_digits(counted_as_a_fraction(table, alternative)), table)
        reference = stats.fisher_exact(table, alternative=alternative).pvalue
        self.assertLess(abs(float(answer["results"]["p_value"]) - reference), 1e-9 * reference, table)


@override_settings(**SETTINGS)
class GuardianIsAskedFirstTest(Posts, TestCase):
    def test_a_table_of_counts_gets_its_result_and_the_decision_with_it(self):
        answer = self.ran({"table": SPARSE})
        self.is_the_p_value_of(answer, SPARSE)
        self.assertEqual(answer["results"]["p_value"], str(to_fifty_digits(Fraction(17, 35))))
        self.assertEqual(Decimal(answer["results"]["odds_ratio"]), 9)
        self.assertEqual(answer["results"]["test_statistic"], answer["results"]["odds_ratio"])
        self.assertEqual(answer["results"]["observed_frequencies"], SPARSE)
        self.assertEqual((answer["results"].get("method"), answer["results"].get("alternative")), (FISHER_METHOD, "two-sided"))
        status, check = self.post({"data": {"observed": SPARSE}, "test_type": "fisher_exact"}, CHECK)
        self.assertEqual(status, 200)
        self.assertEqual(answer["guardian"], check)
        self.assertEqual((check["can_proceed"], check["status"], check["selected"], check["notes"]), (True, "unverified", "fisher_exact", [NOT_ASSESSED]))

    def test_the_table_is_read_under_each_of_its_names(self):
        for name in ("table", "contingency_table", "data"):
            self.is_the_p_value_of(self.ran({name: LARGE}), LARGE)
        # counts written with a decimal point are counts
        self.is_the_p_value_of(self.ran({"table": [[3.0, 1.0], [1.0, 3.0]]}), SPARSE)

    def test_a_p_value_far_below_one_in_ten_thousand_million_is_that_p_value(self):
        """Each of these was answered with a p-value near 1e-10."""
        for table, below in (([[30, 2], [3, 40]], 1e-14), ([[50, 0], [0, 50]], 1e-28), ([[100, 3], [2, 100]], 1e-51),
                             ([[200, 5], [4, 200]], 1e-104), ([[1000, 2000], [1500, 1800]], 1e-22)):
            answer = self.ran({"table": table})
            self.is_the_p_value_of(answer, table)
            self.assertLess(float(answer["results"]["p_value"]), below, table)

    def test_a_table_with_a_cell_of_zero_is_tested(self):
        """A zero in the first or in the last cell ended the request with status 500."""
        for table in ([[0, 5], [5, 5]], [[5, 5], [5, 0]], [[0, 5], [5, 0]]):
            answer = self.ran({"table": table})
            self.is_the_p_value_of(answer, table)
            self.assertEqual(Decimal(answer["results"]["odds_ratio"]), 0, table)
            self.assertNotIn("odds_ratio_ci", answer["results"], table)       # the Wald interval is not defined
            self.assertNotIn("odds_ratio_ci_level", answer["results"], table)
        for table in ([[5, 0], [5, 5]], [[5, 5], [0, 5]], [[5, 0], [0, 5]]):
            answer = self.ran({"table": table})
            self.is_the_p_value_of(answer, table)
            self.assertEqual(answer["results"]["odds_ratio"], "Infinity", table)
            self.assertNotIn("odds_ratio_ci", answer["results"], table)
            # the table 5, 0 / 5, 5 has an infinite sample odds ratio and no perfect association
            self.assertIn("(OR = infinite: a cell of the table is zero, p = ", answer["results"]["interpretation"], table)
            self.assertNotIn("perfect", answer["results"]["interpretation"], table)

    def test_the_alternative_is_one_of_three_words(self):
        """Any other value, a null among them, was computed as "less"."""
        p_values = {}
        for alternative in ALTERNATIVES:
            answer = self.ran({"table": SPARSE, "alternative": alternative})
            self.is_the_p_value_of(answer, SPARSE, alternative)
            self.assertEqual(answer["results"]["alternative"], alternative)
            p_values[alternative] = answer["results"]["p_value"]
        self.assertEqual(len(set(p_values.values())), 3)
        for spelled in ("two_sided", "two.sided", "Two-Sided", "TWO-SIDED"):
            self.assertEqual(self.ran({"table": SPARSE, "alternative": spelled})["results"]["p_value"], p_values["two-sided"], spelled)
        for unknown in ("larger", "smaller", "sometimes", "", None, True, 0, ["less"]):
            status, answer = self.post({"table": SPARSE, "alternative": unknown})
            self.assertEqual((status, answer.get("error")), (400, ONE_OF_THREE), unknown)
            self.assertNotIn("results", answer)

    def test_what_is_no_count_is_refused_in_the_sentence_of_the_gate(self):
        """True was tested as the count 1; a text, a missing value and a number with decimals ended the request with status 500."""
        for first, sentence in ((True, NOT_A_RECTANGLE), ("3", NOT_A_RECTANGLE), ("many", NOT_A_RECTANGLE), (None, NOT_A_TABLE),
                                (-3, NOT_A_TABLE), (3.5, NOT_COUNTS)):
            for table in ([[first, 1], [1, 3]], [[3, 1], [1, first]]):
                status, answer = self.post({"table": table})
                self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), table)
                self.assertNotIn("results", answer)

    def test_what_is_no_table_is_refused(self):
        for table, sentence in (([[3, 1]], NOT_A_TABLE), ([[3], [1]], NOT_A_TABLE), ([[3, 1], [1]], NEEDS_A_TABLE), ([3, 1, 1, 3], NEEDS_A_TABLE),
                                ("3,1;1,3", NEEDS_A_TABLE), (None, NEEDS_A_TABLE), ({"a": [3, 1], "b": [1, 3]}, NEEDS_A_TABLE),
                                # two columns of labels are no table of counts to this route
                                ([["a", "b", "a", "b"], ["x", "y", "x", "x"]], NOT_A_RECTANGLE)):
            status, answer = self.post({"table": table})
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), table)

    def test_a_table_that_is_not_2_x_2_is_not_run(self):
        status, answer = self.post({"table": THREE_ROWS})
        sentence = ("Fisher's exact test does not run: Fisher's exact test is implemented for 2 x 2 tables; this one is 3 x 2. Collapse sparse "
                    "categories, or use an exact or Monte Carlo test.")
        self.assertEqual((status, answer.get("success"), answer.get("error"), answer.get("results", "absent")), (422, False, sentence, None))
        self.assertEqual((answer.get("procedure"), answer.get("test_name"), answer.get("method")), ("fisher_exact", "Fisher's exact test", "fishers_exact"))
        _, check = self.post({"data": {"observed": THREE_ROWS}, "test_type": "fisher_exact"}, CHECK)
        self.assertEqual(answer["guardian"], check)
        self.assertEqual((check["can_proceed"], check["status"]), (False, "blocked"))

    def test_a_row_or_a_column_without_observations_is_not_run(self):
        """A row of zeros ended the request with status 500."""
        for table, where in (([[0, 0], [1, 3]], "row 1"), ([[1, 3], [0, 0]], "row 2"), ([[0, 3], [0, 3]], "column 1"), ([[3, 0], [3, 0]], "column 2")):
            status, answer = self.post({"table": table})
            sentence = (f"Fisher's exact test does not run: {where} of the table holds no observations, so the expected counts are not defined. "
                        "Remove the empty category.")
            self.assertEqual((status, answer.get("error"), answer.get("results", "absent")), (422, sentence, None), table)
            self.assertEqual(answer["guardian"]["notes"], [sentence])

    def test_what_the_request_declares_of_its_design_is_read(self):
        independent = self.ran({"table": SPARSE, "declared_independent": True})
        self.is_the_p_value_of(independent, SPARSE)
        self.assertEqual((independent["guardian"]["status"], independent["guardian"]["notes"]), ("clear", []))
        for body, sentence in (({"declared_independent": "yes"}, '"declared_independent" must be true or false.'),
                               ({"matched": "no"}, '"matched" must be true or false.'),
                               ({"matched": True}, "a matched design needs two or more groups of equal length"),
                               ({"unit_ids": [["a", "b"], ["c", "d"]]}, "unit_ids must give exactly one identifier per observation in every group")):
            status, answer = self.post(dict(body, table=SPARSE))
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), body)

    def test_the_level_of_the_request_is_the_level_of_the_interpretation(self):
        """The level was not read: a p-value of 0.027 was called significant for a request at the level 0.01."""
        at_the_default = self.ran({"table": LARGE})
        self.assertEqual(at_the_default["results"]["alpha"], 0.05)
        self.assertEqual(at_the_default["results"]["interpretation"], "Fisher's exact test is statistically significant (OR = 2.67, p = 0.0272)")
        at_one_in_a_hundred = self.ran({"table": LARGE, "alpha": 0.01})
        self.assertEqual(at_one_in_a_hundred["results"]["alpha"], 0.01)
        self.assertEqual(at_one_in_a_hundred["results"]["interpretation"], "Fisher's exact test is not statistically significant (OR = 2.67, p = 0.0272)")
        self.assertEqual(at_one_in_a_hundred["results"]["p_value"], at_the_default["results"]["p_value"])

    def test_a_level_that_is_no_level_is_refused_as_the_check_refuses_it(self):
        for alpha in (None, "abc", "0.05", True, 5, 0, 1, -0.05, [0.05]):
            status, answer = self.post({"table": SPARSE, "alpha": alpha})
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, NOT_A_LEVEL, "GuardianInputError"), alpha)
            check_status, check = self.post({"data": {"observed": SPARSE}, "test_type": "fisher_exact", "alpha": alpha}, CHECK)
            self.assertEqual((check_status, check.get("error")), (400, NOT_A_LEVEL), alpha)

    def test_the_interval_of_the_odds_ratio_names_its_level(self):
        for body in ({"table": SPARSE}, {"table": SPARSE, "alpha": 0.01}):
            results = self.ran(body)["results"]
            self.assertEqual(results["odds_ratio_ci_level"], 0.95)
            half_width = stats.norm.ppf(0.975) * math.sqrt(1 / 3 + 1 / 1 + 1 / 1 + 1 / 3)
            for limit, expected in zip(results["odds_ratio_ci"], (math.exp(math.log(9) - half_width), math.exp(math.log(9) + half_width))):
                self.assertLess(abs(float(limit) - expected), 1e-9 * expected)

    def test_a_small_p_value_is_written_as_the_site_writes_it(self):
        """With four decimals it read "p = 0.0000"."""
        interpretation = self.ran({"table": [[30, 2], [3, 40]]})["results"]["interpretation"]
        self.assertEqual(interpretation, "Fisher's exact test is statistically significant (OR = 200.00, p = 3.02e-15)")

    def test_a_table_too_large_for_the_count_is_answered_with_a_sentence(self):
        """50,400 observations are counted; 51,030 are not, and the answer says how large the count would be and names the limit."""
        counted = [[8000, 16000], [12000, 14400]]
        answer = self.ran({"table": counted})
        reference = stats.fisher_exact(counted).pvalue
        self.assertLess(abs(float(answer["results"]["p_value"]) - reference), 1e-9 * reference)
        status, answer = self.post({"table": [[8100, 16200], [12150, 14580]]})
        self.assertEqual((status, answer.get("success"), answer.get("results", "absent")), (422, False, None))
        self.assertEqual(answer["error"],
                         "Fisher's exact test is computed here by counting every table that has the margins of this one, in whole numbers. "
                         "This table has 20,251 of them, and the number of ways to fill its margins has about 14,884 digits. That is more "
                         "than is counted here. The count is made while the number of tables, times the binary digits of the number of "
                         "ways, is at most 1,000,000,000; for this table it is 1,001,273,917.")
        # what the sentence gives for this table lies where the definition puts it: 20,251 tables (the first column holds
        # 20,250 observations), times the binary digits of the number of ways to choose that column from all 51,030
        binary_digits = math.comb(51030, 20250).bit_length()
        self.assertTrue(20251 * (binary_digits - 1) <= 1001273917 <= 20251 * binary_digits, binary_digits)
        self.assertGreater(20251 * (binary_digits - 1), calculator_module.FISHER_COUNTED_UP_TO)
        # Guardian's decision is in the answer, and it does not stop the test: the limit is the route's own
        self.assertEqual((answer["guardian"]["can_proceed"], answer["procedure"], answer["method"]), (True, "fisher_exact", "fishers_exact"))

    def test_a_table_of_few_cases_among_millions_is_counted(self):
        table = [[3, 1000000], [5, 2000000]]
        self.is_the_p_value_of(self.ran({"table": table}), table)
        # and the same table with its rows written as columns: the same test, and the same count
        turned = [[3, 5], [1000000, 2000000]]
        with mock.patch.object(calculator_module.math, "comb", only_small_numbers):
            self.assertEqual(self.ran({"table": turned})["results"]["p_value"], self.ran({"table": table})["results"]["p_value"])

    def test_the_p_value_has_fifty_digits_in_any_thread(self):
        """In a thread that had not loaded the module the p-value had 28 digits, under "50 decimal places"."""
        seen = []

        def ask():
            # as a server asks that hands each request to a thread of a pool: the route is called with the request, and nothing else
            from rest_framework.test import APIRequestFactory

            response = categorical_views.fishers_exact_test(APIRequestFactory().post(URL, {"table": SPARSE}, format="json"))
            seen.append((response.status_code, response.data["results"]["p_value"], response.data["precision"]))

        thread = threading.Thread(target=ask)
        thread.start()
        thread.join()
        self.assertEqual(seen, [(200, str(to_fifty_digits(Fraction(17, 35))), "50 decimal places")])
        self.assertEqual(len(Decimal(seen[0][1]).as_tuple().digits), 50)

    def test_a_request_without_a_table_is_refused_as_before(self):
        status, answer = self.post({})
        self.assertEqual((status, answer.get("error")), (400, "Missing required parameter: table"))

    def test_nothing_is_computed_before_guardian_has_answered(self):
        with mock.patch.object(HighPrecisionCategorical, "fisher_exact_test") as computed:
            with mock.patch.object(GuardianCore, "decide", side_effect=GuardianInputError("Guardian was asked")) as asked:
                status, answer = self.post({"table": SPARSE})
        self.assertEqual((status, answer.get("error"), asked.call_count, computed.call_count), (400, "Guardian was asked", 1, 0))

    def test_nothing_is_computed_for_a_request_that_is_stopped_or_refused(self):
        for body, expected in (({"table": THREE_ROWS}, 422), ({"table": [[0, 0], [1, 3]]}, 422), ({"table": SPARSE, "alternative": "sometimes"}, 400),
                               ({"table": [[True, 1], [1, 3]]}, 400), ({"table": SPARSE, "alpha": 5}, 400)):
            with mock.patch.object(HighPrecisionCategorical, "fisher_exact_test") as computed:
                status, _answer = self.post(body)
            self.assertEqual((status, computed.call_count), (expected, 0), body)

    def test_guardian_is_asked_about_the_table_as_a_table_of_counts(self):
        """Two lists sent bare are two columns of labels to the check; the route hands its table over as counts."""
        seen = []
        real = GuardianCore.decide

        def decide(core, data, test_type, *args, **declared):
            seen.append((data, test_type))
            return real(core, data, test_type, *args, **declared)

        with mock.patch.object(GuardianCore, "decide", decide):
            self.ran({"contingency_table": SPARSE})
        self.assertEqual(seen, [({"observed": SPARSE}, "fisher_exact")])

    def test_the_test_is_computed_on_the_table_that_guardian_read(self):
        seen = []
        real = HighPrecisionCategorical.fisher_exact_test

        def computed(calculator, table, **options):
            seen.append((table, [type(count) for row in table for count in row], options, calculator.alpha))
            return real(calculator, table, **options)

        with mock.patch.object(HighPrecisionCategorical, "fisher_exact_test", computed):
            self.ran({"table": [[3.0, 1.0], [1.0, 3.0]], "alternative": "greater", "alpha": 0.01})
        self.assertEqual(seen, [(SPARSE, [int] * 4, {"alternative": "greater"}, 0.01)])


class TheCountTest(SimpleTestCase):
    """Fisher's exact test of the calculator, without the route."""

    calculator = HighPrecisionCategorical()

    def test_every_table_of_small_counts_has_the_p_value_of_its_definition(self):
        tested, largest_difference = 0, 0.0
        for table in tables_of_small_counts(5):
            for alternative in ALTERNATIVES:
                p_value = self.calculator.fisher_exact_test(table, alternative=alternative).p_value
                self.assertEqual(p_value, to_fifty_digits(counted_as_a_fraction(table, alternative)), (table, alternative))
                reference = stats.fisher_exact(table, alternative=alternative).pvalue
                largest_difference = max(largest_difference, abs(float(p_value) - reference) / reference)
                tested += 1
        self.assertEqual(tested, 3 * sum(1 for _table in tables_of_small_counts(5)))
        self.assertGreater(tested, 3000)
        self.assertLess(largest_difference, 1e-12)        # SciPy, in double precision

    def test_tables_of_larger_counts(self):
        rng = np.random.default_rng(4107)
        for _ in range(200):
            table = rng.integers(0, 60, (2, 2)).tolist()
            if 0 in (sum(table[0]), sum(table[1]), table[0][0] + table[1][0], table[0][1] + table[1][1]):
                continue
            for alternative in ALTERNATIVES:
                self.assertEqual(self.calculator.fisher_exact_test(table, alternative=alternative).p_value,
                                 to_fifty_digits(counted_as_a_fraction(table, alternative)), (table, alternative))

    def test_tables_as_likely_as_the_observed_one_are_counted_with_it(self):
        # 3, 1 / 1, 3 and 1, 3 / 3, 1 arise in the same number of ways: both are in the two-sided p-value of either
        self.assertEqual(self.calculator.fisher_exact_test([[3, 1], [1, 3]]).p_value, to_fifty_digits(Fraction(1 + 16 + 16 + 1, 70)))
        self.assertEqual(counted_as_a_fraction([[3, 1], [1, 3]]), Fraction(34, 70))
        # the most likely table of its margins: every table is as likely or less likely
        self.assertEqual(self.calculator.fisher_exact_test([[2, 2], [2, 2]]).p_value, 1)

    def test_the_mid_p_value_takes_half_of_the_observed_table_off(self):
        for table in (SPARSE, LARGE, [[0, 5], [5, 5]]):
            (a, b), (c, d) = table
            observed = Fraction(math.comb(a + b, a) * math.comb(c + d, c), math.comb(a + b + c + d, a + c))
            for alternative in ALTERNATIVES:
                result = self.calculator.fisher_exact_test(table, alternative=alternative)
                self.assertEqual(result.mid_p_value, to_fifty_digits(counted_as_a_fraction(table, alternative) - observed / 2), (table, alternative))

    def test_the_table_is_read_cell_by_cell(self):
        for table in (np.array(SPARSE), np.array(SPARSE, dtype=float), ((3, 1), (1, 3)), [[np.int64(3), 1], [1, 3.0]]):
            self.assertEqual(self.calculator.fisher_exact_test(table).p_value, to_fifty_digits(Fraction(17, 35)))
        counts = "Fisher's exact test needs counts: whole numbers that are not negative."
        shape = "Fisher's exact test requires a 2x2 table"
        for table, sentence in (([[True, 1], [1, 3]], counts), (np.array([[True, False], [False, True]]), counts), ([[3.5, 1], [1, 3]], counts),
                                ([[-1, 1], [1, 3]], counts), ([["3", 1], [1, 3]], counts), ([[None, 1], [1, 3]], counts),
                                ([[float("nan"), 1], [1, 3]], counts), ([[float("inf"), 1], [1, 3]], counts),
                                (THREE_ROWS, shape), ([[3, 1]], shape), ([3, 1, 1, 3], shape), ("ab", shape), (None, shape)):
            with self.assertRaises(ValueError) as refused:
                self.calculator.fisher_exact_test(table)
            self.assertEqual(str(refused.exception), sentence, table)

    def test_a_row_or_a_column_without_observations_is_refused(self):
        for table in ([[0, 0], [1, 3]], [[1, 3], [0, 0]], [[0, 3], [0, 3]], [[3, 0], [3, 0]], [[0, 0], [0, 0]]):
            with self.assertRaises(ValueError) as refused:
                self.calculator.fisher_exact_test(table)
            self.assertEqual(str(refused.exception), "A row or a column of the table holds no observations: there is one table only with these "
                                                     "margins, and nothing to test.")

    def test_an_alternative_that_is_none_of_the_three_is_refused(self):
        for alternative in ("sometimes", "", None, "two_sided", "LESS"):
            with self.assertRaises(ValueError) as refused:
                self.calculator.fisher_exact_test(SPARSE, alternative=alternative)
            self.assertEqual(str(refused.exception), 'The alternative of Fisher\'s exact test is "two-sided", "greater" or "less".')

    def test_a_table_is_counted_the_way_round_in_which_the_numbers_are_smaller(self):
        """Fisher's exact test of a table and of the table with its rows written as columns is one test. Counted with the
        few cases as the margin of a row, the table of three and five cases among three million controls took more than a minute."""
        for table in tables_of_small_counts(4):
            (a, b), (c, d) = table
            for alternative in ALTERNATIVES:
                self.assertEqual(self.calculator.fisher_exact_test(table, alternative=alternative).p_value,
                                 self.calculator.fisher_exact_test([[a, c], [b, d]], alternative=alternative).p_value, (table, alternative))
        with mock.patch.object(calculator_module.math, "comb", only_small_numbers):
            for table in ([[3, 5], [1000000, 2000000]], [[3, 1000000], [5, 2000000]], [[2, 1], [1000000000, 1000000000]],
                          [[1000000, 3], [2000000, 5]], [[1000000, 2000000], [3, 5]]):
                result = self.calculator.fisher_exact_test(table)
                self.assertEqual(result.observed_frequencies.tolist(), table)          # the table of the result is the table as it was given
                (a, b), (c, d) = table
                self.assertEqual(result.odds_ratio, to_fifty_digits(Fraction(a * d, b * c)), table)
        few_in_a_column = self.calculator.fisher_exact_test([[3, 1000000], [5, 2000000]])
        self.assertEqual(few_in_a_column.p_value, to_fifty_digits(counted_as_a_fraction([[3, 1000000], [5, 2000000]])))
        self.assertEqual(self.calculator.fisher_exact_test([[3, 5], [1000000, 2000000]]).p_value, few_in_a_column.p_value)

    def test_the_count_stops_at_its_limit(self):
        self.assertEqual(calculator_module.FISHER_COUNTED_UP_TO, 10 ** 9)
        with self.assertRaises(TooLargeToCount):
            self.calculator.fisher_exact_test([[8100, 16200], [12150, 14580]])
        # the limit is on the tables times the binary digits of the number of ways to fill the margins: 49 tables
        # here, and a number of ways between 2 ** 96 and 2 ** 97
        self.assertEqual((sum(1 for _x in range(max(0, 48 - 50), min(50, 48) + 1)), math.comb(100, 48).bit_length()), (49, 97))
        with mock.patch.object(calculator_module, "FISHER_COUNTED_UP_TO", 49 * 96):
            with self.assertRaises(TooLargeToCount) as refused:
                self.calculator.fisher_exact_test(LARGE)
            self.assertIn("This table has 49 of them, and the number of ways to fill its margins has about 29 digits.", str(refused.exception))
            # the sentence names the limit as it stands, and what this table comes to: more than 49 * 96, less than 49 * 97
            self.assertTrue(str(refused.exception).endswith(
                "The count is made while the number of tables, times the binary digits of the number of ways, is at most 4,704; "
                "for this table it is 4,715."), str(refused.exception))
        with mock.patch.object(calculator_module, "FISHER_COUNTED_UP_TO", 49 * 97):
            self.assertEqual(self.calculator.fisher_exact_test(LARGE).p_value, to_fifty_digits(counted_as_a_fraction(LARGE)))
        self.assertEqual(len(str(math.comb(100, 48))), 29)

    def test_the_precision_is_the_calculators_and_not_the_threads(self):
        seen = []
        thread = threading.Thread(target=lambda: seen.append(self.calculator.fisher_exact_test(SPARSE)))
        thread.start()
        thread.join()
        self.assertEqual(len(seen[0].p_value.as_tuple().digits), 50)
        self.assertEqual(len(seen[0].odds_ratio_ci[0].as_tuple().digits), 50)
        fewer = HighPrecisionCategorical(precision=30).fisher_exact_test(SPARSE).p_value
        HighPrecisionCategorical()         # a calculator sets the precision of the thread that makes it: back to 50 for the tests after this one
        self.assertEqual(len(fewer.as_tuple().digits), 30)


class TheRouteStandsAmongThoseThatAskGuardianTest(TestCase):
    def test_the_route_is_sorted_as_one_that_asks_guardian_itself(self):
        self.assertIn("api/v1/categorical/fishers/", sorted_routes.ASKS_GUARDIAN)
        self.assertNotIn("api/v1/categorical/fishers/", sorted_routes.NOT_YET)


@override_settings(**SETTINGS)
class TheClientsOfTheRouteTest(Posts, TestCase):
    def test_the_request_of_the_python_client_is_answered(self):
        """`client.categorical.fishers_exact` sends the table as "table" and the alternative under its name."""
        from pathlib import Path

        from django.conf import settings

        client = Path(settings.BASE_DIR).parent / "sdk" / "python"
        self.assertIn('payload: dict[str, Any] = {"table": table, "alternative": alternative, **kwargs}\n'
                      '        resp = self._client.post("categorical/fishers/", json=payload)',
                      (client / "src" / "stickforstats" / "categorical.py").read_text(encoding="utf-8"))
        self.assertIn("result = client.categorical.fishers_exact(\n    table=[[8, 2], [1, 5]],\n)", (client / "README.md").read_text(encoding="utf-8"))
        for alternative in ALTERNATIVES:
            answer = self.ran({"table": [[8, 2], [1, 5]], "alternative": alternative})
            self.is_the_p_value_of(answer, [[8, 2], [1, 5]], alternative)
            # what the client reads from an answer is there
            self.assertEqual(answer["results"]["test_name"], "Fisher's Exact Test")

    def test_the_schema_names_the_three_alternatives_and_the_answer_of_a_stopped_request(self):
        from api.v1.schema_views import build_openapi_spec

        post = build_openapi_spec()["paths"]["/categorical/fishers/"]["post"]
        properties = post["requestBody"]["content"]["application/json"]["schema"]["properties"]
        self.assertEqual(properties["alternative"]["enum"], list(ALTERNATIVES))
        self.assertEqual(sorted(properties), ["alpha", "alternative", "declared_independent", "table"])
        self.assertIn("422", post["responses"])


class TheApiDocumentationTest(TestCase):
    def test_it_says_that_the_route_asks_guardian(self):
        from pathlib import Path

        from django.conf import settings

        text = " ".join((Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8").split())
        self.assertIn("`POST /api/v1/categorical/fishers/` asks Guardian as well, for the table of counts it is sent as `table` or as "
                      "`contingency_table`.", text)
