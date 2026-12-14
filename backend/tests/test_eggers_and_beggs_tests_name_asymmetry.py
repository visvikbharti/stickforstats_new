"""
Egger's and Begg's tests detect funnel-plot asymmetry; their interpretation does not call it
publication bias.

The server answered "Strong evidence of publication bias (p < 0.01)" for a significant Egger
test, and the funnel plot of the site said "Both tests suggest publication bias may be present".
A test of asymmetry shows small-study effects. Publication bias is one cause of them;
heterogeneity between the studies, differences in their methods or quality, and chance are
others. The interpretation now names what was found and lists the causes.
"""

import csv
import json
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from core import meta_analysis
from core.meta_analysis import CAUSES_OF_ASYMMETRY, NO_ASYMMETRY, get_meta_analysis_engine

ROOT = Path(__file__).resolve().parents[2]
with open(ROOT / "paper" / "replication" / "data" / "iv_magnesium_meta_analysis.csv", newline="", encoding="utf-8") as handle:
    MAGNESIUM = [{"study_name": row["author"], "effect_size": float(row["log_or"]), "standard_error": float(row["se"])}
                 for row in csv.DictReader(handle)]
PAGES = (ROOT / "frontend" / "src" / "components" / "meta-analysis" / "FunnelPlot.jsx",
         ROOT / "frontend" / "src" / "components" / "EffectSizes" / "EffectSizeComparison.jsx")


class TheInterpretationOfTheTwoTests(SimpleTestCase):

    def setUp(self):
        self.engine = get_meta_analysis_engine()

    def test_the_causes_that_are_listed(self):
        self.assertEqual(CAUSES_OF_ASYMMETRY, "Publication bias is one possible cause; heterogeneity between the studies, "
                                              "differences in their methods or their quality, and chance are others.")
        self.assertEqual(NO_ASYMMETRY, "No significant funnel-plot asymmetry. This is not evidence that publication bias is absent.")

    def test_eggers_test_at_each_level(self):
        expected = {
            0.0001: "Strong evidence of funnel-plot asymmetry (small-study effects), p < 0.01. " + CAUSES_OF_ASYMMETRY,
            0.0099: "Strong evidence of funnel-plot asymmetry (small-study effects), p < 0.01. " + CAUSES_OF_ASYMMETRY,
            0.01: "Evidence of funnel-plot asymmetry (small-study effects), p < 0.05. " + CAUSES_OF_ASYMMETRY,
            0.0499: "Evidence of funnel-plot asymmetry (small-study effects), p < 0.05. " + CAUSES_OF_ASYMMETRY,
            0.05: "Weak evidence of funnel-plot asymmetry (small-study effects), p < 0.10. " + CAUSES_OF_ASYMMETRY,
            0.0999: "Weak evidence of funnel-plot asymmetry (small-study effects), p < 0.10. " + CAUSES_OF_ASYMMETRY,
            0.10: NO_ASYMMETRY,
            0.9: NO_ASYMMETRY,
        }
        for p_value, sentence in expected.items():
            self.assertEqual(self.engine._interpret_eggers(p_value), sentence, p_value)

    def test_beggs_test_at_each_level(self):
        found = "Evidence of funnel-plot asymmetry (small-study effects), p < 0.05. " + CAUSES_OF_ASYMMETRY
        for p_value, sentence in ((0.0001, found), (0.0499, found), (0.05, NO_ASYMMETRY), (0.7, NO_ASYMMETRY)):
            self.assertEqual(self.engine._interpret_beggs(p_value), sentence, p_value)

    def test_no_interpretation_says_that_publication_bias_was_found(self):
        for p_value in (0.0001, 0.02, 0.07, 0.5):
            for sentence in (self.engine._interpret_eggers(p_value), self.engine._interpret_beggs(p_value)):
                for claim in ("evidence of publication bias", "publication bias detected", "evidence of possible publication bias"):
                    self.assertNotIn(claim, sentence.lower(), (p_value, sentence))

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                       CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
    def test_the_route_answers_so_for_the_sixteen_trials_of_intravenous_magnesium(self):
        self.assertEqual(len(MAGNESIUM), 16)
        answer = self.client.post("/api/v1/meta-analysis/publication-bias/", content_type="application/json",
                                  data=json.dumps({"studies": MAGNESIUM}))
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        eggers = answer.json()["eggers_test"]
        self.assertLess(eggers["p_value"], 0.001)
        self.assertEqual(eggers["interpretation"], "Strong evidence of funnel-plot asymmetry (small-study effects), p < 0.01. " + CAUSES_OF_ASYMMETRY)
        self.assertIn("funnel-plot asymmetry", answer.json()["beggs_test"]["interpretation"])
        self.assertNotIn("evidence of publication bias", json.dumps(answer.json()).lower())


