"""The values of a request are read in one place: the gate of Guardian's router.

Until version 1.3.0 a route turned what a request held into numbers with numpy before Guardian saw
it. A number written as text was parsed ("1.5", and also "1_000" as a thousand and "nan" as a
missing value), and True and False were read as 1 and 0, so that a mask sent in the place of the
measurements was tested as measurements. The gate reads numbers and missing values and refuses
everything else in a sentence that says what to send. The routes that ask Guardian hand it the
values as they were sent: the groups of a test, a table of counts, the matrix of the genomics
routes, the conditions of a test whose route asks Guardian before it computes. A number of the request that is too large for double precision is refused as well, where
it ended in a server error.
"""
import json

from django.test import Client, TestCase, override_settings
from django.urls import resolve
from scipy import stats

from tests.test_every_route_is_sorted import ASKS_GUARDIAN

SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "read-by-the-gate"}})
A = [9.1, 10.4, 8.7, 11.2, 9.9, 10.8]
B = [10.9, 12.3, 9.5, 13.1, 11.0, 12.6]
C = [9.6, 11.8, 9.9, 12.7, 10.2, 11.5]          # a third condition, for a test of three
SAMPLES = ["x"] * 6 + ["y"] * 6
TEXT = "the data hold text, not numbers; send every value as a number"
TRUE_OR_FALSE = "the data hold True and False, not numbers; for a binary outcome send the table of counts"
NOT_NUMBERS = {
    "numbers written as texts": ([str(value) for value in A], TEXT),
    "a word among numbers": ([9.1, "high"] + A[2:], TEXT),
    "a text that Python reads as a thousand": ([9.1, "1_000"] + A[2:], TEXT),
    "the word nan, which numpy reads as a missing value": ([9.1, "nan"] + A[2:], TEXT),
    "True and False": ([True, False, True, True, False, True], TRUE_OR_FALSE),
    "one True among numbers": ([9.1, True] + A[2:], TRUE_OR_FALSE),
}
TABLE = [[12, 5], [3, 9]]
NOT_A_TABLE_OF_NUMBERS = {
    "counts written as texts": [["12", "5"], ["3", "9"]],
    "True and False": [[True, False], [True, True]],
    "a word in a cell": [[12, "few"], [3, 9]],
}
# The routes of the first list whose request holds no values, and what they read instead.
READ_FROM_A_FILE = {
    "api/v1/verify/analyze/": "the files of a manuscript",
    "api/v1/verify/bundle/": "the files of a manuscript",
    "api/v1/verify/report/<uuid:run_id>/": "a stored report",
}
BEYOND_A_DOUBLE = "1" + "0" * 400
# The route of a test on a table of counts that puts its request to Guardian before it computes, and
# the names under which it reads its table.
ROUTES_OF_A_TABLE = {"/api/v1/categorical/fishers/": ("table", "contingency_table")}
NOT_A_LEVEL = "alpha must be a number strictly between 0 and 1"


def requests_with(column):
    """Every way in which a request hands the values of a test or of a matrix to a route that asks
    Guardian: the address, and the body with `column` as the first group, as the one column, or as
    the first half of the first row."""
    check = {"test_type": "welch_t", "data": [column, B], "declared_independent": True, "outcome_type": "continuous"}
    matrix = {"expression_matrix": [column + B, A + B], "sample_groups": SAMPLES, "declared_independent": True, "input_scale": "linear"}
    return {
        "the check, groups in a list": ("/api/guardian/check/", check),
        "the check, groups by name": ("/api/guardian/check/", dict(check, data={"a": column, "b": B})),
        "the export as JSON": ("/api/guardian/export/json/", check),
        "the export as PDF": ("/api/guardian/export/pdf/", check),
        "the engine": ("/api/v1/autonomous/cascade/", {"test": "welch_t", "data": {"a": column, "b": B}, "declared_independent": True,
                                                        "outcome_type": "continuous"}),
        "the normality check": ("/api/guardian/validate/normality/", {"data": column}),
        "the far values of a column": ("/api/guardian/detect/outliers/", {"data": column}),
        "differential expression": ("/api/v1/genomics/differential-expression/", matrix),
        "the volcano plot": ("/api/v1/genomics/volcano-plot/", matrix),
        # a route of a test that puts its request to Guardian before it computes
        "the Friedman test, one list per condition": ("/api/v1/nonparametric/friedman/", {"groups": [column, B, C]}),
        "the Friedman test, one row per subject": ("/api/v1/nonparametric/friedman/", {"measurements": [list(row) for row in zip(column, B, C)]}),
        "the Mann-Whitney test, the first group": ("/api/v1/nonparametric/mann-whitney/", {"group1": column, "group2": B}),
        "the Mann-Whitney test, the second group": ("/api/v1/nonparametric/mann-whitney/", {"group1": B, "group2": column}),
        "the Kruskal-Wallis test, groups in a list": ("/api/v1/nonparametric/kruskal-wallis/", {"groups": [column, B, C]}),
        "the Kruskal-Wallis test, groups by name": ("/api/v1/nonparametric/kruskal-wallis/", {"groups": {"a": B, "b": column, "c": C}}),
        "the Wilcoxon test, two columns": ("/api/v1/nonparametric/wilcoxon/", {"x": column, "y": B}),
        "the Wilcoxon test, one column": ("/api/v1/nonparametric/wilcoxon/", {"x": column}),
        "the sign test, two columns": ("/api/v1/nonparametric/sign/", {"x": B, "y": column}),
        "the sign test, one column": ("/api/v1/nonparametric/sign/", {"x": column}),
    }


