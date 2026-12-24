"""Case Study 1: the variant of every score was given to Guardian through the API, and the texts say so.

The article said "With the variant given as the unit of each score, Guardian stops ..." and did not say how the
variant was given. No page of version 1.3.0 sends identifiers. The script of the case study now puts the request
with the field unit_ids to Guardian's check route, Additional file 1 (part S1.2.5) prints the same request by the
Python client with its answer, and the main text says both. Here: the transcript of S1.2.5 is what the route answers,
its code is the script that the repository holds, and no page of the client sends identifiers.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

ROOT = Path(__file__).resolve().parents[2]
REPLICATION = ROOT / "paper" / "replication"
ADDITIONAL = (ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md").read_text(encoding="utf-8")
MANUSCRIPT = re.sub(r"<!--.*?-->", "", (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8"), flags=re.S)
sys.path.insert(0, str(REPLICATION))


def part_s125():
    start = ADDITIONAL.index("### S1.2.5 The unit of analysis over the API: the request of Case Study 1")
    return ADDITIONAL[start:ADDITIONAL.index("\n## S1.3 ", start)]


@override_settings(ALLOWED_HOSTS=["*"], SECURE_SSL_REDIRECT=False)
class TheTranscriptIsWhatTheRouteAnswersTest(SimpleTestCase):
    def setUp(self):
        import case_study_1_crispr as script
        self.script = script
        self.records = json.loads(script.DATA.read_text(encoding="utf-8"))
        self.variants = list(dict.fromkeys(record["variant_id"] for record in self.records))
        code, printed = re.findall(r"```(?:python)?\n(.*?)```", part_s125(), flags=re.S)
        self.code, self.printed = code, printed

    def test_the_code_of_the_part_is_the_script_of_the_repository(self):
        script = (REPLICATION / "python_client" / "the_unit_of_case_study_1.py").read_text(encoding="utf-8")
        self.assertTrue(script.endswith(self.code), "the code block of S1.2.5 is the script from its imports on")
        self.assertIn('"unit_ids": unit_ids', self.code)

    def test_each_request_is_stopped_and_the_blocked_test_is_named_as_the_transcript_says(self):
        self.assertIn("unit_ids      : " + ", ".join(self.variants) + " (for each of 4 columns)", self.printed)
        blocks = re.findall(r"request       : (\w+)\n  status      : (\w+) \| can_proceed: (\w+)\n  named       : \['(\w+)'\]\n  note        : ([^\n]+)", self.printed)
        self.assertEqual([(test, named) for test, _s, _c, named, _n in blocks], [(t, named) for t, _label, named in self.script.STOPPED_AND_NAMED])
        for test, status, runs, named, note in blocks:
            with self.subTest(test):
                answer = APIClient().post("/api/guardian/check/", self.script.the_request(self.records, self.variants, test), format="json")
                self.assertEqual(answer.status_code, 200)
                body = answer.json()
                self.assertEqual((body["status"], str(body["can_proceed"]), [each["test"] for each in body["recommendations"]], body["notes"][0]),
                                 (status, runs, [named], note))
                self.assertEqual((status, runs), ("blocked", "False"))

    def test_without_the_identifiers_the_three_tests_run_and_the_unit_is_not_assessed(self):
        self.assertIn("Without `unit_ids` the same three requests\nrun, and the unit is reported as not assessed.", part_s125())
        for test, _label, _named in self.script.STOPPED_AND_NAMED:
            request = self.script.the_request(self.records, self.variants, test)
            del request["unit_ids"]
            body = APIClient().post("/api/guardian/check/", request, format="json").json()
            self.assertIs(body["can_proceed"], True, test)
            self.assertIn("independence", [each["assumption"] for each in body["not_evaluable"]], test)

    def test_the_script_of_the_case_study_puts_the_same_requests_and_passes(self):
        ran = subprocess.run([sys.executable, str(REPLICATION / "case_study_1_crispr.py")], capture_output=True, text=True, cwd=ROOT,
                             env={"DJANGO_SETTINGS_MODULE": "stickforstats.settings", "DJANGO_DEBUG": "True", "SECRET_KEY": "a-test",
                                  "REDIS_URL": "redis://127.0.0.1:6390/1", "PATH": "/usr/bin:/bin"})
        self.assertEqual(ran.returncode, 0, ran.stdout[-800:] + ran.stderr[-400:])
        self.assertEqual(ran.stdout.count("status blocked; the test runs: False; named: "), 3)


class TheTextsSayHowTheUnitWasGivenTest(SimpleTestCase):
    def test_the_main_text_says_it_three_times_and_names_the_script(self):
        self.assertIn("The unit was given through the API: the script of the case study (`paper/replication/case_study_1_crispr.py`) sends the 40 scores to "
                      "Guardian's check route with the variant of every score in the field `unit_ids` (Additional file 1, part S1.2.5, prints the "
                      "request and the answer). The pages of version 1.3.0 take the statement that every row is another subject, and send no identifiers.",
                      MANUSCRIPT)
        self.assertIn("can be sent through the API alone: the pages of version 1.3.0 take the two statements and send no identifiers.", MANUSCRIPT)
        self.assertIn("Identifiers can be sent through the API alone, as in Case Study 1: no page of version 1.3.0 has a column for them.", MANUSCRIPT)

    def test_the_ten_variants_are_said_to_be_no_random_sample(self):
        self.assertIn("the ten variants were chosen by the authors and are no random sample of variants: the tests below say how alike these ten "
                      "variants order the four modalities, and they license no statement about other variants.", MANUSCRIPT)
        self.assertNotIn("for further variants scored by the same model", MANUSCRIPT)

    def test_no_page_of_the_client_sends_identifiers(self):
        src = ROOT / "frontend" / "src"
        senders = []
        for path in list(src.rglob("*.js")) + list(src.rglob("*.jsx")):
            if "__tests__" in path.parts or ".test." in path.name or path.name == "GuardianService.js":
                continue
            if re.search(r"unitIds|unit_ids", path.read_text(encoding="utf-8")):
                senders.append(str(path.relative_to(src)))
        self.assertEqual(senders, [])
