"""Which t-test the manuscript check recomputes for a t statistic.

The check named the test from the look of the printed degrees of freedom: whole, Student's t-test;
fractional, Welch's. The words beside the statistic were not read. So "Welch's t-test, t(16) = ..."
was recomputed as Student's t-test, and so was "a paired t-test, t(9) = ...": a correct result was
reported as one that does not reproduce. A Welch test of groups with very unlike variances prints
whole degrees of freedom, and a paired test always does.

The words of the sentence decide now: Welch, unequal variances, paired, dependent, Student, equal
variances. Without such a word, every t-test that the printed degrees of freedom allow on the linked
data is recomputed, and the one that reproduces the statistic is named. When more than one
reproduces it, or none, the test is not determined: the claim is judged by its number alone and gets
no verdict on assumptions. Degrees of freedom that fit no t-test on the linked data mean that the
data do not fit the claim.
"""

import json

import numpy as np
import pandas as pd
from django.test import SimpleTestCase
from scipy import stats

from core.manuscript.claim_data_linker import link_claim_to_table
from core.manuscript.claim_extractor import StatisticalClaimExtractor, sentence_around, t_test_named_by
from core.manuscript.test_resolver import resolve_test
from core.manuscript.verify_pipeline import verify_manuscript

CONTROL = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0]                                                      # 8 values of small spread
TREATED = [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0, 6.1, 12.3, 8.8, 7.5, 10.1, 9.6]                    # 14 values of a larger one
BEFORE = [12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9, 11.6, 13.0]
AFTER = [13.0, 10.1, 14.9, 11.8, 14.4, 10.9, 13.3, 10.8, 12.6, 13.6]
SPREAD = [7.9, 12.4, 4.6, 13.8, 8.1, 5.2, 14.5, 9.0, 3.1, 15.3, 8.8, 6.5, 12.1, 10.6]                   # 14 values of a far larger one
UNEQUAL = pd.DataFrame({"group": ["control"] * 8 + ["treated"] * 14, "score": CONTROL + TREATED})
PAIRED = pd.DataFrame({"time": ["before"] * 10 + ["after"] * 10, "score": BEFORE + AFTER})
VERY_UNEQUAL = pd.DataFrame({"group": ["control"] * 8 + ["treated"] * 14, "score": CONTROL + SPREAD})
STUDENT, WELCH = stats.ttest_ind(CONTROL, TREATED, equal_var=True), stats.ttest_ind(CONTROL, TREATED, equal_var=False)
PAIR = stats.ttest_rel(BEFORE, AFTER)
STUDENT_B, WELCH_B = stats.ttest_ind(BEFORE, AFTER, equal_var=True), stats.ttest_ind(BEFORE, AFTER, equal_var=False)
STUDENT_S, WELCH_S = stats.ttest_ind(CONTROL, SPREAD, equal_var=True), stats.ttest_ind(CONTROL, SPREAD, equal_var=False)


def printed(result, decimals=0):
    p = "p < .001" if result.pvalue < 0.001 else f"p = {result.pvalue:.3f}"
    return f"t({result.df:.{decimals}f}) = {result.statistic:.2f}, {p}"


def as_version_120_recomputed(degrees, statistic, first, second):
    """What version 1.2.0 recomputed for "t(degrees) = statistic" on two groups, by the rule it had:
    Welch's t-test when the degrees of freedom are printed with a decimal point, Student's t-test of
    two independent groups when they are whole. Returns the name of that test, its statistic, and
    whether the printed statistic is reproduced (within half a unit of its last digit, or two per cent).
    The tests of the two documents use it for the column of version 1.2.0."""
    welchs = "." in degrees
    recomputed = float(stats.ttest_ind(first, second, equal_var=not welchs).statistic)
    difference = abs(abs(recomputed) - abs(float(statistic)))
    reproduced = difference <= 0.5 * 10.0 ** -len(statistic.split(".")[1]) + 1e-12 or difference <= 0.02 * abs(float(statistic))
    return ("Welch's t-test" if welchs else "Student's t-test"), recomputed, reproduced


