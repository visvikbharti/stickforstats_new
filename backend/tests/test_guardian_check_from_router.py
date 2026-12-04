"""The check behind /api/guardian/check/ answers from the router (v1.3.0).

Until this change the check ran its own loop over the validators, and the engine that runs the tests asked
the router. The two disagreed on the same request: the check stopped a test for a critical finding of a
distributional check and the engine did not; the check took one column sent as "t_test" for a one-sample
test; and an export built its own request. What is tested here:

  * one function reads a request for the check, for the engine and for the two exports;
  * a finding of a distributional check never stops a test, a reason of design does;
  * the report says where a matched declaration came from;
  * a validator that says "I could not assess this" is believed through the router too;
  * large samples do not end in an error.
"""

import math
from fractions import Fraction
from unittest import mock

import numpy as np
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.api_views import _result_marked_not_assessed
from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.guardian_core import (
    GuardianCore,
    GuardianInputError,
    HomoscedasticityValidator,
    NormalityValidator,
    SimilarShapesValidator,
    read_groups,
    read_table,
)
from core.guardian.outcomes import Reason, Status, outcome_from_legacy
from core.guardian.views import YES_NO_FIELDS, report_for_request
from core.manuscript.claim_extractor import StatisticalClaim
from core.manuscript.reanalysis_engine import verify_claim
from core.manuscript.verdicts import ClaimDataSpec, ClaimVerificationRequest
from core.services.cascade_engine import AutonomousCascadeEngine

DECLARED = {"declared_independent": True, "outcome_type": "continuous"}
CHECK, EXPORT_JSON, EXPORT_PDF = "/api/guardian/check/", "/api/guardian/export/json/", "/api/guardian/export/pdf/"


def _scores(n, shift=0.0, roll=0, scale=1.0):
    """As normal as n points can be; deterministic."""
    return np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) * scale + shift


class OneReaderTest(SimpleTestCase):
    """The check and the engine that runs the tests read a request with the same function."""

    def setUp(self):
        self.guardian, self.engine = GuardianCore(), AutonomousCascadeEngine()
        self.a, self.b, self.c = _scores(20), _scores(20, 0.3, 5, 4.0), _scores(20, 0.1, 9)

    def test_both_call_decide(self):
        with mock.patch.object(GuardianCore, "decide", autospec=True, side_effect=GuardianCore.decide) as decide:
            self.guardian.check([self.a, self.b], "welch_t", **DECLARED)
            self.engine.execute_with_cascade([self.a, self.b], "welch_t", **DECLARED)
        self.assertEqual(decide.call_count, 2)

    def test_the_same_request_gets_the_same_decision_from_both(self):
        skewed = np.exp(_scores(20, scale=2.0))
        requests = [
            ("student_t", [self.a, self.b], DECLARED),                       # a critical finding
            ("welch_t", [self.a, self.b], {}),                               # nothing declared
            ("t_test", [self.a], DECLARED),                                  # one column, two-sample name
            ("paired_t", [self.a, self.c], {}),                              # pairs nobody declared
            ("paired_t", [self.a, self.c], {"matched": True, "outcome_type": "continuous"}),
            ("pearson", [self.a, np.full(20, 3.0)], {"declared_independent": True}),   # a statistic that is not defined
            ("anova", [self.a, self.b, self.c], DECLARED),
            ("pearson", [skewed, skewed ** 2 + 0.01 * self.c], {"declared_independent": True}),
            ("chi_square", {"observed": [[3, 1], [1, 3]]}, {"declared_independent": True}),   # the exact test runs instead
            ("fisher_exact", {"observed": [[30, 10, 5], [10, 30, 5]]}, {"declared_independent": True}),
            ("welch_t", [self.a, self.b], {"outcome_type": "ordinal", "declared_independent": True}),
        ]
        statuses = set()
        for name, data, declared in requests:
            with self.subTest(name=name, declared=sorted(declared)):
                report = self.guardian.check(data, name, **declared)
                engine = self.engine.execute_with_cascade(data, name, **declared).guardian_report
                for field in ("status", "requested", "selected", "rerouted", "can_proceed", "assumptions_satisfied",
                              "confidence_score", "critical_findings", "assumptions_checked", "ruleset"):
                    self.assertEqual(getattr(report, field), engine[field], field)
                self.assertEqual([v.assumption for v in report.violations], [v["assumption"] for v in engine["violations"]])
                self.assertEqual(report.not_evaluable, engine["not_evaluable"])
                self.assertEqual(report.design, engine["design"])
                self.assertEqual(report.recommendations, engine["recommendations"])
                statuses.add(report.status)
        self.assertEqual(statuses, {"clear", "caveats", "unverified", "blocked"})     # every status occurred

    def test_the_readers_of_the_data(self):
        self.assertEqual([g.tolist() for g in read_groups({"a": [1, 2], "b": [3.5, 4]})], [[1.0, 2.0], [3.5, 4.0]])
        self.assertEqual([g.tolist() for g in read_groups([1, 2, 3])], [[1.0, 2.0, 3.0]])
        # What a number is, is said by the gate of the router, in its sentences. Nothing is parsed before it.
        text, true_or_false = "the data hold text, not numbers", "the data hold True and False, not numbers"
        for unreadable, sentence in (({"a": ["x", "y"]}, text), ([["1", "two"], [3, 4]], text), ({"a": ["1.5", "2.5"]}, text),
                                     (["1.5", "2.5"], text), ([[True, False], [3, 4]], true_or_false), ([1.5, True], true_or_false)):
            with self.assertRaisesRegex(GuardianInputError, sentence):
                read_groups(unreadable)
        self.assertEqual(np.isnan(read_groups([[1.5, None], [2.5, 3.5]])[0]).tolist(), [False, True])
        # A table that was sent as one comes back as it was sent, and the router reads it.
        table, built_from = read_table({"observed": [[1, 2], [3, 4]]})
        self.assertEqual((table, built_from), ([[1, 2], [3, 4]], None))
        self.assertEqual(R.make_context(table=table).table.tolist(), [[1.0, 2.0], [3.0, 4.0]])
        for unreadable in ([["1", "2"], ["3", "4"]], [[True, False], [True, True]]):
            table, built_from = read_table({"observed": unreadable})
            self.assertEqual((table, built_from), (unreadable, None))
            with self.assertRaisesRegex(GuardianInputError, "the table cannot be read as a rectangle of numbers"):
                R.make_context(table=table)
        table, built_from = read_table([["a", "a", "b", "b"], ["x", "y", "x", "x"]])
        self.assertEqual((table.tolist(), built_from), ([[1.0, 1.0], [2.0, 0.0]], 4))

    def test_a_yes_or_no_that_is_neither_is_refused(self):
        for name in ("matched", "declared_independent", "check_assumptions", "welch"):
            for value in ("true", "false", 1, 0, None, "yes"):
                with self.subTest(name=name, value=value):
                    with self.assertRaisesRegex(GuardianInputError, f"^{name} must be True or False$"):
                        self.guardian.check([self.a, self.b], "student_t", **{name: value})


class WhatStopsATestTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()
        self.a, self.wide = _scores(20), _scores(20, 0.3, 5, 4.0)

    def test_a_critical_finding_of_a_distributional_check_does_not(self):
        report = self.guardian.check([self.a, self.wide], "student_t", **DECLARED)
        self.assertEqual((report.status, report.can_proceed, report.selected), ("caveats", True, "independent_t"))
        self.assertEqual(report.critical_findings, ["variance_homogeneity"])
        self.assertTrue(report.notes[0].startswith("Critical: Variances differ"))
        self.assertEqual(report.recommendations[0]["test"], "welch_t_test")
        self.assertIsNotNone(report.effect_size_report)

    def test_a_reason_of_design_does(self):
        stopped = {
            "pairs nobody declared": (("paired_t", [self.a, self.wide]), {}, "Matching was not assessed"),
            "rows declared independent, paired test": (("paired_t", [self.a, self.wide]), {"declared_independent": True},
                                                       "The rows were declared independent"),
            "rows declared matched, independent-groups test": (("welch_t", [self.a, self.wide]), {"matched": True},
                                                               "The design was declared as matched"),
            "an ordinal outcome, a test of means": (("welch_t", [self.a, self.wide]),
                                                    {"declared_independent": True, "outcome_type": "ordinal"}, "ordinal"),
            "one column, a two-sample name": (("welch_t", [self.a]), DECLARED, "needs two groups"),
        }
        for label, ((name, data), declared, reason) in stopped.items():
            with self.subTest(label=label):
                report = self.guardian.check(data, name, **declared)
                self.assertEqual((report.status, report.selected, report.can_proceed), ("blocked", None, False))
                self.assertIn(reason, report.notes[0])
                self.assertIsNone(report.confidence_score)
                self.assertIsNone(report.effect_size_report)

    def test_a_stopped_request_names_the_test_that_fits_where_one_does(self):
        named = self.guardian.check([self.a, self.wide], "welch_t", matched=True, outcome_type="continuous")
        self.assertEqual(named.alternative_tests, ["paired_t"])
        ordinal = self.guardian.check([self.a, self.wide], "welch_t", declared_independent=True, outcome_type="ordinal")
        self.assertEqual(ordinal.alternative_tests, ["mann_whitney"])

    def test_a_statistic_that_is_not_defined_does(self):
        # a correlation with a variable that takes one value
        report = self.guardian.check([self.a, np.full(20, 3.0)], "pearson", declared_independent=True)
        self.assertEqual((report.status, report.selected), ("blocked", None))
        self.assertIn("Pearson correlation does not run", report.notes[0])
        self.assertIn("takes a single value", report.notes[0])
        # pairs whose differences are all the same: the two columns vary, so the request is read, and
        # the paired t-test is not defined on them
        constant = self.guardian.check([self.a, self.a + 2.5], "paired_t", matched=True, outcome_type="continuous")
        self.assertEqual((constant.status, constant.selected, constant.can_proceed), ("blocked", None, False))
        self.assertIn("Paired t-test does not run: every within-pair difference is identical", constant.notes[0])
        # the sign test is defined on the same request
        sign = self.guardian.check([self.a, self.a + 2.5], "sign_test", matched=True, outcome_type="continuous")
        self.assertEqual((sign.status, sign.selected, sign.can_proceed), ("clear", "sign_test", True))

    def test_the_strict_policy_stops_a_request_without_a_declaration_and_the_scoped_one_reports_it(self):
        scoped = self.guardian.check([self.a, self.wide], "welch_t")
        self.assertEqual((scoped.status, scoped.can_proceed), ("unverified", True))
        strict = GuardianCore()
        strict.policy = R.DEFAULT_POLICY
        stopped = strict.check([self.a, self.wide], "welch_t")
        self.assertEqual((stopped.status, stopped.can_proceed), ("blocked", False))
        self.assertIn("Independence was not assessed", stopped.notes[0])


