"""What the Python client that is published on PyPI shows of Guardian's answer is true where it can be.

Version 0.4.0 of the client reads ``passed`` and ``confidence`` from what an answer holds under "guardian" or
"guardian_report". No version of the server sent them, so the client showed the values it starts from: a passed check
and a confidence of 1.0, whatever Guardian had found, and also for an analysis that Guardian does not assess. The
server now sends both beside its own fields (core.guardian.published_client).

The first class holds the two fields in the answers of the server. The second installs the published client from PyPI
into an environment of its own and puts the request of part S1.2.2 of Additional file 1 to a running server of this
code; it is skipped, with the reason, where the client cannot be installed.
"""
import json
import subprocess
import sys
import tempfile
import shutil
import unittest
from pathlib import Path

import numpy as np
from django.core.cache import cache
from django.test import LiveServerTestCase, override_settings
from rest_framework.test import APITestCase

from core.guardian import published_client, scope

CHECK = "/api/guardian/check/"
DECLARED = {"declared_independent": True, "outcome_type": "continuous"}
ALIKE = {"group1": [9.6, 10.1, 9.9, 10.4, 10.0, 9.8, 10.2, 10.3, 9.7, 10.0, 10.1, 9.9],
         "group2": [10.3, 9.8, 10.6, 10.1, 9.9, 10.4, 10.0, 10.5, 9.7, 10.2, 10.3, 10.1]}
WIDE = {"group1": [9.6, 10.1, 9.9, 10.4, 10.0, 9.8, 10.2, 10.3, 9.7, 10.0, 10.1, 9.9],
        "group2": [4.0, 16.5, 9.1, 21.0, 1.5, 12.8, 18.2, 6.3, 14.9, 0.7, 23.4, 8.6]}