class TheWordsTest(SimpleTestCase):
    """What the words of a sentence say of the t-test, read narrowly: a word that is read wrongly decides the test."""

    SENTENCES = {
        "Welch's t-test showed a difference, t(16) = -6.71, p < .001.": "welch",
        "A Welch test was used.": "welch",
        "A t-test for unequal variances showed a difference.": "welch",
        "The score differed (equal variances not assumed), t(16) = -6.71.": "welch",
        "Equal variances were not assumed.": "welch",
        "Without assuming equal variances, the score differed.": "welch",
        "We did not assume equal variances.": "welch",
        "Student's t-test showed a difference.": "student",
        "A Student t test was used.": "student",
        "The groups were compared with a student's t-test.": "student",
        "Student’s two-sample t-test was used.": "student",
        "Assuming equal variances, the score differed.": "student",
        "Equal variances were assumed.": "student",
        "A paired t-test showed a difference.": "paired",
        "A paired-samples t-test was used.": "paired",
        "A dependent-samples t-test showed a difference.": "paired",
        "A dependent t-test was run.": "paired",
        # words that are near, and are not the name of a test
        "The dependent variable differed between groups.": None,
        "The independent variable had two levels.": None,
        "Students in the treated group scored higher.": None,
        "The student's score was higher.": None,
        "An independent-samples t-test showed a difference.": None,
        "An unpaired t-test showed a difference.": None,
        "The score differed by group.": None,
        # two words that name two tests decide nothing
        "Unlike a paired t-test, Welch's t-test showed a difference.": None,
        "Student's t-test, with equal variances not assumed, showed a difference.": None,
        "A paired t-test assuming equal variances was used.": None,
    }

    def test_what_each_sentence_names(self):
        for sentence, named in self.SENTENCES.items():
            with self.subTest(sentence=sentence):
                self.assertEqual(t_test_named_by(sentence), named)

    def test_the_sentence_is_the_one_that_holds_the_statistic(self):
        text = "A paired t-test compared the times. In another sample, the groups differed, t(18) = 2.31, p = .033. Welch's test was not used."
        self.assertEqual(sentence_around(text, text.index("t(18)")), "In another sample, the groups differed, t(18) = 2.31, p = .033.")
        (claim,) = StatisticalClaimExtractor().extract(text)
        self.assertEqual(claim.test_name, "t-test")

    def test_the_extractor_names_the_test_from_the_words_and_keeps_the_degrees_of_freedom_as_printed(self):
        named = {
            "Welch's t-test showed a difference, t(16) = -6.71, p < .001.": ("Welch's t-test", "16"),
            "Welch's t-test showed a difference, t(16.42) = -6.71, p < .001.": ("Welch's t-test", "16.42"),
            "A paired t-test showed a difference, t(9) = -9.20, p < .001.": ("paired t-test", "9"),
            "Student's t-test showed a difference, t(20) = -5.26, p < .001.": ("Student's t-test", "20"),
            # the look of the degrees of freedom names no test
            "The groups differed, t(20) = -5.26, p < .001.": ("t-test", "20"),
            "The groups differed, t(16.42) = -6.71, p < .001.": ("t-test", "16.42"),
            "The groups differed, t(18.0) = -1.12, p = .279.": ("t-test", "18.0"),
            # a statistic without degrees of freedom in brackets is read by another pattern: the words name its test too
            "Welch's t-test showed a difference (t = -6.71, p < .001).": ("Welch's t-test", None),
            "A paired t-test showed a difference (t = -9.20, p < .001).": ("paired t-test", None),
            "The groups differed (t = -6.71, p < .001).": ("t-test", None),
            "The groups differed, t(df = 16.40) = -6.71, p < .001.": ("t-test", "16.40"),
        }
        for sentence, (name, degrees) in named.items():
            with self.subTest(sentence=sentence):
                (claim,) = StatisticalClaimExtractor().extract(sentence)
                self.assertEqual((claim.test_name, claim.df_printed), (name, degrees))

    def test_the_test_each_name_resolves_to(self):
        from types import SimpleNamespace

        expected = {"Welch's t-test": ("welch_t", ()), "paired t-test": ("paired_t", ()), "Student's t-test": ("independent_t", ()),
                    "independent t-test": ("independent_t", ()), "t-test": ("independent_t", ("independent_t", "welch_t", "paired_t")),
                    "": ("independent_t", ("independent_t", "welch_t", "paired_t"))}
        for name, (test, candidates) in expected.items():
            with self.subTest(name=name):
                resolution = resolve_test(SimpleNamespace(claim_type="t_statistic", test_name=name))
                self.assertEqual((resolution.intended_test, resolution.candidates), (test, candidates))
        # no other kind of claim is left open in this way
        for claim_type in ("r_value", "f_statistic", "chi_square", "mann_whitney"):
            self.assertEqual(resolve_test(SimpleNamespace(claim_type=claim_type, test_name="")).candidates, ())


