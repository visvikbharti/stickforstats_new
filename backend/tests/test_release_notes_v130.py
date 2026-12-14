"""The release notes of version 1.3.0 say what the code returns.

Every number in the column "Version 1.3.0" of the examples, the sizes, and the sentence under the table are
computed here through the two routes and the engine. The column "Version 1.2.0" was computed with the code of
that version, which cannot be run from this branch. The figures of the known limit are those of
KNOWN_ISSUES.md, which tests/test_known_issues_file.py computes.
"""
import json
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from scipy import stats

from core.guardian import procedures as procedures_of_the_registry
from core.guardian import router
from tests import test_a_request_is_read_by_the_gate as gate

ROOT = Path(settings.BASE_DIR).parent
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
KNOWN = ROOT / "KNOWN_ISSUES.md"
SIGNED, INDEPENDENT, ENGINE = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/mann-whitney/", "/api/v1/autonomous/cascade/"
BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheRankTestsSectionTest(SimpleTestCase):
    def setUp(self):
        self.text = NOTES.read_text(encoding="utf-8")
        self.flat = " ".join(self.text.split())
        start = self.text.index("## The Wilcoxon signed-rank test and the Mann-Whitney test")
        section = self.text[start:self.text.index("\n## ", start + 1)]        # the examples of this section, and of no other
        self.rows = {line.split("|")[1].strip(): line.split("|")[3].strip() for line in section.splitlines()
                     if line.startswith("| ") and not line.startswith("| Sample") and not line.startswith("|---")}

    def _route(self, url, **body):
        response = Client().post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["high_precision_result"]

    def _engine(self, test, data, **declared):
        response = Client().post(ENGINE, json.dumps(dict(test=test, data=data, outcome_type="continuous", **declared)),
                                 content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["result"]

    def _row(self, starts_with):
        found = [cell for sample, cell in self.rows.items() if sample.startswith(starts_with)]
        self.assertEqual(len(found), 1, starts_with)
        return found[0]

    def test_the_table_has_six_examples(self):
        self.assertEqual(len(self.rows), 6)

    def test_the_sizes(self):
        self.assertEqual((router.SIGNED_RANK_EXACT_UP_TO, router.MANN_WHITNEY_EXACT_BOTH_UP_TO, router.MANN_WHITNEY_EXACT_SMALLER_UP_TO,
                          router.MANN_WHITNEY_EXACT_LARGER_UP_TO), (500, 50, 8, 1000))
        self.assertIn("reports an exact p-value for up to 500 non-zero differences, and the Mann-Whitney test when both groups have at "
                      "most 50 values, or the smaller at most 8 and the larger at most 1,000.", self.flat)

    def test_the_seven_pairs_and_the_pairs_that_do_not_differ(self):
        self.assertIn("before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4", self.flat)
        for scale in (1, 10):
            first, second = [round(v * scale, 6) for v in BEFORE], [round(v * scale, 6) for v in AFTER]
            route = self._route(SIGNED, x=first, y=second)
            engine = self._engine("wilcoxon_signed_rank", {"a": first, "b": second}, matched=True)
            for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
                self.assertEqual(f'{p} in every unit, "{method}"', self._row("Seven pairs"))
        nine = self._route(SIGNED, x=[3] * 9 + [1, 2, 3, 4, 5], y=[3] * 9 + [2, 4, 6, 8, 10])
        self.assertEqual(f'{float(nine["p_value"])}, "{nine["p_value_method"]}"', self._row("Nine pairs"))

    def test_six_positive_and_fifteen_negative_differences(self):
        differences = [1.5] * 6 + [-1.5] * 15
        base = [20.0 + 2.0 * i for i in range(21)]
        first = [b + d for b, d in zip(base, differences)]
        route = self._route(SIGNED, x=first, y=base)
        engine = self._engine("wilcoxon_signed_rank", {"a": first, "b": base}, matched=True)
        for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
            self.assertEqual(f'{p:.4f}, "{method}"', self._row("Six positive"))
        approximate = float(stats.wilcoxon(differences, method="approx").pvalue)
        self.assertIn(f"For 21 differences of one size, 6 of them positive, it gives p = {approximate:.4f}, below the 5% level, where "
                      f"the exact p-value is {float(route['p_value']):.4f}.", self.flat)
        self.assertLess(approximate, 0.05)
        self.assertGreater(float(route["p_value"]), 0.05)

    def test_the_two_mann_whitney_examples(self):
        tied = self._route(INDEPENDENT, group1=[1, 1, 2], group2=[3, 3, 3, 4])
        self.assertEqual(f'{float(tied["p_value"]):.4f}, "{tied["p_value_method"]}"', self._row("[1, 1, 2]"))
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        route = self._route(INDEPENDENT, group1=x, group2=y)
        engine = self._engine("mann_whitney_u", {"a": x, "b": y}, declared_independent=True)
        for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
            self.assertEqual(f'{p:.6f}, "{method}"', self._row("Ten values against ten"))

    def test_a_one_sided_request(self):
        low = [10.1, 11.4, 9.8, 12.3, 10.9, 11.7, 9.5, 12.8, 10.4, 11.1]
        high = [11.2, 12.7, 11.3, 14.0, 12.8, 13.8, 11.8, 15.3, 13.1, 14.0]
        greater = self._route(SIGNED, x=high, y=low, alternative="greater")
        self.assertEqual(f'{float(greater["p_value"]):.5f}, "{greater["p_value_method"]}"', self._row("Ten pairs"))

    def test_the_options_that_are_answered_400(self):
        self.assertIn('answered 400**: `zero_method` "pratt" or "zsplit", `correction` true, `use_continuity` false.', self.flat)
        for url, body in ((SIGNED, dict(x=BEFORE, y=AFTER, zero_method="pratt")), (SIGNED, dict(x=BEFORE, y=AFTER, zero_method="zsplit")),
                          (SIGNED, dict(x=BEFORE, y=AFTER, correction=True)),
                          (INDEPENDENT, dict(group1=[1, 1, 2], group2=[3, 3, 3, 4], use_continuity=False))):
            self.assertEqual(Client().post(url, json.dumps(body), content_type="application/json").status_code, 400, body)

    def test_the_known_limit_is_the_one_of_the_known_issues(self):
        known = " ".join(KNOWN.read_text(encoding="utf-8").split())
        for figure in ("in up to 11.8% of samples; with 9 against 51, in up to 15.0%.", "gets p = 0.020, where the exact"):
            self.assertIn(figure, known)
            self.assertIn(figure, self.flat)
        self.assertIn("where the exact p-value is 0.30.", self.flat)
        self.assertIn("where the exact value is 0.30.", known)



@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "release-notes-gate"}})
class WhatARequestMayHoldTest(TestCase):
    """The section on what a request may hold in the place of a number. Every sentence of the column
    "Version 1.3.0" is what the server answers. The column "Version 1.2.0" was computed with the
    code of that version, which cannot be run from this branch."""

    client_class = gate.AnErrorIsAnAnswer

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## What a request may hold in the place of a number")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())
        self.rows = {line.split("|")[1].strip(): line.split("|")[3].strip() for line in self.section.splitlines()
                     if line.startswith("| ") and not line.startswith("| In the place")}
        self.text, self.true_or_false = (re.findall(r'"([^"]+)"', self.rows[row])[0] for row in ("Numbers written as text", "`true` and `false`"))

    def _post(self, url, body):
        return self.client.post(url, data=body if isinstance(body, str) else json.dumps(body), content_type="application/json")

    def _says(self, answer, sentence, about):
        # the status first: an answer that is no refusal holds no sentence to compare
        self.assertEqual(answer.status_code, 400, (about, answer.content[:200]))
        self.assertEqual(answer.json()["error"], sentence, about)

    def _every_route_refuses(self, column, sentence):
        for way, (url, body) in gate.requests_with(column).items():
            self._says(self._post(url, body), sentence, way)

    def test_two_whole_numbers_that_one_double_holds(self):
        row = self.rows["Two different whole numbers that one double holds (9007199254740992 and 9007199254740993) in one column"]
        sentence = re.findall(r'"([^"]+)"', row)[0]
        self.assertTrue(row.startswith("400: "), row)
        self.assertEqual((2 ** 53, 2 ** 53 + 1, float(2 ** 53) == float(2 ** 53 + 1)), (9007199254740992, 9007199254740993, True))
        self._every_route_refuses([2 ** 53, 2 ** 53 + 1] + gate.A[2:], sentence)
        # one such number alone is read, by every route of the section
        for way, (url, body) in gate.requests_with([2 ** 53 + 1] + gate.A[1:]).items():
            self.assertEqual(self._post(url, body).status_code, 200, way)
        for needed in ("one such number in each of two groups is refused in the same way.",
                       "One such number alone is rounded like every other number, and is read.",
                       "there two such numbers are still read as one value."):
            self.assertIn(needed, self.flat)

    def test_the_table_has_nine_lines_and_the_section_names_the_routes(self):
        self.assertEqual(len(self.rows), 9)
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.flat))
        self.assertIn("and the two exports of its report", self.flat)
        self.assertIn("the two routes under `/api/v1/genomics/` for a matrix sent as `expression_matrix`", self.flat)
        sent = {url.strip("/") for url, _body in gate.requests_with(gate.A).values()}
        self.assertEqual(named | {"api/guardian/export/json/", "api/guardian/export/pdf/", "api/v1/genomics/differential-expression/",
                                  "api/v1/genomics/volcano-plot/"}, {address + "/" for address in sent})

    def test_text_and_true_or_false(self):
        self.assertEqual(self.rows["One `true` among numbers"].split("|")[0].strip(), "400, the sentence about True and False")
        self.assertEqual(self.rows["A word among numbers"], "400, the sentence about text")
        self.assertTrue(self.rows["Numbers written as text"].startswith("400: ") and self.rows["`true` and `false`"].startswith("400: "))
        self._every_route_refuses([str(value) for value in gate.A], self.text)
        self._every_route_refuses([9.1, "high"] + gate.A[2:], self.text)
        self._every_route_refuses([True, False, True, True, False, True], self.true_or_false)
        self._every_route_refuses([9.1, True] + gate.A[2:], self.true_or_false)

    def test_a_missing_value(self):
        row = self.rows["`null` among numbers"]
        self.assertTrue(row.startswith("a missing value: it is left out, and the answer says so."), row)
        sent = gate.requests_with([9.1, None] + gate.A[2:])
        note = ["1 missing value(s) were removed from group 1"]
        self.assertEqual(self._post(*sent["the check, groups in a list"]).json()["notes"], note)
        self.assertEqual(self._post(*sent["the export as JSON"]).status_code, 200)
        self.assertEqual(self._post(*sent["the engine"]).json()["guardian_report"]["notes"], note)
        self.assertEqual(self._post(*sent["the normality check"]).json()["missing_removed"], 1)
        for way in ("differential expression", "the volcano plot"):
            self.assertEqual(self._post(*sent[way]).json()["guardian_summary"]["features_with_missing_values"], 1, way)
        self._says(self._post(*sent["the far values of a column"]), re.findall(r'"([^"]+)"', row)[0], "the outlier route")

    def test_a_table_that_holds_no_numbers(self):
        sentence = re.findall(r'"([^"]+)"', self.rows["A table of counts written as text"])[0]
        self.assertEqual(self.rows["A table of `true` and `false`"], "400, the sentence about the table")
        for table in ([["12", "5"], ["3", "9"]], [[True, False], [True, True]]):
            for url, body in (("/api/guardian/check/", {"test_type": "chi_square_independence", "data": {"observed": table}}),
                              ("/api/v1/autonomous/cascade/", {"test": "chi_square_independence", "data": {"observed": table}})):
                self._says(self._post(url, body), sentence, url)

    def test_a_number_of_more_than_308_digits_as_alpha(self):
        self.assertEqual(self.rows["A whole number of more than 308 digits as `alpha`"], "400")
        # 308 digits are still a double; a whole number of 310 digits is beyond the largest one
        self.assertEqual(float("1" + "0" * 308), 1e308)
        with self.assertRaises(OverflowError):
            float(int("1" + "0" * 309))
        sent = gate.requests_with(gate.A)
        for way in ("the check, groups in a list", "the export as JSON", "the export as PDF", "the engine", "differential expression", "the volcano plot"):
            url, body = sent[way]
            text = json.dumps(dict(body, alpha=0.5)).replace('"alpha": 0.5', '"alpha": 1' + "0" * 309)
            self.assertEqual(self._post(url, text).status_code, 400, way)

    def test_labels_are_no_values(self):
        self.assertIn("Two columns of category labels for a chi-square or Fisher's exact test are labels and no values: texts, codes and "
                      "`true` or `false` name categories there.", self.flat)
        answers = [True, False, True, True, False, False, True, False, True, True, False, True]
        arms = ["t", "c", "t", "t", "c", "c", "c", "c", "t", "t", "c", "t"]
        for first in (answers, ["y" if answer else "n" for answer in answers], [int(answer) for answer in answers]):
            answer = self._post("/api/v1/autonomous/cascade/", {"test": "fisher_exact", "data": {"answer": first, "arm": arms}})
            self.assertEqual((answer.status_code, answer.json()["final_test"]), (200, "fisher_exact"))
            self.assertAlmostEqual(answer.json()["result"]["p_value"], stats.fisher_exact([[5, 0], [1, 6]])[1], places=12)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "release-notes-defaults"}})
