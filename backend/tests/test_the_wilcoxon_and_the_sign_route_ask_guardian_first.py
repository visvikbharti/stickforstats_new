"""The Wilcoxon route and the sign route put their request to Guardian before they compute.

WHAT WAS WRONG. POST /api/v1/nonparametric/wilcoxon/ and POST /api/v1/nonparametric/sign/ handed
their columns to numpy as they came. A missing value ended the request with status 500. What a
request declared of its design was not read: two columns whose identifiers name sixteen different
subjects were tested as pairs. The answer held no decision of Guardian, so a caller of the API met
none.

THE RULE. Each route asks Guardian first, as the check would be asked for its test. A request with
"x" and "y" is read as the statement that the i-th values of the two come from one unit, and the
decision says that this was read from the requested test. A request with one column has nothing to
match: it runs, with the note that independence was not assessed, as a one-sample t-test of the
same column does, unless the request declares its rows independent or sends identifiers. Guardian
reads the values: numbers and missing values. The answer holds the decision, and the test is
computed on the columns as Guardian read them. A request that the decision stops gets the sentence
of the decision and no result.
"""

import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from scipy import stats

from api.v1 import nonparametric_views
from core.guardian.guardian_core import GuardianInputError
from tests import test_every_route_is_sorted as sorted_routes

WILCOXON, SIGN, CHECK = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/sign/", "/api/guardian/check/"
ROUTES = ((WILCOXON, "wilcoxon_signed_rank", "Wilcoxon signed-rank test"), (SIGN, "sign_test", "Sign test"))
A, B = [7.0, 9.9, 8.5, 5.1, 10.3, 6.2, 8.8, 7.4], [5.3, 5.7, 4.7, 3.5, 7.7, 4.4, 9.1, 6.9]
ONE = [1.2, -0.4, 2.3, 0.8, 1.9, -0.2, 1.1, 0.6]
NAMES, OTHERS = ["a", "b", "c", "d", "e", "f", "g", "h"], ["i", "j", "k", "l", "m", "n", "o", "p"]
NOT_ASSESSED = ("Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows "
                "were not declared independent.")
READ_FROM_THE_TEST = ("Matching was read from the requested test, which is a paired or blocked test. It was not declared "
                      "separately and it was not verified.")
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "wilcoxon-and-sign"}})


def p_of(url, differences, alternative="two-sided"):
    """The p-value of the route's test for these differences, from SciPy: the exact signed-rank
    test, or the binomial test of the number of positive differences among those that are not 0."""
    if url == WILCOXON:
        return float(stats.wilcoxon(differences, alternative=alternative, method="exact").pvalue)
    not_zero = [d for d in differences if d != 0]
    return float(stats.binomtest(sum(d > 0 for d in not_zero), len(not_zero), 0.5, alternative=alternative).pvalue)


def without_the_plots(decision):
    """The decision without its pictures: a picture is drawn again for every request, and decides nothing."""
    return {key: value for key, value in decision.items() if key != "visual_evidence"}


class Posts:
    def post(self, url, body):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def ran(self, url, body):
        status, answer = self.post(url, body)
        self.assertEqual(status, 200, answer)
        for key in ("success", "results", "guardian", "procedure", "test_name", "method", "precision"):
            self.assertIn(key, answer)
        self.assertIs(answer["success"], True)
        self.assertIsInstance(answer["guardian"], dict)
        for key in ("design", "notes", "can_proceed", "status", "procedure"):       # the decision, as the check answers it
            self.assertIn(key, answer["guardian"])
        return answer

    def stopped(self, url, body):
        status, answer = self.post(url, body)
        self.assertEqual(status, 422, answer)
        self.assertIs(answer["success"], False)
        self.assertIsNone(answer["results"])
        self.assertIs(answer["guardian"]["can_proceed"], False)
        self.assertEqual(answer["error"], answer["guardian"]["notes"][0])
        return answer


