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
    def setUp(self):
        notes = NOTES.read_text(encoding="utf-8")
        start = notes.index(TITLE)
        self.section = notes[start:notes.index("\n## ", start + 1)]
        self.flat = one_line(self.section)
        self.rows = [line for line in self.section.splitlines() if line.startswith("| ") and not line.startswith("| Where")]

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
        self.assertIn("The two charts and the forest plot are tested as they are drawn: the tests run the charting library itself and "
                      "read the shapes of the drawing.", self.flat)
        helper = (SOURCES / "utils/testing/drawnSvg.js").read_text(encoding="utf-8")
        self.assertIn("export const drawn = (svg, selector) => Array.from(svg.querySelectorAll(selector));", helper)

    def test_the_section_names_eight_displays_in_seven_rows(self):
        self.assertIn("Eight displays tested a number by its truth, which a 0 fails:", self.flat)
        self.assertIn("None of them changed a result that was computed.", self.flat)
        self.assertEqual(len(self.rows), 7)
        files = {relative for relative, _, _ in BY_TRUTH}
        self.assertEqual(len(files), 8)
        for where in ("`/publication-plots`, the forest plot: the field \"Null Effect Value\"",
                      "`/publication-plots`, the scatter plot and the line chart with a group column",
                      "the drawing of a confidence interval in the interval calculators",
                      "`/modules/multiplicity`, the report: the line of a significant finding",
                      "`/sqc-analysis`, the custom limits of a control chart",
                      "the design-of-experiments builder, step \"Enter Data\"",
                      "`/modules/anova`, the tab \"Simulations\": a slider, a list or a number field set to 0"):
            self.assertEqual(sum(row.startswith(f"| {where} |") for row in self.rows), 1, where)

    def test_the_figures_of_the_column_of_version_1_2_0(self):
        # the two charts: the rows of the test, and what `grp ? rows of the group : every row` drew of them
        chart_test = read("publication-engine/charts/__tests__/aGroupCodedZero.test.jsx")
        groups = [None if cell == "null" else int(cell) for cell in re.findall(r"\{ dose: (\w+), time: \d, response: [0-9.]+ \},", chart_test)]
        self.assertEqual(groups, [0, 0, 0, 1, 1, None])
        drawn = sum(sum(1 for cell in groups if cell == group) if group else len(groups) for group in dict.fromkeys(groups))
        self.assertEqual(drawn, 14)
        self.assertIn("six rows (three of a group coded 0, two of a group coded 1, one without a group) were drawn as 14 points", self.flat)
        # the interval of no success in 30 trials, and the middle of it, which was drawn as the estimate
        z = stats.norm.ppf(0.975)
        n = 30
        centre = (z * z / (2 * n)) / (1 + z * z / n)
        margin = z * math.sqrt(z * z / (4 * n * n)) / (1 + z * z / n)
        lower, upper = max(0.0, centre - margin), centre + margin
        self.assertAlmostEqual(lower, 0.0, places=12)
        self.assertEqual((f"{upper:.4f}", f"{(lower + upper) / 2:.2f}"), ("0.1135", "0.06"))
        self.assertIn("no success in 30 trials, with the Wilson interval from 0 to 0.1135, was labelled 0.06;", self.flat)
        calculation = (SOURCES / "utils/statisticalCalculations.js").read_text(encoding="utf-8")
        self.assertIn("    lower: Math.max(0, center - margin),\n    upper: Math.min(1, center + margin),", calculation)
        # the report of the multiplicity page: the number 0 printed behind the adjusted p-value
        self.assertEqual("0.0020" + str(0), "0.00200")
        self.assertIn("ended with a stray \"0\" behind the adjusted p-value (\"Adjusted p = 0.00200\" for 0.0020) and named no effect size",
                      self.flat)
        # the slider of the ANOVA page that can stand at 0, and its default
        page = (SOURCES / "modules/ANOVACompleteModule.jsx").read_text(encoding="utf-8")
        slider = re.search(r"id: 'effectSize',\s+label: 'Effect Size \(Cohen\\'s f\)',\s+type: 'slider',\s+min: (\S+),\s+max: \S+,\s+default: (\S+),", page)
        self.assertIsNotNone(slider)
        self.assertEqual(slider.groups(), ("0", "0.25"))
        self.assertIn("the slider \"Effect Size (Cohen's f)\" jumped from 0 back to 0.25", self.flat)

    def test_what_the_section_says_of_version_1_3_0(self):
        for sentence in (
                "the field holds what was typed, and a 0 is the null value 0; a field without a number asks for one and changes nothing; a "
                "logarithmic axis has no place for a value of 0 or below, so the line is then not drawn, and the field says so",
                "each group is drawn with its own rows; the rows without a group are a class of their own, named \"(empty cell)\" in the legend",
                "the estimate is the one that the result names, 0 included; a result that names none gets no marker",
                "the line ends with \", Effect size = 0.000\"",
                "a field shows the limit it holds, 0 included; a field without a number holds none and says that one is needed",
                "the cell shows 0; only a run without a response has an empty cell",
                "the control shows the value it holds"):
            self.assertIn(sentence, self.flat)
        panel = read("publication-engine/components/panels/ChartSpecificPanel.jsx")
        self.assertIn("export const NO_PLACE_ON_A_LOGARITHMIC_AXIS = 'A logarithmic axis has no place for a value of 0 or below: the null line "
                      "is not drawn.';", panel)
        self.assertIn("export const A_NUMBER_IS_NEEDED = 'Enter a number.';", read("common/TypedNumberField.jsx"))
