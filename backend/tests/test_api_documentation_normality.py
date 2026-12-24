"""docs/API_DOCUMENTATION.md says what POST /api/guardian/validate/normality/ answers, and it is so.

The section of the document between two markers holds four requests with their answers, a table of the
request's fields and a table of the answer's fields. Each request is sent here and its answer compared;
the tables are compared with the fields of the answers; the two limits the text names are the router's.
"""
import json
import math
import re
import warnings
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings

from core.guardian import router
from core.guardian.outcomes import Reason

DOCUMENT = Path(settings.BASE_DIR).parent / "docs/API_DOCUMENTATION.md"
URL = "/api/guardian/validate/normality/"
START, END = "<!-- normality-endpoint:start -->", "<!-- normality-endpoint:end -->"
EXAMPLE = re.compile(
    r"```json\nPOST " + re.escape(URL) + r"\n(?P<body>.+?)\n```\n\n\*\*Response\*\* \((?P<status>\d+)\):\n```json\n(?P<answer>.+?)\n```",
    re.S)


def _same(expected, found):
    """Numbers may differ in the last digits between machines; nothing else may."""
    if isinstance(expected, bool) or isinstance(found, bool) or expected is None or found is None:
        return expected is found
    if isinstance(expected, (int, float)) and isinstance(found, (int, float)):
        return math.isclose(expected, found, rel_tol=1e-6, abs_tol=1e-9)
    if isinstance(expected, dict) and isinstance(found, dict):
        return set(expected) == set(found) and all(_same(expected[k], found[k]) for k in expected)
    return expected == found


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheNormalityEndpointIsDocumentedAsItAnswersTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        text = DOCUMENT.read_text(encoding="utf-8")
        assert text.count(START) == 1 and text.count(END) == 1
        cls.section = text[text.index(START):text.index(END)]
        cls.examples = [(json.loads(m["body"]), int(m["status"]), json.loads(m["answer"])) for m in EXAMPLE.finditer(cls.section)]

    def _post(self, body):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Client().post(URL, json.dumps(body), content_type="application/json")

    def test_every_documented_request_gets_the_documented_answer(self):
        self.assertEqual(len(self.examples), 4)
        for body, status, answer in self.examples:
            with self.subTest(body=json.dumps(body)[:60]):
                response = self._post(body)
                self.assertEqual(response.status_code, status)
                self.assertTrue(_same(answer, response.json()), (answer, response.json()))

    def test_the_examples_show_every_kind_of_answer(self):
        kinds = [(status, answer.get("status")) for _, status, answer in self.examples]
        self.assertEqual(sorted(kinds, key=str), sorted([(200, "violated"), (200, "satisfied"), (200, "not_evaluable"), (400, None)], key=str))

    def test_the_table_of_the_answer_names_the_fields_of_the_answer(self):
        table = self.section[self.section.index("| Field of the answer |"):self.section.index("A column on which the test cannot be computed")]
        named = set()
        for line in table.splitlines()[2:]:
            if line.startswith("|"):
                named |= set(re.findall(r"`(\w+)`", line.split("|")[1]))
        for _, status, answer in self.examples:
            if status == 200:
                self.assertEqual(named | {"assumption"}, set(answer))

    def test_the_table_of_the_request_and_the_default_level(self):
        table = self.section[self.section.index("| Field | Type |"):self.section.index("| Field of the answer |")]
        fields = [re.findall(r"`(\w+)`", line.split("|")[1])[0] for line in table.splitlines()[2:] if line.startswith("|")]
        self.assertEqual(fields, ["data", "alpha"])
        self.assertIn("no (default 0.05)", table)
        # a p-value between 0.01 and 0.05: rejected at the default level, as at 0.05, and not at 0.01
        data = [1.0, 1.2, 1.3, 1.5, 1.6, 1.8, 2.1, 2.6, 3.4, 5.2]
        default, at_05, at_01 = (self._post(body).json() for body in ({"data": data}, {"data": data, "alpha": 0.05}, {"data": data, "alpha": 0.01}))
        self.assertTrue(0.01 < default["p_value"] < 0.05, default["p_value"])
        self.assertEqual(default, at_05)
        self.assertEqual((default["status"], at_01["status"]), ("violated", "satisfied"))

    def test_the_reasons_the_text_lists_are_the_reasons_the_check_can_give(self):
        row = next(line for line in self.section.splitlines() if line.startswith("| `reason` |"))
        listed = set(re.findall(r'`"(\w+)"`', row))
        self.assertEqual(listed, {"too_few_observations", "zero_variance", "heavily_tied", "non_finite_result", "diagnostic_error"})
        self.assertLessEqual(listed, {r.value for r in Reason})
        given = {
            self._post({"data": [1.0, 2.0]}).json()["reason"],
            self._post({"data": [5.0] * 6}).json()["reason"],
            self._post({"data": [1, 1, 1, 1, 2, 2, 2, 2]}).json()["reason"],
        }
        with mock.patch.object(router, "_shapiro", return_value=(float("nan"), float("nan"))):
            given.add(self._post({"data": [1.0, 2.0, 3.5, 4.0, 7.0]}).json()["reason"])
        with mock.patch.object(router, "_shapiro", side_effect=RuntimeError("no")):
            given.add(self._post({"data": [1.0, 2.0, 3.5, 4.0, 7.0]}).json()["reason"])
        self.assertEqual(given, listed)

    def test_the_two_limits_in_the_text_are_the_router_s(self):
        self.assertIn(f"up to {router.SHAPIRO_WILK_LARGEST_N:,} values", self.section)
        self.assertIn(f"returns nothing below {router.ANDERSON_DARLING_SMALLEST_P:g}", self.section)
        self.assertIn("(fewer than 3 values)", self.section)
        self.assertEqual(self._post({"data": [1.0, 2.0, 4.0]}).json()["assessed"], True)
        self.assertEqual(self._post({"data": [1.0, 2.0]}).json()["assessed"], False)

    def test_what_the_text_says_is_refused_is_refused(self):
        self.assertIn("no data, more than one column, values that are not numbers, an `alpha` outside 0 to 1", self.section)
        self.assertIn("A text (also a number written as text) or `true` and `false` among them is refused with status 400. |", self.section)
        for body in ({}, {"data": []}, {"data": [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0]]}, {"data": ["a", "b", "c"]},
                     {"data": ["1.5", "2.5", "3.5"]}, {"data": [True, False, True]}, {"data": [1.5, True, 3.5]},
                     {"data": [1.0, 2.0, 3.5], "alpha": 0}, {"data": [1.0, 2.0, 3.5], "alpha": 1.5}):
            with self.subTest(body=body):
                self.assertEqual(self._post(body).status_code, 400)