class ChangesOfADefaultSectionTest(TestCase):
    """The section on the two routes that compute Welch's test unless they are asked otherwise. The
    column "Version 1.3.0" of its two tables is computed here through the routes. Version 1.2.0
    answered the first request of each table with the test that pools the variances; that test is
    computed here by SciPy and compared with the column "Version 1.2.0"."""

    T_TEST, ANOVA = "/api/v1/stats/ttest/", "/api/v1/stats/anova/"
    FIRST = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0]
    BETWEEN = [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4]
    LAST = [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]
    ANOVA_HEADING = "### The ANOVA route computes Welch's ANOVA for a one-way request unless the classical test is named"

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## Changes of a default")
        section = text[start:text.index("\n## ", start + 1)]
        self.assertEqual(re.findall(r"^### (.+)$", section, re.M),
                         ["The t-test route computes Welch's t-test unless it is asked for equal variances", self.ANOVA_HEADING[4:]])
        t_test, anova = section.split(self.ANOVA_HEADING)
        self.t_test, self.anova = " ".join(t_test.split()), " ".join(anova.split())
        self.t_rows, self.anova_rows = self._rows(t_test), self._rows(anova)

    @staticmethod
    def _rows(part):
        return {line.split("|")[1].strip(): (line.split("|")[2].strip(), line.split("|")[3].strip()) for line in part.splitlines()
                if line.startswith("| ") and not line.startswith("| Request") and not line.startswith("|---")}

    def _post(self, url, body, status=200):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def _t(self, **more):
        answer = self._post(self.T_TEST, dict({"test_type": "two_sample", "data1": self.FIRST, "data2": self.LAST}, **more))
        result = answer["high_precision_result"]
        return answer.get("test_name"), float(result["df"]), float(result["p_value"]), float(result["ci_lower"]), float(result["ci_upper"])

    def _f(self, **more):
        answer = self._post(self.ANOVA, dict({"groups": [self.FIRST, self.BETWEEN, self.LAST]}, **more))
        result = answer["high_precision_result"]
        return answer.get("test_name"), result["df_between"], float(result["df_within"]), float(result["f_statistic"]), float(result["p_value"])

    def test_the_table_of_the_t_test(self):
        self.assertIn("Two samples of eight values, 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0, sent to "
                      "the code of version 1.2.0 and to this branch:", self.t_test)
        self.assertEqual(list(self.t_rows), ["nothing about the variances", '`"equal_var": true`', '`"equal_var": false`',
                                             '`"parameters": {"equal_var": "no"}`'])
        name, df, p, low, high = self._t()
        self.assertEqual(name, "Welch's t-test")
        welch = f"Welch's: {df:.2f} degrees of freedom, p = {p:.6f}, difference {low:.3f} to {high:.3f}"
        name, df, p, low, high = self._t(equal_var=True)
        self.assertEqual(name, "Student's t-test (equal variances)")
        student = f"Student's: {df:.0f} degrees of freedom, p = {p:.7f}, difference {low:.3f} to {high:.3f}"
        self.assertEqual(self.t_rows["nothing about the variances"], (student, welch))
        self.assertEqual(self.t_rows['`"equal_var": true`'], ("Student's, the same numbers", "Student's, the same numbers"))
        name, _df, p, _low, _high = self._t(equal_var=False)
        self.assertEqual((name, self.t_rows['`"equal_var": false`']), ("Welch's t-test", (f"Welch's, p = {p:.6f}", f"Welch's, p = {p:.6f}")))
        self._post(self.T_TEST, {"test_type": "two_sample", "data1": self.FIRST, "data2": self.LAST, "parameters": {"equal_var": "no"}}, status=400)
        self.assertEqual(self.t_rows['`"parameters": {"equal_var": "no"}`'], ("Student's", "status 400"))
        # the two tests by SciPy: the pooled one is what version 1.2.0 answered a request that said nothing
        pooled = stats.ttest_ind(self.FIRST, self.LAST, equal_var=True)
        interval = pooled.confidence_interval(0.95)
        self.assertEqual(f"Student's: {pooled.df:.0f} degrees of freedom, p = {pooled.pvalue:.7f}, difference {interval.low:.3f} to {interval.high:.3f}",
                         student)
        unpooled = stats.ttest_ind(self.FIRST, self.LAST, equal_var=False)
        interval = unpooled.confidence_interval(0.95)
        self.assertEqual(f"Welch's: {unpooled.df:.2f} degrees of freedom, p = {unpooled.pvalue:.6f}, difference {interval.low:.3f} to "
                         f"{interval.high:.3f}", welch)
        self.assertNotEqual(student.split(": ", 1)[1], welch.split(": ", 1)[1])

    def test_the_table_of_the_anova(self):
        self.assertIn("Three groups of eight values, 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0; 5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4; and 7.9, 9.4, "
                      "6.6, 10.8, 8.1, 7.2, 11.5, 9.0, sent to the code of version 1.2.0 and to this branch.", self.anova)
        self.assertEqual(list(self.anova_rows), ['`"anova_type": "one_way"`, or no type', '`"anova_type": "welch_anova"`',
                                                 '`"anova_type": "one_way_anova"`', '`"post_hoc": "dunnett"`'])
        shown = {}
        for sent in ({}, {"anova_type": "one_way"}, {"anova_type": "welch_anova"}, {"anova_type": "one_way_anova"}):
            name, df1, df2, f, p = self._f(**sent)
            shown[sent.get("anova_type")] = (name, f"F({df1}, {df2:.2f}) = {f:.2f}, p = {p:.5f}", f"F({df1}, {df2:.0f}) = {f:.2f}, p = {p:.7f}")
        self.assertEqual({key: value[0] for key, value in shown.items()},
                         {None: "Welch's ANOVA", "one_way": "Welch's ANOVA", "welch_anova": "Welch's ANOVA",
                          "one_way_anova": "One-way ANOVA (equal variances)"})
        self.assertEqual(shown[None], shown["one_way"])
        self.assertEqual(shown["welch_anova"], shown["one_way"])
        welch, classical = "Welch's: " + shown["one_way"][1], "classical: " + shown["one_way_anova"][2]
        self.assertEqual(self.anova_rows['`"anova_type": "one_way"`, or no type'], (classical, welch))
        self.assertEqual(self.anova_rows['`"anova_type": "welch_anova"`'], ("classical, the same numbers", "Welch's, the same numbers"))
        self.assertEqual(self.anova_rows['`"anova_type": "one_way_anova"`'], ("classical, the same numbers", "classical, the same numbers"))
        refused = self._post(self.ANOVA, {"groups": [self.FIRST, self.BETWEEN, self.LAST], "post_hoc": "dunnett"}, status=400)
        self.assertIn("It computes: tukey, bonferroni, scheffe, games_howell.", refused["details"]["post_hoc"][0])
        self.assertEqual(self.anova_rows['`"post_hoc": "dunnett"`'], ("status 422, and no ANOVA", "status 400, with the list"))
        # the classical test by SciPy: what version 1.2.0 answered a one-way request
        pooled = stats.f_oneway(self.FIRST, self.BETWEEN, self.LAST)
        self.assertEqual(f"classical: F(2, 21) = {pooled.statistic:.2f}, p = {pooled.pvalue:.7f}", classical)
        self.assertNotEqual(shown["one_way"][1], shown["one_way_anova"][1])

    def test_the_sentences_of_the_two_subsections_name_what_the_answers_hold(self):
        answer = self._post(self.ANOVA, {"groups": [self.FIRST, self.BETWEEN, self.LAST], "post_hoc": "tukey"})
        for field in ("procedure", "test_name", "post_hoc"):
            self.assertIn(field, answer)
        for needed in ('`"anova_type": "one_way_anova"` for the classical one-way F test, `"welch_anova"` for Welch\'s.',
                       "(`post_hoc.name`, `post_hoc.assumes_equal_variances`)",
                       "`post_hoc.note` holds one sentence that says so and names the two consistent requests",
                       'version 1.2.0 put "Homogeneity of variances violated. Consider Welch\'s ANOVA." into `recommendations`.',
                       "**`dunnett`, `sidak`, `holm` and `lsd` are refused** with status 400",
                       "Observed power belongs to the classical F test and is absent with Welch's ANOVA.",
                       "and says why (`not_defined`)"):
            self.assertIn(needed, self.anova)
        self.assertEqual(sorted(answer["post_hoc"]), ["assumes_equal_variances", "name", "note"])
        views = (ROOT / "backend/api/v1/views.py").read_text(encoding="utf-8")
        for sentence in ("Homogeneity of variances violated. Consider Welch's ANOVA.", "Variances appear unequal. Welch's t-test is recommended."):
            self.assertNotIn(sentence, views)
        self.assertIn('Version 1.2.0 put "Variances appear unequal. Welch\'s t-test is recommended." into `recommendations`', self.t_test)
        for name in ("dunnett", "sidak", "holm", "lsd"):
            self._post(self.ANOVA, {"groups": [self.FIRST, self.BETWEEN, self.LAST], "post_hoc": name}, status=400)


