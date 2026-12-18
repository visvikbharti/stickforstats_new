"""
The count-model runner: edgeR, DESeq2 and limma-voom on a table of RNA-seq counts.

``core/services/genomics/count_model_runner.R`` reads counts.csv, samples.csv and design.json
and writes results.csv, diagnostics.json and session_info.txt. These tests run it as a process.

- The fixture is 300 genes by 12 samples: six subjects who each give a control sample and a
  treated one, and 30 genes that differ. A seeded script writes it.
- Every engine runs with every design that fits it and returns each gene it kept. What the
  runner answers is what the packages answer when they are called directly, with the formulas
  written out (fixtures/genomics_count_models/direct_calls.R).
- The paired design finds at least as many of the 30 genes as the independent one.
- The runner refuses, with a sentence and before any model: a table that is not whole numbers
  of zero or more, a condition with one sample, a design that cannot be estimated, a paired
  design in which a subject lacks a condition, and a name that holds anything but letters,
  digits, dots, dashes and underscores.
- Nothing that a request sends is run as code.

The tests that need R are skipped, with the reason, where R or one of its packages is missing.
"""

import csv
import functools
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
RUNNER = BACKEND / "core" / "services" / "genomics" / "count_model_runner.R"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "genomics_count_models"
RSCRIPT = shutil.which("Rscript")

ANSWER = {"results.csv", "diagnostics.json", "session_info.txt"}
WRITTEN = ANSWER | {"refusal.json"}
COLUMNS = ["gene", "log2_fold_change", "statistic", "p_value", "adjusted_p_value", "mean"]
ENGINES = ("edger_ql", "deseq2", "limma_voom")
COMBINATIONS = [(engine, design) for engine in ENGINES for design in ("independent", "paired")] + [("limma_voom", "random_block")]
PACKAGE = {"edger_ql": "edgeR", "deseq2": "DESeq2", "limma_voom": "limma"}


def rows_of(path):
    with open(path, newline="") as handle:
        return [row for row in csv.reader(handle)]


def write_rows(path, rows, delimiter=","):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle, lineterminator="\n", delimiter=delimiter).writerows(rows)


COUNTS = rows_of(FIXTURE / "counts.csv")
SAMPLES = rows_of(FIXTURE / "samples.csv")
TRUTH = {row[0]: {"expressed": row[1] == "yes", "log2_fold_change": int(row[2])} for row in rows_of(FIXTURE / "truth.csv")[1:]}
GENES = [row[0] for row in COUNTS[1:]]
EXPRESSED = [gene for gene in GENES if TRUTH[gene]["expressed"]]
THE_30 = {gene for gene in GENES if TRUTH[gene]["log2_fold_change"] != 0}


@functools.lru_cache(maxsize=None)
def what_r_lacks(*packages):
    """None where Rscript is there with these packages; otherwise the reason a test is skipped."""
    if RSCRIPT is None:
        return "R is not installed here: Rscript is not on the PATH"
    asked = subprocess.run(
        [RSCRIPT, "--vanilla", "-e", "cat(Filter(function(p) length(find.package(p, quiet = TRUE)) == 0, commandArgs(TRUE)))", *packages],
        capture_output=True, text=True, timeout=300)
    if asked.returncode != 0:
        return f"Rscript does not run here: {asked.stderr.strip()[:200]}"
    return f"R lacks {' and '.join(asked.stdout.split())} here" if asked.stdout.strip() else None


def run_the_runner(*arguments, cwd=None, locale=None):
    environment = None if locale is None else {**os.environ, "LC_ALL": locale, "LANG": locale}
    return subprocess.run([RSCRIPT, "--vanilla", str(RUNNER), *map(str, arguments)],
                          capture_output=True, text=True, timeout=900, cwd=cwd, env=environment)


def number(text):
    return None if text == "" else float(text)


def the_answer(folder):
    with open(Path(folder) / "results.csv", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return rows, json.loads((Path(folder) / "diagnostics.json").read_text())


def called(rows, alpha=0.05):
    return {row["gene"] for row in rows if row["adjusted_p_value"] != "" and float(row["adjusted_p_value"]) < alpha}


def benjamini_hochberg(p_values):
    order = sorted(range(len(p_values)), key=lambda index: p_values[index], reverse=True)
    adjusted, smallest = [0.0] * len(p_values), 1.0
    for rank, index in zip(range(len(p_values), 0, -1), order):
        smallest = min(smallest, p_values[index] * len(p_values) / rank)
        adjusted[index] = smallest
    return adjusted


def with_a_batch(batch_of):
    return [SAMPLES[0] + ["batch"]] + [row + [batch_of(row)] for row in SAMPLES[1:]]


def without_the_sample(name):
    column = COUNTS[0].index(name)
    return ([row[:column] + row[column + 1:] for row in COUNTS], [row for row in SAMPLES if row[0] != name])


class Folders(unittest.TestCase):
    """Writes the three files of a request into a folder of its own."""

    needs = ("jsonlite",)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        lacking = what_r_lacks(*cls.needs)
        if lacking:
            raise unittest.SkipTest(lacking)
        cls._kept = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._kept.cleanup)
        cls.root = Path(cls._kept.name)
        cls._folders = 0

    @classmethod
    def a_request(cls, engine="limma_voom", design="independent", counts=COUNTS, samples=SAMPLES, text_of_the_design=None, **changed):
        cls._folders += 1
        folder = cls.root / f"request{cls._folders}"
        folder.mkdir()
        write_rows(folder / "counts.csv", counts)
        write_rows(folder / "samples.csv", samples)
        request = {"engine": engine, "design": design, "contrast": {"level": "treated", "against": "control"}, "alpha": 0.05}
        request.update(changed)
        (folder / "design.json").write_text(json.dumps(request) if text_of_the_design is None else text_of_the_design, encoding="utf-8")
        return folder

    def assertRefused(self, folder, code, *said, into=None):
        done = run_the_runner(folder, *([into] if into else []))
        into = Path(into or folder)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertEqual({path.name for path in into.iterdir()} & WRITTEN, {"refusal.json"})
        refusal = json.loads((into / "refusal.json").read_text())
        self.assertEqual(sorted(refusal), ["refused", "sentence"])
        self.assertEqual(refusal["refused"], code, refusal["sentence"])
        for words in said:
            self.assertIn(words, refusal["sentence"])
        self.assertIn("Refused: " + refusal["sentence"], done.stderr)
        self.assertEqual(done.stdout, "")
        return refusal["sentence"]

    def assertAnswered(self, folder, into=None, locale=None):
        done = run_the_runner(folder, *([into] if into else []), locale=locale)
        into = Path(into or folder)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual({path.name for path in into.iterdir()} & WRITTEN, ANSWER)
        return the_answer(into)


# -------------------------------------------------------------------------------------------------
# The fixture. No R is needed for it.
# -------------------------------------------------------------------------------------------------

