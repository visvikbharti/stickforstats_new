"""
POST /api/v1/genomics/count-models/: Guardian's design check, the design, the script.

Before any model Guardian's design check is made (core/guardian/design_check.py), which the route
asks through the bridge. It checks, in this order: the table holds raw counts; every condition
has at least two samples; the unit of analysis is declared; repeated subjects are in the design;
the design can be estimated. The design is chosen from what the request declares about its
samples. No model is run inside a request: where the site runs count models, a request that
passes the design check becomes a job (tests/test_genomics_count_model_jobs.py), and where it
does not, the answer says so. In both cases the answer carries the script of the analysis, which
gives the site's own results outside the site, beside counts.csv and samples.csv.

A count model is not a procedure of the Guardian registry. Under the key "guardian" an answer
with status 200 or 422 says two things, in this order: the design was checked by Guardian, with
the outcome of each of the five checks; the count model itself is not assessed. It never says
"clear".

Three sample sheets are used: every sample another subject; six subjects who each give both
conditions (the fixture of the runner); and the sheet of the RNA-seq study of the paper, in
which 55 patients gave 91 samples and 10 of them gave both tissues.
"""

import csv
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy
from django.test import SimpleTestCase, override_settings

from api.v1 import guardian_first
from core.guardian import design_check, procedures, scope
from core.services.genomics import count_models

ROUTE = "/api/v1/genomics/count-models/"
ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "genomics_count_models"
CHECKS = ["raw_counts", "replicates", "unit_of_analysis", "design", "estimable"]

with open(FIXTURE / "counts.csv", newline="") as handle:
    _table = list(csv.reader(handle))
with open(FIXTURE / "samples.csv", newline="") as handle:
    _sheet = list(csv.DictReader(handle))
GENES, SAMPLES = [row[0] for row in _table[1:]], _table[0][1:]
COUNTS = [[int(cell) for cell in row[1:]] for row in _table[1:]]
CONDITIONS, SUBJECTS = [row["condition"] for row in _sheet], [row["subject"] for row in _sheet]

with open(ROOT / "paper" / "replication" / "case_study_4" / "data" / "GSE271517_sample_assignment.csv", newline="") as handle:
    STUDY = list(csv.DictReader(handle))
STUDY_SAMPLES = [row["gsm"] for row in STUDY]
STUDY_COUNTS = numpy.random.RandomState(20261214).negative_binomial(5, 5 / 205, (150, len(STUDY))).tolist()
STUDY_GENES = [f"gene{number:03d}" for number in range(1, 151)]
# Three runs that each hold two of the six subjects, so that every run has both conditions.
BY_RUN = ["run1"] * 4 + ["run2"] * 4 + ["run3"] * 4
# The function itself: the tests below put a stand-in in its place.
ASK_FOR_R = count_models.r_is_here.__wrapped__
THE_MODEL = {"assessed": False, "status": "not assessed by Guardian", "message": design_check.THE_MODEL_IS_NOT_ASSESSED}


def pairs(**changed):
    """The fixture of the runner: six subjects who each give a control and a treated sample."""
    body = {"gene_names": GENES, "sample_names": SAMPLES, "counts": COUNTS, "conditions": CONDITIONS, "subjects": SUBJECTS,
            "contrast": {"level": "treated", "against": "control"}}
    body.update(changed)
    return {key: value for key, value in body.items() if value is not None}


def study(**changed):
    """The sample sheet of the RNA-seq study, with counts drawn here: only the design is under test."""
    body = {"gene_names": STUDY_GENES, "sample_names": STUDY_SAMPLES, "counts": STUDY_COUNTS,
            "conditions": [row["tumor_type"] for row in STUDY], "subjects": [row["patient_id"] for row in STUDY],
            "contrast": {"level": "Metastasis", "against": "Primary_tumor"}}
    body.update(changed)
    return {key: value for key, value in body.items() if value is not None}


def with_cell(row, column, value):
    counts = [list(values) for values in COUNTS]
    counts[row][column] = value
    return counts


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class Asked(SimpleTestCase):

    def ask(self, body, status=200):
        answer = self.client.post(ROUTE, data=json.dumps(body), content_type="application/json")
        self.assertEqual(answer.status_code, status, answer.content[:400])
        answer = answer.json()
        if status == 400:           # a request that could not be read was put to no check
            self.assertNotIn("guardian", answer)
            return answer
        # the two things that Guardian says, in their order: the design was checked; the model is not assessed
        said = answer["guardian"]
        self.assertEqual(list(said), ["design_check", "count_model"])
        self.assertEqual(list(said["design_check"]), ["status", "outcome", "stopped_by", "checks"])
        self.assertEqual(said["design_check"]["status"], "design checked by Guardian")
        self.assertEqual([entry["check"] for entry in said["design_check"]["checks"]], CHECKS)
        self.assertEqual(said["count_model"], THE_MODEL)
        self.assertNotIn("clear", json.dumps(said).lower())
        self.assertEqual(list(answer)[:2], ["status", "guardian"])
        self.assertNotIn("checks", answer)                    # the five outcomes stand in one place
        # no model is run inside a request: its answer never holds results
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"]), (None, None, None, None))
        return answer

    @staticmethod
    def checks(answer):
        return answer["guardian"]["design_check"]["checks"]

    def assertStopped(self, body, check, *said):
        answer = self.ask(body, 422)
        self.assertEqual((answer["status"], answer["stopped_by"]), ("stopped", check), answer["sentence"])
        position = CHECKS.index(check)
        self.assertEqual([entry["outcome"] for entry in self.checks(answer)],
                         ["passed"] * position + ["failed"] + ["not_reached"] * (4 - position))
        self.assertEqual(self.checks(answer)[position]["sentence"], answer["sentence"])
        self.assertEqual([entry["sentence"] is None for entry in self.checks(answer)], [False] * (position + 1) + [True] * (4 - position))
        self.assertEqual((answer["guardian"]["design_check"]["outcome"], answer["guardian"]["design_check"]["stopped_by"]), ("stopped", check))
        for words in said:
            self.assertIn(words, answer["sentence"])
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["script"], answer["summary"]),
                         (None, None, None, None, None))
        return answer


