"""The Friedman route reads `groups` as conditions, and puts its request to Guardian before it computes.

WHAT WAS WRONG. POST /api/v1/nonparametric/friedman/ read every matrix as one row per subject, under
three names: "measurements", "groups" and "data". "groups" is how the Kruskal-Wallis route and the
ANOVA route take one list per condition, and a caller who sent the conditions under that name got
the Friedman test of the matrix read the other way, with status 200 and no word. A request with
both fields was answered from one of them. The route asked Guardian nothing: two conditions were
computed, a matrix without any variation was answered with p = 1, a text among the values was
ranked as a value, and a missing value ended the request with status 500.

THE RULE. "measurements" holds one row per subject. "groups" holds one list per condition, and the
i-th value of each list belongs to the i-th subject. A request sends one of the two. The route puts
the request to Guardian first, as the check would be asked for the Friedman test of these
conditions; its answer holds the decision, and the test is computed on the subjects that the
decision read.
"""

import json
from unittest import mock

import numpy as np
from django.test import TestCase, override_settings
from scipy import stats

from api.v1 import guardian_first, nonparametric_views
from core.guardian.guardian_core import GuardianCore, GuardianInputError
from tests import test_every_route_is_sorted as sorted_routes

URL, CHECK = "/api/v1/nonparametric/friedman/", "/api/guardian/check/"
# three conditions measured on six subjects
CONDITIONS = [[7.0, 9.9, 8.5, 5.1, 10.3, 6.2], [5.3, 5.7, 4.7, 3.5, 7.7, 4.4], [4.9, 7.6, 5.5, 2.8, 8.4, 3.9]]
SUBJECTS = [list(row) for row in zip(*CONDITIONS)]
AS_CONDITIONS, THE_OTHER_WAY = stats.friedmanchisquare(*CONDITIONS), stats.friedmanchisquare(*SUBJECTS)
ONE_OF = '"measurements" (one row per subject) or "groups" (one list per condition)'
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "the-friedman-route"}})


def friedman_of_rows(rows):
    """The Friedman statistic and its p-value for one row per subject, from the formula, for values
    without ties within a row. SciPy computes the test for three conditions or more; the route of
    version 1.2.0 computed it for two as well, and the tests of the two documents say what it gave."""
    ranks = np.array([stats.rankdata(row) for row in rows])
    n, k = ranks.shape
    statistic = 12.0 / (n * k * (k + 1)) * float((ranks.sum(axis=0) ** 2).sum()) - 3.0 * n * (k + 1)
    return statistic, float(stats.chi2.sf(statistic, k - 1))


class Posts:
    def post(self, body, url=URL):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def ran(self, body):
        status, answer = self.post(body)
        self.assertEqual(status, 200, answer)
        self.assertIs(answer["success"], True)
        for key in ("results", "guardian", "read", "procedure", "test_name"):
            self.assertIn(key, answer)
        for key in ("design", "notes", "can_proceed", "status", "procedure", "violations"):      # the decision, as the check answers it
            self.assertIn(key, answer["guardian"])
        return answer

    def is_the_test_of(self, answer, reference):
        self.assertAlmostEqual(float(answer["results"]["test_statistic"]), float(reference.statistic), places=9)
        self.assertAlmostEqual(float(answer["results"]["p_value"]), float(reference.pvalue), delta=1e-9 * float(reference.pvalue))


