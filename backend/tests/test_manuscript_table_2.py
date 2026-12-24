"""
Table 2 of the manuscript is the registry of Guardian's procedures, written out.

The table said which test the engine ran instead of the requested one. It was typed, and it
did not say what the code did: Welch's t-test stood in it as a step that was checked again for
equal variances and passed on to the Mann-Whitney test. The table is now written by
``paper/replication/table_2_from_the_registry.py`` from ``core.guardian.procedures.REGISTRY``,
and these tests fail when the manuscript's table is not the one the script writes.
"""

import dataclasses
import importlib.util
import unittest
from pathlib import Path

from core.guardian import procedures

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"

_spec = importlib.util.spec_from_file_location("table_2_from_the_registry", ROOT / "paper" / "replication" / "table_2_from_the_registry.py")
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def rows_of(table):
    """The rows of the table: the test, then its five cells."""
    lines = [line for line in table.splitlines() if line.startswith("| ")][1:]
    return {cells[0]: cells[1:] for cells in ([cell.strip() for cell in line.strip("|").split("|")] for line in lines)}


def with_assumption(registry, key, name, **changed):
    """The registry with one assumption of one procedure changed."""
    spec = registry[key]
    assumptions = tuple(dataclasses.replace(a, **changed) if a.name == name else a for a in spec.assumptions)
    return {**registry, key: dataclasses.replace(spec, assumptions=assumptions)}


