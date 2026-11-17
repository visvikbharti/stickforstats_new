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
from django.test import Client, SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from scipy import stats

from core.api_views import _create_guardian_enriched_response
from core.guardian import procedures as P
from core.guardian.guardian_core import GuardianCore, GuardianInputError, UnknownTestTypeError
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
    """Every diagnostic the registry names is evaluated, and nothing is listed as waiting."""

    def test_the_router_evaluates_every_diagnostic_the_registry_names(self):
        from core.guardian import router

        self.assertEqual(set(P.active_diagnostics()) - set(router.DIAGNOSTICS), set())

    def test_nothing_is_listed_as_not_evaluated_any_more(self):
        # Until the check answered from the router, five diagnostics were listed as not evaluated
        # and repeated-measures ANOVA was checked against the list of another test.
        for gone in ("PENDING", "HELD_BACK", "COLLAPSED"):
            self.assertFalse(hasattr(P, gone), gone)

    def test_a_diagnostic_the_router_does_not_evaluate_stops_the_engine_when_it_is_built(self):
        from core.guardian import router

        without = {k: v for k, v in router.DIAGNOSTICS.items() if k != "outcome_type"}
        with mock.patch.object(router, "DIAGNOSTICS", without):
            with self.assertRaisesRegex(RuntimeError, "outcome_type"):
                GuardianCore()

    def test_a_check_listed_for_a_test_type_outside_the_registry_needs_a_validator(self):
        with mock.patch.dict(P.UNREGISTERED, {"manova": ("normality", "equal_covariance_matrices")}):
            with self.assertRaisesRegex(RuntimeError, "equal_covariance_matrices"):
                GuardianCore()

    def test_a_report_name_for_a_diagnostic_that_nothing_uses_is_refused(self):
        with mock.patch.dict(P.BOUND, {"sphericity": "sphericity"}):
            with self.assertRaisesRegex(RuntimeError, "no procedure uses"):
                P.validate_wiring()

    def test_an_api_name_resolves_to_its_procedure(self):
        for key, name in P.API_NAMES.items():
            self.assertEqual(P.resolve(name), key)
        with mock.patch.dict(P.API_NAMES, {"welch_t": "student"}):
            with self.assertRaises((RuntimeError, KeyError)):
                P.validate_wiring()

    def test_one_validator_has_one_entry(self):
        guardian = GuardianCore()
        # a second name for a check does not add a validator
        self.assertLessEqual(set(guardian._REQUIREMENT_VALIDATOR.values()), set(guardian.validators))
        self.assertEqual(set(guardian._REQUIREMENT_VALIDATOR) & set(guardian.validators), set())

    def test_the_engine_reads_its_requirements_from_the_registry(self):
        guardian = GuardianCore()
        for key in list(P.REGISTRY) + list(P.UNREGISTERED):
            self.assertEqual(guardian.test_requirements[key], P.requirements(key), key)
        # "t_test" and "anova" are names of Welch's two tests now, not lists of their own
        self.assertEqual(sorted(guardian.test_requirements), sorted(list(P.REGISTRY) + list(P.UNREGISTERED)))

    def test_a_check_has_the_name_of_its_kind_in_a_report(self):
        self.assertEqual(P.requirements("repeated_measures_anova"), ["independence", "outcome_type", "normality", "outliers"])
        self.assertEqual(P.requirements("mann_whitney_u"), ["independence", "rank_resolution", "similar_shapes"])
        self.assertEqual(P.requirements("welch_t"), ["independence", "outcome_type", "normality", "outliers"])
        self.assertEqual(P.informational("welch_t"), ["variance_homogeneity"])


