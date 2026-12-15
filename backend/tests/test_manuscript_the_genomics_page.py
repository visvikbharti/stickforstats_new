"""
The manuscript on the genomics page.

The paragraph on the genomics module says what the page does now: it fits count models, and no gene
is tested by a test of its own (``tests/test_the_per_gene_test_left_the_server.py`` holds that the
per-gene test is gone from the application). The benchmark of the per-gene cascade and Fig. 7 are as
they were, under one mark that names the open question.
"""

import hashlib
import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "frontend" / "src"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)
# The paragraph of the results on the benchmark, its paragraph in Implementation, the caption of Fig. 7 and the limitation, as
# they stood before the per-gene test left the server: the first sixteen digits of the SHA-256 of each, without its mark.
THE_TEXTS_OF_THE_BENCHMARK = {"results": "007babc5506b5858", "implementation": "83536ba5f9b6aaad", "caption": "5917fd3d7531b033",
                              "limitation": "af3690fa4d303d6c"}


class TheManuscriptOnTheGenomicsPage(SimpleTestCase):
    """The paragraph on the genomics module says what the page does now. The benchmark of the per-gene cascade and Fig. 7 are as
    they were, under one mark that names the open question."""

    def setUp(self):
        self.marked = MANUSCRIPT.read_text(encoding="utf-8")
        self.text = MARK.sub("", self.marked)
        self.paragraphs = self.text.split("\n\n")

    def the_paragraph(self, beginning):
        found = [paragraph for paragraph in self.paragraphs if paragraph.lstrip().startswith(beginning)]
        self.assertEqual(len(found), 1, beginning)
        return found[0]

    def test_the_paragraph_on_the_module_says_what_the_page_does(self):
        paragraph = self.the_paragraph("The genomics module fits count models to raw RNA-seq counts, and no gene is tested by a test of its own.")
        workflow = self.text[self.text.index("### Genomics differential expression workflow\n"):self.text.index("### Validation methodology\n")]
        self.assertTrue(workflow.split("\n\n")[1] == paragraph, "it is the first paragraph under its heading")
        page = (CLIENT / "pages" / "GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")
        from core.guardian import design_check

        # two files, and what the user declares
        self.assertIn("the user gives two files, the count table and the sample sheet", paragraph)
        for field in ("form.append('counts'", "form.append('samples'", "form.append('sample_column'", "form.append('condition_column'",
                      "form.append('subject_column'", "form.append('declared_independent'", "form.append('level'", "form.append('against'",
                      "form.append('batch_column'"):
            self.assertIn(field, page)
        self.assertIn("which column of the sheet names the sample, which the condition and which the subject (or that every sample is another "
                      "subject), which two conditions are compared, and, if there is one, which column names the batch.", paragraph)
        # every choice is empty when the sheet has been read, and then the two columns that bear the route's own names are taken
        self.assertIn("A column of the sheet that is named `sample` or `condition` is taken as such, and nothing else is guessed: no column "
                      "is taken as the subject, and neither statement about the subjects is ticked for the user.", paragraph)
        self.assertIn("setSampleColumn(''); setConditionColumn(''); setLevel(''); setAgainst(''); setUnit(''); setSubjectColumn(''); "
                      "setBatchColumn(''); setDesign('');", page)
        self.assertEqual(re.findall(r"if \(read\.columns\.includes\('(\w+)'\)\) set(\w+)\('(\w+)'\);", page),
                         [("sample", "SampleColumn", "sample"), ("condition", "ConditionColumn", "condition")])
        self.assertEqual(len(re.findall(r"\bset(?:Unit|SubjectColumn|BatchColumn|Design|Level|Against)\('[^']", page)), 0)
        # the design check before any model, with its five checks
        self.assertIn("Before any model is fitted the page shows Guardian's design check, with the outcome of each of its five checks.", paragraph)
        self.assertEqual(len(design_check.CHECKS), 5)
        self.assertIn('data-testid="design-check"', page)
        self.assertIn("where two designs fit the sheet the page offers both and the user names one", paragraph)
        self.assertIn('data-testid="offered-designs"', page)
        # the results and the downloads
        shown = int(re.search(r"export const SHOWN_AT_MOST = (\d+);", page).group(1))
        self.assertIn(f"the results (the {shown} genes with the smallest adjusted p-values on the page, all genes in a file)", paragraph)
        self.assertIn("the R script of the analysis, the sample sheet as the script reads it, the results and the versions can be downloaded",
                      paragraph)
        for button in ("Download the script (", "Download the sample sheet (", "Download the results (results.csv)",
                       "Download the versions (session_info.txt)"):
            self.assertIn(button, page)
        self.assertEqual(len(re.findall(r">\s*Download the ", page)), 4)
        # the per-gene test of the first version
        self.assertIn("The per-gene test of the first version is no part of the platform any more: it chose a test for each gene from that "
                      "gene's own Shapiro-Wilk and Levene tests, and took no information about which samples came from the same subject. What "
                      "became of its calls for the RNA-seq study is reported in Case Study 2.", paragraph)
        self.assertIn("**What became of the calls of the first version.**", self.text)

    def test_what_the_manuscript_no_longer_says_of_the_module(self):
        for gone in ("The genomics module performs per-gene differential expression analysis", "cascaded 98% of genes",
                     "the genomics service has a second route", "which fits a count model in place of a test for every gene",
                     "the genomics differential expression module performs per-gene Guardian validation", "the standard genomics workflow",
                     "The module generates volcano plot data"):
            self.assertNotIn(gone, self.text)
        self.assertIn("**Count models for RNA-seq counts.** For a table of raw counts the genomics service fits a count model: edgeR (a "
                      "quasi-likelihood negative binomial generalized linear model) [52], DESeq2 [53] or limma-voom [54].", self.text)

    def test_the_discussion_names_the_genomics_page_as_it_is(self):
        paragraph = self.the_paragraph("The platform is particularly relevant to computational biology for several reasons.")
        self.assertIn("Second, the genomics page fits count models to raw RNA-seq counts (edgeR, DESeq2 or limma-voom) with the design that "
                      "follows from what the user declares about the samples: Guardian checks the design before any model is fitted, and says "
                      "that the model itself is not assessed. Third,", paragraph)
        from core.services.genomics import count_models

        self.assertEqual(count_models.ENGINES, ("edger_ql", "deseq2", "limma_voom"))

    def test_the_benchmark_and_fig_7_are_as_they_were_under_one_mark_that_names_the_open_question(self):
        marks = [mark for mark in MARK.findall(self.marked) if "AN OPEN QUESTION" in mark]
        self.assertEqual(len(marks), 1)
        mark = marks[0]
        for needed in ("this paragraph and Fig. 7 are as they were", "the benchmark of the per-gene cascade of version 1.2.0, which version 1.3.0 "
                       "no longer has", "the scripts of the benchmark need the per-gene service of version 1.2.0",
                       'the paragraph "Calibration benchmark" in Implementation', 'the limitation "Calibration of the cascade"',
                       "the sentence of the conclusions on the controlled benchmark", "is not decided"):
            self.assertIn(needed, mark)
        # the mark stands at the head of the paragraph of the results, and the texts that it names are in the manuscript
        self.assertIn(mark.rstrip("\n") + "The case studies show that Guardian's rerouting *changes* analytical decisions", self.marked)
        self.assertIn("\n### Calibration benchmark\n", self.text)
        self.assertIn("*Calibration of the cascade:*", self.text)
        self.assertIn("![**Fig. 7. Calibration of the Guardian cascade under known ground truth.**", self.text)
        # as they were: the four texts, by their checksums at the commit before this one
        self.assertEqual({name: hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] for name, text in self.the_texts_of_the_benchmark().items()},
                         THE_TEXTS_OF_THE_BENCHMARK)

    def the_texts_of_the_benchmark(self):
        results = self.the_paragraph("The case studies show that Guardian's rerouting *changes* analytical decisions")
        implementation = self.the_paragraph("To test whether the assumption-driven cascade improves inferential calibration")
        caption = self.the_paragraph("![**Fig. 7. Calibration of the Guardian cascade under known ground truth.**")
        limitations = self.the_paragraph("We acknowledge several limitations.")
        limitation = limitations[limitations.index("*Calibration of the cascade:*"):]
        limitation = limitation[:limitation.index(" *", 5)] if " *" in limitation[5:] else limitation
        return {"results": results, "implementation": implementation, "caption": caption, "limitation": limitation}
