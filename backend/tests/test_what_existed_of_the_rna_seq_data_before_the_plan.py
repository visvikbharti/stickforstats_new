"""Case Study 2: the article and a note under the plan say what was known of the data when the plan was written.

The plan of 14 December 2026 fixes four analyses "before any was run", and its text says "No analysis had been run".
That is true of the four analyses of the plan. The repository then held three earlier analyses of the same series,
and the authors knew their results. The article now says so in two sentences and a dated note under the plan lists
them. Here the counts of both are read again from the stored files, which stay in the folder.
"""
import csv
import json
import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "paper" / "replication" / "case_study_4"
OUTPUTS = STUDY / "outputs"
PLAN = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
MANUSCRIPT = re.sub(r"<!--.*?-->", "", (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8"), flags=re.S)


def called(path, column):
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    def below(value):
        try:
            return float(value) < 0.05
        except ValueError:
            return False
    return sum(below(row[column]) for row in rows), len(rows)


class WhatExistedBeforeThePlanTest(SimpleTestCase):
    def setUp(self):
        self.note = PLAN[PLAN.index("## A note added on 23 December 2026: what existed of these data before the plan"):]
        self.sizes = json.loads((OUTPUTS / "threeway" / "E_threeway_metrics.json").read_text(encoding="utf-8"))["set_sizes"]

    def test_the_counts_of_the_note_are_those_of_the_stored_files(self):
        self.assertEqual(called(OUTPUTS / "C_full_deseq2_results.csv", "padj"), (1781, 27221))
        self.assertIn("| all 91 | the tissue alone | pyDESeq2 | 1,781 of 27,221 kept |", self.note)
        sensitivity = (OUTPUTS / "C_patient_level_sensitivity.md").read_text(encoding="utf-8")
        self.assertIn("Significant genes at padj < 0.05: **704**", sensitivity)
        self.assertIn("49 Primary_tumor + 6 Metastasis (n = 55 patients total)", sensitivity)
        self.assertIn("| 55, one from each patient (the primary tumour where a patient gave both) | the tissue alone | pyDESeq2 | 704 |", self.note)
        self.assertEqual(called(OUTPUTS / "D_guardian_vs_naive.csv", "adjusted_p_value")[0], 1411)
        self.assertEqual(called(OUTPUTS / "D_guardian_vs_naive.csv", "naive_adjusted_p")[0], 1006)
        self.assertIn("| 1,411 and 1,006 |", self.note)
        self.assertEqual((self.sizes["DESeq2"], self.sizes["edgeR"], self.sizes["limma_voom"]), (1782, 2506, 964))
        self.assertIn("| DESeq2, edgeR and limma-voom in R | 1,782, 2,506 and 964 |", self.note)

    def test_the_three_count_models_of_june_had_no_patient_in_their_design(self):
        script = (STUDY / "code" / "threeway" / "phase_e_countglm.R").read_text(encoding="utf-8")
        self.assertIn("design = ~ tumor_type)", script)
        self.assertIn("design <- model.matrix(~ grp)", script)
        for word in ("duplicateCorrelation", "patient", "block"):
            self.assertNotIn(word, script, word)
        self.assertIn("limma-voom had been run on the 91 samples of B without the block.", self.note)

    def test_the_text_of_the_plan_stands_above_the_note_and_the_earlier_files_stay(self):
        self.assertTrue(PLAN.startswith("# The RNA-seq study (GSE271517) by four count-model analyses: the analysis plan\n\n"
                                        "This plan was fixed on 14 December 2026 at 15:10 IST, before any of its four analyses was run"))
        self.assertEqual(PLAN.count("## A note added"), 5)
        self.assertIn("The plan above is unchanged.", self.note)
        for kept in ("C_full_deseq2_results.csv", "C_patient_level_sensitivity.md", "D_guardian_vs_naive.csv", "threeway/deseq2_results.csv",
                     "threeway/edger_results.csv", "threeway/limmavoom_results.csv", "threeway/E_threeway_metrics.json"):
            self.assertTrue((OUTPUTS / kept).is_file(), kept)
        self.assertTrue((STUDY / "AUDIT_LOG_2026-05-07_case-study-4-rnaseq-guardian.md").is_file())

    def test_the_article_says_what_was_known_in_the_numbers_of_the_note(self):
        self.assertIn("The plan was not written without knowledge of these data: the repository then held the per-gene tests of version 1.2.0 on all "
                      "91 samples, which the submitted version reported, three count models on the same 91 samples with the tissue as the only factor "
                      "(DESeq2, edgeR and limma-voom, which called 1,782, 2,506 and 964 genes), and DESeq2 on one sample from each of the 55 patients "
                      "(704 genes), and we knew these results; none of the four analyses of the plan had been run in its samples, its design and its "
                      "engine.", MANUSCRIPT)
        self.assertIn("for its topic and because it gives at least 20 samples to each group.", MANUSCRIPT)
        log = (STUDY / "AUDIT_LOG_2026-05-07_case-study-4-rnaseq-guardian.md").read_text(encoding="utf-8")
        self.assertIn("n≥20-per-group selection criterion was the", " ".join(log.split()))

    def test_the_limit_on_the_patient_with_nine_samples_says_what_the_design_check_does(self):
        self.assertIn("are treated as replicates of each other; Guardian's design check passes this design, and it does not assess whether several "
                      "tumours of one patient and tissue are independent given the patient.", MANUSCRIPT)
