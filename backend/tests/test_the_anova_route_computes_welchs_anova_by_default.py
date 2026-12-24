"""
POST /api/v1/stats/anova/ computes Welch's ANOVA for a one-way request unless the request names
the classical test.

A one-way request was answered with the classical F test, which pools the variances of the
groups. The route follows the rule of the engine now: "one_way" names the design and gets Welch's
ANOVA; the classical test is computed when the request names it ("one_way_anova"). The answer names
the test that ran, by its name in the Guardian registry ("procedure") and its label ("test_name").

With that:
- the check of equal variances is the engine's, worded by the registry: information for Welch's
  ANOVA, an assumption for the classical test, with the registry's reason and Welch's ANOVA named
  beside it;
- a post-hoc test runs only when the request names one, and as named; the answer names it and says
  whether it assumes equal variances, and when Welch's ANOVA ran with such a test it holds one
  fixed sentence, which follows from the request and never from the data;
- eta squared, omega squared and Cohen's f come from the sums of squares of the classical table,
  whichever F test ran, and the answer says so; observed power belongs to the classical F test;
- what the answer says of 50 digits, and of a comparison with standard precision, it says of the
  classical table only: Welch's F and its p-value are computed in double precision.

R 4.4.1 (oneway.test) gave the numbers in FROM_R for the three groups below.
"""

import json
import math

import numpy as np
from django.test import Client, TestCase, override_settings
from scipy import stats

from api.v1.cache_utils import CACHE_SCHEMA_VERSION
from api.v1.views import (EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE, NO_OBSERVED_POWER_WITH_WELCH, POOLED_POST_HOC_WITH_WELCH,
                          POST_HOC_ASSUMES_EQUAL_VARIANCES)
from core.guardian import procedures

SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "welch-anova-by-default"}})
URL, CHECK = "/api/v1/stats/anova/", "/api/guardian/check/"

G = [[5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0], [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4], [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]]
ALIKE = [[5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0], [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4], [6.3, 5.7, 6.9, 6.0, 6.6, 5.9, 7.1, 6.2]]
FROM_R = {"welch": (14.105723452028, 2, 12.739530576862, 0.000588603619902096), "classical": (23.952480308800, 2, 21, 3.8165632307977e-06)}
WELCH, CLASSICAL = "welch_anova", "one_way_anova"


def welch_by_its_formula(groups):
    """Welch's F, its second degrees of freedom and its p-value, from the formula."""
    n = [len(g) for g in groups]
    mean = [sum(g) / len(g) for g in groups]
    variance = [sum((v - m) ** 2 for v in g) / (len(g) - 1) for g, m in zip(groups, mean)]
    weight = [size / var for size, var in zip(n, variance)]
    total = sum(weight)
    grand = sum(w * m for w, m in zip(weight, mean)) / total
    k = len(groups)
    lam = sum((1 - w / total) ** 2 / (size - 1) for w, size in zip(weight, n))
    f = (sum(w * (m - grand) ** 2 for w, m in zip(weight, mean)) / (k - 1)) / (1 + 2 * (k - 2) * lam / (k * k - 1))
    df2 = (k * k - 1) / (3 * lam)
    return f, df2, float(stats.f.sf(f, k - 1, df2))


def effect_sizes_of_the_classical_table(groups):
    values = [v for g in groups for v in g]
    grand = sum(values) / len(values)
    between = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in groups)
    within = sum((v - sum(g) / len(g)) ** 2 for g in groups for v in g)
    k, n = len(groups), len(values)
    ms_within = within / (n - k)
    eta = between / (between + within)
    omega = (between - (k - 1) * ms_within) / (between + within + ms_within)
    return eta, omega, math.sqrt(eta / (1 - eta))


class AnErrorIsAnAnswer(Client):
    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