class NamesTest(SimpleTestCase):
    def setUp(self):
        self.guardian = GuardianCore()

    def test_every_name_v1_2_0_accepted_is_still_accepted(self):
        self.assertEqual(len(V120_NAMES), 97)
        targets = set(P.REGISTRY) | set(P.UNREGISTERED)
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
        # every entry leads to a name the registry knows, or to a test type outside it
        self.assertLessEqual(set(self.guardian._TEST_TYPE_ALIASES.values()), registry_names | set(P.UNREGISTERED))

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

    def test_the_five_names_that_changed_their_meaning(self):
        # v1.2.0: "t_test" and "anova" were the pooled-variance tests when two or more columns came,
        # "student_t" was whatever "t_test" was, and "two_sample_t" was Student's t-test.
        expected = {
            "t_test": "welch_t", "two_sample_t": "welch_t", "student_t": "independent_t",
            "student_t_test": "independent_t", "anova": "welch_anova",
            # and the spellings that go with them
            "t": "welch_t", "ttest": "welch_t", "two_sample": "welch_t", "two_sample_t_test": "welch_t",
            "students_t": "independent_t", "students_t_test": "independent_t",
            # these say which test they mean, and still mean it
            "independent_t_test": "independent_t", "one_way_anova": "one_way_anova", "classic_anova": "one_way_anova",
        }
        for name, procedure in expected.items():
            self.assertEqual(self.guardian._canonical_test_type(name), procedure, name)

    def test_a_name_is_one_procedure_and_a_design_can_pick_another(self):
        a, b, c = _scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)
        cases = [
            (("t_test",), {}, [a, b], "welch_t"),
            (("student_t",), {}, [a, b], "independent_t"),
            (("student_t",), {"welch": True}, [a, b], "welch_t"),
            (("anova",), {}, [a, b, c], "welch_anova"),
            (("classic_anova",), {}, [a, b, c], "one_way_anova"),
            (("welch_anova",), {}, [a, b, c], "welch_anova"),
            # a design sent with the request picks the procedure, as before
            (("t_test",), {"design": "paired"}, [a, b], "paired_t"),
            (("t_test",), {"design": "one_sample"}, [a], "one_sample_t"),
            (("paired_t",), {"design": "independent"}, [a, b], "welch_t"),
            (("welch_t",), {"design": "paired"}, [a, b], "paired_t"),
            (("anova",), {"design": "repeated"}, [a, b, c], "repeated_measures_anova"),
            (("anova",), {"design": "within-subjects"}, [a, b, c], "repeated_measures_anova"),
            (("rm_anova",), {"matched": True}, [a, b, c], "repeated_measures_anova"),
            (("two_way_anova",), {}, [a, b, c], "two_way_anova"),
        ]
        for args, kwargs, data, procedure in cases:
            with self.subTest(args=args, kwargs=kwargs, groups=len(data)):
                report = self.guardian.check(data, *args, **kwargs)
                self.assertEqual(report.procedure, procedure)
                if procedure in P.REGISTRY:
                    self.assertEqual(report.selected, procedure)       # and that test runs

    def test_the_number_of_columns_does_not_pick_the_test(self):
        # v1.2.0 checked one column sent as "t_test" as a one-sample t-test. A name is one test: the
        # request is stopped, and the one-sample test is named.
        for name in ("t_test", "student_t", "welch_t", "two_sample_t"):
            with self.subTest(name=name):
                report = self.guardian.check([_scores(12)], name, declared_independent=True, outcome_type="continuous")
                self.assertEqual((report.status, report.selected, report.can_proceed), ("blocked", None, False))
                self.assertEqual(report.alternative_tests, ["one_sample_t"])
                self.assertIn("needs two groups", report.notes[0])
                self.assertIsNone(report.effect_size_report)          # nothing is computed for a test that does not run
        one_sample = self.guardian.check([_scores(12)], "one_sample_t", declared_independent=True, outcome_type="continuous")
        self.assertEqual((one_sample.status, one_sample.selected), ("clear", "one_sample_t"))

    def test_a_design_that_cannot_be_read_is_refused(self):
        with self.assertRaisesRegex(GuardianInputError, "design must be one of"):
            self.guardian.check([_scores(12), _scores(12, 0.4, 3)], "t_test", design="crossover")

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
        # The finding does not stop Student's test. It is reported as critical, and Welch's test is named.
        self.assertTrue(student.can_proceed)
        self.assertEqual(student.critical_findings, ["variance_homogeneity"])
        self.assertEqual(student.alternative_tests, ["welch_t_test"])
        for name, kwargs in (("welch_t", {}), ("welch", {}), ("welch_t_test", {}), ("welchs_t_test", {}),
                             ("t_test", {}), ("student_t", {"welch": True})):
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
        self.assertEqual(len(report.information), 1)
        # the reason why it is not an assumption, and what was found
        self.assertRegex(report.information[0]["message"], r"^Not an assumption of Welch's ANOVA\. Variances differ \(ratio 16\.00, p = ")
        classic = self.guardian.check([self.narrow, self.wide, _scores(20, 0.1, 9)], "one_way_anova")
        self.assertIn("variance_homogeneity", [v.assumption for v in classic.violations])
        self.assertTrue(classic.can_proceed)

    def test_the_variance_check_under_welch_is_reported_when_it_finds_nothing_too(self):
        report = self.guardian.check([self.narrow, _scores(20, 0.4, 3)], "welch_t")
        self.assertEqual([(i["assumption"], i["status"]) for i in report.information], [("variance_homogeneity", "satisfied")])
        self.assertGreater(report.information[0]["p_value"], 0.05)
        self.assertIn("Not an assumption of Welch's test.", report.information[0]["message"])

    def test_a_rank_correlation_is_not_judged_by_pearsons_assumptions(self):
        x = np.exp(_scores(20, scale=2.0))           # monotone in the scores, far from normal
        y = np.exp(_scores(20, scale=2.0)) ** 2 + 0.01 * _scores(20, roll=7)
        pearson = self.guardian.check([x, y], "pearson", declared_independent=True)
        self.assertIn("normality", [v.assumption for v in pearson.violations])
        self.assertEqual(pearson.alternative_tests, ["spearman"])
        self.assertTrue(pearson.can_proceed)
        for name in ("spearman", "kendall", "spearman_correlation", "kendall_tau"):
            with self.subTest(name=name):
                report = self.guardian.check([x, y], name, declared_independent=True)
                self.assertEqual(report.assumptions_checked, ["independence"])
                self.assertEqual(report.violations, [])
                self.assertEqual(
                    [(e["assumption"], e["reason"]) for e in report.not_evaluable],
                    [("monotonic_relationship", "no_diagnostic")],
                )
                # No check exists for the one assumption that matters, so there is no score.
                self.assertIsNone(report.confidence_score)
                self.assertEqual(report.status, "unverified")
                self.assertTrue(report.can_proceed)

    def test_an_assumption_that_was_not_assessed_is_not_listed_as_checked(self):
        x = np.exp(_scores(20, scale=2.0))
        report = self.guardian.check([x, x ** 2 + 0.01 * _scores(20, roll=7)], "spearman")
        # Nothing was declared about the rows, and no check exists for a monotonic relationship.
        self.assertEqual(report.assumptions_checked, [])
        self.assertEqual([(e["assumption"], e["reason"]) for e in report.not_evaluable],
                         [("independence", "design_not_declared"), ("monotonic_relationship", "no_diagnostic")])
        self.assertIsNone(report.confidence_score)

    def test_fishers_exact_test_is_not_judged_by_the_chi_square_approximation(self):
        sparse = {"observed": [[3, 1], [1, 3]]}
        chi_square = self.guardian.check(sparse, "chi_square", declared_independent=True)
        # The one substitution: the exact test of the same hypothesis runs in place of the
        # approximation, and the report says so. The requested test is not the one that runs.
        self.assertEqual((chi_square.requested, chi_square.selected, chi_square.rerouted),
                         ("chi_square_independence", "fisher_exact", True))
        self.assertFalse(chi_square.can_proceed)
        self.assertEqual(chi_square.alternative_tests, ["fisher_exact"])
        self.assertIn("Smallest expected count is 2.00", chi_square.notes[0])
        for name in ("fisher_exact", "fishers_exact", "fisher_exact_test"):
            with self.subTest(name=name):
                fisher = self.guardian.check(sparse, name, declared_independent=True)
                self.assertEqual(fisher.procedure, "fisher_exact")
                self.assertEqual(fisher.violations, [])
                self.assertEqual(fisher.assumptions_checked, ["independence", "table_is_2x2"])
                self.assertTrue(fisher.can_proceed)

    def test_fishers_exact_test_stops_on_a_table_that_is_not_2_by_2(self):
        report = self.guardian.check({"observed": [[30, 10, 5], [10, 30, 5]]}, "fisher_exact")
        self.assertEqual([(v.assumption, v.severity) for v in report.violations], [("table_is_2x2", "critical")])
        self.assertIn("2 x 3", report.violations[0].message)
        self.assertEqual((report.status, report.can_proceed), ("blocked", False))

    def test_the_exact_test_is_named_only_where_it_can_run(self):
        sparse_2x3 = self.guardian.check({"observed": [[3, 1, 1], [1, 3, 1]]}, "chi_square")
        self.assertIn("expected_frequencies", [v.assumption for v in sparse_2x3.violations])
        self.assertEqual(sparse_2x3.alternative_tests, [])

    def test_two_columns_of_labels_are_made_into_the_table_and_the_report_says_so(self):
        # v1.2.0 could not apply either table rule to two columns of labels and said so in a warning.
        codes = [np.array([0.0, 1.0] * 10), np.array([0.0, 0.0, 1.0, 1.0] * 5)]
        for name, rule in (("fisher_exact", "table_is_2x2"), ("chi_square", "expected_frequencies")):
            with self.subTest(name=name):
                report = self.guardian.check(codes, name, declared_independent=True)
                self.assertEqual(report.assumptions_checked, ["independence", rule])
                self.assertEqual(report.violations, [])
                self.assertEqual(report.data_summary["table_shape"], [2, 2])
                self.assertEqual(report.data_summary["n"], 20)
                self.assertIn("was built from two columns of 20 category labels", report.notes[-1])

    def test_the_signed_rank_test_is_not_judged_by_the_mann_whitney_list(self):
        before = np.exp(_scores(20, scale=1.5))
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)
        self.assertIn("similar_shapes", self.guardian.check([before, after], "mann_whitney").assumptions_checked)
        report = self.guardian.check([before, after], "wilcoxon_signed_rank", matched=True)
        self.assertEqual(report.assumptions_checked, ["independence", "rank_resolution"])
        self.assertEqual(
            [(e["assumption"], e["reason"]) for e in report.not_evaluable], [("symmetry_of_differences", "no_diagnostic")])
        self.assertIsNone(report.confidence_score)

    def test_a_paired_test_does_not_run_on_pairs_that_nobody_declared(self):
        before = np.exp(_scores(20, scale=1.5))
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)
        for name in ("paired_t", "wilcoxon_signed_rank", "sign_test"):
            with self.subTest(name=name):
                report = self.guardian.check([before, after], name)
                self.assertEqual((report.status, report.selected, report.can_proceed), ("blocked", None, False))
                self.assertIn("Matching was not assessed", report.notes[0])
                self.assertEqual(report.assumptions_checked, [])

    def test_a_paired_t_test_is_checked_on_the_differences_under_every_name(self):
        before = np.exp(_scores(20, scale=1.5))                      # far from normal
        after = before + _scores(20, shift=0.5, roll=3, scale=0.2)  # the differences are normal scores
        independent = self.guardian.check([before, after], "independent_t")
        self.assertIn("normality", [v.assumption for v in independent.violations])
        for name in ("paired_t", "paired", "paired_t_test", "paired_samples_t_test"):
            with self.subTest(name=name):
                paired = self.guardian.check([before, after], name, matched=True)
                self.assertEqual(paired.procedure, "paired_t")
                self.assertNotIn("normality", [v.assumption for v in paired.violations])
                self.assertNotIn("variance_homogeneity", paired.assumptions_checked)

    def test_repeated_measures_anova_is_checked_on_its_own_residuals(self):
        # v1.2.0 and the first steps of v1.3.0 checked it condition by condition against the list of
        # the independent-groups ANOVA, equal variances included.
        data = [_scores(12), _scores(12, 0.4, 3), _scores(12, 0.2, 7)]
        report = self.guardian.check(data, "repeated_measures_anova", matched=True, outcome_type="continuous")
        self.assertEqual(report.assumptions_checked, ["independence", "outcome_type", "normality", "outliers"])
        self.assertNotIn("variance_homogeneity", report.assumptions_checked)
        found = [v for v in report.violations if v.assumption == "normality"]
        self.assertEqual(len(found), 1)
        self.assertIn("residuals of the unit + condition model", found[0].message)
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
        report = guardian.check([skewed, _scores(20, 0.3, 5)], "t_test", declared_independent=True, outcome_type="continuous")
        self.assertIn("normality", [v.assumption for v in report.violations])
        self.assertIn("mann_whitney", report.alternative_tests)
        for name in report.alternative_tests:
            self.assertIn(P.resolve(name), P.REGISTRY)


