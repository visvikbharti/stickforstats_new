"""A column of TRUE and FALSE in the authors' table is a column of categories.

The manuscript check re-runs a reported test on the authors' table (core/manuscript). Its linker
took every column that pandas calls numeric as a column of values, and pandas calls a column of
TRUE and FALSE numeric: `astype(float)` turns it into 1 and 0. So a t-test, a correlation or an
ANOVA was recomputed on 1 and 0, and the claim got a verdict from it.

Such a column can be the grouping of a test. It is never the values. In a table that has one, a
claim is linked only when its sentence names the values of the test: a column of numbers that the
sentence does not name is not put in their place because it is the only one left, for the authors
may have tested the other column. A claim that is not linked for this reason says so in its notes,
and gets no verdict on its numbers.
"""

import io
from types import SimpleNamespace

import pandas as pd
from django.test import SimpleTestCase
from scipy import stats

from core.manuscript.claim_data_linker import _numeric_cols, _true_false_cols, link_claim_to_table
from core.manuscript.data_loader import load_dataframe
from core.manuscript.verify_pipeline import verify_manuscript

ARM = ["A"] * 10 + ["B"] * 10
RESPONDER = [True, True, False, True, False, False, True, False, False, False, True, True, True, False, True, True, True, False, True, True]
WEIGHT = [61.2, 58.4, 64.9, 60.1, 66.3, 59.8, 62.7, 65.0, 63.4, 60.9, 68.1, 70.4, 66.9, 71.8, 69.2, 73.0, 67.5, 72.2, 70.9, 68.8]
AGE = [34, 41, 29, 52, 47, 38, 44, 31, 56, 49, 36, 43, 27, 51, 45, 39, 42, 33, 54, 48]
SITE = ["north", "south", "east"] * 6 + ["north", "south"]
ONE = "'responder' holds TRUE and FALSE: it is a column of categories and is not tested as numbers"


def from_csv(**columns):
    """The table as the check's own loader reads it from a CSV file, with TRUE and FALSE written as a spreadsheet writes them."""
    names = list(columns)
    written = lambda value: {True: "TRUE", False: "FALSE"}.get(value, value) if isinstance(value, bool) else ("" if value is None else value)  # noqa: E731
    lines = [",".join(names)] + [",".join(str(written(columns[name][i])) for name in names) for i in range(len(columns[names[0]]))]
    return load_dataframe("table.csv", "\n".join(lines).encode())


def claim(claim_type, test_name, raw_text):
    return SimpleNamespace(claim_type=claim_type, test_name=test_name, raw_text=raw_text)


T_TEST = ("t_statistic", "independent t-test")
PEARSON = ("r_value", "Pearson correlation")
ANOVA = ("f_statistic", "one-way ANOVA")


class WhatTheLoaderReadsTest(SimpleTestCase):
    """The premise: a column of TRUE and FALSE arrives as a column pandas calls numeric."""

    def test_a_csv_column_of_true_and_false_is_numeric_to_pandas_and_becomes_1_and_0(self):
        df = from_csv(arm=ARM, responder=RESPONDER)
        self.assertEqual(str(df["responder"].dtype), "bool")
        self.assertTrue(pd.api.types.is_numeric_dtype(df["responder"]))
        self.assertEqual(sorted(set(df["responder"].astype(float))), [0.0, 1.0])

    def test_with_a_missing_cell_the_column_holds_true_false_and_a_missing_value(self):
        df = from_csv(arm=ARM, responder=[None] + RESPONDER[1:])
        self.assertEqual(str(df["responder"].dtype), "object")
        self.assertEqual(_true_false_cols(df), ["responder"])
        self.assertEqual(_numeric_cols(df), [])

    def test_a_workbook_column_of_true_and_false_is_read_the_same_way(self):
        raw = io.BytesIO()
        pd.DataFrame({"arm": ARM, "responder": RESPONDER, "weight": WEIGHT}).to_excel(raw, index=False)
        df = load_dataframe("table.xlsx", raw.getvalue())
        self.assertEqual(str(df["responder"].dtype), "bool")
        self.assertEqual((_true_false_cols(df), _numeric_cols(df)), (["responder"], ["weight"]))

    def test_which_columns_are_columns_of_true_and_false(self):
        df = pd.DataFrame({
            "as_read": RESPONDER,
            "nullable": pd.array(RESPONDER[:19] + [None], dtype="boolean"),
            "with_a_gap": [None] + RESPONDER[1:],
            "zero_and_one": [int(value) for value in RESPONDER],
            "yes_and_no": ["yes" if value else "no" for value in RESPONDER],
            "words": ["TRUE" if value else "FALSE" for value in RESPONDER[:19]] + ["maybe"],
            "mixed": RESPONDER[:19] + ["unknown"],
            "empty": [None] * 20,
            "weight": WEIGHT,
        })
        self.assertEqual(_true_false_cols(df), ["as_read", "nullable", "with_a_gap"])
        # numbers stay numbers: a column of 0 and 1 is what its author typed
        self.assertEqual(_numeric_cols(df), ["zero_and_one", "weight"])