class TheCheckTest(SimpleTestCase):
    def one(self, sentence, table):
        (verdict,) = verify_manuscript(sentence, dataframe=table).claim_verdicts
        return verdict

    def named(self, verdict, test, by, result):
        self.assertEqual((verdict.recomputed_test, verdict.test_determined_by), (test, by), verdict.notes)
        self.assertAlmostEqual(verdict.recomputed_statistic, float(result.statistic), places=9)
        self.assertAlmostEqual(verdict.recomputed_p_value, float(result.pvalue), delta=1e-9 * float(result.pvalue))

    # ---- the tables are of the kind the cases need ----------------------------------------------------------
    def test_the_tables(self):
        # two groups of 8 and 14: the two t-tests differ in their statistic and in their degrees of freedom
        self.assertGreater(abs(WELCH.statistic - STUDENT.statistic), 1.0)
        self.assertEqual((f"{STUDENT.df:.0f}", f"{WELCH.df:.2f}", f"{WELCH.df:.0f}"), ("20", "16.42", "16"))
        # two levels of 10: the paired test has 9, and the two tests of independent groups have the same statistic and 18
        self.assertEqual((f"{PAIR.df:.0f}", f"{STUDENT_B.df:.0f}", f"{WELCH_B.df:.2f}"), ("9", "18", "18.00"))
        self.assertAlmostEqual(float(STUDENT_B.statistic), float(WELCH_B.statistic), places=9)
        self.assertGreater(abs(PAIR.statistic), 5 * abs(STUDENT_B.statistic))
        # two groups of 8 and 14 whose variances differ far more: the two t-tests differ again
        self.assertGreater(np.var(SPREAD, ddof=1) / np.var(CONTROL, ddof=1), 40)
        self.assertLess(stats.levene(CONTROL, SPREAD, center="median").pvalue, 0.01)
        self.assertEqual((f"{STUDENT_S.df:.0f}", f"{WELCH_S.df:.0f}"), ("20", "14"))
        self.assertGreater(abs(WELCH_S.statistic - STUDENT_S.statistic), 0.5)

    # ---- the words decide -------------------------------------------------------------------------------------
    def test_a_sentence_that_says_welch_is_recomputed_as_welchs_whatever_its_degrees_of_freedom_look_like(self):
        for sentence in (f"Welch's t-test showed that the score differed by group, {printed(WELCH, 2)}.",
                         f"Welch's t-test showed that the score differed by group, {printed(WELCH)}.",              # printed whole: t(16)
                         f"A t-test for unequal variances showed that the score differed by group, {printed(WELCH)}.",
                         f"The score differed by group (equal variances not assumed), {printed(WELCH)}.",
                         f"Without assuming equal variances, the score differed by group, {printed(WELCH)}."):
            with self.subTest(sentence=sentence):
                verdict = self.one(sentence, UNEQUAL)
                self.named(verdict, "welch_t", "words", WELCH)
                self.assertEqual(verdict.verdict.name, "VERIFIED")

    def test_a_sentence_that_says_students_is_recomputed_as_students(self):
        for sentence in (f"Student's t-test showed that the score differed by group, {printed(STUDENT)}.",
                         f"Assuming equal variances, the score differed by group, {printed(STUDENT)}."):
            with self.subTest(sentence=sentence):
                verdict = self.one(sentence, UNEQUAL)
                self.named(verdict, "independent_t", "words", STUDENT)
                self.assertEqual(verdict.verdict.name, "VERIFIED")
        # the words decide also against the numbers: Welch's numbers under the name of Student's do not reproduce
        wrong = self.one(f"Student's t-test showed that the score differed by group, {printed(WELCH, 2)}.", UNEQUAL)
        self.assertEqual((wrong.verdict.name, wrong.recomputed_test, wrong.test_determined_by), ("DISCREPANT", "independent_t", "words"))

    def test_a_sentence_that_says_paired_is_recomputed_as_a_paired_test_or_not_at_all(self):
        for sentence in (f"A paired t-test showed that the score differed by time, {printed(PAIR)}.",
                         f"A dependent-samples t-test showed that the score differed by time, {printed(PAIR)}."):
            with self.subTest(sentence=sentence):
                verdict = self.one(sentence, PAIRED)
                self.named(verdict, "paired_t", "words", PAIR)
                self.assertEqual((verdict.verdict.name, verdict.statistic_match, verdict.assumptions_satisfied), ("VERIFIED", True, True))
        # two levels that do not have the same number of rows cannot be paired: no test is run in its place
        not_paired = self.one(f"A paired t-test showed that the score differed by group, {printed(STUDENT)}.", UNEQUAL)
        self.assertEqual((not_paired.verdict.name, not_paired.recomputed_statistic), ("INSUFFICIENT_DATA", None))

    def test_the_words_decide_also_where_no_degrees_of_freedom_stand_in_brackets(self):
        welchs = self.one(f"Welch's t-test showed that the score differed by group (t = {WELCH.statistic:.2f}, p < .001).", UNEQUAL)
        self.named(welchs, "welch_t", "words", WELCH)
        self.assertEqual(welchs.verdict.name, "VERIFIED")
        # the words decide also against the numbers
        students = self.one(f"Student's t-test showed that the score differed by group (t = {WELCH.statistic:.2f}, p < .001).", UNEQUAL)
        self.assertEqual((students.verdict.name, students.recomputed_test, students.test_determined_by), ("DISCREPANT", "independent_t", "words"))
        # a paired test of two levels of unlike size is not recomputed, and no test is run in its place
        paired = self.one(f"A paired t-test showed that the score differed by group (t = {WELCH.statistic:.2f}, p < .001).", UNEQUAL)
        self.assertEqual((paired.verdict.name, paired.recomputed_test, paired.test_determined_by, paired.recomputed_statistic),
                         ("INSUFFICIENT_DATA", "paired_t", "words", None))

    def test_a_claim_without_a_table_names_no_test_that_its_sentence_does_not_name(self):
        """Nothing was recomputed. The claim named Student's t-test as its recomputed test all the same."""
        (unnamed,) = verify_manuscript(f"The score differed by group, {printed(STUDENT)}.").claim_verdicts
        self.assertEqual((unnamed.verdict.name, unnamed.recomputed_test, unnamed.test_determined_by, unnamed.data_available),
                         ("INSUFFICIENT_DATA", None, "not determined", False))
        (welchs,) = verify_manuscript(f"Welch's t-test showed that the score differed by group, {printed(WELCH)}.").claim_verdicts
        self.assertEqual((welchs.verdict.name, welchs.recomputed_test, welchs.test_determined_by), ("INSUFFICIENT_DATA", "welch_t", "words"))
        (paired,) = verify_manuscript(f"A paired t-test showed that the score differed by time, {printed(PAIR)}.").claim_verdicts
        self.assertEqual((paired.recomputed_test, paired.test_determined_by), ("paired_t", "words"))
        # every other kind of claim is as it was
        (r,) = verify_manuscript("Dose and response were correlated, r(10) = 0.98, p < .001.").claim_verdicts
        self.assertEqual((r.verdict.name, r.recomputed_test, r.test_determined_by), ("INSUFFICIENT_DATA", "pearson", None))

    # ---- without such a word ------------------------------------------------------------------------------------
    def test_without_degrees_of_freedom_every_t_test_that_is_defined_on_the_data_is_recomputed(self):
        welchs = self.one(f"The score differed by group, t = {WELCH.statistic:.2f}, p < .001.", UNEQUAL)
        self.named(welchs, "welch_t", "reproduction", WELCH)
        self.assertEqual(welchs.notes[0], "the sentence does not say which t-test, and no degrees of freedom were read beside the statistic: the data "
                                          "allow Student's t-test and Welch's t-test, and only Welch's t-test reproduces the statistic")
        # on two levels of the same number of rows the paired test is one of them
        paired = self.one(f"The score differed by time, t = {PAIR.statistic:.2f}, p < .001.", PAIRED)
        self.named(paired, "paired_t", "reproduction", PAIR)
        self.assertEqual(paired.notes[0], "the sentence does not say which t-test, and no degrees of freedom were read beside the statistic: the data "
                                          "allow Student's t-test, Welch's t-test and the paired t-test, and only the paired t-test reproduces the statistic")
        both = self.one(f"The score did not differ by time, t = {STUDENT_B.statistic:.2f}, p = {STUDENT_B.pvalue:.3f}.", PAIRED)
        self.assertEqual((both.verdict.name, both.recomputed_test, both.test_determined_by, both.assumptions_satisfied), ("VERIFIED", None, "not determined", None))
        self.assertEqual(both.notes[0], "the test is not determined: the sentence does not say which t-test, and no degrees of freedom were read beside the "
                                        "statistic: the data allow Student's t-test, Welch's t-test and the paired t-test, and 2 of them reproduce the "
                                        "statistic; no verdict on assumptions is given")
        none = self.one("The score differed by group, t = -9.99, p < .001.", UNEQUAL)
        self.assertEqual((none.verdict.name, none.recomputed_test, none.test_determined_by), ("DISCREPANT", None, "not determined"))
        self.assertEqual(none.notes[0], "the test is not determined: the sentence does not say which t-test, and no degrees of freedom were read beside the "
                                        "statistic: the data allow Student's t-test and Welch's t-test, and none of them reproduces the statistic; no verdict "
                                        "on assumptions is given")

    def test_the_one_t_test_that_reproduces_the_statistic_is_named(self):
        cases = ((f"The score differed by group, {printed(STUDENT)}.", UNEQUAL, "independent_t", STUDENT, "allow Student's t-test alone"),
                 (f"The score differed by group, {printed(WELCH, 2)}.", UNEQUAL, "welch_t", WELCH, "allow Welch's t-test alone"),
                 # Welch's numbers with whole degrees of freedom: this was recomputed as Student's, and did not reproduce
                 (f"The score differed by group, {printed(WELCH)}.", UNEQUAL, "welch_t", WELCH, "allow Welch's t-test alone"),
                 (f"The score differed by time, {printed(PAIR)}.", PAIRED, "paired_t", PAIR, "allow the paired t-test alone"),
                 # words that are near and name no test leave it to the numbers
                 (f"An independent-samples t-test showed that the score differed by group, {printed(WELCH)}.", UNEQUAL, "welch_t", WELCH, ""),
                 (f"The dependent variable, the score, differed by group, {printed(WELCH)}.", UNEQUAL, "welch_t", WELCH, ""),
                 (f"Students of the treated group had another score than those of the control group, {printed(WELCH)}.", UNEQUAL, "welch_t", WELCH, ""),
                 (f"Unlike a paired t-test, Welch's t-test showed that the score differed by group, {printed(WELCH, 2)}.", UNEQUAL, "welch_t", WELCH, ""))
        for sentence, table, test, result, said in cases:
            with self.subTest(sentence=sentence):
                verdict = self.one(sentence, table)
                self.named(verdict, test, "reproduction", result)
                self.assertEqual((verdict.verdict.name, verdict.statistic_match), ("VERIFIED", True))
                # one note says how the test was told; a paired test has a second, on its design
                self.assertEqual(len(verdict.notes), 2 if test == "paired_t" else 1, verdict.notes)
                self.assertTrue(verdict.notes[0].startswith("the sentence does not say which t-test; the printed degrees of freedom ("), verdict.notes[0])
                self.assertIn(said, verdict.notes[0])
                self.assertTrue(verdict.notes[0].endswith("which reproduces the statistic"), verdict.notes[0])

    def test_two_that_reproduce_it_leave_the_test_not_determined(self):
        """Two levels of 10 rows with like variances: Student's and Welch's test have the same statistic,
        and Welch's degrees of freedom are 18 as printed. Nothing says which of the two it was."""
        verdict = self.one(f"The score did not differ by time, {printed(STUDENT_B)}.", PAIRED)
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), ("VERIFIED", None, "not determined"))
        # no test is named, so no number is given as the recomputed one; the statistic is reproduced all the same
        self.assertEqual((verdict.recomputed_statistic, verdict.recomputed_p_value, verdict.statistic_match), (None, None, True))
        self.assertEqual(verdict.deltas, {"claimed": float(f"{STUDENT_B.statistic:.2f}"), "recomputed": None})
        # no verdict on assumptions
        self.assertEqual((verdict.assumptions_checked, verdict.assumptions_satisfied, verdict.assumption_violations), (False, None, []))
        self.assertEqual(verdict.notes[0], "the test is not determined: the sentence does not say which t-test; the printed degrees of freedom (18) "
                                           "allow Student's t-test and Welch's t-test, and both reproduce the statistic; no verdict on assumptions is given")
        self.assertEqual(verdict.notes[1], f"recomputed: Student's t-test: t = {STUDENT_B.statistic:.4f}, df = 18.00, p = {STUDENT_B.pvalue:.4g}; "
                                           f"Welch's t-test: t = {WELCH_B.statistic:.4f}, df = {WELCH_B.df:.2f}, p = {WELCH_B.pvalue:.4g}")
        # printed with one decimal more, 18.0 still allows both; the paired test, with 9, is never among them
        self.assertEqual(self.one(f"The score did not differ by time, {printed(STUDENT_B, 1)}.", PAIRED).test_determined_by, "not determined")

    def test_none_that_reproduces_it_leaves_the_test_not_determined_and_the_number_discrepant(self):
        verdict = self.one(f"The score differed by group, t({STUDENT.df:.0f}) = -9.99, p < .001.", UNEQUAL)
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by, verdict.recomputed_statistic),
                         ("DISCREPANT", None, "not determined", None))
        self.assertEqual((verdict.assumptions_checked, verdict.assumptions_satisfied), (False, None))
        self.assertEqual(verdict.notes[0], "the test is not determined: the sentence does not say which t-test; the printed degrees of freedom (20) "
                                           "allow Student's t-test alone, which does not reproduce the statistic; no verdict on assumptions is given")
        self.assertEqual(verdict.notes[1], f"recomputed: Student's t-test: t = {STUDENT.statistic:.4f}, df = 20.00, p = {STUDENT.pvalue:.4g}")

    def test_degrees_of_freedom_that_fit_no_t_test_mean_that_the_data_do_not_fit_the_claim(self):
        """This sentence was verified: its statistic is Student's, and its degrees of freedom were not looked at."""
        verdict = self.one(f"The score differed by group, t(33) = {STUDENT.statistic:.2f}, p < .001.", UNEQUAL)
        self.assertEqual((verdict.verdict.name, verdict.test_failed, verdict.recomputed_test, verdict.test_determined_by),
                         ("INSUFFICIENT_DATA", True, None, "not determined"))
        self.assertEqual(verdict.test_failure_reason, "the printed degrees of freedom (33) fit no t-test on the linked data: Student's t-test has 20.00; "
                                                      f"Welch's t-test has {WELCH.df:.2f}; the paired t-test is not defined on them")
        # as printed: 16.42 does not allow 16.4154 written as 16.40, and 16.4 does
        self.assertEqual(self.one(f"The score differed by group, t(16.40) = {WELCH.statistic:.2f}, p < .001.", UNEQUAL).verdict.name, "INSUFFICIENT_DATA")
        self.assertEqual(self.one(f"The score differed by group, t(16.4) = {WELCH.statistic:.2f}, p < .001.", UNEQUAL).recomputed_test, "welch_t")

    def test_unequal_variances_are_counted_against_students_t_test_and_not_against_welchs(self):
        """One table, whose variances differ so much that the engine counts it against a test that pools
        them. Student's t-test pools them. Welch's does not assume them equal: its result is verified."""
        students = self.one(f"Student's t-test showed that the score differed by group, {printed(STUDENT_S)}.", VERY_UNEQUAL)
        self.named(students, "independent_t", "words", STUDENT_S)
        self.assertEqual((students.verdict.name, students.statistic_match, students.assumptions_satisfied), ("ASSUMPTION_VIOLATED", True, False))
        self.assertEqual(len(students.assumption_violations), 1)
        self.assertTrue(students.assumption_violations[0].startswith("Variances differ (ratio "), students.assumption_violations)
        for sentence, by in ((f"Welch's t-test showed that the score differed by group, {printed(WELCH_S, 2)}.", "words"),
                             (f"Welch's t-test showed that the score differed by group, {printed(WELCH_S)}.", "words"),
                             # no word, and whole degrees of freedom: this was recomputed as Student's test, and the variances counted
                             (f"The score differed by group, {printed(WELCH_S)}.", "reproduction")):
            with self.subTest(sentence=sentence):
                welchs = self.one(sentence, VERY_UNEQUAL)
                self.named(welchs, "welch_t", by, WELCH_S)
                self.assertEqual((welchs.verdict.name, welchs.assumptions_satisfied, welchs.assumption_violations), ("VERIFIED", True, []))
        # a sentence without a word that holds Student's numbers is judged as Student's test, which reproduces them
        unnamed = self.one(f"The score differed by group, {printed(STUDENT_S)}.", VERY_UNEQUAL)
        self.assertEqual((unnamed.recomputed_test, unnamed.test_determined_by, unnamed.verdict.name), ("independent_t", "reproduction", "ASSUMPTION_VIOLATED"))

    def test_what_the_route_sends(self):
        sent = self.one(f"The score did not differ by time, {printed(STUDENT_B)}.", PAIRED).to_dict()
        self.assertEqual(sent["recomputed"]["determined_by"], "not determined")
        self.assertEqual((sent["recomputed"]["test"], sent["recomputed"]["p_value"], sent["verdict"]), (None, None, "VERIFIED"))
        self.assertEqual(self.one(f"Welch's t-test showed a difference in the score by group, {printed(WELCH)}.", UNEQUAL).to_dict()["recomputed"]["determined_by"], "words")
        # a claim that is no t statistic says nothing of it
        table = pd.DataFrame({"dose": [float(i) for i in range(12)], "response": [2.0 * i + (i % 3) for i in range(12)]})
        r = stats.pearsonr(table["dose"], table["response"])
        other = self.one(f"Dose and response were correlated, r(10) = {r.statistic:.2f}, p < .001.", table).to_dict()
        self.assertIsNone(other["recomputed"]["determined_by"])
        json.dumps(sent)


