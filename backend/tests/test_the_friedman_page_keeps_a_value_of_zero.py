"""The Friedman test of /modules/nonparametric-real keeps a subject who has a value of 0.

The page builds one row for each subject from the values under the conditions. It read a value of
0 as a missing value, so a subject with a 0 under any condition was left out of the request and
the test was computed on the others without a word. These tests hold the line of the page that
builds the rows, the two answers of the route that the release notes quote, and the section of the
release notes. What the page sends is read by a test of the client:
frontend/src/modules/__tests__/NonParametricFriedman.aValueOfZero.test.jsx.

Since the fields of the page hold their text (test_the_fields_of_the_nonparametric_page.py), a row
is line i of every field, and fields of different lengths are refused before a row is built.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings
from scipy import stats

ROOT = Path(settings.BASE_DIR).parent
PAGE = ROOT / "frontend/src/modules/NonParametricTestsRealProfessional.jsx"
NOTES = ROOT / "docs/RELEASE_NOTES_v1.3.0.md"
# eight subjects under three conditions; the second subject has a 0 under the first condition
CONDITIONS = [[3, 0, 5, 4, 6, 2, 7, 1], [5, 2, 6, 6, 7, 4, 9, 3], [8, 4, 9, 7, 9, 6, 12, 5]]
EIGHT = [list(row) for row in zip(*CONDITIONS)]
SEVEN = [row for subject, row in enumerate(EIGHT) if subject != 1]


def one_line(text):
    return " ".join(text.split())


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "friedman-zero"}})
class TheFriedmanPageKeepsAValueOfZeroTest(TestCase):
    def _p(self, rows):
        response = Client().post("/api/v1/nonparametric/friedman/", json.dumps({"measurements": rows}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertEqual(results["sample_sizes"], [len(rows), 3])
        return float(results["p_value"])

    def test_the_page_builds_a_row_from_line_i_of_every_field_and_tests_no_value_by_truth(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn("const rowsOfSubjects = columns[0].map((_, subject) => columns.map((column) => column[subject]));", page)
        self.assertIn("            rowsOfSubjects,\n", page)
        # the rows are built only after every field was read and found to hold the same number of values
        self.assertIn("selectedTest === 'wilcoxon' || selectedTest === 'friedman'\n    );\n    if (read.refusal) {", page)
        # no value of a subject is tested by truth any more: a 0 would fail such a test
        for by_truth in ("g.values[i] || null", "g.values[i] ||", "|| null).filter", ".filter(v => v)", ".filter(Boolean)"):
            self.assertNotIn(by_truth, page)

    def test_the_two_answers_that_the_release_notes_quote(self):
        with_the_subject, without = self._p(EIGHT), self._p(SEVEN)
        self.assertAlmostEqual(with_the_subject, stats.friedmanchisquare(*CONDITIONS).pvalue, places=12)
        self.assertAlmostEqual(without, stats.friedmanchisquare(*[list(column) for column in zip(*SEVEN)]).pvalue, places=12)
        self.assertEqual((f"{without:.5f}", f"{with_the_subject:.5f}"), ("0.00091", "0.00034"))
        notes = one_line(NOTES.read_text(encoding="utf-8"))
        self.assertIn("the page sent seven rows and the answer was the test of the seven, p = 0.00091; it sends eight, and the answer is "
                      "the test of the eight, p = 0.00034.", notes)

    def test_the_section_of_the_release_notes(self):
        notes = NOTES.read_text(encoding="utf-8")
        self.assertEqual(notes.count("\n## The Friedman test of the non-parametric page keeps a subject who has a value of 0\n"), 1)
        section = one_line(notes.split("\n## The Friedman test of the non-parametric page keeps a subject who has a value of 0\n")[1].split("\n## ")[0])
        for sentence in ("On `/modules/nonparametric-real` the Friedman test builds one row for each subject",
                         "A value of 0 is a value now, and its subject is sent with the others.",
                         "A result changes where the data hold a 0.",
                         "No subject is left out any more: conditions with different numbers of values are refused"):
            self.assertIn(sentence, section)
