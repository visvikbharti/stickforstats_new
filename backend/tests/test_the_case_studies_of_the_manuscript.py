"""
The case studies of the manuscript: two in the main text, two in Additional file 1.

The correlation analysis of the wine data and the meta-analysis of intravenous magnesium stood in
the main text as Case Studies 2 and 3. They are Supplementary Case Studies 1 and 2 of Additional
file 1 now, whole, and the RNA-seq study, which was Case Study 4, is Case Study 2. Fig. 5 is Case
Study 1 alone, and the plot of the meta-analysis stands with its study.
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
        mentions = [self.read[max(0, found.start() - 120):found.end() + 400] for found in re.finditer(r"(?<!Supplementary )Case Study 2", self.read)]
        self.assertGreaterEqual(len(mentions), 5)
        for around in mentions:
            self.assertRegex(around, r"RNA-seq|GSE271517|per-gene|55 vs 36|55 versus 36|count models|patient of every sample")
            self.assertNotRegex(around, r"red wines|Spearman's rho = 0\.479")

    def test_no_sentence_counts_four_case_studies(self):
        for gone in ("all four cases", "four published biomedical datasets", "The first three cases", "the fourth case",
                     "generalizes across domains: a CRISPR"):
            self.assertNotIn(gone, self.read)
        self.assertIn("In both case studies of the main text (Table 6), and in the two of Additional file 1 (Table S1), Guardian flagged "
                      "a methodological issue.", self.read)
        self.assertIn("In the two case studies of the main text and the two of Additional file 1 the Guardian pipeline flagged a "
                      "methodological issue in every case", self.read)

    def test_one_sentence_names_the_two_studies_that_moved_and_says_where_they_are(self):
        sentence = ("Two further case studies are in Additional file 1 (section S1.6): Supplementary Case Study 1, the correlation of alcohol "
                    "content with an ordinal quality rating in 1,599 red wines of the UCI Wine Quality data [35], and Supplementary Case Study "
                    "2, a random-effects meta-analysis of 16 trials of intravenous magnesium after acute myocardial infarction, whose funnel "
                    "plot is asymmetric [32,38,39].")
        self.assertEqual(self.read.count(sentence), 1)
        # their own text is not in the main text any more
        for moved in ("Pearson r = 0.476", "Composite confidence score = 0.444", "Random-effects pooled odds ratio = 0.483",
                      "Egger's regression test (intercept", "LIMIT-2", "### Case Study 2: UCI Wine", "IV magnesium for acute MI ---"):
            self.assertNotIn(moved, self.read)
        self.assertIn("the 16-trial intravenous-magnesium dataset of Supplementary Case Study 2 (Additional file 1).", self.read)

    def test_the_references_of_the_two_studies_are_still_cited_in_the_main_text(self):
        for number, name in ((32, "Egger M"), (35, "Cortez P"), (38, "Sterne JAC"), (39, "Viechtbauer W")):
            self.assertRegex(self.text, rf"(?m)^{number}\. {name}")
            body = self.text[:self.text.index("## References")]
            self.assertRegex(body, rf"\[(?:[0-9]+,)*{number}(?:,[0-9]+)*\]", number)

    def test_table_6_holds_the_two_case_studies_of_the_main_text(self):
        self.assertIn("**Table 6. Summary of the findings of the two case studies.**", self.text)
        table = self.text[self.text.index("**Table 6. Summary of the findings of the two case studies.**"):]
        rows = [line for line in table.split("\n\n")[1].splitlines() if line.startswith("|")]
        self.assertEqual([row.split("|")[1].strip() for row in rows], ["Dataset", "---", "CRISPR strategies", "Synovial sarcoma RNA-seq [40]"])
        self.assertTrue(rows[3].startswith("| Synovial sarcoma RNA-seq [40] | Repeated units: 91 samples of 55 patients, 10 of them with both tissues |"), rows[3])

    def test_fig_5_is_case_study_1_alone(self):
        captions = re.findall(r"!\[\*\*Fig\. 5\. (.*?)\]\((figures/[^)]*)\)", self.text)
        self.assertEqual(len(captions), 1)
        caption, file = captions[0]
        self.assertTrue(caption.startswith("Case Study 1: every variant under all four editing modalities.** TOPSIS composite scores of 10 "
                                           "pathogenic variants"), caption[:120])
        self.assertIn("Each line joins the four scores of one variant.", caption)
        self.assertEqual(file, "figures/fig5_case_study_1.png")
        for gone in ("(A)", "(B)", "forest plot", "magnesium", "Egger", "Kruskal-Wallis", "Normality"):
            self.assertNotIn(gone, caption)
        self.assertTrue((PAPER / file).is_file())
        self.assertFalse((PAPER / "figures" / "fig5_case_studies.png").exists())
        # the figures of the main text keep their numbers
        self.assertEqual(re.findall(r"!\[\*\*Fig\. ([0-9]+)\.", self.text), ["1", "2", "3", "4", "5", "6", "7"])

    def test_it_says_that_additional_file_1_has_the_section_of_the_two_studies(self):
        self.assertIn("A single supporting document with seven sections", self.text)
        self.assertIn("(S1.6) Supplementary case studies --- the correlation analysis of the UCI Wine Quality data and the meta-analysis "
                      "of 16 trials of intravenous magnesium, each given in full (Supplementary Case Studies 1 and 2, Fig. S1, Table S1);", self.text)


class AdditionalFile1(unittest.TestCase):

    def setUp(self):
        self.text = read("additional_file_1.md")
        self.assertEqual(self.text.count("## S1.6 Supplementary case studies\n"), 1)
        self.section = self.text[self.text.index("## S1.6 Supplementary case studies\n"):self.text.index("## S1.7 ")]

    def test_the_two_studies_stand_in_section_s1_6_under_their_new_numbers(self):
        self.assertEqual(re.findall(r"^### (Supplementary Case Study [0-9]): ([^\n]*)$", self.section, re.M),
                         [("Supplementary Case Study 1", "UCI Wine Quality --- Correlation assumptions"),
                          ("Supplementary Case Study 2", "IV magnesium for acute MI --- Funnel-plot asymmetry")])
        self.assertEqual(re.findall(r"^## (S1\.[0-9]+) ", self.text, re.M), ["S1.1", "S1.2", "S1.3", "S1.4", "S1.5", "S1.6", "S1.7"])
        self.assertNotRegex(without_marks(self.section).replace("as Case Studies 2 and 3", ""), r"(?<!Supplementary )Case Stud(?:y|ies) [0-9]")

    def test_they_are_moved_whole(self):
        # Every paragraph that the main text of the commit before the move held under the two headings is here, word for word,
        # but for the citations, which this file writes out.
        for paragraph in (
                "We examined the correlation between alcohol content and quality rating (ordinal scale 3--9) in 1,599 red wines.",
                "**Traditional approach:** Pearson r = 0.476, p = 2.83e-91.",
                "Guardian recommended Spearman's rho for ordinal data. Spearman's rho = 0.479, p < 0.001---the correlation remains significant, "
                "but Spearman's is the appropriate measure for ordinal data.",
                "collated by Egger and colleagues (Egger et al. 1997; Sterne and Egger 2001; Viechtbauer 2010) --- the canonical pedagogical "
                "example for funnel-plot asymmetry.",
                "**Traditional approach:** Random-effects pooled odds ratio = 0.483, 95% CI [0.329, 0.710], I² = 68.1%, Q = 47.06 (df = 15, "
                "p < 0.001)",
                "restricting the pool to the four largest trials gives OR 0.896, 95% CI [0.646, 1.243], p = 0.51, and the largest single trial "
                "(ISIS-4) shows essentially no effect (log OR = 0.06).",
                "This case study illustrates Guardian's role in surfacing limit-bias issues *before* a researcher publishes a pooled estimate "
                "that subsequent large trials may overturn."):
            self.assertEqual(self.section.count(paragraph), 1, paragraph[:60])
        self.assertEqual(len(re.findall(r"^\*\*(?:Traditional approach|Guardian findings):\*\*", self.section, re.M)), 4)

    def test_the_plot_and_the_two_rows_of_the_summary_went_with_them(self):
        captions = re.findall(r"!\[\*\*Fig\. S1\. (.*?)\]\((figures/[^)]*)\)", self.section)
        self.assertEqual(len(captions), 1)
        caption, file = captions[0]
        self.assertEqual(file, "figures/figS1_iv_magnesium_forest.png")
        self.assertTrue((PAPER / file).is_file())
        self.assertIn("the diamond shows the pooled estimate (OR = 0.483, 95% CI [0.329, 0.710])", caption)
        self.assertIn("Egger's test finds funnel-plot asymmetry", caption)
        self.assertNotIn("ublication bias", caption)
        table = self.section[self.section.index("**Table S1. Summary of the findings of the two supplementary case studies.**"):]
        rows = [line for line in table.split("\n\n")[1].splitlines() if line.startswith("|")]
        self.assertEqual(rows[2:], ["| Wine | Non-normality (ordinal) | Inappropriate r | Spearman's rho |",
                                    "| IV magnesium meta-analysis | Funnel-plot asymmetry (Egger p < 0.001) | A pooled effect that the largest "
                                    "trials do not show | Sensitivity analysis |"])

    def test_it_cites_by_author_and_year_and_lists_the_three_references(self):
        self.assertNotRegex(self.section, r"\[[0-9]+(?:,[0-9]+)*\](?!\()")
        references = self.text[self.text.index("## References cited in this Additional file"):]
        main = read("manuscript.md")
        for number in (32, 38, 39):
            entry = [line for line in main.splitlines() if line.startswith(f"{number}. ")][0][4:]
            self.assertIn(" ".join(entry.split()), " ".join(references.split()))
        first_words = [block.split()[0] for block in references.split("\n\n")[1:] if block.strip()]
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
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["fig5_case_study_1.pdf", "fig5_case_study_1.png"])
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
