"""The Kruskal-Wallis route puts its request to Guardian before it computes.

WHAT WAS WRONG. POST /api/v1/nonparametric/kruskal-wallis/ handed its groups to numpy as they came.
True among the values was tested as the number 1. A text or a missing value among the values ended
the request with status 500, whatever "nan_policy" said, and so did one group, and groups sent by
name. Groups without any variation were answered with a statistic of 0 and p = 1. A value of
"nan_policy" that the route does not know was taken without a word. What a request declared of its
design was not read: groups declared as matched, and the same subjects named in every group, were
tested as independent groups.

THE RULE. The route asks Guardian first, as the check would be asked for the Kruskal-Wallis test of
the groups. Guardian reads the values: numbers and missing values. The answer holds the decision,
and the test is computed on the groups as Guardian read them. A request that the decision stops
gets the sentence of the decision and no result. A missing value is left out, which is "nan_policy"
"omit"; with "raise" such a request is refused, and "propagate" is not offered for it.
"""

import json
from unittest import mock

from django.test import TestCase, override_settings
from scipy import stats

from api.v1 import nonparametric_views
from core.guardian.guardian_core import GuardianCore, GuardianInputError
from tests import test_every_route_is_sorted as sorted_routes

URL, CHECK = "/api/v1/nonparametric/kruskal-wallis/", "/api/guardian/check/"
A, B, C = [7.0, 9.9, 8.5, 5.1, 10.3, 6.2], [5.3, 5.7, 4.7, 3.5, 7.7, 4.4], [4.9, 7.6, 5.5, 2.8, 8.4, 3.9]
NAMES = ["a", "b", "c", "d", "e", "f"]
THREE, WITHOUT_ONE, TWO = stats.kruskal(A, B, C), stats.kruskal(A[:1] + A[2:], B, C), stats.kruskal(A, B)
WITH_A_GAP = [A[0], None] + A[2:]
TEXT = "the data hold text, not numbers; send every value as a number"
TRUE_OR_FALSE = "the data hold True and False, not numbers; for a binary outcome send the table of counts"
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "the-kruskal-wallis-route"}})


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
        self.assertAlmostEqual(float(answer["results"]["test_statistic"]), float(reference.statistic), places=9)
        self.assertAlmostEqual(float(answer["results"]["p_value"]), float(reference.pvalue), places=12)