def the_request_of_part_s1_2_2():
    """The two samples of part S1.2.2 of Additional file 1, as its example draws them."""
    rng = np.random.default_rng(20260804)
    a = rng.exponential(scale=1.0, size=20).round(6).tolist()
    b = rng.exponential(scale=2.0, size=20).round(6).tolist()
    return {"data": {"a": a, "b": b}, "test": "t_test", "alpha": 0.05}


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTwoFieldsOfTheAnswersTest(APITestCase):
    def setUp(self):
        cache.clear()

    def check(self, test_type, data, **declared):
        answer = self.client.post(CHECK, {"test_type": test_type, "data": data, **declared}, format="json")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()

    def test_the_check_answers_passed_only_for_a_test_that_runs_with_nothing_found_and_nothing_left_out(self):
        answers = {
            "clear": self.check("student_t", ALIKE, **DECLARED),
            "a finding, and a score": self.check("student_t", WIDE, **DECLARED),
            "a finding, and an assumption that was not assessed": self.check("student_t", WIDE),
            "nothing found, and an assumption that was not assessed": self.check("student_t", ALIKE),
            "the test does not run": self.check("welch_t_test", ALIKE, matched=True, outcome_type="continuous"),
            "another computation takes its place": self.check("chi_square", {"table": [[3, 1], [1, 4]]}, declared_independent=True),
        }
        self.assertEqual({name: answer["status"] for name, answer in answers.items()}, {
            "clear": "clear", "a finding, and a score": "caveats", "a finding, and an assumption that was not assessed": "caveats",
            "nothing found, and an assumption that was not assessed": "unverified", "the test does not run": "blocked",
            "another computation takes its place": "clear"})
        for name, answer in answers.items():
            self.assertIn("passed", answer, name)
        self.assertEqual({name: answer["passed"] for name, answer in answers.items()}, {
            "clear": True, "a finding, and a score": False, "a finding, and an assumption that was not assessed": False,
            "nothing found, and an assumption that was not assessed": False, "the test does not run": False,
            "another computation takes its place": False})
        for name, answer in answers.items():
            # the score of the answer, where it has one; no field where it has none
            if answer["confidence_score"] is None:
                self.assertNotIn("confidence", answer, name)
            else:
                self.assertEqual(answer["confidence"], answer["confidence_score"], name)
        self.assertEqual([name for name, answer in answers.items() if "confidence" not in answer],
                         ["a finding, and an assumption that was not assessed", "nothing found, and an assumption that was not assessed",
                          "the test does not run"])
        self.assertEqual(answers["clear"]["confidence"], 1.0)
        self.assertLess(answers["a finding, and a score"]["confidence"], 1.0)

    def test_passed_is_never_true_where_something_was_found_or_not_assessed(self):
        rng = np.random.default_rng(20261218)
        seen = {True: 0, False: 0}
        for _ in range(60):
            n = int(rng.integers(6, 40))
            spread = float(rng.choice([1.0, 1.0, 3.0, 8.0]))
            first = rng.normal(0, 1, n).round(4).tolist() if rng.random() < 0.7 else rng.exponential(1.0, n).round(4).tolist()
            second = rng.normal(0.3, spread, n).round(4).tolist()
            declared = DECLARED if rng.random() < 0.7 else {}
            test_type = str(rng.choice(["student_t", "welch_t_test", "mann_whitney"]))
            answer = self.check(test_type, {"group1": first, "group2": second}, **declared)
            self.assertIsInstance(answer.get("passed"), bool)
            seen[answer["passed"]] += 1
            if answer["passed"]:
                self.assertEqual((answer["status"], answer["can_proceed"], answer["violations"], answer["not_evaluable"]),
                                 ("clear", True, [], []), answer["notes"])
                self.assertIs(answer["assumptions_satisfied"], True)
            else:
                self.assertTrue(answer["status"] != "clear" or answer["can_proceed"] is False, answer["status"])
        self.assertGreater(min(seen.values()), 5, seen)       # both kinds of answer were drawn

    def test_the_fields_stand_wherever_that_client_looks_for_them(self):
        body = the_request_of_part_s1_2_2()
        cascade = self.client.post("/api/v1/autonomous/cascade/", body, format="json").json()
        report = cascade["guardian_report"]
        self.assertEqual((report["status"], cascade["assumptions_satisfied"], cascade["confidence_score"]), ("caveats", False, None))
        self.assertIs(report["passed"], False)
        self.assertNotIn("confidence", report)
        # a route that asks Guardian itself
        a, b = body["data"]["a"], body["data"]["b"]
        rank_test = self.client.post("/api/v1/nonparametric/mann-whitney/", {"group1": a, "group2": b}, format="json").json()
        self.assertEqual((rank_test["guardian"]["status"], rank_test["guardian"]["passed"]), ("unverified", False))
        self.assertNotIn("confidence", rank_test["guardian"])
        declared = self.client.post("/api/v1/nonparametric/mann-whitney/", {"group1": a, "group2": b, "declared_independent": True},
                                    format="json").json()["guardian"]
        self.assertEqual(declared["passed"], declared["assumptions_satisfied"] is True and declared["can_proceed"] is True)
        if declared["confidence_score"] is not None:
            self.assertEqual(declared["confidence"], declared["confidence_score"])
        # an analysis that Guardian does not assess: the marker says so in the field that client reads, too
        marked = self.client.post("/api/v1/categorical/mcnemar/", {"contingency_table": [[10, 5], [3, 12]]}, format="json")
        self.assertEqual(marked.status_code, 200, marked.content[:300])
        self.assertEqual(marked.json()["guardian"], scope.not_assessed("mcnemar_test")["guardian"])
        self.assertEqual(scope.not_assessed("mcnemar_test")["guardian"], {
            "assessed": False, "status": "not assessed by Guardian", "analysis": "mcnemar_test",
            "message": "Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, so none of its "
                       "assumptions was checked.",
            "passed": False})

    def test_the_function_itself(self):
        self.assertEqual(published_client.FIELDS, ("passed", "confidence"))
        ran = {"assumptions_satisfied": True, "can_proceed": True, "confidence_score": 1.0}
        self.assertEqual(published_client.with_its_fields(dict(ran)), {**ran, "passed": True, "confidence": 1.0})
        for changed in ({"assumptions_satisfied": False}, {"assumptions_satisfied": None}, {"can_proceed": False}, {"can_proceed": None}):
            self.assertIs(published_client.with_its_fields({**ran, **changed})["passed"], False, changed)
        self.assertIs(published_client.with_its_fields({})["passed"], False)
        # no score: no field, and one that stood there is taken away
        self.assertNotIn("confidence", published_client.with_its_fields({**ran, "confidence_score": None, "confidence": 1.0}))
        self.assertNotIn("confidence", published_client.with_its_fields({**ran, "confidence_score": True}))
        self.assertEqual(published_client.with_its_fields({**ran, "confidence_score": 0.444})["confidence"], 0.444)
        self.assertEqual(published_client.with_its_fields({**ran, "confidence_score": 0})["confidence"], 0)


