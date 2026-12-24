"""
Regression tests for the Guardian product spine (design-aware assumption
checking and recommendation), covering the blockers/majors found in the
2026-07-10 spine audit:

  [1] paired-t normality must be tested on the paired DIFFERENCES, not the raw
      columns (silently passed a violated assumption before).
  [2] between-subjects ANOVA must NOT recommend Friedman (a repeated-measures
      test); repeated-measures ANOVA may.
  [3] a one-sample t-test must not recommend Mann-Whitney / Welch (two-sample
      tests) — the report methods text was fabricating a two-sample method.
  [8] ANOVA must check outliers on the same footing as the t-test.
  [9] one catastrophically non-normal group must be flagged 'critical', not
      demoted to 'warning' because a co-group is normal.
  [10] recommendations must be design-aware at the backend so every consumer
      inherits the correct list.
"""

import numpy as np
from django.test import SimpleTestCase

from core.guardian.guardian_core import GuardianCore


class DesignAwareRecommendations(SimpleTestCase):
    def setUp(self):
        self.g = GuardianCore()
        self.rng = np.random.RandomState(20260710)

    # A test is named for a finding that is critical, and only after it was tried on the same data:
    # groups of 20 here, because at 30 and above a normality finding is graded one level lower.
    DECLARED = {"declared_independent": True, "outcome_type": "continuous"}

    def _nonnormal(self, n=20):
        return self.rng.exponential(1.0, n)

    def _critical(self, report):
        return {v.assumption: v.severity for v in report.violations}.get("normality") == "critical"

    def test_one_sample_recommends_one_sample_nonparametric(self):  # [3][10]
        rep = self.g.check([self.rng.lognormal(0, 1.5, 20)], "t_test", design="one_sample", **self.DECLARED)
        self.assertEqual(rep.procedure, "one_sample_t")
        self.assertTrue(self._critical(rep))
        self.assertIn("wilcoxon_signed_rank", rep.alternative_tests)
        self.assertNotIn("mann_whitney", rep.alternative_tests)
        self.assertNotIn("welch_t_test", rep.alternative_tests)

    def test_one_column_under_a_two_sample_name_names_the_one_sample_test(self):  # [3]
        # v1.2.0 took a single column sent as "t_test" for a one-sample test. The request is now
        # stopped, and what is named is the one-sample test, never the two-sample rank test.
        rep = self.g.check([self._nonnormal()], "t_test", **self.DECLARED)
        self.assertEqual(rep.status, "blocked")
        self.assertEqual(rep.alternative_tests, ["one_sample_t"])

    def test_paired_recommends_wilcoxon_not_mann_whitney(self):  # [10]
        a = self.rng.normal(50, 10, 20)
        b = a + self.rng.exponential(3, 20)
        rep = self.g.check([a, b], "t_test", design="paired", outcome_type="continuous")
        self.assertTrue(self._critical(rep))
        self.assertIn("wilcoxon_signed_rank", rep.alternative_tests)
        self.assertNotIn("mann_whitney", rep.alternative_tests)

    def test_independent_recommends_mann_whitney(self):
        rep = self.g.check([self._nonnormal(), self._nonnormal()], "t_test", design="independent", **self.DECLARED)
        self.assertTrue(self._critical(rep))
        self.assertIn("mann_whitney", rep.alternative_tests)

    def test_between_anova_excludes_friedman(self):  # [2]
        groups = [self._nonnormal(), self._nonnormal(), self._nonnormal()]
        rep = self.g.check(groups, "anova", **self.DECLARED)
        self.assertTrue(self._critical(rep))
        self.assertIn("kruskal_wallis", rep.alternative_tests)
        self.assertNotIn("friedman", rep.alternative_tests)

    def test_repeated_anova_may_offer_friedman(self):  # [2]
        # Its normality check is on the residuals of the unit + condition model.
        skewed = np.exp(self.rng.normal(0, 1.6, (12, 3)))
        rep = self.g.check([skewed[:, 0], skewed[:, 1], skewed[:, 2]], "anova", design="repeated", outcome_type="continuous")
        self.assertEqual(rep.procedure, "repeated_measures_anova")
        self.assertTrue(self._critical(rep))
        self.assertIn("friedman", rep.alternative_tests)
        self.assertNotIn("kruskal_wallis", rep.alternative_tests)

    def test_a_finding_below_critical_names_no_other_test(self):
        # Forty per group: the same kind of data, graded a warning. Nothing is named.
        rep = self.g.check([self._nonnormal(40), self._nonnormal(40)], "t_test", **self.DECLARED)
        self.assertEqual({v.assumption: v.severity for v in rep.violations}["normality"], "warning")
        self.assertEqual(rep.alternative_tests, [])


