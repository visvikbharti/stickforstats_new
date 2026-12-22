"""Numbers of the manuscript that no test held until they were made again for the release candidate of version 1.3.0.

Table 3 is held to what paper/replication/reference_agreement.py prints, row by row: the distance in units in the last place
and the agreeing significant digits. The numbers of the limit on the check of similar shapes are held to Part 7 of
paper/replication/guardian_validator_evidence.py, which measures them with fixed seeds. The time that Guardian takes for a
million values is that of one machine on one day, and no test can hold it: it is held to its form and to the script's bound.
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
REPLICATION = ROOT / "paper" / "replication"
MANUSCRIPT = re.sub(r"<!--.*?-->", "", (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8"), flags=re.S)


class TableThreeTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ran = subprocess.run([sys.executable, str(REPLICATION / "reference_agreement.py")], cwd=ROOT, capture_output=True, text=True)
        cls.status, cls.printed = ran.returncode, ran.stdout
        table = MANUSCRIPT[MANUSCRIPT.index("**Table 3."):MANUSCRIPT.index("### Case Study 1")]
        cls.rows = {cells[1].strip(): cells[5].strip() for cells in (line.split("|") for line in table.splitlines() if line.startswith("| ")) if len(cells) > 5}

    def measured(self):
        """For every row that the script prints: the largest distance in units in the last place, and the fewest agreeing digits."""
        found = {}
        for block in re.split(r"\n(?=\[)", self.printed):
            name = re.match(r"\[(.+?)\]\s+metric:", block)
            if not name:
                continue
            distances = [int(n) for n in re.findall(r"float64 ULP distance\s*:\s*(\d+)", block)]
            digits = [float(n) for n in re.findall(r"agreeing significant digits\s*:\s*([\d.]+)", block)]
            found[name.group(1)] = (max(distances) if distances else None, min(digits) if digits else None)
        return found

    def test_the_script_measures_every_row_and_the_table_has_those_rows(self):
        self.assertEqual(self.status, 0, self.printed[-600:])
        self.assertIn("All 11 rows measured.", self.printed)
        self.assertEqual(sorted(self.measured()), sorted(name for name in self.rows if name not in ("Test", "---")))

    def test_every_cell_of_measured_agreement_is_what_the_script_printed(self):
        for name, (distance, digits) in self.measured().items():
            cell = self.rows[name]
            given = re.match(r"(\d+) ULP \(([\d.]+) significant digits\)", cell)
            with self.subTest(row=name):
                if given:
                    self.assertEqual((int(given.group(1)), given.group(2)), (distance, f"{digits:.1f}"), cell)
                elif cell.startswith("0 ULP: identical to the last bit") or cell.startswith("difference exactly zero"):
                    self.assertEqual(distance, 0, cell)
                else:
                    self.assertTrue(cell.startswith("exact by construction"), cell)        # delegated to the reference library
                    self.assertIn("delegated", block_of(self.printed, name).lower())

    def test_the_text_says_how_the_script_asks_the_application(self):
        script = (REPLICATION / "reference_agreement.py").read_text(encoding="utf-8")
        self.assertIn("CLIENT = Client()", script)                                          # Django's test client, in the script's process
        self.assertNotRegex(script, r"requests\.(post|get)\(|urlopen\(")
        self.assertIn("posts a fixed dataset to the routes of the application, inside its own process through Django's test client and "
                      "with no server started", MANUSCRIPT)
        self.assertNotIn("production API endpoint", MANUSCRIPT)


def block_of(printed, name):
    return next(block for block in re.split(r"\n(?=\[)", printed) if block.startswith(f"[{name}]"))


class TheCheckOfSimilarShapesInSmallSamplesTest(SimpleTestCase):
    def test_the_limit_gives_the_rates_that_the_script_measures(self):
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence", REPLICATION / "guardian_validator_evidence.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = script
        spec.loader.exec_module(script)
        self.assertEqual(script.SMALL_SAMPLE_REPLICATES, 1000)
        rates = script.similar_shapes_in_small_samples()
        said = lambda kind, a, b: f"{rates[(kind, a, b)]:.1f}".rstrip("0").rstrip(".")           # noqa: E731
        self.assertIn(f"for two groups of one normal distribution it gave a false alarm in {said('identical', 50, 50)}% of 1,000 replicates at n = 50 "
                      "per group, against a nominal 5%.", MANUSCRIPT)
        self.assertIn("For two lognormal groups whose spread on the log scale differs threefold, the check flags the difference in "
                      f"{said('lognormal', 12, 24)}% of 1,000 replicates at n = 12 versus 24, rising to {said('lognormal', 40, 40)}% at n = 40 per group; "
                      f"for a normal and an exponential group with the same median it is {said('exponential', 30, 30)}% at n = 30, "
                      f"{said('exponential', 120, 120)}% at n = 120 and {said('exponential', 300, 300)}% at n = 300 "
                      "(\x60paper/replication/guardian_validator_evidence.py\x60, Part 7).", MANUSCRIPT)
        # the check is conservative on identical groups, and weak where the groups are small: what the limit says
        self.assertLess(rates[("identical", 50, 50)], 5.0)
        self.assertLess(rates[("lognormal", 12, 24)], rates[("lognormal", 40, 40)])
        self.assertLess(rates[("exponential", 30, 30)], rates[("exponential", 120, 120)])


class TheTimeForAMillionValuesTest(SimpleTestCase):
    def test_the_sentence_has_the_form_of_what_the_script_prints_and_keeps_its_bound(self):
        given = re.search(r"For n = 10\^6\^ per group Guardian answers in ([\d.]+)-([\d.]+) s over three repeats on macOS arm64", MANUSCRIPT)
        self.assertIsNotNone(given)
        low, high = float(given.group(1)), float(given.group(2))
        self.assertLessEqual(low, high)
        self.assertLess(high, 5.0)                                                          # the bound that the script checks
        script = (REPLICATION / "guardian_validator_evidence.py").read_text(encoding="utf-8")
        self.assertIn("n = 1e6 timing, 3 repeats (two groups of 1e6)", script)