@override_settings(**SETTINGS)
class TwoColumnsTest(Posts, TestCase):
    def test_two_columns_get_the_result_they_got_and_the_decision_with_it(self):
        differences = [a - b for a, b in zip(A, B)]
        for url, procedure, label in ROUTES:
            answer = self.ran(url, {"x": A, "y": B})
            self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, differences), places=12)
            self.assertEqual((answer["procedure"], answer["test_name"]), (procedure, label))
            # the request to the route is the statement that the rows are pairs, and the decision says how it was read
            matching = answer["guardian"]["design"][0]
            self.assertEqual((matching["assumption"], matching["status"], matching["message"]),
                             ("matching_complete", "satisfied", READ_FROM_THE_TEST))
            self.assertNotIn(NOT_ASSESSED, answer["guardian"]["notes"])
            status, check = self.post(CHECK, {"data": [A, B], "test_type": procedure, "design": "paired"})
            self.assertEqual(status, 200)
            self.assertEqual(without_the_plots(answer["guardian"]), without_the_plots(check))
        self.assertEqual((f"{p_of(WILCOXON, differences):.6f}", f"{p_of(SIGN, differences):.7f}"), ("0.015625", "0.0703125"))

    def test_the_other_names_of_the_two_columns_and_the_alternative_are_read_as_before(self):
        differences = [a - b for a, b in zip(A, B)]
        for url, _procedure, _label in ROUTES:
            for body in ({"before": A, "after": B}, {"data1": A, "data2": B}, {"group1": A, "group2": B}):
                self.assertAlmostEqual(float(self.ran(url, body)["results"]["p_value"]), p_of(url, differences), places=12)
            one_sided = self.ran(url, {"x": A, "y": B, "alternative": "greater"})
            self.assertAlmostEqual(float(one_sided["results"]["p_value"]), p_of(url, differences, "greater"), places=12)

    def test_a_pair_with_a_missing_value_is_left_out_and_the_decision_says_so(self):
        with_a_gap = list(B)
        with_a_gap[2] = None
        differences = [a - b for a, b in zip(A, B)]
        del differences[2]
        for url, _procedure, _label in ROUTES:
            answer = self.ran(url, {"x": A, "y": with_a_gap})
            self.assertEqual(answer["guardian"]["notes"][0], "1 unit(s) with a missing value were removed")
            self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, differences), places=12)

    def test_identifiers_of_sixteen_subjects_stop_a_test_of_pairs(self):
        for url, _procedure, label in ROUTES:
            answer = self.stopped(url, {"x": A, "y": B, "unit_ids": [NAMES, OTHERS]})
            self.assertTrue(answer["error"].startswith(
                f"{label} does not run: 16 observations come from 16 units: no unit appears in more than one group, and this "
                "test compares the same units under every condition. If the groups hold different units, request the "
                "Mann-Whitney U test."), answer["error"])

    def test_identifiers_line_the_pairs_up(self):
        # the second column sent in another order of the subjects: the identifiers say which values are a pair
        order = [3, 0, 7, 1, 6, 2, 5, 4]
        differences = [a - b for a, b in zip(A, B)]
        for url, _procedure, _label in ROUTES:
            answer = self.ran(url, {"x": A, "y": [B[i] for i in order], "unit_ids": [NAMES, [NAMES[i] for i in order]]})
            self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, differences), places=12)

    def test_pairs_that_do_not_differ_are_no_test(self):
        for url, _procedure, label in ROUTES:
            answer = self.stopped(url, {"x": A, "y": A})
            self.assertEqual(answer["error"], f"{label} does not run: every difference is zero; there is nothing to rank or count.")


@override_settings(**SETTINGS)
class OneColumnTest(Posts, TestCase):
    def test_one_column_and_nothing_declared_runs_with_the_note_of_the_one_sample_t_test(self):
        _, t_test = self.post(CHECK, {"data": [ONE], "test_type": "one_sample_t"})
        self.assertEqual((t_test["can_proceed"], t_test["notes"][0]), (True, NOT_ASSESSED))
        for url, procedure, _label in ROUTES:
            answer = self.ran(url, {"x": ONE})
            self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, ONE), places=12)
            decision = answer["guardian"]
            self.assertEqual((decision["can_proceed"], decision["status"], decision["selected"]), (True, "unverified", procedure))
            self.assertEqual(decision["notes"][0], NOT_ASSESSED)
            # nothing was matched, and the decision does not say that anything was
            self.assertNotIn(READ_FROM_THE_TEST, json.dumps(decision))
            status, check = self.post(CHECK, {"data": [ONE], "test_type": procedure})
            self.assertEqual(status, 200)
            self.assertEqual(without_the_plots(decision), without_the_plots(check))
        self.assertEqual((f"{p_of(WILCOXON, ONE):.7f}", f"{p_of(SIGN, ONE):.7f}"), ("0.0390625", "0.2890625"))

    def test_a_column_that_declares_its_rows_or_names_its_units_has_no_such_note(self):
        for url, _procedure, _label in ROUTES:
            for declared in ({"declared_independent": True}, {"unit_ids": [NAMES]}):
                answer = self.ran(url, {"x": ONE, **declared})
                self.assertNotIn(NOT_ASSESSED, answer["guardian"]["notes"])
                self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, ONE), places=12)

    def test_a_unit_that_gave_two_rows_stops_the_test(self):
        twice = ["a"] + NAMES[:-1]
        for url, _procedure, label in ROUTES:
            answer = self.stopped(url, {"x": ONE, "unit_ids": [twice]})
            self.assertTrue(answer["error"].startswith(f"{label} does not run: 8 rows come from 7 units"), answer["error"])

    def test_a_missing_value_of_one_column_is_left_out(self):
        with_a_gap = list(ONE)
        with_a_gap[1] = None
        for url, _procedure, _label in ROUTES:
            answer = self.ran(url, {"x": with_a_gap})
            self.assertEqual(answer["guardian"]["notes"][0], "1 missing value(s) were removed from group 1")
            self.assertAlmostEqual(float(answer["results"]["p_value"]), p_of(url, ONE[:1] + ONE[2:]), places=12)


