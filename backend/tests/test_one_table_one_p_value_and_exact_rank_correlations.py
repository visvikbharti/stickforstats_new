"""
One 2 x 2 table has one p-value, and a rank correlation of few pairs has an exact one.

THE CHI-SQUARE TEST. The engine computed the chi-square test of a 2 x 2 table with Yates'
continuity correction: SciPy applies it unless it is told not to, and the result did not say so.
The chi-square route computed the same test without the correction. One table had two p-values on
the platform, and neither answer named its method. Now the engine has no correction, the route has
none unless the request asks for it, and both answers name the method.

THE RANK CORRELATIONS. The p-value of Spearman's rho came from the t distribution at every size.
For rows in perfect order t is infinite and the p-value was 0: for 8 pairs, where the exact value
is 2 / 8!, and for 4 pairs, where no p-value can be below 2 / 4! = 0.083. Now, for both rank
correlations, every ordering is counted up to 9 pairs, ties included; Kendall's tau without ties
is counted below 50 pairs; above that Spearman's p-value is the t approximation and never below
2 / n!, and Kendall's is the normal approximation. The correlation route takes the p-value and the
name of its method from the same function as the engine.

Every expected value below is computed in this module: a chi-square statistic from its formula
with SciPy's distribution function, an exact p-value by a count over every ordering.
"""

import json
import math
from itertools import permutations

import numpy as np
from django.test import Client, SimpleTestCase, TestCase, override_settings
from scipy import stats

from api.v1.categorical_views import CHI_SQUARE_WITH_YATES
from core.guardian import router as R
from core.hp_correlation_comprehensive import HighPrecisionCorrelation
from core.services.cascade_engine import AutonomousCascadeEngine

SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "one-table-one-p"}})

ENGINE, CHI_SQUARE, CORRELATION = "/api/v1/autonomous/cascade/", "/api/v1/categorical/chi-square/independence/", "/api/v1/stats/correlation/"
NO_CORRECTION = "Pearson's chi-square, no continuity correction"
WITH_CORRECTION = "Pearson's chi-square, with Yates' continuity correction"


def chi_square(table, continuity=False):
    """Pearson's statistic of independence from its formula, and its p-value. With `continuity`,
    Yates' correction: every distance to the expected count is reduced by a half, not below 0."""
    table = np.asarray(table, float)
    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()
    distance = np.abs(table - expected)
    if continuity:
        distance = distance - np.minimum(0.5, distance)
    statistic = float((distance ** 2 / expected).sum())
    return statistic, float(stats.chi2.sf(statistic, (table.shape[0] - 1) * (table.shape[1] - 1)))


def doubled_midranks(values):
    """Twice the midrank of each value: a whole number, also for tied values."""
    values = list(values)
    return [sum(1 for other in values if other < v) * 2 + sum(1 for other in values if other == v) + 1 for v in values]


def twice_the_smaller_tail(scores, observed):
    at_most, at_least = sum(1 for s in scores if s <= observed), sum(1 for s in scores if s >= observed)
    return min(1.0, 2 * min(at_most, at_least) / len(scores))


def exact_spearman(x, y):
    """Under the null every ordering of y against x is equally likely. Spearman's rho rises and
    falls with the sum of the products of the two ranks of a row; that sum is counted for every
    ordering, in whole numbers."""
    a, b = doubled_midranks(x), doubled_midranks(y)
    score = lambda ranks: sum(i * j for i, j in zip(a, ranks))        # noqa: E731
    return twice_the_smaller_tail([score(order) for order in permutations(b)], score(b))


def exact_kendall(x, y):
    """The same count for Kendall's tau: the pairs of rows in the same order in both variables
    minus the pairs in opposite order."""
    a, b = doubled_midranks(x), doubled_midranks(y)
    n = len(a)
    sign = lambda v: (v > 0) - (v < 0)                                # noqa: E731
    score = lambda ranks: sum(sign(a[i] - a[j]) * sign(ranks[i] - ranks[j]) for i in range(n) for j in range(i + 1, n))   # noqa: E731
    return twice_the_smaller_tail([score(order) for order in permutations(b)], score(b))


