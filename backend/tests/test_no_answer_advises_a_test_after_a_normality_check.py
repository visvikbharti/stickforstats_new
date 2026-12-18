"""No answer advises another test because a normality check rejected.

Until version 1.3.0 the t-test route answered "Data may not be normally distributed. Consider the
Mann-Whitney U test.", the ANOVA route "Normality assumption violated. Consider the Kruskal-Wallis
test.", and the normality check of one column carried a recommendation of its own. Choosing between
a test and its rank counterpart from a normality test on the same data changes the error rate of
the test that is then run. The routes report what their checks found: the check, its statistic and
its p-value. They name no other test for it.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings

SKEWED = [0.4, 0.5, 0.7, 0.9, 1.1, 1.4, 1.8, 2.6, 4.1, 7.5, 15.0, 41.0]
EVEN = [3.6, 3.9, 4.1, 4.2, 4.4, 4.5, 4.7, 4.8, 5.0, 5.3, 5.6, 6.0]
THIRD = [0.3, 0.6, 0.8, 1.0, 1.3, 1.7, 2.2, 3.0, 4.6, 8.0, 12.0, 30.0]
ABOUT_NORMALITY = ("normal", "mann-whitney", "kruskal", "rank", "non-parametric", "nonparametric")


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "no-advice"}})
class NoAdviceAfterANormalityCheckTest(TestCase):
    def _post(self, url, body):
        response = Client().post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def _names_no_test_for_normality(self, recommendations):
        for sentence in recommendations:
            self.assertFalse(any(word in sentence.lower() for word in ABOUT_NORMALITY), sentence)

    def test_the_t_test_route(self):
        answer = self._post("/api/v1/stats/ttest/", {"test_type": "two_sample", "data1": SKEWED, "data2": EVEN,
                                                     "options": {"check_assumptions": True}})
        # the check rejected, and the answer says so where it reports its checks
        self.assertIs(answer["assumptions"]["normality_data1"]["is_met"], False)
        self.assertLess(float(answer["assumptions"]["normality_data1"]["p_value"]), 0.001)
        self._names_no_test_for_normality(answer["recommendations"])

    def test_the_anova_route(self):
        answer = self._post("/api/v1/stats/anova/", {"anova_type": "one_way", "groups": [SKEWED, EVEN, THIRD],
                                                     "options": {"check_assumptions": True}})
        self.assertIs(answer["assumptions"]["normality_group_1"]["is_met"], False)
        self._names_no_test_for_normality(answer["recommendations"])

    def test_the_normality_check_of_one_column(self):
        answer = self._post("/api/guardian/validate/normality/", {"data": SKEWED})
        self.assertEqual((answer["status"], answer["is_normal"], answer["test_name"]), ("violated", False, "Shapiro-Wilk"))
        self.assertNotIn("recommendation", answer)
        self.assertIn("Normality rejected", answer["message"])
        self._names_no_test_for_normality([answer["message"].replace("Normality rejected", "")])

    def test_the_two_sentences_are_gone_from_the_code_of_the_routes(self):
        source = (Path(settings.BASE_DIR) / "api/v1/views.py").read_text(encoding="utf-8")
        for sentence in ("Consider the Mann-Whitney U test", "Consider the Kruskal-Wallis test"):
            self.assertNotIn(sentence, source)
