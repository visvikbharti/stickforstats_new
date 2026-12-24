"""
The case studies of the manuscript: two, both in the main text.

The correlation analysis of the wine data and the meta-analysis of intravenous magnesium stood in
the main text of the submitted version as Case Studies 2 and 3. Neither is in the article any more,
in the main text or in Additional file 1: the meta-analysis left when the article was narrowed to
Guardian, and the correlation of the wine data left with its section of Additional file 1. The
RNA-seq study, which was Case Study 4, is Case Study 2, and Fig. 3 is Case Study 1 alone. The wine
data remain a dataset of the numerical validation.
"""

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
FIGURES = ROOT / "paper" / "plos_compbio" / "figures" / "generate_figures.py"
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)


def read(name):
    return (PAPER / name).read_text(encoding="utf-8")


def without_marks(text):
    """The text as a reader of the article sees it: without the notes to the author."""
    return MARK.sub("", text)


class TheMainText(unittest.TestCase):

    def setUp(self):
        self.text = read("manuscript.md")
        self.read = without_marks(self.text)

    def test_it_has_two_case_studies_and_they_are_numbered_1_and_2(self):
        headings = re.findall(r"^### (Case Study [^\n]*)$", self.text, re.M)
        self.assertEqual([heading.split(":")[0] for heading in headings], ["Case Study 1", "Case Study 2"])
        self.assertTrue(headings[0].startswith("Case Study 1: CRISPR genome editing strategy comparison"))
        self.assertTrue(headings[1].startswith("Case Study 2: Synovial sarcoma RNA-seq"))
        self.assertEqual(re.findall(r"Case Stud(?:y|ies) (?:[3-9]|[1-9][0-9])", self.text), [])

    def test_every_mention_of_case_study_2_is_of_the_rna_seq_study(self):
        mentions = [self.read[max(0, found.start() - 30):found.end() + 400] for found in re.finditer(r"(?<!Supplementary )Case Study 2", self.read)]
        self.assertGreaterEqual(len(mentions), 5)
        for around in mentions:
            self.assertRegex(around, r"RNA-seq|GSE271517|per-gene|55 vs 36|55 versus 36|count models|patient of every sample|four analyses")
            self.assertNotRegex(around, r"red wines|Spearman's rho = 0\.479")

    def test_no_sentence_counts_four_case_studies(self):
        for gone in ("all four cases", "four published biomedical datasets", "The first three cases", "the fourth case",
                     "generalizes across domains: a CRISPR"):
            self.assertNotIn(gone, self.read)
        self.assertIn("In both case studies of the main text (Table 6) the issue was the unit of analysis, and Guardian acted on it once the unit was declared.", self.read)
        # no supplementary case study is left, and no sentence counts one
        for gone in ("the two of Additional file 1", "and the two of Additional file 1", "four case studies", "and in the one of Additional file 1",
                     "(Table S1), Guardian flagged"):
            self.assertNotIn(gone, self.read)

    def test_no_sentence_names_a_further_case_study(self):
        # the correlation of the wine data was a supplementary case study until its section left Additional file 1
        for gone in ("One further case study is in Additional file 1", "1,599 red wines", "Supplementary Case Study", "supplementary case study"):
            self.assertNotIn(gone, self.read, gone)
        # the meta-analysis of the magnesium trials showed another part of the platform, and it left the article
        for gone in ("magnesium", "meta-analysis of 16 trials", "funnel plot", "Supplementary Case Study 2"):
            self.assertNotIn(gone, self.read)
        # their own text is not in the main text any more
        for moved in ("Pearson r = 0.476", "Composite confidence score = 0.444", "Random-effects pooled odds ratio = 0.483",
                      "Egger's regression test (intercept", "LIMIT-2", "### Case Study 2: UCI Wine", "IV magnesium for acute MI ---"):
            self.assertNotIn(moved, self.read)

    def test_the_reference_of_the_wine_data_stays_because_the_validation_table_cites_it(self):
        references = self.text[self.text.index("## References"):]
        body = self.read[:self.read.index("## References")]
        self.assertRegex(references, r"(?m)^41\. Cortez P")
        cited = [line for line in body.splitlines() if re.search(r"\[(?:[0-9]+, ?)*41(?:, ?[0-9]+)*\]", line)]
        self.assertTrue(cited)
        table_3 = body[body.index("**Table 3."):body.index("**Table 4.")]
        self.assertRegex(table_3, r"\[(?:[0-9]+, ?)*41(?:, ?[0-9]+)*\]")
        self.assertIn("UCI Wine Quality (https://archive.ics.uci.edu/dataset/186/wine+quality)", self.read)
        for name in ("Egger M", "Sterne JAC", "Viechtbauer W"):
            self.assertNotRegex(references, rf"(?m)^[0-9]+\. {name}", name)

    def test_table_6_holds_the_two_case_studies_of_the_main_text(self):
        self.assertIn("**Table 6. Summary of the findings of the two case studies.**", self.text)
        table = self.text[self.text.index("**Table 6. Summary of the findings of the two case studies.**"):]
        rows = [line for line in table.split("\n\n")[1].splitlines() if line.startswith("|")]
        self.assertEqual([row.split("|")[1].strip() for row in rows], ["Dataset", "---", "CRISPR strategies", "Synovial sarcoma RNA-seq [42]"])
        self.assertTrue(rows[3].startswith("| Synovial sarcoma RNA-seq [42] | Repeated units: 91 samples of 55 patients, 10 of them with both tissues |"), rows[3])

    def test_fig_5_is_case_study_1_alone(self):
        captions = re.findall(r"!\[\*\*Fig\. 3\. (.*?)\]\((figures/[^)]*)\)", self.text)
        self.assertEqual(len(captions), 1)
        caption, file = captions[0]
        self.assertTrue(caption.startswith("Case Study 1: every variant under all four editing modalities.** TOPSIS composite scores of 10 "
                                           "pathogenic variants"), caption[:120])
        self.assertIn("Each line joins the four scores of one variant.", caption)
        self.assertEqual(file, "figures/Fig3.png")
        for gone in ("(A)", "(B)", "forest plot", "magnesium", "Egger", "Kruskal-Wallis", "Normality"):
            self.assertNotIn(gone, caption)
        self.assertTrue((PAPER / file).is_file())
        self.assertFalse((PAPER / "figures" / "fig5_case_studies.png").exists())
        # the three figures of the narrowed article, in their order (the workflow, the panel, Case Study 1)
        self.assertEqual(re.findall(r"!\[\*\*Fig\. ([0-9]+)\.", self.text), ["1", "2", "3"])

    def test_it_says_that_additional_file_1_has_six_sections_and_none_of_them_is_a_case_study(self):
        self.assertIn("A single supporting document with six sections", self.read)
        self.assertIn("(S1.6) A worked genomics example: the RNA-seq study of Case Study 2 from its GEO accession", self.read)
        self.assertNotIn("(S1.7)", self.read)
        self.assertNotIn("A supplementary case study", self.read)