@override_settings(**SETTINGS)
class TheTwoFieldsTest(Posts, TestCase):
    def test_the_two_readings_of_the_matrix_are_two_results(self):
        self.assertGreater(abs(AS_CONDITIONS.statistic - THE_OTHER_WAY.statistic), 1.0)
        self.assertEqual((len(CONDITIONS), len(CONDITIONS[0]), len(SUBJECTS), len(SUBJECTS[0])), (3, 6, 6, 3))

    def test_measurements_hold_one_row_per_subject(self):
        answer = self.ran({"measurements": SUBJECTS})
        self.is_the_test_of(answer, AS_CONDITIONS)
        self.assertEqual(answer["read"], {"field": "measurements", "conditions": 3, "subjects": 6})

    def test_groups_hold_one_list_per_condition(self):
        """This request was answered with the test of six conditions on three subjects."""
        answer = self.ran({"groups": CONDITIONS})
        self.is_the_test_of(answer, AS_CONDITIONS)
        self.assertEqual(answer["read"], {"field": "groups", "conditions": 3, "subjects": 6})
        self.assertEqual(answer["results"], self.ran({"measurements": SUBJECTS})["results"])

    def test_a_square_matrix_is_read_by_the_name_of_its_field(self):
        square = [[1.0, 2.0, 9.0], [4.0, 3.0, 8.0], [5.0, 6.0, 7.0]]
        by_rows, by_columns = stats.friedmanchisquare(*zip(*square)), stats.friedmanchisquare(*square)
        self.assertGreater(abs(by_rows.statistic - by_columns.statistic), 0.5)
        self.is_the_test_of(self.ran({"measurements": square}), by_rows)
        self.is_the_test_of(self.ran({"groups": square}), by_columns)

    def test_a_request_that_sends_both_is_refused(self):
        for body in ({"measurements": SUBJECTS, "groups": CONDITIONS}, {"measurements": SUBJECTS, "groups": None},
                     {"measurements": [], "groups": CONDITIONS}):
            status, answer = self.post(body)
            self.assertEqual((status, answer.get("error")), (400, f"Send {ONE_OF}, not both."), body)
            self.assertNotIn("results", answer)

    def test_data_is_refused_because_its_name_does_not_say_which_way_the_lists_run(self):
        sentence = f'"data" does not say whether its lists are subjects or conditions. Send {ONE_OF}.'
        for body in ({"data": SUBJECTS}, {"data": CONDITIONS}, {"data": SUBJECTS, "measurements": SUBJECTS},
                     {"data": {"a": CONDITIONS[0], "b": CONDITIONS[1], "c": CONDITIONS[2]}}):
            status, answer = self.post(body)
            self.assertEqual((status, answer.get("error")), (400, sentence), body)

    def test_a_request_without_either_field_is_refused(self):
        for body in ({}, {"samples": CONDITIONS}, {"alpha": 0.05}):
            status, answer = self.post(body)
            self.assertEqual((status, answer.get("error")), (400, f"Missing required parameter: {ONE_OF}."), body)

    def test_what_is_no_list_of_lists_is_refused(self):
        for name in ("measurements", "groups"):
            for value in (5, "1,2,3", [], [1.0, 2.0, 3.0], [[1.0, 2.0, 3.0], 4.0], {"a": [1.0, 2.0], "b": [2.0, 3.0]}, None, True):
                status, answer = self.post({name: value})
                self.assertEqual((status, answer.get("error")), (400, f'"{name}" must be a list of lists of numbers.'), (name, value))

    def test_rows_and_lists_of_unlike_length_are_refused_with_a_sentence(self):
        """Each of them ended the request with status 500."""
        status, answer = self.post({"measurements": [[1.0, 2.0, 3.0], [4.0, 5.0], [6.0, 7.0, 8.0]]})
        self.assertEqual((status, answer.get("error")), (400, 'Every row of "measurements" holds one value for each condition. '
                                                              "The rows of this request have 2 and 3 values."))
        status, answer = self.post({"groups": [CONDITIONS[0], CONDITIONS[1][:5], CONDITIONS[2]]})
        self.assertEqual((status, answer.get("error"), answer.get("error_type")),
                         (400, "a matched design needs two or more groups of equal length", "GuardianInputError"))


