"""What the manuscript says of the software is true of version 1.3.0, and it claims no more than it shows.

Several paragraphs of the manuscript still described version 1.2.0, or said more than the article shows. They were
written again: the Background, the paragraph "Guardian evaluation", the paragraph on the tests, the comparison with
other software, and the limitation on independence. This file holds what can be held without a reader: the numbers of
the evaluation paragraph to Guardian's own answers, the versions to the two lock files, the count of Guardian's tests
to its script, the validation table to the script that measures it, the statements about other software to what the
two scripts printed, and the list of references to the citations of the text.
"""
import ast
import importlib.util
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from core.guardian.guardian_core import GuardianCore, GuardianInputError
from tests.test_every_route_is_sorted import ASKS_GUARDIAN, NOT_YET

ROOT = Path(settings.BASE_DIR).parent
PAPER = ROOT / "paper" / "bmc_bioinformatics"
REPLICATION = ROOT / "paper" / "replication"
MANUSCRIPT = PAPER / "manuscript.md"


def without_notes(text):
    """The text without the notes for the reader of the drafts."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def the_script(name):
    spec = importlib.util.spec_from_file_location(name, REPLICATION / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Texts(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.whole = MANUSCRIPT.read_text(encoding="utf-8")
        cls.text = without_notes(cls.whole)
        cls.body, rest = cls.text.split("\n## References\n", 1)
        cls.references, cls.after = rest.split("\n## Additional files\n", 1)
        cls.flat = " ".join(cls.body.split())

    def paragraph(self, begins):
        found = [p for p in self.body.split("\n") if p.startswith(begins)]
        self.assertEqual(len(found), 1, begins)
        return found[0]


class TheBackgroundTest(Texts):
    def test_what_it_no_longer_says(self):
        background = self.body[self.body.index("\n## Background\n"):self.body.index("\n## Implementation\n")]
        for gone in ("applied unchecked", "rarely checked", "stops to ask", "reproducibility crisis", "Clinical trials", "Meta-analyses",
                     "advisory, not mandatory", "cognitive biases", "confirmation bias", "fundamentally different approach",
                     "a nonparametric alternative is required", "optional validation"):
            self.assertNotIn(gone, background, gone)
        self.assertNotIn("reproducibility crisis", self.body)

    def test_the_survey_is_given_with_its_years_and_its_two_counts(self):
        self.assertIn("surveyed 293 gene-expression papers published from 2003 to 2005 and found that 5 of the 141 application papers "
                      "among them (3.5%) stated any variance-homogeneity assumption", self.flat)
        self.assertEqual(round(100 * 5 / 141, 1), 3.5)

    def test_what_it_says_of_the_design(self):
        first = self.paragraph("A statistical analysis rests on two things that its result does not show")
        for said in ("which observations belong to one unit", "the counts do not show that", "has the variant as its unit"):
            self.assertIn(said, first)


class TheEvaluationParagraphTest(Texts):
    """The paragraph "Guardian evaluation" gives what its script prints. The three scenarios, the ten seeds and the three
    refusals are computed again here; the timing of a million values is not."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = the_script("guardian_validator_evidence")
        cls.paragraph_ = [p for p in cls.body.split("\n") if p.startswith("Three of Guardian's checks were exercised")][0]

    def check(self, builder, seed):
        payload, test_type, _description = builder(seed)
        return GuardianCore().check(data=payload, test_type=test_type, **self.script.DECLARED)

    def found(self, report, assumption):
        return [v for v in report.violations if v.assumption == assumption]

    def test_the_three_scenarios(self):
        said = self.paragraph_
        by_name = {name: builder for name, _assumption, builder in self.script.SCENARIOS}
        self.assertEqual((self.script.SEED, self.script.N_PER_GROUP), (20260804, 50))
        self.assertIn("seed (20260804)", said)
        self.assertEqual(self.script.DECLARED, {"declared_independent": True, "outcome_type": "continuous"})
        self.assertIn("each request declares what the scenario is, every value another unit and a continuous outcome", said)

        normality = self.check(by_name["normality"], self.script.SEED)
        (finding,) = self.found(normality, "normality")
        self.assertIn(f"Shapiro-Wilk W = {finding.statistic:.4f}, p = 1.77 x 10^-6^", said)
        self.assertEqual(f"{finding.p_value:.2e}", "1.77e-06")
        self.assertEqual((str(finding.severity), normality.can_proceed, round(normality.confidence_score, 3)), ("warning", True, 0.444))
        self.assertEqual(list(normality.alternative_tests or []), [])
        self.assertIn("Consider a transformation, or a rank-based test if a rank-based question is acceptable", finding.recommendation)
        self.assertIn('"Consider a transformation, or a rank-based test if a rank-based question is acceptable" and names no test', said)

        variance = self.check(by_name["variance homogeneity"], self.script.SEED)
        (finding,) = self.found(variance, "variance_homogeneity")
        self.assertIn(f"gave F = {finding.statistic:.4f}, p = {finding.p_value:.4f} in the Brown-Forsythe (median-centred Levene) test", said)
        self.assertEqual((str(finding.severity), variance.can_proceed, round(variance.confidence_score, 3)), ("warning", True, 0.444))
        self.assertEqual(list(variance.alternative_tests or []), [])
        self.assertIn("realised sample ratio 2.55", said)
        self.assertIn("(ratio 2.55,", finding.message)

        linearity = self.check(by_name["linearity"], self.script.SEED)
        (finding,) = self.found(linearity, "linearity")
        self.assertIn(f"gave F = {finding.statistic:.2f} on 1 and 47 degrees of freedom for a squared term (p = 2.14 x 10^-24^", said)
        self.assertEqual(f"{finding.p_value:.2e}", "2.14e-24")
        self.assertIn("on 1 and 47 degrees of freedom", finding.message)
        self.assertEqual((str(finding.severity), linearity.can_proceed, round(linearity.confidence_score, 3)), ("critical", True, 0.167))
        self.assertEqual(list(linearity.alternative_tests), ["spearman"])
        self.assertIn("rises or falls throughout", finding.recommendation)
        self.assertIn("the score of the first two answers is 0.444 and that of the third 0.167", said)
        self.assertIn("The third finding is critical, and its answer names Spearman's correlation, for a relation that rises or falls "
                      "throughout.", said)
        # why two answers name no test: a test is named beside a critical finding, and these two are warnings
        self.assertIn("A test is named beside a finding only where the finding is critical (Table 2). The first two findings are "
                      "warnings: the first answer adds the sentence", said)
        self.assertIn("and names no test, and the second names none.", said)
        self.assertIn("In all three the requested test runs and the finding stands beside its result", said)
        for gone in ("context-downgraded", "0.583", "recommended", "blocked the requested Pearson correlation", "IndexError", "NaN p-value"):
            self.assertNotIn(gone, said, gone)

    def test_the_ten_seeds(self):
        said = self.paragraph_
        by_name = {name: (assumption, builder) for name, assumption, builder in self.script.SCENARIOS}
        self.assertEqual(list(self.script.SEED_SWEEP), list(range(20260804, 20260814)))
        seen = {}
        for name, (assumption, builder) in by_name.items():
            statistics = [finding.statistic for seed in self.script.SEED_SWEEP for finding in self.found(self.check(builder, seed), assumption)]
            seen[name] = (len(statistics), min(statistics), max(statistics))
        # nine of the ten samples have a finding of normality; the tenth has none, because its test does not reject
        self.assertEqual(seen["normality"][0], 9)
        assumption, builder = by_name["normality"]
        without = [(seed, self.check(builder, seed)) for seed in self.script.SEED_SWEEP
                   if not self.found(self.check(builder, seed), assumption)]
        self.assertEqual([seed for seed, _report in without], [20260809])
        (entry,) = [each for each in without[0][1].audit_trail if each.assumption == assumption]
        self.assertEqual((entry.test_performed, entry.result), ("Shapiro-Wilk", "pass"))
        self.assertGreater(entry.p_value, 0.05)
        self.assertIn(f"the nine samples with a finding of normality span W = {seen['normality'][1]:.3f}-{seen['normality'][2]:.3f}, and the "
                      f"tenth (seed 20260809) has none, because its test does not reject normality (p = {entry.p_value:.3f})", said)
        self.assertNotIn("9 of 10", said)
        self.assertIn(f"Brown-Forsythe F = {seen['variance homogeneity'][1]:.2f}-{seen['variance homogeneity'][2]:.2f} "
                      f"(a finding in {seen['variance homogeneity'][0]} of 10 seeds)", said)
        self.assertIn(f"F = {seen['linearity'][1]:.2f}-{seen['linearity'][2]:.2f} for the squared term ({seen['linearity'][0]} of 10;", said)

    def test_the_refusals_and_the_check_that_has_no_p_value(self):
        said = self.paragraph_
        refusals = {
            "at least 2 are required": ({"group1": [], "group2": []}, {"group1": [1.0], "group2": [2.0]}),
            "there is no within-group variation to test": ({"group1": [5.0] * 50, "group2": [5.0] * 50},),
            "infinite values in the data; no assumption can be assessed": ({"group1": [float("inf"), 1.0, 2.0], "group2": [1.0, 2.0, 3.0]},),
            "the values are too large or too small in magnitude for double-precision arithmetic; express them in another unit":
                ({"group1": [1e308, -1e308, 5e307, 1e306], "group2": [5e307, -5e307, 1e307, 1e305]},),
        }
        self.assertNotIn("Three inputs that cannot be assessed", said)
        for sentence, payloads in refusals.items():
            self.assertIn(f'"{sentence}"', said)
            for payload in payloads:
                with self.assertRaises(GuardianInputError) as refused:
                    GuardianCore().check(data=payload, test_type="t_test", **self.script.DECLARED)
                self.assertIn(sentence, str(refused.exception))
        self.assertIn('A check whose p-value is not a number is reported as not assessed: the result then carries no score and reads '
                      '"unverified", or "caveats" where another check found something (rule 4 of *Which test runs*).', said)
        # that sentence is held by tests/test_an_assumption_that_nothing_checks_is_not_reported_as_met.py
        self.assertTrue((Path(settings.BASE_DIR) / "tests/test_an_assumption_that_nothing_checks_is_not_reported_as_met.py").is_file())


