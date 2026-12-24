"""KNOWN_ISSUES.md says what the code does.

The file is public. A sentence in it that the code no longer supports is a false statement about
the software, in either direction: a defect that was repaired and is still listed, or a route that
is named and does not exist. Each test below fails when the file and the code part ways, and its
message says which sentence to look at.
"""

import importlib
import itertools
import json
import math
import re
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from scipy import stats
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.test import APITestCase

from core.guardian import procedures, scope

FILE = Path(settings.BASE_DIR).parent / "KNOWN_ISSUES.md"


def about_the_pages_of(section):
    """The entries of a section that say what a page does today (they are listed at the end of this file)."""
    return [entry for entry in re.findall(r"^### (.+)$", section, re.M) if entry in ENTRIES_OF_THE_PAGES]


class TheFileAndTheRegistryTest(SimpleTestCase):
    def setUp(self):
        self.text = FILE.read_text(encoding="utf-8")

    def test_the_procedures_it_lists_are_the_registry(self):
        flat = " ".join(self.text.split())
        start = flat.index("Guardian has rules for")
        block = flat[start:flat.index("**No analysis named below", start)].strip()
        count, listed = re.fullmatch(r"Guardian has rules for (\d+) procedures: (.+)\.", block).groups()
        self.assertEqual(listed.split("; "), [spec.label for spec in procedures.REGISTRY.values()])
        self.assertEqual(int(count), len(procedures.REGISTRY))

    def test_every_entry_carries_the_marker(self):
        # Everything after the heading on what Guardian assesses is outside the registry, and each entry there says
        # so in its title. No entry before that heading does.
        self.assertEqual(re.findall(r"^## (.+)$", self.text, re.M),
                         ["Limits of the tests", "Pages", "Routes and clients", "What Guardian assesses, and what it does not"])
        ours, others = self.text.split("\n## What Guardian assesses, and what it does not\n")
        entries = re.findall(r"^### (.+)$", others, re.M)
        self.assertEqual(entries, ENTRIES_NOT_ASSESSED)
        for entry in entries:
            self.assertTrue(entry.endswith(f"({scope.NOT_ASSESSED})"), entry)
        tests, rest = ours.split("\n## Pages\n")
        pages, routes = rest.split("\n## Routes and clients\n")
        self.assertEqual(re.findall(r"^### (.+)$", tests, re.M), ENTRIES_OF_THE_TESTS)
        self.assertEqual(re.findall(r"^### (.+)$", pages, re.M), ENTRIES_OF_THE_PAGES)
        self.assertEqual(re.findall(r"^### (.+)$", routes, re.M), ENTRIES_OF_THE_ROUTES)
        for entry in ENTRIES_OF_THE_TESTS + ENTRIES_OF_THE_PAGES + ENTRIES_OF_THE_ROUTES:
            self.assertNotIn(scope.NOT_ASSESSED, entry)
        # the tests that the first section is about are procedures of the registry
        self.assertEqual({"mann_whitney_u", "kruskal_wallis", "friedman", "spearman", "kendall", "chi_square_independence", "fisher_exact",
                          "welch_anova", "one_way_anova"} - set(procedures.REGISTRY), set())
        with_the_check = sorted(key for key, spec in procedures.REGISTRY.items()
                                if any(a.name.startswith("outliers") for a in spec.assumptions))
        self.assertEqual(with_the_check, ["independent_t", "one_sample_t", "one_way_anova", "paired_t", "pearson", "repeated_measures_anova",
                                          "welch_anova", "welch_t"])
        self.assertIn("**Where:** Guardian's check for outliers, on the t-tests, the analyses of variance and Pearson's correlation.",
                      " ".join(tests.split()))
        self.assertEqual(procedures.REGISTRY["welch_t"].label, "Welch's t-test")
        self.assertIn("**No analysis named below is one of them.", others)

    def test_the_marker_it_shows_is_the_marker_the_code_returns(self):
        marker = scope.not_assessed("lmm")["guardian"]
        self.assertIn(f'"guardian": {{"assessed": false, "status": "{marker["status"]}"}}', self.text)
        self.assertIs(marker["assessed"], False)

    def test_the_families_whose_routes_carry_the_statement(self):
        from tests.test_the_other_routes_carry_the_marker import FAMILIES, every_route, of_the_families, writes_the_marker_itself

        self.assertIn("**What counts as an analysis:** a result that a reader could report in a paper, as a finding or as "
                      "a planning number, and that rests on assumptions about data. Every route that answers with an "
                      "analysis that is not one of the procedures above says so in every result it returns:", " ".join(self.text.split()))
        # one family of routes for each analysis the sentence names, and no other
        named = {"api/bayesian/": "Bayesian tests", "api/pcurve/": "p-curve", "api/mixed/": "mixed models",
                 "api/v1/core/mixed/": "mixed models", "api/causal/": "causal inference", "api/v1/core/causal/": "causal inference",
                 "api/v1/survival/": "survival analysis", "api/v1/meta-analysis/": "meta-analysis",
                 "api/v1/missing-data/": "missing data", "api/v1/stats/normality/": "normality tests on request",
                 "api/v1/confidence-intervals/calculate/": "interval calculators",
                 "api/v1/stats/comparison/": None}        # a route that compares nothing yet; not an analysis of its own
        self.assertEqual(set(named), set(FAMILIES))
        flat = " ".join(self.text.split())
        for words in filter(None, named.values()):
            self.assertIn(words, flat)
        for path, callback in of_the_families():
            self.assertTrue(scope.marked_analysis(callback) or writes_the_marker_itself(callback), path)
        # and what it says of quality control: the four routes that compute from the request carry it
        self.assertIn("and four routes of quality control (a control chart, process capability, a measurement-system analysis, "
                      "an acceptance-sampling plan).", flat)
        quality_control = {path: scope.marked_analysis(callback) for path, callback in every_route() if path.startswith("api/v1/sqc-analysis/")}
        self.assertEqual(len(quality_control), 6)        # four that compute from the request, a simulation, demonstration data
        self.assertEqual(sorted(filter(None, quality_control.values())),
                         ["acceptance_sampling", "control_chart", "measurement_system_analysis", "process_capability"])

    def test_the_analyses_the_paragraph_names_are_marked_and_what_it_leaves_out_is_not(self):
        from tests.test_every_route_is_sorted import MARKED

        analyses = set(MARKED.values())
        # one word of the paragraph for each kind of analysis that a route is marked with outside the first families
        for words, analysis in (("power and sample-size\ncalculations", "power_analysis"), ("corrections for multiple testing", "multiplicity_correction"),
                                ("factor analysis", "factor_analysis"), ("principal components", "principal_component_analysis"),
                                ("the fit of\na distribution", "distribution_fit"), ("process capability", "process_capability"),
                                ("analysis of covariance", "ancova"), ("goodness-of-fit", "goodness_of_fit_test"), ("McNemar", "mcnemar_test"),
                                ("Cochran's Q", "cochran_q_test"), ("binomial", "binomial_test"), ("multinomial", "multinomial_test"),
                                ("Mood's median test", "mood_median_test"), ("Jonckheere-Terpstra", "jonckheere_terpstra_test"),
                                ("Page trend tests", "page_trend_test"), ("the post-hoc comparisons on ranks", "nonparametric_post_hoc"),
                                ("effect sizes of both families", "effect_size"), ("G,", "g_test")):
            self.assertIn(" ".join(words.split()), " ".join(self.text.split()))
            self.assertIn(analysis, analyses)
        flat = " ".join(self.text.split())
        self.assertIn("`POST /api/v1/stats/anova/` answers a two-way design and a MANOVA with the statement, and a one-way or a "
                      "repeated-measures ANOVA without it.", flat)
        self.assertIn("answer ordinary least squares without it, and a polynomial, logistic, ridge, lasso, robust, quantile or "
                      "stepwise regression with it.", flat)

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
    def test_the_check_answers_such_an_analysis_with_that_statement_and_nothing_else(self):
        from django.test import Client

        from core.guardian.guardian_core import GuardianCore
        guardian = GuardianCore()
        names = guardian.names_not_assessed()
        self.assertIn("`POST /api/guardian/check/` answers the name of such an analysis with the same statement and nothing else: no "
                      "list of checks, no finding and no score.", " ".join(self.text.split()))
        self.assertIn("chi_square_goodness_of_fit", names)
        api = (FILE.parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        self.assertIn("The names: " + ", ".join(f"`{name}`" for name in names) + ".", api)

        def check(name):
            return Client().post("/api/guardian/check/", json.dumps({"test_type": name, "data": [[1.0, 2.0, 4.0], [2.0, 5.0, 9.0]]}),
                                 content_type="application/json")

        for name in names:
            answer = check(name)
            self.assertEqual(answer.status_code, 200, name)
            self.assertEqual(set(answer.json()), {"test_type", "guardian"}, name)
            self.assertEqual(answer.json()["guardian"], scope.not_assessed(guardian._canonical_test_type(name))["guardian"])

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
        # the entries that carry the marker; an entry on what a page does may name a test of the registry
        headings = " ".join(heading for heading in re.findall(r"^### (.+)$", self.text, re.M)
                            if heading.endswith(f"({scope.NOT_ASSESSED})")).lower()
        for spec in procedures.REGISTRY.values():
            self.assertNotIn(spec.label.lower(), headings)


class WhatTheFileSaysIsStillTrueTest(SimpleTestCase):
    """One check for each sentence that a single call can decide. When one of them fails, the
    defect was repaired: take its sentence out of KNOWN_ISSUES.md in the same commit."""

    def setUp(self):
        self.text = " ".join(FILE.read_text(encoding="utf-8").split())

    def test_the_two_older_routes_that_fail_on_import(self):
        package = importlib.import_module("core.services.mixed_models")
        self.assertIn("`POST /api/mixed/icc/` fails on every request: it imports two names", self.text)
        self.assertEqual([hasattr(package, name) for name in ("icc_for_multilevel_decision", "calculate_design_effect")], [False, False])
        self.assertIn("`POST /api/mixed/lmm/fit/` fails on every request for the same reason (two other names)", self.text)
        self.assertEqual([hasattr(package, name) for name in ("calculate_variance_partition", "generate_model_equation")], [False, False])

    def test_the_estimate_of_a_suggested_transformation_is_not_computed_from_one(self):
        from core.guardian import transformation_engine
        from core.guardian.transformation_engine import TransformationEngine

        flat = " ".join(self.text.split())
        self.assertIn('### The "estimated p-value" of a suggested transformation is not computed from a transformation '
                      "(not assessed by Guardian)", self.text)
        # the estimate, as the code makes it: the p-value of the column times a fixed number, or a fixed number
        source = Path(transformation_engine.__file__).read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r"estimated_p = min\((0\.\d+), current_p \* (\d+)\)", source)),
                         [("0.12", "12"), ("0.15", "15"), ("0.18", "18"), ("0.20", "20")])
        fixed = re.findall(r'recommended = "(\w+)"\n(?:.*\n){2,4}?\s+estimated_p = (0\.\d+)\b(?! *\*)', source)
        self.assertEqual(sorted(set(fixed)), [("rank", "0.15")])
        self.assertIn("**What happens:** no transformation is run for either number.", flat)
        self.assertIn("improvement = min(100, ((estimated_p - p_for_score) / (0.20 - p_for_score)) * 100)", source)
        # the two columns of the entry
        right = [1.1, 1.3, 1.2, 1.9, 2.4, 1.6, 1.4, 3.8, 1.2, 7.9, 1.5, 2.2, 1.3, 12.6, 1.8, 2.9, 1.1, 4.4, 1.7, 21.3, 1.4, 2.0, 1.6, 5.5]
        left = [round(22.4 - value, 1) for value in right]
        self.assertEqual(len(right), 24)
        engine = TransformationEngine()
        said = {}
        for name, column, recommended, times in (("right", right, "boxcox", 20), ("left", left, "inverse", 12)):
            column = np.array(column)
            suggestion = engine.suggest_transformation(column, "normality")
            self.assertEqual(suggestion["recommended"], recommended)
            self.assertAlmostEqual(suggestion["current_p_value"], stats.shapiro(column).pvalue, places=14)
            self.assertAlmostEqual(suggestion["estimated_p_value"] / suggestion["current_p_value"], times, places=9)
            applied = engine.apply_transformation(column, recommended)
            self.assertTrue(applied.get("success"), applied)
            after = engine.validate_transformation(column, np.asarray(applied["transformed_data"], dtype=float))["transformed_p_value"]
            said[name] = (suggestion["current_p_value"], suggestion["estimated_p_value"], after)
        current, estimate, after = said["right"]
        self.assertIn(f"For a right-skewed column of 24 values (p = {current:.8f}) the estimate was {estimate:.7f}, and the column after "
                      f"the recommended Box-Cox transformation has p = {after:.2f}.", flat)
        self.assertGreater(after, 1000 * estimate)
        current, estimate, after = said["left"]
        self.assertLess(after, current)
        self.assertLess(after, estimate)
        # where a visitor sees the two numbers
        client = FILE.parent / "frontend" / "src" / "components" / "Guardian"
        wizard = (client / "TransformationWizard.jsx").read_text(encoding="utf-8")
        self.assertIn("label={`Estimated p-value: ${formatPValue(suggestion.estimated_p_value)}`}", wizard)
        self.assertIn("label={`Expected Improvement: ${suggestion.expected_improvement}%`}", wizard)
        warning = (client / "GuardianWarning.jsx").read_text(encoding="utf-8")
        self.assertIn("<TransformationWizard", warning)
        self.assertRegex(warning, r">\s*Fix Data\s*</Button>")
        self.assertIn('the dialog that the "Fix Data" button of a Guardian warning opens, which shows them as "Estimated p-value" and '
                      '"Expected Improvement".', flat)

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
        self.assertIn("an estimate of a variance component that comes out negative is set to zero", self.text)
        self.assertIn("`ICC(2,1)` and `ICC(2,k)` equal `ICC(3,1)` and `ICC(3,k)`", self.text)
        shrout_fleiss = (subjects - error) / (subjects + (k - 1) * error + k * (raters - error) / n)
        returned = calculate_icc(table, icc_type="ICC(2,1)").icc_value
        self.assertAlmostEqual(returned, calculate_icc(table, icc_type="ICC(3,1)").icc_value, places=12)
        self.assertGreater(shrout_fleiss - returned, 0.005)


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


    def test_the_page_that_computed_in_the_browser_asks_the_server(self):
        # /statistics/advanced-tests computed U and a p-value in the browser, without a correction for ties; it asks the
        # route of the server now, as the hub does, and the entry on it left this file.
        page = (self.SRC / "components/statistics/AdvancedStatisticalTests.jsx").read_text(encoding="utf-8")
        self.assertNotIn("performMannWhitney", page)
        self.assertNotIn("n1 * n2 * (n1 + n2 + 1) / 12", page)
        self.assertIn("const response = await fetch(getApiUrl(endpoints.nonparametric.mannWhitney), {", page)
        self.assertIn("Nothing is computed in the browser in its place.", page)
        config = (self.SRC / "config/apiConfig.js").read_text(encoding="utf-8")
        self.assertIn("mannWhitney: '/v1/nonparametric/mann-whitney/',", config)
        statistics = (self.SRC / "pages/StatisticsPage.jsx").read_text(encoding="utf-8")
        self.assertIn('<Route path="/advanced-tests" element={<AdvancedStatisticalTests />} />', statistics)
        self.assertNotIn("A page that computes the Mann-Whitney test in the browser", FILE.read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-units"}})
class TheUnitOfAnalysisTest(TestCase):
    """The entry on the identifiers of the unit of analysis, on the routes that take them."""

    A = [9.1, 10.4, 8.7, 11.2, 9.9, 10.8]
    B = [10.9, 12.3, 9.5, 13.1, 11.0, 12.6]

    def setUp(self):
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())

    def _answers(self, first, second):
        """What the check and the engine's route answer for these identifiers of the two groups."""
        post = lambda url, body: self.client.post(url, json.dumps(body), content_type="application/json")   # noqa: E731
        return (
            post("/api/guardian/check/", {"test_type": "welch_t", "data": [self.A, self.B], "unit_ids": [first, second],
                                          "outcome_type": "continuous"}),
            post("/api/v1/autonomous/cascade/", {"test": "welch_t", "data": {"a": self.A, "b": self.B},
                                                 "unit_ids": {"a": first, "b": second}, "outcome_type": "continuous"}),
        )

    def test_identifiers_are_compared_as_written(self):
        for needed in ("### Identifiers are compared as written",
                       '"s1" and "S1" are two subjects, and so are "01" and "1".',
                       "is read as an independent design, and a test that assumes independence runs."):
            self.assertIn(needed, self.flat)
        entry = self.flat[self.flat.index("### Identifiers are compared as written"):]
        entry = entry[:entry.index("### The Friedman call")]          # the entry that follows it
        self.assertEqual(re.findall(r"`POST (/api/[^`]+)`", entry),
                         ["/api/guardian/check/", "/api/v1/autonomous/cascade/", "/api/v1/nonparametric/friedman/"])
        self.assertNotIn("genomics", entry)
        # the Friedman route: three conditions on the six subjects; one subject written in two ways is two units, and no block is complete
        conditions = [self.A, self.B, [b + a / 10 for a, b in zip(self.A, self.B)]]
        friedman = lambda ids: self.client.post("/api/v1/nonparametric/friedman/", json.dumps({"groups": conditions, "unit_ids": ids}),   # noqa: E731
                                                content_type="application/json")
        written_one_way = friedman([[f"s{i}" for i in range(1, 7)]] * 3)
        self.assertEqual((written_one_way.status_code, written_one_way.json()["guardian"]["design"][0]["basis"]), (200, "identifiers"))
        written_two_ways = friedman([[f"s{i}" for i in range(1, 7)], [f"S{i}" for i in range(1, 7)], [f"s{i}" for i in range(1, 7)]])
        self.assertEqual(written_two_ways.status_code, 422, written_two_ways.json())
        self.assertIsNone(written_two_ways.json()["results"])
        subjects = [f"s{i}" for i in range(1, 7)]
        # one subject written in two ways is two subjects, and the test of independent groups runs
        for first, second in ((subjects, [s.upper() for s in subjects]), ([f"0{i}" for i in range(1, 7)], [str(i) for i in range(1, 7)])):
            check, engine = (response.json() for response in self._answers(first, second))
            self.assertEqual((check["can_proceed"], check["selected"]), (True, "welch_t"))
            self.assertIn("12 observations from 12 distinct units", json.dumps(check))
            self.assertEqual(engine["final_test"], "welch_t")
            self.assertIsNotNone(engine["result"]["p_value"])
        # written one way, the same subjects stop the test of independent groups
        check, engine = (response.json() for response in self._answers(subjects, subjects))
        self.assertEqual((check["can_proceed"], engine["result"]), (False, None))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-rm"}})