class TheRuleAtItsEdgesTest(SimpleTestCase):
    @staticmethod
    def one(sentence, table):
        (verdict,) = verify_manuscript(sentence, dataframe=table).claim_verdicts
        return verdict

    def test_the_sign_of_the_statistic_follows_the_order_of_the_groups_and_decides_nothing(self):
        verdict = self.one(f"The score differed by group, t({WELCH.df:.0f}) = {-WELCH.statistic:.2f}, p < .001.", UNEQUAL)
        self.assertGreater(-WELCH.statistic, 0)
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), ("VERIFIED", "welch_t", "reproduction"))

    def test_a_pair_with_a_missing_value_is_left_out_of_the_paired_test_that_reproduces_the_statistic(self):
        table = PAIRED.copy()
        table.loc[2, "score"] = np.nan                    # the third row of "before"
        nine = stats.ttest_rel(BEFORE[:2] + BEFORE[3:], AFTER[:2] + AFTER[3:])
        verdict = self.one(f"The score differed by time, {printed(nine)}.", table)
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), ("VERIFIED", "paired_t", "reproduction"))
        self.assertAlmostEqual(verdict.recomputed_statistic, float(nine.statistic), places=9)
        self.assertEqual(verdict.notes[:2], ["the sentence does not say which t-test; the printed degrees of freedom (8) allow the paired t-test "
                                             "alone, which reproduces the statistic",
                                             "data: 1 of 10 pairs of 'score' have a missing value and were left out as pairs; 9 complete pairs "
                                             "were tested"])
        # the same table with the word: the same pairs, and the same note
        by_words = self.one(f"A paired t-test showed that the score differed by time, {printed(nine)}.", table)
        self.assertEqual((by_words.verdict.name, by_words.recomputed_test, by_words.test_determined_by), ("VERIFIED", "paired_t", "words"))
        self.assertIn(verdict.notes[1], by_words.notes)
        # a table without a missing value has no such note
        whole = self.one(f"The score differed by time, {printed(PAIR)}.", PAIRED)
        self.assertEqual([note for note in whole.notes if note.startswith("data: ")], [])

    def test_a_test_that_cannot_be_computed_on_the_table_is_said_so(self):
        """A group of one value: Student's t-test has four degrees of freedom here and cannot be computed."""
        one, five = [5.0], [7.1, 6.8, 7.4, 7.0, 6.6]
        table = pd.DataFrame({"group": ["a"] + ["b"] * 5, "score": one + five})
        students = stats.ttest_ind(one, five, equal_var=True)
        self.assertEqual(f"{students.df:.0f}", "4")
        verdict = self.one(f"The score differed by group, {printed(students)}.", table)
        self.assertEqual((verdict.verdict.name, verdict.test_failed, verdict.recomputed_test, verdict.test_determined_by),
                         ("INSUFFICIENT_DATA", True, None, "not determined"))
        self.assertTrue(verdict.test_failure_reason.startswith("test not run: Student's t-test: "), verdict.test_failure_reason)

    def test_an_allowed_test_that_cannot_be_computed_is_named_in_a_note(self):
        """Two levels whose pairs all differ by one amount: the paired t-test has no variation to test."""
        shifted = [value + 0.5 for value in BEFORE]
        table = pd.DataFrame({"time": ["before"] * 10 + ["after"] * 10, "score": BEFORE + shifted})
        students = stats.ttest_ind(BEFORE, shifted, equal_var=True)
        verdict = self.one(f"The score did not differ by time, t = {students.statistic:.2f}, p = {students.pvalue:.3f}.", table)
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), ("VERIFIED", None, "not determined"))
        self.assertIn("the data allow Student's t-test, Welch's t-test and the paired t-test, and 2 of them reproduce the statistic", verdict.notes[0])
        self.assertTrue(verdict.notes[1].startswith("recomputed: Student's t-test: "), verdict.notes)
        self.assertTrue(verdict.notes[2].startswith("not computed on these data: the paired t-test: "), verdict.notes)
        # with the degrees of freedom of the paired test, the only test they allow cannot be computed
        alone = self.one(f"The score did not differ by time, t(9) = {students.statistic:.2f}, p = {students.pvalue:.3f}.", table)
        self.assertEqual((alone.verdict.name, alone.test_failed, alone.test_determined_by), ("INSUFFICIENT_DATA", True, "not determined"))
        self.assertTrue(alone.test_failure_reason.startswith("test not run: the paired t-test: "), alone.test_failure_reason)
        # a table on which every allowed test is computed has no such note
        whole = self.one(f"The score did not differ by time, {printed(STUDENT_B)}.", PAIRED)
        self.assertEqual([note for note in whole.notes if note.startswith("not computed")], [])

    def test_a_claim_that_holds_its_degrees_of_freedom_as_a_number_only(self):
        """A claim from another reader than the extractor may hold no printed form. Its number is read in its place."""
        from core.manuscript.reanalysis_engine import verify_claim
        from core.manuscript.verdicts import ClaimDataSpec, ClaimVerificationRequest

        (claim,) = StatisticalClaimExtractor().extract(f"The score differed by group, t(33) = {STUDENT.statistic:.2f}, p < .001.")
        self.assertEqual((claim.df, claim.df_printed), ((33,), "33"))
        claim.df_printed = None
        two = ClaimDataSpec(intended_test="independent_t", design_type="two_group", groups=[CONTROL, TREATED])
        verdict = verify_claim(ClaimVerificationRequest(claim=claim, data_spec=two))
        self.assertEqual((verdict.verdict.name, verdict.test_failed), ("INSUFFICIENT_DATA", True))
        self.assertTrue(verdict.test_failure_reason.startswith("the printed degrees of freedom (33) fit no t-test on the linked data"))
        # data that are not two groups of values are no data of a t-test of two groups
        one = ClaimDataSpec(intended_test="independent_t", design_type="two_group", groups=[CONTROL])
        try:
            alone = verify_claim(ClaimVerificationRequest(claim=claim, data_spec=one))
        except Exception as error:      # the check answers such a claim; it does not end with an error
            self.fail(f"one group of values ended the check: {type(error).__name__}: {error}")
        self.assertEqual((alone.verdict.name, alone.test_failed, alone.test_failure_reason, alone.test_determined_by),
                         ("INSUFFICIENT_DATA", True, "a t-test of two groups needs two groups of values", "not determined"))


