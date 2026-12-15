"""
Table 1 and Fig. 2 of the manuscript follow the registry of Guardian's procedures.

Table 1 was typed: seven test types, with the columns "Size" and "Modal" for two validators that
are run for no test. Fig. 2 listed nine validators and ended in "Recommend Alternative". Both are
written from ``core.guardian.procedures`` now: Table 1 by
``paper/replication/table_1_from_the_registry.py``, a row for every procedure and a column for
every kind of check; Fig. 2 by ``fig2_guardian_flowchart`` of the figure script, which lists the
same kinds of check under the same names and ends in a stop or in the test with its findings.
These tests fail when the manuscript's table is not the one the script writes.
"""

import dataclasses
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from core.guardian import procedures
from core.management.commands import write_guardian_checks

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
MANUSCRIPT = PAPER / "manuscript.md"
FIGURES = ROOT / "paper" / "plos_compbio" / "figures" / "generate_figures.py"

_spec = importlib.util.spec_from_file_location("table_1_from_the_registry", ROOT / "paper" / "replication" / "table_1_from_the_registry.py")
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def rows_of(table):
    """The rows of the table: the test, then its cells."""
    lines = [line for line in table.splitlines() if line.startswith("| ")][1:]
    return {cells[0]: cells[1:] for cells in ([cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines)}


def head_of(table):
    return [cell.strip() for cell in [line for line in table.splitlines() if line.startswith("| Test |")][0].strip().strip("|").split("|")][1:]


def without_diagnostic(registry, key, name):
    """The registry with the diagnostic of one assumption of one procedure taken away."""
    spec = registry[key]
    assumptions = tuple(dataclasses.replace(a, diagnostic=None) if a.name == name else a for a in spec.assumptions)
    return {**registry, key: dataclasses.replace(spec, assumptions=assumptions)}


class Table1IsTheRegistry(unittest.TestCase):

    def setUp(self):
        self.text = MANUSCRIPT.read_text(encoding="utf-8")
        try:
            self.table = script.render(procedures.REGISTRY, procedures.BOUND)
        except ValueError as stopped:
            self.fail(f"the script does not write the table from the registry as it is: {stopped}")

    def test_the_manuscript_holds_the_table_that_the_script_writes(self):
        self.assertEqual(self.text.count(self.table), 1)
        self.assertEqual(script.replace_in(self.text, self.table), self.text)
        self.assertEqual(script.render(), self.table)

    def test_its_columns_are_the_kinds_of_check_that_the_landing_page_counts(self):
        counted = write_guardian_checks.checks(procedures.REGISTRY)
        kinds = script.kinds_of_check(procedures.REGISTRY, procedures.BOUND)
        self.assertEqual(list(kinds), [check["name"] for check in counted["checks"]])
        self.assertEqual(len(kinds), 12)
        self.assertEqual(head_of(self.table), [script.HEAD[name][0] for name in kinds])
        self.assertEqual(sorted(script.HEAD), sorted(kinds))
        # the last row counts the procedures that have each check, as the landing page does
        self.assertEqual(rows_of(self.table)["*Procedures with the check*"], [str(check["tests"]) for check in counted["checks"]])
        self.assertIn(f"One row for each of the {len(procedures.REGISTRY)} procedures of the registry", self.table)
        self.assertIn(f"one column for each of the {len(kinds)} kinds of check", self.table)

    def test_a_cell_is_marked_where_an_assumption_of_the_procedure_has_a_diagnostic_of_that_kind(self):
        rows = rows_of(self.table)
        kinds = list(script.kinds_of_check(procedures.REGISTRY, procedures.BOUND))
        self.assertEqual(list(rows)[:-1], [spec.label for spec in procedures.REGISTRY.values()])
        marked = 0
        for spec in procedures.REGISTRY.values():
            has = {procedures.BOUND.get(a.diagnostic, a.name) for a in spec.assumptions if a.diagnostic is not None}
            self.assertEqual(rows[spec.label], ["X" if kind in has else "" for kind in kinds], spec.key)
            marked += len(has)
        self.assertEqual(marked, sum(int(count) for count in rows["*Procedures with the check*"]))
        # two examples, read in the registry: the one-sample t-test has no check of the outcome type, and Welch's t-test has one
        self.assertEqual(rows["One-sample t-test"][kinds.index("outcome_type")], "")
        self.assertEqual(rows["Welch's t-test"][kinds.index("outcome_type")], "X")

    def test_an_assumption_without_a_diagnostic_is_in_no_column(self):
        # (the columns stand in the order in which the registry first has each kind, so the cells are read by their kind)
        def by_kind(registry):
            kinds = list(script.kinds_of_check(registry, procedures.BOUND))
            return {label: dict(zip(kinds, cells)) for label, cells in rows_of(script.render(registry, procedures.BOUND)).items()}
        before, after = by_kind(procedures.REGISTRY), by_kind(without_diagnostic(procedures.REGISTRY, "pearson", "linearity"))
        self.assertEqual((before["Pearson correlation"]["linearity"], after["Pearson correlation"]["linearity"]), ("X", ""))
        self.assertEqual(int(after["*Procedures with the check*"]["linearity"]), int(before["*Procedures with the check*"]["linearity"]) - 1)
        differing = [label for label in before if before[label] != after[label]]
        self.assertEqual(differing, ["Pearson correlation", "*Procedures with the check*"])
        # Spearman's rho has an assumption that has no check: its row has the check of the rows and no other
        self.assertEqual({kind for kind, cell in before["Spearman rank correlation"].items() if cell}, {"independence"})
        self.assertEqual([a.name for a in procedures.REGISTRY["spearman"].assumptions if a.diagnostic is None], ["monotonic_relationship"])

    def test_a_procedure_with_two_assumptions_of_one_kind_is_counted_once(self):
        spec = procedures.REGISTRY["pearson"]
        normality = next(a for a in spec.assumptions if a.name == "normality")
        twice = {**procedures.REGISTRY, "pearson": dataclasses.replace(spec, assumptions=spec.assumptions + (dataclasses.replace(normality, name="normality_again"),))}
        self.assertEqual(script.kinds_of_check(twice, procedures.BOUND)["normality"].count("pearson"), 1)
        self.assertEqual(rows_of(script.render(twice, procedures.BOUND)), rows_of(self.table))

    def test_a_diagnostic_reports_under_its_bound_name(self):
        # with nothing bound, every diagnostic would be a column of its own, and the script has no name for those
        try:
            script.render(procedures.REGISTRY, {})
        except ValueError as stopped:
            self.assertIn("a kind of check has no name for the head of Table 1", str(stopped))
        except Exception as other:
            self.fail(f"the script did not say that a kind of check has no name: {other!r}")
        else:
            self.fail("the script wrote a table with a kind of check that has no name")
        self.assertGreater(len(script.kinds_of_check(procedures.REGISTRY, {})), 12)

    def test_the_typed_table_is_gone(self):
        for gone in ("Assumption requirements by test type", "| Test | Norm | Var | Indep | Outl | Size | Modal |", "GuardianCore.test_requirements",
                     "Neither\nrequirement is the sample-size validator", "the seven test types exercised"):
            self.assertNotIn(gone, self.text)
        self.assertEqual(len(re.findall(r"^\*\*Table 1\. ", self.text, re.M)), 1)
        self.assertLess(self.text.index("**Table 1. The checks that each test has.**"), self.text.index("**Table 2. "))

    def test_a_table_that_was_changed_by_hand_is_not_the_scripts(self):
        by_hand = self.text.replace("| Kendall's tau | X |  |", "| Kendall's tau | X | X |", 1)
        self.assertNotEqual(by_hand, self.text)
        self.assertEqual(by_hand.count(self.table), 0)
        self.assertEqual(script.replace_in(by_hand, self.table), self.text)
        with self.assertRaisesRegex(ValueError, "the two marker lines of Table 1"):
            script.replace_in(self.text.replace(script.ENDS, ""), self.table)


class TheCaptionOfFig2(unittest.TestCase):

    def test_it_says_what_the_figure_shows_and_counts_what_the_registry_holds(self):
        text = MANUSCRIPT.read_text(encoding="utf-8")
        captions = re.findall(r"!\[\*\*Fig\. 2\. (.*?)\]\((figures/[^)]*)\)", text)
        self.assertEqual(len(captions), 1)
        caption, file = captions[0]
        kinds = script.kinds_of_check(procedures.REGISTRY, procedures.BOUND)
        self.assertTrue(caption.startswith("Guardian's workflow.** For the requested test Guardian takes the assumptions from its registry"))
        self.assertIn(f"{len(kinds)} kinds of assumption check for the {len(procedures.REGISTRY)} procedures (Table 1)", caption)
        self.assertIn("A finding that stops the test ends the request: the answer says why and, where the rule names one, names the test that fits.", caption)
        self.assertIn("The one computation that takes the place of a requested one is the exact test for a sparse 2 x 2 table (Table 2).", caption)
        for gone in ("re-routing", "nonparametric alternative", "confidence score", "critical", "validators"):
            self.assertNotIn(gone, caption)
        self.assertEqual(file, "figures/fig2_guardian_flowchart.png")
        self.assertTrue((PAPER / file).is_file())
        # the one substitution of the caption is the one of the registry
        rerouted = [(spec.label, procedures.REGISTRY[a.alternative].label) for spec in procedures.REGISTRY.values() for a in spec.assumptions
                    if a.on_violation == "reroute"]
        self.assertEqual(rerouted, [("Chi-square test of independence", "Fisher's exact test")])


try:
    import matplotlib  # noqa: F401  (the figure script needs it; the server does not)
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


@unittest.skipUnless(HAS_MATPLOTLIB, "matplotlib is not installed here")
class Fig2IsDrawnFromTheRegistry(unittest.TestCase):

    def setUp(self):
        spec = importlib.util.spec_from_file_location("generate_figures", FIGURES)
        self.figures = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.figures)

    def test_it_holds_its_seven_boxes_and_no_list_of_the_kinds_of_check(self):
        with tempfile.TemporaryDirectory() as folder:
            drawn = self.figures.fig2_guardian_flowchart(folder)
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["fig2_guardian_flowchart.pdf", "fig2_guardian_flowchart.png"])
        # every text of the figure: the seven boxes and the two words at the arrows of the question
        written = [text for text in drawn["texts"] if text]
        self.assertEqual(written, list(self.figures.FIG2.values()) + ["No", "Yes"])
        # the kinds of check are in Table 1, to which the caption points, and none of them is named in the figure
        kinds = [script.HEAD[name][1] for name in script.kinds_of_check(procedures.REGISTRY, procedures.BOUND)]
        self.assertEqual(len(kinds), 12)
        in_the_figure = " ".join(written).lower()
        for kind in kinds:
            self.assertNotIn(kind.lower(), in_the_figure, kind)
        for gone in ("kinds of check", "2 x 2", "exact test", "sparse"):
            self.assertNotIn(gone, in_the_figure)
        caption = re.findall(r"!\[\*\*Fig\. 2\. (.*?)\]\(figures/", MANUSCRIPT.read_text(encoding="utf-8"))[0]
        self.assertIn(f"{len(kinds)} kinds of assumption check for the {len(procedures.REGISTRY)} procedures (Table 1)", caption)
        self.assertIn("The one computation that takes the place of a requested one is the exact test for a sparse 2 x 2 table (Table 2).", caption)
        # the files of the manuscript are those that the script draws today: the stored picture has the size of a new one
        stored = (PAPER / "figures" / "fig2_guardian_flowchart.png").read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            self.figures.fig2_guardian_flowchart(folder)
            again = (Path(folder) / "fig2_guardian_flowchart.png").read_bytes()
        self.assertEqual(stored[16:24], again[16:24])                 # the width and the height of the picture, in pixels

    def test_it_ends_in_a_stop_or_in_the_test_with_its_findings_and_recommends_nothing(self):
        boxes = self.figures.FIG2
        self.assertEqual(list(boxes), ["request", "assumptions", "checks", "question", "runs", "stops", "answer"])
        self.assertEqual(boxes["question"], "Does a finding\nstop the test?")
        self.assertEqual(boxes["stops"], "The test is not run.\nThe answer says why and,\nwhere the rule names one,\nnames the test that fits.")
        self.assertEqual(boxes["runs"], "The test is run.\nThe findings are reported\nwith the result.")
        source = FIGURES.read_text(encoding="utf-8")
        self.assertNotIn("def the_kinds_of_check", source)             # the figure reads nothing from the registry any more
        function = source[source.index("FIG2 = {"):source.index("# Figure 1: Architecture Diagram")]
        self.assertNotIn("kinds", function)
        for gone in ("Recommend", "Validators", "critical", "Confidence", "_live_validator_labels", "_VALIDATOR_LABELS", "set_title("):
            self.assertNotIn(gone, function + "\n".join(boxes.values()))
        self.assertNotIn("_VALIDATOR_LABELS", source)
        self.assertNotIn("def _live_validator_labels", source)
