"""The checks of a regression are made on the fit that the request names, and every computed check stands beside R.

Until 23 Dec 2026 one answer of Guardian for a regression took three views of its columns. The check of linearity
read the first column as the outcome. The check of constant variance (an older validator) read the first column
as the predictor. The check called normality of the residuals tested each column and reported the smaller p-value,
and the lag-1 check correlated each column with itself. For mpg ~ wt of R's mtcars the answer held p = 0.0927 for
"normality" (the column wt; the residuals give 0.1044) and, with the columns as the pages send them, p = 0.2699
for constant variance (the fit of wt on mpg; mpg on wt gives 0.8406). The engine fitted the second column on the
first, so its slope was that of the predictor on the outcome.

Here: the four checks of mtcars are held to the values that R 4.4.1 printed
(paper/replication/r/mtcars_regression_checks.out.txt), by every way to Guardian; a predictor that is a trend is
no serial dependence; two predictors are assessed; and the table of every computed check beside base R
(paper/replication/checks_beside_r.py, r/checks_beside_r.R) is what the two scripts write.
"""
import csv
import importlib.util
import re
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from core.guardian import router
from core.guardian.guardian_core import GuardianCore
from core.services.cascade_engine import AutonomousCascadeEngine

REPO = Path(__file__).resolve().parents[2]
REPLICATION = REPO / "paper" / "replication"
OF_R = REPLICATION / "r" / "mtcars_regression_checks.out.txt"


