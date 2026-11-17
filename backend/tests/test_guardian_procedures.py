"""
One registry of procedures: each test is checked against its own assumptions.

Until v1.3.0 four tables had to agree by hand (the engine's requirement table and its table of
alternatives, and two tables of the cascade engine), and a test could borrow another test's list:

* Welch's t-test was checked for equal variances, the assumption it exists to do without, and a
  cascade that reached it for that reason moved on to a rank test.
* Spearman's and Kendall's correlations were checked for normality and linearity.
* Fisher's exact test was checked against the expected-count rule of the chi-square approximation.
* The Wilcoxon signed-rank test was checked against the Mann-Whitney list, on the two raw columns.
* A paired t-test that came through the cascade engine was checked as two independent groups.

The registry is core/guardian/procedures.py. These tests run the real engine on real data; the
only replaced part is one validator's result where a test needs a violation the data cannot give.
"""
from dataclasses import replace
from unittest import mock

import numpy as np
from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate
from scipy import stats

from core.api_views import _create_guardian_enriched_response
from core.guardian import procedures as P
from core.guardian.guardian_core import GuardianCore, OutlierDetector, UnknownTestTypeError
from core.guardian.report_generator import GuardianReportGenerator
from core.guardian.service_integration import GuardianServiceWrapper, resolve_test_type
from core.guardian.views import GuardianCheckView, GuardianTestRequirementsView
from core.services.cascade_engine import AutonomousCascadeEngine

# Every test_type string v1.2.0 accepted.
V120_NAMES = """
    anova anova_one_way bayesian_anova bayesian_correlation bayesian_t_test chi2 chi2_contingency chi_square
    chi_square_goodness_of_fit chi_square_independence chi_squared chisquare correlation correlation_pearson
    cox_regression did difference_in_differences factor_analysis factorial_anova fisher_exact fisher_exact_test
    fishers_exact hlm independent independent_samples_t_test independent_t independent_t_test iv kendall
    kendall_correlation kendall_tau kruskal kruskal_wallis kruskal_wallis_h kruskalwallis linear_regression lmm
    mann_whitney mann_whitney_u mann_whitney_wilcoxon mannwhitney manova mediation mixed_model multilevel
    multiple_linear_regression multiple_regression ols ols_regression one_sample one_sample_t one_sample_t_test
    one_sample_ttest one_way one_way_anova oneway_anova paired paired_samples_t_test paired_t paired_t_test
    paired_ttest pca pearson pearson_correlation pearson_r propensity_score psm regression repeated_measures
    repeated_measures_anova rm_anova simple_linear_regression spearman spearman_correlation spearman_rho
    student_t student_t_test students_t students_t_test survival t t_test t_tests ttest two_sample two_sample_t
    two_sample_t_test two_way two_way_anova twoway_anova welch welch_t welch_t_test welchs_t_test wilcoxon
    wilcoxon_rank_sum wilcoxon_signed_rank
""".split()


def _scores(n, shift=0.0, roll=0, scale=1.0):
    """As normal as n points can be; deterministic."""
    return np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) * scale + shift


def _with(key, **changes):
    broken = dict(P.REGISTRY)
    broken[key] = replace(broken[key], **changes)
    return broken


def _with_extra(key, extra):
    return _with(key, assumptions=P.REGISTRY[key].assumptions + (extra,))


def _with_action(key, name, on_violation):
    return _with(key, assumptions=tuple(
        replace(a, on_violation=on_violation) if a.name == name else a for a in P.REGISTRY[key].assumptions))


