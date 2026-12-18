"""A value that lies far from the others is reported as a warning, and it stops no test.

WHAT WAS WRONG. The engine looked for outliers with a rule it had borrowed: a value beyond 1.5
interquartile ranges of its group was counted, and a group in which more than 10% of the values
were counted was a "critical" finding (where several groups held such values, the mean of their
shares was graded). In a group of fewer than 10 values one such value is more than 10%, and such
a value turns up by chance in a large share of small samples that have nothing wrong with them. The t-test route and the ANOVA route had the same rule a second time, the t-test
route for its first sample only, and both answered "Outliers detected. Consider robust
alternatives or a transformation."

THE RULE. The engine has a check of its own: the largest studentized residual of each sample
(Grubbs' test), with the level of the request shared by the samples. On normal data it gives an
alarm in about the share of the level, at every sample size. A finding is a warning and never
more: no route answers that a test cannot proceed because of one. Its sentence says which value it
is, and its advice what to do with it. The t-test route and the one-way ANOVA route report the
engine's finding, and name no other test and no transformation because of it.
"""

import json
import math
from pathlib import Path

import numpy as np
from django.conf import settings
from django.test import TestCase, override_settings
from scipy import stats

from api.v1.cache_utils import CACHE_SCHEMA_VERSION
from core.guardian import procedures, router
from core.guardian.guardian_core import GuardianCore, OutlierDetector

T_TEST, ANOVA, CHECK = "/api/v1/stats/ttest/", "/api/v1/stats/anova/", "/api/guardian/check/"
GRUBBS = "Largest studentized residual (Grubbs' test)"
ADVICE = ("Check that value against the record. If it is a real observation, keep it: report the result with and "
          "without it, or use a rank-based test.")
FAR_1, FAR_2 = [5.1, 4.9, 5.3, 5.0, 5.2, 9.8], [4.7, 5.5, 5.2, 4.9, 5.1, 5.4]
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "a-far-value"}})


def two_normal_groups(how_many=200, seed=20261204):
    """Pairs of groups of 5 to 10 values, every value drawn from one normal distribution."""
    rng = np.random.default_rng(seed)
    for _ in range(how_many):
        n_1, n_2 = (int(n) for n in rng.integers(5, 11, size=2))
        yield ([round(float(value), 4) for value in rng.normal(50, 10, n_1)],
               [round(float(value), 4) for value in rng.normal(50, 10, n_2)])


def grubbs_p(sample):
    """Grubbs' test of one sample, from its textbook form: G is the largest distance from the mean
    in standard deviations, t = sqrt(n (n - 2) G^2 / ((n - 1)^2 - n G^2)) has n - 2 degrees of
    freedom, and the two-sided p-value is 2 n times its upper tail, at most 1."""
    x = np.asarray(sample, dtype=float)
    n = x.size
    g = float(np.max(np.abs(x - x.mean())) / x.std(ddof=1))
    t = math.sqrt(n * (n - 2) * g * g / ((n - 1) ** 2 - n * g * g))
    return min(1.0, 2 * n * float(stats.t.sf(t, n - 2))), g


class Posts:
    def post(self, url, body):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        return response.status_code, response.json()