# -------------------------------------------------------------------------------------------------
# The five checks, each with a request that fails it. No model is reached, so no R is needed.
# -------------------------------------------------------------------------------------------------

class EachCheckStopsARequestThatFailsIt(Asked):

    def setUp(self):
        # A request that passed every check would be handed to R. None of these may be.
        patcher = mock.patch.object(count_models, "run_the_runner", side_effect=AssertionError("a model was reached"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_1_a_table_that_is_not_raw_counts(self):
        for value in (12.5, -3, None, "12", True, 2 ** 31, [3]):
            with self.subTest(value=value):
                self.assertStopped(pairs(counts=with_cell(2, 1, value)), "raw_counts", (
                    "A count model needs raw counts: whole numbers of zero or more. 1 of the 3600 values are not; the first is gene "
                    "gene003 in sample P1_treated. Counts per million, TPM, FPKM and logarithms are not counts."))
        self.assertStopped(pairs(counts=with_cell(7, 0, 0.5)[:5] + [[0.25] * 12] + with_cell(7, 0, 0.5)[6:]), "raw_counts",
                           "13 of the 3600 values are not; the first is gene gene006 in sample P1_control.")

    def test_1_counts_per_million_are_refused_with_the_sentence(self):
        totals = [sum(row[column] for row in COUNTS) for column in range(12)]
        per_million = [[value * 1e6 / total for value, total in zip(row, totals)] for row in COUNTS]
        whole = sum(float(value).is_integer() for row in per_million for value in row)
        self.assertStopped(pairs(counts=per_million), "raw_counts", f"{3600 - whole} of the 3600 values are not",
                           "A count model needs raw counts", "Counts per million, TPM, FPKM and logarithms are not counts.")

    def test_1_whole_numbers_written_as_decimals_are_counts(self):
        with mock.patch.object(count_models, "r_is_here", return_value=False):
            answer = self.ask(pairs(counts=[[float(value) for value in row] for row in COUNTS]))
        self.assertEqual(self.checks(answer)[0], {"check": "raw_counts", "outcome": "passed",
                                               "sentence": "The table holds raw counts: 300 genes by 12 samples, whole numbers of zero or more."})

    def test_1_a_sample_without_reads(self):
        counts = [row[:3] + [0] + row[4:] for row in COUNTS]
        self.assertStopped(pairs(counts=counts), "raw_counts",
                           "Every sample needs reads, and 1 of the 12 samples have none: all their counts are 0. The first is sample P2_treated.")
        two = [row[:3] + [0] + row[4:9] + [0] + row[10:] for row in COUNTS]
        self.assertStopped(pairs(counts=two), "raw_counts", "2 of the 12 samples have none: all their counts are 0. The first is sample P2_treated.")

    def test_2_a_condition_with_one_sample(self):
        conditions = ["third" if name == "P6_treated" else condition for name, condition in zip(SAMPLES, CONDITIONS)]
        self.assertStopped(pairs(conditions=conditions), "replicates",
                           "Every condition needs at least two samples, and the condition third has one.")

    def test_2_fewer_than_three_samples_is_a_caveat_and_the_analysis_goes_on(self):
        keep = [0, 1, 2, 3]
        body = pairs(sample_names=[SAMPLES[index] for index in keep], counts=[[row[index] for index in keep] for row in COUNTS],
                     conditions=[CONDITIONS[index] for index in keep], subjects=[SUBJECTS[index] for index in keep])
        with mock.patch.object(count_models, "r_is_here", return_value=False):
            answer = self.ask(body)
        self.assertEqual(answer["status"], "not_run_here")
        self.assertEqual(answer["caveats"], [
            "The condition control has two samples. With fewer than three in a condition the variation between samples is estimated from very little.",
            "The condition treated has two samples. With fewer than three in a condition the variation between samples is estimated from very little."])
        three = list(range(6))
        with mock.patch.object(count_models, "r_is_here", return_value=False):
            self.assertEqual(self.ask(pairs())["caveats"], [])
            self.assertEqual(self.ask(pairs(sample_names=SAMPLES[:6], counts=[row[:6] for row in COUNTS], conditions=CONDITIONS[:6],
                                            subjects=SUBJECTS[:6]))["caveats"], [])
        self.assertEqual([CONDITIONS[index] for index in three].count("control"), 3)

    def test_3_a_request_that_declares_no_unit(self):
        for declared in (None, False):
            with self.subTest(declared=declared):
                answer = self.assertStopped(pairs(subjects=None, declared_independent=declared), "unit_of_analysis",
                                            "The unit of analysis is not declared, so no model is fitted.", '"subjects"', '"declared_independent": true')
                self.assertEqual(answer.get("how_to_declare"), design_check.HOW_TO_DECLARE)

    def test_3_a_request_that_declares_both(self):
        self.assertStopped(pairs(declared_independent=True), "unit_of_analysis", 'Send "subjects" or "declared_independent": true, not both.')

    def test_4_subjects_who_gave_unequal_sets_and_no_design_named(self):
        answer = self.assertStopped(study(), "design",
                                    'Subjects gave unequal sets of samples, so the request names the design in "design".',
                                    '"random_block": all samples, with the subject as a random block (91 samples of 55 subjects).',
                                    '"paired": the samples of the subjects who gave every condition, with the subject and the condition in the model (35 samples of 10 subjects).')
        self.assertEqual(answer["design"], {"design": None, "offered": [
            {"design": "random_block", "engine": "limma_voom", "samples": 91, "subjects": 55, "what": "all samples, with the subject as a random block"},
            {"design": "paired", "engine": "edger_ql, deseq2 or limma_voom", "samples": 35, "subjects": 10,
             "what": "the samples of the subjects who gave every condition, with the subject and the condition in the model"}]})

    def test_4_the_independent_design_is_never_fitted_to_repeated_subjects(self):
        self.assertStopped(study(design="independent"), "design",
                           "The independent design is not fitted to subjects who gave more than one sample: 17 of the 55 subjects did.")
        self.assertStopped(pairs(design="independent"), "design",
                           "The design follows from what was declared, and it is paired", 'Leave "design" out, or name that one.')

    def test_4_a_design_that_is_not_the_one_that_follows_from_the_declaration(self):
        self.assertStopped(pairs(design="random_block"), "design", "The design follows from what was declared, and it is paired")
        self.assertStopped(pairs(subjects=None, declared_independent=True, design="paired"), "design",
                           "The design follows from what was declared, and it is independent")
        apart = [f"S{number}" for number in range(12)]
        self.assertStopped(pairs(subjects=apart, design="random_block"), "design", "and it is independent: The subjects are all different")

    def test_4_a_random_block_with_an_engine_that_does_not_fit_one(self):
        for engine in ("edger_ql", "deseq2"):
            self.assertStopped(study(design="random_block", engine=engine), "design", "A random block is fitted by limma_voom only.")

    def test_4_where_no_two_subjects_gave_every_condition_only_the_random_block_is_offered(self):
        conditions = ["control" if subject in ("P1", "P2", "P3") else "treated" for subject in SUBJECTS]
        answer = self.assertStopped(pairs(conditions=conditions), "design", "(12 samples of 6 subjects).",
                                    "No two subjects gave every condition, so there is no paired design.")
        self.assertIsNotNone(answer["design"])
        self.assertEqual([offer["design"] for offer in answer["design"]["offered"]], ["random_block"])
        self.assertStopped(pairs(conditions=conditions, design="paired"), "design", "No two subjects gave every condition")
        # one subject alone who gave both conditions is no paired design either
        one = ["treated" if name == "P1_treated" else condition for name, condition in zip(SAMPLES, conditions)]
        self.assertEqual(sorted({condition for subject, condition in zip(SUBJECTS, one) if subject == "P1"}), ["control", "treated"])
        alone = self.assertStopped(pairs(conditions=one), "design", "No two subjects gave every condition, so there is no paired design.")
        self.assertIsNotNone(alone["design"])
        self.assertEqual([offer["design"] for offer in alone["design"]["offered"]], ["random_block"])

    def test_5_a_condition_confounded_with_the_batch(self):
        batches = ["run1" if condition == "control" else "run2" for condition in CONDITIONS]
        for more in ({}, {"subjects": None, "declared_independent": True}):
            self.assertStopped(pairs(batches=batches, **more), "estimable",
                               "The design cannot be estimated: the condition is confounded with the batch")
        self.assertStopped(study(batches=["run1" if row["tumor_type"] == "Metastasis" else "run2" for row in STUDY], design="random_block"),
                           "estimable", "the condition is confounded with the batch")

    def test_5_as_many_coefficients_as_samples(self):
        keep = [SAMPLES.index(name) for name in ("P1_control", "P2_control", "P1_treated", "P3_treated")]
        body = pairs(sample_names=[SAMPLES[index] for index in keep], counts=[[row[index] for index in keep] for row in COUNTS],
                     conditions=[CONDITIONS[index] for index in keep], subjects=None, declared_independent=True,
                     batches=["run1", "run2", "run1", "run3"])
        self.assertStopped(body, "estimable", "it has as many coefficients as there are samples")

    def test_the_checks_come_in_their_order(self):
        conditions = ["third" if name == "P6_treated" else condition for name, condition in zip(SAMPLES, CONDITIONS)]
        batches = ["run1" if condition == "control" else "run2" for condition in CONDITIONS]
        self.assertStopped(pairs(counts=with_cell(2, 1, 0.5), conditions=conditions, subjects=None), "raw_counts")
        self.assertStopped(pairs(conditions=conditions, subjects=None), "replicates")
        self.assertStopped(pairs(subjects=None, design="random_block", batches=batches), "unit_of_analysis")
        self.assertStopped(pairs(design="random_block", batches=batches), "design")
        self.assertStopped(pairs(batches=batches), "estimable")


class ARequestThatCannotBeRead(Asked):

    def test_it_is_answered_with_status_400_and_a_sentence(self):
        cases = {
            "a gene name with a space": pairs(gene_names=["gene 001"] + GENES[1:]),
            "a sample name that is code": pairs(sample_names=['system("x")'] + SAMPLES[1:]),
            "a condition with a quotation mark": pairs(conditions=['con"trol' if c == "control" else c for c in CONDITIONS], contrast={"level": "treated", "against": 'con"trol'}),
            "a subject with a semicolon": pairs(subjects=["P;1"] + SUBJECTS[1:]),
            "a gene twice": pairs(gene_names=["gene002"] + GENES[1:]),
            "a row too few": pairs(counts=COUNTS[:-1]),
            "a row that is too short": pairs(counts=[COUNTS[0][:-1]] + COUNTS[1:]),
            "a condition too few": pairs(conditions=CONDITIONS[:-1]),
            "a subject too many": pairs(subjects=SUBJECTS + ["P7"]),
            "no contrast": pairs(contrast=None),
            "a contrast of one condition": pairs(contrast={"level": "treated", "against": "treated"}),
            "a contrast of lists": pairs(contrast={"level": ["treated"], "against": ["control"]}),
            "a contrast with a third key": pairs(contrast={"level": "treated", "against": "control", "also": "x"}),
            "a contrast with a condition that no sample has": pairs(contrast={"level": "treated", "against": "placebo"}),
            "an engine that there is not": pairs(engine="wilcoxon"),
            "a design that there is not": pairs(design="unpaired"),
            "an alpha of 1": pairs(alpha=1),
            "an alpha that is a text": pairs(alpha="0.05"),
            "a declaration that is a text": pairs(subjects=None, declared_independent="yes"),
            "no counts": pairs(counts=None),
        }
        for what, body in cases.items():
            with self.subTest(what=what):
                answer = self.ask(body, 400)
                self.assertEqual(list(answer), ["error"])
                self.assertTrue(answer["error"].endswith("."), answer["error"])
                self.assertNotIn("system(", answer["error"])

    def test_the_sentence_names_the_place_of_a_name_and_not_the_name(self):
        answer = self.ask(pairs(gene_names=GENES[:4] + ["a b", "c d"] + GENES[6:]), 400)
        self.assertEqual(answer["error"], "A name may hold letters (A to Z, a to z), digits, dots, dashes and underscores, and nothing "
                                          'else. Entry 5 of "gene_names" does not; it is the first of 2.')


# -------------------------------------------------------------------------------------------------
# The design that follows from three sample sheets, and the answer where R is not installed.
# -------------------------------------------------------------------------------------------------

class TheDesignFollowsFromWhatWasDeclared(Asked):

    def setUp(self):
        patcher = mock.patch.object(count_models, "r_is_here", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def design(self, body, estimated=None):
        answer = self.ask(body)
        self.assertEqual([entry["outcome"] for entry in self.checks(answer)], ["passed"] * 5)
        self.assertEqual((answer["guardian"]["design_check"]["outcome"], answer["guardian"]["design_check"]["stopped_by"]), ("passed", None))
        if estimated:
            self.assertEqual(self.checks(answer)[4]["sentence"], f"The design can be estimated: {estimated}.")
        return answer["design"]

    def test_every_sample_another_subject_gives_the_independent_design(self):
        declared = self.design(pairs(subjects=None, declared_independent=True), "2 coefficients for 12 samples")
        self.assertEqual((declared["design"], declared["engine"], declared["terms"], declared["random_block"], declared["samples"], declared["subjects"]),
                         ("independent", "edger_ql", ["condition"], None, 12, 12))
        self.assertEqual(declared["why"], "Every sample is another subject (declared): the independent design.")
        named = self.design(pairs(subjects=[f"S{number}" for number in range(12)]))
        self.assertEqual((named["design"], named["why"]), ("independent", "The subjects are all different: the independent design."))
        self.assertEqual(self.design(pairs(subjects=None, declared_independent=True, batches=BY_RUN), "4 coefficients for 12 samples")["terms"],
                         ["batch", "condition"])

    def test_subjects_who_each_gave_every_condition_give_the_paired_design(self):
        design = self.design(pairs(), "7 coefficients for 12 samples")
        self.assertEqual(self.design(pairs(batches=BY_RUN), "7 coefficients for 12 samples")["terms"], ["subject", "condition"])
        self.assertEqual((design["design"], design["engine"], design["terms"], design["samples"], design["subjects"], design["offered"]),
                         ("paired", "edger_ql", ["subject", "condition"], 12, 6, None))
        self.assertEqual(design["why"], "Every subject gave every condition: the paired design, with the subject and the condition in the model.")
        self.assertEqual(self.design(pairs(engine="deseq2", design="paired"))["engine"], "deseq2")

    def test_the_sheet_of_the_rna_seq_study_offers_two_designs_and_the_request_names_one(self):
        block = self.design(study(design="random_block"), "2 coefficients for 91 samples")
        self.assertEqual((block["design"], block["engine"], block["terms"], block["random_block"], block["samples"], block["subjects"]),
                         ("random_block", "limma_voom", ["condition"], "subject", 91, 55))
        paired = self.design(study(design="paired"), "11 coefficients for 35 samples")
        self.assertEqual((paired["design"], paired["engine"], paired["terms"], paired["samples"], paired["subjects"]),
                         ("paired", "edger_ql", ["subject", "condition"], 35, 10))
        for design in (block, paired):
            self.assertEqual([(offer["design"], offer["samples"], offer["subjects"]) for offer in design["offered"] or []],
                             [("random_block", 91, 55), ("paired", 35, 10)])
        self.assertIn("The request names the design: the samples of the subjects who gave every condition", paired["why"])
        self.assertIn("(35 samples of 10 subjects)", paired["why"])

    def test_a_paired_design_on_two_of_the_subjects_says_that_a_condition_has_two_samples(self):
        # P1 and P2 gave both conditions; of the four others, two gave a control only and two a treated only
        keep = [index for index, (subject, condition) in enumerate(zip(SUBJECTS, CONDITIONS))
                if subject in ("P1", "P2") or (subject in ("P3", "P4")) == (condition == "control")]
        body = pairs(sample_names=[SAMPLES[index] for index in keep], counts=[[row[index] for index in keep] for row in COUNTS],
                     conditions=[CONDITIONS[index] for index in keep], subjects=[SUBJECTS[index] for index in keep])
        self.assertEqual(len(keep), 8)
        paired = self.ask(dict(body, design="paired"))
        self.assertEqual((paired["design"]["samples"], paired["design"]["subjects"]), (4, 2))
        self.assertEqual(paired["caveats"], [
            "Of the 4 samples that this design uses, the condition control has two. With fewer than three in a condition the variation between samples is estimated from very little.",
            "Of the 4 samples that this design uses, the condition treated has two. With fewer than three in a condition the variation between samples is estimated from very little."])
        self.assertEqual(self.ask(dict(body, design="random_block"))["caveats"], [])
        self.assertEqual(self.ask(study(design="paired"))["caveats"], [])

    def test_no_value_of_the_table_changes_the_design(self):
        # The same sample sheet with other counts gives the same design and the same sentence.
        other = numpy.random.RandomState(1).poisson(3000, (300, 12)).tolist()
        self.assertEqual(self.design(pairs(counts=other)), self.design(pairs()))

    def test_where_count_models_are_not_run_the_answer_says_that_the_analysis_was_not_run(self):
        answer = self.ask(pairs())
        self.assertEqual(answer["status"], "not_run_here")
        self.assertEqual(answer["sentence"], "The analysis was not run here: count models are not run on this server. The script in this "
                                             "answer runs it outside the site, beside counts.csv and samples.csv.")
        self.assertNotIn("job", answer)
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"]), (None, None, None, None))
        self.assertEqual(answer["script_name"], "count_model_analysis.R")
        self.assertIn("DESIGN <- '{\"engine\": \"edger_ql\", \"design\": \"paired\", \"contrast\": {\"level\": \"treated\", \"against\": \"control\"}, \"alpha\": 0.05}'",
                      answer["script"])

    def test_r_is_looked_for_and_not_assumed(self):
        with mock.patch.object(count_models.shutil, "which", return_value=None), mock.patch.object(count_models.subprocess, "run") as run:
            self.assertIs(ASK_FOR_R(), False)
            run.assert_not_called()
        with mock.patch.object(count_models, "PACKAGES", ("edgeR", "a_package_that_is_not_installed")):
            self.assertIs(ASK_FOR_R(), False)


class TheScriptOfTheAnalysis(Asked):

    def setUp(self):
        patcher = mock.patch.object(count_models, "r_is_here", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_it_is_the_runner_with_the_analysis_written_under_it(self):
        script = self.ask(study(design="paired", engine="deseq2", alpha=0.1))["script"]
        runner = count_models.RUNNER.read_text(encoding="utf-8")
        call = "main(commandArgs(trailingOnly = TRUE))\n"
        self.assertTrue(runner.endswith(call))
        head, rest = script.split(runner[:-len(call)])
        self.assertTrue(head.startswith("#!/usr/bin/env Rscript\n# The analysis of one request to StickForStats, to be run outside the site.\n"))
        self.assertTrue(all(line.startswith("#") or not line for line in head.splitlines()))
        self.assertIn("# This analysis: engine deseq2; design paired (the subject and the condition);\n# Metastasis against Primary_tumor; alpha 0.1; 35 samples.\n", head)
        self.assertNotIn(call, script)
        both = sorted({row["patient_id"] for row in STUDY if row["tumor_type"] == "Metastasis"} & {row["patient_id"] for row in STUDY if row["tumor_type"] == "Primary_tumor"})
        used = [row["gsm"] for row in STUDY if row["patient_id"] in both]
        self.assertEqual(len(used), 35)
        self.assertIn('DESIGN <- \'{"engine": "deseq2", "design": "paired", "contrast": {"level": "Metastasis", "against": "Primary_tumor"}, "alpha": 0.1}\'\n', rest)
        self.assertIn("SAMPLES <- c(" + ", ".join(f'"{name}"' for name in used) + ")\n", rest)
        self.assertIn('COLUMNS <- c("sample", "condition", "subject")\nEVERY_SAMPLE_IS_ANOTHER_SUBJECT <- FALSE\n', rest)
        self.assertTrue(rest.rstrip("\n").endswith('this_analysis(if (length(arguments) > 0) arguments[1] else ".")'))

    def test_it_says_when_every_sample_is_another_subject_and_holds_the_batch(self):
        script = self.ask(pairs(subjects=None, declared_independent=True, batches=BY_RUN))["script"]
        self.assertIn('COLUMNS <- c("sample", "condition", "subject", "batch")\nEVERY_SAMPLE_IS_ANOTHER_SUBJECT <- TRUE\n', script)
        self.assertIn("design independent (the condition and the batch)", script)

    def test_a_stopped_request_has_no_script(self):
        self.assertIsNone(self.ask(pairs(subjects=None), 422)["script"])

    def test_only_names_and_numbers_of_a_request_are_written_into_it(self):
        clean = {"engine": "edger_ql", "design": "paired", "contrast": {"level": "a", "against": "b"}, "alpha": 0.05,
                 "samples": ["s1", "s2"], "columns": ["sample", "condition", "subject"], "every_sample_is_another_subject": False}
        self.assertIn('SAMPLES <- c("s1", "s2")\n', count_models.exported_script(clean))
        code = "x'); system('y"
        for changed in ({"samples": ["s1", code]}, {"columns": ["sample", code]}, {"engine": code}, {"design": code},
                        {"contrast": {"level": code, "against": "b"}}, {"contrast": {"level": "a", "against": code}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                count_models.exported_script({**clean, **changed})


# -------------------------------------------------------------------------------------------------
# The analysis itself, where R and the packages are installed.
# -------------------------------------------------------------------------------------------------

@unittest.skipUnless(ASK_FOR_R(), "R with edgeR, limma, DESeq2 and jsonlite is not installed here")
class TheAnalysisIsRunAndTheScriptGivesTheSameResults(Asked):
    """With R: the site runs the analysis as a job, and the script of the answer gives the job's results outside the site."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(COUNT_MODELS_RUN_HERE=True, COUNT_MODEL_JOBS_DIR=Path(folder.name))
        settings.enable()
        self.addCleanup(settings.disable)

    def ask(self, body, status=202):
        """The answer of the job that a request becomes: the task runs at once in a test, so the job has ended."""
        made = super().ask(body, status)
        self.assertEqual(sorted(made["job"]), ["address", "id", "kept_for", "state"])
        self.assertEqual(made["job"]["address"], f"{ROUTE}jobs/{made['job']['id']}/")
        answer = self.client.get(made["job"]["address"])
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        answer = answer.json()
        self.assertEqual({key: answer[key] for key in ("guardian", "design", "script", "script_name", "contrast", "alpha")},
                         {key: made[key] for key in ("guardian", "design", "script", "script_name", "contrast", "alpha")})
        self.assertEqual((made["status"], made["job"]["state"]), (answer["status"], answer["job"]["state"]))
        return answer

    def by_the_script(self, answer, names, counts, sheet_columns, sheet_rows):
        """The results that the script of an answer gives beside the two files of the whole request."""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with open(folder / "counts.csv", "w", newline="") as handle:
                csv.writer(handle, lineterminator="\n").writerows([["gene"] + names] + [[gene] + row for gene, row in counts])
            with open(folder / "samples.csv", "w", newline="") as handle:
                csv.writer(handle, lineterminator="\n").writerows([sheet_columns] + sheet_rows)
            (folder / answer["script_name"]).write_text(answer["script"], encoding="utf-8")
            done = subprocess.run([shutil.which("Rscript"), "--vanilla", answer["script_name"]], cwd=folder, capture_output=True, text=True, timeout=900)
            self.assertEqual(done.returncode, 0, done.stderr[-600:])
            self.assertEqual(sorted(path.name for path in folder.iterdir()),
                             sorted(["counts.csv", "samples.csv", answer["script_name"], "count_model_run", "results.csv", "diagnostics.json", "session_info.txt"]))
            with open(folder / "results.csv", newline="") as handle:
                rows = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                        for row in csv.DictReader(handle)]
            return rows, json.loads((folder / "diagnostics.json").read_text())

    def test_the_fixture_with_each_engine(self):
        for engine in count_models.ENGINES:
            with self.subTest(engine=engine):
                answer = self.ask(pairs(engine=engine))
                self.assertEqual((answer["status"], answer["design"]["design"], answer["design"]["engine"]), ("done", "paired", engine))
                self.assertEqual(answer["summary"], {key: answer["diagnostics"][key] for key in (
                    "genes_read", "genes_kept", "genes_with_a_p_value", "genes_without_a_p_value", "genes_called")})
                self.assertEqual((answer["summary"]["genes_read"], answer["summary"]["genes_kept"], len(answer["results"])), (300, 280, 280))
                self.assertEqual(list(answer["results"][0]), ["gene", "log2_fold_change", "statistic", "p_value", "adjusted_p_value", "mean"])
                self.assertIn("R version ", answer["versions"])
                self.assertEqual(answer["caveats"], [])
                rows, diagnostics = self.by_the_script(answer, SAMPLES, list(zip(GENES, COUNTS)), ["sample", "condition", "subject"],
                                                       [[name, condition, subject] for name, condition, subject in zip(SAMPLES, CONDITIONS, SUBJECTS)])
                self.assertEqual(rows, answer["results"])
                self.assertEqual(diagnostics, answer["diagnostics"])

    def test_the_genes_without_a_p_value_are_counted_in_the_answer(self):
        answer = self.ask(pairs(subjects=None, declared_independent=True, engine="deseq2"))
        without = sum(row["p_value"] is None for row in answer["results"])
        self.assertGreater(without, 0)
        self.assertEqual((answer["summary"]["genes_without_a_p_value"], answer["diagnostics"]["genes_without_a_p_value"]), (without, without))
        self.assertEqual(answer["summary"]["genes_with_a_p_value"] + without, answer["summary"]["genes_kept"])
        self.assertEqual(self.ask(pairs(engine="edger_ql"))["summary"]["genes_without_a_p_value"], 0)

    def test_a_declaration_that_every_sample_is_another_subject_and_a_sheet_without_subjects(self):
        answer = self.ask(pairs(subjects=None, declared_independent=True, engine="limma_voom"))
        self.assertEqual((answer["status"], answer["design"]["design"], answer["design"]["subjects"]), ("done", "independent", 12))
        rows, _ = self.by_the_script(answer, SAMPLES, list(zip(GENES, COUNTS)), ["sample", "condition"],
                                     [[name, condition] for name, condition in zip(SAMPLES, CONDITIONS)])
        self.assertEqual(rows, answer["results"])
        paired = self.ask(pairs(engine="limma_voom"))
        self.assertNotEqual([row["p_value"] for row in rows], [row["p_value"] for row in paired["results"]])

    def test_the_two_designs_of_the_rna_seq_sheet_and_the_script_that_takes_35_of_the_91_samples(self):
        whole_sheet = [[row["gsm"], row["tumor_type"], row["patient_id"]] for row in STUDY]
        whole_table = list(zip(STUDY_GENES, STUDY_COUNTS))
        block = self.ask(study(design="random_block"))
        self.assertEqual((block["status"], block["diagnostics"]["samples"], block["diagnostics"]["subjects"], block["diagnostics"]["random_block"]),
                         ("done", 91, 55, "subject"))
        self.assertIsNotNone(block["diagnostics"]["consensus_correlation"])
        rows, _ = self.by_the_script(block, STUDY_SAMPLES, whole_table, ["sample", "condition", "subject"], whole_sheet)
        self.assertEqual(rows, block["results"])

        paired = self.ask(study(design="paired"))
        self.assertEqual((paired["status"], paired["diagnostics"]["samples"], paired["diagnostics"]["subjects"], paired["diagnostics"]["terms"]),
                         ("done", 35, 10, ["subject", "condition"]))
        self.assertEqual(len(paired["diagnostics"]["library_sizes"]), 35)
        rows, diagnostics = self.by_the_script(paired, STUDY_SAMPLES, whole_table, ["sample", "condition", "subject"], whole_sheet)
        self.assertEqual(rows, paired["results"])
        self.assertEqual(diagnostics["samples"], 35)

    def test_the_script_refuses_files_that_do_not_hold_its_samples(self):
        answer = self.ask(pairs(engine="limma_voom"))
        table = [["gene"] + SAMPLES] + [[gene] + row for gene, row in zip(GENES, COUNTS)]
        sheet = [["sample", "condition", "subject"]] + [[name, condition, subject] for name, condition, subject in zip(SAMPLES, CONDITIONS, SUBJECTS)]
        cases = {
            "a sample that the counts lack": ([row[:-1] for row in table], sheet, "samples_differ",
                                              "counts.csv and samples.csv must hold the 12 samples of this analysis. 1 of them are not in counts.csv, and 0 are not in samples.csv."),
            "two samples that the sheet lacks": (table, sheet[:-2], "samples_differ", "0 of them are not in counts.csv, and 2 are not in samples.csv."),
            "a sheet without the subject": (table, [row[:2] for row in sheet], "columns_of_the_samples", "samples.csv must have the columns sample, condition, subject."),
            "a sample twice in the sheet": (table, sheet + [sheet[1]], "name_twice", "A sample occurs twice in samples.csv: P1_control."),
            "no file of counts": (None, sheet, "missing_file", "counts.csv is missing."),
        }
        for what, (counts, samples, code, said) in cases.items():
            with self.subTest(what=what), tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                for name, rows in (("counts.csv", counts), ("samples.csv", samples)):
                    if rows is not None:
                        with open(folder / name, "w", newline="") as handle:
                            csv.writer(handle, lineterminator="\n").writerows(rows)
                (folder / "results.csv").write_text("the results of an earlier run\n")
                (folder / answer["script_name"]).write_text(answer["script"], encoding="utf-8")
                # run from another folder, with the folder of the files named
                done = subprocess.run([shutil.which("Rscript"), "--vanilla", str(folder / answer["script_name"]), str(folder)],
                                      cwd=folder.parent, capture_output=True, text=True, timeout=300)
                self.assertEqual(done.returncode, 2, done.stderr[-400:])
                refusal = json.loads((folder / "refusal.json").read_text())
                self.assertEqual(refusal["refused"], code)
                self.assertIn(said, refusal["sentence"])
                self.assertFalse((folder / "results.csv").exists())
                self.assertFalse((folder / "count_model_run").exists())

    def test_a_table_that_the_runner_refuses_fails_the_job_with_the_runners_sentence(self):
        answer = self.ask(pairs(gene_names=GENES[:20], counts=[[1] * 12 for _ in range(20)]))
        self.assertEqual((answer["status"], answer["job"]["state"], answer["refused_by_the_runner"]), ("failed", "failed", "no_gene_kept"))
        self.assertEqual(answer["sentence"], "No gene has enough reads to be tested: filterByExpr of edgeR kept none of the 20 genes.")
        self.assertEqual([entry["outcome"] for entry in self.checks(answer)], ["passed"] * 5)
        self.assertEqual(answer["guardian"]["design_check"]["outcome"], "passed")      # the runner refused it, and no check of the design
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"]), (None,) * 4)
        self.assertEqual(answer["design"]["design"], "paired")

    def test_a_batch_is_in_the_independent_design_and_the_paired_design_says_that_it_does_not_hold_it(self):
        apart = self.ask(pairs(subjects=[f"S{number}" for number in range(12)], batches=BY_RUN, engine="limma_voom"))
        self.assertEqual((apart["design"]["terms"], apart["diagnostics"]["terms"], apart["caveats"]), (["batch", "condition"], ["batch", "condition"], []))
        by_subject = {"P1": "run1", "P2": "run1", "P3": "run2", "P4": "run2", "P5": "run3", "P6": "run3"}
        paired = self.ask(pairs(batches=[by_subject[subject] for subject in SUBJECTS], engine="limma_voom"))
        self.assertEqual(paired["design"]["terms"], ["subject", "condition"])
        self.assertEqual(paired["caveats"], ["samples.csv names a batch, and the paired design does not hold it: its terms are the subject and the condition."])


class TheRouteAsksGuardiansDesignCheckThroughTheBridge(Asked):
    """The five checks are one function of Guardian, and the route asks it through the bridge."""

    def setUp(self):
        patcher = mock.patch.object(count_models, "r_is_here", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_request_that_can_be_read_is_put_to_the_design_check_once(self):
        with mock.patch("api.v1.genomics_views.ask_about_a_design", wraps=guardian_first.ask_about_a_design) as asked:
            answer = self.ask(pairs())
        self.assertEqual(asked.call_count, 1)
        (read,), named = asked.call_args
        self.assertEqual((named, read), ({}, count_models.read(pairs())))
        self.assertEqual(answer["guardian"], design_check.check_the_design(count_models.read(pairs())).report())
        with mock.patch.object(design_check, "check_the_design", wraps=design_check.check_the_design) as checked:
            self.ask(pairs())
        self.assertEqual(checked.call_count, 1)                # the bridge leads to Guardian's function

    def test_a_request_that_cannot_be_read_is_put_to_no_check(self):
        with mock.patch("api.v1.genomics_views.ask_about_a_design", wraps=guardian_first.ask_about_a_design) as asked:
            self.ask(pairs(contrast=None), 400)
        self.assertEqual(asked.call_count, 0)

    def test_the_answer_is_what_guardian_found_and_the_service_checks_nothing_itself(self):
        found = design_check.DesignChecked(
            passed=False, stopped_by="replicates", sentence="Guardian said so.", checks=[
                {"check": "raw_counts", "outcome": "passed", "sentence": "It holds counts."},
                {"check": "replicates", "outcome": "failed", "sentence": "Guardian said so."},
                *({"check": check, "outcome": "not_reached", "sentence": None} for check in CHECKS[2:])])
        with mock.patch("api.v1.genomics_views.ask_about_a_design", return_value=found):
            answer = self.ask(pairs(), 422)                     # a request that passes every check, were it asked
        self.assertEqual((answer["status"], answer["stopped_by"], answer["sentence"], answer["script"]), ("stopped", "replicates", "Guardian said so.", None))
        self.assertEqual(self.checks(answer), found.checks)
        for name in ("check_raw_counts", "check_replicates", "check_unit_of_analysis", "check_design", "check_estimable", "CHECKS"):
            self.assertFalse(hasattr(count_models, name), name)
            self.assertTrue(hasattr(design_check, name), name)

    def test_the_function_gives_five_outcomes_in_their_order_and_stops_at_the_first_that_fails(self):
        passed = design_check.check_the_design(count_models.read(pairs()))
        self.assertEqual((passed.passed, passed.stopped_by, passed.sentence, passed.more), (True, None, None, {}))
        self.assertEqual([entry["check"] for entry in passed.checks], list(design_check.CHECKS))
        self.assertEqual(design_check.CHECKS, tuple(CHECKS))
        self.assertEqual((passed.design, passed.use, passed.every_sample_is_another_subject), ("paired", list(range(12)), False))
        stopped = design_check.check_the_design(count_models.read(pairs(subjects=None)))
        self.assertEqual((stopped.passed, stopped.stopped_by, stopped.design, stopped.use, stopped.sheet), (False, "unit_of_analysis", None, None, None))
        self.assertEqual([entry["outcome"] for entry in stopped.checks], ["passed", "passed", "failed", "not_reached", "not_reached"])
        self.assertEqual(set(entry["outcome"] for entry in passed.checks + stopped.checks), set(design_check.OUTCOMES))
        self.assertEqual(stopped.report()["design_check"], {"status": "design checked by Guardian", "outcome": "stopped",
                                                             "stopped_by": "unit_of_analysis", "checks": stopped.checks})
        self.assertIsNot(stopped.report()["design_check"]["checks"][0], stopped.checks[0])     # a report is a copy

    def test_the_registry_is_as_it_was(self):
        """A count model is no procedure of the registry: the design check stands beside it."""
        assumptions = sum(len(spec.assumptions) for spec in procedures.REGISTRY.values())
        self.assertEqual((len(procedures.REGISTRY), assumptions), (18, 59))
        self.assertFalse(scope.is_procedure("count_model"))
        self.assertEqual(design_check.NOT_ASSESSED, scope.NOT_ASSESSED)
