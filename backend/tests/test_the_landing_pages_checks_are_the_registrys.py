"""
The checks that the landing page counts and lists are the checks of Guardian's registry.

The page said "9 validators" and listed nine. The number was typed, and two of the nine (the
sample-size validator and the modality detector) were run for no test. The page now reads
``guardianChecks.json``, which ``manage.py write_guardian_checks`` writes from the registry of
procedures: every check under the name a report gives it, with the number of tests that have it.
These tests fail when the file is not what the registry gives, when the page types a number of
its own, and when the health route lists a check that no test has.
"""

import dataclasses
import json
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from core.guardian import procedures
from core.management.commands import write_guardian_checks as command

LANDING = command.PATH.parent / "ProfessionalLanding.jsx"


def tests_that_have(name):
    """Counted from the two lists the registry gives for a procedure, not as the command counts."""
    return sum(name in procedures.requirements(key) + procedures.informational(key) for key in procedures.REGISTRY)


class TheFileOfChecks(SimpleTestCase):

    def test_the_file_is_what_the_command_writes(self):
        self.assertEqual(command.PATH.read_text(encoding="utf-8"), command.text())
        self.assertEqual(command.PATH.name, "guardianChecks.json")
        self.assertTrue(LANDING.exists())

    def test_the_command_writes_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "guardianChecks.json"
            with mock.patch.object(command, "PATH", target):
                call_command("write_guardian_checks", stdout=mock.Mock())
            self.assertTrue(target.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), command.PATH.read_text(encoding="utf-8"))

    def test_every_check_is_one_that_a_test_has_and_is_counted_with_its_tests(self):
        held = json.loads(command.PATH.read_text(encoding="utf-8"))
        names = [check["name"] for check in held["checks"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {name for key in procedures.REGISTRY
                                      for name in procedures.requirements(key) + procedures.informational(key)})
        for check in held["checks"]:
            self.assertEqual(check["tests"], tests_that_have(check["name"]), check)
            self.assertGreaterEqual(check["tests"], 1, check)
        self.assertEqual(held["tests"], len(procedures.REGISTRY))
        self.assertEqual(held["diagnostics"], len(procedures.active_diagnostics()))
        self.assertEqual(sum(check["diagnostics"] for check in held["checks"]), len(procedures.active_diagnostics()))

    def test_the_numbers_as_they_stand(self):
        held = json.loads(command.PATH.read_text(encoding="utf-8"))
        self.assertEqual((len(held["checks"]), held["tests"], held["diagnostics"]), (12, 18, 21))
        by_name = {check["name"]: (check["tests"], check["diagnostics"]) for check in held["checks"]}
        self.assertEqual(by_name["independence"], (18, 3))
        self.assertEqual(by_name["normality"], (9, 4))
        self.assertEqual(by_name["variance_homogeneity"], (4, 1))
        self.assertEqual(by_name["expected_frequencies"], (1, 1))

    def test_a_check_that_no_test_has_is_not_in_the_file(self):
        names = {check["name"] for check in json.loads(command.PATH.read_text(encoding="utf-8"))["checks"]}
        self.assertFalse(names & {"modality", "sample_size"})
        without_a_test = {key: dataclass for key, dataclass in procedures.REGISTRY.items() if key != "linear_regression"}
        fewer = {check["name"] for check in command.checks(without_a_test)["checks"]}
        self.assertEqual(names - fewer, {"homoscedasticity", "serial_independence"})
        self.assertEqual(command.checks(without_a_test)["tests"], 17)
        self.assertEqual(json.loads(command.text(without_a_test)), command.checks(without_a_test))
        self.assertNotEqual(command.text(without_a_test), command.text())

    def test_a_test_with_two_diagnostics_under_one_name_is_counted_once_for_it(self):
        paired = procedures.REGISTRY["paired_t"]
        again = dataclasses.replace(paired.assumptions[2], name="normality", diagnostic="normality_per_group")
        self.assertEqual((paired.assumptions[2].diagnostic, procedures.BOUND["normality_of_differences"], procedures.BOUND["normality_per_group"]),
                         ("normality_of_differences", "normality", "normality"))
        held = command.checks({"paired_t": dataclasses.replace(paired, assumptions=paired.assumptions + (again,))})
        by_name = {check["name"]: (check["tests"], check["diagnostics"]) for check in held["checks"]}
        self.assertEqual(by_name["normality"], (1, 2))
        self.assertEqual((held["tests"], held["diagnostics"]), (1, 5))

    def test_an_assumption_without_a_diagnostic_is_no_check(self):
        names = {check["name"] for check in json.loads(command.PATH.read_text(encoding="utf-8"))["checks"]}
        self.assertFalse(names & {"symmetry_of_differences", "monotonic_relationship"})


class TheLandingPage(SimpleTestCase):

    def setUp(self):
        self.source = LANDING.read_text(encoding="utf-8")

    def test_the_page_types_no_number_of_checks_or_validators(self):
        self.assertEqual(re.findall(r"\d+\s+(?:assumption\s+)?(?:validators?|checks)\b", self.source, flags=re.IGNORECASE), [])
        self.assertEqual(re.findall(r'trust-number">\d+</span>\s*<span className="trust-label">Guardian', self.source), [])
        self.assertNotIn("Validators", self.source)

    def test_the_page_names_no_validator_that_no_test_has(self):
        for words in ("Sample Size Adequacy", "Minimum group size", "Modality", "kernel density"):
            self.assertNotIn(words, self.source)

    def test_the_three_counts_of_the_page_are_read_from_the_file(self):
        self.assertIn("import guardianChecks from './guardianChecks.json';", self.source)
        self.assertEqual(self.source.count("{guardianChecks.checks.length}"), 3)
        self.assertIn("{guardianChecks.checks.length} assumption checks; each test runs the ones that apply to it", self.source)
        self.assertRegex(self.source, r'trust-number">\{guardianChecks\.checks\.length\}</span>\s*<span className="trust-label">Guardian Checks')
        self.assertIn("<h4>{guardianChecks.checks.length} Checks</h4>", self.source)
        self.assertIn("{guardianChecks.checks.map((check) => (", self.source)

    def test_the_page_has_words_for_every_check_of_the_file_and_for_no_other(self):
        block = re.search(r"const CHECKS_IN_WORDS = \{(.*?)\n\};", self.source, flags=re.DOTALL).group(1)
        named = re.findall(r"^\s*([a-z_0-9]+): \{ words: '", block, flags=re.MULTILINE)
        held = [check["name"] for check in json.loads(command.PATH.read_text(encoding="utf-8"))["checks"]]
        self.assertEqual(sorted(named), sorted(held))


class TheDeployDocument(SimpleTestCase):

    def test_the_sentence_to_look_for_after_a_deploy_is_the_pages(self):
        text = (command.PATH.parents[4] / "DEPLOY.md").read_text(encoding="utf-8")
        held = json.loads(command.PATH.read_text(encoding="utf-8"))
        self.assertEqual(re.findall(r'The page says "(\d+) assumption checks"', text), [str(len(held["checks"]))])
        self.assertNotIn("assumption validators", text)


class TheHealthRoute(SimpleTestCase):

    def test_it_lists_the_checks_that_a_test_has(self):
        answer = self.client.get("/api/guardian/health/", secure=True)
        self.assertEqual(answer.status_code, 200, answer.content)
        listed = answer.json()["validators_available"]
        held = [check["name"] for check in json.loads(command.PATH.read_text(encoding="utf-8"))["checks"]]
        self.assertEqual(listed, sorted(held))
        self.assertEqual(len(listed), 12)
        self.assertFalse(set(listed) & {"modality", "sample_size"})
        self.assertEqual(answer.json()["tests_supported"], list(procedures.REGISTRY))
