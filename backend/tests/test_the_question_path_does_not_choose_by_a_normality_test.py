"""The tests that the profile of an upload suggests, and the test that the question route runs, do not depend on a
normality test of a column.

For a column of two groups and a column of numbers the profile suggests Welch's t-test and names the Mann-Whitney
test beside it; for more groups Welch's ANOVA and the Kruskal-Wallis test; for two columns of numbers Pearson's
correlation and Spearman's. The engine's result of Welch's t-test carries its degrees of freedom, and the part that
words a result has words for both Welch tests.
"""
import ast
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from scipy import stats

from tests.the_question_handler import the_handlers_answer
from core.guardian import procedures
from core.services import autonomous_query_handler, cascade_engine
from core.services.plain_language_translator import OutputMode, PlainLanguageTranslator
from core.services.smart_profiler import InferredQuestionType, SmartProfiler

N = 120
# the quantiles of a normal distribution: a column that every normality test passes; and their exponential, which
# none passes. No random numbers, so the two columns are the same in every environment.
NORMAL = stats.norm.ppf((np.arange(1, N + 1) - 0.5) / N)
ORDER = np.argsort(np.sin(np.arange(N) * 7.3))        # a fixed shuffle, so that no group holds one end of the column


def a_file(skewed):
    values = NORMAL[ORDER]
    other = NORMAL[np.argsort(np.cos(np.arange(N) * 3.1))]
    if skewed:
        values, other = np.exp(2 * values), np.exp(2 * other)
    return pd.DataFrame({
        "group": ["a", "b"] * (N // 2),
        "arm": ["x", "y", "z"] * (N // 3),
        "weight": 50 + 5 * values,
        "height": 150 + 10 * other,
    })


def suggestions(frame):
    result = SmartProfiler().profile_and_recommend(frame)
    return result, {(q.question_type, tuple(q.variables_involved)): q.suggested_tests for q in result.inferred_questions}


class TheSuggestionsTest(SimpleTestCase):
    def test_suggested_tests_do_not_depend_on_a_normality_test(self):
        normal, of_normal = suggestions(a_file(skewed=False))
        skewed, of_skewed = suggestions(a_file(skewed=True))
        # the two files differ in what the test is about: the flag of each column of numbers
        for column in ("weight", "height"):
            self.assertIs(normal.variable_summary[column]["is_normal"], True, column)
            self.assertIs(skewed.variable_summary[column]["is_normal"], False, column)
        self.assertEqual(of_normal, of_skewed)
        for column in ("weight", "height"):
            self.assertEqual(of_normal[(InferredQuestionType.GROUP_COMPARISON, ("group", column))],
                             ["welch_t", "mann_whitney_u"])
            self.assertEqual(of_normal[(InferredQuestionType.MULTI_GROUP_COMPARISON, ("arm", column))],
                             ["welch_anova", "kruskal_wallis"])
        self.assertEqual(of_normal[(InferredQuestionType.RELATIONSHIP, ("weight", "height"))], ["pearson", "spearman"])
        # every test the profile names is a procedure of the registry, under the registry's name
        named = {test for tests in list(of_normal.values()) + list(of_skewed.values()) for test in tests}
        self.assertEqual(named - set(procedures.REGISTRY), set())
        self.assertGreater(len(named), 6)

    def test_every_kind_of_question_names_procedures_of_the_registry(self):
        # two files, because the profile keeps ten questions at most
        first = a_file(skewed=False)
        second = pd.DataFrame({"group": first["group"], "sex": ["f", "f", "m", "m"] * (N // 4),
                               "score_pre": first["weight"], "score_post": first["weight"] + first["height"] / 100})
        named = {**suggestions(first)[1], **suggestions(second)[1]}
        kinds = {kind for kind, _ in named}
        self.assertEqual(kinds, {InferredQuestionType.GROUP_COMPARISON, InferredQuestionType.MULTI_GROUP_COMPARISON,
                                 InferredQuestionType.RELATIONSHIP, InferredQuestionType.PREDICTION,
                                 InferredQuestionType.ASSOCIATION, InferredQuestionType.BEFORE_AFTER})
        for (kind, variables), tests in named.items():
            self.assertEqual(set(tests) - set(procedures.REGISTRY), set(), (kind, variables))
        self.assertEqual(named[(InferredQuestionType.BEFORE_AFTER, ("score_pre", "score_post"))], ["paired_t", "wilcoxon_signed_rank"])
        self.assertEqual(named[(InferredQuestionType.ASSOCIATION, ("group", "sex"))], ["fisher_exact", "chi_square_independence"])
        self.assertEqual(named[(InferredQuestionType.ASSOCIATION, ("group", "arm"))], ["chi_square_independence"])
        predictions = [tests for (kind, _), tests in named.items() if kind is InferredQuestionType.PREDICTION]
        self.assertEqual(predictions, [["linear_regression"]] * len(predictions))
        self.assertGreater(len(predictions), 0)

    def test_the_function_that_infers_the_questions_reads_no_normality_flag(self):
        source = (Path(settings.BASE_DIR) / "core/services/smart_profiler.py").read_text(encoding="utf-8")
        function = [node for node in ast.walk(ast.parse(source))
                    if isinstance(node, ast.FunctionDef) and node.name == "_infer_research_questions"]
        self.assertEqual(len(function), 1)
        texts = [node.value for node in ast.walk(function[0]) if isinstance(node, ast.Constant) and isinstance(node.value, str)]
        names = ([node.id for node in ast.walk(function[0]) if isinstance(node, ast.Name)]
                 + [node.attr for node in ast.walk(function[0]) if isinstance(node, ast.Attribute)])
        self.assertNotIn("is_normal", texts)
        self.assertEqual([name for name in names if "normal" in name.lower()], [])
        self.assertIn("suggested_tests", {keyword.arg for node in ast.walk(function[0]) if isinstance(node, ast.Call)
                                           for keyword in node.keywords})          # the scan looks at the right function

    def test_a_question_that_was_read_would_get_welch_first_too(self):
        for intent in ("comparison", "difference"):
            self.assertEqual(autonomous_query_handler.INTENT_TO_TEST_MAP[intent], ["welch_t", "mann_whitney_u"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheQuestionRouteTest(TestCase):
    """The route reads no question in this version and answers 501. What its handler computes on a table is held
    here, with the rows as the route handed them over."""

    def ask(self, frame, columns, mode="plain_english"):
        rows = json.loads(frame[columns].to_json(orient="records"))
        return the_handlers_answer(rows, query="Do they differ?", mode=mode)

    def test_the_route_itself_answers_no_question(self):
        rows = json.loads(a_file(False)[["group", "weight"]].to_json(orient="records"))
        answer = Client().post("/api/v1/autonomous/query/", json.dumps({"query": "Do they differ?", "data": rows}),
                               content_type="application/json")
        self.assertEqual(answer.status_code, 501, answer.content[:300])

    def test_two_groups_get_welch_whatever_the_shape_of_the_column(self):
        for skewed in (False, True):
            for mode in (OutputMode.PLAIN_ENGLISH, OutputMode.RESEARCHER, OutputMode.APA_FORMAT):
                with self.subTest(skewed=skewed, mode=mode):
                    body = self.ask(a_file(skewed), ["group", "weight"], mode)
                    self.assertEqual(body["cascade_result"]["final_test"], "welch_t")
                    result = body["cascade_result"]["result"]
                    self.assertEqual(result["test_name"], "Welch's t-test")
                    self.assertIsInstance(result["degrees_of_freedom"], float)
                    self.assertTrue(body["translation"]["summary"])
                    if mode == OutputMode.APA_FORMAT:
                        self.assertRegex(body["translation"]["summary"], r"^t\(\d+\.\d\d\) = ")
                        self.assertIn(f"t({result['degrees_of_freedom']:.2f}) = ", body["translation"]["summary"])
                        self.assertTrue(body["translation"]["details"].startswith("Welch's t-test was conducted."))

    def test_three_groups_get_welch_anova_whatever_the_shape_of_the_column(self):
        for skewed in (False, True):
            for mode in (OutputMode.PLAIN_ENGLISH, OutputMode.RESEARCHER, OutputMode.APA_FORMAT):
                with self.subTest(skewed=skewed, mode=mode):
                    body = self.ask(a_file(skewed), ["arm", "weight"], mode)
                    self.assertEqual(body["cascade_result"]["final_test"], "welch_anova")
                    self.assertEqual(body["cascade_result"]["result"]["test_name"], "Welch's ANOVA")
                    self.assertTrue(body["translation"]["summary"])
                    self.assertIsNone(body["translation"]["effect_size_interpretation"])
                    if mode != OutputMode.PLAIN_ENGLISH:
                        self.assertRegex(body["translation"]["summary"], r"F\(2, \d+\.\d\d\) = ")


    def test_a_significant_welch_anova_names_the_comparison_of_the_groups_as_the_next_step(self):
        frame = a_file(skewed=False)
        frame["weight"] = frame["weight"] + frame["arm"].map({"x": 0.0, "y": 6.0, "z": 12.0})
        body = self.ask(frame, ["arm", "weight"])
        self.assertEqual(body["cascade_result"]["final_test"], "welch_anova")
        self.assertLess(body["cascade_result"]["result"]["p_value"], 0.05)
        self.assertIn("Run Post-Hoc Tests", [step["step"] for step in body["suggested_next_steps"]])
        self.assertEqual(body["translation"]["recommendation"], "Compare the groups in pairs to identify which of them differ.")


class TheTextsThatSayItTest(SimpleTestCase):
    ROOT = Path(settings.BASE_DIR).parent

    def test_the_release_notes_say_what_the_profile_suggests(self):
        notes = " ".join((self.ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        _, of_normal = suggestions(a_file(skewed=False))
        self.assertEqual(of_normal[(InferredQuestionType.GROUP_COMPARISON, ("group", "weight"))], ["welch_t", "mann_whitney_u"])
        self.assertIn("the profile suggests Welch's t-test and names the Mann-Whitney test beside it", notes)
        self.assertIn("it suggests Welch's ANOVA and names the Kruskal-Wallis test", notes)
        self.assertIn("it suggests Pearson's correlation and names Spearman's", notes)
        self.assertIn("No suggestion depends on a normality test of a column any more.", notes)
        self.assertIn("It holds the Welch-Satterthwaite degrees of freedom now.", notes)
        # the example of the notes is what the code writes
        example = PlainLanguageTranslator().translate("welch_t", TheWordsForAWelchResultTest.T, OutputMode.APA_FORMAT, 0.05)["summary"]
        self.assertIn(f'as in "{example.split(",")[0]}"', notes)

    def test_the_example_of_the_api_page_names_the_tests_the_profile_suggests(self):
        page = (self.ROOT / "docs/API_DOCUMENTATION.md").read_text(encoding="utf-8")
        examples = re.findall(r'"suggested_tests": (\[[^\]]*\])', page)
        self.assertEqual([json.loads(example) for example in examples], [["welch_t", "mann_whitney_u"]])


class TheDegreesOfFreedomOfWelchTest(SimpleTestCase):
    def test_equal_sizes_and_equal_variances_give_the_degrees_of_student(self):
        first, second = np.array([1.0, 2.0, 3.0, 4.0, 5.0]), np.array([2.0, 3.0, 4.0, 5.0, 6.0])
        self.assertAlmostEqual(cascade_engine.welch_degrees_of_freedom(first, second), first.size + second.size - 2, places=12)

    def test_two_pairs_by_hand(self):
        # [0, 2] has variance 2 and [0, 4] has variance 8; each divided by its size of 2 gives 1 and 4;
        # (1 + 4)^2 / (1^2 / 1 + 4^2 / 1)
        expected = (1 + 4) ** 2 / (1 ** 2 / 1 + 4 ** 2 / 1)
        self.assertAlmostEqual(cascade_engine.welch_degrees_of_freedom(np.array([0.0, 2.0]), np.array([0.0, 4.0])), expected, places=12)

    def test_unequal_sizes_against_scipy_where_scipy_gives_them(self):
        first = NORMAL[:17] * 3 + 1
        second = NORMAL[40:95]
        ours = cascade_engine.welch_degrees_of_freedom(first, second)
        self.assertGreater(ours, min(first.size, second.size) - 1)
        self.assertLess(ours, first.size + second.size - 2)
        theirs = getattr(stats.ttest_ind(first, second, equal_var=False), "df", None)
        if theirs is not None:
            self.assertAlmostEqual(ours, float(theirs), places=9)

    def test_two_groups_that_do_not_vary_have_none(self):
        self.assertTrue(math.isnan(cascade_engine.welch_degrees_of_freedom(np.array([1.0, 1.0, 1.0]), np.array([2.0, 2.0, 2.0]))))

    def test_the_result_of_the_engine_carries_them(self):
        first, second = NORMAL[:30] * 3 + 1, NORMAL[30:70]
        made = cascade_engine.AutonomousCascadeEngine()._exec_welch_t([first, second], 0.05)
        self.assertEqual(made.degrees_of_freedom, cascade_engine.welch_degrees_of_freedom(first, second))
        self.assertEqual(made.to_dict()["degrees_of_freedom"], made.degrees_of_freedom)
        # Student's t-test keeps its own
        student = cascade_engine.AutonomousCascadeEngine()._exec_independent_t([first, second], 0.05)
        self.assertEqual(student.degrees_of_freedom, first.size + second.size - 2)


class TheWordsForAWelchResultTest(SimpleTestCase):
    T = {"statistic": 2.1047, "p_value": 0.0412, "effect_size": 0.5512, "effect_size_name": "Cohen's d",
         "degrees_of_freedom": 41.3172, "additional": {}}
    F = {"statistic": 16.4853, "p_value": 0.00004, "effect_size": None, "effect_size_name": None,
         "degrees_of_freedom": 48.9982, "additional": {"df1": 2.0, "df2": 48.9982}}

    def words(self, name, result, mode):
        return PlainLanguageTranslator().translate(name, result, mode, 0.05)

    def test_welch_t_is_named_and_its_degrees_have_two_decimals(self):
        for name in ("welch_t", "Welch's t-test"):
            researcher = self.words(name, self.T, OutputMode.RESEARCHER)
            self.assertTrue(researcher["summary"].startswith("Welch's t-test revealed "), researcher["summary"])
            self.assertIn("t = 2.105, p = 0.0412, Cohen's d = 0.551", researcher["summary"])
            self.assertIn("does not assume that the two groups have equal variances", researcher["details"])
            apa = self.words(name, self.T, OutputMode.APA_FORMAT)
            self.assertEqual(apa["summary"], "t(41.32) = 2.10, p = 0.041, d = 0.55")
            self.assertTrue(apa["details"].startswith("Welch's t-test was conducted. "), apa["details"])
            self.assertNotIn("independent-samples", researcher["summary"] + apa["details"])

    def test_student_t_keeps_its_name_and_whole_degrees(self):
        student = dict(self.T, degrees_of_freedom=58.0)
        for name in ("independent_t", "Independent Samples t-test"):
            researcher = self.words(name, student, OutputMode.RESEARCHER)
            self.assertTrue(researcher["summary"].startswith("An independent-samples t-test revealed "))
            self.assertNotIn("equal variances", researcher["details"])
            apa = self.words(name, student, OutputMode.APA_FORMAT)
            self.assertEqual(apa["summary"], "t(58) = 2.10, p = 0.041, d = 0.55")
            self.assertTrue(apa["details"].startswith("An independent-samples t-test was conducted. "))

    def test_a_result_without_degrees_of_freedom_is_written_without_them(self):
        for name in ("welch_t", "independent_t"):
            apa = self.words(name, dict(self.T, degrees_of_freedom=None), OutputMode.APA_FORMAT)
            self.assertEqual(apa["summary"], "t = 2.10, p = 0.041, d = 0.55")

    def test_welch_anova_has_words_and_no_effect_size(self):
        for name in ("welch_anova", "Welch's ANOVA"):
            plain = self.words(name, self.F, OutputMode.PLAIN_ENGLISH)
            self.assertEqual(plain["summary"], "At least one of the groups is significantly different from the others.")
            self.assertIn("does not assume that the groups have equal variances", plain["details"])
            researcher = self.words(name, self.F, OutputMode.RESEARCHER)
            self.assertEqual(researcher["summary"], "Welch's ANOVA: F(2, 49.00) = 16.485, p = 0.0000.")
            self.assertIn("No effect size is computed for it here.", researcher["details"])
            apa = self.words(name, self.F, OutputMode.APA_FORMAT)
            self.assertEqual(apa["summary"], "F(2, 49.00) = 16.49, p = 0.000")
            self.assertTrue(apa["details"].startswith("Welch's ANOVA revealed a significant effect, "))
            for worded in (plain, researcher, apa):
                self.assertIsNone(worded["effect_size_interpretation"])
                self.assertIs(worded["is_significant"], True)
        not_significant = self.words("welch_anova", dict(self.F, p_value=0.4), OutputMode.PLAIN_ENGLISH)
        self.assertEqual(not_significant["summary"], "The groups are NOT significantly different from each other.")
        self.assertIs(not_significant["is_significant"], False)
        self.assertEqual(not_significant["recommendation"], "No further group comparisons needed.")

    def test_welch_anova_without_a_finite_statistic_says_so(self):
        for mode in (OutputMode.RESEARCHER, OutputMode.APA_FORMAT):
            worded = self.words("welch_anova", dict(self.F, statistic=None), mode)
            self.assertEqual(worded["summary"], "Welch's ANOVA: the F statistic is not a finite number, p = 0.0000.")