class TheWordOfAResultTest(Texts):
    """Which of the four words a result reads, and when a test is named beside a finding: the manuscript says it as
    Guardian answers. The requests are computed here."""

    WIDE = {"group1": [9.6, 10.1, 9.9, 10.4, 10.0, 9.8, 10.2, 10.3, 9.7, 10.0, 10.1, 9.9],
            "group2": [4.0, 16.5, 9.1, 21.0, 1.5, 12.8, 18.2, 6.3, 14.9, 0.7, 23.4, 8.6]}
    ALIKE = {"group1": [9.6, 10.1, 9.9, 10.4, 10.0, 9.8, 10.2, 10.3, 9.7, 10.0, 10.1, 9.9],
             "group2": [10.3, 9.8, 10.6, 10.1, 9.9, 10.4, 10.0, 10.5, 9.7, 10.2, 10.3, 10.1]}
    DECLARED = {"declared_independent": True, "outcome_type": "continuous"}

    def answer(self, data, **declared):
        return GuardianCore().check(data=data, test_type="student_t", **declared)

    def test_a_finding_outranks_a_check_that_was_not_made(self):
        with_both = self.answer(self.WIDE)
        self.assertEqual((with_both.status, with_both.can_proceed, with_both.confidence_score), ("caveats", True, None))
        self.assertTrue(with_both.violations)
        self.assertEqual(sorted(each["assumption"] for each in with_both.not_evaluable), ["independence", "outcome_type"])
        nothing_found = self.answer(self.ALIKE)
        self.assertEqual((nothing_found.status, nothing_found.confidence_score, list(nothing_found.violations)), ("unverified", None, []))
        self.assertEqual(self.answer(self.ALIKE, **self.DECLARED).status, "clear")
        declared = self.answer(self.WIDE, **self.DECLARED)
        self.assertEqual(declared.status, "caveats")
        self.assertIsNotNone(declared.confidence_score)
        # the sentence where the four words are introduced
        self.assertIn('or it does not run ("blocked"). A finding outranks a check that was not made: a result with a finding and with an '
                      'assumption that was not assessed reads "caveats", lists what was not assessed and has no score.', self.flat)
        # rule (4), and the sentence on what is declared
        self.assertIn('It is reported as not assessed and no confidence score is shown; the result reads "unverified", or "caveats" where '
                      "another check found something.", self.flat)
        self.assertIn('With nothing declared the result of each of the six is never "clear": where the test runs it reads "unverified", '
                      'or "caveats" where a check found something, and a result that reads "clear" names what was declared.', self.flat)
        for gone in ('the result reads "unverified", and no confidence score', 'of the six reads "unverified", never "clear"'):
            self.assertNotIn(gone, self.flat)

    def test_a_test_is_named_beside_a_critical_finding_and_not_beside_a_warning(self):
        critical = self.answer(self.WIDE, **self.DECLARED)
        self.assertEqual(list(critical.critical_findings), ["variance_homogeneity"])
        self.assertEqual(list(critical.alternative_tests), ["welch_t_test"])
        script = the_script("guardian_validator_evidence")
        payload, test_type, _description = dict((name, builder) for name, _a, builder in script.SCENARIOS)["variance homogeneity"](script.SEED)
        warning = GuardianCore().check(data=payload, test_type=test_type, **script.DECLARED)
        self.assertEqual([(str(v.assumption), str(v.severity)) for v in warning.violations], [("variance_homogeneity", "warning")])
        self.assertEqual((list(warning.critical_findings), list(warning.alternative_tests or [])), ([], []))
        # the note under Table 2 says it, and so does the paragraph of the evaluation
        note = ("beside a finding that is reported, where the finding is critical, or its check could not be computed, and the named test "
                "would itself run on the same data with no critical finding and with each of its checks computed. A finding of a lower "
                "severity is reported and names no test.")
        self.assertIn(note, self.flat)
        self.assertIn(note, the_script("table_2_from_the_registry").the_named_tests(the_script("table_2_from_the_registry").the_registry()))
        self.assertNotIn("where it can be used at the sample size", self.flat)

    def test_a_table_of_counts_whose_expected_counts_are_too_small(self):
        script = the_script("table_2_from_the_registry")

        def answer(table):
            report = GuardianCore().check(data={"table": table}, test_type="chi_square", declared_independent=True)
            return report.status, report.procedure, bool(report.can_proceed)

        self.assertEqual(answer(script.A_SMALL_TABLE), ("clear", "fisher_exact", False))
        self.assertEqual(answer(script.A_LARGER_TABLE), ("caveats", "chi_square_independence", True))
        self.assertEqual(answer(script.A_LARGER_TABLE_BELOW_ONE), ("blocked", "chi_square_independence", False))
        # the three tables are of the kinds that the sentences name
        import numpy as np

        def expected(table):
            t = np.array(table, dtype=float)
            return t.sum(axis=1, keepdims=True) @ t.sum(axis=0, keepdims=True) / t.sum()

        small, larger, below_one = (expected(t) for t in (script.A_SMALL_TABLE, script.A_LARGER_TABLE, script.A_LARGER_TABLE_BELOW_ONE))
        self.assertEqual((small.shape, bool(small.min() < 5)), ((2, 2), True))
        self.assertEqual((larger.shape, bool(larger.min() >= 1), bool((larger < 5).mean() > 0.2)), ((3, 2), True, True))
        self.assertEqual((below_one.shape, bool(below_one.min() < 1)), ((3, 2), True))
        sentences = script.the_tables_with_small_expected_counts()
        self.assertEqual(sentences, "Fisher's exact test is computed for a table of two rows and two columns. On a larger table it cannot "
                                    "take the place of the chi-square test: where an expected count is below 1 the chi-square test does "
                                    "not run, and where more than a fifth of the expected counts are below 5 and none is below 1 it runs, "
                                    "and the finding is reported with its result.")
        self.assertEqual(self.text.count(sentences), 1)

    def test_the_note_under_table_1_says_which_check_is_made_for_information(self):
        script = the_script("table_1_from_the_registry")
        procedures = script.the_guardian()
        sentence = script.made_for_information(procedures.REGISTRY, procedures.BOUND)
        self.assertEqual(sentence, "For Welch's t-test and Welch's ANOVA the check of equal variances is made for information: neither test "
                                   "assumes equal variances (Table 2). ")
        self.assertEqual(self.text.count(sentence.strip()), 1)
        informed = sorted(spec.key for spec in procedures.REGISTRY.values()
                          for assumption in spec.assumptions if assumption.on_violation == "inform" and assumption.diagnostic)
        self.assertEqual(informed, ["welch_anova", "welch_t"])