@override_settings(**SETTINGS)
class GuardianIsAskedFirstTest(Posts, TestCase):
    def test_the_answer_holds_the_decision_that_the_check_gives_for_the_same_request(self):
        answer = self.ran({"groups": CONDITIONS})
        status, check = self.post({"data": CONDITIONS, "test_type": "friedman", "design": "repeated"}, CHECK)
        self.assertEqual(status, 200)
        self.assertEqual(answer["guardian"], check)
        self.assertEqual((check["can_proceed"], check["procedure"], check["status"]), (True, "friedman", "clear"))
        self.assertEqual((answer["procedure"], answer["test_name"], answer["method"]), ("friedman", "Friedman test", "friedman"))
        # sent as rows, the decision is the same one
        self.assertEqual(self.ran({"measurements": SUBJECTS})["guardian"], check)

    def test_the_request_to_this_route_is_read_as_the_statement_that_a_row_is_a_subject(self):
        (design,) = self.ran({"groups": CONDITIONS})["guardian"]["design"]
        self.assertEqual((design["assumption"], design["status"], design["basis"]),
                         ("matching_complete", "satisfied", "declared, read from the requested test, not verified"))
        (declared,) = self.ran({"groups": CONDITIONS, "matched": True})["guardian"]["design"]
        self.assertEqual(declared["basis"], "declared")

    def test_identifiers_settle_which_values_belong_to_one_subject(self):
        """The third condition is sent in the opposite order of subjects, and its identifiers say so. The
        test is computed on the subjects as Guardian read them, and not on the lists as they came."""
        names = ["a", "b", "c", "d", "e", "f"]
        turned = [CONDITIONS[0], CONDITIONS[1], CONDITIONS[2][::-1]]
        as_they_came = stats.friedmanchisquare(*turned)
        self.assertGreater(abs(as_they_came.statistic - AS_CONDITIONS.statistic), 0.5)
        self.is_the_test_of(self.ran({"groups": turned}), as_they_came)
        answer = self.ran({"groups": turned, "unit_ids": [names, names, names[::-1]]})
        self.is_the_test_of(answer, AS_CONDITIONS)
        (design,) = answer["guardian"]["design"]
        self.assertEqual((design["basis"], design["message"]), ("identifiers", "6 complete units."))

    def test_a_subject_with_a_missing_value_is_left_out_and_the_decision_says_so(self):
        """Such a request ended with status 500."""
        rows = [list(row) for row in SUBJECTS]
        rows[1][1] = None
        answer = self.ran({"measurements": rows})
        self.is_the_test_of(answer, stats.friedmanchisquare(*zip(*(SUBJECTS[:1] + SUBJECTS[2:]))))
        self.assertEqual(answer["read"], {"field": "measurements", "conditions": 3, "subjects": 5})
        self.assertEqual(answer["guardian"]["notes"], ["1 unit(s) with a missing value were removed"])
        self.assertEqual(answer["results"]["sample_sizes"], [5, 3])

    def test_two_conditions_are_not_run(self):
        """They were computed: a chi-square with one degree of freedom, under the name of the Friedman test."""
        status, answer = self.post({"groups": CONDITIONS[:2]})
        sentence = ("Friedman test does not run: This test needs three or more conditions of equal length measured on the same units. "
                    "It was given 2 group(s) of observations (n = 6, 6). For two conditions request the Wilcoxon signed-rank test.")
        self.assertEqual((status, answer.get("success"), answer.get("error"), answer.get("results", "absent")), (422, False, sentence, None))
        self.assertIn("guardian", answer)
        self.assertEqual((answer["guardian"]["can_proceed"], answer["guardian"]["status"], answer["guardian"]["notes"]), (False, "blocked", [sentence]))
        self.assertEqual((answer["procedure"], answer["test_name"], answer["method"]), ("friedman", "Friedman test", "friedman"))
        self.assertNotIn("read", answer)
        _, check = self.post({"data": CONDITIONS[:2], "test_type": "friedman", "design": "repeated"}, CHECK)
        self.assertEqual(answer["guardian"], check)

    def test_no_subject_whose_values_differ_is_not_run(self):
        """This was answered with a statistic of 0 and p = 1."""
        status, answer = self.post({"groups": [[1.0, 2.0, 3.0, 4.0, 5.0]] * 3})
        self.assertEqual((status, answer.get("error"), answer.get("results", "absent")),
                         (422, "Friedman test does not run: every unit has the same value under all conditions; there is nothing to rank.", None))

    def test_a_request_that_guardian_cannot_read_is_refused_with_guardians_sentence(self):
        with_a_text = [CONDITIONS[0], [5.3, "5.7", 4.7, 3.5, 7.7, 4.4], CONDITIONS[2]]
        with_a_yes = [CONDITIONS[0], [5.3, True, 4.7, 3.5, 7.7, 4.4], CONDITIONS[2]]
        refused = (
            ({"groups": with_a_text}, "the data hold text, not numbers; send every value as a number"),         # it was ranked as a value
            ({"groups": [[5.0] * 6] * 3}, "every group is constant; there is no within-group variation to test"),    # it was answered p = 1
            ({"groups": CONDITIONS, "declared_independent": True}, "declare the design as matched or the rows as independent, not both"),
            ({"groups": CONDITIONS, "matched": "yes"}, '"matched" must be true or false.'),
            ({"groups": CONDITIONS, "declared_independent": 0}, '"declared_independent" must be true or false.'),
            ({"groups": CONDITIONS, "alpha": 2}, "alpha must be a number strictly between 0 and 1"),
        )
        for body, sentence in refused:
            status, answer = self.post(body)
            self.assertEqual((status, answer.get("error"), answer.get("error_type")), (400, sentence, "GuardianInputError"), body)
        status, answer = self.post({"groups": with_a_yes})
        self.assertEqual((status, answer.get("error_type")), (400, "GuardianInputError"), answer)

    def test_the_level_and_the_type_of_the_outcome_are_read_as_the_check_reads_them(self):
        body = {"groups": CONDITIONS, "alpha": 0.01, "outcome_type": "ordinal"}
        answer = self.ran(body)
        _, check = self.post({"data": CONDITIONS, "test_type": "friedman", "design": "repeated", "alpha": 0.01, "outcome_type": "ordinal"}, CHECK)
        self.assertEqual(answer["guardian"], check)
        status, refused = self.post({"groups": CONDITIONS, "outcome_type": "a number"})
        self.assertEqual((status, refused.get("error_type")), (400, "GuardianInputError"), refused)

    def test_nothing_is_computed_before_guardian_has_answered(self):
        with mock.patch.object(nonparametric_views.nonparametric_calculator, "friedman") as computed:
            with mock.patch.object(GuardianCore, "decide", side_effect=GuardianInputError("Guardian was asked")) as asked:
                status, answer = self.post({"groups": CONDITIONS})
        self.assertEqual((status, answer.get("error"), asked.call_count, computed.call_count), (400, "Guardian was asked", 1, 0))

    def test_nothing_is_computed_for_a_request_that_guardian_stops(self):
        with mock.patch.object(nonparametric_views.nonparametric_calculator, "friedman") as computed:
            status, _answer = self.post({"groups": CONDITIONS[:2]})
        self.assertEqual((status, computed.call_count), (422, 0))

    def test_the_test_is_computed_on_the_rows_that_guardian_read(self):
        rows = [list(row) for row in SUBJECTS]
        rows[4][2] = None
        seen = []
        calculator = nonparametric_views.nonparametric_calculator
        with mock.patch.object(calculator, "friedman", side_effect=lambda matrix: seen.append(np.array(matrix)) or type(calculator).friedman(calculator, matrix)):
            self.ran({"measurements": rows})
        (matrix,) = seen
        self.assertEqual(matrix.tolist(), SUBJECTS[:4] + SUBJECTS[5:])