@override_settings(**SETTINGS)
class NoTestIsStoppedForAFarValueTest(Posts, TestCase):
    def test_of_200_pairs_of_small_normal_groups_none_is_stopped_and_few_get_the_warning(self):
        warned = 0
        for group_1, group_2 in two_normal_groups():
            status, answer = self.post(T_TEST, {"test_type": "two_sample", "data1": group_1, "data2": group_2})
            self.assertEqual(status, 200, answer)
            self.assertIsNotNone(answer["high_precision_result"]["t_statistic"])       # the test ran
            self.assertEqual(answer["recommendations"], [])
            self.assertIn("outliers", answer["assumptions"])
            found = answer["assumptions"]["outliers"]
            self.assertIn(found["status"], ("satisfied", "violated"), found)
            self.assertEqual(found["test_name"], GRUBBS)
            if found["status"] == "violated":
                warned += 1
                self.assertEqual((found["severity"], found["is_met"], found["recommendation"]), ("warning", False, ADVICE))
            else:
                self.assertEqual((found["severity"], found["is_met"], found["recommendation"]), (None, True, None))
        # the level is 5%: between 2% and 9% of 200 analyses
        self.assertGreaterEqual(warned, 4)
        self.assertLessEqual(warned, 18)

    def test_the_check_lets_every_one_of_them_proceed_and_calls_no_far_value_critical(self):
        warned = 0
        for group_1, group_2 in two_normal_groups():
            status, answer = self.post(CHECK, {"data": [group_1, group_2], "test_type": "t_test"})
            self.assertEqual(status, 200, answer)
            self.assertIs(answer["can_proceed"], True)
            self.assertNotIn("outliers", answer["critical_findings"])
            about_a_far_value = [v for v in answer["violations"] if v["assumption"] == "outliers"]
            for violation in about_a_far_value:
                self.assertEqual((violation["severity"], violation["test_name"]), ("warning", GRUBBS))
            warned += bool(about_a_far_value)
        self.assertGreaterEqual(warned, 4)
        self.assertLessEqual(warned, 18)

    def test_the_route_and_the_check_report_the_same_finding(self):
        for group_1, group_2 in list(two_normal_groups(40, seed=7)) + [(FAR_1, FAR_2)]:
            _, by_route = self.post(T_TEST, {"test_type": "two_sample", "data1": group_1, "data2": group_2})
            _, by_check = self.post(CHECK, {"data": [group_1, group_2], "test_type": "t_test"})
            in_check = [v for v in by_check["violations"] if v["assumption"] == "outliers"]
            found = by_route["assumptions"]["outliers"]
            self.assertEqual(found["status"] == "violated", bool(in_check))
            if in_check:
                self.assertEqual((found["message"], found["p_value"], found["test_statistic"]),
                                 (in_check[0]["message"], in_check[0]["p_value"], in_check[0]["statistic"]))


@override_settings(**SETTINGS)
class TheFindingOfTheTTestRouteTest(Posts, TestCase):
    def test_a_far_value_is_named_with_the_p_value_of_grubbs_test(self):
        status, answer = self.post(T_TEST, {"test_type": "two_sample", "data1": FAR_1, "data2": FAR_2})
        self.assertEqual(status, 200)
        self.assertIn("outliers", answer["assumptions"])
        found = answer["assumptions"]["outliers"]
        self.assertEqual((found["procedure"], found["reported_as"], found["status"], found["severity"], found["is_met"]),
                         ("welch_t", "assumption", "violated", "warning", False))
        self.assertEqual((found["test_name"], found["recommendation"], found["reason"]),
                         (GRUBBS, ADVICE, "Means and variances are not resistant."))
        # each sample by itself, and the smaller p-value times the number of samples
        p_1, g_1 = grubbs_p(FAR_1)
        p_2, _ = grubbs_p(FAR_2)
        per_sample = found["details"]["per_sample"]
        self.assertAlmostEqual(per_sample["group 1"]["p_value"], p_1, places=12)
        self.assertAlmostEqual(per_sample["group 2"]["p_value"], p_2, places=12)
        self.assertAlmostEqual(found["p_value"], 2 * min(p_1, p_2), places=12)
        self.assertAlmostEqual(found["test_statistic"], g_1, places=12)
        self.assertLess(found["p_value"], 0.05)
        self.assertEqual((per_sample["group 1"]["value"], per_sample["group 1"]["place"], per_sample["group 1"]["n"]), (9.8, 6, 6))
        self.assertIsInstance(found["message"], str)
        self.assertTrue(found["message"].startswith("One value lies far from the others in group 1: 9.8 (value 6 of 6) lies "), found["message"])
        self.assertIn("Normal data of this size hold a value that far in fewer than 5% of analyses", found["message"])
        # the test ran, and nothing in the answer advises another test or a transformation
        self.assertIsNotNone(answer["high_precision_result"]["t_statistic"])
        self.assertEqual(answer["recommendations"], [])
        self.assertNotIn("outliers_data1", answer["assumptions"])
        self.assertNotIn("Outliers detected", json.dumps(answer))

    def test_the_second_sample_is_looked_at_as_the_first_is(self):
        # the rule of the route looked at the first sample only
        _, answer = self.post(T_TEST, {"test_type": "two_sample", "data1": FAR_2, "data2": FAR_1})
        found = answer["assumptions"]["outliers"]
        self.assertEqual(found["status"], "violated")
        self.assertIn("in group 2: 9.8 (value 6 of 6)", found["message"])

    def test_a_paired_request_is_asked_about_its_differences_and_one_sample_about_itself(self):
        status, paired = self.post(T_TEST, {"test_type": "paired", "data1": FAR_1, "data2": FAR_2})
        self.assertEqual(status, 200, paired)
        found = paired["assumptions"]["outliers"]
        self.assertEqual((found["procedure"], found["status"]), ("paired_t", "violated"))
        differences = [a - b for a, b in zip(FAR_1, FAR_2)]
        self.assertAlmostEqual(found["p_value"], grubbs_p(differences)[0], places=12)
        self.assertIn("in the differences", found["message"])
        status, one = self.post(T_TEST, {"test_type": "one_sample", "data1": FAR_1, "mu": 5})
        self.assertEqual(status, 200, one)
        found = one["assumptions"]["outliers"]
        self.assertEqual((found["procedure"], found["status"]), ("one_sample_t", "violated"))
        self.assertAlmostEqual(found["p_value"], grubbs_p(FAR_1)[0], places=12)

    def test_a_sample_in_which_no_far_value_can_be_looked_for_says_so(self):
        # of two different values the one that stands alone holds all the variation: that is rounding, not an outlier
        _, answer = self.post(T_TEST, {"test_type": "two_sample", "data1": [10, 10, 10, 10, 10, 11], "data2": [10, 11, 10, 11, 10, 11]})
        found = answer["assumptions"]["outliers"]
        self.assertEqual((found["status"], found["is_met"], found["severity"]), ("not_evaluated", None, None))
        self.assertIn("A far value was not looked for in group 1: only 2 distinct values", found["message"])

    def test_without_the_checks_the_route_makes_none(self):
        _, answer = self.post(T_TEST, {"test_type": "two_sample", "data1": FAR_1, "data2": FAR_2, "options": {"check_assumptions": False}})
        self.assertIsNone(answer["assumptions"])
        self.assertEqual(answer["recommendations"], [])


