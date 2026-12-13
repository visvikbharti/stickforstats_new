"""Three rules of Guardian's engine that a request can meet, and where the routes follow them.

1. VALUES THAT ARE EQUAL UP TO ROUNDING ARE ONE RANK. 0.1 + 0.2 is not 0.3 in double precision. A
   rank test that ranks the two as they were computed gives the same data another result in each
   unit they are written in. The engine ranks them as one value in every rank test: the
   Mann-Whitney, the Kruskal-Wallis and the Friedman test and the two rank correlations. Three
   routes rank with a calculator of their own; they hand it the columns as the engine ranks
   them, and what they answer is held here beside the sentences of KNOWN_ISSUES.md.

2. TWO DIFFERENT WHOLE NUMBERS THAT ONE DOUBLE HOLDS ARE REFUSED. 2**53 + 1 is read as 2**53. In
   one column, or in two groups that may be ranked together, two values that differ would be one
   value. A caller of the Python functions meets two refusals more: categories of pandas, and
   columns of pandas whose row labels differ where rows are paired by position.

3. LINEARITY IS TESTED. The check asked whether a squared term raised R-squared by more than 0.05
   and tested nothing. It is an F test of the squared term now.
"""

import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import TestCase, override_settings
from scipy import stats

from core.guardian import router
from core.guardian.guardian_core import GuardianCore, GuardianInputError

ENGINE, CHECK, CORRELATION = "/api/v1/autonomous/cascade/", "/api/guardian/check/", "/api/v1/stats/correlation/"
MANN_WHITNEY, KRUSKAL, FRIEDMAN = ("/api/v1/nonparametric/mann-whitney/", "/api/v1/nonparametric/kruskal-wallis/",
                                   "/api/v1/nonparametric/friedman/")
# The same data twice: as they are computed, and in tenths. The first value of the first group is 0.1 + 0.2.
COMPUTED = [[0.1 + 0.2, 0.5, 0.9, 1.3, 1.7], [0.3, 0.7, 1.1, 1.5, 1.9], [0.2, 0.6, 1.0, 1.4, 2.5]]
TENTHS = [[3, 5, 9, 13, 17], [3, 7, 11, 15, 19], [2, 6, 10, 14, 25]]
SIX = [1, 2, 3, 4, 5, 6]
WHOLE_NUMBERS = ("the data hold two different whole numbers that double precision reads as one number: above 2**53 "
                 "(9,007,199,254,740,992) it cannot tell neighbours apart")
CATEGORIES = "the data are categories of pandas, not numbers; a category has no size, whatever its label looks like"
ROW_LABELS = ("the columns carry row labels of pandas that differ; values are paired by their position here, so bring the "
              "rows of the columns into one order first")
ROOT = Path(settings.BASE_DIR).parent
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "values-as-on-paper"}})


class Posts:
    def post(self, url, body):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def engine(self, data, test, **declared):
        status, answer = self.post(ENGINE, {"data": data, "test": test, **declared})
        self.assertEqual(status, 200, answer)
        return answer["result"]


