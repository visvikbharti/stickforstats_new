"""
The versions of R and of the three packages of the count models.

Two sets of versions exist, and the note of 15 December 2026 under the plan of the RNA-seq study
names both. The four analyses were FIRST RUN with the packages of the machine on which they were
run. The conda channels hold no build of those versions, so the analyses are run again in THE
ENVIRONMENT OF THE ARTICLE: ``paper/replication/case_study_4/environment.yml``, with a lock for
linux-64 beside it, from which the image of the site is made.

- The environment file pins the versions that the note names for the run of the article, and
  the lock holds each of them at that version.
- The stored session information of the first run has the versions that the note names for it,
  and that of the run of the article has the versions of the environment file.
- R itself, where it is installed, answers one of the two sets: the first run's on the machine
  that made the first run, the environment's in the image.
- The manuscript's sentence in Case Study 2 gives the versions of the run of the article.

The file's head says what the two channels held on the day it was written. That cannot be asked
again without a network, and no test asks it.
"""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from django.test import SimpleTestCase

from core.services.genomics import count_models

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "paper" / "replication" / "case_study_4"
FILE = STUDY / "environment.yml"
LOCK = STUDY / "environment.linux-64.lock"
PLAN = STUDY / "ANALYSIS_PLAN_2026-12-14.md"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
# The name of each in conda, and the name by which R and the manuscript know it.
NAMES = {"r-base": "R", "bioconductor-edger": "edgeR", "bioconductor-limma": "limma", "bioconductor-deseq2": "DESeq2"}
THE_FOUR_ANALYSES = ("A_edger_paired", "B_limma_voom_random_block", "C_edger_independent", "D_deseq2_paired")


def the_pins():
    """The lines of the file that pin a version: the package of conda and its version."""
    lines = [line.strip() for line in FILE.read_text(encoding="utf-8").splitlines() if not line.strip().startswith("#")]
    return dict(re.fullmatch(r"- ([a-z0-9-]+)=([\d.]+)", line).groups() for line in lines if re.fullmatch(r"- ([a-z0-9-]+)=([\d.]+)", line))


def pinned():
    return {NAMES[package]: version for package, version in the_pins().items()}


def the_note():
    plan = PLAN.read_text(encoding="utf-8")
    return plan[plan.index("## A note added before the analyses were run again"):]


def of_the_first_run():
    """The versions that the note under the plan names for the first run."""
    said = re.findall(r"used R ([\d.]+), edgeR ([\d.]+),\s+limma ([\d.]+) and DESeq2 ([\d.]+)\.", the_note())
    assert len(said) == 1, said
    return dict(zip(("R", "edgeR", "limma", "DESeq2"), said[0]))


def of_the_article():
    """The versions that the note under the plan names for the run of the article: its line of versions, or the dated line under it
    that names others (the note says that such a line is written if the solver gives another version)."""
    said = re.findall(r"(?m)^    R (\S+), edgeR (\S+), limma (\S+), DESeq2 (\S+)$", the_note())
    assert len(said) >= 1, said
    return dict(zip(("R", "edgeR", "limma", "DESeq2"), said[-1]))


class TheEnvironmentFile(SimpleTestCase):

    def test_it_pins_r_and_the_three_packages_at_the_versions_of_the_note_and_nothing_else(self):
        self.assertEqual(pinned(), of_the_article())
        self.assertEqual(the_pins(), {"r-base": "4.4.1", "bioconductor-edger": "4.4.0", "bioconductor-limma": "3.62.0", "bioconductor-deseq2": "1.46.0"})
        self.assertNotEqual(pinned(), of_the_first_run())
        text = FILE.read_text(encoding="utf-8")
        body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
        self.assertEqual(re.findall(r"(?m)^channels:\n((?:  - .+\n)+)", body + "\n"), ["  - conda-forge\n  - bioconda\n"])
        self.assertEqual(re.findall(r"(?m)^  - (\S+)$", body[body.index("dependencies:"):]),
                         [f"{package}={version}" for package, version in the_pins().items()] + ["r-jsonlite"])
        # every package that the runner loads is in the file, and the file names no other
        in_the_file = {"r-jsonlite": "jsonlite", **{package: name for package, name in NAMES.items() if package != "r-base"}}
        self.assertEqual(sorted(in_the_file.values()), sorted(count_models.PACKAGES))

    def test_its_head_names_the_first_run_and_the_lock_and_the_note(self):
        head = " ".join(line.lstrip("# ").strip() for line in FILE.read_text(encoding="utf-8").splitlines() if line.startswith("#"))
        first = of_the_first_run()
        for needed in (f"The four analyses were first run with R {first['R']}, edgeR {first['edgeR']}, limma {first['limma']} and DESeq2 {first['DESeq2']}.",
                       "The two channels hold no build of those versions of the three packages, so that environment cannot be made from one file.",
                       "The versions below are the builds for R 4.4 that the channels hold.",
                       "Beside this file stands a lock for linux-64, environment.linux-64.lock,",
                       "the image is made from the lock, so nothing is solved and nothing is compiled when it is built.",
                       "The note of 15 December 2026 under the plan (ANALYSIS_PLAN_2026-12-14.md) says so, and it was committed before this "
                       "environment was made."):
            self.assertIn(needed, head)

    def test_the_readme_of_the_study_names_the_file_the_lock_and_both_sets_of_versions(self):
        readme = " ".join((STUDY / "README.md").read_text(encoding="utf-8").split())
        versions, first = pinned(), of_the_first_run()
        self.assertIn(f"`environment.yml` is the environment of the count models for conda: R {versions['R']}, edgeR {versions['edgeR']}, limma "
                      f"{versions['limma']} and DESeq2 {versions['DESeq2']}.", readme)
        self.assertIn("`environment.linux-64.lock` names every package of the solved environment with its build", readme)
        self.assertIn(f"The four analyses were first run with R {first['R']}, edgeR {first['edgeR']}, limma {first['limma']} and DESeq2 "
                      f"{first['DESeq2']}.", readme)