class RegistryRulesTest(SimpleTestCase):
    """validate_registry() runs at import. Each rule refuses a wiring that has shipped."""

    def test_the_v1_2_0_welch_mapping_is_rejected(self):
        # Student's t-test names Welch's when the variances differ. If Welch's test itself
        # depended on equal variances, as it did, the registry does not load.
        with self.assertRaisesRegex(RuntimeError, "depends on the same diagnostic"):
            P.validate_registry(_with_action("welch_t", "equal_variance", "warn"))

    def test_no_named_alternative_depends_on_the_assumption_that_failed(self):
        for spec in P.REGISTRY.values():
            for a in spec.assumptions:
                if a.alternative is None or a.diagnostic is None:
                    continue
                target = P.REGISTRY[a.alternative]
                clash = [t.name for t in target.assumptions if t.diagnostic == a.diagnostic and t.on_violation != "inform"]
                self.assertEqual(clash, [], f"{spec.key} -> {target.key} depends on {a.diagnostic} again")

    def test_no_procedure_borrows_the_list_of_another(self):
        def diagnostics(key):
            return {a.diagnostic for a in P.REGISTRY[key].assumptions}

        self.assertNotIn("normality_per_group", diagnostics("spearman") | diagnostics("kendall"))
        self.assertNotIn("linearity", diagnostics("spearman") | diagnostics("kendall"))
        self.assertNotIn("expected_frequencies", diagnostics("fisher_exact"))
        self.assertTrue(diagnostics("paired_t").isdisjoint({"normality_per_group", "equal_variance"}))
        self.assertTrue(diagnostics("wilcoxon_signed_rank").isdisjoint({"similar_shapes", "equal_variance"}))

    def test_no_computed_or_declared_assumption_replaces_the_test(self):
        reroutes = []
        for spec in P.REGISTRY.values():
            for a in spec.assumptions:
                if a.on_violation == "reroute":
                    self.assertEqual(a.kind, "structural", f"{spec.key}.{a.name}")
                    self.assertIn(a.diagnostic, P.APPROXIMATION_EXITS)
                    reroutes.append((spec.key, a.alternative))
        # One substitution in the whole registry: an exact computation of the same hypothesis.
        self.assertEqual(reroutes, [("chi_square_independence", "fisher_exact")])
        self.assertEqual(P.REGISTRY["chi_square_independence"].estimand, P.REGISTRY["fisher_exact"].estimand)
        with self.assertRaisesRegex(RuntimeError, "never reroute"):
            P.validate_registry(_with_action("welch_t", "normality", "reroute"))
        with self.assertRaisesRegex(RuntimeError, "declared and stops"):
            P.validate_registry(_with_action("welch_t", "unit_independence", "reroute"))
        with self.assertRaisesRegex(RuntimeError, "only a listed approximation exit may reroute"):
            P.validate_registry(_with_action("welch_t", "outcome_type", "reroute"))

    def test_bad_wiring_is_refused(self):
        cases = [
            ("does not exist", _with_extra("welch_t", P.AssumptionSpec("made_up", "no_such_check", "diagnosed", "warn"))),
            ("cannot name an alternative", _with_extra("welch_t", P.AssumptionSpec(
                "made_up", "equal_variance", "structural", "stop", "mann_whitney_u"))),
            ("no executor", _with_extra("pearson", P.AssumptionSpec(
                "made_up", "homoscedasticity", "diagnosed", "warn", "linear_regression"))),
            ("names both", _with("kendall", aliases=("spearman",))),
            # a design counterpart keeps the kind of comparison: means with means, ranks with ranks
            ("compares ranks", _with("welch_anova", blocked_counterpart="friedman")),
            ("compares ranks", _with("paired_t", independent_counterpart="mann_whitney_u")),
            ("not a usable procedure", _with("friedman", independent_counterpart="welch_t")),
            ("names a rank test", _with("mann_whitney_u", rank_counterpart="mann_whitney_u")),
            # an approximation exit keeps the hypothesis tested
            ("must keep the hypothesis tested", _with("fisher_exact", estimand="odds ratio")),
            ("unknown design family", _with("kendall", family="made_up")),
        ]
        for message, registry in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(RuntimeError, message):
                    P.validate_registry(registry)

    def test_a_form_for_another_number_of_groups_must_be_usable_and_of_the_same_kind(self):
        self.assertEqual(P.ONE_SAMPLE_FORM, {"welch_t": "one_sample_t", "independent_t": "one_sample_t",
                                             "mann_whitney_u": "wilcoxon_signed_rank"})
        self.assertEqual(P.TWO_CONDITION_FORM, {"repeated_measures_anova": "paired_t", "friedman": "wilcoxon_signed_rank"})
        broken = [(P.ONE_SAMPLE_FORM, {"welch_t": "wilcoxon_signed_rank"}),      # a test of means names a rank test
                  (P.ONE_SAMPLE_FORM, {"mann_whitney_u": "kruskal_wallis"}),      # not a one-sample or matched test
                  (P.ONE_SAMPLE_FORM, {"paired_t": "one_sample_t"}),              # paired_t is not a two-group test
                  (P.TWO_CONDITION_FORM, {"friedman": "paired_t"}),               # a rank test names a test of means
                  (P.TWO_CONDITION_FORM, {"repeated_measures_anova": "made_up"})]
        for table, change in broken:
            with mock.patch.dict(table, change):
                with self.assertRaisesRegex(RuntimeError, "not a usable form|no usable two-condition form|compares"):
                    P.validate_registry()

    def test_the_unit_of_analysis_is_listed_first_and_declared_assumptions_before_computed_ones(self):
        for order in ((2, 0, 1, 3, 4), (0, 2, 1, 3, 4)):
            moved = _with("welch_t", assumptions=tuple(P.REGISTRY["welch_t"].assumptions[i] for i in order))
            with self.assertRaisesRegex(RuntimeError, "listed first|listed before the others"):
                P.validate_registry(moved)
        for spec in P.REGISTRY.values():
            units = [a.name for a in spec.assumptions if a.name in P.UNIT_OF_ANALYSIS]
            self.assertEqual(len(units), 1, spec.key)

    def test_a_declared_assumption_needs_something_that_reads_the_declaration(self):
        for key in ("chi_square_independence", "pearson", "one_sample_t"):
            old = _with(key, assumptions=tuple(
                replace(a, diagnostic=None) if a.name == "independence" else a for a in P.REGISTRY[key].assumptions))
            with self.assertRaisesRegex(RuntimeError, "declared assumption needs a diagnostic"):
                P.validate_registry(old)