class WhereADeclarationCameFromTest(SimpleTestCase):
    """A matched design is declared by the caller, or read from the test: the one the user chose, or the
    one a manuscript reports. The report says which, and never claims identifiers that nobody supplied."""

    def setUp(self):
        self.guardian = GuardianCore()
        self.before, self.after = _scores(20), _scores(20, 0.4, 3)

    def _basis(self, report):
        return [d["basis"] for d in report.design if d["assumption"] == "matching_complete"]

    def test_declared_by_the_caller(self):
        report = self.guardian.check([self.before, self.after], "paired_t", matched=True)
        self.assertEqual(self._basis(report), ["declared"])
        self.assertEqual(report.design[0]["message"], "Matching was declared by the user; it was not verified.")

    def test_read_from_the_test_that_was_requested(self):
        for design in ("paired", "repeated_measures", "dependent"):
            report = self.guardian.check([self.before, self.after], "t_test", design=design)
            self.assertEqual(report.procedure, "paired_t")
            self.assertEqual(self._basis(report), ["declared, read from the requested test, not verified"])
            self.assertIn("read from the requested test", report.design[0]["message"])
            self.assertNotIn("declared by the user", report.design[0]["message"])

    def test_identifiers_settle_it_themselves(self):
        ids = [[f"s{i}" for i in range(20)]] * 2
        report = self.guardian.check([self.before, self.after], "t_test", design="paired", unit_ids=ids)
        self.assertEqual(self._basis(report), ["identifiers"])

    def test_identifiers_given_with_a_paired_design_decide_the_pairing(self):
        # The same subjects, listed in another order in the second column. The identifiers pair
        # them. The name of the design is not read as a second statement that the rows line up,
        # which would stop this request.
        ids = [f"s{i}" for i in range(20)]
        report = self.guardian.check([self.before, self.after], "t_test", design="paired", unit_ids=[ids, ids[::-1]])
        self.assertEqual(self._basis(report), ["identifiers"])
        self.assertNotEqual(report.status, "blocked")
        self.assertEqual(report.selected, "paired_t")
        self.assertIn("20 complete units", report.design[0]["message"])

    def test_identifiers_of_other_subjects_stop_a_paired_request_on_their_own_evidence(self):
        ids = [f"s{i}" for i in range(20)]
        others = [f"t{i}" for i in range(20)]
        report = self.guardian.check([self.before, self.after], "t_test", design="paired", unit_ids=[ids, others])
        self.assertEqual(report.status, "blocked")
        self.assertEqual(self._basis(report), ["identifiers"])
        self.assertIn("no unit appears in more than one group", report.design[0]["message"])

    def test_a_manuscript_check_says_that_it_read_the_design_from_the_reported_test(self):
        expected = stats.ttest_rel(self.before, self.after)
        claim = StatisticalClaim(location="Results", claim_id="C1", claim_type="t_statistic",
                                 statistic_value=round(float(expected.statistic), 2),
                                 statistic_raw=f"{expected.statistic:.2f}", p_value=0.01, test_name="paired t-test")
        spec = ClaimDataSpec(intended_test="paired_t", groups=[list(self.before), list(self.after)])
        verdict = verify_claim(ClaimVerificationRequest(claim=claim, data_spec=spec))
        self.assertEqual(verdict.recomputed_test, "paired_t")
        self.assertIn("design, matching complete: declared, read from the reported test, not verified", verdict.notes)
        self.assertFalse(any("identifiers" in note for note in verdict.notes))

    def test_the_policy_of_the_engine_reaches_the_router(self):
        # Two groups, nothing declared about the unit of analysis: stopped under the strict
        # policy, reported as not assessed under the scoped one.
        groups = [self.before, self.after]
        strict = AutonomousCascadeEngine(policy=R.DEFAULT_POLICY).execute_with_cascade(groups, "welch_t").guardian_report
        scoped = AutonomousCascadeEngine().execute_with_cascade(groups, "welch_t").guardian_report
        self.assertEqual((strict["status"], scoped["status"]), ("blocked", "unverified"))

    def test_the_engine_passes_the_source_on(self):
        report = AutonomousCascadeEngine().execute_with_cascade(
            [self.before, self.after], "paired_t", matched=True, matched_source="reported_test").guardian_report
        self.assertEqual([d["basis"] for d in report["design"] if d["assumption"] == "matching_complete"],
                         ["declared, read from the reported test, not verified"])

    def test_a_source_that_is_not_one_is_refused(self):
        with self.assertRaisesRegex(GuardianInputError, "matched_source must be one of"):
            self.guardian.check([self.before, self.after], "paired_t", matched=True, matched_source="the author")


