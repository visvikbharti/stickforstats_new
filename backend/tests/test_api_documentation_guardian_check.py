"""docs/API_DOCUMENTATION.md says what POST /api/guardian/check/ answers, and it is so.

Until v1.3.0 this part of the document showed an answer that the server has never given (fields
called "overall_status" and "validators_run", a score of 0.92) and listed eight validators, two of
which do not exist. The part between two markers is now written from the server's answers: six
requests with their answers, a table of the request's fields, a table of the answer's fields, the
routes of the Guardian app, the procedures, the names of the checks and the names that are answered
"not assessed by Guardian". Each of them is compared here with the code.
"""
import inspect
import json
import math
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings

from core.guardian import procedures, urls, views
from core.guardian.guardian_core import GuardianCore

DOCUMENT = Path(settings.BASE_DIR).parent / "docs/API_DOCUMENTATION.md"
URL = "/api/guardian/check/"
START, END = "<!-- guardian-check:start -->", "<!-- guardian-check:end -->"
LEFT_OUT = ("data_summary", "visual_evidence")
EXAMPLE = re.compile(
    r"```json\nPOST " + re.escape(URL) + r"\n(?P<body>.+?)\n```\n\n\*\*Response\*\* \((?P<status>\d+)\)(?P<without>[^\n]*):\n```json\n(?P<answer>.+?)\n```",
    re.S)


def _same(expected, found):
    """Numbers may differ in the last digits between machines; nothing else may."""
    if isinstance(expected, bool) or isinstance(found, bool) or expected is None or found is None:
        return expected is found
    if isinstance(expected, (int, float)) and isinstance(found, (int, float)):
        return math.isclose(expected, found, rel_tol=1e-6, abs_tol=1e-9)
    if isinstance(expected, dict) and isinstance(found, dict):
        return set(expected) == set(found) and all(_same(expected[k], found[k]) for k in expected)
    if isinstance(expected, list) and isinstance(found, list):
        return len(expected) == len(found) and all(_same(a, b) for a, b in zip(expected, found))
    if isinstance(expected, str) and isinstance(found, str):
        # a sentence that quotes a number: the digits are compared as numbers
        numbers = r"-?\d+\.\d+(?:e-?\d+)?"
        if re.sub(numbers, "#", expected) != re.sub(numbers, "#", found):
            return False
        return all(math.isclose(float(a), float(b), rel_tol=1e-3, abs_tol=1e-9)
                   for a, b in zip(re.findall(numbers, expected), re.findall(numbers, found)))
    return expected == found


