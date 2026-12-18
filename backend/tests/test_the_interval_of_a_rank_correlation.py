"""
The confidence interval of Spearman's rho and of Kendall's tau on the correlation route.

Each interval is computed from the coefficient that the answer shows, on Fisher's scale:
tanh(atanh(c) - z * se) to tanh(atanh(c) + z * se), where z is the normal quantile of the
confidence level and n the number of pairs.

    Spearman's rho   se = sqrt((1 + rho^2 / 2) / (n - 3))   for more than 3 pairs
                     (Bonett and Wright, Psychometrika 2000, 65: 23-28)
    Kendall's tau    se = sqrt(0.437 / (n - 4))             for more than 4 pairs
                     (Fieller, Hartley and Pearson, Biometrika 1957, 44: 470-481)

A coefficient of 1 or -1 has no interval, and neither have fewer pairs: the two limits are null.
Whether the coefficient is 1 or -1 is read from the values: Kendall's tau of rows in perfect order
is printed as 0.9999999999999999 at some sizes, because it is a quotient of two square roots.

Version 1.2.0 answered tau plus and minus a multiple of the standard error under no association.
That interval is as wide at tau = 0.95 as at tau = 0 and its upper limit lay above 1: 0.637 to
1.363 for 16 pairs in perfect order. For rho it answered the interval of Pearson's r of the ranks,
whose variance on Fisher's scale, 1 / (n - 3), is too small for a coefficient of ranks.
"""

import math
import pathlib

import numpy as np
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

URL = "/api/v1/stats/correlation/"
Z95 = 1.959963984540054      # the 97.5% quantile of the normal distribution
Z99 = 2.5758293035489004     # the 99.5% quantile
ONE_TO_TEN = list(range(1, 11))
NEIGHBOURS_EXCHANGED = [2, 1, 4, 3, 6, 5, 8, 7, 10, 9]
REPOSITORY = pathlib.Path(__file__).resolve().parents[2]


def in_perfect_order(x, y):
    """Every row has the same place among the distinct values of x as among those of y, or the opposite place."""
    place_x, place_y = ([sorted(set(v)).index(e) for e in v] for v in (x, y))
    return place_x == place_y or place_x == [max(place_y) - place for place in place_y]


