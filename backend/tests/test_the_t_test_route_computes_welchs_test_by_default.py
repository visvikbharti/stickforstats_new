"""
POST /api/v1/stats/ttest/ computes Welch's t-test unless the request asks for equal variances.

A two-sample request that said nothing about the variances was answered with Student's t-test,
which pools them. The route now follows the rule of the engine: Welch's t-test is the default, and
Student's is computed only when the request asks for equal variances. The answer names the test
that ran, by its name in the Guardian registry ("procedure") and by its label ("test_name").

The check of equal variances is taken from the engine's decision for the test that ran, and is
worded by the registry. For Welch's test equal variances are no assumption: the check is reported
for information, it is neither met nor unmet, and no sentence of the answer advises another test
because of it. For Student's test it is an assumption: unmet, it is the registry's warning, with
its reason and the test the registry names beside it.
"""

import json

from django.test import Client, TestCase, override_settings
from scipy import stats

from api.v1.cache_utils import CACHE_SCHEMA_VERSION
from core.guardian import procedures

SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "welch-by-default"}})
URL, CHECK = "/api/v1/stats/ttest/", "/api/guardian/check/"

A = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3]          # nine values of small spread
B = [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4, 6.0]          # nine values of like spread
C = [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]             # eight values of a spread ten times as large
WELCH, STUDENT = "welch_t", "independent_t"


class AnErrorIsAnAnswer(Client):
    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


