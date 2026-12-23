"""
Case Study 1 of the manuscript: its numbers are computed here, and its replication script passes.

The case study has 40 scores of ten variants, each under all four modalities. It was first
analysed with a one-way ANOVA and a Kruskal-Wallis test, as if the scores were independent. The
manuscript now gives the design and the two analyses that take it. Every number of that passage
is read from the manuscript and compared with what the engine's route answers for the scores of
the replication folder, printed to the same digits; the numbers of the first analysis are
compared with scipy's.
"""

import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
SCRIPT = ROOT / "paper" / "replication" / "case_study_1_crispr.py"
ORDER = ["ABE", "PE", "HDR_SSODN", "HDR_CSSDNA"]

with open(ROOT / "paper" / "replication" / "data" / "crispr_topsis_scores.json", encoding="utf-8") as handle:
    SCORES = json.load(handle)
DATA = {modality: [row["topsis_score"] for row in SCORES if row["modality"] == modality] for modality in ORDER}
UNITS = {modality: [row["variant_id"] for row in SCORES if row["modality"] == modality] for modality in ORDER}

NUMBER = r"([0-9.]+(?:e-[0-9]+)?)"
# The Friedman test leads, and the repeated-measures ANOVA follows it.
BLOCKED = re.compile(
    r"Requested for the same data, the Friedman test gives chi-square = " + NUMBER + r" on 3 degrees of freedom, p = " + NUMBER
    + r", Kendall's W = " + NUMBER + r": all 10 variants rank the four modalities in the same order \(ABE, PE, HDR with ssODN, HDR with cssDNA\)\. "
    + r"We give it first because [^.]*\. Repeated-measures ANOVA with the Greenhouse-Geisser correction agrees with it: F = " + NUMBER
    + r" \(epsilon = " + NUMBER + r"; corrected degrees of freedom " + NUMBER + r" and " + NUMBER + r"\), p = " + NUMBER + r"\.")