class RepeatedMeasuresTest(TestCase):
    """The entry on the Repeated Measures tab of the analysis hub: what the tab does."""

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


    def test_the_tab_of_the_hub_that_computed_in_the_browser_points_to_the_anova_page(self):
        # The tab sent the server a request that the server answers 400 and then computed in the browser, applying the
        # Greenhouse-Geisser correction when a quantity of its own was below 0.75. It computes nothing now and points to
        # /modules/anova, whose request the server answers; the entry on it left this file.
        self.assertNotIn("The Repeated Measures tab of the analysis hub computes in the browser", self.flat)
        tab = (self.SRC / "components/statistical-analysis/advanced-stats/RepeatedMeasuresANOVA.jsx").read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", tab, flags=re.S)
        for gone in ("fetch(", "calculateClientSide", "mauchlyW", "0.75", "sphericity_correction"):
            self.assertNotIn(gone, code, gone)
        self.assertIn("export const WHERE_IT_IS_COMPUTED = '/modules/anova';", tab)
        self.assertIn("{ path: '/modules/anova', component: ANOVACompleteModule,", (self.SRC / "routes/routeConfig.js").read_text(encoding="utf-8"))
        # the request of the page that it points to is answered by the server
        status, answer = self._post(self.GENERAL, anova_type="repeated_measures", groups=self.CONDITIONS)
        self.assertEqual(status, 200, answer)
        # and the request that the tab used to send is still answered 400
        rows = [{"subject": f"S{i}", "before": self.CONDITIONS[0][i], "during": self.CONDITIONS[1][i], "after": self.CONDITIONS[2][i]}
                for i in range(8)]
        status, answer = self._post(self.REPEATED, data=rows, condition_columns=["before", "during", "after"], subject_id="subject",
                                    sphericity_correction="auto")
        self.assertEqual(status, 400, answer)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheChiSquareTestAndTheRankCorrelationsTest(TestCase):
    """The entry on the chi-square test of a 2 x 2 table and the entry on the p-values of the two rank correlations."""

    TABLE = [[30, 20], [25, 35]]
    ENGINE, ROUTE, CORRELATION = "/api/v1/autonomous/cascade/", "/api/v1/categorical/chi-square/independence/", "/api/v1/stats/correlation/"
    SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def setUp(self):
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())

    def _post(self, url, body):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def _sources(self):
        return [path for path in sorted(self.SRC.rglob("*.js*")) if "__tests__" not in path.parts and ".test." not in path.name]


    def test_how_often_the_test_rejects_without_the_correction(self):
        """Two groups with one proportion of successes. Every table is listed with its probability,
        so nothing is simulated. The chi-square test runs when every expected count is at least 5."""
        for needed in ("in the 33 designs in which the chi-square test runs for at least half of the samples, a test at the 5% level "
                       "rejects in at most 6.1% of the samples in which it runs.",
                       "With the correction it rejects in at most 4.0% of them."):
            self.assertIn(needed, self.flat)
        sizes = [(10, 10), (15, 15), (20, 20), (30, 30), (50, 50), (100, 100), (10, 30), (15, 45), (20, 60), (30, 90), (12, 20), (25, 40)]
        self.assertEqual((min(min(pair) for pair in sizes), max(max(pair) for pair in sizes)), (10, 100))
        plain, corrected = [], []
        for n1, n2 in sizes:
            for proportion in (0.1, 0.2, 0.3, 0.4, 0.5):
                a = np.arange(n1 + 1, dtype=float)[:, None]             # successes in the first group
                c = np.arange(n2 + 1, dtype=float)[None, :]             # and in the second
                probability = stats.binom.pmf(a, n1, proportion) * stats.binom.pmf(c, n2, proportion)
                total, successes = n1 + n2, a + c
                smallest_expected = min(n1, n2) * np.minimum(successes, total - successes) / total
                runs = smallest_expected >= 5
                cross = np.abs(a * (n2 - c) - c * (n1 - a))
                margins = n1 * n2 * successes * (total - successes)
                with np.errstate(divide="ignore", invalid="ignore"):
                    pearson = np.where(margins > 0, total * cross ** 2 / margins, 0.0)
                    yates = np.where(margins > 0, total * np.maximum(cross - total / 2, 0.0) ** 2 / margins, 0.0)
                share = float(probability[runs].sum())
                if share < 0.5:
                    continue
                plain.append(float(probability[runs & (stats.chi2.sf(pearson, 1) < 0.05)].sum()) / share)
                corrected.append(float(probability[runs & (stats.chi2.sf(yates, 1) < 0.05)].sum()) / share)
        self.assertEqual(len(plain), 33)
        self.assertEqual((f"{100 * max(plain):.1f}", f"{100 * max(corrected):.1f}"), ("6.1", "4.0"))

    def test_the_rank_correlations_of_the_entry(self):
        for needed in ("### From 10 pairs on, the p-value of a rank correlation can be an approximation",
                       "**What happens:** every ordering is counted for 3 to 9 pairs.",
                       "A rank correlation of 3 or 4 pairs cannot reach p = 0.05, and nothing says so before the test runs.",
                       "and the answer names the method (`p_value_method`)."):
            self.assertIn(needed, self.flat)
        # four pairs in perfect order: the smallest p-value of four pairs, and no sentence that calls it significant
        for method in ("spearman", "kendall"):
            answer = self._post(self.CORRELATION, {"x": [1, 2, 3, 4], "y": [2.1, 3.9, 6.2, 8.1], "method": method})
            result = answer["high_precision_result"]
            self.assertEqual((f"{float(result['p_value']):.3f}", result["p_value_method"]), ("0.083", "exact"))
            self.assertIn("not significant", answer["interpretation"])
            three = self._post(self.CORRELATION, {"x": [1, 2, 3], "y": [2.1, 3.9, 6.2], "method": method})["high_precision_result"]
            self.assertEqual(f"{float(three['p_value']):.2f}", "0.33")
            # nine pairs are counted, tied values included; ten pairs without tied values are not counted by Spearman's test
            nine = self._post(self.CORRELATION, {"x": list(range(1, 10)), "y": [2, 1] + list(range(3, 10)), "method": method})
            self.assertEqual(nine["high_precision_result"]["p_value_method"], "exact")
        # ten pairs without tied values, one neighbouring pair exchanged: the t approximation, raised to 2 / 10!
        self.assertIn("10 pairs without tied values in which one neighbouring pair is exchanged get p = 0.00000055, and the count gives "
                      "0.0000055.", self.flat)
        swapped = self._post(self.CORRELATION, {"x": list(range(1, 11)), "y": [2, 1] + list(range(3, 11)), "method": "spearman"})["high_precision_result"]
        self.assertEqual((float(swapped["p_value"]), swapped["p_value_method"]), (2 / math.factorial(10), "t approximation"))
        # the count: the identity and the nine exchanges of two neighbours are the orderings that agree at least as well
        self.assertEqual((f"{2 / math.factorial(10):.8f}", f"{20 / math.factorial(10):.7f}"), ("0.00000055", "0.0000055"))

    def test_the_true_levels_of_the_approximations_at_ten_pairs(self):
        """The two ranges of the entry, counted again: every one of the 10! orderings of one variable against
        the other is equally likely under the null; the share of them whose p-value, as the router
        returns it, is at or below a nominal level is the true level."""
        from core.guardian import router

        at_five_percent = {"spearman": [], "kendall": []}
        orders = np.array(list(itertools.permutations(range(10))), dtype=np.int8)
        self.assertEqual(orders.shape[0], 3_628_800)
        i, j = np.triu_indices(10, 1)
        plain = np.arange(10.0)
        patterns = {
            "no tied values": (plain, plain),
            "one pair of equal values in one variable": (np.array([0.0, 0, 1, 2, 3, 4, 5, 6, 7, 8]), plain),
            "two pairs of equal values in one variable": (np.array([0.0, 0, 1, 1, 2, 3, 4, 5, 6, 7]), plain),
            "three pairs of equal values in one variable": (np.array([0.0, 0, 1, 1, 2, 2, 3, 4, 5, 6]), plain),
            "three equal values in one variable": (np.array([0.0, 0, 0, 1, 2, 3, 4, 5, 6, 7]), plain),
            "one pair of equal values in each variable": (np.array([0.0, 0, 1, 2, 3, 4, 5, 6, 7, 8]), np.array([0.0, 1, 2, 3, 4, 4, 5, 6, 7, 8])),
        }

        def levels(scores, x, y, test):
            """One call for every score that occurs: orderings with one score have one p-value."""
            _values, first, counts = np.unique(scores, return_index=True, return_counts=True)
            p, methods = np.empty(first.size), set()
            for k, at in enumerate(first):
                _statistic, p[k], details = test(x, y[orders[at]])
                methods.add(details["method"])
            self.assertEqual(len(methods), 1)
            return methods.pop(), counts[p <= 0.05].sum() / orders.shape[0], counts[p <= 0.01].sum() / orders.shape[0]

        for label, (x, y) in patterns.items():
            with self.subTest(pattern=label):
                # twice the midranks: whole numbers, so that the score of an ordering is one too
                a, b = (np.round(2 * stats.rankdata(v)).astype(np.int64) for v in (x, y))
                in_x = np.sign(a[i] - a[j]).astype(np.int8)
                spearman, kendall = np.empty(orders.shape[0], dtype=np.int64), np.empty(orders.shape[0], dtype=np.int64)
                for start in range(0, orders.shape[0], 200_000):
                    ordered = b[orders[start:start + 200_000]]
                    spearman[start:start + 200_000] = ordered @ a
                    kendall[start:start + 200_000] = (np.sign(ordered[:, i] - ordered[:, j]).astype(np.int8) * in_x).sum(axis=1)
                s_method, s_5, s_1 = levels(spearman, x, y, router.spearman_test)
                k_method, k_5, k_1 = levels(kendall, x, y, router.kendall_test)
                self.assertEqual(s_method, "t approximation")
                self.assertEqual(k_method, "exact" if label == "no tied values" else "normal approximation with the correction for ties")
                self.assertGreater(s_5, s_1)
                self.assertGreater(k_5, k_1)
                at_five_percent["spearman"].append(f"{100 * s_5:.2f}%")
                at_five_percent["kendall"].append(f"{100 * k_5:.2f}%")
        self.assertEqual(len(patterns) - 1, 5)
        self.assertIn("For 10 pairs, counted over all 3,628,800 orderings, without tied values and for five patterns of tied values, a test "
                      f"at a nominal 5% has a true level between {min(at_five_percent['spearman'])} and {max(at_five_percent['spearman'])} "
                      f"for Spearman's rho, and between {min(at_five_percent['kendall'])} and {max(at_five_percent['kendall'])} for "
                      "Kendall's tau.", self.flat)

    def test_what_version_1_2_0_computed_and_where_the_method_is_read(self):
        # what version 1.2.0 computed for Spearman's rho of four pairs in perfect order: SciPy's p-value
        self.assertEqual(float(stats.spearmanr([1, 2, 3, 4], [2.1, 3.9, 6.2, 8.1]).pvalue), 0.0)
        # Kendall's tau without tied values: SciPy's own choice, which version 1.2.0 called, is the
        # count up to 33 pairs and from 50 pairs on it is the approximation that this version names
        rng = np.random.default_rng(3449)
        from core.guardian import router

        same = {}
        for n in (10, 33, 34, 49, 50, 60):
            x, y = rng.normal(0, 1, n), rng.normal(0, 1, n)
            own, here = float(stats.kendalltau(x, y)[1]), router.kendall_test(x, y)[1]
            same[n] = abs(own - here) <= 1e-12 * here
        self.assertEqual(same, {10: True, 33: True, 34: False, 49: False, 50: True, 60: True})
        # where the method is read in the client: the page of the rank tests and the ANOVA page
        reads = [str(path.relative_to(self.SRC)) for path in self._sources() if "p_value_method" in path.read_text(encoding="utf-8")]
        self.assertEqual(reads, ["components/statistical-analysis/statistical-tests/rankTestMethod.js", "modules/ANOVACompleteModule.jsx",
                                 "modules/anovaResultAdapter.js", "services/NonParametricTestsService.js"])


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-welch"}})
class TheTTestOfTwoSamplesAndTheOneWayAnovaTest(TestCase):
    """The entry on the comparisons of a post-hoc test of the one-way ANOVA."""

    T_TEST, ANOVA = "/api/v1/stats/ttest/", "/api/v1/stats/anova/"
    FIRST = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0]
    BETWEEN = [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4]
    LAST = [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]
    SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def setUp(self):
        self.flat = " ".join(FILE.read_text(encoding="utf-8").split())
        self.groups = [self.FIRST, self.BETWEEN, self.LAST]

    def _post(self, url, body, status=200):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:300])
        return response.json()

    def _welch_f(self, groups):
        """Welch's F, its second degrees of freedom and its p-value, from the formula."""
        k = len(groups)
        arrays = [np.asarray(group, dtype=float) for group in groups]
        weights = np.array([a.size / a.var(ddof=1) for a in arrays])
        means = np.array([a.mean() for a in arrays])
        centre = (weights * means).sum() / weights.sum()
        lam = sum((1 - w / weights.sum()) ** 2 / (a.size - 1) for w, a in zip(weights, arrays))
        f = ((weights * (means - centre) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) * lam / (k ** 2 - 1))
        df2 = (k ** 2 - 1) / (3 * lam)
        return f, df2, float(stats.f.sf(f, k - 1, df2))


    def test_what_a_comparison_of_each_post_hoc_test_holds(self):
        for needed in ("### The comparisons of the Tukey and the Games-Howell test hold no p-value",
                       "a comparison of the Tukey test holds the statistic q, and one of the Games-Howell test holds t and its degrees of "
                       "freedom. Neither holds a p-value or a decision.",
                       "The `adjusted_p_value` of a Bonferroni comparison can be above 1.",
                       "The Scheffe test decides at the level 0.05, whatever level the request names."):
            self.assertIn(needed, self.flat)
        asked = {name: self._post(self.ANOVA, {"groups": self.groups, "anova_type": "one_way_anova", "post_hoc": name})["post_hoc_results"]
                 for name in ("tukey", "games_howell", "bonferroni", "scheffe")}
        for comparison in asked["tukey"].values():
            self.assertEqual(sorted(comparison), ["mean_difference", "q_statistic", "significant", "standard_error"])
            self.assertIsNone(comparison["significant"])
        for comparison in asked["games_howell"].values():
            self.assertEqual(sorted(comparison), ["df", "mean_difference", "standard_error", "t_statistic"])
        above_one = 0
        for comparison in asked["bonferroni"].values():
            self.assertAlmostEqual(float(comparison["adjusted_p_value"]), 3 * float(comparison["p_value"]), places=12)
            above_one += float(comparison["adjusted_p_value"]) > 1
        self.assertEqual(above_one, 1)
        k, total = 3, 24
        at_five_percent = math.sqrt((k - 1) * stats.f.isf(0.05, k - 1, total - k))
        at_one_percent = math.sqrt((k - 1) * stats.f.isf(0.01, k - 1, total - k))
        self.assertGreater(at_one_percent - at_five_percent, 0.5)
        for level in ({}, {"alpha": 0.01}, {"options": {"alpha": 0.01}}, {"options": {"confidence_level": 0.99}}):
            scheffe = self._post(self.ANOVA, dict({"groups": self.groups, "anova_type": "one_way_anova", "post_hoc": "scheffe"}, **level))
            for comparison in scheffe["post_hoc_results"].values():
                self.assertAlmostEqual(float(comparison["critical_value"]), at_five_percent, places=9)

    def test_the_p_value_of_a_comparison_follows_from_the_studentized_range(self):
        """What the entry tells a reader to do, done here with the route's own statistics, against SciPy's two tests."""
        self.assertIn("for the Tukey test from q and the degrees of freedom within groups, for the Games-Howell test from t times the "
                      "square root of 2 and the degrees of freedom of the comparison (in SciPy, "
                      "`scipy.stats.studentized_range.sf(q, k, df)`). Read an adjusted p-value above 1 as 1.", self.flat)
        k, within = 3, 21
        pairs = {"Group_1_vs_Group_2": (0, 1), "Group_1_vs_Group_3": (0, 2), "Group_2_vs_Group_3": (1, 2)}
        tukey = self._post(self.ANOVA, {"groups": self.groups, "anova_type": "one_way_anova", "post_hoc": "tukey"})["post_hoc_results"]
        games_howell = self._post(self.ANOVA, {"groups": self.groups, "post_hoc": "games_howell"})["post_hoc_results"]
        by_scipy = stats.tukey_hsd(*self.groups).pvalue
        by_scipy_unequal = stats.tukey_hsd(*self.groups, equal_var=False).pvalue
        self.assertEqual(sorted(tukey), sorted(pairs))
        for name, (i, j) in pairs.items():
            from_q = float(stats.studentized_range.sf(float(tukey[name]["q_statistic"]), k, within))
            self.assertAlmostEqual(from_q, float(by_scipy[i][j]), delta=1e-6 * float(by_scipy[i][j]))
            t, df = abs(float(games_howell[name]["t_statistic"])), float(games_howell[name]["df"])
            from_t = float(stats.studentized_range.sf(t * math.sqrt(2), k, df))
            self.assertAlmostEqual(from_t, float(by_scipy_unequal[i][j]), delta=1e-6 * float(by_scipy_unequal[i][j]))
        # the two tests differ on these groups, so the two formulas are told apart
        self.assertGreater(float(by_scipy_unequal[0][2]) / float(by_scipy[0][2]), 100)


