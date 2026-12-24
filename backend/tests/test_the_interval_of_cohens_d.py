"""
The confidence interval of Cohen's d is the interval from the noncentral t distribution.

The observed t statistic of two groups is d * sqrt(n1 * n2 / (n1 + n2)). Under a true effect delta
it has a noncentral t distribution with noncentrality delta * sqrt(n1 * n2 / (n1 + n2)). The limits
of the interval are the two noncentralities under which the observed t stands at the upper and at
the lower tail of the level, brought back to the scale of d.

Until version 1.3.0 the limits were searched for an "observed t" that was d itself, and a search
that failed was replaced by d plus and minus two standard errors on the wrong scale, without a
word. The interval was named "noncentral" and was wrong in every case: for a true effect of 0.8
and two groups of 50, the "95%" interval held the true effect in 66% of 4,000 samples and held 0
in every one. It reaches a caller in the answer of POST /api/v1/stats/ttest/ ("effect_size_ci").

The limits are compared here with a search written in this module on SciPy's distribution
function, with five intervals that R computed from its own (pt and uniroot, R 4.4.1), and with what
an interval is for: how often it holds the true effect.
"""

import json
import warnings

import numpy as np
from django.test import Client, SimpleTestCase, TestCase, override_settings
from scipy import stats

from core.effect_sizes import CIMethod, EffectSizeCalculator

# What R answered for these five cases on 21 Nov 2026 (R 4.4.1):
#   t <- d * sqrt(n1 * n2 / (n1 + n2)); df <- n1 + n2 - 2
#   uniroot(function(ncp) pt(t, df, ncp) - 0.975, ...)$root and ... - 0.025, each times sqrt((n1 + n2) / (n1 * n2))
FROM_R = {
    (0.5, 20, 20): (-0.1330181132, 1.1266612753),
    (0.8, 15, 15): (0.0479783706, 1.5388808851),
    (-1.2, 12, 40): (-1.8811222227, -0.5082497308),
    (2.5, 6, 6): (0.9037320627, 4.0326436896),
    (0.0, 30, 30): (-0.5060605248, 0.5060605248),
}


def by_bisection(d, n1, n2, df=None, level=0.95):
    """The same interval by halving: no root finder of SciPy, only its distribution function."""
    scale = np.sqrt(n1 * n2 / (n1 + n2))
    t, df = d * scale, (n1 + n2 - 2 if df is None else df)

    def limit(tail, direction):
        inner = t
        outer = t + direction
        while (stats.nct.cdf(t, df, outer) - tail) * (stats.nct.cdf(t, df, inner) - tail) > 0:
            inner, outer = outer, outer + direction
        low, high = min(inner, outer), max(inner, outer)
        for _ in range(80):
            middle = (low + high) / 2
            if stats.nct.cdf(t, df, middle) > tail:          # the function falls as the noncentrality rises
                low = middle
            else:
                high = middle
        return (low + high) / 2 / scale

    return limit((1 + level) / 2, -1.0), limit((1 - level) / 2, +1.0)


def two_groups(rng, shift, n1, n2):
    return rng.normal(shift, 1, n1), rng.normal(0, 1, n2)


