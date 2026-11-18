"""A quantity that could not be computed is reported as not evaluated.

Each class below is one place where the code returned a number or a verdict for something it had
not computed: a standardized difference of 0 ("balanced"), a p-value of 1 ("no difference"), a
convergence that nobody checked, an interval of [1, 1] around a coefficient that does not exist.
"""

import json
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import SimpleTestCase, override_settings
from lifelines.statistics import logrank_test, multivariate_logrank_test
from rest_framework.test import APIClient
from scipy import stats

from core.meta_analysis import MetaAnalysisEngine, StudyData, run_meta_analysis
from core.missing_data_handler import MissingDataHandler
from core.services.analytics.survival.survival_service import SurvivalService
from core.services.causal.matching import assess_balance, estimate_effect_matched
from core.services.causal.propensity import _calculate_balance, estimate_propensity_scores
from core.services.mixed_models import fit_linear_mixed_model
from core.services.mixed_models.icc import calculate_icc
from core.services.mixed_models.model_comparison import compare_models, likelihood_ratio_test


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


QUIET = pd.DataFrame({"time": [5, 6, 7, 8, 5, 6, 7, 9], "event": [0] * 8, "arm": ["a"] * 4 + ["b"] * 4})
BUSY = QUIET.assign(time=[5, 6, 7, 8, 1, 2, 3, 9], event=[1, 1, 0, 1, 1, 1, 1, 0])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class LogRankWithoutEventsTest(SimpleTestCase):
    """The log-rank test that compares the survival curves of two groups."""

    def setUp(self):
        self.service = SurvivalService()

    def test_no_event_in_either_group_is_no_test(self):
        result = self.service._perform_logrank_test_two_groups(QUIET, "time", "event", "arm")

        # It was statistic 0, p = 1, "is_significant": false, "not significantly different".
        for field in ("test_statistic", "p_value", "is_significant"):
            self.assertIsNone(result[field], field)
        self.assertEqual(result["not_evaluated"], "not evaluated: no events")
        self.assertNotIn("significantly", result["interpretation"])
        self.assertIn("between groups", result["interpretation"])
        self.assertEqual(result["groups_compared"], ["a", "b"])

    def test_a_test_with_events_is_the_library_s_own(self):
        first, second = BUSY[BUSY.arm == "a"], BUSY[BUSY.arm == "b"]
        expected = logrank_test(first.time, second.time, first.event, second.event)

        result = self.service._perform_logrank_test_two_groups(BUSY, "time", "event", "arm")

        self.assertEqual(result["test_statistic"], float(expected.test_statistic))
        self.assertEqual(result["p_value"], float(expected.p_value))
        self.assertIs(result["is_significant"], bool(expected.p_value < 0.05))
        self.assertNotIn("not_evaluated", result)
        self.assertIn(f"(p = {expected.p_value:.4f})", result["interpretation"])

    def test_a_significant_difference_is_still_reported(self):
        apart = pd.DataFrame({"time": list(range(1, 11)) + list(range(30, 40)), "event": [1] * 20, "arm": ["a"] * 10 + ["b"] * 10})
        result = self.service._perform_logrank_test_two_groups(apart, "time", "event", "arm")
        self.assertIs(result["is_significant"], True)
        self.assertIn("are significantly different between groups", result["interpretation"])

    def test_events_in_one_group_only_are_enough_for_a_test(self):
        one_sided = QUIET.assign(event=[1, 1, 1, 1, 0, 0, 0, 0])
        result = self.service._perform_logrank_test_two_groups(one_sided, "time", "event", "arm")
        self.assertIsInstance(result["p_value"], float)
        self.assertNotIn("not_evaluated", result)

    def test_a_statistic_that_is_not_a_number_is_no_verdict(self):
        class NotANumber:
            test_statistic, p_value = float("nan"), float("nan")

        result = SurvivalService._logrank_result("Log-Rank Test", ["a", "b"], NotANumber(), 1, n_events=3, where="between groups")
        self.assertIsNone(result["is_significant"])
        self.assertIsNone(result["p_value"])
        self.assertEqual(result["not_evaluated"], "not evaluated: the test statistic is not a finite number")

    def test_the_whole_analysis_says_that_the_curves_were_not_compared(self):
        whole = self.service.kaplan_meier_analysis(QUIET, "time", "event", group_col="arm")
        self.assertIsNone(whole["logrank_test"]["is_significant"])
        self.assertIn("the log-rank test was not evaluated (no events)", whole["interpretation"])
        self.assertNotIn("significantly different", whole["interpretation"])

    def test_the_endpoint_answers_with_nulls(self):
        body = {"data": QUIET.values.tolist(), "column_names": ["time", "event", "arm"],
                "duration_col": "time", "event_col": "event", "group_col": "arm"}
        response = APIClient().post("/api/v1/survival/kaplan-meier/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        test = response.json()["results"]["logrank_test"]
        self.assertEqual((test["test_statistic"], test["p_value"], test["is_significant"]), (None, None, None))
        self.assertEqual(test["not_evaluated"], "not evaluated: no events")


THREE_ARMS = pd.DataFrame({
    "time": [5, 6, 7, 8, 1, 2, 3, 9, 4, 6, 8, 9],
    "event": [1, 1, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1],
    "arm": ["a"] * 4 + ["b"] * 4 + ["c"] * 4,
})


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class LogRankForThreeOrMoreGroupsTest(SimpleTestCase):
    """The log-rank test across three or more groups. Its call to the library named a parameter
    the library does not have, so it raised on every request."""

    def setUp(self):
        self.service = SurvivalService()

    def test_it_runs_and_is_the_library_s_own(self):
        expected = multivariate_logrank_test(THREE_ARMS.time, THREE_ARMS.arm, THREE_ARMS.event)

        result = self.service._perform_logrank_test_multi_groups(THREE_ARMS, "time", "event", "arm")

        self.assertEqual(result["test_statistic"], float(expected.test_statistic))
        self.assertEqual(result["p_value"], float(expected.p_value))
        self.assertEqual(result["degrees_of_freedom"], 2)
        self.assertEqual(result["groups_compared"], ["a", "b", "c"])
        self.assertIs(result["is_significant"], bool(expected.p_value < 0.05))
        self.assertIn("across the 3 groups", result["interpretation"])

    def test_no_event_in_any_group_is_no_test(self):
        result = self.service._perform_logrank_test_multi_groups(THREE_ARMS.assign(event=0), "time", "event", "arm")
        self.assertEqual((result["test_statistic"], result["p_value"], result["is_significant"]), (None, None, None))
        self.assertEqual(result["not_evaluated"], "not evaluated: no events")
        self.assertNotIn("significantly", result["interpretation"])

    def test_the_endpoint_answers_for_three_groups(self):
        body = {"data": THREE_ARMS.values.tolist(), "column_names": ["time", "event", "arm"],
                "duration_col": "time", "event_col": "event", "group_col": "arm"}
        response = APIClient().post("/api/v1/survival/kaplan-meier/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertEqual(results["logrank_test"]["test_name"], "Multivariate Log-Rank Test")
        self.assertEqual(sorted(results["groups"]), ["a", "b", "c"])
        self.assertIsInstance(results["logrank_test"]["p_value"], float)

    def test_the_endpoint_s_numbers_for_three_groups_are_the_library_s(self):
        # the library called directly on the same three arms, with nothing of this platform in between
        expected = multivariate_logrank_test(THREE_ARMS["time"], THREE_ARMS["arm"], event_observed=THREE_ARMS["event"])
        body = {"data": THREE_ARMS.values.tolist(), "column_names": ["time", "event", "arm"],
                "duration_col": "time", "event_col": "event", "group_col": "arm"}
        test = APIClient().post("/api/v1/survival/kaplan-meier/", body, format="json").json()["results"]["logrank_test"]
        self.assertAlmostEqual(test["test_statistic"], float(expected.test_statistic), places=10)
        self.assertAlmostEqual(test["p_value"], float(expected.p_value), places=12)
        self.assertEqual(test["degrees_of_freedom"], 2)
        self.assertIs(test["is_significant"], bool(expected.p_value < 0.05))
        # and it is not the test of two of the arms
        two = logrank_test(THREE_ARMS.time[:4], THREE_ARMS.time[4:8], THREE_ARMS.event[:4], THREE_ARMS.event[4:8])
        self.assertNotAlmostEqual(test["test_statistic"], float(two.test_statistic), places=3)


def _ratings(seed=11, subjects=8, raters=3):
    rng = np.random.default_rng(seed)
    return rng.normal(5, 1, (subjects, 1)) + rng.normal(0, 0.4, (subjects, raters))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class IccOnIncompleteRatingsTest(SimpleTestCase):
    """The intraclass correlation coefficient of a subjects-by-raters table."""

    NUMBERS = ("icc_value", "ci_lower", "ci_upper", "f_value", "p_value", "df_between", "df_within",
               "variance_between", "variance_within", "variance_total", "design_effect", "effective_sample_size")

    def assert_not_evaluated(self, result, reason):
        for field in self.NUMBERS:
            self.assertIsNone(getattr(result, field), field)
        self.assertIn(reason, result.not_evaluated)
        self.assertTrue(result.not_evaluated.startswith("not evaluated: "))
        self.assertEqual(result.interpretation_label, "not_evaluated")
        self.assertTrue(result.interpretation.startswith("Not evaluated: "))

    def test_a_complete_table_is_computed_as_before(self):
        table = _ratings()
        n, k = table.shape
        between = k * np.sum((table.mean(axis=1) - table.mean()) ** 2) / (n - 1)
        within = np.sum((table - table.mean(axis=1, keepdims=True)) ** 2) / (n * (k - 1))

        result = calculate_icc(table, icc_type="ICC(1,1)")

        self.assertAlmostEqual(result.icc_value, (between - within) / (between + (k - 1) * within), places=12)
        self.assertAlmostEqual(result.f_value, between / within, places=10)
        self.assertAlmostEqual(result.p_value, stats.f.sf(between / within, n - 1, n * (k - 1)), places=14)
        self.assertIsInstance(result.ci_lower, float)
        self.assertIsInstance(result.ci_upper, float)
        self.assertLess(result.ci_lower, result.ci_upper)
        self.assertIsNone(result.not_evaluated)
        self.assertEqual((result.n_subjects, result.n_raters), (8, 3))

    def test_one_missing_rating_gives_no_coefficient_and_no_interval(self):
        table = _ratings()
        table[2, 1] = np.nan

        for icc_type in ("ICC(1,1)", "ICC(2,1)", "ICC(3,1)", "ICC(1,k)", "ICC(2,k)", "ICC(3,k)"):
            with self.subTest(icc_type=icc_type):
                result = calculate_icc(table, icc_type=icc_type)
                # It was a coefficient of NaN inside an interval of [1, 1].
                self.assert_not_evaluated(result, "1 of the 24 ratings are missing or not numbers")
                self.assertEqual((result.n_subjects, result.n_raters, result.icc_type), (8, 3, icc_type))

    def test_an_empty_cell_or_a_word_is_a_missing_rating(self):
        for gap in ("", "n/a", None):
            with self.subTest(gap=gap):
                table = _ratings().astype(object)
                table[0, 0] = gap
                table[5, 2] = gap
                self.assert_not_evaluated(calculate_icc(table), "2 of the 24 ratings are missing or not numbers")

    def test_ratings_that_do_not_vary_have_no_coefficient(self):
        self.assert_not_evaluated(calculate_icc(np.full((6, 3), 4.0)), "they do not vary")

    def test_one_rater_or_one_subject_is_not_enough(self):
        self.assert_not_evaluated(calculate_icc(_ratings(raters=1)), "two or more subjects and two or more raters (8 and 1 given)")
        self.assert_not_evaluated(calculate_icc(_ratings(subjects=1)), "two or more subjects and two or more raters (1 and 3 given)")

    def test_perfect_agreement_has_a_coefficient_of_one_and_no_interval(self):
        table = np.repeat(np.arange(1.0, 7.0)[:, None], 3, axis=1)

        result = calculate_icc(table, icc_type="ICC(1,1)")

        self.assertEqual(result.icc_value, 1.0)
        # The F statistic is infinite, so the interval's formula gives no number. It was [1, 1].
        self.assertIsNone(result.ci_lower)
        self.assertIsNone(result.ci_upper)
        self.assertIsNone(result.not_evaluated)

    def test_the_dictionary_form_carries_the_nulls(self):
        table = _ratings()
        table[2, 1] = np.nan
        as_dict = calculate_icc(table).to_dict()
        self.assertIsNone(as_dict["icc_value"])
        self.assertEqual(as_dict["confidence_interval"], {"lower": None, "upper": None, "level": 0.95})
        self.assertIsNone(as_dict["f_test"]["p_value"])
        self.assertTrue(as_dict["not_evaluated"].startswith("not evaluated: 1 of the 24"))
        complete = calculate_icc(_ratings()).to_dict()
        self.assertIsInstance(complete["icc_value"], float)
        self.assertIsNone(complete["not_evaluated"])

    def _post(self, columns):
        return APIClient().post("/api/v1/core/mixed/icc/", {"data": columns, "icc_type": "ICC(2,1)"}, format="json")

    def test_the_endpoint_answers_with_nulls_for_a_missing_rating(self):
        table = _ratings()
        for gap in (None, ""):
            with self.subTest(gap=gap):
                columns = {f"rater{j}": [float(v) for v in table[:, j]] for j in range(3)}
                columns["rater1"][2] = gap
                response = self._post(columns)
                self.assertEqual(response.status_code, 200, response.content[:300])
                results = response.json()["results"]
                self.assertEqual([results[f] for f in ("icc_value", "ci_lower", "ci_upper", "p_value")], [None] * 4)
                self.assertIn("1 of the 24 ratings are missing or not numbers", results["not_evaluated"])

    def test_the_endpoint_answers_with_numbers_for_a_complete_table(self):
        table = _ratings()
        response = self._post({f"rater{j}": [float(v) for v in table[:, j]] for j in range(3)})
        results = response.json()["results"]
        self.assertAlmostEqual(results["icc_value"], calculate_icc(table, icc_type="ICC(2,1)").icc_value, places=12)
        self.assertIsNone(results["not_evaluated"])
        self.assertIsInstance(results["ci_lower"], float)


def _matched(n=12, seed=7):
    """Treated and control units with a covariate that varies (age), one that is constant in each group at
    another value (site), and one that is the same constant everywhere (batch)."""
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"t": [1] * n + [0] * n, "age": rng.normal(50, 8, 2 * n), "site": [2.0] * n + [1.0] * n,
                         "batch": [3.0] * (2 * n), "y": rng.normal(10, 2, 2 * n)})


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheBalanceTableAfterMatchingTest(SimpleTestCase):
    """The standardized difference of a covariate is its difference in means over a pooled standard deviation.
    Without that standard deviation it is not a number."""

    REASON = ("not evaluated: the standardized difference needs two or more values of the covariate in each group and "
              "some variation within them (treated: 12 values, control: 12 values)")

    def test_a_covariate_without_spread_has_no_standardized_difference(self):
        balance = assess_balance(_matched(), "t", ["age", "site", "batch"])
        # "site" was infinite, which a JSON response cannot hold; "batch" was 0 and "balanced".
        for name, means in (("site", (2.0, 1.0)), ("batch", (3.0, 3.0))):
            with self.subTest(covariate=name):
                row = balance[name]
                self.assertEqual((row["standardized_mean_diff"], row["abs_smd"], row["balanced"]), (None, None, None))
                self.assertEqual(row["not_evaluated"], self.REASON)
                self.assertEqual((row["treated_mean"], row["control_mean"]), means)
        json.dumps(balance, allow_nan=False)

    def test_a_covariate_with_spread_keeps_its_numbers(self):
        frame = _matched()
        row = assess_balance(frame, "t", ["age", "site"])["age"]
        treated, control = frame.age[:12].to_numpy(), frame.age[12:].to_numpy()
        expected = (treated.mean() - control.mean()) / np.sqrt((treated.var(ddof=1) + control.var(ddof=1)) / 2)
        self.assertAlmostEqual(row["standardized_mean_diff"], expected, places=12)
        self.assertAlmostEqual(row["abs_smd"], abs(expected), places=12)
        self.assertIs(row["balanced"], bool(abs(expected) < 0.1))
        self.assertNotIn("not_evaluated", row)

    def test_one_unit_in_a_group_is_not_enough(self):
        single = pd.DataFrame({"t": [1, 0, 0, 0], "age": [40.0, 50.0, 52.0, 47.0]})
        row = assess_balance(single, "t", ["age"])["age"]
        self.assertIsNone(row["standardized_mean_diff"])          # it was infinite
        self.assertIn("(treated: 1 values, control: 3 values)", row["not_evaluated"])

    def test_the_summary_counts_what_was_computed_and_lists_what_was_not(self):
        summary = assess_balance(_matched(), "t", ["age", "site", "batch", "no_such_column"])["_summary"]
        age = assess_balance(_matched(), "t", ["age"])["age"]["abs_smd"]
        self.assertEqual((summary["n_covariates"], summary["n_balanced"], summary["n_imbalanced"]), (4, 0, 1))
        self.assertEqual(summary["imbalanced_covariates"], ["age"])
        self.assertEqual((summary["max_smd"], summary["mean_smd"]), (age, age))          # they were infinite
        self.assertEqual(summary["n_not_evaluated"], 3)
        self.assertEqual(summary["not_evaluated_covariates"], ["site", "batch", "no_such_column"])

    def test_a_balanced_covariate_is_counted_as_balanced(self):
        frame = _matched()
        frame["level"] = np.tile(np.arange(12.0), 2)             # the same values in both groups
        summary = assess_balance(frame, "t", ["level", "site"])["_summary"]
        self.assertEqual((summary["n_balanced"], summary["n_imbalanced"], summary["max_smd"]), (1, 0, 0.0))
        self.assertEqual(summary["not_evaluated_covariates"], ["site"])

    def test_the_matching_route_answers_with_the_reason(self):
        frame = _matched()
        body = {"data": {c: [float(v) for v in frame[c]] for c in ("t", "age", "batch", "y")},
                "treatment": "t", "outcome": "y", "covariates": ["age", "batch"]}
        response = APIClient().post("/api/v1/core/causal/match/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        balance = response.json()["results"]["balance_after"]
        self.assertGreater(response.json()["results"]["match_quality"]["n_pairs"], 0)
        self.assertEqual((balance["batch"]["standardized_mean_diff"], balance["batch"]["balanced"]), (None, None))
        self.assertTrue(balance["batch"]["not_evaluated"].startswith("not evaluated: the standardized difference needs"))
        self.assertEqual(balance["_summary"]["not_evaluated_covariates"], ["batch"])
        self.assertIsInstance(balance["age"]["standardized_mean_diff"], float)


class TheEffectOfMatchedUnitsTest(SimpleTestCase):
    """The test of the effect divides it by its standard error."""

    def test_identical_outcomes_in_each_group_give_no_test(self):
        frame = pd.DataFrame({"t": [1] * 5 + [0] * 5, "y": [12.0] * 5 + [10.0] * 5})
        result = estimate_effect_matched(frame, "t", "y")
        # It was t = infinity and p = 0.
        self.assertEqual((result["effect"], result["se"]), (2.0, 0.0))
        self.assertEqual((result["t_statistic"], result["p_value"], result["ci_lower"], result["ci_upper"]), (None, None, None, None))
        self.assertEqual(result["not_evaluated"], "not evaluated: the standard error of the effect is zero or could not be computed")
        json.dumps(result, allow_nan=False)

    def test_one_unit_in_a_group_gives_no_test(self):
        frame = pd.DataFrame({"t": [1, 0, 0, 0], "y": [12.0, 10.0, 11.0, 9.5]})
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            result = estimate_effect_matched(frame, "t", "y")
        self.assertEqual((result["se"], result["t_statistic"], result["p_value"]), (None, None, None))
        self.assertIn("could not be computed", result["not_evaluated"])
        json.dumps(result, allow_nan=False)

    def test_an_effect_with_a_standard_error_is_tested_as_before(self):
        frame = _matched()
        result = estimate_effect_matched(frame, "t", "y")
        treated, control = frame.y[:12].to_numpy(), frame.y[12:].to_numpy()
        se = np.sqrt(treated.var(ddof=1) / 12 + control.var(ddof=1) / 12)
        self.assertAlmostEqual(result["t_statistic"], (treated.mean() - control.mean()) / se, places=12)
        self.assertAlmostEqual(result["p_value"], 2 * stats.t.sf(abs(result["t_statistic"]), 22), places=12)
        self.assertIsNone(result["not_evaluated"])
        self.assertLess(result["ci_lower"], result["effect"])


def _icc_tables():
    """Five tables of ratings: raters who agree, Shrout and Fleiss's own table, raters with different levels,
    raters closer than chance (their mean square is below the error mean square), and no reliability at all."""
    first = np.random.default_rng(11)
    agree = first.normal(5, 1, (8, 1)) + first.normal(0, 0.4, (8, 3)) + np.array([0.0, 0.3, -0.2])
    shrout_fleiss = np.array([[9, 2, 5, 8], [6, 1, 3, 2], [8, 4, 6, 8], [7, 1, 2, 6], [10, 5, 6, 9], [6, 2, 4, 7]], dtype=float)
    third = np.random.default_rng(20261118)
    levels = third.normal(50, 6, (20, 1)) + third.normal(0, 3, (1, 5)) + third.normal(0, 7, (20, 5))
    fourth = np.random.default_rng(1)
    closer = fourth.normal(10, 2, (12, 1)) + fourth.normal(0, 1.5, (12, 4))
    closer = closer - closer.mean(axis=0) * 0.97
    fifth = np.random.default_rng(3)
    none = fifth.normal(0, 1, (10, 3))
    return {"agree": agree, "shrout_fleiss": shrout_fleiss, "levels": levels, "closer": closer, "none": none}


def _icc_by_the_formulas(x, level=0.95):
    """Coefficient and interval of each form as Shrout and Fleiss (1979) and McGraw and Wong (1996) give them,
    written out from the mean squares, with nothing set to zero. Returns ({form: (coefficient, lower, upper)}, mean squares)."""
    n, k = x.shape
    grand = x.mean()
    subjects = k * np.sum((x.mean(axis=1) - grand) ** 2) / (n - 1)
    raters = n * np.sum((x.mean(axis=0) - grand) ** 2) / (k - 1)
    within = np.sum((x - x.mean(axis=1, keepdims=True)) ** 2) / (n * (k - 1))
    error = (np.sum((x - grand) ** 2) - (n - 1) * subjects - (k - 1) * raters) / ((n - 1) * (k - 1))
    a = 1 - level
    out = {}
    low, high = (subjects / within) / stats.f.ppf(1 - a / 2, n - 1, n * (k - 1)), (subjects / within) * stats.f.ppf(1 - a / 2, n * (k - 1), n - 1)
    out["ICC(1,1)"] = ((subjects - within) / (subjects + (k - 1) * within), (low - 1) / (low + k - 1), (high - 1) / (high + k - 1))
    out["ICC(1,k)"] = ((subjects - within) / subjects, 1 - 1 / low, 1 - 1 / high)
    low, high = ((subjects / error) / stats.f.ppf(1 - a / 2, n - 1, (n - 1) * (k - 1)),
                 (subjects / error) * stats.f.ppf(1 - a / 2, (n - 1) * (k - 1), n - 1))
    out["ICC(3,1)"] = ((subjects - error) / (subjects + (k - 1) * error), (low - 1) / (low + k - 1), (high - 1) / (high + k - 1))
    out["ICC(3,k)"] = ((subjects - error) / subjects, 1 - 1 / low, 1 - 1 / high)
    rho = (subjects - error) / (subjects + (k - 1) * error + k * (raters - error) / n)
    fj = raters / error
    b = n * (1 + (k - 1) * rho) - k * rho
    v = (k - 1) * (n - 1) * (k * rho * fj + b) ** 2 / ((n - 1) * k ** 2 * rho ** 2 * fj ** 2 + b ** 2)
    fu, fl = stats.f.ppf(1 - a / 2, n - 1, v), stats.f.ppf(1 - a / 2, v, n - 1)
    lower = n * (subjects - fu * error) / (fu * (k * raters + (k * n - k - n) * error) + n * subjects)
    upper = n * (fl * subjects - error) / (k * raters + (k * n - k - n) * error + n * fl * subjects)
    out["ICC(2,1)"] = (rho, lower, upper)
    out["ICC(2,k)"] = ((subjects - error) / (subjects + (raters - error) / n), lower * k / (1 + lower * (k - 1)), upper * k / (1 + upper * (k - 1)))
    return out, {"subjects": subjects, "raters": raters, "error": error, "within": within}


class EachIccFormHasItsOwnIntervalTest(SimpleTestCase):
    """Six forms of the coefficient, six intervals. All six were printed with the single-measures interval of the
    one-way or of the mixed model: an average-measures coefficient of 0.95 with [0.62, 0.97], and on Shrout and
    Fleiss's own table ICC(2,1) = 0.29 with [0.34, 0.95], an interval that does not contain it."""

    FORMS = {"ICC(1,1)": "ICC1", "ICC(2,1)": "ICC2", "ICC(3,1)": "ICC3", "ICC(1,k)": "ICC1k", "ICC(2,k)": "ICC2k", "ICC(3,k)": "ICC3k"}

    def test_the_tables_are_what_their_names_say(self):
        tables = _icc_tables()
        squares = {name: _icc_by_the_formulas(x)[1] for name, x in tables.items()}
        self.assertEqual([tables[name].shape for name in ("agree", "shrout_fleiss", "levels", "closer", "none")],
                         [(8, 3), (6, 4), (20, 5), (12, 4), (10, 3)])
        self.assertLess(squares["closer"]["raters"], squares["closer"]["error"])
        self.assertLess(squares["none"]["subjects"], squares["none"]["error"])
        self.assertGreater(squares["levels"]["raters"], 10 * squares["levels"]["error"])

    def test_the_published_coefficients_of_shrout_and_fleiss_s_table(self):
        published = {"ICC(1,1)": 0.17, "ICC(2,1)": 0.29, "ICC(3,1)": 0.71, "ICC(1,k)": 0.44, "ICC(2,k)": 0.62, "ICC(3,k)": 0.91}
        table = _icc_tables()["shrout_fleiss"]
        for form, value in published.items():
            with self.subTest(form=form):
                self.assertEqual(round(calculate_icc(table, icc_type=form).icc_value, 2), value)

    def test_every_interval_is_the_one_of_its_form(self):
        for name, table in _icc_tables().items():
            expected, _ = _icc_by_the_formulas(table)
            for form in self.FORMS:
                with self.subTest(table=name, form=form):
                    result = calculate_icc(table, icc_type=form)
                    self.assertAlmostEqual(result.ci_lower, expected[form][1], places=10)
                    self.assertAlmostEqual(result.ci_upper, expected[form][2], places=10)

    def test_the_intervals_are_pingouin_s_to_the_two_decimals_it_prints(self):
        import pingouin

        for name, table in _icc_tables().items():
            n, k = table.shape
            long = pd.DataFrame({"subject": np.repeat(np.arange(n), k), "rater": np.tile(np.arange(k), n), "rating": table.ravel()})
            theirs = pingouin.intraclass_corr(data=long, targets="subject", raters="rater", ratings="rating").set_index("Type")
            for form, their_name in self.FORMS.items():
                with self.subTest(table=name, form=form):
                    result = calculate_icc(table, icc_type=form)
                    lower, upper = (float(v) for v in theirs.loc[their_name, "CI95%"])
                    self.assertLessEqual(abs(result.ci_lower - lower), 0.005 + 1e-9)
                    self.assertLessEqual(abs(result.ci_upper - upper), 0.005 + 1e-9)

    def test_a_coefficient_lies_inside_its_interval(self):
        for name in ("shrout_fleiss", "levels"):       # no variance component is negative in these two
            for form in self.FORMS:
                with self.subTest(table=name, form=form):
                    result = calculate_icc(_icc_tables()[name], icc_type=form)
                    self.assertLess(result.ci_lower, result.icc_value)
                    self.assertLess(result.icc_value, result.ci_upper)

    def test_an_average_measures_interval_is_not_the_single_measures_one(self):
        table = _icc_tables()["agree"]
        for single, average in (("ICC(1,1)", "ICC(1,k)"), ("ICC(2,1)", "ICC(2,k)"), ("ICC(3,1)", "ICC(3,k)")):
            one, mean = calculate_icc(table, icc_type=single), calculate_icc(table, icc_type=average)
            self.assertGreater(mean.ci_lower, one.ci_lower + 0.1, average)
            self.assertGreater(mean.ci_upper, one.ci_upper, average)

    def test_the_two_way_random_interval_is_not_the_mixed_model_s(self):
        # raters with very different levels: absolute agreement is far below consistency
        table = _icc_tables()["shrout_fleiss"]
        random, mixed = calculate_icc(table, icc_type="ICC(2,1)"), calculate_icc(table, icc_type="ICC(3,1)")
        self.assertLess(random.ci_lower, mixed.ci_lower - 0.2)
        self.assertLess(random.ci_upper, mixed.ci_upper - 0.1)

    def test_what_is_set_to_zero_is_the_coefficient_and_not_the_interval(self):
        table = _icc_tables()["none"]
        expected, _ = _icc_by_the_formulas(table)
        for form in self.FORMS:
            with self.subTest(form=form):
                result = calculate_icc(table, icc_type=form)
                self.assertLess(expected[form][0], 0.0)                  # the formula's coefficient is negative
                self.assertEqual(result.icc_value, 0.0)                  # the one returned here is zero
                self.assertLess(result.ci_lower, 0.0)                    # the interval is the formula's
                self.assertAlmostEqual(result.ci_lower, expected[form][1], places=10)

    def test_a_bound_below_minus_one_is_reported_as_computed(self):
        result = calculate_icc(_icc_tables()["none"], icc_type="ICC(1,k)")
        self.assertLess(result.ci_lower, -2.0)
        self.assertEqual(result.to_dict()["confidence_interval"]["lower"], round(result.ci_lower, 4))

    def test_raters_closer_than_chance(self):
        # their variance is estimated as negative and set to zero: ICC(2,.) is then ICC(3,.), and
        # differs from the coefficient of Shrout and Fleiss's formula
        table = _icc_tables()["closer"]
        expected, _ = _icc_by_the_formulas(table)
        for random, mixed in (("ICC(2,1)", "ICC(3,1)"), ("ICC(2,k)", "ICC(3,k)")):
            got = calculate_icc(table, icc_type=random)
            self.assertAlmostEqual(got.icc_value, calculate_icc(table, icc_type=mixed).icc_value, places=12)
            self.assertGreater(expected[random][0] - got.icc_value, 0.005)
            self.assertAlmostEqual(got.ci_lower, expected[random][1], places=10)

    def test_another_confidence_level(self):
        table = _icc_tables()["levels"]
        expected, _ = _icc_by_the_formulas(table, level=0.90)
        for form in self.FORMS:
            result = calculate_icc(table, icc_type=form, confidence_level=0.90)
            self.assertAlmostEqual(result.ci_lower, expected[form][1], places=10)
            self.assertAlmostEqual(result.ci_upper, expected[form][2], places=10)

    def test_the_endpoint_returns_the_interval_of_the_form_asked_for(self):
        table = _icc_tables()["shrout_fleiss"]
        expected, _ = _icc_by_the_formulas(table)
        columns = {f"rater{j}": [float(v) for v in table[:, j]] for j in range(table.shape[1])}
        for form in self.FORMS:
            with self.subTest(form=form):
                response = APIClient().post("/api/v1/core/mixed/icc/", {"data": columns, "icc_type": form}, format="json")
                self.assertEqual(response.status_code, 200, response.content[:300])
                results = response.json()["results"]
                self.assertAlmostEqual(results["ci_lower"], expected[form][1], places=3)
                self.assertAlmostEqual(results["ci_upper"], expected[form][2], places=3)


def _clustered(seed=5, groups=12, per_group=6):
    """Rows in groups, with a group-level intercept and a group-level slope of x."""
    rng = np.random.default_rng(seed)
    g = np.repeat(np.arange(groups), per_group)
    x = rng.normal(size=groups * per_group)
    slope = 0.6 + rng.normal(0, 0.7, groups)[g]
    y = 1.0 + slope * x + rng.normal(0, 0.8, groups)[g] + rng.normal(0, 0.5, groups * per_group)
    return pd.DataFrame({"y": y, "x": x, "z": rng.normal(size=groups * per_group), "g": g})


def _columns(frame, *names):
    return {name: frame[name].tolist() for name in names}


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheFitEndpointAnswersTest(SimpleTestCase):
    """POST /api/v1/core/mixed/lmm/fit/ failed on every request: the response could not be
    written as JSON, because it walked into the fitted model the result object keeps."""

    URL = "/api/v1/core/mixed/lmm/fit/"

    def setUp(self):
        self.frame = _clustered()
        self.body = {"data": _columns(self.frame, "y", "x", "g"), "outcome": "y", "fixed_effects": ["x"], "grouping_var": "g"}

    def test_a_fit_is_returned(self):
        response = APIClient().post(self.URL, self.body, format="json")

        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        direct = fit_linear_mixed_model(self.frame[["y", "x", "g"]], "y", ["x"], "g")
        self.assertEqual(sorted(results["fixed_effects"]), ["Intercept", "x"])
        self.assertAlmostEqual(results["fixed_effects"]["x"]["estimate"], direct.fixed_effects["x"]["estimate"], places=10)
        self.assertAlmostEqual(results["random_effects_variance"]["Intercept"], direct.random_effects_variance["Intercept"], places=10)
        self.assertAlmostEqual(results["residual_variance"], direct.residual_variance, places=10)
        self.assertIs(results["converged"], True)
        self.assertEqual((results["n_obs"], results["n_groups"]), (72, 12))

    def test_no_private_field_of_the_result_is_sent(self):
        results = APIClient().post(self.URL, self.body, format="json").json()["results"]
        self.assertEqual([key for key in results if key.startswith("_")], [])

    def test_the_sanitizer_keeps_public_fields_and_drops_private_ones_at_any_depth(self):
        from api.v1.mixed_models_views import sanitize_for_json

        class Inner:
            def __init__(self):
                self.kept = np.float64(2.5)
                self._hidden = object()

        class Outer:
            def __init__(self):
                self.inner = [Inner()]
                self.nan = float("nan")
                self._model_result = {object(): 1}      # a dictionary no JSON encoder can write

        self.assertEqual(sanitize_for_json(Outer()), {"inner": [{"kept": 2.5}], "nan": None})


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ARequestedRandomSlopeIsFittedTest(SimpleTestCase):
    """A request for a random slope was fitted as a random-intercept model: the four views handed
    the fitter a mapping it does not read."""

    FIT = "/api/v1/core/mixed/lmm/fit/"
    RANDOM_EFFECTS = "/api/v1/core/mixed/lmm/random-effects/"
    DIAGNOSTICS = "/api/v1/core/mixed/lmm/diagnostics/"
    COMPARE = "/api/v1/core/mixed/lmm/compare/"
    FROM_THE_PAGE = {"intercept": True, "slopes": ["x"]}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.frame = _clustered()
        cls.direct = fit_linear_mixed_model(cls.frame[["y", "x", "g"]], "y", ["x"], "g", random_slopes={"g": "x"})

    def setUp(self):
        self.body = {"data": _columns(self.frame, "y", "x", "g"), "outcome": "y", "fixed_effects": ["x"], "grouping_var": "g"}

    def _post(self, url, **extra):
        return APIClient().post(url, {**self.body, **extra}, format="json")

    def test_the_slope_is_fitted_for_each_way_of_asking(self):
        self.assertGreater(self.direct.random_effects_variance["Slope"], 0.05)       # the data have a slope to find
        for asked in (self.FROM_THE_PAGE, ["x"], {"slopes": "x"}):
            with self.subTest(asked=asked):
                response = self._post(self.FIT, random_effects=asked)
                self.assertEqual(response.status_code, 200, response.content[:300])
                variance = response.json()["results"]["random_effects_variance"]
                self.assertAlmostEqual(variance["Slope"], self.direct.random_effects_variance["Slope"], places=8)
                self.assertAlmostEqual(variance["Intercept"], self.direct.random_effects_variance["Intercept"], places=8)

    def test_no_slope_is_fitted_when_none_is_asked_for(self):
        for extra in ({}, {"random_effects": []}, {"random_effects": {"intercept": True, "slopes": []}},
                      {"random_effects": {"intercept": True}}, {"random_effects": None}):
            with self.subTest(extra=extra):
                variance = self._post(self.FIT, **extra).json()["results"]["random_effects_variance"]
                self.assertEqual(sorted(variance), ["Intercept"])

    def test_each_view_hands_the_slope_to_the_fitter_under_the_grouping_variable(self):
        with mock.patch("api.v1.mixed_models_views.fit_linear_mixed_model", wraps=fit_linear_mixed_model) as fit:
            for url in (self.FIT, self.RANDOM_EFFECTS, self.DIAGNOSTICS):
                with self.subTest(url=url):
                    fit.reset_mock()
                    self.assertEqual(self._post(url, random_effects=self.FROM_THE_PAGE).status_code, 200)
                    self.assertEqual(fit.call_args.kwargs["random_slopes"], {"g": "x"})

            fit.reset_mock()
            model = {"outcome": "y", "fixed_effects": ["x"], "grouping_var": "g"}
            compared = APIClient().post(self.COMPARE, {"data": self.body["data"], "model1": {**model, "name": "intercept only"},
                                                       "model2": {**model, "name": "with slope", "random_effects": self.FROM_THE_PAGE}},
                                        format="json")
            self.assertEqual(compared.status_code, 200, compared.content[:300])
            self.assertEqual([call.kwargs["random_slopes"] for call in fit.call_args_list], [None, {"g": "x"}])
            counted = compared.json()["results"]["n_parameters"]
            self.assertNotEqual(counted[0], counted[1])          # they were equal: both models were intercept-only

    def test_the_random_effects_view_reports_the_slope_s_variance(self):
        results = self._post(self.RANDOM_EFFECTS, random_effects=self.FROM_THE_PAGE).json()["results"]
        self.assertAlmostEqual(results["slope_variance"], self.direct.random_effects_variance["Slope"], places=8)
        self.assertIsNone(self._post(self.RANDOM_EFFECTS).json()["results"]["slope_variance"])

    def test_a_request_that_cannot_be_fitted_as_asked_is_refused(self):
        refused = (
            ({"intercept": True, "slopes": ["x", "z"]}, "One random slope is supported; 2 were requested (x, z)."),
            ({"intercept": True, "slopes": ["dose"]}, "Random slope variable 'dose' is not a column of the data."),
            ({"intercept": False, "slopes": ["x"]}, "A model without a random intercept is not supported"),
            ({"intercept": True, "slopes": [3]}, "random_effects must be a list of column names"),
            ({"intercept": True, "slopes": {"x": 1}}, "random_effects must be a list of column names"),
            (7, "random_effects must be a list of column names"),
        )
        with mock.patch("api.v1.mixed_models_views.fit_linear_mixed_model") as fit:
            for asked, message in refused:
                for url in (self.FIT, self.RANDOM_EFFECTS, self.DIAGNOSTICS):
                    with self.subTest(asked=asked, url=url):
                        response = self._post(url, random_effects=asked)
                        self.assertEqual(response.status_code, 400, response.content[:300])
                        self.assertIn(message, response.json()["error"])
            fit.assert_not_called()


def _fitted(log_likelihood, fixed, aic=200.0, bic=210.0, variances=("Intercept",), covariances=0, reml=None):
    """What the comparison reads from a fitted model. `reml` None: the fit does not say how it was fitted."""
    return SimpleNamespace(log_likelihood=log_likelihood, aic=aic, bic=bic, deviance=-2 * log_likelihood, n_obs=60,
                           fixed_effects={name: {} for name in fixed},
                           random_effects_variance={name: 1.0 for name in variances},
                           random_effects_correlation={f"c{i}": 0.1 for i in range(covariances)} or None,
                           _model_result=None if reml is None else SimpleNamespace(reml=reml))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TwoModelsOfTheSameSizeTest(SimpleTestCase):
    """The likelihood ratio test compares a model with a larger one that contains it."""

    def test_models_with_the_same_number_of_parameters_get_no_p_value(self):
        result = compare_models(_fitted(-110.0, ["Intercept", "x"]), _fitted(-103.0, ["Intercept", "z"]), "with_x", "with_z")

        # It was df = 0, p = 1.0 and "not significant ..., suggesting the simpler model is adequate".
        self.assertIsNone(result.lrt_p_value)
        self.assertEqual(result.lrt_df, 0)
        self.assertEqual(result.lrt_not_evaluated, "not evaluated: the models have the same number of parameters")
        self.assertTrue(result.interpretation.startswith(
            "The likelihood ratio test was not evaluated: the models have the same number of parameters. "))
        self.assertNotIn("significant", result.interpretation)
        self.assertNotIn("adequate", result.interpretation)

    def test_the_dictionary_form_carries_the_null(self):
        result = compare_models(_fitted(-110.0, ["Intercept", "x"]), _fitted(-103.0, ["Intercept", "z"]))
        test = result.to_dict()["likelihood_ratio_test"]
        self.assertEqual((test["p_value"], test["significant"], test["df"]), (None, None, 0))
        self.assertEqual(test["not_evaluated"], "not evaluated: the models have the same number of parameters")

    def test_one_more_fixed_effect_on_maximum_likelihood_fits_is_tested(self):
        small, large = _fitted(-110.0, ["Intercept", "x"], reml=False), _fitted(-103.0, ["Intercept", "x", "z"], reml=False)
        result = compare_models(small, large, "small", "large")

        self.assertEqual((result.lrt_statistic, result.lrt_df), (14.0, 1))
        self.assertEqual(result.lrt_p_value, float(stats.chi2.sf(14.0, 1)))
        self.assertIsNone(result.lrt_not_evaluated)
        self.assertIn("The likelihood ratio test is significant", result.interpretation)
        self.assertIn("suggesting large provides a significantly better fit", result.interpretation)
        test = result.to_dict()["likelihood_ratio_test"]
        self.assertEqual((test["p_value"], test["significant"], test["not_evaluated"]), (float(stats.chi2.sf(14.0, 1)), True, None))

    def test_the_larger_model_may_be_given_first(self):
        small, large = _fitted(-110.0, ["Intercept", "x"], reml=False), _fitted(-103.0, ["Intercept", "x", "z"], reml=False)
        result = compare_models(large, small, "large", "small")
        # The models used to be put in the order of their likelihoods; the names were exchanged
        # and the AICs were not.
        self.assertEqual(result.models, ["large", "small"])
        self.assertEqual((result.lrt_statistic, result.lrt_p_value), (14.0, float(stats.chi2.sf(14.0, 1))))
        self.assertEqual(result.preferred_model, "large")
        self.assertIn("suggesting large provides a significantly better fit", result.interpretation)

    def test_a_larger_model_that_fits_no_better_is_not_significant(self):
        small, large = _fitted(-110.0, ["Intercept", "x"], reml=False), _fitted(-109.9, ["Intercept", "x", "z"], reml=False)
        result = compare_models(small, large, "small", "large")
        self.assertIs(result.to_dict()["likelihood_ratio_test"]["significant"], False)
        self.assertIn("The likelihood ratio test is not significant", result.interpretation)
        self.assertIn("the simpler model (small) is adequate", result.interpretation)

    def test_fixed_effects_on_reml_fits_get_no_p_value(self):
        # One fit by REML is enough: the two likelihoods are then not likelihoods of one kind.
        for methods in ((True, True), (True, False), (False, True)):
            with self.subTest(methods=methods):
                small = _fitted(-110.0, ["Intercept", "x"], reml=methods[0])
                large = _fitted(-103.0, ["Intercept", "x", "z"], reml=methods[1])
                result = compare_models(small, large, "small", "large")
                self.assertIsNone(result.lrt_p_value)
                self.assertEqual(result.lrt_statistic, 14.0)             # the statistic is reported as computed
                self.assertIn("were fitted by REML", result.lrt_not_evaluated)
                self.assertIn("fit both by maximum likelihood", result.lrt_not_evaluated)
                self.assertNotIn("is significant", result.interpretation)
                self.assertNotEqual(result.preference_criterion, "LRT (p < 0.05)")

    def test_fits_that_do_not_say_how_they_were_fitted_get_no_p_value_for_a_fixed_effect(self):
        result = compare_models(_fitted(-110.0, ["Intercept", "x"]), _fitted(-103.0, ["Intercept", "x", "z"]), "small", "large")
        self.assertIsNone(result.lrt_p_value)
        self.assertIn("the fits do not say whether they are REML or maximum-likelihood fits", result.lrt_not_evaluated)

    def test_models_of_different_size_that_are_not_nested_get_no_p_value(self):
        result = compare_models(_fitted(-110.0, ["Intercept", "x"], reml=False), _fitted(-103.0, ["Intercept", "w", "z"], reml=False))
        self.assertIsNone(result.lrt_p_value)
        self.assertEqual(result.lrt_not_evaluated, "not evaluated: the smaller model is not contained in the larger one")

    def test_the_endpoint_answers_with_a_null(self):
        frame = _clustered()
        model = {"outcome": "y", "grouping_var": "g"}
        response = APIClient().post("/api/v1/core/mixed/lmm/compare/", {
            "data": _columns(frame, "y", "x", "z", "g"),
            "model1": {**model, "name": "with_x", "fixed_effects": ["x"]},
            "model2": {**model, "name": "with_z", "fixed_effects": ["z"]},
        }, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertIsNone(results["lrt_p_value"])
        self.assertEqual(results["lrt_not_evaluated"], "not evaluated: the models have the same number of parameters")
        self.assertIn("was not evaluated", results["interpretation"])

    def test_the_endpoint_gives_no_p_value_for_a_fixed_effect_added_to_a_reml_fit(self):
        # Every fit of this platform is a REML fit. For y ~ x against y ~ x + z on these data the
        # statistic is negative: the larger model has the lower REML likelihood.
        frame = _clustered()
        model = {"outcome": "y", "grouping_var": "g"}
        response = APIClient().post("/api/v1/core/mixed/lmm/compare/", {
            "data": _columns(frame, "y", "x", "z", "g"),
            "model1": {**model, "name": "with_x", "fixed_effects": ["x"]},
            "model2": {**model, "name": "with_x_and_z", "fixed_effects": ["x", "z"]},
        }, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertIsNone(results["lrt_p_value"])
        self.assertLess(results["lrt_statistic"], 0.0)
        self.assertIn("the statistic is negative", results["lrt_not_evaluated"])
        self.assertIn("REML fits with different fixed effects are such a pair", results["lrt_not_evaluated"])
        self.assertTrue(results["interpretation"].startswith("The likelihood ratio test was not evaluated: the statistic is negative"))


class TheBoundaryCorrectedTestTest(SimpleTestCase):
    """The likelihood ratio test for one extra parameter that is a variance: its null distribution
    is an equal mixture of a point mass at zero and a chi-square with one degree of freedom. Whether
    the extra parameter is a variance is read from the two fits."""

    @staticmethod
    def pair(alternative, **larger):
        fixed = ["Intercept", "x"]
        return _fitted(-110.0, fixed), _fitted(alternative, fixed, variances=("Intercept", "Slope"), **larger)

    def test_one_more_variance_component_has_half_the_chi_square_tail(self):
        result = likelihood_ratio_test(*self.pair(-103.0))

        # It was NaN: the point mass was computed as a chi-square with zero degrees of freedom.
        self.assertEqual((result["statistic"], result["df"]), (14.0, 1))
        self.assertEqual(result["p_value"], 0.5 * stats.chi2.sf(14.0, 1))
        self.assertIs(result["boundary_correction"], True)
        self.assertIn("half the chi-square(1) tail", result["reference"])
        self.assertIsNone(result["not_evaluated"])
        self.assertIs(result["prefer_complex"], True)

    def test_a_statistic_of_zero_has_a_tail_of_one(self):
        for alternative in (-110.0, -110.0 - 1e-10, -110.0 + 1e-10):          # zero, and zero up to an optimizer's noise
            with self.subTest(alternative=alternative):
                result = likelihood_ratio_test(*self.pair(alternative))
                self.assertEqual(result["p_value"], 1.0)
                self.assertIsNone(result["not_evaluated"])

    def test_a_negative_statistic_has_no_p_value(self):
        result = likelihood_ratio_test(*self.pair(-111.5))
        # It was given p = 1 and "No significant improvement from the more complex model".
        self.assertIsNone(result["p_value"])
        self.assertEqual(result["statistic"], -3.0)
        self.assertTrue(result["not_evaluated"].startswith("not evaluated: the statistic is negative (-3): the larger model has the lower likelihood"))
        self.assertEqual((result["significance"], result["prefer_complex"]), (None, None))
        self.assertTrue(result["conclusion"].startswith("The likelihood ratio test was not evaluated: the statistic is negative"))

    def test_a_small_positive_statistic_is_half_the_chi_square_tail(self):
        result = likelihood_ratio_test(*self.pair(-109.9))
        self.assertAlmostEqual(result["p_value"], 0.5 * stats.chi2.sf(0.2, 1), places=12)
        self.assertLess(result["p_value"], 0.5)

    def test_without_the_correction_it_is_the_chi_square_tail(self):
        result = likelihood_ratio_test(*self.pair(-103.0), boundary_correction=False)
        self.assertEqual(result["p_value"], stats.chi2.sf(14.0, 1))
        self.assertIn("without the correction", result["reference"])

    def test_a_slope_that_comes_with_a_covariance_has_no_p_value(self):
        # two parameters; the reference distribution is a mixture of chi-square(1) and chi-square(2)
        result = likelihood_ratio_test(*self.pair(-103.0, covariances=1))
        self.assertIsNone(result["p_value"])
        self.assertEqual((result["statistic"], result["df"]), (14.0, 2))
        self.assertIn("adds 1 variance component(s) and 1 covariance(s)", result["not_evaluated"])

    def test_an_extra_fixed_effect_is_not_given_the_tail_of_a_variance(self):
        # The correction was applied to every pair one parameter apart, whatever the parameter was.
        fixed_only = (_fitted(-110.0, ["Intercept", "x"], reml=False), _fitted(-103.0, ["Intercept", "x", "z"], reml=False))
        result = likelihood_ratio_test(*fixed_only)
        self.assertEqual(result["p_value"], stats.chi2.sf(14.0, 1))
        self.assertIn("chi-square(1): 1 fixed effect(s) added, maximum-likelihood fits", result["reference"])
        two = likelihood_ratio_test(_fitted(-110.0, ["Intercept"], reml=False), _fitted(-103.0, ["Intercept", "x", "z"], reml=False))
        self.assertEqual((two["df"], two["p_value"]), (2, stats.chi2.sf(14.0, 2)))

    def test_fixed_and_random_effects_added_together_have_no_p_value(self):
        result = likelihood_ratio_test(_fitted(-110.0, ["Intercept"], reml=False),
                                       _fitted(-103.0, ["Intercept", "x"], variances=("Intercept", "Slope"), reml=False))
        self.assertIsNone(result["p_value"])
        self.assertIn("differ in their fixed effects and in their random effects", result["not_evaluated"])

    def test_on_fitted_models_the_function_reads_what_was_added(self):
        frame = _clustered()
        small = fit_linear_mixed_model(frame, "y", ["x"], "g")
        with_z = fit_linear_mixed_model(frame, "y", ["x", "z"], "g")
        with_slope = fit_linear_mixed_model(frame, "y", ["x"], "g", random_slopes={"g": "x"})
        self.assertIs(small._model_result.reml, True)            # the fitter is not told otherwise

        fixed = likelihood_ratio_test(small, with_z)
        self.assertIsNone(fixed["p_value"])
        self.assertLess(fixed["statistic"], 0.0)
        self.assertIn("the statistic is negative", fixed["not_evaluated"])

        slope = likelihood_ratio_test(small, with_slope)
        self.assertIsNone(slope["p_value"])
        self.assertGreater(slope["statistic"], 10.0)             # reported as computed
        self.assertEqual(slope["df"], 2)                          # the slope's variance and its covariance with the intercept
        self.assertIn("adds 1 variance component(s) and 1 covariance(s)", slope["not_evaluated"])

    def test_a_covariance_is_counted_as_a_parameter(self):
        # A random slope adds its variance and its covariance with the intercept. The covariance
        # was not counted: the comparison showed one parameter more and one degree of freedom.
        intercept = _fitted(-110.0, ["Intercept", "x"], reml=True)
        slope = _fitted(-103.0, ["Intercept", "x"], variances=("Intercept", "Slope"), covariances=1, reml=True)
        result = compare_models(intercept, slope, "intercept", "slope")
        self.assertEqual((result.n_parameters, result.lrt_df), ([4, 6], 2))
        self.assertIn("intercept is more parsimonious (4 vs 6 parameters)", result.interpretation)
        first = compare_models(slope, intercept, "slope", "intercept")         # the larger model given first
        self.assertEqual((first.n_parameters, first.lrt_df), ([6, 4], 2))
        test = likelihood_ratio_test(intercept, slope)
        self.assertEqual((test["null_model"]["n_parameters"], test["alternative_model"]["n_parameters"], test["df"]), (4, 6, 2))

        frame = _clustered()
        fitted = compare_models(fit_linear_mixed_model(frame, "y", ["x"], "g"),
                                fit_linear_mixed_model(frame, "y", ["x"], "g", random_slopes={"g": "x"}))
        self.assertEqual((fitted.n_parameters, fitted.lrt_df), ([4, 6], 2))
        self.assertIsNone(fitted.lrt_p_value)

    def test_the_hierarchy_recommends_nothing_without_a_p_value(self):
        from core.services.mixed_models.model_comparison import build_model_hierarchy

        base = _fitted(-120.0, ["Intercept", "x"], variances=())
        intercept = _fitted(-110.0, ["Intercept", "x"])
        slope = _fitted(-103.0, ["Intercept", "x"], variances=("Intercept", "Slope"), covariances=1)
        with_p = build_model_hierarchy(base, intercept)
        self.assertEqual((with_p["recommended_model"], with_p["comparisons"][0]["conclusion"]), ("Random intercept", "Random intercept justified"))
        without = build_model_hierarchy(base, intercept, slope)
        self.assertIsNone(without["recommended_model"])
        self.assertTrue(without["interpretation"].startswith("No model is recommended: The likelihood ratio test was not evaluated"))
        self.assertTrue(without["comparisons"][1]["conclusion"].startswith("The likelihood ratio test was not evaluated"))


PAGE_FIXTURE = Path(settings.BASE_DIR).parent / "frontend" / "src" / "modules" / "__tests__" / "fixtures" / "mixedModelsFit.json"


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ThePagesFixtureIsWhatTheServerSendsTest(SimpleTestCase):
    """The Jest test of the Mixed Models page renders an answer of the fit endpoint that was saved
    to a file. That file is checked here against the endpoint, so that the page is tested with
    what the server sends and not with what somebody remembers it sending."""

    def setUp(self):
        self.saved = json.loads(PAGE_FIXTURE.read_text(encoding="utf-8"))

    def _compare(self, saved, sent, path=""):
        if isinstance(saved, dict):
            self.assertIsInstance(sent, dict, path)
            self.assertEqual(sorted(saved), sorted(sent), f"the fields under {path or 'the answer'} differ")
            for key in saved:
                self._compare(saved[key], sent[key], f"{path}.{key}")
        elif isinstance(saved, list):
            self.assertEqual(len(saved), len(sent), path)
            for index, (a, b) in enumerate(zip(saved, sent)):
                self._compare(a, b, f"{path}[{index}]")
        elif isinstance(saved, float):
            # the fit is an optimisation: equal to four significant figures, not to the last bit
            self.assertAlmostEqual(saved, sent, delta=max(1e-4, 1e-4 * abs(saved)), msg=path)
        else:
            self.assertEqual(saved, sent, path)

    def test_the_saved_answers_are_the_endpoint_s_answers(self):
        for name, extra in (("fit", {}), ("fit_with_slope", {"random_effects": {"intercept": True, "slopes": ["x"]}})):
            with self.subTest(saved=name):
                response = APIClient().post("/api/v1/core/mixed/lmm/fit/", {**self.saved["request"], **extra}, format="json")
                self.assertEqual(response.status_code, 200, response.content[:300])
                self._compare(self.saved[name], response.json())

    def test_the_saved_random_effects_are_the_endpoint_s_answers(self):
        for name, random_effects in (("random_effects", {"intercept": True, "slopes": []}),
                                     ("random_effects_with_slope", {"intercept": True, "slopes": ["x"]})):
            with self.subTest(saved=name):
                response = APIClient().post("/api/v1/core/mixed/lmm/random-effects/",
                                            {**self.saved["request"], "random_effects": random_effects}, format="json")
                self.assertEqual(response.status_code, 200, response.content[:300])
                self._compare(self.saved[name], response.json())

    def test_the_saved_random_effects_hold_one_prediction_for_each_group_and_no_interval(self):
        plain, with_slope = self.saved["random_effects"]["results"], self.saved["random_effects_with_slope"]["results"]
        self.assertEqual(len(plain["blups"]), 12)
        self.assertEqual({tuple(sorted(v)) for v in plain["blups"].values()}, {("Group",)})
        self.assertEqual({tuple(sorted(v)) for v in with_slope["blups"].values()}, {("Group", "x")})
        self.assertNotIn("effects", plain)                  # the field the page used to read
        self.assertFalse([key for key in plain if "se" == key or "std" in key or "ci" in key.split("_")])

    def test_the_two_saved_answers_differ_by_the_slope(self):
        without, with_slope = self.saved["fit"]["results"], self.saved["fit_with_slope"]["results"]
        self.assertEqual(sorted(without["random_effects_variance"]), ["Intercept"])
        self.assertEqual(sorted(with_slope["random_effects_variance"]), ["Intercept", "Slope"])