class AnErrorIsAnAnswer(Client):
    """An error that a route lets out is the answer with status 500 that a caller would get, and
    the test fails on the status. The test client of Django would raise the error in the test."""

    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


class Posts:
    client_class = AnErrorIsAnAnswer

    def post(self, url, body):
        text = body if isinstance(body, str) else json.dumps(body)
        return self.client.post(url, data=text, content_type="application/json")

    def says(self, response, sentence, about):
        """Status 400 with this sentence. The status is looked at first: an answer with status 500
        need not hold a sentence, and the test must fail on the status and not end in an error."""
        self.assertEqual(response.status_code, 400, (about, response.content[:300]))
        self.assertEqual(response.json()["error"], sentence, about)

    def refused(self, response, sentence, about):
        self.says(response, sentence, about)
        self.assertEqual(response.json()["error_type"], "GuardianInputError", about)


@override_settings(**SETTINGS)
class TheValuesOfARequestTest(Posts, TestCase):
    def test_what_is_not_a_number_is_refused_in_the_sentence_of_the_gate(self):
        for kind, (column, sentence) in NOT_NUMBERS.items():
            for way, (url, body) in requests_with(column).items():
                self.refused(self.post(url, body), sentence, (kind, way))

    def test_the_same_requests_with_numbers_are_answered(self):
        # so that a refusal above is one of the values, and not of a request that is wrong in itself
        for way, (url, body) in requests_with(A).items():
            self.assertEqual(self.post(url, body).status_code, 200, way)

    def test_a_missing_value_is_a_missing_value(self):
        column = [9.1, None] + A[2:]
        left = [9.1] + A[2:]
        welch = stats.ttest_ind(left, B, equal_var=False).pvalue
        sent = requests_with(column)
        for way in ("the check, groups in a list", "the check, groups by name", "the export as JSON", "the export as PDF"):
            self.assertEqual(self.post(*sent[way]).status_code, 200, way)
        engine = self.post(*sent["the engine"]).json()
        self.assertEqual(engine["final_test"], "welch_t")
        self.assertAlmostEqual(engine["result"]["p_value"], welch, places=12)
        normality = self.post(*sent["the normality check"]).json()
        self.assertEqual((normality["n"], normality["missing_removed"]), (5, 1))
        for way in ("differential expression", "the volcano plot"):
            answer = self.post(*sent[way])
            self.assertEqual((answer.status_code, answer.json()["summary"]["n_tested"]), (200, 2), way)
        gene = self.post(*sent["differential expression"]).json()["gene_results"][0]
        self.assertAlmostEqual(gene["raw_p_value"], welch, places=12)
        # The far values of a column are found by its quartiles and by a z-score. Both are undefined
        # when a value is missing, so the column is refused and not reported as without far values.
        self.refused(self.post(*sent["the far values of a column"]), "the data hold a missing or an infinite value; remove it first",
                     "the far values of a column")
        for way, sizes in (("the Mann-Whitney test, the first group", [5, 6]), ("the Mann-Whitney test, the second group", [6, 5])):
            answer = self.post(*sent[way])
            self.assertEqual(answer.status_code, 200, way)
            self.assertEqual(answer.json()["results"]["sample_sizes"], sizes, way)
            self.assertAlmostEqual(float(answer.json()["results"]["p_value"]), stats.mannwhitneyu(left, B, method="exact").pvalue, places=12)
        for way, sizes in (("the Kruskal-Wallis test, groups in a list", [5, 6, 6]), ("the Kruskal-Wallis test, groups by name", [6, 5, 6])):
            answer = self.post(*sent[way])
            self.assertEqual(answer.status_code, 200, way)
            self.assertEqual(answer.json()["results"]["sample_sizes"], sizes, way)
            self.assertAlmostEqual(float(answer.json()["results"]["p_value"]), stats.kruskal(left, B, C).pvalue, places=12)
        # The signed-rank test and the sign test compare the two values of one unit: the pair with the missing value
        # is left out. Sent one column, they leave the missing value out of it.
        pairs_left = [a - b for a, b in zip(left, B[:1] + B[2:])]
        for way, note, p in (
                ("the Wilcoxon test, two columns", "1 unit(s) with a missing value were removed", stats.wilcoxon(pairs_left, method="exact").pvalue),
                ("the Wilcoxon test, one column", "1 missing value(s) were removed from group 1", stats.wilcoxon(left, method="exact").pvalue),
                ("the sign test, two columns", "1 unit(s) with a missing value were removed",
                 stats.binomtest(sum(d > 0 for d in pairs_left), len(pairs_left), 0.5).pvalue),
                ("the sign test, one column", "1 missing value(s) were removed from group 1",
                 stats.binomtest(sum(v > 0 for v in left), len(left), 0.5).pvalue)):
            answer = self.post(*sent[way])
            self.assertEqual(answer.status_code, 200, way)
            self.assertEqual(answer.json()["guardian"]["notes"][0], note, way)
            self.assertAlmostEqual(float(answer.json()["results"]["p_value"]), float(p), places=12, msg=way)
        # The Friedman test compares one subject under every condition: the subject with the missing value is left out.
        for way in ("the Friedman test, one list per condition", "the Friedman test, one row per subject"):
            answer = self.post(*sent[way])
            self.assertEqual(answer.status_code, 200, way)
            self.assertEqual((answer.json()["read"]["subjects"], answer.json()["guardian"]["notes"]),
                             (5, ["1 unit(s) with a missing value were removed"]), way)
            self.assertAlmostEqual(float(answer.json()["results"]["p_value"]), stats.friedmanchisquare(left, B[:1] + B[2:], C[:1] + C[2:]).pvalue, places=12)

    def test_the_service_of_the_matrix_reads_by_the_gate_when_it_is_called_without_the_route(self):
        from core.guardian.guardian_core import GuardianInputError
        from core.services.genomics.differential_expression import DifferentialExpressionService

        for kind, (column, sentence) in NOT_NUMBERS.items():
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(GuardianInputError, sentence):
                    DifferentialExpressionService(input_scale="linear").analyze(
                        [column + B, A + B], ["first", "second"], SAMPLES, declared_independent=True)
        result = DifferentialExpressionService(input_scale="linear").analyze(
            [A + B, B + A], ["first", "second"], SAMPLES, declared_independent=True)
        self.assertEqual(result.to_dict()["summary"]["n_tested"], 2)

    def test_a_matrix_with_rows_of_unequal_length_gets_the_sentence_of_the_route(self):
        for way in ("differential expression", "the volcano plot"):
            url, body = requests_with(A)[way]
            self.says(self.post(url, dict(body, expression_matrix=[A + B, A])),
                      "expression_matrix must be rows of numbers of equal length", way)

    def test_what_is_no_table_gets_the_sentence_of_the_route(self):
        """The gate has a sentence of its own for rows of unequal length, for a mapping and for a
        row that is no list. The route answers each with its one sentence, which names the field."""
        no_table = {"a mapping": {"g1": A + B, "g2": A + B}, "a row that is a number": [A + B, 3],
                    "a row that is a text": [A + B, "abc"], "a value that is a list": [A + B, [[1.0]] + (A + B)[1:]]}
        for way in ("differential expression", "the volcano plot"):
            url, body = requests_with(A)[way]
            for name, matrix in no_table.items():
                self.says(self.post(url, dict(body, expression_matrix=matrix)),
                          "expression_matrix must be rows of numbers of equal length", (way, name))

    def test_every_route_that_asks_guardian_is_sent_such_values_here(self):
        sent = {resolve(url).route for url, _body in requests_with(A).values()}
        # a route that takes a table of counts and no groups is sent its tables by TheTableOfARequestTest
        of_a_table = {resolve(url).route for url in ROUTES_OF_A_TABLE}
        self.assertFalse(sent & of_a_table)
        self.assertEqual(sent | of_a_table | set(READ_FROM_A_FILE) | {"api/v1/autonomous/query/"}, ASKS_GUARDIAN)
        self.assertFalse((sent | of_a_table) & (set(READ_FROM_A_FILE) | {"api/v1/autonomous/query/"}))

    def test_the_question_route_reads_such_a_column_as_categories(self):
        # The route is given rows. pandas says which columns are numbers; a column of texts or of
        # True and False is a column of categories to it, and is never tested as measurements.
        def asked(first, second):
            rows = [{"group": label, "value": value} for label, values in (("a", first), ("b", second)) for value in values]
            answer = self.post("/api/v1/autonomous/query/", {"query": "What do the data say?", "data": rows})
            self.assertEqual(answer.status_code, 200, answer.content[:300])
            return answer.json()["cascade_result"]

        self.assertEqual(asked(A, B)["final_test"], "welch_t")
        # a column of texts, or of numbers with a True among them, holds no measurements: nothing is tested
        self.assertIsNone(asked([str(value) for value in A], [str(value) for value in B]))
        self.assertIsNone(asked([9.1, True] + A[2:], B))
        # two columns of two categories each: the table of their counts is tested
        masks = asked([True, False, True, True, False, True], [False, False, True, False, False, False])
        self.assertEqual(masks["final_test"], "fisher_exact")
        self.assertAlmostEqual(masks["result"]["p_value"], stats.fisher_exact([[4, 2], [1, 5]])[1], places=12)


