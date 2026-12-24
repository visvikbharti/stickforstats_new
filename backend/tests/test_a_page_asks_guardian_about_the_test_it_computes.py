"""
A page that shows the result of a test from a route which does not ask Guardian itself asks Guardian
about the test that the route computed, and prints what the answer says.

The client's file of these requests (components/Guardian/__tests__/fixtures/theRequestsOfThePages.json)
holds, for each page, what it sends to the route and what it asks Guardian; the client's tests hold the
pages to it. Here both requests are put to the server: the route and Guardian must speak of the same
procedure, case by case. Four of these pages asked nothing before, and the regression calculator of the
hub asked about the regression of its predictor on its outcome.

The pages print the names of the tests as the answer gives them (the field `test_labels`), and hold one
table of tests alone: the page on which each one runs. It is held to the registry here.
"""

import json
import re
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase, override_settings

from core.guardian import procedures
from core.guardian.guardian_core import GuardianCore
from core.guardian.views import report_as_json

SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
GUARDIAN = SRC / "components" / "Guardian"
CASES = json.loads((GUARDIAN / "__tests__" / "fixtures" / "theRequestsOfThePages.json").read_text(encoding="utf-8"))["cases"]
NOT_YET = ("/api/v1/stats/ttest/", "/api/v1/stats/anova/", "/api/v1/stats/correlation/", "/api/v1/stats/regression/")
# Two routes name no procedure in their answer. What they computed is the method they name.
BY_ITS_METHOD = {"pearson": "pearson", "spearman": "spearman", "kendall": "kendall", "linear": "linear_regression",
                 "multiple": "linear_regression", "repeated_measures": "repeated_measures_anova"}


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class APageAsksAboutTheTestThatItsRouteComputes(SimpleTestCase):

    def post(self, url, body):
        answer = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(answer.status_code, 200, (url, answer.content[:300]))
        return answer.json()

    def ask(self, asked):
        """The request as services/GuardianService.js builds it from the arguments of checkAssumptions."""
        options = asked["options"]
        self.assertLessEqual(set(options), {"design", "mu0"})
        return self.post("/api/guardian/check/", {"data": asked["data"], "test_type": asked["testType"], "alpha": asked["alpha"], **options})

    def test_the_route_and_guardian_speak_of_the_same_test(self):
        self.assertEqual(len(CASES), 16)
        for case in CASES:
            with self.subTest(page=case["page"], analysis=case["analysis"]):
                self.assertIn(case["route"], NOT_YET)
                computed = self.post(case["route"], case["body"])
                computed = computed.get("procedure") or BY_ITS_METHOD[computed.get("method") or computed["anova_type"]]
                report = self.ask(case["asked"])
                self.assertEqual(report["procedure"], computed)
                self.assertEqual(report["status"], "unverified")          # nothing is declared yet, and the test runs
                self.assertIs(report["can_proceed"], True)

    def test_every_procedure_of_these_routes_is_among_the_cases(self):
        asked = {procedures.resolve(case["asked"]["testType"]) for case in CASES}
        self.assertEqual(asked, {"welch_t", "independent_t", "paired_t", "one_sample_t", "welch_anova", "repeated_measures_anova",
                                 "pearson", "spearman", "kendall", "linear_regression"})

    def test_a_regression_is_asked_about_with_its_outcome_first(self):
        rows = np.linspace(0.0, 10.0, 40)
        outcome = np.exp(rows / 3.0) + np.where(np.arange(40) % 2 == 0, 0.2, -0.2)
        right = self.ask({"data": [outcome.tolist(), rows.tolist()], "testType": "linear_regression", "alpha": 0.05, "options": {}})
        wrong = self.ask({"data": [rows.tolist(), outcome.tolist()], "testType": "linear_regression", "alpha": 0.05, "options": {}})
        self.assertNotEqual([each["p_value"] for each in right["violations"]], [each["p_value"] for each in wrong["violations"]])
        for case in CASES:
            if case["asked"]["testType"] == "linear_regression":
                data = case["asked"]["data"]
                first = list(data.values())[0] if isinstance(data, dict) else data[0]
                self.assertEqual(first, case["body"]["y"], case["page"])
        # the calculator of the hub and the linear model of its machine-learning module
        calculator = (SRC / "components/statistical/RegressionCalculator.jsx").read_text(encoding="utf-8")
        self.assertIn("const formattedData = [dataPoints.y, ...predictors];", calculator)
        model = (SRC / "components/statistical-analysis/machine-learning/LinearRegressionML.jsx").read_text(encoding="utf-8")
        self.assertLess(model.index("dataToCheck[targetVariable] = "), model.index("dataToCheck[feature] = "))