class WhatAReadingOfTheWholeTextFoundTest(Texts):
    """Passages that said more than the article shows, or less than is so, each held to what it now says."""

    def test_the_abstract_and_the_background_say_of_other_software_what_the_discussion_shows(self):
        abstract = self.body[self.body.index("## Abstract\n"):self.body.index("## Keywords\n")]
        self.assertIn("of 141 gene-expression application papers published 2003 to 2005, 3.5% stated the variance-homogeneity assumption",
                      abstract)
        self.assertIn("General statistical software mostly leaves such checks to the analyst", abstract)
        self.assertNotIn("Additional file", abstract)
        self.assertLessEqual(len(re.sub(r"\*\*", "", abstract.split("\n", 1)[1]).split()), 350)
        background = self.paragraph("In R, SciPy and jamovi, the three programs that the Discussion compares")
        self.assertIn("(*Comparison with alternative approaches*), the check of an assumption is a step of its own, which the analyst asks "
                      "for; the result of the test is given whether or not that step was taken.", background)
        self.assertNotIn("In general statistical software", self.body)
        # the three programs are those of the comparison, each named there with its reference; JASP, which was not run, is named nowhere
        comparison = self.body[self.body.index("### Comparison with alternative approaches\n"):self.body.index("### Limitations\n")]
        for program in ("R [43]", "SciPy [30]", "the R package jmv [44]"):
            self.assertIn(program, comparison)
        self.assertNotIn("JASP", self.body)

    def test_the_observation_of_analysts_at_work_is_not_counted_among_the_surveys_of_reporting(self):
        self.assertIn("Observing 30 psychology doctoral students as they analysed prepared datasets, Hoekstra et al. found that normality was "
                      "correctly checked in 12% of analyses and homogeneity of variance in 23% [6]", self.flat)
        self.assertIn("The surveys cited above show how seldom the step is reported [4, 5, 7], and the observation of analysts at work shows "
                      "how seldom it is taken [6].", self.flat)
        self.assertIn("where surveys find that such checks are seldom reported [4, 5, 7] and an observation of analysts at work that they "
                      "are seldom made [6].", self.flat)
        self.assertNotIn("[4, 5, 6, 7]", self.body)

    def test_the_paragraph_on_the_test_family_of_the_older_version_left(self):
        for gone in ("One further property of the registry", "design-aware at call time", "the variance-homogeneity requirement is dropped"):
            self.assertNotIn(gone, self.body)
        # what it said of the two tests is in the two tables
        table_1 = self.whole[self.whole.index("<!-- Table 1 begins."):self.whole.index("<!-- Table 1 ends. -->")]
        table_2 = self.whole[self.whole.index("<!-- Table 2 begins."):self.whole.index("<!-- Table 2 ends. -->")]
        head = [cell.strip() for cell in re.search(r"(?m)^\| Test \|.*$", table_1).group(0).strip("|").split("|")]
        for test in ("Paired t-test", "One-sample t-test"):
            row = [cell.strip() for cell in re.search(rf"(?m)^\| {test} \|.*$", table_1).group(0).strip("|").split("|")]
            self.assertEqual(row[head.index("Var")], "", test)
        self.assertIn("normality of the differences (Wilcoxon signed-rank test); outliers among the differences", table_2)

    def test_the_data_of_case_study_1_are_said_to_be_the_output_of_a_tool_that_is_not_published(self):
        self.assertTrue((ROOT / "paper" / "replication" / "data" / "crispr_topsis_scores.json").is_file())
        text = " ".join(self.text.split())
        self.assertIn("The datasets analysed in this article are public and previously published, with one exception: the 40 scores of Case "
                      "Study 1 are the output of CRISPRArchitect, which is not yet published, and they are deposited with this article "
                      "(`paper/replication/data/crispr_topsis_scores.json`).", text)
        self.assertIn("Not applicable. This study analysed publicly available, previously published, de-identified secondary datasets and, in "
                      "Case Study 1, 40 scores that are the output of a software tool, CRISPRArchitect, which is not yet published; the scores "
                      "are deposited with this article.", text)
        for gone in ("All datasets analysed in this article are public and previously published", "analysed only publicly available"):
            self.assertNotIn(gone, text)
        # the application imports files, and the scripts of the replication package download the public datasets
        self.assertIn("The application itself downloads no dataset: it imports the files that a user brings, and a public dataset is "
                      "downloaded by the user or by a script of the replication package (`docs/WHAT_THE_APPLICATION_IMPORTS.md` lists the "
                      "files that are imported and the datasets that the scripts download).", text)
        document = (ROOT / "docs" / "WHAT_THE_APPLICATION_IMPORTS.md").read_text(encoding="utf-8")
        self.assertIn("No page and no route of it downloads a dataset", document)
        self.assertIn("**Files that the application imports**", document)

    def test_three_answers_of_the_first_author_are_in_the_text(self):
        text = " ".join(self.text.split())
        self.assertTrue(self.whole.startswith("# StickForStats Guardian: assumption checks before a statistical test and a design check before "
                                              "an RNA-seq count model\n"))
        self.assertIn("cssDNA: circular single-stranded DNA;", text)
        self.assertNotIn("chemically synthesized", text)
        self.assertIn("driven by its superior safety profile (safety = 1.0, no DSBs). The conclusion of the first analysis stands", text)
        for gone in ("p53", "TP53-mutant", "iPSC safety concerns"):
            self.assertNotIn(gone, text)
        interests = [line for line in self.text.splitlines() if line.startswith("V.B. and D.C. are the developers of CRISPRArchitect, the genome-editing")]
        self.assertEqual(len(interests), 1)
        self.assertTrue(interests[0].rstrip().endswith("as a check of its design. The authors declare no other competing interests."), interests[0][-160:])
        self.assertNotIn("patent", text)
        self.assertIn("![**Fig. 2. Guardian's assumption checks in the StickForStats web interface.**", self.text)