class WiringTest(SimpleTestCase):
    """What the engine evaluates today is stated name by name, and nothing is in neither list."""

    def test_every_diagnostic_is_evaluated_or_listed_as_not_evaluated(self):
        self.assertEqual(set(P.BOUND) | set(P.PENDING), set(P.active_diagnostics()))
        self.assertEqual(set(P.BOUND) & set(P.PENDING), set())

    def test_the_list_of_what_is_not_evaluated_yet_does_not_grow_unnoticed(self):
        self.assertEqual(sorted(P.PENDING), [
            "normality_of_block_residuals", "outcome_type", "outliers_of_residuals",
            "rank_resolution_paired", "rank_resolution_two_sample",
        ])
        self.assertEqual(sorted(P.HELD_BACK), ["repeated_measures_anova"])

    def test_a_diagnostic_in_neither_list_is_refused(self):
        without = {k: v for k, v in P.PENDING.items() if k != "outcome_type"}
        with mock.patch.object(P, "PENDING", without):
            with self.assertRaisesRegex(RuntimeError, "either evaluated"):
                P.validate_wiring()

    def test_a_diagnostic_in_both_lists_is_refused(self):
        with mock.patch.dict(P.PENDING, {"outliers": "also here"}):
            with self.assertRaisesRegex(RuntimeError, "both evaluated and not evaluated"):
                P.validate_wiring()

    def test_a_procedure_whose_own_check_cannot_run_is_held_back_and_only_such_a_one(self):
        with mock.patch.object(P, "HELD_BACK", {}):
            with self.assertRaisesRegex(RuntimeError, "repeated_measures_anova: held back = False"):
                P.validate_wiring()
        held = dict(P.HELD_BACK, welch_t=P.HELD_BACK["repeated_measures_anova"])
        with mock.patch.object(P, "HELD_BACK", held):
            with self.assertRaisesRegex(RuntimeError, "welch_t: held back = True"):
                P.validate_wiring()

    def test_an_api_name_resolves_to_its_procedure(self):
        for key, name in P.API_NAMES.items():
            self.assertEqual(P.resolve(name), key)
        with mock.patch.dict(P.API_NAMES, {"welch_t": "student"}):
            with self.assertRaises((RuntimeError, KeyError)):
                P.validate_wiring()

    def test_every_check_the_registry_asks_for_exists_in_the_engine(self):
        guardian = GuardianCore()
        asked_for = {guardian._REQUIREMENT_VALIDATOR.get(name, name) for name in P.BOUND.values()}
        self.assertLessEqual(asked_for, set(guardian.validators) | guardian._SPECIALLY_DISPATCHED_REQUIREMENTS)
        # one validator, one entry: a second name for a check does not add a validator
        self.assertLessEqual(set(guardian._REQUIREMENT_VALIDATOR.values()), set(guardian.validators))
        self.assertEqual(set(guardian._REQUIREMENT_VALIDATOR) & set(guardian.validators), set())

    def test_the_engine_reads_its_requirements_from_the_registry(self):
        guardian = GuardianCore()
        for key in list(P.REGISTRY) + list(P.UNREGISTERED):
            self.assertEqual(guardian.test_requirements[key], P.requirements(key), key)
        self.assertEqual(guardian.test_requirements["t_test"], P.requirements("independent_t"))
        self.assertEqual(guardian.test_requirements["anova"], P.requirements("one_way_anova"))


class NamesTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_every_name_v1_2_0_accepted_is_still_accepted(self):
        self.assertEqual(len(V120_NAMES), 97)
        targets = set(P.REGISTRY) | set(P.COLLAPSED) | set(P.UNREGISTERED)
        for name in V120_NAMES:
            self.assertIn(self.guardian._canonical_test_type(name), targets, name)

    def test_the_names_that_are_new(self):
        self.assertEqual(
            set(self.guardian.known_test_types()) - set(V120_NAMES),
            {"sign_test", "friedman", "welch_anova", "classic_anova", "within_subjects_anova"},
        )

    def test_an_unknown_name_is_still_refused(self):
        for name in ("variance_test", "logistic_regression", "t_test_", "", None):
            with self.assertRaises(UnknownTestTypeError):
                self.guardian._canonical_test_type(name)

    def test_the_alias_table_and_the_registry_do_not_overlap(self):
        registry_names = set(P.REGISTRY) | {alias for spec in P.REGISTRY.values() for alias in spec.aliases}
        self.assertEqual(set(self.guardian._TEST_TYPE_ALIASES) & registry_names, set())
        targets = set(P.REGISTRY) | set(P.COLLAPSED) | set(P.UNREGISTERED)
        self.assertLessEqual(set(self.guardian._TEST_TYPE_ALIASES.values()), targets)

    def test_names_that_used_to_borrow_a_list_resolve_to_their_own_procedure(self):
        expected = {
            "welch_t": "welch_t", "welch": "welch_t", "welch_t_test": "welch_t", "welchs_t_test": "welch_t",
            "spearman": "spearman", "spearman_rho": "spearman", "kendall_tau": "kendall",
            "fisher_exact": "fisher_exact", "fishers_exact": "fisher_exact",
            "wilcoxon_signed_rank": "wilcoxon_signed_rank", "paired_t_test": "paired_t",
            "mann_whitney": "mann_whitney_u", "chi_square": "chi_square_independence",
            "regression": "linear_regression",
        }
        for name, procedure in expected.items():
            self.assertEqual(self.guardian._canonical_test_type(name), procedure, name)

    def test_t_test_and_anova_take_their_procedure_from_the_design(self):
        a, b, c = _scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)
        cases = [
            (("t_test",), {}, [a, b], "independent_t"),
            (("t_test",), {}, [a], "one_sample_t"),
            (("student_t",), {}, [a], "one_sample_t"),
            (("t_test",), {"design": "paired"}, [a, b], "paired_t"),
            (("t_test",), {"welch": True}, [a, b], "welch_t"),
            (("paired_t",), {}, [a, b], "paired_t"),
            # an explicit design overrides the one the name states, as before
            (("paired_t",), {"design": "independent"}, [a, b], "independent_t"),
            (("welch_t",), {"design": "paired"}, [a, b], "paired_t"),
            (("anova",), {}, [a, b, c], "one_way_anova"),
            (("anova",), {"design": "repeated"}, [a, b, c], "repeated_measures_anova"),
            (("rm_anova",), {}, [a, b, c], "repeated_measures_anova"),
            (("welch_anova",), {}, [a, b, c], "welch_anova"),
            (("two_way_anova",), {}, [a, b, c], "two_way_anova"),
        ]
        for args, kwargs, data, procedure in cases:
            with self.subTest(args=args, kwargs=kwargs, groups=len(data)):
                self.assertEqual(self.guardian.check(data, *args, **kwargs).procedure, procedure)

    def test_the_service_layer_leaves_the_name_to_the_engine(self):
        for name in ("paired_t", "welch_t", "spearman_correlation", "wilcoxon_signed_rank"):
            self.assertEqual(resolve_test_type(name), name)
        self.assertEqual(resolve_test_type("Paired-T"), "paired_t")
        self.assertEqual(resolve_test_type("logistic_regression"), "regression")


class EachTestOwnsItsAssumptionsTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()
        self.narrow, self.wide = _scores(20), _scores(20, shift=0.3, roll=5, scale=4.0)

    def test_welch_is_never_judged_by_equal_variances(self):
        student = self.guardian.check([self.narrow, self.wide], "independent_t")
        self.assertEqual([(v.assumption, v.severity) for v in student.violations], [("variance_homogeneity", "critical")])
        self.assertFalse(student.can_proceed)
        self.assertEqual(student.alternative_tests, ["welch_t_test"])
        for name, kwargs in (("welch_t", {}), ("welch", {}), ("welch_t_test", {}), ("welchs_t_test", {}), ("t_test", {"welch": True})):
            with self.subTest(name=name):
                report = self.guardian.check([self.narrow, self.wide], name, **kwargs)
                self.assertEqual(report.procedure, "welch_t")
                self.assertEqual(report.violations, [])
                self.assertNotIn("variance_homogeneity", report.assumptions_checked)
                self.assertEqual([i["assumption"] for i in report.information], ["variance_homogeneity"])
                self.assertLess(report.information[0]["p_value"], 0.05)
                self.assertTrue(report.can_proceed)

    def test_welch_anova_reports_the_variances_as_information(self):
        report = self.guardian.check([self.narrow, self.wide, _scores(20, 0.1, 9)], "welch_anova")
        self.assertNotIn("variance_homogeneity", [v.assumption for v in report.violations])
        self.assertEqual([i["message"] for i in report.information], ["Welch's ANOVA does not assume equal variances"])
        classic = self.guardian.check([self.narrow, self.wide, _scores(20, 0.1, 9)], "one_way_anova")
        self.assertIn("variance_homogeneity", [v.assumption for v in classic.violations])
        self.assertIn("welch_anova", classic.alternative_tests)

    def test_a_rank_correlation_is_not_judged_by_pearsons_assumptions(self):
        x = np.exp(_scores(20, scale=2.0))           # monotone in the scores, far from normal
        y = np.exp(_scores(20, scale=2.0)) ** 2 + 0.01 * _scores(20, roll=7)
        pearson = self.guardian.check([x, y], "pearson")
        self.assertIn("normality", [v.assumption for v in pearson.violations])
        self.assertEqual(pearson.alternative_tests, ["spearman"])
        for name in ("spearman", "kendall", "spearman_correlation", "kendall_tau"):
            with self.subTest(name=name):
                report = self.guardian.check([x, y], name)
                self.assertEqual(report.assumptions_checked, ["independence"])
                self.assertEqual(report.violations, [])
                self.assertEqual(
                    [(e["assumption"], e["reason"]) for e in report.not_evaluable],
                    [("monotonic_relationship", "no_diagnostic")],
                )
                # No check exists for the one assumption that matters, so there is no score.
                self.assertIsNone(report.confidence_score)
                self.assertTrue(report.can_proceed)

    def test_fishers_exact_test_is_not_judged_by_the_chi_square_approximation(self):
        sparse = {"observed": [[3, 1], [1, 3]]}
        chi_square = self.guardian.check(sparse, "chi_square")
        self.assertEqual([(v.assumption, v.severity) for v in chi_square.violations], [("expected_frequencies", "critical")])
        self.assertEqual(chi_square.alternative_tests, ["fisher_exact"])
        for name in ("fisher_exact", "fishers_exact", "fisher_exact_test"):
            with self.subTest(name=name):
                fisher = self.guardian.check(sparse, name)
                self.assertEqual(fisher.procedure, "fisher_exact")
                self.assertEqual(fisher.violations, [])
                self.assertEqual(fisher.assumptions_checked, ["table_is_2x2", "independence"])
                self.assertTrue(fisher.can_proceed)

    def test_fishers_exact_test_stops_on_a_table_that_is_not_2_by_2(self):
        report = self.guardian.check({"observed": [[30, 10, 5], [10, 30, 5]]}, "fisher_exact")
        self.assertEqual([(v.assumption, v.severity) for v in report.violations], [("table_is_2x2", "critical")])
        self.assertIn("2 x 3", report.violations[0].message)
        self.assertFalse(report.can_proceed)

    def test_the_exact_test_is_named_only_where_it_can_run(self):
        sparse_2x3 = self.guardian.check({"observed": [[3, 1, 1], [1, 3, 1]]}, "chi_square")
        self.assertIn("expected_frequencies", [v.assumption for v in sparse_2x3.violations])
        self.assertEqual(sparse_2x3.alternative_tests, [])

    def test_fisher_without_a_declared_table_is_not_judged_by_expected_counts(self):
        codes = [np.array([0.0, 1.0] * 10), np.array([0.0, 0.0, 1.0, 1.0] * 5)]
        fisher = self.guardian.check(codes, "fisher_exact")
        self.assertNotIn("expected_frequencies", [v.assumption for v in fisher.violations])
        self.assertIn(("table_is_2x2", "design_not_declared"), [(e["assumption"], e["reason"]) for e in fisher.not_evaluable])
        chi_square = self.guardian.check(codes, "chi_square")
        self.assertIn("expected_frequencies", [v.assumption for v in chi_square.violations])

    def test_the_signed_rank_test_is_not_judged_by_the_mann_whitney_list(self):
        before = np.exp(_scores(20, scale=1.5))
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)
        self.assertIn("similar_shapes", self.guardian.check([before, after], "mann_whitney").assumptions_checked)
        report = self.guardian.check([before, after], "wilcoxon_signed_rank")
        self.assertEqual(report.assumptions_checked, ["independence"])
        self.assertEqual(
            [(e["assumption"], e["reason"]) for e in report.not_evaluable], [("symmetry_of_differences", "no_diagnostic")])
        self.assertIsNone(report.confidence_score)

    def test_a_paired_t_test_is_checked_on_the_differences_under_every_name(self):
        before = np.exp(_scores(20, scale=1.5))                      # far from normal
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)  # the differences are normal scores
        independent = self.guardian.check([before, after], "independent_t")
        self.assertIn("normality", [v.assumption for v in independent.violations])
        for name in ("paired_t", "paired", "paired_t_test", "paired_samples_t_test"):
            with self.subTest(name=name):
                paired = self.guardian.check([before, after], name)
                self.assertEqual(paired.procedure, "paired_t")
                self.assertNotIn("normality", [v.assumption for v in paired.violations])
                self.assertNotIn("variance_homogeneity", paired.assumptions_checked)

    def test_repeated_measures_anova_is_still_checked_against_the_v1_2_0_list(self):
        # Stated, not hidden: its own checks need residuals that no validator computes yet.
        report = self.guardian.check([_scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)], "repeated_measures_anova")
        self.assertEqual(report.assumptions_checked, ["normality", "variance_homogeneity", "independence", "outliers"])
        self.assertEqual(P.alternative("repeated_measures_anova", "normality"), "friedman")

    def test_test_types_outside_the_registry_keep_their_lists(self):
        self.assertEqual(P.requirements("mixed_model"), ["normality", "independence", "homoscedasticity"])
        self.assertEqual(P.requirements("two_way_anova"), ["normality", "variance_homogeneity", "independence", "outliers"])
        self.assertEqual(P.requirements("manova"), ["normality", "variance_homogeneity", "independence", "outliers"])
        self.assertEqual(len(P.UNREGISTERED), 19)
        for key in P.UNREGISTERED:
            for name in P.requirements(key):
                self.assertIsNone(P.alternative(key, name), key)