class TheRouteStandsAmongThoseThatAskGuardianTest(TestCase):
    def test_the_route_is_sorted_as_one_that_asks_guardian_itself(self):
        self.assertIn("api/v1/nonparametric/friedman/", sorted_routes.ASKS_GUARDIAN)
        self.assertNotIn("api/v1/nonparametric/friedman/", sorted_routes.NOT_YET)


class TheQuestionARoutePutsToGuardianTest(TestCase):
    """`guardian_first.ask`: what a route that computes a test gets back from Guardian."""

    A, B = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0], [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4]

    def test_a_test_of_independent_groups_runs_and_is_named_by_the_registry(self):
        try:
            asked = guardian_first.ask("t_test", [self.A, self.B], {})       # a name that the registry resolves to a procedure
        except KeyError as error:
            self.fail(f"the name of the test was not resolved to its procedure: {error}")
        self.assertEqual((asked.procedure, asked.test_name, asked.runs, asked.reason), ("welch_t", "Welch's t-test", True, None))
        self.assertEqual([list(group) for group in asked.groups], [self.A, self.B])
        self.assertEqual(asked.report["procedure"], "welch_t")

    def test_a_matched_test_runs_only_with_a_statement_on_the_rows(self):
        stopped = guardian_first.ask("paired_t", [self.A, self.B], {})
        self.assertEqual((stopped.runs, stopped.report["can_proceed"]), (False, False))
        self.assertEqual(stopped.reason, stopped.report["notes"][0])
        self.assertTrue(stopped.reason.startswith("Paired t-test does not run: Matching was not assessed"), stopped.reason)
        # the request to a route of a matched test is that statement
        by_the_route = guardian_first.ask("paired_t", [self.A, self.B], {}, design="paired")
        self.assertEqual((by_the_route.runs, by_the_route.report["design"][0]["basis"]), (True, "declared, read from the requested test, not verified"))
        # and a request can make it itself
        declared = guardian_first.ask("paired_t", [self.A, self.B], {"matched": True})
        self.assertEqual((declared.runs, declared.report["design"][0]["basis"]), (True, "declared"))

    def test_what_the_request_declares_is_read_strictly(self):
        for body, sentence in (({"matched": "true"}, '"matched" must be true or false.'), ({"declared_independent": 1}, '"declared_independent" must be true or false.'),
                               ({"alpha": "0.05x"}, None), ({"alpha": None}, None)):
            with self.assertRaises(GuardianInputError) as refused:
                guardian_first.ask("paired_t", [self.A, self.B], body)
            if sentence:
                self.assertEqual(str(refused.exception), sentence)