class AValidatorThatCouldNotAssessIsBelievedTest(SimpleTestCase):
    """The validators answer {"not_evaluable": True, ...} when their input guard finds that the check
    cannot be computed. Through the router that answer was turned into a pass."""

    def setUp(self):
        self.x = np.arange(1.0, 13.0)
        self.y = 2.0 * self.x + _scores(12)

    def test_the_conversion_every_caller_uses(self):
        outcome = outcome_from_legacy("homoscedasticity", {
            "violated": False, "not_evaluable": True, "reason": "too_few_observations",
            "test_name": "Breusch-Pagan", "message": "n = 8 is below 10."})
        self.assertIs(outcome.status, Status.NOT_EVALUABLE)
        self.assertIs(outcome.reason, Reason.TOO_FEW_OBSERVATIONS)
        self.assertEqual(outcome.message, "n = 8 is below 10.")

    def test_every_bound_validator(self):
        answer = {"violated": False, "not_evaluable": True, "reason": "too_few_observations", "test_name": "the check",
                  "message": "could not be assessed"}
        bound = {"similar_shapes": SimilarShapesValidator, "homoscedasticity": HomoscedasticityValidator,
                 "residual_normality": NormalityValidator}
        # these, and the lag-1 check of rows in sequence, are the checks that are still validators
        self.assertEqual(set(bound) | {"serial_independence"}, set(R.EXTERNAL_DIAGNOSTICS))
        ctx = R.make_context([self.x, self.y], declared_independent=True)
        for diagnostic, validator in bound.items():
            with self.subTest(diagnostic=diagnostic):
                with mock.patch.object(validator, "validate", return_value=dict(answer)):
                    outcome = R.DIAGNOSTICS[diagnostic](ctx)
                self.assertIs(outcome.status, Status.NOT_EVALUABLE)
                self.assertIs(outcome.reason, Reason.TOO_FEW_OBSERVATIONS)

    def test_a_regression_on_eight_points_is_not_called_clear(self):
        # The residuals in an order that is no curve. The first eight of twelve normal scores in rising
        # order bend, and the check for linearity, an F test of a squared term, says so.
        y = 2.0 * self.x + _scores(12, roll=5)
        for run in ("check", "engine"):
            with self.subTest(through=run):
                if run == "check":
                    report = GuardianCore().check([self.x[:8], y[:8]], "linear_regression", declared_independent=True)
                    status, score, missing = report.status, report.confidence_score, report.not_evaluable
                    checked = report.assumptions_checked
                else:
                    result = AutonomousCascadeEngine().execute_with_cascade(
                        [self.x[:8], y[:8]], "linear_regression", declared_independent=True)
                    status, score, missing = result.guardian_report["status"], result.confidence_score, result.guardian_report["not_evaluable"]
                    checked = result.guardian_report["assumptions_checked"]
                    self.assertIsNone(result.assumptions_satisfied)
                self.assertEqual((status, score), ("unverified", None))
                self.assertEqual([(e["assumption"], e["reason"]) for e in missing], [("homoscedasticity", "too_few_observations")])
                self.assertNotIn("homoscedasticity", checked)
        # the eight points whose residuals bend: the curve is a warning, and the check that was not made is still named
        bent = GuardianCore().check([self.x[:8], self.y[:8]], "linear_regression", declared_independent=True)
        self.assertEqual((bent.status, [(v.assumption, v.severity) for v in bent.violations]), ("caveats", [("linearity", "warning")]))
        self.assertEqual([(e["assumption"], e["reason"]) for e in bent.not_evaluable], [("homoscedasticity", "too_few_observations")])

    def test_a_diagnostic_that_raises_is_not_a_pass_and_not_an_error_of_the_request(self):
        with mock.patch.dict(R.DIAGNOSTICS, {"outliers": mock.Mock(side_effect=ZeroDivisionError("division by zero"))}):
            report = GuardianCore().check([_scores(20), _scores(20, 0.3, 5)], "welch_t", **DECLARED)
        self.assertEqual([(e["assumption"], e["reason"]) for e in report.not_evaluable], [("outliers", "diagnostic_error")])
        self.assertIn("ZeroDivisionError", report.not_evaluable[0]["message"])
        self.assertEqual((report.status, report.confidence_score), ("unverified", None))
        # a rule of design that raises stops the test: it fails closed
        with mock.patch.dict(R.DIAGNOSTICS, {"unit_independence": mock.Mock(side_effect=RuntimeError("broken"))}):
            stopped = GuardianCore().check([_scores(20), _scores(20, 0.3, 5)], "welch_t", **DECLARED)
        self.assertEqual((stopped.status, stopped.selected), ("blocked", None))
        self.assertIn("RuntimeError: broken", stopped.notes[0])