class Table2IsTheRegistry(unittest.TestCase):

    def test_the_table_in_the_manuscript_is_the_one_the_script_writes(self):
        text = MANUSCRIPT.read_text(encoding="utf-8")
        self.assertEqual(text.count(script.BEGINS), 1)
        self.assertEqual(text.count(script.ENDS), 1)
        in_the_manuscript = text[text.index(script.BEGINS):text.index(script.ENDS) + len(script.ENDS)]
        self.assertEqual(in_the_manuscript, script.render(procedures.REGISTRY))
        self.assertEqual(script.replace_in(text, script.render()), text)
        self.assertEqual(text.count("**Table 2."), 1)

    def test_a_row_for_every_procedure_in_the_order_of_the_registry(self):
        table = script.render(procedures.REGISTRY)
        self.assertEqual(list(rows_of(table)), [spec.label for spec in procedures.REGISTRY.values()])
        self.assertEqual(len(rows_of(table)), 18)
        self.assertIn("One row for each of the 18 procedures of the registry", table)
        self.assertEqual(script.render({key: procedures.REGISTRY[key] for key in ("welch_t", "paired_t", "mann_whitney_u", "wilcoxon_signed_rank")}).count("\n| "), 4 + 1)
        self.assertIn("One row for each of the 4 procedures", script.render({key: procedures.REGISTRY[key] for key in ("welch_t", "paired_t", "mann_whitney_u", "wilcoxon_signed_rank")}))

    def test_every_assumption_of_a_procedure_stands_once_in_its_row(self):
        table = rows_of(script.render(procedures.REGISTRY))
        entries = 0
        for spec in procedures.REGISTRY.values():
            cells = table[spec.label]
            self.assertEqual(len(cells), 5, spec.key)
            standing = [entry.split(" (", 1)[0] for cell in cells for entry in cell.split("; ") if entry]
            self.assertEqual(sorted(standing), sorted(script.ASSUMPTION[a.name] for a in spec.assumptions), spec.key)
            entries += len(standing)
        self.assertEqual(entries, 59)
        self.assertEqual(set(script.ASSUMPTION), {a.name for spec in procedures.REGISTRY.values() for a in spec.assumptions})

    def test_five_rows_as_they_read(self):
        table = rows_of(script.render(procedures.REGISTRY))
        self.assertEqual(table["Welch's t-test"], [
            "independent units (Paired t-test); outcome type (Mann-Whitney U test)", "",
            "normality (Mann-Whitney U test); outliers", "equal variances", ""])
        self.assertEqual(table["Student's t-test (equal variances)"], [
            "independent units (Paired t-test); outcome type (Mann-Whitney U test)", "",
            "normality (Mann-Whitney U test); equal variances (Welch's t-test); outliers", "", ""])
        self.assertEqual(table["Paired t-test"], [
            "complete matching (Welch's t-test); outcome type (Wilcoxon signed-rank test)", "",
            "normality of the differences (Wilcoxon signed-rank test); outliers among the differences", "", ""])
        self.assertEqual(table["Wilcoxon signed-rank test"], [
            "complete matching (Mann-Whitney U test)", "", "smallest attainable exact p-value", "", "symmetry of the differences"])
        self.assertEqual(table["Chi-square test of independence"], [
            "independent rows", "expected counts (Fisher's exact test)", "", "", ""])

    def test_each_column_is_what_a_violation_does(self):
        table = rows_of(script.render(procedures.REGISTRY))
        for spec in procedures.REGISTRY.values():
            stops, exact, reported, information, no_diagnostic = (
                {entry.split(" (", 1)[0] for entry in cell.split("; ") if entry} for cell in table[spec.label])
            expected = {"stop": set(), "reroute": set(), "warn": set(), "inform": set(), None: set()}
            for a in spec.assumptions:
                expected[a.on_violation if a.diagnostic else None].add(script.ASSUMPTION[a.name])
            self.assertEqual((stops, exact, reported, information, no_diagnostic),
                             (expected["stop"], expected["reroute"], expected["warn"], expected["inform"], expected[None]), spec.key)

    def test_the_test_named_after_a_stop_is_the_counterpart_of_the_procedure(self):
        table = rows_of(script.render(procedures.REGISTRY))
        label = {spec.key: spec.label for spec in procedures.REGISTRY.values()}
        for spec in procedures.REGISTRY.values():
            named = dict(entry.rstrip(")").split(" (", 1) for entry in table[spec.label][0].split("; ") if " (" in entry)
            named = {words: test.split(" (")[0] for words, test in named.items()}
            expected = {}
            for words, counterpart in (("independent units", spec.blocked_counterpart), ("complete matching", spec.independent_counterpart),
                                       ("outcome type", spec.rank_counterpart)):
                declared = any(script.ASSUMPTION[a.name] == words for a in spec.assumptions)
                if declared and counterpart:
                    expected[words] = label[counterpart].split(" (")[0]
            self.assertEqual(named, expected, spec.key)

    def test_the_table_follows_a_registry_that_changes(self):
        changed = with_assumption(procedures.REGISTRY, "welch_t", "equal_variance", on_violation="warn", alternative="mann_whitney_u")
        row = rows_of(script.render(changed))["Welch's t-test"]
        self.assertEqual(row[2:4], ["normality (Mann-Whitney U test); equal variances (Mann-Whitney U test); outliers", ""])

        changed = with_assumption(procedures.REGISTRY, "pearson", "linearity", diagnostic=None)
        row = rows_of(script.render(changed))["Pearson correlation"]
        self.assertEqual((row[2], row[4]), ("normality (Spearman rank correlation); outliers", "linearity"))

        changed = with_assumption(procedures.REGISTRY, "fisher_exact", "table_is_2x2", on_violation="inform")
        row = rows_of(script.render(changed))["Fisher's exact test"]
        self.assertEqual((row[0], row[3]), ("independent rows", "a 2 x 2 table"))

        changed = {**procedures.REGISTRY, "welch_t": dataclasses.replace(procedures.REGISTRY["welch_t"], blocked_counterpart="wilcoxon_signed_rank", rank_counterpart=None)}
        self.assertEqual(rows_of(script.render(changed))["Welch's t-test"][0], "independent units (Wilcoxon signed-rank test); outcome type")

        with self.assertRaises(ValueError):
            script.render(with_assumption(procedures.REGISTRY, "welch_t", "outliers", on_violation="ignore"))

    def test_the_script_writes_the_table_between_its_two_lines_and_nowhere_else(self):
        table = script.render(procedures.REGISTRY)
        old = "before\n" + script.BEGINS + "\nan older table\n" + script.ENDS + "\nafter\n"
        self.assertEqual(script.replace_in(old, table), "before\n" + table + "\nafter\n")
        for text in ("no table here", script.BEGINS + " and no end", script.ENDS + " before " + script.BEGINS,
                     script.BEGINS + script.ENDS + script.BEGINS + script.ENDS, script.BEGINS + script.ENDS + script.ENDS,
                     script.BEGINS + script.BEGINS + script.ENDS):
            with self.assertRaises(ValueError):
                script.replace_in(text, table)


if __name__ == "__main__":
    unittest.main()