def exact_kendall_without_ties(x, y):
    """For values without ties: the number of orderings of n values with at most c pairs out of
    order, counted by putting the values in one after the other."""
    n = len(x)
    out_of_order = sum(1 for i in range(n) for j in range(i + 1, n) if (x[i] - x[j]) * (y[i] - y[j]) < 0)
    pairs = n * (n - 1) // 2
    ways = [1]                                                        # ways[c]: orderings with exactly c pairs out of order
    for m in range(2, n + 1):
        longer = [0] * (len(ways) + m - 1)
        for c, count in enumerate(ways):
            for added in range(m):
                longer[c + added] += count
        ways = longer
    smaller = min(out_of_order, pairs - out_of_order)
    return min(1.0, 2 * sum(ways[: smaller + 1]) / math.factorial(n))


class AnErrorIsAnAnswer(Client):
    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


class Posts:
    client_class = AnErrorIsAnAnswer

    def post(self, url, body, status=200):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()


def tables(rng, count):
    """2 x 2 tables in which every expected count is at least 5: the engine computes the
    chi-square test on them, and Fisher's exact test on the others."""
    found = []
    while len(found) < count:
        table = rng.integers(4, 60, (2, 2))
        expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()
        if expected.min() >= 5:
            found.append(table.tolist())
    return found


@override_settings(**SETTINGS)
class OneTableHasOnePValueTest(Posts, TestCase):
    def test_the_engine_and_the_route_give_the_same_p_value_and_name_the_same_method(self):
        self.assertEqual(R.CHI_SQUARE_METHOD, NO_CORRECTION)
        differ = 0
        for table in tables(np.random.default_rng(2101), 40):
            statistic, p = chi_square(table)
            _corrected_statistic, corrected = chi_square(table, continuity=True)
            engine = self.post(ENGINE, {"test": "chi_square_independence", "data": {"observed": table}, "declared_independent": True})
            route = self.post(CHI_SQUARE, {"contingency_table": table})["results"]
            with self.subTest(table=table):
                self.assertEqual(engine["final_test"], "chi_square_independence")
                self.assertAlmostEqual(engine["result"]["p_value"], p, delta=1e-12 * p)
                self.assertAlmostEqual(float(route["p_value"]), p, delta=1e-9 * p)
                self.assertAlmostEqual(engine["result"]["statistic"], statistic, places=9)
                self.assertAlmostEqual(float(route["test_statistic"]), statistic, places=9)
                self.assertEqual(engine["result"]["additional"], {"method": NO_CORRECTION, "continuity_correction": False})
                self.assertEqual((route["method"], route["continuity_correction"], route["yates_correction"]), (NO_CORRECTION, False, False))
            differ += abs(corrected - p) > 1e-6 * p
        # the comparison means something: on these tables the corrected p-value is another number
        self.assertEqual(differ, 40)

    def test_the_route_applies_the_correction_when_the_request_asks_and_says_so(self):
        self.assertEqual(CHI_SQUARE_WITH_YATES, WITH_CORRECTION)
        for table in tables(np.random.default_rng(2102), 10):
            _statistic, plain = chi_square(table)
            statistic, corrected = chi_square(table, continuity=True)
            asked = self.post(CHI_SQUARE, {"contingency_table": table, "yates_correction": True})["results"]
            declined = self.post(CHI_SQUARE, {"contingency_table": table, "yates_correction": False})["results"]
            with self.subTest(table=table):
                self.assertAlmostEqual(float(asked["p_value"]), corrected, delta=1e-9 * corrected)
                self.assertAlmostEqual(float(asked["test_statistic"]), statistic, places=9)
                self.assertEqual((asked["method"], asked["continuity_correction"], asked["yates_correction"]), (WITH_CORRECTION, True, True))
                self.assertAlmostEqual(float(declined["p_value"]), plain, delta=1e-9 * plain)
                self.assertEqual((declined["method"], declined["continuity_correction"]), (NO_CORRECTION, False))

    def test_on_a_larger_table_there_is_no_correction_to_apply_and_the_answer_says_so(self):
        table = [[12, 18, 30], [22, 20, 18]]
        statistic, p = chi_square(table)
        for body in ({"contingency_table": table}, {"contingency_table": table, "yates_correction": True}):
            route = self.post(CHI_SQUARE, body)["results"]
            self.assertAlmostEqual(float(route["p_value"]), p, delta=1e-9 * p)
            self.assertEqual((route["method"], route["continuity_correction"], route["yates_correction"]), (NO_CORRECTION, False, False))
        engine = self.post(ENGINE, {"test": "chi_square_independence", "data": {"observed": table}, "declared_independent": True})
        self.assertAlmostEqual(engine["result"]["p_value"], p, delta=1e-12 * p)
        self.assertAlmostEqual(engine["result"]["statistic"], statistic, places=9)
        self.assertEqual(engine["result"]["additional"], {"method": NO_CORRECTION, "continuity_correction": False})

    def test_the_schema_of_the_api_describes_the_request_that_the_route_reads(self):
        """It described a field "observed" and a field "correction" that was true unless the request
        said otherwise. The route reads neither, and applies no correction unless it is asked."""
        from api.v1.schema_views import build_openapi_spec

        spec = build_openapi_spec()
        described = spec["components"]["schemas"]["ChiSquareRequest"]
        self.assertEqual(spec["paths"]["/categorical/chi-square/independence/"]["post"]["requestBody"]["content"]["application/json"]["schema"],
                         {"$ref": "#/components/schemas/ChiSquareRequest"})
        self.assertEqual((described["required"], sorted(described["properties"])), (["contingency_table"], ["alpha", "contingency_table", "yates_correction"]))
        self.assertEqual((described["properties"]["yates_correction"]["default"], described["properties"]["alpha"]["default"]), (False, 0.05))
        # the request the schema describes, with its defaults written out, and the same request without them
        table = described["properties"]["contingency_table"]["example"]
        with_defaults = self.post(CHI_SQUARE, {"contingency_table": table, "alpha": 0.05, "yates_correction": False})
        self.assertEqual(self.post(CHI_SQUARE, {"contingency_table": table}), with_defaults)
        self.assertEqual((with_defaults["results"]["method"], with_defaults["results"]["yates_correction"]), (NO_CORRECTION, False))
        # the names it described before are not read
        self.assertEqual(self.post(CHI_SQUARE, {"observed": table, "correction": True}, status=400),
                         {"error": "Missing required parameter: contingency_table"})

    def test_a_word_about_the_correction_that_is_neither_yes_nor_no_is_refused(self):
        """To Python the text "no" is true: the correction was applied for a request that said no."""
        table = [[30, 20], [25, 35]]
        for value in ("no", "false", "true", 0, 1, None, [True]):
            with self.subTest(value=repr(value)):
                answer = self.post(CHI_SQUARE, {"contingency_table": table, "yates_correction": value}, status=400)
                self.assertEqual(answer, {"error": '"yates_correction" must be true or false.'})


