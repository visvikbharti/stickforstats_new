"""A route that is sorted as "advice in words" returns no result of an analysis.

The rule of tests/test_every_route_is_sorted.py: an analysis is a result that a reader could report in a paper. A route whose
answer holds a p-value, a test statistic, an interval or an effect size computed from the caller's data is an analysis,
whatever else it returns, and its answers say "not assessed by Guardian" unless Guardian assesses it. The routes that the list
sorts as advice in words are held to that here by their answers: each is sent a request, with data where it reads data, and
its answer is searched for such a number.

One route stood in that list and is an analysis: the suggestion of a transformation returns the p-value of a normality test
of the column. It carries the statement now, as the validation of a transformation does.

Six routes of the AI Advisor are written to put the words of a request to a language model. They are asked here without a
key for one, so that nothing leaves the machine, and they answer that the AI Advisor is not available. The fourth test holds
the fields that these routes read: words and the caller's own numbers, and no data.
"""
import os
import re
from pathlib import Path
from unittest import mock

import numpy as np
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from scipy import stats

from core.guardian import scope
from tests.test_every_route_is_sorted import MARKED, NOT_AN_ANALYSIS, NOT_ANALYSES
from tests.test_the_other_routes_carry_the_marker import every_route

ADVICE = next(paths for reason, paths in NOT_AN_ANALYSIS.items() if reason.startswith("advice in words"))
SUGGEST, VALIDATE = "api/guardian/transformation/suggest/", "api/guardian/transformation/validate/"
GROUP = ["a"] * 12 + ["b"] * 12
SCORE = [4.1, 5.0, 5.6, 6.2, 6.9, 7.4, 5.2, 6.6, 4.8, 7.1, 5.9, 6.3, 5.9, 6.4, 7.1, 7.7, 8.2, 9.0, 6.1, 8.4, 7.0, 8.8, 7.5, 6.8]
SKEWED = [1.1, 1.3, 1.2, 1.9, 2.4, 1.6, 1.4, 3.8, 1.2, 7.9, 1.5, 2.2, 1.3, 12.6, 1.8, 2.9, 1.1, 4.4, 1.7, 21.3, 1.4, 2.0, 1.6, 5.5]
# what a caller already has, and sends to be worded
RESULT = {"test_statistic": 2.45, "statistic": 2.45, "p_value": 0.023, "effect_size": 0.65, "df": 22}
WORDS = "Is there a difference in score between the two groups?"
CONTEXT = {"variables": [{"name": "group", "type": "categorical"}, {"name": "score", "type": "continuous"}], "n": 24}
REQUESTS = {
    "api/guardian/requirements/": ("get", None),
    "api/guardian/requirements/<str:test_type>/": ("get", None, "api/guardian/requirements/welch_t/"),
    "api/v1/ai-advisor/analysis-plan/": ("post", {"query": WORDS, "data_context": CONTEXT}),
    "api/v1/ai-advisor/apa-report/": ("post", {"test_type": "independent_t_test", "results": RESULT, "sample_info": {"n": 24},
                                               "variables": {"dependent": "score", "independent": "group"}}),
    "api/v1/ai-advisor/assumption-guidance/": ("post", {"assumption": "normality", "test_used": "Shapiro-Wilk", "test_statistic": 0.92,
                                                        "p_value": 0.003, "planned_analysis": "t-test", "sample_size": 24}),
    "api/v1/ai-advisor/chat/": ("post", {"message": WORDS}),
    "api/v1/ai-advisor/conversation/<str:conversation_id>/": ("get", None, "api/v1/ai-advisor/conversation/a-conversation-of-this-test/"),
    "api/v1/ai-advisor/enhanced-chat/": ("post", {"message": WORDS, "data_context": CONTEXT}),
    "api/v1/ai-advisor/interpret/": ("post", {"test_name": "Welch's t-test", **RESULT, "sample_size": 24}),
    "api/v1/ai-advisor/methods-section/": ("post", {"design": "two independent groups", "participants": {"n": 24},
                                                    "tests_used": [{"name": "Welch's t-test", "purpose": "Compare group means"}],
                                                    "alpha_level": 0.05}),
    "api/v1/ai-advisor/parse-query/": ("post", {"query": WORDS, "data_context": CONTEXT}),
    "api/v1/ai-advisor/quick-recommend/": ("post", {"research_question": WORDS, "num_groups": 2, "sample_size": 24}),
    "api/v1/ai-advisor/status/": ("get", None),
    "api/v1/autonomous/followup/": ("post", {"query": "And what about the effect size?", "session_id": "a-session-of-this-test"}),
    "api/v1/autonomous/next-step/": ("post", {"test_type": "independent_t", "results": RESULT, "p_value": 0.023, "significant": True,
                                              "data": {"group": GROUP, "score": SCORE}}),
    "api/v1/autonomous/profile/": ("post", {"data": {"group": GROUP, "score": SCORE, "skewed": SKEWED}}),
    "api/v1/autonomous/translate/": ("post", {"test_type": "independent_t", "results": RESULT, "mode": "plain_english", "alpha": 0.05}),
}
# the routes that are written to put the request's words to a language model
ASK_A_MODEL = ("assumption-guidance", "chat", "enhanced-chat", "interpret", "methods-section", "quick-recommend")
# a key that names a p-value, a test statistic, an interval or an effect size
A_RESULT = re.compile(r"p[_-]?val|^p$|statistic|^stat$|interval|^ci$|^ci_|_ci$|effect|cohen|eta_sq|r_squared|^(r|t|f|z|w|u|h|chi2?)$", re.I)


