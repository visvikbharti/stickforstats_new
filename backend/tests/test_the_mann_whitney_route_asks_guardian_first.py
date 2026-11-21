"""The Mann-Whitney route puts its request to Guardian before it computes.

WHAT WAS WRONG. POST /api/v1/nonparametric/mann-whitney/ handed its two groups to numpy as they
came. True among the values was tested as the number 1. A number written as text ended the request
with status 500 in version 1.2.0; since the rank tests got one place for their p-values, it was
answered with the p-value of the numbers and a U statistic of the texts in their alphabetical
order. A missing value and two groups without any variation ended the request with status 500.
What a request declared of its design was not read: two groups declared as matched, and the same
six subjects named in both groups, were tested as independent groups.

THE RULE. The route asks Guardian first, as the check would be asked for the Mann-Whitney test of
the two groups. Guardian reads the values: numbers and missing values. The answer holds the
decision, and the test is computed on the groups as Guardian read them. A request that the decision
stops gets the sentence of the decision and no result.
"""

import json
from unittest import mock

from django.test import TestCase, override_settings
from scipy import stats

from api.v1 import guardian_first, nonparametric_views
from core.guardian.guardian_core import GuardianCore, GuardianInputError
from tests import test_every_route_is_sorted as sorted_routes

URL, CHECK = "/api/v1/nonparametric/mann-whitney/", "/api/guardian/check/"
A, B = [7.0, 9.9, 8.5, 5.1, 10.3, 6.2], [5.3, 5.7, 4.7, 3.5, 7.7, 4.4]
NAMES = ["a", "b", "c", "d", "e", "f"]
EXACT = stats.mannwhitneyu(A, B, alternative="two-sided", method="exact")
TEXT = "the data hold text, not numbers; send every value as a number"
TRUE_OR_FALSE = "the data hold True and False, not numbers; for a binary outcome send the table of counts"
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "the-mann-whitney-route"}})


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
        for key in ("design", "notes", "can_proceed", "status", "procedure"):       # the decision, as the check answers it
            self.assertIn(key, answer["guardian"])
        return answer

    def is_the_test_of(self, answer, reference):
        self.assertEqual(float(answer["results"]["test_statistic"]), float(reference.statistic))
        self.assertAlmostEqual(float(answer["results"]["p_value"]), float(reference.pvalue), places=12)