class TheFixture(unittest.TestCase):

    def test_the_files_that_are_kept_are_the_ones_the_seeded_script_writes(self):
        spec = importlib.util.spec_from_file_location("make_the_fixture", FIXTURE / "make_the_fixture.py")
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)

        with tempfile.TemporaryDirectory() as folder:
            script.write(folder)
            for name in ("counts.csv", "samples.csv", "truth.csv"):
                self.assertEqual((Path(folder) / name).read_bytes(), (FIXTURE / name).read_bytes(), name)

    def test_300_genes_by_12_samples(self):
        self.assertEqual(len(GENES), 300)
        self.assertEqual(len(set(GENES)), 300)
        self.assertEqual([len(row) for row in COUNTS], [13] * 301)
        self.assertEqual(COUNTS[0][1:], [row[0] for row in SAMPLES[1:]])
        self.assertTrue(all(re.fullmatch(r"[0-9]+", cell) for row in COUNTS[1:] for cell in row[1:]))

    def test_six_subjects_who_each_give_both_conditions(self):
        self.assertEqual(SAMPLES[0], ["sample", "condition", "subject"])
        gave = {}
        for _, condition, subject in SAMPLES[1:]:
            gave.setdefault(subject, []).append(condition)
        self.assertEqual(len(gave), 6)
        self.assertEqual({subject: sorted(conditions) for subject, conditions in gave.items()},
                         {subject: ["control", "treated"] for subject in gave})

    def test_30_genes_that_differ_and_20_with_almost_no_reads(self):
        changes = [TRUTH[gene]["log2_fold_change"] for gene in GENES]
        self.assertEqual({change: changes.count(change) for change in set(changes)}, {0: 270, 1: 10, -1: 10, 3: 5, -3: 5})
        self.assertEqual(len(THE_30), 30)
        self.assertEqual(len(EXPRESSED), 280)
        self.assertTrue(THE_30 <= set(EXPRESSED))
        totals = {row[0]: sum(map(int, row[1:])) for row in COUNTS[1:]}
        self.assertLess(max(totals[gene] for gene in GENES if not TRUTH[gene]["expressed"]), 10)
        self.assertGreater(min(totals[gene] for gene in EXPRESSED), 500)


# -------------------------------------------------------------------------------------------------
# The refusals. They come before the packages of the engines are loaded, so R with jsonlite is
# enough for them.
# -------------------------------------------------------------------------------------------------