def same(case, given, captured, where):
    """Equal as an answer and its captured copy are: numbers to nine digits, everything else exactly."""
    if isinstance(captured, dict):
        case.assertEqual(sorted(given), sorted(captured), where)
        for key, value in captured.items():
            same(case, given[key], value, f"{where}.{key}")
    elif isinstance(captured, list):
        case.assertEqual(len(given), len(captured), where)
        for index, value in enumerate(captured):
            same(case, given[index], value, f"{where}[{index}]")
    elif isinstance(captured, bool) or captured is None or isinstance(captured, str):
        case.assertEqual(given, captured, where)
        case.assertIs(type(given), type(captured), where)
    else:
        case.assertAlmostEqual(given, captured, delta=1e-9 * max(abs(captured), 1e-300), msg=where)


class TheClientsReportAndTheServerTest(SimpleTestCase):
    """The test of the client's report renders claims that were captured from the check
    (frontend/src/components/manuscript/__tests__/fixtures/tTestClaims.json). They are the check's answers still."""

    def setUp(self):
        from pathlib import Path

        from django.conf import settings

        fixture = Path(settings.BASE_DIR).parent / "frontend/src/components/manuscript/__tests__/fixtures/tTestClaims.json"
        self.captured = json.loads(fixture.read_text(encoding="utf-8"))

    def test_each_captured_sentence_gets_the_captured_claim(self):
        self.assertEqual(sorted(self.captured["claims"]), ["named_by_reproduction", "named_by_words", "no_table", "no_table_named_by_words",
                                                           "no_test_allowed", "none_reproduces", "two_reproduce"])
        for name, entry in self.captured["claims"].items():
            with self.subTest(name=name):
                table = None if entry["table"] is None else pd.DataFrame(self.captured["tables"][entry["table"]])
                (verdict,) = verify_manuscript(entry["sentence"], dataframe=table).claim_verdicts
                same(self, json.loads(json.dumps(verdict.to_dict())), entry["claim"], name)

    def test_the_captured_claims_are_of_the_seven_kinds(self):
        kinds = {name: (entry["claim"]["verdict"], entry["claim"]["recomputed"]["test"], entry["claim"]["recomputed"]["determined_by"])
                 for name, entry in self.captured["claims"].items()}
        self.assertEqual(kinds, {"named_by_words": ("VERIFIED", "welch_t", "words"),
                                 "named_by_reproduction": ("VERIFIED", "welch_t", "reproduction"),
                                 "two_reproduce": ("VERIFIED", None, "not determined"),
                                 "none_reproduces": ("DISCREPANT", None, "not determined"),
                                 "no_test_allowed": ("INSUFFICIENT_DATA", None, "not determined"),
                                 "no_table": ("INSUFFICIENT_DATA", None, "not determined"),
                                 "no_table_named_by_words": ("INSUFFICIENT_DATA", "welch_t", "words")})
        available = {name: entry["claim"]["data_available"] for name, entry in self.captured["claims"].items()}
        self.assertEqual(sorted(name for name, yes in available.items() if not yes), ["no_table", "no_table_named_by_words"])
        self.assertEqual(self.captured["tables"]["two groups of 8 and 14"]["score"], CONTROL + TREATED)
        self.assertEqual(self.captured["tables"]["two levels of 10 rows"]["score"], BEFORE + AFTER)


