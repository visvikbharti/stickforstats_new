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

    def test_the_readme_holds_the_table_that_the_script_writes(self):
        # (a second document held the table, a list of features of an earlier version; it left the tree on 23 Dec 2026)
        self.assertEqual([path.name for path in self.script.DOCUMENTS_WITH_THE_TABLE], ["README.md"])
        self.assertFalse((ROOT / "docs" / "FEATURES_DOCUMENTATION.md").exists())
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

    def test_no_document_counts_eight_validators_any_more(self):
        for document in (README,):
            text = document.read_text(encoding="utf-8")
            for gone in ("8 Validators", "8 validators", "Modality | Kernel density", "Missing Data Validator", "Scale Type Validator",
                         "Multicollinearity Validator"):
                self.assertNotIn(gone, text, (document.name, gone))
        # the list of changes of the first version keeps what that version had, and says what is so now
        self.assertIn("- Guardian (8 validators, 38 tests in that version; since version 1.3.0 the checks are the "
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
        flat = " ".join(self.readme.split())
        self.assertEqual(flat.count(sentence.replace("Guardian checks", "Its Guardian system checks")), 1)       # the first paragraph
        self.assertIn(sentence.replace("Guardian checks", "Its Guardian system checks")
                      + "; an analysis outside the registry is said to be not assessed.", flat)
        self.assertTrue(flat.startswith("# StickForStats"))
        self.assertIn("StickForStats is an open-source web platform for statistical analysis.", flat)
        # what Guardian does not do, in the words of the article
        self.assertIn("It names a test that fits, and runs none in place of the requested one.", flat)
        self.assertIn("It does not verify an analysis: what it could not check it reports as not assessed.", flat)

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
        # the README has no section "Validation" and no table of agreements any more; it names the two scripts that set
        # Guardian's checks beside base R, and points to the replication package for the numbers of the article
        self.assertNotIn("\n## Validation\n", self.readme)
        self.assertNotIn("| Test | Reference | Agreement |", self.readme)
        flat = " ".join(self.readme.split())
        self.assertIn("Every check that is computed from the values was set beside base R 4.4.1 on one small dataset for each procedure "
                      "(`paper/replication/checks_beside_r.py` and `paper/replication/r/checks_beside_r.R`).", flat)
        for script in ("checks_beside_r.py", "r/checks_beside_r.R", "reference_agreement.py", "README.md"):
            self.assertTrue((ROOT / "paper" / "replication" / script).is_file(), script)
        self.assertIn("`paper/replication/README.md`: the scripts that make the numbers of the article", self.readme)


class WhatTheReadmeSaysOfTheCascadeEngineTest(APITestCase):
    """"The one computation put in the place of a requested one is the exact test for a sparse 2 x 2 table.\""""

    def setUp(self):
        cache.clear()

    def ask(self, body):
        response = self.client.post("/api/v1/autonomous/cascade/", dict(body, alpha=0.05), format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_the_sentence_stands_in_the_readme(self):
        self.assertIn("It names a test that fits, and runs none in place of the requested one. The one computation that takes the place of a "
                      "requested one is the exact test for a chi-square request on a sparse 2 x 2 table.",
                      " ".join(README.read_text(encoding="utf-8").split()))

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
