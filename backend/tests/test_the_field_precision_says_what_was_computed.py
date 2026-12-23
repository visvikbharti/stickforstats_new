"""The field "precision" of an answer says how the numbers of that answer were computed.

The field read "50 decimal places" in the answers of the categorical, the non-parametric, the power and the
descriptive routes, also where the p-value beside it is read from a distribution of SciPy in double precision. Each
route now has the text that is true of it (core/precision_of_an_answer.py), and this test holds each route to its
text, by a request.

It also looks at the numbers themselves. A number that the server computed with 50 digits is answered as a text
of more than 17 significant digits; a number that was a double first has 17 at most. So a route whose text says
"p-value in double precision" must answer a p-value of 17 digits at most, a route whose text is "50 decimal places"
must answer its p-value or its power with more, and a route whose text is "double precision" must answer no number
with more.
"""
import re

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from core import precision_of_an_answer as texts

G1 = [5.1, 4.9, 6.2, 5.8, 6.0, 5.5, 5.3, 6.7]
G2 = [6.9, 7.2, 6.8, 7.9, 7.1, 6.5, 7.7, 8.0]
G3 = [8.1, 7.4, 9.0, 8.8, 7.9, 8.3, 9.4, 8.6]
ROWS = [list(row) for row in zip(G1, G2, G3)]
TABLE = [[12, 5], [7, 15]]
COVARIATE = [2.0, 2.4, 3.1, 2.8, 3.0, 2.2, 2.6, 3.3, 3.5, 3.9, 3.2, 4.4, 3.7, 3.0, 4.1, 4.6, 4.9, 4.0, 5.2, 5.0, 4.3, 4.7,
             5.6, 5.1]