class TheLinkerTest(SimpleTestCase):
    def link(self, df, kind, text):
        return link_claim_to_table(claim(*kind, text), df)

    def not_linked(self, link, reason):
        self.assertEqual((link.status, link.data_spec, link.reason), ("ambiguous", None, reason))
        self.assertEqual(link.candidates.get("true_false"), ["responder"])

    def test_the_only_column_pandas_calls_numeric_is_true_and_false(self):
        """This table was linked: the t-test of the check ran on 1 and 0."""
        link = self.link(from_csv(arm=ARM, responder=RESPONDER), T_TEST, "the outcome differed between arms")
        self.not_linked(link, f"could not confidently pick one value + one 2-level group; {ONE}")
        self.assertEqual(link.candidates["numeric"], [])

    def test_a_sentence_that_names_the_column_as_what_was_tested(self):
        df = from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT)
        for text in ("responder differed by arm", "responder differed between groups", "the rate of responder differed"):
            with self.subTest(text=text):
                link = self.link(df, T_TEST, text)
                self.not_linked(link, f"could not confidently pick one value + one 2-level group; {ONE}")
                # weight is the only column of numbers, and the sentence does not name it: it is not put in the place
                self.assertEqual(link.candidates["numeric"], ["weight"])

    def test_the_column_as_the_grouping_of_named_values_is_linked(self):
        df = from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT)
        link = self.link(df, T_TEST, "weight differed by responder")
        self.assertEqual((link.status, link.reason), ("linked", "value 'weight' x group 'responder' levels ['True', 'False']"))
        spec = link.data_spec
        self.assertEqual(spec.variable_names, ["weight", "responder", "True", "False"])
        self.assertEqual(spec.groups, [[w for w, r in zip(WEIGHT, RESPONDER) if r], [w for w, r in zip(WEIGHT, RESPONDER) if not r]])
        self.assertEqual([len(group) for group in spec.groups], [sum(RESPONDER), len(RESPONDER) - sum(RESPONDER)])

    def test_a_correlation_with_the_column(self):
        link = self.link(from_csv(responder=RESPONDER, weight=WEIGHT), PEARSON, "responder and weight were correlated")
        self.not_linked(link, f"need two mentioned numeric columns for a correlation; {ONE}")
        # with two columns of numbers in the table, those two are not put in the place of the pair the sentence names
        link = self.link(from_csv(responder=RESPONDER, weight=WEIGHT, age=AGE), PEARSON, "responder and weight were correlated")
        self.not_linked(link, f"need two mentioned numeric columns for a correlation; {ONE}")
        self.assertEqual(link.candidates["numeric"], ["weight", "age"])

    def test_an_anova_of_the_column(self):
        df = from_csv(site=SITE, responder=RESPONDER, weight=WEIGHT)
        link = self.link(df, ANOVA, "responder differed by site")
        self.not_linked(link, f"could not confidently pick one value + one k-level group; {ONE}")
        self.assertEqual((link.candidates["numeric"], link.candidates["k_level_groups"]), (["weight"], ["site"]))

    def test_a_table_whose_second_column_is_true_and_false_cannot_give_a_correlation(self):
        """The sentence names no column. The two columns of the table were taken as the pair."""
        link = self.link(from_csv(responder=RESPONDER, weight=WEIGHT), PEARSON, "the two measures were correlated")
        self.not_linked(link, f"need two mentioned numeric columns for a correlation; {ONE}")

    def test_a_table_of_a_grouping_and_the_column_cannot_give_an_anova(self):
        link = self.link(from_csv(site=SITE, responder=RESPONDER), ANOVA, "the outcome differed by site")
        self.not_linked(link, f"could not confidently pick one value + one k-level group; {ONE}")

    def test_the_column_named_beside_the_named_values_does_not_stand_in_the_way(self):
        """The sentence names the values, so nothing is put in their place."""
        only_true = from_csv(arm=ARM, responder=[True] * 20, weight=WEIGHT)             # a column that has one level is no grouping
        link = self.link(only_true, T_TEST, "among responder patients, weight differed by arm")
        self.assertEqual((link.status, link.reason), ("linked", "value 'weight' x group 'arm' levels ['A', 'B']"))
        link = self.link(from_csv(site=SITE, responder=RESPONDER, weight=WEIGHT), ANOVA, "weight differed by site, also among responder patients")
        self.assertEqual((link.status, link.reason), ("linked", "ANOVA 'weight' x 'site' (3 groups)"))
        link = self.link(from_csv(responder=RESPONDER, weight=WEIGHT, age=AGE), PEARSON, "weight and age were correlated in responder patients")
        self.assertEqual((link.status, link.reason), ("linked", "correlation 'weight' x 'age'"))

    def test_the_only_column_of_numbers_is_not_put_in_the_place_of_values_the_sentence_does_not_name(self):
        """The authors may have tested the column of TRUE and FALSE. Without it in the table, the one
        column of numbers is the only candidate, and the claim is linked as it was."""
        text = "the outcome differed between arms"
        link = self.link(from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT), T_TEST, text)
        self.not_linked(link, f"could not confidently pick one value + one 2-level group; {ONE}")
        self.assertEqual(link.candidates["numeric"], ["weight"])
        link = self.link(from_csv(arm=ARM, weight=WEIGHT), T_TEST, text)
        self.assertEqual((link.status, link.reason), ("linked", "value 'weight' x group 'arm' levels ['A', 'B']"))
        # the same for a correlation and for an ANOVA
        link = self.link(from_csv(responder=RESPONDER, weight=WEIGHT, age=AGE), PEARSON, "the two measures were correlated")
        self.not_linked(link, f"need two mentioned numeric columns for a correlation; {ONE}")
        link = self.link(from_csv(weight=WEIGHT, age=AGE), PEARSON, "the two measures were correlated")
        self.assertEqual((link.status, link.reason), ("linked", "correlation 'weight' x 'age'"))
        link = self.link(from_csv(site=SITE, responder=RESPONDER, weight=WEIGHT), ANOVA, "the outcome differed by site")
        self.not_linked(link, f"could not confidently pick one value + one k-level group; {ONE}")
        link = self.link(from_csv(site=SITE, weight=WEIGHT), ANOVA, "the outcome differed by site")
        self.assertEqual((link.status, link.reason), ("linked", "ANOVA 'weight' x 'site' (3 groups)"))

    def test_two_such_columns_are_named_together(self):
        df = from_csv(arm=ARM, responder=RESPONDER, relapse=RESPONDER[::-1])
        link = self.link(df, T_TEST, "the outcome differed between arms")
        self.assertEqual(link.status, "ambiguous")
        self.assertEqual(link.reason, "could not confidently pick one value + one 2-level group; 'responder', 'relapse' hold TRUE and FALSE: "
                                      "they are columns of categories and are not tested as numbers")

    def test_a_sentence_that_does_not_name_the_column_is_linked_as_before(self):
        df = from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT)
        link = self.link(df, T_TEST, "weight differed by arm")
        self.assertEqual((link.status, link.reason), ("linked", "value 'weight' x group 'arm' levels ['A', 'B']"))
        self.assertEqual(link.data_spec.groups, [WEIGHT[:10], WEIGHT[10:]])
        link = self.link(from_csv(weight=WEIGHT, age=AGE, responder=RESPONDER), PEARSON, "weight and age were correlated")
        self.assertEqual((link.status, link.reason), ("linked", "correlation 'weight' x 'age'"))
        self.assertEqual((link.data_spec.x, link.data_spec.y), (WEIGHT, [float(a) for a in AGE]))

    def test_a_column_of_0_and_1_is_a_column_of_numbers(self):
        df = from_csv(arm=ARM, improved=[int(value) for value in RESPONDER])
        self.assertEqual(str(df["improved"].dtype), "int64")
        link = self.link(df, T_TEST, "the outcome differed between arms")
        self.assertEqual(link.status, "linked")
        self.assertEqual(link.data_spec.groups, [[float(value) for value in RESPONDER[:10]], [float(value) for value in RESPONDER[10:]]])


