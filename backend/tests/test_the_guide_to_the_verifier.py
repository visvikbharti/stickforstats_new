"""The guide for researchers (docs/VERIFIER_GUIDE.md) says what the Verifier does.

Every example file of the guide is put through the route of the page (``POST /api/v1/verify/bundle/``) and the answer
is compared with the guide's table. The limits, the kinds of files, the tests that can be computed again and the
four cases are compared with the code, and the rules of the match are tried on small tables.
"""
import json
import re
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from api.v1 import _upload_utils, verify_views
from core.manuscript import data_loader, test_resolver, why_not
from core.manuscript.claim_data_linker import link_claim_to_table
from core.manuscript.verdicts import STATISTIC_REPRODUCED, STATISTIC_REPRODUCED_MEANS

ROOT = Path(settings.BASE_DIR).parent
GUIDE = ROOT / "docs" / "VERIFIER_GUIDE.md"
EXAMPLES = ROOT / "docs" / "examples" / "verifier"
ROUTE = "/api/v1/verify/bundle/"
NAMES = ("two_groups", "paired", "two_columns", "several_groups", "not_matched")


def flat(text):
    return " ".join(text.split())


class Claim:
    """What the linker reads of a claim."""

    def __init__(self, claim_type, raw_text, test_name=""):
        self.claim_type, self.raw_text, self.test_name = claim_type, raw_text, test_name