@override_settings(**SETTINGS)
class GuardianIsAskedFirstTest(Posts, TestCase):
    def test_two_groups_of_numbers_get_the_result_they_got_and_the_decision_with_it(self):
        answer = self.ran({"group1": A, "group2": B})
        self.is_the_test_of(answer, EXACT)
        self.assertEqual((float(EXACT.statistic), f"{EXACT.pvalue:.4f}"), (31.0, "0.0411"))
        self.assertEqual(answer["results"], answer["high_precision_result"])
        self.assertEqual((answer["procedure"], answer["test_name"], answer["method"]), ("mann_whitney_u", "Mann-Whitney U test", "mann_whitney_u"))
        status, check = self.post({"data": [A, B], "test_type": "mann_whitney_u"}, CHECK)
        self.assertEqual(status, 200)
        self.assertEqual(answer["guardian"], check)
        # nothing was declared of the subjects, and the decision says that it did not assess their independence
        self.assertEqual((check["can_proceed"], check["status"], check["selected"]), (True, "unverified", "mann_whitney_u"))
        self.assertEqual(check["notes"], ["Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows "
                                          "were not declared independent."])

    def test_the_other_names_of_the_two_groups_are_read_as_before(self):
        for body in ({"x": A, "y": B}, {"data1": A, "data2": B}):
            self.is_the_test_of(self.ran(body), EXACT)

    def test_what_is_no_number_is_refused_in_the_sentence_of_the_gate(self):
        """True was tested as the number 1, and the text "9.9" got the p-value of the numbers beside a U
        statistic of 25 where the numbers give 31."""
        for first, sentence in (([7.0, "9.9"] + A[2:], TEXT), ([7.0, "high"] + A[2:], TEXT), ([str(value) for value in A], TEXT),
                                ([7.0, True] + A[2:], TRUE_OR_FALSE), ([True, False, True, True, False, True], TRUE_OR_FALSE)):
            for body in ({"group1": first, "group2": B}, {"group1": B, "group2": first}):
                status, answer = self.post(body)
                self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), first)
                self.assertNotIn("results", answer)

    def test_a_missing_value_is_left_out_and_the_decision_says_so(self):
        """Such a request ended with status 500."""
        answer = self.ran({"group1": [7.0, None] + A[2:], "group2": B})
        self.is_the_test_of(answer, stats.mannwhitneyu([7.0] + A[2:], B, alternative="two-sided", method="exact"))
        self.assertEqual(answer["results"]["sample_sizes"], [5, 6])
        self.assertEqual(answer["guardian"]["notes"][0], "1 missing value(s) were removed from group 1")

    def test_two_groups_without_any_variation_are_refused(self):
        """Such a request ended with status 500."""
        status, answer = self.post({"group1": [5.0] * 6, "group2": [5.0] * 6})
        self.assertEqual((status, answer.get("error"), answer.get("error_type")),
                         (400, "every group is constant; there is no within-group variation to test", "GuardianInputError"))

    def test_what_the_request_declares_of_its_design_is_read(self):
        independent = self.ran({"group1": A, "group2": B, "declared_independent": True})
        self.is_the_test_of(independent, EXACT)
        self.assertEqual((independent["guardian"]["status"], independent["guardian"]["notes"], independent["guardian"]["design"][0]["basis"]),
                         ("clear", [], "declared"))
        twelve = self.ran({"group1": A, "group2": B, "unit_ids": [NAMES, [name.upper() for name in NAMES]]})
        self.assertEqual((twelve["guardian"]["status"], twelve["guardian"]["design"][0]["basis"]), ("clear", "identifiers"))
        for body in ({"group1": A, "group2": B, "matched": "no"}, {"group1": A, "group2": B, "declared_independent": "true"},
                     {"group1": A, "group2": B, "matched": 0}):
            status, answer = self.post(body)
            name = "matched" if "matched" in body else "declared_independent"
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, f'"{name}" must be true or false.', "GuardianInputError"))

    def test_two_groups_declared_as_matched_are_not_tested_as_independent_groups(self):
        """They were: the declaration was not read."""
        status, answer = self.post({"group1": A, "group2": B, "matched": True})
        sentence = ("Mann-Whitney U test does not run: The design was declared as matched, and this test assumes independent groups. "
                    "Request the Wilcoxon signed-rank test, or remove the matched declaration.")
        self.assertEqual((status, answer.get("success"), answer.get("error"), answer.get("results", "absent")), (422, False, sentence, None))
        self.assertIn("guardian", answer)
        self.assertEqual((answer["guardian"]["can_proceed"], answer["guardian"]["status"], answer["guardian"]["notes"]), (False, "blocked", [sentence]))
        self.assertEqual((answer.get("procedure"), answer.get("test_name"), answer.get("method")), ("mann_whitney_u", "Mann-Whitney U test", "mann_whitney_u"))
        _, check = self.post({"data": [A, B], "test_type": "mann_whitney_u", "matched": True}, CHECK)
        self.assertEqual(answer["guardian"], check)

    def test_the_same_subjects_in_both_groups_are_not_tested_as_independent_groups(self):
        status, answer = self.post({"group1": A, "group2": B, "unit_ids": [NAMES, NAMES]})
        self.assertEqual((status, answer.get("results", "absent")), (422, None))
        self.assertTrue(answer.get("error", "").startswith("Mann-Whitney U test does not run: 12 observations come from 6 units"), answer.get("error"))
        self.assertEqual(answer["error"], answer["guardian"]["notes"][0])

    def test_the_options_of_the_test_are_read_before_guardian_is_asked_and_refused_as_before(self):
        for body in ({"group1": A, "group2": B, "alternative": "sideways"}, {"group1": A, "group2": B, "use_continuity": False}):
            status, answer = self.post(body)
            self.assertEqual(status, 400, answer)
            self.assertNotIn("results", answer)
        one_sided = self.ran({"group1": A, "group2": B, "alternative": "greater"})
        self.is_the_test_of(one_sided, stats.mannwhitneyu(A, B, alternative="greater", method="exact"))
        status, answer = self.post({"group1": A})
        self.assertEqual((status, answer.get("error")), (400, "Missing required parameters: group1 and group2"))

    def test_nothing_is_computed_before_guardian_has_answered(self):
        with mock.patch.object(nonparametric_views.nonparametric_calculator, "mann_whitney_u") as computed:
            with mock.patch.object(GuardianCore, "decide", side_effect=GuardianInputError("Guardian was asked")) as asked:
                status, answer = self.post({"group1": A, "group2": B})
        self.assertEqual((status, answer.get("error"), asked.call_count, computed.call_count), (400, "Guardian was asked", 1, 0))

    def test_nothing_is_computed_for_a_request_that_guardian_stops(self):
        with mock.patch.object(nonparametric_views.nonparametric_calculator, "mann_whitney_u") as computed:
            status, _answer = self.post({"group1": A, "group2": B, "matched": True})
        self.assertEqual((status, computed.call_count), (422, 0))

    def test_the_test_is_computed_on_the_groups_that_guardian_read(self):
        seen = []
        calculator = nonparametric_views.nonparametric_calculator
        real = type(calculator).mann_whitney_u
        with mock.patch.object(calculator, "mann_whitney_u", side_effect=lambda x, y, **options: seen.append((list(x), list(y))) or real(calculator, x, y, **options)):
            self.ran({"group1": [7.0, None] + A[2:], "group2": B})
        self.assertEqual(seen, [([7.0] + A[2:], B)])