class TheEngineInPythonTest(SimpleTestCase):
    def test_the_chi_square_test_of_the_engine(self):
        engine = AutonomousCascadeEngine()
        for table in tables(np.random.default_rng(2103), 10):
            statistic, p = chi_square(table)
            result = engine.execute_with_cascade({"observed": table}, "chi_square_independence", declared_independent=True).result
            self.assertAlmostEqual(result.p_value, p, delta=1e-12 * p)
            self.assertAlmostEqual(result.statistic, statistic, places=9)
            self.assertEqual(result.additional, {"method": NO_CORRECTION, "continuity_correction": False})

    def test_the_rank_correlations_of_the_engine_are_those_of_the_router(self):
        engine = AutonomousCascadeEngine()
        rng = np.random.default_rng(2104)
        for n in (5, 9, 12, 60):
            x, y = rng.normal(0, 1, n), rng.normal(0, 1, n)
            for name, function in (("spearman", R.spearman_test), ("kendall", R.kendall_test)):
                statistic, p, how = function(x, y)
                result = engine.execute_with_cascade([x, y], name, declared_independent=True).result
                with self.subTest(n=n, name=name):
                    self.assertEqual((result.statistic, result.p_value), (statistic, p))
                    self.assertEqual({key: result.additional[key] for key in how}, how)


