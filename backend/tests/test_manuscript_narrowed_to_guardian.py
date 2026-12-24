"""
The article is narrowed to Guardian: the checks before a test, and the design check for count models.

StickForStats has other parts (teaching modules, further analysis modules, and two tools for
manuscripts). The article names them in one paragraph of its Implementation, makes no claim about
them and does not evaluate them. Every passage, table, figure and reference that described or
evaluated them left the manuscript and Additional file 1 on 17 December 2026.

This file holds the narrowed article to that:

- the main text names the other parts in that one paragraph and nowhere else;
- what left is gone, and the figures, the tables and the references are numbered in order, each
  reference cited;
- the abstract has the journal's form and length, gives no statistic of a single test, and claims
  neither the verification of an analysis nor reproducibility;
- the paragraph on what follows from a finding and on the score says what part S1.1.2 of
  Additional file 1 says;
- each sentence of the Conclusions names, in its note to the author, the result that carries it;
- the site needs no account, the README no longer names a comparison that was never made, and
  the files of the benchmark that left the article are gone from the replication package.
"""

import re
from pathlib import Path

import yaml
import numpy as np
from django.test import SimpleTestCase
from scipy import stats

from core.guardian.guardian_core import GuardianCore

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
NOTE = re.compile(r"<!--.*?-->", re.S)
THE_PARAGRAPH = ("Guardian is one part of StickForStats, a web platform for statistical analysis with a client in the browser, a server and a worker "
                 "for long-running jobs. The platform has other parts: teaching modules, further analysis modules, and two tools for manuscripts, "
                 "the Analyzer and the Verifier. This article makes no claim about them and does not evaluate them. They are named here so that a "
                 "reader who opens the site knows what belongs to the article and what does not. Neither of the two tools for manuscripts has "
                 "been evaluated on independent manuscripts, and their output is not to be read as a verification of a manuscript.")
# The words by which the article named the other parts of the platform, their tools and what was shown with them.
THE_OTHER_PARTS = ("teaching module", "further analysis module", "Analyzer", "Verifier", "Statistical Quality Score", "Paper Parser", "Statistical Advisor",
                   "AI advisor", "SmartProfiler", "manuscript review", "manuscript-review", "manuscript module", "manuscript validator", "survival analysis",
                   "causal inference", "power analysis", "power-analysis", "Bayesian", "meta-analysis", "multiple testing correction",
                   "multiple-testing module", "browser extension", "forest plot", "volcano plot", "magnesium", "retrospective verification", "G*Power",
                   "metafor", "command-line")
NAMED_IN_THE_PARAGRAPH = ("teaching module", "further analysis module", "Analyzer", "Verifier")
GONE = ("### Platform architecture", "### Biomedical analysis suite", "### Platform comparison",
        "### Retrospective verification accuracy on published manuscripts", "### Future directions", "fig1_architecture", "fig4_", "Feature comparison",
        "Classification of the 33 claims", "Head-to-head on the same 20-article corpus")
BENCHMARK_FILES = ("calibration_partB_rmethods.R", "calibration_figure.py", "calibration_partA_results.json", "calibration_partB_results.json",
                   "calibration_benchmark.png", "calibration_benchmark.pdf", "CALIBRATION_BENCHMARK_MEMO.md",
                   "independence_permutation_sensitivity_results.json", "INDEPENDENCE_PERMUTATION_SENSITIVITY_MEMO.md", "MANUSCRIPT_EDITS_independence.md",
                   "PI_REPLY_DRAFT_independence.md", "BGPT_REVIEW_RESPONSE.md")


def cited_in(text):
    found = set()
    for group in re.findall(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]", text):
        for piece in group.split(","):
            ends = [int(end) for end in re.split(r"\s*[–-]\s*", piece.strip())]
            found |= set(range(ends[0], ends[-1] + 1))
    return found