class AlternativesTest(SimpleTestCase):
    def test_each_alternative_is_named_for_the_assumption_it_answers(self):
        expected = {
            ("independent_t", "normality"): "mann_whitney",
            ("independent_t", "variance_homogeneity"): "welch_t_test",
            ("independent_t", "outliers"): None,
            ("welch_t", "normality"): "mann_whitney",
            ("paired_t", "normality"): "wilcoxon_signed_rank",
            ("one_sample_t", "normality"): "wilcoxon_signed_rank",
            ("one_way_anova", "normality"): "kruskal_wallis",
            ("one_way_anova", "variance_homogeneity"): "welch_anova",
            ("pearson", "normality"): "spearman",
            ("pearson", "linearity"): "spearman",
            ("linear_regression", "normality"): None,
            ("chi_square_independence", "expected_frequencies"): "fisher_exact",
            ("mann_whitney_u", "similar_shapes"): None,
        }
        for (procedure, requirement), named in expected.items():
            self.assertEqual(P.alternative(procedure, requirement), named, (procedure, requirement))

    def test_nothing_is_named_that_the_platform_cannot_run(self):
        named = {P.alternative(key, name) for key in P.REGISTRY for name in P.requirements(key)} - {None}
        self.assertEqual(named, {"mann_whitney", "welch_t_test", "wilcoxon_signed_rank", "kruskal_wallis",
                                 "welch_anova", "spearman", "fisher_exact", "friedman"})
        for name in named:
            self.assertTrue(P.REGISTRY[P.resolve(name)].executable, name)
        # v1.2.0 named these; none of them is a procedure
        for gone in ("bootstrap", "permutation_test", "permutation_anova", "distance_correlation",
                     "robust_regression", "quantile_regression", "gam", "monte_carlo_chi_square"):
            self.assertNotIn(gone, named)

    def test_the_report_names_the_alternative_of_the_violated_assumption_only(self):
        guardian = GuardianCore()
        skewed = np.exp(_scores(20, scale=2.0))
        report = guardian.check([skewed, _scores(20, 0.3, 5)], "t_test")
        self.assertIn("normality", [v.assumption for v in report.violations])
        self.assertIn("mann_whitney", report.alternative_tests)
        for name in report.alternative_tests:
            self.assertIn(P.resolve(name), P.REGISTRY)