class AdditionalFile1(unittest.TestCase):

    def setUp(self):
        self.text = read("additional_file_1.md")
        self.read = without_marks(self.text)

    def test_it_has_six_sections_and_the_worked_example_is_the_sixth(self):
        self.assertEqual(re.findall(r"^## (S1\.[0-9]+) ", self.text, re.M), ["S1.1", "S1.2", "S1.3", "S1.4", "S1.5", "S1.6"])
        self.assertEqual(self.text.count("## S1.6 A worked genomics example: from a GEO accession to the exported script\n"), 1)
        self.assertNotIn("S1.7", self.read)

    def test_the_supplementary_case_study_left_with_its_table(self):
        for gone in ("## S1.6 Supplementary case study", "Supplementary Case Study", "UCI Wine Quality", "1,599 red wines",
                     "Pearson r = 0.476", "Spearman's rho = 0.479", "Summary of the findings of the supplementary case study",
                     "| Wine | Non-normality (ordinal) | Inappropriate r | Spearman's rho |",
                     "collated by Egger and colleagues", "Random-effects pooled odds ratio", "ISIS-4", "magnesium", "Fig. S1"):
            self.assertNotIn(gone, self.read, gone)
        self.assertEqual(re.findall(r"!\[\*\*Fig\. S1\. (.*?)\]\((figures/[^)]*)\)", self.text), [])
        # the one table of the file is the table of the two runs, and it is Table S1
        self.assertEqual(re.findall(r"\*\*Table (S[0-9]+)\. ", self.read), ["S1"])
        self.assertIn("**Table S1. The first run and the run of the article.**", self.read)
        self.assertNotIn("Table S2", self.read)

    def test_the_provenance_speaks_of_the_worked_example_alone(self):
        flat = " ".join(self.read.split())
        self.assertIn("S1.6 is the output of `paper/replication/case_study_4/worked_example.py` against a local server", flat)
        self.assertNotIn("holds one supplementary case study", flat)

    def test_it_names_the_reference_of_the_rna_seq_study_by_its_number_in_the_main_text(self):
        main = read("manuscript.md")
        references = main[main.index("## References"):]
        number = re.search(r"(?m)^([0-9]+)\. Chen Y, Su Y, ", references).group(1)
        self.assertEqual(number, "42")
        self.assertIn(f"Chen et al. 2024 is reference {number} of the main text.", self.read)

    def test_it_cites_by_author_and_year_and_the_references_of_the_studies_that_left_are_gone(self):
        references = self.text[self.text.index("## References cited in this Additional file"):]
        for name in ("Egger M", "Sterne JAC", "Viechtbauer W", "Cortez"):
            self.assertNotIn(name, references)
        first_words = [block.split()[0] for block in references.split("\n\n")[1:] if block.strip()]
        self.assertEqual(first_words, ["Box", "Lumley", "R"])
        self.assertEqual(first_words, sorted(first_words, key=str.lower))


