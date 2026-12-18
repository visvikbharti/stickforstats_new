"""The README says of Guardian what the registry and the routes say.

The README had a table "8 Validators" (two of them no longer exist), said that Guardian "intercepts every statistical
test", that a t-test that fails the check of normality "is seamlessly rerouted to Mann-Whitney U", and gave a table
of agreements that no script prints. The table is now the kinds of check of the registry, written by the script that
writes the manuscript's list; the sentences are those of the article; and two other documents that counted eight
validators follow.
"""
import importlib.util
import re
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from core.guardian import procedures

ROOT = Path(settings.BASE_DIR).parent
README = ROOT / "README.md"
FEATURES = ROOT / "docs" / "FEATURES_DOCUMENTATION.md"
API = ROOT / "docs" / "API_DOCUMENTATION.md"


def the_script():
    spec = importlib.util.spec_from_file_location("methods_of_the_checks_from_the_registry",
                                                  ROOT / "paper" / "replication" / "methods_of_the_checks_from_the_registry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheTableOfTheChecksTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = the_script()
        cls.table = cls.script.render_table()
        cls.kinds = {name for key in procedures.REGISTRY for name in procedures.requirements(key) + procedures.informational(key)}

    def test_the_readme_and_the_features_document_hold_the_table_that_the_script_writes(self):
        self.assertEqual([path.name for path in self.script.DOCUMENTS_WITH_THE_TABLE], ["README.md", "FEATURES_DOCUMENTATION.md"])
        for document in self.script.DOCUMENTS_WITH_THE_TABLE:
            self.assertEqual(document.read_text(encoding="utf-8").count(self.table), 1,
                             f"{document.name}: python paper/replication/methods_of_the_checks_from_the_registry.py --write-table")

    def test_the_table_has_a_row_for_every_kind_of_check_of_the_registry(self):
        rows = self.script.rows_of_the_table()
        self.assertEqual(len(rows), len(self.kinds))
        self.assertIn(f"**The {len(self.kinds)} kinds of check**, each with the way it is made", self.table)
        self.assertEqual(len(re.findall(r"(?m)^\| [A-Z]", self.table)), len(self.kinds) + 1)          # and the head
        # the rows are the entries of the manuscript's list, without the numbers of its references
        listed = self.script.entries()
        self.assertEqual([name for name, _how, _method in rows], [name for name, _sentence in listed])
        for (name, how, method), (_name, sentence) in zip(rows, listed):
            without_numbers = re.sub(r" \[[0-9, ]+\]", "", sentence)
            self.assertTrue(without_numbers.startswith(how + ": "), name)
            self.assertNotRegex(method, r"\[[0-9]")
            for part in method.split("; "):
                self.assertIn(part.replace(" up to 5,000 values and Anderson-Darling above", ""), without_numbers, name)
        self.assertIn(f"| Kinds of Guardian check | {len(self.kinds):<11} |", FEATURES.read_text(encoding="utf-8"))

    def test_no_document_counts_eight_validators_any_more(self):
        for document in (README, FEATURES):
            text = document.read_text(encoding="utf-8")
            for gone in ("8 Validators", "8 validators", "Modality | Kernel density", "Missing Data Validator", "Scale Type Validator",
                         "Multicollinearity Validator"):
                self.assertNotIn(gone, text, (document.name, gone))
        # the list of changes of the first version keeps what that version had, and says what is so now
        self.assertIn("- Guardian Statistical Protection System (8 validators, 38 tests in that version; since version 1.3.0 the checks are the "
                      "kinds of check of the registry, which the README lists)", API.read_text(encoding="utf-8"))

    def test_the_replacement_refuses_a_document_without_its_two_marker_lines(self):
        with self.assertRaises(SystemExit):
            self.script.replace_table_in("no marker lines here", "x")
        self.assertEqual(self.script.replace_table_in(f"a\n{self.script.TABLE_BEGINS}\nold\n{self.script.TABLE_ENDS}\nb", "NEW"), "a\nNEW\nb")


class TheSentencesOfTheReadmeTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.readme = README.read_text(encoding="utf-8")

    def test_where_guardian_is_asked_is_said_in_the_words_of_the_article(self):
        count = len(procedures.REGISTRY)
        sentence = (f"Guardian checks the assumptions of a test before the test is run, for the {count} procedures of its registry, on the routes "
                    "that ask it, and reports what it found with the result")
        self.assertEqual(self.readme.count(sentence), 2)                     # the first paragraph, and the section on Guardian
        self.assertIn(sentence + "; an analysis outside the registry is said to be not assessed.", self.readme)
        self.assertIn("**A statistical analysis platform that checks the assumptions of a test before it runs**", self.readme)
        self.assertIn("Upload your data, choose a test, and receive the result with Guardian's report and a plain-language interpretation.",
                      self.readme)

    def test_what_it_no_longer_says(self):
        for gone in ("The Comprehensive Statistical Analysis Platform", "From Data Upload to Journal Submission", "journal-ready results",
                     "automatic assumption validation, manuscript review", "receive validated results", "get validated results and a report",
                     "intercepts every statistical test", "No user action required", "seamlessly rerouted to Mann-Whitney U",
                     "automatically falls back to appropriate alternative tests", "validated against SciPy and G*Power",
                     "50-decimal-place precision", "Critical for validation studies", "Comprehensive security control mapping",
                     "StickForStats calculations are validated against reference implementations", "Exact (16 digits)", "Exact (14 digits)",
                     "Manual calculation", "40+ case study statistics", "comprehensive feature reference"):
            self.assertNotIn(gone, self.readme, gone)

    def test_the_validation_is_what_a_script_measures(self):
        section = self.readme[self.readme.index("\n## Validation\n"):]
        section = section[:section.index("\n## ", 5)]
        self.assertIn("Numerical agreement with SciPy and statsmodels is measured by `paper/replication/reference_agreement.py`, which prints "
                      "the validation table of the article", section)
        self.assertIn("The statistics of the case studies are recomputed by the scripts in `paper/replication/`.", section)
        self.assertNotIn("|", section)                                       # the table of agreements that no script printed is gone
        self.assertTrue((ROOT / "paper" / "replication" / "reference_agreement.py").is_file())
        self.assertIn("An optional high-precision mode computes with 50 decimal digits (mpmath).", self.readme)
        self.assertIn('The statistical engine is compared with SciPy and statsmodels for the calculations named under "Validation" below.',
                      self.readme)


class WhatTheReadmeSaysOfTheCascadeEngineTest(APITestCase):
    """"The one computation put in the place of a requested one is the exact test for a sparse 2 x 2 table.\""""

    def setUp(self):
        cache.clear()

    def ask(self, body):
        response = self.client.post("/api/v1/autonomous/cascade/", dict(body, alpha=0.05), format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_the_sentence_stands_in_the_readme(self):
        self.assertIn("**The cascade engine** -- Guardian's answer says whether the requested test runs. When a finding stops it, the answer "
                      "says why and, where the rule names one, names the test that fits. The one computation put in the place of a requested one "
                      "is the exact test for a sparse 2 x 2 table.", README.read_text(encoding="utf-8"))

    def test_a_sparse_table_of_two_by_two_is_computed_exactly_and_a_larger_one_is_not(self):
        sparse = self.ask({"data": {"table": [[3, 1], [1, 4]]}, "test": "chi_square"})
        self.assertEqual((sparse["final_test"], sparse["n_cascades"], sparse["guardian_report"]["rerouted"]), ("fisher_exact", 1, True))
        large = self.ask({"data": {"table": [[30, 20], [15, 35]]}, "test": "chi_square"})
        self.assertEqual((large["final_test"], large["n_cascades"], large["guardian_report"]["rerouted"]),
                         ("chi_square_independence", 0, False))

    def test_a_t_test_on_skewed_samples_is_not_replaced_by_a_rank_test(self):
        rng = np.random.default_rng(20260804)
        a = rng.exponential(scale=1.0, size=20).round(6).tolist()
        b = rng.exponential(scale=2.0, size=20).round(6).tolist()
        answer = self.ask({"data": {"a": a, "b": b}, "test": "t_test"})
        self.assertEqual((answer["final_test"], answer["n_cascades"], answer["guardian_report"]["rerouted"]), ("welch_t", 0, False))
        self.assertEqual(answer["guardian_report"]["alternative_tests"], ["mann_whitney"])
        self.assertEqual(answer["result"]["test_name"], "Welch's t-test")