def _first_column(table):
    """The names in backticks in the first column of a table, row by row."""
    return [re.findall(r"`(\w+)`", line.split("|")[1]) for line in table.splitlines()[2:] if line.startswith("|")]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheCheckIsDocumentedAsItAnswersTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.document = DOCUMENT.read_text(encoding="utf-8")
        assert cls.document.count(START) == 1 and cls.document.count(END) == 1
        cls.section = cls.document[cls.document.index(START):cls.document.index(END)]
        cls.examples = [(json.loads(m["body"]), int(m["status"]), m["without"], json.loads(m["answer"]))
                        for m in EXAMPLE.finditer(cls.section)]

    def _post(self, body):
        return Client().post(URL, json.dumps(body), content_type="application/json")

    def test_every_documented_request_gets_the_documented_answer(self):
        self.assertEqual(len(self.examples), 6)
        for body, status, without, answer in self.examples:
            with self.subTest(test_type=body["test_type"], declared=sorted(set(body) - {"test_type", "data"})):
                response = self._post(body)
                self.assertEqual(response.status_code, status)
                found = response.json()
                left_out = [key for key in LEFT_OUT if key in found]
                # the line above the answer says which fields it leaves out, and it leaves out no other
                self.assertEqual(without, (", without " + " and ".join(f"`{key}`" for key in left_out)) if left_out else "")
                shown = {key: value for key, value in found.items() if key not in LEFT_OUT}
                self.assertTrue(_same(answer, shown), (answer, shown))

    def test_the_examples_show_every_kind_of_answer(self):
        kinds = [(status, answer.get("status"), "guardian" in answer) for _, status, _, answer in self.examples]
        self.assertEqual(sorted(kinds, key=str), sorted([
            (200, "clear", False), (200, "unverified", False), (200, "caveats", False), (200, "blocked", False),
            (200, None, True), (400, None, False)], key=str))
        by_status = {answer.get("status"): answer for _, status, _, answer in self.examples if status == 200}
        self.assertEqual(by_status["caveats"]["critical_findings"], ["variance_homogeneity"])    # a critical finding, and the test runs
        self.assertEqual((by_status["caveats"]["can_proceed"], by_status["caveats"]["selected"]), (True, "independent_t"))
        self.assertEqual((by_status["blocked"]["can_proceed"], by_status["blocked"]["selected"]), (False, None))
        self.assertIsNone(by_status["unverified"]["confidence_score"])
        marker = next(answer for _, _, _, answer in self.examples if "guardian" in answer)
        self.assertEqual(set(marker), {"test_type", "guardian"})
        refused = next(answer for _, status, _, answer in self.examples if status == 400)
        self.assertEqual(refused["error_type"], "UnknownTestTypeError")

    def test_the_table_of_the_answer_names_the_fields_of_the_answer(self):
        table = self.section[self.section.index("| Field of the answer |"):self.section.index("A request that names an analysis outside the registry")]
        named = [name for row in _first_column(table) for name in row]
        self.assertEqual(len(named), len(set(named)))
        answer = self._post(self.examples[0][0]).json()
        self.assertEqual(set(named), set(answer))
        # "confidence" stands only in an answer that has a score, and the table says so
        without_a_score = [answer for _, status, _, answer in self.examples if status == 200 and answer.get("confidence_score", 0) is None]
        self.assertTrue(without_a_score)
        for each in without_a_score:
            self.assertNotIn("confidence", each)
            self.assertIs(each["passed"], False)
        self.assertIn("`confidence` is `confidence_score` where the answer has a score, and is left out where it has none", table)
        self.assertLessEqual(set(LEFT_OUT), set(named))
        # and the three statements of the table that a request can decide
        sparse = self._post({"test_type": "chi_square", "data": {"observed": [[3, 1], [1, 3]]}, "declared_independent": True}).json()
        self.assertIn("| `can_proceed` | `false` when the requested test does not run: the request is stopped, or another test runs in its "
                      "place |", table)
        self.assertEqual((sparse["rerouted"], sparse["can_proceed"], sparse["selected"]), (True, False, "fisher_exact"))
        self.assertIn("`false` when an assessed assumption was violated; `null` otherwise |", table)
        statuses = {answer.get("status"): answer.get("assumptions_satisfied") for _, status, _, answer in self.examples if status == 200}
        self.assertEqual(statuses, {"clear": True, "unverified": None, "caveats": False, "blocked": None, None: None})

    def test_the_table_of_the_request_names_the_fields_the_server_reads(self):
        table = self.section[self.section.index("| Field | Type |"):self.section.index("| Field of the answer |")]
        fields = [row[0] for row in _first_column(table)]
        source = inspect.getsource(views.report_for_request)
        read = set(re.findall(r'payload\.get\("(\w+)"', source)) | set(views.YES_NO_FIELDS)
        self.assertEqual(sorted(fields), sorted(read))
        self.assertEqual(len(fields), 12)
        for default in ('| `test_type` | text | no (default `"t_test"`) |', "| `alpha` | number between 0 and 1 | no (default 0.05) |",
                        "| `mu0` | number | no (default 0) |", "| `check_assumptions` | `true` or `false` | no (default `true`) |"):
            self.assertIn(default, table)
        parameters = inspect.signature(GuardianCore.check).parameters
        self.assertEqual((parameters["alpha"].default, parameters["mu0"].default, parameters["check_assumptions"].default), (0.05, 0.0, True))
        self.assertEqual(source.count('payload.get("test_type"'), 1)       # the default is written once
        without_a_name = self._post({"data": self.examples[0][0]["data"]}).json()
        self.assertEqual((without_a_name["test_type"], without_a_name["procedure"]), ("t_test", "welch_t"))

    def test_what_the_table_says_a_column_and_an_identifier_may_be(self):
        table = self.section[self.section.index("| Field | Type |"):self.section.index("| Field of the answer |")]
        self.assertIn("A column holds numbers, and `null` for a missing value. A text (also a number written as text) or `true` and "
                      "`false` in the place of a number is refused with status 400.", table)
        first, second = [1.5, 2.5, 3.5, 2.0], [2.0, 3.0, 4.5, 3.5]
        for column in (["1.5", "2.5", "3.5", "2.0"], [True, False, True, True], [1.5, "high", 3.5, 2.0], [1.5, True, 3.5, 2.0]):
            response = self._post({"test_type": "welch_t", "data": [column, second], "declared_independent": True})
            self.assertEqual(response.status_code, 400, column)
        with_null = self._post({"test_type": "welch_t", "data": [[1.5, None, 3.5, 2.0], second], "declared_independent": True,
                                "outcome_type": "continuous"})
        self.assertEqual((with_null.status_code, with_null.json()["notes"]), (200, ["1 missing value(s) were removed from group 1"]))
        self.assertIn("Texts or whole numbers, each unit written one way: identifiers are compared as written (`KNOWN_ISSUES.md`). |", table)
        subjects = ["s1", "s2", "s3", "s4"]

        def answered(others, ours=subjects):
            response = self._post({"test_type": "welch_t", "data": [first, second], "unit_ids": [ours, others]})
            return response.status_code, response.json().get("can_proceed")

        self.assertEqual(answered(subjects), (200, False))                                  # one subject in both groups
        self.assertEqual(answered([subject.upper() for subject in subjects]), (200, True))  # compared as written
        self.assertEqual(answered(["s1 ", "t2", "t3", "t4"]), (400, None))                  # one subject written in two ways
        self.assertEqual(answered([1, 2, 3, 4]), (400, None))                               # texts in one group, numbers in the other
        self.assertEqual(answered([5, 6, 7, 8], ours=[1, 2, 3, 4]), (200, True))            # whole numbers in both
        self.assertEqual(answered([5, 6, 7, 8], ours=[1, 2, 3, 4.5]), (400, None))          # a number with decimals
        # a yes or a no
        self.assertIn("A yes/no field holds `true` or `false`: anything else, `null` and the text `\"true\"` included, is refused with "
                      "status 400. |", table)
        for name in ("matched", "declared_independent", "check_assumptions", "welch"):
            self.assertIn(f"| `{name}` | `true` or `false` |", table)
            for value in (None, "true"):
                response = self._post({"test_type": "welch_t", "data": [first, second], name: value})
                self.assertEqual(response.status_code, 400, (name, value))      # the status first: an answer need not hold an error
                self.assertEqual(response.json()["error"], f'"{name}" must be true or false.')

    def test_the_routes_it_lists_are_the_routes_of_the_guardian_app(self):
        table = self.section[self.section.index("| Method | Endpoint |"):self.section.index("**The checks.**")]
        listed = re.findall(r"^\| (GET|POST) \| `/api/guardian/([^`]*)` \|", table, re.M)
        mounted = []
        for pattern in urls.urlpatterns:
            methods = [m.upper() for m in ("get", "post") if hasattr(pattern.callback.view_class, m)]
            self.assertEqual(len(methods), 1, pattern.name)
            mounted.append((methods[0], str(pattern.pattern).replace("<str:test_type>", "<test_type>")))
        self.assertEqual(sorted(listed), sorted(mounted))
        self.assertEqual(len(listed), 12)
        for path in ("requirements/", "requirements/welch_t/"):
            self.assertEqual(Client().get(f"/api/guardian/{path}").status_code, 401)        # "sign-in required"
        self.assertEqual(table.count("(sign-in required)"), 2)

    def test_the_procedures_the_checks_and_the_names_that_are_not_assessed(self):
        labels = [spec.label for spec in procedures.REGISTRY.values()]
        self.assertIn(f"It has rules for {len(labels)} procedures (`backend/core/guardian/procedures.py`): {', '.join(labels)}. "
                      'A request that names another analysis is answered "not assessed by Guardian".', self.section)
        checks = []
        for key in procedures.REGISTRY:
            for name in procedures.requirements(key) + procedures.informational(key):
                if name not in checks:
                    checks.append(name)
        self.assertIn("**The checks.** A report names its checks as follows: " + ", ".join(f"`{name}`" for name in checks)
                      + ". Which of them are made depends on the procedure.", self.section)
        # every one of them appears in an answer of the check under that name
        seen = set()
        for _, status, _, answer in self.examples:
            for key in ("assumptions_checked",):
                seen |= set(answer.get(key, []))
            seen |= {entry["assumption"] for entry in answer.get("information", [])}
        self.assertLessEqual(seen, set(checks))
        self.assertGreaterEqual(len(seen), 5)
        names = GuardianCore().names_not_assessed()
        self.assertIn("The names: " + ", ".join(f"`{name}`" for name in names) + ". A request that cannot be read", self.section)

    def test_the_one_case_in_which_another_test_runs(self):
        replaced = [(key, a.alternative) for key, spec in procedures.REGISTRY.items() for a in spec.assumptions if a.on_violation == "reroute"]
        self.assertEqual(replaced, [("chi_square_independence", "fisher_exact")])
        self.assertIn("Guardian replaces the requested test in one case only: Fisher's exact test runs in place of the Chi-square test of "
                      "independence on a 2 x 2 table whose expected counts are too small for the approximation.", self.section)
        tables = {"a sparse 2 x 2 table": ([[3, 1], [1, 3]], True), "a sparse 3 x 2 table": ([[3, 1], [1, 3], [2, 2]], False),
                  "a 2 x 2 table with large counts": ([[30, 20], [18, 32]], False)}
        for label, (table, rerouted) in tables.items():
            answer = self._post({"test_type": "chi_square", "data": {"observed": table}, "declared_independent": True}).json()
            self.assertEqual(answer["rerouted"], rerouted, label)

    def test_the_score(self):
        self.assertIn("1 - (sum of the weights of the findings) / (3.6 x the number of findings), with the weights critical 3, warning 2 "
                      "and minor 1, and 1.0 when nothing was found. It is `null` unless the test runs and every assumption of the "
                      "procedure was assessed.", self.section)
        scores = {answer.get("status"): answer.get("confidence_score") for _, status, _, answer in self.examples if status == 200}
        self.assertEqual(scores["clear"], 1.0)
        self.assertEqual(scores["caveats"], round(1 - 3 / 3.6, 3))      # one critical finding
        self.assertIsNone(scores["unverified"])
        self.assertIsNone(scores["blocked"])

    def test_nothing_of_the_answer_the_server_never_gave_is_left(self):
        guardian_part = self.document[self.document.index("## 2. Guardian System"):self.document.index("## 3. Autonomous Analysis")]
        for invented in ("overall_status", "validators_run", "8 Validators", "multicollinearity", "sphericity", "0.92",
                         "ensures scientific integrity", "sample size adequacy"):
            self.assertNotIn(invented, guardian_part)
        self.assertEqual(guardian_part.count("POST /api/guardian/check/\n"), 6)
