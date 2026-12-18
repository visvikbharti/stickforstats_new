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
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from scipy import stats
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient, APITestCase

from core.guardian import procedures, scope

FILE = Path(settings.BASE_DIR).parent / "KNOWN_ISSUES.md"


def about_the_pages_of(section):
    """The entries of a section that say what a page does today (they are listed at the end of this file)."""
    return [entry for entry in re.findall(r"^### (.+)$", section, re.M) if entry in ENTRIES_OF_THE_PAGES]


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
        rank_tests, rest = ours.split("\n## The genomics page\n")
        genomics_page, rest = rest.split("\n## Repeated-measures ANOVA\n")
        repeated, rest = rest.split("\n## The t-test of two samples and the one-way ANOVA\n")
        t_test_and_anova, rest = rest.split("\n## A value that lies far from the others\n")
        far_value, rest = rest.split("\n## The chi-square test of independence\n")
        chi_square, rest = rest.split("\n## Fisher's exact test\n")
        fishers_exact_test, rest = rest.split("\n## The rank correlations\n")
        rank_correlations, rest = rest.split("\n## The Friedman test\n")
        friedman, rest = rest.split("\n## The Kruskal-Wallis test\n")
        kruskal_wallis, rest = rest.split("\n## The question page (`/smart-analysis`)\n")
        question_page, rest = rest.split("\n## The manuscript check (`/manuscript-verifier`)\n")
        manuscript_check, rest = rest.split("\n## The routes of the tests\n")
        routes, rest = rest.split("\n## The unit of analysis\n")
        # the sections on what the pages do stand between the unit of analysis and the part outside the registry
        unit_of_analysis, pages = rest.split("\n## The t-test page (`/modules/t-test-real`)\n")
        on_the_question_page = re.findall(r"^### (.+)$", question_page, re.M)
        on_the_pages = re.findall(r"^### (.+)$", pages, re.M)
        self.assertEqual(on_the_question_page + about_the_pages_of(manuscript_check) + on_the_pages, ENTRIES_OF_THE_PAGES)
        for entry in on_the_question_page + on_the_pages:
            self.assertNotIn(scope.NOT_ASSESSED, entry)
        self.assertEqual(re.findall(r"^### (.+)$", unit_of_analysis, re.M), ["Identifiers are compared as written"])
        about_the_friedman_test = re.findall(r"^### (.+)$", friedman, re.M)
        self.assertEqual(about_the_friedman_test,
                         ["`groups` holds the conditions, and some requests get no result any more: results differ from version 1.2.0"])
        self.assertIn("\nThis test is a Guardian procedure, and its route puts each request to Guardian before it computes.", friedman)
        self.assertIn("friedman", procedures.REGISTRY)
        about_fishers_exact_test = re.findall(r"^### (.+)$", fishers_exact_test, re.M)
        self.assertEqual(about_fishers_exact_test, ["P-values below one in a million could be wrong in version 1.2.0, and some requests are "
                                                    "refused or get no result any more"])
        self.assertIn("\nThis test is a Guardian procedure, and its route puts each request to Guardian before it computes.", fishers_exact_test)
        self.assertIn("fisher_exact", procedures.REGISTRY)
        about_the_kruskal_wallis_test = re.findall(r"^### (.+)$", kruskal_wallis, re.M)
        self.assertEqual(about_the_kruskal_wallis_test, ["Some requests are refused or get no result any more, and a missing value is left out: "
                                                         "results differ from version 1.2.0",
                                                         "Groups whose rank sums do not differ at all: version 1.2.0 answers with status 500 "
                                                         "through the engine"])
        self.assertIn("\nThis test is a Guardian procedure, and its route puts each request to Guardian before it computes.", kruskal_wallis)
        self.assertIn("kruskal_wallis", procedures.REGISTRY)
        about_the_manuscript_check = re.findall(r"^### (.+)$", manuscript_check, re.M)
        self.assertEqual(about_the_manuscript_check, ["Which t-test is recomputed for a sentence: verdicts differ from version 1.2.0"]
                         + about_the_pages_of(manuscript_check))
        self.assertIn("\nStudent's t-test, Welch's t-test and the paired t-test are Guardian procedures.", manuscript_check)
        self.assertEqual({"independent_t", "welch_t", "paired_t"} - set(procedures.REGISTRY), set())
        self.assertEqual(re.findall(r"^### (.+)$", routes, re.M),
                         ["Routes that compute a procedure of the registry and do not ask Guardian themselves"])
        self.assertIn("\nThe tests of this section are Guardian procedures.", routes)
        about_the_two_tests = re.findall(r"^### (.+)$", rank_tests, re.M)
        self.assertEqual(about_the_two_tests, [
            "Results on tied or decimal data, with pairs that do not differ, and one-sided results differ from version 1.2.0",
            "Outside these sizes, data with very few distinct values get an approximation that rejects too often",
            "The Mann-Whitney route asks Guardian first: some requests are refused, and a missing value is left out",
            "The Wilcoxon route and the sign route ask Guardian first: some requests are refused, and a missing value is left out",
            "A rank test reads a value as it is written with 12 significant digits: some results differ, and some requests are stopped",
            "The method of the p-value is shown on one page only",
            "A page that computes the Mann-Whitney test in the browser"])
        about_the_genomics_page = re.findall(r"^### (.+)$", genomics_page, re.M)
        self.assertEqual(about_the_genomics_page, ["The test for every gene is gone: results differ from version 1.2.0"])
        about_repeated_measures = re.findall(r"^### (.+)$", repeated, re.M)
        self.assertEqual(about_repeated_measures, [
            "The p-value is the corrected one in every case: results differ from version 1.2.0",
            "The Repeated Measures tab of the analysis hub computes in the browser"])
        about_the_t_test_and_the_anova = re.findall(r"^### (.+)$", t_test_and_anova, re.M)
        self.assertEqual(about_the_t_test_and_the_anova, [
            "A request that does not name the test gets Welch's test: results differ from version 1.2.0",
            "The comparisons of the Tukey and the Games-Howell test hold no p-value"])
        self.assertIn("\nWelch's t-test, Student's t-test, Welch's ANOVA and the one-way ANOVA are Guardian procedures.", t_test_and_anova)
        self.assertEqual({"welch_t", "independent_t", "welch_anova", "one_way_anova"} - set(procedures.REGISTRY), set())
        about_the_chi_square_test = re.findall(r"^### (.+)$", chi_square, re.M)
        self.assertEqual(about_the_chi_square_test,
                         ["A chi-square test of a 2 x 2 table through the engine has another p-value than in version 1.2.0"])
        about_the_rank_correlations = re.findall(r"^### (.+)$", rank_correlations, re.M)
        self.assertEqual(about_the_rank_correlations, ["P-values of few pairs, of rows in perfect order and of tied values differ from "
                                                       "version 1.2.0",
                                                       "A variable that takes a single value is answered with status 422 on the correlation route",
                                                       "A rank correlation of a variable whose range lies at one part in 10^12 of its size"])
        about_a_far_value = re.findall(r"^### (.+)$", far_value, re.M)
        self.assertEqual(about_a_far_value, ["The check is a warning, looks for one value in each sample, and needs three different values"])
        self.assertIn("\nThe tests that this check belongs to (the t-tests, the analyses of variance and Pearson's\ncorrelation) are "
                      "Guardian procedures.", far_value)
        with_the_check = sorted(key for key, spec in procedures.REGISTRY.items()
                                if any(a.name.startswith("outliers") for a in spec.assumptions))
        self.assertEqual(with_the_check, ["independent_t", "one_sample_t", "one_way_anova", "paired_t", "pearson", "repeated_measures_anova",
                                          "welch_anova", "welch_t"])
        self.assertIn("\nThis test is a Guardian procedure.", chi_square)
        self.assertIn("\nSpearman's rank correlation and Kendall's tau are Guardian procedures.", rank_correlations)
        self.assertEqual({"chi_square_independence", "spearman", "kendall"} - set(procedures.REGISTRY), set())
        for entry in (about_the_two_tests + about_the_genomics_page + about_repeated_measures + about_the_t_test_and_the_anova
                      + about_a_far_value + about_the_chi_square_test + about_fishers_exact_test + about_the_rank_correlations + about_the_manuscript_check
                      + about_the_friedman_test + about_the_kruskal_wallis_test):
            self.assertNotIn(scope.NOT_ASSESSED, entry)
        self.assertIn("\nThis test is a Guardian procedure.", repeated)
        self.assertIn("repeated_measures_anova", procedures.REGISTRY)
        self.assertIn("## The Wilcoxon signed-rank test and the Mann-Whitney test\n\nThese two tests are Guardian procedures.", ours)
        self.assertEqual({"wilcoxon_signed_rank", "mann_whitney_u"} - set(procedures.REGISTRY), set())
        self.assertIn("\nThe analysis of this page is a count model for raw RNA-seq counts. A count model is not a Guardian\n"
                      "procedure: Guardian checks the design before the model is fitted, and the answer says that the\n"
                      "model itself is not assessed.", genomics_page)
        self.assertNotIn("count", " ".join(procedures.REGISTRY))        # no procedure of the registry is a count model
        self.assertEqual(procedures.REGISTRY["welch_t"].label, "Welch's t-test")
        self.assertIn("**No analysis named in the sections below is one of them.", others)

    def test_the_marker_it_shows_is_the_marker_the_code_returns(self):
        marker = scope.not_assessed("lmm")["guardian"]
        self.assertIn(f'"guardian": {{"assessed": false, "status": "{marker["status"]}"}}', self.text)
        self.assertIs(marker["assessed"], False)

    def test_the_families_whose_routes_carry_the_statement(self):
        from tests.test_the_other_routes_carry_the_marker import FAMILIES, every_route, of_the_families, writes_the_marker_itself

        self.assertIn("**What counts as an analysis:** a result that a reader could report in a paper, as a finding or as\n"
                      "a planning number, and that rests on assumptions about data. Every route that answers with an\n"
                      "analysis that is not one of the procedures above says so in every result it returns:", self.text)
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
        self.assertIn("and four routes of quality control\n(a control chart, process capability, a measurement-system analysis, "
                      "an acceptance-sampling plan).", self.text)
        quality_control = {path: scope.marked_analysis(callback) for path, callback in every_route() if path.startswith("api/v1/sqc-analysis/")}
        self.assertEqual(len(quality_control), 6)        # four that compute from the request, a simulation, demonstration data
        self.assertEqual(sorted(filter(None, quality_control.values())),
                         ["acceptance_sampling", "control_chart", "measurement_system_analysis", "process_capability"])

    def test_the_analyses_the_paragraph_names_are_marked_and_what_it_leaves_out_is_not(self):
        from tests.test_every_route_is_sorted import MARKED, NOT_AN_ANALYSIS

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
        self.assertIn("It does not stand on a probability read from a distribution, a random sample, a simulation,\n"
                      "descriptive statistics or a recommendation in words.", self.text)
        for reason in ("probability calculators, random samples and simulations",
                       "descriptive statistics: values that describe the data and rest on no assumption about them",
                       "advice in words: a recommendation, a plan, a translation of a result; none is a result"):
            self.assertTrue(NOT_AN_ANALYSIS[reason], reason)
        self.assertIn("`POST /api/v1/stats/anova/` answers a\ntwo-way design and a MANOVA with the statement, and a one-way or a "
                      "repeated-measures ANOVA without\nit.", self.text)
        self.assertIn("answer\nordinary least squares without it, and a polynomial, logistic, ridge, lasso, robust, quantile or\n"
                      "stepwise regression with it.", self.text)

    @override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
    def test_the_check_answers_such_an_analysis_with_that_statement_and_nothing_else(self):
        from django.test import Client

        from core.guardian.guardian_core import GuardianCore
        from tests.test_every_route_is_sorted import MARKED

        guardian = GuardianCore()
        names = guardian.names_not_assessed()
        self.assertIn(f"`POST /api/guardian/check/` knows {len(names)} names of such analyses; the API documentation lists them. It answers "
                      "a request that carries one of them with the same statement and nothing else: no list of checks, no finding and "
                      f"no score. Until version 1.3.0 it answered {len(names) - 1} of them with checks borrowed from the tests on means "
                      "and, where they found nothing, a full score. The other one is `chi_square_goodness_of_fit`, the name under which "
                      "the route of that test reports its method: version 1.2.0 answered it with the checks of the chi-square test of "
                      "a table. A name that the check does not know is refused with status 400.", " ".join(self.text.split()))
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
        # the route of the goodness-of-fit test reports its method by the name that the check knows
        computed = Client().post("/api/v1/categorical/chi-square/goodness/", json.dumps({"observed": [18, 22, 20, 40]}),
                                 content_type="application/json")
        self.assertEqual((computed.status_code, computed.json().get("method")), (200, "chi_square_goodness_of_fit"))
        # a name the check does not know: among them the names under which the routes of the other analyses are marked
        unknown = sorted(set(MARKED.values()) - set(names))
        self.assertGreaterEqual(len(unknown), 30)
        self.assertIn("goodness_of_fit_test", unknown)
        for name in unknown + ["variance_test"]:
            answer = check(name)
            self.assertEqual((answer.status_code, answer.json().get("error_type")), (400, "UnknownTestTypeError"), name)
            self.assertNotIn("guardian", answer.json())

    # The two routes of the per-gene test of version 1.2.0: the file names them to say that they are gone.
    GONE = ("/api/v1/genomics/differential-expression/", "/api/v1/genomics/volcano-plot/")

    def test_every_route_it_names_exists(self):
        routes = sorted(set(re.findall(r"`POST (/api/[a-z0-9/\-]+/)`", self.text)))
        self.assertGreaterEqual(len(routes), 15)
        self.assertLessEqual(set(self.GONE), set(routes))
        for route in routes:
            with self.subTest(route=route):
                if route in self.GONE:
                    with self.assertRaises(Resolver404):
                        resolve(route)
                    continue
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
        self.text = FILE.read_text(encoding="utf-8")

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
        self.assertIn("is that p-value times a fixed number (12, 15, 18 or 20, by the kind of skewness, with an upper limit of 0.12 to "
                      "0.20), or 0.15 when it recommends a rank transformation, and `expected_improvement` is computed from the "
                      "estimate. No transformation is run for either number.", flat)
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
        self.assertIn(f"For a left-skewed column (p = {current:.8f}) the estimate was {estimate:.7f}, and the column after the recommended "
                      f"inverse transformation has p = {after:.1e}: a smaller p-value than before the transformation.", flat)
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
class TheSixViewSetsOfQualityControlAreGoneTest(TestCase):
    """The six sets of routes that were to keep an analysis are removed. The entry says what went with them."""
    SIX = ("control-charts", "process-capability", "acceptance-sampling", "msa", "economic-design", "spc-implementation")
    WENT_WITH_THEM = ("economic-design/calculate_roi/", "economic-design/compare_alternatives/",
                      "economic-design/cost_of_quality/", "spc-implementation/industry_recommendations/")
    ONE = "00000000-0000-4000-8000-000000000002"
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
        self.entry = self.text[self.text.index("### The six sets of routes that were to keep an analysis are gone"):]
        user = get_user_model().objects.create_user(username="reader", email="reader@example.org", password="x" * 14)
        self.client = APIClient(raise_request_exception=False)
        self.client.force_authenticate(user=user)

    def test_every_address_under_the_six_is_answered_404_signed_in_or_not(self):
        self.assertIn("every address under these six is answered 404 since version 1.3.0.", self.entry)
        for name in self.SIX:
            route = f"/api/v1/sqc-analysis/{name}/"
            self.assertIn(f"`{route}`", self.entry)
            for client in (self.client, APIClient(raise_request_exception=False)):
                self.assertEqual(client.get(route).status_code, 404, route)
                self.assertEqual(client.post(route, "{}", content_type="application/json").status_code, 404, route)
                self.assertEqual(client.get(f"{route}{self.ONE}/").status_code, 404, route)
                self.assertEqual(client.delete(f"{route}{self.ONE}/").status_code, 404, route)

    def test_the_four_actions_that_computed_went_with_them(self):
        self.assertIn("Four actions under them did\n  compute, from the request alone, and went with them:", self.entry)
        self.assertIn("For the\n  four actions that went there is no route any more.", self.entry)
        for action in self.WENT_WITH_THEM:
            self.assertIn(f"`{action}`", self.entry)
            route = "/api/v1/sqc-analysis/" + action
            self.assertEqual(self.client.post(route, "{}", content_type="application/json").status_code, 404, action)
            self.assertEqual(self.client.get(route).status_code, 404, action)

    def test_the_code_holds_none_of_the_six_and_no_router(self):
        from sqc_analysis.api import urls, views

        for name in ("ControlChartViewSet", "ProcessCapabilityViewSet", "AcceptanceSamplingViewSet",
                     "MeasurementSystemAnalysisViewSet", "EconomicDesignViewSet", "SPCImplementationViewSet",
                     "Dataset", "AnalysisSession", "AnalysisResult"):
            self.assertFalse(hasattr(views, name), name)
        self.assertFalse(hasattr(urls, "router"))
        self.assertEqual(sorted(pattern.name for pattern in urls.urlpatterns),
                         ["demo", "quick-capability", "quick-control-chart", "quick-msa", "quick-sampling", "simulation"])

    def test_the_three_interval_view_sets_without_an_address_are_gone(self):
        from confidence_intervals.api import calculation_views, views
        from confidence_intervals.api.urls import router

        for name in ("ConfidenceIntervalCalculationViewSet", "CoverageSimulationViewSet", "DistributionCalculationViewSet"):
            self.assertFalse(hasattr(views, name), name)
        # the calculators' routes are those of the other module, as before
        self.assertEqual({prefix: viewset.__module__.rsplit(".", 1)[-1] for prefix, viewset, _ in router.registry},
                         {"projects": "views", "data": "views", "results": "views", "simulations": "views", "resources": "views",
                          "calculate": "calculation_views"})
        self.assertTrue(hasattr(calculation_views, "ConfidenceIntervalCalculationViewSet"))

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
class TheGenomicsPageTest(TestCase):
    """The section on the genomics page: the test for every gene is gone, with its two routes."""

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        self.section = text[text.index("\n## The genomics page\n"):text.index("\n## Repeated-measures ANOVA\n")]
        self.flat = " ".join(self.section.split())

    def test_the_two_routes_of_version_1_2_0_are_gone(self):
        self.assertIn("### The test for every gene is gone: results differ from version 1.2.0", self.flat)
        self.assertIn("The two routes of version 1.2.0, `POST /api/v1/genomics/differential-expression/` and `POST "
                      "/api/v1/genomics/volcano-plot/`, are gone: a request to either is answered with status 404.", self.flat)
        body = {"expression_matrix": [[1.0, 2.0, 3.0, 4.0, 5.0, 6.5]], "sample_groups": ["a"] * 3 + ["b"] * 3, "declared_independent": True}
        named = re.findall(r"`POST (/api/v1/genomics/[a-z-]+/)`", self.flat)
        self.assertEqual(named, ["/api/v1/genomics/differential-expression/", "/api/v1/genomics/volcano-plot/",
                                 "/api/v1/genomics/count-models/"])
        for gone in named[:2]:
            answer = self.client.post(gone, json.dumps(body), content_type="application/json")
            self.assertEqual(answer.status_code, 404, gone)
        # the route that the page uses answers this body, which is not one of its requests, as a request that it cannot read
        self.assertEqual(self.client.post(named[2], json.dumps(body), content_type="application/json").status_code, 400)

    def test_the_page_sends_its_request_to_the_count_models(self):
        self.assertIn("The page now sends a table of raw counts and a sample sheet to `POST /api/v1/genomics/count-models/`, which fits "
                      "edgeR, DESeq2 or limma-voom with the design that follows from what the user declares about the samples.", self.flat)
        page = (Path(settings.BASE_DIR).parent / "frontend" / "src" / "pages" / "GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")
        self.assertIn("`${API_BASE}/genomics/count-models/`", page)
        for gone in ("differential-expression", "volcano-plot"):
            self.assertNotIn(gone, page)
        from core.services.genomics import count_models

        self.assertEqual(sorted(count_models.ENGINES), ["deseq2", "edger_ql", "limma_voom"])

    def test_a_table_that_does_not_hold_raw_counts_is_stopped(self):
        self.assertIn("A table that does not hold raw counts (normalised or log-transformed values) is stopped and not analysed.", self.flat)
        body = {"gene_names": ["g1", "g2"], "sample_names": ["s1", "s2", "s3", "s4"], "counts": [[1.5, 2.25, 3.5, 4.75], [0.5, 1.5, 2.5, 3.5]],
                "conditions": ["a", "a", "b", "b"], "declared_independent": True, "contrast": {"level": "b", "against": "a"}}
        answer = self.client.post("/api/v1/genomics/count-models/", json.dumps(body), content_type="application/json")
        self.assertEqual((answer.status_code, answer.json()["status"], answer.json()["stopped_by"]), (422, "stopped", "raw_counts"))

    def test_what_the_section_says_of_version_1_2_0(self):
        """The code of version 1.2.0 cannot be run from this branch. The sentence was read against that code (the service at the
        tag v1.2.0: the names of its five tests, its two Shapiro-Wilk and two Levene calls, its level of 0.05, and a call that
        takes no subjects) when the routes were removed."""
        self.assertIn("It chose a test for each gene from that gene's own Shapiro-Wilk and Levene tests at p < 0.05: Student's t-test, "
                      "Welch's t-test or the Mann-Whitney test, and a one-way ANOVA or a Kruskal-Wallis test for three or more groups. It "
                      "took no information about which samples came from the same subject.", self.flat)
        self.assertIn("compute again any result of version 1.2.0 of this analysis, from the raw counts.", self.flat)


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
                       "is read as an independent design, and a test that assumes independence runs.",
                       'a number in one group and a text in the other (1 and "1"), two texts that look the same and are written '
                       "differently (spaces at the ends, a character without a width, a letter with its accent written in two ways), "
                       "and an identifier that is missing."):
            self.assertIn(needed, self.flat)
        entry = self.flat[self.flat.index("### Identifiers are compared as written"):]
        entry = entry[:entry.index("## The t-test page")]            # the section that follows it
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
        look_alike_ids = friedman([["s1 "] + [f"s{i}" for i in range(2, 7)], [f"s{i}" for i in range(1, 7)], [f"s{i}" for i in range(1, 7)]])
        self.assertEqual(look_alike_ids.status_code, 400)
        self.assertIn("which look the same and are two units as they stand; write each unit one way", look_alike_ids.json()["error"])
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
        # what the eye cannot tell apart is refused
        others = [f"t{i}" for i in range(2, 7)]
        look_alike = "which look the same and are two units as they stand; write each unit one way"
        refused = [
            ("unit_ids hold texts and numbers", list(range(1, 7)), [str(i) for i in range(1, 7)]),
            (look_alike, ["s1 "] + subjects[1:], ["s1"] + others),                     # a space at the end
            (look_alike, ["s1\u200b"] + subjects[1:], ["s1"] + others),                # a character without a width
            (look_alike, ["caf\u00e9"] + subjects[1:], ["cafe\u0301"] + others),       # an accent written in two ways
            ("without an identifier", [None] + subjects[1:], [f"t{i}" for i in range(1, 7)]),
        ]
        for sentence, first, second in refused:
            for response in self._answers(first, second):
                self.assertEqual(response.status_code, 400, (sentence, first[0]))
                self.assertIn(sentence, response.json()["error"])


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


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheChiSquareTestAndTheRankCorrelationsTest(TestCase):
    """The entry on the chi-square test of a 2 x 2 table and the entry on the two rank correlations."""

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

    def test_the_table_of_the_entry(self):
        for needed in ("### A chi-square test of a 2 x 2 table through the engine has another p-value than in version 1.2.0",
                       "For the table [[30, 20], [25, 35]] the engine answered p = 0.085 and answers p = 0.056.",
                       "No page of the site calls that route."):
            self.assertIn(needed, self.flat)
        engine = self._post(self.ENGINE, {"test": "chi_square_independence", "data": {"observed": self.TABLE}, "declared_independent": True})
        route = self._post(self.ROUTE, {"contingency_table": self.TABLE})["results"]
        asked = self._post(self.ROUTE, {"contingency_table": self.TABLE, "yates_correction": True})["results"]
        without = "Pearson's chi-square, no continuity correction"
        self.assertEqual((f"{engine['result']['p_value']:.3f}", f"{float(route['p_value']):.3f}", f"{float(asked['p_value']):.3f}"),
                         ("0.056", "0.056", "0.085"))
        self.assertEqual((engine["result"]["additional"]["method"], route["method"], asked["method"]),
                         (without, without, "Pearson's chi-square, with Yates' continuity correction"))
        # what version 1.2.0 computed in the engine: SciPy's own choice for a 2 x 2 table
        self.assertEqual(f"{stats.chi2_contingency(self.TABLE)[1]:.3f}", "0.085")
        # no page calls the engine's route: the function that would is named in its own file and nowhere else
        named = [path.name for path in self._sources() if "executeCascade" in path.read_text(encoding="utf-8")]
        self.assertEqual(named, ["AutonomousService.js"])
        # and the address of the route stands on the page that lists the API, and in no other file
        listed = [path.name for path in self._sources() if "autonomous/cascade" in path.read_text(encoding="utf-8")]
        self.assertEqual(listed, ["APIDocsPage.jsx"])

    def test_how_often_the_test_rejects_without_the_correction(self):
        """Two groups with one proportion of successes. Every table is listed with its probability,
        so nothing is simulated. The chi-square test runs when every expected count is at least 5."""
        for needed in ("in the 33 designs in which the chi-square test runs for at least half of the samples, a test at the 5% level "
                       "rejects in at most 6.1% of the samples in which it runs.",
                       "With the correction it rejects in at most 4.0% of them, and in fewer than 2.5% in 13 of the 33 designs."):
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
        self.assertEqual(sum(1 for level in corrected if level < 0.025), 13)

    def test_the_rank_correlations_of_the_entry(self):
        for needed in ("## The rank correlations",
                       "### P-values of few pairs, of rows in perfect order and of tied values differ from version 1.2.0",
                       "for 4 pairs, where no p-value can be below 0.083,",
                       "A rank correlation of 3 or 4 pairs cannot reach p = 0.05, and nothing says so before the test runs.",
                       "No page shows the method of the p-value of a correlation yet; the answer of the route holds it (`p_value_method`).",
                       "without tied values from 34 to 49 pairs."):
            self.assertIn(needed, self.flat)
        # four pairs in perfect order: the smallest p-value of four pairs, and no sentence that calls it significant
        for method in ("spearman", "kendall"):
            answer = self._post(self.CORRELATION, {"x": [1, 2, 3, 4], "y": [2.1, 3.9, 6.2, 8.1], "method": method})
            result = answer["high_precision_result"]
            self.assertEqual((f"{float(result['p_value']):.3f}", result["p_value_method"]), ("0.083", "exact"))
            self.assertIn("not significant", answer["interpretation"])
            three = self._post(self.CORRELATION, {"x": [1, 2, 3], "y": [2.1, 3.9, 6.2], "method": method})["high_precision_result"]
            self.assertEqual(f"{float(three['p_value']):.2f}", "0.33")
        # with tied values the orderings that differ are counted: two values, 10 pairs that all agree
        for needed in ("both with tied values from 10 to 49 pairs, where the orderings that give different data number at most 362,880.",
                       "Two variables of two values each that agree in all of 10 pairs have 252 such orderings and get p = 0.0079 from "
                       "both, the p-value of Fisher's exact test of the same table.",
                       "0.56 for the ten pairs above, where tau-b is 1."):
            self.assertIn(needed, self.flat)
        from core.guardian import router

        self.assertEqual((router.RANK_CORRELATION_EXACT_WITH_TIES_UP_TO, router.RANK_CORRELATION_ORDERINGS_AT_MOST,
                          math.factorial(9)), (49, 362_880, 362_880))
        ten = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        found = {method: self._post(self.CORRELATION, {"x": ten, "y": ten, "method": method})["high_precision_result"]
                 for method in ("spearman", "kendall")}
        for method in ("spearman", "kendall"):
            self.assertEqual((float(found[method]["p_value"]), found[method]["p_value_method"], found[method]["tied_values"]),
                             (2 / math.comb(10, 5), "exact, given the ties", True))
            self.assertEqual(float(found[method]["correlation_coefficient"]), 1.0)
        # the count: of the 252 ways to place five ones among ten rows, two agree or disagree in every row
        self.assertEqual((math.comb(10, 5), f"{2 / math.comb(10, 5):.4f}", f"{stats.fisher_exact([[5, 0], [0, 5]])[1]:.4f}"), (252, "0.0079", "0.0079"))
        # Kendall's tau-b of these pairs is 1. Version 1.2.0 divided by all 45 pairs, where 20 are tied in both variables
        self.assertEqual((float(stats.kendalltau(ten, ten)[0]), f"{25 / 45:.2f}", math.comb(10, 2), 2 * math.comb(5, 2)), (1.0, "0.56", 45, 20))
        nine = ten[1:]
        for method in ("spearman", "kendall"):
            counted = self._post(self.CORRELATION, {"x": nine, "y": nine, "method": method})["high_precision_result"]
            self.assertEqual((float(counted["p_value"]), counted["p_value_method"]), (2 / math.comb(9, 4), "exact, given the ties"))
        # values that are equal up to rounding are one rank
        self.assertIn("0.1 + 0.2 and 0.3 are tied, as 3 and 3 are when the same data are written in tenths.", self.flat)
        self.assertNotEqual(0.1 + 0.2, 0.3)
        y = [1, 2, 3, 4, 5, 6]
        for method in ("spearman", "kendall"):
            as_computed = self._post(self.CORRELATION, {"x": [0.1 + 0.2, 0.3, 0.5, 0.7, 0.9, 1.1], "y": y, "method": method})["high_precision_result"]
            in_tenths = self._post(self.CORRELATION, {"x": [3, 3, 5, 7, 9, 11], "y": y, "method": method})["high_precision_result"]
            for key in ("correlation_coefficient", "p_value", "p_value_method", "tied_values"):
                self.assertEqual(as_computed[key], in_tenths[key], (method, key))
            self.assertEqual((in_tenths["p_value_method"], in_tenths["tied_values"]), ("exact, given the ties", True))
        # ten pairs without tied values, one neighbouring pair exchanged: the t approximation, raised to 2 / 10!
        for needed in ("10 pairs without tied values in which one neighbouring pair is exchanged get p = 0.00000055, and the count gives "
                       "0.0000055.",):
            self.assertIn(needed, self.flat)
        swapped = self._post(self.CORRELATION, {"x": list(range(1, 11)), "y": [2, 1] + list(range(3, 11)), "method": "spearman"})["high_precision_result"]
        self.assertEqual((float(swapped["p_value"]), swapped["p_value_method"]), (2 / math.factorial(10), "t approximation"))
        # the count: the identity and the nine exchanges of two neighbours are the orderings that agree at least as well
        self.assertEqual((f"{2 / math.factorial(10):.8f}", f"{20 / math.factorial(10):.7f}"), ("0.00000055", "0.0000055"))

    def test_the_true_levels_of_the_approximations_at_ten_pairs(self):
        """The table of the entry, counted again: every one of the 10! orderings of one variable against
        the other is equally likely under the null; the share of them whose p-value, as the router
        returns it, is at or below a nominal level is the true level."""
        from core.guardian import router

        entry = FILE.read_text(encoding="utf-8")
        entry = entry[entry.index("### P-values of few pairs, of rows in perfect order and of tied values"):entry.index("## The Friedman test")]
        rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in entry.splitlines() if line.strip().startswith("| ")]
        self.assertEqual(rows[0], ["10 pairs", "Spearman's rho at a nominal 5%", "at 1%", "Kendall's tau at a nominal 5%", "at 1%"])
        written = {row[0]: row[1:] for row in rows[1:]}      # the line of dashes is no row here
        self.assertEqual(len(written), 6)
        self.assertIn("counted over all 3,628,800 orderings", " ".join(entry.split()))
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
        self.assertEqual(set(written), set(patterns))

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
                counted = " (counted)" if k_method == "exact" else ""
                self.assertEqual(k_method, "exact" if label == "no tied values" else "normal approximation with the correction for ties")
                self.assertEqual(written[label], [f"{100 * s_5:.2f}%", f"{100 * s_1:.2f}%", f"{100 * k_5:.2f}%{counted}", f"{100 * k_1:.2f}%{counted}"])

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
    """The two entries on the t-test of two samples and the one-way ANOVA, and the sentence on what
    their two routes take from Guardian's engine."""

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

    def test_the_two_samples_of_the_entry(self):
        for needed in ("### A request that does not name the test gets Welch's test: results differ from version 1.2.0",
                       "Two samples of eight values (5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0): "
                       "the code of version 1.2.0 returns p = 0.0000933 with 14 degrees of freedom, and now the route returns "
                       "p = 0.000561 with 8.33."):
            self.assertIn(needed, self.flat)
        body = {"test_type": "two_sample", "data1": self.FIRST, "data2": self.LAST}
        now = self._post(self.T_TEST, body)
        self.assertEqual((now.get("procedure"), now.get("test_name")), ("welch_t", "Welch's t-test"))
        self.assertEqual((f"{float(now['high_precision_result']['p_value']):.6f}", f"{float(now['high_precision_result']['df']):.2f}"),
                         ("0.000561", "8.33"))
        asked = self._post(self.T_TEST, dict(body, equal_var=True))
        self.assertEqual((asked.get("procedure"), asked.get("test_name")), ("independent_t", "Student's t-test (equal variances)"))
        self.assertEqual((f"{float(asked['high_precision_result']['p_value']):.7f}", float(asked["high_precision_result"]["df"])),
                         ("0.0000933", 14.0))
        # what version 1.2.0 computed for a request that said nothing: the test that pools the two variances
        pooled, welch = stats.ttest_ind(self.FIRST, self.LAST, equal_var=True), stats.ttest_ind(self.FIRST, self.LAST, equal_var=False)
        self.assertEqual((f"{pooled.pvalue:.7f}", f"{welch.pvalue:.6f}", f"{welch.df:.2f}"), ("0.0000933", "0.000561", "8.33"))

    def test_the_three_groups_of_the_entry(self):
        for needed in ("With a third group between them (5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4): the code of version 1.2.0 returns "
                       "F(2, 21) = 23.95, p = 0.0000038, and now the route returns F(2, 12.74) = 14.11, p = 0.00059.",
                       "With Welch's ANOVA, the sums of squares, the mean squares and the effect sizes of the answer are those of the "
                       "classical one-way table, and the answer says so. Observed power is absent. Welch's F and its p-value are "
                       "computed in double precision; the classical table has 50 digits.",
                       "Welch's ANOVA is not defined when a group has no variation. The answer then holds no F and no p-value, and "
                       "says why."):
            self.assertIn(needed, self.flat)
        now = self._post(self.ANOVA, {"groups": self.groups})
        named = self._post(self.ANOVA, {"groups": self.groups, "anova_type": "one_way_anova"})
        welch, classical = now["high_precision_result"], named["high_precision_result"]
        self.assertEqual((now.get("procedure"), named.get("procedure")), ("welch_anova", "one_way_anova"))
        self.assertEqual((f"{float(welch['f_statistic']):.2f}", welch["df_between"], f"{welch['df_within']:.2f}", f"{float(welch['p_value']):.5f}"),
                         ("14.11", 2, "12.74", "0.00059"))
        self.assertEqual((f"{float(classical['f_statistic']):.2f}", classical["df_between"], classical["df_within"],
                          f"{float(classical['p_value']):.7f}"), ("23.95", 2, 21, "0.0000038"))
        # the two tests by a computation of this file
        f, df2, p = self._welch_f(self.groups)
        self.assertEqual((f"{f:.2f}", f"{df2:.2f}", f"{p:.5f}"), ("14.11", "12.74", "0.00059"))
        pooled = stats.f_oneway(*self.groups)
        self.assertEqual((f"{pooled.statistic:.2f}", f"{pooled.pvalue:.7f}"), ("23.95", "0.0000038"))
        # the classical table under Welch's F, and what the answer says of it
        for key in ("ss_between", "ss_within", "ms_between", "ms_within", "eta_squared", "omega_squared", "cohen_f"):
            self.assertEqual(welch[key], classical[key], key)
        self.assertIn("classical one-way table", welch.get("table_note", ""))
        self.assertIn("classical one-way table", welch.get("effect_sizes_note") or "")
        self.assertIsNone(welch["observed_power"])
        self.assertIsNotNone(classical["observed_power"])
        self.assertEqual(now["metadata"].get("f_statistic_and_p_value"), {"precision": "double precision (float64)", "algorithm": "Welch's ANOVA"})
        self.assertEqual(now["metadata"].get("sums_of_squares_mean_squares_and_effect_sizes"), {"precision": 50, "algorithm": "high_precision_decimal"})
        self.assertEqual(named["metadata"].get("precision"), 50)
        # a group without variation
        flat = self._post(self.ANOVA, {"groups": [self.FIRST, [6.0] * 8, self.LAST]})["high_precision_result"]
        self.assertEqual((flat["f_statistic"], flat["p_value"]), (None, None))
        self.assertIn("has no variation", flat.get("not_defined", ""))

    def test_the_pages_of_the_entry_and_the_hub(self):
        for needed in ("`POST /api/v1/stats/ttest/` with two samples, `POST /api/v1/stats/anova/` with a one-way design, and the pages "
                       "`/modules/t-test-real`, `/enhanced-analysis`, `/modules/hypothesis-testing` and `/modules/anova`.",
                       "The analysis hub and `/statistics/advanced-tests` list Welch's t-test and Welch's ANOVA first, and Student's "
                       "t-test and the one-way ANOVA with equal variances beside them under those names; each is computed when it is "
                       "chosen. `/modules/t-test` opens with its switch \"Assume equal variances\" off and says which t-test runs."):
            self.assertIn(needed, self.flat)
        routes = (self.SRC / "routes/routeConfig.js").read_text(encoding="utf-8")
        for path in ("/modules/t-test-real", "/enhanced-analysis", "/modules/hypothesis-testing", "/modules/anova"):
            self.assertIn(f"path: '{path}',", routes, path)
        # the page of the one-way ANOVA sends the design, and the hub the names of the tests
        page = (self.SRC / "modules/ANOVACompleteModule.jsx").read_text(encoding="utf-8")
        self.assertIn("anovaType: 'one_way',", page)
        hub = (self.SRC / "components/statistical-analysis/utils/hubTestService.js").read_text(encoding="utf-8")
        self.assertIn("anova_type: test === 'one_way_anova' ? 'one_way_anova' : 'welch_anova',", hub)
        self.assertIn("if (testType === 'independent') body.equal_variance = true;", hub)
        self.assertIn("if (testType === 'welch_t_test') body.equal_variance = false;", hub)

    def test_what_a_comparison_of_each_post_hoc_test_holds(self):
        for needed in ("### The comparisons of the Tukey and the Games-Howell test hold no p-value",
                       "a comparison of the Tukey test holds the difference of the two means, a standard error and the statistic q; one "
                       "of the Games-Howell test holds the difference, t, its degrees of freedom and a standard error. Neither holds a "
                       "p-value or a decision.",
                       "A comparison of the Bonferroni test holds a p-value and `adjusted_p_value`, which is the p-value times the number "
                       "of comparisons and can be above 1.",
                       "The Scheffe test decides against its critical value at the level 0.05, whatever level the request names."):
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
        for needed in ("for the Tukey test from q and the degrees of freedom within groups, for the Games-Howell test from t times the "
                       "square root of 2 and the degrees of freedom of the comparison (in R, `ptukey(q, k, df, lower.tail = FALSE)`; in "
                       "SciPy, `scipy.stats.studentized_range.sf(q, k, df)`). Read an adjusted p-value above 1 as 1."):
            self.assertIn(needed, self.flat)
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

    def test_what_the_two_routes_take_from_the_engine(self):
        from unittest import mock

        from core.guardian.guardian_core import GuardianCore, GuardianInputError

        for needed in ("Two of them take a part of their answer from Guardian's engine. `POST /api/v1/stats/ttest/` for two samples and "
                       "`POST /api/v1/stats/anova/` for a one-way design report the check of equal variances as the engine reports it "
                       "for the test that ran (`assumptions.equal_variance`, `assumptions.homogeneity`), and Welch's ANOVA is computed "
                       "by the engine's function, with the engine's sentence when it is not defined."):
            self.assertIn(needed, self.flat)
        t_test = {"test_type": "two_sample", "data1": self.FIRST, "data2": self.LAST}
        # with the engine as it is: the block of each answer is the engine's finding
        self.assertEqual(self._post(self.T_TEST, t_test)["assumptions"]["equal_variance"].get("status"), "violated")
        self.assertEqual(self._post(self.ANOVA, {"groups": self.groups})["assumptions"]["homogeneity"].get("status"), "violated")
        # With an engine that refuses, neither route has a check of its own to put in its place. (The
        # groups are sent in another order each time: an answer is kept for a request that was seen.)
        with mock.patch.object(GuardianCore, "decide", side_effect=GuardianInputError("the engine was not asked")):
            check = self._post(self.T_TEST, dict(t_test, data1=self.LAST, data2=self.FIRST))["assumptions"]["equal_variance"]
            self.assertEqual((check["status"], check["is_met"], check["message"]),
                             ("not_evaluated", None, "The check was not made: the engine was not asked"))
            answer = self._post(self.ANOVA, {"groups": self.groups[::-1]})
            self.assertEqual(answer["assumptions"]["homogeneity"].get("status"), "not_evaluated")
            self.assertEqual(answer["high_precision_result"].get("not_defined"), "the engine was not asked")
            self.assertIsNone(answer["high_precision_result"]["f_statistic"])
        # Welch's F is the engine's function
        with mock.patch("core.services.cascade_engine.welch_anova", return_value=(1.5, 0.25, 7.0)):
            result = self._post(self.ANOVA, {"groups": [self.BETWEEN, self.FIRST, self.LAST]})["high_precision_result"]
            self.assertEqual((float(result["f_statistic"]), float(result["p_value"]), result["df_within"]), (1.5, 0.25, 7.0))


