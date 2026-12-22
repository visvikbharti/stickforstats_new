"""
The four analyses of the RNA-seq study (GSE271517) were run twice, and both runs are kept.

The note of 15 December 2026 under the plan says why. The first run used the packages of the
machine on which it was made, and the conda channels hold no build of those versions. So the
analyses were run again, unchanged in every other respect, in the environment of
``paper/replication/case_study_4/environment.yml``, in the image of the site.

- The first run is kept as it was: every file of ``outputs/count_models_first_run/`` has the
  checksum that it had before it was moved there.
- The run of the article (``outputs/count_models/``) has the versions of the environment file, and
  it was run on linux-64, as the image is.
- The two runs are the same four analyses: the same samples, the same design, the same filter and
  the same false discovery rate. Their scripts differ in the runner's reading of a table alone.
- Additional file 1 gives both runs in one small table, written by
  ``paper/replication/table_of_the_two_runs.py`` from the two summaries, and the manuscript points
  to it with the reason.
"""

import copy
import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path

from tests.test_the_rna_seq_study_by_four_count_models import as_the_runner_read_a_table_at_the_first_run

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
REPLICATION = ROOT / "paper" / "replication"
STUDY = REPLICATION / "case_study_4"
FIRST = STUDY / "outputs" / "count_models_first_run"
ARTICLE = STUDY / "outputs" / "count_models"
FOLDERS = ("A_edger_paired", "B_limma_voom_random_block", "C_edger_independent", "D_deseq2_paired")
NAMES = {"r-base": "R", "bioconductor-edger": "edgeR", "bioconductor-limma": "limma", "bioconductor-deseq2": "DESeq2"}
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)

# The files of the first run, each with the checksum that it had in outputs/count_models/ before it was moved.
THE_FIRST_RUN = {
    "summary.json": "471860211fbe50b401fac77cbd20b840a58e02d8272d9fabc561759bd3305dff",
    "A_edger_paired/count_model_analysis.R": "d62831d542cca0659a34216848d5dee8043f0948c2361830fc82052c54452922",
    "A_edger_paired/diagnostics.json": "18ee3111d508a09d675bfac58f85a70ff7cc2090225fc24bda392a4da2ba1e9e",
    "A_edger_paired/results.csv.gz": "a92a36d674baafdf677bcf87e938f3eaa586aad71af012014e01cc373ea08040",
    "A_edger_paired/session_info.txt": "19ade059251f182a5bd70516dbd2237f832724c07a2334f6926a1aa560fc152c",
    "B_limma_voom_random_block/count_model_analysis.R": "c1e6851536ff4d7785ff338dacc28164872b1323ac8d08326cb2b44fa96881f0",
    "B_limma_voom_random_block/diagnostics.json": "cdfc401a623407e7c87350091c789947d393b2c282cb209f694bc366e9a8dce0",
    "B_limma_voom_random_block/results.csv.gz": "8e54857add6c4361796db50082e4108e4c4e14a6d7c6c204612123f806433c94",
    "B_limma_voom_random_block/session_info.txt": "52f7608dc6d899137f8c558fd446fd0b73d8d2b4553978c251a58c75895f4985",
    "C_edger_independent/count_model_analysis.R": "6ba6d4474f5049a917212e3fa6a80ab6e2f4c9c5ba86a6853dfe7dda556b5693",
    "C_edger_independent/diagnostics.json": "9ba9e3ebea96ee5781e2e757595431ee11d47e226761caf5464895efd9c27a3a",
    "C_edger_independent/results.csv.gz": "416d18a9662f4b11271e35af72408b92fb575700df7b2680387ec18a7b271251",
    "C_edger_independent/session_info.txt": "19ade059251f182a5bd70516dbd2237f832724c07a2334f6926a1aa560fc152c",
    "D_deseq2_paired/count_model_analysis.R": "e3243de2d513fadd652b583a7d57e6a633054c61bfc4e616951667d83abc5b59",
    "D_deseq2_paired/diagnostics.json": "744617328194872e673060d5b90f1d345cb8684e3829671c33f7fe9b67be1014",
    "D_deseq2_paired/results.csv.gz": "8b830827177e2d3374732aaadda0505f7a8fd5d60661182da6b7c4a80b016d00",
    "D_deseq2_paired/session_info.txt": "4c531d9a58c33df6f87c2816ef159695fbef00369d4cc54c03c2054110226e27",
}