class TheTTestOfASentenceTest(SimpleTestCase):
    """The entry on what the manuscript check reads of a t-test. Its examples are run here on the tables of
    tests/test_the_words_of_the_sentence_decide_the_t_test.py."""

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### The manuscript check reads a t-test from the sentence that holds it, and from one form of table")
        self.flat = " ".join(text[start:text.index("\n### ", start + 5)].split())

    @staticmethod
    def _one(sentence, table):
        from core.manuscript.verify_pipeline import verify_manuscript

        (verdict,) = verify_manuscript(sentence, dataframe=table).claim_verdicts
        return verdict

    def test_the_routes(self):
        for url in ("/api/v1/verify/analyze/", "/api/v1/verify/bundle/"):
            self.assertIn(f"`POST {url}`", self.flat)
            resolve(url)



    def test_what_remains(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        for needed in ("only the sentence that holds the statistic is read. A test that is named once in the Methods section is not read there.",
                       'When more than one t-test reproduces the statistic, or none, the test is "not determined": the claim is VERIFIED or '
                       "DISCREPANT by its number and names no test (`recomputed.determined_by`).",
                       "A table with one column for each occasion is not linked: a paired t-test of such a table gets INSUFFICIENT_DATA."):
            self.assertIn(needed, self.flat)
        # a test that is named in the Methods section
        text = ("Methods. All comparisons used Welch's t-test. Results. The score differed by group, "
                f"t({rule.WELCH.df:.0f}) = {rule.WELCH.statistic:.2f}, p < .001.")
        self.assertEqual(self._one(text, rule.UNEQUAL).test_determined_by, "reproduction")
        # two groups of the same size with like variances
        both = self._one(f"The score did not differ by time, {rule.printed(rule.STUDENT_B)}.", rule.PAIRED)
        self.assertEqual((both.verdict.name, both.recomputed_test, both.test_determined_by, both.assumptions_satisfied, both.assumptions_checked),
                         ("VERIFIED", None, "not determined", None, False))
        self.assertEqual(both.to_dict()["recomputed"]["determined_by"], "not determined")
        self.assertTrue(both.notes[0].startswith("the test is not determined: "), both.notes)
        # one column for each occasion
        wide = pd.DataFrame({"before": rule.BEFORE, "after": rule.AFTER})
        sentence = f"A paired t-test showed that the score differed between before and after, {rule.printed(rule.PAIR)}."
        not_linked = self._one(sentence, wide)
        self.assertEqual((not_linked.verdict.name, not_linked.recomputed_statistic), ("INSUFFICIENT_DATA", None))
        # the order of the rows: the same values with the rows of one occasion in another order are other pairs
        turned = pd.DataFrame({"time": ["before"] * 10 + ["after"] * 10, "score": rule.BEFORE + rule.AFTER[::-1]})
        other_pairs = self._one(f"A paired t-test showed that the score differed by time, {rule.printed(rule.PAIR)}.", turned)
        self.assertEqual((other_pairs.verdict.name, other_pairs.recomputed_test), ("DISCREPANT", "paired_t"))

    def test_what_to_do(self):
        self.assertIn("**Instead:** for a paired t-test, give the table with one column of values and one column of the occasion, with the "
                      "subjects in the same order in both occasions.", self.flat)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-friedman"}})
class TheFriedmanRouteTest(TestCase):
    """The entry on the Friedman call of the Python client. Its request is sent to the route here."""

    URL = "/api/v1/nonparametric/friedman/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### The Friedman call of the Python client is refused")
        self.flat = " ".join(text[start:text.index("\n### ", start + 5)].split())

    def _post(self, body):
        response = self.client.post(self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()


    def test_the_python_client(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        root = Path(settings.BASE_DIR).parent
        self.assertIn("**Where:** the Python client (0.4.0 of PyPI, and 1.3.0 of this repository). **What happens:** the client sends "
                      "`data`, and `POST /api/v1/nonparametric/friedman/` answers such a request with status 400.", self.flat)
        client = (root / "sdk/python/src/stickforstats/nonparametric.py").read_text(encoding="utf-8")
        sends = client[client.index("    def friedman("):]
        self.assertIn('payload: dict[str, Any] = {"data": data, "alpha": alpha, **kwargs}\n        resp = self._client.post("nonparametric/friedman/", '
                      "json=payload)", sends)
        as_the_client = {"data": dict(zip("abc", route.CONDITIONS)), "alpha": 0.05}
        self.assertEqual(self._post(as_the_client)[0], 400)
        # called directly, each of the two fields gets the test of the three conditions
        self.assertIn("**Instead:** call the route directly, with `measurements` (one row per subject) or `groups` (one list per "
                      "condition).", self.flat)
        statistic, _p = route.friedman_of_rows(route.SUBJECTS)
        for body in ({"measurements": route.SUBJECTS}, {"groups": route.CONDITIONS}):
            status, answer = self._post(body)
            self.assertEqual(status, 200)
            self.assertAlmostEqual(float(answer["results"]["test_statistic"]), statistic, places=9)



@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-kruskal-wallis"}})
class TheFishersRouteTest(TestCase):
    """The entry on Fisher's route. Its requests are sent to the route here."""

    URL = "/api/v1/categorical/fishers/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### Fisher's exact test of a very large table is not computed\n")
        self.flat = " ".join(text[start:text.index("\n### ", start + 5)].split())

    def _post(self, body):
        response = self.client.post(self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()


    def test_one_page_of_the_site_calls_the_route(self):
        """Each file of the client that names the address: the one from which a page of a production build sends a request
        to it, and why none is sent from the others."""
        source = Path(settings.BASE_DIR).parent / "frontend" / "src"
        files = {str(path.relative_to(source)): path.read_text(encoding="utf-8", errors="replace")
                 for path in source.rglob("*.js*") if "__tests__" not in path.parts and ".test." not in path.name}

        def naming(word):
            return sorted(name for name, text in files.items() if word in text)

        self.assertEqual(naming("categorical/fishers/"),
                         ["components/TestSelectionDashboard.jsx", "components/statistical-analysis/utils/hubTestService.js",
                          "services/CategoricalAnalysisService.js", "services/StatisticalTestService.js", "services/backendService.js"])
        # 0. the one page: the hub's tab of categorical tests takes the function of the hub's service that sends the request,
        #    and calls it from two places, the sentence that names the test and Guardian's panel
        hub, tab = "components/statistical-analysis/utils/hubTestService.js", "components/statistical-analysis/statistical-tests/CategoricalTests.jsx"
        self.assertIn("const FISHER_URL = '/v1/categorical/fishers/';", files[hub])
        self.assertEqual(files[hub].count("FISHER_URL"), 2)
        self.assertIn("export const runFishersExact = async (table, alpha = 0.05) => {\n  const response = await post(FISHER_URL, { table, alpha });", files[hub])
        self.assertEqual(naming("runFishersExact"), [tab, hub])
        self.assertIn("import { runChiSquareIndependence, runFishersExact } from '../utils/hubTestService';", files[tab])
        self.assertEqual(files[tab].count("runFishersExact("), 1)
        self.assertEqual(files[tab].count("runFisher(contingencyMatrix)"), 2)
        self.assertEqual(files[tab].count("isTwoByTwo ? ("), 1)
        routes = files["routes/routeConfig.js"]
        block = routes[routes.index("if (process.env.NODE_ENV !== 'production') {\n  DEV_ONLY_ROUTES.push("):]
        development_only = block[:block.index("\n  );\n}")]
        # 1. the dashboard of the tests, and the two components that reach the address through it or through the service of
        #    the tests: routes of a development build only
        for component, named_by in (("TestSelectionDashboard", ["components/MasterTestRunner.jsx", "components/TestSelectionDashboard.jsx", "routes/routeConfig.js"]),
                                    ("MasterTestRunner", ["components/MasterTestRunner.jsx", "routes/routeConfig.js"]),
                                    ("UnifiedTestExecutor", ["components/UnifiedTestExecutor.jsx", "routes/routeConfig.js"])):
            self.assertEqual(naming(component), named_by, component)
            self.assertEqual(routes.count(f"import('../components/{component}')"), 1, component)
            self.assertIn(f"import('../components/{component}')", development_only, component)
        # 2. the service of the tests is loaded by the page of the audit as well, which takes its client for one request and nothing else
        self.assertEqual(naming("StatisticalTestService"),
                         ["components/AuditDashboard.jsx", "components/UnifiedTestExecutor.jsx", "services/StatisticalTestService.js"])
        audit = files["components/AuditDashboard.jsx"]
        # the name stands in the line that imports it, twice, and once more where its client is taken
        self.assertIn("import StatisticalTestService from '../services/StatisticalTestService';", audit)
        self.assertIn("const service = StatisticalTestService;", audit)
        self.assertEqual((audit.count("StatisticalTestService"), audit.count("service."), audit.count("service.apiClient.get('/api/audit/summary/'")), (3, 1, 1))
        # 3. the service of the tests on categories is loaded by two components that nothing loads
        self.assertEqual(naming("CategoricalAnalysisService"),
                         ["components/Testing/IntegrationTestSuite.jsx", "components/statistical/CategoricalTests.jsx", "services/CategoricalAnalysisService.js"])
        self.assertEqual(naming("IntegrationTestSuite"), ["components/Testing/IntegrationTestSuite.jsx"])
        other = "components/statistical/CategoricalTests.jsx"
        importing = [name for name, text in files.items() if name != other and re.search(r"from '(\./|\.\./)+(statistical/)?CategoricalTests'", text)]
        # the one file that imports a component of this name takes the hub's own, which stands beside it
        self.assertEqual(importing, ["components/statistical-analysis/statistical-tests/StatisticalTests.jsx"])
        self.assertIn("import CategoricalTests from './CategoricalTests';", files[importing[0]])
        self.assertIn("components/statistical-analysis/statistical-tests/CategoricalTests.jsx", files)
        # 4. the function of the fourth file is called by nothing
        self.assertIn("  fishersExact: async (contingencyTable) => {", files["services/backendService.js"])
        self.assertEqual(naming(".fishersExact("), [])

    def test_what_remains(self):
        from core import hp_categorical_comprehensive as calculator

        counted, refused = [[8000, 16000], [12000, 14400]], [[8100, 16200], [12150, 14580]]
        self.assertIn(f"**What happens:** a table of {sum(map(sum, counted)):,} observations ({counted}) is counted; one of "
                      f"{sum(map(sum, refused)):,} ({refused}) is "
                      "answered 422 with a sentence that says how large the count would be, and nothing is computed for it. A table with few "
                      "observations in a row or a column is counted whatever its total is. The interval of the odds ratio is a Wald interval "
                      "at the 95% level whatever `alpha` is, and none is reported for a table with a cell of zero.", self.flat)
        self.assertIn("and the tab of categorical tests of the analysis hub.", self.flat)
        self.assertEqual(self._post({"table": counted})[0], 200)
        status, answer = self._post({"table": refused})
        self.assertEqual((status, answer["results"]), (422, None))
        self.assertIn("That is more than is counted here.", answer["error"])
        # the answer names the limit of the entry, in the entry's words
        self.assertIn("The count is made while the number of tables, times the binary digits of the number of ways, is at most "
                      f"{calculator.FISHER_COUNTED_UP_TO:,}; for this table it is ", answer["error"])
        # few observations in a column, and the same table with them in a row
        for few in ([[3, 1000000], [5, 2000000]], [[3, 5], [1000000, 2000000]]):
            self.assertEqual(self._post({"table": few})[0], 200, few)
        results = self._post({"table": [[30, 20], [18, 32]], "alpha": 0.01})[1]["results"]
        self.assertEqual((results["odds_ratio_ci_level"], f"{float(results['odds_ratio']):.4f}"), (0.95, f"{30 * 32 / (20 * 18):.4f}"))
        self.assertNotIn("odds_ratio_ci", self._post({"table": [[0, 5], [5, 5]]})[1]["results"])


# --------------------------------------------------------------------------------------------------------------
# The entries on what the pages and the routes do today. They were written for the list that `main` had before
# version 1.3.0; those that version 1.3.0 repairs are gone, and each of the others is held to the code here.
# When one of the defects is repaired, its test fails, and the entry goes in the same commit.
# --------------------------------------------------------------------------------------------------------------


ROOT = Path(settings.BASE_DIR).parent
SRC = ROOT / "frontend/src"
QUESTION_PAGE = SRC / "pages/SmartAnalysisPage.jsx"
QUESTION_BAR = SRC / "components/autonomous/NaturalLanguageBar.jsx"
ERASURE = SRC / "pages/privacyErasure.js"
T_TEST_PAGE = SRC / "modules/TTestRealBackend.jsx"
HUB_TESTS = SRC / "components/statistical-analysis/statistical-tests/StatisticalTests.jsx"
HUB_PARAMETRIC = SRC / "components/statistical-analysis/statistical-tests/ParametricTests.jsx"
HUB_RANK_TESTS = SRC / "components/statistical-analysis/statistical-tests/NonParametricTests.jsx"
SQC_UPLOAD = SRC / "components/sqc/DataUploadStep.jsx"
SQC_CHART = SRC / "components/sqc/ChartConfigurationStep.jsx"
HUB_SERVICE = SRC / "components/statistical-analysis/utils/hubTestService.js"
DEBUGGER = SRC / "components/statistical-debugger/utils/debuggerEngine.js"
DEBUGGER_PANEL = SRC / "components/statistical-debugger/DebuggerPanel.jsx"
CI_PAGE = SRC / "components/confidence_intervals/ConfidenceIntervalsPage.jsx"
CI_DASHBOARD = SRC / "components/confidence_intervals/calculators/CalculatorDashboard.jsx"
CI_DIFFERENCES = SRC / "components/confidence_intervals/calculators/DifferenceCalculator.jsx"
VERIFY_REPORT = SRC / "components/manuscript/VerificationReport.jsx"
LINKER = Path(settings.BASE_DIR) / "core/manuscript/claim_data_linker.py"
RANK_TESTS = Path(settings.BASE_DIR) / "core/hp_nonparametric_comprehensive.py"
ENGINE = Path(settings.BASE_DIR) / "core/services/cascade_engine.py"
LOCK = Path(settings.BASE_DIR) / "requirements.txt"
NAVIGATION = SRC / "components/SimpleNavigation.jsx"
ROUTES = SRC / "routes/routeConfig.js"
CAUSAL_PAGE = SRC / "modules/CausalInferenceModule.jsx"
CAUSAL_GRAPH = SRC / "components/causal/DAGBuilder.jsx"
REGRESSION_MODULE = SRC / "components/statistical/RegressionCalculator.jsx"
REGRESSION_SERVICE = SRC / "services/RegressionAnalysisService.js"
GENOMICS_PAGE = SRC / "pages/GenomicsAnalysisPage.jsx"
ADVISOR_PANEL = SRC / "components/ai-advisor/AIAdvisorHub.jsx"
ADVISOR_HOOK = SRC / "components/ai-advisor/hooks/useAIAdvisor.js"
METHODS_WRITER = SRC / "components/ai-advisor/MethodsSectionGenerator.jsx"
ADVISOR_SERVICE = Path(settings.BASE_DIR) / "ai_advisor/services/ai_service.py"
QUESTIONS = Path(settings.BASE_DIR) / "core/services/autonomous_query_handler.py"
HUB_PROFILING = SRC / "components/statistical-analysis/data-profiling/DataProfiling.jsx"
HUB_UTILS = SRC / "components/statistical-analysis/utils/statisticalUtils.js"
LANDING = SRC / "components/Landing/ProfessionalLanding.jsx"
SQC_HELPER = SRC / "hooks/useSQCAnalysisAPI.js"
SQC_LESSONS = SRC / "components/sqc/education/lessons"
SQC_LESSON_HUB = SRC / "components/sqc/education/SQCEducationHub.jsx"
BUNDLE_PAGE = SRC / "components/manuscript/BundleVerifier.jsx"
OCR = Path(settings.BASE_DIR) / "core/manuscript/image_ocr.py"

ENTRIES_OF_THE_TESTS = [
    'A Mann-Whitney test of large groups with very few distinct values rejects too often',
    'A rank test reads a value as it is written with 12 significant digits',
    'The chi-square test of a 2 x 2 table is computed without a continuity correction',
    "Fisher's exact test of a very large table is not computed",
    'From 10 pairs on, the p-value of a rank correlation can be an approximation',
    'The check for a value that lies far from the others looks for one value in each sample',
    'The comparisons of the Tukey and the Games-Howell test hold no p-value',
]
ENTRIES_OF_THE_PAGES = [
    'The question box answers no question: this version cannot read one',
    'The Guided Wizard runs no analysis',
    'The manuscript check reads a t-test from the sentence that holds it, and from one form of table',
    'The report of the manuscript check does not say that rows were left out',
    'A figure image or a scanned PDF is not read',
    'A paired or a one-sample t-test shows no mean difference',
    'The debugger of a paired test says that it has no numeric data',
    'Of the four rank tests, Guardian is asked about the Mann-Whitney test only',
    'The regression module ends every run with "performLinearRegression is not a function"',
    'A file of 150,000 rows replaces the Data Profiling module with the error screen',
    'No control chart can be asked for on the quality-control page',
    'Every calculator of confidence intervals asks for a project, and none can be made',
    'Analysing a causal graph replaces the page with the error screen',
    'The AI advisor answers from fixed templates',
    'The test runner of a development build puts generated values to Guardian',
]
ENTRIES_OF_THE_ROUTES = [
    'Routes that compute a procedure of the registry and do not ask Guardian themselves',
    'Identifiers are compared as written',
    'The Friedman call of the Python client is refused',
    'A regression with an exact fit is answered with status 500 and an empty message, or without an F test',
    "Nine routes outside Guardian's procedures answer with status 500",
]
ENTRIES_NOT_ASSESSED = [
    'The "estimated p-value" of a suggested transformation is not computed from a transformation (not assessed by Guardian)',
    'Mixed models: which of two models is "preferred" (not assessed by Guardian)',
    'Mixed models: diagnostics, shrinkage factors and two older routes (not assessed by Guardian)',
    'An ICC when a variance component is estimated as negative (not assessed by Guardian)',
    'Missing data: the mechanism label and the two imputation routes (not assessed by Guardian)',
]
# Entries that the list had on main and that left at the merge: version 1.3.0 repairs them, or an entry of
# its own says what is so now.
ENTRIES_THAT_WENT_AT_THE_MERGE = [
    'Normality is checked on the two samples, not on their differences',
    'The Friedman test leaves out a subject who has a value of 0',
    'The result of every rank test is labelled "Normal approximation"',
    'A signed-rank result changes with the unit in which the data are typed',
    'A perfect rank correlation gets a p-value of 0, and the engine answers with the other rank correlation',
    'A gene with the same value in every sample is listed as "NS"',
    'A file with an empty cell is refused with "could not convert string to float"',
    "A t-test is recomputed as Student's when its degrees of freedom are printed whole, whatever the sentence says",
    'A Mann-Whitney test with one very small group is exact up to 1,000 values in the other group, and approximate above',
    'The signed-rank route with `zero_method` "pratt" or "zsplit"',
    'The genomics routes report fold changes in the wrong direction when the two groups are not named',
    'A chi-square test of a 2 x 2 table gets two p-values on two routes',
    'The Friedman route reads `groups` as one list for each subject',
]
# An entry of the pages that left because the page was repaired.
ENTRIES_THAT_WENT_WITH_A_REPAIR = [
    'The guidelines tell the reader to choose a test from a normality test',
]
FOUR_QUESTIONS = ("Is weight different between the two groups?", "Is there a relationship between weight and height?",
                  "Can height predict weight?", "banana")
WEIGHT = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.8, 4.7, 6.1, 6.9, 7.4, 6.6, 7.8, 7.1, 6.8, 7.5, 7.0, 7.3, 6.7, 7.9, 7.2]
TWO_GROUPS_AND_TWO_COLUMNS = [{"group": "a" if i < 12 else "b", "weight": w, "height": 150 + 2.1 * i + (3 if i % 2 else -3)}
                              for i, w in enumerate(WEIGHT)]
BEFORE = [5.1, 6.3, 4.4, 8.0, 5.5, 7.7, 5.9, 6.6]
AFTER = [5.4, 6.0, 4.7, 8.3, 5.2, 8.1, 6.3, 6.5]
# seven pairs typed with one decimal: five values rise by 0.3 and two fall by 0.3
SEVEN_BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
SEVEN_AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]
# eight values against sixty, no value twice
EIGHT = [3.1, 14.2, 27.3, 41.4, 55.5, 62.6, 78.7, 91.8]
SIXTY = [round(1.37 * k + 0.05, 2) for k in range(1, 61)]
# eight low values, and eight lower ones, against the first values of one long series; no value twice
EIGHT_LOW = [3.1, 5.2, 9.3, 14.4, 21.5, 30.6, 47.7, 58.8]
EIGHT_LOWER = [1.1, 3.2, 6.3, 8.4, 12.5, 19.6, 27.7, 44.8]