class TheLinkedDataTest(SimpleTestCase):
    @staticmethod
    def claim(name):
        from types import SimpleNamespace

        return SimpleNamespace(claim_type="t_statistic", test_name=name, raw_text="score differed by time")

    def test_the_pairs_are_handed_over_only_for_a_t_test_that_is_left_open(self):
        link = link_claim_to_table(self.claim("t-test"), PAIRED)
        self.assertEqual(link.status, "linked")
        self.assertEqual(link.data_spec.paired_groups, [BEFORE, AFTER])
        self.assertEqual(link.data_spec.groups, [BEFORE, AFTER])
        for name in ("Welch's t-test", "Student's t-test"):
            self.assertIsNone(link_claim_to_table(self.claim(name), PAIRED).data_spec.paired_groups, name)

    def test_two_levels_of_unlike_size_have_no_pairs(self):
        from types import SimpleNamespace

        link = link_claim_to_table(SimpleNamespace(claim_type="t_statistic", test_name="t-test", raw_text="score differed by group"), UNEQUAL)
        self.assertEqual((link.status, link.data_spec.paired_groups), ("linked", None))

    def test_a_pair_with_a_missing_value_is_left_out_as_a_pair(self):
        table = PAIRED.copy()
        table.loc[2, "score"] = np.nan                    # the third row of "before"
        spec = link_claim_to_table(self.claim("t-test"), table).data_spec
        self.assertEqual(spec.paired_groups, [BEFORE[:2] + BEFORE[3:], AFTER[:2] + AFTER[3:]])
        self.assertEqual(spec.groups, [BEFORE[:2] + BEFORE[3:], AFTER])                 # the groups, each without its own missing values
