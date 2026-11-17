"""The quick recommendation of the AI advisor tells the language model only what the caller stated.

`normality_met`, `homogeneity_met` and `independent` defaulted to true: a request that sent none of them
was written into the prompt as "Normality Assumption: Met", "Homogeneity of Variance: Met" and "Groups
are Independent: Yes". Nobody had assessed or stated any of the three.
"""

from unittest import mock

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

URL = "/api/v1/ai-advisor/quick-recommend/"


@override_settings(RATE_LIMIT_ENABLED=False)
class QuickRecommendTest(SimpleTestCase):
    def _prompt(self, body):
        service = mock.Mock()
        service.chat.return_value = {"success": True, "response": "x"}
        with mock.patch("api.v1.ai_advisor_views.get_ai_advisor_service", return_value=service):
            response = APIClient().post(URL, body, format="json", HTTP_X_FORWARDED_PROTO="https")
        return response, (service.chat.call_args.kwargs["message"] if service.chat.called else None)

    def test_a_field_that_was_not_sent_is_not_reported_as_met(self):
        response, prompt = self._prompt({"research_question": "compare two groups"})
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertIn("**Normality Assumption**: Not assessed", prompt)
        self.assertIn("**Homogeneity of Variance**: Not assessed", prompt)
        self.assertIn("**Groups are Independent**: Not stated", prompt)
        self.assertNotIn(": Met", prompt)
        self.assertNotIn("Independent**: Yes", prompt)

    def test_what_was_sent_is_what_is_written(self):
        _, prompt = self._prompt({"normality_met": True, "homogeneity_met": False, "independent": False})
        self.assertIn("**Normality Assumption**: Met", prompt)
        self.assertIn("**Homogeneity of Variance**: Violated", prompt)
        self.assertIn("**Groups are Independent**: No (paired/repeated)", prompt)
        _, prompt = self._prompt({"normality_met": False, "homogeneity_met": True, "independent": True})
        self.assertIn("**Normality Assumption**: Violated", prompt)
        self.assertIn("**Homogeneity of Variance**: Met", prompt)
        self.assertIn("**Groups are Independent**: Yes", prompt)

    def test_a_field_that_cannot_be_read_is_refused_and_nothing_is_sent_to_the_model(self):
        for name in ("normality_met", "homogeneity_met", "independent"):
            for sent in ("false", "true", 0, "no", None):
                with self.subTest(field=name, sent=sent):
                    response, prompt = self._prompt({name: sent})
                    self.assertEqual(response.status_code, 400, response.content[:300])
                    self.assertEqual(response.json(), {"success": False, "error": f'"{name}" must be true or false.'})
                    self.assertIsNone(prompt)