class TheRouteStandsAmongThoseThatAskGuardianTest(TestCase):
    def test_the_route_is_sorted_as_one_that_asks_guardian_itself(self):
        self.assertIn("api/v1/nonparametric/mann-whitney/", sorted_routes.ASKS_GUARDIAN)
        self.assertNotIn("api/v1/nonparametric/mann-whitney/", sorted_routes.NOT_YET)


class TheAnswerToAStoppedRequestTest(TestCase):
    """`guardian_first.stopped`: the one answer of every route to a request that Guardian's decision stops."""

    def test_it_holds_the_sentence_of_the_decision_no_result_and_the_decision(self):
        asked = guardian_first.ask("mann_whitney_u", [A, B], {"matched": True})
        self.assertIs(asked.runs, False)
        body, status = guardian_first.stopped(asked, method="mann_whitney_u")
        self.assertEqual((status, guardian_first.STATUS_OF_A_STOPPED_REQUEST), (422, 422))
        self.assertEqual(sorted(body), ["error", "guardian", "method", "procedure", "results", "success", "test_name"])
        self.assertEqual((body["success"], body["results"], body["error"], body["method"], body["procedure"], body["test_name"]),
                         (False, None, asked.reason, "mann_whitney_u", "mann_whitney_u", "Mann-Whitney U test"))
        self.assertEqual(body["guardian"], asked.report)
        self.assertEqual(body["error"], asked.report["notes"][0])


class TheApiDocumentationTest(TestCase):
    def test_it_says_that_the_route_asks_guardian(self):
        from pathlib import Path

        from django.conf import settings

        text = " ".join((Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8").split())
        self.assertIn("`POST /api/v1/nonparametric/mann-whitney/` asks Guardian in the same way, for the two groups it is sent as `group1` and "
                      "`group2`. Its answer holds `procedure`, `test_name` and `guardian` beside what it held, and a request that the decision "
                      "stops is answered 422.", text)

