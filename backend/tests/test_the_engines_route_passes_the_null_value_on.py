"""POST /api/v1/autonomous/cascade/ tests one column of values against the value the request names.

The engine takes a null value ("mu0") for a test on one column. Its route did not read the field:
a one-sample t-test was always a test against 0, whatever the request held, and nothing in the
answer said so.

The route passes "mu0" on as it was sent. The answer says what the column was tested against
("null_value": the request's value, or 0 when the request sent none). A value that is no finite
number is the caller's error. And a request that sends "mu0" with two columns or more, or with a
table, is refused: the test compares the columns with each other, the field would change nothing,
and such a request is never answered as if it had sent none.
"""

import json

import numpy as np
from django.test import Client, TestCase, override_settings
from scipy import stats

from core.guardian.guardian_core import GuardianInputError
from core.services.cascade_engine import AutonomousCascadeEngine

URL = "/api/v1/autonomous/cascade/"
COLUMN = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6]
OTHER = [5.9, 6.4, 6.1, 6.8, 5.7, 6.6, 7.0, 6.2, 6.5, 6.3]
TABLE = {"observed": [[30, 20], [25, 35]]}
NOT_A_NUMBER = "the null value (mu0) must be a finite number"


def not_used(sent):
    return ('"mu0" is the value that one column of values is tested against. The data of this request are '
            f'{sent}, so "mu0" would not be used. Leave it out.')