THE_SCRIPT = '''
import json, sys
from stickforstats import StickForStats, __version__
base, body = sys.argv[1], json.loads(sys.argv[2])
sfs = StickForStats(base_url=base)
shown = {"version": __version__}
for name, more in (("nothing declared", {}), ("declared", {"declared_independent": True, "outcome_type": "continuous"})):
    typed = sfs.autonomous.cascade(body["data"], test=body["test"], alpha=body["alpha"], **more)
    report = typed.guardian_report
    shown[name] = {"passed": report.passed, "confidence": report.confidence, "status": report.status,
                   "confidence_score": report.confidence_score}
marked = sfs.categorical.mcnemar([[10, 5], [3, 12]])
shown["an analysis that is not assessed"] = {"passed": marked.guardian.passed, "confidence": marked.guardian.confidence,
                                             "status": marked.guardian.status}
print(json.dumps(shown))
'''
PUBLISHED = "stickforstats==0.4.0"


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ThePublishedClientAgainstThisServerTest(LiveServerTestCase):
    """The client of PyPI, installed into an environment of its own, against a running server of this code."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder = Path(tempfile.mkdtemp(prefix="the_published_client_"))
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        made = subprocess.run([sys.executable, "-m", "venv", str(cls.folder / "venv")], capture_output=True, text=True)
        cls.python = cls.folder / "venv" / "bin" / "python"
        installed = made.returncode == 0 and subprocess.run(
            [str(cls.python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", PUBLISHED],
            capture_output=True, text=True, timeout=600)
        if not installed or installed.returncode != 0:
            said = (made.stderr if made.returncode else installed.stderr).strip().splitlines()[-1:] or ["no message"]
            raise unittest.SkipTest(f"{PUBLISHED} could not be installed from PyPI into an environment of its own: {said[0][:200]}")

    def setUp(self):
        cache.clear()

    def test_the_published_client_no_longer_shows_a_passed_check_where_something_was_found_or_not_assessed(self):
        ran = subprocess.run([str(self.python), "-c", THE_SCRIPT, f"{self.live_server_url}/api/v1", json.dumps(the_request_of_part_s1_2_2())],
                             capture_output=True, text=True, timeout=300, cwd=str(self.folder), env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(ran.returncode, 0, ran.stderr[-600:])
        shown = json.loads(ran.stdout.strip().splitlines()[-1])
        self.assertEqual(shown["version"], "0.4.0")
        # the request of part S1.2.2: a finding, and two assumptions that were not assessed
        nothing_declared = shown["nothing declared"]
        self.assertEqual((nothing_declared["status"], nothing_declared["confidence_score"]), ("caveats", None))
        self.assertIs(nothing_declared["passed"], False)
        # What cannot be mended from the server: where the answer has no score, that client shows the 1.0 it starts from.
        # Its field takes a number and no null, and the server has no number that would be true.
        self.assertEqual(nothing_declared["confidence"], 1.0)
        # with the unit of analysis declared the answer has a score, and the client shows that score
        declared = shown["declared"]
        self.assertEqual(declared["status"], "caveats")
        self.assertIs(declared["passed"], False)
        self.assertIsNotNone(declared["confidence_score"])
        self.assertEqual(declared["confidence"], declared["confidence_score"])
        self.assertLess(declared["confidence"], 1.0)
        # an analysis that Guardian does not assess is no passed check either
        self.assertEqual(shown["an analysis that is not assessed"], {"passed": False, "confidence": 1.0, "status": "not assessed by Guardian"})
