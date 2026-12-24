"""
What a user can declare is what Guardian's check needs before it answers "clear".

In Guardian's panel the pages offer two statements: "every row is another subject", and, for the
t-tests of two groups or of pairs and for the ANOVA, "the outcome is a continuous measurement". The client holds, for every test
that its pages ask Guardian about, which of the two it asks for (components/Guardian/declaration.js).
These tests put that table to the check itself, with the requests as the pages build them:

  - with nothing declared the answer is "unverified", never "clear";
  - with what the client asks for declared, and nothing more, it is "clear". Two tests are never
    clear, whatever is declared: Spearman's rho and Kendall's tau have an assumption, a monotonic
    relationship, for which Guardian has no check, and the answer says so;
  - with any one of the statements left out it is not "clear";
  - the paired request, which the client asks for the outcome alone, is refused when it says
    that its rows are independent.
"""

import json
import re
from pathlib import Path

from django.test import SimpleTestCase, override_settings

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "frontend" / "src" / "components" / "Guardian" / "declaration.js"
FIELD = {"rows": ("declared_independent", True), "outcome": ("outcome_type", "continuous")}

A = [5.1, 4.9, 6.2, 5.8, 6.0, 5.5, 5.3, 6.1]
B = [6.9, 7.2, 6.5, 7.8, 7.1, 6.8, 7.4, 7.0]
C = [8.1, 7.9, 8.4, 8.8, 8.2, 7.7, 8.5, 8.0]
# An outcome and its predictor, with rows enough for every check of a regression.
PREDICTOR = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0]
OUTCOME = [2.9, 5.2, 6.8, 9.1, 11.3, 12.7, 15.2, 16.9, 18.8, 21.3, 22.7, 25.1, 27.2, 28.7, 31.2, 32.9]
# The requests as the tabs of the hub build them (statistical-tests/*.jsx with services/GuardianService.js), and those of the
# pages that ask through components/Guardian/GuardiansAnswer.jsx.
REQUESTS = {
    "one_sample_t": {"data": A, "test_type": "one_sample_t", "alpha": 0.05, "mu0": 5.0},
    "student_t": {"data": {"A": A, "B": B}, "test_type": "student_t", "alpha": 0.05, "design": "independent"},
    "welch_t_test": {"data": {"A": A, "B": B}, "test_type": "welch_t_test", "alpha": 0.05, "design": "independent"},
    "one_way_anova": {"data": {"A": A, "B": B, "C": C}, "test_type": "one_way_anova", "alpha": 0.05, "design": "between"},
    "welch_anova": {"data": [A, B, C], "test_type": "welch_anova", "alpha": 0.05, "design": "independent"},
    "repeated_measures_anova": {"data": [A, B, C], "test_type": "repeated_measures_anova", "alpha": 0.05, "design": "repeated_measures"},
    "paired_t": {"data": [A, B], "test_type": "paired_t", "alpha": 0.05, "design": "paired"},
    "mann_whitney": {"data": {"A": A, "B": B}, "test_type": "mann_whitney", "alpha": 0.05},
    "pearson": {"data": {"X Variable": A, "Y Variable": B}, "test_type": "pearson", "alpha": 0.05},
    "spearman": {"data": {"X Variable": A, "Y Variable": B}, "test_type": "spearman", "alpha": 0.05},
    "kendall": {"data": {"X Variable": A, "Y Variable": B}, "test_type": "kendall", "alpha": 0.05},
    "chi_square": {"data": {"observed": [[12, 18], [20, 10]], "categories1": ["x", "y"], "categories2": ["u", "v"]}, "test_type": "chi_square", "alpha": 0.05},
    "linear_regression": {"data": [OUTCOME, PREDICTOR], "test_type": "linear_regression", "alpha": 0.05},
}


# An assumption of these two has no check, so their answer is never "clear".
NEVER_CLEAR = ("spearman", "kendall")


def what_the_client_asks():
    """The client's table: for every test of the hub, the statements that its check asks for."""
    text = CLIENT.read_text(encoding="utf-8")
    table = text[text.index("const ASKS = {"):text.index("};", text.index("const ASKS = {"))]
    return {test: re.findall(r"'(\w+)'", statements) for test, statements in re.findall(r"^  (\w+): \[([^\]]*)\],$", table, re.M)}


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class TheHubsDeclaration(SimpleTestCase):

    def check(self, body):
        return self.client.post("/api/guardian/check/", data=json.dumps(body), content_type="application/json")

    def status(self, body):
        answer = self.check(body)
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()["status"]

    def test_the_client_has_a_line_for_every_request_of_the_hub_and_no_other(self):
        asks = what_the_client_asks()
        self.assertEqual(sorted(asks), sorted(REQUESTS))
        self.assertEqual({test: statements for test, statements in asks.items() if statements != ["rows"]},
                         {"student_t": ["rows", "outcome"], "welch_t_test": ["rows", "outcome"],
                          "one_way_anova": ["rows", "outcome"], "welch_anova": ["rows", "outcome"],
                          "repeated_measures_anova": ["outcome"], "paired_t": ["outcome"]})

    def test_with_nothing_declared_no_request_is_clear(self):
        for test, body in REQUESTS.items():
            with self.subTest(test=test):
                self.assertEqual(self.status(body), "unverified")

    def test_with_what_the_client_asks_for_declared_every_request_is_clear_but_those_of_the_rank_correlations(self):
        for test, statements in what_the_client_asks().items():
            with self.subTest(test=test):
                answer = self.check({**REQUESTS[test], **dict(FIELD[name] for name in statements)})
                self.assertEqual(answer.status_code, 200, answer.content[:300])
                report = answer.json()
                if test in NEVER_CLEAR:
                    self.assertEqual(report["status"], "unverified")
                    self.assertEqual([(each["assumption"], each["reason"]) for each in report["not_evaluable"]], [("monotonic_relationship", "no_diagnostic")])
                else:
                    self.assertEqual(report["status"], "clear")
                    self.assertEqual(report["not_evaluable"], [])

    def test_with_one_statement_left_out_no_request_is_clear(self):
        for test, statements in what_the_client_asks().items():
            for left_out in statements:
                with self.subTest(test=test, left_out=left_out):
                    declared = dict(FIELD[name] for name in statements if name != left_out)
                    self.assertNotEqual(self.status({**REQUESTS[test], **declared}), "clear")

    def test_the_paired_request_is_refused_when_it_says_that_its_rows_are_independent(self):
        answer = self.check({**REQUESTS["paired_t"], "declared_independent": True, "outcome_type": "continuous"})
        self.assertEqual(answer.status_code, 400)
        self.assertIn("declare the design as matched or the rows as independent, not both", json.dumps(answer.json()))
