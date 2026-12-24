"""A value of 0 is shown as a value of 0.

Eight displays of the client tested a number by its truth, which a 0 fails. These tests hold the
shape of each repair in the sources, the tests of the client that show what each display does, and
the section of the release notes with the figures it states. What a display draws or shows is held
by the tests of the client that this file names; a figure that the section gives for version 1.2.0
is computed here from what that code did.
"""
import math
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from scipy import stats

ROOT = Path(settings.BASE_DIR).parent
SOURCES = ROOT / "frontend" / "src"
COMPONENTS = SOURCES / "components"
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
TITLE = "\n## A value of 0 is shown as a value of 0\n"

# for each display: its file, the line that tested a number by its truth, and how often it stood there
BY_TRUTH = (
    ("publication-engine/components/panels/ChartSpecificPanel.jsx", "referenceValue: +e.target.value || 1", 1),
    ("publication-engine/charts/D3ScatterPlot.jsx", "const pts = grp ? data.filter(d => d[groupCol] === grp) : data;", 1),
    ("publication-engine/charts/D3LineChart.jsx", "const pts = (grp ? data.filter(d => d[groupCol] === grp) : data)", 1),
    ("confidence_intervals/visualizations/IntervalVisualization.jsx", "const pointEstimate = result.result.mean ||", 1),
    ("confidence_intervals/visualizations/IntervalVisualization.jsx", "if (!mean || !halfWidth) return null;", 1),
    ("MultiplicityCorrectionPanel/MultiplicityCorrectionPanel.jsx", "{result.effectSize && `, Effect size = ", 1),
    ("sqc/ChartConfigurationStep.jsx", "ControlLimit || ''}", 2),
    ("sqc/ChartConfigurationStep.jsx", "value={configuration.centerLine || ''}", 1),
    ("doe/DesignBuilder.jsx", "value={experimentData[idx]?.[response.name] || ''}", 1),
    ("statistical/educational/SimulationControl.jsx", "value={paramValues[param.id] || param.default}", 3),
)
# the line that stands there now
AS_A_VALUE = (
    ("publication-engine/components/panels/ChartSpecificPanel.jsx", "if (number !== null) update({ referenceValue: number });", 1),
    ("publication-engine/charts/D3ForestPlot.jsx", "const reference = fp.logScale && !(fp.referenceValue > 0) ? null : fp.referenceValue;", 1),
    ("publication-engine/charts/D3ScatterPlot.jsx", "const pts = groupCol ? data.filter(d => classOfCell(d[groupCol]) === grp) : data;", 1),
    ("publication-engine/charts/D3LineChart.jsx", "const pts = (groupCol ? data.filter(d => classOfCell(d[groupCol]) === grp) : data)", 1),
    ("confidence_intervals/visualizations/IntervalVisualization.jsx",
     "const named = [result.result.mean, result.result.proportion, result.result.statistic, result.result.variance]", 1),
    ("confidence_intervals/visualizations/IntervalVisualization.jsx",
     "if (typeof mean !== 'number' || !Number.isFinite(mean) || !(halfWidth > 0)) return null;", 1),
    ("MultiplicityCorrectionPanel/MultiplicityCorrectionPanel.jsx", "{Number.isFinite(result.effectSize) && `, Effect size = ", 1),
    ("sqc/ChartConfigurationStep.jsx", "<TypedNumberField", 3),
    ("doe/DesignBuilder.jsx", "value={experimentData[idx]?.[response.name] ?? ''}", 1),
    ("statistical/educational/SimulationControl.jsx", "value={paramValues[param.id] ?? param.default}", 3),
)
# the tests of the client, a line of each that says what its display does, and how often the line stands there
TESTS = (
    ("publication-engine/components/panels/__tests__/ChartSpecificPanel.theNullValueOfAForestPlot.test.jsx",
     "  expect(line).toBeCloseTo(east, 6);\n", 1),
    ("publication-engine/charts/__tests__/aGroupCodedZero.test.jsx",
     "    expect(legend(svg)).toEqual(['0', '1', '(empty cell)']);\n", 2),
    ("confidence_intervals/visualizations/__tests__/IntervalVisualization.theEstimate.test.jsx",
     "  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual(['0.00']);\n", 3),
    ("MultiplicityCorrectionPanel/__tests__/MultiplicityCorrectionPanel.anEffectSizeOfZero.test.jsx",
     "Original p = 0.0010, Adjusted p = 0.0020, Effect size = 0.000');\n", 1),
    ("sqc/__tests__/ChartConfigurationStep.aControlLimitOfZero.test.jsx",
     "  expect(held()).toEqual([0, 0, 4.2]);\n", 1),
    ("doe/__tests__/DesignBuilder.aResponseOfZero.test.jsx",
     "  expect(yields()).toEqual(['0', '7.5', '', '12']);\n", 1),
    ("statistical/educational/__tests__/SimulationControl.aValueOfZero.test.jsx",
     "  expect(screen.getAllByRole('slider')[0]).toHaveValue('0');\n", 2),
)


