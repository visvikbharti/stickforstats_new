"""A yes/no field of a request that says no is not read as a yes.

`request.data.get("save", False)` is true for the text "false": any text that is not empty counts as
yes. Four endpoints of the distributions module saved a result that the request said not to save, the
interval for the difference of two groups was computed as paired for a request that said
`"paired": "false"`, and the mediation endpoint ran its bootstrap for `"bootstrap": "false"`.
"""

import numpy as np
from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, APITestCase
from rest_framework.views import APIView

from core.utils.request_flags import read_optional_boolean
from probability_distributions.models import ApplicationSimulation, BinomialApproximation, DistributionProject

DISTRIBUTIONS = "/api/v1/probability-distributions/utilities/"
COMPARE = "/api/v1/confidence-intervals/calculate/compare/"
MESSAGE = '"save" must be true or false.'


class TheReaderTest(SimpleTestCase):
    @staticmethod
    def _request(data, fmt):
        request = APIRequestFactory().post("/", data, format=fmt)
        return APIView().initialize_request(request)

    def test_a_json_body_carries_a_boolean(self):
        for sent, expected in ((True, True), (False, False)):
            self.assertEqual(read_optional_boolean(self._request({"save": sent}, "json"), "save"), (expected, None))

    def test_a_form_carries_the_text_true_or_false(self):
        for sent, expected in (("true", True), ("false", False), ("False", False), ("TRUE", True)):
            request = self._request({"save": sent}, "multipart")
            self.assertIsInstance(request.data, QueryDict)
            self.assertEqual(read_optional_boolean(request, "save"), (expected, None))

    def test_a_field_that_is_absent_has_the_default(self):
        for fmt in ("json", "multipart"):
            request = self._request({"other": "x"}, fmt)
            self.assertEqual(read_optional_boolean(request, "save"), (False, None))
            self.assertEqual(read_optional_boolean(request, "save", default=True), (True, None))

    def test_anything_else_is_refused(self):
        for sent in ("false", "true", "", "0", "1", 0, 1, "no", "yes", None, [True], {"a": 1}):
            with self.subTest(json=sent):
                self.assertEqual(read_optional_boolean(self._request({"save": sent}, "json"), "save"), (None, MESSAGE))
        for sent in ("", "0", "1", "no", "yes", "on", "off", "null"):
            with self.subTest(form=sent):
                self.assertEqual(read_optional_boolean(self._request({"save": sent}, "multipart"), "save"), (None, MESSAGE))
        repeated = APIView().initialize_request(
            APIRequestFactory().post("/", "save=false&save=true", content_type="application/x-www-form-urlencoded"))
        self.assertEqual(read_optional_boolean(repeated, "save"), (None, MESSAGE))


