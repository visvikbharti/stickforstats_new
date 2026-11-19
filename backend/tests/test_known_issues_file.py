"""KNOWN_ISSUES.md says what the code does.

The file is public. A sentence in it that the code no longer supports is a false statement about
the software, in either direction: a defect that was repaired and is still listed, or a route that
is named and does not exist. Each test below fails when the file and the code part ways, and its
message says which sentence to look at.
"""

import importlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from core.guardian import procedures, scope

FILE = Path(settings.BASE_DIR).parent / "KNOWN_ISSUES.md"


class TheFileAndTheRegistryTest(SimpleTestCase):
    def setUp(self):
        self.text = FILE.read_text(encoding="utf-8")

    def test_the_procedures_it_lists_are_the_registry(self):
        start = self.text.index("Guardian has rules for")
        block = self.text[start:self.text.index("**No analysis named in the sections below", start)]
        count = int(re.search(r"Guardian has rules for (\d+) procedures", block).group(1))
        listed = re.findall(r"^- (.+)$", block, re.M)
        self.assertEqual(listed, [spec.label for spec in procedures.REGISTRY.values()])
        self.assertEqual(count, len(procedures.REGISTRY))

    def test_every_entry_carries_the_marker(self):
        # The first two sections are about tests that ARE Guardian procedures. Everything after the heading on what
        # Guardian assesses is outside the registry, and each entry there says so in its title.
        ours, others = self.text.split("\n## What Guardian assesses, and what it does not\n")
        entries = re.findall(r"^### (.+)$", others, re.M)
        self.assertGreaterEqual(len(entries), 10)
        for entry in entries:
            self.assertTrue(entry.endswith(f"({scope.NOT_ASSESSED})"), entry)
        rank_tests, rest = ours.split("\n## Differential expression (the genomics page)\n")
        expression, repeated = rest.split("\n## Repeated-measures ANOVA\n")
        about_the_two_tests = re.findall(r"^### (.+)$", rank_tests, re.M)
        self.assertEqual(about_the_two_tests, [
            "Results on tied or decimal data, with pairs that do not differ, and one-sided results differ from version 1.2.0",
            "Outside these sizes, data with very few distinct values get an approximation that rejects too often",
            "The method of the p-value is shown on one page only",
            "A page that computes the Mann-Whitney test in the browser"])
        about_expression = re.findall(r"^### (.+)$", expression, re.M)
        self.assertEqual(about_expression, [
            "One test for every gene, or none: results differ from version 1.2.0",
            "Samples of the same subject, and counts, are not analysed",
            "A t-test for each gene by itself",
            "The count of normality grades when values are missing"])
        about_repeated_measures = re.findall(r"^### (.+)$", repeated, re.M)
        self.assertEqual(about_repeated_measures, [
            "The p-value is the corrected one in every case: results differ from version 1.2.0",
            "The Repeated Measures tab of the analysis hub computes in the browser"])
        for entry in about_the_two_tests + about_expression + about_repeated_measures:
            self.assertNotIn(scope.NOT_ASSESSED, entry)
        self.assertIn("\nThis test is a Guardian procedure.", repeated)
        self.assertIn("repeated_measures_anova", procedures.REGISTRY)
        self.assertIn("## The Wilcoxon signed-rank test and the Mann-Whitney test\n\nThese two tests are Guardian procedures.", ours)
        self.assertEqual({"wilcoxon_signed_rank", "mann_whitney_u"} - set(procedures.REGISTRY), set())
        self.assertIn("\nThe test of this analysis, Welch's t-test, is a Guardian procedure.", expression)
        self.assertEqual(procedures.REGISTRY["welch_t"].label, "Welch's t-test")
        self.assertIn("**No analysis named in the sections below is one of them.", others)

    def test_the_marker_it_shows_is_the_marker_the_code_returns(self):
        marker = scope.not_assessed("lmm")["guardian"]
        self.assertIn(f'"guardian": {{"assessed": false, "status": "{marker["status"]}"}}', self.text)
        self.assertIs(marker["assessed"], False)

    def test_the_families_whose_routes_carry_the_statement(self):
        from tests.test_the_other_routes_carry_the_marker import FAMILIES, every_route, of_the_families, writes_the_marker_itself

        self.assertIn("The routes of the Bayesian tests, the p-curve, the mixed models and the intraclass correlation,\n"
                      "causal inference, survival analysis, meta-analysis, missing data, the normality tests on request\n"
                      "and the interval calculators say so in every result they return:", self.text)
        # one family of routes for each analysis the sentence names, and no other
        named = {"api/bayesian/": "Bayesian tests", "api/pcurve/": "p-curve", "api/mixed/": "mixed models",
                 "api/v1/core/mixed/": "mixed models", "api/causal/": "causal inference", "api/v1/core/causal/": "causal inference",
                 "api/v1/survival/": "survival analysis", "api/v1/meta-analysis/": "meta-analysis",
                 "api/v1/missing-data/": "missing data", "api/v1/stats/normality/": "normality tests on request",
                 "api/v1/confidence-intervals/calculate/": "interval calculators",
                 "api/v1/stats/comparison/": None}        # a route that compares nothing yet; not an analysis of its own
        self.assertEqual(set(named), set(FAMILIES))
        for words in filter(None, named.values()):
            self.assertIn(words, self.text)
        for path, callback in of_the_families():
            self.assertTrue(scope.marked_analysis(callback) or writes_the_marker_itself(callback), path)
        # and what it says of quality control
        self.assertIn("The routes of quality control return no\nGuardian field and do not carry the statement.", self.text)
        quality_control = [callback for path, callback in every_route() if path.startswith("api/v1/sqc-analysis/")]
        self.assertGreaterEqual(len(quality_control), 20)
        self.assertEqual([callback for callback in quality_control if scope.marked_analysis(callback)], [])

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
    def test_the_check_answers_such_an_analysis_with_that_statement_and_nothing_else(self):
        from django.test import Client

        self.assertIn("`POST /api/guardian/check/` answers a request that names one of these analyses with the same\n"
                      "statement and nothing else: no list of checks, no finding and no score.", self.text)
        for name in ("lmm", "bayesian_t_test", "propensity_score", "survival", "manova"):
            answer = Client().post("/api/guardian/check/", json.dumps({"test_type": name, "data": [[1.0, 2.0, 4.0], [2.0, 5.0, 9.0]]}),
                                   content_type="application/json")
            self.assertEqual(answer.status_code, 200, name)
            self.assertEqual(set(answer.json()), {"test_type", "guardian"}, name)
            self.assertEqual(answer.json()["guardian"], scope.not_assessed(name)["guardian"])

    def test_every_route_it_names_exists(self):
        routes = sorted(set(re.findall(r"`POST (/api/[a-z0-9/\-]+/)`", self.text)))
        self.assertGreaterEqual(len(routes), 15)
        for route in routes:
            with self.subTest(route=route):
                try:
                    resolve(route)
                except Resolver404:
                    self.fail(f"KNOWN_ISSUES.md names {route}, which is not a route")

    def test_it_names_no_procedure_of_the_registry_as_not_assessed(self):
        headings = " ".join(re.findall(r"^### (.+)$", self.text, re.M)).lower()
        for spec in procedures.REGISTRY.values():
            self.assertNotIn(spec.label.lower(), headings)


