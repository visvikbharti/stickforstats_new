"""The chi-square test of independence is Pearson's, without the continuity correction, and every text says so.

The route computes Pearson's chi-square without the continuity correction unless a request asks for the correction, and
its answer names the method. R's ``chisq.test`` and SciPy's ``chi2_contingency`` apply the correction to a 2 x 2 table
unless they are told otherwise. This file holds the manuscript's two sentences, the note of Table 2, the row of Table 3
and the page of the hub to the route's answer and to the runs under ``paper/replication/other_software/``.
"""
import importlib.util
import inspect
import re
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from rest_framework.test import APITestCase
from scipy.stats import chi2_contingency

from core.guardian import router

ROOT = Path(settings.BASE_DIR).parent
REPLICATION = ROOT / "paper" / "replication"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
ROUTE = "/api/v1/categorical/chi-square/independence/"
TABLE = [[30, 20], [15, 35]]


def the_script(folder, name):
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheChiSquareTestIsPearsonsTest(APITestCase):

    def setUp(self):
        cache.clear()
        self.text = re.sub(r"<!--.*?-->", "", MANUSCRIPT.read_text(encoding="utf-8"), flags=re.S)
        self.flat = " ".join(self.text.split())
        self.printed = (REPLICATION / "other_software" / "what_they_printed.txt").read_text(encoding="utf-8")

    def ask(self, **more):
        answer = self.client.post(ROUTE, {"contingency_table": TABLE, **more}, format="json")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()["results"]

    def test_the_route_computes_pearsons_chi_square_without_the_correction_and_names_it(self):
        results = self.ask()
        self.assertEqual(router.CHI_SQUARE_METHOD, "Pearson's chi-square, no continuity correction")
        self.assertEqual((results["method"], results["continuity_correction"]), (router.CHI_SQUARE_METHOD, False))
        without = chi2_contingency(TABLE, correction=False)
        self.assertAlmostEqual(float(results["test_statistic"]), without.statistic, places=10)
        self.assertAlmostEqual(float(results["p_value"]), without.pvalue, places=10)
        # the correction is applied when a request asks for it, and then the answer says that
        corrected = self.ask(yates_correction=True)
        self.assertTrue(corrected["continuity_correction"])
        self.assertNotEqual(corrected["method"], router.CHI_SQUARE_METHOD)
        self.assertAlmostEqual(float(corrected["test_statistic"]), chi2_contingency(TABLE).statistic, places=10)

    def test_scipy_and_r_apply_the_correction_to_such_a_table_unless_they_are_told_otherwise(self):
        self.assertIs(inspect.signature(chi2_contingency).parameters["correction"].default, True)
        with_it, without = chi2_contingency(TABLE).statistic, chi2_contingency(TABLE, correction=False).statistic
        self.assertLess(with_it, without)
        # what the R script printed, and what the Python script printed, on the day of the run
        r = re.search(r'chisq\.test\(table\): +method = "Pearson\'s Chi-squared test with Yates\' continuity correction" ; X-squared = (\S+) ;', self.printed)
        r_without = re.search(r'chisq\.test\(table, correct = FALSE\): method = "Pearson\'s Chi-squared test" ; X-squared = (\S+) ;', self.printed)
        self.assertIn("the default of the argument: correct = TRUE", self.printed)
        self.assertIn("the table, by rows: 30, 20 / 15, 35", self.printed)
        self.assertEqual((f"{with_it:.10g}", f"{without:.10g}"), (r.group(1), r_without.group(1)))
        script = the_script(REPLICATION / "other_software", "chi_square_of_a_2_by_2_table")
        self.assertEqual(script.TABLE, TABLE)
        for line in script.scipy_lines()[1:]:
            self.assertIn(line, self.printed)
        self.assertIn(f'method = "{router.CHI_SQUARE_METHOD}"; statistic = {without:.10g};', self.printed)
        for name in ("chi_square_of_a_2_by_2_table.R", "chi_square_of_a_2_by_2_table.py"):
            self.assertTrue((REPLICATION / "other_software" / name).is_file(), name)

    def test_the_manuscript_says_which_test_runs_and_what_the_two_give(self):
        with_it, without = chi2_contingency(TABLE).statistic, chi2_contingency(TABLE, correction=False).statistic
        self.assertIn("Fisher's exact test is computed in its place, because it tests the same hypothesis on the same table. Where the "
                      "chi-square test runs, it is Pearson's chi-square without the continuity correction, on a table of any size, and the "
                      "result names it so. R's `chisq.test` and SciPy's `chi2_contingency` apply the continuity correction to a 2 x 2 table "
                      "unless they are told otherwise, so that their statistic for such a table is the smaller one: for the table with the "
                      f"rows 30, 20 and 15, 35 each gives {with_it:.2f} with the correction and {without:.2f} without it, and StickForStats "
                      f"gives {float(self.ask()['test_statistic']):.2f}.", self.flat)
        for gone in ("keeps the continuity correction", "with the continuity correction applied"):
            self.assertNotIn(gone, self.flat)

    def test_table_2_and_table_3_say_it(self):
        table_2 = the_script(REPLICATION, "table_2_from_the_registry")
        sentence = table_2.the_chi_square_test()
        self.assertEqual(sentence, "The chi-square test of independence is Pearson's chi-square without the continuity correction, on a table of "
                                   f"any size; a result names the method \"{router.CHI_SQUARE_METHOD}\".")
        self.assertIn(sentence, table_2.render())
        self.assertEqual(self.text.count(sentence), 1)
        self.assertIn("| Pearson's chi-square test (no continuity correction) | chi-squared | SciPy `chi2_contingency(correction=False)` |", self.text)
        source = (REPLICATION / "reference_agreement.py").read_text(encoding="utf-8")
        self.assertIn('"Pearson\'s chi-square test (no continuity correction)",', source)
        self.assertIn('body = post("/api/v1/categorical/chi-square/independence/", {"contingency_table": table})', source)
        self.assertIn('if body["results"].get("method") != "Pearson\'s chi-square, no continuity correction" or '
                      'body["results"].get("continuity_correction") is not False:', source)

    def test_the_page_of_the_hub_shows_the_method_that_the_answer_names(self):
        client = ROOT / "frontend" / "src" / "components" / "statistical-analysis"
        service = (client / "utils" / "hubTestService.js").read_text(encoding="utf-8")
        ask = service[service.index("export const runChiSquareIndependence"):service.index("export const runFishersExact")]
        self.assertIn("method: hp.method || null,", ask)
        page = (client / "statistical-tests" / "CategoricalTests.jsx").read_text(encoding="utf-8")
        self.assertIn("method: result.method,", page)
        self.assertIn('data-testid="the-method-of-the-chi-square-test"', page)
        self.assertIn("Method: {chiSquareShown.method}", page)
        self.assertNotIn("Pearson", page)                       # the page types no name of its own
