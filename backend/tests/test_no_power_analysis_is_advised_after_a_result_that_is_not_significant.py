"""After a result that is not significant, the question route advises no power analysis.

POST /api/v1/autonomous/query/ answers with "suggestions" for what to do next. After every result
with p >= 0.05 the first of them, with priority "high", was "Run a power analysis -- you may lack
statistical power to detect the effect". Power that is computed after the result, from the effect
that was observed, is a transform of the p-value: a result that is not significant always comes out
as lacking power. The sentence told the reader to run a calculation that says what the p-value
has said.

The sentence is gone. The engine of the suggestions also leaves out every advice of a power
analysis unless the result is significant, whatever a rule holds: its rule for a t-test has such a
sentence too.
"""

import json

from django.test import Client, SimpleTestCase, TestCase, override_settings

from core.guardian import procedures
from core.services.suggestions_engine import SuggestionsEngine

URL = "/api/v1/autonomous/query/"
GROUP = ["a", "b"] * 10
ALIKE = [5.1, 5.3, 4.8, 5.0, 6.0, 5.8, 5.5, 5.6, 4.9, 5.2, 5.7, 5.4, 6.2, 6.1, 5.0, 5.1, 5.3, 5.5, 5.6, 5.2]
APART = [5.1, 7.3, 4.8, 7.0, 6.0, 7.8, 5.5, 7.6, 4.9, 7.2, 5.7, 7.4, 6.2, 8.1, 5.0, 7.1, 5.3, 7.5, 5.6, 7.2]
GONE = "Run a power analysis -- you may lack statistical power to detect the effect"
# every name a result can carry: the procedures of the registry, and the names the rules of the engine were written for
NAMES = list(procedures.REGISTRY) + ["t_test", "independent_t_test", "anova", "correlation", None, "something_else"]


def about_power(suggestions):
    return [s for s in suggestions if s.get("action") == "power_analysis" or "power" in s.get("text", "").lower()]


class TheSuggestionsEngineTest(SimpleTestCase):
    def suggest(self, **result):
        return SuggestionsEngine().get_suggestions(result, max_suggestions=50)

    def test_no_power_analysis_after_a_result_that_is_not_significant(self):
        for name in NAMES:
            for p_value in (0.05, 0.0501, 0.2, 0.957, 1.0):
                for violations in (0, 2):
                    with self.subTest(test_type=name, p_value=p_value, violations=violations):
                        suggestions = self.suggest(test_type=name, p_value=p_value, guardian_violations=violations)
                        self.assertEqual(about_power(suggestions), [])
                        # the two other suggestions of such a result are as they were
                        self.assertEqual([s["action"] for s in suggestions if s["action"] in ("equivalence_test", "bayesian_analysis")],
                                         ["equivalence_test", "bayesian_analysis"])

    def test_nor_after_a_result_without_a_p_value(self):
        for name in NAMES:
            for result in ({"test_type": name}, {"test_type": name, "p_value": None}):
                with self.subTest(result=result):
                    self.assertEqual(about_power(SuggestionsEngine().get_suggestions(result, max_suggestions=50)), [])

    def test_the_sentence_is_in_no_rule(self):
        texts = [s["text"] for rule in SuggestionsEngine.RULES for s in rule["suggestions"]]
        self.assertNotIn(GONE, texts)
        self.assertEqual([text for text in texts if "lack statistical power" in text], [])
        # one rule still names a power analysis: the rule for a t-test, by the names the engine was written for
        self.assertEqual([text for text in texts if "power" in text.lower()], ["Run a power analysis to check if your sample size was adequate"])

    def test_what_is_left_of_the_rule_for_a_t_test(self):
        """Its sentence on power is given after a significant result, and after no other. From the
        route it is never given: the route names a t-test by the registry's names, and the rule
        knows two other names."""
        for name in ("t_test", "independent_t_test"):
            self.assertEqual([s["text"] for s in about_power(self.suggest(test_type=name, p_value=0.01))],
                             ["Run a power analysis to check if your sample size was adequate"])
            self.assertEqual(about_power(self.suggest(test_type=name, p_value=0.2)), [])
        for name in procedures.REGISTRY:
            self.assertEqual(about_power(self.suggest(test_type=name, p_value=0.01)), [], name)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheQuestionRouteTest(TestCase):
    def ask(self, values):
        rows = [{"group": g, "weight": w} for g, w in zip(GROUP, values)]
        response = Client().post(URL, json.dumps({"query": "Do the groups differ in weight?", "data": rows}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_after_a_result_that_is_not_significant(self):
        answer = self.ask(ALIKE)
        self.assertGreater(answer["cascade_result"]["result"]["p_value"], 0.05)
        self.assertEqual(about_power(answer["suggestions"]), [])
        self.assertEqual([s["action"] for s in answer["suggestions"]], ["equivalence_test", "bayesian_analysis"])
        self.assertNotIn("lack statistical power", json.dumps(answer))

    def test_after_a_significant_result(self):
        answer = self.ask(APART)
        self.assertLess(answer["cascade_result"]["result"]["p_value"], 0.05)
        self.assertEqual(about_power(answer["suggestions"]), [])
        self.assertEqual([s["action"] for s in answer["suggestions"]], ["show_effect_size", "bootstrap_ci"])

    def test_the_release_notes_say_so(self):
        from pathlib import Path

        from django.conf import settings

        text = (Path(settings.BASE_DIR).parent / "docs" / "RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8")
        start = text.index("## The question route advises no power analysis after a result that is not significant")
        flat = " ".join(text[start:text.index("\n## ", start + 1)].split())
        self.assertIn(f'"{GONE}"', flat)
        self.assertIn('`suggestions` of `POST /api/v1/autonomous/query/`', flat)
        for kept in ("Consider equivalence testing (TOST) to test for practical equivalence",
                     "Check if a Bayesian analysis provides evidence for the null hypothesis"):
            self.assertIn(f'"{kept}"', flat)
            self.assertIn(kept, [s["text"] for s in self.ask(ALIKE)["suggestions"]])