class TheVersionsTest(Texts):
    def test_the_versions_of_the_text_are_those_of_the_two_lock_files(self):
        lock = {}
        for line in (Path(settings.BASE_DIR) / "requirements.txt").read_text(encoding="utf-8").splitlines():
            pin = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)", line.strip())
            if pin:
                lock[pin.group(1).lower()] = pin.group(2)
        client = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))["packages"]
        node = {name: client[f"node_modules/{name}"]["version"] for name in ("react", "@mui/material", "recharts", "jstat")}
        implementation = self.paragraph("The backend is implemented in Python 3.11")
        for said in (f"Django {lock['django']} and Django REST Framework {lock['djangorestframework']}", f"NumPy {lock['numpy']} [",
                     f"SciPy {lock['scipy']} [", f"statsmodels {lock['statsmodels']} [", f"mpmath {lock['mpmath']} [",
                     f"React {node['react']} with Material-UI {node['@mui/material']}", f"Recharts {node['recharts']} for",
                     f"jStat {node['jstat']} for", f"Celery {lock['celery']} with Redis 7"):
            self.assertIn(said, implementation, said)
        libraries = f"NumPy {lock['numpy']}, SciPy {lock['scipy']}, statsmodels {lock['statsmodels']}, mpmath {lock['mpmath']}"
        self.assertEqual(self.body.count(libraries), 2)                   # "Availability and requirements", and the declaration
        for old in ("NumPy 1.25", "SciPy 1.11", "SciPy >= 1.11", "NumPy >= 1.24", "Python >= 3.10", "mpmath 1.3)", "Celery 5.3", "Framework 3.14"):
            self.assertNotIn(old, self.body, old)
        self.assertIn("On the pages and routes that ask Guardian, its checks are shown beside the result (Fig. 2).", implementation)
        self.assertNotIn("alongside every result", self.body)

    def test_the_versions_of_r_and_of_the_three_packages_are_those_of_the_lock_of_the_image(self):
        lock = (REPLICATION / "case_study_4" / "environment.linux-64.lock").read_text(encoding="utf-8")
        versions = {}
        for name, package in (("R", "r-base"), ("edgeR", "bioconductor-edger"), ("DESeq2", "bioconductor-deseq2"), ("limma", "bioconductor-limma")):
            versions[name] = re.search(rf"/{re.escape(package)}-(\d[\d.]*)-", lock).group(1)
        said = f"R {versions['R']} with edgeR {versions['edgeR']}, DESeq2 {versions['DESeq2']} and limma {versions['limma']}"
        self.assertEqual(self.body.count(said), 2, said)
        # the tag and the version DOI of the release, entered by scripts/enter_the_release.py on its day
        self.assertIn("This article describes version 1.3.0 (git tag \x60v1.3.0\x60, version DOI 10.5281/zenodo.25597240, released on 24 December 2026)", self.body)
        self.assertNotIn("entered here when it is released", self.body)


