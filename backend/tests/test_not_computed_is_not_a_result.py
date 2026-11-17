"""A quantity that could not be computed is reported as not evaluated.

Each class below is one place where the code returned a number or a verdict for something it had
not computed: a standardized difference of 0 ("balanced"), a p-value of 1 ("no difference"), a
convergence that nobody checked, an interval of [1, 1] around a coefficient that does not exist.
"""

import numpy as np
import pandas as pd
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from core.services.causal.propensity import _calculate_balance, estimate_propensity_scores


def _trial(seed=7, n=40):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"t": [1] * (n // 2) + [0] * (n // 2), "age": rng.normal(50, 10, n), "dose": rng.normal(5, 1, n)})


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class CovariateBalanceTest(SimpleTestCase):
    """The standardized difference of a covariate between the treated and the control group."""

    def test_a_covariate_with_two_usable_groups_is_computed_as_before(self):
        frame = _trial()
        treated, control = frame[frame.t == 1], frame[frame.t == 0]
        pooled = np.sqrt((treated.age.var(ddof=1) + control.age.var(ddof=1)) / 2)
        expected = (treated.age.mean() - control.age.mean()) / pooled

        age = _calculate_balance(frame, "t", ["age"])["age"]

        self.assertAlmostEqual(age["standardized_mean_diff"], expected, places=12)
        self.assertIs(age["balanced"], bool(abs(expected) < 0.1))
        self.assertNotIn("not_evaluated", age)

    def test_one_value_in_a_group_gives_no_difference_and_no_verdict(self):
        frame = _trial()
        frame.loc[1:19, "dose"] = np.nan          # one treated value of "dose" is left

        balance = _calculate_balance(frame, "t", ["age", "dose"])
        dose = balance["dose"]

        # It was 0.0 and True: a covariate nobody could compare was called balanced.
        self.assertIsNone(dose["standardized_mean_diff"])
        self.assertIsNone(dose["balanced"])
        self.assertIn("treated: 1 values, control: 20 values", dose["not_evaluated"])
        self.assertAlmostEqual(dose["treated_mean"], frame.dose[0])
        self.assertEqual(balance["_summary"]["not_evaluated_covariates"], ["dose"])
        self.assertEqual(balance["_summary"]["n_not_evaluated"], 1)
        self.assertNotIn("dose", balance["_summary"]["imbalanced_covariates"])

    def test_no_value_in_a_group_has_no_mean_either(self):
        frame = _trial()
        frame.loc[0:19, "dose"] = np.nan

        dose = _calculate_balance(frame, "t", ["dose"])["dose"]

        self.assertIsNone(dose["treated_mean"])
        self.assertIsNone(dose["standardized_mean_diff"])
        self.assertIsNone(dose["balanced"])
        self.assertIn("treated: 0 values", dose["not_evaluated"])

    def test_a_pooled_standard_deviation_of_zero_gives_no_difference(self):
        # Six distinct values so close together that their variance is 0 in floating point.
        frame = pd.DataFrame({"t": [1, 1, 1, 0, 0, 0], "x": [1e-200, 2e-200, 3e-200, 4e-200, 5e-200, 6e-200]})

        x = _calculate_balance(frame, "t", ["x"])["x"]

        self.assertEqual(x["type"], "continuous")
        self.assertIsNone(x["standardized_mean_diff"])
        self.assertIsNone(x["balanced"])

    def test_the_summary_counts_an_imbalanced_covariate_and_only_that(self):
        frame = _trial()
        frame["shifted"] = frame.age + 30 * frame.t
        summary = _calculate_balance(frame, "t", ["shifted"])["_summary"]
        self.assertEqual((summary["n_imbalanced"], summary["imbalanced_covariates"], summary["n_not_evaluated"]),
                         (1, ["shifted"], 0))

    def test_a_covariate_that_raised_is_not_counted_as_balanced(self):
        frame = _trial()
        summary = _calculate_balance(frame, "t", ["age", "no_such_column"])["_summary"]
        self.assertEqual(summary["not_evaluated_covariates"], ["no_such_column"])

    def test_the_estimation_carries_the_balance_table(self):
        frame = _trial()
        result = estimate_propensity_scores(frame, "t", ["age", "dose"])
        self.assertEqual(result.balance_before["_summary"]["n_not_evaluated"], 0)
        self.assertEqual(set(result.balance_before) - {"_summary"}, {"age", "dose"})

    def test_the_endpoint_answers_with_nulls(self):
        frame = _trial()
        dose = [None if 1 <= i <= 19 else float(v) for i, v in enumerate(frame.dose)]    # one treated value is left
        body = {"data": {"t": frame.t.tolist(), "age": frame.age.tolist(), "dose": dose},
                "treatment": "t", "covariates": ["age", "dose"]}

        response = APIClient().post("/api/v1/core/causal/propensity/", body, format="json")

        self.assertEqual(response.status_code, 200, response.content[:300])
        balance = response.json()["results"]["balance_before"]
        self.assertIsNone(balance["dose"]["standardized_mean_diff"])
        self.assertIsNone(balance["dose"]["balanced"])
        self.assertTrue(balance["dose"]["not_evaluated"].startswith("not evaluated: "))
        self.assertEqual(balance["_summary"]["not_evaluated_covariates"], ["dose"])
        self.assertIsInstance(balance["age"]["standardized_mean_diff"], float)