class AnErrorIsAnAnswer(Client):
    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheNullValueTest(TestCase):
    client_class = AnErrorIsAnAnswer

    def post(self, body, status=200):
        response = self.client.post(URL, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    # ---- one column -------------------------------------------------------------------------------------
    def test_a_one_sample_t_test_is_against_the_value_the_request_names(self):
        for mu0 in (5, 5.4, -2, 0, 0.0, 1e-3, 5.41):
            with self.subTest(mu0=mu0):
                answer = self.post({"test": "one_sample_t", "data": [COLUMN], "mu0": mu0})
                expected = stats.ttest_1samp(COLUMN, mu0)
                result = answer["result"]
                self.assertAlmostEqual(result["statistic"], float(expected.statistic), delta=1e-9 * max(1.0, abs(float(expected.statistic))))
                self.assertAlmostEqual(result["p_value"], float(expected.pvalue), delta=1e-9 * float(expected.pvalue))
                self.assertEqual(answer.get("null_value"), float(mu0))
                # the effect size is of the difference from that value
                self.assertAlmostEqual(result["effect_size"], (np.mean(COLUMN) - mu0) / np.std(COLUMN, ddof=1), places=10)

    def test_without_the_field_the_test_is_against_0_and_the_answer_says_so(self):
        answer = self.post({"test": "one_sample_t", "data": [COLUMN]})
        expected = stats.ttest_1samp(COLUMN, 0.0)
        self.assertAlmostEqual(answer["result"]["statistic"], float(expected.statistic), places=9)
        self.assertEqual(answer.get("null_value"), 0.0)
        # the two tests differ on this column, so a field that was not read would show
        self.assertGreater(float(expected.statistic) / float(stats.ttest_1samp(COLUMN, 5).statistic), 10)

    def test_the_tests_on_one_column_of_differences_use_it_too(self):
        """A column of values minus 5, as it is typed, is the column of differences from 5."""
        typed = [0.1, -0.2, 1.0, 0.5, -0.1, 0.7, 1.2, 0.0, 0.3, 0.6]
        self.assertEqual([round(value - 5, 10) for value in COLUMN], typed)
        for test in ("paired_t", "wilcoxon_signed_rank", "sign_test"):
            with self.subTest(test=test):
                with_the_field = self.post({"test": test, "data": [COLUMN], "mu0": 5, "declared_independent": True})
                as_differences = self.post({"test": test, "data": [typed], "declared_independent": True})
                against_zero = self.post({"test": test, "data": [COLUMN], "declared_independent": True})
                self.assertIsNotNone(with_the_field["result"])
                self.assertAlmostEqual(with_the_field["result"]["p_value"], as_differences["result"]["p_value"], places=12)
                self.assertNotAlmostEqual(with_the_field["result"]["p_value"], against_zero["result"]["p_value"], places=4)
                self.assertEqual((with_the_field.get("null_value"), as_differences.get("null_value"), against_zero.get("null_value")), (5.0, 0.0, 0.0))
        paired = self.post({"test": "paired_t", "data": [COLUMN], "mu0": 5, "declared_independent": True})["result"]
        self.assertAlmostEqual(paired["p_value"], float(stats.ttest_1samp(COLUMN, 5).pvalue), places=12)

    # ---- two columns or more, and a table ------------------------------------------------------------------
    REQUESTS = (
        ({"test": "welch_t", "data": [COLUMN, OTHER], "declared_independent": True}, "2 columns of values"),
        ({"test": "independent_t", "data": [COLUMN, OTHER], "declared_independent": True}, "2 columns of values"),
        ({"test": "paired_t", "data": [COLUMN, OTHER], "matched": True}, "2 columns of values"),
        ({"test": "pearson", "data": [COLUMN, OTHER]}, "2 columns of values"),
        ({"test": "welch_anova", "data": [COLUMN, OTHER, COLUMN[::-1]], "declared_independent": True}, "3 columns of values"),
        ({"test": "chi_square_independence", "data": TABLE, "declared_independent": True}, "a table of counts"),
    )

    def test_a_request_that_sends_it_where_it_would_not_be_used_is_refused(self):
        for body, sent in self.REQUESTS:
            for mu0 in (5, 0, 0.0, -1.5):
                with self.subTest(test=body["test"], mu0=mu0):
                    refusal = self.post(dict(body, mu0=mu0), status=400)
                    self.assertEqual(refusal, {"error": not_used(sent), "error_type": "GuardianInputError"})

    def test_it_is_refused_whether_or_not_the_test_would_have_run(self):
        """Two columns for a paired test, and nothing declared: the test does not run, and the report
        says why. With "mu0" the caller hears of the field at once, and not after the declaration is added."""
        body = {"test": "paired_t", "data": [COLUMN, OTHER]}
        stopped = self.post(body)
        self.assertIsNone(stopped["result"])
        self.assertTrue(any("does not run" in note for note in stopped["guardian_report"]["notes"]))
        self.assertEqual(self.post(dict(body, mu0=5), status=400)["error"], not_used("2 columns of values"))

    def test_the_same_requests_without_it_are_answered_and_name_no_null_value(self):
        for body, _sent in self.REQUESTS:
            with self.subTest(test=body["test"]):
                answer = self.post(body)
                self.assertIsNotNone(answer["result"], answer["guardian_report"].get("notes"))
                self.assertIn("null_value", answer)
                self.assertIsNone(answer["null_value"])

    # ---- what is no number -----------------------------------------------------------------------------------
    def test_a_value_that_is_no_finite_number_is_the_callers_error(self):
        for mu0 in (None, "5", "", "five", True, False, [5], {"value": 5}, 10 ** 400, -(10 ** 400)):
            with self.subTest(mu0=str(mu0)[:20]):
                refusal = self.post({"test": "one_sample_t", "data": [COLUMN], "mu0": mu0}, status=400)
                self.assertEqual(refusal, {"error": NOT_A_NUMBER, "error_type": "GuardianInputError"})
        # no text is turned into a number: "5" is refused where 5 is read
        self.assertEqual(self.post({"test": "one_sample_t", "data": [COLUMN], "mu0": 5})["null_value"], 5.0)

    def test_a_request_that_is_stopped_for_another_reason_says_that_reason(self):
        answer = self.post({"test": "welch_t", "data": [COLUMN], "mu0": 5})
        self.assertIsNone(answer["result"])
        self.assertIsNone(answer["null_value"])
        self.assertTrue(any("does not run" in note for note in answer["guardian_report"]["notes"]), answer["guardian_report"]["notes"])

    # ---- the engine itself ----------------------------------------------------------------------------------
    def test_the_engine_refuses_and_reports_in_the_same_way(self):
        engine = AutonomousCascadeEngine()
        with self.assertRaises(GuardianInputError) as refused:
            engine.execute_with_cascade([COLUMN, OTHER], "welch_t", declared_independent=True, mu0=5)
        self.assertEqual(str(refused.exception), not_used("2 columns of values"))
        with self.assertRaises(GuardianInputError) as refused:
            engine.execute_with_cascade([COLUMN], "one_sample_t", mu0=None)
        self.assertEqual(str(refused.exception), NOT_A_NUMBER)
        self.assertIsNone(engine.execute_with_cascade([COLUMN, OTHER], "welch_t", declared_independent=True).null_value)
        self.assertEqual(engine.execute_with_cascade([COLUMN], "one_sample_t").null_value, 0.0)
        self.assertEqual(engine.execute_with_cascade([COLUMN], "one_sample_t", mu0=5.4).null_value, 5.4)

    def test_the_callers_of_the_engine_that_send_no_null_value_are_as_they_were(self):
        """The manuscript check and the question path call the engine without the field."""
        from pathlib import Path

        from django.conf import settings

        backend = Path(settings.BASE_DIR)
        for name in ("core/manuscript/reanalysis_engine.py", "core/services/autonomous_query_handler.py"):
            source = (backend / name).read_text(encoding="utf-8")
            self.assertIn("execute_with_cascade(", source, name)
            self.assertNotIn("mu0", source, name)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTwoDocumentsTest(TestCase):
    """The section of the API documentation on the route, and the section of the release notes."""

    client_class = AnErrorIsAnAnswer

    def setUp(self):
        from pathlib import Path

        from django.conf import settings

        self.docs = Path(settings.BASE_DIR).parent / "docs"

    def post(self, body, status=200):
        response = self.client.post(URL, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def test_the_example_of_the_api_documentation_is_answered_as_it_says(self):
        text = (self.docs / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        section = text[text.index("### POST `/api/v1/autonomous/cascade/`"):text.index("### POST `/api/v1/autonomous/translate/`")]
        blocks = section.split("```json\n")
        self.assertEqual(len(blocks), 3)
        request, shown = json.loads(blocks[1].split("```")[0]), json.loads(blocks[2].split("```")[0])
        answer = self.post(request)
        self.assertEqual((request["test"], request["mu0"], request["data"]), ("one_sample_t", 5, [COLUMN]))
        self.assertEqual(sorted(shown), ["assumptions_satisfied", "confidence_score", "final_test", "n_cascades", "null_value",
                                         "original_test", "result"])
        for key, written in shown.items():
            if key != "result":
                self.assertEqual(answer[key], written, key)
        self.assertEqual(sorted(answer["result"]), sorted(shown["result"]))
        for key, written in shown["result"].items():
            if isinstance(written, float):
                self.assertAlmostEqual(answer["result"][key], written, delta=1e-9 * max(abs(written), 1e-300), msg=key)
            else:
                self.assertEqual(answer["result"][key], written, key)
        self.assertAlmostEqual(shown["result"]["statistic"], float(stats.ttest_1samp(COLUMN, 5).statistic), places=9)
        self.assertEqual(shown["null_value"], 5.0)
        # the two keys the text says it leaves out are in the answer
        self.assertEqual(sorted(set(answer) - set(shown)), ["cascade_path", "guardian_report"])
        flat = " ".join(section.split())
        for needed in ("Runs the test that the request names, after Guardian has assessed the request. No other test is put in its place.",
                       "`mu0` is the value that one column of values is tested against, 0 when it is left out. It is a number. A request "
                       "that sends it with two columns or more, or with a table, is answered 400",
                       "`max_cascades` is accepted and ignored."):
            self.assertIn(needed, flat)
        self.assertNotIn("automatically cascades", text)
        # a request with the field that the text says is ignored is answered as one without it
        with_it, without_it = self.post(dict(request, max_cascades=3)), self.post(request)
        self.assertEqual(with_it["result"], without_it["result"])

    def test_the_example_of_the_release_notes(self):
        text = (self.docs / "RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8")
        start = text.index("## The engine's route tests one column against the value the request names")
        flat = " ".join(text[start:text.index("\n## ", start + 1)].split())
        result = self.post({"test": "one_sample_t", "data": [COLUMN], "mu0": 5})
        against_zero = stats.ttest_1samp(COLUMN, 0.0)
        self.assertIn("Example: the ten values 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6 with `\"test\": \"one_sample_t\"` and "
                      f"`\"mu0\": 5`. The code of version 1.2.0 returns t = {against_zero.statistic:.2f}, which is the test against 0. Version "
                      f"1.3.0 returns t = {result['result']['statistic']:.3f}, p = {result['result']['p_value']:.4f} and "
                      f"`\"null_value\": {result['null_value']}`.", flat)
        self.assertIn(f'answered 400, "{NOT_A_NUMBER}"', flat)
        self.assertEqual(f"{against_zero.statistic:.2f}", "36.21")