class TheTestsAndTheRoutesTest(Texts):
    def test_the_count_of_guardians_tests_is_the_count_of_the_script(self):
        script = the_script("guardian_tests_counted")
        counted = script.count()
        paragraph = self.paragraph("Guardian's own tests are those of the backend's test files that import Guardian's package")
        self.assertIn(script.sentence(counted), paragraph,
                      "the numbers have changed: python paper/replication/guardian_tests_counted.py --write")
        self.assertEqual(len(script.IN_THE_MANUSCRIPT.findall(self.whole)), 1)
        self.assertEqual(script.sentence({"tests": 1234, "files": 56, "document_tests": 789, "document_files": 12}),
                         "1,234 test functions in 56 files that test Guardian's code, and 789 test functions in 12 files that hold the wording of "
                         "a document to the code, counted by `paper/replication/guardian_tests_counted.py`")
        # the two parts are apart: a file that reads a document is in the second, whole
        self.assertEqual(set(counted["by_file"]) & set(counted["documents_by_file"]), set())
        self.assertIn("tests/test_manuscript_table_2.py", counted["documents_by_file"])
        self.assertIn("tests/test_guardian_router.py", counted["by_file"])
        self.assertEqual(script.documents_read('open("README.md"); x = "docs/RELEASE_NOTES_v1.3.0.md"'), ["the README", "the release notes"])
        self.assertEqual(script.documents_read("from core.guardian import router"), [])
        # no file of a virtual environment inside backend/ is read
        self.assertFalse([path for path in script.test_files() if "site-packages" in path.parts or "venv" in path.parts])
        # a test is counted once where it is written: a class that inherits the tests of another adds none
        self.assertEqual(script.tests_of(ast.parse("class A:\n    def test_a(self): pass\n    def other(self): pass\n"
                                                   "class B(A):\n    def test_b(self): pass\n")), 2)
        self.assertTrue(script.imports_guardian(ast.parse("from core.guardian import router\n")))
        self.assertTrue(script.imports_guardian(ast.parse("from core import guardian\n")))
        self.assertTrue(script.imports_guardian(ast.parse("import core.guardian.procedures\n")))
        self.assertFalse(script.imports_guardian(ast.parse("from core.manuscript import why_not\nimport core.guardians\n")))
        # this file imports Guardian and reads the article: it is counted among the files that hold the wording of a document
        self.assertIn("tests/test_manuscript_true_of_version_1_3_0.py", counted["documents_by_file"])
        self.assertGreater(counted["documents_by_file"]["tests/test_every_route_is_sorted.py"], 0)     # it reads the list of known issues
        for gone in ("2,400", "1,427", "1,031", "160 Guardian-specific", "on every commit"):
            self.assertNotIn(gone, self.body, gone)

    def test_the_routes_that_do_not_ask_guardian_are_counted_in_two_places(self):
        said = f"{len(NOT_YET)} routes compute a procedure of the registry without asking Guardian themselves"
        self.assertEqual(self.body.count(said), 1)
        self.assertIn(f"{len(NOT_YET)} routes of the server compute a procedure of the registry without putting the request to Guardian "
                      "themselves", self.body)
        self.assertFalse(ASKS_GUARDIAN & NOT_YET)


