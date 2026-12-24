"""
The manuscript counts Guardian's checks as the registry does.

It said "nine validators" in seven places and listed nine, two of which (the sample-size validator
and the modality detector) no test type ran. The numbers it gives now are read here against the
registry of procedures, so a check that is added or taken away makes this test fail until the
manuscript says so too.
"""

import re
from pathlib import Path

from django.test import SimpleTestCase

from core.guardian import procedures

MANUSCRIPT = Path(__file__).resolve().parents[2] / "paper" / "bmc_bioinformatics" / "manuscript.md"


def names_in_reports():
    return {name for key in procedures.REGISTRY for name in procedures.requirements(key) + procedures.informational(key)}


class TheManuscriptCountsTheChecksOfTheRegistry(SimpleTestCase):

    def setUp(self):
        self.text = MANUSCRIPT.read_text(encoding="utf-8")

    def numbers_before(self, words):
        return [int(number) for number in re.findall(r"\b(\d+) " + words, self.text)]

    def test_the_registry_as_it_stands(self):
        self.assertEqual((len(procedures.active_diagnostics()), len(names_in_reports()), len(procedures.REGISTRY)), (21, 12, 18))

    def test_every_number_of_diagnostics_is_the_registrys(self):
        found = self.numbers_before(r"diagnostics\b")
        self.assertEqual(found, [len(procedures.active_diagnostics())] * len(found))
        self.assertGreaterEqual(len(found), 1)

    def test_every_number_of_kinds_of_check_is_the_number_of_names_in_reports(self):
        found = (self.numbers_before(r"kinds of assumption check\b") + self.numbers_before(r"kinds of Guardian check\b")
                 + self.numbers_before(r"kinds of check\b")
                 + [int(number) for number in re.findall(r"reported under (\d+) names", self.text)])
        self.assertEqual(found, [len(names_in_reports())] * len(found))
        # the note to the author on the list of the checks and the list's first sentence; the note to the author on Fig. 1 and its caption;
        # the caption of Table 1; what Additional file 1 holds in its section S1.1; a note to the author on the abstract of 14 Dec is gone
        # with the abstract, and the sentence on what the platform ships left with the narrowing of the article
        # and, since the text was held to version 1.3.0, the sentence that says what Table 1 is;
        # the two notes to the author went out with the marks on 24 Dec 2026
        self.assertEqual(len(found), 6)

    def test_every_number_of_assumptions_is_the_registrys(self):
        found = self.numbers_before(r"assumptions\b")
        self.assertEqual(found, [sum(len(spec.assumptions) for spec in procedures.REGISTRY.values())] * len(found))
        self.assertEqual(len(found), 1)

    def test_every_number_of_procedures_is_the_registrys(self):
        found = self.numbers_before(r"procedures\b")
        self.assertEqual(found, [len(procedures.REGISTRY)] * len(found))
        self.assertGreaterEqual(len(found), 3)

    def test_nine_validators_are_counted_nowhere(self):
        self.assertEqual(re.findall(r"(?i)\b(?:nine|9)\s+(?:Guardian\s+)?validators?\b", self.text.replace("no longer counts nine validators", "")), [])

    def test_a_validator_that_no_test_type_runs_is_not_in_the_list_of_methods(self):
        # the list is written from the registry (tests.test_manuscript_the_overstated_sentences holds it to its script): an entry for each
        # kind of check that a procedure has, and none for the two validators of version 1.2.0 that no procedure used
        the_list = self.text[self.text.index("<!-- The list of the checks begins."):self.text.index("<!-- The list of the checks ends. -->")]
        listed = re.findall(r"^\d+\. \*\*([^*]+)\.\*\* ", the_list, flags=re.MULTILINE)
        self.assertEqual(len(listed), len(names_in_reports()))
        self.assertEqual(listed[:5], ["Independent units or rows", "The type of the outcome", "Normality", "Equal variances", "Outliers"])
        for gone in ("sample size", "modality", "modal"):
            self.assertNotIn(gone, the_list.lower())
        self.assertNotIn("`modality` is implemented and callable", self.text)