class EverySerialiserTest(SimpleTestCase):
    """A report is turned into a dictionary in five places. Each must say what was not assessed and
    for which procedure, or a score of None arrives with no explanation."""

    def setUp(self):
        x = np.exp(_scores(20, scale=2.0))
        self.data = [x, x ** 2 + 0.01 * _scores(20, roll=7)]
        self.report = GuardianCore().check(self.data, "spearman", declared_independent=True)
        self.assertIsNone(self.report.confidence_score)

    def _check(self, as_dict):
        self.assertEqual([e["assumption"] for e in as_dict["not_evaluable"]], ["monotonic_relationship"])
        self.assertEqual(as_dict["procedure"], "spearman")

    def test_the_check_endpoint(self):
        self._check(GuardianCheckView()._serialize_report(self.report))

    def test_the_cascade_engine(self):
        # The engine asks the router, so it has a decision to turn into a dictionary, not a report.
        result = AutonomousCascadeEngine().execute_with_cascade(self.data, "spearman", declared_independent=True)
        self._check(result.guardian_report)
        self.assertIsNone(result.confidence_score)

    def test_the_service_wrapper(self):
        self._check(GuardianServiceWrapper()._report_to_dict(self.report))

    def test_the_enriched_response_of_the_other_endpoints(self):
        # This helper sends no declaration, so the unit of analysis is not assessed either.
        response = _create_guardian_enriched_response({"statistic": 1.0}, self.data, "spearman")
        names = ["independence", "monotonic_relationship"]
        self.assertEqual([e["assumption"] for e in response["guardian_report"]["not_evaluable"]], names)
        self.assertEqual(response["guardian_report"]["procedure"], "spearman")
        self.assertEqual([e["assumption"] for e in response["not_evaluable"]], names)
        self.assertIsNone(response["confidence_score"])

    def test_the_json_export(self):
        exported = GuardianReportGenerator().generate_json(self.report)
        self.assertEqual([e["assumption"] for e in exported["not_evaluable"]], ["monotonic_relationship"])
        self.assertEqual(exported["test_information"]["procedure"], "spearman")
        self.assertIsNone(exported["test_information"]["confidence_score"])


@override_settings(SECURE_SSL_REDIRECT=False)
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
        self.assertEqual(self._requirements("t_test").data["canonical_test_type"], "welch_t")
        student = self._requirements("student_t").data
        self.assertEqual(student["canonical_test_type"], "independent_t")
        self.assertEqual(student["alternatives"], {"normality": "mann_whitney", "variance_homogeneity": "welch_t_test"})
        fisher = self._requirements("fisher_exact").data
        self.assertEqual(fisher["requirements"], ["independence", "table_is_2x2"])
        self.assertEqual(self._requirements("variance_test").status_code, 404)