@override_settings(**SETTINGS)
class GuardianIsAskedFirstTest(Posts, TestCase):
    def test_three_groups_of_numbers_get_the_result_they_got_and_the_decision_with_it(self):
        answer = self.ran({"groups": [A, B, C]})
        self.is_the_test_of(answer, THREE)
        self.assertEqual(answer["results"], answer["high_precision_result"])
        self.assertEqual(answer["results"]["sample_sizes"], [6, 6, 6])
        self.assertEqual((answer["procedure"], answer["test_name"], answer["method"]), ("kruskal_wallis", "Kruskal-Wallis test", "kruskal_wallis"))
        status, check = self.post({"data": [A, B, C], "test_type": "kruskal_wallis"}, CHECK)
        self.assertEqual(status, 200)
        self.assertEqual(answer["guardian"], check)
        self.assertEqual((check["can_proceed"], check["status"], check["selected"]), (True, "unverified", "kruskal_wallis"))
        self.assertEqual(check["notes"], ["Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows "
                                          "were not declared independent."])

    def test_two_groups_and_the_other_ways_to_send_the_groups(self):
        self.is_the_test_of(self.ran({"groups": [A, B]}), TWO)
        self.assertGreater(abs(TWO.statistic - THREE.statistic), 0.5)
        self.is_the_test_of(self.ran({"data": [A, B, C]}), THREE)
        # by name: such a request ended with status 500
        by_name = self.ran({"groups": {"low": A, "middle": B, "high": C}})
        self.is_the_test_of(by_name, THREE)
        _, check = self.post({"data": {"low": A, "middle": B, "high": C}, "test_type": "kruskal_wallis"}, CHECK)
        self.assertEqual(by_name["guardian"], check)

    def test_what_is_no_number_is_refused_in_the_sentence_of_the_gate(self):
        """True was tested as the number 1, and a text ended the request with status 500."""
        for first, sentence in (([A[0], "9.9"] + A[2:], TEXT), ([A[0], "high"] + A[2:], TEXT), ([str(value) for value in A], TEXT),
                                ([A[0], True] + A[2:], TRUE_OR_FALSE), ([True, False, True, True, False, True], TRUE_OR_FALSE)):
            for groups in ([first, B, C], [B, first, C], [B, C, first]):
                status, answer = self.post({"groups": groups})
                self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), first)
                self.assertNotIn("results", answer)

    def test_a_missing_value_is_left_out_and_the_decision_says_so(self):
        """Such a request ended with status 500, whatever it said of missing values."""
        for body in ({"groups": [WITH_A_GAP, B, C]}, {"groups": [WITH_A_GAP, B, C], "nan_policy": "omit"}):
            answer = self.ran(body)
            self.is_the_test_of(answer, WITHOUT_ONE)
            self.assertEqual(answer["results"]["sample_sizes"], [5, 6, 6])
            self.assertEqual(answer["guardian"]["notes"][0], "1 missing value(s) were removed from group 1")
        self.assertGreater(abs(WITHOUT_ONE.statistic - THREE.statistic), 0.5)

    def test_what_the_request_says_of_missing_values_is_followed_or_refused(self):
        status, answer = self.post({"groups": [WITH_A_GAP, B, [C[0], None, None] + C[3:]], "nan_policy": "raise"})
        self.assertEqual((status, answer.get("error")), (400, 'The groups hold 3 missing value(s), and "nan_policy" is "raise".'))
        self.assertNotIn("results", answer)
        status, answer = self.post({"groups": [WITH_A_GAP, B, C], "nan_policy": "propagate"})
        self.assertEqual((status, answer.get("error")),
                         (400, 'The groups hold 1 missing value(s). "nan_policy" "propagate" is not offered for them: a result that is no number '
                               'is not returned. Send "omit" to have them left out, or "raise" to have such a request refused.'))
        # groups that hold no missing value are tested under each of the three
        for policy in ("omit", "raise", "propagate"):
            self.is_the_test_of(self.ran({"groups": [A, B, C], "nan_policy": policy}), THREE)
        # a policy that the route does not know was taken without a word
        for unknown in ("sometimes", "", None, True, 1):
            status, answer = self.post({"groups": [A, B, C], "nan_policy": unknown})
            self.assertEqual((status, answer.get("error")), (400, '"nan_policy" must be "omit", "raise" or "propagate".'), unknown)

    def test_groups_without_any_variation_are_refused(self):
        """They were answered with a statistic of 0 and p = 1."""
        status, answer = self.post({"groups": [[5.0] * 6] * 3})
        self.assertEqual((status, answer.get("error"), answer.get("error_type")),
                         (400, "every group is constant; there is no within-group variation to test", "GuardianInputError"))

    def test_one_group_is_not_run(self):
        """Such a request ended with status 500."""
        status, answer = self.post({"groups": [A]})
        sentence = "Kruskal-Wallis test does not run: This test needs two or more groups of observations. It was given 1 group(s) of observations (n = 6)."
        self.assertEqual((status, answer.get("success"), answer.get("error"), answer.get("results", "absent")), (422, False, sentence, None))
        self.assertIn("guardian", answer)
        self.assertEqual(answer["guardian"]["notes"], [sentence])

    def test_what_the_request_declares_of_its_design_is_read(self):
        independent = self.ran({"groups": [A, B, C], "declared_independent": True})
        self.is_the_test_of(independent, THREE)
        self.assertEqual((independent["guardian"]["status"], independent["guardian"]["notes"]), ("clear", []))
        for body, name in (({"groups": [A, B, C], "matched": "no"}, "matched"), ({"groups": [A, B, C], "declared_independent": 1}, "declared_independent")):
            status, answer = self.post(body)
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, f'"{name}" must be true or false.', "GuardianInputError"))

    def test_groups_declared_as_matched_are_not_tested_as_independent_groups(self):
        """They were: the declaration was not read."""
        status, answer = self.post({"groups": [A, B, C], "matched": True})
        sentence = ("Kruskal-Wallis test does not run: The design was declared as matched, and this test assumes independent groups. "
                    "Request the Friedman test, or remove the matched declaration.")
        self.assertEqual((status, answer.get("error"), answer.get("results", "absent")), (422, sentence, None))
        self.assertIn("guardian", answer)
        self.assertEqual((answer["guardian"]["can_proceed"], answer["guardian"]["status"]), (False, "blocked"))
        self.assertEqual((answer.get("procedure"), answer.get("test_name"), answer.get("method")), ("kruskal_wallis", "Kruskal-Wallis test", "kruskal_wallis"))
        _, check = self.post({"data": [A, B, C], "test_type": "kruskal_wallis", "matched": True}, CHECK)
        self.assertEqual(answer["guardian"], check)

    def test_the_same_subjects_in_every_group_are_not_tested_as_independent_groups(self):
        status, answer = self.post({"groups": [A, B, C], "unit_ids": [NAMES, NAMES, NAMES]})
        self.assertEqual((status, answer.get("results", "absent")), (422, None))
        self.assertTrue(answer.get("error", "").startswith("Kruskal-Wallis test does not run: 18 observations come from 6 units"), answer.get("error"))
        self.assertIn("request the Friedman test", answer["error"])

    def test_a_request_without_groups_is_refused_as_before(self):
        status, answer = self.post({})
        self.assertEqual((status, answer.get("error")), (400, "Missing required parameter: groups"))

    def test_nothing_is_computed_before_guardian_has_answered(self):
        with mock.patch.object(nonparametric_views.nonparametric_calculator, "kruskal_wallis") as computed:
            with mock.patch.object(GuardianCore, "decide", side_effect=GuardianInputError("Guardian was asked")) as asked:
                status, answer = self.post({"groups": [A, B, C]})
        self.assertEqual((status, answer.get("error"), asked.call_count, computed.call_count), (400, "Guardian was asked", 1, 0))

    def test_nothing_is_computed_for_a_request_that_is_stopped_or_refused(self):
        for body, expected in (({"groups": [A, B, C], "matched": True}, 422), ({"groups": [WITH_A_GAP, B, C], "nan_policy": "raise"}, 400)):
            with mock.patch.object(nonparametric_views.nonparametric_calculator, "kruskal_wallis") as computed:
                status, _answer = self.post(body)
            self.assertEqual((status, computed.call_count), (expected, 0), body)

    def test_the_test_is_computed_on_the_groups_that_guardian_read(self):
        seen = []
        calculator = nonparametric_views.nonparametric_calculator
        real = type(calculator).kruskal_wallis
        with mock.patch.object(calculator, "kruskal_wallis", side_effect=lambda *groups, **options: seen.append([list(g) for g in groups]) or real(calculator, *groups, **options)):
            self.ran({"groups": [WITH_A_GAP, B, C]})
        self.assertEqual(seen, [[A[:1] + A[2:], B, C]])


class TheRouteStandsAmongThoseThatAskGuardianTest(TestCase):
    def test_the_route_is_sorted_as_one_that_asks_guardian_itself(self):
        self.assertIn("api/v1/nonparametric/kruskal-wallis/", sorted_routes.ASKS_GUARDIAN)
        self.assertNotIn("api/v1/nonparametric/kruskal-wallis/", sorted_routes.NOT_YET)


class TheApiDocumentationTest(TestCase):
    def test_it_says_that_the_route_asks_guardian(self):
        from pathlib import Path

        from django.conf import settings

        text = " ".join((Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8").split())
        self.assertIn("So does `POST /api/v1/nonparametric/kruskal-wallis/`, for the groups it is sent as `groups`, as a list or by name. A "
                      'missing value among them is left out; with `"nan_policy": "raise"` such a request is answered 400.', text)
