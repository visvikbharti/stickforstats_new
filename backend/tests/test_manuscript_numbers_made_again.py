"""Numbers of the manuscript that no test held until they were made again for the release candidate of version 1.3.0.

Table 3 is held to what paper/replication/reference_agreement.py prints, row by row: the distance in units in the last place
and the agreeing significant digits. The numbers of the limit on the check of similar shapes are held to Part 7 of
paper/replication/guardian_validator_evidence.py, which measures them with fixed seeds. The time that Guardian takes for a
million values is that of one machine on one day, and no test can hold it: it is held to its form and to the script's bound.
Sections S1.3 and S1.5 of Additional file 1 are held to the scripts that write them, and its paragraph on provenance to one version.
"""
import csv
import hashlib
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


class SectionsS13AndS15AreWhatTheirScriptsWriteTest(SimpleTestCase):
    """Section S1.3 is Guardian's answers for three files written by R; section S1.5 is the file that the benchmark stores."""

    ADDITIONAL = (ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md").read_text(encoding="utf-8")

    @staticmethod
    def script(name):
        spec = importlib.util.spec_from_file_location(name, REPLICATION / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def between(self, module):
        return self.ADDITIONAL[self.ADDITIONAL.index(module.BEGINS):self.ADDITIONAL.index(module.ENDS) + len(module.ENDS)]

    def test_section_s1_3_is_what_guardian_answers_now(self):
        module = self.script("s1_3_guardian_on_three_r_datasets")
        section = module.render()
        self.assertEqual(self.between(module), section)
        self.assertEqual(self.ADDITIONAL.count(module.BEGINS), 1)
        # the three files are those that R wrote: the section gives their SHA-256, and the bytes are held here
        for name, digest in (("mtcars", "439ba335c3d28dd0c1871f75bdffb389d5a3b23cf703275566700140c9523ae5"),
                             ("ToothGrowth", "443c1ac5d1b7bec0cb5be80d6cd84abff169e4e6c2864f1e86bca7fc3b86749d"),
                             ("PlantGrowth", "22d383c8996e72b7db5eaa0d51c882a2cfdef1fb2aff999f80d81e3e5058c26b")):
            self.assertEqual(hashlib.sha256((module.DATA / f"{name}.csv").read_bytes()).hexdigest(), digest)
            self.assertIn(digest, section)
        # nothing of version 1.2.0 stands in the section
        whole = self.ADDITIONAL[self.ADDITIONAL.index("## S1.3 "):self.ADDITIONAL.index("## S1.4 ")]
        whole = re.sub(r"<!--.*?-->", "", whole, flags=re.S)
        for gone in ("confidence_score", "0.444", "0.722", "0.167", "runs test", "Kruskal", "additional_file_1_evidence.py", "additional_real_data_analysis.py"):
            self.assertNotIn(gone, whole)

    def test_section_s1_5_is_what_the_benchmark_stored(self):
        module = self.script("s1_5_from_the_benchmark")
        self.assertEqual(self.between(module), module.render())
        rows = list(csv.DictReader(module.RESULTS.open(newline="", encoding="utf-8")))
        self.assertEqual(len(rows), 17)
        self.assertEqual({row["cache_hits"] for row in rows}, {"0"})                       # no measured request was served from the cache
        self.assertEqual({row["timestamp_utc"][:10] for row in rows}, {"2026-12-22"})      # one run, that of the candidate
        whole = re.sub(r"<!--.*?-->", "", self.ADDITIONAL[self.ADDITIONAL.index("## S1.5 "):self.ADDITIONAL.index("## S1.6 ")], flags=re.S)
        self.assertIn("a server of version 1.3.0", whole)
        self.assertEqual(len(re.findall(r"^\| .+ \| \d+ \| [\d.]+ \| [\d.]+ \| [\d.]+ \|", whole, re.M)), 17)

    def test_a_changed_result_changes_the_section(self):
        module = self.script("s1_5_from_the_benchmark")
        rows = list(csv.DictReader(module.RESULTS.open(newline="", encoding="utf-8")))
        rows[0]["median_ms"] = "999.5"
        self.assertIn("| 999.50 |", module.render(rows))
        self.assertNotEqual(module.render(rows), module.render())

    def test_the_description_in_the_manuscript_gives_no_latency_and_names_the_scripts(self):
        self.assertIn("written from its answers by \x60paper/replication/s1_3_guardian_on_three_r_datasets.py\x60;", MANUSCRIPT)
        described = MANUSCRIPT[MANUSCRIPT.index("(S1.5) Performance benchmarks:"):MANUSCRIPT.index("(S1.6) A worked genomics example")]
        self.assertNotRegex(described, r"\d ms")
        self.assertNotIn("additional_real_data_analysis.py", MANUSCRIPT)

    def test_the_provenance_speaks_of_one_version(self):
        text = " ".join(re.sub(r"<!--.*?-->", "", self.ADDITIONAL, flags=re.S).split())
        provenance = text[text.index("## Provenance and reproducibility"):text.index("## S1.1 ")]
        self.assertIn("All of it is of one version, 1.3.0.", provenance)
        self.assertRegex(provenance, r"as it stands at commit \*\*\x60[0-9a-f]{40}\x60\*\*")
        for gone in ("41d4a27e5fb0e9d221c493db5f5b2e0d4df17005", "v1.2.0", "are those of version 1.2.0", "additional_file_1_evidence.py"):
            self.assertNotIn(gone, provenance)
        for script in ("s1_1_from_the_registry.py", "routes_that_ask_guardian.py", "s1_3_guardian_on_three_r_datasets.py", "guardian_tests_counted.py",
                       "benchmark_api.py", "s1_5_from_the_benchmark.py", "case_study_4/worked_example.py"):
            self.assertIn(script, provenance)
            self.assertTrue((REPLICATION / script).is_file(), script)
        self.assertIn("The git tag and the version DOI of version 1.3.0 are entered here when it is released.", provenance)   # scripts/enter_the_release.py replaces it