@override_settings(**SETTINGS)
class TheFindingOfTheAnovaRouteTest(Posts, TestCase):
    THIRD = [5.6, 5.2, 5.9, 5.4, 5.7, 5.5]

    def test_a_one_way_request_reports_the_engines_finding(self):
        for anova_type, procedure in (("one_way", "welch_anova"), ("one_way_anova", "one_way_anova")):
            status, answer = self.post(ANOVA, {"anova_type": anova_type, "groups": [FAR_1, FAR_2, self.THIRD]})
            self.assertEqual(status, 200, answer)
            self.assertIn("outliers", answer["assumptions"])
            found = answer["assumptions"]["outliers"]
            self.assertEqual((found["procedure"], found["status"], found["severity"], found["test_name"]),
                             (procedure, "violated", "warning", GRUBBS))
            # three samples share the level
            smallest = min(grubbs_p(group)[0] for group in (FAR_1, FAR_2, self.THIRD))
            self.assertAlmostEqual(found["p_value"], 3 * smallest, places=12)
            self.assertEqual(answer["recommendations"], [])
            self.assertFalse([key for key in answer["assumptions"] if key.startswith("outliers_group_")])
            self.assertNotIn("Outliers detected", json.dumps(answer))


class TheEngineHasTheCheckItselfTest(TestCase):
    def test_a_cached_answer_of_the_rule_of_the_routes_is_not_served(self):
        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 10)

    def test_no_validator_is_bound_for_a_far_value_or_for_linearity(self):
        self.assertEqual(set(router.EXTERNAL_DIAGNOSTICS), {"similar_shapes", "homoscedasticity", "residual_normality", "serial_independence"})
        self.assertIs(router.DIAGNOSTICS["outliers"], router.diag_far_value_per_group)
        self.assertIs(router.DIAGNOSTICS["outliers_of_differences"], router.diag_far_value_of_differences)
        self.assertIs(router.DIAGNOSTICS["outliers_of_residuals"], router.diag_far_value_of_block_residuals)
        self.assertIs(router.DIAGNOSTICS["linearity"], router.diag_linearity_of_two_variables)
        self.assertIs(router.DIAGNOSTICS["linearity_of_regression"], router.diag_linearity_of_regression)
        self.assertEqual(len(procedures.active_diagnostics()), 21)

    def test_the_finding_is_a_warning_under_every_procedure_that_lists_it(self):
        rng = np.random.default_rng(3)
        columns = [list(rng.normal(0, 1, 9)) for _ in range(3)]
        columns[0][4] = 40.0
        asked = 0
        for key, spec in procedures.REGISTRY.items():
            listed = [a for a in spec.assumptions if a.name in ("outliers", "outliers_of_differences", "outliers_of_residuals")]
            if not listed:
                continue
            data = columns if spec.family in ("independent_k", "blocked") else columns[:1] if spec.family == "one_sample" else columns[:2]
            decision, _context, _note = GuardianCore().decide(data, key, 0.05, matched=spec.family in procedures.MATCHED_FAMILIES)
            outcome = next(o for o in decision.trace[-1].outcomes if o.assumption == listed[0].name)
            self.assertEqual((outcome.status.value, outcome.severity, outcome.diagnostic), ("violated", "warning", GRUBBS), key)
            self.assertEqual(listed[0].on_violation, "warn", key)
            asked += 1
        self.assertEqual(asked, 8)      # the four t-tests, the three analyses of variance, Pearson's correlation

    def test_the_differences_of_a_paired_example_are_not_called_critical(self):
        # ten differences of 0.3 to 1.3: the borrowed rule counted two of them and called that "20.0% of data
        # are outliers", critical
        differences = [0.9, 0.7, 0.7, 0.8, 1.1, 0.7, 0.3, 0.9, 1.3, 0.6]
        report = GuardianCore().check([differences], "paired_t", declared_independent=True)
        self.assertIs(report.can_proceed, True)
        self.assertEqual([v for v in report.violations if v.severity == "critical"], [])
        self.assertGreater(grubbs_p(differences)[0], 0.05)
        self.assertEqual([v for v in report.violations if v.assumption == "outliers"], [])