@override_settings(**SETTINGS)
class TheTableOfARequestTest(Posts, TestCase):
    SENTENCE = "the table cannot be read as a rectangle of numbers"
    # A page may send the labels of the rows and of the columns beside the table. They are texts, and no values.
    LABELS = {"categories1": ["exposed", "not exposed"], "categories2": ["ill", "well"]}

    def _sent(self, test, data):
        return {
            "the check": ("/api/guardian/check/", {"test_type": test, "data": data}),
            "the export as JSON": ("/api/guardian/export/json/", {"test_type": test, "data": data}),
            "the engine": ("/api/v1/autonomous/cascade/", {"test": test, "data": data}),
        }

    def test_a_table_that_does_not_hold_numbers_is_refused(self):
        for kind, table in NOT_A_TABLE_OF_NUMBERS.items():
            for test in ("chi_square_independence", "fisher_exact"):
                for data in ({"observed": table}, {"table": table}, [table], dict(self.LABELS, observed=table)):
                    for way, (url, body) in self._sent(test, data).items():
                        self.refused(self.post(url, body), self.SENTENCE, (kind, test, way, type(data).__name__))

    def test_a_route_of_a_test_on_a_table_reads_its_table_by_the_gate(self):
        """True and False were read as the counts 1 and 0, and a count written as a text ended the request with status 500."""
        wrong_counts = {
            "a negative count": ([[12, -5], [3, 9]], "a contingency table must be 2-D, at least 2 x 2, finite and non-negative"),
            "a missing count": ([[12, None], [3, 9]], "a contingency table must be 2-D, at least 2 x 2, finite and non-negative"),
            "a count that is not whole": ([[12.5, 5], [3, 9]], "a contingency table holds counts; these values are not whole numbers "
                                                              "(percentages and means cannot be tested this way)"),
        }
        for url, names in ROUTES_OF_A_TABLE.items():
            for name in names:
                for kind, table in NOT_A_TABLE_OF_NUMBERS.items():
                    self.refused(self.post(url, {name: table}), self.SENTENCE, (url, name, kind))
                for kind, (table, sentence) in wrong_counts.items():
                    self.refused(self.post(url, {name: table}), sentence, (url, name, kind))
                answer = self.post(url, {name: TABLE})
                self.assertEqual(answer.status_code, 200, (url, name))
                self.assertAlmostEqual(float(answer.json()["results"]["p_value"]), stats.fisher_exact(TABLE)[1], places=12)

    def test_the_same_table_of_counts_is_tested(self):
        # Fisher's exact test of the 2 x 2 table, and the chi-square test of a table with three columns. The
        # chi-square test of a 2 x 2 table has two methods, with and without the continuity correction; which of
        # them an answer holds is not what this test is about, and it is not held here.
        wide = [[12, 5, 7], [3, 9, 8]]
        for test, table, p_value in (("fisher_exact", TABLE, stats.fisher_exact(TABLE)[1]),
                                     ("chi_square_independence", wide, stats.chi2_contingency(wide)[1])):
            sent_as = [{"observed": table}, {"table": table}, [table]]
            if table is TABLE:
                sent_as.append(dict(self.LABELS, observed=table))
            for data in sent_as:
                sent = self._sent(test, data)
                self.assertEqual(self.post(*sent["the check"]).status_code, 200, test)
                engine = self.post(*sent["the engine"]).json()
                self.assertEqual(engine["final_test"], test)
                self.assertAlmostEqual(engine["result"]["p_value"], p_value, places=12)

    def test_what_is_wrong_with_the_counts_is_said_by_the_router(self):
        wrong = {
            "a negative count": ([[12, -5], [3, 9]], "a contingency table must be 2-D, at least 2 x 2, finite and non-negative"),
            "a missing count": ([[12, None], [3, 9]], "a contingency table must be 2-D, at least 2 x 2, finite and non-negative"),
            "a count that is not whole": ([[12.5, 5], [3, 9]], "a contingency table holds counts; these values are not whole numbers "
                                                              "(percentages and means cannot be tested this way)"),
        }
        for kind, (table, sentence) in wrong.items():
            for way, (url, body) in self._sent("chi_square_independence", {"observed": table}).items():
                self.refused(self.post(url, body), sentence, (kind, way))

    def test_two_columns_of_labels_are_still_counted_into_their_table(self):
        # Labels are not measurements: texts, codes and True or False all name categories. A column
        # that carries the name of a key of a table ("counts", "observed") is still a column.
        answers = ["y", "n", "y", "y", "n", "n", "y", "n", "y", "y", "n", "y"]
        arms = ["t", "c", "t", "t", "c", "c", "c", "c", "t", "t", "c", "t"]
        table = [[sum(1 for a, arm in zip(answers, arms) if (a, arm) == (answer, group)) for group in ("c", "t")] for answer in ("n", "y")]
        self.assertEqual(table, [[5, 0], [1, 6]])
        fisher = stats.fisher_exact(table)[1]
        codes = [1 if answer == "y" else 0 for answer in answers]
        for name, first in (("answer", answers), ("counts", answers), ("counts", codes), ("observed", codes),
                            ("answer", [answer == "y" for answer in answers])):
            engine = self.post("/api/v1/autonomous/cascade/", {"test": "fisher_exact", "data": {name: first, "arm": arms}})
            self.assertEqual(engine.status_code, 200, (name, engine.content[:300]))
            self.assertEqual(engine.json()["final_test"], "fisher_exact")
            self.assertAlmostEqual(engine.json()["result"]["p_value"], fisher, places=12)


