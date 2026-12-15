"""
The five checks before a count model are Guardian's design check, and the texts say so in one way.

A count model is no procedure of Guardian's registry. Where the manuscript gives a number of checks
it is the registry's, and the design check for count models is named beside it, with its five
checks. The passage of Case Study 2, the paragraph of the implementation, the head of Table 7, the
conclusions, the limitation and the worked example call the five checks Guardian's design check.
Section S1.1 of Additional file 1 is written from the registry by a script. Under Table 2 stands
one line on the tests that ask for the type of the outcome, written from the registry with the
table. A paragraph says what a user declares in Guardian's panel, what each of the six requests of
the analysis page takes, and which three tests are never reported as clear.

Each sentence is held here to what it describes: the registry, the design check, the client's
table of what its requests take, and the check itself, which is asked.
"""

import importlib.util
import json
import re
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from core.guardian import design_check, procedures

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
REPLICATION = ROOT / "paper" / "replication"
CLIENT = ROOT / "frontend" / "src" / "components" / "Guardian" / "declaration.js"
IN_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
# What the paragraph of the implementation calls each check of the design check.
IN_THE_PARAGRAPH = {
    "raw_counts": "the table holds raw counts",
    "replicates": "every condition has at least two samples",
    "unit_of_analysis": "the unit of analysis is declared",
    "design": "repeated subjects are in the design",
    "estimable": "the design can be estimated",
}