class LargeSamplesTest(SimpleTestCase):
    """The smallest p-value an exact rank test can return is 2 / C(n1 + n2, n1), or 2 / 2 ** n. Divided as
    floating-point numbers this raised OverflowError past the range of a double, and the request with it: two
    groups of 515, or 1024 non-zero differences. It is a division of whole numbers."""

    def test_the_floor_is_the_exact_division(self):
        for n1 in range(1, 40):
            for n2 in range(1, 40):
                exact = Fraction(2, math.comb(n1 + n2, n1))
                self.assertEqual(R.min_attainable_p_mann_whitney(n1, n2), min(1.0, float(exact)))
        for n in range(1, 1024):
            self.assertEqual(R.min_attainable_p_signed_rank(n), min(1.0, float(Fraction(2, 2 ** n))))
        self.assertEqual(R.min_attainable_p_signed_rank(0), 1.0)

    def test_past_the_range_of_a_double_nothing_raises(self):
        with self.assertRaises(OverflowError):
            2.0 / math.comb(1030, 515)            # what the division of floating-point numbers does there
        self.assertEqual(R.min_attainable_p_mann_whitney(515, 515), float(Fraction(2, math.comb(1030, 515))))
        self.assertGreater(R.min_attainable_p_mann_whitney(515, 515), 0.0)
        self.assertLess(R.min_attainable_p_mann_whitney(515, 515), 1e-300)
        self.assertEqual(R.min_attainable_p_mann_whitney(5000, 5000), 0.0)
        self.assertGreater(R.min_attainable_p_signed_rank(1024), 0.0)
        self.assertLess(R.min_attainable_p_signed_rank(1024), 1e-300)
        self.assertEqual(R.min_attainable_p_signed_rank(5000), 0.0)

    def test_large_requests_get_a_decision_and_a_result(self):
        rng = np.random.default_rng(1)
        requests = [
            ("mann_whitney", [rng.normal(0, 1, 600), rng.normal(0.1, 1, 600)], {"declared_independent": True}),
            ("wilcoxon_signed_rank", [rng.normal(0, 1, 1100), rng.normal(0.1, 1, 1100)], {"matched": True}),
            ("sign_test", [rng.normal(0, 1, 1100), rng.normal(0.1, 1, 1100)], {"matched": True}),
            # Welch's test names the rank test only after trying it on the same data
            ("welch_t", [rng.lognormal(0, 1.5, 600), rng.lognormal(0.1, 1.5, 600)], DECLARED),
        ]
        engine = AutonomousCascadeEngine()
        for name, data, declared in requests:
            with self.subTest(name=name):
                report = GuardianCore().check(data, name, **declared)
                self.assertEqual(report.selected, P.resolve(name))
                self.assertNotIn("rank_resolution", [v.assumption for v in report.violations])
                result = engine.execute_with_cascade(data, name, **declared)
                self.assertTrue(math.isfinite(result.result.p_value))


