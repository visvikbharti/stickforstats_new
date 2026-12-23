"""
The sentences of the manuscript that said more than the software does, as they stand since 15 December 2026.

The manuscript said that assumptions are checked "before every statistical test", that "all
computations are validated", that a contract "ensures" and that the platform "ensures corrections
are applied correctly". Each such sentence was written again. This file holds the new sentences to
what they describe, and holds that the words they lost are gone.

Where Guardian is asked. The manuscript says: for the 18 procedures of its registry, on the routes
that ask it, and Additional file 1 lists the routes. The list is part S1.1.4 of that file, written
by ``paper/replication/routes_that_ask_guardian.py`` from the lists of the test that sorts every
route; it is held here to the script, and the script to the lists.

The list of the checks. It is written by ``paper/replication/methods_of_the_checks_from_the_registry.py``
from the registry and from the answers of the router, and is held here to the script. What the
script types (the reference beside a method, and the clause on the check that is made only for
rows declared to be in sequence) is held to the reference list and to the router.

The number of the calculations in the abstract is the number of the rows of the validation table,
and the script of that table counts a calculation once.

The statement on the use of AI stands word for word.
"""

import ast
import importlib.util
import re
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase

from core.guardian import procedures, router
from tests import test_every_route_is_sorted as routes

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
REPLICATION = ROOT / "paper" / "replication"
MARK = r"<!-- DRAFT, to be read by V\.B\. \([^)]*\): .*?-->"

SENTENCE = ("checks the assumptions of a test before the test is run, for the {procedures} procedures of its registry, on the routes that ask "
            "it{where}, and reports what it found with the result; an analysis outside the registry is said to be not assessed.")
STATEMENT = ("AI assistants (Claude and Claude Code, Anthropic) were used in this work. Most code changes of version 1.3.0 were written with the "
             "coding assistant under the direction of the first author. A change was accepted when the project's automated tests passed, when the "
             "tests caught deliberate faults put into the changed files (mutation testing) and, where a reference implementation exists (SciPy, R, "
             "edgeR, DESeq2, limma), when its results agreed with it. The assistants were also used to draft and edit text; all text was read and "
             "approved by the authors.")
# The paragraph said two things twice. Its old first sentence went, and so did the last sentence of the statement, which the paragraph's own
# last sentence says more fully.
WENT_FROM_THE_PARAGRAPH = ("Generative AI (Claude, Anthropic) was used to assist both software development and the drafting of this manuscript.",
                           "The authors take responsibility for the code and for the text.")
# The words that went, each with the sentence that stands in its place (None: nothing stands in its place).
WENT = {
    "a default precondition for every analysis": "We present StickForStats, an open-source web platform for statistical analysis. ",
    "ssumptions are checked automatically before every statistical test": None,
    "reroutes to an appropriate nonparametric alternative": None,
    "All computations are validated against SciPy and R": None,
    "confirming the absence of publication bias": None,     # the sentence on meta-analyses left when the Background was written again
    "The shape-similarity check is graded warning at most and never critical":
        "A finding of the check of similar shapes never stops a rank test: it is reported with the result (Table 2), so it informs the "
        "interpretation of the test without blocking it.",
    "normality and variance validators recommend exactly these rank tests": None,
    "critical for validation studies and extreme-value computations": "compute their statistics in decimal arithmetic of 50 digits at every request (Python's `decimal` module and "
                                                                      "mpmath 1.4.1 [32]); it is not an option of a request",
    "computed by the real backend at 50-decimal precision": "A two-sample t-test on two strongly right-skewed samples of 14 values each.",
    "were cross-validated against": None,                      # the comparison of the meta-analysis left with the narrowing of the article
    "all AI-suggested code was reviewed by the authors": None,
    "every statistical value was independently recomputed and checked against SciPy and R": None,
    "with an optional 50-decimal-digit precision mode": None,  # the sentence on what the platform ships left with the narrowing
    "Optional 50-digit precision mode": None,
    "All statistical calculations were validated against": "The calculations listed in Table 3 were compared with SciPy and statsmodels by calling "
                                                           "StickForStats' own API endpoints on fixed datasets",
    "against the exact solution StickForStats is correct to": "| Linear regression | coefficients | statsmodels OLS | own code | 13 |",
    "A Design Contract ensures": "A design contract states the aim that \"no statistical result may exist without an explicit, traceable assumption "
                                 "context\". It is not met everywhere yet:",
    "Guardian ensures valid analyses": None,                    # the paragraph on the Advisor and the Parser left with the narrowing
    "the platform ensures corrections are applied correctly": None,   # so did the third reason, on the multiple-testing module
    "is essential for high-throughput experiments": None,
    "Seven Python scripts and one R script independently verify all reported values":
        "The replication scripts under `paper/replication/` recompute the reported values.",
    "The methods of the seven checks": None,
    "Wald-Wolfowitz runs test [26]": None,
    "Combined IQR fencing and Z-score method": None,
}