@override_settings(**SETTINGS)
class TheEngineRanksValuesAsOnPaperTest(Posts, TestCase):
    def test_the_data_are_two_numbers_and_one_value(self):
        self.assertNotEqual(COMPUTED[0][0], COMPUTED[1][0])
        self.assertEqual([round(10 * value) for group in COMPUTED for value in group], [value for group in TENTHS for value in group])
        self.assertEqual(router.as_ranked([0.1 + 0.2, 0.3])[0].tolist(), [0.3, 0.3])
        # a value far larger in the same column does not make smaller values one rank
        self.assertEqual(len(set(router.as_ranked([1e15, 1.0, 2.0, 3.0])[0].tolist())), 4)

    def test_the_three_rank_tests_of_groups(self):
        independent = {"declared_independent": True}
        for test, groups, declared, by_scipy in (
                ("mann_whitney_u", (0, 1), independent, lambda a, b: stats.mannwhitneyu(a, b, alternative="two-sided", method="exact").statistic),
                ("kruskal_wallis", (0, 1, 2), independent, lambda *g: stats.kruskal(*g).statistic),
                ("friedman", (0, 1, 2), {"matched": True}, lambda *g: stats.friedmanchisquare(*g).statistic)):
            with self.subTest(test=test):
                as_computed = self.engine([COMPUTED[i] for i in groups], test, **declared)
                in_tenths = self.engine([TENTHS[i] for i in groups], test, **declared)
                self.assertEqual((as_computed["statistic"], as_computed["p_value"]), (in_tenths["statistic"], in_tenths["p_value"]))
                # SciPy on the whole numbers, where its ranks are the ranks on paper
                expected = float(by_scipy(*[TENTHS[i] for i in groups]))
                if test == "mann_whitney_u":
                    expected = min(expected, len(TENTHS[0]) * len(TENTHS[1]) - expected)
                    self.assertEqual(min(as_computed["statistic"], 25 - as_computed["statistic"]), expected)
                else:
                    self.assertAlmostEqual(as_computed["statistic"], expected, places=10)
                # and SciPy on the computed values ranks 0.1 + 0.2 above 0.3: another statistic
                raw = float(by_scipy(*[COMPUTED[i] for i in groups]))
                self.assertNotAlmostEqual(raw, float(by_scipy(*[TENTHS[i] for i in groups])), places=6)

    def test_the_two_rank_correlations_on_both_routes(self):
        x, tenths = [0.1 + 0.2, 0.3, 0.5, 0.7, 0.9, 1.1], [3, 3, 5, 7, 9, 11]
        for method, by_scipy in (("spearman", stats.spearmanr), ("kendall", stats.kendalltau)):
            with self.subTest(method=method):
                expected = float(by_scipy(tenths, SIX)[0])
                engine = [self.engine([column, SIX], method, declared_independent=True) for column in (x, tenths)]
                self.assertEqual((engine[0]["statistic"], engine[0]["p_value"]), (engine[1]["statistic"], engine[1]["p_value"]))
                self.assertAlmostEqual(engine[0]["statistic"], expected, places=12)
                self.assertEqual((engine[0]["additional"]["method"], engine[0]["additional"]["tied_values"]), ("exact, given the ties", True))
                route = [self.post(CORRELATION, {"x": column, "y": SIX, "method": method})[1]["primary_result"] for column in (x, tenths)]
                # the statistic, the p-value, and what the route computes beside them from the ranks: the interval and its test statistic
                for key in ("correlation_coefficient", "p_value", "p_value_method", "tied_values", "test_statistic",
                            "confidence_interval_lower", "confidence_interval_upper", "standard_error"):
                    self.assertEqual(route[0][key], route[1][key], key)
                # the route answers with the statistic and the p-value of the engine
                self.assertEqual((float(route[0]["correlation_coefficient"]), float(route[0]["p_value"])),
                                 (engine[0]["statistic"], engine[0]["p_value"]))
                # the first two rows are tied in x: of the 6! orderings of y, those that only exchange them give the data again
                self.assertEqual(float(route[0]["p_value"]), 2 * 2 / 720)

    def test_the_route_returns_what_the_two_functions_of_the_router_return(self):
        rng = np.random.default_rng(11)
        for _ in range(25):
            n = int(rng.integers(5, 30))
            x = [float(value) for value in rng.integers(0, 6, n)] if rng.random() < 0.5 else [round(float(value), 3) for value in rng.normal(0, 1, n)]
            y = [round(float(value), 3) for value in rng.normal(0, 1, n)]
            if len(set(x)) < 2:
                continue
            for method, function in (("spearman", router.spearman_test), ("kendall", router.kendall_test)):
                statistic, p, how = function(x, y)
                status, answer = self.post(CORRELATION, {"x": x, "y": y, "method": method})
                self.assertEqual(status, 200, answer)
                found = answer["primary_result"]
                self.assertEqual((float(found["correlation_coefficient"]), float(found["p_value"]), found["p_value_method"], found["tied_values"]),
                                 (statistic, p, how["method"], how["tied_values"]))
                # the statistic is the router's number as it stands, and no other number that is close to it
                self.assertEqual(Decimal(found["correlation_coefficient"]), Decimal(repr(statistic)))
                if method == "spearman":
                    self.assertEqual(Decimal(found["r_squared"]), Decimal(repr(statistic)) ** 2)

    def test_where_the_orderings_are_not_listed_no_p_value_is_below_what_the_ties_allow(self):
        # 50 pairs, of which 48 hold one value in both variables, in full agreement: 50 * 49 orderings differ
        column = [1.0] * 48 + [2.0, 3.0]
        for method, name in (("spearman", "t approximation"), ("kendall", "normal approximation with the correction for ties")):
            _, answer = self.post(CORRELATION, {"x": column, "y": column, "method": method})
            found = answer["primary_result"]
            self.assertEqual((float(found["p_value"]), found["p_value_method"]), (2 / (50 * 49), name))
        # without the floor Kendall's approximation is far below it
        self.assertLess(float(stats.kendalltau(column, column, method="asymptotic")[1]), 1e-9)

    def test_kendalls_tau_of_pairs_that_are_tied_in_both_variables(self):
        # tau-b leaves the pairs that are tied in a variable out of its denominator; the route divided by all pairs
        ten = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        for x, y in ((ten, ten), ([1, 1, 2, 2, 3, 3], [1, 1, 2, 3, 2, 3])):
            _, answer = self.post(CORRELATION, {"x": x, "y": y, "method": "kendall"})
            self.assertAlmostEqual(float(answer["primary_result"]["correlation_coefficient"]), float(stats.kendalltau(x, y)[0]), places=12)
        self.assertEqual(float(stats.kendalltau(ten, ten)[0]), 1.0)