def mtcars(*names):
    with (REPLICATION / "data" / "r_datasets" / "mtcars.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return [[float(row[name]) for row in rows] for name in names]


def printed_by_r(label):
    """One number of the stored output of the R script, by the words before it."""
    found = re.findall(r"^" + re.escape(label) + r"\s+(-?[0-9.e-]+)\s*$", OF_R.read_text(encoding="utf-8"), flags=re.M)
    assert len(found) == 1, (label, found)
    return float(found[0])


def beside_r():
    spec = importlib.util.spec_from_file_location("checks_beside_r", REPLICATION / "checks_beside_r.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheChecksOfMtcarsAreThoseOfRTest(SimpleTestCase):
    def setUp(self):
        self.mpg, self.wt = mtcars("mpg", "wt")

    def outcomes(self, columns, **declared):
        decision, _context, _note = GuardianCore().decide(columns, "linear_regression", 0.05, declared_independent=True, **declared)
        return {outcome.assumption: outcome for outcome in decision.trace[-1].outcomes}

    def test_the_output_of_r_is_of_r_4_4_1_and_of_32_rows(self):
        text = OF_R.read_text(encoding="utf-8")
        self.assertIn("R version 4.4.1", text)
        self.assertIn("rows: 32", text)

    def test_the_four_checks_of_mpg_on_wt_are_the_values_of_r(self):
        found = self.outcomes([self.mpg, self.wt], sequential=True)
        for assumption, statistic, p in (
                ("linearity", "squared term F, mpg ~ wt", "squared term p, mpg ~ wt"),
                ("homoscedasticity", "Breusch-Pagan (Koenker) statistic, mpg ~ wt", "Breusch-Pagan (Koenker) p, mpg ~ wt"),
                ("residual_normality", "Shapiro-Wilk W, residuals of mpg ~ wt", "Shapiro-Wilk p, residuals of mpg ~ wt"),
                ("serial_independence", "lag-1 correlation of the residuals, mpg ~ wt", "lag-1 correlation of the residuals p, mpg ~ wt")):
            with self.subTest(assumption):
                np.testing.assert_allclose(found[assumption].statistic, printed_by_r(statistic), rtol=2e-8)
                np.testing.assert_allclose(found[assumption].p_value, printed_by_r(p), rtol=2e-8)

    def test_the_other_order_of_the_columns_is_the_other_fit(self):
        found = self.outcomes([self.wt, self.mpg])
        np.testing.assert_allclose(found["linearity"].p_value, printed_by_r("squared term p, wt ~ mpg"), rtol=2e-8)
        np.testing.assert_allclose(found["homoscedasticity"].p_value, printed_by_r("Breusch-Pagan (Koenker) p, wt ~ mpg"), rtol=2e-8)
        np.testing.assert_allclose(found["residual_normality"].p_value, printed_by_r("Shapiro-Wilk p, residuals of wt ~ mpg"), rtol=2e-8)

    def test_no_check_reports_the_p_value_of_a_column(self):
        found = self.outcomes([self.mpg, self.wt])
        for column in ("Shapiro-Wilk p, column wt", "Shapiro-Wilk p, column mpg"):
            self.assertGreater(abs(found["residual_normality"].p_value - printed_by_r(column)), 0.01, column)

    def test_every_check_on_the_residuals_says_which_fit(self):
        found = self.outcomes([self.mpg, self.wt], sequential=True)
        for assumption in ("homoscedasticity", "residual_normality", "serial_independence"):
            with self.subTest(assumption):
                self.assertIn("the least-squares fit of column 1 (the outcome) on column 2", found[assumption].message)
                self.assertEqual(found[assumption].details["fit"], "column 1 (the outcome) on column 2")
        three = self.outcomes([self.mpg, self.wt, mtcars("hp")[0]])
        self.assertEqual(three["homoscedasticity"].details["fit"], "column 1 (the outcome) on columns 2 to 3")

    def test_the_check_answers_them_whether_the_columns_are_a_list_or_named(self):
        for data in ([self.mpg, self.wt], {"mpg": self.mpg, "wt": self.wt}):
            report = GuardianCore().check(data=data, test_type="regression")
            p = {entry.assumption: entry.p_value for entry in report.audit_trail}
            np.testing.assert_allclose(p["linearity"], printed_by_r("squared term p, mpg ~ wt"), rtol=2e-8)
            np.testing.assert_allclose(p["homoscedasticity"], printed_by_r("Breusch-Pagan (Koenker) p, mpg ~ wt"), rtol=2e-8)
            np.testing.assert_allclose(p["normality"], printed_by_r("Shapiro-Wilk p, residuals of mpg ~ wt"), rtol=2e-8)

    @override_settings(ALLOWED_HOSTS=["*"])
    def test_the_check_route_answers_the_finding_of_r(self):
        answer = APIClient().post("/api/guardian/check/", {"data": [self.mpg, self.wt], "test_type": "linear_regression"}, format="json")
        self.assertEqual(answer.status_code, 200)
        body = answer.json()
        self.assertEqual([v["assumption"] for v in body["violations"]], ["linearity"])
        np.testing.assert_allclose(body["violations"][0]["p_value"], printed_by_r("squared term p, mpg ~ wt"), rtol=2e-8)
        self.assertEqual(body["assumptions_checked"], ["linearity", "homoscedasticity", "normality"])

    def test_the_engine_fits_the_first_column_on_the_second(self):
        result = AutonomousCascadeEngine().execute_with_cascade([self.mpg, self.wt], "linear_regression", declared_independent=True).result
        np.testing.assert_allclose(result.additional["slope"], printed_by_r("slope, mpg ~ wt"), rtol=2e-9)
        np.testing.assert_allclose(result.additional["intercept"], printed_by_r("intercept, mpg ~ wt"), rtol=2e-9)

    @override_settings(ALLOWED_HOSTS=["*"])
    def test_the_route_of_the_engine_answers_the_same_fit_and_the_same_finding(self):
        answer = APIClient().post("/api/v1/autonomous/cascade/",
                                  {"data": [self.mpg, self.wt], "test": "linear_regression", "declared_independent": True}, format="json")
        self.assertEqual(answer.status_code, 200)
        body = answer.json()
        np.testing.assert_allclose(body["result"]["additional"]["slope"], printed_by_r("slope, mpg ~ wt"), rtol=2e-9)
        self.assertEqual([v["assumption"] for v in body["guardian_report"]["violations"]], ["linearity"])
        np.testing.assert_allclose(body["guardian_report"]["violations"][0]["p_value"], printed_by_r("squared term p, mpg ~ wt"), rtol=2e-8)


class TheChecksAreOnTheResidualsTest(SimpleTestCase):
    def outcomes(self, columns, **declared):
        decision, _context, _note = GuardianCore().decide(columns, "linear_regression", 0.05, declared_independent=True, **declared)
        return {outcome.assumption: outcome for outcome in decision.trace[-1].outcomes}

    def test_a_predictor_that_is_a_trend_is_no_serial_dependence(self):
        """Time as the predictor: each value of the column follows the one before it, and the errors do not."""
        rng = np.random.default_rng(20261223)
        time = np.arange(40.0)
        outcome = 3.0 + 0.5 * time + rng.normal(size=40)
        found = self.outcomes([outcome, time], sequential=True)["serial_independence"]
        self.assertEqual(found.status.value, "satisfied", found.message)
        self.assertLess(abs(found.statistic), 0.3)
        # The lag-1 correlation of either column is close to 1: that is what was reported.
        self.assertGreater(np.corrcoef(time[:-1], time[1:])[0, 1], 0.99)

    def test_errors_that_follow_each_other_are_found(self):
        rng = np.random.default_rng(20261223)
        errors = np.cumsum(rng.normal(size=60))
        x = rng.normal(size=60)
        found = self.outcomes([2.0 * x + errors, x], sequential=True)["serial_independence"]
        self.assertEqual(found.status.value, "violated")
        self.assertIn("are correlated with the residuals of the row before", found.message)

    def test_a_skewed_predictor_is_no_finding_of_normality(self):
        """The distribution of a predictor is no assumption of the model: only the errors are tested."""
        rng = np.random.default_rng(7)
        x = rng.exponential(size=80) ** 2
        found = self.outcomes([1.0 + 2.0 * x + rng.normal(size=80), x])["residual_normality"]
        self.assertEqual(found.status.value, "satisfied", found.message)

    def test_two_predictors_are_assessed_for_constant_variance(self):
        mpg, wt, hp = mtcars("mpg", "wt", "hp")
        found = self.outcomes([mpg, wt, hp])["homoscedasticity"]
        self.assertEqual(found.status.value, "satisfied")
        self.assertEqual(found.details["df"], 2)

    def test_a_variance_that_grows_with_the_fit_is_found_and_graded_by_the_two_halves(self):
        rng = np.random.default_rng(11)
        x = np.linspace(1.0, 10.0, 120)
        found = self.outcomes([2.0 * x + rng.normal(size=120) * x, x])["homoscedasticity"]
        self.assertEqual(found.status.value, "violated")
        self.assertGreater(found.details["variance_ratio"], 4.0)
        self.assertEqual(found.severity, "critical")
        self.assertIn("in the upper half of the fitted values", found.message)
        self.assertIn("of the least-squares fit of column 1 (the outcome) on column 2 is not constant", found.message)

    def test_fewer_rows_than_the_checks_need_are_said_not_to_be_assessed(self):
        x = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        y = [1.1, 1.9, 3.2, 3.9, 5.3, 5.8]
        found = self.outcomes([y, x], sequential=True)
        self.assertEqual(found["homoscedasticity"].status.value, "not_evaluable")
        self.assertEqual(found["serial_independence"].status.value, "not_evaluable")
        self.assertEqual(found["residual_normality"].status.value, "satisfied")

    def test_the_pictures_of_a_regression_name_the_outcome_first(self):
        labels = GuardianCore().viz_generator._facet_labels
        self.assertEqual(labels("regression", 2), ["Outcome (column 1)", "Predictor (column 2)"])
        self.assertEqual(labels("pearson", 2), ["X", "Y"])

    def test_the_three_checks_are_the_routers_own(self):
        self.assertEqual(set(router.EXTERNAL_DIAGNOSTICS), {"similar_shapes"})
        self.assertIs(router.DIAGNOSTICS["homoscedasticity"], router.diag_homoscedasticity_of_regression)
        self.assertIs(router.DIAGNOSTICS["residual_normality"], router.diag_normality_of_regression_residuals)
        self.assertIs(router.DIAGNOSTICS["serial_independence"], router.diag_serial_independence)


class TheTextsSayWhatWasRunTest(SimpleTestCase):
    """The sentences of the manuscript and of the release notes that were written with the repair of 23 Dec 2026."""

    def setUp(self):
        self.manuscript = (REPO / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8")
        self.notes = (REPO / "docs" / "RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8")
        self.mpg, self.wt = mtcars("mpg", "wt")

    def test_the_manuscript_counts_the_checks_as_the_script_does(self):
        self.assertIn("the 38 checks agree with R in statistic and p-value to the sixth significant digit, one further p-value differs by method",
                      self.manuscript)
        self.assertIn("on one small dataset for each of the 18 procedures", self.manuscript)

    def test_the_correlation_of_the_third_scenario_is_the_same_in_both_orders_and_the_other_direction_is_as_printed(self):
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence", REPLICATION / "guardian_validator_evidence.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        payload, test_type, _described = module.scenario_linearity(module.SEED)
        self.assertEqual(test_type, "pearson")

        def linearity(first, second):
            decision, _context, _note = GuardianCore().decide([first, second], "pearson", 0.05, declared_independent=True,
                                                              outcome_type="continuous")
            return next(outcome for outcome in decision.trace[-1].outcomes if outcome.assumption == "linearity")
        one_way, other_way = linearity(payload["x"], payload["y"]), linearity(payload["y"], payload["x"])
        self.assertEqual((one_way.statistic, one_way.p_value, one_way.severity), (other_way.statistic, other_way.p_value, other_way.severity))
        self.assertIn(f"gave F = {one_way.statistic:.2f} on 1 and 47 degrees of freedom", self.manuscript)
        weaker = one_way.details["variable 1 on variable 2"]["f"]
        self.assertIn(f"and x fitted on y alone gave F = {weaker:.2f}.", self.manuscript)
        self.assertLess(weaker, 1.0)

    def test_the_release_notes_give_the_numbers_of_mtcars(self):
        self.assertIn(f"it answered p = {printed_by_r('Shapiro-Wilk p, column mpg'):.4f}, which is the Shapiro-Wilk p-value of", self.notes)
        self.assertIn(f"the residuals of the fit give {printed_by_r('Shapiro-Wilk p, residuals of mpg ~ wt'):.4f}.", self.notes)
        self.assertIn(f"(slope {printed_by_r('slope, mpg ~ wt'):.4f}, intercept\n{printed_by_r('intercept, mpg ~ wt'):.4f})", self.notes)
        # what version 1.2.0 answered: the fit of the second column on the first
        from scipy import stats
        old = stats.linregress(self.mpg, self.wt)
        self.assertIn(f"(slope {old.slope:.4f}, intercept {old.intercept:.4f})", self.notes)


class EveryComputedCheckStandsBesideRTest(SimpleTestCase):
    def setUp(self):
        self.script = beside_r()

    def test_the_stored_side_of_guardian_is_what_guardian_answers(self):
        self.assertEqual(self.script.STORED.read_text(encoding="utf-8"), self.script.as_text(self.script.guardian_side()))

    def test_every_one_of_the_18_procedures_has_a_request(self):
        from core.guardian import procedures
        asked = {request[3] for request in self.script.requests()}
        self.assertEqual(asked, set(procedures.REGISTRY))
        self.assertEqual(len(procedures.REGISTRY), 18)

    def test_no_line_differs_from_r_and_one_is_a_difference_of_method(self):
        import contextlib
        import io
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            differ = self.script.compare(self.script.guardian_side())
        self.assertEqual(differ, 0, printed.getvalue())
        self.assertIn("38 checks set beside R; 0 differ; 1 more line(s) of R show a difference of method.", printed.getvalue())
        self.assertIn("# R version 4.4.1", self.script.OF_R.read_text(encoding="utf-8"))

    def test_the_scores_written_for_r_are_the_scores_of_the_case_study(self):
        columns = self.script.scores()
        self.assertEqual((len(columns), {len(column) for column in columns}), (4, {10}))
        with self.script.SCORES.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 10)
        self.assertEqual([float(row["ABE"]) for row in rows], columns[0])