class TheLimitsTest(SimpleTestCase):
    def setUp(self):
        self.calculator = EffectSizeCalculator()
        warnings.simplefilter("ignore")

    def test_the_five_intervals_of_r(self):
        for (d, n1, n2), (lower, upper) in FROM_R.items():
            with self.subTest(d=d, n1=n1, n2=n2):
                ours = self.calculator._noncentral_t_ci(d, n1, n2, 0.95)
                self.assertAlmostEqual(ours[0], lower, places=7)
                self.assertAlmostEqual(ours[1], upper, places=7)

    def test_the_interval_of_an_effect_is_the_noncentral_t_interval(self):
        rng = np.random.default_rng(1121)
        compared = 0
        for shift in (0.0, 0.3, 0.8, 1.5, 3.0, -0.8, -3.0):
            for n1, n2 in ((6, 6), (20, 20), (12, 40), (100, 100)):
                a, b = two_groups(rng, shift, n1, n2)
                result = self.calculator.cohens_d(a, b)
                lower, upper = by_bisection(result.value, n1, n2)
                with self.subTest(shift=shift, n1=n1, n2=n2):
                    self.assertAlmostEqual(result.ci_lower, lower, places=7)
                    self.assertAlmostEqual(result.ci_upper, upper, places=7)
                    self.assertLess(result.ci_lower, result.value)
                    self.assertGreater(result.ci_upper, result.value)
                    self.assertEqual(result.ci_method, CIMethod.NONCENTRAL)
                compared += 1
        self.assertEqual(compared, 28)

    def test_it_is_not_the_interval_that_was_searched_for_d_as_if_it_were_t(self):
        """What the method did until version 1.3.0, written out: the limits were searched for an
        observed t of d. For d = 0.8 and two groups of 50 that search ends below 0."""
        d, n = 0.8, 50
        scale, df = np.sqrt(n * n / (2 * n)), 2 * n - 2

        def searched_for(observed, tail, direction):
            inner, outer = observed, observed + direction
            while (stats.nct.cdf(observed, df, outer) - tail) * (stats.nct.cdf(observed, df, inner) - tail) > 0:
                inner, outer = outer, outer + direction
            low, high = min(inner, outer), max(inner, outer)
            for _ in range(80):
                middle = (low + high) / 2
                low, high = (middle, high) if stats.nct.cdf(observed, df, middle) > tail else (low, middle)
            return (low + high) / 2 / scale

        as_it_was = searched_for(d, 0.975, -1.0), searched_for(d, 0.025, +1.0)
        as_it_is = searched_for(d * scale, 0.975, -1.0), searched_for(d * scale, 0.025, +1.0)
        ours = self.calculator._noncentral_t_ci(d, n, n, 0.95)
        self.assertAlmostEqual(ours[0], as_it_is[0], places=7)
        self.assertAlmostEqual(ours[1], as_it_is[1], places=7)
        self.assertLess(as_it_was[0], 0)                               # the older limits held 0
        self.assertGreater(ours[0], 0.3)                               # the interval of d = 0.8 with 50 a group does not
        self.assertGreater(abs(ours[0] - as_it_was[0]), 0.5)

    def test_exchanging_the_groups_turns_the_interval_round(self):
        rng = np.random.default_rng(1122)
        a, b = two_groups(rng, 0.9, 14, 22)
        one, other = self.calculator.cohens_d(a, b), self.calculator.cohens_d(b, a)
        self.assertAlmostEqual(one.value, -other.value, places=12)
        self.assertAlmostEqual(one.ci_lower, -other.ci_upper, places=7)
        self.assertAlmostEqual(one.ci_upper, -other.ci_lower, places=7)

    def test_hedges_g_takes_the_limits_of_d_with_its_own_correction(self):
        rng = np.random.default_rng(1123)
        a, b = two_groups(rng, 1.1, 9, 11)
        d, g = self.calculator.cohens_d(a, b), self.calculator.hedges_g(a, b)
        correction = 1 - 3 / (4 * (9 + 11 - 2) - 1)
        self.assertAlmostEqual(g.value, d.value * correction, places=12)
        self.assertAlmostEqual(g.ci_lower, d.ci_lower * correction, places=9)
        self.assertAlmostEqual(g.ci_upper, d.ci_upper * correction, places=9)

    def test_glass_delta_takes_the_degrees_of_freedom_of_its_one_standard_deviation(self):
        rng = np.random.default_rng(1127)
        a, b = two_groups(rng, 0.7, 13, 21)
        delta = self.calculator.glass_delta(a, b)
        # the calculator divides by the standard deviation of its first group, which has 12 degrees of freedom
        self.assertEqual(delta.metadata["df"], 12)
        lower, upper = by_bisection(delta.value, 13, 21, df=12)
        self.assertAlmostEqual(delta.ci_lower, lower, places=7)
        self.assertAlmostEqual(delta.ci_upper, upper, places=7)
        pooled = by_bisection(delta.value, 13, 21)
        self.assertGreater(abs(pooled[0] - lower), 1e-3)

    def test_how_often_the_interval_holds_the_true_effect(self):
        """4,000 samples for each design: a 95% interval holds the true effect in about 95% of them.
        Three standard errors of that share are 1.03 points."""
        rng = np.random.default_rng(1124)
        for delta, n1, n2 in ((0.8, 50, 50), (0.5, 200, 200), (1.5, 10, 30)):
            holds = holds_zero = 0
            for _ in range(4000):
                a, b = two_groups(rng, delta, n1, n2)
                result = self.calculator.cohens_d(a, b)
                holds += result.ci_lower <= delta <= result.ci_upper
                holds_zero += result.ci_lower <= 0 <= result.ci_upper
            with self.subTest(delta=delta, n1=n1, n2=n2):
                self.assertGreater(100 * holds / 4000, 95 - 1.04)
                self.assertLess(100 * holds / 4000, 95 + 1.04)
                self.assertLess(100 * holds_zero / 4000, 5)

    def test_a_limit_that_cannot_be_found_is_not_replaced(self):
        """Where the distribution function has no value, there is no interval, and the result says so."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            found = self.calculator._noncentral_t_ci(60.0, 400, 400, 0.95)
        if found is not None:
            # the function has values here on this stack: then the interval holds the effect
            self.assertLess(found[0], 60.0)
            self.assertGreater(found[1], 60.0)

        class NoValue:
            def cdf(self, *args, **kwargs):
                return float("nan")

        import core.effect_sizes as module

        kept = module.nct
        module.nct = NoValue()
        try:
            self.assertIsNone(self.calculator._noncentral_t_ci(0.5, 20, 20, 0.95))
            rng = np.random.default_rng(1125)
            result = self.calculator.cohens_d(*two_groups(rng, 0.5, 20, 20))
        finally:
            module.nct = kept
        self.assertIs(module.nct, stats.nct)
        self.assertEqual((result.ci_lower, result.ci_upper, result.ci_method), (None, None, None))
        self.assertIn("No confidence interval: the limits of the noncentral t distribution could not be found for an effect of this size.",
                      result.warnings)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "interval-of-d"}})
class TheTTestRouteTest(TestCase):
    def test_the_answer_of_the_route_holds_that_interval(self):
        rng = np.random.default_rng(1126)
        a, b = two_groups(rng, 1.0, 16, 24)
        response = Client().post("/api/v1/stats/ttest/", data=json.dumps({"test_type": "two_sample", "data1": a.tolist(), "data2": b.tolist()}),
                                 content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        result = response.json()["high_precision_result"]
        self.assertNotIn("derived_fields_error", result)
        lower, upper = by_bisection(result["cohens_d"], 16, 24)
        self.assertAlmostEqual(result["effect_size_ci"][0], lower, places=7)
        self.assertAlmostEqual(result["effect_size_ci"][1], upper, places=7)