def numbers(node, path=""):
    """Every number of an answer, with the path of its key."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from numbers(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from numbers(value, f"{path}[{index}]")
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield path, node


def sent(node):
    """Every number that a request holds: the caller's own, which an answer may give back."""
    return {value for _, value in numbers(node)}


def results_in(answer, request):
    return [(path, value) for path, value in numbers(answer)
            if A_RESULT.search(path.split(".")[-1].split("[")[0]) and value not in sent(request)]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class EveryRouteOfAdviceIsAskedTest(TestCase):
    def setUp(self):
        from ai_advisor.services import ai_service

        # no key for a language model, and no service of the AI Advisor made earlier with one: nothing is sent outside
        without_key = {name: value for name, value in os.environ.items() if name != "ANTHROPIC_API_KEY"}
        for patch in (mock.patch.dict(os.environ, without_key, clear=True), mock.patch.object(ai_service, "_service_instance", None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.reader = get_user_model().objects.create_user(username="a-reader", email="a-reader@example.org", password="for-this-test-only-1")

    def _ask(self, route):
        method, body, *address = REQUESTS[route]
        url = "/" + (address[0] if address else route)
        client = APIClient()
        response = client.get(url) if method == "get" else client.post(url, body, format="json")
        if response.status_code in (401, 403):
            client.force_authenticate(user=self.reader)
            response = client.get(url) if method == "get" else client.post(url, body, format="json")
        return response, body

    def test_every_route_of_the_list_is_asked(self):
        self.assertEqual(sorted(REQUESTS), sorted(ADVICE))
        self.assertEqual(len(ADVICE), 17)
        self.assertNotIn(SUGGEST, ADVICE)

    def test_no_answer_holds_a_result_computed_from_the_data(self):
        from ai_advisor.services import get_ai_advisor_service

        service = get_ai_advisor_service()
        self.assertFalse(service.api_key)
        self.assertIsNone(service.client)
        answered = []
        for route in sorted(REQUESTS):
            with self.subTest(route=route):
                response, body = self._ask(route)
                self.assertNotIn(response.status_code, (401, 403), route)
                try:
                    answer = response.json()
                except ValueError:
                    self.fail(f"{route} answers with something that is not JSON")
                self.assertEqual(results_in(answer, body), [], route)
                self.assertNotIn("guardian", answer if isinstance(answer, dict) else {})
                if route.split("/")[-2] in ASK_A_MODEL:
                    # asked without a language model: the answer says so, or (the enhanced chat) carries no text of a model
                    said = str(answer.get("error") or answer.get("ai_error") or "")
                    self.assertIn("AI Advisor is not available", said, route)
                else:
                    answered.append(route)
                    self.assertIn(response.status_code, (200, 404), route)        # 404: the conversation that nobody began
        # the routes that need no language model answer the request
        self.assertEqual(len(answered), len(ADVICE) - len(ASK_A_MODEL))

    def test_the_search_finds_a_result_where_there_is_one(self):
        # the same search on the two routes of a transformation, which are analyses: it finds their p-values
        client = APIClient()
        suggestion = client.post("/" + SUGGEST, {"data": SKEWED, "violation_type": "normality"}, format="json")
        self.assertEqual(suggestion.status_code, 200)
        found = dict(results_in(suggestion.json(), {"data": SKEWED}))
        self.assertIn("current_p_value", found)
        self.assertIn("estimated_p_value", found)
        # and a number that the caller sent is not counted as computed
        translated = client.post("/api/v1/autonomous/translate/", REQUESTS["api/v1/autonomous/translate/"][1], format="json")
        self.assertEqual(results_in({"p_value": 0.023, "inner": {"effect_size": 0.65}}, REQUESTS["api/v1/autonomous/translate/"][1]), [])
        self.assertEqual(results_in({"p_value": 0.5}, REQUESTS["api/v1/autonomous/translate/"][1]), [("p_value", 0.5)])
        self.assertEqual(translated.status_code, 200)

    def test_the_routes_written_for_a_language_model_read_words_and_the_callers_own_numbers(self):
        source = (Path(settings.BASE_DIR) / "api" / "v1" / "ai_advisor_views.py").read_text(encoding="utf-8")
        read = sorted(set(re.findall(r'request\.data\.get\(\s*"(\w+)"', source)))
        self.assertEqual(read, [
            "alpha_level", "assumption", "assumptions_checked", "confidence_interval", "context", "conversation_id", "corrections",
            "data_characteristics", "data_context", "degrees_of_freedom", "descriptives", "design", "dv_type", "effect_size",
            "group_means", "include_parse", "include_plan", "iv_type", "message", "num_groups", "p_value", "participants",
            "planned_analysis", "query", "research_question", "results", "results_summary", "sample_info", "sample_size", "severity",
            "software", "test_name", "test_statistic", "test_type", "test_used", "tests_used", "variables"])
        for name in ("data", "values", "groups", "columns", "rows", "file"):
            self.assertNotIn(name, read)
        for name in ASK_A_MODEL:
            self.assertIn(f"api/v1/ai-advisor/{name}/", ADVICE)

    def test_the_profile_of_an_upload_describes_its_columns(self):
        response, _ = self._ask("api/v1/autonomous/profile/")
        self.assertEqual(response.status_code, 200)
        answer = response.json()
        self.assertEqual(sorted(answer), ["data_health", "inferred_questions", "profile", "recommendations", "suggested_workflow", "variables"])
        self.assertEqual(answer["recommendations"], [])
        described = {key for column in answer["variables"].values() for key in column}
        self.assertEqual(described, {"type", "n_unique", "missing_pct", "is_normal", "has_outliers", "n_outliers", "mean", "std", "median",
                                     "skewness", "categories", "n_categories"})
        # a normal and a skewed column are suggested the same tests: the suggestion does not follow "is_normal"
        self.assertEqual((answer["variables"]["score"]["is_normal"], answer["variables"]["skewed"]["is_normal"]), (True, False))
        by_outcome = {question["variables"][-1]: question["suggested_tests"] for question in answer["inferred_questions"]
                      if question["type"] == "group_comparison"}
        self.assertEqual(by_outcome.get("score"), by_outcome.get("skewed"))
        self.assertEqual(by_outcome.get("score"), ["welch_t", "mann_whitney_u"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheSuggestionOfATransformationIsMarkedTest(SimpleTestCase):
    def _suggest(self, body):
        return APIClient().post("/" + SUGGEST, body, format="json")

    def test_its_answer_holds_the_p_value_of_a_normality_test_and_says_that_guardian_did_not_assess_it(self):
        response = self._suggest({"data": SKEWED, "violation_type": "normality"})
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        self.assertEqual(answer.get("guardian"), scope.not_assessed("normality_test")["guardian"])
        self.assertEqual((answer["guardian"]["assessed"], answer["guardian"]["status"]), (False, "not assessed by Guardian"))
        self.assertEqual(answer.get("normality_test"), "Shapiro-Wilk")
        self.assertIsInstance(answer.get("current_p_value"), float)
        self.assertAlmostEqual(answer["current_p_value"], stats.shapiro(np.array(SKEWED)).pvalue, places=12)
        for field in scope.GUARDIAN_FIELDS:
            self.assertNotIn(field, answer)

    def test_an_answer_that_is_an_error_carries_no_statement(self):
        for body in ({}, {"data": []}, {"data": ["a", "b", "c"]}):
            response = self._suggest(body)
            self.assertIn(response.status_code, (400, 500), body)
            self.assertNotIn("guardian", response.json())

    def test_it_is_sorted_with_the_validation_of_a_transformation(self):
        self.assertEqual((MARKED.get(SUGGEST), MARKED.get(VALIDATE)), ("normality_test", "normality_test"))
        self.assertEqual({SUGGEST, VALIDATE} & set(NOT_ANALYSES), set())
        views = {path: callback for path, callback in every_route() if path in (SUGGEST, VALIDATE)}
        self.assertEqual({path: scope.marked_analysis(view) for path, view in views.items()},
                         {SUGGEST: "normality_test", VALIDATE: "normality_test"})
        # the two routes beside them return a column or code, and no result
        for path in ("api/guardian/transformation/apply/", "api/guardian/transformation/export-code/"):
            self.assertIn(path, NOT_ANALYSES)