def series(n):
    return [round(0.097 * k + 0.013, 3) for k in range(1, n + 1)]


# three genes over eight samples: higher in the first four, alike in both halves, and one value everywhere
GENE_ROWS = [[20.1, 22.4, 19.8, 21.7, 10.3, 9.6, 11.1, 10.4], [5.2, 4.9, 5.4, 5.1, 5.0, 5.3, 4.8, 5.2], [7.0] * 8]
GENE_NAMES = ["gene_up", "gene_flat", "gene_const"]


def read(path):
    return path.read_text(encoding="utf-8")


def one_line(text):
    return " ".join(text.split())


class TheEntriesOnThePagesTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.text = read(FILE)
        cls.flat = one_line(cls.text)

    def test_the_entries_of_the_file(self):
        found = re.findall(r"^### (.+)$", self.text, re.M)
        self.assertEqual(found, ENTRIES_OF_THE_TESTS + ENTRIES_OF_THE_PAGES + ENTRIES_OF_THE_ROUTES + ENTRIES_NOT_ASSESSED)
        for gone in ENTRIES_THAT_WENT_AT_THE_MERGE + ENTRIES_THAT_WENT_WITH_A_REPAIR:
            self.assertNotIn(gone, found)
        # each entry says where, what happens and what to do instead; an entry that is a list names a route in each line
        for entry in self.text.split("\n### ")[1:]:
            title, body = entry.split("\n## ")[0].split("\n", 1)
            if "**Where:**" not in body:
                lines = [line for line in body.splitlines() if line.startswith("- ")]
                self.assertGreaterEqual(len(lines), 3, title)
                for line in lines:
                    self.assertTrue(line.startswith("- `POST /api/"), (title, line))
                continue
            body = " ".join(body.split())
            self.assertEqual((body.count("**Where:**"), body.count("**What happens:**")), (1, 1), title)
            self.assertEqual(sum(body.count(part) for part in ("**Instead:**", "**Until it is fixed:**", "**What to do:**")), 1, title)
        self.assertNotIn(chr(8212), self.text)        # no em dash

    def test_the_question_page_says_that_no_question_is_answered(self):
        from api.v1.autonomous_views import THE_QUESTION_IS_NOT_READ

        page = read(QUESTION_PAGE)
        # before a file is uploaded, in the place of the line that invited a question
        self.assertIn("'This version cannot read a question, so no question is answered here. Run the test you want on its own page.';", page)
        self.assertEqual(page.count("{NO_QUESTION_IS_READ}"), 1)
        self.assertNotIn("ask a question in plain English", page)
        # where the answer would be: what the server said
        self.assertIn("const said = typeof err === 'string' ? err : err?.error || err?.message;", page)
        self.assertIn("{error && !queryResult && (", page)
        self.assertNotIn(THE_QUESTION_IS_NOT_READ, page)
        self.assertIn(f'The route answers every request with status 501 and one sentence: "{THE_QUESTION_IS_NOT_READ}" The page shows '
                      "that sentence, and says before a file is uploaded that no question is answered.", self.flat)
        # the R client still has a call for a question; the page the entry sends the reader to
        self.assertIn("sfs_query(", read(ROOT / "sdk/r/README.md"))
        self.assertIn("'/statistical-analysis-tools'", read(ROUTES))

    def test_the_wizard_of_the_question_page_runs_nothing(self):
        page = read(QUESTION_PAGE)
        # what the wizard calls to run an analysis: a function with no statement in it
        self.assertIn("  const handleWizardRunAnalysis = useCallback((query, file) => {\n"
                      "    // This will be handled by NaturalLanguageBar indirectly\n"
                      "    // For now, set state so the query result flows through\n"
                      "  }, []);\n", page)
        self.assertIn("onRunAnalysis={handleWizardRunAnalysis}", page)
        wizard = read(SRC / "components/autonomous/GuidedWizard.jsx")
        self.assertIn("const result = await onRunAnalysis(query, dataFile);", wizard)
        # it asks nothing of the server itself
        self.assertNotIn("services/", wizard)
        self.assertNotIn("apiClient", wizard)
        said = one_line(wizard)
        for shown in ("The Guardian system will validate statistical assumptions before running the analysis.",
                      'No results yet. Go back to the Analysis step and click "Run Analysis".', "Run Analysis"):
            self.assertIn(shown, said)
        self.assertIn("Independent Samples t-test", wizard)
        self.assertIn('The next step, "Results", then says "No results yet. Go back to the Analysis step and click "Run Analysis"."',
                      self.flat)

    def test_the_guidelines_of_the_hub_and_the_line_of_the_landing_page(self):
        """The two texts no longer let a check of the data choose the test, and the list has no entry on them."""
        hub = read(HUB_TESTS)
        box = hub[hub.index("Guidelines for Statistical Testing"):]
        self.assertEqual(re.findall(r"<strong>([^<]+):</strong>", box),
                         ["Choose the Test from the Design", "Read the Assumption Checks as a Report", "Interpret p-values Carefully",
                          "Multiple Comparisons", "Report Effect Sizes"])
        self.assertIn("<strong>Choose the Test from the Design:</strong> The design of the study and the kind of outcome decide the test. "
                      "Where you can, decide it before you look at the data", box)
        self.assertIn("<strong>Read the Assumption Checks as a Report:</strong> A check of normality or of equal variances is shown beside "
                      "the result and does not change which test runs. Choosing a test after its assumption check was seen can change its "
                      "error rate", box)
        landing = read(SRC / "components/Landing/ProfessionalLanding.jsx")
        # the landing page says of Guardian what the article says, and gives no advice of its own
        self.assertIn("<li>It does not choose a test by a preliminary test of an assumption.</li>", landing)
        for gone in ("Use normality tests before parametric tests", "Parametric tests for normal data", "non-parametric for others",
                     "Check Assumptions First", "Choose Appropriate Tests", "Use Guardian recommendations for alternative tests"):
            for name, text in (("the hub", box), ("the landing page", landing), ("the list", self.flat)):
                self.assertNotIn(gone, text, name)
        # the last sentence of the second line is the one that the panel shows under the tests it names
        answer = read(SRC / "components/Guardian/theAnswer.js")
        self.assertIn("'after its assumption check was seen can change its error rate: where you can, decide the test before you look at ' +", answer)

    def test_the_control_chart_step_reads_the_column_types_in_another_form_than_the_upload_step_records(self):
        upload, chart = read(SQC_UPLOAD), read(SQC_CHART)
        # the upload step records a word for each column, for a file and for the example data
        self.assertIn("columnTypes[header] = 'numeric';", upload)
        self.assertIn("columnTypes[header] = 'categorical';", upload)
        self.assertIn("? 'numeric'\n                : 'categorical'", upload)
        self.assertNotIn("type: 'numeric'", upload)
        # the chart step looks for the word inside an object, finds none, and offers no numeric column
        self.assertIn("const columnType = dataset.columnTypes[header]?.type || 'unknown';", chart)
        self.assertIn("{numericColumns.map(column => (", chart)
        resolve("/api/v1/sqc-analysis/quick-control-chart/")

    def test_the_calculators_have_no_project_and_no_way_to_make_one(self):
        page, dashboard = read(CI_PAGE), read(CI_DASHBOARD)
        self.assertIn("const [projects, setProjects] = useState([]);", page)
        self.assertEqual(page.count("setProjects"), 1)                      # declared, and never called
        self.assertIn('<Route path="calculators" element={<CalculatorDashboard projects={projects} />} />', page)
        self.assertIn("Please select or create a project to start calculations.", dashboard)
        self.assertIn("disabled={!Array.isArray(projects) || projects.length === 0}", dashboard)
        # the address the "Differences" calculator posts to is not one the server has
        self.assertIn("axios.post('/api/confidence-intervals/calculate-difference/', requestData)", read(CI_DIFFERENCES))
        with self.assertRaises(Resolver404):
            resolve("/api/confidence-intervals/calculate-difference/")
        for part in ("mean", "proportion", "compare", "bootstrap"):
            resolve(f"/api/v1/confidence-intervals/calculate/{part}/")

    def test_the_report_of_the_manuscript_check(self):
        report = read(VERIFY_REPORT)
        # the server writes the note about rows into the claim's notes
        self.assertIn("left out of both columns", read(LINKER))
        self.assertIn("complete rows were tested", read(LINKER))
        # the page reads a claim's notes in one place, and keeps those that speak of a conflict
        # (a third place reads the note on which t-test was recomputed)
        self.assertEqual(report.count("claim.notes"), 3)
        self.assertIn("return (claim.notes || []).some((n) => String(n).toLowerCase().includes('conflict'));", report)
        self.assertIn("const conflictNotes = (claim.notes || []).filter((n) =>\n"
                      "              String(n).toLowerCase().includes('conflict')", report)
        # and prints a p-value with four decimals, and 0 as "0"
        format_p = report[report.index("export function formatP(value)"):report.index("export function formatStat(value)")]
        self.assertIn("if (n === 0) return '0';", format_p)
        self.assertIn("if (n < 0.0001) return n.toExponential(2);", format_p)
        self.assertIn("return n.toFixed(4);", format_p)
        self.assertIn("<TableCell>{formatP(claim.claimed && claim.claimed.p_value)}</TableCell>", report)
        self.assertIn("<TableCell sx={{ fontWeight: 600 }}>Reported p</TableCell>", report)

    def test_the_debugger_under_a_rank_test_without_a_group_column(self):
        tab, panel, engine = read(HUB_RANK_TESTS), read(DEBUGGER_PANEL), read(DEBUGGER)
        # one panel for the four tests of the tab; it is handed the groups, and there are none without a group column
        self.assertEqual(tab.count("<DebuggerPanel"), 1)
        hand_over = tab[tab.index("<DebuggerPanel"):]
        self.assertIn("            data={{\n              groups: groupedData,\n", hand_over[:160])
        self.assertIn("    if (!selectedColumn || !groupColumn || !data) return {};\n", tab)
        # the signed-rank and the Friedman test take their columns from elsewhere
        self.assertIn("    if (!selectedColumn || !selectedColumn2 || !data) return null;\n", tab)
        self.assertIn("    } else if (testType === 'wilcoxon' && pairedData) {\n", tab)
        self.assertIn("    } else if (testType === 'friedman' && friedmanData) {\n", tab)
        self.assertIn("message: 'No numeric data available for analysis',", engine)
        # the number under "Effect Size" is shown with its sign, and the word is chosen from the signed number
        self.assertIn("{debugReport.powerAnalysis?.observedEffectSize?.toFixed(3) || 'N/A'}", panel)
        self.assertIn("? (debugReport.powerAnalysis.observedEffectSize < 0.2 ? 'Small'", panel)
        self.assertIn("  analysis.observedEffectSize = effectSize;\n", engine)
        self.assertIn('A negative effect size reads "Small" whatever its size.', self.flat)

    def test_of_the_rank_tests_only_the_mann_whitney_test_gets_a_guardian_check(self):
        tab, engine = read(HUB_RANK_TESTS), read(DEBUGGER)
        check = tab[tab.index("      // Prepare data based on test type"):tab.index("        // Call Guardian service")]
        self.assertEqual(one_line(check), one_line("""
      // Prepare data based on test type
      let dataToCheck = null;
      let backendTestType = '';

      try {
        if (testType === 'mann-whitney') {
          if (Object.keys(groupedData).length !== 2) return;
          const groups = Object.values(groupedData);
          if (groups[0].length < 2 || groups[1].length < 2) return;
          dataToCheck = groupedData;
          backendTestType = 'mann_whitney';
        } else {
          // For other non-parametric tests, we'll add support later
          return;
        }
"""))
        self.assertEqual(tab.count("guardianService.checkAssumptions("), 1)
        # what the debugger then lists
        self.assertIn("if (!assumptions || Object.keys(assumptions).length === 0) {", engine)
        self.assertIn("message: 'No assumption checks were performed',", engine)
        self.assertEqual(tab.count("assumptions={guardianReport || {}}"), 2)

    def test_the_causal_page_has_no_link_and_reads_what_the_server_does_not_send(self):
        self.assertNotIn("/modules/causal-inference", re.findall(r"path:\s*'([^']+)'", read(NAVIGATION)))
        self.assertIn("{ path: '/modules/causal-inference', component: CausalInferenceModule,", read(ROUTES))
        page = read(CAUSAL_PAGE)
        self.assertIn("{dagAnalysis.adjustment_sets.map((set, i) => (", page)
        self.assertIn("{analysisResults.adjustment_sets.map((set, i) => (", read(CAUSAL_GRAPH))
        self.assertIn("{didResults.se?.toFixed(3)}", page)
        self.assertIn("{didResults.t_stat?.toFixed(2)}", page)
        for shown in ("{didResults.did_estimate?.toFixed(3)}", "{formatPValue(didResults.p_value)}",
                      "95% CI: [{didResults.ci_lower?.toFixed(3)}, {didResults.ci_upper?.toFixed(3)}]"):
            self.assertIn(shown, page)

    def test_the_regression_module_calls_methods_its_service_does_not_have(self):
        module, service = read(REGRESSION_MODULE), read(REGRESSION_SERVICE)
        called = sorted(set(re.findall(r"regressionService\.(\w+)\(", module)))
        self.assertEqual(called, ["makePrediction", "performElasticNetRegression", "performLassoRegression",
                                  "performLinearRegression", "performLogisticRegression", "performPolynomialRegression",
                                  "performRidgeRegression", "performRobustRegression"])
        defined = set(re.findall(r"^  (?:async )?(\w+)\(", service, re.M))
        self.assertEqual(set(called) & defined, set())
        self.assertLessEqual({"linearRegression", "polynomialRegression", "ridgeRegression", "robustRegression"}, defined)
        # the eight types of the menu, and what the module does with the error
        self.assertEqual(re.findall(r"^    (\w+): \{\n      name: '", module, re.M),
                         ["linear", "multiple", "polynomial", "logistic", "ridge", "lasso", "elasticnet", "robust"])
        self.assertIn("    } catch (err) {\n      setError(err.message);\n      setResults(null);", module)
        # the request of the service has no field `type`; and "Parse Data" asks the Guardian check
        request = service[service.index("const requestData = {"):service.index("const response = await api.post('/regression/', requestData);")]
        self.assertNotRegex(request, r"\btype\b")
        self.assertIn("const result = await GuardianService.checkAssumptions(\n          formattedData,\n          'regression',", module)

    def test_the_test_runner_puts_generated_values_to_guardian_and_only_a_development_build_has_it(self):
        runner = read(SRC / "components/MasterTestRunner.jsx")
        check = runner.split("const runGuardianCheck = async (test) => {")[1].split("const generateSampleData = (n) => {")[0]
        self.assertIn("group1: generateSampleData(30),\n          group2: generateSampleData(30)", check)
        self.assertIn("data.push(Math.random() * 100);", runner)
        routes = read(SRC / "routes/routeConfig.js")
        development_only = routes.split("if (process.env.NODE_ENV !== 'production') {")[1].split("\n}\n")[0]
        self.assertIn("path: '/test-runner',\n      component: lazy(() => import('../components/MasterTestRunner')),", development_only)
        self.assertEqual(routes.count("MasterTestRunner"), 1)
        text = one_line(read(FILE))
        self.assertIn("the page puts two groups of 30 generated values to Guardian, not a visitor's data.", text)

    def test_the_advisor_panel_answers_from_templates_and_the_model_that_the_server_names(self):
        panel = one_line(read(ADVISOR_PANEL))
        self.assertIn("<strong>AI service unavailable —</strong> showing offline template responses based on Guardian context. "
                      "Connect to the backend (set <code>ANTHROPIC_API_KEY</code> and restart the server) for live AI guidance.", panel)
        hook = read(ADVISOR_HOOK)
        self.assertIn("    if (response.status === 503) {\n      throw new Error('AI_UNAVAILABLE');", hook)
        self.assertIn("if (apiError.message === 'AI_UNAVAILABLE' || apiError.name === 'TypeError') {", hook)
        self.assertIn("const lowerMessage = message.toLowerCase();", hook)
        self.assertGreater(hook.count("lowerMessage.includes("), 5)
        self.assertIn("Based on your query, here are some things I can assist with:", hook)
        self.assertEqual(read(METHODS_WRITER).count("setGeneratedMethods(generateLocalMethods());"), 2)
        service = read(ADVISOR_SERVICE)
        self.assertIn('    DEFAULT_MODEL = "claude-sonnet-4-20250514"\n', service)
        self.assertIn("                model=self.DEFAULT_MODEL,\n                max_tokens=self.MAX_TOKENS,\n"
                      "                temperature=self.TEMPERATURE,\n", service)
        self.assertRegex(read(LOCK), r"(?m)^anthropic==\d")
        self.assertIn("The server answers a question with status 503, and the panel then shows a text of its own. The text is chosen by "
                      "words of the question and is not an answer to it.", self.flat)
        # the sentence of the first update on the SDK is gone: the locked SDK takes the arguments of the request
        import inspect

        import anthropic
        self.assertIn("temperature", inspect.signature(anthropic.Anthropic(api_key="not-a-key").messages.create).parameters)
        self.assertNotIn("is refused by the installed SDK", self.flat)

    def test_the_profiling_module_hands_a_whole_column_to_one_call(self):
        utils = read(HUB_UTILS)
        histogram = utils[utils.index("export const createHistogramBins = (data, numBins = 20) => {"):]
        histogram = histogram[:histogram.index("\n};\n")]
        self.assertIn("  const min = Math.min(...data);\n  const max = Math.max(...data);\n", histogram)
        profiling = read(HUB_PROFILING)
        # every numeric column goes to that function, whatever its length, and no file is refused for its size
        self.assertIn("const numericData = columnData.filter(v => typeof v === 'number' && !isNaN(v));", profiling)
        self.assertIn("const histogramBins = createHistogramBins(numericData, 20);", profiling)
        self.assertNotIn("file.size", profiling)
        self.assertIn("<strong>Max File Size:</strong> 10MB (recommended for browser performance)", profiling)
        self.assertIn('replaces the whole page with "Something went wrong", "RangeError: Maximum call stack size exceeded".', self.flat)
        # the landing page, which sends a visitor to this module, promises no size
        self.assertNotIn("observations supported", read(LANDING))

    def test_three_lessons_take_functions_their_helper_does_not_have(self):
        helper = read(SQC_HELPER)
        for name in ("quickControlChart", "quickAcceptanceSampling"):
            self.assertNotIn(name, helper)
        taken = {"Lesson02_VariablesControlCharts.jsx": "quickControlChart", "Lesson03_AttributesControlCharts.jsx": "quickControlChart",
                 "Lesson06_AcceptanceSampling.jsx": "quickAcceptanceSampling"}
        for lesson, name in taken.items():
            text = read(SQC_LESSONS / lesson)
            self.assertIn(f"const {{ {name} }} = useSQCAnalysisAPI();", text)
            self.assertIn(f"const response = await {name}({{", text)
            # the call stands in a try, and what is caught is what the box shows
            self.assertIn("setBackendError(error.message || 'Failed to connect to backend API');", text)
            self.assertIn(f"import {lesson[:-4]} from './lessons/{lesson[:-4]}';", read(SQC_LESSON_HUB))
        self.assertIn("<strong>Backend Error:</strong> {backendError}", read(SQC_LESSONS / "Lesson02_VariablesControlCharts.jsx"))
        self.assertIn("<strong>Backend Error:</strong> {backendError}", read(SQC_LESSONS / "Lesson03_AttributesControlCharts.jsx"))
        self.assertIn("📊 Perform Statistical Analysis", read(SQC_LESSONS / "Lesson02_VariablesControlCharts.jsx"))
        self.assertIn("Generate Optimal Plan with Backend API", read(SQC_LESSONS / "Lesson06_AcceptanceSampling.jsx"))
        self.assertIn('In lessons 2, 3 and 6 the button that asks the server shows a red box that ends "is not a function", and no '
                      "request is sent", self.flat)
        # no other lesson of the hub takes anything from the helper
        others = [path.name for path in sorted(SQC_LESSONS.glob("Lesson*.jsx")) if "useSQCAnalysisAPI" in read(path)]
        self.assertEqual(others, sorted(taken))

    def test_the_image_of_the_server_holds_no_program_that_reads_a_picture(self):
        dockerfile = read(Path(settings.BASE_DIR) / "Dockerfile")
        self.assertNotIn("tesseract", dockerfile.lower())
        self.assertNotIn("poppler", dockerfile.lower())
        self.assertIn('return "", ["OCR unavailable: the tesseract binary / pytesseract is not installed."]', read(OCR))
        page = read(BUNDLE_PAGE)
        self.assertIn("or click to browse — manuscript, supplements, raw-data tables, and figure images", page)
        self.assertIn("PNG / JPEG / TIFF", page)
        # the table of the files is closed in a report, until it is clicked
        report = read(VERIFY_REPORT)
        self.assertIn("export function IngestionReport({ ingestion, defaultExpanded = false }) {", report)
        self.assertIn("<IngestionReport ingestion={report.ingestion} />", report)
        self.assertIn("{ingestion.n_image_files} image", report)