@override_settings(**SETTINGS)
class TheLevelOfARequestTest(Posts, TestCase):
    """A route of a test that asks Guardian reads the level as the check reads it: a number strictly
    between 0 and 1. A null, a word or a list in its place ended the request to two of these routes
    with status 500: the code that renames the fields of a request met it before Guardian did."""

    NOT_LEVELS = {"a null": None, "a word": "abc", "a number written as a text": "0.05", "true": True, "a list": [0.05],
                  "zero": 0, "one": 1, "five": 5, "a negative number": -0.05}

    def _sent(self):
        return {
            "the check": ("/api/guardian/check/", {"test_type": "welch_t", "data": [A, B], "declared_independent": True, "outcome_type": "continuous"}),
            "the Friedman test": ("/api/v1/nonparametric/friedman/", {"groups": [A, B, C]}),
            "the Mann-Whitney test": ("/api/v1/nonparametric/mann-whitney/", {"group1": A, "group2": B}),
            "the Kruskal-Wallis test": ("/api/v1/nonparametric/kruskal-wallis/", {"groups": [A, B, C]}),
            "the Wilcoxon test": ("/api/v1/nonparametric/wilcoxon/", {"x": A, "y": B}),
            "the sign test": ("/api/v1/nonparametric/sign/", {"x": A, "y": B}),
            "Fisher's exact test": ("/api/v1/categorical/fishers/", {"table": TABLE}),
        }

    def test_what_is_no_level_is_refused_in_the_sentence_of_the_check(self):
        for way, (url, body) in self._sent().items():
            for kind, alpha in self.NOT_LEVELS.items():
                self.refused(self.post(url, dict(body, alpha=alpha)), NOT_A_LEVEL, (way, kind))
            # a whole number of 401 digits, which float() refuses with an OverflowError
            text = json.dumps(dict(body, alpha=0.5))
            self.assertEqual(text.count('"alpha": 0.5'), 1)
            self.refused(self.post(url, text.replace('"alpha": 0.5', f'"alpha": {BEYOND_A_DOUBLE}')), NOT_A_LEVEL, (way, "beyond a double"))

    def test_the_same_requests_at_a_level_are_answered(self):
        for way, (url, body) in self._sent().items():
            for alpha in (0.05, 0.01, 0.5):
                self.assertEqual(self.post(url, dict(body, alpha=alpha)).status_code, 200, (way, alpha))
            self.assertEqual(self.post(url, body).status_code, 200, way)

    def test_the_code_that_renames_the_fields_refuses_such_a_level_itself(self):
        """It runs before a route reads its request. Passing such a level over would leave it to each route, and a route
        that does not read the level would take it without a word."""
        from api.v1.parameter_adapter import parameter_adapter
        from core.guardian.guardian_core import GuardianInputError

        for kind in ("categorical", "nonparametric", "ttest", "correlation"):
            for alpha in (None, "abc", [0.05], int(BEYOND_A_DOUBLE)):
                with self.assertRaises(GuardianInputError) as refused:
                    parameter_adapter.adapt_parameters(kind, {"alpha": alpha})
                self.assertEqual(str(refused.exception), NOT_A_LEVEL, (kind, alpha if alpha is None or isinstance(alpha, (str, list)) else "401 digits"))
            # a level that is a number is passed on with the confidence level that belongs to it
            adapted = parameter_adapter.adapt_parameters(kind, {"alpha": 0.01})
            self.assertEqual((adapted["alpha"], adapted["confidence_level"]), (0.01, "99.0"), kind)
            self.assertNotIn("confidence_level", parameter_adapter.adapt_parameters(kind, {}), kind)

    def test_every_route_of_a_test_that_asks_guardian_is_sent_a_level_here(self):
        # the routes of the list that compute a test from the values or the table of a request, and take a level with it
        of_a_test = {resolve(url).route for url, _body in self._sent().values()}
        others = {
            "api/guardian/detect/outliers/", "api/guardian/validate/normality/", "api/guardian/export/json/", "api/guardian/export/pdf/",
            "api/v1/autonomous/cascade/", "api/v1/autonomous/query/", "api/v1/genomics/differential-expression/",
            "api/v1/genomics/volcano-plot/",
        }
        self.assertEqual(of_a_test | others | set(READ_FROM_A_FILE), ASKS_GUARDIAN)
        self.assertFalse(of_a_test & others)


