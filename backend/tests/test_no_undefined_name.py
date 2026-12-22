"""No name in the backend is used without being defined, and the lint run can see every file.

Until v1.3.0 the lint configuration switched the check for undefined names off for four files, which
held thirteen of them. One sat on a route that a request reaches: the regression route answered 500
whenever plots were asked for, because the class it called was never written. The others sat in code
that no request reaches (see "What left" in docs/RELEASE_NOTES_v1.3.0.md for the six view sets of the
quality-control API).

The lint job (flake8, which runs pyflakes) reports an undefined name in any file. This module pins
what makes that true: the configuration switches the check off nowhere. It also sends the request
that used to fail, and checks the one interval method that could not run before.
"""
import configparser
import json
import statistics
from pathlib import Path

import numpy as np
from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings
from django.urls import get_resolver
from scipy import stats

from api.v1.regression_views import NO_PLOT_IS_MADE, HighPrecisionRegressionView
from confidence_intervals.services.bootstrap_service import BootstrapService

BACKEND = Path(settings.BASE_DIR)


class LintConfigurationTest(SimpleTestCase):
    def setUp(self):
        parser = configparser.ConfigParser()
        parser.read(BACKEND / ".flake8", encoding="utf-8")
        self.section = parser["flake8"]

    def _codes(self, option):
        lines = [line.strip() for line in self.section.get(option, "").splitlines()]
        return [line.rstrip(",") for line in lines if line and not line.startswith("#")]

    def test_the_check_for_undefined_names_is_switched_off_nowhere(self):
        for option in ("ignore", "extend-ignore"):
            for code in self._codes(option):
                # "F", "F8" and "F82" would switch F821 off as well
                self.assertFalse("F821".startswith(code), f"{option} switches off {code}")
        for line in self._codes("per-file-ignores"):
            path, _, codes = line.partition(":")
            for code in codes.split(","):
                self.assertFalse("F821".startswith(code.strip()), f"{path} is excused from {code.strip()}")
        self.assertNotIn("select", self.section)          # a list of selected checks could leave it out

    def test_every_excused_file_exists(self):
        """An exclusion for a file that is gone hides nothing today and would hide a new file of that name."""
        for line in self._codes("per-file-ignores"):
            pattern = line.partition(":")[0]
            self.assertTrue(list(BACKEND.glob(pattern.replace("*/", "**/"))), f"no file matches {pattern}")


def regression_paths():
    """Every mounted path that the regression view answers, read from the URL configuration."""
    found = []

    def walk(patterns, prefix):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            elif getattr(pattern.callback, "view_class", None) is HighPrecisionRegressionView:
                found.append("/" + prefix + str(pattern.pattern))

    walk(get_resolver().url_patterns, "")
    return sorted(set(found))


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ARequestForRegressionPlotsTest(SimpleTestCase):
    X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]

    def _post(self, path, y, **options):
        body = {"type": "simple_linear", "X": self.X, "y": y, "options": options}
        return Client().post(path, json.dumps(body), content_type="application/json")

    def test_the_view_is_mounted_on_the_two_routes_and_their_variants(self):
        paths = regression_paths()
        self.assertIn("/api/v1/regression/", paths)
        self.assertIn("/api/v1/stats/regression/", paths)
        self.assertEqual(len(paths), 8, paths)

    def test_a_request_for_plots_is_answered_with_the_regression_and_the_statement_that_none_was_made(self):
        for number, path in enumerate(regression_paths()):
            # other values on every path, so that no answer comes from the cache of another one
            y = [2.1 + number, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1]
            with self.subTest(path=path):
                plain = self._post(path, y)
                asked = self._post(path, y, include_visualization=True)
                self.assertEqual(plain.status_code, 200, plain.content[:300])
                self.assertEqual(asked.status_code, 200, asked.content[:300])
                plain, asked = plain.json(), asked.json()
                self.assertIsNone(asked.pop("visualizations"))
                self.assertEqual(asked.pop("visualizations_note"), NO_PLOT_IS_MADE)
                self.assertNotIn("visualizations", plain)
                self.assertNotIn("visualizations_note", plain)
                self.assertIn("coefficients", plain)
                self.assertEqual(asked, plain)

    def test_the_sentence_says_that_no_plot_was_made(self):
        self.assertTrue(NO_PLOT_IS_MADE.startswith("No plot was made"))


class TheBcaIntervalTest(SimpleTestCase):
    """The bias-corrected and accelerated interval could not run: it used a module it had not imported."""
    DATA = np.array([4.1, 5.3, 2.2, 9.7, 3.3, 6.8, 5.1, 12.4, 4.6, 7.9, 3.8, 5.5, 15.2, 4.9, 6.1, 2.9])

    def _by_hand(self, seed, resamples, level):
        """The same interval from the same resamples, with the normal distribution of the standard
        library in place of scipy's."""
        normal = statistics.NormalDist()
        data, n = self.DATA, self.DATA.size
        np.random.seed(seed)
        means = np.array([data[np.random.randint(0, n, size=n)].mean() for _ in range(resamples)])
        z0 = normal.inv_cdf(float(np.mean(means < data.mean())))
        leave_one_out = np.array([np.delete(data, i).mean() for i in range(n)])
        spread = leave_one_out.mean() - leave_one_out
        a = float((spread ** 3).sum() / (6.0 * (spread ** 2).sum() ** 1.5))
        ends = []
        for tail in ((1.0 - level) / 2.0, 1.0 - (1.0 - level) / 2.0):
            z = z0 + normal.inv_cdf(tail)
            ends.append(float(np.percentile(means, 100.0 * normal.cdf(z0 + z / (1.0 - a * z)))))
        return ends

    def test_the_interval_is_the_one_its_formula_gives(self):
        for seed, resamples, level in ((11, 2000, 0.95), (12, 999, 0.90), (13, 4000, 0.99)):
            with self.subTest(seed=seed):
                result = BootstrapService.bootstrap_ci(self.DATA, confidence_level=level, n_resamples=resamples,
                                                       method="bca", random_seed=seed)
                lower, upper = self._by_hand(seed, resamples, level)
                self.assertEqual(result["interval_type"], "Bootstrap BCa")
                self.assertAlmostEqual(result["lower_bound"], lower, places=10)
                self.assertAlmostEqual(result["upper_bound"], upper, places=10)
                self.assertLess(result["lower_bound"], float(self.DATA.mean()))
                self.assertGreater(result["upper_bound"], float(self.DATA.mean()))

    def test_it_differs_from_the_percentile_interval_on_skewed_data_and_agrees_with_scipy(self):
        ours = BootstrapService.bootstrap_ci(self.DATA, n_resamples=20000, method="bca", random_seed=5)
        percentile = BootstrapService.bootstrap_ci(self.DATA, n_resamples=20000, method="percentile", random_seed=5)
        scipys = stats.bootstrap((self.DATA,), np.mean, n_resamples=20000, confidence_level=0.95, method="BCa",
                                 random_state=np.random.default_rng(5)).confidence_interval
        width = scipys.high - scipys.low
        # other resamples, so the two agree only as far as 20,000 resamples carry: a twentieth of the width
        self.assertLess(abs(ours["lower_bound"] - scipys.low), width / 20)
        self.assertLess(abs(ours["upper_bound"] - scipys.high), width / 20)
        # the data are skewed to the right: the correction moves both ends up, by more than that
        self.assertGreater(ours["upper_bound"] - percentile["upper_bound"], width / 20)
        self.assertGreater(ours["lower_bound"], percentile["lower_bound"])
