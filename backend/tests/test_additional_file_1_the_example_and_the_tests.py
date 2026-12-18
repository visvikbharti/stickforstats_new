"""Additional file 1: the transcript of part S1.2.2 is what the route answers, and section S1.4 is what its script writes.

The example of part S1.2.2 is executed here as the document prints it. In the place of the published client stands a
stand-in whose ``post`` puts the same request to the same route through Django's test client, so the test needs no
running server; what the example prints is compared with the transcript, line by line.
"""
import contextlib
import importlib.util
import io
import re
import sys
import types
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

ROOT = Path(settings.BASE_DIR).parent
ADDITIONAL_FILE_1 = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"


def without_notes(text):
    """The text without the notes for the reader of the drafts, which quote the words that went."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def the_part(begins, ends):
    text = ADDITIONAL_FILE_1.read_text(encoding="utf-8")
    return text[text.index(begins):text.index(ends)]


class TheExampleOfPartS122Test(APITestCase):

    def setUp(self):
        cache.clear()
        self.part = the_part("### S1.2.2 Guardian's answer over the API\n", "### S1.2.3 ")
        self.code = re.search(r"```python\n(.*?)```", self.part, flags=re.S).group(1)
        self.transcript = re.search(r"Output, from a local server of version 1\.3\.0:\n\n```\n(.*?)\n```", self.part, flags=re.S).group(1)

    def run_the_example(self):
        """What the example prints, with the request put to the route through the test client."""
        test = self

        class StandIn:
            def __init__(self, base_url):
                test.assertEqual(base_url, "http://localhost:8000/api/v1")

            def post(self, path, json):
                response = test.client.post("/api/v1/" + path, json, format="json")
                test.assertEqual(response.status_code, 200, response.content[:300])
                return response.json()

        module = types.ModuleType("stickforstats")
        module.StickForStats = StandIn
        printed = io.StringIO()
        before = sys.modules.get("stickforstats")
        sys.modules["stickforstats"] = module
        try:
            with contextlib.redirect_stdout(printed):
                exec(compile(self.code, "the example of part S1.2.2", "exec"), {"__name__": "the_example"})
        finally:
            if before is None:
                del sys.modules["stickforstats"]
            else:
                sys.modules["stickforstats"] = before
        return printed.getvalue().rstrip("\n")

    def test_the_transcript_is_what_the_example_prints(self):
        printed = self.run_the_example().split("\n")
        transcript = self.transcript.split("\n")
        self.assertEqual(printed[0], f"seed = 20260804 | numpy {np.__version__}")
        self.assertEqual(printed, transcript)

    def test_what_the_text_says_of_the_answer_is_in_the_transcript(self):
        said = " ".join(self.part.split())
        for line in ("final_test    : welch_t", "n_cascades    : 0", "  welch_t        passed=False", "      alternatives: ['mann_whitney']",
                     "status        : caveats | can_proceed: True | rerouted: False", "score         : None"):
            self.assertIn(line, self.transcript.split("\n"))
        self.assertIn("Not assessed: Independence was not assessed", self.transcript)
        self.assertIn("result        : Welch's t-test |", self.transcript)
        for sentence in ("Version 1.3.0 does not replace the requested test: `final_test` is Welch's test",
                         "`n_cascades` is 0 and `rerouted` is `False`",
                         "`passed=False` says that a check reported a finding, and not that the test was stopped",
                         "the Mann-Whitney test is named beside it and is not run",
                         "independence is reported as not assessed and the answer carries no score"):
            self.assertIn(sentence, said)
        # what the part showed of version 1.2.0 is gone
        for gone in ("final_test    : mann_whitney", "n_cascades    : 1", '"result": null', "The Guardian cascade over the API", "permutation_test"):
            self.assertNotIn(gone, without_notes(self.part))

    def test_the_two_samples_are_what_the_text_says(self):
        self.assertIn("rng.exponential(scale=1.0, size=20)", self.code)
        self.assertIn("rng.exponential(scale=2.0, size=20)", self.code)
        self.assertIn("Two exponential samples, the second with twice the scale of the first, are drawn under a stated seed",
                      " ".join(self.part.split()))


class SectionS14Test(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        spec = importlib.util.spec_from_file_location("guardian_tests_counted", ROOT / "paper" / "replication" / "guardian_tests_counted.py")
        cls.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.script)
        cls.text = ADDITIONAL_FILE_1.read_text(encoding="utf-8")
        cls.section = cls.text[cls.text.index("## S1.4 "):cls.text.index("## S1.5 ")]

    def test_the_section_is_the_one_that_the_script_writes(self):
        counted = self.script.count()
        self.assertEqual(self.text.count(self.script.render_s1_4(counted)), 1,
                         "the tests have changed: python paper/replication/guardian_tests_counted.py --write")
        self.assertIn(f"| **All {counted['files']} files** | **{counted['tests']:,}** |", self.section)
        # the two numbers are those of the main text
        self.assertIn(self.script.sentence(counted), MANUSCRIPT.read_text(encoding="utf-8"))

    def test_it_names_no_test_file_that_has_left(self):
        named = re.findall(r"`((?:backend|frontend)/[^`]+)`", self.section)
        self.assertGreater(len(named), 50)
        for name in named:
            self.assertTrue((ROOT / name).is_file(), name)
        rows = re.findall(r"(?m)^\| `(backend/[^`]+)` \| (\d+) \|$", self.section)
        self.assertEqual(len(rows), len(named))
        self.assertEqual(sum(int(tests) for _name, tests in rows), self.script.count()["tests"])

    def test_it_says_what_is_counted_and_what_is_not(self):
        for said in ("A test file of the backend is counted when it imports Guardian's package (`core.guardian`)",
                     "Nothing is run for the count, and a test runner reports a larger number where a class of tests inherits the tests of another.",
                     "The tests of the other parts of the platform and the tests of the web client are not counted here."):
            self.assertIn(said, self.section)
        # the counts of the earlier version by eight suites, and its whole-suite totals, are gone
        for gone in ("Guardian middleware (backend)", "GuardianComponents.test.jsx", "useGuardianReport.test.js", "1,427", "1,031", "2,458",
                     "Backend Guardian subtotal", "--only s1_4"):
            self.assertNotIn(gone, without_notes(self.section))

    def test_the_replacement_refuses_a_text_without_its_two_marker_lines(self):
        with self.assertRaises(SystemExit):
            self.script.replace_in("no marker lines here", "x")
        with self.assertRaises(SystemExit):
            self.script.replace_in(self.script.ENDS + "\n" + self.script.BEGINS, "x")
        self.assertEqual(self.script.replace_in(f"a\n{self.script.BEGINS}\nold\n{self.script.ENDS}\nb", "NEW"), "a\nNEW\nb")


class TheDescriptionInTheMainTextTest(SimpleTestCase):

    def test_the_main_text_describes_section_s1_4_as_it_is(self):
        text = re.sub(r"<!--.*?-->", "", MANUSCRIPT.read_text(encoding="utf-8"), flags=re.S)
        self.assertIn("(S1.4) Guardian's tests: the test files of the backend that import Guardian's package, each with its number of test "
                      "functions, counted by `paper/replication/guardian_tests_counted.py`;", text)
        for gone in ("22 integration, 16 middleware", "25 component and 30 hook frontend tests", "Guardian test-suite coverage"):
            self.assertNotIn(gone, text)

    def test_the_provenance_says_which_parts_are_of_which_version(self):
        text = " ".join(re.sub(r"<!--.*?-->", "", ADDITIONAL_FILE_1.read_text(encoding="utf-8"), flags=re.S).split())
        self.assertIn("the example of part S1.2.2 was run against a local server of version 1.3.0; and section S1.4 is written by "
                      "`paper/replication/guardian_tests_counted.py`.", text)
        self.assertIn("numbers of sections S1.3 and S1.5, are those of version 1.2.0", text)
        self.assertNotIn("Sections S1.1, S1.3 and S1.4 are regenerated in full by", text)