@override_settings(**SETTINGS)
class ARankCorrelationOfFewPairsIsExactTest(Posts, TestCase):
    def both(self, method, x, y):
        """The p-value, the coefficient and the method, from the correlation route and from the engine's route."""
        route = self.post(CORRELATION, {"x": list(x), "y": list(y), "method": method})["high_precision_result"]
        engine = self.post(ENGINE, {"test": method, "data": {"x": list(x), "y": list(y)}, "declared_independent": True})
        self.assertEqual(engine["final_test"], method)
        return ((float(route["p_value"]), float(route["correlation_coefficient"]), route["p_value_method"], route["tied_values"],
                 route["correlation_type"]),
                (engine["result"]["p_value"], engine["result"]["statistic"], engine["result"]["additional"]["method"],
                 engine["result"]["additional"]["tied_values"]))

    def test_rows_in_perfect_order_have_no_p_value_of_zero(self):
        for n in (3, 4, 5, 8, 9, 10, 12, 20, 40):
            x = [float(i) for i in range(1, n + 1)]
            smallest = 2 / math.factorial(n)
            self.assertGreater(smallest, 0.0)
            for y in ([3.0 * v + 1 for v in x], [50.0 - v for v in x]):
                for method in ("spearman", "kendall"):
                    with self.subTest(n=n, method=method, rising=y[0] < y[-1]):
                        route, engine = self.both(method, x, y)
                        self.assertAlmostEqual(abs(route[1]), 1.0, places=12)
                        self.assertAlmostEqual(abs(engine[1]), 1.0, places=12)
                        self.assertEqual(engine[0], smallest)
                        self.assertAlmostEqual(route[0], smallest, delta=1e-15 * smallest)
                        exact = n <= 9 or (method == "kendall" and n <= 49)
                        self.assertEqual((route[2], engine[2]), (("exact",) * 2 if exact else ("t approximation",) * 2))

    def test_up_to_nine_pairs_every_ordering_is_counted_ties_included(self):
        rng = np.random.default_rng(2105)
        checked = with_ties = 0
        for n in (3, 4, 5, 6, 7, 8):
            for _ in range(4):
                x = [float(v) for v in rng.integers(1, n + 2, n)] if _ % 2 else [float(v) for v in rng.normal(0, 1, n)]
                y = [float(v) for v in rng.integers(1, n + 2, n)] if _ % 2 else [float(v) for v in rng.normal(0, 1, n)]
                if len(set(x)) < 2 or len(set(y)) < 2:
                    continue
                tied = len(set(x)) < n or len(set(y)) < n
                for method, count in (("spearman", exact_spearman), ("kendall", exact_kendall)):
                    with self.subTest(n=n, method=method, x=x, y=y):
                        expected = count(x, y)
                        route, engine = self.both(method, x, y)
                        self.assertEqual(engine[0], expected)
                        self.assertAlmostEqual(route[0], expected, delta=1e-15)
                        name = "exact, given the ties" if tied else "exact"
                        self.assertEqual((route[2], engine[2], route[3], engine[3]), (name, name, tied, tied))
                        checked += 1
                with_ties += tied
        self.assertGreaterEqual(checked, 40)
        self.assertGreaterEqual(with_ties, 8)

    def test_the_example_of_five_pairs(self):
        """rho = 0.9 with 5 pairs: 10 of the 120 orderings are at least as far from no relation
        on one side or the other. The t distribution gave 0.037."""
        x, y = [1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 1.0, 3.0, 4.0, 5.0]
        self.assertEqual(exact_spearman(x, y), 10 / 120)
        route, engine = self.both("spearman", x, y)
        self.assertAlmostEqual(route[1], 0.9, places=12)
        self.assertEqual(engine[0], 10 / 120)
        self.assertAlmostEqual(route[0], 10 / 120, delta=1e-15)
        self.assertAlmostEqual(float(stats.spearmanr(x, y).pvalue), 0.037, places=3)

    def test_kendalls_tau_without_ties_is_counted_below_fifty_pairs(self):
        rng = np.random.default_rng(2106)
        for n in (10, 17, 30, 49):
            x, y = [float(v) for v in rng.normal(0, 1, n)], [float(v) for v in rng.normal(0, 1, n)]
            with self.subTest(n=n):
                expected = exact_kendall_without_ties(x, y)
                route, engine = self.both("kendall", x, y)
                self.assertEqual(engine[0], expected)
                self.assertAlmostEqual(route[0], expected, delta=1e-15 * expected)
                self.assertEqual((route[2], engine[2]), ("exact", "exact"))

    def test_above_those_sizes_the_method_is_an_approximation_and_is_named(self):
        rng = np.random.default_rng(2107)
        x, y = [float(v) for v in rng.normal(0, 1, 60)], [float(v) for v in rng.normal(0, 1, 60)]
        tied_x = [float(v) for v in rng.integers(1, 6, 30)]
        tied_y = [float(v) for v in rng.integers(1, 6, 30)]
        expected = {
            ("spearman", "none"): (float(stats.spearmanr(x, y).pvalue), "t approximation"),
            ("kendall", "none"): (float(stats.kendalltau(x, y, method="asymptotic").pvalue), "normal approximation"),
            ("spearman", "ties"): (float(stats.spearmanr(tied_x, tied_y).pvalue), "t approximation"),
            ("kendall", "ties"): (float(stats.kendalltau(tied_x, tied_y, method="asymptotic").pvalue),
                                  "normal approximation with the correction for ties"),
        }
        for (method, ties), (p, name) in expected.items():
            with self.subTest(method=method, ties=ties):
                route, engine = self.both(method, *((x, y) if ties == "none" else (tied_x, tied_y)))
                self.assertAlmostEqual(engine[0], p, delta=1e-12 * p)
                self.assertAlmostEqual(route[0], p, delta=1e-12 * p)
                self.assertEqual((route[2], engine[2], route[3], engine[3]), (name, name, ties == "ties", ties == "ties"))

    def test_the_route_and_the_engine_report_one_p_value_for_the_same_rows(self):
        rng = np.random.default_rng(2108)
        for n in (4, 7, 9, 10, 15, 25, 49, 50, 80):
            x, y = [float(v) for v in rng.normal(0, 1, n)], [float(v) for v in rng.normal(0, 1, n)]
            for method in ("spearman", "kendall"):
                with self.subTest(n=n, method=method):
                    route, engine = self.both(method, x, y)
                    self.assertAlmostEqual(route[0], engine[0], delta=1e-15 * engine[0])
                    self.assertAlmostEqual(route[1], engine[1], places=12)
                    self.assertEqual(route[2:4], engine[2:4])

    def test_a_request_for_spearman_is_answered_with_spearman(self):
        x = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 40.0]
        y = [2.1, 3.9, 6.2, 8.1, 9.8, 12.2, 13.9, 15.0]
        rho, r = float(stats.spearmanr(x, y)[0]), float(stats.pearsonr(x, y)[0])
        self.assertGreater(abs(rho - r), 0.1)
        route, engine = self.both("spearman", x, y)
        self.assertEqual(route[4], "Spearman")
        self.assertAlmostEqual(route[1], rho, places=12)
        self.assertAlmostEqual(engine[1], rho, places=12)
        pearson = self.post(CORRELATION, {"x": x, "y": y, "method": "pearson"})["high_precision_result"]
        self.assertEqual(pearson["correlation_type"], "Pearson")
        self.assertAlmostEqual(float(pearson["correlation_coefficient"]), r, places=12)
        # Pearson's r has no method of a rank correlation to name
        self.assertEqual((pearson["p_value_method"], pearson["tied_values"]), (None, None))

    def test_the_words_of_the_answer_follow_the_p_value_that_is_reported(self):
        """rho = 0.9 with 5 pairs is p = 0.083. The sentence was built from the t approximation's
        0.037 and read "... that is significant (p < 0.05)"."""
        answer = self.post(CORRELATION, {"x": [1.0, 2.0, 3.0, 4.0, 5.0], "y": [2.0, 1.0, 3.0, 4.0, 5.0], "method": "spearman"})
        self.assertAlmostEqual(float(answer["high_precision_result"]["p_value"]), 10 / 120, delta=1e-15)
        self.assertEqual(answer["interpretation"], answer["high_precision_result"]["interpretation"])
        self.assertEqual(answer["interpretation"], "A very strong positive correlation that is not significant (p \u2265 0.05)")


class TheCalculatorTest(SimpleTestCase):
    """The class behind the correlation route, called from Python."""

    def test_the_two_rank_correlations_take_the_p_value_and_the_method_from_the_router(self):
        calculator = HighPrecisionCorrelation(precision=50)
        rng = np.random.default_rng(2109)
        for n in (5, 9, 12, 30, 60):
            x, y = rng.normal(0, 1, n), rng.normal(0, 1, n)
            for function, compute in ((R.spearman_test, calculator.spearman_correlation), (R.kendall_test, calculator.kendall_tau)):
                _statistic, p, how = function(x, y)
                result = compute(x.tolist(), y.tolist())
                with self.subTest(n=n, function=function.__name__):
                    self.assertEqual(float(result.p_value), p)
                    self.assertEqual((result.p_value_method, result.tied_values), (how["method"], how["tied_values"]))

    def test_pearsons_r_names_no_method_of_a_rank_correlation(self):
        result = HighPrecisionCorrelation(precision=50).pearson_correlation([1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 1.0, 4.0, 3.0, 6.0])
        self.assertEqual((result.p_value_method, result.tied_values), (None, None))