class CascadeTest(SimpleTestCase):
    def setUp(self):
        self.engine = AutonomousCascadeEngine()
        self.narrow, self.wide = _scores(20), _scores(20, shift=0.3, roll=5, scale=4.0)

    def test_the_cascade_keeps_no_table_of_its_own(self):
        self.assertFalse(hasattr(AutonomousCascadeEngine, "GUARDIAN_TEST_MAP"))
        self.assertFalse(hasattr(AutonomousCascadeEngine, "CASCADE_ALTERNATIVES"))

    def test_every_test_the_cascade_can_run_is_checked_as_itself(self):
        runnable = [key for key in P.REGISTRY if self.engine._get_executor(key) is not None]
        self.assertEqual(len(runnable), 14)
        for key in runnable:
            self.assertEqual(self.engine.guardian._canonical_test_type(key), key)

    def test_unequal_variances_end_at_welch_not_at_a_rank_test(self):
        result = self.engine.execute_with_cascade([self.narrow, self.wide], "independent_t")
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["independent_t", "welch_t"])
        self.assertEqual(result.final_test, "welch_t")
        self.assertTrue(result.cascade_path[-1].guardian_passed)
        self.assertIs(result.assumptions_satisfied, True)

    def test_the_cascade_follows_the_violation_that_blocked(self):
        # A mild departure from normality (a warning) and very unequal variances (critical). The
        # variances are what blocked the test, so the cascade goes to Welch's test and not to the
        # rank test that the normality warning names.
        mild = np.exp(_scores(20, scale=0.62))
        wide = _scores(20, shift=float(mild.mean()), roll=5, scale=12.0)
        report = self.engine.guardian.check([mild, wide], "independent_t")
        self.assertEqual(
            [(v.assumption, v.severity) for v in report.violations][:2],
            [("normality", "warning"), ("variance_homogeneity", "critical")],
        )
        self.assertEqual(report.alternative_tests, ["mann_whitney", "welch_t_test"])
        result = self.engine.execute_with_cascade([mild, wide], "independent_t")
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["independent_t", "welch_t"])

    def test_welch_requested_with_unequal_variances_runs_welch(self):
        result = self.engine.execute_with_cascade([self.narrow, self.wide], "welch_t")
        self.assertEqual(result.final_test, "welch_t")
        self.assertEqual(result.n_cascades, 0)

    def test_spearman_requested_runs_spearman(self):
        x = np.exp(_scores(20, scale=2.0))
        y = x ** 2 + 0.01 * _scores(20, roll=7)
        result = self.engine.execute_with_cascade([x, y], "spearman")
        self.assertEqual(result.final_test, "spearman")
        self.assertEqual(result.n_cascades, 0)
        # ... and its one assumption has no check, so it is not reported as satisfied
        self.assertIsNone(result.assumptions_satisfied)
        self.assertEqual(result.guardian_report["procedure"], "spearman")

    def test_pearson_on_non_normal_data_goes_to_spearman_and_stops_there(self):
        x = np.exp(_scores(20, scale=2.0))
        y = x ** 2 + 0.01 * _scores(20, roll=7)
        result = self.engine.execute_with_cascade([x, y], "pearson")
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["pearson", "spearman"])
        self.assertEqual(result.final_test, "spearman")

    def test_a_paired_t_test_is_checked_as_paired(self):
        before = np.exp(_scores(20, scale=1.5))
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)
        result = self.engine.execute_with_cascade([before, after], "paired_t")
        self.assertEqual(result.final_test, "paired_t")
        self.assertEqual(result.guardian_report["procedure"], "paired_t")
        self.assertEqual(result.n_cascades, 0)

    def test_a_violation_that_names_no_alternative_does_not_move_the_test(self):
        critical_outliers = {
            "violated": True, "test_name": "IQR Method", "severity": "critical", "p_value": None, "statistic": None,
            "message": "extreme outliers", "recommendation": "", "visual_data": None,
        }
        with mock.patch.object(OutlierDetector, "validate", return_value=critical_outliers):
            result = self.engine.execute_with_cascade([self.narrow, _scores(20, 0.3, 5)], "independent_t")
        self.assertEqual(result.final_test, "independent_t")
        self.assertEqual([step.test_attempted for step in result.cascade_path], ["independent_t"])
        self.assertIs(result.assumptions_satisfied, False)
        self.assertIsNotNone(result.result)

    def test_an_alternative_this_engine_cannot_run_is_not_a_candidate(self):
        # A one-way ANOVA blocked by unequal variances (the group sizes differ, so the grade stays
        # critical). The registry names Welch's ANOVA, for which this engine has no executor.
        # Moving there would return no result at all.
        data = [_scores(8, scale=10.0), _scores(20, 0.3, 5), _scores(20, 0.1, 9)]
        report = self.engine.guardian.check(data, "one_way_anova")
        self.assertFalse(report.can_proceed)
        self.assertEqual(report.alternative_tests, ["welch_anova"])
        self.assertIsNone(self.engine._get_executor("welch_anova"))
        result = self.engine.execute_with_cascade(data, "one_way_anova")
        self.assertEqual(result.final_test, "one_way_anova")
        self.assertIsNotNone(result.result)
        self.assertIs(result.assumptions_satisfied, False)