@override_settings(**SETTINGS)
class TheDocumentsAndTheRouteTest(Posts, TestCase):
    def test_the_formula_of_this_module_is_the_test(self):
        statistic, p = friedman_of_rows(SUBJECTS)
        self.assertAlmostEqual(statistic, float(AS_CONDITIONS.statistic), places=9)
        self.assertAlmostEqual(p, float(AS_CONDITIONS.pvalue), places=12)

    def test_the_example_of_the_api_documentation_is_answered_as_it_says(self):
        from pathlib import Path

        from django.conf import settings

        text = (Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        example = text[text.index("#### Example: Friedman test"):text.index("### Power Analysis")]
        blocks = example.split("```json\n")
        self.assertEqual(len(blocks), 3)
        self.assertIn("**Request** to `POST /api/v1/nonparametric/friedman/`:", blocks[0])
        request, shown = json.loads(blocks[1].split("```")[0]), json.loads(blocks[2].split("```")[0])
        self.assertEqual(request, {"groups": CONDITIONS})
        answer = self.ran(request)
        self.assertEqual(sorted(shown), ["guardian", "procedure", "read", "results", "success", "test_name"])
        for key in ("success", "procedure", "test_name", "read"):
            self.assertEqual(answer[key], shown[key], key)
        for part in ("results", "guardian"):
            self.assertGreater(len(shown[part]), 4, part)
            for key, written in shown[part].items():
                self.assertEqual(answer[part][key], written, f"{part}.{key}")
        for sentence in ("`groups` holds one list for each condition, and the i-th value of each list belongs to the i-th subject. "
                         "`measurements` holds one row for each subject. A request that sends both is answered 400, and so is one that sends "
                         "`data`.", "the status is 422: `error` holds the sentence of the decision, `results` is null and `guardian` holds the "
                         "decision."):
            self.assertIn(sentence, " ".join(example.split()))