@override_settings(**SETTINGS)
class ANumberBeyondDoublePrecisionTest(Posts, TestCase):
    """A whole number of 401 digits is a number to JSON and to Python, and float() refuses it with an
    OverflowError. Each route answers it as a request that cannot be read."""

    def _with(self, body, name):
        text = json.dumps(dict(body, **{name: 0.5}))
        self.assertEqual(text.count(f'"{name}": 0.5'), 1)
        return text.replace(f'"{name}": 0.5', f'"{name}": {BEYOND_A_DOUBLE}')

    def test_alpha(self):
        sent = requests_with(A)
        expected = {
            "the check, groups in a list": "alpha must be a number strictly between 0 and 1",
            "the export as JSON": "alpha must be a number strictly between 0 and 1",
            "the engine": '"alpha" must be a number between 0 and 1',
            "differential expression": '"alpha" must be a number',
            "the volcano plot": '"alpha" must be a number',
        }
        for way, sentence in expected.items():
            url, body = sent[way]
            self.says(self.post(url, self._with(body, "alpha")), sentence, way)

    def test_the_null_value_and_the_threshold_of_the_fold_change(self):
        check = {"test_type": "one_sample_t", "data": [A], "outcome_type": "continuous"}
        self.says(self.post("/api/guardian/check/", self._with(check, "mu0")), "the null value (mu0) must be a finite number", "the check")
        for way in ("differential expression", "the volcano plot"):
            url, body = requests_with(A)[way]
            self.says(self.post(url, self._with(body, "log2fc_threshold")), '"log2fc_threshold" must be a number', way)