class TheColumnOfTrueAndFalseSectionTest(SimpleTestCase):
    """The section on a column of TRUE and FALSE in a table of the manuscript check. Its example is
    run here; the t that version 1.2.0 recomputed is Student's t-test of the column as 1 and 0."""

    ARM = ["A"] * 10 + ["B"] * 10
    RESPONDER = [True, True, False, True, False, False, True, False, False, False, True, True, True, False, True, True, True, False, True, True]
    WEIGHT = [61.2, 58.4, 64.9, 60.1, 66.3, 59.8, 62.7, 65.0, 63.4, 60.9, 68.1, 70.4, 66.9, 71.8, 69.2, 73.0, 67.5, 72.2, 70.9, 68.8]
    NOTE = ("data link: could not confidently pick one value + one 2-level group; 'responder' holds TRUE and FALSE: it is a column of "
            "categories and is not tested as numbers")

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## The manuscript check does not test a column of TRUE and FALSE as numbers")
        self.flat = " ".join(text[start:text.index("\n## ", start + 1)].split())

    def _table(self, **columns):
        from core.manuscript.data_loader import load_dataframe

        names = list(columns)
        cell = lambda value: {True: "TRUE", False: "FALSE"}[value] if isinstance(value, bool) else str(value)      # noqa: E731
        lines = [",".join(names)] + [",".join(cell(columns[name][i]) for name in names) for i in range(20)]
        return load_dataframe("table.csv", "\n".join(lines).encode())

    def test_the_example_of_the_section(self):
        from core.manuscript.verify_pipeline import verify_manuscript

        sentence = "Response differed between arms, t(18) = -1.78, p = .092."
        for needed in (f'the sentence "{sentence}"', f'"{self.NOTE}"',
                       "The code of version 1.2.0 links `responder` as the values, recomputes t = -1.90 on 1 and 0, and gives the verdict "
                       "ASSUMPTION_VIOLATED. Version 1.3.0 gives INSUFFICIENT_DATA with the note.",
                       "a table of 20 rows with the columns `arm` (A or B) and `responder` (TRUE or FALSE)"):
            self.assertIn(needed, self.flat)
        (verdict,) = verify_manuscript(sentence, dataframe=self._table(arm=self.ARM, responder=self.RESPONDER)).claim_verdicts
        self.assertEqual((verdict.verdict.name, verdict.recomputed_statistic), ("INSUFFICIENT_DATA", None))
        self.assertIn(self.NOTE, verdict.notes)
        as_numbers = [float(value) for value in self.RESPONDER]
        self.assertEqual(f"{stats.ttest_ind(as_numbers[:10], as_numbers[10:], equal_var=True).statistic:.2f}", "-1.90")
        self.assertEqual(len(self.ARM), 20)

    def test_the_third_column_of_the_example(self):
        from core.manuscript.claim_data_linker import link_claim_to_table
        from types import SimpleNamespace

        self.assertIn('With a third column `weight`, a sentence that begins "Weight differed by responder" is linked: the weights of the '
                      "rows with TRUE are compared with those of the rows with FALSE.", self.flat)
        table = self._table(arm=self.ARM, responder=self.RESPONDER, weight=self.WEIGHT)
        link = link_claim_to_table(SimpleNamespace(claim_type="t_statistic", test_name="independent t-test",
                                                   raw_text="Weight differed by responder"), table)
        self.assertEqual(link.status, "linked")
        self.assertEqual(link.data_spec.groups, [[w for w, r in zip(self.WEIGHT, self.RESPONDER) if r],
                                                 [w for w, r in zip(self.WEIGHT, self.RESPONDER) if not r]])

    def test_a_column_of_0_and_1_is_a_column_of_numbers(self):
        from core.manuscript.claim_data_linker import _numeric_cols

        self.assertIn("A column of 0 and 1 is a column of numbers, as its author typed it.", self.flat)
        table = self._table(arm=self.ARM, improved=[int(value) for value in self.RESPONDER])
        self.assertEqual(_numeric_cols(table), ["improved"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTTestOfASentenceSectionTest(SimpleTestCase):
    """The section on the t-test that the manuscript check recomputes for a sentence. Every row of its
    table is run here for version 1.3.0, on the tables of
    tests/test_the_words_of_the_sentence_decide_the_t_test.py. For version 1.2.0 the test and the
    statistic of a row are computed by the rule that version had, which that module writes down; the two
    verdicts on the variances in the last two rows were run with the code of that version."""

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## The manuscript check takes the t-test from the words of the sentence")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())

    @staticmethod
    def _one(sentence, table=None):
        from core.manuscript.verify_pipeline import verify_manuscript

        (verdict,) = verify_manuscript(sentence, dataframe=table).claim_verdicts
        return verdict

    def test_every_row_of_the_table(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        t = lambda result: f"{result.statistic:.2f}"                                    # noqa: E731
        welch, student, pair, student_b = rule.WELCH, rule.STUDENT, rule.PAIR, rule.STUDENT_B
        welch_s, student_s = rule.WELCH_S, rule.STUDENT_S
        whole, whole_b = f"{welch.df:.0f}", f"{student_b.df:.0f}"
        self.assertEqual((whole, f"{student.df:.0f}", f"{pair.df:.0f}", whole_b, f"{student_s.df:.0f}"), ("16", "20", "9", "18", "20"))
        tables = {"1": (rule.UNEQUAL, rule.CONTROL, rule.TREATED), "2": (rule.PAIRED, rule.BEFORE, rule.AFTER),
                  "3": (rule.VERY_UNEQUAL, rule.CONTROL, rule.SPREAD)}
        variances = "ASSUMPTION_VIOLATED, for the variances"
        # table; the words of the sentence; its degrees of freedom and statistic; the sentence; the cell of version 1.3.0; what the check answers
        rows = [
            ("1", "Welch's t-test", whole, t(welch), "Welch's t-test showed that the score differed by group, {}, p < .001.",
             "Welch's t-test, by the words: VERIFIED", ("VERIFIED", "welch_t", "words")),
            ("1", "equal variances not assumed", whole, t(welch), "The score differed by group (equal variances not assumed), {}, p < .001.",
             "Welch's t-test, by the words: VERIFIED", ("VERIFIED", "welch_t", "words")),
            ("1", None, whole, t(welch), "The score differed by group, {}, p < .001.",
             f"Welch's t-test, the only one that {whole} allows: VERIFIED", ("VERIFIED", "welch_t", "reproduction")),
            ("1", None, "20", "-9.99", "The score differed by group, {}, p < .001.",
             f"not determined (Student's t-test, the only one that 20 allows, gives t = {t(student)}): DISCREPANT", ("DISCREPANT", None, "not determined")),
            ("1", None, "33", t(student), "The score differed by group, {}, p < .001.",
             "no t-test has 33 degrees of freedom on the table: INSUFFICIENT_DATA", ("INSUFFICIENT_DATA", None, "not determined")),
            ("2", "A paired t-test", "9", t(pair), "A paired t-test showed that the score differed by time, {}, p < .001.",
             "paired t-test, by the words: VERIFIED", ("VERIFIED", "paired_t", "words")),
            ("2", None, "9", t(pair), "The score differed by time, {}, p < .001.",
             "paired t-test, the only one that 9 allows: VERIFIED", ("VERIFIED", "paired_t", "reproduction")),
            ("2", None, whole_b, t(student_b), "The score did not differ by time, {}, p = 0.285.",
             f"not determined (Student's and Welch's t-test both give t = {t(student_b)} with {whole_b}): VERIFIED, no test named",
             ("VERIFIED", None, "not determined")),
            ("3", "Welch's t-test", f"{welch_s.df:.2f}", t(welch_s), "Welch's t-test showed that the score differed by group, {}, p = 0.002.",
             "Welch's t-test: VERIFIED", ("VERIFIED", "welch_t", "words")),
            ("3", "Student's t-test", "20", t(student_s), "Student's t-test showed that the score differed by group, {}, p = 0.008.",
             f"Student's t-test: {variances}", ("ASSUMPTION_VIOLATED", "independent_t", "words")),
        ]
        printed = []
        for table, words, degrees, statistic, sentence, now, answered in rows:
            frame, first, second = tables[table]
            reported = f"t({degrees}) = {statistic}"
            holds = f'"{words}" and "{reported}"' if words else f'no such word, "{reported}"'
            then, recomputed, reproduced = rule.as_version_120_recomputed(degrees, statistic, first, second)
            if table == "3":
                # the statistic was reproduced; the verdict of version 1.2.0 was about the variances
                self.assertIs(reproduced, True, reported)
                before = f"{then}: {variances}"
            else:
                before = f"{then}: VERIFIED" if reproduced else f"{then}, t = {recomputed:.2f}: DISCREPANT"
            printed.append([table, holds, before, now])
            verdict = self._one(sentence.format(reported), frame)
            self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), answered, sentence.format(reported))
        in_the_notes = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in self.section.splitlines()
                        if line.startswith("| ") and not line.startswith("| Table")]
        self.assertEqual(in_the_notes, printed)

    def test_what_the_notes_of_three_rows_say(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        alone = self._one(f"The score differed by group, {rule.printed(rule.WELCH)}.", rule.UNEQUAL)
        self.assertIn("allow Welch's t-test alone, which reproduces the statistic", alone.notes[0])
        none = self._one("The score differed by group, t(20) = -9.99, p < .001.", rule.UNEQUAL)
        self.assertIn("allow Student's t-test alone, which does not reproduce the statistic", none.notes[0])
        # "A note gives the statistic, the degrees of freedom and the p-value of every t-test that was recomputed."
        self.assertEqual(none.notes[1], f"recomputed: Student's t-test: t = {rule.STUDENT.statistic:.4f}, df = 20.00, p = {rule.STUDENT.pvalue:.4g}")
        both = self._one(f"The score did not differ by time, {rule.printed(rule.STUDENT_B)}.", rule.PAIRED)
        self.assertIn("allow Student's t-test and Welch's t-test, and both reproduce the statistic", both.notes[0])
        self.assertEqual((both.recomputed_statistic, both.recomputed_p_value, both.assumptions_satisfied, both.assumptions_checked),
                         (None, None, None, False))
        self.assertIs(both.statistic_match, True)
        for needed in ("No test is named, and the claim has no recomputed statistic or p-value of its own and no verdict on assumptions.",
                       "A note gives the statistic, the degrees of freedom and the p-value of every t-test that was recomputed."):
            self.assertIn(needed, self.flat)

    def test_the_three_tables(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        t = lambda result: f"{result.statistic:.2f}"                                    # noqa: E731
        ratio = stats.tvar(rule.SPREAD) / stats.tvar(rule.CONTROL)
        self.assertIn(f"Table 1 has two groups of {len(rule.CONTROL)} and {len(rule.TREATED)} values (Student's t-test: t = {t(rule.STUDENT)} with "
                      f"{rule.STUDENT.df:.0f} degrees of freedom; Welch's: t = {t(rule.WELCH)} with {rule.WELCH.df:.2f}). Table 2 has two levels of "
                      f"{len(rule.BEFORE)} rows (paired: t = {t(rule.PAIR)} with {rule.PAIR.df:.0f}; Student's and Welch's: t = {t(rule.STUDENT_B)} "
                      f"with {rule.STUDENT_B.df:.0f}). Table 3 has two groups of {len(rule.CONTROL)} and {len(rule.SPREAD)} values whose variances "
                      f"differ {ratio:.1f}-fold (Student's: t = {t(rule.STUDENT_S)} with {rule.STUDENT_S.df:.0f}; Welch's: t = {t(rule.WELCH_S)} "
                      f"with {rule.WELCH_S.df:.2f}).", self.flat)
        self.assertEqual((len(rule.CONTROL), len(rule.TREATED), len(rule.BEFORE), len(rule.AFTER), len(rule.SPREAD)), (8, 14, 10, 10, 14))
        self.assertEqual(f"{rule.WELCH_B.df:.2f}", "18.00")
        self.assertEqual(t(rule.WELCH_B), t(rule.STUDENT_B))

    def test_the_words(self):
        from core.manuscript.claim_extractor import t_test_named_by

        self.assertIn('"Welch", "unequal variances" and "equal variances not assumed" name Welch\'s t-test; "paired", "dependent t-test" and '
                      '"dependent-samples t-test" name the paired t-test; "Student\'s t-test" and "equal variances" name Student\'s t-test. Words '
                      'that name two of the tests decide nothing. "Independent-samples" and "unpaired" name no test', self.flat)
        named = {"Welch": "welch", "unequal variances": "welch", "equal variances not assumed": "welch", "paired": "paired",
                 "dependent t-test": "paired", "dependent-samples t-test": "paired", "Student's t-test": "student", "equal variances": "student",
                 "Independent-samples": None, "unpaired": None, "Welch's t-test, unlike a paired t-test": None}
        for words, test in named.items():
            self.assertEqual(t_test_named_by(f"The groups were compared ({words})."), test, words)

    def test_the_degrees_of_freedom_as_printed_and_a_statistic_without_them(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        self.assertIn('"t(16)" allows a Welch\'s t-test with 16.42 degrees of freedom, and "t(16.0)" does not.', self.flat)
        self.assertEqual(f"{rule.WELCH.df:.2f}", "16.42")
        statistic = f"{rule.WELCH.statistic:.2f}"
        self.assertEqual(self._one(f"The score differed by group, t(16) = {statistic}, p < .001.", rule.UNEQUAL).recomputed_test, "welch_t")
        exact = self._one(f"The score differed by group, t(16.0) = {statistic}, p < .001.", rule.UNEQUAL)
        self.assertEqual((exact.verdict.name, exact.recomputed_test), ("INSUFFICIENT_DATA", None))
        self.assertIn("the claim says which degrees of freedom each t-test has on the table", self.flat)
        self.assertEqual(exact.test_failure_reason, "the printed degrees of freedom (16.0) fit no t-test on the linked data: Student's t-test has "
                                                    "20.00; Welch's t-test has 16.42; the paired t-test is not defined on them")
        self.assertIn("A statistic that is printed without degrees of freedom is compared with every t-test that is defined on the table.", self.flat)
        without = self._one(f"The score differed by time, t = {rule.PAIR.statistic:.2f}, p < .001.", rule.PAIRED)
        self.assertEqual((without.recomputed_test, without.test_determined_by), ("paired_t", "reproduction"))
        self.assertIn("the data allow Student's t-test, Welch's t-test and the paired t-test", without.notes[0])

    def test_a_paired_test_or_none_and_the_variances(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        self.assertIn("A paired t-test is recomputed as a paired t-test or not at all. Its pairs are the rows of the two levels in the order of the "
                      "table.", self.flat)
        unlike = self._one(f"A paired t-test showed that the score differed by group, {rule.printed(rule.STUDENT)}.", rule.UNEQUAL)
        self.assertEqual((unlike.verdict.name, unlike.recomputed_statistic), ("INSUFFICIENT_DATA", None))
        self.assertIn("Unequal variances are not counted against Welch's t-test, which does not assume equal variances.", self.flat)
        welchs = self._one(f"Welch's t-test showed that the score differed by group, {rule.printed(rule.WELCH_S, 2)}.", rule.VERY_UNEQUAL)
        self.assertEqual((welchs.verdict.name, welchs.assumptions_satisfied, welchs.assumption_violations), ("VERIFIED", True, []))

    def test_how_a_claim_says_it(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        self.assertIn('`recomputed.determined_by` is "words", "reproduction" or "not determined" for a t statistic, and null for every other '
                      "claim. A claim without a table names no test that its sentence does not name; version 1.2.0 put `independent_t` in "
                      "`recomputed.test` although nothing was recomputed.", self.flat)
        said = {self._one(sentence, rule.UNEQUAL).to_dict()["recomputed"]["determined_by"]
                for sentence in (f"Welch's t-test showed that the score differed by group, {rule.printed(rule.WELCH)}.",
                                 f"The score differed by group, {rule.printed(rule.WELCH)}.",
                                 "The score differed by group, t(20) = -9.99, p < .001.")}
        self.assertEqual(said, {"words", "reproduction", "not determined"})
        r = self._one("Dose and response were correlated, r(10) = 0.98, p < .001.").to_dict()["recomputed"]
        self.assertEqual((r["test"], r["determined_by"]), ("pearson", None))
        without_a_table = self._one(f"The score differed by group, {rule.printed(rule.STUDENT)}.").to_dict()
        self.assertEqual((without_a_table["verdict"], without_a_table["recomputed"]["test"], without_a_table["recomputed"]["determined_by"]),
                         ("INSUFFICIENT_DATA", None, "not determined"))
        # the page
        self.assertIn("The report of `/manuscript-verifier` shows, under the sentence of a claim, the note of a test that was told by "
                      "reproduction or was not determined.", self.flat)
        src = ROOT / "frontend" / "src"
        self.assertIn("{ path: '/manuscript-verifier', component: ManuscriptVerifierPage,", (src / "routes/routeConfig.js").read_text(encoding="utf-8"))
        report = (src / "components/manuscript/VerificationReport.jsx").read_text(encoding="utf-8")
        self.assertIn("data-testid={`how-the-test-was-told-${claim.claim_id}`}", report)
        self.assertIn("/^the (sentence does not say which t-test|test is not determined)/", report)

    def test_the_known_limits(self):
        import pandas as pd

        from core.manuscript.verdicts import Verdict
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        for needed in ("Only the sentence that holds the statistic is read. A test that is named once in the Methods section is not read "
                       "there, and its statistics are told by reproduction.",
                       "A table with one column for each occasion is not linked, and a paired t-test of such a table gets INSUFFICIENT_DATA, as "
                       "in version 1.2.0. In a table of the first form the pairs are taken in the order of the rows; no column of subjects is read.",
                       '"Not determined" is not a verdict of its own.', "`KNOWN_ISSUES.md` has the entry."):
            self.assertIn(needed, self.flat)
        text = ("Methods. All comparisons used Welch's t-test. Results. The score differed by group, "
                f"{rule.printed(rule.WELCH)}.")
        self.assertEqual(self._one(text, rule.UNEQUAL).test_determined_by, "reproduction")
        wide = pd.DataFrame({"before": rule.BEFORE, "after": rule.AFTER})
        sentence = f"A paired t-test showed that the score differed between before and after, {rule.printed(rule.PAIR)}."
        self.assertEqual(self._one(sentence, wide).verdict.name, "INSUFFICIENT_DATA")
        self.assertEqual(sorted(name for name in Verdict.__members__ if "DETERMINED" in name), [])
        self.assertIn("### Which t-test is recomputed for a sentence: verdicts differ from version 1.2.0", KNOWN.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "notes-friedman"}})
class TheFriedmanRouteSectionTest(TestCase):
    """The section on the Friedman route. Every row of its table is sent to the route here. The column of
    version 1.2.0 is what that version computed, the test of the matrix as one row per subject, computed
    here from the formula; the result for a text among the values was run with the code of that version."""

    URL = "/api/v1/nonparametric/friedman/"

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## The Friedman route reads `groups` as conditions, and asks Guardian before it computes")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())

    def _post(self, body):
        response = self.client.post(self.URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_every_row_of_the_table(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        said = lambda statistic, p: f"chi-square = {statistic:.2f}, p = {p:.4f}"                    # noqa: E731
        conditions, subjects = route.CONDITIONS, route.SUBJECTS
        as_conditions = said(*route.friedman_of_rows(subjects))
        the_other_way = said(*route.friedman_of_rows(conditions))
        two = said(*route.friedman_of_rows([row[:2] for row in subjects]))
        five = said(*route.friedman_of_rows(subjects[:1] + subjects[2:]))
        with_a_text, with_a_gap = [list(row) for row in subjects], [list(row) for row in subjects]
        with_a_text[1][1], with_a_gap[1][1] = "5.7", None
        self.assertEqual((len(conditions), len(subjects)), (3, 6))
        self.assertIn("Three conditions measured on six subjects, and what the route answers:", self.flat)
        # what the row says of the request; the request; the cell of version 1.2.0; the cell of version 1.3.0; status, and a part of the answer
        rows = [
            ("the conditions, sent as `groups`", {"groups": conditions}, f"{the_other_way}: the test of six conditions on three subjects", as_conditions, 200, None),
            ("the subjects, sent as `measurements`", {"measurements": subjects}, as_conditions, as_conditions, 200, None),
            ("`measurements` and `groups` together", {"measurements": subjects, "groups": conditions}, "the test of `measurements`", "400", 400, "not both"),
            ("the subjects, sent as `data`", {"data": subjects}, as_conditions, "400", 400, '"data" does not say'),
            ("two of the conditions", {"measurements": [row[:2] for row in subjects]}, two,
             '422: "For two conditions request the Wilcoxon signed-rank test."', 422, "For two conditions request the Wilcoxon signed-rank test."),
            ('a text among the values ("5.7")', {"measurements": with_a_text}, "chi-square = 4.00, p = 0.1353: the text was ranked as a value",
             '400: "the data hold text, not numbers; send every value as a number"', 400, "the data hold text, not numbers; send every value as a number"),
            ("a missing value (null) for one subject", {"measurements": with_a_gap}, "500",
             f"{five}: the test of the five other subjects, and the decision says that one was left out", 200, None),
            ("rows of unlike length", {"measurements": [subjects[0], subjects[1][:2]] + subjects[2:]}, "500", "400", 400, "The rows of this request have 2 and 3 values."),
        ]
        printed = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in self.section.splitlines()
                   if line.startswith("| ") and not line.startswith("| The request")]
        self.assertEqual(printed, [[request, before, now] for request, _body, before, now, _status, _part in rows])
        for request, body, _before, now, status, part in rows:
            answered, answer = self._post(body)
            self.assertEqual(answered, status, (request, answer))
            if status == 200:
                given = said(float(answer["results"]["test_statistic"]), float(answer["results"]["p_value"]))
                self.assertTrue(now.startswith(given), (request, given, now))
            else:
                self.assertIn(part, answer["error"], request)
        _status, left_out = self._post({"measurements": with_a_gap})
        self.assertEqual((left_out["read"]["subjects"], left_out["guardian"]["notes"]), (5, ["1 unit(s) with a missing value were removed"]))

    def test_the_two_requests_without_a_difference_to_rank(self):
        self.assertIn('Every subject with the same value under every condition: chi-square = 0, p = 1 in version 1.2.0; now 422, "every unit has '
                      'the same value under all conditions; there is nothing to rank." Every value the same: chi-square = 0, p = 1; now 400, '
                      '"every group is constant; there is no within-group variation to test".', self.flat)
        status, answer = self._post({"measurements": [[float(subject)] * 3 for subject in range(1, 6)]})
        self.assertEqual((status, answer["error"]), (422, "Friedman test does not run: every unit has the same value under all conditions; "
                                                          "there is nothing to rank."))
        status, answer = self._post({"measurements": [[5.0, 5.0, 5.0]] * 6})
        self.assertEqual((status, answer["error"]), (400, "every group is constant; there is no within-group variation to test"))

    def test_the_fields_and_what_the_answer_holds(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        for needed in ("- `measurements` holds one row per subject, as before.",
                       "- `groups` holds one list per condition, and the i-th value of each list belongs to the i-th subject.",
                       "A request that sends both is answered 400. So is a request that sends `data`",
                       "`read` holds the field, the number of conditions and the number of subjects.",
                       "the answer holds the decision under `guardian`",
                       "the decision says that this was read from the requested test",
                       "`unit_ids` (one list for each condition), `matched`, `declared_independent`, `outcome_type` and `alpha` are read as the "
                       "check reads them.",
                       "A request that Guardian's decision stops is answered with status 422: `error` holds the sentence of the decision, "
                       "`results` is null and `guardian` holds the decision. A request that Guardian cannot read is answered 400 with "
                       "Guardian's sentence."):
            self.assertIn(needed, self.flat)
        status, answer = self._post({"groups": route.CONDITIONS})
        self.assertEqual((status, answer["read"]), (200, {"field": "groups", "conditions": 3, "subjects": 6}))
        self.assertEqual(answer["guardian"]["design"][0]["basis"], "declared, read from the requested test, not verified")
        check = self.client.post("/api/guardian/check/", data=json.dumps({"data": route.CONDITIONS, "test_type": "friedman", "design": "repeated"}),
                                 content_type="application/json").json()
        self.assertEqual(answer["guardian"], check)
        # lined up by subject where identifiers are sent
        names = ["a", "b", "c", "d", "e", "f"]
        turned = {"groups": [route.CONDITIONS[0], route.CONDITIONS[1], route.CONDITIONS[2][::-1]], "unit_ids": [names, names, names[::-1]]}
        self.assertEqual(self._post(turned)[1]["results"]["test_statistic"], answer["results"]["test_statistic"])
        self.assertIn("where identifiers are sent the values are lined up by subject", self.flat)

    def test_the_two_pages_send_measurements_and_the_known_issues_have_the_entry(self):
        self.assertIn("The analysis hub and `/modules/nonparametric-real` send `measurements`, and their results are the same. "
                      "`KNOWN_ISSUES.md` has the entry.", self.flat)
        src = ROOT / "frontend" / "src"
        hub = (src / "components/statistical-analysis/statistical-tests/NonParametricTests.jsx").read_text(encoding="utf-8")
        self.assertIn("runBackendTest(endpoints.nonparametric.friedman, {\n        measurements: subjectMajor,", hub)
        service = (src / "services/NonParametricTestsService.js").read_text(encoding="utf-8")
        call = service[service.index("async friedmanTest("):service.index("api.post('/nonparametric/friedman/'")]
        self.assertIn("measurements: data,", call)
        self.assertNotIn("groups", call)
        self.assertIn("service.friedmanTest(\n            rowsOfSubjects,", (src / "modules/NonParametricTestsRealProfessional.jsx").read_text(encoding="utf-8"))
        self.assertIn("### `groups` holds the conditions, and some requests get no result any more: results differ from version 1.2.0",
                      KNOWN.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "notes-mann-whitney"}})
class TheMannWhitneyRouteSectionTest(TestCase):
    """The section on the Mann-Whitney route. Every row of its table is sent to the route here. The column of
    version 1.2.0 is computed here where that version gave a result: the test of the two groups, with the
    number 1 in the place of true. That the four other requests ended with status 500 was run with its code."""

    URL = "/api/v1/nonparametric/mann-whitney/"

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## The Mann-Whitney route asks Guardian before it computes")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())

    def _post(self, body):
        response = self.client.post(self.URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_every_row_of_the_table(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        said = lambda result: f"U = {result.statistic:.0f}, p = {result.pvalue:.4f}"                    # noqa: E731
        a, b = route.A, route.B
        exact = said(route.EXACT)
        as_one = said(stats.mannwhitneyu([a[0], 1.0] + a[2:], b, alternative="two-sided", method="exact"))
        five = said(stats.mannwhitneyu(a[:1] + a[2:], b, alternative="two-sided", method="exact"))
        self.assertIn("Two groups of six values, and what the route answers:", self.flat)
        self.assertEqual((len(a), len(b)), (6, 6))
        rows = [
            ("the two groups", {"group1": a, "group2": b}, exact, f"{exact}, and the decision", 200, None),
            ("`true` in the place of a value", {"group1": [a[0], True] + a[2:], "group2": b}, f"{as_one}: `true` was tested as the number 1",
             '400: "the data hold True and False, not numbers; for a binary outcome send the table of counts"', 400,
             "the data hold True and False, not numbers; for a binary outcome send the table of counts"),
            ('a value written as the text "9.9"', {"group1": [a[0], "9.9"] + a[2:], "group2": b}, "500",
             '400: "the data hold text, not numbers; send every value as a number"', 400, "the data hold text, not numbers; send every value as a number"),
            ("a missing value (null) in the first group", {"group1": [a[0], None] + a[2:], "group2": b}, "500",
             f"{five}: the test of the five other values against the six, and the decision says that one was left out", 200, None),
            ("every value the same", {"group1": [5.0] * 6, "group2": [5.0] * 6}, "500",
             '400: "every group is constant; there is no within-group variation to test"', 400, "every group is constant; there is no within-group variation to test"),
            ('the two groups, with `"matched": true`', {"group1": a, "group2": b, "matched": True}, f"{exact}: the declaration was not read",
             '422: "Request the Wilcoxon signed-rank test, or remove the matched declaration."', 422,
             "Request the Wilcoxon signed-rank test, or remove the matched declaration."),
            ("the two groups, with identifiers that name the same six subjects in both", {"group1": a, "group2": b, "unit_ids": [route.NAMES, route.NAMES]},
             exact, "422", 422, "Mann-Whitney U test does not run"),
        ]
        printed = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in self.section.splitlines()
                   if line.startswith("| ") and not line.startswith("| The request")]
        self.assertEqual(printed, [[request, before, now] for request, _body, before, now, _status, _part in rows])
        for request, body, _before, now, status, part in rows:
            answered, answer = self._post(body)
            self.assertEqual(answered, status, (request, answer))
            if status == 200:
                self.assertIn("guardian", answer, request)
                given = f"U = {float(answer['results']['test_statistic']):.0f}, p = {float(answer['results']['p_value']):.4f}"
                self.assertTrue(now.startswith(given), (request, given, now))
            else:
                self.assertIn(part, answer["error"], request)
        _status, left_out = self._post({"group1": [a[0], None] + a[2:], "group2": b})
        self.assertEqual((left_out["results"]["sample_sizes"], left_out["guardian"]["notes"][0]), ([5, 6], "1 missing value(s) were removed from group 1"))

    def test_what_the_answer_holds_and_what_is_read(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        for needed in ("The answer holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`.",
                       "`unit_ids` (one list for each group), `matched`, `declared_independent`, `outcome_type` and `alpha` are read as the "
                       "check reads them.",
                       "A request that the decision stops is answered with status 422, as on the Friedman route.",
                       "A request that declares nothing of its subjects is answered as before, and the decision says that the independence of "
                       "the observations was not assessed. `KNOWN_ISSUES.md` has the entry."):
            self.assertIn(needed, self.flat)
        status, answer = self._post({"group1": route.A, "group2": route.B})
        self.assertEqual((status, answer["procedure"], answer["test_name"]), (200, "mann_whitney_u", "Mann-Whitney U test"))
        check = self.client.post("/api/guardian/check/", data=json.dumps({"data": [route.A, route.B], "test_type": "mann_whitney_u"}),
                                 content_type="application/json").json()
        self.assertEqual(answer["guardian"], check)
        self.assertIn("Independence was not assessed", check["notes"][0])
        self.assertEqual(sorted(set(answer) - {"procedure", "test_name", "guardian"}), ["high_precision_result", "metadata", "method", "precision", "results", "success"])
        self.assertIn("### The Mann-Whitney route asks Guardian first: some requests are refused, and a missing value is left out", KNOWN.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "notes-kruskal-wallis"}})
class TheKruskalWallisRouteSectionTest(TestCase):
    """The section on the Kruskal-Wallis route. Every row of its table is sent to the route here. The column of
    version 1.2.0 is computed here where that version gave the test of numbers: the three groups, with the
    number 1 in the place of true. Its answers of status 500, and H = 0 with p = 1 for groups without
    variation, were run with its code."""

    URL = "/api/v1/nonparametric/kruskal-wallis/"

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## The Kruskal-Wallis route asks Guardian before it computes")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())

    def _post(self, body):
        response = self.client.post(self.URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_every_row_of_the_table(self):
        from tests import test_the_kruskal_wallis_route_asks_guardian_first as route

        said = lambda result: f"H = {result.statistic:.2f}, p = {result.pvalue:.4f}"                    # noqa: E731
        a, b, c = route.A, route.B, route.C
        three, without_one = said(route.THREE), said(route.WITHOUT_ONE)
        as_one = said(stats.kruskal([a[0], 1.0] + a[2:], b, c))
        self.assertIn("Three groups of six values, and what the route answers:", self.flat)
        self.assertEqual((len(a), len(b), len(c)), (6, 6, 6))
        rows = [
            ("the three groups", {"groups": [a, b, c]}, three, f"{three}, and the decision", 200, None),
            ("`true` in the place of a value", {"groups": [[a[0], True] + a[2:], b, c]}, f"{as_one}: `true` was tested as the number 1",
             '400: "the data hold True and False, not numbers; for a binary outcome send the table of counts"', 400,
             "the data hold True and False, not numbers; for a binary outcome send the table of counts"),
            ('a value written as the text "9.9"', {"groups": [[a[0], "9.9"] + a[2:], b, c]}, "500",
             '400: "the data hold text, not numbers; send every value as a number"', 400, "the data hold text, not numbers; send every value as a number"),
            ("a missing value (null) in the first group", {"groups": [route.WITH_A_GAP, b, c]}, "500, whatever `nan_policy` said",
             f"{without_one}: the test without that value, and the decision says that one was left out", 200, None),
            ("every value the same", {"groups": [[5.0] * 6] * 3}, "H = 0.00, p = 1.0000",
             '400: "every group is constant; there is no within-group variation to test"', 400, "every group is constant; there is no within-group variation to test"),
            ("one group", {"groups": [a]}, "500", '422: "This test needs two or more groups of observations."', 422, "This test needs two or more groups of observations."),
            ("the three groups by name", {"groups": {"x": a, "y": b, "z": c}}, "500", f"{three}, and the decision", 200, None),
            ('the three groups, with `"matched": true`', {"groups": [a, b, c], "matched": True}, f"{three}: the declaration was not read",
             '422: "Request the Friedman test, or remove the matched declaration."', 422, "Request the Friedman test, or remove the matched declaration."),
            ("the three groups, with identifiers that name the same six subjects in each", {"groups": [a, b, c], "unit_ids": [route.NAMES] * 3},
             three, "422", 422, "Kruskal-Wallis test does not run"),
        ]
        printed = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in self.section.splitlines()
                   if line.startswith("| ") and not line.startswith("| The request")]
        self.assertEqual(printed, [[request, before, now] for request, _body, before, now, _status, _part in rows])
        for request, body, _before, now, status, part in rows:
            answered, answer = self._post(body)
            self.assertEqual(answered, status, (request, answer))
            if status == 200:
                self.assertIn("guardian", answer, request)
                given = f"H = {float(answer['results']['test_statistic']):.2f}, p = {float(answer['results']['p_value']):.4f}"
                self.assertTrue(now.startswith(given), (request, given, now))
            else:
                self.assertIn(part, answer["error"], request)

    def test_what_a_request_says_of_missing_values(self):
        from tests import test_the_kruskal_wallis_route_asks_guardian_first as route

        self.assertIn('A missing value among the groups is left out, and the decision says so. That is `"nan_policy": "omit"`, and what a request '
                      'gets that names no policy. With `"raise"`, a request whose groups hold a missing value is answered 400. `"propagate"` is '
                      "not offered for such a request: a result that is no number is not returned. Any other value of `nan_policy` is answered "
                      "400; version 1.2.0 took it without a word.", self.flat)
        groups = [route.WITH_A_GAP, route.B, route.C]
        self.assertEqual(self._post({"groups": groups})[1]["guardian"]["notes"][0], "1 missing value(s) were removed from group 1")
        self.assertEqual(self._post({"groups": groups, "nan_policy": "omit"})[0], 200)
        self.assertEqual(self._post({"groups": groups, "nan_policy": "raise"})[0], 400)
        status, answer = self._post({"groups": groups, "nan_policy": "propagate"})
        self.assertEqual(status, 400)
        self.assertIn("a result that is no number is not returned", answer["error"])
        self.assertEqual(self._post({"groups": [route.A, route.B, route.C], "nan_policy": "sometimes"})[0], 400)

    def test_what_the_answer_holds_and_two_groups(self):
        from tests import test_the_kruskal_wallis_route_asks_guardian_first as route

        for needed in ("The answer holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`.",
                       "`groups` holds one list for each group, or the groups by name.",
                       "a request that the decision stops is answered with status 422.",
                       "Two groups are tested as before. `KNOWN_ISSUES.md` has the entry."):
            self.assertIn(needed, self.flat)
        status, answer = self._post({"groups": [route.A, route.B]})
        self.assertEqual(status, 200)
        self.assertAlmostEqual(float(answer["results"]["p_value"]), float(route.TWO.pvalue), places=12)
        status, answer = self._post({"groups": [route.A, route.B, route.C]})
        self.assertEqual((answer["procedure"], answer["test_name"]), ("kruskal_wallis", "Kruskal-Wallis test"))
        check = self.client.post("/api/guardian/check/", data=json.dumps({"data": [route.A, route.B, route.C], "test_type": "kruskal_wallis"}),
                                 content_type="application/json").json()
        self.assertEqual(answer["guardian"], check)
        self.assertEqual(sorted(set(answer) - {"procedure", "test_name", "guardian"}), ["high_precision_result", "metadata", "method", "precision", "results", "success"])
        self.assertIn("## The Kruskal-Wallis test\n", KNOWN.read_text(encoding="utf-8"))


class TheFishersRouteSectionTest(TestCase):
    """The section on Fisher's route. Every row of its table is sent to the route here. The p-values of version 1.2.0
    are computed here by the rule of that version, which the section states, and by SciPy where that version gave the
    test of another request ("less"; the count 1 for true). Its answers of status 500 and 400, the words of its
    interpretations and the two times were run with its code."""

    URL = "/api/v1/categorical/fishers/"

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## Fisher's route asks Guardian before it computes, and its p-value is counted")
        self.section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(self.section.split())

    def _post(self, body):
        response = self.client.post(self.URL, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_every_row_of_the_table(self):
        from tests import test_fishers_route_asks_guardian_first as route

        four, small = lambda p: f"p = {float(p):.4f}", lambda p: f"p = {float(p):.1e}"                 # noqa: E731
        sparse, large, far, apart, zero, beside, big = ([[3, 1], [1, 3]], [[30, 20], [18, 32]], [[30, 2], [3, 40]], [[50, 0], [0, 50]],
                                                        [[0, 5], [5, 5]], [[5, 0], [5, 5]], [[2000, 4000], [3000, 3600]])
        now, before = route.counted_as_a_fraction, route.as_version_1_2_0_computed
        one_of_three = '"alternative" must be "two-sided", "greater" or "less".'
        not_counts = "a contingency table holds counts; these values are not whole numbers (percentages and means cannot be tested this way)"
        not_2_x_2 = "Fisher's exact test is implemented for 2 x 2 tables; this one is 3 x 2."
        empty_row = "row 1 of the table holds no observations, so the expected counts are not defined."
        rows = [
            (f"the table {sparse}", {"table": sparse}, four(before(sparse)), f"{four(now(sparse))}, and the decision", 200, four(now(sparse))),
            (f"{far}", {"table": far}, f'{small(before(far))}, and "p = 0.0000" in the interpretation',
             f'{small(now(far))}, and "p = 3.02e-15" in the interpretation', 200, "p = 3.02e-15"),
            (f"{apart}", {"table": apart}, small(before(apart)), small(now(apart)), 200, None),
            (f"{zero}: a zero in the first cell", {"table": zero}, "500", f"{four(now(zero))}, odds ratio 0", 200, four(now(zero))),
            (f'{sparse} with `"alternative": "larger"`, or with `"alternative": null`', {"table": sparse, "alternative": "larger"},
             f'{four(stats.fisher_exact(sparse, alternative="less").pvalue)}, the p-value of "less"',
             '400: "' + one_of_three.replace('"', '\\"') + '"', 400, one_of_three),
            ("`true` in the place of the first count of that table", {"table": [[True, 1], [1, 3]]},
             f"{four(stats.fisher_exact([[1, 1], [1, 3]]).pvalue)}: `true` was tested as the count 1",
             '400: "the table cannot be read as a rectangle of numbers"', 400, "the table cannot be read as a rectangle of numbers"),
            ("a count of 3.5", {"table": [[3.5, 1], [1, 3]]}, "500", f'400: "{not_counts}"', 400, not_counts),
            ("a table of three rows", {"table": sparse + [[2, 2]]}, "400", f'422: "{not_2_x_2}"', 422, not_2_x_2),
            ("a row of zeros", {"table": [[0, 0], [1, 3]]}, "500", f'422: "{empty_row}"', 422, empty_row),
            (f'{large} ({four(now(large))}) with `"alpha": 0.01`', {"table": large, "alpha": 0.01}, '"statistically significant"',
             '"not statistically significant"', 200, "is not statistically significant"),
            (f"{beside}: a zero beside the first cell", {"table": beside}, '"OR = infinite (perfect association)"',
             '"OR = infinite: a cell of the table is zero"', 200, "OR = infinite: a cell of the table is zero"),
            (f"{big}, {sum(map(sum, big)):,} observations", {"table": big}, f"{small(before(big))}, after 24 seconds",
             f"{small(now(big))}, in 0.02 seconds", 200, None),
        ]
        printed = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in self.section.splitlines()
                   if line.startswith("| ") and not line.startswith("| The request")]
        self.assertEqual(printed, [[request, was, is_now] for request, _body, was, is_now, _status, _part in rows])
        for request, body, _was, is_now, status, part in rows:
            answered, answer = self._post(body)
            self.assertEqual(answered, status, (request, answer))
            if status != 200:
                self.assertIn(part, answer["error"], request)
                self.assertNotIn("p_value", answer.get("results") or {}, request)
                continue
            self.assertIn("guardian", answer, request)
            results = answer["results"]
            self.assertEqual(Decimal(results["p_value"]), route.to_fifty_digits(now(body["table"])), request)
            if part is not None and part.startswith("p = 0."):
                self.assertEqual(four(results["p_value"]), part, request)
            elif part is not None:
                self.assertIn(part, results["interpretation"], request)
            if is_now.startswith("p = ") and "e-" in is_now.split(",")[0]:
                self.assertEqual(small(results["p_value"]), is_now.split(",")[0], request)
        # the second request of the fifth row, the odds ratio of the fourth, and the p-value that the tenth names
        self.assertEqual(self._post({"table": sparse, "alternative": None})[0], 400)
        self.assertEqual(Decimal(self._post({"table": zero})[1]["results"]["odds_ratio"]), 0)
        self.assertEqual(four(self._post({"table": large})[1]["results"]["p_value"]), four(now(large)))
        self.assertIn("is statistically significant", self._post({"table": large})[1]["results"]["interpretation"])
        self.assertIn("The two times are those of the machine on which the release was tested.", self.flat)

    def test_what_the_section_says_of_the_count(self):
        from core import hp_categorical_comprehensive as calculator

        for needed in ("The answer holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`. "
                       "`declared_independent` and `alpha` are read as the check reads them, and the interpretation uses the level of the "
                       "request. The test is computed on the table as Guardian read it, and a request that the decision stops is answered "
                       "with status 422.",
                       "The p-value is counted now. Every table that has the margins of the observed one is weighted by the number of ways in "
                       "which it arises, a whole number; the weights are compared and added without rounding, and only the final division is "
                       "rounded, to 50 digits. Version 1.2.0 compared probabilities with 1e-10 added to the probability of the observed table, "
                       "so that a p-value below one in a million could come out too large, and one below 1e-12 nearly always did. "
                       "`results.method` says how the p-value was computed. The count is made up to a limit, and a table beyond it is answered "
                       "422 with a sentence that says how large the count would be; `KNOWN_ISSUES.md` has the limit and the entry."):
            self.assertIn(needed, self.flat)
        status, answer = self._post({"table": [[3, 1], [1, 3]]})
        self.assertEqual((status, answer["procedure"], answer["test_name"], answer["results"].get("method")),
                         (200, "fisher_exact", "Fisher's exact test", calculator.FISHER_METHOD))
        self.assertEqual(len(Decimal(answer["results"]["p_value"]).as_tuple().digits), 50)
        check = self.client.post("/api/guardian/check/", data=json.dumps({"data": {"observed": [[3, 1], [1, 3]]}, "test_type": "fisher_exact"}),
                                 content_type="application/json").json()
        self.assertEqual(answer["guardian"], check)
        self.assertEqual(sorted(set(answer) - {"procedure", "test_name", "guardian"}), ["high_precision_result", "metadata", "method", "precision", "results", "success"])
        independent = self._post({"table": [[3, 1], [1, 3]], "declared_independent": True})[1]
        self.assertEqual((independent["guardian"]["status"], answer["guardian"]["status"]), ("clear", "unverified"))
        known = " ".join(KNOWN.read_text(encoding="utf-8").split())
        self.assertIn("## Fisher's exact test", known)
        self.assertIn(f"is at most {calculator.FISHER_COUNTED_UP_TO:,}.", known)
        self.assertIn("of the 1,685 below 1e-12, 1,684.", known)           # "nearly always"; tests/test_known_issues_file.py counts them

    def test_a_level_that_is_no_level(self):
        self.assertIn("A level that is no number between 0 and 1 (a null, a word, a list, 5) is answered 400 by this route and by the routes "
                      "of the Friedman, the Mann-Whitney and the Kruskal-Wallis test, in the sentence of the check. Version 1.2.0 ended such a "
                      "request with status 500 when the level was no number, and took a level of 5 without a word.", self.flat)
        sent = gate.TheLevelOfARequestTest()._sent()
        # the Wilcoxon route and the sign route read the level since they ask Guardian; their own part of the notes says so
        self.assertEqual(sorted(sent), ["Fisher's exact test", "the Friedman test", "the Kruskal-Wallis test", "the Mann-Whitney test",
                                        "the Wilcoxon test", "the check", "the sign test"])
        self.assertIn("The level is read as well: a level that is no number between 0 and 1 (a null, a word, a list, 5) is answered 400, in "
                      "the sentence of the check. Version 1.2.0 did not read the level on these two routes.",
                      " ".join(NOTES.read_text(encoding="utf-8").split()))
        check = {}
        for way, (url, body) in sent.items():
            for alpha in (None, "abc", [0.05], 5):
                response = self.client.post(url, data=json.dumps(dict(body, alpha=alpha)), content_type="application/json")
                self.assertEqual(response.status_code, 400, (way, alpha))
                check.setdefault(json.dumps(alpha), set()).add(response.json()["error"])
        self.assertEqual(set(map(len, check.values())), {1})               # one sentence for each such level, the check's among them
        self.assertEqual({sentence for sentences in check.values() for sentence in sentences}, {gate.NOT_A_LEVEL})


class TheUnitOfAnalysisSectionTest(TestCase):
    """The section on the unit of analysis. Every cell of its table is asked of Guardian's check here."""

    CHECK, ENGINE_ROUTE = "/api/guardian/check/", "/api/v1/autonomous/cascade/"
    A = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7]
    B = [5.9, 5.6, 6.9, 6.1, 5.8, 6.6]
    SIX = ["m1", "m2", "m3", "m4", "m5", "m6"]
    OTHER = ["m7", "m8", "m9", "m10", "m11", "m12"]

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("\n## The unit of analysis\n") + 1
        section = text[start:text.index("\n## ", start + 1)]
        self.flat = " ".join(section.split())
        self.rows = {line.split("|")[1].strip(): (line.split("|")[2].strip(), line.split("|")[3].strip()) for line in section.splitlines()
                     if line.startswith("| ") and not line.startswith("| The request says") and not line.startswith("|---")}

    def _post(self, url, body, status=200):
        response = Client().post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def _check(self, test, **declared):
        return self._post(self.CHECK, dict({"test_type": test, "data": [self.A, self.B]}, **declared))

    def _cell(self, test, declared):
        """What the table says of one request, from the answer of the check."""
        answer = self._check(test, **declared)
        note = " ".join(answer["notes"])
        if answer["status"] != "blocked":
            self.assertEqual(answer["selected"], test)
            if "Independence was not assessed" in note:
                return "runs; independence was not assessed, and the answer says so"
            return "runs"
        self.assertIsNone(answer["selected"])
        named = {"paired_t": "the paired t-test", "welch_t": "Welch's t-test"}
        alternatives = [procedures_of_the_registry.resolve(name) for name in answer["alternative_tests"]]
        if alternatives:
            self.assertEqual(len(alternatives), 1)
            return f"does not run; the answer names {named[alternatives[0]]}"
        for said, cell in (("Matching was not assessed", "does not run: matching was not assessed"),
                           ("Observations are not independent", "does not run: the observations are not independent"),
                           ("the identifiers do not form complete blocks", "does not run: the identifiers do not form complete blocks")):
            if said in note:
                return cell
        self.fail(f"a stopped request with a reason the table has no words for: {note[:200]}")

    def test_every_cell_of_the_table(self):
        requests = {
            "nothing": {},
            "`declared_independent`": {"declared_independent": True},
            "`matched`": {"matched": True},
            "identifiers of twelve units": {"unit_ids": [self.SIX, self.OTHER]},
            "the same six identifiers in both columns": {"unit_ids": [self.SIX, self.SIX]},
            "one unit in both columns": {"unit_ids": [self.SIX, ["m1"] + self.OTHER[1:]]},
            "one unit twice within a column": {"unit_ids": [["m1", "m1"] + self.SIX[2:], self.OTHER]},
        }
        self.assertEqual(list(self.rows), list(requests))
        for said, declared in requests.items():
            with self.subTest(request=said):
                self.assertEqual(self.rows[said], (self._cell("welch_t", declared), self._cell("paired_t", declared)))

    def test_the_fields_and_the_routes(self):
        from core.guardian.views import YES_NO_FIELDS

        self.assertIn("`POST /api/guardian/check/`, its two exports and `POST /api/v1/autonomous/cascade/` read four fields:", self.flat)
        for field in ("unit_ids", "matched", "declared_independent", "outcome_type"):
            self.assertIn(f"- `{field}`:", self.flat)
        self.assertTrue({"matched", "declared_independent"} <= set(YES_NO_FIELDS))
        # the engine's route reads them too: a matched design stops Welch's t-test there, and the answer holds no result
        stopped = self._post(self.ENGINE_ROUTE, {"test": "welch_t", "data": [self.A, self.B], "matched": True})
        self.assertIsNone(stopped["result"])
        self.assertIn('the engine\'s route with `"result": null`', self.flat)
        self.assertEqual(self._check("welch_t", matched=True)["status"], "blocked")
        self.assertIn('The check answers with `"status": "blocked"`', self.flat)

    def test_a_declaration_is_taken_at_its_word_and_the_answer_says_so(self):
        declared = self._check("welch_t", declared_independent=True)["design"][0]
        self.assertEqual((declared["basis"], declared["message"]), ("declared", "Independence was declared by the user; it was not verified."))
        counted = self._check("welch_t", unit_ids=[self.SIX, self.OTHER])["design"][0]
        self.assertEqual((counted["basis"], counted["message"]), ("identifiers", "12 observations from 12 distinct units."))
        for sentence in (declared["message"], counted["message"]):
            self.assertIn(f'"{sentence}"', self.flat)

    def test_identifiers_decide_the_pairs(self):
        self.assertIn("With identifiers, the pairs of a paired test are the observations of the same unit, whatever the order of the rows.",
                      self.flat)
        body = {"test": "paired_t", "outcome_type": "continuous"}
        in_order = self._post(self.ENGINE_ROUTE, dict(body, data=[self.A, self.B], unit_ids=[self.SIX, self.SIX]))["result"]
        turned = self._post(self.ENGINE_ROUTE, dict(body, data=[self.A, self.B[::-1]], unit_ids=[self.SIX, self.SIX[::-1]]))["result"]
        by_rows = self._post(self.ENGINE_ROUTE, dict(body, data=[self.A, self.B[::-1]], unit_ids=[self.SIX, self.SIX]))["result"]
        expected = stats.ttest_rel(self.A, self.B)
        self.assertAlmostEqual(in_order["statistic"], float(expected.statistic), places=9)
        self.assertAlmostEqual(turned["statistic"], float(expected.statistic), places=9)
        self.assertAlmostEqual(by_rows["statistic"], float(stats.ttest_rel(self.A, self.B[::-1]).statistic), places=9)
        self.assertNotAlmostEqual(by_rows["statistic"], turned["statistic"], places=2)

    def test_a_contradiction_and_the_type_of_the_outcome(self):
        contradicted = self._check("welch_t", declared_independent=True, unit_ids=[self.SIX, self.SIX])
        self.assertEqual(contradicted["status"], "blocked")
        self.assertIn("The rows were declared independent, but 6 of the 6 units in the identifiers appear more than once.", contradicted["notes"][0])
        both = self._post(self.CHECK, {"test_type": "welch_t", "data": [self.A, self.B], "matched": True, "declared_independent": True}, status=400)
        self.assertEqual(both["error"], "declare the design as matched or the rows as independent, not both")
        self.assertIn("`matched` together with `declared_independent` is answered 400.", self.flat)
        for outcome in ("ordinal", "count", "binary"):
            stopped = self._check("welch_t", declared_independent=True, outcome_type=outcome)
            self.assertEqual((stopped["status"], stopped["selected"]), ("blocked", None), outcome)
        ordinal = self._check("welch_t", declared_independent=True, outcome_type="ordinal")
        self.assertEqual([procedures_of_the_registry.resolve(name) for name in ordinal["alternative_tests"]], ["mann_whitney_u"])
        self.assertIn("for an ordinal outcome the answer names the Mann-Whitney U test", self.flat)
        undeclared = self._check("welch_t", declared_independent=True)
        self.assertEqual(undeclared["selected"], "welch_t")
        self.assertIn("Not assessed: The outcome type was not declared; it is treated as continuous.", undeclared["notes"])
        self.assertEqual(self._check("welch_t", declared_independent=True, outcome_type="continuous")["status"], "clear")

    def test_the_two_things_it_sends_to_the_known_issues(self):
        known = " ".join(KNOWN.read_text(encoding="utf-8").split())
        self.assertIn("Identifiers are compared as written, and the routes of the single tests do not read these fields: both are in "
                      "`KNOWN_ISSUES.md`.", self.flat)
        self.assertIn("### Identifiers are compared as written", known)
        self.assertIn("### Routes that compute a procedure of the registry and do not ask Guardian themselves", known)


class NoAdviceAfterANormalityCheckSectionTest(SimpleTestCase):
    """The section that says three answers no longer advise a test after a normality check. What the
    answers hold is tested in tests/test_no_answer_advises_a_test_after_a_normality_check.py; here,
    that the section names the routes of that test and the sentences the code no longer holds."""

    def setUp(self):
        text = NOTES.read_text(encoding="utf-8")
        start = text.index("## No answer advises a test after a normality check")
        self.flat = " ".join(text[start:text.index("\n## ", start + 1)].split())

    def test_the_three_routes_and_the_sentences(self):
        self.assertEqual(sorted(re.findall(r"`POST /(api/[^`]+)`", self.flat)),
                         ["api/guardian/validate/normality/", "api/v1/stats/anova/", "api/v1/stats/ttest/"])
        views = (ROOT / "backend/api/v1/views.py").read_text(encoding="utf-8")
        for sentence in ("Data may not be normally distributed. Consider the Mann-Whitney U test.",
                         "Normality assumption violated. Consider the Kruskal-Wallis test."):
            self.assertIn(f'"{sentence}"', self.flat)
            self.assertNotIn(sentence, views)
        self.assertNotIn('"recommendation": outcome.recommendation', (ROOT / "backend/core/guardian/views.py").read_text(encoding="utf-8"))
        self.assertIn("The two sentences are gone from `recommendations`, and the answer of the normality check has no recommendation.", self.flat)


class TheRoutesThatAreGoneTest(SimpleTestCase):
    """The section "Routes that are gone": each address it names has no route, and each it says stays has one."""

    def setUp(self):
        from django.urls import Resolver404, resolve

        self.resolve, self.missing = resolve, Resolver404
        text = NOTES.read_text(encoding="utf-8")
        self.section = text[text.index("## Routes that are gone"):]
        self.flat = " ".join(self.section.split())

    def test_the_six_sets_of_routes_of_quality_control(self):
        gone = ("control-charts", "process-capability", "acceptance-sampling", "msa", "economic-design", "spc-implementation")
        for name in gone:
            self.assertIn(f"`/api/v1/sqc-analysis/{name}/`", self.section)
            for address in (f"/api/v1/sqc-analysis/{name}/", f"/api/v1/sqc-analysis/{name}/1/"):
                with self.assertRaises(self.missing):
                    self.resolve(address)
        for action in ("economic-design/calculate_roi/", "economic-design/compare_alternatives/",
                       "economic-design/cost_of_quality/", "spc-implementation/industry_recommendations/"):
            self.assertIn(f"`{action}`", self.section)
            with self.assertRaises(self.missing):
                self.resolve("/api/v1/sqc-analysis/" + action)
        self.assertIn("A caller of one of those four has no replacement.", self.flat)
        for stays in ("quick-control-chart/", "quick-capability/", "quick-sampling/", "quick-msa/", "simulation/", "demo/"):
            self.assertIn(f"`{stays}`", self.section)
            self.resolve("/api/v1/sqc-analysis/" + stays)

    def test_the_three_view_sets_without_an_address(self):
        from confidence_intervals.api import calculation_views, views

        for name in ("CoverageSimulationViewSet", "DistributionCalculationViewSet", "ConfidenceIntervalCalculationViewSet"):
            self.assertIn(f"`{name}`", self.section)
            self.assertFalse(hasattr(views, name), name)
        self.assertIn("the routes under `/api/v1/confidence-intervals/calculate/` are those of `calculation_views.py`, as before.", self.flat)
        match = self.resolve("/api/v1/confidence-intervals/calculate/mean/")
        self.assertIs(match.func.cls, calculation_views.ConfidenceIntervalCalculationViewSet)

    def test_the_api_documentation_lists_the_routes_that_are_left(self):
        import re

        from sqc_analysis.api import urls

        document = (ROOT / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        table = document[document.index("#### SQC Analysis (`/api/v1/sqc-analysis/`)"):]
        table = table[:table.index("#### ", 5)]
        self.assertEqual(re.findall(r"^\| `([a-z-]+/)` \|", table, re.M), [str(pattern.pattern) for pattern in urls.urlpatterns])
        self.assertIn("were removed in version 1.3.0", " ".join(table.split()))


class TheAnswersThatGainedTheStatementTest(SimpleTestCase):
    """The section 'Answers that say "not assessed by Guardian"' against the list of every route."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from tests.test_every_route_is_sorted import MARKED, NOT_YET

        cls.marked, cls.not_yet = MARKED, NOT_YET
        text = (Path(settings.BASE_DIR).parent / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8")
        cls.section = text[text.index('## Answers that say "not assessed by Guardian"'):]
        cls.changes = cls.section[cls.section.index("**What changes for a caller of the API.**"):cls.section.index("Two views compute both kinds")]

    def test_every_route_it_names_as_changed_is_marked(self):
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.changes))
        self.assertEqual(len(named), 34)
        self.assertIn("api/guardian/transformation/suggest/", named)
        self.assertEqual(sorted(named - set(self.marked)), [])
        self.assertIn("the seventeen `POST` routes under `/api/v1/power/`", self.changes)
        self.assertEqual(sum(1 for path in self.marked if path.startswith("api/v1/power/")), 17)

    def test_it_leaves_out_no_family_that_gained_the_statement(self):
        before = ("api/bayesian/", "api/pcurve/", "api/mixed/", "api/causal/", "api/v1/core/", "api/v1/survival/", "api/v1/meta-analysis/",
                  "api/v1/missing-data/", "api/v1/stats/normality/", "api/v1/stats/comparison/", "api/v1/confidence-intervals/calculate/")
        # A route that version 1.2.0 did not have gained nothing: it says so from its first answer, and no caller of
        # version 1.2.0 is told of a change. The route of the count models is the one such route.
        new_in_this_version = ("api/v1/genomics/count-models/",)
        self.assertEqual([self.marked[path] for path in new_in_this_version], ["count_model"])
        gained = sorted(path for path in self.marked if not path.startswith(before) and path not in new_in_this_version)
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.section))
        self.assertEqual(named & set(new_in_this_version), set())
        by_words = ("api/v1/power/", "api/v1/pca-analysis/projects/", "api/v1/pca-analysis/results/", "api/v1/confidence-intervals/results/")
        left_out = [path for path in gained if path not in named and not path.startswith(by_words)]
        self.assertEqual(left_out, [])
        for words in ("the seventeen `POST` routes under `/api/v1/power/`", "the routes of its results and its two actions `run_pca` and `latest_result`",
                      "the routes under `/api/v1/confidence-intervals/results/`"):
            self.assertIn(words, self.section)

    def test_the_two_views_of_both_kinds_and_the_line_of_the_normality_tab(self):
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.section[self.section.index("Two views compute both kinds"):
                                                                    self.section.index("### One name of the check changed its meaning")]))
        self.assertEqual(named - {"api/v1/multivariate/manova/"}, {"api/v1/stats/anova/", "api/v1/regression/", "api/v1/stats/regression/"})
        self.assertLessEqual(named - {"api/v1/multivariate/manova/"}, self.not_yet)
        self.assertEqual(self.marked["api/v1/multivariate/manova/"], "manova")
        tab = (Path(settings.BASE_DIR).parent / "frontend/src/components/Guardian/NotAssessedByGuardian.jsx").read_text(encoding="utf-8")
        self.assertIn("The tests in this table are {NOT_ASSESSED_BY_GUARDIAN}.", tab)
        self.assertIn('says "The tests in this table are not assessed by Guardian."', self.section)

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
    def test_the_name_of_the_goodness_of_fit_test(self):
        from core.guardian import scope
        from core.guardian.guardian_core import GuardianCore

        flat = " ".join(self.section[self.section.index("### One name of the check changed its meaning"):].split())
        name, route, counts = "chi_square_goodness_of_fit", "/api/v1/categorical/chi-square/goodness/", {"observed": [[18, 22], [20, 40]]}

        def post(url, body):
            return Client().post(url, json.dumps(body), content_type="application/json")

        names = GuardianCore().names_not_assessed()
        self.assertIn(f"`POST /api/guardian/check/` knows {len(names)} names of analyses outside its registry and answers each with the "
                      "statement and nothing else; the API documentation lists them.", flat)
        self.assertIn(name, names)
        self.assertIn("The names: " + ", ".join(f"`{known}`" for known in names) + ".",
                      (ROOT / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8"))
        for known in names:
            answer = post("/api/guardian/check/", {"test_type": known, "data": counts})
            self.assertEqual((answer.status_code, set(answer.json())), (200, {"test_type", "guardian"}), known)
        # the route of the test reports its method by that name
        self.assertIn(f"One of them is `{name}`, the name under which `POST {route}` reports its method.", flat)
        computed = post(route, {"observed": [18, 22, 20, 40], "expected": [25, 25, 25, 25]})
        self.assertEqual((computed.status_code, computed.json().get("method")), (200, name))
        # the check: the statement, whatever the request holds
        self.assertIn('Now the check answers the name "not assessed by Guardian", whatever the request holds,', flat)
        for body in ({"data": counts}, {"data": [[18, 22, 20, 40]]}, {"data": {"observed": [18, 22, 20, 40], "expected": [25, 25, 25, 25]}}, {}):
            answer = post("/api/guardian/check/", {"test_type": name, **body})
            self.assertEqual((answer.status_code, answer.json()), (200, {"test_type": name, **scope.not_assessed(name)}))
        # the engine: refused, as every test that it cannot run
        self.assertIn("and the engine's route (`POST /api/v1/autonomous/cascade/`) refuses it with status 400, as it refuses every test it "
                      "cannot run;", flat)
        for test in (name, "bayesian_t_test", "manova"):
            answer = post(ENGINE, {"test": test, "data": counts, "declared_independent": True})
            self.assertEqual((answer.status_code, answer.json().get("error_type")), (400, "UnknownTestTypeError"), test)
            self.assertNotIn("result", answer.json())
        # "chi_square" is the test of independence
        self.assertIn("`chi_square` is the test of independence, as before.", flat)
        answer = post("/api/guardian/check/", {"test_type": "chi_square", "data": counts, "declared_independent": True}).json()
        self.assertEqual((answer.get("requested"), answer.get("selected")), ("chi_square_independence", "chi_square_independence"))
        # what version 1.2.0 did was recorded with its code, which cannot be run from this branch
        for sentence in ('Version 1.2.0 read that name as the chi-square test of a table and answered "can proceed", also for one row of '
                         "observed counts, which is what a goodness-of-fit test has.",
                         "It is another test than the test of independence, and Guardian has no rules for it.",
                         "version 1.2.0 answered that request with status 200 and no result.",
                         "This changes nothing in the route that computes the test."):
            self.assertIn(sentence, flat)
        self.assertNotIn(name, procedures_of_the_registry.REGISTRY)

