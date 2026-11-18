"""KNOWN_ISSUES.md says what the code does.

The file is public. A sentence in it that the code no longer supports is a false statement about
the software, in either direction: a defect that was repaired and is still listed, or a route that
is named and does not exist. Each test below fails when the file and the code part ways, and its
message says which sentence to look at.
"""

import importlib
import re
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.test import SimpleTestCase
from django.urls import Resolver404, resolve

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
        # The first section is about two tests that ARE Guardian procedures. Everything after the heading on what
        # Guardian assesses is outside the registry, and each entry there says so in its title.
        ours, others = self.text.split("\n## What Guardian assesses, and what it does not\n")
        entries = re.findall(r"^### (.+)$", others, re.M)
        self.assertGreaterEqual(len(entries), 10)
        for entry in entries:
            self.assertTrue(entry.endswith(f"({scope.NOT_ASSESSED})"), entry)
        about_the_two_tests = re.findall(r"^### (.+)$", ours, re.M)
        self.assertEqual(len(about_the_two_tests), 5)
        for entry in about_the_two_tests:
            self.assertNotIn(scope.NOT_ASSESSED, entry)
        self.assertIn("## The Wilcoxon signed-rank test and the Mann-Whitney test\n\nThese two tests are Guardian procedures.", ours)
        self.assertEqual({"wilcoxon_signed_rank", "mann_whitney_u"} - set(procedures.REGISTRY), set())
        self.assertIn("**No analysis named in the sections below is one of them.", others)

    def test_the_marker_it_shows_is_the_marker_the_code_returns(self):
        marker = scope.not_assessed("lmm")["guardian"]
        self.assertIn(f'"guardian": {{"assessed": false, "status": "{marker["status"]}"}}', self.text)
        self.assertIs(marker["assessed"], False)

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

    def test_ten_against_ten_without_ties(self):
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        route = self._route(self.INDEPENDENT, group1=x, group2=y)
        engine = self._engine("mann_whitney_u", {"a": x, "b": y}, declared_independent=True)
        self.assertEqual((f"{float(route['p_value']):.6f}", route["p_value_method"]), ("0.000011", "exact"))
        self.assertEqual((f"{engine['p_value']:.5f}", engine["additional"]["method"]), ("0.00018", "normal approximation"))
        self.assertIn('the route returns 0.000011 ("exact") and the engine 0.00018 ("normal approximation").', self.flat)
        self.assertIn("the route uses the exact distribution when both groups have fewer than 20 values", self.flat)
        self.assertIn("the engine uses it when a group has at most 8 values", self.flat)

    def test_many_tied_differences(self):
        from scipy import stats

        differences = [1.0] * 6 + [-1.0] * 15
        base = [20.0 + 2.0 * i for i in range(21)]
        result = self._route(self.SIGNED, x=[b + d for b, d in zip(base, differences)], y=base)
        self.assertEqual((f"{float(result['p_value']):.4f}", result["p_value_method"]),
                         ("0.0495", "normal approximation with the correction for ties"))
        self.assertEqual(f"{stats.binomtest(6, 21, 0.5).pvalue:.4f}", "0.0784")
        self.assertIn("the result is p = 0.0495, where the exact value, that of a sign test, is 0.0784.", self.flat)
        self.assertIn('"normal approximation with the correction for ties": 14 or more non-zero differences', self.flat)
        thirteen = self._route(self.SIGNED, x=[b + d for b, d in zip(base[:13], differences[:13])], y=base[:13])
        self.assertEqual(thirteen["p_value_method"], "exact, given the ties")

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

