"""A quantity that could not be computed is reported as not evaluated.

Each class below is one place where the code returned a number or a verdict for something it had
not computed: a standardized difference of 0 ("balanced"), a p-value of 1 ("no difference"), a
convergence that nobody checked, an interval of [1, 1] around a coefficient that does not exist.
"""

import numpy as np
import pandas as pd
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient
from scipy import stats

from core.meta_analysis import MetaAnalysisEngine, StudyData, run_meta_analysis
from core.missing_data_handler import MissingDataHandler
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


def _studies(rows):
    return [StudyData(str(i), f"S{i}", effect, se, subgroup=group) for i, (effect, se, group) in enumerate(rows)]


TWO_AND_ONE = [(0.9, 0.10, "A"), (1.1, 0.12, "A"), (1.0, 0.11, "A"), (-2.0, 0.10, "B")]
TWO_AND_TWO = [(0.9, 0.10, "A"), (1.1, 0.12, "A"), (0.2, 0.10, "B"), (0.3, 0.10, "B")]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class BetweenSubgroupTestTest(SimpleTestCase):
    """The test of whether the pooled effects of the subgroups differ."""

    TEST_FIELDS = ("q_between", "df_between", "p_between", "significant_difference")

    def setUp(self):
        self.engine = MetaAnalysisEngine()

    def test_one_subgroup_left_to_pool_is_no_test(self):
        result = self.engine.subgroup_analysis(_studies(TWO_AND_ONE))

        # It was Q = 0, df = 0, p = 1 and "significant_difference": false, with subgroup B at -2.0.
        for field in self.TEST_FIELDS:
            self.assertIsNone(result[field], field)
        self.assertEqual(result["not_evaluated"], "not evaluated: fewer than two subgroups with two or more studies")
        self.assertEqual(result["dropped_subgroups"], ["B"])
        self.assertEqual(sorted(result["subgroups"]), ["A"])

    def test_two_subgroups_are_tested_as_before(self):
        result = self.engine.subgroup_analysis(_studies(TWO_AND_TWO))

        pooled = [(result["subgroups"][g]["pooled_effect"], result["subgroups"][g]["pooled_se"]) for g in ("A", "B")]
        weights = [1 / se**2 for _, se in pooled]
        centre = sum(w * e for w, (e, _) in zip(weights, pooled)) / sum(weights)
        q = sum(w * (e - centre) ** 2 for w, (e, _) in zip(weights, pooled))
        self.assertAlmostEqual(result["q_between"], q, places=10)
        self.assertEqual(result["df_between"], 1)
        self.assertAlmostEqual(result["p_between"], stats.chi2.sf(q, 1), places=12)
        self.assertIs(result["significant_difference"], True)
        self.assertIsNone(result["not_evaluated"])
        self.assertEqual(result["dropped_subgroups"], [])

    def test_a_test_that_does_not_reject_says_so_with_a_boolean(self):
        same = [(1.0, 0.1, "A"), (1.02, 0.1, "A"), (1.01, 0.1, "B"), (0.99, 0.1, "B")]
        result = self.engine.subgroup_analysis(_studies(same))
        self.assertIs(result["significant_difference"], False)
        self.assertGreater(result["p_between"], 0.05)

    def test_a_subgroup_with_one_study_is_named_when_the_others_are_tested(self):
        result = self.engine.subgroup_analysis(_studies(TWO_AND_TWO + [(5.0, 0.1, "C")]))
        self.assertEqual(result["dropped_subgroups"], ["C"])
        self.assertEqual(result["df_between"], 1)
        self.assertIsNone(result["not_evaluated"])

    def test_a_statistic_that_is_not_a_number_is_no_verdict(self):
        zero_se = [(0.9, 0.0, "A"), (1.1, 0.0, "A"), (0.2, 0.1, "B"), (0.3, 0.1, "B")]
        result = self.engine.subgroup_analysis(_studies(zero_se))

        # It was Q = NaN, p = NaN and "significant_difference": false.
        for field in self.TEST_FIELDS:
            self.assertIsNone(result[field], field)
        self.assertIn("not a finite number", result["not_evaluated"])

    def test_the_main_analysis_carries_the_same_answer(self):
        rows = [{"study_name": f"S{i}", "effect_size": e, "standard_error": s, "subgroup": g}
                for i, (e, s, g) in enumerate(TWO_AND_ONE)]
        inside = run_meta_analysis(rows)["subgroup_analysis"]
        self.assertIsNone(inside["p_between"])
        self.assertIsNone(inside["significant_difference"])
        self.assertEqual(inside["dropped_subgroups"], ["B"])

    def test_the_endpoint_answers_with_nulls(self):
        rows = [{"study_name": f"S{i}", "effect_size": e, "standard_error": s, "subgroup": g}
                for i, (e, s, g) in enumerate(TWO_AND_ONE)]
        response = APIClient().post("/api/v1/meta-analysis/subgroup/", {"studies": rows}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertEqual([body[f] for f in self.TEST_FIELDS], [None, None, None, None])
        self.assertTrue(body["not_evaluated"].startswith("not evaluated: fewer than two subgroups"))
        self.assertEqual(body["dropped_subgroups"], ["B"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ImputationConvergenceTest(SimpleTestCase):
    """Multiple imputation by chained equations: nothing checks that the chain converged."""

    def setUp(self):
        rng = np.random.default_rng(3)
        self.table = pd.DataFrame(rng.normal(size=(30, 3)), columns=list("abc"))
        self.table.iloc[::4, 1] = np.nan

    def test_convergence_is_not_claimed(self):
        # One iteration cannot have been checked for convergence; "converged" was true all the same.
        for max_iter in (1, 10):
            with self.subTest(max_iter=max_iter):
                result = MissingDataHandler().mice_imputation(self.table, n_imputations=2, max_iter=max_iter)
                self.assertIsNone(result["converged"])
                self.assertTrue(result["convergence"].startswith("not evaluated: "))

    def test_the_imputations_are_still_returned(self):
        result = MissingDataHandler().mice_imputation(self.table, n_imputations=2, max_iter=2)
        self.assertEqual((result["n_imputations"], len(result["imputations"]), result["method"]), (2, 2, "MICE"))
        self.assertFalse(np.isnan(np.array(result["imputations"], dtype=float)).any())

    def test_the_endpoint_answers_with_null(self):
        rows = [[None if np.isnan(v) else float(v) for v in row] for row in self.table.values]
        response = APIClient().post("/api/v1/missing-data/multiple-imputation/",
                                    {"data": rows, "n_imputations": 2, "max_iter": 2}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertIsNone(results["converged"])
        self.assertIn("not evaluated", results["convergence"])