IN_THE_ABSTRACT = re.compile(r"named the blocked ones \(Friedman chi-square = " + NUMBER + r", p = " + NUMBER + r"\)")
FIRST = re.compile(r"A one-way ANOVA on the 40 scores gives F = " + NUMBER + r", p = " + NUMBER
                   + r", and a Kruskal-Wallis test gives H = " + NUMBER + r", p = " + NUMBER + r"\.")


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class CaseStudy1InTheManuscript(SimpleTestCase):

    def setUp(self):
        self.text = MANUSCRIPT.read_text(encoding="utf-8")

    def engine(self, test):
        answer = self.client.post("/api/v1/autonomous/cascade/", content_type="application/json", data=json.dumps(
            {"test": test, "data": DATA, "unit_ids": UNITS, "alpha": 0.05, "outcome_type": "continuous"}))
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()

    def test_the_two_blocked_analyses_are_given_with_the_numbers_of_the_engine(self):
        found = BLOCKED.findall(self.text)
        self.assertEqual(len(found), 1)
        anova = self.engine("repeated_measures_anova")["result"]
        friedman = self.engine("friedman")["result"]
        more = anova["additional"]
        self.assertEqual(list(found[0]), [
            f"{friedman['statistic']:.2f}", f"{friedman['p_value']:.2e}", f"{friedman['effect_size']:.2f}",
            f"{anova['statistic']:.2f}", f"{more['greenhouse_geisser_epsilon']:.3f}", f"{more['df1_corrected']:.2f}",
            f"{more['df2_corrected']:.2f}", f"{anova['p_value']:.1e}"])
        # the message names the tests in the same order. The abstract says what Guardian did and gives no statistic of a single test.
        self.assertIn("the Friedman test for the Kruskal-Wallis test and repeated-measures ANOVA for the two ANOVAs (Table 2)", self.text)
        self.assertEqual(IN_THE_ABSTRACT.findall(self.text), [])
        abstract = re.sub(r"<!--.*?-->", "", self.text[self.text.index("## Abstract"):self.text.index("## Keywords")], flags=re.S)
        self.assertEqual(abstract.count("In a comparison of genome-editing strategies in which each of 10 variants was scored under all four modalities, "
                                        "Guardian stopped the tests for independent groups and named the blocked ones."), 1)
        for statistic in ("chi-square", "p = ", "F = ", "Kruskal-Wallis", "Friedman"):
            self.assertNotIn(statistic, abstract)
        self.assertEqual(friedman["effect_size_name"], "Kendall's W")
        self.assertEqual(friedman["degrees_of_freedom"], 3.0)

    def test_the_caption_of_the_figure_gives_the_p_value_of_the_friedman_test(self):
        in_the_caption = re.findall(r"compared within variants \(Friedman test, p = " + NUMBER + r"\)", self.text)
        self.assertEqual(in_the_caption, [f"{self.engine('friedman')['result']['p_value']:.2e}"])

    def test_the_analysis_as_first_reported_is_given_with_its_numbers(self):
        found = FIRST.findall(self.text)
        self.assertEqual(len(found), 1)
        anova, kruskal = stats.f_oneway(*DATA.values()), stats.kruskal(*DATA.values())
        self.assertEqual(list(found[0]), [f"{anova.statistic:.2f}", f"{anova.pvalue:.2e}", f"{kruskal.statistic:.2f}", f"{kruskal.pvalue:.2e}"])
        self.assertIn("Both treat the 40 scores as independent, which they are not.", self.text)

    def test_what_guardian_does_with_the_first_analysis_is_what_the_passage_says(self):
        self.assertIn("40 observations come from 10 units, and every unit appears exactly once in each group", self.text)
        for requested, named in (("anova", "repeated_measures_anova"), ("one_way_anova", "repeated_measures_anova"), ("kruskal_wallis", "friedman")):
            answer = self.engine(requested)
            self.assertIsNone(answer["result"], requested)
            self.assertEqual(answer["guardian_report"]["alternative_tests"], [named])
            self.assertIn("40 observations come from 10 units", " ".join(answer["guardian_report"]["notes"]))
            self.assertIn("Every unit appears exactly once in each group.", " ".join(answer["guardian_report"]["notes"]))

    def test_every_variant_ranks_the_modalities_in_the_order_the_passage_gives(self):
        self.assertIn("all 10 variants rank the four modalities in the same order (ABE, PE, HDR with ssODN, HDR with cssDNA)", self.text)
        by_variant = {}
        for row in SCORES:
            by_variant.setdefault(row["variant_id"], {})[row["modality"]] = row["topsis_score"]
        self.assertEqual(len(by_variant), 10)
        for variant, scores in by_variant.items():
            self.assertEqual(sorted(scores, key=scores.get, reverse=True), ORDER, variant)
        mean = sum(DATA["ABE"]) / len(DATA["ABE"])
        self.assertIn(f"Base editing has the highest composite score for every variant (mean = {mean:.3f})", self.text)

    def test_no_place_says_any_more_that_the_kruskal_wallis_test_was_the_answer(self):
        for gone in ("recommended Kruskal-Wallis", "required nonparametric testing due to non-normality",
                     "| CRISPR strategies | Non-normality + small n | Unreliable ANOVA | Kruskal-Wallis |",
                     "All six pairwise Mann-Whitney comparisons", "**Guardian-augmented approach:** Guardian ran the four checks its ANOVA path requires"):
            self.assertNotIn(gone, self.text)
        self.assertIn("| CRISPR strategies | Repeated units: every variant under every modality |", self.text)

    def test_the_script_fails_two_routes_that_differ(self):
        spec = importlib.util.spec_from_file_location("case_study_1_crispr", SCRIPT)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        failures = []
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            self.assertTrue(script._same("the same", 30.0, 30.0 + 1e-12, failures))
            self.assertFalse(script._same("not the same", 30.0, 30.001, failures))
        self.assertEqual(failures, ["not the same: 30.0 and 30.001"])
        self.assertEqual([line.split("]")[0].strip() for line in printed.getvalue().splitlines()], ["[PASS", "[FAIL"])

    def test_the_replication_script_computes_both_blocked_analyses_and_passes(self):
        done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stdout[-1500:] + done.stderr[-500:])
        self.assertIn("RESULT: PASS", done.stdout)
        self.assertNotIn("[FAIL]", done.stdout)
        passed = [line.strip() for line in done.stdout.splitlines() if line.strip().startswith("[PASS]")]
        after = passed[[index for index, line in enumerate(passed) if "epsilon-squared" in line][0] + 1:]
        self.assertEqual([line.split("]", 1)[1].split(":")[0].strip() for line in after], [
            "F by two routes", "F", "epsilon", "corrected df (conditions)", "corrected df (error)", "log10(p)",
            "chi-square by two routes", "chi-square (3 df)", "log10(p)", "Kendall's W", "variants that rank the modalities in one order",
            # with the variant of every score given through the request: the three tests are stopped, and each names the blocked test
            "Welch's ANOVA        status blocked; the test runs", "One-way ANOVA        status blocked; the test runs",
            "Kruskal-Wallis test  status blocked; the test runs"])
        self.assertEqual([line.rsplit("named: ", 1)[1] for line in after[-3:]], ["repeated_measures_anova", "repeated_measures_anova", "friedman"])