class TheWordsOfTheModuleAndOfThePages(SimpleTestCase):

    def test_the_module_calls_the_two_tests_tests_of_asymmetry(self):
        self.assertIn("Egger's regression test for funnel-plot asymmetry (small-study effects).", meta_analysis.MetaAnalysisEngine.eggers_test.__doc__)
        self.assertIn("Begg's rank correlation test for funnel-plot asymmetry (small-study effects).", meta_analysis.MetaAnalysisEngine.beggs_test.__doc__)

    def test_no_page_says_that_asymmetry_or_a_small_p_value_is_publication_bias(self):
        for page in PAGES:
            source = page.read_text(encoding="utf-8")
            for claim in ("suggests publication bias", "suggest publication bias", "Evidence of publication bias", "evidence of publication bias",
                          "possible publication bias'", "may indicate publication bias", "Asymmetric funnel → possible bias", "no bias evidence"):
                self.assertNotIn(claim, source, (page.name, claim))

    def test_the_funnel_plot_lists_the_same_causes_as_the_server(self):
        source = PAGES[0].read_text(encoding="utf-8")
        self.assertIn(f"'{CAUSES_OF_ASYMMETRY}'", source)
        self.assertEqual(source.count("${CAUSES_OF_ASYMMETRY}"), 2)
        self.assertIn("'Neither test finds significant funnel-plot asymmetry. This is not evidence that publication bias is absent.'", source)


class TheManuscript(SimpleTestCase):

    """The study of the 16 trials is Supplementary Case Study 2 of Additional file 1; the main text names it in its
    abstract and in one sentence."""

    def setUp(self):
        self.text = (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8")
        self.supplement = (ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md").read_text(encoding="utf-8")

    def test_it_does_not_say_publication_bias_of_the_result_of_eggers_test(self):
        for gone in ("severe publication bias", "severely asymmetric", "severe funnel asymmetry", "publication-bias check",
                     "Egger's publication bias test", "--- Publication bias", "Publication bias (Egger p < 0.001)", "Inflated pooled effect"):
            self.assertNotIn(gone, self.text)
            self.assertNotIn(gone, self.supplement)

    def test_it_names_asymmetry_and_lists_its_causes(self):
        self.assertIn("### Supplementary Case Study 2: IV magnesium for acute MI --- Funnel-plot asymmetry", self.supplement)
        self.assertIn("Such asymmetry is a small-study effect. Publication bias is one possible cause of it; heterogeneity between the "
                      "trials, differences in their methods or their quality, and chance are others, and Egger's test does not tell them apart.",
                      self.supplement)
        self.assertIn("| IV magnesium meta-analysis | Funnel-plot asymmetry (Egger p < 0.001) |", self.supplement)
        self.assertIn("a random-effects meta-analysis of 16 trials of intravenous magnesium after acute myocardial infarction, whose funnel "
                      "plot is asymmetric [32,38,39]", self.text)

    def test_the_numbers_of_eggers_test_that_it_gives_are_the_engines(self):
        eggers = get_meta_analysis_engine().eggers_test([meta_analysis.StudyData(study_id=str(number), **study) for number, study in enumerate(MAGNESIUM, start=1)])
        self.assertIn(f"Egger's regression test (intercept = {eggers['intercept']:.2f}, t = {eggers['t_statistic']:.2f}, df = {eggers['df']}, p < 0.001)",
                      self.supplement)
        self.assertLess(eggers["p_value"], 0.001)
        # once in the abstract; in the supplement, in the caption of the plot
        self.assertEqual(self.text.count(f"t = {eggers['t_statistic']:.2f}, p < 0.001"), 1)
        self.assertEqual(self.supplement.count(f"t = {eggers['t_statistic']:.2f}, p < 0.001"), 1)
        self.assertIn(f"Egger's test finds funnel-plot asymmetry (t = {eggers['t_statistic']:.2f}, p < 0.001)", self.supplement)
