"""
An assumption that no code checks is not reported as met.

The two chi-square routes answer with a dictionary "assumptions_met". One of its three entries is
computed, the size of the expected counts. The other two, "independence" and "random_sampling",
were the constant True for every table: nothing in a table of counts says whether its observations
are independent or how they were sampled, and nothing looked. They are None now, which is what an
assumption that was not assessed reads everywhere else.
"""

import json
import pathlib

from django.test import TestCase, override_settings

from core.hp_categorical_comprehensive import HighPrecisionCategorical

INDEPENDENCE = "/api/v1/categorical/chi-square/independence/"
GOODNESS = "/api/v1/categorical/chi-square/goodness/"
REPOSITORY = pathlib.Path(__file__).resolve().parents[2]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheTwoChiSquareRoutesTest(TestCase):
    def met(self, url, body):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["results"]["assumptions_met"]

    def test_the_test_of_independence(self):
        # every expected count above 5, and a table whose expected counts are small
        for table, large_enough in (([[30, 20], [18, 32]], True), ([[3, 1], [1, 4]], False)):
            with self.subTest(table=table):
                self.assertEqual(self.met(INDEPENDENCE, {"contingency_table": table}),
                                 {"expected_frequencies_ge_5": large_enough, "independence": None, "random_sampling": None})

    def test_the_test_of_goodness_of_fit(self):
        for observed, large_enough in (([10, 15, 20, 25], True), ([1, 2, 3, 4], False)):
            with self.subTest(observed=observed):
                self.assertEqual(self.met(GOODNESS, {"observed": observed}),
                                 {"expected_frequencies_ge_5": large_enough, "independence": None, "random_sampling": None})

    def test_what_is_recommended_still_follows_the_expected_counts(self):
        sparse = self.client.post(INDEPENDENCE, json.dumps({"contingency_table": [[3, 1], [1, 4]]}), content_type="application/json").json()
        large = self.client.post(INDEPENDENCE, json.dumps({"contingency_table": [[30, 20], [18, 32]]}), content_type="application/json").json()
        self.assertIn("Consider Fisher's exact test for small expected frequencies", sparse["results"]["recommendations"])
        self.assertNotIn("Consider Fisher's exact test for small expected frequencies", large["results"]["recommendations"])


class NoEntryIsAConstantTest(TestCase):
    def test_every_entry_that_is_true_or_false_is_computed(self):
        calculator = HighPrecisionCategorical()
        results = [calculator.chi_square_independence([[30, 20], [18, 32]]), calculator.chi_square_independence([[3, 1], [1, 4]]),
                   calculator.chi_square_goodness_of_fit([10, 15, 20, 25]), calculator.chi_square_goodness_of_fit([1, 2, 3, 4])]
        said = {}
        for result in results:
            for name, value in result.assumptions_met.items():
                said.setdefault(name, set()).add(value)
        # an entry that is computed takes both values over these four tables; one that is not assessed is None in all
        self.assertEqual(said, {"expected_frequencies_ge_5": {True, False}, "independence": {None}, "random_sampling": {None}})

    def test_the_release_notes_have_the_line(self):
        notes = " ".join((REPOSITORY / "docs" / "RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.assertIn('Fixed: the two chi-square routes answered `"independence": true` and `"random_sampling": true` under '
                      "`assumptions_met` for every table, although nothing checks either. Both are `null` now;", notes)