class TheTTestOfASentenceTest(SimpleTestCase):
    """The entry on the t-test that the manuscript check recomputes for a sentence. Its examples are run
    here on the tables of tests/test_the_words_of_the_sentence_decide_the_t_test.py. What version 1.2.0
    recomputed is computed by the rule that version had, which that module writes down."""

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### Which t-test is recomputed for a sentence: verdicts differ from version 1.2.0")
        self.flat = " ".join(text[start:text.index("\n## ", start)].split())

    @staticmethod
    def _one(sentence, table):
        from core.manuscript.verify_pipeline import verify_manuscript

        (verdict,) = verify_manuscript(sentence, dataframe=table).claim_verdicts
        return verdict

    def test_the_routes_and_the_words(self):
        from core.manuscript.claim_extractor import t_test_named_by

        for url in ("/api/v1/verify/analyze/", "/api/v1/verify/bundle/"):
            self.assertIn(f"`POST {url}`", self.flat)
            resolve(url)
        self.assertIn("Now the words of the sentence decide the test (Welch, unequal variances, paired, dependent t-test, Student's t-test, "
                      "equal variances).", self.flat)
        named = {"Welch": "welch", "unequal variances": "welch", "paired": "paired", "dependent t-test": "paired",
                 "Student's t-test": "student", "equal variances": "student"}
        for words, test in named.items():
            self.assertEqual(t_test_named_by(f"The groups were compared ({words})."), test, words)

    def test_the_two_groups_of_the_entry(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        degrees, statistic = f"{rule.WELCH.df:.0f}", f"{rule.WELCH.statistic:.2f}"
        then, recomputed, reproduced = rule.as_version_120_recomputed(degrees, statistic, rule.CONTROL, rule.TREATED)
        self.assertEqual((then, reproduced, len(rule.CONTROL), len(rule.TREATED)), ("Student's t-test", False, 8, 14))
        self.assertIn(f'Two groups of 8 and 14 values, "Welch\'s t-test" and "t({degrees}) = {statistic}": version 1.2.0 recomputed Student\'s '
                      f"t-test, t = {recomputed:.2f}, and gave DISCREPANT; now Welch's t-test is recomputed and the verdict is VERIFIED. The same "
                      "statistic without a word is VERIFIED too, as Welch's t-test.", self.flat)
        named = self._one(f"Welch's t-test showed that the score differed by group, t({degrees}) = {statistic}, p < .001.", rule.UNEQUAL)
        self.assertEqual((named.verdict.name, named.recomputed_test, named.test_determined_by), ("VERIFIED", "welch_t", "words"))
        unnamed = self._one(f"The score differed by group, t({degrees}) = {statistic}, p < .001.", rule.UNEQUAL)
        self.assertEqual((unnamed.verdict.name, unnamed.recomputed_test, unnamed.test_determined_by), ("VERIFIED", "welch_t", "reproduction"))

    def test_the_two_levels_of_the_entry(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        degrees, statistic = f"{rule.PAIR.df:.0f}", f"{rule.PAIR.statistic:.2f}"
        then, recomputed, reproduced = rule.as_version_120_recomputed(degrees, statistic, rule.BEFORE, rule.AFTER)
        self.assertEqual((then, reproduced, len(rule.BEFORE), len(rule.AFTER)), ("Student's t-test", False, 10, 10))
        self.assertIn(f'Two levels of 10 rows, "A paired t-test" and "t({degrees}) = {statistic}": version 1.2.0 recomputed Student\'s t-test of '
                      f"two groups, t = {recomputed:.2f}, and gave DISCREPANT; now the paired t-test is recomputed and the verdict is VERIFIED.",
                      self.flat)
        paired = self._one(f"A paired t-test showed that the score differed by time, t({degrees}) = {statistic}, p < .001.", rule.PAIRED)
        self.assertEqual((paired.verdict.name, paired.recomputed_test, paired.test_determined_by), ("VERIFIED", "paired_t", "words"))

    def test_degrees_of_freedom_that_fit_no_t_test_and_the_variances(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        self.assertIn("Degrees of freedom that fit no t-test on the table give INSUFFICIENT_DATA; version 1.2.0 did not look at them.", self.flat)
        statistic = f"{rule.STUDENT.statistic:.2f}"
        self.assertEqual(self._one(f"The score differed by group, t(33) = {statistic}, p < .001.", rule.UNEQUAL).verdict.name, "INSUFFICIENT_DATA")
        self.assertIs(rule.as_version_120_recomputed("33", statistic, rule.CONTROL, rule.TREATED)[2], True)
        self.assertIn("It counted unequal variances against Welch's t-test.", self.flat)
        self.assertIn("Unequal variances are not counted against Welch's t-test.", self.flat)
        welchs = self._one(f"Welch's t-test showed that the score differed by group, {rule.printed(rule.WELCH_S, 2)}.", rule.VERY_UNEQUAL)
        students = self._one(f"Student's t-test showed that the score differed by group, {rule.printed(rule.STUDENT_S)}.", rule.VERY_UNEQUAL)
        self.assertEqual((welchs.verdict.name, welchs.assumption_violations), ("VERIFIED", []))
        self.assertEqual((students.verdict.name, len(students.assumption_violations)), ("ASSUMPTION_VIOLATED", 1))

    def test_what_remains(self):
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        for needed in ("Only the sentence that holds the statistic is read. A test that is named once in the Methods section is not read there.",
                       'When more than one t-test reproduces the statistic, or none, the test is "not determined". That is not a verdict of its '
                       "own: the claim is VERIFIED or DISCREPANT by its number, names no test and has no verdict on assumptions; "
                       "`recomputed.determined_by` and a note of the claim say so.",
                       "Two groups of the same size with like variances are the common case: Student's and Welch's t-test then have the same "
                       "statistic and nearly the same degrees of freedom.",
                       "A table with one column for each occasion is not linked: a paired t-test of such a table gets INSUFFICIENT_DATA.",
                       "the pairs of a paired t-test are the rows of the two levels in the order of the table; no column of subjects is read."):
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
        self.assertAlmostEqual(float(rule.STUDENT_B.statistic), float(rule.WELCH_B.statistic), places=9)
        self.assertLess(abs(float(rule.STUDENT_B.df) - float(rule.WELCH_B.df)), 0.01)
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
        self.assertIn("run again a check of version 1.2.0 whose manuscript reports a Welch's or a paired t-test. For a paired t-test, give the "
                      "table with one column of values and one column of the occasion, with the subjects in the same order in both occasions. "
                      "Beside a VERIFIED or a DISCREPANT verdict of a t statistic, read `recomputed.determined_by`.", self.flat)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-friedman"}})
class TheFriedmanRouteTest(TestCase):
    """The entry on the Friedman route. Its requests are sent to the route here. What version 1.2.0 returned
    is the test of the matrix as one row per subject, computed here from the formula."""

    URL = "/api/v1/nonparametric/friedman/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### `groups` holds the conditions, and some requests get no result any more: results differ from version 1.2.0")
        self.flat = " ".join(text[start:text.index("\n## ", start)].split())

    def _post(self, body):
        response = self.client.post(self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_the_conditions_sent_as_groups(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        said = lambda statistic, p: f"chi-square = {statistic:.2f}, p = {p:.4f}"                    # noqa: E731
        then, now = said(*route.friedman_of_rows(route.CONDITIONS)), said(*route.friedman_of_rows(route.SUBJECTS))
        self.assertIn(f"Three conditions on six subjects, sent as `groups`: version 1.2.0 returned {then}, the test of six conditions on three "
                      f"subjects; now the route returns {now}.", self.flat)
        status, answer = self._post({"groups": route.CONDITIONS})
        self.assertEqual((status, said(float(answer["results"]["test_statistic"]), float(answer["results"]["p_value"]))), (200, now))
        self.assertEqual(answer["read"], {"field": "groups", "conditions": 3, "subjects": 6})
        self.assertIn("the answer says how the request was read (`read`). The route asks Guardian first, returns the decision (`guardian`), and "
                      "computes only what the decision lets run.", self.flat)
        self.assertIs(answer["guardian"]["can_proceed"], True)
        self.assertIn(f"`POST {self.URL}`", self.flat)
        resolve(self.URL)

    def test_two_conditions_and_data_without_a_difference(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        two = [row[:2] for row in route.SUBJECTS]
        statistic, p = route.friedman_of_rows(two)
        self.assertIn(f"Two conditions: version 1.2.0 returned a result (chi-square = {statistic:.2f}, p = {p:.4f} for two of the three); now the "
                      "answer has status 422 and names the Wilcoxon signed-rank test.", self.flat)
        status, answer = self._post({"measurements": two})
        self.assertEqual(status, 422)
        self.assertIn("request the Wilcoxon signed-rank test", answer["error"])
        self.assertIn("Data without a difference to rank (every subject with the same value under every condition, or every value the same): "
                      "version 1.2.0 returned chi-square = 0, p = 1; now 422 or 400, with the reason.", self.flat)
        self.assertEqual(self._post({"measurements": [[float(subject)] * 3 for subject in range(1, 6)]})[0], 422)
        self.assertEqual(self._post({"measurements": [[5.0, 5.0, 5.0]] * 6})[0], 400)

    def test_a_text_a_missing_value_and_the_fields_that_are_refused(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        for needed in ("A text among the values was ranked as a value; now 400. A missing value ended the request with status 500; now the "
                       "subject is left out and the decision says so.",
                       "A request with `measurements` and `groups` together, and a request with `data`, are answered 400. `data` does not say "
                       "which way its lists run."):
            self.assertIn(needed, self.flat)
        with_a_text, with_a_gap = [list(row) for row in route.SUBJECTS], [list(row) for row in route.SUBJECTS]
        with_a_text[0][0], with_a_gap[0][0] = "7.0", None
        self.assertEqual(self._post({"measurements": with_a_text})[0], 400)
        status, answer = self._post({"measurements": with_a_gap})
        self.assertEqual((status, answer["read"]["subjects"], answer["guardian"]["notes"]), (200, 5, ["1 unit(s) with a missing value were removed"]))
        self.assertEqual(self._post({"measurements": route.SUBJECTS, "groups": route.CONDITIONS})[0], 400)
        self.assertEqual(self._post({"data": route.SUBJECTS})[0], 400)

    def test_the_two_pages_and_the_python_client(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        self.assertIn("The analysis hub and `/modules/nonparametric-real` send `measurements`; their results are the same as in version 1.2.0.",
                      self.flat)
        root = Path(settings.BASE_DIR).parent
        hub = (root / "frontend/src/components/statistical-analysis/statistical-tests/NonParametricTests.jsx").read_text(encoding="utf-8")
        self.assertIn("runBackendTest(endpoints.nonparametric.friedman, {\n        measurements: subjectMajor,", hub)
        page = (root / "frontend/src/modules/NonParametricTestsRealProfessional.jsx").read_text(encoding="utf-8")
        self.assertIn("service.friedmanTest(\n            rowsOfSubjects,", page)
        # sent as the pages send it, the request gets the test of the conditions
        status, answer = self._post({"measurements": route.SUBJECTS, "condition_names": ["a", "b", "c"]})
        statistic, _p = route.friedman_of_rows(route.SUBJECTS)
        self.assertEqual(status, 200)
        self.assertAlmostEqual(float(answer["results"]["test_statistic"]), statistic, places=9)
        self.assertIn("The Python client (0.4.0 of PyPI, and 1.3.0 of this repository) sends `data` and is refused, as it was in version "
                      "1.2.0; call the route directly.", self.flat)
        client = (root / "sdk/python/src/stickforstats/nonparametric.py").read_text(encoding="utf-8")
        sends = client[client.index("    def friedman("):]
        self.assertIn('payload: dict[str, Any] = {"data": data, "alpha": alpha, **kwargs}\n        resp = self._client.post("nonparametric/friedman/", '
                      "json=payload)", sends)
        as_the_client = {"data": dict(zip("abc", route.CONDITIONS)), "alpha": 0.05}
        self.assertEqual(self._post(as_the_client)[0], 400)
        self.assertIn("For two conditions request the Wilcoxon signed-rank test.", self.flat)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-mann-whitney"}})
class TheMannWhitneyRouteTest(TestCase):
    """The entry on the Mann-Whitney route that asks Guardian first. Its requests are sent to the route here.
    What version 1.2.0 returned for true among the values is the test with the number 1 in its place."""

    URL = "/api/v1/nonparametric/mann-whitney/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("### The Mann-Whitney route asks Guardian first: some requests are refused, and a missing value is left out")
        self.flat = " ".join(text[start:text.index("\n### ", start + 5)].split())

    def _post(self, body, url=None):
        response = self.client.post(url or self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_true_among_the_values_and_the_requests_that_ended_with_status_500(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        said = lambda result: f"U = {result.statistic:.0f}, p = {result.pvalue:.4f}"                    # noqa: E731
        as_one = stats.mannwhitneyu([route.A[0], 1.0] + route.A[2:], route.B, alternative="two-sided", method="exact")
        self.assertIn(f"version 1.2.0 tested `true` among the values as the number 1 (two groups of six values: {said(as_one)}, where the "
                      f"numbers give {said(route.EXACT)}).", self.flat)
        self.assertEqual((len(route.A), len(route.B)), (6, 6))
        for needed in ("It ended a request with a text or a missing value among the values, or without any variation, with status 500.",
                       "Now the route puts the request to Guardian before it computes, and returns the decision (`guardian`). A text and "
                       "`true` are answered 400. A missing value is left out, and the decision says so. Two groups declared as matched, or with "
                       "the same subjects in both, are answered 422, with the reason and the test to request."):
            self.assertIn(needed, self.flat)
        self.assertEqual(self._post({"group1": [route.A[0], True] + route.A[2:], "group2": route.B})[0], 400)
        self.assertEqual(self._post({"group1": [route.A[0], "9.9"] + route.A[2:], "group2": route.B})[0], 400)
        status, answer = self._post({"group1": [route.A[0], None] + route.A[2:], "group2": route.B})
        self.assertEqual((status, answer["results"]["sample_sizes"], answer["guardian"]["notes"][0]), (200, [5, 6], "1 missing value(s) were removed from group 1"))
        self.assertEqual(self._post({"group1": [5.0] * 6, "group2": [5.0] * 6})[0], 400)
        status, answer = self._post({"group1": route.A, "group2": route.B, "matched": True})
        self.assertEqual(status, 422)
        self.assertIn("Request the Wilcoxon signed-rank test", answer["error"])
        self.assertEqual(self._post({"group1": route.A, "group2": route.B, "unit_ids": [route.NAMES, route.NAMES]})[0], 422)
        self.assertIn(f"`POST {self.URL}`", self.flat)

    def test_what_remains(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        # the U statistic of this route came from the route's own ranks; it comes from the ranks of the decision now
        self.assertNotIn("the U statistic of this route is computed from the route's own ranks", self.flat)
        computed, tenths = [0.1 + 0.2, 0.5, 0.9, 1.3, 1.7], [0.3, 0.7, 1.1, 1.5, 1.9]
        answers = [self._post({"group1": first, "group2": second, "declared_independent": True})[1]["results"]
                   for first, second in ((computed, tenths), ([3, 5, 9, 13, 17], [3, 7, 11, 15, 19]))]
        self.assertEqual([(float(a["test_statistic"]), f"{float(a['p_value']):.3f}") for a in answers], [(10.5, "0.746")] * 2)
        self.assertEqual({a["p_value_method"] for a in answers}, {"exact, given the ties"})
        self.assertIn("Now the routes and the engine answer H = 0.245 (p = 0.885) and U = 10.5 (p = 0.746, exact, given the ties) for the "
                      "values as computed and in tenths.", " ".join(FILE.read_text(encoding="utf-8").split()))
        # The routes of the signed-rank test and of the sign test ask Guardian as well now: `true` among the values,
        # which they tested as the number 1, is refused there too.
        from tests.test_every_route_is_sorted import ASKS_GUARDIAN, NOT_YET

        with_true = [route.A[0], True] + route.A[2:]
        for path, body in (("api/v1/nonparametric/wilcoxon/", {"x": with_true, "y": route.B}), ("api/v1/nonparametric/sign/", {"x": with_true, "y": route.B})):
            self.assertIn(path, ASKS_GUARDIAN)
            self.assertNotIn(path, NOT_YET)
            status, answer = self._post(body, "/" + path)
            self.assertEqual((status, answer.get("error")),
                             (400, "the data hold True and False, not numbers; for a binary outcome send the table of counts"), path)
        self.assertIn("compute again a result of version 1.2.0 that came from a request with `true` among its values, and send numbers.", self.flat)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "known-issues-kruskal-wallis"}})
class TheFishersRouteTest(TestCase):
    """The entry on Fisher's route. Its requests are sent to the route here. What version 1.2.0 returned is computed
    here by the rule of that version, which the entry states; its answers of status 500 and 400 were run with its code,
    and so were the two times."""

    URL = "/api/v1/categorical/fishers/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("## Fisher's exact test\n")
        self.flat = " ".join(text[start:text.index("\n## ", start + 5)].split())

    def _post(self, body):
        response = self.client.post(self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_the_two_examples_of_a_small_p_value(self):
        from tests import test_fishers_route_asks_guardian_first as route

        said = lambda p: f"{float(p):.1e}"                                                          # noqa: E731
        first, second = [[30, 2], [3, 40]], [[50, 0], [0, 50]]
        self.assertIn('version 1.2.0 took a table for "as unlikely as the observed one" when its probability was below that of the observed '
                      f"table plus 1e-10. A small p-value came out too large: for the table {first} the route answered "
                      f"p = {said(route.as_version_1_2_0_computed(first))}, where the p-value is {said(route.counted_as_a_fraction(first))}, and "
                      f'its interpretation read "p = 0.0000"; for {second} it answered p = {said(route.as_version_1_2_0_computed(second))}, '
                      f"where the p-value is {said(route.counted_as_a_fraction(second))}.", self.flat)
        self.assertEqual(f"{float(route.as_version_1_2_0_computed(first)):.4f}", "0.0000")
        for table in (first, second):
            status, answer = self._post({"table": table})
            self.assertEqual(status, 200)
            self.assertEqual(said(answer["results"]["p_value"]), said(route.counted_as_a_fraction(table)))
            self.assertGreater(float(route.as_version_1_2_0_computed(table)), 1000 * float(answer["results"]["p_value"]))

    def test_the_four_thousand_random_tables(self):
        from tests import test_fishers_route_asks_guardian_first as route

        printed = re.search(r"Of ([\d,]+) random tables with cells of 0 to 79, the ([\d,]+) with a p-value of 1e-6 or above were right; of the "
                            r"([\d,]+) with a p-value between 1e-12 and 1e-6, ([\d,]+) were wrong; of the ([\d,]+) below 1e-12, ([\d,]+)\. The "
                            r"other ([\d,]+) ended the request with status 500: a table with a zero in its first or its last cell and none in "
                            r"the two others\.", self.flat)
        self.assertIsNotNone(printed)
        tables, right, between, between_wrong, below, below_wrong, errors = (int(number.replace(",", "")) for number in printed.groups())
        counted = {"above": [0, 0], "between": [0, 0], "below": [0, 0]}
        ended = made = largest = 0
        for table in route.random_tables(wanted=tables):
            made += 1
            largest = max(largest, max(max(row) for row in table))
            if route.ended_with_an_error_in_version_1_2_0(table):
                ended += 1
                continue
            p_value = route.counted_as_a_fraction(table)
            where = "above" if p_value >= Fraction(1, 10 ** 6) else "between" if p_value >= Fraction(1, 10 ** 12) else "below"
            counted[where][0] += 1
            counted[where][1] += abs(route.as_version_1_2_0_computed(table) - p_value) > p_value / 10 ** 6
        self.assertEqual((made, largest), (tables, 79))
        self.assertEqual((counted["above"], counted["between"], counted["below"], ended),
                         ([right, 0], [between, between_wrong], [below, below_wrong], errors))
        self.assertEqual(right + between + below + errors, tables)
        self.assertGreater(below_wrong, 0.99 * below)

    def test_a_sample_of_those_tables_is_right_on_the_route_now(self):
        from tests import test_fishers_route_asks_guardian_first as route

        asked = 0
        for number, table in enumerate(route.random_tables(wanted=600)):
            if number % 3:
                continue
            status, answer = self._post({"table": table})
            self.assertEqual(status, 200, table)
            self.assertEqual(Decimal(answer["results"]["p_value"]), route.to_fifty_digits(route.counted_as_a_fraction(table)), table)
            asked += 1
        self.assertEqual(asked, 200)

    def test_what_else_changed(self):
        for needed in ('A value of `alternative` that was neither "two-sided" nor "greater" was computed as "less", a null and an unknown word '
                       "among them. `true` in the place of a count was tested as the count 1. `alpha` was not read: the interpretation called a "
                       'p-value of 0.027 "statistically significant" for a request at the level 0.01.',
                       "Now the p-value is counted: every table with the margins of the observed one is weighted by the number of ways in which "
                       "it arises, in whole numbers, and only the final division is rounded, to 50 digits. The route puts the request to "
                       "Guardian before it computes, and returns the decision (`guardian`). A text, `true`, a missing value, a negative number "
                       "or a number with decimals in the place of a count is answered 400, and so are an `alternative` that is none of the "
                       "three words and an `alpha` that is no number between 0 and 1. A table that is not 2 x 2 (400 in version 1.2.0) and a "
                       "table with a row or a column of zeros (500) are answered 422, with the reason."):
            self.assertIn(needed, self.flat)
        sparse, large = [[3, 1], [1, 3]], [[30, 20], [18, 32]]
        for first in ("3", True, None, -3, 3.5):
            self.assertEqual(self._post({"table": [[first, 1], [1, 3]]})[0], 400, first)
        for alternative in ("larger", None):
            self.assertEqual(self._post({"table": sparse, "alternative": alternative})[0], 400, alternative)
        for alpha in (5, None, "0.05"):
            self.assertEqual(self._post({"table": sparse, "alpha": alpha})[0], 400, alpha)
        self.assertEqual(self._post({"table": [[3, 1], [1, 3], [2, 2]]})[0], 422)
        self.assertEqual(self._post({"table": [[0, 0], [1, 3]]})[0], 422)
        status, answer = self._post({"table": large, "alpha": 0.01})
        self.assertEqual((status, f"{float(answer['results']['p_value']):.3f}"), (200, "0.027"))
        self.assertIn("is not statistically significant", answer["results"]["interpretation"])
        self.assertIn("guardian", answer)
        self.assertEqual(len(Decimal(answer["results"]["p_value"]).as_tuple().digits), 50)
        self.assertIn(f"`POST {self.URL}`. One page of the site calls that route: the tab of categorical tests of the analysis hub, "
                      "for a 2 x 2 table, when the user asks for the test there.", self.flat)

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
        self.assertIn("the count is made while the number of tables with the margins of the observed one, times the binary digits of the number "
                      f"of ways to fill those margins, is at most {calculator.FISHER_COUNTED_UP_TO:,}. A table of "
                      f"{sum(map(sum, counted)):,} observations ({counted}) is counted; one of {sum(map(sum, refused)):,} ({refused}) is "
                      "answered 422 with a sentence that says how large the count would be, and nothing is computed for it. A table with few "
                      "observations in a row or a column is counted whatever its total is. The interval of the odds ratio is a Wald interval "
                      "at the 95% level whatever `alpha` is (`odds_ratio_ci_level` names the level), and none is reported for a table with a "
                      "cell of zero. The odds ratio is the sample odds ratio.", self.flat)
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

    def test_what_to_do(self):
        self.assertIn("compute again a p-value of version 1.2.0 that was below 0.000001, and a result that came from a request with `true` "
                      'among its counts or with an `alternative` other than "two-sided", "greater" and "less". Do not rely on the word '
                      '"significant" in an interpretation of version 1.2.0 for a request whose `alpha` was not 0.05.', self.flat)
        self.assertEqual(f"{10 ** -6:.6f}", "0.000001")


class TheKruskalWallisRouteTest(TestCase):
    """The entry on the Kruskal-Wallis route that asks Guardian first. Its requests are sent to the route here.
    What version 1.2.0 returned for true among the values is the test with the number 1 in its place."""

    URL = "/api/v1/nonparametric/kruskal-wallis/"

    def setUp(self):
        text = FILE.read_text(encoding="utf-8")
        start = text.index("## The Kruskal-Wallis test\n")
        self.flat = " ".join(text[start:text.index("\n## ", start + 5)].split())

    def _post(self, body):
        response = self.client.post(self.URL, json.dumps(body), content_type="application/json")
        return response.status_code, response.json()

    def test_what_changed(self):
        from tests import test_the_kruskal_wallis_route_asks_guardian_first as route

        said = lambda result: f"H = {result.statistic:.2f}, p = {result.pvalue:.4f}"                    # noqa: E731
        a, b, c = route.A, route.B, route.C
        as_one = stats.kruskal([a[0], 1.0] + a[2:], b, c)
        self.assertIn(f"version 1.2.0 tested `true` among the values as the number 1 (three groups of six values: {said(as_one)}, where the "
                      f"numbers give {said(route.THREE)}), and answered groups without any variation with H = 0, p = 1.", self.flat)
        self.assertEqual((len(a), len(b), len(c)), (6, 6, 6))
        for needed in ("A text or a missing value among the values, one group, and groups sent by name ended the request with status 500.",
                       "A text, `true` and groups without variation are answered 400. A missing value is left out, and the decision says so; "
                       'with `"nan_policy": "raise"` such a request is answered 400. One group, groups declared as matched, and the same '
                       "subjects in every group are answered 422, with the reason and, where one fits, the test to request."):
            self.assertIn(needed, self.flat)
        self.assertEqual(self._post({"groups": [[a[0], True] + a[2:], b, c]})[0], 400)
        self.assertEqual(self._post({"groups": [[a[0], "9.9"] + a[2:], b, c]})[0], 400)
        self.assertEqual(self._post({"groups": [[5.0] * 6] * 3})[0], 400)
        status, answer = self._post({"groups": [route.WITH_A_GAP, b, c]})
        self.assertEqual((status, answer["results"]["sample_sizes"], answer["guardian"]["notes"][0]), (200, [5, 6, 6], "1 missing value(s) were removed from group 1"))
        self.assertEqual(self._post({"groups": [route.WITH_A_GAP, b, c], "nan_policy": "raise"})[0], 400)
        self.assertEqual(self._post({"groups": [a]})[0], 422)
        status, answer = self._post({"groups": [a, b, c], "matched": True})
        self.assertEqual(status, 422)
        self.assertIn("Request the Friedman test", answer["error"])
        self.assertEqual(self._post({"groups": [a, b, c], "unit_ids": [route.NAMES] * 3})[0], 422)
        self.assertEqual(self._post({"groups": {"x": a, "y": b, "z": c}})[0], 200)
        self.assertEqual(self._post({"groups": [a, b, c], "nan_policy": "sometimes"})[0], 400)
        self.assertIn(f"`POST {self.URL}`", self.flat)
        self.assertIn("compute again a result of version 1.2.0 that came from a request with `true` among its values, and send numbers. Do not "
                      'read a result of version 1.2.0 with H = 0 and p = 1 as "no difference": such groups cannot be tested.', self.flat)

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

ENTRIES_OF_THE_PAGES = [
    'The question box answers no question: this version cannot read one',
    'The Guided Wizard runs no analysis',
    'The report does not say that rows were left out',
    'A reported "p < .001" is printed as "0.0010"',
    'A figure image or a scanned PDF is not read',
    'Mean difference, confidence interval and effect size read "N/A"',
    'The paired t-test shows no mean difference',
    'The debugger of a paired test says that it has no numeric data',
    'Of the four rank tests, Guardian is asked about the Mann-Whitney test only',
    'The regression module ends every run with "performLinearRegression is not a function"',
    'A file of 150,000 rows replaces the Data Profiling module with the error screen',
    'The "Measurement Column" menu of a control chart is empty',
    'In three lessons the button that asks the server ends in "is not a function"',
    'Every calculator asks for a project, and none can be made',
    'Analysing a graph replaces the page with the error screen, and two boxes of a result stay empty',
    'The advisor answers from fixed templates',
    'A regression with an exact fit is answered with status 500 and an empty message, or without an F test',
    'The e-mail address, the saved projects and the receipts are kept',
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
        self.assertEqual([entry for entry in found if entry in ENTRIES_OF_THE_PAGES], ENTRIES_OF_THE_PAGES)
        for gone in ENTRIES_THAT_WENT_AT_THE_MERGE + ENTRIES_THAT_WENT_WITH_A_REPAIR:
            self.assertNotIn(gone, found)
        for entry in self.text.split("\n### ")[1:]:
            if entry.split("\n", 1)[0] in ENTRIES_OF_THE_PAGES:
                for part in ("- **Where:**", "- **What happens:**", "- **Until it is fixed:**"):
                    self.assertEqual(entry.split("\n## ")[0].count(part), 1, entry[:40])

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
        self.assertIn(f'It answers every request with status 501 and one sentence: "{THE_QUESTION_IS_NOT_READ}" The page shows '
                      "that sentence where the answer would be, and says before a file is uploaded that no question is answered.",
                      self.flat)
        # the kind of question beside the box is found by the page and is not sent
        bar = read(QUESTION_BAR)
        self.assertIn("{ keywords: ['correlat', 'relationship'], label: 'Relationship', color: 'secondary' },", bar)
        service = read(SRC / "services/AutonomousService.js")
        ask = service[service.index("export const queryAnalysis"):service.index("export const executeCascade")]
        self.assertEqual(re.findall(r"formData\.append\('(\w+)'", ask), ["file", "query", "mode", "alpha"])
        self.assertIn("const payload = { query, data: dataSource, mode, alpha };", ask)
        self.assertNotIn("intent", ask)
        # what the entry says still describes a question as read, and the page it sends the reader to
        self.assertIn("Describe your research question in plain English", read(ROOT / "README.md"))
        # the Python client of the repository has no call for a question any more, and its README shows none
        self.assertNotIn("autonomous.query(", read(ROOT / "sdk/python/README.md"))
        self.assertNotIn("def query(", read(ROOT / "sdk/python/src/stickforstats/autonomous.py"))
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

    def test_the_regression_page_shows_no_f_test(self):
        page = read(SRC / "modules/CorrelationRegressionModuleReal.jsx")
        # the two numbers are read from the answer and shown nowhere
        self.assertEqual(page.count("fStatistic"), 1)
        self.assertEqual(page.count("fPValue"), 1)
        self.assertIn("fPValue: parseFloat(regression?.statistics?.f_p_value),", page)
        self.assertIn("err.response?.data?.error || err.message || 'Could not fit the model.'", page)
        self.assertIn("{ path: '/modules/correlation-regression', component: CorrelationRegressionModuleReal,", read(ROUTES))
        self.assertIn('The page does not show the F test. For an exact line it shows "Request failed with status code 500".', self.flat)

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
        self.assertIn("<li>✅ Decide the test from the design of the study, before you look at the data</li>", landing)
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
        self.assertIn('a negative effect size reads "Small" whatever its size', self.flat)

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
        self.assertIn("Whether a key turns the advisor on was not tried: the request that the server then makes names the "
                      "model `claude-sonnet-4-20250514`, which was retired on 15 June 2026.", self.flat)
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
        self.assertIn('"Max File Size: 10MB (recommended for browser performance)"', self.flat)
        self.assertIn("`Math.min(...data)` and `Math.max(...data)`", self.flat)
        # the landing page, which sends a visitor to this module, promises no size
        self.assertNotIn("observations supported", read(LANDING))

    def test_three_lessons_take_functions_their_helper_does_not_have(self):
        helper = read(SQC_HELPER)
        for name in ("quickControlChart", "quickAcceptanceSampling"):
            self.assertNotIn(name, helper)
            self.assertIn(f"`{name}`", self.flat)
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

    def test_closing_an_account_keeps_the_address_the_projects_and_the_receipts(self):
        erasure = read(ERASURE)
        self.assertIn("Your email address stays in our database, because it is also your username.", erasure)
        self.assertIn("Saved projects and receipts are not deleted. They stay linked to the deactivated account.", erasure)
        self.assertEqual(erasure[erasure.index("export const ERASURE_KEEPS = ["):].split("];")[0].count("\n  "), 2)
        self.assertIn("the e-mail address stays in the database, because it is also the username, and saved projects and "
                      "receipts are not deleted and stay linked to the deactivated account.", self.flat)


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
        import pandas as pd

        from api.v1.autonomous_views import THE_QUESTION_IS_NOT_READ
        from core.services import autonomous_query_handler as handler

        # The reader of questions is not loaded, and this is the line that fails.
        self.assertIs(handler.QUERY_PARSER_AVAILABLE, False)
        self.assertIn("    from ...ai_advisor.services.nlp_enhanced.query_parser import QueryParser\n", read(QUESTIONS))
        # What the route answered until this version, at the handler it called: four questions, one test.
        frame = pd.DataFrame(TWO_GROUPS_AND_TWO_COLUMNS)
        ran = [handler.AutonomousQueryHandler().handle_query(question, frame).cascade_result["final_test"]
               for question in FOUR_QUESTIONS]
        self.assertEqual(ran, ["welch_t"] * 4)
        text = " ".join(read(FILE).split())
        for question in FOUR_QUESTIONS[1::2]:
            self.assertIn(f'"{question}"', text)
        # What it answers now, to the page's request and to the request of the two clients.
        for body in ({"query": FOUR_QUESTIONS[1], "data": TWO_GROUPS_AND_TWO_COLUMNS, "mode": "plain_english", "alpha": 0.05},
                     {"question": FOUR_QUESTIONS[1], "data": TWO_GROUPS_AND_TWO_COLUMNS, "alpha": 0.05}):
            response = self.client.post("/api/v1/autonomous/query/", body, format="json", HTTP_X_FORWARDED_PROTO="https")
            self.assertEqual((response.status_code, response.json()), (501, {"error": THE_QUESTION_IS_NOT_READ}))
        self.assertIn(f'It answers every request with status 501 and one sentence: "{THE_QUESTION_IS_NOT_READ}"', text)
        self.assertNotIn("question", read(ROOT / "sdk/python/src/stickforstats/autonomous.py"))
        self.assertIn("        question = question,\n", read(ROOT / "sdk/r/R/client.R"))
        self.assertIn("The R client, and the Python client of PyPI (version 0.4.0), send the question under the name `question`, "
                      "which the route never read", text)
        self.assertIn("The Python client of this repository (version 1.3.0) no longer has the call.", text)
        # the two Jupyter packages send the request themselves, so that the sentence of the server is what they show
        for package in ("sdk/jupyter", "extensions/jupyter"):
            magics = read(ROOT / package / "src/stickforstats_jupyter/magics.py")
            self.assertNotIn("autonomous.query(", magics, package)
            self.assertEqual(magics.count('"autonomous/query/"'), 1, package)

    def test_the_fields_the_t_test_page_reads(self):
        page = read(T_TEST_PAGE)
        for line in ("{results.mean_difference || 'N/A'}", "[{results.ci_lower || 'N/A'}, {results.ci_upper || 'N/A'}]",
                     "{results.effect_size || 'N/A'}"):
            self.assertIn(line, page)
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
        self.assertIn("<TableCell align=\"right\">{fmt(pairedResult.sampleMean, 4)}</TableCell>", read(HUB_PARAMETRIC))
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
        self.assertIn("with a message that ends \"adjustment_sets.map is not a function\": the page reads the adjustment sets "
                      "as a list, and the server sends an object.", text)
        self.assertIn("the page looks for `se` and `t_stat`, and the server sends `std_error` and `t_statistic`.", text)
        self.assertIn("(the sets are under `results.adjustment_sets.valid_adjustment_sets`)", text)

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
        self.assertIn("for each of its eight regression types and for a prediction; the service has them under other names. "
                      "The request the service would send is refused by the server as well, because it lacks the field `type`.", text)
        self.assertIn("(\"All assumptions satisfied. Safe to proceed with analysis.\" for eight rows of two columns)", text)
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
            for name, body in (("quick-recommend", {"research_question": "Do two groups differ?"}),
                               ("interpret", {"test_name": "t-test", "p_value": 0.03}),
                               ("methods-section", {"design": "Between-subjects", "tests_used": [{"name": "t-test", "purpose": "two groups"}]}),
                               ("assumption-guidance", {"test_name": "t-test", "assumption": "normality"})):
                status, answer = self._post(f"/api/v1/ai-advisor/{name}/", body)
                self.assertEqual(status, 500, name)
                self.assertTrue(answer["error"].startswith("AI Advisor is not available."), answer)
        text = one_line(read(FILE))
        self.assertIn("The server answers a question with status 503, and the panel then shows a text of its own under the line "
                      "\"AI service unavailable — showing offline template responses based on Guardian context.\"", text)
        self.assertIn("The routes `quick-recommend/`, `interpret/`, `methods-section/` and `assumption-guidance/` answer with "
                      "status 500 and the sentence \"AI Advisor is not available.\";", text)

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

        x = list(range(1, 13))
        # the p-value of the F test is computed in full now: it is the p-value of the slope
        status, answer = ask("simple_linear", x, [2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9])
        self.assertEqual(status, 200)
        self.assertEqual(f'{float(answer["statistics"]["f_p_value"]):.1e}', "3.6e-18")
        self.assertEqual(f'{float(answer["p_values"]["X1"]):.1e}', "3.6e-18")
        self.assertIn("Until version 1.3.0 the p-value of the F test was reported as 0 when it lay below about 1e-16; "
                      "it is computed in full now.", text)
        # an exact function of two predictors: one table is answered without an F test, another with status 500
        rows = [[1, 2], [2, 1], [3, 5], [4, 3], [5, 8], [6, 2]]
        status, answer = ask("multiple_linear", rows, [1 + 2 * a - b for a, b in rows])
        self.assertEqual((status, answer["statistics"], answer["metrics"]["r_squared"]),
                         (200, {"f_statistic": None, "f_p_value": None}, "1.0"))
        other = [[1, 2], [2, 1], [3, 4], [4, 3], [5, 6], [6, 2]]
        self.assertEqual(ask("multiple_linear", other, [1 + 2 * a - b for a, b in other]), (500, {"error": ""}))
        self.assertIn("For a = 1, 2, ..., 6, b = 2, 1, 5, 3, 8, 2 and y = 1 + 2a - b the answer has an R squared of 1 and "
                      "no F test (`f_statistic` and `f_p_value` are null); with b = 2, 1, 4, 3, 6, 2 the same request is "
                      "answered with status 500 and an empty message.", text)
        # what the page shows of the first answer: five decimals of the standard errors, two of the AIC
        self.assertEqual([f'{float(answer["standard_errors"][name]):.5f}' for name in ("X1", "X2")], ["0.00000", "0.00000"])
        self.assertEqual(f'{float(answer["metrics"]["aic"]):.2f}', "-1339.50")
        self.assertIn("standard errors of 0.00000 and an AIC of -1339.50 in the first.", text)
        self.assertIn("intercept", answer["standard_errors"])
        self.assertIn("intercept", answer["p_values"])
        self.assertIn("It shows a dash for the standard error and the p-value of the intercept, which the server sends.", text)
        # an exact line, a response that does not vary, two rows
        for X, y in (([1, 2, 3, 4, 5, 6], [3, 5, 7, 9, 11, 13]), ([1, 2, 3, 4, 5, 6], [4, 4, 4, 4, 4, 4]), ([1, 2], [3, 5])):
            self.assertEqual(ask("simple_linear", X, y), (500, {"error": ""}))
        self.assertIn("an exact line with one predictor, a response that does not vary and a request of two rows are "
                      "answered with status 500 and an empty message.", text)
        for path in ("/api/v1/regression/", "/api/v1/regression/linear/", "/api/v1/regression/multiple/", url):
            self.assertIs(resolve(path).func.view_class, HighPrecisionRegressionView)