def the_figure_script():
    spec = importlib.util.spec_from_file_location("generate_figures", FIGURES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    import matplotlib  # noqa: F401  (the figure script needs it; the server does not)
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


@unittest.skipUnless(HAS_MATPLOTLIB, "matplotlib is not installed here")
class TheTwoPlots(unittest.TestCase):

    def test_fig_5_draws_one_line_for_every_variant_from_the_scores_of_the_study(self):
        script = the_figure_script()
        with open(ROOT / "paper" / "replication" / "data" / "crispr_topsis_scores.json", encoding="utf-8") as handle:
            scores = json.load(handle)
        with tempfile.TemporaryDirectory() as folder:
            drawn = script.fig5_case_study_1(folder)
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["Fig3.pdf", "Fig3.png"])
        self.assertEqual(len(drawn), 10)
        self.assertEqual(script.MODALITIES, ["ABE", "PE", "HDR_SSODN", "HDR_CSSDNA"])
        for variant, line in drawn.items():
            self.assertEqual(line, [row["topsis_score"] for modality in script.MODALITIES for row in scores
                                    if row["variant_id"] == variant and row["modality"] == modality])
            # every variant orders the four modalities alike, as the caption says
            self.assertEqual(line, sorted(line, reverse=True))

    def test_the_plot_of_the_meta_analysis_draws_the_16_trials_and_the_pooled_estimate_of_the_caption(self):
        script = the_figure_script()
        with tempfile.TemporaryDirectory() as folder:
            drawn = script.figS1_iv_magnesium_forest(folder)
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["figS1_iv_magnesium_forest.pdf", "figS1_iv_magnesium_forest.png"])
        self.assertEqual(drawn["trials"], 16)
        self.assertEqual((f"{drawn['pooled_odds_ratio']:.3f}", f"{drawn['interval'][0]:.3f}", f"{drawn['interval'][1]:.3f}"), ("0.483", "0.329", "0.710"))

    def test_neither_plot_carries_a_box_with_a_test(self):
        source = FIGURES.read_text(encoding="utf-8")
        both = source[source.index("def scores_by_variant"):source.index("# Figure 5: Validation & Platform Comparison")]
        for gone in ("annotate(", "Kruskal", "Publication bias", "Normality WARNING", "set_title("):
            self.assertNotIn(gone, both)
        self.assertNotIn("def fig3_case_studies", source)
