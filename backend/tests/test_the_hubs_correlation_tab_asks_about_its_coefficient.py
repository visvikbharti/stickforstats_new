"""
The hub's correlation tab asks Guardian about the coefficient that was chosen.

The tab asked about Pearson's r whichever coefficient was chosen, so a rank correlation was judged
by normality and linearity, the assumptions of a linear one. The client holds the names under
which it asks and under which it sends in one file (correlationCoefficients.js). These tests hold
those names to the registry of Guardian's procedures and to the correlation route, which the Jest
tests of the client cannot reach: each is a procedure, Guardian answers about that procedure, and
the route computes that coefficient.
"""

import json
import re
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from scipy import stats

from core.guardian import procedures

ROOT = Path(__file__).resolve().parents[2]
TAB = ROOT / "frontend" / "src" / "components" / "statistical-analysis" / "statistical-tests"
X = [1, 2, 3, 4, 5, 6, 7, 8]
Y = [2.1, 2.9, 4.2, 4.8, 6.1, 6.6, 8.3, 7.9]
BY_SCIPY = {"pearson": stats.pearsonr, "spearman": stats.spearmanr, "kendall": stats.kendalltau}


def the_clients_coefficients():
    """The coefficients of the client's file: its name, the test Guardian is asked about, the method the route is sent."""
    text = (TAB / "correlationCoefficients.js").read_text(encoding="utf-8")
    return re.findall(r"^  (\w+): \{\n    label: [^\n]*?guardianTest: '(\w+)', method: '(\w+)',$", text, re.M)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class TheTabsCoefficients(SimpleTestCase):

    def post(self, url, body):
        answer = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()

    def test_the_client_has_three_and_each_is_asked_and_sent_under_its_own_name(self):
        self.assertEqual(the_clients_coefficients(), [("pearson", "pearson", "pearson"), ("spearman", "spearman", "spearman"), ("kendall", "kendall", "kendall")])

    def test_each_is_a_procedure_of_the_registry_and_guardian_answers_about_it(self):
        for _name, asked, _method in the_clients_coefficients():
            with self.subTest(asked=asked):
                self.assertIn(asked, procedures.REGISTRY)
                self.assertEqual(procedures.REGISTRY[asked].family, "correlation")
                report = self.post("/api/guardian/check/", {"data": {"X Variable": X, "Y Variable": Y}, "test_type": asked, "alpha": 0.05})
                self.assertEqual((report["procedure"], report["requested"], report["selected"]), (asked, asked, asked))

    def test_a_rank_correlation_is_not_judged_by_the_assumptions_of_pearsons_r(self):
        checked = {asked: self.post("/api/guardian/check/", {"data": {"X Variable": X, "Y Variable": Y}, "test_type": asked, "alpha": 0.05})["assumptions_checked"]
                   for _name, asked, _method in the_clients_coefficients()}
        self.assertIn("normality", checked["pearson"])
        self.assertIn("linearity", checked["pearson"])
        for rank in ("spearman", "kendall"):
            self.assertNotIn("normality", checked[rank])
            self.assertNotIn("linearity", checked[rank])

    def test_the_route_of_the_tab_computes_each_of_them(self):
        for _name, _asked, method in the_clients_coefficients():
            with self.subTest(method=method):
                answer = self.post("/api/v1/stats/correlation/", {"x": X, "y": Y, "method": method, "confidence_level": 0.95})
                result = answer.get("high_precision_result") or answer
                expected = BY_SCIPY[method](X, Y)
                self.assertAlmostEqual(float(result["correlation_coefficient"]), float(expected.statistic), places=12)
                if method != "spearman":
                    # (for these eight pairs the route gives the exact p-value of Spearman's rho, and scipy an approximation)
                    self.assertAlmostEqual(float(result["p_value"]), float(expected.pvalue), delta=1e-12)
        coefficients = {method: float(BY_SCIPY[method](X, Y).statistic) for method in BY_SCIPY}
        self.assertEqual(len({round(value, 6) for value in coefficients.values()}), 3)

    def test_the_tab_asks_with_the_chosen_coefficient_and_its_card_names_what_its_list_holds(self):
        tab = (TAB / "CorrelationTests.jsx").read_text(encoding="utf-8")
        self.assertIn("const backendTestType = guardianTestFor(correlationType);", tab)
        self.assertNotIn("const backendTestType = 'pearson'", tab)
        self.assertIn("{Object.entries(COEFFICIENTS).map(([name, each]) => (", tab)
        card = (TAB / "StatisticalTests.jsx").read_text(encoding="utf-8")
        named = re.search(r"tests: \['Pearson r', 'Spearman ρ', \"Kendall's τ\"", card)
        self.assertIsNotNone(named)
        coefficients = (TAB / "correlationCoefficients.js").read_text(encoding="utf-8")
        for label in ("label: 'Pearson r'", "label: 'Spearman ρ'", "label: \"Kendall's τ\""):
            self.assertIn(label, coefficients)