class TheLock(SimpleTestCase):

    def lines(self):
        return LOCK.read_text(encoding="utf-8").splitlines()

    def files(self):
        lines = self.lines()
        return lines[lines.index("@EXPLICIT") + 1:]

    def test_it_names_every_package_with_its_build_and_the_checksum_of_its_file(self):
        lines = self.lines()
        self.assertEqual(lines.count("@EXPLICIT"), 1)
        self.assertTrue(all(line.startswith("#") for line in lines[:lines.index("@EXPLICIT")]))
        files = self.files()
        named = [re.fullmatch(r"https://conda\.anaconda\.org/(conda-forge|bioconda)/(linux-64|noarch)/([A-Za-z0-9_.+-]+?)-([^-]+)-([^-]+)\.(conda|tar\.bz2)"
                              r"#([0-9a-f]{32})", line) for line in files]
        self.assertTrue(all(named), [line for line, match in zip(files, named) if not match][:3])
        self.assertGreater(len(files), 100)
        self.assertEqual(len({match.group(3) for match in named}), len(files))                 # no package twice
        self.assertIn(f"# {len(files)} packages.", "\n".join(lines))
        self.assertEqual({match.group(1) for match in named}, {"conda-forge", "bioconda"})

    def test_it_holds_each_pin_of_the_environment_file_at_its_version_and_the_head_names_the_four_builds(self):
        files = self.files()
        head = "\n".join(line for line in self.lines() if line.startswith("#"))
        for package, version in the_pins().items():
            found = [line for line in files if re.search(rf"/{re.escape(package)}-[^-/]+-[^-/]+\.(conda|tar\.bz2)#", line)]
            self.assertEqual(len(found), 1, package)
            build = re.search(rf"/{re.escape(package)}-{re.escape(version)}-([^-/]+)\.(?:conda|tar\.bz2)#", found[0])
            self.assertIsNotNone(build, found[0])
            self.assertIn(f"{package} {version} ({build.group(1)})", head)
            if package != "r-base":
                self.assertIn("/bioconda/", found[0])
                self.assertTrue(build.group(1).startswith("r44"), build.group(1))                # a build for R 4.4
        self.assertEqual(len([line for line in files if "/r-jsonlite-" in line]), 1)

    def test_the_copy_beside_the_runner_from_which_the_image_is_made_is_the_same_file(self):
        beside_the_runner = ROOT / "backend" / "core" / "services" / "genomics" / "environment.linux-64.lock"
        self.assertEqual(beside_the_runner.read_bytes(), LOCK.read_bytes())


class TheFirstRun(SimpleTestCase):

    def test_the_stored_session_information_of_the_four_analyses_has_the_versions_that_the_note_names_for_it(self):
        self.the_stored_versions_are("count_models_first_run", of_the_first_run())

    def test_the_stored_session_information_of_the_run_of_the_article_has_the_versions_of_the_environment_file(self):
        self.the_stored_versions_are("count_models", pinned())

    def the_stored_versions_are(self, folder, versions):
        seen = set()
        for analysis in THE_FOUR_ANALYSES:
            lines = (STUDY / "outputs" / folder / analysis / "session_info.txt").read_text(encoding="utf-8").splitlines()
            said = lines[1:lines.index("")]                      # the line of R and a line for each package that the engine used
            self.assertEqual(said[0].split(" (")[0], f"R version {versions['R']}", analysis)
            for line in said[1:]:
                name, version = line.split()
                self.assertEqual(version, versions[name], (analysis, name))
                seen.add(name)
            seen.add("R")
        self.assertEqual(seen, set(versions))                    # each of the four is answered by at least one analysis

    @unittest.skipUnless(count_models.r_is_here.__wrapped__(), "R with edgeR, limma, DESeq2 and jsonlite is not installed here")
    def test_r_itself_answers_the_versions_of_the_first_run_or_those_of_the_environment(self):
        asked = subprocess.run(
            [shutil.which("Rscript"), "--vanilla", "-e",
             'cat(paste(R.version$major, R.version$minor, sep = "."), as.character(packageVersion("edgeR")), '
             'as.character(packageVersion("limma")), as.character(packageVersion("DESeq2")), sep = "\\n")'],
            capture_output=True, text=True, timeout=300)
        self.assertEqual(asked.returncode, 0, asked.stderr[-300:])
        # the machine of the first run has the first set; the image of the site has the second
        self.assertIn(dict(zip(("R", "edgeR", "limma", "DESeq2"), asked.stdout.split())), (of_the_first_run(), pinned()))


class TheManuscript(SimpleTestCase):

    def test_the_sentence_of_case_study_2_gives_the_versions_of_the_run_of_the_article(self):
        text = MANUSCRIPT.read_text(encoding="utf-8")
        said = re.findall(r"by the script that the service writes for the request, with R ([\d.]+), edgeR ([\d.]+) \[40, 45\], DESeq2 ([\d.]+) \[41\] "
                          r"and limma ([\d.]+) \[42, 43, 46\]\.", text)
        self.assertEqual(len(said), 1)
        self.assertEqual(dict(zip(("R", "edgeR", "DESeq2", "limma"), said[0])), pinned())