class TheRunnerRefuses(Folders):

    def test_a_table_that_is_not_whole_numbers_of_zero_or_more(self):
        for cell in ("12.5", "-3", "", "NA", "abc", "3000000000", "0x1A", "1e400", "15e-1", "1,5", "Inf", "TRUE"):
            with self.subTest(cell=cell):
                counts = [list(row) for row in COUNTS]
                counts[3][2] = cell
                sentence = self.assertRefused(self.a_request(counts=counts), "not_counts",
                                              "1 of its 3600 cells do not; the first is gene gene003 in sample P1_treated.",
                                              "counts per million, TPM, FPKM and logarithms are not counts")
                if cell:
                    self.assertNotIn(cell, sentence.replace("2147483647", ""))

    def test_the_refusal_counts_the_cells_and_names_the_first_by_its_line(self):
        counts = [list(row) for row in COUNTS]
        counts[7][1], counts[5][9], counts[5][4] = "0.5", "2.25", "7.1"
        self.assertRefused(self.a_request(counts=counts), "not_counts",
                           "3 of its 3600 cells do not; the first is gene gene005 in sample P2_treated.")

    def test_a_table_of_counts_per_million(self):
        totals = [sum(int(row[column]) for row in COUNTS[1:]) for column in range(1, 13)]
        per_million = [COUNTS[0]] + [[row[0]] + [repr(int(cell) * 1e6 / total) for cell, total in zip(row[1:], totals)] for row in COUNTS[1:]]
        whole = sum(float(cell).is_integer() for row in per_million[1:] for cell in row[1:])
        self.assertRefused(self.a_request(engine="edger_ql", design="paired", counts=per_million), "not_counts",
                           f"{3600 - whole} of its 3600 cells do not")

    def test_a_sample_without_reads(self):
        counts = [COUNTS[0]] + [row[:4] + ["0"] + row[5:11] + ["0"] + row[12:] for row in COUNTS[1:]]
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                self.assertRefused(self.a_request(engine, design, counts=counts), "sample_without_reads",
                                   "Every sample needs reads, and 2 of the 12 samples have none: all their counts are 0. The first is sample P2_treated.")

    def test_a_condition_with_one_sample(self):
        samples = [[name, "third" if name == "P6_treated" else condition, subject] for name, condition, subject in SAMPLES]
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                self.assertRefused(self.a_request(engine, design, samples=samples), "condition_with_one_sample",
                                   "Every condition needs at least two samples, and the condition third has one.")

    def test_a_design_whose_condition_is_confounded_with_the_batch(self):
        samples = with_a_batch(lambda row: "run1" if row[1] == "control" else "run2")
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                self.assertRefused(self.a_request(engine, design, samples=samples), "design_cannot_be_estimated",
                                   "The design cannot be estimated: the condition is confounded with the batch")

    def test_a_design_whose_condition_is_confounded_with_the_subject(self):
        # Every subject gave one condition only, twice.
        samples = [SAMPLES[0]] + [[name, "control" if subject in ("P1", "P2", "P3") else "treated", subject] for name, _, subject in SAMPLES[1:]]
        for engine in ENGINES:
            with self.subTest(engine=engine):
                self.assertRefused(self.a_request(engine, "paired", samples=samples), "design_cannot_be_estimated",
                                   "The design cannot be estimated: the condition is confounded with the subject.")

    def test_a_design_with_as_many_coefficients_as_samples(self):
        names = ["P1_control", "P2_control", "P1_treated", "P3_treated"]
        columns = [0] + [COUNTS[0].index(name) for name in names]
        counts = [[row[column] for column in columns] for row in COUNTS]
        samples = [["sample", "condition", "subject", "batch"],
                   ["P1_control", "control", "P1", "run1"], ["P2_control", "control", "P2", "run2"],
                   ["P1_treated", "treated", "P1", "run1"], ["P3_treated", "treated", "P3", "run3"]]
        self.assertRefused(self.a_request("edger_ql", "independent", counts=counts, samples=samples), "design_cannot_be_estimated",
                           "it has as many coefficients as there are samples")

    def test_a_random_block_in_which_no_subject_has_two_samples(self):
        samples = [SAMPLES[0]] + [[name, condition, name] for name, condition, _ in SAMPLES[1:]]
        self.assertRefused(self.a_request("limma_voom", "random_block", samples=samples), "design_cannot_be_estimated",
                           "no subject has more than one sample", "That is the independent design.")

    def test_a_paired_design_in_which_a_subject_lacks_a_condition(self):
        counts, samples = without_the_sample("P3_treated")
        for engine in ENGINES:
            with self.subTest(engine=engine):
                self.assertRefused(self.a_request(engine, "paired", counts=counts, samples=samples), "subject_lacks_a_condition",
                                   "The paired design needs every condition from every subject. 1 of the 6 subjects lack one; the first is subject P3.",
                                   "random_block of limma_voom")

    def test_two_subjects_who_lack_a_condition_are_counted(self):
        counts, samples = without_the_sample("P5_control")
        column = counts[0].index("P2_treated")
        counts, samples = [row[:column] + row[column + 1:] for row in counts], [row for row in samples if row[0] != "P2_treated"]
        self.assertRefused(self.a_request("deseq2", "paired", counts=counts, samples=samples), "subject_lacks_a_condition",
                           "2 of the 6 subjects lack one; the first is subject P2.")

    def test_a_name_that_is_not_letters_digits_dots_dashes_and_underscores(self):
        def counts_with(line, column, name):
            counts = [list(row) for row in COUNTS]
            counts[line][column] = name
            return {"counts": counts}

        def samples_with(line, column, name, batch=False):
            samples = [list(row) for row in (with_a_batch(lambda row: "run1") if batch else SAMPLES)]
            samples[line][column] = name
            return {"samples": samples}

        cases = [
            ("gene 003", counts_with(3, 0, "gene 003"), "The name of the gene in line 4 of counts.csv"),
            ("", counts_with(300, 0, ""), "The name of the gene in line 301 of counts.csv"),
            ("P1/treated", counts_with(0, 2, "P1/treated"), "The name of the sample in column 3 of counts.csv"),
            ("P1(control)", samples_with(1, 0, "P1(control)"), "The sample in line 2 of samples.csv"),
            ("treated group", samples_with(2, 1, "treated group"), "The condition in line 3 of samples.csv"),
            ("Zoë", samples_with(12, 2, "Zoë"), "The subject in line 13 of samples.csv"),
            ("run;1", samples_with(4, 3, "run;1", batch=True), "The batch in line 5 of samples.csv"),
            ('tre"ated', {"contrast": {"level": 'tre"ated', "against": "control"}}, "A condition of the contrast in design.json"),
            ("con trol", {"contrast": {"level": "treated", "against": "con trol"}}, "A condition of the contrast in design.json"),
            ("a+b", counts_with(10, 0, "a+b"), "The name of the gene in line 11 of counts.csv"),
            ("treated:control", samples_with(2, 1, "treated:control"), "The condition in line 3 of samples.csv"),
        ]
        for name, changed, where in cases:
            with self.subTest(name=name):
                sentence = self.assertRefused(self.a_request(**changed), "name_not_allowed", where + " does not: it is the only one.",
                                              "A name may hold letters (A to Z, a to z), digits, dots, dashes and underscores, and nothing else.")
                if name:
                    self.assertNotIn(name, sentence)

    def test_the_refusal_of_a_name_says_how_many_there_are(self):
        counts = [[row[0].replace("gene", "gene ") if 20 <= line <= 24 else row[0]] + row[1:] for line, row in enumerate(COUNTS)]
        self.assertRefused(self.a_request(counts=counts), "name_not_allowed",
                           "The name of the gene in line 21 of counts.csv does not: it is the first of 5.")

    def test_a_name_that_is_code_is_refused_and_not_run(self):
        for where in ("gene", "sample", "condition", "subject", "level"):
            with self.subTest(where=where):
                marker = self.root / f"written_by_a_{where}"
                code = f'system("touch {marker}")'
                counts, samples, contrast = [list(row) for row in COUNTS], [list(row) for row in SAMPLES], {"level": "treated", "against": "control"}
                if where == "gene":
                    counts[1][0] = code
                elif where == "sample":
                    counts[0][1] = samples[1][0] = code
                elif where == "level":
                    contrast["level"] = code
                    samples = [[name, code if condition == "treated" else condition, subject] for name, condition, subject in samples]
                else:
                    samples[1][SAMPLES[0].index(where)] = code
                for engine, design in (("edger_ql", "paired"), ("deseq2", "independent"), ("limma_voom", "random_block")):
                    self.assertRefused(self.a_request(engine, design, counts=counts, samples=samples, contrast=contrast), "name_not_allowed")
                self.assertFalse(marker.exists())

    def test_a_design_that_is_not_understood(self):
        whole = {"engine": "limma_voom", "design": "independent", "contrast": {"level": "treated", "against": "control"}, "alpha": 0.05}
        texts = {
            "not JSON": "engine: limma_voom",
            "nothing": "",
            "a list": json.dumps([whole]),
            "a text": json.dumps("limma_voom"),
            "a key more": json.dumps({**whole, "seed": 1}),
            "a key less": json.dumps({key: value for key, value in whole.items() if key != "alpha"}),
            "a key twice": json.dumps(whole)[:-1] + ', "alpha": 0.5}',
            "another key": json.dumps({("engines" if key == "engine" else key): value for key, value in whole.items()}),
        }
        for what, text in texts.items():
            with self.subTest(what=what):
                self.assertRefused(self.a_request(text_of_the_design=text), "design_not_understood",
                                   "design.json must be one object with the four keys engine, design, contrast and alpha, and no other.")

    def test_an_engine_or_a_design_that_the_runner_does_not_have(self):
        for engine in ("edgeR", "edger", "", "wilcoxon", ["edger_ql"], ["edger_ql", "deseq2"], 1, None, {"name": "edger_ql"}):
            with self.subTest(engine=engine):
                self.assertRefused(self.a_request(engine=engine), "unknown_engine", "The engine must be edger_ql, deseq2 or limma_voom.")
        for design in ("unpaired", "Paired", "", ["paired"], 2, None):
            with self.subTest(design=design):
                self.assertRefused(self.a_request(design=design), "unknown_design", "The design must be independent, paired or random_block.")

    def test_a_random_block_with_an_engine_that_does_not_fit_one(self):
        for engine in ("edger_ql", "deseq2"):
            with self.subTest(engine=engine):
                self.assertRefused(self.a_request(engine, "random_block"), "design_does_not_fit_the_engine",
                                   "A random block is fitted by limma_voom only.")

    def test_a_contrast_that_is_not_one_condition_against_another(self):
        for contrast in (["treated", "control"], "treated-control", {"level": "treated"}, {"level": "treated", "against": "control", "also": "third"},
                         {"level": "treated", "versus": "control"}, {"level": 1, "against": "control"}, {"level": "treated", "against": ["control"]},
                         # R reads a list's key from its beginning where it can: "levels" would pass for "level".
                         {"levels": "treated", "against": "control"}, {"level": "treated", "against_what": "control"},
                         {"level": "treated", "against": None}, None):
            with self.subTest(contrast=contrast):
                self.assertRefused(self.a_request(contrast=contrast), "contrast_not_understood", "The contrast must name two conditions")
        twice = '{"engine": "limma_voom", "design": "independent", "alpha": 0.05, "contrast": {"level": "treated", "level": "third", "against": "control"}}'
        self.assertRefused(self.a_request(text_of_the_design=twice), "contrast_not_understood", "The contrast must name two conditions")
        for contrast in ({"level": "treated", "against": "treated"}, {"level": "treated", "against": "placebo"}, {"level": "Treated", "against": "control"}):
            with self.subTest(contrast=contrast):
                self.assertRefused(self.a_request(contrast=contrast), "contrast_not_in_the_samples",
                                   "The contrast needs two different conditions of samples.csv")

    def test_an_alpha_that_is_not_between_0_and_1(self):
        for alpha in (0, 1, -0.05, 1.5, "0.05", [0.05, 0.01], None, True):
            with self.subTest(alpha=alpha):
                self.assertRefused(self.a_request(alpha=alpha), "alpha_out_of_range", "alpha must be one number above 0 and below 1.")

    def test_a_file_that_is_missing(self):
        for name in ("counts.csv", "samples.csv", "design.json"):
            with self.subTest(name=name):
                folder = self.a_request()
                (folder / name).unlink()
                self.assertRefused(folder, "missing_file", f"{name} is missing.")

    def test_a_file_that_is_not_a_table(self):
        short = [list(row) for row in COUNTS]
        short[5] = short[5][:-1]
        long = [list(row) for row in COUNTS]
        long[5] = long[5] + ["7"]
        cases = {
            "a line with a cell less": {"counts": short},
            "a line with a cell more": {"counts": long},
            "a header and nothing else": {"counts": COUNTS[:1]},
            "one column": {"counts": [row[:1] for row in COUNTS]},
        }
        for what, changed in cases.items():
            with self.subTest(what=what):
                self.assertRefused(self.a_request(**changed), "not_a_table", "counts.csv is not a table")
        self.assertRefused(self.a_request(samples=SAMPLES[:6] + [SAMPLES[6][:2]] + SAMPLES[7:]), "not_a_table", "samples.csv is not a table")

    def test_a_table_with_a_quotation_mark_that_is_not_closed(self):
        folder = self.a_request()
        lines = (folder / "counts.csv").read_text().splitlines()
        lines[4] = lines[4].replace(",", ',"', 1)
        (folder / "counts.csv").write_text("\n".join(lines) + "\n")
        self.assertRefused(folder, "not_a_table", "counts.csv is not a table")

    def test_a_cell_that_holds_a_line_break(self):
        # The line has as many cells as the others, and one of them runs over two lines of the file.
        counts = [list(row) for row in COUNTS]
        counts[4][0] = "gene\n004"
        self.assertRefused(self.a_request(counts=counts), "not_a_table", "counts.csv is not a table")
        samples = [list(row) for row in SAMPLES]
        samples[3][2] = "P2\n"
        self.assertRefused(self.a_request(samples=samples), "not_a_table", "samples.csv is not a table")

    def test_a_sample_sheet_with_other_columns(self):
        without_subject = [row[:2] for row in SAMPLES]
        with_age = [row + [value] for row, value in zip(SAMPLES, ["age"] + ["40"] * 12)]
        renamed = [["sample", "group", "subject"]] + SAMPLES[1:]
        twice = [row + [row[2]] for row in SAMPLES]
        for what, samples in (("no subject", without_subject), ("an age", with_age), ("group for condition", renamed), ("subject twice", twice)):
            with self.subTest(what=what):
                self.assertRefused(self.a_request(samples=samples), "columns_of_the_samples",
                                   "samples.csv must have the columns sample, condition and subject, may have the column batch, and no other.")

    def test_a_name_that_occurs_twice(self):
        genes = [list(row) for row in COUNTS]
        genes[9][0] = "gene002"
        columns = [list(row) for row in COUNTS]
        columns[0][4] = "P1_control"
        lines = [list(row) for row in SAMPLES]
        lines[4][0] = "P1_control"
        self.assertRefused(self.a_request(counts=genes), "name_twice", "A gene occurs twice in counts.csv: gene002.")
        self.assertRefused(self.a_request(counts=columns), "name_twice", "A sample occurs twice in counts.csv: P1_control.")
        self.assertRefused(self.a_request(samples=lines), "name_twice", "A sample occurs twice in samples.csv: P1_control.")

    def test_two_files_that_do_not_name_the_same_samples(self):
        counts, _ = without_the_sample("P6_treated")
        self.assertRefused(self.a_request(counts=counts), "samples_differ",
                           "0 of counts.csv are not in samples.csv, and 1 of samples.csv are not in counts.csv.")
        self.assertRefused(self.a_request(samples=SAMPLES[:10]), "samples_differ",
                           "3 of counts.csv are not in samples.csv, and 0 of samples.csv are not in counts.csv.")
        renamed = [[SAMPLES[0][0]] + SAMPLES[0][1:]] + [[name.lower()] + rest for name, *rest in SAMPLES[1:3]] + SAMPLES[3:]
        self.assertRefused(self.a_request(samples=renamed), "samples_differ",
                           "2 of counts.csv are not in samples.csv, and 2 of samples.csv are not in counts.csv.")

    def test_the_order_of_the_checks_a_name_before_a_count_before_the_design(self):
        counts = [list(row) for row in COUNTS]
        counts[3][2] = "12.5"
        samples = [[name, "third" if name == "P6_treated" else condition, subject] for name, condition, subject in SAMPLES]
        self.assertRefused(self.a_request(counts=counts, samples=samples), "not_counts")
        counts[4][0] = "gene 004"
        self.assertRefused(self.a_request(counts=counts, samples=samples), "name_not_allowed")

    def test_without_a_folder_nothing_is_read_and_nothing_is_written(self):
        done = run_the_runner(cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("usage: Rscript --vanilla count_model_runner.R INPUT_FOLDER [OUTPUT_FOLDER]", done.stderr)

        nowhere = self.root / "there_is_no_such_folder"
        done = run_the_runner(nowhere, cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("INPUT_FOLDER is not a folder.", done.stderr)
        self.assertFalse(nowhere.exists())

        done = run_the_runner(self.a_request(), self.root / "one", self.root / "two", cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("usage:", done.stderr)
        self.assertFalse((self.root / "one").exists() or (self.root / "two").exists())


# -------------------------------------------------------------------------------------------------
# The answers.
# -------------------------------------------------------------------------------------------------

class TheRunnerReadsATableWithTabsOrWithCommas(Folders):
    """A count table and a sample sheet are read with tabs or with commas between their cells, as the site reads an upload."""

    needs = ("jsonlite", "limma", "edgeR")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.written = {}
        for counts_by, samples_by in ((",", ","), ("\t", ","), (",", "\t"), ("\t", "\t")):
            folder = cls.a_request("limma_voom", "paired")
            write_rows(folder / "counts.csv", COUNTS, delimiter=counts_by)
            write_rows(folder / "samples.csv", SAMPLES, delimiter=samples_by)
            into = cls.root / f"answer_{len(cls.written)}"
            done = run_the_runner(folder, into)
            cls.written[counts_by, samples_by] = (done, into)

    def results(self, counts_by, samples_by):
        done, into = self.written[counts_by, samples_by]
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual({path.name for path in into.iterdir()} & WRITTEN, ANSWER)
        return (into / "results.csv").read_bytes()

    def test_a_table_with_commas_is_read(self):
        results = self.results(",", ",")
        rows = list(csv.DictReader(results.decode("utf-8").splitlines()))
        self.assertEqual(list(rows[0]), COLUMNS)
        self.assertGreater(len(rows), 100)
        self.assertTrue(called(rows))
        # the files of the fixture hold commas and no tab
        self.assertNotIn("\t", (FIXTURE / "counts.csv").read_text(encoding="utf-8") + (FIXTURE / "samples.csv").read_text(encoding="utf-8"))

    def test_a_count_table_with_tabs_gives_the_results_of_the_table_with_commas(self):
        self.assertEqual(self.results("\t", ","), self.results(",", ","))

    def test_a_sample_sheet_with_tabs_gives_the_results_of_the_sheet_with_commas(self):
        self.assertEqual(self.results(",", "\t"), self.results(",", ","))
        self.assertEqual(self.results("\t", "\t"), self.results(",", ","))

    def test_the_line_of_names_says_which_it_is_and_a_table_that_is_neither_is_refused(self):
        # tabs in the line of names and commas under it: the lines under it have one cell each, and that is no table
        mixed = self.a_request("limma_voom", "paired")
        lines = (FIXTURE / "counts.csv").read_text(encoding="utf-8").splitlines()
        (mixed / "counts.csv").write_text("\n".join([lines[0].replace(",", "\t")] + lines[1:]) + "\n", encoding="utf-8")
        self.assertRefused(mixed, "not_a_table", "counts.csv is not a table")
        # a name that holds a comma, in a table with tabs, stays one cell: it is refused as a name and not split
        named = self.a_request("limma_voom", "paired")
        with_a_comma = [COUNTS[0]] + [["a,b" if index == 0 else cell for index, cell in enumerate(COUNTS[1])]] + COUNTS[2:]
        write_rows(named / "counts.csv", with_a_comma, delimiter="\t")
        self.assertRefused(named, "name_not_allowed", "The name of the gene in line 2 of counts.csv does not")


class TheEnginesAnswer(Folders):

    needs = ("jsonlite", "edgeR", "limma", "DESeq2")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.done, cls.rows, cls.diagnostics = {}, {}, {}
        for engine, design in COMBINATIONS:
            folder = cls.a_request(engine, design)
            into = cls.root / f"answer_{engine}_{design}"
            cls.done[engine, design] = run_the_runner(folder, into)
            if cls.done[engine, design].returncode == 0:
                cls.rows[engine, design], cls.diagnostics[engine, design] = the_answer(into)
        cls.direct = cls.root / "direct"
        cls.direct.mkdir()
        cls.direct_calls = subprocess.run([RSCRIPT, "--vanilla", str(FIXTURE / "direct_calls.R"), str(FIXTURE), str(cls.direct)],
                                          capture_output=True, text=True, timeout=900)

    def test_every_engine_runs_with_every_design_that_fits_it(self):
        self.assertEqual(len(COMBINATIONS), 7)
        for combination in COMBINATIONS:
            with self.subTest(combination=combination):
                done = self.done[combination]
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout, "")
                self.assertNotIn("Refused", done.stderr)
                self.assertEqual({path.name for path in (self.root / "answer_{}_{}".format(*combination)).iterdir()}, ANSWER)

    def test_each_gene_that_was_kept_is_returned_once_with_its_numbers(self):
        for combination in COMBINATIONS:
            with self.subTest(combination=combination):
                rows, diagnostics = self.rows[combination], self.diagnostics[combination]
                self.assertEqual(list(rows[0]), COLUMNS)
                self.assertEqual([row["gene"] for row in rows], EXPRESSED)
                self.assertEqual((diagnostics["genes_read"], diagnostics["genes_kept"]), (300, 280))
                for row in rows:
                    # A gene without a p-value has an empty cell, and no word in it.
                    self.assertRegex(row["p_value"], r"^$|^[0-9][0-9.e+-]*$")
                    self.assertRegex(row["adjusted_p_value"], r"^$|^[0-9][0-9.e+-]*$")
                    self.assertTrue(all(math.isfinite(float(row[column])) for column in ("log2_fold_change", "statistic", "mean")), row)
                    self.assertEqual(row["p_value"] == "", row["adjusted_p_value"] == "", row)
                    if row["p_value"]:
                        self.assertTrue(0 <= float(row["p_value"]) <= float(row["adjusted_p_value"]) <= 1, row)
                self.assertEqual(diagnostics["genes_with_a_p_value"], sum(row["p_value"] != "" for row in rows))
                self.assertEqual(diagnostics["genes_without_a_p_value"], sum(row["p_value"] == "" for row in rows))
                self.assertGreaterEqual(diagnostics["genes_with_a_p_value"], 270)

    def test_deseq2_adjusts_over_every_gene_that_was_kept(self):
        # Three thousand more genes with few reads and no difference. On this table the independent
        # filtering of DESeq2's results leaves more than two thousand genes without an adjusted
        # p-value and adjusts the others over fewer genes. The runner filters once, before the model.
        import numpy
        drawn = numpy.random.RandomState(20261214).negative_binomial(3, 3 / 28, (3000, 12))
        counts = COUNTS + [[f"low{number:04d}"] + [str(count) for count in row] for number, row in enumerate(drawn, start=1)]
        rows, diagnostics = self.assertAnswered(self.a_request("deseq2", "paired", counts=counts))
        self.assertEqual(diagnostics["genes_read"], 3300)
        self.assertGreater(diagnostics["genes_kept"], 3200)
        self.assertEqual(diagnostics["genes_with_a_p_value"], diagnostics["genes_kept"])
        self.assertEqual(sum(row["adjusted_p_value"] != "" for row in rows), diagnostics["genes_kept"])
        expected = benjamini_hochberg([float(row["p_value"]) for row in rows])
        for row, adjusted in zip(rows, expected):
            self.assertTrue(math.isclose(float(row["adjusted_p_value"]), adjusted, rel_tol=1e-9, abs_tol=1e-300), (row, adjusted))

    def test_only_deseq2_leaves_a_gene_without_a_p_value(self):
        for engine, design in COMBINATIONS:
            if engine != "deseq2":
                self.assertEqual(self.diagnostics[engine, design]["genes_with_a_p_value"], 280, (engine, design))

    def test_the_adjusted_p_values_are_benjamini_hochberg_over_the_genes_with_a_p_value(self):
        for combination in COMBINATIONS:
            with self.subTest(combination=combination):
                tested = [row for row in self.rows[combination] if row["p_value"]]
                expected = benjamini_hochberg([float(row["p_value"]) for row in tested])
                for row, adjusted in zip(tested, expected):
                    self.assertTrue(math.isclose(float(row["adjusted_p_value"]), adjusted, rel_tol=1e-9, abs_tol=1e-300), (row, adjusted))

    def test_the_runner_answers_what_the_packages_answer_when_called_directly(self):
        self.assertEqual(self.direct_calls.returncode, 0, self.direct_calls.stderr)
        numbers = {(row["engine"], row["design"]): row for row in csv.DictReader(open(self.direct / "numbers.csv", newline=""))}
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                with open(self.direct / f"{engine}_{design}.csv", newline="") as handle:
                    direct = list(csv.DictReader(handle))
                rows = self.rows[engine, design]
                self.assertEqual([row["gene"] for row in rows], [row["gene"] for row in direct])
                for ours, theirs in zip(rows, direct):
                    for column in COLUMNS[1:]:
                        if theirs[column] == "" or ours[column] == "":
                            self.assertEqual(ours[column], theirs[column], (ours["gene"], column))
                        else:
                            self.assertTrue(math.isclose(float(ours[column]), float(theirs[column]), rel_tol=1e-9, abs_tol=1e-12),
                                            (ours["gene"], column, ours[column], theirs[column]))
                diagnostics, direct_number = self.diagnostics[engine, design], numbers[engine, design]
                if direct_number["what"] == "dispersion":
                    self.assertTrue(math.isclose(diagnostics["dispersion"]["value"], float(direct_number["number"]), rel_tol=1e-9))
                elif direct_number["what"] == "consensus_correlation":
                    self.assertTrue(math.isclose(diagnostics["consensus_correlation"], float(direct_number["number"]), rel_tol=1e-9))

    def test_the_paired_design_finds_at_least_as_many_of_the_30_genes_as_the_independent_one(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                independent = called(self.rows[engine, "independent"]) & THE_30
                paired = called(self.rows[engine, "paired"]) & THE_30
                self.assertGreaterEqual(len(paired), len(independent))
                # The fixture is made so that the difference between subjects hides a doubling and
                # does not hide a factor of 8.
                large = {gene for gene in THE_30 if abs(TRUTH[gene]["log2_fold_change"]) == 3}
                self.assertGreaterEqual(len(independent & large), 8)
                self.assertLessEqual(len(independent), 20)
                self.assertGreaterEqual(len(paired), 27)
        block = called(self.rows["limma_voom", "random_block"]) & THE_30
        self.assertGreaterEqual(len(block), len(called(self.rows["limma_voom", "independent"]) & THE_30))
        self.assertGreaterEqual(len(block), 27)

    def test_few_genes_are_called_that_do_not_differ(self):
        for combination in COMBINATIONS:
            with self.subTest(combination=combination):
                self.assertLessEqual(len(called(self.rows[combination]) - THE_30), 5)

    def test_the_log2_fold_change_is_that_of_the_level_over_the_against(self):
        for combination in COMBINATIONS:
            with self.subTest(combination=combination):
                by_gene = {row["gene"]: float(row["log2_fold_change"]) for row in self.rows[combination]}
                for gene in THE_30:
                    self.assertGreater(by_gene[gene] * TRUTH[gene]["log2_fold_change"], 0, gene)
        for engine in ENGINES:
            with self.subTest(engine=engine, contrast="control against treated"):
                turned, diagnostics = self.assertAnswered(self.a_request(engine, "paired", contrast={"level": "control", "against": "treated"}))
                self.assertEqual(diagnostics["contrast"], {"level": "control", "against": "treated"})
                # DESeq2 fits by iteration, so the two fits agree to its tolerance and no further.
                for row, other in zip(self.rows[engine, "paired"], turned):
                    self.assertTrue(math.isclose(float(row["log2_fold_change"]), -float(other["log2_fold_change"]), rel_tol=1e-4, abs_tol=1e-5), (row, other))
                    self.assertTrue(math.isclose(float(row["p_value"]), float(other["p_value"]), rel_tol=1e-4, abs_tol=1e-12), (row, other))

    def test_with_three_conditions_the_contrast_is_between_the_two_it_names(self):
        # Four more samples of a third condition: the control samples of P1 to P4 again, with one
        # gene that does not differ between control and treated at 16 times its count.
        gene = next(gene for gene in EXPRESSED if gene not in THE_30)
        columns = [COUNTS[0].index(f"P{subject}_control") for subject in range(1, 5)]
        counts = [COUNTS[0] + [f"Q{subject}_third" for subject in range(1, 5)]]
        counts += [row + [str(int(row[column]) * (16 if row[0] == gene else 1)) for column in columns] for row in COUNTS[1:]]
        samples = SAMPLES + [[f"Q{subject}_third", "third", f"Q{subject}"] for subject in range(1, 5)]
        for engine in ENGINES:
            with self.subTest(engine=engine):
                def change(level, against):
                    request = self.a_request(engine, "independent", counts=counts, samples=samples,
                                             contrast={"level": level, "against": against})
                    rows, diagnostics = self.assertAnswered(request)
                    self.assertEqual(diagnostics["samples_of_each_condition"], {"control": 6, "third": 4, "treated": 6})
                    self.assertEqual(diagnostics["samples"], 16)
                    return next(float(row["log2_fold_change"]) for row in rows if row["gene"] == gene)

                self.assertLess(abs(change("treated", "control")), 1.5)
                self.assertGreater(change("third", "treated"), 2.5)
                self.assertLess(change("control", "third"), -2.5)

    def test_the_order_of_the_samples_does_not_matter(self):
        for engine, design in (("edger_ql", "paired"), ("limma_voom", "random_block")):
            with self.subTest(engine=engine, design=design):
                into = self.root / f"answer_{engine}_{design}"
                shuffled = [SAMPLES[0]] + SAMPLES[:0:-1]
                self.assertAnswered(self.a_request(engine, design, samples=shuffled), self.root / f"shuffled_{engine}")
                self.assertEqual((self.root / f"shuffled_{engine}" / "results.csv").read_bytes(), (into / "results.csv").read_bytes())

                order = [0] + list(range(12, 0, -1))
                turned, diagnostics = self.assertAnswered(self.a_request(engine, design, counts=[[row[column] for column in order] for row in COUNTS]))
                for row, other in zip(self.rows[engine, design], turned):
                    for column in COLUMNS[1:]:
                        self.assertTrue(math.isclose(float(row[column]), float(other[column]), rel_tol=1e-6, abs_tol=1e-9), (row, other))
                self.assertEqual(list(diagnostics["library_sizes"]), COUNTS[0][:0:-1])

    def test_what_the_diagnostics_say_of_the_request_and_of_the_samples(self):
        sizes = {name: sum(int(row[column]) for row in COUNTS[1:]) for column, name in enumerate(COUNTS[0]) if column}
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                diagnostics = self.diagnostics[engine, design]
                self.assertEqual(list(diagnostics), [
                    "engine", "design", "terms", "random_block", "contrast", "alpha", "samples", "subjects", "samples_of_each_condition",
                    "genes_read", "genes_kept", "genes_with_a_p_value", "genes_without_a_p_value", "genes_called", "library_sizes",
                    "dispersion",
                    "consensus_correlation", "statistic", "mean", "notes"])
                self.assertEqual((diagnostics["engine"], diagnostics["design"]), (engine, design))
                self.assertEqual(diagnostics["terms"], ["subject", "condition"] if design == "paired" else ["condition"])
                self.assertEqual(diagnostics["random_block"], "subject" if design == "random_block" else None)
                self.assertEqual(diagnostics["contrast"], {"level": "treated", "against": "control"})
                self.assertEqual(diagnostics["alpha"], 0.05)
                self.assertEqual((diagnostics["samples"], diagnostics["subjects"]), (12, 6))
                self.assertEqual(diagnostics["samples_of_each_condition"], {"control": 6, "treated": 6})
                self.assertEqual(diagnostics["library_sizes"], sizes)
                self.assertEqual(diagnostics["genes_called"], len(called(self.rows[engine, design])))
                self.assertIn(PACKAGE[engine], diagnostics["statistic"])
                self.assertIn({"edger_ql": "quasi-likelihood F", "deseq2": "Wald", "limma_voom": "moderated t"}[engine], diagnostics["statistic"])
                self.assertIn({"edger_ql": "log2 counts per million of edgeR", "deseq2": "normalised counts of DESeq2",
                               "limma_voom": "log2 counts per million of voom"}[engine], diagnostics["mean"])

    def test_the_statistic_and_the_mean_are_the_engines_own(self):
        for design in ("independent", "paired"):
            # An F statistic is not negative, and it is the square of a t; a Wald statistic and a
            # moderated t have the sign of the change.
            self.assertTrue(all(float(row["statistic"]) >= 0 for row in self.rows["edger_ql", design]))
            for engine in ("deseq2", "limma_voom"):
                self.assertTrue(all(float(row["statistic"]) * float(row["log2_fold_change"]) >= 0 for row in self.rows[engine, design]), engine)
                self.assertTrue(any(float(row["statistic"]) < 0 for row in self.rows[engine, design]), engine)
            # DESeq2's mean is a count; the other two are logarithms of counts per million.
            counts = {row[0]: sum(map(int, row[1:])) / 12 for row in COUNTS[1:]}
            for row in self.rows["deseq2", design]:
                self.assertTrue(0.5 < float(row["mean"]) / counts[row["gene"]] < 2, row)
            for engine in ("edger_ql", "limma_voom"):
                self.assertTrue(all(float(row["mean"]) < 20 for row in self.rows[engine, design]), engine)

    def test_the_dispersion_and_the_consensus_correlation(self):
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                diagnostics = self.diagnostics[engine, design]
                if engine == "limma_voom":
                    self.assertIsNone(diagnostics["dispersion"])
                else:
                    self.assertEqual(diagnostics["dispersion"]["what"], {
                        "edger_ql": "the common dispersion of edgeR",
                        "deseq2": "the median of the dispersions that DESeq2 gives the genes"}[engine])
                    # The counts of the fixture have a dispersion of 0.03 within a subject, and the
                    # subjects differ by far more. Only the paired design takes that out.
                    low, high = (0.015, 0.06) if design == "paired" else (0.15, 0.7)
                    self.assertTrue(low < diagnostics["dispersion"]["value"] < high, diagnostics["dispersion"])
                if design == "random_block":
                    self.assertTrue(0.7 < diagnostics["consensus_correlation"] < 1, diagnostics["consensus_correlation"])
                else:
                    self.assertIsNone(diagnostics["consensus_correlation"])

    def test_alpha_is_the_level_at_which_the_genes_are_counted(self):
        rows, diagnostics = self.assertAnswered(self.a_request("limma_voom", "independent", alpha=0.4))
        self.assertEqual(diagnostics["alpha"], 0.4)
        self.assertEqual(diagnostics["genes_called"], len(called(rows, 0.4)))
        self.assertGreater(len(called(rows, 0.4)), len(called(rows, 0.05)))
        self.assertEqual([row["adjusted_p_value"] for row in rows], [row["adjusted_p_value"] for row in self.rows["limma_voom", "independent"]])

    def test_a_note_says_that_the_independent_design_was_fitted_to_subjects_who_repeat(self):
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                expected = ["The independent design was fitted although 6 of the 6 subjects gave more than one sample. "
                            "It treats their samples as unrelated."] if design == "independent" else []
                self.assertEqual(self.diagnostics[engine, design]["notes"], expected)
        apart = [SAMPLES[0]] + [[name, condition, name] for name, condition, _ in SAMPLES[1:]]
        rows, diagnostics = self.assertAnswered(self.a_request("edger_ql", "independent", samples=apart))
        self.assertEqual((diagnostics["notes"], diagnostics["subjects"]), ([], 12))
        self.assertEqual([row["p_value"] for row in rows], [row["p_value"] for row in self.rows["edger_ql", "independent"]])

    def test_a_batch_is_in_the_independent_design_and_in_the_random_block_and_not_in_the_paired_one(self):
        samples = with_a_batch(lambda row: {"P1": "run1", "P2": "run1", "P3": "run2", "P4": "run2", "P5": "run3", "P6": "run3"}[row[2]])
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                rows, diagnostics = self.assertAnswered(self.a_request(engine, design, samples=samples))
                same = [row["p_value"] for row in rows] == [row["p_value"] for row in self.rows[engine, design]]
                if design == "paired":
                    self.assertEqual(diagnostics["terms"], ["subject", "condition"])
                    self.assertEqual(diagnostics["notes"], ["samples.csv names a batch, and the paired design does not hold it: "
                                                            "its terms are the subject and the condition."])
                    self.assertTrue(same)
                else:
                    self.assertEqual(diagnostics["terms"], ["batch", "condition"])
                    self.assertFalse(same)
                    self.assertEqual(len(diagnostics["notes"]), 1 if design == "independent" else 0)

    def test_the_session_file_names_the_versions(self):
        for engine, design in COMBINATIONS:
            with self.subTest(engine=engine, design=design):
                lines = (self.root / f"answer_{engine}_{design}" / "session_info.txt").read_text().splitlines()
                self.assertEqual(lines[0], f"The engine {engine}, run by count_model_runner.R.")
                self.assertRegex(lines[1], r"^R version \d+\.\d+\.\d+ ")
                versions = [line.split()[0] for line in lines[2:lines.index("")]]
                self.assertEqual(versions, ["edgeR", "limma"] + (["DESeq2"] if engine == "deseq2" else []))
                self.assertTrue(all(re.fullmatch(r"(edgeR|limma|DESeq2) \d+(\.\d+)+", line) for line in lines[2:lines.index("")]), lines[:6])
                self.assertIn("Matrix products", "\n".join(lines))

    def test_counts_written_as_r_and_spreadsheets_write_them_are_read(self):
        counts = [list(row) for row in COUNTS]
        self.assertEqual((counts[1][1], counts[1][7], counts[2][3]), ("143", "1202", "128"))
        counts[1][1], counts[1][7], counts[2][3], counts[4][5] = "143.0", "1.202e+03", "12.8e1", " " + counts[4][5] + " "
        with_a_mark = self.a_request("edger_ql", "paired", counts=counts)
        text = (with_a_mark / "counts.csv").read_bytes()
        (with_a_mark / "counts.csv").write_bytes(b"\xef\xbb\xbf" + text.replace(b"\n", b"\r\n"))
        marked = (with_a_mark / "samples.csv").read_bytes()
        (with_a_mark / "samples.csv").write_bytes(b"\xef\xbb\xbf" + marked.replace(b"\n", b"\r\n"))
        # R takes the byte order mark away itself where the locale is UTF-8, and leaves it where the
        # locale is C, which is what a process of a server has.
        for locale in ("en_US.UTF-8", "C"):
            with self.subTest(locale=locale):
                into = self.root / f"as_written_elsewhere_{locale}"
                self.assertAnswered(with_a_mark, into, locale=locale)
                self.assertEqual((into / "results.csv").read_bytes(), (self.root / "answer_edger_ql_paired" / "results.csv").read_bytes())

    def test_names_with_dots_dashes_underscores_and_digits_are_read(self):
        def other(name):
            return "7." + name.replace("_", "-") + "_x"

        counts = [[COUNTS[0][0]] + [other(name) for name in COUNTS[0][1:]]] + [["0-" + row[0] + ".1_a"] + row[1:] for row in COUNTS[1:]]
        samples = [SAMPLES[0]] + [[other(name), "8-" + condition + ".b", "9_" + subject + "-c.d"] for name, condition, subject in SAMPLES[1:]]
        for engine in ENGINES:
            with self.subTest(engine=engine):
                request = self.a_request(engine, "paired", counts=counts, samples=samples,
                                         contrast={"level": "8-treated.b", "against": "8-control.b"})
                rows, diagnostics = self.assertAnswered(request)
                self.assertEqual([row["gene"] for row in rows], ["0-" + gene + ".1_a" for gene in EXPRESSED])
                self.assertEqual([row["p_value"] for row in rows], [row["p_value"] for row in self.rows[engine, "paired"]])
                self.assertEqual([row["log2_fold_change"] for row in rows], [row["log2_fold_change"] for row in self.rows[engine, "paired"]])
                self.assertEqual(diagnostics["samples_of_each_condition"], {"8-control.b": 6, "8-treated.b": 6})

    def test_conditions_that_differ_only_where_r_would_rename_them_stay_apart(self):
        # R's make.names turns "day-1" and "day.1" into the same name.
        samples = [SAMPLES[0]] + [[name, {"control": "day-1", "treated": "day.1"}[condition], subject] for name, condition, subject in SAMPLES[1:]]
        for engine in ENGINES:
            with self.subTest(engine=engine):
                rows, _ = self.assertAnswered(self.a_request(engine, "paired", samples=samples, contrast={"level": "day.1", "against": "day-1"}))
                self.assertEqual([row["log2_fold_change"] for row in rows], [row["log2_fold_change"] for row in self.rows[engine, "paired"]])

    def test_the_random_block_takes_subjects_who_lack_a_condition(self):
        counts, samples = without_the_sample("P3_treated")
        rows, diagnostics = self.assertAnswered(self.a_request("limma_voom", "random_block", counts=counts, samples=samples))
        self.assertEqual((diagnostics["samples"], diagnostics["subjects"]), (11, 6))
        self.assertEqual(diagnostics["samples_of_each_condition"], {"control": 6, "treated": 5})
        self.assertGreaterEqual(len(called(rows) & THE_30), 25)

    def test_a_table_in_which_no_gene_has_enough_reads_is_refused(self):
        low = [COUNTS[0]] + [[row[0]] + ["1"] * 12 for row in COUNTS[1:21]]
        for engine, design in (("edger_ql", "paired"), ("deseq2", "independent"), ("limma_voom", "random_block")):
            with self.subTest(engine=engine, design=design):
                self.assertRefused(self.a_request(engine, design, counts=low), "no_gene_kept",
                                   "No gene has enough reads to be tested: filterByExpr of edgeR kept none of the 20 genes.")

    def test_an_answer_replaces_a_refusal_and_a_refusal_replaces_an_answer(self):
        folder = self.a_request("limma_voom", "paired")
        self.assertAnswered(folder)
        self.assertEqual({path.name for path in folder.iterdir()}, ANSWER | {"counts.csv", "samples.csv", "design.json"})

        counts = [list(row) for row in COUNTS]
        counts[3][2] = "12.5"
        write_rows(folder / "counts.csv", counts)
        self.assertRefused(folder, "not_counts")
        self.assertEqual({path.name for path in folder.iterdir()}, {"refusal.json", "counts.csv", "samples.csv", "design.json"})

        write_rows(folder / "counts.csv", COUNTS)
        self.assertAnswered(folder)
        self.assertEqual({path.name for path in folder.iterdir()}, ANSWER | {"counts.csv", "samples.csv", "design.json"})

    def test_the_answer_goes_into_the_folder_that_is_named_and_the_request_stays_as_it_was(self):
        folder = self.a_request("limma_voom", "paired")
        before = {path.name: path.read_bytes() for path in folder.iterdir()}
        self.assertAnswered(folder, self.root / "a" / "new" / "folder")
        self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir()}, before)


# -------------------------------------------------------------------------------------------------
# Nothing of a request is run. The source of the runner is read for it; no R is needed.
# -------------------------------------------------------------------------------------------------

class TheRunnerRunsNothingThatARequestSends(unittest.TestCase):

    # Calls that turn a text into code, start another program, fetch from an address, install a
    # package or build a formula or a contrast from text.
    NOT_CALLED = ("eval", "evalq", "parse", "str2lang", "str2expression", "source", "sys.source", "system", "system2", "shell",
                  "pipe", "do.call", "match.fun", "get", "get0", "mget", "assign", "as.formula", "formula", "reformulate",
                  "makeContrasts", "fromJSON", "url", "download.file", "install.packages", "library", "require", "loadNamespace",
                  "setwd", "Sys.setenv", "file.remove", "file.copy", "file.rename")

    @classmethod
    def setUpClass(cls):
        lines = RUNNER.read_text().splitlines()
        cls.code = "\n".join(line for line in lines if not line.lstrip().startswith("#"))

    def test_the_lines_that_are_read_are_all_the_code(self):
        self.assertGreater(self.code.count("\n"), 150)
        self.assertNotIn("#", self.code)

    def test_no_call_turns_a_text_into_code_or_reaches_outside(self):
        for name in self.NOT_CALLED:
            with self.subTest(name=name):
                self.assertIsNone(re.search(r"(?<![A-Za-z0-9._])" + re.escape(name) + r"\s*\(", self.code))

    def test_the_formulas_are_the_three_that_are_written_in_the_file(self):
        formulas = re.findall(r"~[^,)\n]*", self.code)
        self.assertEqual(sorted(set(formula.strip() for formula in formulas)),
                         ["~ batch + condition", "~ condition", "~ subject + condition"])

    def test_the_files_it_writes_have_names_of_its_own(self):
        written = re.findall(r'file\.path\(output_folder, ([^)]*)\)', self.code)
        self.assertEqual(sorted(set(written)), ['"diagnostics.json"', '"refusal.json"', '"results.csv"', '"session_info.txt"', "OUTPUTS"])
        read = re.findall(r'file\.path\(folder, ([^)]*)\)', self.code)
        self.assertEqual(sorted(set(read)), ['"design.json"', "name"])
        self.assertEqual(re.findall(r'read_a_table\(input_folder, ([^)]*)\)', self.code), ['"counts.csv"', '"samples.csv"'])


if __name__ == "__main__":
    unittest.main()
