"""An analysis that is not one of Guardian's procedures says that Guardian did not assess it.

Thirteen endpoints (Bayesian tests, mixed models, propensity scores, treatment effects, mediation,
difference in differences) returned a Guardian report with their result. The report was built from
the outcome column alone, or for propensity scores from the 0/1 treatment column, checked as if it
were the data of a t-test, and it carried a score. None of these analyses is a procedure of the
registry. They return their result with the marker "not assessed by Guardian" and no Guardian field.
"""

import re
from pathlib import Path
from unittest import mock

import numpy as np
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from core import api_views
from core.guardian import procedures, scope
from core.guardian.guardian_core import GuardianCore

ANALYSES_OF_THE_VIEWS = {
    "bayesian_anova", "bayesian_correlation", "bayesian_t_test", "difference_in_differences",
    "lmm", "mediation", "mixed_model", "propensity_score",
}


class TheMarkerTest(SimpleTestCase):
    def test_each_analysis_gets_its_result_the_marker_and_no_guardian_field(self):
        for analysis in sorted(ANALYSES_OF_THE_VIEWS):
            with self.subTest(analysis=analysis):
                answer = api_views._result_marked_not_assessed(
                    {"estimate": 1.5, "p_value": 0.2}, [np.arange(30.0)], analysis, expert_mode=True)
                self.assertEqual(set(answer), {"estimate", "p_value", "guardian"})
                self.assertEqual((answer["estimate"], answer["p_value"]), (1.5, 0.2))
                self.assertEqual(answer["guardian"]["status"], "not assessed by Guardian")
                self.assertIs(answer["guardian"]["assessed"], False)
                self.assertEqual(answer["guardian"]["analysis"], analysis)
                self.assertIn("no assumption behind this result was checked", answer["guardian"]["message"])
                for field in scope.GUARDIAN_FIELDS:
                    self.assertNotIn(field, answer)

    def test_no_check_is_run_on_the_data(self):
        with mock.patch.object(GuardianCore, "check") as check:
            api_views._result_marked_not_assessed({}, [np.arange(30.0)], "lmm")
        check.assert_not_called()

    def test_a_procedure_of_the_registry_does_not_come_through_here(self):
        # Its check has to run before the statistic is computed; this function is called after.
        for name in ("welch_t", "t_test", "anova", "paired_t", "pearson"):
            with self.subTest(name=name):
                self.assertTrue(scope.is_procedure(name))
                with self.assertRaisesRegex(RuntimeError, "is a procedure of the Guardian registry"):
                    api_views._result_marked_not_assessed({"estimate": 1.5}, [np.arange(30.0)], name)

    def test_what_counts_as_a_procedure_is_read_from_the_registry(self):
        for key in procedures.REGISTRY:
            self.assertTrue(scope.is_procedure(key), key)
        for name in sorted(ANALYSES_OF_THE_VIEWS) + sorted(procedures.UNREGISTERED) + ["no such test", "", None]:
            self.assertFalse(scope.is_procedure(name), name)

    def test_the_views_send_exactly_these_analyses_through_the_marker(self):
        source = Path(api_views.__file__).read_text(encoding="utf-8")
        calls = re.findall(r"(?<!def )_result_marked_not_assessed\((.*?)\n\s*\)", source, re.S)
        named = [re.search(r'test_type="([a-z_]+)"', call) for call in calls]
        self.assertEqual(len(calls), 14)
        self.assertTrue(all(named), "a call passes a test type that is not written out")
        self.assertEqual({match.group(1) for match in named}, ANALYSES_OF_THE_VIEWS)

    def test_no_view_description_promises_a_guardian_context_for_these_analyses(self):
        source = Path(api_views.__file__).read_text(encoding="utf-8")
        after_the_classical_tests = source[source.index("def _result_marked_not_assessed"):]
        for claim in ("include Guardian assumption context", "DESIGN CONTRACT", "Supports expert_mode", '"expert_mode": false'):
            self.assertNotIn(claim, after_the_classical_tests)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheEndpointsCarryTheMarkerTest(APITestCase):
    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(
            username="reader@example.invalid", email="reader@example.invalid", password="unused-pw-123"))
        rng = np.random.default_rng(8)
        self.x = [float(v) for v in rng.normal(size=30)]
        self.y = [float(a + b) for a, b in zip(self.x, rng.normal(0, 0.5, 30))]

    def assert_marked(self, body):
        self.assertEqual(body["guardian"]["status"], "not assessed by Guardian")
        self.assertIs(body["guardian"]["assessed"], False)
        for field in scope.GUARDIAN_FIELDS:
            self.assertNotIn(field, body)

    def test_a_bayesian_correlation(self):
        response = self.client.post("/api/bayesian/correlation/", {"x": self.x, "y": self.y}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assert_marked(body)
        self.assertEqual(body["guardian"]["analysis"], "bayesian_correlation")
        self.assertIsInstance(body["bf10"], float)          # the result itself is still there
        self.assertIsInstance(body["r"], float)

    def test_the_random_effects_of_a_mixed_model(self):
        groups = [i // 5 for i in range(30)]
        response = self.client.post("/api/mixed/lmm/random-effects/", {
            "data": {"y": self.y, "x": self.x, "g": groups}, "outcome": "y", "fixed_effects": ["x"], "grouping_var": "g",
        }, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assert_marked(response.json())
        self.assertEqual(response.json()["guardian"]["analysis"], "lmm")

    def test_expert_mode_changes_nothing(self):
        plain = self.client.post("/api/bayesian/correlation/", {"x": self.x, "y": self.y}, format="json").json()
        expert = self.client.post("/api/bayesian/correlation/", {"x": self.x, "y": self.y, "expert_mode": True}, format="json").json()
        self.assertEqual(plain, expert)
