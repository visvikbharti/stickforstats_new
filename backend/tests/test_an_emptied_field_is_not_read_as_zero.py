"""A field that is emptied is not read as 0.

Six fields, or groups of fields, read their text with `parseFloat(...) || 0`: an emptied field
became 0 and the page computed from it. These tests hold the shape of the repair in the sources,
the list of the places of the client where a default still stands in the place of what was typed,
and the section of the release notes. What each field holds after keys, and what its page then
does, are held by tests of the client: frontend/src/utils is read by
components/common/__tests__/TypedNumberField.test.jsx, and the three pages by
ParametricTests.theNullValue.test.jsx, AdvancedStatisticalTests.anEmptyPValue.test.jsx and
PowerAnalysisStep.anEmptyEffectSize.test.jsx.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR).parent
SOURCES = ROOT / "frontend" / "src"
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
TITLE = "\n## A field that is emptied is not read as 0\n"
REPAIRED = (
    "components/statistical-analysis/statistical-tests/ParametricTests.jsx",
    "components/statistics/AdvancedStatisticalTests.jsx",
    "components/statistical-analysis/study-design-wizard/steps/PowerAnalysisStep.jsx",
    "components/power-analysis/education/lessons/Lesson05_EffectSize.jsx",
    "components/power-analysis/education/lessons/Lesson09_APrioriVsPostHoc.jsx",
    "components/biophysics-education/lessons/Lesson6_BindingEquilibria.jsx",
    "components/biophysics-education/lessons/Lesson7_DoseResponse.jsx",
)
# a number put in the place of what a field holds: parseFloat(e.target.value) || 0, parseInt(...) || 2, ...
A_DEFAULT_FOR_WHAT_WAS_TYPED = re.compile(r"(?:parseFloat|parseInt|Number)\(e\.target\.value\) \|\| [0-9]")
# The places where it still stands. None is one of the six of this change. Each is a field whose
# default the visitor sees in the field; none was changed here, and a later change takes its line out of this list.
STILL_THERE = [
    "components/Reproducibility/SeedManager.jsx",                                   # a seed
    "components/ResultsDisplay.jsx",                                                # the number of decimals shown
    "components/power-analysis/education/simulations/PowerCurveSimulation.jsx",     # no page loads this file
    "components/statistical-analysis/advanced-stats/EffectSizePower.jsx",           # a number of groups
    "components/statistical-analysis/power-analysis/PowerAnalysisTool.jsx",         # two sample sizes, a number of groups, degrees of freedom
    "components/statistical/CategoricalTests.jsx",                                  # no page loads this file
]


def one_line(text):
    return " ".join(text.split())


class AnEmptiedFieldIsNotReadAsZeroTest(SimpleTestCase):
    def test_the_fields_of_this_change_put_nothing_in_the_place_of_what_was_typed(self):
        for name in REPAIRED:
            source = (SOURCES / name).read_text(encoding="utf-8")
            self.assertIsNone(A_DEFAULT_FOR_WHAT_WAS_TYPED.search(source), name)
            self.assertNotIn("|| 0.08", source, name)

    def test_one_place_reads_the_number_that_a_field_holds(self):
        reader = (SOURCES / "utils" / "typedNumber.js").read_text(encoding="utf-8")
        self.assertIn(r"const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;", reader)
        self.assertIn("  return Number.isFinite(value) ? value : null;", reader)
        self.assertNotIn("parseFloat", reader)
        self.assertNotIn("|| 0", reader)
        field = (SOURCES / "components" / "common" / "TypedNumberField.jsx").read_text(encoding="utf-8")
        self.assertIn("        onNumber(typedNumber(event.target.value));", field)
        self.assertIn("export const A_NUMBER_IS_NEEDED = 'Enter a number.';", field)
        for name in ("components/power-analysis/education/lessons/Lesson05_EffectSize.jsx",
                     "components/biophysics-education/lessons/Lesson6_BindingEquilibria.jsx",
                     "components/biophysics-education/lessons/Lesson7_DoseResponse.jsx"):
            self.assertIn("<TypedNumberField\n", (SOURCES / name).read_text(encoding="utf-8"), name)

    def test_the_places_where_a_default_still_stands_for_what_was_typed(self):
        found = set()
        for path in sorted(SOURCES.rglob("*")):
            if path.suffix not in (".js", ".jsx", ".ts", ".tsx") or "__tests__" in path.parts or ".test." in path.name:
                continue
            if A_DEFAULT_FOR_WHAT_WAS_TYPED.search(path.read_text(encoding="utf-8", errors="replace")):
                found.add(str(path.relative_to(SOURCES)))
        self.assertEqual(sorted(found), STILL_THERE)

    def test_the_section_of_the_release_notes(self):
        notes = NOTES.read_text(encoding="utf-8")
        self.assertEqual(notes.count(TITLE), 1)
        section = one_line(notes.split(TITLE)[1].split("\n## ")[0])
        for sentence in (
            "An emptied field put the test against a null value of 0.",
            'An emptied field was corrected as a p-value of 0: its row read "< 2.2e-16" and "Yes" under every method.',
            'the step called it "small", and asked the server for a power curve and a sample size for an effect of 0.',
            'which printed "Infinity M" for a dissociation constant and "0.00 nM" for an inhibition constant.',
            "Each of these fields holds what was typed now. A field that holds no number gives no number:",
            '("A p-value is above 0 and at most 1.")',
            "the lessons print a dash.",
            "The table of the Multiple Testing tab shows the tests that were corrected.",
        ):
            self.assertIn(sentence, section)
