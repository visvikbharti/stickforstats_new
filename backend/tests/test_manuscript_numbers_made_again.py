"""Numbers of the manuscript that no test held until they were made again for the release candidate of version 1.3.0.

Table 3 is held to what paper/replication/reference_agreement.py writes from the measurements of two systems: the agreement
as a whole number of significant digits. The numbers of the limit on the check of similar shapes are held to Part 7 of
paper/replication/guardian_validator_evidence.py, which measures them with fixed seeds. The time that Guardian takes for a
million values is that of one machine on one day, and no test can hold it: it is held to its form and to the script's bound.
Sections S1.3 and S1.5 of Additional file 1 are held to the scripts that write them, and its paragraph on provenance to one version.
"""
import csv
import hashlib
import importlib.util
import json
import math
import re
import statistics
import subprocess
import sys
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

ROOT = Path(__file__).resolve().parents[2]
REPLICATION = ROOT / "paper" / "replication"
MANUSCRIPT = re.sub(r"<!--.*?-->", "", (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8"), flags=re.S)


class TableThreeTest(SimpleTestCase):
    """Table 3 gives the agreement with the reference as a whole number of significant digits: the smaller of what
    paper/replication/reference_agreement.py measured on two systems (reference_agreement_measured.json). It gave a
    distance in units in the last place, which is another number on another processor: on GitHub's Linux runner three
    rows differed from the table on 22 Dec 2026. The run of this test must measure at least what the table prints."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ran = subprocess.run([sys.executable, str(REPLICATION / "reference_agreement.py")], cwd=ROOT, capture_output=True, text=True)
        cls.status, cls.printed = ran.returncode, ran.stdout
        table = MANUSCRIPT[MANUSCRIPT.index("**Table 3."):MANUSCRIPT.index("### Case Study 1")]
        cls.table = [line for line in table.splitlines() if line.startswith("| ")]
        cls.rows = {cells[1].strip(): cells[5].strip() for cells in (line.split("|") for line in cls.table[1:])}     # after the head
        cls.stored = json.loads((REPLICATION / "reference_agreement_measured.json").read_text(encoding="utf-8"))

    def measured_now(self):
        """What this run measured for each row: the whole digits, or None where SciPy is called."""
        block = self.printed[self.printed.index("TABLE 3 OF THE ARTICLE: whole significant digits, measured now on "):]
        found = dict(re.findall(r"(?m)^  (.+): (\d+|the same value, by construction)$", block))
        return {name: None if value.startswith("the same") else int(value) for name, value in found.items()}

    def test_the_script_measures_every_row_and_the_table_has_those_rows(self):
        self.assertEqual(self.status, 0, self.printed[-600:])
        self.assertIn("All 11 rows measured.", self.printed)
        self.assertEqual(sorted(self.measured_now()), sorted(self.rows))
        self.assertEqual(len(self.rows), 11)

    def test_the_table_is_the_one_that_the_script_writes_from_the_two_systems(self):
        self.assertEqual(sorted(self.stored), ["Darwin arm64", "Linux x86_64"])
        written = self.printed[self.printed.index("Table 3, the smaller of the systems of reference_agreement_measured.json (Darwin arm64, Linux x86_64):"):]
        self.assertEqual([line for line in written.splitlines() if line.startswith("| ")][:len(self.table)], self.table)
        self.assertEqual(self.table[0], "| Test | Metric | Reference | Computed by | Agreement (significant digits) |")
        for name, cell in self.rows.items():
            with self.subTest(row=name):
                on_each = [system[name] for system in self.stored.values()]
                if None in on_each:
                    self.assertEqual((on_each, cell), ([None, None], "the same value, by construction"))
                else:
                    self.assertEqual(cell, str(min(on_each)))

    def test_this_run_measures_at_least_the_digits_that_the_table_prints(self):
        for name, digits in self.measured_now().items():
            with self.subTest(row=name):
                if digits is None:
                    self.assertEqual(self.rows[name], "the same value, by construction")
                    self.assertIn("delegated", block_of(self.printed, name).lower())
                else:
                    self.assertGreaterEqual(digits, int(self.rows[name]))
                    self.assertLessEqual(digits, 15)

    def test_no_distance_in_units_in_the_last_place_is_left_in_the_article(self):
        for gone in ("ULP", "units in the last place", "unit in the last place", "identical to the last bit", "Measured agreement",
                     "The distances are those measured on macOS"):
            self.assertNotIn(gone, MANUSCRIPT, gone)

    def test_the_note_says_what_the_number_is_and_names_the_two_systems(self):
        self.assertIn("Agreement is the number of significant decimal digits to which the value of StickForStats and the reference value agree, as "
                      "a whole number: the smaller of what the script measures on the two systems on which it was run, macOS on arm64 and Linux on "
                      "x86-64 (in the Docker image of the server; the continuous integration runs the same comparison on its Linux runner and fails "
                      "below these numbers).", MANUSCRIPT)
        self.assertIn("which carries at most 15.95 significant decimal digits, so 15 is the most that this comparison can show", MANUSCRIPT)
        self.assertEqual(math.floor(statistics.fmean([15.95])), 15)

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

    def test_the_script_holds_the_sentence_on_the_inputs_that_are_refused_and_no_older_claim(self):
        # The part of the script that gives a verdict held the claims of the submitted version ("correct handling of empty arrays"),
        # so the script ended with exit status 1 on a version that refuses those inputs. It holds what the article says now.
        import contextlib
        import io
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence_refusals", REPLICATION / "guardian_validator_evidence.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = script
        spec.loader.exec_module(script)
        self.assertEqual(len(script.REFUSED_WITH), 5)
        for _, _, reason in script.REFUSED_WITH:
            self.assertIn(f'"{reason}"', MANUSCRIPT)
        inputs = {"empty arrays": {"group1": [], "group2": []}, "single observation": {"group1": [1.0], "group2": [2.0]},
                  "identical values": {"group1": [5.0] * 50, "group2": [5.0] * 50},
                  "extreme values": {"group1": [1e308, -1e308, 5e307, 1e306], "group2": [5e307, -5e307, 1e307, 1e305]},
                  "infinite values": {"group1": [1.0, 2.0, float("inf"), 4.0], "group2": [2.0, 3.0, 4.0, 5.5]}}
        # the input of the script that is called finite holds no infinite value (two of its ten values were written 2e308 / 3)
        source = (REPLICATION / "guardian_validator_evidence.py").read_text(encoding="utf-8")
        self.assertNotIn("-2e308 / 3", source)
        results = [{"name": "very large dataset (n = 1e6 per group, two groups)", "status": "HANDLED", "seconds": 3.7, "overflow_warnings": []}]
        with contextlib.redirect_stdout(io.StringIO()):
            results += [script._edge_case(name, data) for name, data in inputs.items()]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertTrue(script.run_verdicts(results))
        self.assertEqual(printed.getvalue().count("HOLDS"), 6)
        self.assertNotIn("REFUTED", printed.getvalue())
        # an input that is answered with a report where the article says that it is refused is a refuted sentence
        answered = [dict(result, status="HANDLED") if result["name"] == "identical values" else result for result in results]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(script.run_verdicts(answered))
            self.assertFalse(script.run_verdicts([dict(result, seconds=5.2) for result in results]))
            # and so is an input that is refused with another reason than the one the article quotes
            other = [dict(result, detail="some other reason") if result["name"] == "single observation" else result for result in results]
            self.assertFalse(script.run_verdicts(other))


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
        self.assertEqual({row["timestamp_utc"][:10] for row in rows}, {"2026-12-23"})      # one run, made after two of its routes changed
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
        # scripts/enter_the_release.py wrote this sentence on the day of the release, in the place of one that said it was still to come
        self.assertIn("Version 1.3.0 is the git tag \x60v1.3.0\x60, archived on Zenodo as 10.5281/zenodo.25597240 (released on 24 December 2026).", provenance)
        self.assertNotIn("entered here when it is released", provenance)


class TheCaptionOfFig2SaysWhatThePictureShowsTest(SimpleTestCase):
    """e2e/capture_guardian.js stores the text of the page beside the picture. The caption is held to that text."""

    FIGURES = ROOT / "paper" / "bmc_bioinformatics" / "figures"

    def setUp(self):
        self.page = (self.FIGURES / "Fig2_what_the_page_says.txt").read_text(encoding="utf-8")
        self.caption = re.search(r"!\[\*\*Fig\. 2\. (.*?)\]\(figures/Fig2\.png\)", MANUSCRIPT, re.S).group(1)

    def test_every_number_of_the_caption_is_on_the_page(self):
        numbers = re.findall(r"(?<![\w.])\d+\.\d+(?:e-\d+)?", self.caption.replace("version 1.3.0", ""))
        self.assertEqual(numbers, ["0.5862", "3.06e-5", "0.7907", "0.354476", "0.7259"])
        self.assertEqual(self.page[self.page.index("T-Statistic\n") + 12:].split("\n")[0], "-0.354476")      # six significant digits
        self.assertIn("(t = -0.354476, p = 0.7259), with the statistic shown to six significant digits", self.caption)
        self.assertNotIn("50 decimal", self.page.lower())
        for number in numbers:
            self.assertIn(number, self.page)
        self.assertIn("Normality rejected in group 1 (W = 0.5862, p = 3.06e-5); smallest n = 14.", self.page)
        self.assertIn("Brown-Forsythe (median-centred Levene): p = 0.7907.", self.page)
        self.assertEqual(self.page[self.page.index("P-Value\n") + 8:].split("\n")[0], "0.7259")
        self.assertIn("samples of 14 values each", self.caption)

    def test_what_the_caption_says_of_the_panel_is_what_the_panel_says(self):
        for said, on_the_page in (("Its status reads \"caveats\"", "Guardian: assumption checks\ncaveats\n"),
                                  ("the test assessed is Welch's t-test", "Test assessed: Welch's t-test"),
                                  ("it runs, with a critical finding on normality that is to be read with the result",
                                   "The test runs. A critical finding was reported for: normality. Read it with the result."),
                                  ("the independence of the rows and the type of the outcome", "Not assessed: independence."),
                                  ("the type of the outcome", "Not assessed: outcome type."),
                                  ("a box for each that the user ticks", "Every row is another subject\nThe outcome is a continuous measurement"),
                                  ("it is not an assumption of Welch's test", "For information: variance homogeneity. Not an assumption of Welch's test."),
                                  ("It names its two findings with their severity (critical: normality; warning: outliers)",
                                   "critical: normality (Shapiro-Wilk)\nwarning: outliers (Largest studentized residual (Grubbs' test))\n"),
                                  ("gives no score, because not every assumption of the test was assessed",
                                   "Score: none. A score is given only when every assumption of the test was assessed."),
                                  ("It names the Mann-Whitney U test", "Guardian names another test. None of them runs by itself:\nMann-Whitney U test."),
                                  ("no test is chosen for the user", "It is not chosen for you."),
                                  ("the result of Welch's t-test", "Test: Welch's t-test")):
            self.assertIn(said, self.caption)
            self.assertIn(on_the_page, self.page)

    def test_the_picture_is_the_one_of_the_script_and_of_version_1_3_0(self):
        self.assertIn("Captured from the release candidate of version 1.3.0 by \x60e2e/capture_guardian.js\x60.", self.caption)
        script = (ROOT / "e2e" / "capture_guardian.js").read_text(encoding="utf-8")
        self.assertIn("OUT + '/Fig2.png'", script)
        self.assertIn("OUT + '/Fig2_what_the_page_says.txt'", script)
        # the two samples that the script types are those of the page's result: 14 values each
        for sample in re.findall(r"const s[12] = '([^']+)';", script):
            self.assertEqual(len(sample.split(",")), 14)
        self.assertEqual((self.FIGURES / "Fig2.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_every_figure_of_the_article_is_a_file_that_carries_its_number(self):
        figures = re.findall(r"!\[\*\*Fig\. (\d+)\. .*?\]\((figures/[^)]+)\)", MANUSCRIPT, re.S)
        self.assertEqual(figures, [("1", "figures/Fig1.png"), ("2", "figures/Fig2.png"), ("3", "figures/Fig3.png")])
        for name in ("Fig1.png", "Fig1.pdf", "Fig2.png", "Fig3.png", "Fig3.pdf"):
            self.assertTrue((self.FIGURES / name).is_file(), name)
            self.assertLess((self.FIGURES / name).stat().st_size, 10 * 1024 * 1024)          # the journal's limit for one figure file


class NumbersThatHaveAFileAndHadNoTestTest(SimpleTestCase):
    """On 22 Dec 2026 every numeral of the two texts was changed in turn and the tests of the article were run. These had a file
    that makes them and no test that held them."""

    def test_table_4_is_the_scores_of_the_study(self):
        with open(REPLICATION / "data" / "crispr_topsis_scores.json", encoding="utf-8") as handle:
            scores = json.load(handle)
        table = MANUSCRIPT[MANUSCRIPT.index("**Table 4. TOPSIS composite scores by editing modality"):MANUSCRIPT.index("**The design.**")]
        for label, modality in (("ABE (base editing)", "ABE"), ("PE (prime editing)", "PE"), ("HDR (ssODN)", "HDR_SSODN"), ("HDR (cssDNA)", "HDR_CSSDNA")):
            values = [row["topsis_score"] for row in scores if row["modality"] == modality]
            self.assertIn(f"| {label} | {len(values)} | {statistics.mean(values):.3f} | {statistics.stdev(values):.3f} | {min(values):.3f} | {max(values):.3f} |",
                          table)
        variants = len({row["variant_id"] for row in scores})
        self.assertEqual((len(scores), variants), (40, 10))
        self.assertIn(f"the {len(scores)} scored strategies analysed here are in \x60paper/replication/data/crispr_topsis_scores.json\x60", MANUSCRIPT)
        self.assertIn(f"across {variants} pathogenic variants", MANUSCRIPT)
        self.assertIn(f"The {len(scores)} scores are not {len(scores)} independent observations. Each of the {variants} variants was scored", MANUSCRIPT)
        self.assertIn(f"scores of {variants} variants under four modalities were first analysed as {len(scores)} independent values", MANUSCRIPT)

    def test_the_limits_of_the_exact_rank_tests_are_those_of_the_code(self):
        sys.path.insert(0, str(ROOT / "backend"))
        from core.guardian import router
        self.assertIn(f"The signed-rank test reports an exact p-value for up to {router.SIGNED_RANK_EXACT_UP_TO} non-zero differences, and the Mann-Whitney "
                      f"test when both groups have at most {router.MANN_WHITNEY_EXACT_BOTH_UP_TO} values, or the smaller at most "
                      f"{router.MANN_WHITNEY_EXACT_SMALLER_UP_TO} and the larger at most {router.MANN_WHITNEY_EXACT_LARGER_UP_TO:,}.", MANUSCRIPT)
        self.assertIn("ranks each value as it is written with 12 significant digits", MANUSCRIPT)
        self.assertIn("a value is ranked as it is written with 12 significant digits", (ROOT / "backend" / "core" / "guardian" / "router.py").read_text(encoding="utf-8"))
        self.assertEqual(router._as_written(0.1 + 0.2), router._as_written(0.3))                      # what 12 digits do: equal on paper, tied
        self.assertNotEqual(router._as_written(1.00000000001), router._as_written(1.00000000002))     # the eleventh decimal of a value near one is read

    def test_the_versions_of_the_stack_are_those_of_the_files_that_install_it(self):
        dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
        python = set(re.findall(r"^FROM python:(\d+\.\d+)", dockerfile, re.M))
        self.assertEqual(python, {"3.11"})
        django = re.search(r"(?m)^django==(\d+\.\d+)\.\d+ ", (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")).group(1)
        local = (ROOT / "docker-compose.local.yml").read_text(encoding="utf-8")
        site = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        postgres = set(re.findall(r"image: postgres:(\d+)", local + site))
        redis = set(re.findall(r"image: redis:(\d+)", local + site))
        self.assertEqual((len(postgres), len(redis)), (1, 1))
        (python,), (postgres,), (redis,) = python, postgres, redis
        self.assertRegex(MANUSCRIPT, rf"The backend is implemented in Python {re.escape(python)} with Django {re.escape(django)}\.\d+ and Django REST Framework")
        self.assertIn(f"deployed via Docker Compose with PostgreSQL {postgres} for relational storage", MANUSCRIPT)
        self.assertIn(f"with Redis {redis} for long-running", MANUSCRIPT)
        self.assertIn(f"Python {python} and Django {django}; for a site, PostgreSQL {postgres} and Redis {redis} (a trial on one machine by the manual way of "
                      "the README runs with SQLite and a cache in memory); the Python libraries in the versions of the lock file", MANUSCRIPT)
        self.assertIn(f"the backend requires Python {python} and Django {django}, and for a site PostgreSQL {postgres} and Redis {redis}, with the Python libraries", MANUSCRIPT)

    def test_the_ceiling_of_a_double_and_the_requests_of_the_benchmark(self):
        self.assertIn(f"IEEE-754 binary64, which carries at most {53 * math.log10(2):.2f} significant decimal digits", MANUSCRIPT)
        with open(REPLICATION / "benchmark_results.csv", newline="", encoding="utf-8") as handle:
            iterations = {row["iterations"] for row in csv.DictReader(handle)}
        self.assertEqual(len(iterations), 1)
        self.assertIn(f"({iterations.pop()} requests per condition, the conditions interleaved on identical data;", MANUSCRIPT)

    def test_the_parameters_of_the_evaluation_are_those_of_its_script(self):
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence", REPLICATION / "guardian_validator_evidence.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = script
        spec.loader.exec_module(script)
        self.assertIn(f"states its seed ({script.SEED}), sample sizes and library versions", MANUSCRIPT)
        self.assertIn(f"At n = {script.N_PER_GROUP} per group with seed {script.SEED}: an Exponential(scale = {script.EXP_SCALE:g}) sample", MANUSCRIPT)
        self.assertIn(f"two normal groups built with a {script.SD_B ** 2 / script.SD_A ** 2:.0f}:1 population variance ratio "
                      f"(SD {script.SD_A:g} vs SD {script.SD_B:g}", MANUSCRIPT)

    def test_the_samples_and_the_patients_of_case_study_2_are_those_of_the_sample_sheet(self):
        with open(REPLICATION / "case_study_4" / "data" / "GSE271517_sample_assignment.csv", newline="", encoding="utf-8") as handle:
            sheet = list(csv.DictReader(handle))
        primary = sum(row["tumor_type"] == "Primary_tumor" for row in sheet)
        metastases = sum(row["tumor_type"] == "Metastasis" for row in sheet)
        patients = len({row["patient_id"] for row in sheet})
        self.assertEqual(primary + metastases, len(sheet))
        self.assertIn(f"compared the {primary} primary tumours with the {metastases} metastases one gene at a time", MANUSCRIPT)
        self.assertIn(f"No check of the counts would have shown that the {len(sheet)} samples come from {patients} patients", MANUSCRIPT)

    def test_the_seeds_that_the_provenance_names_are_those_of_the_example_and_of_the_benchmark(self):
        additional = re.sub(r"<!--.*?-->", "", (ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md").read_text(encoding="utf-8"), flags=re.S)
        provenance = " ".join(additional[additional.index("## Provenance and reproducibility"):additional.index("## S1.1 ")].split())
        example = additional[additional.index("### S1.2.2 "):additional.index("### S1.2.3 ")]
        seed = re.search(r"(?m)^SEED = (\d+)$", example).group(1)
        self.assertIn(f"example that draws random numbers states its seed, {seed}.", provenance)
        with open(REPLICATION / "benchmark_results.csv", newline="", encoding="utf-8") as handle:
            seeds = {row["seed"] for row in csv.DictReader(handle)}
        self.assertEqual(len(seeds), 1)
        self.assertIn(f"its data are drawn with the seed {seeds.pop()}.", provenance)


class TheSparseTableOfPartS122Test(APITestCase):
    """Part S1.2.2 says what the route answers for the one case in which another computation takes the place of the requested test."""

    def test_the_route_answers_what_the_part_says(self):
        cache.clear()
        response = self.client.post("/api/v1/autonomous/cascade/", {"data": {"table": [[3, 1], [1, 4]]}, "test": "chi_square", "alpha": 0.05}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        self.assertEqual(answer["final_test"], "fisher_exact")
        additional = " ".join((ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md").read_text(encoding="utf-8").split())
        self.assertIn("Fisher's exact test for a table of two rows and two columns whose expected counts are too small, and there "
                      f"\x60n_cascades\x60 is {answer['n_cascades']} and \x60rerouted\x60 is \x60{answer['guardian_report']['rerouted']}\x60.", additional)


class TheLastNumbersWithAFileTest(SimpleTestCase):
    """Three more places that the sweep of 22 Dec 2026 found without a test, each with the file that makes it."""

    def test_the_curved_scenario_of_the_evaluation_is_that_of_its_script(self):
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence", REPLICATION / "guardian_validator_evidence.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = script
        spec.loader.exec_module(script)
        self.assertIn(f"a purely quadratic relationship (y = x^2^ + Normal(0, {script.QUAD_NOISE_SD:g}), x = linspace(-{script.QUAD_X_HALFRANGE:g}, "
                      f"{script.QUAD_X_HALFRANGE:g}, {script.N_PER_GROUP}))", MANUSCRIPT)

    def test_the_digits_that_table_3_names_are_those_that_the_modules_set(self):
        core = ROOT / "backend" / "core"
        decimal = {re.search(r"(?m)^getcontext\(\)\.prec = (\d+)", (core / f"{name}.py").read_text(encoding="utf-8")).group(1)
                   for name in ("high_precision_calculator", "hp_anova_comprehensive", "hp_correlation_comprehensive")}
        mpmath = re.search(r"(?m)^mp\.mp\.dps = (\d+)", (core / "hp_regression_comprehensive.py").read_text(encoding="utf-8")).group(1)
        self.assertEqual(len(decimal), 1)
        digits = decimal.pop()
        self.assertEqual(digits, mpmath)
        # the note under Table 3 and the sentence of "Software implementation" give that number, and say that it is no option
        self.assertIn(f'"Own code" computes the statistic in decimal arithmetic of {digits} digits (Python\'s `decimal` module; mpmath for the '
                      "regression), at every request and not as an option; three values are computed in double precision: the F-statistic of "
                      "Welch's ANOVA, the degrees of freedom of Welch's t-test, and the U-statistic, which is a count.", MANUSCRIPT)
        self.assertIn(f"compute their statistics in decimal arithmetic of {digits} digits at every request (Python's `decimal` module and mpmath "
                      "1.4.1 [32]); it is not an option of a request, and the numbers are shown rounded on the pages.", MANUSCRIPT)
        self.assertNotIn("An optional high-precision mode", MANUSCRIPT)
        # the five routes construct their calculator with that precision whatever the request holds
        views = ROOT / "backend" / "api" / "v1"
        for view, constructed in (("views.py", "HighPrecisionCalculator(precision=50)"), ("views.py", "HighPrecisionANOVA(precision=50)"),
                                  ("correlation_views.py", "HighPrecisionCorrelation(precision=50)"),
                                  ("regression_views.py", "HighPrecisionRegression(precision=50)")):
            self.assertIn(constructed, (views / view).read_text(encoding="utf-8"), constructed)
        table = MANUSCRIPT[MANUSCRIPT.index("**Table 3."):MANUSCRIPT.index("### Case Study 1")]
        self.assertEqual(re.findall(r"\d+-digit", table), [])

    def test_the_size_below_which_the_shape_check_speaks_is_the_validators(self):
        sys.path.insert(0, str(ROOT / "backend"))
        from core.guardian.guardian_core import SimilarShapesValidator
        self.assertIn(f"the check says so in that case only when a group falls below n = {SimilarShapesValidator.MIN_N_FOR_SHAPE}.", MANUSCRIPT)

    def test_the_r_squared_values_and_the_seeds_of_the_evaluation_are_those_of_its_script(self):
        import numpy as np
        spec = importlib.util.spec_from_file_location("guardian_validator_evidence", REPLICATION / "guardian_validator_evidence.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = script
        spec.loader.exec_module(script)

        def fits(seed):
            payload, _, _ = script.scenario_linearity(seed)
            x, y = np.asarray(payload["x"]), np.asarray(payload["y"])
            return script._ols_r2(np.column_stack([x]), y), script._ols_r2(np.column_stack([x, x ** 2]), y)
        line, curve = fits(script.SEED)
        self.assertIn(f"R-squared rises from {line:.4f} for the straight line to {curve:.4f} with the squared term", MANUSCRIPT)
        seeds = script.SEED_SWEEP
        self.assertEqual(len(seeds), 10)
        self.assertIn(f"over the ten consecutive seeds {seeds[0]}-{seeds[-1]}", MANUSCRIPT)
        gains = [curve - line for line, curve in map(fits, seeds)]
        self.assertIn(f"improvement of R-squared {min(gains):.3f}-{max(gains):.3f})", MANUSCRIPT)

    def test_the_size_above_which_anderson_darling_is_taken_is_the_routers(self):
        sys.path.insert(0, str(ROOT / "backend"))
        from core.guardian import router
        self.assertIn(f"above n = {router.SHAPIRO_WILK_LARGEST_N} the Anderson-Darling branch is taken.", MANUSCRIPT)