def script(name):
    spec = importlib.util.spec_from_file_location(name, REPLICATION / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kinds_of_check():
    return {name for key in procedures.REGISTRY for name in procedures.requirements(key) + procedures.informational(key)}


def without_a_diagnostic():
    return [spec.key for spec in procedures.REGISTRY.values() if any(assumption.diagnostic is None for assumption in spec.assumptions)]


class TheTexts(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manuscript = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        cls.supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        cls.worked = (ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").read_text(encoding="utf-8")
        cls.five = IN_WORDS[len(design_check.CHECKS)]
        cls.kinds, cls.procedures = len(kinds_of_check()), len(procedures.REGISTRY)

    def test_the_design_check_has_five_checks_and_the_registry_does_not_count_them(self):
        self.assertEqual((self.five, self.kinds, self.procedures), ("five", 12, 18))
        self.assertEqual(set(design_check.CHECKS) & (kinds_of_check() | set(procedures.REGISTRY)), set())

    def test_a_number_of_checks_is_the_registrys_and_the_design_check_stands_beside_it(self):
        abstract = self.manuscript[self.manuscript.index("**Results:**"):self.manuscript.index("**Conclusions:**")]
        found = re.findall(r"Its Guardian system checks the assumptions of a test before the test is run, for the (\d+) procedures of its registry, "
                           r"on the routes that ask it \(Additional file 1 lists them\), and reports what it found with the result; an analysis outside the registry is said to be "
                           r"not assessed\. The registry holds (\d+) kinds of assumption check, and beside it stands a design check of (\w+) checks "
                           r"for count models\. ", abstract)
        self.assertEqual(found, [(str(self.procedures), str(self.kinds), self.five)])
        caption = re.findall(r"!\[\*\*Fig\. 2\. (.*?)\]\(figures/", self.manuscript)[0]
        self.assertIn(f"the registry holds {self.kinds} kinds of assumption check for the {self.procedures} procedures (Table 1).", caption)
        self.assertTrue(caption.endswith(f"Guardian's design check for count models, with its {self.five} checks, stands beside the registry and is not drawn here."))
        table_1 = self.manuscript[self.manuscript.index("<!-- Table 1 begins."):self.manuscript.index("<!-- Table 1 ends. -->")]
        self.assertIn(f"one column for each of the {self.kinds} kinds of check, written from the registry", table_1)
        self.assertTrue(table_1.rstrip().endswith(f"Guardian's design check for count models is no procedure of the registry and has no row here: its "
                                                  f"{self.five} checks are given under *Count models for RNA-seq counts*."))
        self.assertEqual(self.manuscript.count("\n**Count models for RNA-seq counts.** "), 1)
        ships = re.findall(r"The platform ships the (\d+) kinds of check of Guardian's registry \(covered by [^)]*\), Guardian's design check for count "
                           r"models with its (\w+) checks, seven manuscript validators,", self.manuscript)
        self.assertEqual(ships, [(str(self.kinds), self.five)])

    def test_the_five_checks_are_named_in_one_way(self):
        for name, text in (("the manuscript", self.manuscript), ("Additional file 1", self.supplement), ("the worked example", self.worked)):
            sentences = re.split(r"(?<=[.;]) ", text.replace("\n", " "))
            counting = [place for place, sentence in enumerate(sentences) if re.search(r"(?i)\b(five|5) checks\b", sentence)]
            self.assertGreaterEqual(len(counting), 2, name)
            for place in counting:
                # the sentence names the design check, or says "it" of the design check that the sentence before it names
                named = sentences[place] if not sentences[place].startswith("It ") else sentences[place - 1] + " " + sentences[place]
                self.assertRegex(named, r"design check|design was checked", (name, sentences[place][:200]))
            for gone in ("genomics service fits no model", "Five checks come before any model", "five checks have passed", "The five checks pass",
                         "The five checks and the choice", "**4. The checks.**"):
                self.assertNotIn(gone, text, name)
        self.assertIn(f"For a table of counts no model is fitted before Guardian's design check, with its {self.five} checks, has passed (Implementation).", self.manuscript)
        self.assertIn("Guardian's design check lets no count model be fitted until the unit of analysis is declared, and then offers the two "
                      "designs that hold the patient.", self.manuscript[self.manuscript.index("**Results:**"):self.manuscript.index("**Conclusions:**")])

    def test_the_paragraph_of_the_implementation_gives_the_five_checks_in_their_order(self):
        start = self.manuscript.index("\n**Count models for RNA-seq counts.** ")
        paragraph = self.manuscript[start:self.manuscript.index("\n\n", start + 2)]
        self.assertIn(f"Guardian's design check comes before any model. A count model is no procedure of the registry, and the design check stands "
                      f"beside it. It makes {self.five} checks, in this order:", paragraph)
        self.assertEqual(list(IN_THE_PARAGRAPH), list(design_check.CHECKS))
        places = [paragraph.index(words) for words in IN_THE_PARAGRAPH.values()]
        self.assertEqual(places, sorted(places))
        self.assertGreater(places[0], paragraph.index("in this order:"))
        self.assertIn(f"In every answer Guardian says two things: the design was checked, with the outcome of each of the {self.five} checks, and the "
                      "assumptions of the count model itself are not assessed. Such an answer is never reported as clear.", paragraph)
        # as the answer does: the two things in that order, and the word "clear" nowhere
        said = design_check.DesignChecked().report()
        self.assertEqual(list(said), ["design_check", "count_model"])
        self.assertEqual((said["design_check"]["status"], said["count_model"]["status"], said["count_model"]["assessed"]),
                         ("design checked by Guardian", "not assessed by Guardian", False))
        self.assertNotIn("clear", json.dumps(said).lower())

    def test_table_6_the_two_sentences_the_limitation_and_the_conclusions(self):
        self.assertEqual(self.manuscript.count("| Dataset | Violation | Impact | What Guardian does |\n"), 1)
        self.assertNotIn("Guardian Recommendation |", self.manuscript)
        table = self.manuscript[self.manuscript.index("**Table 7. Summary of the findings of the two case studies.**"):]
        table = table[:table.index("\n\n", table.index("| Dataset |"))]
        self.assertEqual(len(re.findall(r"(?m)^\| ", table)), 3)             # the head and the two rows
        self.assertIn("| Its design check lets no count model be fitted until the patient of every sample is declared; then it offers the paired "
                      "design and the random block |", table)
        for sentence in (
                "in Case Study 2 Guardian's design check lets no count model be fitted until the patient of every sample is declared, and of the",
                "For RNA-seq counts Guardian's design check comes first, and the platform then fits a count model with the patient in the design in "
                "place of a test for every gene:",
                "Guardian's design check therefore lets no count model be fitted until the patient of every sample is declared, or the samples are "
                "declared to come from different patients, and it takes the declaration as given: it cannot tell whether the declaration is true."):
            self.assertEqual(self.manuscript.count(sentence), 1, sentence)

    def test_the_line_under_table_2_is_written_from_the_registry(self):
        table_2 = script("table_2_from_the_registry")
        line = table_2.the_outcome_type(procedures.REGISTRY)
        block = self.manuscript[self.manuscript.index("<!-- Table 2 begins."):self.manuscript.index("<!-- Table 2 ends. -->")]
        self.assertEqual((self.manuscript.count(line), block.count(line)), (1, 1))
        self.assertTrue(block.rstrip().endswith(line))
        asked = [spec for spec in procedures.REGISTRY.values() if "outcome_type" in procedures.requirements(spec.key)]
        self.assertEqual(len(asked), 6)
        self.assertTrue(line.startswith("The type of the outcome is asked for in the six comparisons of means between groups or conditions ("
                                        + "; ".join(spec.label for spec in asked) + "), and not for "))
        self.assertTrue(line.endswith("and not for the one-sample t-test, Pearson's correlation or the linear regression."))
        for key in ("one_sample_t", "pearson", "linear_regression"):
            self.assertNotIn("outcome_type", procedures.requirements(key) + procedures.informational(key), key)
        # for a part of the registry the line names what that part holds, and no test that it does not hold
        def part(*keys):
            return table_2.the_outcome_type({key: procedures.REGISTRY[key] for key in keys})
        begins = "The type of the outcome is asked for in the "
        self.assertEqual(part("welch_t", "mann_whitney_u"), begins + "one comparison of means between groups or conditions (Welch's t-test).")
        self.assertEqual(part("welch_t", "paired_t", "pearson"), begins + "two comparisons of means between groups or conditions (Welch's t-test; "
                         "Paired t-test), and not for Pearson's correlation.")
        self.assertEqual(part("paired_t", "pearson", "one_sample_t"), begins + "one comparison of means between groups or conditions (Paired t-test), "
                         "and not for the one-sample t-test or Pearson's correlation.")
        with self.assertRaises(ValueError):
            part("mann_whitney_u", "pearson")            # no test of this part is asked: there is no line to write
        # the line is not written for a registry of which it would be false
        import dataclasses
        outcome = next(assumption for assumption in procedures.REGISTRY["paired_t"].assumptions if assumption.name == "outcome_type")
        for key in ("one_sample_t", "pearson", "mann_whitney_u"):
            changed = dict(procedures.REGISTRY)
            changed[key] = dataclasses.replace(changed[key], assumptions=changed[key].assumptions + (outcome,))
            with self.assertRaises(ValueError, msg=key):
                table_2.the_outcome_type(changed)
        fewer = dict(procedures.REGISTRY)
        fewer["paired_t"] = dataclasses.replace(fewer["paired_t"], assumptions=tuple(a for a in fewer["paired_t"].assumptions if a.name != "outcome_type"))
        with self.assertRaises(ValueError):
            table_2.the_outcome_type(fewer)          # a comparison of means that is not asked: the line would name five and be silent on one

    def test_section_s1_1_is_written_from_the_registry_and_holds_no_nine_validators(self):
        s1_1 = script("s1_1_from_the_registry")
        section = s1_1.render()
        self.assertEqual(self.supplement.count(section), 1)
        whole = self.supplement[self.supplement.index("## S1.1 "):self.supplement.index("## S1.2 ")]
        whole = re.sub(r"<!-- DRAFT.*?-->", "", whole, flags=re.S)        # the note to the author says what is gone
        self.assertTrue(whole.startswith("## S1.1 Guardian's registry in numbers\n"))
        self.assertEqual(re.findall(r"(?m)^### (S1\.1\.\d) ", whole), ["S1.1.1", "S1.1.2", "S1.1.3", "S1.1.4"])
        for gone in ("nine validators", "The nine validators", "GuardianCore.validators", "test_requirements", "Test-type-to-validator", "25** test-type"):
            self.assertNotIn(gone, whole)
        assumptions = [assumption for spec in procedures.REGISTRY.values() for assumption in spec.assumptions]
        checked = [assumption for assumption in assumptions if assumption.diagnostic is not None]
        self.assertEqual(re.findall(r"holds \*\*(\d+) procedures\*\* with \*\*(\d+) assumptions\*\* between them\. (\d+) of the assumptions have a "
                                    r"diagnostic", section), [(str(self.procedures), str(len(assumptions)), str(len(checked)))])
        self.assertEqual((len(assumptions), len(checked)), (59, 56))
        self.assertIn(f" {len(assumptions) - len(checked)} have none: Wilcoxon signed-rank test (symmetry of the differences); Spearman rank correlation "
                      "(monotonic relationship); Kendall's tau (monotonic relationship). ", section)
        self.assertIn(f"The diagnostics are of **{self.kinds} kinds**", section)
        rows = re.findall(r"(?m)^\| [^|]+ \| `(\w+)` \| (\d+) \|$", section)
        self.assertEqual({name: int(count) for name, count in rows},
                         {name: sum(1 for key in procedures.REGISTRY if name in procedures.requirements(key) + procedures.informational(key))
                          for name in kinds_of_check()})
        follows = re.findall(r"for (\d+), ", section[section.index("What follows from a finding"):])
        self.assertEqual(sum(int(number) for number in follows), len(checked))
        self.assertIn(f"{len(design_check.CHECKS)} checks, in this order. (1) The table holds raw counts", section)
        self.assertEqual(re.findall(r"\((\d)\) ", section[section.index("**The design check for count models.**"):]), ["1", "2", "3", "4", "5"])
        # another registry, another section; and the file must hold the two marker lines
        fewer = {key: spec for key, spec in procedures.REGISTRY.items() if key != "kendall"}
        self.assertIn("holds **17 procedures** with", s1_1.render(registry=fewer))
        self.assertNotEqual(s1_1.render(checks=design_check.CHECKS[:4]), section)
        self.assertEqual(s1_1.replace_in(self.supplement, section), self.supplement)
        with self.assertRaises(ValueError):
            s1_1.replace_in(self.supplement.replace(s1_1.ENDS, ""), section)
        # what the manuscript says the section holds
        self.assertEqual(re.findall(r"\(S1\.1\) Guardian's registry in numbers: its (\d+) procedures, their (\d+) assumptions and the (\d+) kinds of check",
                                    self.manuscript), [(str(self.procedures), str(len(assumptions)), str(self.kinds))])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class TheParagraphOnTheControl(SimpleTestCase):

    A = [5.1, 4.9, 6.2, 5.8, 6.0, 5.5, 5.3, 6.1]
    B = [6.9, 7.2, 6.5, 7.8, 7.1, 6.8, 7.4, 7.3]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        manuscript = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        start = manuscript.index("\n**What the user declares.** ")
        cls.paragraph = manuscript[start:manuscript.index("\n\n", start + 2)]
        cls.count = manuscript.count("**What the user declares.**")

    def test_it_stands_once_under_table_2(self):
        self.assertEqual(self.count, 1)
        self.assertIn("neither ticked beforehand, and the request of the check carries what was declared and no more.", self.paragraph)

    def test_what_each_of_the_six_requests_takes_is_what_the_client_asks_for(self):
        text = CLIENT.read_text(encoding="utf-8")
        table = text[text.index("const ASKS = {"):text.index("};", text.index("const ASKS = {"))]
        asks = {test: re.findall(r"'(\w+)'", statements) for test, statements in re.findall(r"^  (\w+): \[([^\]]*)\],$", table, re.M)}
        said = {
            "the correlation, the Mann-Whitney test and the test of a table of counts take the statement on the rows;":
                (["rows"], ("pearson", "spearman", "kendall", "mann_whitney", "chi_square")),
            "the t-test of two groups and the one-way ANOVA take both statements;": (["rows", "outcome"], ("student_t", "welch_t_test", "one_way_anova")),
            "the paired t-test takes the statement on the outcome alone, because its rows are pairs.": (["outcome"], ("paired_t",)),
        }
        named = []
        for sentence, (statements, tests) in said.items():
            self.assertIn(sentence, self.paragraph)
            for test in tests:
                self.assertEqual(asks[test], statements, test)
                named.append(test)
        # the one request of the hub that the sentence does not name is the one-sample t-test, which is not one of the six
        self.assertEqual(sorted(set(asks) - set(named)), ["one_sample_t"])
        self.assertIn("Of the six requests of the page,", self.paragraph)

    def test_a_paired_or_a_blocked_test_reads_the_pairs_from_the_request_itself(self):
        for needed in ("A request for a paired or a blocked test itself says which observations belong together: row i of every column is one "
                       "subject. Nothing more is asked about the pairs or the blocks unless identifiers are sent, which are then compared.",
                       "So the sign test and the Friedman test, neither of which asks for the type of the outcome, can read \"clear\" with "
                       "nothing more declared; the answer then gives the matching as \"declared, read from the requested test, not verified\"."):
            self.assertIn(needed, self.paragraph)
        third = [a + b / 10 for a, b in zip(self.A, self.B)]
        post = lambda url, **body: self.client.post(url, data=json.dumps(body), content_type="application/json")   # noqa: E731
        from_the_request = "declared, read from the requested test, not verified"
        # the routes of the two tests, with nothing declared
        answers = {"sign_test": post("/api/v1/nonparametric/sign/", x=self.A, y=self.B),
                   "friedman": post("/api/v1/nonparametric/friedman/", groups=[self.A, self.B, third])}
        for test, answer in answers.items():
            guardian = answer.json()["guardian"]
            self.assertEqual((answer.status_code, guardian["status"], guardian["selected"]), (200, "clear", test))
            self.assertEqual([(entry["assumption"], entry["status"], entry["basis"]) for entry in guardian["design"]],
                             [("matching_complete", "satisfied", from_the_request)], test)
            # neither asks for the type of the outcome
            self.assertNotIn("outcome_type", [assumption.name for assumption in procedures.REGISTRY[test].assumptions], test)
        # with identifiers they are compared, and the answer says that the matching was read from them
        ids = [f"s{number}" for number in range(len(self.A))]
        with_ids = post("/api/v1/nonparametric/friedman/", groups=[self.A, self.B, third], unit_ids=[ids, ids, ids]).json()["guardian"]
        self.assertEqual((with_ids["status"], with_ids["design"][0]["basis"]), ("clear", "identifiers"))
        # subjects that are not the same in every condition are no blocks: nothing is computed
        others = [f"t{number}" for number in range(len(self.A))]
        apart = post("/api/v1/nonparametric/friedman/", groups=[self.A, self.B, third], unit_ids=[ids, ids, others])
        self.assertEqual((apart.status_code, apart.json()["results"]), (422, None))
        # the three other paired or blocked tests are not clear with nothing more declared, each for the reason the paragraph gives
        matched = sorted(key for key, spec in procedures.REGISTRY.items() if spec.family in procedures.MATCHED_FAMILIES)
        self.assertEqual(matched, ["friedman", "paired_t", "repeated_measures_anova", "sign_test", "wilcoxon_signed_rank"])
        for test, data in (("paired_t", [self.A, self.B]), ("repeated_measures_anova", [self.A, self.B, third])):
            self.assertIn("outcome_type", [assumption.name for assumption in procedures.REGISTRY[test].assumptions], test)
            answer = post("/api/guardian/check/", test_type=test, data=data, matched=True).json()
            not_assessed = [entry.get("assumption") if isinstance(entry, dict) else entry for entry in answer["not_evaluable"]]
            self.assertNotEqual(answer["status"], "clear", test)
            self.assertIn("outcome_type", not_assessed, test)
            self.assertIsNone(answer["confidence_score"], test)
        wilcoxon = post("/api/v1/nonparametric/wilcoxon/", x=self.A, y=self.B).json()["guardian"]
        self.assertEqual((wilcoxon["status"], wilcoxon["design"][0]["basis"]), ("unverified", from_the_request))

    def test_the_three_that_are_never_reported_as_clear_are_those_with_an_assumption_without_a_diagnostic(self):
        self.assertEqual(without_a_diagnostic(), ["wilcoxon_signed_rank", "spearman", "kendall"])
        self.assertIn("The Wilcoxon signed-rank test, Spearman's rho and Kendall's tau are never reported as clear, whatever is declared: one of their "
                      "assumptions (the symmetry of the differences; a monotonic relationship) has no diagnostic (Table 2).", self.paragraph)
        names = {assumption.name for key in without_a_diagnostic() for assumption in procedures.REGISTRY[key].assumptions if assumption.diagnostic is None}
        self.assertEqual(names, {"symmetry_of_differences", "monotonic_relationship"})

    def test_the_check_itself_never_answers_clear_for_the_three_and_does_for_their_neighbours(self):
        declarations = ({}, {"declared_independent": True}, {"outcome_type": "continuous"}, {"outcome_type": "ordinal"}, {"matched": True},
                        {"matched": True, "outcome_type": "continuous"}, {"declared_independent": True, "outcome_type": "continuous"},
                        {"matched": True, "outcome_type": "ordinal"})
        requests = {"wilcoxon_signed_rank": {"data": [self.A, self.B], "design": "paired"}, "spearman": {"data": {"x": self.A, "y": self.B}},
                    "kendall": {"data": {"x": self.A, "y": self.B}},
                    # their neighbours, which have a diagnostic for every assumption
                    "paired_t": {"data": [self.A, self.B], "design": "paired"}, "pearson": {"data": {"x": self.A, "y": self.B}}}
        seen = {}
        for test, body in requests.items():
            statuses = []
            for declared in declarations:
                answer = self.client.post("/api/guardian/check/", data=json.dumps({**body, "test_type": test, "alpha": 0.05, **declared}),
                                          content_type="application/json")
                if answer.status_code == 200:
                    statuses.append(answer.json()["status"])
            seen[test] = statuses
            self.assertGreaterEqual(len(statuses), 4, test)
        for test in without_a_diagnostic():
            self.assertNotIn("clear", seen[test], test)
            self.assertIn("unverified", seen[test], test)
        for test in ("paired_t", "pearson"):
            self.assertIn("clear", seen[test], test)
