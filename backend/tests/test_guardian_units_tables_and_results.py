"""
What a decision may not depend on, and what a result may not be.

The unit of measurement. SciPy's Shapiro-Wilk code returns W = 1, p = 1 when the range of the data is
below 1e-19 (SciPy 1.11.3 and 1.17.1), so a skewed sample in small units was reported as normal. The
statistic is computed on the values after centring and scaling. Distinct values were counted exactly, so
0.1 + 0.2 and 0.3 were two values; the variance of six values 0.1 was computed as 2.3e-34 and compared
with the other variances.

How the pairing was conveyed. Two columns that differ by a constant were refused at input when the
design was declared matched, and decided by the procedure when the same pairs came with identifiers: the
sign test on them was refused in one case and ran in the other.

The size of a table. Fisher's exact test comes from SciPy, which sets no largest table. For whole counts
with a total of 1e10 it returned a negative odds ratio with p = 1.

Zeros among the differences. With zeros in what it is given, SciPy's signed-rank test returns the
normal approximation: 9 zeros and 5 positive differences gave p = 0.043, below 0.0625, the smallest
p-value that 5 differences can give.

Strict JSON. The odds ratio of a 2 x 2 table with a zero cell is infinite. Written into the response as
it was, it could not be encoded, and the request ended in a server error.

Every test here runs the real router, the real validators and the real engine.
"""
import json
import math
import warnings
from fractions import Fraction
from unittest import mock

import numpy as np
import pandas as pd
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router as R
from core.guardian.guardian_core import (
    GuardianCore,
    GuardianInputError,
    NormalityValidator,
    VarianceHomogeneityValidator,
    _normality_guard,
)
from core.guardian.outcomes import Reason, Status
from core.services.autonomous_query_handler import AutonomousQueryHandler
from core.services.cascade_engine import AutonomousCascadeEngine
from core.services.cascade_engine import TestResult as EngineResult
from core.services.plain_language_translator import PlainLanguageTranslator

ENGINE = AutonomousCascadeEngine()
SKEWED = np.array([1.0, 1.1, 1.2, 1.3, 1.5, 1.8, 2.4, 3.9, 7.5, 19.0, 44.0, 120.0])
UNITS = (1.0, 1e-10, 1e-19, 1e-20, 1e-25, 1e-30, 1e-45, 2.0 ** -120, 1e20, 1e44)


def decide(requested, groups=(), **context):
    """Route a request with the unit of analysis and the outcome type declared, as an interface does."""
    if not context.get("matched") and context.get("unit_ids") is None:
        context.setdefault("declared_independent", True)
    context.setdefault("outcome_type", "continuous")
    ctx = R.make_context(groups, **context)
    return R.route(requested, ctx), ctx


def run(decision, ctx):
    """The result of the selected test, or None when nothing runs."""
    return None if decision.selected is None else ENGINE._execute(decision, ctx)


def outcome(decision, assumption):
    return next(o for o in decision.trace[-1].outcomes if o.assumption == assumption)


def signature(decision):
    """What a decision says, without the numbers that a change of unit rescales."""
    return (decision.status, decision.selected, decision.can_proceed,
            tuple((o.assumption, o.status.value, o.severity) for o in decision.trace[-1].outcomes))