@override_settings(**SETTINGS)
class TheAnovaRouteTest(TestCase):
    client_class = AnErrorIsAnAnswer

    def post(self, body, url=URL, status=200):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def one_way(self, groups=G, status=200, **more):
        return self.post(dict({"groups": groups}, **more), status=status)

    # ---- which test runs, and its name ----------------------------------------------------------------
    def test_the_formula_of_this_module_gives_what_r_gives(self):
        f, df2, p = welch_by_its_formula(G)
        self.assertAlmostEqual(f, FROM_R["welch"][0], places=10)
        self.assertAlmostEqual(df2, FROM_R["welch"][2], places=10)
        self.assertAlmostEqual(p, FROM_R["welch"][3], delta=1e-12)
        classical = stats.f_oneway(*G)
        self.assertAlmostEqual(float(classical.statistic), FROM_R["classical"][0], places=9)
        self.assertGreater(FROM_R["welch"][3] / FROM_R["classical"][3], 100)        # the two tests differ on these groups

    def test_a_one_way_request_gets_welchs_anova(self):
        for body in ({}, {"anova_type": "one_way"}, {"anova_type": "one-way"}, {"anova_type": "oneway"}, {"anova_type": "welch_anova"}):
            with self.subTest(body=body):
                answer = self.one_way(**body)
                result = answer["high_precision_result"]
                self.assertEqual((answer.get("procedure"), answer.get("test_name")), (WELCH, "Welch's ANOVA"))
                self.assertAlmostEqual(float(result["f_statistic"]), FROM_R["welch"][0], places=10)
                self.assertAlmostEqual(float(result["p_value"]), FROM_R["welch"][3], delta=1e-12)
                self.assertEqual(result["df_between"], 2)
                self.assertAlmostEqual(result["df_within"], FROM_R["welch"][2], places=10)

    def test_the_classical_test_is_computed_when_the_request_names_it(self):
        answer = self.one_way(anova_type="one_way_anova")
        result = answer["high_precision_result"]
        self.assertEqual((answer.get("procedure"), answer.get("test_name")), (CLASSICAL, "One-way ANOVA (equal variances)"))
        self.assertAlmostEqual(float(result["f_statistic"]), FROM_R["classical"][0], places=9)
        self.assertAlmostEqual(float(result["p_value"]), FROM_R["classical"][3], delta=1e-15)
        self.assertEqual((result["df_between"], result["df_within"]), (2, 21))
        self.assertEqual(procedures.REGISTRY[CLASSICAL].label, answer["test_name"])
        self.assertEqual(procedures.REGISTRY[WELCH].label, "Welch's ANOVA")

    def test_random_groups_get_welchs_anova_by_its_formula(self):
        rng = np.random.default_rng(2111)
        for _ in range(12):
            k = int(rng.integers(2, 6))
            groups = [[round(float(v), 4) for v in rng.normal(10 + i, 1 + 2 * rng.random(), int(rng.integers(4, 15)))] for i in range(k)]
            f, df2, p = welch_by_its_formula(groups)
            result = self.one_way(groups=groups)["high_precision_result"]
            self.assertAlmostEqual(float(result["f_statistic"]), f, delta=1e-9 * f)
            self.assertAlmostEqual(result["df_within"], df2, delta=1e-9 * df2)
            self.assertAlmostEqual(float(result["p_value"]), p, delta=1e-9 * p)

    def test_a_type_the_route_does_not_know_is_refused_with_the_list(self):
        answer = self.one_way(status=400, anova_type="banana")
        self.assertEqual(answer["details"]["anova_type"], [
            "'banana' is not a type of ANOVA this route computes. It computes: one_way, welch_anova, one_way_anova, two_way, "
            "repeated_measures, manova."])

    # ---- equal variances ------------------------------------------------------------------------------
    def from_the_engine(self, procedure, groups):
        report = self.post({"test_type": procedure, "data": groups, "declared_independent": True, "outcome_type": "continuous"}, url=CHECK)
        return [entry for entry in report["information"] + report["violations"] if entry["assumption"] == "variance_homogeneity"]

    def test_for_welchs_anova_the_check_is_information(self):
        entry = next(a for a in procedures.REGISTRY[WELCH].assumptions if a.name == "equal_variance")
        self.assertEqual((entry.on_violation, entry.why, entry.alternative), ("inform", "Not an assumption of Welch's ANOVA.", None))
        for groups, status_of_the_check in ((G, "violated"), (ALIKE, "satisfied")):
            answer = self.one_way(groups=groups)
            check = answer["assumptions"]["homogeneity"]
            self.assertEqual({key: check.get(key, "absent") for key in ("procedure", "reported_as", "reason", "counterpart", "status", "is_met", "severity")},
                             {"procedure": WELCH, "reported_as": "information", "reason": "Not an assumption of Welch's ANOVA.",
                              "counterpart": None, "status": status_of_the_check, "is_met": None, "severity": None})
            self.assertEqual(answer["recommendations"], [])
            self.assertNotIn("Consider", json.dumps(answer))
        found = self.from_the_engine(WELCH, G)
        check = self.one_way()["assumptions"]["homogeneity"]
        self.assertEqual((check.get("test_name"), check.get("test_statistic"), check.get("p_value")),
                         (found[0]["test_name"], found[0]["statistic"], found[0]["p_value"]))

    def test_for_the_classical_test_the_check_is_the_registrys_warning(self):
        entry = next(a for a in procedures.REGISTRY[CLASSICAL].assumptions if a.name == "equal_variance")
        self.assertEqual((entry.on_violation, entry.alternative), ("warn", WELCH))
        answer = self.one_way(anova_type="one_way_anova")
        check = answer["assumptions"]["homogeneity"]
        found = self.from_the_engine(CLASSICAL, G)
        self.assertEqual(len(found), 1)
        self.assertEqual({key: check.get(key, "absent") for key in ("procedure", "reported_as", "reason", "counterpart", "status", "is_met")},
                         {"procedure": CLASSICAL, "reported_as": "assumption", "reason": entry.why, "counterpart": WELCH,
                          "status": "violated", "is_met": False})
        self.assertEqual(check.get("reason"), "The pooled error variance is wrong when variances differ. Kruskal-Wallis does not fix that.")
        self.assertEqual((check.get("severity"), check.get("test_statistic"), check.get("p_value"), check.get("message")),
                         (found[0]["severity"], found[0]["statistic"], found[0]["p_value"], found[0]["message"]))
        self.assertEqual(answer["recommendations"], [])
        met = self.one_way(groups=ALIKE, anova_type="one_way_anova")["assumptions"]["homogeneity"]
        self.assertEqual((met.get("status"), met.get("is_met"), met.get("severity")), ("satisfied", True, None))

    def test_a_check_that_could_not_be_made_is_not_evaluated_and_says_why(self):
        """A group of two values: the check of equal variances is not made. It was reported as not met."""
        groups = [G[0], [5.9, 6.1], G[2]]
        for anova_type, reported_as in (("one_way", "information"), ("one_way_anova", "assumption")):
            answer = self.one_way(groups=groups, anova_type=anova_type)
            check = answer["assumptions"]["homogeneity"]
            self.assertEqual((check.get("reported_as"), check.get("status"), check.get("is_met"), check.get("severity"), check.get("p_value")),
                             (reported_as, "not_evaluated", None, None, None))
            self.assertEqual(check.get("message"), "Equality of variances was not assessed: smallest group has n = 2.")
            self.assertIsNotNone(answer["high_precision_result"]["f_statistic"])        # the test itself runs

    # ---- the post-hoc test ----------------------------------------------------------------------------
    FIELD_OF = {"tukey": "q_statistic", "bonferroni": "adjusted_p_value", "scheffe": "critical_value", "games_howell": "df"}

    def test_no_post_hoc_test_runs_unless_the_request_names_one(self):
        for body in ({}, {"anova_type": "one_way_anova"}, {"post_hoc": None}):
            answer = self.one_way(**body)
            self.assertIsNone(answer["post_hoc_results"])
            self.assertNotIn("post_hoc", answer)

    def test_the_named_post_hoc_test_runs_as_named_and_the_answer_says_what_it_assumes(self):
        self.assertEqual(POST_HOC_ASSUMES_EQUAL_VARIANCES, {"tukey": True, "bonferroni": True, "scheffe": True, "games_howell": False})
        for anova_type, welch in (("one_way", True), ("one_way_anova", False)):
            for name, assumes in POST_HOC_ASSUMES_EQUAL_VARIANCES.items():
                with self.subTest(anova_type=anova_type, post_hoc=name):
                    answer = self.one_way(anova_type=anova_type, post_hoc=name)
                    results = answer["post_hoc_results"]
                    self.assertEqual(sorted(results), ["Group_1_vs_Group_2", "Group_1_vs_Group_3", "Group_2_vs_Group_3"])
                    # the comparisons are those of the named test: each of the four has a field the others lack
                    for other, field in self.FIELD_OF.items():
                        self.assertEqual(all(field in comparison for comparison in results.values()), other == name, (name, field))
                    expected = {"name": name, "assumes_equal_variances": assumes}
                    if welch and assumes:
                        expected["note"] = POOLED_POST_HOC_WITH_WELCH
                    self.assertEqual(answer.get("post_hoc"), expected)

    def test_the_sentence_follows_from_the_request_and_not_from_the_data(self):
        """Groups of like spread get the same sentence as groups whose variances differ twelvefold."""
        self.assertEqual(self.one_way(groups=ALIKE, post_hoc="tukey").get("post_hoc"),
                         {"name": "tukey", "assumes_equal_variances": True, "note": POOLED_POST_HOC_WITH_WELCH})
        self.assertEqual(self.one_way(groups=G, post_hoc="tukey").get("post_hoc"),
                         {"name": "tukey", "assumes_equal_variances": True, "note": POOLED_POST_HOC_WITH_WELCH})
        self.assertEqual(POOLED_POST_HOC_WITH_WELCH,
                         "This post-hoc test assumes equal variances: its error term is the pooled mean square of the classical "
                         "one-way table. Welch's ANOVA does not assume them. Two requests are consistent: Welch's ANOVA with the "
                         'Games-Howell test ("post_hoc": "games_howell"), or the classical one-way ANOVA '
                         '("anova_type": "one_way_anova") with this post-hoc test.')
        # the two requests it names: neither gets the sentence
        self.assertEqual(self.one_way(post_hoc="games_howell").get("post_hoc"), {"name": "games_howell", "assumes_equal_variances": False})
        self.assertEqual(self.one_way(anova_type="one_way_anova", post_hoc="tukey").get("post_hoc"),
                         {"name": "tukey", "assumes_equal_variances": True})

    def test_a_post_hoc_test_the_route_does_not_compute_is_refused_and_named(self):
        """Four names were accepted and then ended the whole request with status 422."""
        for name in ("dunnett", "sidak", "holm", "lsd", "banana"):
            answer = self.one_way(status=400, post_hoc=name)
            self.assertEqual(answer["details"]["post_hoc"],
                             [f"'{name}' is not a post-hoc test this route computes. It computes: tukey, bonferroni, scheffe, games_howell."])
        self.one_way(status=400, post_hoc=["tukey"])
        self.one_way(groups=G[:2], status=400, post_hoc="tukey")

    # ---- effect sizes, observed power, and what is said of precision ------------------------------------
    def test_the_effect_sizes_are_those_of_the_classical_table_whichever_test_ran(self):
        eta, omega, cohen_f = effect_sizes_of_the_classical_table(G)
        welch, classical = self.one_way(), self.one_way(anova_type="one_way_anova")
        for answer in (welch, classical):
            result = answer["high_precision_result"]
            self.assertAlmostEqual(float(result["eta_squared"]), eta, places=12)
            self.assertAlmostEqual(float(result["omega_squared"]), omega, places=12)
            self.assertAlmostEqual(float(result["cohen_f"]), cohen_f, places=12)
            self.assertEqual(result.get("effect_sizes_note"), EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE)
            self.assertEqual(answer["effect_sizes"].get("note"), EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE)
            self.assertEqual(answer["effect_sizes"]["eta_squared"], result["eta_squared"])
        for key in ("ss_between", "ss_within", "ss_total", "ms_between", "ms_within", "eta_squared", "omega_squared", "cohen_f"):
            self.assertEqual(welch["high_precision_result"][key], classical["high_precision_result"][key], key)
        self.assertEqual(EFFECT_SIZES_FROM_THE_CLASSICAL_TABLE,
                         "Eta squared, omega squared and Cohen's f are computed from the sums of squares of the classical one-way table, "
                         "whichever F test ran.")

    def test_observed_power_belongs_to_the_classical_test(self):
        welch, classical = self.one_way()["high_precision_result"], self.one_way(anova_type="one_way_anova")["high_precision_result"]
        self.assertIsNone(welch["observed_power"])
        self.assertEqual(welch.get("observed_power_note"), NO_OBSERVED_POWER_WITH_WELCH)
        self.assertEqual(NO_OBSERVED_POWER_WITH_WELCH, "Observed power belongs to the classical F test. It is not reported with Welch's ANOVA.")
        self.assertGreater(float(classical["observed_power"]), 0.99)
        self.assertNotEqual(classical["observed_power_note"], NO_OBSERVED_POWER_WITH_WELCH)

    def test_fifty_digits_are_claimed_for_what_was_computed_with_them(self):
        welch, classical = self.one_way(), self.one_way(anova_type="one_way_anova")
        self.assertEqual(classical["metadata"], {"precision": 50, "algorithm": "high_precision_decimal", "version": "1.0.0"})
        self.assertEqual(welch["metadata"], {
            "version": "1.0.0",
            "f_statistic_and_p_value": {"precision": "double precision (float64)", "algorithm": "Welch's ANOVA"},
            "sums_of_squares_mean_squares_and_effect_sizes": {"precision": 50, "algorithm": "high_precision_decimal"},
        })
        # the numbers bear it out: the classical F has its 50 digits, Welch's F is a double
        self.assertGreater(len(classical["high_precision_result"]["f_statistic"]), 40)
        self.assertEqual(welch["high_precision_result"]["f_statistic"], repr(float(welch["high_precision_result"]["f_statistic"])))
        self.assertGreater(len(welch["high_precision_result"]["ss_between"]), 5)
        # a comparison with standard precision is made of the classical F test, and of nothing else
        self.assertIsNotNone(classical["standard_comparison"])
        self.assertIn("comparison", classical)
        self.assertIsNone(welch["standard_comparison"])
        self.assertNotIn("comparison", welch)
        self.assertIn("Welch's F is not their ratio", welch["high_precision_result"].get("table_note", ""))
        self.assertNotIn("table_note", classical["high_precision_result"])

    def test_welchs_anova_is_not_defined_for_a_group_without_variation_and_the_answer_says_so(self):
        groups = [G[0], [6.0] * 8, G[2]]
        answer = self.one_way(groups=groups)
        result = answer["high_precision_result"]
        self.assertEqual((result["f_statistic"], result["p_value"], result["df_within"]), (None, None, None))
        self.assertEqual(result.get("not_defined"), "Welch's ANOVA does not run: group 2 has no variation, and Welch's ANOVA weights every "
                                                    "group by the inverse of its variance.")
        self.assertEqual(answer["assumptions"]["homogeneity"].get("status"), "not_evaluated")
        self.assertIsNone(answer["assumptions"]["homogeneity"]["is_met"])
        # the classical test is defined on these groups, and is computed when it is named
        classical = self.one_way(groups=groups, anova_type="one_way_anova")["high_precision_result"]
        self.assertAlmostEqual(float(classical["f_statistic"]), float(stats.f_oneway(*groups).statistic), places=9)
        self.assertNotIn("not_defined", classical)

    def test_values_the_engine_refuses_get_its_sentence_and_no_statistic(self):
        """The engine refuses magnitudes that double precision cannot square. Welch's F is computed in
        double precision, so the answer holds the engine's sentence in its place. The classical
        table has 50 digits and is computed, when the request names the classical test."""
        groups = [[1e200 * value for value in group] for group in G]
        refusal = "the values are too large or too small in magnitude for double-precision arithmetic; express them in another unit"
        result = self.one_way(groups=groups)["high_precision_result"]
        self.assertEqual((result["f_statistic"], result["p_value"], result["df_within"], result.get("not_defined")), (None, None, None, refusal))
        classical = self.one_way(groups=groups, anova_type="one_way_anova")
        self.assertAlmostEqual(float(classical["high_precision_result"]["f_statistic"]), FROM_R["classical"][0], places=9)
        check = classical["assumptions"]["homogeneity"]
        self.assertEqual((check.get("status"), check.get("is_met"), check.get("message")), ("not_evaluated", None, f"The check was not made: {refusal}"))

    def test_a_statistic_that_is_not_finite_is_never_reported_as_a_result(self):
        from unittest import mock

        cases = ((float("nan"), float("nan")), (float("inf"), 0.0), (3.0, float("nan")), (float("nan"), 0.25))
        for shift, (statistic, p_value) in enumerate(cases, start=1):
            # each case with groups of its own: an answer is kept for a request that was seen
            groups = [[value + shift for value in group] for group in G]
            with mock.patch("core.services.cascade_engine.welch_anova", return_value=(statistic, p_value, 7.0)):
                answer = self.one_way(groups=groups)
            result = answer["high_precision_result"]
            self.assertIsNot(answer.get("_cache_hit"), True, (statistic, p_value))
            self.assertEqual((result["f_statistic"], result["p_value"], result["df_within"]), (None, None, None), (statistic, p_value))
            self.assertEqual(result.get("not_defined"), "Welch's ANOVA has no finite statistic on these data.")
        # and a finite statistic from the same function is reported
        with mock.patch("core.services.cascade_engine.welch_anova", return_value=(3.0, 0.25, 7.0)):
            result = self.one_way(groups=[[value + 9 for value in group] for group in G])["high_precision_result"]
        self.assertEqual((result["f_statistic"], result["p_value"], result["df_within"]), ("3.0", "0.25", 7.0))

    def test_the_other_designs_are_as_they_were(self):
        two_way = self.post({"anova_type": "two_way", "groups": [G[0], G[1], G[2], ALIKE[2]], "factor1_levels": ["a", "b"], "factor2_levels": ["x", "y"]})
        self.assertNotIn("procedure", two_way)
        self.assertNotIn("test_name", two_way)
        self.assertEqual(sorted(two_way["assumptions"]["homogeneity"]), ["confidence", "details", "is_met", "p_value", "test_statistic", "warning_message"])
        repeated = self.post({"anova_type": "repeated_measures", "groups": G})
        self.assertNotIn("procedure", repeated)

    def test_the_example_of_the_api_documentation_is_answered_as_it_says(self):
        from pathlib import Path

        from django.conf import settings

        from api.v1.serializers import ANOVARequestSerializer

        text = (Path(settings.BASE_DIR).parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        example = text[text.index("#### Example: One-way ANOVA"):text.index("### Regression Analysis")]
        blocks = example.split("```json\n")
        self.assertEqual(len(blocks), 3)
        self.assertEqual(blocks[1].split("\n", 1)[0], "POST /api/v1/stats/anova/")
        request = json.loads(blocks[1].split("```")[0].split("\n", 1)[1])
        shown = json.loads(blocks[2].split("```")[0])
        answer = self.post(request)

        def same(given, written, where):
            if isinstance(written, dict):
                self.assertEqual(sorted(given), sorted(written), where)
                for key, value in written.items():
                    same(given[key], value, f"{where}.{key}")
            elif isinstance(written, str) and written.endswith("..."):
                self.assertTrue(str(given).startswith(written[:-3]), (where, given, written))
                self.assertGreaterEqual(sum(character.isdigit() for character in written), 10, where)
            elif isinstance(written, float):
                self.assertAlmostEqual(given, written, delta=1e-9 * abs(written), msg=where)
            else:
                self.assertEqual(given, written, where)

        for key in ("anova_type", "procedure", "test_name", "post_hoc", "metadata", "recommendations"):
            same(answer[key], shown[key], key)
        same(answer["assumptions"]["homogeneity"], shown["assumptions"]["homogeneity"], "assumptions.homogeneity")
        for key, written in shown["high_precision_result"].items():
            same(answer["high_precision_result"][key], written, f"high_precision_result.{key}")
        self.assertEqual(list(shown["post_hoc_results"]), ["Group_1_vs_Group_2"])
        same(answer["post_hoc_results"]["Group_1_vs_Group_2"], shown["post_hoc_results"]["Group_1_vs_Group_2"], "post_hoc_results")
        self.assertEqual(len(answer["post_hoc_results"]), 3)
        # what the example shows is Welch's ANOVA with the comparisons that do not pool the variances
        self.assertEqual((request["anova_type"], shown["procedure"], shown["post_hoc"]),
                         ("one_way", WELCH, {"name": "games_howell", "assumes_equal_variances": False}))
        self.assertTrue(shown["high_precision_result"]["f_statistic"].startswith("14.10572345"))
        # the names the text lists are the names the route reads
        self.assertEqual(ANOVARequestSerializer.ANOVA_TYPES, ["one_way", "welch_anova", "one_way_anova", "two_way", "repeated_measures", "manova"])
        self.assertEqual(ANOVARequestSerializer.POST_HOC_TESTS, ["tukey", "bonferroni", "scheffe", "games_howell"])
        flat = " ".join(example.split())
        for needed in ('`"one_way"`, or no type, is the one-way design, and it is computed with Welch\'s ANOVA. `"welch_anova"` names that '
                       'test, and `"one_way_anova"` names the classical one-way F test, which pools the variances of the groups. The other '
                       'types are `"two_way"`, `"repeated_measures"` and `"manova"`.',
                       '`post_hoc` is optional: `"tukey"`, `"bonferroni"`, `"scheffe"` or `"games_howell"`.',
                       "The Tukey and the Games-Howell comparisons hold no p-value"):
            self.assertIn(needed, flat)
        for name, holds in (("tukey", {"mean_difference", "standard_error", "q_statistic", "significant"}),
                            ("games_howell", {"mean_difference", "t_statistic", "df", "standard_error"}),
                            ("bonferroni", {"mean_difference", "t_statistic", "p_value", "adjusted_p_value", "significant"}),
                            ("scheffe", {"mean_difference", "test_statistic", "critical_value", "significant"})):
            for comparison in self.one_way(post_hoc=name)["post_hoc_results"].values():
                self.assertEqual(set(comparison), holds, name)

    def test_the_cached_answers_of_the_older_default_are_not_served(self):
        self.assertGreaterEqual(CACHE_SCHEMA_VERSION, 9)


@override_settings(**SETTINGS)
class ThePageAndTheServerTest(TestCase):
    """The tests of the one-way design of /modules/anova render answers that were captured from the
    route (frontend/src/modules/__tests__/fixtures/oneWayAnswers.json). They are the server's answers still."""

    client_class = AnErrorIsAnAnswer

    def same(self, given, captured, where):
        if isinstance(captured, dict):
            self.assertEqual(sorted(given), sorted(captured), where)
            for key, value in captured.items():
                self.same(given[key], value, f"{where}.{key}")
        elif isinstance(captured, list):
            self.assertEqual(len(given), len(captured), where)
            for index, value in enumerate(captured):
                self.same(given[index], value, f"{where}[{index}]")
        elif isinstance(captured, bool) or captured is None:
            self.assertIs(given, captured, where)
        elif isinstance(captured, (int, float)):
            self.assertAlmostEqual(given, captured, delta=1e-9 * max(abs(captured), 1e-300), msg=where)
        else:
            try:
                number = float(captured)
            except ValueError:
                self.assertEqual(given, captured, where)
            else:
                self.assertAlmostEqual(float(given), number, delta=1e-9 * max(abs(number), 1e-300), msg=where)

    def test_each_captured_request_gets_the_captured_answer(self):
        from pathlib import Path

        from django.conf import settings

        fixture = Path(settings.BASE_DIR).parent / "frontend/src/modules/__tests__/fixtures/oneWayAnswers.json"
        captured = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(sorted(captured), ["classical", "not_defined", "welch"])
        for name, pair in captured.items():
            response = self.client.post(URL, data=json.dumps(pair["request"]), content_type="application/json")
            self.assertEqual(response.status_code, 200, name)
            answer = response.json()
            answer.pop("_cache_hit", None)
            self.same(answer, pair["answer"], name)
        # the three are of the kind the page's tests need
        welch, classical, not_defined = (captured[name]["answer"] for name in ("welch", "classical", "not_defined"))
        self.assertEqual((welch["procedure"], classical["procedure"], not_defined["procedure"]), (WELCH, CLASSICAL, WELCH))
        self.assertEqual(captured["welch"]["request"]["anova_type"], "one_way")
        self.assertEqual(captured["welch"]["request"]["post_hoc"], "bonferroni")
        self.assertEqual(welch["post_hoc"]["note"], POOLED_POST_HOC_WITH_WELCH)
        self.assertNotIn("note", classical["post_hoc"])
        self.assertIsNone(not_defined["high_precision_result"]["f_statistic"])
        self.assertIsNotNone(not_defined["post_hoc_results"])
        self.assertGreater(max(float(c["adjusted_p_value"]) for c in welch["post_hoc_results"].values()), 1)