def limits(coefficient, variance, z=Z95):
    """The two limits on Fisher's scale, written out with the functions of the standard library."""
    half = z * math.sqrt(variance)
    return math.tanh(math.atanh(coefficient) - half), math.tanh(math.atanh(coefficient) + half)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class Asks(TestCase):
    def setUp(self):
        self.client = APIClient()

    def ask(self, x, y, method, **more):
        response = self.client.post(URL, {"x": x, "y": y, "method": method, **more}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["high_precision_result"]

    def interval(self, x, y, method, **more):
        answer = self.ask(x, y, method, **more)
        low, high = answer["confidence_interval_lower"], answer["confidence_interval_upper"]
        return (None if low is None else float(low), None if high is None else float(high), float(answer["correlation_coefficient"]))


class OneCaseCountedByHandTest(Asks):
    """Ten pairs: x is 1 to 10 and y exchanges each two neighbours."""

    def test_kendalls_tau(self):
        # 45 pairs of rows. The five pairs of exchanged neighbours are discordant, the other 40
        # concordant: tau = (40 - 5) / 45 = 7/9. atanh(7/9) = ln(8) / 2, because (1 + 7/9) / (1 - 7/9) = 8.
        # The variance on Fisher's scale is 0.437 / (10 - 4).
        low, high, tau = self.interval(ONE_TO_TEN, NEIGHBOURS_EXCHANGED, "kendall")
        self.assertAlmostEqual(tau, 7 / 9, places=12)
        half = Z95 * math.sqrt(0.437 / 6)
        self.assertAlmostEqual(low, math.tanh(math.log(8) / 2 - half), places=10)
        self.assertAlmostEqual(high, math.tanh(math.log(8) / 2 + half), places=10)
        # the same two numbers as they were printed when this was first computed
        self.assertAlmostEqual(low, 0.4705468914, places=9)
        self.assertAlmostEqual(high, 0.9168137922, places=9)

    def test_spearmans_rho(self):
        # Each rank of y differs from the rank of x by 1, so the squared differences sum to 10:
        # rho = 1 - 6 * 10 / (10 * 99) = 31/33. atanh(31/33) = ln(32) / 2, because (64/33) / (2/33) = 32.
        # The variance on Fisher's scale is (1 + (31/33)^2 / 2) / (10 - 3).
        low, high, rho = self.interval(ONE_TO_TEN, NEIGHBOURS_EXCHANGED, "spearman")
        self.assertAlmostEqual(rho, 31 / 33, places=12)
        half = Z95 * math.sqrt((1 + (31 / 33) ** 2 / 2) / 7)
        self.assertAlmostEqual(low, math.tanh(math.log(32) / 2 - half), places=10)
        self.assertAlmostEqual(high, math.tanh(math.log(32) / 2 + half), places=10)
        self.assertAlmostEqual(low, 0.6876753764, places=9)
        self.assertAlmostEqual(high, 0.9895015060, places=9)

    def test_the_interval_follows_the_confidence_level(self):
        low, high, _tau = self.interval(ONE_TO_TEN, NEIGHBOURS_EXCHANGED, "kendall", confidence_level=0.99)
        half = Z99 * math.sqrt(0.437 / 6)
        self.assertAlmostEqual(low, math.tanh(math.log(8) / 2 - half), places=10)
        self.assertAlmostEqual(high, math.tanh(math.log(8) / 2 + half), places=10)
        self.assertAlmostEqual(low, 0.3315466683, places=9)
        self.assertAlmostEqual(high, 0.9396295898, places=9)
        for method in ("spearman", "kendall"):
            with self.subTest(method=method):
                width = {}
                for level in (0.90, 0.95, 0.99):
                    lower, upper, _c = self.interval(ONE_TO_TEN, NEIGHBOURS_EXCHANGED, method, confidence_level=level)
                    width[level] = upper - lower
                self.assertLess(width[0.90], width[0.95])
                self.assertLess(width[0.95], width[0.99])

    def test_pearsons_interval_is_what_it_was(self):
        # r of these ten pairs is rho, 31/33, because both variables are the numbers 1 to 10.
        low, high, r = self.interval(ONE_TO_TEN, NEIGHBOURS_EXCHANGED, "pearson")
        self.assertAlmostEqual(r, 31 / 33, places=12)
        expected = limits(31 / 33, 1 / 7)
        self.assertAlmostEqual(low, expected[0], places=10)
        self.assertAlmostEqual(high, expected[1], places=10)


class WhereThereIsNoIntervalTest(Asks):
    def test_a_coefficient_of_one_or_of_minus_one_has_none(self):
        in_order = list(range(1, 17))
        for method in ("spearman", "kendall"):
            for y, coefficient in ((in_order, 1.0), (in_order[::-1], -1.0)):
                with self.subTest(method=method, coefficient=coefficient):
                    answer = self.ask(in_order, y, method)
                    self.assertEqual(float(answer["correlation_coefficient"]), coefficient)
                    self.assertIsNone(answer["confidence_interval_lower"])
                    self.assertIsNone(answer["confidence_interval_upper"])

    def test_rows_in_perfect_order_have_none_whatever_the_last_digit_of_the_coefficient(self):
        # At 5, 6, 8, 10, 12 and 13 pairs in perfect order tau is printed as 0.9999999999999999 or
        # 0.9999999999999998: the division of two square roots. It is 1 or -1 all the same.
        printed_below_one = 0
        for size in (5, 6, 7, 8, 9, 10, 11, 12, 13):
            in_order = list(range(1, size + 1))
            for y, sign in ((in_order, 1), (in_order[::-1], -1)):
                with self.subTest(size=size, sign=sign):
                    low, high, tau = self.interval(in_order, y, "kendall")
                    self.assertAlmostEqual(tau, sign, places=14)
                    printed_below_one += abs(tau) != 1
                    self.assertEqual((low, high), (None, None))
                    self.assertEqual(self.interval(in_order, y, "spearman"), (None, None, float(sign)))
        self.assertGreater(printed_below_one, 0)

    def test_tied_values_in_full_agreement_are_a_coefficient_of_one(self):
        # ten pairs of two values each, five and five, in full agreement: rho and tau-b are 1
        x = [1, 1, 1, 1, 1, 2, 2, 2, 2, 2]
        for method in ("spearman", "kendall"):
            with self.subTest(method=method):
                self.assertEqual(self.interval(x, x, method), (None, None, 1.0))

    def test_kendalls_tau_of_four_pairs_or_three_has_none_and_of_five_pairs_has_one(self):
        self.assertEqual(self.interval([1, 2, 3, 4], [1, 2, 4, 3], "kendall")[:2], (None, None))
        self.assertEqual(self.interval([1, 2, 3], [1, 3, 2], "kendall")[:2], (None, None))
        # five pairs with two discordant pairs of rows: tau = (8 - 2) / 10 = 0.6, variance 0.437 / 1
        low, high, tau = self.interval([1, 2, 3, 4, 5], [1, 3, 2, 5, 4], "kendall")
        self.assertAlmostEqual(tau, 0.6, places=12)
        self.assertAlmostEqual(low, limits(0.6, 0.437)[0], places=10)
        self.assertAlmostEqual(high, limits(0.6, 0.437)[1], places=10)
        self.assertAlmostEqual(low, -0.5388304737, places=9)

    def test_spearmans_rho_of_three_pairs_has_none_and_of_four_pairs_has_one(self):
        self.assertEqual(self.interval([1, 2, 3], [1, 3, 2], "spearman")[:2], (None, None))
        # four pairs, squared differences of the ranks 0, 0, 1, 1: rho = 1 - 6 * 2 / (4 * 15) = 0.8, variance (1 + 0.32) / 1
        low, high, rho = self.interval([1, 2, 3, 4], [1, 2, 4, 3], "spearman")
        self.assertAlmostEqual(rho, 0.8, places=12)
        self.assertAlmostEqual(low, limits(0.8, 1.32)[0], places=10)
        self.assertAlmostEqual(high, limits(0.8, 1.32)[1], places=10)
        self.assertAlmostEqual(high, 0.9975433603, places=9)


class NoIntervalLeavesMinusOneToOneTest(Asks):
    """Random samples through the route: the limits lie in -1 to 1, hold the coefficient that the
    answer shows between them, and are the two formulas applied to that coefficient."""

    VARIANCE = {"spearman": lambda c, n: (1 + c * c / 2) / (n - 3), "kendall": lambda c, n: 0.437 / (n - 4)}

    def holds(self, x, y, method):
        answer = self.ask(x, y, method)
        coefficient, n = float(answer["correlation_coefficient"]), answer["sample_size"]
        low, high = answer["confidence_interval_lower"], answer["confidence_interval_upper"]
        if in_perfect_order(x, y):
            self.assertEqual((low, high), (None, None))
            self.assertAlmostEqual(abs(coefficient), 1.0, places=14)
            return False
        self.assertLess(abs(coefficient), 1.0)
        low, high = float(low), float(high)
        self.assertGreaterEqual(low, -1.0)
        self.assertLessEqual(high, 1.0)
        self.assertLessEqual(low, coefficient)
        self.assertLessEqual(coefficient, high)
        expected = limits(coefficient, self.VARIANCE[method](coefficient, n))
        self.assertAlmostEqual(low, expected[0], places=9)
        self.assertAlmostEqual(high, expected[1], places=9)
        return True

    def test_twenty_pairs_that_correlate_strongly(self):
        # Of such samples version 1.2.0 answered an upper limit above 1 for Kendall's tau in nearly all.
        rng = np.random.default_rng(20261214)
        with_an_interval = 0
        for _ in range(20):
            pairs = rng.multivariate_normal([0, 0], [[1, 0.95], [0.95, 1]], size=20)
            x, y = [round(float(v), 6) for v in pairs[:, 0]], [round(float(v), 6) for v in pairs[:, 1]]
            for method in ("spearman", "kendall"):
                with_an_interval += self.holds(x, y, method)
        self.assertEqual(with_an_interval, 40)

    def test_sizes_and_strengths_of_every_kind_with_tied_values_among_them(self):
        rng = np.random.default_rng(7)
        with_an_interval = 0
        for size in (5, 6, 12, 40):
            for strength in (-0.99, -0.6, 0.0, 0.99):
                for tied in (False, True):
                    pairs = rng.multivariate_normal([0, 0], [[1, strength], [strength, 1]], size=size)
                    digits = 0 if tied else 6      # rounded to whole numbers, many values occur more than once
                    x = [round(float(v) * (3 if tied else 1), digits) for v in pairs[:, 0]]
                    y = [round(float(v) * (3 if tied else 1), digits) for v in pairs[:, 1]]
                    if len(set(x)) < 2 or len(set(y)) < 2:
                        continue                    # a variable of one value has no correlation; the route refuses it
                    for method in ("spearman", "kendall"):
                        with self.subTest(size=size, strength=strength, tied=tied, method=method):
                            with_an_interval += self.holds(x, y, method)
        self.assertGreater(with_an_interval, 50)

    def test_three_thousand_pairs_of_which_two_are_exchanged(self):
        # rho is so near 1 that its place on Fisher's scale lies beyond 10. The limits still hold it between them.
        x = list(range(1, 3001))
        y = list(x)
        y[0], y[1] = y[1], y[0]
        self.assertGreater(math.atanh(1 - 6 * 2 / (3000 * (3000 ** 2 - 1))), 10)
        for method in ("spearman", "kendall"):
            with self.subTest(method=method):
                self.assertTrue(self.holds(x, y, method))


class TheDocumentsNameTheTwoMethodsTest(TestCase):
    def test_the_route_and_the_schema_name_them(self):
        from api.v1 import schema_views
        from api.v1.correlation_views import HighPrecisionCorrelationView

        schema = pathlib.Path(schema_views.__file__).read_text(encoding="utf-8")
        for text in (HighPrecisionCorrelationView.__doc__, schema):
            said = " ".join(text.replace('"', " ").split())
            self.assertIn("Bonett and Wright", said)
            self.assertIn("Fieller, Hartley and Pearson", said)
            self.assertIn("sqrt((1 + rho^2 / 2) / (n - 3))", said)
            self.assertIn("sqrt(0.437 / (n - 4))", said)

    def test_the_release_notes_say_what_version_1_2_0_answered(self):
        # 16 pairs in perfect order, no tied values: tau = 1, and version 1.2.0 added and took off
        # z times the standard error under no association, sqrt(n (n - 1) (2 n + 5) / 18) divided
        # by the number of pairs of rows, n (n - 1) / 2.
        n = 16
        se = math.sqrt(n * (n - 1) * (2 * n + 5) / 18) / (n * (n - 1) / 2)
        low, high = 1 - Z95 * se, 1 + Z95 * se
        notes = " ".join((REPOSITORY / "docs" / "RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.assertIn(f"Fixed: the confidence interval of Kendall's tau could leave the range of a correlation ({low:.3f} to {high:.3f} "
                      "for 16 pairs in perfect order)", notes)
