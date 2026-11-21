"""The release notes of version 1.3.0 say what the code returns.

Every number in the column "Version 1.3.0" of the examples, the sizes, and the sentence under the table are
computed here through the two routes and the engine. The column "Version 1.2.0" was computed with the code of
that version, which cannot be run from this branch. The figures of the known limit are those of
KNOWN_ISSUES.md, which tests/test_known_issues_file.py computes.
"""
import json
import re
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

    def test_the_table_has_eight_lines_and_the_section_names_the_routes(self):
        self.assertEqual(len(self.rows), 8)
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
        self.assertEqual(len(named), 33)
        self.assertEqual(sorted(named - set(self.marked)), [])
        self.assertIn("the seventeen `POST` routes under `/api/v1/power/`", self.changes)
        self.assertEqual(sum(1 for path in self.marked if path.startswith("api/v1/power/")), 17)

    def test_it_leaves_out_no_family_that_gained_the_statement(self):
        before = ("api/bayesian/", "api/pcurve/", "api/mixed/", "api/causal/", "api/v1/core/", "api/v1/survival/", "api/v1/meta-analysis/",
                  "api/v1/missing-data/", "api/v1/stats/normality/", "api/v1/stats/comparison/", "api/v1/confidence-intervals/calculate/")
        gained = sorted(path for path in self.marked if not path.startswith(before))
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.section))
        by_words = ("api/v1/power/", "api/v1/pca-analysis/projects/", "api/v1/pca-analysis/results/", "api/v1/confidence-intervals/results/")
        left_out = [path for path in gained if path not in named and not path.startswith(by_words)]
        self.assertEqual(left_out, [])
        for words in ("the seventeen `POST` routes under `/api/v1/power/`", "the routes of its results and its two actions `run_pca` and `latest_result`",
                      "the routes under `/api/v1/confidence-intervals/results/`"):
            self.assertIn(words, self.section)

    def test_the_two_views_of_both_kinds_and_the_line_of_the_normality_tab(self):
        named = set(re.findall(r"`POST /(api/[^`]+)`", self.section[self.section.index("Two views compute both kinds"):]))
        self.assertEqual(named - {"api/v1/multivariate/manova/"}, {"api/v1/stats/anova/", "api/v1/regression/", "api/v1/stats/regression/"})
        self.assertLessEqual(named - {"api/v1/multivariate/manova/"}, self.not_yet)
        self.assertEqual(self.marked["api/v1/multivariate/manova/"], "manova")
        tab = (Path(settings.BASE_DIR).parent / "frontend/src/components/Guardian/NotAssessedByGuardian.jsx").read_text(encoding="utf-8")
        self.assertIn("The tests in this table are {NOT_ASSESSED_BY_GUARDIAN}.", tab)
        self.assertIn('says "The tests in this table are not assessed by Guardian."', self.section)