class Narrowed(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.raw = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        cls.manuscript = NOTE.sub("", cls.raw)
        cls.main, rest = cls.manuscript.split("\n## References\n", 1)
        cls.references = rest.split("\n## Additional files")[0]
        cls.supplement = NOTE.sub("", (PAPER / "additional_file_1.md").read_text(encoding="utf-8"))

    def the_paragraph(self, beginning, text=None):
        found = [p for p in (self.manuscript if text is None else text).split("\n\n") if p.lstrip().startswith(beginning)]
        self.assertEqual(len(found), 1, f"{len(found)} paragraphs begin: {beginning[:60]}")
        return found[0].strip()


class TheOtherPartsOfThePlatform(Narrowed):

    def test_one_paragraph_of_the_implementation_names_them_and_claims_nothing(self):
        self.assertEqual(self.main.count(THE_PARAGRAPH), 1)
        implementation = self.main[self.main.index("## Implementation\n"):self.main.index("## Results\n")]
        self.assertIn("### The platform around Guardian\n\n" + THE_PARAGRAPH + "\n\n### The Guardian system\n", implementation)
        self.assertIn("This article makes no claim about them and does not evaluate them.", THE_PARAGRAPH)
        self.assertNotRegex(THE_PARAGRAPH, r"\d")                                # no count and no number of theirs

    def test_the_main_text_names_them_nowhere_else(self):
        # They are named in the one paragraph of the Implementation and, since 23 Dec 2026, in one limit, which says that
        # they have known issues and that the article makes no claim about them.
        the_limit = ("*The other parts of the platform:* the teaching modules, the further analysis modules and the two tools for manuscripts are "
                     "not assessed by Guardian. Some of their pages and routes do not work as they say; the repository lists what is known in the "
                     "file `KNOWN_ISSUES.md`, and this article makes no claim about them.")
        self.assertEqual(self.main.count(the_limit), 1)
        elsewhere = self.main.replace(THE_PARAGRAPH, "").replace(the_limit, "")
        for name in THE_OTHER_PARTS:
            self.assertNotIn(name.lower(), elsewhere.lower(), name)
        for name in NAMED_IN_THE_PARAGRAPH:
            self.assertEqual(self.main.replace(the_limit, "").lower().count(name.lower()), 1, name)
        # the Background speaks of statcheck as a tool of others, once; its sentence on meta-analyses as a practice of the field has left
        self.assertEqual(elsewhere.lower().count("meta-analys"), 0)
        self.assertEqual(elsewhere.count("statcheck"), 1)

    def test_what_described_or_evaluated_them_is_gone(self):
        for gone in GONE:
            self.assertNotIn(gone, self.raw, gone)
        self.assertEqual(re.findall(r"(?m)^## (.+)$", self.main)[:5], ["Abstract", "Keywords", "Background", "Implementation", "Results"])
        self.assertEqual(re.findall(r"(?m)^### (.+)$", self.main[self.main.index("## Results\n"):self.main.index("## Discussion\n")]),
                         ["Validation against reference implementations", "Case Study 1: CRISPR genome editing strategy comparison",
                          "Case Study 2: Synovial sarcoma RNA-seq, with the patient in the design of a count model", "Case study summary",
                          "Software testing and continuous integration"])
        self.assertEqual(re.findall(r"(?m)^### (.+)$", self.main[self.main.index("## Discussion\n"):self.main.index("## Conclusions\n")]),
                         ["Contributions in context", "Relevance to computational biology", "Comparison with alternative approaches", "Limitations"])

    def test_additional_file_1_lost_the_parts_on_them(self):
        parts = re.findall(r"(?m)^### (S1\.2\.\d) (.+)$", self.supplement)
        self.assertEqual(parts, [("S1.2.1", "Installation"), ("S1.2.2", "Guardian's answer over the API"),
                                 ("S1.2.3", "A rank test, beside R's"),
                                 ("S1.2.4", "The calls of the client, and the earlier client of PyPI"),
                                 ("S1.2.5", "The unit of analysis over the API: the request of Case Study 1")])
        for gone in ("Command-line manuscript checking", "High-precision descriptive statistics", "Supplementary Case Study 2", "Fig. S1", "magnesium",
                     "Egger", "Viechtbauer"):
            self.assertNotIn(gone, self.supplement, gone)
        # the supplementary case study of the wine data left the article too, and the worked genomics example is section S1.6
        for gone in ("One further case study is given here in full", "Supplementary Case Study 1", "holds one supplementary case study"):
            self.assertNotIn(gone, self.supplement, gone)
        # the description of the file at the end of the manuscript follows
        description = self.the_paragraph("- **File name:** Additional file 1")   # the four fields that the journal asks for
        for says in ("(S1.2) Programmatic access: usage examples of the Python client of the repository (`sdk/python`, version 1.3.0);",
                     "(S1.6) A worked genomics example: the RNA-seq study of Case Study 2 from its GEO accession",
                     "with the table of the two runs of the four analyses of Case Study 2 (Table S1)."):
            self.assertIn(says, description)
        self.assertEqual(re.findall(r"\((S1\.\d)\)", description), [f"S1.{n}" for n in range(1, 7)])
        self.assertIn("A single supporting document with six sections", description)


class TheNumbersInOrder(Narrowed):

    def test_the_figures_and_the_tables_are_numbered_in_order_and_every_pointer_has_its_object(self):
        figures = re.findall(r"!\[\*\*Fig\. (\d+)\. [^\]]*\]\((figures/[^)]+)\)", self.raw)
        self.assertEqual([number for number, _file in figures], ["1", "2", "3"])
        # every file carries the number of its figure
        self.assertEqual([file for _number, file in figures], ["figures/Fig1.png", "figures/Fig2.png",
                                                               "figures/Fig3.png"])
        for _number, file in figures:
            self.assertTrue((PAPER / file).is_file(), file)
        tables = re.findall(r"(?m)^\*\*Table (\d+)\. ", self.manuscript)
        self.assertEqual(tables, ["1", "2", "3", "4", "5", "6"])
        self.assertEqual({int(n) for n in re.findall(r"\bFig\. (\d+)", self.main)} - {1, 2, 3}, set())
        self.assertEqual({int(n) for n in re.findall(r"\bTable (\d+)\b", self.main)} - {1, 2, 3, 4, 5, 6}, set())
        for heading, number in (("Validation summary against reference implementations.", 3), ("TOPSIS composite scores by editing modality", 4),
                                ("Case Study 2: how far the four analyses agree, pair by pair.", 5), ("Summary of the findings of the two case studies.", 6)):
            self.assertIn(f"**Table {number}. {heading}", self.manuscript)

    def test_the_references_are_numbered_in_order_and_each_is_cited(self):
        numbers = [int(n) for n in re.findall(r"(?m)^(\d+)\. ", self.references)]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(len(numbers), 44)
        cited = cited_in(self.main)
        self.assertEqual(sorted(set(numbers) - cited), [])                        # none stands without a sentence that cites it
        self.assertEqual(sorted(cited - set(numbers)), [])                        # and no sentence cites a reference that is not there
        entry = dict(re.findall(r"(?m)^(\d+)\. (.+)$", self.references))
        # those of the parts that left are gone, and three that no sentence cited
        for gone in ("Egger M", "Sterne JAC", "Viechtbauer W", "Faul F", "Wald A", "Cohen J. Statistical Power", "Tomczak M",
                     # five more lost their last citation when the Background was written again
                     "DerSimonian R", "Baker M", "Open Science Collaboration", "Ioannidis JPA", "Nickerson RS"):
            self.assertFalse(any(text.startswith(gone) for text in entry.values()), gone)
        for number, begins in ((2, "Zimmerman DW"), (27, "Breusch TS"), (41, "Cortez P"), (42, "Chen Y, Su Y"), (14, "Delacre M"), (33, "Robinson MD"),
                               (39, "Smyth GK"), (36, "Lund SP"), (34, "Chen Y, Chen L"), (38, "Ritchie ME")):
            self.assertTrue(entry[str(number)].startswith(begins), (number, entry[str(number)][:40]))

    def test_the_list_of_abbreviations_holds_those_that_the_text_uses_and_no_other(self):
        listed = self.the_paragraph("ABE: adenine base editing")
        text = self.main.replace(listed, "")

        def used(short):                                                          # alone or in the plural ("GLMs")
            return re.search(rf"(?<![A-Za-z0-9-]){re.escape(short)}s?(?![A-Za-z0-9])", text) is not None

        names = [item.split(":")[0].strip() for item in listed.rstrip(".").split(";")]
        # written by paper/bmc_bioinformatics/list_the_abbreviations.py from the text (tests.test_manuscript_the_form_of_the_journal)
        self.assertEqual(names, ["ABE", "AI", "ANOVA", "API", "BE", "CI", "CONSORT", "CRISPR", "cssDNA", "DOI", "DSB", "FPKM", "GEO", "GLM", "HDR",
                                 "iPSC", "JARS-Quant", "NCBI", "OLS", "OSF", "PE", "REST", "RNA-seq", "SD", "ssODN", "TOPSIS", "TPM", "UCI"])
        for short in names:
            self.assertTrue(used(short), short)
        # those that the list of the submitted version held beside them left with the last sentence that used them
        # ("SDK" with the sentence on the Python client, which the text now calls a client)
        for gone in ("APC", "BH", "CPM", "FDR", "FWER", "ICH-E9", "IQR", "log2FC", "MI", "OR", "RCT", "REML", "SDK", "STROBE"):
            self.assertNotIn(gone, names)
            self.assertFalse(used(gone), gone)
        self.assertIn("for regression diagnostics and GLMs.", text)                # the one place of that abbreviation: in the plural


class TheAbstract(Narrowed):

    def paragraphs(self):
        abstract = self.manuscript[self.manuscript.index("## Abstract\n"):self.manuscript.index("## Keywords\n")]
        return [p.strip() for p in abstract.split("\n\n") if p.strip() and not p.startswith("#") and p.strip() != "---"]

    def test_it_has_the_journals_form_and_length(self):
        paragraphs = self.paragraphs()
        self.assertEqual([p.split(":**")[0] for p in paragraphs], ["**Background", "**Results", "**Conclusions"])
        self.assertLessEqual(sum(len(p.split()) for p in paragraphs), 350)

    def test_it_gives_no_statistic_of_a_single_test_and_claims_no_more_than_the_article_holds(self):
        abstract = " ".join(self.paragraphs())
        for statistic in ("p = ", "p < ", "chi-square", "t = ", "F = ", "Egger", "Friedman"):
            self.assertNotIn(statistic, abstract, statistic)
        # no claim of the verification of an analysis, and none of reproducibility: it says what Guardian does not do
        self.assertEqual(re.findall(r"[^.]*\bverif\w*[^.]*\.", abstract), [" It does not verify an analysis: what it could not check it reports as not assessed."])
        for word in ("reproducib", "irreproducib", "validated", "ensures", "every analysis", "manuscript", "meta-analysis"):
            self.assertNotIn(word, abstract.lower(), word)
        for stays in ("until the unit of analysis is declared", "No test is chosen by a preliminary test.",
                      "Guardian stopped the tests for independent groups and named the blocked ones."):
            self.assertIn(stays, abstract)

    def test_the_title_stands_until_another_is_chosen_and_the_keywords_are_those_of_the_narrowed_article(self):
        self.assertTrue(self.raw.startswith("# StickForStats Guardian: assumption checks before a statistical test and a design check before an "
                                            "RNA-seq count model\n"))
        for gone in ("automated statistical assumption validation", "for reproducible computational biology"):
            self.assertNotIn(gone, self.manuscript)
            self.assertNotIn(gone, self.supplement)
        self.assertIn("**StickForStats Guardian: assumption checks before a statistical test and a design check before an RNA-seq count model**",
                      self.supplement)
        keywords = self.the_paragraph("Statistical assumptions; Assumption checking;").splitlines()[0]
        self.assertEqual(keywords, "Statistical assumptions; Assumption checking; Unit of analysis; Paired design; RNA-seq; Differential expression; "
                         "Count models; Open-source software")


class WhatFollowsFromAFindingAndTheScore(Narrowed):

    def test_the_paragraph_says_what_part_s1_1_2_of_additional_file_1_says(self):
        paragraph = self.the_paragraph("**What follows from a finding, and the score.**")
        after = self.manuscript[self.manuscript.index(paragraph) + len(paragraph):]
        formula, closing = [p.strip() for p in after.split("\n\n")[1:3]]
        self.assertEqual(formula, "C = max(0, 1 - sum of the weights / (k x 3.0 x 1.2))")
        part = self.supplement[self.supplement.index("### S1.1.2 "):self.supplement.index("### S1.1.3 ")]
        flat = " ".join(part.split())
        # the weights, the formula and the four values are those of the part
        self.assertIn("with the weights critical 3.0, warning 2.0 and minor 1.0", flat)
        self.assertIn("minor, warning or critical, with the weights 1.0, 2.0 and 3.0", paragraph)
        self.assertIn("/ (*k* × 3.0 × 1.2))", flat)
        values = re.findall(r"(?m)^\| [^|]+ \| ([0-9.]+) \|$", part)
        self.assertEqual(values, ["1.0", "0.722", "0.444", "0.167"])
        self.assertIn(f"The score is {values[0]} with no such finding, and {values[1]}, {values[2]} and {values[3]} where the findings are all minor, "
                      "all warnings or all critical", closing)
        # what a severity decides: nothing. Both say it, and both say when no score is shown
        self.assertIn("A finding stops a test only where the rule of the registry says so (Table 2). Every other finding is reported with the result, "
                      "whatever its severity.", paragraph)
        self.assertIn("The severity does not decide what happens to the analysis.", flat)
        self.assertIn("It is a summary for display and no probability, and it decides nothing", closing)
        self.assertIn("It is a summary for display and no probability.", flat)
        self.assertIn("The score gates nothing", flat)
        self.assertIn("when the test is stopped, and when an assumption of the test was not assessed (Additional file 1, part S1.1.2).", closing)
        self.assertIn("when the test is stopped, and when an assumption of the test was not assessed", flat)

    def test_the_old_paragraph_on_routing_by_severity_is_gone(self):
        for gone in ("Routing is decided entirely by severity", "AutonomousCascadeEngine", "re-routes to a nonparametric alternative", "one of thirteen values",
                     "W_max", "an analysis proceeds if and only if no violation is graded critical"):
            self.assertNotIn(gone, self.manuscript, gone)


class TheConclusions(Narrowed):

    def test_each_sentence_names_in_its_note_the_result_that_carries_it(self):
        # Until the marks for the authors' reading went out (24 Dec 2026), each sentence of the Conclusions stood behind a
        # note that named the result that carries it. The notes are kept here: what carries the sentence, and how it begins.
        carried_by = [
            ("the registry of the 18 procedures, Table 1 and Table 2",
             "Guardian checks the assumptions of a requested test before t"),
            ("the four rules of the paragraph \"Which test runs\", and Table 2",
             "No test is chosen by a preliminary test, and a finding stops"),
            ("Case Study 1",
             "What the values cannot show has to be declared: in the compa"),
            ("Case Study 2, Table 5 and Table 6",
             "For RNA-seq counts Guardian's design check comes first, and "),
            ("rule (4) of \"Which test runs\", the answer of the design check, and the Limitations",
             "Guardian does not verify an analysis: a check that could not"),
            ("\"Availability and requirements\"",
             "The software is MIT-licensed and openly available, so that t"),
        ]
        start = self.raw.index("## Conclusions\n") + len("## Conclusions\n")
        paragraph = NOTE.sub("", self.raw[start:self.raw.index("## Availability and requirements\n")]).strip()
        begins = [paragraph.index(beginning) for _carried, beginning in carried_by]
        self.assertEqual(begins, sorted(begins))
        self.assertEqual(begins[0], 0)                                    # nothing of it stands before the first of the six
        ends = begins[1:] + [len(paragraph)]
        pieces = [(carried, paragraph[a:b]) for (carried, _beginning), a, b in zip(carried_by, begins, ends)]
        self.assertEqual(len(pieces), 6)
        self.assertEqual(paragraph, "".join(sentence for _carried, sentence in pieces))
        for carried, sentence in pieces:
            self.assertEqual(len(re.findall(r"[.:] [A-Z]", sentence.strip())) <= 1, True, sentence[:60])   # one sentence, at most with a colon
        named = " | ".join(carried for carried, _sentence in pieces)
        for result in ("Table 1 and Table 2", "the paragraph \"Which test runs\"", "Case Study 1", "Case Study 2, Table 5 and Table 6",
                       "rule (4) of \"Which test runs\"", "\"Availability and requirements\""):
            self.assertIn(result, named)
        # the results that the notes name stand in the article
        for stands in ("**Which test runs.**", "### Case Study 1:", "### Case Study 2:", "**Table 5. Case Study 2:", "**Table 6. Summary",
                       "## Availability and requirements"):
            self.assertIn(stands, self.manuscript)
        text = NOTE.sub("", paragraph)
        self.assertIn("Guardian does not verify an analysis:", text)
        for claimed in ("reproducib", "every analysis", "auditable", "flagged a methodological issue in every case"):
            self.assertNotIn(claimed, text)


class TheSiteAndTheFilesAround(Narrowed):

    def test_the_site_needs_no_account_and_the_ci_has_no_gate_of_a_closed_test(self):
        self.assertIn("- **Project home page:** https://github.com/visvikbharti/stickforstats_new (hosted instance: https://stickforstats.com, open to "
                      "every visitor without a password; in version 1.3.0 no page that computes an analysis asks for an account)", self.manuscript)
        self.assertNotIn("it needs no account and no password", self.manuscript)
        # the page of the advanced tests, which computes tests, has an entry of its own without a guard; the entries that
        # ask for an account are held as a list by a test of the client
        routes = (ROOT / "frontend" / "src" / "routes" / "routeConfig.js").read_text(encoding="utf-8")
        own = re.search(r"(?m)^  \{ path: '/statistics/advanced-tests', [^\n]*\},$", routes).group(0)
        self.assertNotIn("protected", own)
        self.assertEqual(len(re.findall(r"(?m)^  \{ path: '[^']+',[^\n]* protected: true[,\s]", routes)), 11)
        self.assertTrue((ROOT / "frontend" / "src" / "routes" / "__tests__" / "theGuardedRoutes.test.jsx").is_file())
        self.assertNotIn("closed-beta", self.manuscript)
        said = re.findall(r"The CI pipeline has (\w+) jobs \(([^)]*)\)", self.manuscript)
        self.assertEqual(said, [("twelve", "a check that no secret of the host is tracked, three lint, three test, an end-to-end suite, the start "
                                           "that the README gives for a trial on one machine with one computed test, a build of the Docker "
                                           "images, their push to the registry, and a last job that stands for a deploy to a staging site and so "
                                           "far only prints the names of the images")])
        self.assertNotIn("a staging deploy)", self.manuscript)
        jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]
        self.assertEqual(len(jobs), 12)
        self.assertEqual(sorted(name for name in jobs if "lint" in name or name.endswith("-test")),
                         ["backend-lint", "backend-test", "frontend-lint", "frontend-test", "sdk-lint", "sdk-test"])
        self.assertIn("local-start", jobs)
        # the last job deploys nothing: its one step prints three lines, two of them the names of the images
        last = jobs["staging-deploy"]
        self.assertEqual(list(jobs)[-1], "staging-deploy")
        self.assertEqual([sorted(step) for step in last["steps"]], [["name", "run"]])
        lines = last["steps"][0]["run"].strip().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.startswith("echo ") for line in lines), lines)
        self.assertEqual(sum("Image: ghcr.io/" in line for line in lines), 2)
        self.assertEqual(jobs["host-secrets"]["name"], "Host secrets not tracked")
        self.assertEqual((sum(name.endswith("-lint") for name in jobs), sum(name.endswith("-test") for name in jobs),
                          sum(name.startswith("docker-") for name in jobs)), (3, 3, 2))

    def test_the_readme_names_no_comparison_with_gpower_in_its_table_and_its_steps_go_up_a_folder(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        # the table of agreements, which no script printed, has left the README altogether
        self.assertNotIn("| Test | Reference | Agreement |", readme)
        # and so has its section "Validation"
        self.assertNotIn("\n## Validation\n", readme)
        self.assertNotIn("G*Power", readme)
        lines = readme.splitlines()
        first = lines.index("cd stickforstats_new/backend")
        steps = [line for line in lines[first:first + 20] if line.startswith("cd ")]
        self.assertEqual(steps, ["cd stickforstats_new/backend", "cd ../frontend"])

    def test_the_files_of_the_benchmark_left_the_replication_package(self):
        folder = ROOT / "paper" / "replication" / "verification"
        for name in BENCHMARK_FILES:
            self.assertFalse((folder / name).exists(), name)
        readme = " ".join((ROOT / "paper" / "replication" / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("The other files of the benchmark (its stored results, its figure and the script that drew it, its part in R and its notes) are in "
                      "that archive too, and no longer here.", readme)
        self.assertIn("git tag `v1.2.0`, DOI 10.5281/zenodo.21797621", readme)


class OneWordForOneStatus(Narrowed):
    """The status of a result is called by the word that the software gives it, in the article as in an answer."""

    def test_the_four_words_are_those_of_the_router(self):
        normal = [np.roll(stats.norm.ppf((np.arange(1, 21) - 0.5) / 20), roll) for roll in (0, 5)]
        wide = [normal[0], normal[1] * 4.0]
        said = {"declared_independent": True, "outcome_type": "continuous"}
        statuses = [GuardianCore().check(*request, **declared).status for request, declared in (
            ((normal, "student_t"), said), ((wide, "student_t"), said), ((normal, "student_t"), {}), ((normal[:1], "student_t"), said))]
        paragraph = self.the_paragraph("Guardian checks the assumptions of a test before the test is run, for the 18 procedures")
        self.assertEqual(re.findall(r'\("(\w+)"\)', paragraph), statuses)
        self.assertEqual(statuses, ["clear", "caveats", "unverified", "blocked"])

    def test_no_other_word_stands_in_the_place_of_unverified(self):
        self.assertIn('It is reported as not assessed and no confidence score is shown; the result reads "unverified", or "caveats" '
                      "where another check found something.", self.manuscript)
        # one quotation of an answer speaks of a declaration, not of a result
        quoted = '"declared, read from the requested test, not verified"'
        self.assertEqual(self.manuscript.count(quoted), 1)
        self.assertNotIn("not verified", self.manuscript.replace(quoted, ""))
