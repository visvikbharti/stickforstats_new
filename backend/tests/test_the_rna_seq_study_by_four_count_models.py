"""
The RNA-seq study of the paper (GSE271517) by the four analyses of its plan.

paper/replication/case_study_4/ANALYSIS_PLAN_2026-12-14.md fixes four analyses before any of them
was run. paper/replication/case_study_4_genomics.py carries them out and stores, for each, the
results of every gene, the diagnostics, the versions and the script that was run. These tests
hold the numbers that are reported (outputs/count_models/summary.json) to those stored results:
each is counted here a second time, from the files, by code that shares nothing with the script.
"""

import collections
import contextlib
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from unittest import mock

from scipy import stats

from core.services.genomics import count_models

REPLICATION = Path(__file__).resolve().parents[2] / "paper" / "replication"
STUDY = REPLICATION / "case_study_4"
OUTPUTS = STUDY / "outputs" / "count_models"                      # the run of the article
FIRST_RUN = STUDY / "outputs" / "count_models_first_run"          # the first run, kept as it was
FOLDERS = {"A": "A_edger_paired", "B": "B_limma_voom_random_block", "C": "C_edger_independent", "D": "D_deseq2_paired"}
# The plan: the engine, the design, and the samples and patients that the design uses.
PLAN = {"A": ("edger_ql", "paired", 35, 10), "B": ("limma_voom", "random_block", 91, 55), "C": ("edger_ql", "independent", 45, 45),
        "D": ("deseq2", "paired", 35, 10)}

with open(STUDY / "data" / "GSE271517_sample_assignment.csv", newline="", encoding="utf-8") as handle:
    SHEET = list(csv.DictReader(handle))
SUMMARY = json.loads((OUTPUTS / "summary.json").read_text(encoding="utf-8"))