class EverySerialiserTest(SimpleTestCase):
    """A report is turned into a dictionary in five places. Each must say what was not assessed and
    for which procedure, or a score of None arrives with no explanation."""

    def setUp(self):
        x = np.exp(_scores(20, scale=2.0))
        self.data = [x, x ** 2 + 0.01 * _scores(20, roll=7)]
        self.report = GuardianCore().check(self.data, "spearman")
        self.assertIsNone(self.report.confidence_score)

    def _check(self, as_dict):
        self.assertEqual([e["assumption"] for e in as_dict["not_evaluable"]], ["monotonic_relationship"])
        self.assertEqual(as_dict["procedure"], "spearman")

    def test_the_check_endpoint(self):
        self._check(GuardianCheckView()._serialize_report(self.report))

    def test_the_cascade_engine(self):
        self._check(AutonomousCascadeEngine()._report_to_dict(self.report))

    def test_the_service_wrapper(self):
        self._check(GuardianServiceWrapper()._report_to_dict(self.report))

    def test_the_enriched_response_of_the_other_endpoints(self):
        response = _create_guardian_enriched_response({"statistic": 1.0}, self.data, "spearman")
        self._check(response["guardian_report"])
        self.assertEqual([e["assumption"] for e in response["not_evaluable"]], ["monotonic_relationship"])
        self.assertIsNone(response["confidence_score"])

    def test_the_json_export(self):
        exported = GuardianReportGenerator().generate_json(self.report)
        self.assertEqual([e["assumption"] for e in exported["not_evaluable"]], ["monotonic_relationship"])
        self.assertEqual(exported["test_information"]["procedure"], "spearman")
        self.assertIsNone(exported["test_information"]["confidence_score"])


class EndpointTest(SimpleTestCase):
    def test_the_check_endpoint_says_which_procedure_was_checked(self):
        response = Client().post(
            "/api/guardian/check/",
            {"data": {"a": _scores(20).tolist(), "b": _scores(20, 0.3, 5, 4.0).tolist()}, "test_type": "welch_t_test"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(response.json()["procedure"], "welch_t")

    @staticmethod
    def _requirements(name):
        request = APIRequestFactory().get(f"/api/guardian/requirements/{name}/")
        force_authenticate(request, user=get_user_model()(username="reader"))
        response = GuardianTestRequirementsView.as_view()(request, test_type=name)
        response.render()
        return response

    def test_the_requirements_endpoint_reads_the_registry(self):
        spearman = self._requirements("spearman").data
        self.assertEqual(spearman["requirements"], ["independence"])
        self.assertEqual(spearman["not_assessed"], ["monotonic_relationship"])
        welch = self._requirements("welch_t_test").data
        self.assertEqual(welch["canonical_test_type"], "welch_t")
        self.assertEqual(welch["information"], ["variance_homogeneity"])
        self.assertNotIn("variance_homogeneity", welch["requirements"])
        student = self._requirements("t_test").data
        self.assertEqual(student["alternatives"], {"normality": "mann_whitney", "variance_homogeneity": "welch_t_test"})
        fisher = self._requirements("fisher_exact").data
        self.assertEqual(fisher["requirements"], ["independence", "table_is_2x2"])
        self.assertEqual(self._requirements("variance_test").status_code, 404)