@override_settings(**SETTINGS)
class WhatCannotBeReadTest(Posts, TestCase):
    def refused(self, url, body, sentence):
        status, answer = self.post(url, body)
        self.assertEqual((status, answer.get("error")), (400, sentence), answer)
        self.assertNotIn("results", answer)

    def test_what_is_no_number_is_answered_400_with_the_sentence_of_the_gate(self):
        for url, _procedure, _label in ROUTES:
            self.refused(url, {"x": ONE[:1] + ["0.4"] + ONE[2:]}, "the data hold text, not numbers; send every value as a number")
            self.refused(url, {"x": ONE[:1] + [True] + ONE[2:]},
                         "the data hold True and False, not numbers; for a binary outcome send the table of counts")
            self.refused(url, {"x": A, "y": B[:6]}, "a matched design needs two or more groups of equal length")
            self.refused(url, {"x": A, "y": B, "matched": "yes"}, '"matched" must be true or false.')
            self.refused(url, {"x": A, "y": B, "alpha": "five"}, "alpha must be a number strictly between 0 and 1")
            self.refused(url, {"x": A, "y": B, "declared_independent": True},
                         "declare the design as matched or the rows as independent, not both")

    def test_two_different_whole_numbers_that_one_double_holds_are_refused(self):
        sentence = ("the data hold two different whole numbers that double precision reads as one number: above 2**53 "
                    "(9,007,199,254,740,992) it cannot tell neighbours apart")
        self.assertEqual(float(2 ** 53), float(2 ** 53 + 1))
        for url, _procedure, _label in ROUTES:
            self.refused(url, {"x": [2 ** 53, 2 ** 53 + 1, 5, 7, 9, 11]}, sentence)
            self.refused(url, {"x": [2 ** 53, 3, 5, 7, 9, 11], "y": [2 ** 53 + 1, 2, 4, 6, 8, 10]}, sentence)
            # one such number alone is a number like every other
            self.ran(url, {"x": [2 ** 53, 3, 5, 7, 9, 11]})

    def test_what_the_wilcoxon_route_does_not_offer_is_still_answered_400(self):
        status, answer = self.post(WILCOXON, {"x": A, "y": B, "zero_method": "pratt"})
        self.assertEqual(status, 400)
        self.assertIn("zero_method 'pratt' is not offered", answer["error"])
        status, answer = self.post(WILCOXON, {"y": B})
        self.assertEqual(status, 400)


class TheTwoRoutesAreSortedTest(TestCase):
    def test_both_stand_among_the_routes_that_ask_guardian_first(self):
        for url in (WILCOXON, SIGN):
            self.assertIn(url.lstrip("/"), sorted_routes.ASKS_GUARDIAN)
            self.assertNotIn(url.lstrip("/"), sorted_routes.NOT_YET)