class TheNamesInAnAnswer(SimpleTestCase):

    def test_every_test_that_an_answer_names_stands_in_it_in_words(self):
        rng = np.random.default_rng(20261218)
        skewed, wide = rng.exponential(1.0, 40) ** 3, rng.normal(0.0, 9.0, 40)
        narrow = rng.normal(0.0, 1.0, 40)
        columns = {
            "independent_t": [narrow, wide], "welch_t": [skewed, narrow], "paired_t": [skewed, narrow], "one_sample_t": [skewed],
            "one_way_anova": [narrow, wide, skewed], "welch_anova": [skewed, narrow, wide], "mann_whitney_u": [narrow, wide, skewed],
            "repeated_measures_anova": [narrow, wide], "friedman": [narrow, wide], "pearson": [skewed, narrow],
        }
        requests = [(name, [column.tolist() for column in data],
                     {"matched": True} if name in ("paired_t", "repeated_measures_anova", "friedman") else {}) for name, data in columns.items()]
        requests.append(("chi_square", {"observed": [[3, 1], [1, 3]]}, {}))      # another test runs in its place
        seen = set()
        for name, data, declared in requests:
            with self.subTest(name=name):
                report = report_as_json(GuardianCore().check(data, name, **declared))
                named = {report["procedure"], report["requested"], *report["alternative_tests"], *(each["test"] for each in report["recommendations"])}
                named |= {report["selected"]} - {None}
                self.assertEqual(set(report["test_labels"]), named)
                for key, words in report["test_labels"].items():
                    self.assertEqual(words, procedures.REGISTRY[procedures.resolve(key)].label)
                seen |= set(report["alternative_tests"])
        # the requests above make the answers name tests, so that the check of the words is not empty
        self.assertLessEqual({"wilcoxon_signed_rank", "welch_t_test", "paired_t", "fisher_exact"}, seen)

    def test_the_client_knows_a_page_for_every_test_that_an_answer_can_name_and_for_no_other(self):
        """What can be named: the test beside an assumption, the three counterparts of a procedure, and the forms for one
        sample and for two conditions. (core/guardian/router.py names nothing else.)"""
        nameable = {a.alternative for spec in procedures.REGISTRY.values() for a in spec.assumptions}
        nameable |= {getattr(spec, kind) for spec in procedures.REGISTRY.values() for kind in ("blocked_counterpart", "independent_counterpart", "rank_counterpart")}
        nameable |= set(procedures.TWO_CONDITION_FORM.values()) | set(procedures.ONE_SAMPLE_FORM.values())
        nameable = {procedures.api_name(key) for key in nameable - {None}}
        text = (GUARDIAN / "whereATestRuns.js").read_text(encoding="utf-8")
        table = text[text.index("export const WHERE_A_TEST_RUNS = {"):text.index("};", text.index("export const WHERE_A_TEST_RUNS = {"))]
        lines = dict(re.findall(r"^  (\w+): (\{.*\}|null),$", table, re.M))
        self.assertEqual(set(lines), nameable)
        self.assertEqual([name for name, page in lines.items() if page == "null"], ["sign_test"])
        # and the page of the rank tests takes over the rank tests among them, by the server's names
        handed = text[text.index("const OF_THE_RANK_TESTS_PAGE = {"):text.index("};", text.index("const OF_THE_RANK_TESTS_PAGE = {"))]
        self.assertEqual(set(re.findall(r"^  (\w+): \{", handed, re.M)), {"mann_whitney", "kruskal_wallis", "friedman", "wilcoxon_signed_rank"})

    def test_no_page_holds_a_table_from_one_test_to_another(self):
        gone = ("NP_FALLBACK", "correctAlternatives", "GuardianFallbackCard", "Run Mann-Whitney U instead", "Run Wilcoxon signed-rank instead",
                "Run Kruskal-Wallis instead", "Proceed with Test")
        files = [p for p in SRC.rglob("*.js*") if "__tests__" not in p.parts and p.suffix in (".js", ".jsx")]
        self.assertGreater(len(files), 300)
        for path in files:
            source = path.read_text(encoding="utf-8")
            for words in gone:
                self.assertNotIn(words, source, path.relative_to(SRC))
