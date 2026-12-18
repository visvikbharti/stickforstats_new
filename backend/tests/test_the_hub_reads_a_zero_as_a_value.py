"""In the hub, a group coded 0 is a group, and a row whose group cell is empty takes no part.

Five modules of the hub named the groups of a column with a test by truth, which a 0 and an empty
cell both fail: a group coded 0 was shown as "Unknown" or "Missing", and the rows with an empty
cell were counted with it, or were a group of their own. These tests hold the shape of the repair
in the sources, the two examples of the release notes, and its section. What each module asks the
server to test, and each sentence it shows, are held by the tests of the client:
frontend/src/components/statistical-analysis/utils/__tests__/groupCells.test.js and the five files
named *.aGroupCodedZero.test.jsx, *.aCategoryCodedZero.test.jsx and *.aLevelCodedZero.test.jsx.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings
from scipy import stats

ROOT = Path(settings.BASE_DIR).parent
HUB = ROOT / "frontend" / "src" / "components" / "statistical-analysis"
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
TITLE = "\n## In the hub, a group coded 0 is a group, and a row without a group takes no part\n"
MODULES = ("statistical-tests/ParametricTests.jsx", "statistical-tests/NonParametricTests.jsx", "statistical-tests/CategoricalTests.jsx",
           "advanced-stats/TwoWayANOVA.jsx", "advanced-stats/PostHocTests.jsx")
# a cell named by truth: String(row[column] || 'a word')
NAMED_BY_TRUTH = re.compile(r"String\(row\[[^\]]+\]\s*\|\|\s*'")


def one_line(text):
    return " ".join(text.split())


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "hub-zero"}})
class TheHubReadsAZeroAsAValueTest(TestCase):
    def test_the_five_modules_take_their_groups_from_one_place(self):
        for name in MODULES:
            source = (HUB / name).read_text(encoding="utf-8")
            self.assertEqual(source.count("import { groupName, leftOutSentence, rowsThatTakePart } from '../utils/groupCells';"), 1, name)
            self.assertIsNone(NAMED_BY_TRUTH.search(source), name)
            self.assertNotIn("|| 'Unknown'", source, name)
            self.assertNotIn("|| 'Missing'", source, name)
            self.assertIn('data-testid="rows-left-out"', source, name)
            self.assertIn("groupName(row[", source, name)

    def test_what_an_empty_cell_is(self):
        reader = (HUB / "utils" / "groupCells.js").read_text(encoding="utf-8")
        self.assertIn("export const isEmptyCell = (cell) =>\n  cell === null\n  || cell === undefined\n"
                      "  || (typeof cell === 'number' && Number.isNaN(cell))\n  || (typeof cell === 'string' && cell.trim() === '');", reader)
        self.assertIn("export const groupName = (cell) => String(cell);", reader)
        # no test by truth in the reader itself: a 0 would fail it
        self.assertNotIn("||  '", reader)
        self.assertNotIn("!cell", reader)

    def test_the_encoding_lists_the_distinct_values_without_a_test_by_truth(self):
        encoding = (HUB / "utils" / "dataProcessingUtils.js").read_text(encoding="utf-8")
        function = encoding[encoding.index("export const encodeCategorical"):encoding.index("export const getPreprocessingSummary")]
        self.assertIn("import { groupName, isEmptyCell } from './groupCells';", encoding)
        for by_truth in (".filter(v => v)", "if (value &&", "filter(Boolean)"):
            self.assertNotIn(by_truth, function)
        self.assertIn("      if (isEmptyCell(r[col])) return;\n      const name = groupName(r[col]);", function)
        self.assertIn("          if (isEmptyCell(value)) {\n            newRow[newColName] = '';", function)
        self.assertIn("        if (!isEmptyCell(value)) {\n          newRow[col] = distinct[col].indexOf(groupName(value));", function)
        section = one_line(NOTES.read_text(encoding="utf-8").split(TITLE)[1].split("\n## ")[0])
        for sentence in ("One-hot encoding made no column for a category coded 0, so its rows had 0 in every new column, as the rows with an "
                         "empty cell had; label encoding left it as 0, which is the code of the first category.",
                         "Every distinct value gets a column or a code of its own now, 0 included.",
                         "A row with an empty cell has no value in the new columns of one-hot encoding, and keeps its empty cell under label "
                         "encoding."):
            self.assertIn(sentence, section)

    def test_the_two_charts_show_the_rows_with_an_empty_cell_as_a_class_that_says_so(self):
        reader = (HUB / "utils" / "groupCells.js").read_text(encoding="utf-8")
        self.assertIn("export const EMPTY_CELL_LABEL = '(empty cell)';", reader)
        self.assertIn("export const classOfCell = (cell) => (isEmptyCell(cell) ? EMPTY_CELL_LABEL : groupName(cell));", reader)
        for chart in ("ComparativeAnalysis.jsx", "CompositionAnalysis.jsx"):
            source = (HUB / "visualizations" / chart).read_text(encoding="utf-8")
            self.assertEqual(source.count("      const category = classOfCell(row[categoryColumn]);\n"), 1, chart)
            self.assertIsNone(NAMED_BY_TRUTH.search(source), chart)
        section = one_line(NOTES.read_text(encoding="utf-8").split(TITLE)[1].split("\n## ")[0])
        self.assertIn('The category is the class "0" now. A chart describes the file and tests nothing, so it still shows the rows with an '
                      'empty cell: as a class of their own, with the label "(empty cell)".', section)

    def test_no_module_of_the_hub_names_a_cell_by_truth(self):
        found = []
        for path in sorted(HUB.rglob("*")):
            if path.suffix not in (".js", ".jsx") or "__tests__" in path.parts:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
                if NAMED_BY_TRUTH.search(line):
                    found.append(f"{path.relative_to(HUB)}:{number}")
        self.assertEqual(found, [])

    def test_the_upload_still_gives_a_zero_as_a_number_and_an_empty_cell_as_an_empty_text(self):
        upload = (HUB / "data-profiling" / "DataProfiling.jsx").read_text(encoding="utf-8")
        self.assertIn("              obj[header] = !isNaN(numValue) && value !== '' ? numValue : value;\n", upload)

    def test_the_two_examples_of_the_release_notes(self):
        notes = one_line(NOTES.read_text(encoding="utf-8"))
        # the table of the Categorical tab: before, with the eight rows counted with the category 0; now, without them
        p = {}
        for name, table in (("before", [[8, 12], [15, 13]]), ("now", [[14, 6], [8, 12]])):
            response = Client().post("/api/v1/categorical/chi-square/independence/", json.dumps({"contingency_table": table, "alpha": 0.05}),
                                     content_type="application/json")
            self.assertEqual(response.status_code, 200, response.content[:300])
            results = response.json()["results"]
            self.assertFalse(results["yates_correction"])
            p[name] = float(results["p_value"])
            self.assertAlmostEqual(p[name], stats.chi2_contingency(table, correction=False)[1], places=12)
        self.assertEqual((f"{p['before']:.2f}", f"{p['now']:.3f}"), ("0.35", "0.057"))
        self.assertIn("was tested as [[8, 12], [15, 13]], p = 0.35; it is tested as [[14, 6], [8, 12]], p = 0.057.", notes)
        # Student's t-test of the Parametric tab: before, with three rows without a group among the first six; now, the two groups
        zero, high, no_group = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8], [5.2, 5.6, 5.1, 5.9, 5.4, 5.7], [9.1, 8.7, 9.4]
        before = stats.ttest_ind(zero + no_group, high, equal_var=True).pvalue
        now = stats.ttest_ind(zero, high, equal_var=True).pvalue
        self.assertEqual((f"{before:.2f}", f"{now:.7f}"), ("0.81", "0.0000044"))
        self.assertIn("among the first six, p = 0.81; it is computed on the two groups, p = 0.0000044.", notes)

    def test_the_section_of_the_release_notes(self):
        notes = NOTES.read_text(encoding="utf-8")
        self.assertEqual(notes.count(TITLE), 1)
        section = one_line(notes.split(TITLE)[1].split("\n## ")[0])
        for sentence in (
            'A group, a factor level or a category that a file coded as 0 was shown as "Unknown" or "Missing".',
            'A group coded 0 is the group "0" now.',
            "A row whose cell in the group, factor or category column is empty takes no part in that analysis: no group is made for it, "
            "and it joins no other.",
            '"3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty."',
            "They are computed on the groups of the file now.",
            "A row whose measurement is not a number was left out without a word before, and still is.",
        ):
            self.assertIn(sentence, section)