class DesignAwareAssumptions(SimpleTestCase):
    def setUp(self):
        self.g = GuardianCore()
        self.rng = np.random.RandomState(11)

    def test_paired_normality_on_differences_false_negative(self):  # [1]
        # Raw columns ~normal but the paired differences are strongly non-normal:
        # a paired design must flag normality (the old raw-column check missed it).
        a = self.rng.normal(50, 10, 50)
        b = a + self.rng.exponential(4, 50)  # differences = -exponential (skewed)
        rep = self.g.check([a, b], "t_test", design="paired")
        self.assertTrue(any(v.assumption == "normality" for v in rep.violations))
        # variance homogeneity does not apply to a paired (one-sample) design
        self.assertNotIn("variance_homogeneity", rep.assumptions_checked)

    def test_anova_checks_outliers(self):  # [8]
        a = self.rng.normal(10, 1, 30)
        b = self.rng.normal(10, 1, 30)
        c = self.rng.normal(10, 1, 30).copy()
        c[0] = 500.0
        rep = self.g.check([a, b, c], "anova")
        self.assertIn("outliers", rep.assumptions_checked)
        self.assertTrue(any(v.assumption == "outliers" for v in rep.violations))

    def test_one_severely_nonnormal_group_is_critical(self):  # [9]
        # 14 small distinct values and one spike, Shapiro ~ 0. (Until v1.3.0 this used 14 zeros
        # and the spike; a sample with two distinct values is no longer given to Shapiro-Wilk,
        # see the next test.)
        g1 = np.concatenate([np.linspace(0.0, 0.13, 14), [500.0]])
        g2 = self.rng.normal(0, 1, 15)
        rep = self.g.check([g1, g2], "anova")
        normality = [v for v in rep.violations if v.assumption == "normality"]
        self.assertTrue(normality)
        self.assertEqual(normality[0].severity, "critical")
        # The finding is critical and is shown first; it does not stop the test.
        self.assertTrue(rep.can_proceed)
        self.assertIn("normality", rep.critical_findings)
        self.assertTrue(rep.notes[0].startswith("Critical: Normality rejected in group 1"))

    def test_a_point_mass_and_a_spike_is_not_assessed_for_normality(self):
        # Two distinct values: W reflects the tie pattern, so normality is "not evaluable"
        # (heavily tied). Until v1.3.0 this was a critical normality violation that blocked.
        # The check for a far value is not made either: of two different values the one that
        # stands alone always holds all the variation, and the check needs three. Nothing blocks;
        # there is no score.
        g1 = np.array([0.0] * 14 + [500.0])
        g2 = self.rng.normal(0, 1, 15)
        rep = self.g.check([g1, g2], "anova")
        self.assertNotIn("normality", [v.assumption for v in rep.violations])
        self.assertIn(("normality", "heavily_tied"), [(x["assumption"], x["reason"]) for x in rep.not_evaluable])
        self.assertNotIn("outliers", [v.assumption for v in rep.violations])
        self.assertIn(("outliers", "heavily_tied"), [(x["assumption"], x["reason"]) for x in rep.not_evaluable])
        self.assertIsNone(rep.confidence_score)
        self.assertTrue(rep.can_proceed)