def read(relative):
    return (COMPONENTS / relative).read_text(encoding="utf-8")


def one_line(text):
    return " ".join(text.split())


class AValueOfZeroIsShownTest(SimpleTestCase):

    def test_no_display_of_this_change_tests_its_number_by_truth(self):
        for relative, line, _ in BY_TRUTH:
            self.assertNotIn(line, read(relative), relative)
        for relative, line, times in AS_A_VALUE:
            self.assertEqual(read(relative).count(line), times, (relative, line))
        # the fields that hold what was typed are the one field of the project for a number
        for relative in ("publication-engine/components/panels/ChartSpecificPanel.jsx", "sqc/ChartConfigurationStep.jsx",
                         "statistical/educational/SimulationControl.jsx"):
            self.assertRegex(read(relative), r"import TypedNumberField from '(\.\./)+common/TypedNumberField';")
        # the two charts name a group as the hub does
        for relative in ("publication-engine/charts/D3ScatterPlot.jsx", "publication-engine/charts/D3LineChart.jsx"):
            self.assertIn("import { classOfCell } from '../../statistical-analysis/utils/groupCells';", read(relative))
        self.assertIn("export const EMPTY_CELL_LABEL = '(empty cell)';", read("statistical-analysis/utils/groupCells.js"))

    def test_each_display_has_a_test_of_the_client_that_says_what_it_does(self):
        for relative, line, times in TESTS:
            self.assertEqual(read(relative).count(line), times, relative)
        # the charts are drawn by the charting library itself, and the tests read the drawing
        drawn = [relative for relative, _, _ in TESTS if "jest.requireActual('d3/dist/d3.js')" in read(relative)]
        self.assertEqual(len(drawn), 3)
        helper = (SOURCES / "utils/testing/drawnSvg.js").read_text(encoding="utf-8")
        self.assertIn("export const drawn = (svg, selector) => Array.from(svg.querySelectorAll(selector));", helper)


    def test_the_two_sentences_that_a_field_shows(self):
        panel = read("publication-engine/components/panels/ChartSpecificPanel.jsx")
        self.assertIn("export const NO_PLACE_ON_A_LOGARITHMIC_AXIS = 'A logarithmic axis has no place for a value of 0 or below: the null line "
                      "is not drawn.';", panel)
        self.assertIn("export const A_NUMBER_IS_NEEDED = 'Enter a number.';", read("common/TypedNumberField.jsx"))

    def test_what_the_displays_drew_of_a_zero_before_this_change(self):
        # the two charts: the rows of the test, and what `grp ? rows of the group : every row` drew of them
        chart_test = read("publication-engine/charts/__tests__/aGroupCodedZero.test.jsx")
        groups = [None if cell == "null" else int(cell) for cell in re.findall(r"\{ dose: (\w+), time: \d, response: [0-9.]+ \},", chart_test)]
        self.assertEqual(groups, [0, 0, 0, 1, 1, None])
        drawn = sum(sum(1 for cell in groups if cell == group) if group else len(groups) for group in dict.fromkeys(groups))
        self.assertEqual(drawn, 14)
        # the Wilson interval of no success in 30 trials, and the middle of it, which was drawn as the estimate
        z = stats.norm.ppf(0.975)
        n = 30
        centre = (z * z / (2 * n)) / (1 + z * z / n)
        margin = z * math.sqrt(z * z / (4 * n * n)) / (1 + z * z / n)
        lower, upper = max(0.0, centre - margin), centre + margin
        self.assertAlmostEqual(lower, 0.0, places=12)
        self.assertEqual((f"{upper:.4f}", f"{(lower + upper) / 2:.2f}"), ("0.1135", "0.06"))
        calculation = (SOURCES / "utils/statisticalCalculations.js").read_text(encoding="utf-8")
        self.assertIn("    lower: Math.max(0, center - margin),\n    upper: Math.min(1, center + margin),", calculation)
        # the slider of the ANOVA page that can stand at 0, and its default
        page = (SOURCES / "modules/ANOVACompleteModule.jsx").read_text(encoding="utf-8")
        slider = re.search(r"id: 'effectSize',\s+label: 'Effect Size \(Cohen\\'s f\)',\s+type: 'slider',\s+min: (\S+),\s+max: \S+,\s+default: (\S+),", page)
        self.assertIsNotNone(slider)
        self.assertEqual(slider.groups(), ("0", "0.25"))