@override_settings(**SETTINGS)
class TheTTestRouteTest(TestCase):
    client_class = AnErrorIsAnAnswer

    def post(self, body, url=URL, status=200):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def two(self, second=C, status=200, **more):
        return self.post(dict({"test_type": "two_sample", "data1": A, "data2": second}, **more), status=status)

    def ran(self, answer, equal_var, second=C):
        """The answer is the two-sample t-test with or without the pooled variance, as SciPy computes it."""
        expected = stats.ttest_ind(A, second, equal_var=equal_var)
        result = answer["high_precision_result"]
        self.assertAlmostEqual(float(result["t_statistic"]), float(expected.statistic), places=10)
        self.assertAlmostEqual(float(result["p_value"]), float(expected.pvalue), delta=1e-10 * float(expected.pvalue))
        self.assertAlmostEqual(float(result["df"]), float(expected.df), places=8)
        low, high = expected.confidence_interval(0.95)
        self.assertAlmostEqual(float(result["ci_lower"]), float(low), places=8)
        self.assertAlmostEqual(float(result["ci_upper"]), float(high), places=8)

    def test_the_two_tests_differ_on_these_samples(self):
        student, welch = stats.ttest_ind(A, C, equal_var=True), stats.ttest_ind(A, C, equal_var=False)
        self.assertGreater(abs(float(student.df) - float(welch.df)), 5)
        self.assertGreater(float(welch.pvalue) / float(student.pvalue), 3)

    def test_a_request_that_says_nothing_of_the_variances_gets_welchs_test(self):
        for body in ({}, {"equal_var": False}, {"equal_variance": False}, {"equal_var": None}, {"parameters": {"equal_var": False}},
                     {"parameters": {"equal_var": None}}, {"parameters": {}}):
            with self.subTest(body=body):
                answer = self.two(**body)
                self.ran(answer, equal_var=False)
                self.assertEqual((answer["procedure"], answer["test_name"]), (WELCH, "Welch's t-test"))
                self.assertEqual(answer["test_type"], "two_sample")

    def test_students_test_is_computed_when_the_request_asks_for_equal_variances(self):
        for body in ({"equal_var": True}, {"equal_variance": True}, {"parameters": {"equal_var": True}}):
            with self.subTest(body=body):
                answer = self.two(**body)
                self.ran(answer, equal_var=True)
                self.assertEqual((answer["procedure"], answer["test_name"]), (STUDENT, "Student's t-test (equal variances)"))

    def test_the_names_are_the_registrys(self):
        for procedure, body in ((WELCH, {"test_type": "two_sample", "data1": A, "data2": C}),
                                (STUDENT, {"test_type": "two_sample", "data1": A, "data2": C, "equal_var": True}),
                                ("one_sample_t", {"test_type": "one_sample", "data1": A, "mu": 5}),
                                ("paired_t", {"test_type": "paired", "data1": A, "data2": B})):
            answer = self.post(body)
            self.assertEqual((answer["procedure"], answer["test_name"]), (procedure, procedures.REGISTRY[procedure].label))
        # a test on one column, and a paired test, have no check of equal variances
        self.assertNotIn("equal_variance", self.post({"test_type": "one_sample", "data1": A, "mu": 5})["assumptions"])
        self.assertNotIn("equal_variance", self.post({"test_type": "paired", "data1": A, "data2": B})["assumptions"])

    def test_inside_parameters_the_field_is_true_or_false(self):
        """Python reads the text "no" as true: such a request got Student's t-test."""
        for value in ("no", "yes", "false", 1, 0, [], {"value": True}):
            with self.subTest(value=repr(value)):
                answer = self.two(status=400, parameters={"equal_var": value})
                self.assertEqual(answer, {"error": '"equal_var" must be true or false.'})

    def test_the_comparison_and_the_validation_are_of_the_test_that_ran(self):
        default, asked = self.two(), self.two(equal_var=True)
        for answer, equal_var in ((default, False), (asked, True)):
            expected = stats.ttest_ind(A, C, equal_var=equal_var)
            self.assertAlmostEqual(float(answer["standard_precision_result"]["p_value"]), float(expected.pvalue), delta=1e-12)
            self.assertAlmostEqual(float(answer["standard_precision_result"]["t_statistic"]), float(expected.statistic), places=10)
        # the validation of a request without the field is the validation of the same request with "equal_var": false
        self.assertEqual(default["validation"], self.two(equal_var=False)["validation"])

    # ---- the check of equal variances ----------------------------------------------------------------
    def from_the_engine(self, procedure, second):
        """What the engine's decision says of equal variances, read from Guardian's check."""
        report = self.post({"test_type": procedure, "data": [A, second], "declared_independent": True, "outcome_type": "continuous"}, url=CHECK)
        found = [entry for entry in report["information"] + report["violations"] if entry["assumption"] == "variance_homogeneity"]
        return report, found

    def entry_of_the_registry(self, procedure):
        return next(a for a in procedures.REGISTRY[procedure].assumptions if a.name == "equal_variance")

    def test_for_welchs_test_the_check_is_information(self):
        entry = self.entry_of_the_registry(WELCH)
        self.assertEqual((entry.on_violation, entry.why, entry.alternative), ("inform", "Not an assumption of Welch's test.", None))
        for second, status_of_the_check in ((C, "violated"), (B, "satisfied")):
            with self.subTest(status=status_of_the_check):
                answer = self.two(second=second)
                check = answer["assumptions"]["equal_variance"]
                report, found = self.from_the_engine(WELCH, second)
                self.assertEqual({key: check[key] for key in ("procedure", "reported_as", "reason", "counterpart", "status", "is_met", "severity")},
                                 {"procedure": WELCH, "reported_as": "information", "reason": "Not an assumption of Welch's test.",
                                  "counterpart": None, "status": status_of_the_check, "is_met": None, "severity": None})
                self.assertEqual(report["violations"], [])
                if status_of_the_check == "violated":
                    # the numbers are the engine's, for the same samples
                    self.assertEqual(len(found), 1)
                    self.assertEqual((check["test_name"], check["test_statistic"], check["p_value"]),
                                     (found[0]["test_name"], found[0]["statistic"], found[0]["p_value"]))
                    self.assertEqual(found[0]["message"], "Not an assumption of Welch's test. " + check["message"])
                # no sentence of the answer advises another test
                self.assertEqual(answer["recommendations"], [])
                self.assertNotIn("recommended", json.dumps(answer))

    def test_for_students_test_the_check_is_the_registrys_warning(self):
        entry = self.entry_of_the_registry(STUDENT)
        self.assertEqual((entry.on_violation, entry.alternative), ("warn", WELCH))
        answer = self.two(equal_var=True)
        check = answer["assumptions"]["equal_variance"]
        report, found = self.from_the_engine(STUDENT, C)
        self.assertEqual(len(found), 1)
        self.assertEqual({key: check[key] for key in ("procedure", "reported_as", "reason", "counterpart", "status", "is_met")},
                         {"procedure": STUDENT, "reported_as": "assumption", "reason": entry.why, "counterpart": WELCH,
                          "status": "violated", "is_met": False})
        self.assertEqual(check["reason"], "The pooled variance is wrong when variances differ, most of all with unequal n.")
        # graded as the engine grades it for these samples; it never stops the test
        self.assertEqual(check["severity"], found[0]["severity"])
        self.assertIn(check["severity"], ("warning", "critical"))
        self.assertTrue(report["can_proceed"])
        self.assertEqual((check["test_name"], check["test_statistic"], check["p_value"], check["message"]),
                         (found[0]["test_name"], found[0]["statistic"], found[0]["p_value"], found[0]["message"]))
        # the warning stands in the block of the check; no sentence is made from it elsewhere
        self.assertEqual(answer["recommendations"], [])
        met = self.two(second=B, equal_var=True)["assumptions"]["equal_variance"]
        self.assertEqual((met["status"], met["is_met"], met["severity"], met["counterpart"]), ("satisfied", True, None, WELCH))

    def test_a_check_that_could_not_be_made_is_not_counted_as_met(self):
        answer = self.post({"test_type": "two_sample", "data1": [5, 5, 5, 5, 5], "data2": [7, 7, 7, 7, 7]})
        check = answer["assumptions"]["equal_variance"]
        self.assertEqual((check["status"], check["is_met"], check["p_value"], check["test_statistic"]), ("not_evaluated", None, None, None))
        self.assertTrue(check["message"].startswith("The check was not made: "), check["message"])
        self.assertEqual(check["reported_as"], "information")

    def test_the_example_of_the_api_documentation_is_answered_as_it_says(self):
        """Its request was {"test_type": "independent", "group1": ..., "group2": ...}, which the route answers with status 400."""
        from pathlib import Path

        from django.conf import settings

        text = (Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        example = text[text.index("#### Example: T-Test"):text.index("### Regression Analysis")]
        blocks = example.split("```json\n")
        request = json.loads(blocks[1].split("```")[0].split("\n", 1)[1])
        self.assertEqual(blocks[1].split("\n", 1)[0], "POST /api/v1/stats/ttest/")
        shown = json.loads(blocks[2].split("```")[0])
        answer = self.post(request)
        for key in ("test_type", "procedure", "test_name", "recommendations"):
            self.assertEqual(answer[key], shown[key], key)
        self.assertEqual(answer["assumptions"]["equal_variance"], shown["assumptions"]["equal_variance"])
        for key, written in shown["high_precision_result"].items():
            given = answer["high_precision_result"][key]
            if isinstance(written, str) and written.endswith("..."):
                self.assertTrue(str(given).startswith(written[:-3]), (key, given, written))
            else:
                self.assertEqual(given, written, key)
        # the request the documentation showed before is still refused
        self.post({"test_type": "independent", "group1": request["data1"], "group2": request["data2"]}, status=400)
        # and the lines for a shell show a request the route answers
        self.assertIn('"test_type": "two_sample",\n    "data1": [23.1, 25.4, 22.8, 24.5],\n    "data2": [28.3, 27.1, 29.5, 26.8]\n', text)
        self.post({"test_type": "two_sample", "data1": [23.1, 25.4, 22.8, 24.5], "data2": [28.3, 27.1, 29.5, 26.8]})

    def test_the_cached_answers_of_the_older_default_are_not_served(self):
        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 8)


