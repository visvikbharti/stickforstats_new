"""The release notes of version 1.3.0 say what the code returns.

Every number in the column "Version 1.3.0" of the examples, the sizes, and the sentence under the table are
computed here through the two routes and the engine. The column "Version 1.2.0" was computed with the code of
that version, which cannot be run from this branch. The figures of the known limit are those of
KNOWN_ISSUES.md, which tests/test_known_issues_file.py computes.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings
from scipy import stats

from core.guardian import router

ROOT = Path(settings.BASE_DIR).parent
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
KNOWN = ROOT / "KNOWN_ISSUES.md"
SIGNED, INDEPENDENT, ENGINE = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/mann-whitney/", "/api/v1/autonomous/cascade/"
BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheRankTestsSectionTest(SimpleTestCase):
    def setUp(self):
        self.text = NOTES.read_text(encoding="utf-8")
        self.flat = " ".join(self.text.split())
        self.rows = {line.split("|")[1].strip(): line.split("|")[3].strip() for line in self.text.splitlines()
                     if line.startswith("| ") and not line.startswith("| Sample") and not line.startswith("|---")}

    def _route(self, url, **body):
        response = Client().post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["high_precision_result"]

    def _engine(self, test, data, **declared):
        response = Client().post(ENGINE, json.dumps(dict(test=test, data=data, outcome_type="continuous", **declared)),
                                 content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()["result"]

    def _row(self, starts_with):
        found = [cell for sample, cell in self.rows.items() if sample.startswith(starts_with)]
        self.assertEqual(len(found), 1, starts_with)
        return found[0]

    def test_the_table_has_six_examples(self):
        self.assertEqual(len(self.rows), 6)

    def test_the_sizes(self):
        self.assertEqual((router.SIGNED_RANK_EXACT_UP_TO, router.MANN_WHITNEY_EXACT_BOTH_UP_TO, router.MANN_WHITNEY_EXACT_SMALLER_UP_TO,
                          router.MANN_WHITNEY_EXACT_LARGER_UP_TO), (500, 50, 8, 1000))
        self.assertIn("reports an exact p-value for up to 500 non-zero differences, and the Mann-Whitney test when both groups have at "
                      "most 50 values, or the smaller at most 8 and the larger at most 1,000.", self.flat)

    def test_the_seven_pairs_and_the_pairs_that_do_not_differ(self):
        self.assertIn("before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4", self.flat)
        for scale in (1, 10):
            first, second = [round(v * scale, 6) for v in BEFORE], [round(v * scale, 6) for v in AFTER]
            route = self._route(SIGNED, x=first, y=second)
            engine = self._engine("wilcoxon_signed_rank", {"a": first, "b": second}, matched=True)
            for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
                self.assertEqual(f'{p} in every unit, "{method}"', self._row("Seven pairs"))
        nine = self._route(SIGNED, x=[3] * 9 + [1, 2, 3, 4, 5], y=[3] * 9 + [2, 4, 6, 8, 10])
        self.assertEqual(f'{float(nine["p_value"])}, "{nine["p_value_method"]}"', self._row("Nine pairs"))

    def test_six_positive_and_fifteen_negative_differences(self):
        differences = [1.5] * 6 + [-1.5] * 15
        base = [20.0 + 2.0 * i for i in range(21)]
        first = [b + d for b, d in zip(base, differences)]
        route = self._route(SIGNED, x=first, y=base)
        engine = self._engine("wilcoxon_signed_rank", {"a": first, "b": base}, matched=True)
        for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
            self.assertEqual(f'{p:.4f}, "{method}"', self._row("Six positive"))
        approximate = float(stats.wilcoxon(differences, method="approx").pvalue)
        self.assertIn(f"For 21 differences of one size, 6 of them positive, it gives p = {approximate:.4f}, below the 5% level, where "
                      f"the exact p-value is {float(route['p_value']):.4f}.", self.flat)
        self.assertLess(approximate, 0.05)
        self.assertGreater(float(route["p_value"]), 0.05)

    def test_the_two_mann_whitney_examples(self):
        tied = self._route(INDEPENDENT, group1=[1, 1, 2], group2=[3, 3, 3, 4])
        self.assertEqual(f'{float(tied["p_value"]):.4f}, "{tied["p_value_method"]}"', self._row("[1, 1, 2]"))
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        route = self._route(INDEPENDENT, group1=x, group2=y)
        engine = self._engine("mann_whitney_u", {"a": x, "b": y}, declared_independent=True)
        for p, method in ((float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])):
            self.assertEqual(f'{p:.6f}, "{method}"', self._row("Ten values against ten"))

    def test_a_one_sided_request(self):
        low = [10.1, 11.4, 9.8, 12.3, 10.9, 11.7, 9.5, 12.8, 10.4, 11.1]
        high = [11.2, 12.7, 11.3, 14.0, 12.8, 13.8, 11.8, 15.3, 13.1, 14.0]
        greater = self._route(SIGNED, x=high, y=low, alternative="greater")
        self.assertEqual(f'{float(greater["p_value"]):.5f}, "{greater["p_value_method"]}"', self._row("Ten pairs"))

    def test_the_options_that_are_answered_400(self):
        self.assertIn('answered 400**: `zero_method` "pratt" or "zsplit", `correction` true, `use_continuity` false.', self.flat)
        for url, body in ((SIGNED, dict(x=BEFORE, y=AFTER, zero_method="pratt")), (SIGNED, dict(x=BEFORE, y=AFTER, zero_method="zsplit")),
                          (SIGNED, dict(x=BEFORE, y=AFTER, correction=True)),
                          (INDEPENDENT, dict(group1=[1, 1, 2], group2=[3, 3, 3, 4], use_continuity=False))):
            self.assertEqual(Client().post(url, json.dumps(body), content_type="application/json").status_code, 400, body)

    def test_the_known_limit_is_the_one_of_the_known_issues(self):
        known = " ".join(KNOWN.read_text(encoding="utf-8").split())
        for figure in ("in up to 11.8% of samples; with 9 against 51, in up to 15.0%.", "gets p = 0.020, where the exact"):
            self.assertIn(figure, known)
            self.assertIn(figure, self.flat)
        self.assertIn("where the exact p-value is 0.30.", self.flat)
        self.assertIn("where the exact value is 0.30.", known)