#: route -> (request, the text of its field)
ROUTES = {
    "categorical/chi-square/independence/": ({"contingency_table": TABLE}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "categorical/chi-square/goodness/": ({"observed": [18, 22, 30, 30]}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "categorical/fishers/": ({"table": [[8, 2], [1, 5]]}, texts.FIFTY_DIGITS),
    "categorical/mcnemar/": ({"table": [[10, 15], [5, 20]]}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "categorical/cochran-q/": (
        {"data": [[1, 0, 1], [1, 1, 0], [0, 0, 1], [1, 1, 1], [1, 0, 0], [0, 1, 1], [1, 0, 1], [1, 1, 0]]},
        texts.STATISTIC_DECIMAL_P_DOUBLE,
    ),
    "categorical/g-test/": ({"observed": TABLE}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "categorical/binomial/": ({"successes": 7, "n": 20, "p": 0.5}, texts.BINOMIAL),
    "categorical/multinomial/": ({"observed": [18, 22, 30, 30]}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "categorical/effect-sizes/": ({"contingency_table": TABLE}, texts.EFFECT_SIZES_OF_A_TABLE),
    "nonparametric/mann-whitney/": ({"group1": G1, "group2": G2}, texts.RANK_TEST_OF_THE_ROUTER),
    "nonparametric/wilcoxon/": ({"x": G1, "y": G2}, texts.RANK_TEST_OF_THE_ROUTER),
    "nonparametric/kruskal-wallis/": ({"groups": [G1, G2, G3]}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "nonparametric/friedman/": ({"measurements": ROWS}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "nonparametric/sign/": ({"x": G1, "y": G2}, texts.DOUBLE),
    "nonparametric/mood/": ({"groups": [G1, G2, G3]}, texts.DOUBLE),
    "nonparametric/jonckheere/": ({"groups": [G1, G2, G3]}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "nonparametric/page/": ({"data": ROWS}, texts.STATISTIC_DECIMAL_P_DOUBLE),
    "nonparametric/post-hoc/": ({"groups": [G1, G2, G3], "test_type": "dunn"}, texts.DOUBLE),
    "nonparametric/effect-sizes/": (
        {"test_type": "mann_whitney", "data": {"group1": G1, "group2": G2}}, texts.FIFTY_DIGITS,
    ),
    "power/t-test/": ({"effect_size": 0.5, "sample_size": 64}, texts.FIFTY_DIGITS),
    "power/sample-size/t-test/": ({"effect_size": 0.5}, texts.FIFTY_DIGITS),
    "power/effect-size/t-test/": ({"sample_size": 64}, texts.FIFTY_DIGITS),
    "power/sample-size/chi-square/": ({"effect_size": 0.3, "df": 2}, texts.FIFTY_DIGITS),
    "power/sample-size/anova/": ({"effect_size": 0.25, "groups": 3}, texts.FIFTY_DIGITS),
    "power/sample-size/correlation/": ({"effect_size": 0.3}, texts.FIFTY_DIGITS),
    "power/anova/": ({"effect_size": 0.25, "groups": 3, "n_per_group": 30}, texts.FIFTY_DIGITS),
    "power/correlation/": ({"effect_size": 0.3, "sample_size": 80}, texts.FIFTY_DIGITS),
    "power/chi-square/": ({"effect_size": 0.3, "df": 2, "sample_size": 100}, texts.FIFTY_DIGITS),
    "power/curves/": (
        {"test_type": "t-test", "effect_sizes": [0.3, 0.5], "sample_sizes": [20, 40]},
        texts.FIFTY_DIGITS_GIVEN_AS_DOUBLES,
    ),
    "power/allocation/": (
        {"total_sample_size": 100, "group_costs": [1, 2], "group_variances": [1, 1.5]},
        texts.FIFTY_DIGITS_GIVEN_AS_DOUBLES,
    ),
    "power/sensitivity/": (
        {"test_type": "t-test", "base_params": {"effect_size": 0.5, "sample_size": 64, "alpha": 0.05},
         "vary_param": "effect_size", "vary_range": [0.2, 0.8], "n_points": 3},
        texts.FIFTY_DIGITS_GIVEN_AS_DOUBLES,
    ),
    "power/report/": (
        {"test_type": "t-test", "params": {"effect_size": 0.5, "sample_size": 64, "alpha": 0.05}}, texts.FIFTY_DIGITS,
    ),
    "stats/descriptive/": ({"data": G1}, texts.DESCRIPTIVE),
}

A_NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")


def significant_digits(text):
    return len(re.split("[eE]", text.lstrip("-"))[0].replace(".", "").lstrip("0"))


def numbers_given_as_text(value, path=""):
    """Every number of an answer that is given as a text: (where it stands, its significant digits)."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from numbers_given_as_text(inner, f"{path}/{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from numbers_given_as_text(inner, f"{path}/{index}")
    elif isinstance(value, str) and A_NUMBER.match(value):
        yield path, significant_digits(value)


class EveryRouteHasItsTextTest(SimpleTestCase):
    databases = "__all__"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        client = APIClient()
        cls.answers = {}
        for route, (body, _text) in ROUTES.items():
            response = client.post("/api/v1/" + route, body, format="json", secure=True)
            cls.answers[route] = (response.status_code, response.json())

    def test_every_route_answers(self):
        self.assertEqual({route: status for route, (status, _a) in self.answers.items() if status != 200}, {})

    def test_the_field_holds_the_text_of_its_route(self):
        wrong = {route: answer.get("precision") for route, (_s, answer) in self.answers.items()
                 if answer.get("precision") != ROUTES[route][1]}
        self.assertEqual(wrong, {})

    def test_where_the_answer_has_the_field_a_second_time_it_holds_the_same_text(self):
        for route, (_s, answer) in self.answers.items():
            metadata = answer.get("metadata")
            if isinstance(metadata, dict) and "precision" in metadata:
                self.assertEqual(metadata["precision"], ROUTES[route][1], route)

    def test_the_info_of_the_power_routes_and_the_two_other_routes(self):
        client = APIClient()
        info = client.get("/api/v1/power/info/", secure=True).json()
        self.assertEqual(info["precision"], texts.POWER_ROUTES)
        ancova = client.post("/api/v1/stats/ancova/", {"groups": [G1, G2, G3], "covariates": [COVARIATE]},
                             format="json", secure=True).json()
        self.assertEqual(ancova["metadata"]["precision"], texts.DOUBLE)

    def test_the_correlation_route_says_it_of_a_rank_correlation(self):
        # Pearson's r and its p-value are computed with 50 digits, and the field keeps its number; Spearman's and
        # Kendall's coefficient and p-value come from Guardian's router, in double precision
        client = APIClient()
        seen = {}
        for method in ("pearson", "spearman", "kendall"):
            answer = client.post("/api/v1/stats/correlation/", {"x": G1, "y": G2, "method": method},
                                 format="json", secure=True).json()
            result = answer["high_precision_result"]
            seen[method] = (answer["metadata"]["precision"], significant_digits(str(result["p_value"])) > 17,
                            significant_digits(str(result["correlation_coefficient"])) > 17)
        self.assertEqual(seen, {
            "pearson": (50, True, True),
            "spearman": (texts.RANK_CORRELATION, False, False),
            "kendall": (texts.RANK_CORRELATION, False, False),
        })

    def test_the_texts_of_most_routes_are_the_three(self):
        other = sorted(route for route, (_b, text) in ROUTES.items() if text not in texts.THE_THREE)
        self.assertEqual(other, [
            "categorical/binomial/", "categorical/effect-sizes/", "nonparametric/mann-whitney/",
            "nonparametric/wilcoxon/", "power/allocation/", "power/curves/", "power/sensitivity/",
            "stats/descriptive/",
        ])

    def p_values(self, route):
        return [(where, digits) for where, digits in numbers_given_as_text(self.answers[route][1])
                if where.rsplit("/", 1)[-1] in ("p_value", "exact_p_value")]

    def test_a_p_value_in_double_precision_has_17_digits_at_most(self):
        for route, (_b, text) in ROUTES.items():
            if text in (texts.STATISTIC_DECIMAL_P_DOUBLE, texts.RANK_TEST_OF_THE_ROUTER):
                found = self.p_values(route)
                self.assertTrue(found, route)
                self.assertEqual([item for item in found if item[1] > 17], [], route)

    def test_a_route_of_double_precision_answers_no_number_of_more_digits(self):
        for route, (_b, text) in ROUTES.items():
            if text == texts.DOUBLE:
                longer = [item for item in numbers_given_as_text(self.answers[route][1]) if item[1] > 17]
                self.assertEqual(longer, [], route)

    def test_a_route_of_50_digits_answers_its_p_value_or_its_power_with_more_than_17(self):
        for route, (_b, text) in ROUTES.items():
            if text != texts.FIFTY_DIGITS or route == "nonparametric/effect-sizes/":
                continue
            found = [(where, digits) for where, digits in numbers_given_as_text(self.answers[route][1])
                     if where.rsplit("/", 1)[-1] in ("p_value", "power", "actual_power")]
            self.assertTrue(found, route)
            self.assertEqual([item for item in found if item[1] <= 17], [], route)

    def test_the_binomial_p_value_is_summed_in_decimal_arithmetic(self):
        self.assertTrue(all(digits > 17 for _where, digits in self.p_values("categorical/binomial/")))