@override_settings(**SETTINGS)
class ThePagesAndTheServerTest(TestCase):
    """The tests of /modules/t-test-real and of /enhanced-analysis render answers that were captured
    from the route (frontend/src/modules/__tests__/fixtures/tTestAnswers.json). They are the server's
    answers still, and two of the requests are those the pages make with their own examples."""

    client_class = AnErrorIsAnAnswer

    def same(self, given, captured, where):
        if isinstance(captured, dict):
            self.assertEqual(sorted(given), sorted(captured), where)
            for key, value in captured.items():
                self.same(given[key], value, f"{where}.{key}")
        elif isinstance(captured, list):
            self.assertEqual(len(given), len(captured), where)
            for index, value in enumerate(captured):
                self.same(given[index], value, f"{where}[{index}]")
        elif isinstance(captured, bool) or captured is None:
            self.assertIs(given, captured, where)
        elif isinstance(captured, (int, float)):
            self.assertAlmostEqual(given, captured, delta=1e-9 * max(abs(captured), 1e-300), msg=where)
        else:
            try:
                number = float(captured)
            except ValueError:
                self.assertEqual(given, captured, where)
            else:
                self.assertAlmostEqual(float(given), number, delta=1e-9 * max(abs(number), 1e-300), msg=where)

    def the_validation(self, given, captured, where):
        """The block "validation" of an answer depends on the machine, and is held apart from the rest.

        The route compares its result with SciPy and with statsmodels, and with R where R is installed on the
        machine; how closely each comparison agrees differs with the processor. The saved answers come from a machine
        with R, so they count three comparisons, and a machine without R counts two."""
        from core.validation_framework import StatisticalValidator

        self.assertEqual(sorted(given), ["average_accuracy", "passed", "summary", "total_tests"], where)
        self.assertEqual(sorted(captured), sorted(given), where)
        self.assertEqual(captured["total_tests"], 3, where)
        self.assertEqual(given["total_tests"], 3 if StatisticalValidator().r_available else 2, where)
        self.assertIn(given["passed"], range(given["total_tests"] + 1), where)
        self.assertEqual(given["summary"], f'{given["passed"]}/{given["total_tests"]} tests passed', where)
        self.assertIsInstance(given["average_accuracy"], float, where)

    def setUp(self):
        from pathlib import Path

        from django.conf import settings

        self.src = Path(settings.BASE_DIR).parent / "frontend" / "src"
        self.captured = json.loads((self.src / "modules/__tests__/fixtures/tTestAnswers.json").read_text(encoding="utf-8"))

    def test_each_captured_request_gets_the_captured_answer(self):
        self.assertEqual(sorted(self.captured), ["enhanced_analysis", "groups_of_unlike_spread", "groups_of_unlike_spread_with_equal_variances",
                                                 "t_test_real", "t_test_real_a_group_of_two_values", "t_test_real_with_equal_variances"])
        for name, pair in self.captured.items():
            response = self.client.post(URL, data=json.dumps(pair["request"]), content_type="application/json")
            self.assertEqual(response.status_code, 200, name)
            answer = response.json()
            answer.pop("_cache_hit", None)
            saved = dict(pair["answer"])
            self.the_validation(answer.pop("validation"), saved.pop("validation"), f"{name}.validation")
            self.same(answer, saved, name)

    def test_the_captured_answers_are_the_tests_the_requests_ask_for(self):
        """Each by SciPy: Welch's test where the request says nothing, Student's where it asks for equal variances."""
        for name, pair in self.captured.items():
            request, result = pair["request"], pair["answer"]["high_precision_result"]
            pooled = request.get("equal_var") is True
            expected = stats.ttest_ind(request["data1"], request["data2"], equal_var=pooled)
            self.assertEqual(pair["answer"]["procedure"], STUDENT if pooled else WELCH, name)
            self.assertAlmostEqual(float(result["p_value"]), float(expected.pvalue), delta=1e-9 * float(expected.pvalue), msg=name)
            self.assertAlmostEqual(float(result["df"]), float(expected.df), places=8, msg=name)

    def test_two_of_the_requests_are_those_of_the_pages_with_their_own_examples(self):
        def numbers(text):
            return [float(value) if "." in value else int(value) for value in text.split(", ")]

        page = (self.src / "modules/TTestRealBackend.jsx").read_text(encoding="utf-8")
        first = page[page.index("setSample1('") + len("setSample1('"):].split("'")[0]
        second = page[page.index("setSample2('") + len("setSample2('"):].split("'")[0]
        request = self.captured["t_test_real"]["request"]
        self.assertEqual((request["data1"], request["data2"]), (numbers(first), numbers(second)))
        self.assertEqual(sorted(request), ["data1", "data2", "options", "test_type"])
        page = (self.src / "pages/EnhancedStatisticalAnalysis.jsx").read_text(encoding="utf-8")
        example = page[page.index("case 'ttest':\n        setInputData('"):]
        first = example[example.index("setInputData('") + len("setInputData('"):].split("'")[0]
        second = example[example.index("setInputData2('") + len("setInputData2('"):].split("'")[0]
        request = self.captured["enhanced_analysis"]["request"]
        self.assertEqual(request, {"test_type": "two_sample", "data1": numbers(first), "data2": numbers(second)})