@override_settings(**SETTINGS)
class TheThreeRoutesRankAsTheEngineTest(Posts, TestCase):
    """These three routes ranked with a calculator of their own, on the values as they were computed, and the
    documents said so as a limit. They hand the calculator the columns as the engine's rank tests rank them now.
    This test holds the entry and the release notes to what the routes answer."""

    def setUp(self):
        self.entry = " ".join((ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())
        self.notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())

    def test_the_kruskal_wallis_route(self):
        answers = [self.post(KRUSKAL, {"groups": groups})[1]["results"] for groups in (COMPUTED, TENTHS)]
        self.assertEqual([(f"{float(answer['test_statistic']):.3f}", f"{float(answer['p_value']):.3f}") for answer in answers],
                         [("0.245", "0.885")] * 2)
        self.assertAlmostEqual(float(answers[0]["test_statistic"]), float(stats.kruskal(*TENTHS).statistic), places=10)
        # version 1.2.0 ranked the doubles: the test of the values as they were computed is what it answered
        before, in_tenths = stats.kruskal(*COMPUTED), stats.kruskal(*TENTHS)
        self.assertEqual((f"{before.statistic:.2f}", f"{before.pvalue:.3f}", f"{in_tenths.statistic:.3f}", f"{in_tenths.pvalue:.3f}"),
                         ("0.18", "0.914", "0.245", "0.885"))
        self.assertIn("got H = 0.18 (p = 0.914) from its Kruskal-Wallis route and from its engine, and H = 0.245 (p = 0.885) when the "
                      "same values were sent in tenths.", self.entry)
        self.assertIn("Now the routes and the engine answer H = 0.245 (p = 0.885) and U = 10.5 (p = 0.746, exact, given the ties) for "
                      "the values as computed and in tenths.", self.entry)
        self.assertIn("| H = 0.18, p = 0.914; the same values in tenths H = 0.245, p = 0.885 | H = 0.245, p = 0.885 in both units |",
                      self.notes)
        for groups in (COMPUTED, TENTHS):
            result = self.engine(dict(zip("abc", groups)), "kruskal_wallis", declared_independent=True)
            self.assertEqual((f"{result['statistic']:.3f}", f"{result['p_value']:.3f}"), ("0.245", "0.885"))

    def test_the_friedman_route(self):
        answers = [self.post(FRIEDMAN, {"groups": groups})[1]["results"] for groups in (COMPUTED, TENTHS)]
        self.assertEqual(answers[0]["test_statistic"], answers[1]["test_statistic"])
        self.assertEqual(answers[0]["p_value"], answers[1]["p_value"])
        self.assertAlmostEqual(float(answers[0]["test_statistic"]), float(stats.friedmanchisquare(*TENTHS).statistic), places=10)
        self.assertNotAlmostEqual(float(stats.friedmanchisquare(*COMPUTED).statistic), float(stats.friedmanchisquare(*TENTHS).statistic), places=3)
        self.assertNotIn("### Three routes rank values that are equal up to rounding as they were computed",
                         (ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8"))

    def test_the_mann_whitney_route_no_longer_mixes_the_two(self):
        answers = [self.post(MANN_WHITNEY, {"group1": groups[0], "group2": groups[1]})[1]["results"] for groups in (COMPUTED, TENTHS)]
        # its U was of its own ranks and its p-value the engine's; both are of the ranks of the decision now
        self.assertEqual([float(answer["test_statistic"]) for answer in answers], [10.5, 10.5])
        self.assertEqual(answers[0]["p_value"], answers[1]["p_value"])
        self.assertEqual(f"{float(answers[0]['p_value']):.3f}", "0.746")
        self.assertEqual({answer["p_value_method"] for answer in answers}, {"exact, given the ties"})
        # version 1.2.0 ranked the doubles, and took the normal approximation where it found tied values
        before, in_tenths = stats.mannwhitneyu(COMPUTED[0], COMPUTED[1]), stats.mannwhitneyu(TENTHS[0], TENTHS[1])
        self.assertEqual((float(before.statistic), f"{before.pvalue:.3f}", float(in_tenths.statistic), f"{in_tenths.pvalue:.3f}"),
                         (11.0, "0.841", 10.5, "0.753"))
        self.assertIn("Its Mann-Whitney route answered U = 11 with p = 0.841 for the first two of them, and U = 10.5 with p = 0.753 in "
                      "tenths.", self.entry)
        self.assertIn('| U = 11, p = 0.841; in tenths U = 10.5, p = 0.753 | U = 10.5, p = 0.746, "exact, given the ties", in both units |',
                      self.notes)


@override_settings(**SETTINGS)
class WholeNumbersThatOneDoubleHoldsTest(Posts, TestCase):
    BIG, NEXT = 2 ** 53, 2 ** 53 + 1
    REST = [5, 7, 9, 11]

    def refused(self, url, body):
        status, answer = self.post(url, body)
        self.assertEqual((status, answer.get("error")), (400, WHOLE_NUMBERS), answer)

    def test_the_two_numbers_are_one_double(self):
        self.assertNotEqual(self.BIG, self.NEXT)
        self.assertEqual(float(self.BIG), float(self.NEXT))
        self.assertEqual(router.WHOLE_NUMBERS_READ_AS_ONE, WHOLE_NUMBERS)

    def test_in_one_column_they_are_refused_by_every_route_that_asks_guardian_with_the_values_as_sent(self):
        column = [self.BIG, self.NEXT] + self.REST
        self.refused(CHECK, {"data": [column, SIX], "test_type": "welch_t"})
        self.refused(ENGINE, {"data": [column, SIX], "test": "mann_whitney_u", "declared_independent": True})
        self.refused(MANN_WHITNEY, {"group1": column, "group2": SIX})
        self.refused(KRUSKAL, {"groups": [column, SIX, [2, 4, 8, 16, 32, 64]]})
        self.refused(FRIEDMAN, {"groups": [column, SIX, [2, 4, 8, 16, 32, 64]]})
        for method in ("spearman", "kendall"):
            self.refused(CORRELATION, {"x": column, "y": SIX, "method": method})
            self.refused(CORRELATION, {"x": SIX, "y": column, "method": method})

    def test_one_in_each_of_two_groups_is_refused_as_well(self):
        first, second = [self.BIG, 3] + self.REST, [self.NEXT, 2, 4, 6, 8, 10]
        self.refused(CHECK, {"data": [first, second], "test_type": "welch_t"})
        self.refused(ENGINE, {"data": [first, second], "test": "mann_whitney_u", "declared_independent": True})
        self.refused(MANN_WHITNEY, {"group1": first, "group2": second})
        with self.assertRaisesMessage(GuardianInputError, WHOLE_NUMBERS):
            GuardianCore().check([first, second], "welch_t", declared_independent=True)
        # the two variables of a correlation are ranked each by itself: there the two numbers never meet
        status, answer = self.post(CORRELATION, {"x": first, "y": second, "method": "spearman"})
        self.assertEqual(status, 200, answer)

    def test_one_such_number_alone_is_a_number_like_every_other(self):
        column = [self.NEXT, 3] + self.REST
        status, answer = self.post(CHECK, {"data": [column, SIX], "test_type": "mann_whitney_u"})
        self.assertEqual(status, 200, answer)
        status, answer = self.post(CORRELATION, {"x": column, "y": SIX, "method": "spearman"})
        self.assertEqual(status, 200, answer)

    def test_pearsons_correlation_of_the_route_reads_no_ranks_and_refuses_nothing(self):
        status, answer = self.post(CORRELATION, {"x": [self.BIG, self.NEXT] + self.REST, "y": SIX, "method": "pearson"})
        self.assertEqual(status, 200, answer)


class ColumnsOfPandasTest(TestCase):
    A, B = [1.2, 2.3, 3.1, 4.8, 5.5, 6.1], [2.0, 2.9, 4.2, 4.9, 6.3, 6.8]

    def test_categories_are_refused(self):
        categories = pd.Series([1, 2, 3, 1, 2, 3], dtype="category")
        for test, declared in (("welch_t", {"declared_independent": True}), ("pearson", {"declared_independent": True}), ("paired_t", {"matched": True})):
            with self.assertRaisesMessage(GuardianInputError, CATEGORIES):
                GuardianCore().check([categories, self.B], test, **declared)
        self.assertEqual(router.CATEGORIES_NOT_NUMBERS, CATEGORIES)

    def test_row_labels_that_differ_are_refused_where_rows_are_paired(self):
        table = pd.DataFrame({"a": self.A, "b": self.B})
        in_another_order = table["b"].sort_values(ascending=False)
        self.assertEqual(router.ROW_LABELS_DIFFER, ROW_LABELS)
        # declared matched, or a paired test: position i is said to be one unit, and the labels say otherwise
        for declared in ({"matched": True}, {"design": "paired"}):
            with self.assertRaisesMessage(GuardianInputError, ROW_LABELS):
                GuardianCore().check([table["a"], in_another_order], "paired_t", **declared)
        # a correlation pairs rows by position: it is stopped, with the sentence
        report = GuardianCore().check([table["a"], in_another_order], "pearson", declared_independent=True)
        self.assertEqual((report.can_proceed, report.status), (False, "blocked"))
        self.assertIn(ROW_LABELS[0].upper() + ROW_LABELS[1:] + ".", report.notes[0])
        # independent groups are not paired, and the labels decide nothing
        self.assertIs(GuardianCore().check([table["a"], in_another_order], "welch_t", declared_independent=True).can_proceed, True)

    def test_columns_of_one_table_and_a_column_beside_a_list_are_read(self):
        table = pd.DataFrame({"a": self.A, "b": self.B})
        for columns in ([table["a"], table["b"]], [table["a"], self.B], table):
            report = GuardianCore().check(columns, "pearson", declared_independent=True)
            self.assertIs(report.can_proceed, True)


class LinearityIsAnFTestTest(TestCase):
    NAME = "F test of a squared term"

    def test_a_curve_is_found_and_a_line_is_not(self):
        x = np.arange(1.0, 13.0)
        noise = np.array([0.31, -0.42, 0.18, -0.05, 0.44, -0.37, 0.12, -0.26, 0.39, -0.11, 0.07, -0.30])
        bent = GuardianCore().check([x, 0.5 * x * x + noise], "linear_regression", declared_independent=True)
        found = [v for v in bent.violations if v.assumption == "linearity"]
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].test_name, found[0].severity), (self.NAME, "critical"))
        self.assertIs(bent.can_proceed, True)                      # a finding of a check stops no test
        straight = GuardianCore().check([x, 2.0 * x + noise], "linear_regression", declared_independent=True)
        self.assertEqual([v for v in straight.violations if v.assumption == "linearity"], [])
        self.assertIn("linearity", straight.assumptions_checked)

    def test_the_p_value_is_that_of_the_f_test_of_the_squared_term(self):
        rng = np.random.default_rng(8)
        for _ in range(40):
            n = int(rng.integers(6, 30))
            x = rng.normal(0, 1, n)
            y = 1.5 * x + rng.normal(0, 1, n) + (0.4 * x * x if rng.random() < 0.5 else 0.0)
            line, curve = np.column_stack([np.ones(n), x]), np.column_stack([np.ones(n), x, x * x])

            def left(design):
                return float(np.sum((y - design @ np.linalg.lstsq(design, y, rcond=None)[0]) ** 2))
            f = (left(line) - left(curve)) / (left(curve) / (n - 3))
            outcome = router.diag_linearity_of_regression(router.make_context([y, x], declared_independent=True))
            self.assertEqual(outcome.diagnostic, self.NAME)
            self.assertAlmostEqual(outcome.p_value, float(stats.f.sf(f, 1, n - 3)), places=9)
            self.assertAlmostEqual(outcome.statistic, f, places=6)

    def test_on_straight_lines_with_normal_errors_it_gives_an_alarm_in_about_the_share_of_the_level(self):
        rng = np.random.default_rng(20261204)
        alarms = 0
        for _ in range(400):
            n = int(rng.integers(5, 31))
            x = rng.normal(0, 1, n)
            outcome = router.diag_linearity_of_regression(router.make_context([2.0 * x + rng.normal(0, 1, n), x], declared_independent=True))
            alarms += outcome.status.value == "violated"
        # the level is 5%: between 2% and 9% of 400 analyses
        self.assertGreaterEqual(alarms, 8)
        self.assertLessEqual(alarms, 36)

    def test_where_it_cannot_be_made_it_says_so(self):
        x = np.arange(1.0, 13.0)
        two_values = np.array([0.0, 1.0] * 6)
        # the outcome first, then the predictor: a predictor of two values has no curve to show
        report = GuardianCore().check([2.0 * two_values + np.sin(x), two_values], "linear_regression", declared_independent=True)
        self.assertIn(("linearity", "heavily_tied"), [(entry["assumption"], entry["reason"]) for entry in report.not_evaluable])
        self.assertEqual(router.curvature_test(2.0 * x[:3], [x[:3]]), None)

    def test_a_regression_with_two_predictors_is_assessed_for_both(self):
        rng = np.random.default_rng(5)
        x_1, x_2 = rng.normal(0, 1, 30), rng.normal(0, 1, 30)
        decision = router.route("linear_regression", router.make_context([x_1 + x_2 + rng.normal(0, 1, 30), x_1, x_2], declared_independent=True))
        self.assertNotIn("linearity", decision.not_checked)
        # a curve in the second predictor alone is found
        bent = router.diag_linearity_of_regression(router.make_context([x_1 + 2.0 * x_2 * x_2 + rng.normal(0, 0.3, 30), x_1, x_2], declared_independent=True))
        self.assertEqual((bent.status.value, bent.severity, bent.details["df"]), ("violated", "critical", [2, 25]))

    def test_for_pearsons_correlation_each_variable_is_fitted_on_the_other_and_the_level_is_shared(self):
        rng = np.random.default_rng(6)
        x = rng.normal(0, 1, 20)
        y = x + 0.6 * x * x + rng.normal(0, 0.5, 20)

        def p_of_the_squared_term(outcome, predictor):
            line, curve = np.column_stack([np.ones(20), predictor]), np.column_stack([np.ones(20), predictor, predictor * predictor])
            left = [float(np.sum((outcome - design @ np.linalg.lstsq(design, outcome, rcond=None)[0]) ** 2)) for design in (line, curve)]
            return float(stats.f.sf((left[0] - left[1]) / (left[1] / 17), 1, 17))
        expected = min(1.0, 2 * min(p_of_the_squared_term(y, x), p_of_the_squared_term(x, y)))
        for columns in ([x, y], [y, x]):
            outcome = router.diag_linearity_of_two_variables(router.make_context(columns, declared_independent=True))
            self.assertAlmostEqual(outcome.p_value, expected, places=9)
            self.assertEqual(outcome.diagnostic, self.NAME)