@override_settings(RATE_LIMIT_ENABLED=False)
class SaveMeansSaveTest(APITestCase):
    """The four endpoints of the distributions module that can save their result into a project."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="saver@example.invalid", email="saver@example.invalid",
                                                         password="unused-pw-123")
        self.client.force_authenticate(self.user)
        self.project = DistributionProject.objects.create(user=self.user, name="p")
        self.requests = {
            "binomial_approximation": {"n": 40, "p": 0.1},
            "fit_distribution": {"data": [float(v) for v in np.linspace(1.0, 9.0, 30)], "distribution_types": ["NORMAL"]},
            "clinical_trial_simulation": {"treatment_effect": 0.5, "control_mean": 10.0, "control_sd": 2.0, "treatment_sd": 2.0,
                                          "n_control": 20, "n_treatment": 20, "n_simulations": 20, "seed": 1},
            "poisson_process": {"rate": 2.0, "time_period": 5.0, "num_simulations": 2, "seed": 1},
        }

    def _saved(self):
        return BinomialApproximation.objects.count() + ApplicationSimulation.objects.count() + self._fits()

    @staticmethod
    def _fits():
        from probability_distributions.models import DataSet

        return DataSet.objects.count()

    def _post(self, action, extra, fmt="json"):
        body = dict(self.requests[action], project_id=str(self.project.id), **extra)
        return self.client.post(f"{DISTRIBUTIONS}{action}/", body, format=fmt, HTTP_X_FORWARDED_PROTO="https")

    def test_no_means_no_in_a_json_body(self):
        for action in self.requests:
            with self.subTest(action=action):
                response = self._post(action, {"save": False})
                self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(self._saved(), 0)

    def test_the_text_false_in_a_json_body_is_refused_and_nothing_is_saved(self):
        # It was read as a yes: the result was saved.
        for action in self.requests:
            with self.subTest(action=action):
                response = self._post(action, {"save": "false"})
                self.assertEqual(response.status_code, 400, response.content[:300])
                self.assertEqual(response.json(), {"error": MESSAGE})
        self.assertEqual(self._saved(), 0)

    def test_the_text_false_in_a_form_means_no(self):
        # binomial_approximation and poisson_process take scalars only, so a form can carry them
        for action in ("binomial_approximation", "poisson_process"):
            with self.subTest(action=action):
                response = self._post(action, {"save": "false"}, fmt="multipart")
                self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(self._saved(), 0)

    def test_yes_saves(self):
        self.assertEqual(self._post("binomial_approximation", {"save": True}).status_code, 200)
        self.assertEqual(BinomialApproximation.objects.count(), 1)
        self.assertEqual(self._post("poisson_process", {"save": "true"}, fmt="multipart").status_code, 200)
        self.assertEqual(ApplicationSimulation.objects.count(), 1)

    def test_without_the_field_nothing_is_saved(self):
        for action in self.requests:
            with self.subTest(action=action):
                self.assertEqual(self._post(action, {}).status_code, 200)
        self.assertEqual(self._saved(), 0)


@override_settings(RATE_LIMIT_ENABLED=False)
class PairedMeansPairedTest(APITestCase):
    """The interval for the difference of two groups: `paired` and `equal_variance` pick the computation."""

    def setUp(self):
        rng = np.random.default_rng(4)
        self.first = [float(v) for v in rng.normal(10, 2, 12)]
        self.second = [float(v + 0.8 + e) for v, e in zip(self.first, rng.normal(0, 0.3, 12))]

    def _post(self, extra):
        body = {"group1": self.first, "group2": self.second, "confidence_level": 0.95, **extra}
        return self.client.post(COMPARE, body, format="json", HTTP_X_FORWARDED_PROTO="https")

    def test_the_two_computations_differ_on_these_data(self):
        independent, paired = self._post({"paired": False}).json(), self._post({"paired": True}).json()
        self.assertGreater(abs(independent["ci_lower"] - paired["ci_lower"]), 0.5)
        self.assertEqual(self._post({}).json()["ci_lower"], independent["ci_lower"])      # absent means not paired

    def test_the_text_false_is_refused_not_computed_as_paired(self):
        for field in ("paired", "equal_variance"):
            for sent in ("false", "true", 0, "no"):
                with self.subTest(field=field, sent=sent):
                    response = self._post({field: sent})
                    self.assertEqual(response.status_code, 400, response.content[:300])
                    self.assertEqual(response.json()["error"], f'"{field}" must be true or false.')
                    self.assertNotIn("ci_lower", response.json())

    def test_equal_variance_is_read(self):
        wide = [float(v) for v in np.random.default_rng(5).normal(10, 9, 30)]
        pooled = self.client.post(COMPARE, {"group1": self.first, "group2": wide, "equal_variance": True}, format="json",
                                  HTTP_X_FORWARDED_PROTO="https").json()
        welch = self.client.post(COMPARE, {"group1": self.first, "group2": wide, "equal_variance": False}, format="json",
                                 HTTP_X_FORWARDED_PROTO="https").json()
        self.assertNotEqual(pooled["ci_lower"], welch["ci_lower"])


@override_settings(RATE_LIMIT_ENABLED=False)
class TheBootstrapSwitchTest(APITestCase):
    """The mediation endpoint bootstraps unless it is told not to. It was told not to with the text "false",
    and bootstrapped."""

    URL = "/api/causal/mediation/baron-kenny/"

    def test_a_switch_that_cannot_be_read_is_refused_before_anything_runs(self):
        from unittest import mock

        self.client.force_authenticate(get_user_model().objects.create_user(
            username="mediator@example.invalid", email="mediator@example.invalid", password="unused-pw-123"))
        with mock.patch("core.services.causal.mediation.baron_kenny_mediation") as analysis:
            for sent in ("false", "true", 0, "no"):
                response = self.client.post(self.URL, {"bootstrap": sent, "data": {"x": [1, 2, 3]}, "treatment": "x",
                                                       "mediator": "m", "outcome": "y"},
                                            format="json", HTTP_X_FORWARDED_PROTO="https")
                self.assertEqual(response.status_code, 400, response.content[:300])
                self.assertEqual(response.json(), {"error": '"bootstrap" must be true or false.'})
            analysis.assert_not_called()
