"""The sentence on a decision that stopped is the reason it stopped.

The answer of a Guardian check opens with one sentence on the decision. For a test that does not run it was
the first note of the decision, and when rows had been removed for missing values the first note was the one
that says how many: the answer was headed "3 unit(s) with a missing value were removed", at the level "danger",
where the reason was that one complete pair is not enough for a paired t-test.
"""
import dataclasses

from django.test import override_settings
from rest_framework.test import APITestCase

from core.guardian.guardian_core import GuardianCore

NAN = float("nan")
ONE_COMPLETE_PAIR = ([1.0, NAN, 3.0, NAN], [NAN, 2.0, 3.5, NAN])
TOO_FEW = ("Paired t-test does not run: This test needs at least 2 complete rows. 1 remained after the rows with a "
           "missing value were removed.")


class TheVerdictOfAStoppedDecisionTest(APITestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_rows_were_removed_and_the_test_does_not_run(self):
        report = self.guardian.check(list(ONE_COMPLETE_PAIR), test_type="paired_t", design="paired")
        self.assertEqual(report.status, "blocked")
        self.assertEqual(list(report.notes), ["3 unit(s) with a missing value were removed", TOO_FEW])
        self.assertEqual(report.verdict(), {"level": "danger", "message": TOO_FEW})

    def test_values_were_removed_and_the_design_was_not_declared(self):
        report = self.guardian.check([[1.0, NAN, 3.0, 4.0, 5.5], [1.5, 2.0, 3.5, NAN, 6.0]], test_type="paired_t")
        self.assertEqual(report.status, "blocked")
        self.assertEqual(report.notes[0], "1 missing value(s) were removed from group 1")
        self.assertEqual(report.verdict()["message"],
                         "Paired t-test does not run: Matching was not assessed: the design was not declared as matched "
                         "and no identifiers were supplied.")

    def test_another_test_runs_and_a_note_stands_before_the_one_that_says_so(self):
        report = self.guardian.check({"observed": [[3, 1], [1, 3]]}, test_type="chi_square", declared_independent=True)
        self.assertTrue(report.rerouted)
        says_so = report.notes[0]
        self.assertIn(" was not used: ", says_so)
        self.assertEqual(report.verdict(), {"level": "warning", "message": says_so})
        with_a_note_before = dataclasses.replace(report, notes=["a note on something else", *report.notes])
        self.assertEqual(with_a_note_before.verdict(), {"level": "warning", "message": says_so})

    def test_a_decision_without_such_a_note_keeps_its_first_note_or_the_general_sentence(self):
        report = self.guardian.check(list(ONE_COMPLETE_PAIR), test_type="paired_t", design="paired")
        only_another_note = dataclasses.replace(report, notes=["3 unit(s) with a missing value were removed"])
        self.assertEqual(only_another_note.verdict()["message"], "3 unit(s) with a missing value were removed")
        without_notes = dataclasses.replace(report, notes=[])
        self.assertEqual(without_notes.verdict()["message"], "The requested test does not run on this request.")

    @override_settings(RATE_LIMIT_ENABLED=False)
    def test_the_answer_of_the_check_opens_with_the_reason(self):
        first, second = ([None if value != value else value for value in column] for column in ONE_COMPLETE_PAIR)
        response = self.client.post("/api/guardian/check/", {"data": [first, second], "test_type": "paired_t", "design": "paired"},
                                    format="json", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200, response.content[:200])
        said = response.json()["guardian_status"]
        self.assertEqual((said["level"], said["message"]), ("danger", TOO_FEW))
