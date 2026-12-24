"""
The manuscript on the genomics page.

The paragraph on the genomics module says what the page does now: it fits count models, and no gene
is tested by a test of its own (``tests/test_the_per_gene_test_left_the_server.py`` holds that the
per-gene test is gone from the application). The benchmark of the per-gene cascade of version 1.2.0
and Fig. 7 are gone from the manuscript.
"""

import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "frontend" / "src"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)


class TheManuscriptOnTheGenomicsPage(SimpleTestCase):
    """The paragraph on the genomics module says what the page does now. The benchmark of the per-gene cascade and Fig. 7 are
    gone."""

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
        # the per-gene test of version 1.2.0
        self.assertIn("The per-gene test of version 1.2.0 is no part of the platform any more: it chose a test for each gene from that "
                      "gene's own Shapiro-Wilk and Levene tests, and took no information about which samples came from the same subject. What "
                      "became of its calls for the RNA-seq study is reported in Case Study 2.", paragraph)
        self.assertIn("**What became of the calls of version 1.2.0.**", self.text)

    def test_what_the_manuscript_no_longer_says_of_the_module(self):
        for gone in ("The genomics module performs per-gene differential expression analysis", "cascaded 98% of genes",
                     "the genomics service has a second route", "which fits a count model in place of a test for every gene",
                     "the genomics differential expression module performs per-gene Guardian validation", "the standard genomics workflow",
                     "The module generates volcano plot data"):
            self.assertNotIn(gone, self.text)
        self.assertIn("**Count models for RNA-seq counts.** For a table of raw counts the genomics service fits a model with one of three engines. "
                      "edgeR [33, 34] and DESeq2 [35] fit negative binomial generalized linear models,", self.text)

    def test_the_discussion_names_the_genomics_page_as_it_is(self):
        paragraph = self.the_paragraph("The platform is particularly relevant to computational biology for two reasons.")
        self.assertTrue(paragraph.endswith(
            "Second, the genomics page fits count models to raw RNA-seq counts (edgeR, DESeq2 or limma-voom) with the design that "
            "follows from what the user declares about the samples: Guardian checks the design before any model is fitted, and says "
            "that the model itself is not assessed."), paragraph[-160:])
        # the third and the fourth reason spoke of other parts of the platform, and left with the narrowing of the article
        for gone in ("Third,", "Fourth,", "multiple-testing module", "manuscript review"):
            self.assertNotIn(gone, paragraph)
        from core.services.genomics import count_models

        self.assertEqual(count_models.ENGINES, ("edger_ql", "deseq2", "limma_voom"))

    def test_the_benchmark_of_the_per_gene_cascade_is_gone_from_the_manuscript(self):
        """Fig. 7, the two paragraphs of the benchmark, its limitation and its sentences in the conclusions measured the per-gene
        cascade of version 1.2.0. This version chooses no test by a preliminary test and tests no gene by a test of its own."""
        for gone in ("Fig. 7", "fig7_calibration", "### Calibration benchmark", "### Calibration of the assumption-driven cascade",
                     "*Calibration of the cascade:*", "controlled benchmark", "always-Welch", "ablation of the assumption gate",
                     "variance-aware", "calibration_partA_continuous.py", "calibration_partB_countglm.py", "AN OPEN QUESTION"):
            self.assertNotIn(gone, self.marked, gone)
        self.assertEqual(re.findall(r"!\[\*\*Fig\. ([0-9]+)\.", self.text)[-1], str(len(re.findall(r"!\[\*\*Fig\. ([0-9]+)\.", self.text))))
        figures = sorted(path.name for path in (ROOT / "paper" / "bmc_bioinformatics" / "figures").iterdir())
        self.assertEqual([name for name in figures if "fig7" in name or "calibration" in name], [])
        # the sentence of the Background that quoted a number of the benchmark ends at its reference
        self.assertIn("particularly when it coincides with unequal group sizes [3]. ", self.text)
        self.assertNotIn("55-versus-36", self.text)
        # the limitations and the conclusions end without it
        limitations = self.text[self.text.index("### Limitations\n"):self.text.index("## Conclusions\n")]      # a paragraph for each limit
        self.assertTrue(limitations.rstrip().endswith("or how often an analysis that it lets pass is right."))
        self.assertNotIn("calibration gap", limitations)                   # a sentence that pointed to the limitation which left
        conclusions = self.the_paragraph("Guardian checks the assumptions of a requested test before the test is run")
        self.assertNotIn("benchmark", conclusions)
        self.assertNotIn("Reported honestly", conclusions)
        # where the passage gives the calls of version 1.2.0 it names their source
        self.assertIn("**What became of the calls of version 1.2.0.** The per-gene analysis of version 1.2.0 called 1,411 genes, and the t-test on "
                      "every gene called 1,006. Both lists are those of that version; they are kept with the replication package, and the script "
                      "that made them is in the archive of that version.", self.text)
        self.assertIn("The per-gene analysis of version 1.2.0 of the platform (archived, DOI 10.5281/zenodo.21797621) compared", self.text)
        # the DOI of that version is the one that the script of the release knows as the DOI of version 1.2.0 (CITATION.cff names the
        # version of the code alone)
        release = (ROOT / "scripts" / "enter_the_release.py").read_text(encoding="utf-8")
        self.assertIn('"10.5281/zenodo.21797621": "1.2.0"', release)