def script(name):
    spec = importlib.util.spec_from_file_location(name, REPLICATION / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def without_marks(text):
    return re.sub(MARK, "", text, flags=re.S)


class Texts(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.raw = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        cls.manuscript = without_marks(cls.raw)
        cls.raw_supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        cls.supplement = without_marks(cls.raw_supplement)
        cls.body, cls.references = cls.manuscript.split("\n## References", 1)

    def once(self, sentence, text=None):
        found = (self.manuscript if text is None else text).count(sentence)
        self.assertEqual(found, 1, f"{found} times, not once: {sentence[:90]}")

    def the_paragraph(self, beginning, text=None):
        text = self.manuscript if text is None else text
        found = [paragraph for paragraph in text.split("\n\n") if paragraph.lstrip().startswith(beginning)]
        self.assertEqual(len(found), 1, f"{len(found)} paragraphs begin: {beginning[:60]}")
        return found[0]


class WhereGuardianIsAsked(Texts):

    def test_the_manuscript_says_it_in_three_places_in_the_same_words(self):
        count = len(procedures.REGISTRY)
        self.assertEqual(count, 18)
        sentence = SENTENCE.format(procedures=count, where=" (Additional file 1 lists them)")
        abstract = self.manuscript[self.manuscript.index("**Results:**"):self.manuscript.index("**Conclusions:**")]
        # the abstract says it without the pointer to the additional file: an abstract points to no file and to no table
        self.once("We present StickForStats, an open-source web platform for statistical analysis. Its Guardian system "
                  + SENTENCE.format(procedures=count, where=""), abstract)
        self.assertNotIn("Additional file", abstract)
        self.assertNotIn("Table ", abstract)                                # an abstract points to no table
        self.once("by a part of the platform that we call Guardian. Guardian " + sentence
                  + " On those routes the check is made by default and not on the analyst's initiative.")
        self.once("\nGuardian " + sentence + " On those routes the request is put to Guardian's router before the test is computed;")
        # nothing in the section contradicts it: no middleware intercepts a request
        for gone in ("the Guardian middleware intercepts the request", "When a user requests a statistical test"):
            self.assertNotIn(gone, self.manuscript)
        # a fourth place says it of the comparison with other software, in words of its own
        self.assertEqual(self.manuscript.count("on the routes that ask it"), 4)
        self.once("Guardian makes its checks with the request, on the routes that ask it, and reports the findings with the result;")
        self.assertEqual(self.manuscript.count(sentence), 2)                # the Background and the Implementation, with the pointer
        self.assertEqual(self.manuscript.count(SENTENCE.format(procedures=count, where="")), 1)          # the abstract, without it
        for gone in ("before every", "every analysis", "every statistical test"):
            self.assertNotIn(gone, self.manuscript)

    def test_additional_file_1_lists_the_routes_and_the_section_is_the_one_that_the_script_writes(self):
        written = script("routes_that_ask_guardian")
        self.assertEqual(self.raw_supplement.count(written.render()), 1)
        s1_1 = self.supplement[self.supplement.index("## S1.1 "):self.supplement.index("## S1.2 ")]
        self.assertIn("### S1.1.4 The routes that ask Guardian\n", s1_1)
        part = s1_1[s1_1.index("### S1.1.4 The routes that ask Guardian\n"):]
        self.assertTrue(part.rstrip().endswith("---"))
        section = part[part.index(written.BEGINS):part.index(written.ENDS)]
        # the lists that the script reads from the source of the test are the lists of the test
        lists = written.the_lists()
        self.assertEqual(lists, {"ASKS_GUARDIAN": sorted(routes.ASKS_GUARDIAN), "NOT_YET": sorted(routes.NOT_YET),
                                 "ASKS_THE_DESIGN_CHECK": sorted(routes.ASKS_THE_DESIGN_CHECK), "MARKED": sorted(routes.MARKED)})
        # every route of the three lists stands in the section once, and no other route does
        named = re.findall(r"(?m)^- `([^`]+)`$", section)
        self.assertEqual(sorted(named), sorted(routes.ASKS_GUARDIAN | routes.NOT_YET | routes.ASKS_THE_DESIGN_CHECK))
        self.assertEqual(len(named), len(set(named)))
        self.assertEqual(re.findall(r"\*\*(\d+) routes\*\*", section),
                         [str(len(routes.ASKS_GUARDIAN)), str(len(routes.NOT_YET)), str(len(routes.ASKS_THE_DESIGN_CHECK))])
        self.assertIn(f"\n{len(routes.MARKED)} further routes answer with an analysis that is not a procedure of the registry.", section)
        self.assertIn(f"A request for one of the {len(procedures.REGISTRY)} procedures of the registry is assessed by Guardian", section)
        # the second route of the design check is the address of a job, as the section says of it
        self.assertEqual([route in routes.THE_ADDRESS_OF_A_JOB for route in lists["ASKS_THE_DESIGN_CHECK"]], [False, True])
        # the route that the section names for a request of one's own is a route that asks Guardian
        self.assertIn("`POST /api/guardian/check/`", section)
        self.assertIn("api/guardian/check/", routes.ASKS_GUARDIAN)

    def test_another_list_of_routes_gives_another_section(self):
        written = script("routes_that_ask_guardian")
        lists = written.the_lists()
        moved = dict(lists, ASKS_GUARDIAN=lists["ASKS_GUARDIAN"] + ["api/v1/stats/ttest/"], NOT_YET=[r for r in lists["NOT_YET"] if r != "api/v1/stats/ttest/"])
        section = written.render(moved)
        self.assertNotEqual(section, written.render(lists))
        self.assertIn(f"**{len(lists['ASKS_GUARDIAN']) + 1} routes** of the server do so themselves", section)
        self.assertIn(f"**{len(lists['NOT_YET']) - 1} routes** compute a procedure of the registry", section)
        with self.assertRaises(SystemExit):
            written.the_lists("ASKS_GUARDIAN = {'a/'}\n")                   # a test without the other three lists
        with self.assertRaises(SystemExit):
            written.replace_in("no marker lines here", section)

    def test_the_routes_that_do_not_ask_are_counted_from_their_list_and_the_known_issues_name_them(self):
        self.once(f"It is not met everywhere yet: {len(routes.NOT_YET)} routes compute a procedure of the registry without asking Guardian themselves, "
                  "and KNOWN_ISSUES.md lists them. Zero lint errors across all codebases;")
        known = (ROOT / "KNOWN_ISSUES.md").read_text(encoding="utf-8")
        entry = known[known.index("### Routes that compute a procedure of the registry and do not ask Guardian themselves"):]
        entry = entry[:entry.index("\n### ", 5)] if "\n### " in entry[5:] else entry
        for route in routes.NOT_YET:
            self.assertIn(f"`POST /{route}`", entry, route)

    def test_the_description_of_additional_file_1_names_the_new_part(self):
        self.once("the severity weights with the contextual adjustment of a severity, and the routes of the server that ask Guardian;")


class TheListOfTheChecks(Texts):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = script("methods_of_the_checks_from_the_registry")
        cls.rendered = cls.script.render()

    def test_the_manuscripts_list_is_the_one_that_the_script_writes(self):
        self.assertEqual(self.raw.count(self.rendered), 1)
        entries = re.findall(r"(?m)^(\d+)\. \*\*([^*]+)\.\*\* (.+)$", self.rendered)
        kinds = {name for key in procedures.REGISTRY for name in procedures.requirements(key) + procedures.informational(key)}
        self.assertEqual([int(number) for number, _, _ in entries], list(range(1, len(kinds) + 1)))
        self.assertIn(f"The {len(kinds)} kinds of check are these,", self.rendered)
        # the list stands where the list of seven methods stood: under the paragraph on the registry's count, before Table 1
        before, after = self.raw.split(self.rendered)
        self.assertTrue(without_marks(before).rstrip().endswith("they are not among the 21."))
        self.assertTrue(without_marks(after).lstrip().startswith("Table 1 shows, for each of the 18 procedures of the registry"))

    def test_every_method_is_a_name_that_an_answer_of_the_router_gives(self):
        found = self.script.methods()
        given = {outcome.diagnostic for key, spec in procedures.REGISTRY.items()
                 for step in router.route(key, self.script.a_request(key, spec, procedures, router)).trace for outcome in step.outcomes}
        for kind, entry in found.items():
            self.assertTrue(entry["methods"], kind)
            for method in entry["methods"]:
                self.assertIn(method, given)
                if kind != "normality":
                    self.assertIn(method, self.rendered, kind)
        self.assertEqual(sorted(found), sorted({procedures.BOUND.get(a.diagnostic, a.name) for spec in procedures.REGISTRY.values()
                                                for a in spec.assumptions if a.diagnostic}))
        # the way a check is made is the kind of its assumptions in the registry
        for kind, entry in found.items():
            in_the_registry = {a.kind for spec in procedures.REGISTRY.values() for a in spec.assumptions
                               if a.diagnostic and procedures.BOUND.get(a.diagnostic, a.name) == kind}
            self.assertEqual(set(entry["kinds"]), in_the_registry, kind)
            self.assertEqual(len(in_the_registry), 1, kind)
        self.assertEqual({entry["kinds"][0] for entry in found.values()}, set(self.script.HOW))

    def test_normality_is_named_by_the_shapiro_wilk_test_up_to_its_largest_n_and_by_another_statistic_above(self):
        largest, above = self.script.above_the_shapiro_wilk_test()
        self.assertEqual((largest, above), (router.SHAPIRO_WILK_LARGEST_N, "Anderson-Darling"))
        self.assertIn(f"**Normality.** Computed from the values: Shapiro-Wilk [22] up to {largest:,} values and Anderson-Darling [23] above.", self.rendered)
        rng = np.random.default_rng(3)
        for values, name in ((largest, "Shapiro-Wilk"), (largest + 1, "Anderson-Darling")):
            decision = router.route("welch_t", router.make_context([rng.normal(0, 1, values), rng.normal(0, 1, values)],
                                                                   declared_independent=True, outcome_type="continuous"))
            self.assertEqual({o.diagnostic for step in decision.trace for o in step.outcomes if o.assumption == "normality"}, {name}, values)

    def test_a_reference_beside_a_method_is_the_reference_of_that_method(self):
        numbered = dict(re.findall(r"(?m)^(\d+)\. (.+)$", self.references))
        authors = {"Shapiro-Wilk": ["Shapiro"], "Anderson-Darling": ["Anderson"], "Brown-Forsythe (median-centred Levene)": ["Levene", "Brown"],
                   "Largest studentized residual (Grubbs' test)": ["Grubbs"], "Breusch-Pagan Test": ["Breusch"]}
        self.assertEqual(sorted(self.script.CITED), sorted(authors))
        for method, cited in self.script.CITED.items():
            numbers = re.findall(r"\d+", cited)
            self.assertEqual(len(numbers), len(authors[method]), method)
            for number, author in zip(numbers, authors[method]):
                self.assertTrue(numbered[number].startswith(author), (method, number))
            self.assertIn(f"{method} {cited}", self.rendered)
        self.assertIn("it is not the Durbin-Watson statistic [28]", self.rendered)
        self.assertTrue(numbered["28"].startswith("Durbin"))

    def test_the_lag_1_check_is_made_only_for_rows_declared_to_be_in_sequence(self):
        self.assertEqual(list(self.script.ONLY_WHEN), ["serial_independence"])
        self.assertIn("Lag-1 Autocorrelation (Pearson); made only when the rows are declared to be in the order of time or of a sequence;", self.rendered)
        rng = np.random.default_rng(5)
        x = rng.normal(0, 1, 40)
        y = 2 * x + rng.normal(0, 1, 40)
        status = {}
        for sequential in (False, True):
            decision = router.route("linear_regression", router.make_context([x, y], declared_independent=True, outcome_type="continuous",
                                                                             sequential=sequential))
            found = [o for step in decision.trace for o in step.outcomes if o.assumption == "serial_independence"]
            self.assertEqual(len(found), 1)
            status[sequential] = found[0].status
        self.assertIs(status[False], router.Status.NOT_APPLICABLE)
        self.assertIsNot(status[True], router.Status.NOT_APPLICABLE)
        # and only the linear regression has the check
        self.assertEqual([key for key, spec in procedures.REGISTRY.items() if any(a.diagnostic == "serial_independence" for a in spec.assumptions)],
                         ["linear_regression"])

    def test_another_registry_gives_another_list(self):
        class Renamed:
            """The router, with one of its methods under another name."""
            SHAPIRO_WILK_LARGEST_N = router.SHAPIRO_WILK_LARGEST_N
            make_context = staticmethod(router.make_context)

            @staticmethod
            def route(key, context):
                decision = router.route(key, context)
                for step in decision.trace:
                    for outcome in step.outcomes:
                        if outcome.diagnostic == "F test of a squared term":
                            object.__setattr__(outcome, "diagnostic", "Runs test")
                return decision
        changed = self.script.render(procedures, Renamed)
        self.assertNotEqual(changed, self.rendered)
        self.assertIn("**Linearity.** Computed from the values: Runs test.", changed)
        self.assertIn("**Linearity.** Computed from the values: F test of a squared term.", self.rendered)
        with self.assertRaises(SystemExit):
            self.script.replace_in("no marker lines here", self.rendered)

    def test_a_finding_of_similar_shapes_stops_no_rank_test_and_a_finding_of_normality_names_the_rank_test(self):
        paragraph = self.the_paragraph("A finding of the check of similar shapes never stops a rank test:")
        self.assertTrue(paragraph.endswith("Structurally, a finding of normality on a t-test or an ANOVA for independent groups names exactly these rank "
                                           "tests as the alternative (Table 2), so a stop on differing shapes would stop the test that Guardian had "
                                           "just named."))
        self.assertIn("Statistically, differing shapes do not invalidate Mann-Whitney U or Kruskal-Wallis;", paragraph)
        # a finding of similar shapes is reported with the result, for both rank tests, and for no other test
        have_it = {key: a.on_violation for key, spec in procedures.REGISTRY.items() for a in spec.assumptions if a.diagnostic == "similar_shapes"}
        self.assertEqual(have_it, {"mann_whitney_u": "warn", "kruskal_wallis": "warn"})
        # a finding of normality names the rank test, on the two t-tests and the two ANOVAs for independent groups
        named = {key: a.alternative for key, spec in procedures.REGISTRY.items() if spec.family in ("two_independent", "k_independent")
                 for a in spec.assumptions if a.name == "normality"}
        self.assertEqual(named, {"welch_t": "mann_whitney_u", "independent_t": "mann_whitney_u",
                                 "welch_anova": "kruskal_wallis", "one_way_anova": "kruskal_wallis"})
        table_2 = self.manuscript[self.manuscript.index("<!-- Table 2 begins."):self.manuscript.index("<!-- Table 2 ends. -->")]
        self.assertIn("normality (Mann-Whitney U test)", table_2)
        self.assertIn("normality (Kruskal-Wallis test)", table_2)


class TheNumberOfTheCalculations(Texts):

    def rows_of_table_4(self):
        table = self.manuscript[self.manuscript.index("**Table 3. "):]
        table = table[:table.index("\n\n", table.index("\n| "))]
        return [line for line in table.splitlines() if line.startswith("| ") and not line.startswith("| Test |")]

    def test_the_abstract_gives_the_number_of_the_calculations_of_our_own_code_in_the_validation_table(self):
        rows = [row.strip("| ").split(" | ") for row in self.rows_of_table_4() if not row.startswith("|---")]
        abstract = self.manuscript[self.manuscript.index("**Results:**"):self.manuscript.index("**Conclusions:**")]
        # a calculation that the platform hands to SciPy stays in the table, marked as delegated, and is not counted
        own = [row for row in rows if row[3] != "SciPy is called"]
        self.assertEqual([row[0] for row in rows if row[3] == "SciPy is called"], ["Shapiro-Wilk"])
        self.assertEqual({row[3] for row in own}, {"own code", "own code, with the p-value from SciPy"})
        self.assertEqual(re.findall(r"Numerical agreement with SciPy and statsmodels is reported for (\d+) calculations\.", abstract), [str(len(own))])
        self.assertEqual(len(own), len(rows) - 1)
        self.assertTrue(abstract.rstrip().endswith("calculations."))
        self.assertEqual(len(rows), len({row[0] for row in rows}))                       # a calculation has one row
        # the references of the table are the two that the abstract names: the meta-analysis, which was set against R, left with the narrowing
        self.assertEqual({"SciPy" if "SciPy" in row[2] else "statsmodels" if "statsmodels" in row[2] else row[2] for row in rows}, {"SciPy", "statsmodels"})
        self.assertNotIn("Meta-analysis", [row[0] for row in rows])


    def test_the_script_of_table_4_counts_a_calculation_once(self):
        source = (REPLICATION / "reference_agreement.py").read_text(encoding="utf-8")
        function = [node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == "calculations"]
        self.assertEqual(len(function), 1)
        scope = {}
        exec(compile(ast.Module(body=function, type_ignores=[]), "reference_agreement.py", "exec"), scope)     # the one function, not the script
        Row = type("Row", (), {"__init__": lambda self, code_path: setattr(self, "code_path", code_path)})
        rows = [Row("POST /a/"), Row("POST /b/"), Row("POST /b/"), Row("POST /c/")]
        self.assertEqual(scope["calculations"](rows), ["POST /a/", "POST /b/", "POST /c/"])
        self.assertIn('f"Calculations compared with a reference implementation: {len(counted)} "', source)
        # the meta-analysis, which the script compared twice, has no row in the table any more, and the script does not measure it
        self.assertNotIn("Meta-analysis", source)
        self.assertIn("The calculations listed in Table 3 were compared with SciPy and statsmodels by calling", self.manuscript)


class TheStatementOnTheUseOfAI(Texts):

    def test_it_stands_word_for_word_before_the_two_sentences_that_end_the_paragraph(self):
        paragraph = self.the_paragraph("AI assistants (Claude and Claude Code, Anthropic) were used in this work.")
        self.assertEqual(paragraph, STATEMENT + " No AI tool is listed as an author. The authors take full responsibility for the content, accuracy, and "
                         "integrity of this work, including any portion produced with AI assistance.")
        self.once(STATEMENT)
        for said_twice in WENT_FROM_THE_PARAGRAPH:
            self.assertNotIn(said_twice, self.manuscript)
        # the reference implementations that the statement names are those that the paper compares with
        for name in ("SciPy", "edgeR", "DESeq2", "limma"):
            self.assertIn(name, self.body.replace(STATEMENT, ""))


class TheWordsThatWent(Texts):

    def test_each_is_gone_and_what_took_its_place_stands_once(self):
        for gone, in_its_place in WENT.items():
            self.assertNotIn(gone, self.manuscript)
            if in_its_place is not None:
                self.once(in_its_place)
        # the sweep's words at the changed places
        for word in ("ensures", "cross-validated"):
            self.assertNotIn(word, self.body, word)
        # the last sentence with "50-decimal" stood in the paragraph on the further modules, which left with the narrowing of the article;
        # so did the table of the platforms, whose row on the precision mode had gone before
        self.assertEqual(self.body.count("50-decimal"), 0)
        self.assertNotIn("Feature comparison", self.manuscript)
        self.assertNotIn("Optional 50-digit precision mode", self.manuscript)

    def test_the_sentences_on_other_parts_of_the_platform_left_with_the_narrowing(self):
        # they had been rewritten on 15 December, and left on 17 December with what they were about
        for left in ("**Multiple testing correction.**", "the multiple-testing module offers eight FDR and FWER methods",
                     "the Advisor drafts a description of the methods", "Meta-analysis results were compared with R's metafor",
                     "45 Statistical Quality Score rules"):
            self.assertNotIn(left, self.manuscript)

    def test_every_changed_place_has_a_mark_that_names_the_decision(self):
        marks = re.findall(MARK, self.raw, flags=re.S)
        with_it = [mark for mark in marks if "D8)" in mark]
        # 17 marks on 15 December; five of them left with their sentences on 17 December, and one sentence was marked that day;
        # two more left on 18 December, with the Background's first paragraph and with the paragraph on the tests;
        # one more left on 22 December, when the caption of Fig. 2 was written again from the new picture
        self.assertEqual(len(with_it), 9)
        self.assertEqual(len([mark for mark in re.findall(MARK, self.raw_supplement, flags=re.S) if "D8)" in mark]), 1)
        self.assertEqual(sorted({day for mark in with_it for day in re.findall(r"1[57] Dec 2026", mark)}), ["15 Dec 2026", "17 Dec 2026"])
        self.assertEqual(len([mark for mark in with_it if "17 Dec 2026, D8" in mark]), 1)
        # a mark quotes the words that went, so the words are searched for in the text without its marks
        self.assertIn("before every statistical test", self.raw)
        self.assertNotIn("before every statistical test", self.manuscript)