class TheReleaseNotesTest(TestCase):
    """The sentences of the release notes on the three rules, each held to the code."""

    def setUp(self):
        self.notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())

    def test_values_that_are_equal_up_to_rounding(self):
        for needed in ("## A rank test reads a value as it is written with 12 significant digits",
                       "A value is ranked as it is written with 12 significant digits.",
                       "Two values that are written alike with 12 significant digits are one rank."):
            self.assertIn(needed, self.notes)
        self.assertNotIn("A value is one rank with another when it lies within one part in 10^12 of it.", self.notes)
        self.assertEqual(router.RELATIVE_TOLERANCE, 1e-12)
        values = lambda *column: len(set(router.as_ranked(list(column))[0].tolist()))                    # noqa: E731
        # written with 12 significant digits, 1.000000000004 is 1.00000000000 and 1.000000000006 is 1.00000000001
        self.assertEqual((values(1.0, 1.0 + 4e-12), values(1.0, 1.0 + 6e-12)), (1, 2))
        self.assertEqual((values(9.0, 9.0 + 4e-12), values(9.0, 9.0 + 6e-12)), (1, 2))
        # never coarser than whole numbers: two times in whole milliseconds are two values
        self.assertEqual(values(1733312345678.0, 1733312345679.0), 2)

    def test_the_whole_numbers_and_the_two_refusals_for_pandas(self):
        for needed in ('400: "' + WHOLE_NUMBERS + '"', '"' + CATEGORIES + '"', '"' + ROW_LABELS + '"',
                       "One such number alone is rounded like every other number, and is read.",
                       "there two such numbers are still read as one value."):
            self.assertIn(needed, self.notes)

    def test_linearity(self):
        for needed in ("## Linearity is tested with an F test", "The check is an F test of the squared term now.",
                       "A finding is a warning, and critical below a tenth of the level."):
            self.assertIn(needed, self.notes)
        self.assertEqual(router.DEFAULT_POLICY.normality_critical_divisor, 10)
        self.assertEqual(router.LINEARITY_CHECK, "F test of a squared term")