class TheCheckTest(SimpleTestCase):
    """What the manuscript check answers: no verdict on numbers that were never the authors' numbers."""

    def one(self, sentence, df):
        (verdict,) = verify_manuscript(sentence, dataframe=df).claim_verdicts
        return verdict

    def test_a_claim_on_the_column_gets_no_verdict_and_the_reason(self):
        tables = {
            "Response differed between arms, t(18) = -1.78, p = .092.": (
                from_csv(arm=ARM, responder=RESPONDER), "could not confidently pick one value + one 2-level group"),
            "Responder differed by arm, t(18) = -1.78, p = .092.": (
                from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT), "could not confidently pick one value + one 2-level group"),
            "Responder and weight were correlated, r(18) = .27, p = .245.": (
                from_csv(responder=RESPONDER, weight=WEIGHT), "need two mentioned numeric columns for a correlation"),
            "Responder differed by site, F(2, 17) = 0.50, p = .615.": (
                from_csv(site=SITE, responder=RESPONDER, weight=WEIGHT), "could not confidently pick one value + one k-level group"),
        }
        for sentence, (df, first_half) in tables.items():
            with self.subTest(sentence=sentence):
                verdict = self.one(sentence, df)
                self.assertEqual(verdict.verdict.name, "INSUFFICIENT_DATA")
                self.assertIsNone(verdict.recomputed_statistic)
                self.assertEqual(verdict.notes[:2], ["no linked dataset for this claim", f"data link: {first_half}; {ONE}"])

    def test_the_t_test_that_was_recomputed_on_1_and_0_is_the_one_that_is_no_longer_run(self):
        """What the check computed before: Student's t-test of the column as 1 and 0 between the arms."""
        as_numbers = [float(value) for value in RESPONDER]
        on_one_and_zero = stats.ttest_ind(as_numbers[:10], as_numbers[10:], equal_var=True)
        sentence = f"Response differed between arms, t(18) = {on_one_and_zero.statistic:.2f}, p = {on_one_and_zero.pvalue:.3f}."
        verdict = self.one(sentence, from_csv(arm=ARM, responder=RESPONDER))
        self.assertEqual((verdict.verdict.name, verdict.recomputed_statistic), ("INSUFFICIENT_DATA", None))
        # the same numbers typed as 0 and 1 are the authors' numbers, and the claim is verified on them
        typed = self.one(sentence, from_csv(arm=ARM, improved=[int(value) for value in RESPONDER]))
        self.assertEqual(typed.verdict.name, "VERIFIED")
        self.assertAlmostEqual(typed.recomputed_statistic, float(on_one_and_zero.statistic), places=10)

    def test_values_grouped_by_the_column_are_recomputed(self):
        yes, no = ([w for w, r in zip(WEIGHT, RESPONDER) if r is keep] for keep in (True, False))
        expected = stats.ttest_ind(yes, no, equal_var=True)
        sentence = f"Weight differed by responder, t(18) = {expected.statistic:.2f}, p = {expected.pvalue:.3f}."
        verdict = self.one(sentence, from_csv(arm=ARM, responder=RESPONDER, weight=WEIGHT))
        self.assertEqual(verdict.verdict.name, "VERIFIED")
        self.assertAlmostEqual(verdict.recomputed_statistic, float(expected.statistic), places=10)
        self.assertEqual([note for note in verdict.notes if note.startswith("data link:")], [])

    def test_a_claim_that_is_not_linked_for_another_reason_gets_no_such_note(self):
        df = pd.DataFrame({"arm": ARM, "weight": WEIGHT, "age": AGE})
        verdict = self.one("The outcome differed between arms, t(18) = 2.10, p = .050.", df)
        self.assertEqual(verdict.verdict.name, "INSUFFICIENT_DATA")
        self.assertEqual(verdict.notes, ["no linked dataset for this claim"])

    def test_a_bundle_of_tables_says_it_too(self):
        from core.manuscript.bundle_ingest import make_multitable_linker

        tables = [("first.csv", from_csv(arm=ARM, responder=RESPONDER)), ("second.csv", pd.DataFrame({"site": SITE, "note": ["x"] * 20}))]
        linker = make_multitable_linker(tables)
        profile = verify_manuscript("Response differed between arms, t(18) = -1.78, p = .092.", dataframe=tables[0][1], linker=linker)
        (verdict,) = profile.claim_verdicts
        self.assertEqual(verdict.verdict.name, "INSUFFICIENT_DATA")
        self.assertIn(f"data link: could not confidently pick one value + one 2-level group; {ONE}", verdict.notes)