class TheValidationTableTest(Texts):
    def rows(self):
        table = self.body[self.body.index("**Table 3. "):]
        table = table[:table.index("\n\n", table.index("\n| "))]
        return [[cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines()
                if line.startswith("| ") and not line.startswith("| Test |")]

    def test_every_row_bears_the_name_under_which_the_script_measures_it(self):
        source = (REPLICATION / "reference_agreement.py").read_text(encoding="utf-8")
        named = re.findall(r'\bRow\(\n\s+"([^"]+)",', source)
        self.assertEqual([row[0] for row in self.rows()], named)
        self.assertEqual(len(named), 11)
        # each test is asked for by its name or its option, and the two rows of the default ask for nothing
        self.assertIn('"anova_type": "one_way_anova",', source)
        self.assertIn('"parameters": {"equal_var": True},', source)
        self.assertEqual(source.count('"anova_type": "one_way",'), 1)
        self.assertIn('if body.get("procedure") != "welch_t":', source)
        self.assertIn('if body.get("procedure") != "welch_anova":', source)
        for gone in ("metafor", "magnesium", "Meta-analysis"):
            self.assertNotIn(gone, source, gone)

    def test_what_the_rows_say_of_the_reference_and_of_the_code(self):
        rows = {row[0]: row for row in self.rows()}
        self.assertEqual(rows["Linear regression"][2], "statsmodels OLS")
        self.assertEqual(rows["Welch's ANOVA (the route's default)"][2:4],
                         ['statsmodels `anova_oneway(use_var="unequal")`', "own code"])
        self.assertEqual(rows["Welch's t-test (the route's default)"][2], "SciPy `ttest_ind(equal_var=False)`")
        self.assertEqual(rows["Student's t-test (equal variances)"][2], "SciPy `ttest_ind(equal_var=True)`")
        # (the table was written again on 23 Dec 2026: what was said in a cell of a row stands in the note under the table)
        self.assertEqual(rows["Mann-Whitney U"][3], "own code")
        self.assertEqual(rows["Shapiro-Wilk"][3:5], ["SciPy is called", "the same value, by construction"])
        note = " ".join(self.body[self.body.index("| Linear regression | coefficients |"):].split("\n\n")[1].split())
        self.assertIn("three values are computed in double precision: the F-statistic of Welch's ANOVA, the degrees of freedom of Welch's t-test, "
                      "and the U-statistic, which is a count. The p-value of the Mann-Whitney test is counted by StickForStats itself and is "
                      "not compared here.", note)
        self.assertNotIn("p-values of the chi-square and Mann-Whitney tests", self.body)
        self.assertEqual(self.flat.count("Reproducibility scripts are provided in the repository"), 0)


class TheOtherSoftwareTest(Texts):
    def test_what_is_said_of_r_and_of_the_three_packages_is_what_the_two_scripts_printed(self):
        printed = (REPLICATION / "other_software" / "what_they_printed.txt").read_text(encoding="utf-8")
        paragraph = self.paragraph("R [")
        self.assertIn('t.test(x, y):                   method = "Welch Two Sample t-test"', printed)
        self.assertIn('t.test(x, y, var.equal = TRUE): method = "Two Sample t-test"', printed)
        self.assertIn("R version 4.4.1", printed.split("\n# 2.")[0])
        self.assertIn('(R 4.4.1: called with two samples and nothing else, it answers "Welch Two Sample t-test")', paragraph)
        versions = re.search(r"R version 4\.4\.1 \(2024-06-14\); edgeR (\S+); DESeq2 (\S+); limma (\S+)", printed).groups()
        self.assertIn(f"edgeR {versions[0]} and DESeq2 {versions[1]} stop", paragraph)
        self.assertIn(f"limma {versions[2]} fits the model", paragraph)
        for quoted in ("Design matrix not of full rank", "the model matrix is not full rank", "Coefficients not estimable: conditionb"):
            self.assertIn(quoted, printed)
            self.assertIn(f'"{quoted}"', paragraph)
        self.assertIn("limma, lmFit: columns whose coefficient is NA for every gene: conditionb", printed)
        self.assertEqual(len(re.findall(r"on ~ condition: no error", printed)), 3)
        self.assertIn("each fitted its model and said nothing", paragraph)
        for script in ("t_test_default.R", "a_design_that_cannot_be_estimated.R"):
            self.assertTrue((REPLICATION / "other_software" / script).is_file(), script)

    def test_every_statement_about_another_program_names_what_it_rests_on(self):
        paragraph = self.paragraph("R [")
        # nothing is said of a program that was neither run nor read: no day on which a version was "looked at"
        self.assertNotIn("looked at", paragraph)
        self.assertNotIn("JASP", self.body + self.references)
        # jamovi stands by a run of the R package that holds its analyses, and the sentence says what the run printed
        printed = (REPLICATION / "other_software" / "what_they_printed.txt").read_text(encoding="utf-8")
        run = printed[printed.index("jmv_t_test_default.R"):]
        r_version = re.search(r"R version ([\d.]+)", run).group(1)
        jmv_version = re.search(r"(?m)^jmv ([\d.]+);", run).group(1)
        self.assertIn(f"its t-test for independent samples (jmv {jmv_version} under R {r_version}), called with two samples and nothing else, "
                      "answers Student's t-test, and its checks of normality and of equal variances are arguments that are off unless they "
                      "are asked for.", paragraph)
        self.assertRegex(run, r"len\s+Student's t\s+1\.915268\s+58\.00000\s+0\.0603934")
        self.assertNotIn("Welch's t", run.split("the defaults of the arguments")[0])
        self.assertIn("students = TRUE; welchs = FALSE; mann = FALSE; norm = FALSE; eqv = FALSE; qq = FALSE;", run)
        self.assertIn("assum$norm (visible: FALSE", run)
        self.assertIn("assum$eqv (visible: FALSE", run)
        self.assertRegex(self.references, rf"(?m)^\d+\. Selker R, Love J, Dropmann D\. jmv: The 'jamovi' Analyses\. R package version {re.escape(jmv_version)}\. ")
        self.assertTrue((REPLICATION / "other_software" / "jmv_t_test_default.R").is_file())
        self.assertIn("a request can switch off the checks of the distribution (`check_assumptions`), and not those of the design", paragraph)
        self.assertNotIn("unless it is switched off", self.body)


class TheReferencesTest(Texts):
    def test_the_list_is_numbered_without_a_gap_and_every_reference_is_cited(self):
        numbers = [int(n) for n in re.findall(r"(?m)^(\d+)\. ", self.references)]
        self.assertEqual(numbers, list(range(1, 45)))
        cited = {int(n) for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", self.body) for n in re.split(r"\s*,\s*", group)}
        self.assertEqual(cited, set(numbers))

    def test_the_three_that_came_and_the_five_that_left(self):
        for doi in ("10.1515/1544-6115.1826", "10.1093/nar/gkaf018", "10.1093/nar/gkv007"):
            self.assertEqual(self.references.count(f"doi:{doi}"), 1, doi)
        for gone in ("DerSimonian", "Baker M.", "Open Science Collaboration", "Ioannidis", "Nickerson"):
            self.assertNotIn(gone, self.references, gone)
        self.assertIn("A Simple Test for Heteroscedasticity and Random Coefficient Variation.", self.references)
        self.assertIn("R: A Language and Environment for Statistical Computing. Version 4.4.1.", self.references)
        self.assertIn("R package version 0.1.5. 2026. doi:10.32614/CRAN.package.papaja", self.references)

    def test_what_the_engines_fit_stands_with_its_references(self):
        number = {key: int(re.search(rf"(?m)^(\d+)\. [^\n]*{re.escape(doi)}", self.references).group(1))
                  for key, doi in (("quasi-likelihood", "10.1515/1544-6115.1826"), ("edgeR 4", "10.1093/nar/gkaf018"),
                                   ("limma", "10.1093/nar/gkv007"), ("edgeR", "10.1093/bioinformatics/btp616"),
                                   ("DESeq2", "10.1186/s13059-014-0550-8"), ("voom", "10.1186/gb-2014-15-2-r29"))}
        first = int(re.search(r"(?m)^(\d+)\. Benjamini Y, Hochberg Y\.", self.references).group(1))
        paragraph = self.paragraph("**Count models for RNA-seq counts.**")
        self.assertIn(f"edgeR [{number['edgeR']}, {number['edgeR 4']}] and DESeq2 [{number['DESeq2']}] fit negative binomial generalized "
                      f"linear models, edgeR by its quasi-likelihood method [{number['quasi-likelihood']}]; limma-voom [{number['voom']}, "
                      f"{number['limma']}] fits a linear model to the log counts per million, with precision weights from the mean-variance "
                      "trend, is the default where the subject is a random block, and is offered for the other two designs as well.", paragraph)
        self.assertIn(f"p-values are adjusted by the Benjamini-Hochberg method [{first}].", paragraph)


class TheRuleOnTheChoiceOfATestTest(Texts):
    def test_what_the_article_on_the_test_of_normality_found_is_given_whole(self):
        number = int(re.search(r"(?m)^(\d+)\. Rochon J, Gondan M, Kieser M\.", self.references).group(1))
        self.assertIn("A preliminary test of normality seriously alters the conditional Type I error rates of the test that it selects, "
                      "parametric or rank-based, while the overall Type I error rate of the whole two-stage procedure stayed within "
                      f"acceptable limits in the examples that were studied [{number}]", self.flat)

    def test_the_choice_by_hand_is_said_in_the_rule_in_the_limitations_and_under_the_names_of_the_panel(self):
        self.assertIn("A user who requests the named test because of the finding has made the two-stage choice by hand, and Guardian's panel "
                      "says so: under the tests that it names beside a reported finding stands that choosing a test after its assumption "
                      "check was seen can change its error rate.", self.flat)
        self.assertIn("has made the two-stage choice by hand, which can change its error rate.", self.flat)
        panel = (ROOT / "frontend/src/components/Guardian/theAnswer.js").read_text(encoding="utf-8")
        sentence = " ".join(re.findall(r"'([^']*)'", panel[panel.index("export const CHOOSING_AFTER_THE_CHECK ="):].split(";")[0]))
        self.assertIn("Choosing a test after its assumption check was seen can change its error rate", " ".join(sentence.split()))
        self.assertNotIn("does not keep", self.flat)

    def test_the_principle_names_no_recommendation(self):
        principles = self.paragraph("Guardian is designed around four principles")
        self.assertIn("(3) *Naming without choosing*: an answer names another test in two cases and runs it in neither: after a stop, the "
                      "test that fits the design; beside a finding that is reported, the test that does not make the assumption in question",
                      principles)
        self.assertNotIn("recommendation", principles)
        self.assertNotIn("Actionability", self.body)


class WhatTheArticleShowsTest(Texts):
    def test_the_limitations_say_what_guardian_does_not_do(self):
        limits = self.body[self.body.index("### Limitations\n"):self.body.index("## Conclusions\n")]             # a paragraph for each limit
        for said in ("*The unit of analysis is declared, not tested:* Guardian does not test from the values whether observations are "
                     "independent.", "*Routes that do not ask Guardian:*", "*The named test:*", "*The count model itself:*",
                     "*What the article does not show:* we have not studied whether Guardian changes what analysts do, or how often an "
                     "analysis that it lets pass is right."):
            self.assertIn(said, limits, said)
        self.assertNotIn("the independence validator tests only lag-1 autocorrelation", self.body)

    def test_the_two_tools_for_manuscripts_and_the_two_things_that_the_article_shows(self):
        self.assertIn("Neither of the two tools for manuscripts has been evaluated on independent manuscripts, and their output is not to be "
                      "read as a verification of a manuscript.", self.flat)
        contributions = self.paragraph("The article shows two things.")
        self.assertIn("The second is the declaration of the unit of analysis", contributions)
        self.assertNotIn("primary contribution", self.body)
        self.assertIn("This case study shows a check of the design of such an analysis", self.flat)
        self.assertNotIn("statistical validation layer", self.body)

    def test_the_text_does_not_say_that_guardian_validates_ensures_or_verifies(self):
        places = re.findall(r"(?i)[^.]*\b(?:validat\w*|ensur\w*|verif\w*)[^.]*", self.body)
        allowed = ("does not verify an analysis", "the Analyzer and the Verifier", "not to be read as a verification",
                   "does not validate the t-test that passes it", '"declared, read from the requested test, not verified"',
                   "### Validation methodology", "### Validation against reference implementations",
                   "Validation summary against reference implementations",                                  # the head of Table 3
                   "were verified against exhaustive enumeration")
        for place in places:
            self.assertTrue(any(kept in place for kept in allowed), place.strip()[:160])