@override_settings(**SETTINGS)
class NothingIsComputedBeforeGuardianIsAskedTest(Posts, TestCase):
    def test_a_refusal_of_guardian_reaches_the_caller_and_the_calculator_is_not_called(self):
        calculator = nonparametric_views.nonparametric_calculator
        for url, _procedure, _label in ROUTES:
            with mock.patch.object(nonparametric_views, "ask_guardian", side_effect=GuardianInputError("asked first")) as asked, \
                    mock.patch.object(calculator, "wilcoxon_signed_rank") as signed_rank, \
                    mock.patch.object(calculator, "sign_test") as sign:
                status, answer = self.post(url, {"x": A, "y": B})
            self.assertEqual((status, answer), (400, {"error": "asked first", "error_type": "GuardianInputError"}))
            self.assertEqual(asked.call_count, 1)
            signed_rank.assert_not_called()
            sign.assert_not_called()

    def test_the_test_is_computed_on_the_columns_as_guardian_read_them(self):
        # one column with a missing value: the calculator gets the seven numbers, and no second column
        with_a_gap = ONE[:1] + [None] + ONE[2:]
        calculator = nonparametric_views.nonparametric_calculator
        for url, name in ((WILCOXON, "wilcoxon_signed_rank"), (SIGN, "sign_test")):
            with mock.patch.object(calculator, name, wraps=getattr(calculator, name)) as computed:
                self.ran(url, {"x": with_a_gap})
            x, y = computed.call_args.args
            self.assertEqual((list(x), y), (ONE[:1] + ONE[2:], None))


class TheDocumentsTest(TestCase):
    """The table of the release notes and the entry of KNOWN_ISSUES.md, each p-value computed again."""

    def setUp(self):
        root = Path(settings.BASE_DIR).parent
        self.notes = " ".join((root / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.issues = " ".join((root / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())

    def test_the_table_of_the_release_notes(self):
        differences = [a - b for a, b in zip(A, B)]
        one_pair_less = differences[:2] + differences[3:]
        for needed, column, written in (
                ("| two columns | p = 0.0156 (signed-rank), p = 0.0703 (sign) |", differences, ("{:.4f}", "{:.4f}")),
                ("| one column | p = 0.0391, p = 0.2891 |", ONE, ("{:.4f}", "{:.4f}")),
                ("| 500 | p = 0.03125, p = 0.125: the test of the seven other pairs,", one_pair_less, ("{:.5f}", "{:.3f}"))):
            self.assertIn(needed, self.notes)
            for url, form in zip((WILCOXON, SIGN), written):
                self.assertIn("p = " + form.format(p_of(url, column)), needed)
        # the two that are written in full are exact: 1 / 32 and 1 / 8
        self.assertEqual((p_of(WILCOXON, one_pair_less), p_of(SIGN, one_pair_less)), (0.03125, 0.125))
        self.assertIn("## The Wilcoxon route and the sign route ask Guardian before they compute", self.notes)
        self.assertIn('the decision with the note "Independence was not assessed: no subject or sample identifier was supplied and '
                      'the rows were not declared independent."', self.notes)

    def test_the_two_last_lines_of_the_table(self):
        for needed in ('| eight pairs that do not differ | p = 0.0078, "statistically significant" (signed-rank); p = 1 (sign) | 422: '
                       '"every difference is zero; there is nothing to rank or count." |',
                       '| two columns of 8 and 6 values | 500 | 400: "a matched design needs two or more groups of equal length" |'):
            self.assertIn(needed, self.notes)
        for url, _procedure, label in ROUTES:
            response = self.client.post(url, data=json.dumps({"x": A, "y": A}), content_type="application/json")
            self.assertEqual((response.status_code, response.json()["error"]),
                             (422, f"{label} does not run: every difference is zero; there is nothing to rank or count."))
            response = self.client.post(url, data=json.dumps({"x": A, "y": B[:6]}), content_type="application/json")
            self.assertEqual((response.status_code, response.json()["error"]), (400, "a matched design needs two or more groups of equal length"))
        # what version 1.2.0 printed for eight pairs that do not differ is the smallest p-value of eight differences: 2 / 2**8
        self.assertEqual(f"{2 / 2 ** 8:.4f}", "0.0078")

    def test_the_entry(self):
        for needed in ("### The Wilcoxon route and the sign route ask Guardian first: some requests are refused, and a missing value "
                       "is left out",
                       "One column runs, and the decision notes that independence was not assessed, as it does for a one-sample t-test.",
                       "Pairs that do not differ at all are answered 422, because there is nothing to rank or count, and two columns of "
                       "unlike length are answered 400."):
            self.assertIn(needed, self.issues)
        # the entry on the Mann-Whitney route no longer says that these two routes do not ask
        self.assertNotIn("the routes of the Wilcoxon signed-rank test and the sign test do not ask Guardian yet", self.issues)