def script(name):
    spec = importlib.util.spec_from_file_location(name, REPLICATION / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def the_pins():
    lines = [line.strip() for line in (STUDY / "environment.yml").read_text(encoding="utf-8").splitlines() if not line.strip().startswith("#")]
    found = dict(re.fullmatch(r"- ([a-z0-9-]+)=([\d.]+)", line).groups() for line in lines if re.fullmatch(r"- ([a-z0-9-]+)=([\d.]+)", line))
    return {NAMES[package]: version for package, version in found.items()}


def versions_said_by(folder, analysis):
    """R and the packages that the stored session information of an analysis names: {name: version}."""
    lines = (folder / analysis / "session_info.txt").read_text(encoding="utf-8").splitlines()
    said = lines[1:lines.index("")]
    return {"R": said[0].split(" (")[0].split()[-1], **dict(line.split() for line in said[1:])}


def this_analysis(folder, analysis):
    """The part of a stored script that is the analysis itself: everything under the runner."""
    text = (folder / analysis / "count_model_analysis.R").read_text(encoding="utf-8")
    return text[text.index("# This analysis.\n"):]


class TheFirstRunIsKeptAsItWas(unittest.TestCase):

    def test_every_file_of_it_has_the_checksum_that_it_had_before_it_was_moved(self):
        found = sorted(str(path.relative_to(FIRST)) for path in FIRST.rglob("*") if path.is_file())
        self.assertEqual(found, sorted(THE_FIRST_RUN))
        for name, checksum in THE_FIRST_RUN.items():
            self.assertEqual(hashlib.sha256((FIRST / name).read_bytes()).hexdigest(), checksum, name)

    def test_it_names_the_versions_that_the_note_under_the_plan_gives_for_it(self):
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        said = re.findall(r"used R ([\d.]+), edgeR ([\d.]+),\s+limma ([\d.]+) and DESeq2 ([\d.]+)\.", plan)
        self.assertEqual(len(said), 1)
        of_the_note = dict(zip(("R", "edgeR", "limma", "DESeq2"), said[0]))
        seen = {}
        for analysis in FOLDERS:
            for name, version in versions_said_by(FIRST, analysis).items():
                self.assertEqual(version, of_the_note[name], (analysis, name))
                seen[name] = version
        self.assertEqual(seen, of_the_note)


class TheRunOfTheArticle(unittest.TestCase):

    def test_it_names_the_versions_of_the_environment_file_and_they_are_not_those_of_the_first_run(self):
        pins, seen = the_pins(), {}
        for analysis in FOLDERS:
            for name, version in versions_said_by(ARTICLE, analysis).items():
                self.assertEqual(version, pins[name], (analysis, name))
                seen[name] = version
            self.assertNotEqual(versions_said_by(ARTICLE, analysis), versions_said_by(FIRST, analysis), analysis)
        self.assertEqual(seen, pins)
        # the summary of the article carries the same versions
        summary = json.loads((ARTICLE / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(script("table_of_the_two_runs").versions_of(summary), pins)

    def test_it_was_run_on_linux_64_as_the_image_is(self):
        for analysis in FOLDERS:
            text = (ARTICLE / analysis / "session_info.txt").read_text(encoding="utf-8")
            self.assertIn("Platform: x86_64-conda-linux-gnu", text, analysis)
            self.assertIn("/opt/count-models/lib/", text, analysis)                 # the environment of the image, at its path

    def test_it_holds_the_same_files_as_the_first_run(self):
        self.assertEqual(sorted(str(path.relative_to(ARTICLE)) for path in ARTICLE.rglob("*") if path.is_file()), sorted(THE_FIRST_RUN))

    def test_the_two_runs_are_the_same_four_analyses(self):
        first, article = (json.loads((folder / "summary.json").read_text(encoding="utf-8")) for folder in (FIRST, ARTICLE))
        self.assertEqual((first["data"], first["contrast"], first["alpha"]), (article["data"], article["contrast"], article["alpha"]))
        for letter, analysis in zip("ABCD", FOLDERS):
            # the same samples, the same design and the same false discovery rate: the part of the script that is the analysis itself
            self.assertEqual(this_analysis(FIRST, analysis), this_analysis(ARTICLE, analysis), analysis)
            for key in ("engine", "design", "samples", "patients", "samples_of_each_tissue", "genes_read", "most_samples_of_one_patient"):
                self.assertEqual(first["analyses"][letter][key], article["analyses"][letter][key], (letter, key))
        # the filter is the runner's, and the runner changed between the runs in its reading of a table alone:
        # the script of the article, with that reading put back as it was, is the script of the first run
        for analysis in FOLDERS:
            then = (FIRST / analysis / "count_model_analysis.R").read_text(encoding="utf-8")
            now = (ARTICLE / analysis / "count_model_analysis.R").read_text(encoding="utf-8")
            self.assertNotEqual(then, now, analysis)
            self.assertEqual(as_the_runner_read_a_table_at_the_first_run(now), then, analysis)
            self.assertEqual(then.count("filterByExpr"), now.count("filterByExpr"))
            self.assertGreater(now.count("filterByExpr"), 0)


class TheTableOfTheTwoRuns(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.script = script("table_of_the_two_runs")
        cls.first, cls.article = cls.script.the_summaries()
        cls.rendered = cls.script.render()
        cls.supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        cls.manuscript = MARK.sub("", (PAPER / "manuscript.md").read_text(encoding="utf-8"))

    def test_additional_file_1_holds_the_table_that_the_script_writes(self):
        self.assertEqual(self.supplement.count(self.rendered), 1)
        before = MARK.sub("", self.supplement[:self.supplement.index(self.rendered)]).rstrip()
        self.assertTrue(before.endswith("### The first run and the run of the article"))
        self.assertLess(self.supplement.index("## S1.6 A worked genomics example"), self.supplement.index(self.rendered))
        self.assertTrue(self.rendered.splitlines()[1].startswith("**Table S1. The first run and the run of the article.**"))
        self.assertLess(self.supplement.index(self.rendered), self.supplement.index("## References cited in this Additional file"))

    def test_every_number_of_the_table_is_that_of_the_two_summaries(self):
        rows = [line.strip("| ").split(" | ") for line in self.rendered.splitlines() if re.match(r"\| [ABCD] \(", line)]
        self.assertEqual(len(rows), 4)
        old = [run["calls_of_the_old_per_gene_tests"]["the test chosen for each gene"] for run in (self.first, self.article)]
        for row, letter in zip(rows, "ABCD"):
            one, two = self.first["analyses"][letter], self.article["analyses"][letter]
            self.assertTrue(row[0].startswith(f"{letter} ("), row[0])
            self.assertIn(f"{one['samples']} samples", row[0])
            self.assertEqual([cell.replace(",", "") for cell in row[1:5]],
                             [str(one["genes_kept"]), str(two["genes_kept"]), str(one["genes_called"]), str(two["genes_called"])])
            expected = [str(run[letter]["keep_their_call"]) if letter in run else "" for run in old]
            self.assertEqual([cell.replace(",", "").strip() for cell in (row[5:] + ["", ""])[:2]], expected, letter)
        self.assertIn(f"Of the {old[0]['calls']:,} calls of version 1.2.0, keep their call: first run", self.rendered)
        self.assertEqual(old[0]["calls"], old[1]["calls"])

    def test_the_caption_names_the_versions_of_both_runs_and_says_when_the_second_was_decided(self):
        then, now = self.script.versions_of(self.first), self.script.versions_of(self.article)
        self.assertEqual(now, the_pins())
        self.assertIn(f"The first run used R {then['R']}, edgeR {then['edgeR']}, limma {then['limma']} and DESeq2 {then['DESeq2']}.", self.rendered)
        self.assertIn(f"with the builds that the channels hold: R {now['R']}, edgeR {now['edgeR']}, limma {now['limma']} and DESeq2 {now['DESeq2']}.",
                      self.rendered)
        self.assertIn("That was decided and written under the plan before the second run was made.", self.rendered)
        self.assertIn("The numbers of the article are those of the second run", self.rendered)

    def test_another_summary_gives_another_table_and_two_runs_that_are_not_the_same_analyses_are_refused(self):
        changed = copy.deepcopy(self.article)
        changed["analyses"]["A"]["genes_called"] += 1
        self.assertNotEqual(self.script.render(self.first, changed), self.rendered)
        other = copy.deepcopy(self.article)
        other["analyses"]["A"]["samples"] += 1
        with self.assertRaises(SystemExit):
            self.script.render(self.first, other)
        with self.assertRaises(SystemExit):
            self.script.render(self.first, self.first)                       # one run twice: the same versions
        with self.assertRaises(SystemExit):
            self.script.replace_in("no marker lines here", self.rendered)

    def test_the_passage_points_to_the_table_with_the_reason(self):
        then, now = self.script.versions_of(self.first), self.script.versions_of(self.article)
        self.assertEqual(self.manuscript.count(
            "The numbers given here are those of a second run of the four analyses, made unchanged with the builds of the packages that the conda "
            f"channels hold, because the channels hold no build of the versions of the first run (edgeR {then['edgeR']}, DESeq2 {then['DESeq2']} and "
            f"limma {then['limma']}); Additional file 1 (section S1.6, Table S1) gives both runs."), 1)
        self.assertIn(f"with R {now['R']}, edgeR {now['edgeR']} [33, 34], DESeq2 {now['DESeq2']} [35] and limma {now['limma']} [37, 38, 39].", self.manuscript)