class TheUnitOfMeasurementTest(SimpleTestCase):
    def test_the_normality_statistic_is_the_same_in_every_unit(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            w, p = stats.shapiro(SKEWED)
        self.assertLess(w, 0.6)
        self.assertLess(p, 1e-4)
        for unit in UNITS:
            with self.subTest(unit=unit):
                got_w, got_p = R._shapiro(SKEWED * unit)
                self.assertLess(abs(got_w - w), 1e-6 * w)
                self.assertLess(abs(got_p - p), 1e-4 * p)
        # an offset changes nothing either
        self.assertLess(abs(R._shapiro(SKEWED + 1e6)[0] - w), 1e-6 * w)

    def test_the_decision_is_the_same_in_every_unit(self):
        second = SKEWED[::-1] * 1.7 + 0.4
        at_one = {"one_sample_t": signature(decide("one_sample_t", [SKEWED])[0]),
                  "welch_t": signature(decide("welch_t", [SKEWED, second])[0]),
                  "one_way_anova": signature(decide("one_way_anova", [SKEWED, second, SKEWED * 3.1])[0])}
        self.assertEqual(outcome(decide("one_sample_t", [SKEWED])[0], "normality").severity, "critical")
        for unit in (1e-20, 1e-25, 1e-30, 1e-45, 1e20, 1e44):
            with self.subTest(unit=unit):
                self.assertEqual(signature(decide("one_sample_t", [SKEWED * unit])[0]), at_one["one_sample_t"])
                self.assertEqual(signature(decide("welch_t", [SKEWED * unit, second * unit])[0]), at_one["welch_t"])
                self.assertEqual(signature(decide("one_way_anova", [SKEWED * unit, second * unit, SKEWED * 3.1 * unit])[0]),
                                 at_one["one_way_anova"])

    def test_the_check_reports_the_skewed_sample_in_every_unit(self):
        guardian = GuardianCore()
        for unit in (1.0, 1e-20, 1e-25, 1e-30):
            with self.subTest(unit=unit):
                report = guardian.check([SKEWED * unit], "one_sample_t", declared_independent=True, outcome_type="continuous")
                found = {v.assumption: v.severity for v in report.violations}
                self.assertEqual(found.get("normality"), "critical", (unit, found))

    def test_the_older_validator_is_the_same_in_every_unit(self):
        # It is run for the test types outside the registry.
        at_one = NormalityValidator().validate([SKEWED])
        self.assertEqual((at_one["violated"], at_one["severity"], at_one["test_name"]), (True, "critical", "Shapiro-Wilk"))
        for unit in UNITS:
            with self.subTest(unit=unit):
                got = NormalityValidator().validate([SKEWED * unit])
                self.assertEqual((got["violated"], got["severity"]), (True, "critical"))
                self.assertLess(abs(got["statistic"] - at_one["statistic"]), 1e-6)
        x = np.arange(1.0, 13.0)
        # The regression's check of normality is made on the residuals, in every unit: the errors are the skewed values.
        for unit in (1.0, 1e-25):
            errors = np.random.default_rng(2).permutation(SKEWED)       # in an order that is no trend
            d, _ = decide("linear_regression", [(2.0 * x + errors) * unit, x * unit])
            self.assertEqual((outcome(d, "residual_normality").status, outcome(d, "residual_normality").severity),
                             (Status.VIOLATED, "critical"), unit)

    def test_the_two_functions_agree_above_five_thousand_observations_too(self):
        large = np.random.default_rng(11).lognormal(0.0, 1.0, 5200)
        statistic, p_value = R._shapiro(large)
        validated = NormalityValidator().validate([large * 1e-25])
        self.assertEqual(validated["test_name"], "Anderson-Darling")
        self.assertLess(abs(validated["statistic"] - statistic), 1e-6 * statistic)
        self.assertTrue(validated["violated"])
        self.assertLess(p_value, 0.005)


class ValuesThatDifferByRoundingOnlyAreOneValueTest(SimpleTestCase):
    def setUp(self):
        self.two_values = np.array([0.1 + 0.2, 0.3, 0.1 + 0.2, 0.3, 0.7, 0.7, 0.1 * 7, 0.3, 0.7])

    def test_the_count_of_distinct_values(self):
        self.assertEqual(np.unique(self.two_values).size, 4)        # what an exact comparison counts
        self.assertEqual(R._distinct(self.two_values), 2)
        self.assertEqual(R._distinct([]), 0)
        self.assertEqual(R._distinct([5.0, 5.0, 5.0]), 1)
        self.assertEqual(R._distinct([1.0, 2.0, 3.0, 2.0]), 3)
        self.assertEqual(R._distinct(np.array([1e9, 1e9 + 1e-5, 2e9])), 2)       # relative to the largest value
        for x in (self.two_values, np.array([4.0, 4.0]), np.array([1.0, 1.0 + 1e-14]), np.array([1.0, 1.1])):
            self.assertEqual(R._flat(x), R._distinct(x) <= 1)

    def test_the_normality_checks_see_two_values(self):
        self.assertEqual(_normality_guard(self.two_values), (Reason.HEAVILY_TIED, "only 2 distinct values"))
        d, _ = decide("one_sample_t", [self.two_values])
        normality = outcome(d, "normality")
        self.assertEqual((normality.status, normality.reason), (Status.NOT_EVALUABLE, Reason.HEAVILY_TIED))
        self.assertIn("only 2 distinct values", normality.message)

    def test_the_hint_that_the_outcome_may_be_binary(self):
        ctx = R.make_context([self.two_values[:5], self.two_values[4:]], declared_independent=True)
        hinted = outcome(R.route("welch_t", ctx), "outcome_type")
        self.assertIn("The data take two values only", hinted.message)


class AGroupWithoutVariationTest(SimpleTestCase):
    def setUp(self):
        self.varying = np.array([1.0, 2.5, 3.0, 4.5, 6.0, 9.0])

    def test_its_variance_is_zero_whatever_the_arithmetic_returns(self):
        self.assertGreater(float(np.var(np.full(6, 0.1), ddof=1)), 0.0)      # the computed variance is not zero
        seen = {}
        for value in (0.1, 5.0):
            d, _ = decide("independent_t", [np.full(6, value), self.varying])
            found = outcome(d, "equal_variance")
            self.assertEqual(found.details["variances"][0], 0.0)
            self.assertIs(found.details["a_group_is_constant"], True)
            self.assertIsNone(found.details["variance_ratio"])
            self.assertIn("ratio infinite (one group is constant)", found.message)
            seen[value] = (found.status, found.severity, found.statistic, found.p_value)
        self.assertEqual(seen[0.1], seen[5.0])
        self.assertIs(seen[5.0][0], Status.VIOLATED)

    def test_the_older_validator_says_the_same(self):
        messages = set()
        for value in (0.1, 5.0):
            got = VarianceHomogeneityValidator().validate([np.full(6, value), self.varying])
            self.assertEqual((got["violated"], got["severity"]), (True, "critical"))
            messages.add(got["message"])
        self.assertEqual(len(messages), 1)
        self.assertIn("ratio=infinite (one group is constant)", messages.pop())

    def test_a_variance_test_without_a_finite_statistic_is_not_a_pass(self):
        # The absolute deviations from the median do not vary inside either group: the statistic is 0 / 0.
        groups = [np.array([1.0, 1.0, 3.0, 3.0]), np.array([10.0, 10.0, 12.0, 12.0])]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertFalse(math.isfinite(float(stats.levene(*groups, center="median")[0])))
        d, _ = decide("independent_t", groups)
        found = outcome(d, "equal_variance")
        self.assertEqual((found.status, found.reason), (Status.NOT_EVALUABLE, Reason.NON_FINITE_RESULT))
        older = VarianceHomogeneityValidator().validate(groups)
        self.assertEqual((older["violated"], older.get("not_evaluable"), older["reason"]), (False, True, "non_finite_result"))
        self.assertNotIn("p_value", older)


class HoweverThePairingIsConveyedTest(SimpleTestCase):
    """Declared matched, by identifiers, or by identifiers with the rows in another order."""

    @staticmethod
    def three_ways(requested, after, before, order):
        ids = [f"S{i}" for i in range(len(before))]
        return [decide(requested, [after, before], matched=True),
                decide(requested, [after, before], unit_ids=[ids, ids]),
                decide(requested, [after[order], before], unit_ids=[[ids[i] for i in order], ids])]

    def test_a_constant_shift(self):
        before = np.array([0.31, 1.27, 0.84, 2.11, 1.63, 0.47, 1.95, 1.08, 0.72, 1.44])
        order = np.random.default_rng(4).permutation(10)
        expected = {"paired_t": ("blocked", None), "sign_test": ("clear", 2 * 0.5 ** 10),
                    "wilcoxon_signed_rank": ("unverified", 2 * 0.5 ** 10)}
        for requested, (status, p_value) in expected.items():
            for d, ctx in self.three_ways(requested, before + 10.1, before, order):
                with self.subTest(requested=requested):
                    self.assertEqual(d.status, status, d.notes)
                    result = run(d, ctx)
                    if p_value is None:
                        self.assertIsNone(result)
                    else:
                        self.assertAlmostEqual(result.p_value, p_value, places=12)

    def test_on_random_pairs_with_shifts_zeros_and_ties(self):
        rng = np.random.default_rng(20261118)
        ran = stopped = 0
        for trial in range(60):
            n = int(rng.integers(4, 13))
            before = np.round(rng.normal(5, 2, n), 1)
            kind = trial % 4
            after = (before + 1.5 if kind == 0 else before.copy() if kind == 1
                     else before + np.round(rng.normal(0.4, 1.0, n), 1) if kind == 2
                     else before + rng.choice([0.0, 0.0, 1.0, -1.0, 2.0], n))
            order = rng.permutation(n)
            for requested in ("paired_t", "wilcoxon_signed_rank", "sign_test"):
                try:
                    ways = self.three_ways(requested, after, before, order)
                except GuardianInputError:
                    continue          # a column without variation: refused whatever the design
                self.assertEqual(len({(d.status, d.selected) for d, _ in ways}), 1, (trial, requested))
                results = [run(d, ctx) for d, ctx in ways]
                if results[0] is None:
                    self.assertTrue(all(r is None for r in results), (trial, requested))
                    stopped += 1
                    continue
                for other in results[1:]:
                    self.assertAlmostEqual(other.p_value, results[0].p_value, places=12, msg=(trial, requested))
                ran += 1
        self.assertGreater(ran, 80)
        self.assertGreater(stopped, 25)

    def test_through_the_check_and_through_the_engine(self):
        before = np.array([0.31, 1.27, 0.84, 2.11, 1.63, 0.47, 1.95, 1.08, 0.72, 1.44])
        ids = [f"S{i}" for i in range(10)]
        guardian = GuardianCore()
        for requested, status in (("paired_t", "blocked"), ("sign_test", "clear")):
            declared = guardian.check([before + 0.3, before], requested, matched=True, outcome_type="continuous")
            identified = guardian.check([before + 0.3, before], requested, unit_ids=[ids, ids], outcome_type="continuous")
            self.assertEqual((declared.status, identified.status), (status, status), requested)
            one = ENGINE.execute_with_cascade([before + 0.3, before], requested, matched=True, outcome_type="continuous")
            two = ENGINE.execute_with_cascade([before + 0.3, before], requested, unit_ids=[ids, ids], outcome_type="continuous")
            self.assertEqual((one.guardian_report["status"], two.guardian_report["status"]), (status, status), requested)
            if status == "blocked":
                self.assertIsNone(one.result)
                self.assertIsNone(two.result)
            else:
                self.assertEqual(one.result.p_value, two.result.p_value)
                self.assertEqual(one.result.p_value, 2 * 0.5 ** 10)


class ACheckThatMisbehavesTest(SimpleTestCase):
    """A check that raises, or returns a p-value that is not a probability, has not passed, and the request
    is still answered."""

    def setUp(self):
        scores = stats.norm.ppf((np.arange(1, 13) - 0.5) / 12)
        self.groups = [scores, scores[::-1] * 1.1 + 0.4]

    def test_a_p_value_that_is_not_a_probability_is_not_a_result(self):
        with mock.patch.object(R, "_shapiro", return_value=(0.9, 1.7)):
            d, _ = decide("independent_t", self.groups)
        found = outcome(d, "normality")
        self.assertEqual((found.status, found.reason), (Status.NOT_EVALUABLE, Reason.NON_FINITE_RESULT))
        self.assertIn("p = 1.7, which is not a probability", found.message)
        self.assertEqual(d.status, "unverified")

    def test_a_rounding_error_past_one_or_zero_is_one_or_zero(self):
        with mock.patch.object(R, "_shapiro", return_value=(0.99, 1.0 + 1e-12)):
            d, _ = decide("independent_t", self.groups)
        found = outcome(d, "normality")
        self.assertEqual((found.status, found.p_value), (Status.SATISFIED, 1.0))
        with mock.patch.object(R, "_shapiro", return_value=(0.5, -1e-12)):
            d, _ = decide("independent_t", self.groups)
        found = outcome(d, "normality")
        self.assertEqual((found.status, found.p_value), (Status.VIOLATED, 0.0))

    def test_a_check_that_raises_is_reported_with_what_it_raised(self):
        def broken(ctx):
            raise ZeroDivisionError("float division by zero")

        with mock.patch.dict(R.DIAGNOSTICS, {"equal_variance": broken}):
            d, ctx = decide("independent_t", self.groups)
        found = outcome(d, "equal_variance")
        self.assertEqual((found.status, found.reason), (Status.NOT_EVALUABLE, Reason.DIAGNOSTIC_ERROR))
        self.assertEqual(found.message, "equal variance was not assessed: the check failed "
                                        "(ZeroDivisionError: float division by zero).")
        self.assertEqual((d.status, d.selected), ("unverified", "independent_t"))
        self.assertTrue(0.0 <= run(d, ctx).p_value <= 1.0)

    def test_a_request_that_cannot_be_read_and_a_check_that_is_not_bound_are_passed_on(self):
        def refuses(ctx):
            raise GuardianInputError("not this input")

        def unbound(ctx):
            raise R.UnboundDiagnosticError("equal_variance is not bound")

        for check, error in ((refuses, GuardianInputError), (unbound, R.UnboundDiagnosticError)):
            with mock.patch.dict(R.DIAGNOSTICS, {"equal_variance": check}):
                with self.assertRaises(error):
                    decide("independent_t", self.groups)


def fisher_by_exact_arithmetic(table):
    """The two-sided p-value of Fisher's exact test in rational arithmetic: the probability of every table
    with the same margins that is at most as probable as the observed one."""
    (a, b), (c, d) = table
    row_1, row_2, column_1 = a + b, c + d, a + c
    low, high = max(0, column_1 - row_2), min(row_1, column_1)
    weight = {k: math.comb(row_1, k) * math.comb(row_2, column_1 - k) for k in range(low, high + 1)}
    limit = Fraction(weight[a]) * (1 + Fraction(1, 10 ** 7))
    return float(Fraction(sum(w for w in weight.values() if w <= limit), sum(weight.values())))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class FishersExactTestHasALargestTableTest(SimpleTestCase):
    LIMIT = 2 ** 31 - 1

    def test_the_limit_is_part_of_the_ruleset(self):
        self.assertEqual(R.FISHER_LARGEST_TOTAL, self.LIMIT)
        with mock.patch.object(R, "FISHER_LARGEST_TOTAL", self.LIMIT - 1):
            self.assertNotEqual(R.ruleset_hash(), "a935e5ee8a6f")
        self.assertEqual(R.ruleset_hash(), "a935e5ee8a6f")

    def test_above_it_the_test_stops_and_says_why(self):
        sparse = 0
        for table in ([[self.LIMIT - 4, 1], [2, 2]], [[10 ** 13, 1], [2, 3]], [[3, 10 ** 13], [10 ** 13, 2]],
                      [[1, 2], [3, 3 * 10 ** 9]]):
            with self.subTest(table=table):
                ctx = R.make_context(table=table, declared_independent=True)
                d = R.route("fisher_exact", ctx)
                self.assertEqual((d.status, d.selected), ("blocked", None))
                self.assertTrue(any("is computed here for at most 2,147,483,647" in n for n in d.notes), d.notes)
                self.assertIsNone(run(d, ctx))
                json.dumps(d.to_dict(), allow_nan=False)
                # A sparse table of that size is not sent to the exact test either: the chi-square
                # test stops with its own advice. One that is not sparse has its chi-square test.
                chi = R.route("chi_square", ctx)
                (a, b), (c, e) = table
                smallest_expected = min(a + b, c + e) * min(a + c, b + e) / (a + b + c + e)
                if smallest_expected < 5:
                    self.assertEqual((chi.status, chi.selected), ("blocked", None))
                    self.assertTrue(any("Smallest expected count" in n for n in chi.notes), chi.notes)
                    sparse += 1
                else:
                    self.assertEqual(chi.selected, "chi_square_independence")
                    self.assertTrue(0.0 <= run(chi, ctx).p_value <= 1.0)
        self.assertEqual(sparse, 3)

    def test_a_large_table_that_is_not_sparse_still_has_its_chi_square_test(self):
        ctx = R.make_context(table=[[3 * 10 ** 9, 2 * 10 ** 9], [10 ** 9, 4 * 10 ** 9]], declared_independent=True)
        d = R.route("chi_square", ctx)
        self.assertEqual(d.selected, "chi_square_independence")
        self.assertTrue(0.0 <= run(d, ctx).p_value <= 1.0)

    def test_at_the_limit_and_below_it_the_p_value_is_the_exact_one(self):
        for table in ([[500, 4], [6, self.LIMIT - 510]], [[25, 30], [35, self.LIMIT - 90]], [[8, 1], [2, 7]],
                      [[3, 9], [11, 2]], [[1500, 2], [5, 10 ** 8]], [[9, 0], [3, 6]]):
            with self.subTest(table=table):
                self.assertLessEqual(sum(map(sum, table)), self.LIMIT)
                ctx = R.make_context(table=table, declared_independent=True)
                d = R.route("fisher_exact", ctx)
                self.assertEqual(d.selected, "fisher_exact", d.notes)
                result = run(d, ctx)
                expected = fisher_by_exact_arithmetic(table)
                self.assertLess(abs(result.p_value - expected), 1e-6 * expected + 1e-300)
                self.assertGreaterEqual(result.statistic, 0.0)       # an odds ratio is never negative

    def test_the_check_and_the_endpoints_stop_it_too(self):
        table = [[self.LIMIT - 4, 1], [2, 3]]
        report = GuardianCore().check({"table": table}, "fisher_exact", declared_independent=True)
        self.assertEqual((report.status, report.can_proceed), ("blocked", False))
        self.assertIn("is computed here for at most 2,147,483,647", report.notes[0])
        response = Client().post("/api/v1/autonomous/cascade/", json.dumps(
            {"test": "fisher_exact", "data": {"table": table}, "declared_independent": True}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertIsNone(response.json()["result"])
        self.assertEqual(response.json()["guardian_report"]["status"], "blocked")


class TheSignedRankTestRunsOnTheNonZeroDifferencesTest(SimpleTestCase):
    def setUp(self):
        self.before = np.arange(1.0, 15.0)
        self.after = self.before + np.array([0.0] * 9 + [1.0, 2.0, 3.0, 4.0, 5.0])

    def test_nine_zeros_and_five_positive_differences(self):
        out = ENGINE.execute_with_cascade([self.after, self.before], "wilcoxon_signed_rank", matched=True,
                                          outcome_type="continuous")
        self.assertEqual(out.result.p_value, 0.0625)             # 2 / 2 ** 5: the exact value, and the floor
        self.assertEqual(out.result.p_value, R.min_attainable_p_signed_rank(5))
        self.assertEqual(out.result.additional["non_zero_differences"], 5)
        self.assertEqual(out.result.additional["n_zero_diffs"], 9)
        self.assertEqual(out.result.additional["n_pairs"], 5)
        self.assertEqual(out.guardian_report["status"], "caveats")       # the caveat: it cannot reject at 0.05
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(out.result.p_value, float(stats.wilcoxon((self.after - self.before)[9:]).pvalue))

    def test_it_is_scipy_on_the_non_zero_differences_and_never_below_its_floor(self):
        rng = np.random.default_rng(7)
        checked = 0
        for _ in range(40):
            n = int(rng.integers(6, 30))
            magnitudes = rng.permutation(np.arange(1.0, n + 1.0))            # no ties among the differences
            differences = magnitudes * rng.choice([-1.0, 1.0], n) * (rng.random(n) > 0.35)
            if np.count_nonzero(differences) < 2:
                continue
            base = np.round(rng.normal(50, 10, n), 1)
            d, ctx = decide("wilcoxon_signed_rank", [base + differences, base], matched=True)
            result = run(d, ctx)
            nonzero = differences[differences != 0]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                expected = stats.wilcoxon(nonzero)
            self.assertEqual(result.p_value, float(expected.pvalue))
            self.assertEqual(result.statistic, float(expected.statistic))
            self.assertEqual(result.additional["non_zero_differences"], int(nonzero.size))
            self.assertGreaterEqual(result.p_value, R.min_attainable_p_signed_rank(int(nonzero.size)))
            checked += 1
        self.assertGreater(checked, 30)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class AResultIsStrictJsonTest(SimpleTestCase):
    ZERO_CELL = [[9, 0], [3, 6]]

    def test_an_infinite_odds_ratio_is_null_with_the_reason(self):
        out = ENGINE.execute_with_cascade({"table": self.ZERO_CELL}, "fisher_exact", declared_independent=True)
        self.assertEqual(out.result.statistic, math.inf)
        written = out.result.to_dict()
        self.assertEqual((written["statistic"], written["effect_size"]), (None, None))
        self.assertEqual(written["statistic_note"], "infinite: a cell of the table is zero")
        self.assertAlmostEqual(written["p_value"], fisher_by_exact_arithmetic(self.ZERO_CELL), places=12)
        json.dumps(written, allow_nan=False)

    def test_a_finite_result_is_written_as_it_is(self):
        result = EngineResult(test_name="t", statistic=2.5, p_value=0.02, effect_size=0.8, effect_size_name="d",
                              degrees_of_freedom=11.0, additional={"k": 1})
        self.assertEqual(result.to_dict(), {
            "test_name": "t", "statistic": 2.5, "statistic_note": "", "p_value": 0.02, "effect_size": 0.8,
            "effect_size_name": "d", "degrees_of_freedom": 11.0, "additional": {"k": 1}})
        without = EngineResult(test_name="t", statistic=float("nan"), p_value=0.5).to_dict()
        self.assertEqual((without["statistic"], without["statistic_note"], without["effect_size"],
                          without["degrees_of_freedom"]), (None, "not a finite number", None, None))

    def test_every_procedure_the_engine_runs_writes_strict_json(self):
        rng = np.random.default_rng(3)
        a, b, c = (np.round(rng.normal(m, 1.0, 14), 2) for m in (5.0, 5.6, 6.1))
        table = [[12, 5], [3, 14]]
        ran = set()
        for key, spec in R.REGISTRY.items():
            if ENGINE._get_executor(key) is None:
                continue
            if spec.family == "contingency":
                d, ctx = decide(key, table=table)
            elif spec.family in ("matched", "blocked"):
                d, ctx = decide(key, [a, b, c] if spec.family == "blocked" else [a, b], matched=True)
            elif key == "one_sample_t":
                d, ctx = decide(key, [a])
            else:
                d, ctx = decide(key, [a, b, c] if spec.family == "k_independent" else [a, b])
            result = run(d, ctx)
            if result is None:
                continue
            written = result.to_dict()
            json.dumps(written, allow_nan=False)
            self.assertEqual(written["statistic_note"], "", key)
            self.assertIsNotNone(written["statistic"], key)
            ran.add(key)
        self.assertGreaterEqual(len(ran), 15, sorted(ran))

    def test_the_engine_s_endpoint_answers_for_a_table_with_a_zero_cell(self):
        for requested in ("fisher_exact", "chi_square"):       # the sparse chi-square request is sent to the exact test
            with self.subTest(requested=requested):
                response = Client().post("/api/v1/autonomous/cascade/", json.dumps(
                    {"test": requested, "data": {"table": self.ZERO_CELL}, "declared_independent": True}),
                    content_type="application/json")
                self.assertEqual(response.status_code, 200, response.content[:300])      # it was a server error
                result = response.json()["result"]
                self.assertEqual(response.json()["final_test"], "fisher_exact")
                self.assertEqual((result["statistic"], result["effect_size"]), (None, None))
                self.assertEqual(result["statistic_note"], "infinite: a cell of the table is zero")
                self.assertAlmostEqual(result["p_value"], 0.009049773755656111, places=12)

    def test_the_question_handler_writes_the_same_result_and_a_sentence_for_it(self):
        frame = pd.DataFrame({"treatment": ["drug"] * 9 + ["placebo"] * 9,
                              "outcome": ["improved"] * 12 + ["not improved"] * 6})
        answer = AutonomousQueryHandler().handle_query("Is treatment associated with outcome?", frame)
        result = answer.cascade_result["result"]
        self.assertEqual(result, ENGINE.execute_with_cascade({"table": self.ZERO_CELL}, "fisher_exact").result.to_dict())
        self.assertIsNone(result["statistic"])
        self.assertEqual(answer.translation["summary"],
                         "There IS a significant association (the odds ratio is infinite: a cell of the table is zero).")
        json.dumps([answer.cascade_result, answer.translation], allow_nan=False)

    def test_the_sentence_for_fisher_s_exact_test(self):
        translator = PlainLanguageTranslator()
        finite = {"p_value": 0.01, "effect_size": 6.4, "statistic": 6.4, "statistic_note": ""}
        self.assertEqual(translator.translate("fisher_exact", finite, "plain_english", 0.05)["summary"],
                         "There IS a significant association (odds ratio = 6.40).")
        self.assertEqual(translator.translate("fisher_exact", finite, "researcher", 0.05)["summary"],
                         "Fisher's exact test: OR = 6.400, p = 0.0100")
        infinite = {"p_value": 0.01, "effect_size": None, "statistic": None,
                    "statistic_note": "infinite: a cell of the table is zero"}
        self.assertEqual(translator.translate("fisher_exact", infinite, "researcher", 0.05)["summary"],
                         "Fisher's exact test: OR not finite, p = 0.0100")
        self.assertEqual(translator.translate("fisher_exact", infinite, "researcher", 0.05)["effect_size_interpretation"],
                         {"category": "odds_ratio", "label": "OR not finite"})
        self.assertEqual(translator.translate("fisher_exact", dict(infinite, p_value=0.4), "plain_english", 0.05)["summary"],
                         "There is NO significant association.")