def the_script():
    spec = importlib.util.spec_from_file_location("case_study_4_genomics", REPLICATION / "case_study_4_genomics.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows_of(letter):
    with gzip.open(OUTPUTS / FOLDERS[letter] / "results.csv.gz", "rt", newline="") as handle:
        return list(csv.DictReader(handle))


RESULTS = {letter: rows_of(letter) for letter in FOLDERS}


def samples_in(letter):
    """The samples that the stored script of an analysis names."""
    script = (OUTPUTS / FOLDERS[letter] / "count_model_analysis.R").read_text(encoding="utf-8")
    line = re.search(r"^SAMPLES <- c\((.*)\)$", script, re.M).group(1)
    return re.findall(r'"([^"]+)"', line)


class TheReportedNumbersAreThoseOfTheStoredResults(unittest.TestCase):

    def summary_of(self, script):
        try:
            return script.summary()
        except (SystemExit, Exception) as stopped:
            self.fail(f"the script could not compute its summary: {stopped!r}")

    def test_the_script_computes_the_summary_that_is_stored(self):
        script = the_script()
        self.assertEqual(script.as_text(self.summary_of(script)), (OUTPUTS / "summary.json").read_text(encoding="utf-8"))

    def test_the_script_stops_where_the_diagnostics_do_not_count_what_the_results_hold(self):
        script = the_script()
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "count_models"
            shutil.copytree(OUTPUTS, copy)
            script.OUTPUTS = copy
            self.assertEqual(script.as_text(self.summary_of(script)), (OUTPUTS / "summary.json").read_text(encoding="utf-8"))
            file = copy / FOLDERS["B"] / "diagnostics.json"
            diagnostics = json.loads(file.read_text(encoding="utf-8"))
            diagnostics["genes_called"] += 1
            file.write_text(json.dumps(diagnostics), encoding="utf-8")
            with self.assertRaises(SystemExit) as stopped:
                script.summary()
            self.assertIn("Analysis B: the diagnostics count", str(stopped.exception))

    def test_an_old_call_whose_direction_has_turned_does_not_keep_its_call(self):
        # On these data every old call that is called again has the direction it had. So the rule is shown on a copy of the old
        # output in which one such gene has the other sign.
        script = the_script()
        name = "the test chosen for each gene"
        stored = SUMMARY["calls_of_the_old_per_gene_tests"][name]
        self.assertEqual(stored["B"]["keep_their_call"], stored["B"]["called"])
        new = {line["gene"]: line for line in RESULTS["B"]}
        with open(STUDY / "outputs" / "D_guardian_vs_naive.csv", newline="", encoding="utf-8") as handle:
            old = list(csv.DictReader(handle))
        turned = next(line for line in old if float(line["adjusted_p_value"]) < 0.05 and line["ensembl_gene_id"] in new
                      and float(new[line["ensembl_gene_id"]]["adjusted_p_value"]) < 0.05)
        turned["log2_fold_change"] = repr(-float(turned["log2_fold_change"]))
        with tempfile.TemporaryDirectory() as folder:
            script.OLD = Path(folder) / "old.csv"
            with open(script.OLD, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(old[0]))
                writer.writeheader()
                writer.writerows(old)
            counted = self.summary_of(script)["calls_of_the_old_per_gene_tests"][name]
        self.assertEqual(counted["B"], {"tested": stored["B"]["tested"], "called": stored["B"]["called"],
                                        "keep_their_call": stored["B"]["keep_their_call"] - 1})
        self.assertEqual(counted["calls"], stored["calls"])

    def test_when_a_gene_is_called_and_when_an_old_call_keeps_its_call(self):
        script = the_script()
        # (the log2 fold change, the adjusted p-value, whether the gene has a p-value)
        self.assertTrue(script.called((1.0, 0.0499, True)))
        self.assertFalse(script.called((1.0, 0.05, True)))
        self.assertFalse(script.called((1.0, None, False)))
        self.assertEqual([script.same_direction(new, old) for new, old in ((0.5, 0.2), (-0.5, -0.2), (-0.5, 0.2), (0.5, -0.2), (0.0, 0.2), (0.5, 0.0))],
                         [True, True, False, False, False, False])

    def test_the_four_analyses_are_those_of_the_plan(self):
        self.assertEqual(list(SUMMARY["analyses"]), list(PLAN))
        for letter, planned in PLAN.items():
            with self.subTest(letter=letter):
                row = SUMMARY["analyses"][letter]
                self.assertEqual((row["engine"], row["design"], row["samples"], row["patients"]), planned)
                diagnostics = json.loads((OUTPUTS / FOLDERS[letter] / "diagnostics.json").read_text(encoding="utf-8"))
                self.assertEqual((diagnostics["engine"], diagnostics["design"], diagnostics["samples"], diagnostics["subjects"]), planned)
                self.assertEqual((diagnostics["contrast"], diagnostics["alpha"]), ({"level": "Metastasis", "against": "Primary_tumor"}, 0.05))
        self.assertEqual((SUMMARY["contrast"], SUMMARY["alpha"]), ({"level": "Metastasis", "against": "Primary_tumor"}, 0.05))

    def test_the_samples_of_each_analysis(self):
        tissues, by_title = {}, {}
        for row in SHEET:
            tissues.setdefault(row["patient_id"], set()).add(row["tumor_type"])
            by_title[row["sample_title"]] = row
        both = [row["sample_title"] for row in SHEET if len(tissues[row["patient_id"]]) == 2]
        self.assertEqual(samples_in("A"), both)
        self.assertEqual(samples_in("D"), both)
        self.assertEqual(samples_in("B"), [row["sample_title"] for row in SHEET])
        # C: of every patient with one tissue, the sample with the smallest accession
        used = samples_in("C")
        self.assertEqual(len(used), 45)
        patients = [by_title[title]["patient_id"] for title in used]
        self.assertEqual(sorted(patients), sorted(patient for patient, of in tissues.items() if len(of) == 1))
        for title in used:
            mine = [row["gsm"] for row in SHEET if row["patient_id"] == by_title[title]["patient_id"]]
            self.assertEqual(by_title[title]["gsm"], min(mine, key=lambda accession: int(accession[3:])))
        self.assertEqual((len(both), len(set(by_title[title]["patient_id"] for title in both))), (35, 10))
        data = SUMMARY["data"]
        self.assertEqual((data["samples"], data["patients"], data["patients_with_both_tissues"], data["patients_with_a_primary_only"],
                          data["patients_with_a_metastasis_only"]), (91, 55, 10, 39, 6))

    def test_the_genes_kept_and_called_are_counted_from_the_results(self):
        for letter, rows in RESULTS.items():
            with self.subTest(letter=letter):
                row = SUMMARY["analyses"][letter]
                self.assertEqual(row["genes_kept"], len(rows))
                self.assertEqual(len({line["gene"] for line in rows}), len(rows))
                self.assertEqual(row["genes_without_a_p_value"], sum(line["p_value"] == "" for line in rows))
                self.assertEqual(row["genes_with_a_p_value"], len(rows) - row["genes_without_a_p_value"])
                self.assertEqual(row["genes_called"], sum(line["adjusted_p_value"] != "" and float(line["adjusted_p_value"]) < 0.05 for line in rows))
                self.assertEqual(row["genes_read"], 63677)
                self.assertGreater(row["genes_kept"], 0)
        # only DESeq2 leaves a gene without a p-value
        self.assertEqual([SUMMARY["analyses"][letter]["genes_without_a_p_value"] for letter in "ABC"], [0, 0, 0])

    def test_the_adjusted_p_values_are_benjamini_hochberg_over_the_genes_kept(self):
        for letter, rows in RESULTS.items():
            with self.subTest(letter=letter):
                tested = [line for line in rows if line["p_value"] != ""]
                adjusted = stats.false_discovery_control([float(line["p_value"]) for line in tested], method="bh")
                for line, value in zip(tested, adjusted):
                    self.assertAlmostEqual(float(line["adjusted_p_value"]), value, delta=1e-9 * max(value, 1e-300) + 1e-15)

    def test_the_agreement_of_the_log2_fold_changes(self):
        change = {letter: {line["gene"]: float(line["log2_fold_change"]) for line in rows} for letter, rows in RESULTS.items()}
        self.assertEqual(list(SUMMARY["agreement_of_the_log2_fold_changes"]), ["A and B", "A and C", "A and D", "B and C", "B and D", "C and D"])
        for pair, row in SUMMARY["agreement_of_the_log2_fold_changes"].items():
            with self.subTest(pair=pair):
                first, second = pair.split(" and ")
                both = [gene for gene in change[first] if gene in change[second]]
                self.assertEqual(row["genes_kept_in_both"], len(both))
                rho, _p = stats.pearsonr(stats.rankdata([change[first][gene] for gene in both]), stats.rankdata([change[second][gene] for gene in both]))
                self.assertAlmostEqual(row["spearman_rho"], rho, places=5)

    def test_the_genes_that_both_analyses_of_a_pair_call(self):
        calls = {letter: {line["gene"]: float(line["log2_fold_change"]) for line in rows
                          if line["adjusted_p_value"] != "" and float(line["adjusted_p_value"]) < 0.05} for letter, rows in RESULTS.items()}
        reported = SUMMARY["genes_called_by_both_analyses_of_a_pair"]
        self.assertEqual(list(reported), ["A and B", "A and C", "A and D", "B and C", "B and D", "C and D"])
        for pair, row in reported.items():
            with self.subTest(pair=pair):
                first, second = pair.split(" and ")
                both = set(calls[first]) & set(calls[second])
                # what each of the two calls among the genes that both kept, and what both would call if the two lists were unrelated
                kept = {line["gene"] for line in RESULTS[first]} & {line["gene"] for line in RESULTS[second]}
                by_first, by_second = len(set(calls[first]) & kept), len(set(calls[second]) & kept)
                self.assertEqual(row, {"called_in_both": len(both),
                                       "in_the_same_direction": sum(calls[first][gene] * calls[second][gene] > 0 for gene in both),
                                       "called_by_the_first": by_first, "called_by_the_second": by_second,
                                       "expected_in_both_if_unrelated": round(by_first * by_second / len(kept), 1)})
                self.assertEqual(len(kept), SUMMARY["agreement_of_the_log2_fold_changes"][pair]["genes_kept_in_both"])
                self.assertLessEqual(len(both), min(by_first, by_second))
                self.assertLessEqual(by_first, len(calls[first]))
        # the pairs differ, so a number that stood for the wrong pair would be seen
        self.assertEqual(len({row["called_in_both"] for row in reported.values()}), 6)
        self.assertTrue(any(row["in_the_same_direction"] < row["called_in_both"] for row in reported.values()))

    def test_the_most_samples_that_one_patient_gives_to_an_analysis(self):
        patient_of = {row["sample_title"]: row["patient_id"] for row in SHEET}
        for letter in FOLDERS:
            with self.subTest(letter=letter):
                counted = collections.Counter(patient_of[title] for title in samples_in(letter))
                self.assertEqual(SUMMARY["analyses"][letter]["most_samples_of_one_patient"], max(counted.values()))
                self.assertEqual((sum(counted.values()), len(counted)), (SUMMARY["analyses"][letter]["samples"], SUMMARY["analyses"][letter]["patients"]))
        self.assertEqual([SUMMARY["analyses"][letter]["most_samples_of_one_patient"] for letter in "ABCD"], [9, 9, 1, 9])

    def test_the_script_stops_where_a_stored_script_does_not_name_the_samples_that_the_diagnostics_count(self):
        script = the_script()
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "count_models"
            shutil.copytree(OUTPUTS, copy)
            script.OUTPUTS = copy
            file = copy / FOLDERS["A"] / "count_model_analysis.R"
            text = file.read_text(encoding="utf-8")
            first = samples_in("A")[0]
            file.write_text(text.replace(f'SAMPLES <- c("{first}", ', "SAMPLES <- c("), encoding="utf-8")
            with self.assertRaises(SystemExit) as stopped:
                script.summary()
            self.assertIn("Analysis A: the stored script does not name the samples that the diagnostics count.", str(stopped.exception))

    def test_the_summary_is_written_again_from_the_stored_results_and_no_analysis_is_run(self):
        script = the_script()
        stored = (OUTPUTS / "summary.json").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "count_models"
            shutil.copytree(OUTPUTS, copy)
            script.OUTPUTS, script.REPLICATION = copy, Path(folder)          # (the script names its files from the folder above them)
            (copy / "summary.json").write_text("{}\n", encoding="utf-8")
            with mock.patch.object(script, "run_the_four", side_effect=AssertionError("an analysis was run")), contextlib.redirect_stdout(io.StringIO()) as said:
                with mock.patch.object(sys, "argv", ["case_study_4_genomics.py"]):
                    self.assertEqual(script.main(), 1)                  # the summary of the copy is not the one that is computed
                self.assertIn("FAILED: these numbers are not those of", said.getvalue())
                with mock.patch.object(sys, "argv", ["case_study_4_genomics.py", "--write-summary"]):
                    self.assertEqual(script.main(), 0)
                self.assertEqual((copy / "summary.json").read_text(encoding="utf-8"), stored)
                with mock.patch.object(sys, "argv", ["case_study_4_genomics.py"]):
                    self.assertEqual(script.main(), 0)
                printed = said.getvalue()
            for pair, row in SUMMARY["genes_called_by_both_analyses_of_a_pair"].items():
                self.assertIn(f"   {pair}: {row['called_in_both']} ({row['in_the_same_direction']} of them in the same direction)\n", printed)
            self.assertIn("The most samples that one patient gives: A 9 of 35, B 9 of 91, C 1 of 45, D 9 of 35\n", printed)
            with mock.patch.object(sys, "argv", ["case_study_4_genomics.py", "--run", "--write-summary"]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as refused:
                    script.main()
            self.assertEqual(refused.exception.code, 2)

    def test_the_calls_of_the_old_per_gene_tests(self):
        with open(STUDY / "outputs" / "D_guardian_vs_naive.csv", newline="", encoding="utf-8") as handle:
            old = list(csv.DictReader(handle))
        columns = {"the test chosen for each gene": "adjusted_p_value", "the t-test on every gene": "naive_adjusted_p"}
        self.assertEqual(list(SUMMARY["calls_of_the_old_per_gene_tests"]), list(columns))
        for name, column in columns.items():
            calls = [line for line in old if float(line[column]) < 0.05]
            reported = SUMMARY["calls_of_the_old_per_gene_tests"][name]
            self.assertEqual(reported["calls"], len(calls))
            for letter in ("A", "B"):
                with self.subTest(name=name, letter=letter):
                    new = {line["gene"]: line for line in RESULTS[letter]}
                    tested = [line for line in calls if line["ensembl_gene_id"] in new]
                    again = [line for line in tested if float(new[line["ensembl_gene_id"]]["adjusted_p_value"]) < 0.05]
                    same = [line for line in again
                            if float(new[line["ensembl_gene_id"]]["log2_fold_change"]) * float(line["log2_fold_change"]) > 0]
                    self.assertEqual(reported[letter], {"tested": len(tested), "called": len(again), "keep_their_call": len(same)})
                    self.assertLessEqual(len(same), len(again))


class TheScriptAsksForTheAnalysesOfThePlan(unittest.TestCase):
    """What the replication script would ask of the service if it ran the analyses again."""

    def test_the_engine_and_the_design_that_each_request_names(self):
        script = the_script()
        # C names no design: its patients are all different, and the design follows from that
        self.assertEqual({letter: (analysis["engine"], analysis["design"], analysis["folder"]) for letter, analysis in script.ANALYSES.items()},
                         {"A": ("edger_ql", "paired", FOLDERS["A"]), "B": ("limma_voom", "random_block", FOLDERS["B"]),
                          "C": ("edger_ql", None, FOLDERS["C"]), "D": ("deseq2", "paired", FOLDERS["D"])})
        self.assertEqual((script.LEVEL, script.AGAINST, script.ALPHA), ("Metastasis", "Primary_tumor", 0.05))

    def test_the_samples_that_each_request_holds(self):
        script = the_script()
        everyone = [row["sample_title"] for row in SHEET]
        for letter in "ABD":
            # the request holds every sample, and the service takes those of the design
            self.assertEqual(script.samples_of(letter, script.the_sheet()), everyone)
        self.assertEqual(script.samples_of("C", script.the_sheet()), samples_in("C"))
        self.assertEqual(len(script.samples_of("C", script.the_sheet())), 45)
        # the first by accession, in whatever order the sheet holds the samples of a patient
        backwards = list(reversed(script.the_sheet()))
        self.assertEqual(sorted(script.samples_of("C", backwards)), sorted(samples_in("C")))
        more_than_one = {row["patient_id"] for row in SHEET if sum(other["patient_id"] == row["patient_id"] for other in SHEET) > 1}
        self.assertTrue(any(SHEET[[row["sample_title"] for row in SHEET].index(title)]["patient_id"] in more_than_one for title in samples_in("C")))


def as_the_runner_read_a_table_at_the_first_run(script):
    """A script that the service writes today, as it was written when the four analyses were first run.

    Since then the runner reads a table with tabs or with commas; at the first run it read commas. Nothing else of it
    has changed, and the stored scripts of the first run are held to the script of today but for these three places."""
    for today, then in (
        ('# A table is read with tabs or with commas between its cells. As the site reads an upload: a tab in\n'
         '# the line of names says that the cells of the table are parted by tabs, and a table without one\n'
         '# is read with commas. So a count table that was uploaded with tabs is read by the exported\n'
         '# script as it was read by the site.\n'
         'the_separator_of <- function(path) {\n'
         '  first <- readLines(path, n = 1, warn = FALSE)\n'
         '  if (length(first) == 1 && grepl("\\t", first, fixed = TRUE)) "\\t" else ","\n'
         '}\n\n', ''),
        ('  separator <- the_separator_of(path)\n  cells <- count.fields(path, sep = separator, quote', '  cells <- count.fields(path, sep = ",", quote'),
        ('read.csv(path, header = TRUE, sep = separator, check.names = FALSE,', 'read.csv(path, header = TRUE, check.names = FALSE,'),
    ):
        if script.count(today) != 1:
            raise AssertionError(f"the script of today does not hold once: {today[:60]!r}")
        script = script.replace(today, then)
    return script


class TheScriptsAreWrittenAgainWithoutTheSite(unittest.TestCase):
    """The replication script runs without the site's settings. Guardian's design check and the service, asked again
    for each analysis of the plan (no model is run), write the script that is stored with its results."""

    CODE = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("case_study_4_genomics", sys.argv[1])
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)
service, guardian = study.the_service()
genes, titles, table = study.the_counts()
sheet = study.the_sheet()
found = {}
for letter in study.ANALYSES:
    answer = study.the_answer(letter, service, guardian, genes, titles, table, sheet)
    found[letter] = {key: answer[key] for key in ("status", "guardian", "design", "script", "script_name")}
json.dump(found, sys.stdout)
"""

    def test_the_design_check_and_the_service_write_the_four_stored_scripts(self):
        without_the_site = {key: value for key, value in os.environ.items() if key != "DJANGO_SETTINGS_MODULE"}
        done = subprocess.run([sys.executable, "-c", self.CODE, str(REPLICATION / "case_study_4_genomics.py")], capture_output=True, text=True,
                              env=without_the_site)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        found = json.loads(done.stdout)
        self.assertEqual(sorted(found), sorted(PLAN))
        for letter, (engine, design, samples, patients) in PLAN.items():
            with self.subTest(analysis=letter):
                answer = found[letter]
                self.assertEqual(answer["script"], (OUTPUTS / FOLDERS[letter] / "count_model_analysis.R").read_text(encoding="utf-8"))
                # the scripts of the first run are the same, but that the runner then read a table with commas alone
                self.assertEqual(as_the_runner_read_a_table_at_the_first_run(answer["script"]),
                                 (FIRST_RUN / FOLDERS[letter] / "count_model_analysis.R").read_text(encoding="utf-8"))
                self.assertEqual(answer["script_name"], "count_model_analysis.R")
                said = answer["guardian"]
                self.assertEqual(list(said), ["design_check", "count_model"])
                self.assertEqual((said["design_check"]["status"], said["design_check"]["outcome"], said["count_model"]["status"]),
                                 ("design checked by Guardian", "passed", "not assessed by Guardian"))
                self.assertEqual([check["outcome"] for check in said["design_check"]["checks"]], ["passed"] * 5)
                self.assertEqual((answer["design"]["engine"], answer["design"]["design"], answer["design"]["samples"], answer["design"]["subjects"]),
                                 (engine, design, samples, patients))


class TheStoredScriptsAreTheServicesOwn(unittest.TestCase):

    def test_each_holds_the_runner_as_it_is_and_the_design_of_the_plan(self):
        runner = count_models.RUNNER.read_text(encoding="utf-8")
        call = "main(commandArgs(trailingOnly = TRUE))\n"
        for letter, (engine, design, samples, _patients) in PLAN.items():
            with self.subTest(letter=letter):
                script = (OUTPUTS / FOLDERS[letter] / "count_model_analysis.R").read_text(encoding="utf-8")
                # (if the runner has changed, the four analyses are to be run again: case_study_4_genomics.py --run)
                self.assertIn(runner[:-len(call)], script)
                first = (FIRST_RUN / FOLDERS[letter] / "count_model_analysis.R").read_text(encoding="utf-8")
                self.assertIn(as_the_runner_read_a_table_at_the_first_run(runner)[:-len(call)], first)
                self.assertNotIn(runner[:-len(call)], first)
                self.assertIn(f'DESIGN <- \'{{"engine": "{engine}", "design": "{design}", "contrast": {{"level": "Metastasis", '
                              f'"against": "Primary_tumor"}}, "alpha": 0.05}}\'\n', script)
                self.assertEqual(len(samples_in(letter)), samples)
                self.assertIn('COLUMNS <- c("sample", "condition", "subject")\nEVERY_SAMPLE_IS_ANOTHER_SUBJECT <- FALSE\n', script)

    def test_the_versions_are_stored_with_each_analysis(self):
        for letter, folder in FOLDERS.items():
            with self.subTest(letter=letter):
                lines = (OUTPUTS / folder / "session_info.txt").read_text(encoding="utf-8").splitlines()
                self.assertEqual(SUMMARY["analyses"][letter]["versions"], lines[:lines.index("")])
                self.assertTrue(lines[1].startswith("R version "), lines[1])
                self.assertTrue(any(line.startswith("edgeR ") for line in lines[:8]), lines[:8])


class ThePlan(unittest.TestCase):

    def test_it_names_its_hour_and_its_four_analyses(self):
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        self.assertIn("fixed on 14 December 2026 at 15:10 IST, before any of its four analyses was run", plan)
        for row in ("| A | the 35 samples of the 10 patients with both tissues | edgeR, paired (patient and tissue) |",
                    "| B | all 91 samples | limma-voom, patient as a random block |",
                    "| C | one sample from each of the 45 patients with a single tissue (the first by accession) | edgeR, independent |",
                    "| D | as A | DESeq2, paired |"):
            self.assertIn(row, plan)
        self.assertIn("The false discovery rate is 5%\n(Benjamini-Hochberg).", plan)

    def test_the_plan_stands_as_it_was_committed_and_a_dated_note_under_it_says_what_was_not_named(self):
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        heading = "\n## A note added after the results were seen (14 December 2026, 23:56 IST)\n"
        self.assertEqual(plan.count(heading), 1)
        before, note = plan.split(heading)
        # the plan as it was committed before the first analysis was run: its checksum, taken from that commit
        self.assertEqual(hashlib.sha256(before.encode("utf-8")).hexdigest(), "02ea39f3e8a371e2bbdf92e71e1db55e0eb79ad86df2e983e3130bb7d79e4104")
        for says in ("Nothing in it is\nchanged", "They were chosen after the results of the\nfour analyses had been seen",
                     "**The genes that both analyses of a pair call**", "**The most samples that one patient gives**", "No analysis was run for them."):
            self.assertIn(says, note)
        for key in ("genes_called_by_both_analyses_of_a_pair", "most_samples_of_one_patient"):
            self.assertIn(f"`{key}`", note)
        self.assertIn("genes_called_by_both_analyses_of_a_pair", SUMMARY)
        self.assertNotIn("called by both", before)

    def test_a_second_note_says_before_the_new_run_why_the_analyses_are_run_again_and_in_which_versions(self):
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        headings = re.findall(r"(?m)^## A note added before the analyses were run again \(15 December 2026, (\d\d:\d\d) IST\)$", plan)
        self.assertEqual(len(headings), 1)
        self.assertLess(plan.index("## A note added after the results were seen"), plan.index("## A note added before the analyses were run again"))
        note = plan[plan.index("## A note added before the analyses were run again"):]
        # the versions of the first run are those that its stored results name
        self.assertIn("used R 4.4.1, edgeR 4.2.2,\nlimma 3.60.6 and DESeq2 1.44.0.", note)
        # the versions of the run of the article, named exactly, on a line of their own
        self.assertEqual(re.findall(r"(?m)^    R (\S+), edgeR (\S+), limma (\S+), DESeq2 (\S+)$", note), [("4.4.1", "4.4.0", "3.62.0", "1.46.0")])
        for says in ("The conda channels (conda-forge and bioconda) hold no build of these versions of the three\npackages.",
                     "unchanged in every other respect: the same samples,\nthe same designs, the same filter and the same false discovery rate.",
                     "The numbers of the article are those of that run, whatever they show.",
                     "The results of the first\nrun stay in the repository, and they are reported beside the new ones in Additional file 1.",
                     "This was decided on 15 December 2026 at 13:27 IST, before the new environment was made and\nbefore any analysis was run in it."):
            self.assertIn(says, note)
        # the hour of the note is after the hour of the decision
        self.assertGreater(headings[0], "13:27")