class TheExamplesTest(APITestCase):

    def setUp(self):
        cache.clear()
        self.guide = GUIDE.read_text(encoding="utf-8")
        self.rows = {row[0].strip("`"): row for row in (
            [cell.strip() for cell in line.strip("|").split("|")] for line in self.guide.splitlines() if line.startswith("| `"))
            if row[0].strip("`") in NAMES}

    def ask(self, text, table_name):
        files = [SimpleUploadedFile("the_text.txt", text.encode("utf-8"), content_type="text/plain"),
                 SimpleUploadedFile(f"{table_name}.csv", (EXAMPLES / f"{table_name}.csv").read_bytes(), content_type="text/csv")]
        response = self.client.post(ROUTE, {"files": files}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def the_example(self, name):
        return self.ask((EXAMPLES / f"{name}.txt").read_text(encoding="utf-8"), name)

    def test_the_guide_has_a_row_for_every_example_and_every_file_is_in_the_repository(self):
        self.assertEqual(sorted(self.rows), sorted(NAMES))
        on_disk = sorted(path.name for path in EXAMPLES.iterdir())
        self.assertEqual(on_disk, sorted([f"{name}.{kind}" for name in NAMES for kind in ("csv", "txt")] + ["make_the_examples.py"]))
        for name, row in self.rows.items():
            # the sentence of the guide is the text of the file, and the table is as the guide describes it
            self.assertEqual(row[1], (EXAMPLES / f"{name}.txt").read_text(encoding="utf-8").strip(), name)
            table = pd.read_csv(EXAMPLES / f"{name}.csv")
            self.assertTrue(row[2].startswith(f"{len(table)} rows: "), name)
            self.assertEqual(re.findall(r"`(\w+)`", row[2]), list(table.columns), name)

    def test_the_four_examples_that_are_computed_again(self):
        told = {"two_groups": (None, "not determined"), "paired": ("paired_t", "words"), "two_columns": ("pearson", None),
                "several_groups": ("one_way_anova", None)}
        for name, (test, determined_by) in told.items():
            answer = self.the_example(name)
            (claim,) = answer["claims"]
            self.assertEqual((claim["verdict_name"], answer["not_computed"]), (STATISTIC_REPRODUCED, []), name)
            self.assertEqual((claim["recomputed"]["test"], claim["recomputed"]["determined_by"]), (test, determined_by), name)
            self.assertTrue(self.rows[name][3].startswith("Statistic reproduced"), name)
            self.assertEqual(claim["linked_dataset_id"], f"{name}.csv")
            # neither a key nor a note of the answer names a column of the table
            table = pd.read_csv(EXAMPLES / f"{name}.csv")
            whole = json.dumps({key: value for key, value in claim.items() if key != "claim_text"})
            for column in table.columns:
                self.assertNotIn(f"'{column}'", whole, (name, column))
            self.assertNotIn("reaction_time", json.dumps(answer))
        # what the guide says of each
        self.assertIn("with 18 degrees of freedom Student's and Welch's test are both possible and both reproduce the statistic, so the test "
                      "is not determined", self.rows["two_groups"][3])
        notes = self.the_example("two_groups")["claims"][0]["notes"]
        self.assertTrue(notes[0].startswith("the test is not determined: the sentence does not say which t-test; the printed degrees of freedom "
                                            "(18) allow Student's t-test and Welch's t-test, and both reproduce the statistic"))
        self.assertIn("t = -4.1682", notes[1])                       # the sign is that of the order of the groups, and is not compared
        self.assertIn("by the paired t-test", self.rows["paired"][3])
        self.assertIn("by Pearson's correlation, which is taken where the sentence names no other", self.rows["two_columns"][3])
        self.assertIn("test design inferred: defaulted to Pearson correlation", self.the_example("two_columns")["claims"][0]["notes"])
        self.assertIn("by a one-way ANOVA", self.rows["several_groups"][3])

    def test_the_example_that_is_not_matched_and_the_sentence_that_matches_it(self):
        answer = self.the_example("not_matched")
        self.assertEqual([(entry["case"], entry["claims"]) for entry in answer["not_computed"]], [(why_not.NO_DATA_MATCHED, ["C001"])])
        self.assertTrue(self.rows["not_matched"][3].startswith("Not computed again: no uploaded data could be matched."))
        sentence = (EXAMPLES / "not_matched.txt").read_text(encoding="utf-8")
        self.assertIn('Write "The two groups did not differ in height" and the result is matched and reproduced', flat(self.guide))
        named = self.ask(sentence.replace("The two groups did not differ,", "The two groups did not differ in height,"), "not_matched")
        self.assertEqual((named["claims"][0]["verdict_name"], named["not_computed"]), (STATISTIC_REPRODUCED, []))

    def test_what_is_said_of_the_kinds_that_are_not_computed_again(self):
        guide = flat(self.guide)
        self.assertIn("The report says of such a result that its kind of analysis is not supported.", guide)
        for text in ("Smoking was associated with the outcome, χ²(1) = 4.21, p = 0.040.",
                     "The coefficient of age was beta = 0.42, p = 0.003.", "The odds ratio was OR = 2.1, p = 0.01.",
                     "The hazard ratio was HR = 1.8, p = 0.02.", "The z statistic was z = 2.10, p = 0.036.", "Normality held, W = 0.97, p = 0.41."):
            answer = self.ask(text, "two_groups")
            self.assertEqual([entry["case"] for entry in answer["not_computed"]], [why_not.ANALYSIS_NOT_SUPPORTED], text)
        # a chi-square statistic that is not written with the Greek letter is not read
        for text in ("Smoking was associated with the outcome, chi2(1) = 4.21, p = 0.040.",
                     "Smoking was associated with the outcome, X2(1) = 4.21, p = 0.040."):
            self.assertEqual([entry["case"] for entry in self.ask(text, "two_groups")["not_computed"]], [why_not.NO_CLAIM_FOUND], text)
        self.assertIn("one written as `chi2(1) = 4.21` or `X2(1) = 4.21` is not", guide)
        # a one-sample t-test is reported as a claim without matching data
        one = self.ask("A one-sample t-test showed that the weight differed from 25, t(19) = 2.50, p = 0.022.", "two_groups")
        self.assertEqual([entry["case"] for entry in one["not_computed"]], [why_not.NO_DATA_MATCHED])
        self.assertIn("a one-sample t-test is read as a t-test without its kind and is reported as a claim to which no uploaded data could be "
                      "matched", guide)


class WhatTheGuideTakesFromTheCodeTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.guide = GUIDE.read_text(encoding="utf-8")
        cls.flat = flat(cls.guide)

    def test_the_kinds_of_files(self):
        rows = {row[0]: row[1] for row in ([cell.strip() for cell in line.strip("|").split("|")] for line in self.guide.splitlines()
                                           if line.startswith(("| The text of", "| A table of data", "| A picture of")))}
        listed = {name: set(re.findall(r"`(\.\w+)`", cells)) for name, cells in rows.items()}
        self.assertEqual(listed["The text of the manuscript, or of a supplement"], set(_upload_utils.MANUSCRIPT_EXT))
        self.assertEqual(listed["A table of data"], set(_upload_utils.DATA_EXT))
        self.assertEqual(listed["A picture of a figure or of a page"], set(_upload_utils.IMAGE_EXT))
        self.assertEqual(_upload_utils.classify_upload("results.txt")[0], "manuscript")
        self.assertEqual(_upload_utils.classify_upload("results.csv")[0], "data")
        self.assertIn("A `.txt` file is read as text of the manuscript, never as a table.", self.flat)

    def test_the_limits(self):
        self.assertIn(f"At most {verify_views._MAX_BUNDLE_FILES} files in one upload, each of at most {settings.MAX_FILE_UPLOAD_MB} MB. Of a "
                      f"table at most {data_loader.MAX_DATA_ROWS:,} rows are read, and a table of more than {data_loader.MAX_DATA_COLS:,} "
                      "columns is refused.", self.flat)

    def test_the_tests_that_are_computed_again(self):
        self.assertEqual(test_resolver.COMPUTED_AGAIN, ("independent_t", "welch_t", "paired_t", "mann_whitney_u", "pearson", "spearman",
                                                        "kendall", "one_way_anova", "kruskal_wallis"))
        table = self.guide[self.guide.index("| The reported result | Computed again as | The table needs |"):]
        first = [line.strip("|").split("|")[0].strip() for line in table.split("\n\n")[0].splitlines()[2:]]
        self.assertEqual(first, ["t-test of two groups (Student's, Welch's)", "Paired t-test", "Mann-Whitney test", "One-way ANOVA",
                                 "Kruskal-Wallis test", "Pearson's, Spearman's, Kendall's correlation"])
        self.assertEqual(test_resolver.UNVERIFIABLE_FAMILIES, {"beta", "odds_ratio", "hazard_ratio", "z_statistic", "shapiro_wilk"})

    def test_the_four_cases_and_the_meaning_of_the_best_verdict(self):
        for message, what_to_do in why_not.CASES.values():
            self.assertIn(f"| {message} | {what_to_do} |", self.guide)
        self.assertIn(f'has the name "{STATISTIC_REPRODUCED}"', self.flat)
        self.assertIn(STATISTIC_REPRODUCED_MEANS[0].lower() + STATISTIC_REPRODUCED_MEANS[1:], self.flat)
        self.assertIn("The Verifier has not been evaluated on independent manuscripts, and its output is not to be read as a verification of "
                      "a manuscript.", self.flat)

    def test_it_says_what_cannot_be_done_on_the_page(self):
        for said in ("**Neither the page nor the answer of the route names the columns that a claim was matched to.**",
                     "**A match cannot be inspected column by column or corrected on the page.**",
                     "A choice of the sheet is not implemented"):
            self.assertIn(said, self.flat)
        client = ROOT / "frontend" / "src"
        for name in ("components/manuscript/VerificationReport.jsx", "components/manuscript/BundleVerifier.jsx", "pages/ManuscriptVerifierPage.jsx"):
            source = (client / name).read_text(encoding="utf-8")
            self.assertNotIn("linked_dataset_id", source, name)
            self.assertNotIn("variable_names", source, name)
        for planned in ("will be", "is planned", "in a later version", "roadmap", "not yet"):
            self.assertNotIn(planned, self.guide.lower(), planned)


class TheRulesOfTheMatchTest(SimpleTestCase):

    def test_a_column_is_named_when_its_name_occurs_in_the_sentence(self):
        table = pd.DataFrame({"Reaction_Time": [1.0, 2.0, 3.5, 4.0, 6.0], "age": [20, 30, 41, 50, 62], "rt": [5.0, 3.0, 4.0, 1.0, 2.0]})
        linked = link_claim_to_table(Claim("r_value", "r = 0.9"), table, context_text="Reaction time rose with age, r = 0.9.")
        self.assertEqual((linked.status, linked.data_spec.variable_names), ("linked", ["Reaction_Time", "age"]))
        # a short name is found inside a longer word
        inside = link_claim_to_table(Claim("r_value", "r = 0.9"), table, context_text="Reaction time rose with the percentage, r = 0.9.")
        self.assertEqual(inside.status, "linked")
        self.assertEqual(inside.data_spec.variable_names, ["Reaction_Time", "age"])
        # and a name that the sentence does not hold is not found
        self.assertEqual(link_claim_to_table(Claim("r_value", "r = 0.9"), table, context_text="The two measures rose together, r = 0.9.").status,
                         "ambiguous")

    def test_one_column_is_chosen_when_the_sentence_names_one_or_the_table_has_one(self):
        two = pd.DataFrame({"group": ["a"] * 4 + ["b"] * 4, "height": [1.0, 2, 3, 4, 5, 6, 7, 8], "mass": [2.0, 1, 4, 3, 6, 5, 8, 7]})
        claim = Claim("t_statistic", "t(6) = 2.0")
        self.assertEqual(link_claim_to_table(claim, two, context_text="The groups differed, t(6) = 2.0.").status, "ambiguous")
        named = link_claim_to_table(claim, two, context_text="The groups differed in mass, t(6) = 2.0.")
        self.assertEqual((named.status, named.data_spec.variable_names[:2]), ("linked", ["mass", "group"]))
        one = two.drop(columns=["mass"])
        only = link_claim_to_table(claim, one, context_text="The groups differed, t(6) = 2.0.")
        self.assertEqual((only.status, only.data_spec.variable_names[:2]), ("linked", ["height", "group"]))
        # the two groups are the two entries in the order in which they first stand in the table
        self.assertEqual(only.data_spec.variable_names[2:], ["a", "b"])
        self.assertEqual(link_claim_to_table(claim, one.iloc[::-1], context_text="The groups differed, t(6) = 2.0.").data_spec.variable_names[2:],
                         ["b", "a"])

    def test_several_groups_are_a_column_of_3_to_12_entries_that_is_not_a_column_of_numbers(self):
        claim = Claim("f_statistic", "F(2, 9) = 3.0")
        values = [float(i) for i in range(26)]
        for levels, status in ((3, "linked"), (12, "linked"), (13, "ambiguous"), (2, "ambiguous")):
            table = pd.DataFrame({"value": values, "dose": [f"d{i % levels}" for i in range(26)]})
            self.assertEqual(link_claim_to_table(claim, table, context_text="The value differed with dose, F(2, 9) = 3.0.").status, status, levels)
        # a column of numbers with three different values is no column of groups: the sentence names the values alone, so that
        # the column of the groups is the only thing left to find
        numbers = pd.DataFrame({"value": values, "dose": [float(i % 3) for i in range(26)]})
        self.assertEqual(link_claim_to_table(claim, numbers, context_text="The value differed between the groups, F(2, 9) = 3.0.").status,
                         "ambiguous")
        words = pd.DataFrame({"value": values, "dose": [f"d{i % 3}" for i in range(26)]})
        self.assertEqual(link_claim_to_table(claim, words, context_text="The value differed between the groups, F(2, 9) = 3.0.").status,
                         "linked")

    def test_the_pairs_are_the_rows_in_their_order_and_need_as_many_rows_under_both_entries(self):
        claim = Claim("t_statistic", "t(3) = 2.0", test_name="paired t-test")
        table = pd.DataFrame({"time": ["before"] * 4 + ["after"] * 4, "score": [1.0, 2, 3, 4, 2, 4, 5, 9], "subject": list("abcd") + list("dcba")})
        linked = link_claim_to_table(claim, table, context_text="The score changed with time, t(3) = 2.0.")
        self.assertEqual(linked.data_spec.groups, [[1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 5.0, 9.0]])       # by the order of the rows, not by `subject`
        unequal = link_claim_to_table(claim, table.iloc[:7], context_text="The score changed with time, t(3) = 2.0.")
        self.assertEqual(unequal.status, "ambiguous")
        self.assertIn("a paired test needs the same number of rows in both levels of 'time' (4 and 3 found)", unequal.reason)

    def test_the_sentence_of_a_result_ends_at_a_full_stop_that_a_space_follows(self):
        from core.manuscript.verify_pipeline import _context
        text = "Mass was measured. Height did not differ, t(6) = 2.41, p = 0.05. Mass was not tested."
        self.assertEqual(_context(text, text.index("t(6)")), "Height did not differ, t(6) = 2.41, p = 0.05.")


class TheSecondPartAndTheLinksTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.guide = flat(GUIDE.read_text(encoding="utf-8"))
        cls.client_source = ROOT / "frontend" / "src"

    def test_the_two_boxes_of_the_panel_are_those_of_the_client(self):
        declaration = (self.client_source / "components/Guardian/declaration.js").read_text(encoding="utf-8")
        for statement in ("Every row is another subject", "The outcome is a continuous measurement"):
            self.assertIn(f"'{statement}'", declaration)
            self.assertIn(f'"{statement}"', self.guide)
        self.assertIn('With nothing declared a result reads "not verified".', self.guide)

    def test_no_page_of_the_hub_sends_an_identifier_of_the_unit(self):
        sends = [path for path in self.client_source.rglob("*.js*") if "__tests__" not in path.parts and ".test." not in path.name
                 and re.search(r"\bunitIds\b|\bunit_ids\b", path.read_text(encoding="utf-8"))]
        self.assertEqual([path.name for path in sends], ["GuardianService.js"])                  # the service can; no page asks it to
        self.assertIn("**A column of identifiers is not read by the pages of the hub.**", self.guide)

    def test_what_the_genomics_page_asks_of_the_subject(self):
        page = (self.client_source / "pages/GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")
        self.assertIn("A column of the sheet holds the subject (patient, animal or culture) of every sample", page)
        self.assertIn("Every sample comes from another subject", page)
        self.assertIn("either a column of the sheet holds the subject (patient, animal or culture) of every sample, and you choose that "
                      "column, or you declare that every sample comes from another subject", self.guide)
        self.assertTrue((ROOT / "paper/replication/case_study_4/worked_example.py").is_file())

    def test_the_guide_is_linked_from_the_readme_from_the_page_and_from_the_document_for_developers(self):
        self.assertIn("(docs/VERIFIER_GUIDE.md)", (ROOT / "README.md").read_text(encoding="utf-8"))
        page = (self.client_source / "pages/ManuscriptVerifierPage.jsx").read_text(encoding="utf-8")
        self.assertIn("docs/VERIFIER_GUIDE.md", page)
        self.assertIn("(VERIFIER_GUIDE.md)", (ROOT / "docs" / "INGESTION_ARCHITECTURE.md").read_text(encoding="utf-8"))
        # and the guide leads to the list of the files that the application imports, which it does not repeat
        self.assertIn("(WHAT_THE_APPLICATION_IMPORTS.md)", GUIDE.read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "WHAT_THE_APPLICATION_IMPORTS.md").is_file())

    def test_the_document_on_ingestion_is_split_into_what_exists_and_what_is_planned(self):
        text = (ROOT / "docs" / "INGESTION_ARCHITECTURE.md").read_text(encoding="utf-8")
        exists, planned = "\n## Part 1: What exists\n", "\n## Part 2: What is planned, and is not implemented\n"
        self.assertEqual((text.count(exists), text.count(planned)), (1, 1))
        first, second = text[text.index(exists):text.index(planned)], text[text.index(planned):]
        for item in ("Ambiguous-link review", "Async (Celery)", "MIME validation", "Multi-sheet Excel", "Claim de-duplication",
                     "fuzzy/data-dictionary matching", "cross-checking a figure-extracted stat against the text/tables"):
            self.assertIn(item, second, item)
            self.assertNotIn(item, first, item)
        for item in ("POST /api/v1/verify/bundle/", "data_loader.load_dataframe", "Of a workbook only the first sheet is read."):
            self.assertIn(item, first, item)
        for word in ("roadmap", "not yet", "planned"):
            self.assertNotIn(word, first.lower(), word)