class WhatTheFileSaysIsStillTrueTest(SimpleTestCase):
    """One check for each sentence that a single call can decide. When one of them fails, the
    defect was repaired: take its sentence out of KNOWN_ISSUES.md in the same commit."""

    def setUp(self):
        self.text = FILE.read_text(encoding="utf-8")

    def test_the_two_older_routes_that_fail_on_import(self):
        package = importlib.import_module("core.services.mixed_models")
        self.assertIn("`POST /api/mixed/icc/` fails on every request: it imports two names", self.text)
        self.assertEqual([hasattr(package, name) for name in ("icc_for_multilevel_decision", "calculate_design_effect")], [False, False])
        self.assertIn("`POST /api/mixed/lmm/fit/` fails on every request for the same reason (two other names)", self.text)
        self.assertEqual([hasattr(package, name) for name in ("calculate_variance_partition", "generate_model_equation")], [False, False])

    def test_the_default_fit_has_no_aic_and_no_bic(self):
        from core.services.mixed_models import fit_linear_mixed_model

        rng = np.random.default_rng(2)
        groups = np.repeat(np.arange(8), 6)
        frame = pd.DataFrame({"x": rng.normal(size=48), "g": groups})
        frame["y"] = 1 + 0.5 * frame.x + rng.normal(0, 0.7, 8)[groups] + rng.normal(0, 1, 48)
        fit = fit_linear_mixed_model(frame, "y", ["x"], "g")
        self.assertIn("the AIC and BIC of a REML fit are not numbers", self.text)
        self.assertTrue(fit._model_result.reml)
        self.assertTrue(np.isnan(fit.aic) and np.isnan(fit.bic))

    def test_one_shrinkage_factor_for_groups_of_any_size(self):
        from core.services.mixed_models import fit_linear_mixed_model
        from core.services.mixed_models.random_effects import extract_random_effects

        rng = np.random.default_rng(3)
        groups = np.repeat(np.arange(8), [3, 4, 5, 6, 8, 10, 12, 14])
        frame = pd.DataFrame({"x": rng.normal(size=len(groups)), "g": groups})
        frame["y"] = 1 + 0.5 * frame.x + rng.normal(0, 0.9, 8)[groups] + rng.normal(0, 1, len(groups))
        fit = fit_linear_mixed_model(frame, "y", ["x"], "g")
        factors = set(extract_random_effects(fit).shrinkage_factors.values())
        self.assertIn("computed with a group size of 10", self.text)
        self.assertGreater(fit.random_effects_variance["Intercept"], 0)
        self.assertEqual(len(factors), 1)
        variance, residual = fit.random_effects_variance["Intercept"], fit.residual_variance
        self.assertAlmostEqual(factors.pop(), variance / (variance + residual / 10), places=4)

    def test_the_imputations_are_one_imputation_repeated_and_em_is_chained_equations(self):
        from core.missing_data_handler import MissingDataHandler

        rng = np.random.default_rng(4)
        table = pd.DataFrame(rng.normal(size=(30, 3)), columns=list("abc"))
        table.iloc[::4, 1] = np.nan
        handler = MissingDataHandler()
        several = handler.mice_imputation(table, n_imputations=3, max_iter=3, random_state=7)["imputations"]
        self.assertIn("the imputations it returns are one imputation repeated", self.text)
        self.assertEqual(several[0], several[1])
        self.assertEqual(several[1], several[2])
        em = handler.em_imputation(table, max_iter=3)
        self.assertIn('labels the result "EM Algorithm"', self.text)
        self.assertEqual((em["method"], em["converged"]), ("EM Algorithm", True))
        self.assertEqual(em["imputed_data"], handler._impute_mice(table, max_iter=3).values.tolist())

    def test_the_bayes_factor_of_two_observations(self):
        from core.services.bayesian.bayesian_correlation import _compute_correlation_bf

        self.assertIn("also with fewer than three observations", self.text)
        self.assertEqual(_compute_correlation_bf(1.0, 2), float("inf"))
        self.assertEqual(_compute_correlation_bf(-0.9999, 2), float("inf"))

    def test_a_negative_variance_component_is_set_to_zero_in_the_icc(self):
        from core.services.mixed_models.icc import calculate_icc

        # raters closer than chance: the rater mean square is below the error mean square
        rng = np.random.default_rng(1)
        table = rng.normal(10, 2, (12, 1)) + rng.normal(0, 1.5, (12, 4))
        table = table - table.mean(axis=0) * 0.97
        n, k = table.shape
        subjects = k * np.sum((table.mean(axis=1) - table.mean()) ** 2) / (n - 1)
        raters = n * np.sum((table.mean(axis=0) - table.mean()) ** 2) / (k - 1)
        error = (np.sum((table - table.mean()) ** 2) - (n - 1) * subjects - (k - 1) * raters) / ((n - 1) * (k - 1))
        self.assertLess(raters, error)
        self.assertIn("an estimate\n  that comes out negative is set to zero", self.text)
        self.assertIn("`ICC(2,1)` and `ICC(2,k)` equal `ICC(3,1)` and `ICC(3,k)`", self.text)
        shrout_fleiss = (subjects - error) / (subjects + (k - 1) * error + k * (raters - error) / n)
        returned = calculate_icc(table, icc_type="ICC(2,1)").icc_value
        self.assertAlmostEqual(returned, calculate_icc(table, icc_type="ICC(3,1)").icc_value, places=12)
        self.assertGreater(shrout_fleiss - returned, 0.005)
        # no reliability: the coefficient is zero, and its interval reaches below zero
        none = calculate_icc(np.random.default_rng(3).normal(0, 1, (10, 3)), icc_type="ICC(1,1)")
        self.assertEqual(none.icc_value, 0.0)
        self.assertLess(none.ci_lower, 0.0)
        self.assertIn("can lie partly below zero next to a coefficient of zero", self.text)

    def test_the_icc_forms_the_page_offers_are_forms_the_server_has(self):
        from core.services.mixed_models.icc import ICC_TYPES

        page = (Path(settings.BASE_DIR).parent / "frontend" / "src" / "modules" / "MixedModelsModule.jsx").read_text(encoding="utf-8")
        block = page[page.index("const ICC_TYPES = {"):]
        offered = re.findall(r"'(ICC\([^']*\))':", block[:block.index("};")])
        self.assertIn("offers `ICC(2,1)`, `ICC(1,k)`, `ICC(2,k)` and `ICC(3,k)`", self.text)
        self.assertEqual(offered, ["ICC(2,1)", "ICC(1,k)", "ICC(2,k)", "ICC(3,k)"])
        self.assertEqual([name for name in offered if name not in ICC_TYPES], [])
        self.assertIn("computes `ICC(1,1)` and `ICC(3,1)`; the page does not offer them", self.text)
        self.assertEqual(sorted(set(ICC_TYPES) - set(offered)), ["ICC(1,1)", "ICC(3,1)"])

    def test_the_random_effects_route_sends_no_standard_error(self):
        from rest_framework.test import APIClient

        rng = np.random.default_rng(5)
        groups = np.repeat(np.arange(8), 6)
        x = rng.normal(size=48)
        y = 1.0 + 0.5 * x + rng.normal(0, 0.8, 8)[groups] + rng.normal(0, 0.5, 48)
        body = {"data": {"y": [float(v) for v in y], "x": [float(v) for v in x], "g": [int(v) for v in groups]},
                "outcome": "y", "fixed_effects": ["x"], "grouping_var": "g", "random_effects": {"intercept": True, "slopes": []}}
        response = APIClient().post("/api/v1/core/mixed/lmm/random-effects/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertIn("without a standard error and\n  without an interval: the server sends neither", self.text)
        self.assertEqual({tuple(v) for v in results["blups"].values()}, {("Group",)})
        self.assertEqual([key for key in results if "se" == key or "std" in key or key.startswith("ci")], [])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheSixViewSetsOfQualityControlTest(TestCase):
    """One request to every route of the six view sets, with every method the route has. When one
    of them is answered otherwise than the entry says, the entry is out of date."""
    SIX = ("control-charts", "process-capability", "acceptance-sampling", "msa", "economic-design", "spc-implementation")
    DATASET = "00000000-0000-4000-8000-000000000001"
    ONE = "00000000-0000-4000-8000-000000000002"
    BODIES = {
        ("control-charts", "create"): {"dataset_id": DATASET, "chart_type": "i_mr", "parameter_column": "value"},
        ("process-capability", "create"): {"dataset_id": DATASET, "parameter_column": "value", "lower_spec_limit": 1.0,
                                           "upper_spec_limit": 9.0},
        ("acceptance-sampling", "create"): {"plan_type": "single", "lot_size": 1000, "aql": 1.0, "ltpd": 5.0},
        ("msa", "create"): {"dataset_id": DATASET, "msa_type": "gage_rr", "parameter_column": "value", "part_column": "part",
                            "operator_column": "operator"},
        ("economic-design", "create"): {"chart_type": "xbar"},
        ("spc-implementation", "create"): {"plan_type": "roadmap"},
        ("acceptance-sampling", "compare_plans"): [ONE, ONE],
        ("economic-design", "compare_alternatives"): {
            "process_parameters": {"mean_time_to_failure": 100, "shift_size": 2.0, "std_dev": 1.0, "hourly_production": 100},
            "cost_parameters": {"sampling_cost": 5.0, "fixed_sampling_cost": 10.0, "false_alarm_cost": 200.0,
                                "hourly_defect_cost": 500.0, "finding_cost": 250.0},
            "alternatives": [{"sample_size": 3, "sampling_interval": 1.0, "k_factor": 3.0},
                             {"sample_size": 5, "sampling_interval": 0.5, "k_factor": 2.5}]},
        ("economic-design", "calculate_roi"): {"initial_investment": 10000, "monthly_costs": [500] * 24,
                                               "monthly_benefits": [1500] * 24, "time_horizon": 24},
    }
    # The actions that the entry says do answer, and the one that is answered 400.
    ANSWERED = {("economic-design", "calculate_roi"), ("economic-design", "compare_alternatives"),
                ("economic-design", "cost_of_quality"), ("spc-implementation", "industry_recommendations")}
    ANSWERED_400 = {("acceptance-sampling", "compare_plans")}
    ON_ONE_KEPT_ANALYSIS = {"plot_data", "recommendations", "oc_curve", "assessment_report"}
    QUICK = {
        "quick-control-chart": {"measurements": [10.1, 9.8, 10.3, 10.0, 9.7, 10.2, 10.4, 9.9, 10.1, 10.0, 9.6, 10.2]},
        "quick-capability": {"measurements": [10.1, 9.8, 10.3, 10.0, 9.7, 10.2, 10.4, 9.9, 10.1, 10.0, 9.6, 10.2],
                             "lower_spec_limit": 9.0, "upper_spec_limit": 11.0},
        "quick-sampling": {"lot_size": 1000, "aql": 1.0, "ltpd": 5.0},
        "quick-msa": {"msa_type": "gage_rr", "measurements": {
            f"part{p}": {f"operator{o}": [10.0 + p + 0.1 * o + 0.05 * r for r in range(3)] for o in range(3)}
            for p in range(5)}},
    }

    def setUp(self):
        self.text = FILE.read_text(encoding="utf-8")
        self.entry = self.text[self.text.index("### The routes that keep an analysis do not work"):]
        user = get_user_model().objects.create_user(username="reader", email="reader@example.org", password="x" * 14)
        # the answer a visitor gets, not the exception the test client would raise in its place
        self.client = APIClient(raise_request_exception=False)
        self.client.force_authenticate(user=user)

    def _every_request(self):
        """(view set, action, method) -> the answer, for every route the router makes for the six."""
        from sqc_analysis.api.urls import router

        answers = {}
        for pattern in router.urls:
            text = str(pattern.pattern)
            if pattern.callback.cls.__name__ == "APIRootView" or "format" in text:
                continue
            name = text.strip("^$").split("/")[0]
            path = "/api/v1/sqc-analysis/" + text.strip("^$").replace("(?P<pk>[^/.]+)", self.ONE)
            # a copy: answering a request adds "head" and "options" to the mapping
            for method, action in list(pattern.callback.actions.items()):
                if method in ("head", "options"):
                    continue
                if method in ("post", "put", "patch"):
                    body = json.dumps(self.BODIES.get((name, action), {}))
                    answers[name, action, method] = getattr(self.client, method)(path, body, content_type="application/json")
                else:
                    answers[name, action, method] = getattr(self.client, method)(path)
        return answers

    def test_the_entry_names_the_six_and_they_need_a_sign_in(self):
        self.assertIn("which need\n  a sign-in.", self.entry)
        for name in self.SIX:
            route = f"/api/v1/sqc-analysis/{name}/"
            self.assertIn(f"`{route}`", self.entry)
            self.assertEqual(APIClient().get(route).status_code, 401, route)

    def test_what_every_request_to_the_six_is_answered(self):
        self.assertIn("creating an analysis, listing the analyses, reading, changing and deleting\n  one are answered 500, "
                      "and so are the four actions on one kept analysis (`plot_data`,\n  `recommendations`, `oc_curve`, "
                      "`assessment_report`). `acceptance-sampling/compare_plans/` is\n  answered 400 with the text of an "
                      "internal error.", self.entry)
        self.assertIn("- **What does answer:** four actions that take everything from the request:\n  "
                      "`economic-design/calculate_roi/`, `economic-design/compare_alternatives/`,\n  "
                      "`economic-design/cost_of_quality/` and `spc-implementation/industry_recommendations/`.", self.entry)
        answers = self._every_request()
        self.assertEqual({name for name, _, _ in answers}, set(self.SIX))
        expected = {key: 200 if key[:2] in self.ANSWERED else 400 if key[:2] in self.ANSWERED_400 else 500 for key in answers}
        self.assertEqual({key: answer.status_code for key, answer in answers.items()}, expected)
        # what the entry counts and names
        standard = {"create", "list", "retrieve", "update", "partial_update", "destroy"}
        others = {key[:2] for key in answers if key[1] not in standard}
        self.assertEqual({action for _, action in others - self.ANSWERED - self.ANSWERED_400}, self.ON_ONE_KEPT_ANALYSIS)
        self.assertEqual(len(self.ANSWERED), 4)
        self.assertEqual(sum(status == 500 for status in expected.values()), 40)
        self.assertIn("Cannot resolve keyword", answers["acceptance-sampling", "compare_plans", "post"].content.decode())

    def test_nothing_is_kept(self):
        from sqc_analysis import models

        self.assertIn("Nothing is computed and nothing is kept.", self.entry)
        self._every_request()
        for model in (models.ControlChartAnalysis, models.ProcessCapabilityAnalysis, models.AcceptanceSamplingPlan,
                      models.MeasurementSystemAnalysis, models.EconomicDesignAnalysis, models.SPCImplementationPlan):
            self.assertEqual(model.objects.count(), 0, model.__name__)

    def test_the_three_records_the_views_were_written_for_are_not_models(self):
        from sqc_analysis.api import views

        self.assertIn("a data set, a\n  session and a result record that this module does not have", self.entry)
        for name in ("Dataset", "AnalysisSession", "AnalysisResult"):
            self.assertFalse(hasattr(getattr(views, name), "objects"), name)

    def test_the_four_routes_it_points_to_compute(self):
        for name, body in self.QUICK.items():
            route = f"/api/v1/sqc-analysis/{name}/"
            self.assertIn(f"`POST {route}`", self.entry)
            # without a sign-in: they are open
            answer = APIClient().post(route, json.dumps(body), content_type="application/json")
            self.assertEqual(answer.status_code, 200, (route, answer.content[:300]))
            self.assertEqual(answer.json()["status"], "success", route)


class TheTwoRankTestsTest(SimpleTestCase):
    """The first section of the file: what the two routes and the engine answer today."""

    SIGNED, INDEPENDENT, ENGINE = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/mann-whitney/", "/api/v1/autonomous/cascade/"
    BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
    AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]
    SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def setUp(self):
        from django.test import Client

        self.client = Client()
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())

    def _post(self, url, **body):
        import json

        return self.client.post(url, json.dumps(body), content_type="application/json", secure=True)

    def _route(self, url, **body):
        response = self._post(url, **body)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["high_precision_result"]

    def _engine(self, test, data, **declared):
        response = self._post(self.ENGINE, test=test, data=data, outcome_type="continuous", **declared)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["result"]

    def test_the_seven_pairs(self):
        self.assertIn("before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4", self.flat)
        self.assertIn('both return 0.453125 ("exact, given the ties") in every unit.', self.flat)
        forms = ((self.BEFORE, self.AFTER), ([round(v * 10) for v in self.BEFORE], [round(v * 10) for v in self.AFTER]),
                 ([v / 1000 for v in self.BEFORE], [v / 1000 for v in self.AFTER]))
        for before, after in forms:
            route = self._route(self.SIGNED, x=before, y=after)
            self.assertEqual((float(route["p_value"]), route["p_value_method"]), (0.453125, "exact, given the ties"))
            engine = self._engine("wilcoxon_signed_rank", {"before": before, "after": after}, matched=True)
            self.assertEqual((engine["p_value"], engine["additional"]["method"]), (0.453125, "exact, given the ties"))

    def test_pairs_that_do_not_differ_ties_and_a_one_sided_request(self):
        same = self._route(self.SIGNED, x=[3] * 9 + [1, 2, 3, 4, 5], y=[3] * 9 + [2, 4, 6, 8, 10])
        self.assertEqual(float(same["p_value"]), 0.0625)
        self.assertIn("got p = 0.000122 and get 0.0625.", self.flat)
        tied = self._route(self.INDEPENDENT, group1=[1, 1, 2], group2=[3, 3, 3, 4])
        self.assertEqual(f"{float(tied['p_value']):.4f}", "0.0571")
        self.assertIn("got 0.0416 from the Mann-Whitney route and gets 0.0571.", self.flat)
        low = [10.1, 11.4, 9.8, 12.3, 10.9, 11.7, 9.5, 12.8, 10.4, 11.1]
        high = [11.2, 12.7, 11.3, 14.0, 12.8, 13.8, 11.8, 15.3, 13.1, 14.0]
        self.assertEqual(float(self._route(self.SIGNED, x=high, y=low, alternative="greater")["p_value"]), 1 / 2 ** 10)
        self.assertIn('the first sample lies above the second, "greater" returned p = 1.', self.flat)

    def test_an_option_that_asks_for_another_computation(self):
        self.assertIn('answer 400 to an option that asks for another computation: `zero_method` "pratt" or "zsplit", '
                      "`correction` true, `use_continuity` false.", self.flat)
        for url, body in ((self.SIGNED, dict(x=self.BEFORE, y=self.AFTER, zero_method="pratt")),
                          (self.SIGNED, dict(x=self.BEFORE, y=self.AFTER, zero_method="zsplit")),
                          (self.SIGNED, dict(x=self.BEFORE, y=self.AFTER, correction=True)),
                          (self.INDEPENDENT, dict(group1=[1, 1, 2], group2=[3, 3, 3, 4], use_continuity=False))):
            self.assertEqual(self._post(url, **body).status_code, 400, body)

    def test_the_sizes_and_ten_against_ten_without_ties(self):
        from core.guardian import router

        self.assertEqual((router.SIGNED_RANK_EXACT_UP_TO, router.MANN_WHITNEY_EXACT_BOTH_UP_TO, router.MANN_WHITNEY_EXACT_SMALLER_UP_TO,
                          router.MANN_WHITNEY_EXACT_LARGER_UP_TO), (500, 50, 8, 1000))
        self.assertIn("an exact p-value for up to 500 non-zero differences, and the Mann-Whitney test when both groups have at most "
                      "50 values, or the smaller at most 8 and the larger at most 1,000.", self.flat)
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        route = self._route(self.INDEPENDENT, group1=x, group2=y)
        engine = self._engine("mann_whitney_u", {"a": x, "b": y}, declared_independent=True)
        self.assertEqual((f"{float(route['p_value']):.6f}", route["p_value_method"]), ("0.000011", "exact"))
        self.assertEqual((f"{engine['p_value']:.6f}", engine["additional"]["method"]), ("0.000011", "exact"))
        self.assertIn('the route of version 1.2.0 returns 0.000011 and its engine 0.00018; both return 0.000011 now ("exact").', self.flat)
        from scipy import stats

        # what the engine of version 1.2.0 returned: SciPy's own choice for two untied groups of ten, the normal approximation
        self.assertEqual(f"{float(stats.mannwhitneyu(x, y, alternative='two-sided', method='asymptotic').pvalue):.5f}", "0.00018")

    def test_six_positive_and_fifteen_negative_differences_of_one_size(self):
        from scipy import stats

        from tests import rank_counts

        differences = [1.5] * 6 + [-1.5] * 15
        base = [20.0 + 2.0 * i for i in range(21)]
        first = [b + d for b, d in zip(base, differences)]
        route = self._route(self.SIGNED, x=first, y=base)
        engine = self._engine("wilcoxon_signed_rank", {"a": first, "b": base}, matched=True)
        self.assertEqual((f"{float(route['p_value']):.4f}", route["p_value_method"]), ("0.0784", "exact, given the ties"))
        self.assertEqual((f"{engine['p_value']:.4f}", engine["additional"]["method"]), ("0.0784", "exact, given the ties"))
        self.assertEqual(f"{stats.binomtest(6, 21, 0.5).pvalue:.4f}", "0.0784")
        self.assertIn("the signed-rank route of version 1.2.0 returns p = 0.0888 and its engine, with SciPy 1.17.1, 0.0495; both return "
                      '0.0784 now ("exact, given the ties").', self.flat)
        # what the two did: the engine took SciPy's normal approximation; the route read the statistic, 66, from the
        # distribution of 21 untied ranks (here: the ranks 1 to 11 positive, which sum to 66)
        self.assertEqual(f"{float(stats.wilcoxon(differences, method='approx').pvalue):.4f}", "0.0495")
        lower, _ = rank_counts.signed_rank_tails([float(r) if r <= 11 else -float(r) for r in range(1, 22)])
        self.assertEqual(f"{float(2 * lower):.4f}", "0.0888")

    def test_very_few_distinct_values_outside_the_sizes(self):
        from fractions import Fraction

        from scipy import stats

        from tests import rank_counts

        def largest_level(n1, n2):
            """Two distinct values: over every split of the n1 + n2 values, the largest chance that the approximate
            p-value is below 0.05 when the groups do not differ (the count in group 1 is hypergeometric)."""
            n, best = n1 + n2, 0.0
            for m in range(1, n):
                level = 0.0
                for a in range(max(0, m - n2), min(m, n1) + 1):
                    x, y = [1.0] * a + [0.0] * (n1 - a), [1.0] * (m - a) + [0.0] * (n2 - m + a)
                    if stats.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic").pvalue < 0.05:
                        level += float(stats.hypergeom.pmf(a, n, m, n1))
                best = max(best, level)
            return best

        self.assertEqual((f"{largest_level(51, 51):.3f}", f"{largest_level(9, 51):.3f}"), ("0.118", "0.150"))
        self.assertIn("in up to 11.8% of samples; with 9 against 51, in up to 15.0%.", self.flat)
        nine, fifty_one = [1.0] + [0.0] * 8, [0.0] * 51
        route = self._route(self.INDEPENDENT, group1=nine, group2=fifty_one)
        self.assertEqual((f"{float(route['p_value']):.3f}", route["p_value_method"]),
                         ("0.020", "normal approximation with the correction for ties"))
        self.assertEqual(rank_counts.twice_the_smaller(*rank_counts.rank_sum_tails(nine, fifty_one)), Fraction(3, 10))
        self.assertIn("gets p = 0.020, where the exact value is 0.30.", self.flat)
        # inside the sizes the same kind of data is counted
        inside = self._route(self.INDEPENDENT, group1=[1.0] + [0.0] * 8, group2=[0.0] * 50)
        self.assertEqual(inside["p_value_method"], "exact, given the ties")
        self.assertEqual(float(inside["p_value"]), float(rank_counts.twice_the_smaller(*rank_counts.rank_sum_tails([1.0] + [0.0] * 8, [0.0] * 50))))

    def test_where_the_method_is_shown(self):
        def read(rel):
            return (self.SRC / rel).read_text(encoding="utf-8")

        self.assertIn("The page `/modules/nonparametric-real` and the question page do not, and the hub's code-export and "
                      "debugger panels are handed the method and do not print it.", self.flat)
        tab = read("components/statistical-analysis/statistical-tests/NonParametricTests.jsx")
        self.assertIn("label={methodChipLabel(result)}", tab)
        self.assertEqual(tab.count("pValueMethod: pValueMethodOf(result),"), 2)
        for rel in ("modules/NonParametricTestsRealProfessional.jsx", "components/autonomous/PlainEnglishResults.jsx",
                    "components/common/CodeExportPanel.jsx", "components/statistical-debugger/DebuggerPanel.jsx"):
            page = read(rel)
            for name in ("p_value_method", "pValueMethod", "additional.method"):
                self.assertNotIn(name, page, rel)

    def test_the_page_that_computes_in_the_browser(self):
        page = (self.SRC / "components/statistics/AdvancedStatisticalTests.jsx").read_text(encoding="utf-8")
        self.assertIn("const performMannWhitney = (data1, data2) => {", page)
        self.assertIn("const sU = Math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12);", page)        # no correction for ties
        self.assertIn("const z = (U - mU) / sU;", page)                                   # no continuity correction
        body = page[page.index("const performMannWhitney = (data1, data2) => {"):]
        self.assertNotIn("api", body[:body.index("return {")].lower())
        statistics = (self.SRC / "pages/StatisticsPage.jsx").read_text(encoding="utf-8")
        self.assertIn('<Route path="/advanced-tests" element={<AdvancedStatisticalTests />} />', statistics)
        self.assertIn("{ path: '/statistics/*', component: StatisticsPage,", (self.SRC / "routes/routeConfig.js").read_text(encoding="utf-8"))
        self.assertIn("- **Where:** `/statistics/advanced-tests`.", FILE.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class DifferentialExpressionTest(TestCase):
    """The section on the genomics routes: what they answer today, and what the code of version 1.2.0 answered."""

    URL, VOLCANO = "/api/v1/genomics/differential-expression/", "/api/v1/genomics/volcano-plot/"
    GENES = {
        "silent": ([0.0, 0.0, 0.0], [4.1, 5.3, 6.0]),
        "far": ([1.1, 1.3, 1.2, 1.4, 9.8, 1.2], [2.9, 3.4, 3.1, 3.3, 3.0, 3.6]),
        "unequal": ([5.0, 5.1, 4.9, 5.0, 5.1, 4.9], [2.0, 9.5, 5.5, 12.0, 1.0, 7.9]),
        "neither": ([5.1, 4.8, 5.6, 5.0, 4.7, 5.3], [6.0, 5.6, 6.3, 5.9, 6.4, 5.7]),
    }

    def setUp(self):
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())
        rng = np.random.default_rng(1911)
        self.matrix = np.abs(rng.normal(5, 1, (4, 10))) + 1
        self.matrix[0, :5] += 6
        self.body = {"expression_matrix": self.matrix.tolist(), "sample_groups": ["treated"] * 5 + ["untreated"] * 5,
                     "declared_independent": True}

    def _post(self, url=None, **changes):
        body = {key: value for key, value in {**self.body, **changes}.items() if value is not ...}
        response = self.client.post(url or self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def _now(self, first, second):
        """The p-value of one gene, as the route answers it today."""
        status, answer = self._post(expression_matrix=[first + second], sample_groups=["a"] * len(first) + ["b"] * len(second))
        self.assertEqual((status, answer["gene_results"][0]["test_used"]), (200, "welch_t"))
        return f"{answer['gene_results'][0]['raw_p_value']:.3g}"

    def test_the_four_genes(self):
        from scipy import stats

        self.assertIn(
            "Four genes, by the code of version 1.2.0 and now. 0, 0, 0 against 4.1, 5.3, 6.0 (a gene that is silent in one "
            "group): Student's t-test, p = 0.000758, with SciPy 1.11.3 and 1.17.1, and the Mann-Whitney test, p = 0.0636, with "
            "SciPy 1.18.1; now p = 0.0115 with all three. 1.1, 1.3, 1.2, 1.4, 9.8, 1.2 against 2.9, 3.4, 3.1, 3.3, 3.0, 3.6 (one "
            "far value): the Mann-Whitney test, p = 0.0651; now p = 0.716. 5.0, 5.1, 4.9, 5.0, 5.1, 4.9 against 2.0, 9.5, 5.5, "
            "12.0, 1.0, 7.9 (unequal variances): Welch's t-test then and now, p = 0.487. 5.1, 4.8, 5.6, 5.0, 4.7, 5.3 against "
            "6.0, 5.6, 6.3, 5.9, 6.4, 5.7: Student's t-test, p = 0.000729; now p = 0.000731.", self.flat)
        self.assertEqual([self._now(*self.GENES[name]) for name in ("silent", "far", "unequal", "neither")],
                         ["0.0115", "0.716", "0.487", "0.000731"])

        # What version 1.2.0 answered: its rule read the Shapiro-Wilk test of each group and Levene's test at 0.05, and
        # then took the p-value of one of three tests. The three, on the same values:
        def student(name):
            return f"{float(stats.ttest_ind(*self.GENES[name]).pvalue):.3g}"

        def rank(name):
            return f"{float(stats.mannwhitneyu(*self.GENES[name], alternative='two-sided', method='asymptotic').pvalue):.3g}"

        def welch(name):
            return f"{float(stats.ttest_ind(*self.GENES[name], equal_var=False).pvalue):.3g}"

        self.assertEqual((student("silent"), rank("silent")), ("0.000758", "0.0636"))
        self.assertEqual(rank("far"), "0.0651")
        self.assertEqual(welch("unequal"), "0.487")
        self.assertEqual(student("neither"), "0.000729")
        # and the pretests that sent each gene there, at 0.05, with the SciPy of this installation (1.17.1 in the lock file)

        def pretests(name):
            first, second = self.GENES[name]
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return (stats.shapiro(first).pvalue < 0.05 or stats.shapiro(second).pvalue < 0.05, stats.levene(first, second).pvalue < 0.05)

        self.assertEqual(pretests("far"), (True, False))          # normality rejected: the rank test
        self.assertEqual(pretests("unequal"), (False, True))      # variances only: Welch
        self.assertEqual(pretests("neither"), (False, False))     # neither: Student

    def test_what_a_request_has_to_say(self):
        self.assertIn("Without either the answer has status 200 and no gene is tested: `summary.test`, `gene_results` and "
                      "`volcano_data` are null, and `guardian_summary.reason` says why. Version 1.2.0 tested every request.", self.flat)
        for url in (self.URL, self.VOLCANO):
            status, answer = self._post(url, declared_independent=...)
            self.assertEqual(status, 200)
            self.assertIsNone(answer["summary"]["test"])
            self.assertIsNone(answer["volcano_data"])
            self.assertTrue(answer["guardian_summary"]["reason"])
        self.assertIsNone(self._post(declared_independent=...)[1]["gene_results"])
        # either of the two is enough
        self.assertEqual(self._post()[1]["summary"]["test"], "welch_t")
        self.assertEqual(self._post(declared_independent=..., unit_ids=[f"S{i}" for i in range(10)])[1]["summary"]["test"], "welch_t")
        self.assertIn("A script that reads the answer has to read `summary.test` first: null means that no gene was tested.", self.flat)

    def test_a_group_that_is_named_and_three_groups(self):
        self.assertIn('samples labelled "treated" and "untreated", sent without names, were compared as "control" (the treated '
                      'samples) against "treatment"', self.flat)
        self.assertIn("Such a request now gets its two labels back as the names of the two groups, and a name that is no label "
                      "is answered 400.", self.flat)
        status, answer = self._post()
        self.assertEqual((answer["summary"]["group1_name"], answer["summary"]["group2_name"]), ("treated", "untreated"))
        gene = answer["gene_results"][0]                     # higher in the treated samples
        self.assertGreater(gene["mean_group1"], gene["mean_group2"])
        self.assertEqual(self._post(group1_name="control", group2_name="treatment")[0], 400)

        self.assertIn("With three or more groups of samples, two of them are compared, and they have to be named.", self.flat)
        three = {"expression_matrix": np.hstack([self.matrix, self.matrix[:, :3]]).tolist(),
                 "sample_groups": self.body["sample_groups"] + ["other"] * 3}
        self.assertEqual(self._post(**three)[0], 400)
        status, answer = self._post(**three, group1_name="untreated", group2_name="treated")
        self.assertEqual((status, {g["test_used"] for g in answer["gene_results"]}, answer["summary"]["n_samples_not_compared"]),
                         (200, {"welch_t"}, 3))

    def test_a_gene_that_cannot_be_tested_and_a_missing_value(self):
        self.assertIn("A gene that cannot be tested (the same value in every sample, or fewer than two values in a group) has "
                      "`test_failed` true, the reason, no p-value, `significant` null, and no point on the volcano plot.", self.flat)
        rows = self.matrix.tolist()
        rows[2] = [5.0] * 10
        rows[3] = [None] * 4 + rows[3][4:]
        status, answer = self._post(expression_matrix=rows, gene_names=["G0", "G1", "FLAT", "ONE"])
        self.assertEqual(status, 200)
        for name in ("FLAT", "ONE"):
            gene = next(g for g in answer["gene_results"] if g["gene_name"] == name)
            self.assertIs(gene["test_failed"], True)
            self.assertTrue(gene["test_failure_reason"])
            self.assertEqual((gene["raw_p_value"], gene["adjusted_p_value"], gene["significant"]), (None, None, None))
            self.assertNotIn(name, {point["gene"] for point in answer["volcano_data"]})
        self.assertIn("A missing value (null) in the matrix is left out of its gene and group, and every gene says how many "
                      "values it used (`n_group1`, `n_group2`). Version 1.2.0 answered such a request 500.", self.flat)
        rows = self.matrix.tolist()
        rows[1][0] = None
        status, answer = self._post(expression_matrix=rows)
        self.assertEqual(status, 200)
        self.assertEqual([(g["n_group1"], g["n_group2"]) for g in answer["gene_results"]], [(5, 5), (4, 5), (5, 5), (5, 5)])

    def test_the_fields_that_are_gone(self):
        from tests.test_genomics_one_test_for_every_gene import FIELDS_OF_THE_OLD_RULE, every_key

        start = self.flat.index("Gone from the answer:")
        named = re.findall(r"`([a-z_]+)`", self.flat[start:self.flat.index("`guardian_summary` holds Guardian's decision", start)])
        self.assertEqual(sorted(named), sorted(FIELDS_OF_THE_OLD_RULE))
        answer = self._post()[1]
        self.assertFalse(set(every_key(answer)) & set(named))
        self.assertTrue(answer["guardian_summary"]["ruleset"])

    def test_the_level_and_the_threshold_of_the_volcano_route(self):
        self.assertIn("`summary.alpha` is the level of the request; it was 0.05 whatever was sent. A level that is not between "
                      "0 and 1 is answered 400.", self.flat)
        self.assertEqual(self._post(alpha=0.01)[1]["summary"]["alpha"], 0.01)
        for level in (0, 1, 5):
            self.assertEqual(self._post(alpha=level)[0], 400, level)
        self.assertIn("The volcano route applies the fold-change threshold it reports, 1.0 unless another is sent.", self.flat)
        small = np.random.default_rng(77).normal(5, 0.05, (10, 10))
        small[0, 5:] += 0.3
        status, answer = self._post(self.VOLCANO, expression_matrix=small.tolist())
        self.assertEqual(answer["thresholds"]["log2fc_threshold"], 1.0)
        self.assertGreater(answer["volcano_data"][0]["neg_log10_padj"], -np.log10(0.05))         # clear by its p-value
        self.assertIs(answer["volcano_data"][0]["significant"], False)                           # and inside the threshold

    def test_samples_of_the_same_subject_and_counts(self):
        self.assertIn("when the identifiers show that a subject gave more than one sample, no gene is tested", self.flat)
        self.assertIn("When one sample of every subject stands in each group, the answer names the paired t-test; this "
                      "analysis does not run it.", self.flat)
        self.assertIn("A matrix declared as counts is not tested either", self.flat)
        repeated = ["P0", "P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P7"]
        answer = self._post(declared_independent=..., unit_ids=repeated)[1]
        self.assertEqual((answer["summary"]["test"], answer["guardian_summary"]["independence"]), (None, "violated"))
        self.assertIn("random or blocking factor", answer["guardian_summary"]["reason"])
        paired = self._post(declared_independent=..., unit_ids=[f"P{i}" for i in range(5)] * 2)[1]
        self.assertEqual((paired["summary"]["test"], paired["guardian_summary"]["request_instead"]), (None, "paired_t"))
        self.assertIsNone(paired["gene_results"])
        counts = self._post(expression_matrix=np.round(self.matrix * 10).tolist(), outcome_type="count")[1]
        self.assertIsNone(counts["summary"]["test"])
        self.assertIn("edgeR or DESeq2", counts["guardian_summary"]["reason"])
        # no route of the platform takes a matrix of genes and a subject for each sample into a model
        from core.services.genomics import differential_expression

        self.assertEqual(differential_expression.TEST, "welch_t")

    def test_the_count_of_normality_grades_when_values_are_missing(self):
        from core.guardian import router

        self.assertIn("a gene with 25 values in a group of 35 samples is graded as if it had 35, where the same values sent as "
                      "a single test are graded for 25.", self.flat)
        skewed = np.random.default_rng(20261119).lognormal(0, 1.5, size=(200, 70))
        skewed[:, :10] = np.nan
        answer = self._post(expression_matrix=[[None if np.isnan(v) else float(v) for v in row] for row in skewed],
                            sample_groups=["a"] * 35 + ["b"] * 35, input_scale="linear")[1]
        counted = answer["guardian_summary"]["normality"]
        one_by_one = [router.diag_normality_per_group(router.make_context([row[:35], row[35:]])).severity for row in skewed]
        self.assertEqual({g["n_group1"] for g in answer["gene_results"]}, {25})
        # the count of the matrix has no critical grade; the single tests of the same genes have
        self.assertEqual(counted["critical"], 0)
        self.assertGreater(one_by_one.count("critical"), 100)
        # and with no value missing the two agree
        complete = np.random.default_rng(20261119).lognormal(0, 1.5, size=(200, 70))
        answer = self._post(expression_matrix=complete.tolist(), sample_groups=["a"] * 35 + ["b"] * 35)[1]
        one_by_one = [router.diag_normality_per_group(router.make_context([row[:35], row[35:]])).severity for row in complete]
        self.assertEqual(answer["guardian_summary"]["normality"]["warning"], one_by_one.count("warning"))
        self.assertEqual(answer["guardian_summary"]["normality"]["critical"], one_by_one.count("critical"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-rm"}})
class RepeatedMeasuresTest(TestCase):
    """The section on the repeated-measures ANOVA: what the routes answer today, what the code of version 1.2.0
    answered, and what the hub's tab does."""

    GENERAL, REPEATED, MANOVA = "/api/v1/stats/anova/", "/api/v1/anova/repeated-measures/", "/api/v1/multivariate/manova/"
    CONDITIONS = [
        [12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9],
        [13.0, 10.1, 14.9, 11.8, 14.4, 10.9, 13.1, 10.8],
        [19.5, 9.0, 22.4, 11.2, 25.1, 10.4, 16.0, 8.1],
    ]
    SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())

    def _post(self, url, **body):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_the_three_conditions_on_eight_subjects(self):
        import warnings

        import pingouin as pg

        self.assertIn(
            "Three conditions on eight subjects (12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9; then 13.0, 10.1, 14.9, 11.8, 14.4, "
            "10.9, 13.1, 10.8; then 19.5, 9.0, 22.4, 11.2, 25.1, 10.4, 16.0, 8.1): the code of version 1.2.0, with pingouin 0.5.5, "
            "returns `p_value` 0.0555 and `recommended_p_value` 0.1002. For the same values multiplied by 0.01 it returns "
            "`recommended_p_value` 0.0555, because its test of sphericity passes in that unit. Now `p_value` is 0.1002 in every "
            "unit.", self.flat)
        # now, in three units
        for unit in (1, 0.01, 100):
            status, answer = self._post(self.GENERAL, anova_type="repeated_measures", groups=[[v * unit for v in c] for c in self.CONDITIONS])
            result = answer["high_precision_result"]
            self.assertEqual((status, f"{result['p_value']:.4f}", f"{result['p_value_without_correction']:.4f}"), (200, "0.1002", "0.0555"), unit)
            self.assertEqual(result["p_value_method"], "Greenhouse-Geisser corrected")
        # what version 1.2.0 took its answer from: pingouin's two p-values, and pingouin's test of sphericity as the chooser
        self.assertEqual(pg.__version__, "0.5.5")

        def long(unit):
            return pd.DataFrame([{"subject": s, "condition": f"C{c}", "value": values[s] * unit}
                                 for c, values in enumerate(self.CONDITIONS) for s in range(8)])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            table = pg.rm_anova(data=long(1), dv="value", within="condition", subject="subject", detailed=True, correction=True)
            row = table[table["Source"] == "condition"].iloc[0]
            passes = {unit: bool(pg.sphericity(data=long(unit), dv="value", within="condition", subject="subject").spher) for unit in (1, 0.01)}
        self.assertEqual((f"{float(row['p-unc']):.4f}", f"{float(row['p-GG-corr']):.4f}"), ("0.0555", "0.1002"))
        self.assertEqual(passes, {1: False, 0.01: True})

    def test_the_fields_that_are_gone_and_the_one_that_is_renamed(self):
        self.assertIn("Gone from the answer: `sphericity`, `recommended_p_value` and `recommended_p_basis`. The key "
                      "`partial_eta_squared` held the generalized eta-squared, and is called `generalized_eta_squared` now.", self.flat)
        result = self._post(self.GENERAL, anova_type="repeated_measures", groups=self.CONDITIONS)[1]["high_precision_result"]
        for gone in ("sphericity", "recommended_p_value", "recommended_p_basis", "partial_eta_squared"):
            self.assertNotIn(gone, result)
        self.assertEqual(f"{result['generalized_eta_squared']:.4f}", "0.1449")

    def test_the_type_of_anova(self):
        self.assertIn("An `anova_type` that the route does not know is answered 400.", self.flat)
        self.assertIn("`POST /api/v1/anova/repeated-measures/` and `POST /api/v1/multivariate/manova/` compute the design they are "
                      "named after and answer 400 to a request that names another design or none", self.flat)
        self.assertEqual(self._post(self.GENERAL, anova_type="welch", groups=self.CONDITIONS)[0], 400)
        for url in (self.REPEATED, self.MANOVA):
            self.assertEqual(self._post(url, groups=self.CONDITIONS)[0], 400, url)
            self.assertEqual(self._post(url, anova_type="one_way", groups=self.CONDITIONS)[0], 400, url)
        self.assertEqual(self._post(self.REPEATED, anova_type="repeated_measures", groups=self.CONDITIONS)[0], 200)

    def test_the_tab_of_the_hub_that_computes_in_the_browser(self):
        self.assertIn("the tab sends the server a request that the server answers 400, so every result on it is the tab's own "
                      "calculation in the browser", self.flat)
        self.assertIn('With the setting "Auto (if needed)", which is the default, that calculation applies the '
                      "Greenhouse-Geisser correction when a quantity it computes as Mauchly's W is below 0.75", self.flat)
        tab = (self.SRC / "components/statistical-analysis/advanced-stats/RepeatedMeasuresANOVA.jsx").read_text(encoding="utf-8")
        config = (self.SRC / "config/apiConfig.js").read_text(encoding="utf-8")
        # the request of the tab, as its source builds it, and the route it is sent to
        self.assertIn("repeatedMeasures: '/v1/anova/repeated-measures/'", config)
        self.assertIn("fetch(getApiUrl(endpoints.anova.repeatedMeasures)", tab)
        for field in ("data: data,", "condition_columns: conditionColumns,", "subject_id: subjectColumn || null,", "sphericity_correction: correction"):
            self.assertIn(field, tab)
        rows = [{"subject": f"S{i}", "before": self.CONDITIONS[0][i], "during": self.CONDITIONS[1][i], "after": self.CONDITIONS[2][i]}
                for i in range(8)]
        status, answer = self._post(self.REPEATED, data=rows, condition_columns=["before", "during", "after"], subject_id="subject",
                                    sphericity_correction="auto")
        self.assertEqual(status, 400, answer)
        # what the tab does then, and what it says
        self.assertIn("const fallback = calculateClientSide();", tab)
        self.assertIn("<AlertTitle>Computed in your browser, not on the server</AlertTitle>", tab)
        self.assertIn("const [correction, setCorrection] = useState('auto');", tab)
        self.assertIn('<MenuItem value="auto">Auto (if needed)</MenuItem>', tab)
        self.assertIn("if (correction === 'auto' && sphericity.mauchlyW < 0.75) {", tab)
        self.assertIn("the tab \"Repeated Measures ANOVA\" under Advanced Statistics in the analysis hub", self.flat)
        hub = (self.SRC / "components/statistical-analysis/advanced-stats/AdvancedStatistics.jsx").read_text(encoding="utf-8")
        self.assertIn("name: 'Repeated Measures ANOVA',", hub)