@override_settings(RATE_LIMIT_ENABLED=False)
class WhatTheServerAnswersForTheEntriesOnThePagesTest(APITestCase):
    def _t_test(self, test_type):
        body = {"data1": BEFORE, "test_type": test_type, "options": {"check_assumptions": True}}
        if test_type != "one_sample":
            body["data2"] = AFTER
        response = self.client.post("/api/v1/stats/ttest/", body, format="json", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200, response.content[:200])
        return response.json()

    def test_the_question_route_reads_no_question(self):
        from api.v1.autonomous_views import THE_QUESTION_IS_NOT_READ

        text = " ".join(read(FILE).split())
        # What it answers now, to the page's request and to the request of the two clients.
        for body in ({"query": FOUR_QUESTIONS[1], "data": TWO_GROUPS_AND_TWO_COLUMNS, "mode": "plain_english", "alpha": 0.05},
                     {"question": FOUR_QUESTIONS[1], "data": TWO_GROUPS_AND_TWO_COLUMNS, "alpha": 0.05}):
            response = self.client.post("/api/v1/autonomous/query/", body, format="json", HTTP_X_FORWARDED_PROTO="https")
            self.assertEqual((response.status_code, response.json()), (501, {"error": THE_QUESTION_IS_NOT_READ}))
        self.assertIn(f'The route answers every request with status 501 and one sentence: "{THE_QUESTION_IS_NOT_READ}"', text)
        self.assertNotIn("question", read(ROOT / "sdk/python/src/stickforstats/autonomous.py"))
        self.assertIn("        question = question,\n", read(ROOT / "sdk/r/R/client.R"))
        self.assertIn("The R client and the Python client of PyPI (version 0.4.0) still have a call for a question, and get that "
                      "sentence.", text)
        # the two Jupyter packages send the request themselves, so that the sentence of the server is what they show
        for package in ("sdk/jupyter", "extensions/jupyter"):
            magics = read(ROOT / package / "src/stickforstats_jupyter/magics.py")
            self.assertNotIn("autonomous.query(", magics, package)
            self.assertEqual(magics.count('"autonomous/query/"'), 1, package)

    def test_the_fields_the_t_test_page_reads(self):
        page = read(T_TEST_PAGE)
        # (the page rounds what it shows since 23 Dec 2026; a value that the answer does not hold is shown as a dash)
        for line in ("{formatSixSignificant(results.mean_difference)}",
                     "[{formatSixSignificant(results.ci_lower)}, {formatSixSignificant(results.ci_upper)}]",
                     "{formatSixSignificant(results.effect_size)}"):
            self.assertIn(line, page)
        self.assertIn("export function formatSixSignificant(value) {", read(SRC / "utils/formatStats.js"))
        reads = ("mean_difference", "ci_lower", "ci_upper", "effect_size")
        for test_type in ("paired", "one_sample"):
            result = self._t_test(test_type)["high_precision_result"]
            self.assertEqual([name for name in reads if result.get(name) is not None], [], test_type)
            for shown in ("t_statistic", "df", "p_value", "se"):
                self.assertIsNotNone(result.get(shown), (test_type, shown))
        independent = self._t_test("two_sample")["high_precision_result"]
        self.assertEqual([name for name in reads if independent.get(name) is not None], list(reads))

    def test_the_hub_looks_for_the_mean_difference_under_a_name_the_paired_answer_does_not_have(self):
        self.assertIn("    meanDifference: num(hp.mean_diff),", read(HUB_SERVICE))
        self.assertIn("<TableCell align=\"right\">{fmt(pairedResult.sampleMean)}</TableCell>", read(HUB_PARAMETRIC))
        result = self._t_test("paired")["high_precision_result"]
        self.assertNotIn("mean_diff", result)
        # the mean of the differences is there, under "mean", and it is the statistic times the standard error
        mean, se, t = (float(result[name]) for name in ("mean", "se", "t_statistic"))
        self.assertAlmostEqual(mean, sum(b - a for b, a in zip(BEFORE, AFTER)) / len(BEFORE), places=12)
        self.assertAlmostEqual(mean, t * se, places=12)

    def test_the_debugger_does_not_read_the_two_columns_it_is_handed(self):
        engine = read(DEBUGGER)
        extract = engine[engine.index("function extractNumericValues(data) {"):]
        extract = extract[:extract.index("\n}\n") + 3]
        for read_form in ("if (Array.isArray(data)) {", "if (data.values && Array.isArray(data.values)) {", "if (data.groups) {"):
            self.assertIn(read_form, extract)
        self.assertNotIn("values1", engine)
        self.assertIn("message: 'No numeric data available for analysis',", engine)
        # the paired result hands the debugger its two columns as values1 and values2
        hub = read(HUB_PARAMETRIC)
        panel = hub[hub.index('<DebuggerPanel\n            testType="paired_t_test"'):]
        self.assertIn("values1: pairs.first,\n              values2: pairs.second,", panel[:400])

    def _rank_test(self, name, body):
        response = self.client.post(f"/api/v1/nonparametric/{name}/", body, format="json", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200, response.content[:200])
        return response.json()["results"]

    def _post(self, url, body):
        """Status and JSON body (None when the answer is not JSON) of a request whose failure is answered, not raised."""
        from rest_framework.test import APIClient

        response = APIClient(raise_request_exception=False).post(url, body, format="json", HTTP_X_FORWARDED_PROTO="https")
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, None

    def test_the_graph_analysis_sends_an_object_and_the_difference_in_differences_other_names(self):
        status, answer = self._post("/api/v1/core/causal/dag/analyze/",
                                    {"edges": [["z", "t"], ["z", "y"], ["t", "y"]], "treatment": "t", "outcome": "y"})
        self.assertEqual(status, 200, answer)
        sets = answer["results"]["adjustment_sets"]
        self.assertIsInstance(sets, dict)
        self.assertIn("valid_adjustment_sets", sets)
        rows = [{"y": round(10.0 + 0.5 * unit + post + 1.6 * (unit < 4) * post + (0.1 if (unit + post) % 2 else -0.1), 2),
                 "treated": int(unit < 4), "post": post} for unit in range(8) for post in (0, 1)]
        status, answer = self._post("/api/v1/core/causal/did/", {"data": rows, "outcome": "y", "treatment": "treated", "post": "post"})
        self.assertEqual(status, 200, answer)
        for key in ("did_estimate", "std_error", "t_statistic", "p_value", "ci_lower", "ci_upper"):
            self.assertIsInstance(answer["results"][key], float, key)
        for key in ("se", "t_stat"):
            self.assertNotIn(key, answer["results"])
        text = one_line(read(FILE))
        self.assertIn("`POST /api/v1/core/causal/dag/analyze/` for a graph, and `POST /api/v1/core/causal/did/` for the two missing "
                      "numbers (`results.std_error`, `results.t_statistic`).", text)

    def test_the_regression_route_answers_a_direct_request_and_refuses_the_one_of_the_page(self):
        import numpy as np

        x = [1, 2, 3, 4, 5, 6, 7, 8]
        y = [7.9, 5.05, 12.1, 8.7, 14.95, 8.45, 12.95, 18.2]
        status, answer = self._post("/api/v1/regression/", {"type": "simple_linear", "X": x, "y": y})
        self.assertEqual(status, 200, answer)
        slope, intercept = np.polyfit(x, y, 1)
        self.assertAlmostEqual(float(answer["coefficients"]["X1"]), slope, places=9)
        self.assertAlmostEqual(float(answer["intercept"]), intercept, places=9)
        status, answer = self._post("/api/v1/regression/", {"data": {"X": x, "y": y, "feature_names": []}, "method": "linear",
                                                            "parameters": {"confidence_level": 0.95}, "options": {}})
        self.assertEqual(status, 400)
        self.assertEqual(list(answer), ["type"])
        # what "Parse Data" asks of the Guardian check for those eight rows
        status, answer = self._post("/api/guardian/check/", {"data": [x, y], "test_type": "regression", "alpha": 0.05})
        self.assertEqual(status, 200, answer)
        self.assertTrue(answer["can_proceed"])
        self.assertEqual(answer["violations"], [])
        text = one_line(read(FILE))
        self.assertIn('"Parse Data" shows a Guardian panel for the typed rows, although no regression follows.', text)
        self.assertIn('`POST /api/v1/regression/` with `{"type": "simple_linear", "X": [...], "y": [...]}` answers with the '
                      "coefficients.", text)

    def _genes_as_a_file(self, rows):
        head = "gene,ctrl_1,ctrl_2,ctrl_3,ctrl_4,treat_1,treat_2,treat_3,treat_4"
        return head + "\n" + "\n".join(name + "," + ",".join("" if v is None else str(v) for v in row)
                                       for name, row in zip(GENE_NAMES, rows))

    def _as_the_page_sends(self, rows):
        return {"csv_data": self._genes_as_a_file(rows), "sample_groups": ["control"] * 4 + ["treatment"] * 4,
                "group1_name": "control", "group2_name": "treatment", "alpha": 0.05, "input_scale": "linear"}

    def test_the_advisor_routes_without_a_key(self):
        import os
        from unittest import mock

        from ai_advisor.services import ai_service

        with mock.patch.dict(os.environ), mock.patch.object(ai_service, "_service_instance", None):
            os.environ.pop("ANTHROPIC_API_KEY", None)
            status, answer = self._post("/api/v1/ai-advisor/chat/", {"message": "How do I compare means between two groups?",
                                                                     "conversation_id": "known-issues-test"})
            self.assertEqual((status, answer["error_type"]), (503, "configuration"))
        text = one_line(read(FILE))
        self.assertIn("The server answers a question with status 503, and the panel then shows a text of its own.", text)

    def _bundle(self, files):
        # the server of the test may hold the program; the image does not, and this is what it then answers
        with mock.patch("core.manuscript.image_ocr.tesseract_available", return_value=False):
            return self.client.post("/api/v1/verify/bundle/", {"files": files}, format="multipart", HTTP_X_FORWARDED_PROTO="https")

    def test_a_figure_in_a_bundle_is_skipped_and_the_report_is_made_without_it(self):
        manuscript = SimpleUploadedFile(
            "manuscript.txt", b"Results\n\nThe treatment group scored higher than the control group, t(28) = 2.10, p = .045.\n")
        figure = SimpleUploadedFile("figure.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
        response = self._bundle([manuscript, figure])
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        ingestion = answer["ingestion"]
        self.assertEqual((ingestion["n_files"], ingestion["n_manuscript_files"], ingestion["n_image_files"], ingestion["ocr_used"]),
                         (2, 1, 0, False))
        listed = ingestion["files"][1]
        self.assertEqual((listed["name"], listed["kind"], listed["role"], listed["ok"]), ("figure.png", "image", "skipped", False))
        self.assertEqual(listed["error"], "no statistic could be extracted from the figure")
        self.assertEqual(listed["warnings"], ["OCR unavailable: the tesseract binary / pytesseract is not installed."])
        # the one claim of the report is the sentence of the text
        self.assertEqual(answer["n_claims"], 1)

    def test_a_scan_as_the_only_manuscript_is_refused(self):
        scan = SimpleUploadedFile("scan.pdf", b"%PDF-1.4\n%%EOF\n")
        response = self._bundle([scan])
        self.assertEqual(response.status_code, 400, response.content[:300])
        self.assertEqual(response.json()["error"],
                         "No manuscript text could be extracted from the bundle (no readable manuscript or OCR'able figure was found).")

    def _json(self, url, body):
        response = self.client.post(url, body, format="json", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200, (url, response.content[:200]))
        return response.json()

    def test_the_answers_no_longer_advise_a_rank_test_after_their_normality_check(self):
        flat = one_line(read(FILE))
        skewed = [0.4, 0.5, 0.7, 0.9, 1.1, 1.4, 1.8, 2.6, 4.1, 7.5, 15.0, 41.0]
        even = [3.6, 3.9, 4.1, 4.2, 4.4, 4.5, 4.7, 4.8, 5.0, 5.3, 5.6, 6.0]
        third = [0.3, 0.6, 0.8, 1.0, 1.3, 1.7, 2.2, 3.0, 4.6, 8.0, 12.0, 30.0]
        check = {"options": {"check_assumptions": True}}
        t_test = self._json("/api/v1/stats/ttest/", dict(check, test_type="two_sample", data1=skewed, data2=even))
        anova = self._json("/api/v1/stats/anova/", dict(check, anova_type="one_way", groups=[skewed, even, third]))
        normality = self._json("/api/guardian/validate/normality/", {"data": skewed})
        self.assertEqual((t_test["recommendations"], anova["recommendations"]), ([], []))
        self.assertIs(normality["is_normal"], False)
        self.assertNotIn("non-parametric", json.dumps(normality))
        # The entry that said "the page still does" left when the guidelines of the hub were written again: neither the
        # answers nor the page give the advice now.
        self.assertNotIn("no longer give this advice; the page still does.", flat)
        self.assertNotIn("Use normality tests before parametric tests", flat)

    def test_a_regression_with_an_exact_fit(self):
        from api.v1.regression_views import HighPrecisionRegressionView

        text = " ".join(read(FILE).split())
        url = "/api/v1/stats/regression/"

        def ask(kind, X, y):
            response = self.client.post(url, {"type": kind, "X": X, "y": y}, format="json", HTTP_X_FORWARDED_PROTO="https")
            return response.status_code, response.json()

        # an exact function of two predictors: one table is answered without an F test, another with status 500
        rows = [[1, 2], [2, 1], [3, 5], [4, 3], [5, 8], [6, 2]]
        status, answer = ask("multiple_linear", rows, [1 + 2 * a - b for a, b in rows])
        self.assertEqual((status, answer["statistics"], answer["metrics"]["r_squared"]),
                         (200, {"f_statistic": None, "f_p_value": None}, "1.0"))
        other = [[1, 2], [2, 1], [3, 4], [4, 3], [5, 6], [6, 2]]
        self.assertEqual(ask("multiple_linear", other, [1 + 2 * a - b for a, b in other]), (500, {"error": ""}))
        self.assertIn("When the response is an exact function of two or more predictors, the answer has an R squared of 1 and no F test, "
                      "or status 500, as the arithmetic rounds.", text)
        # an exact line, a response that does not vary, two rows
        for X, y in (([1, 2, 3, 4, 5, 6], [3, 5, 7, 9, 11, 13]), ([1, 2, 3, 4, 5, 6], [4, 4, 4, 4, 4, 4]), ([1, 2], [3, 5])):
            self.assertEqual(ask("simple_linear", X, y), (500, {"error": ""}))
        self.assertIn("an exact line with one predictor, a response that does not vary and a request of two rows are "
                      "answered with status 500 and an empty message.", text)
        for path in ("/api/v1/regression/", "/api/v1/regression/linear/", "/api/v1/regression/multiple/", url):
            self.assertIs(resolve(path).func.view_class, HighPrecisionRegressionView)