class TheDocumentsTest(TestCase):
    """What the release notes and KNOWN_ISSUES.md say of the check, each number computed again."""

    def setUp(self):
        root = Path(settings.BASE_DIR).parent
        self.notes = " ".join((root / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.issues = " ".join((root / "KNOWN_ISSUES.md").read_text(encoding="utf-8").split())

    def far_value_of(self, groups, procedure="welch_t"):
        decision, _context, _note = GuardianCore().decide(groups, procedure, 0.05)
        return next(o for o in decision.trace[-1].outcomes if o.assumption == "outliers")

    def test_the_example_of_the_release_notes(self):
        for needed in ("## A value that lies far from the others is a warning, and stops no test",
                       'a warning: "One value lies far from the others in group 1: 9.8 (value 6 of 6) lies 29.7 standard deviations of '
                       'the other values from their mean."',
                       "`outliers`: the same warning, Grubbs' test, p = 0.00013; `recommendations` is empty",
                       '"Check that value against the record. If it is a real observation, keep it: report the result with and without '
                       'it, or use a rank-based test."',
                       'the test cannot proceed: "16.7% of data are outliers", critical',
                       '`outliers_data1`: "1 outliers detected (16.7% of data)"'):
            self.assertIn(needed, self.notes)
        outcome = self.far_value_of([FAR_1, FAR_2])
        self.assertTrue(outcome.message.startswith(
            "One value lies far from the others in group 1: 9.8 (value 6 of 6) lies 29.7 standard deviations of the other values "
            "from their mean."), outcome.message)
        others = np.array(FAR_1[:5])
        self.assertEqual(f"{(9.8 - others.mean()) / others.std(ddof=1):.1f}", "29.7")
        self.assertEqual((f"{outcome.p_value:.5f}", f"{2 * grubbs_p(FAR_1)[0]:.5f}", outcome.recommendation), ("0.00013", "0.00013", ADVICE))
        # the rule of version 1.2.0 for the first group: one value of six beyond 1.5 interquartile ranges
        q_1, q_3 = np.percentile(FAR_1, [25, 75])
        beyond = [value for value in FAR_1 if value < q_1 - 1.5 * (q_3 - q_1) or value > q_3 + 1.5 * (q_3 - q_1)]
        self.assertEqual((beyond, f"{100 * len(beyond) / len(FAR_1):.1f}"), ([9.8], "16.7"))

    def test_the_rule_of_version_1_2_0_as_the_documents_state_it(self):
        self.assertIn("and a group in which more than 10% of the values were counted was a critical finding; where several groups "
                      "held such values, the mean of their shares was graded. In a group of fewer than 10 values one such value is "
                      "more than 10%.", self.notes)
        self.assertIn("called more than 10% of a group critical (where several groups held such values, more than 10% in the mean "
                      "of those groups); the check then answered that the test cannot proceed. In a group of fewer than 10 values "
                      "one such value is more than 10%.", self.issues)
        # The class of that rule is in the code as it was in version 1.2.0: no check binds it, and it serves
        # POST /api/guardian/detect/outliers/. So the sentence is held to the rule itself.
        three_of_25 = [float(value) for value in list(range(1, 23)) + [100, 101, 102]]
        one_of_25 = [float(value) for value in list(range(1, 25)) + [100]]
        none_of_25 = [float(value) for value in range(1, 26)]

        def graded(*groups):
            answer = OutlierDetector().validate([np.array(group) for group in groups])
            return answer["severity"], answer["message"]

        self.assertEqual(graded(three_of_25), ("critical", "12.0% of data are outliers"))
        self.assertEqual(graded(one_of_25), ("minor", "4.0% of data are outliers"))
        self.assertEqual(graded(three_of_25, none_of_25), ("critical", "12.0% of data are outliers"))   # a group without such a value is left out
        self.assertEqual(graded(three_of_25, one_of_25), ("warning", "8.0% of data are outliers"))      # the mean of 12% and 4%
        # one such value in a group of nine is more than 10%; in a group of ten it is 10%, which is not more
        self.assertEqual(graded([float(value) for value in range(1, 9)] + [50.0]), ("critical", "11.1% of data are outliers"))
        self.assertEqual(graded([float(value) for value in range(1, 10)] + [50.0]), ("warning", "10.0% of data are outliers"))

    def test_the_count_of_the_release_notes(self):
        self.assertIn("Of 200 pairs of groups of 5 to 10 values drawn from one normal distribution, the t-test route stops none and "
                      "reports a far value for 8. A test sends these 200 requests and holds the number between 4 and 18, which is 2% "
                      "to 9%.", self.notes)
        # the same 200 pairs through the engine's decision, which is what the route reports
        warned = sum(self.far_value_of([group_1, group_2]).status.value == "violated" for group_1, group_2 in two_normal_groups())
        self.assertEqual(warned, 8)
        self.assertEqual((0.02 * 200, 0.09 * 200), (4.0, 18.0))

    def test_the_limits_of_the_entry(self):
        for needed in ("## A value that lies far from the others",
                       "### The check is a warning, looks for one value in each sample, and needs three different values",
                       'fourteen values of 0 and one of 500 are answered "only 2 distinct values", and no far value is reported.',
                       "two far values on the same side can hide each other."):
            self.assertIn(needed, self.issues)
        self.assertIn('Fourteen values of 0 and one of 500 are two different values, so no far value is looked for there, and the answer '
                      'says "only 2 distinct values".', self.notes)
        rng = np.random.default_rng(1)
        spike = self.far_value_of([[0.0] * 14 + [500.0], list(rng.normal(0, 1, 15))])
        self.assertEqual((spike.status.value, spike.reason.value), ("not_evaluable", "heavily_tied"))
        self.assertIn("only 2 distinct values", spike.message)
        # two far values on one side hide each other; one of them alone is found
        hidden = self.far_value_of([[1, 2, 3, 2, 1, 3, 2, 60, 61], list(rng.normal(0, 1, 9))])
        alone = self.far_value_of([[1, 2, 3, 2, 1, 3, 2, 2, 61], list(rng.normal(0, 1, 9))])
        self.assertEqual((hidden.status.value, alone.status.value), ("satisfied", "violated"))