@override_settings(RATE_LIMIT_ENABLED=False)
class TheEndpointsTest(SimpleTestCase):
    """POST /api/guardian/check/ and the two exports read a request with one function."""

    def setUp(self):
        self.client = Client()
        self.a, self.wide = _scores(20).tolist(), _scores(20, 0.3, 5, 4.0).tolist()

    def _post(self, url, body):
        return self.client.post(url, body, content_type="application/json", HTTP_X_FORWARDED_PROTO="https")

    def test_the_check_returns_what_the_router_decided(self):
        body = self._post(CHECK, {"data": [self.a, self.wide], "test_type": "student_t", **DECLARED}).json()
        self.assertEqual((body["status"], body["requested"], body["selected"], body["can_proceed"]),
                         ("caveats", "independent_t", "independent_t", True))
        self.assertEqual(body["critical_findings"], ["variance_homogeneity"])
        self.assertEqual(body["recommendations"][0]["test"], "welch_t_test")
        self.assertEqual(body["ruleset"], R.ruleset_hash(policy=R.SCOPED_POLICY))
        self.assertEqual(body["guardian_status"]["level"], "danger")
        self.assertTrue(body["guardian_status"]["message"].startswith("The test runs. A critical finding was reported for: variance_homogeneity."))

    def test_a_stopped_request_is_answered_200_with_the_reason(self):
        response = self._post(CHECK, {"data": [self.a], "test_type": "t_test", **DECLARED})
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertEqual((body["status"], body["selected"], body["can_proceed"]), ("blocked", None, False))
        self.assertEqual(body["alternative_tests"], ["one_sample_t"])
        self.assertEqual(body["guardian_status"]["message"], body["notes"][0])
        self.assertIn("needs two groups", body["notes"][0])

    def test_the_identifiers_of_a_request_are_read(self):
        # The same subjects in both columns. The identifiers say that the rows are matched; without
        # them, and with nothing declared, a paired test does not run.
        ids = [f"s{i}" for i in range(20)]
        request = {"data": [self.a, self.wide], "test_type": "paired_t"}
        with_ids = self._post(CHECK, {**request, "unit_ids": [ids, ids]}).json()
        self.assertEqual(with_ids["selected"], "paired_t")
        self.assertEqual([d["basis"] for d in with_ids["design"] if d["assumption"] == "matching_complete"], ["identifiers"])
        without = self._post(CHECK, request).json()
        self.assertEqual((without["status"], without["selected"]), ("blocked", None))

    def test_the_null_value_of_a_one_sample_test_is_read(self):
        shifted = (np.array(self.a) + 5.0).tolist()
        body = self._post(CHECK, {"data": [shifted], "test_type": "one_sample_t", "mu0": 5.0, "declared_independent": True}).json()
        self.assertEqual((body["status"], body["selected"]), ("clear", "one_sample_t"))
        refused = self._post(CHECK, {"data": [shifted], "test_type": "one_sample_t", "mu0": "five"})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("mu0", refused.json()["error"])

    def test_a_yes_or_no_field_is_read_strictly(self):
        self.assertEqual(YES_NO_FIELDS, ("matched", "declared_independent", "check_assumptions", "welch"))
        for name in YES_NO_FIELDS:
            for value in ("false", "true", 0, 1, "no", None):
                with self.subTest(name=name, value=value):
                    response = self._post(CHECK, {"data": [self.a, self.wide], "test_type": "student_t", name: value})
                    self.assertEqual(response.status_code, 400, response.content[:200])
                    self.assertEqual(response.json()["error"], f'"{name}" must be true or false.')

    def test_a_request_that_cannot_be_read_is_400_on_all_three(self):
        for url in (CHECK, EXPORT_JSON, EXPORT_PDF):
            for body in ({"test_type": "welch_t"}, {"data": [self.a, self.wide], "test_type": "not_a_test"},
                         {"data": [self.a, self.wide], "test_type": "t_test", "design": "crossover"},
                         {"data": [self.a, self.wide], "test_type": "welch_t", "matched": "yes"}):
                with self.subTest(url=url, body=sorted(body)):
                    self.assertEqual(self._post(url, body).status_code, 400)

    def test_an_export_is_the_decision_the_check_returned_for_the_same_request(self):
        # The exports read `data`, `test_type`, `alpha`, the order and the design, and nothing else:
        # an export of a Welch request, or of a declared design, was a different decision.
        bodies = [
            {"data": [self.a, self.wide], "test_type": "welch_t_test", **DECLARED},
            {"data": [self.a, self.wide], "test_type": "student_t", "welch": True, **DECLARED},
            {"data": [self.a, self.wide], "test_type": "paired_t", "matched": True, "outcome_type": "continuous"},
            {"data": [self.a, self.wide], "test_type": "t_test", "design": "paired"},
            {"data": [self.a], "test_type": "one_sample_t", "mu0": 0.2, "declared_independent": True},
            {"data": [self.a], "test_type": "t_test"},                                         # stopped
        ]
        for body in bodies:
            with self.subTest(test_type=body["test_type"], fields=sorted(body)):
                check = self._post(CHECK, body).json()
                exported = self._post(EXPORT_JSON, body)
                self.assertEqual(exported.status_code, 200, exported.content[:300])
                exported = exported.json()
                self.assertEqual(exported["test_information"]["procedure"], check["procedure"])
                self.assertEqual(exported["test_information"]["confidence_score"], check["confidence_score"])
                self.assertEqual(exported["validation_results"]["can_proceed"], check["can_proceed"])
                for field in ("status", "requested", "selected", "critical_findings", "recommendations", "notes", "design", "ruleset"):
                    self.assertEqual(exported["decision"][field], check[field], field)
                self.assertEqual(exported["decision"]["summary"], check["guardian_status"]["message"])
                self.assertEqual([v["assumption"] for v in exported["violations"]], [v["assumption"] for v in check["violations"]])
                self.assertEqual(exported["test_information"]["assumptions_checked"], check["assumptions_checked"])
                pdf = self._post(EXPORT_PDF, body)
                self.assertEqual(pdf.status_code, 200)
                self.assertEqual(pdf["Content-Type"], "application/pdf")

    def test_all_three_views_call_the_same_reader(self):
        body = {"data": [self.a, self.wide], "test_type": "welch_t"}
        with mock.patch("core.guardian.views.report_for_request", side_effect=report_for_request) as reader:
            for url in (CHECK, EXPORT_JSON, EXPORT_PDF):
                self.assertEqual(self._post(url, body).status_code, 200)
        self.assertEqual(reader.call_count, 3)

    def test_the_health_check_sends_a_request_that_runs(self):
        with mock.patch.object(GuardianCore, "check", autospec=True, side_effect=GuardianCore.check) as check:
            response = self.client.get("/api/guardian/health/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(response.json()["status"], "operational")
        (_, data, name), declared = check.call_args.args, check.call_args.kwargs
        self.assertEqual((name, len(data), declared["declared_independent"]), ("welch_t", 2, True))

    def test_the_health_check_fails_when_its_request_is_stopped(self):
        blocked = GuardianCore().check([self.a], "welch_t", **DECLARED)
        with mock.patch.object(GuardianCore, "check", return_value=blocked):
            response = self.client.get("/api/guardian/health/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 503)
        self.assertIn("did not run", response.json()["message"])


class TheExportsSayWhatTheCheckSaidTest(SimpleTestCase):
    """The PDF printed "VALIDATION PASSED" and "APPROVED TO PROCEED ... no critical violations ... with
    confidence" whenever `can_proceed` was true, and "ANALYSIS BLOCKED ... critical violations" whenever it
    was false. `can_proceed` now means that the requested test runs, so both texts had become false."""

    GONE = ("VALIDATION PASSED", "VALIDATION FAILED", "APPROVED TO PROCEED", "ANALYSIS BLOCKED", "with confidence",
            "DO NOT proceed", "was used due to", "(Shapiro-Wilk p < 0.05)", "Decision: PROCEED", "Decision: BLOCKED")

    @staticmethod
    def _text(report):
        import io

        from PyPDF2 import PdfReader

        from core.guardian.report_generator import GuardianReportGenerator

        pdf = GuardianReportGenerator().generate_pdf(report)
        return " ".join("".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages).split())

    def _reports(self):
        guardian, a, wide = GuardianCore(), _scores(20), _scores(20, 0.3, 5, 4.0)
        skewed = np.exp(_scores(20, scale=2.0))
        return {
            "a critical finding": guardian.check([a, wide], "student_t", **DECLARED),
            "clear": guardian.check([a, _scores(20, 0.4, 3)], "welch_t", **DECLARED),
            "nothing declared": guardian.check([a, _scores(20, 0.4, 3)], "welch_t"),
            "stopped": guardian.check([a], "welch_t", **DECLARED),
            "another test runs": guardian.check({"observed": [[3, 1], [1, 3]]}, "chi_square", declared_independent=True),
            "a test is named": guardian.check([skewed, _scores(20, 0.3, 5)], "welch_t", **DECLARED),
        }

    def test_the_pdf_prints_the_sentence_of_the_decision_and_none_of_the_old_ones(self):
        for label, report in self._reports().items():
            with self.subTest(report=label):
                text = self._text(report)
                self.assertIn(" ".join(report.verdict()["message"].split()), text)
                for gone in self.GONE:
                    self.assertNotIn(gone, text)

    def test_a_critical_finding_is_not_called_approved_and_a_design_stop_is_not_called_a_violation(self):
        reports = self._reports()
        critical = self._text(reports["a critical finding"])
        self.assertIn("The test runs. A critical finding was reported for: variance_homogeneity.", critical)
        self.assertIn("Named: welch_t_test.", critical)
        stopped = self._text(reports["stopped"])
        self.assertIn("Welch's t-test does not run: This test needs two groups", stopped)
        self.assertIn("Critical violations: 0", stopped)

    def test_the_levels(self):
        levels = {label: report.verdict()["level"] for label, report in self._reports().items()}
        self.assertEqual(levels, {"a critical finding": "danger", "clear": "success", "nothing declared": "info",
                                  "stopped": "danger", "another test runs": "warning", "a test is named": "danger"})

    def test_a_report_without_a_decision_has_no_sentence_and_is_not_printed(self):
        import dataclasses

        from core.guardian.report_generator import GuardianReportGenerator

        report = dataclasses.replace(self._reports()["clear"], status=None, ruleset=None)
        with self.assertRaisesRegex(ValueError, "without a decision of the router"):
            report.verdict()
        with self.assertRaisesRegex(ValueError, "without a ruleset"):
            GuardianReportGenerator().generate_pdf(dataclasses.replace(self._reports()["clear"], ruleset=None))
        with self.assertRaises(ValueError):
            GuardianReportGenerator().generate_json(report)


class TheWrappedServiceAsksAboutTheTestItComputesTest(SimpleTestCase):
    """GuardianStatisticalTestService asked the check about "t_test" whatever it computed. The procedure in
    the report is now the test that produced the statistic."""

    def setUp(self):
        import pandas as pd

        from core.services.analytics.statistical.statistical_tests import GuardianStatisticalTestService

        self.service = GuardianStatisticalTestService()
        self.a, self.b = _scores(20), _scores(14, 0.6, 3, 2.0)
        self.long = pd.DataFrame({"y": np.concatenate([self.a, self.b]), "g": ["a"] * 20 + ["b"] * 14})
        self.wide = pd.DataFrame({"before": self.a, "after": _scores(20, 0.4, 3)})

    def test_each_kind_of_t_test(self):
        student, welch = stats.ttest_ind(self.a, self.b, equal_var=True), stats.ttest_ind(self.a, self.b, equal_var=False)
        paired, one = stats.ttest_rel(self.wide["before"], self.wide["after"]), stats.ttest_1samp(self.a, 0.3)
        cases = [
            ("independent", self.long, {"variable": "y", "group": "g"}, {}, "independent_t", student.pvalue),
            ("independent", self.long, {"variable": "y", "group": "g"}, {"equal_var": False}, "welch_t", welch.pvalue),
            ("paired", self.wide, {"variable1": "before", "variable2": "after"}, {}, "paired_t", paired.pvalue),
            ("one_sample", self.long.iloc[:20], {"variable": "y"}, {"mu": 0.3}, "one_sample_t", one.pvalue),
        ]
        for kind, data, variables, options, procedure, p_value in cases:
            with self.subTest(kind=kind, options=options):
                result = self.service.run_t_test_guarded(data, kind, variables, **options)
                self.assertEqual(result.guardian_report["procedure"], procedure)
                self.assertEqual(result.guardian_report["selected"], procedure)
                self.assertAlmostEqual(float(result.statistical_results["p_value"]), p_value, places=10)
        self.assertGreater(abs(student.pvalue - welch.pvalue), 1e-4)     # the two can be told apart on these data

    def test_the_paired_design_is_read_from_the_test_that_was_chosen(self):
        result = self.service.run_t_test_guarded(self.wide, "paired", {"variable1": "before", "variable2": "after"})
        self.assertEqual([d["basis"] for d in result.guardian_report["design"] if d["assumption"] == "matching_complete"],
                         ["declared, read from the requested test, not verified"])


@override_settings(RATE_LIMIT_ENABLED=False)
class ADiagnosticOnlyRequestTest(SimpleTestCase):
    """A page that wants to know whether one column looks normal asks for that check. It sent the column
    to /api/guardian/check/ as a "t_test", which is now a request for Welch's test on one column and is
    stopped. The answer here names no test, makes no decision and has no score."""

    URL = "/api/guardian/validate/normality/"

    def _post(self, data, **extra):
        return Client().post(self.URL, {"data": data, **extra}, content_type="application/json", HTTP_X_FORWARDED_PROTO="https")

    def test_the_answer_is_the_typed_outcome_and_nothing_else(self):
        body = self._post(_scores(20).tolist()).json()
        self.assertEqual(sorted(body), ["assessed", "assumption", "is_normal", "message", "missing_removed", "n", "p_value",
                                        "reason", "severity", "statistic", "status", "test_name"])
        self.assertEqual((body["status"], body["is_normal"], body["assessed"], body["n"]), ("satisfied", True, True, 20))
        # it names no test and gives no advice: the check of a column is a finding, and nothing follows from it here
        for absent in ("procedure", "selected", "can_proceed", "confidence_score", "alternative_tests", "recommendations", "recommendation"):
            self.assertNotIn(absent, body)

    def test_a_skewed_column_is_violated_with_the_statistic_of_the_test(self):
        column = np.exp(_scores(20, scale=2.0))
        body = self._post(column.tolist()).json()
        w, p = stats.shapiro(column)
        self.assertEqual((body["status"], body["is_normal"]), ("violated", False))
        self.assertAlmostEqual(body["statistic"], float(w), places=12)
        self.assertAlmostEqual(body["p_value"], float(p), places=15)
        self.assertIn("Normality rejected in the column", body["message"])

    def test_what_cannot_be_assessed_is_an_answer_not_an_error_and_not_a_pass(self):
        cases = {"zero_variance": [4.0] * 8, "too_few_observations": [1.0, 2.0], "heavily_tied": [0.0] * 14 + [5.0]}
        for reason, column in cases.items():
            with self.subTest(reason=reason):
                response = self._post(column)
                self.assertEqual(response.status_code, 200, response.content[:300])
                body = response.json()
                self.assertEqual((body["status"], body["reason"], body["is_normal"], body["assessed"]),
                                 ("not_evaluable", reason, None, False))
                self.assertIsNone(body["p_value"])

    def test_missing_values_are_left_out_and_counted(self):
        body = self._post(_scores(12).tolist() + [None, None]).json()
        self.assertEqual((body["n"], body["missing_removed"], body["status"]), (12, 2, "satisfied"))

    def test_a_request_that_cannot_be_read_is_400(self):
        column = _scores(12).tolist()
        for data, extra in (([], {}), (["a", "b", "c"], {}), ([column, column], {}), ({"a": column, "b": column}, {}),
                            (column, {"alpha": 5}), (column, {"alpha": "0.05"}), (column, {"alpha": True})):
            with self.subTest(data=str(data)[:20], extra=extra):
                response = self._post(data, **extra)
                self.assertEqual(response.status_code, 400, response.content[:200])
                self.assertIn("error", response.json())

    def test_the_same_column_sent_to_the_check_as_a_t_test_is_stopped(self):
        body = Client().post(CHECK, {"data": {"data": _scores(20).tolist()}, "test_type": "t_test"},
                             content_type="application/json", HTTP_X_FORWARDED_PROTO="https").json()
        self.assertEqual((body["status"], body["alternative_tests"]), ("blocked", ["one_sample_t"]))


class OtherResponsesTest(SimpleTestCase):
    def test_the_helper_of_the_other_endpoints_takes_no_procedure_of_the_registry(self):
        # It attached a report to a statistic that was already computed, and `expert_mode` could
        # override that report. A procedure's check runs before its statistic; the helper now marks
        # analyses outside the registry and refuses the others, in any mode.
        with self.assertRaisesRegex(RuntimeError, "is a procedure of the Guardian registry"):
            _result_marked_not_assessed({"statistic": 1.0}, [_scores(20)], "welch_t", expert_mode=True)
