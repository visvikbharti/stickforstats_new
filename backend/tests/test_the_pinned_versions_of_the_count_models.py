"""
The versions of R and of the three packages of the count models, in three places that must agree:

- the environment file of the RNA-seq study (``paper/replication/case_study_4/environment.yml``),
  which pins them for conda;
- what the count-model runner answered on the machine that made the paper's numbers: the stored
  ``session_info.txt`` of each of the four analyses, and R itself where it is installed;
- the manuscript's sentence in Case Study 2.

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


class TheEnvironmentFile(SimpleTestCase):

    def test_it_pins_r_and_the_three_packages_and_nothing_else(self):
        self.assertEqual(the_pins(), {"r-base": "4.4.1", "bioconductor-edger": "4.2.2", "bioconductor-limma": "3.60.6", "bioconductor-deseq2": "1.44.0"})
        text = FILE.read_text(encoding="utf-8")
        body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
        self.assertEqual(re.findall(r"(?m)^channels:\n((?:  - .+\n)+)", body + "\n"), ["  - conda-forge\n  - bioconda\n"])
        self.assertEqual(re.findall(r"(?m)^  - (\S+)$", body[body.index("dependencies:"):]),
                         ["r-base=4.4.1", "bioconductor-edger=4.2.2", "bioconductor-limma=3.60.6", "bioconductor-deseq2=1.44.0", "r-jsonlite"])
        # every package that the runner loads is in the file, and the file names no other
        in_the_file = {"r-jsonlite": "jsonlite", **{package: name for package, name in NAMES.items() if package != "r-base"}}
        self.assertEqual(sorted(in_the_file.values()), sorted(count_models.PACKAGES))

    def test_its_head_says_that_the_environment_cannot_be_made_today_and_takes_no_other_versions(self):
        head = " ".join(line.lstrip("# ").strip() for line in FILE.read_text(encoding="utf-8").splitlines() if line.startswith("#"))
        for needed in ("As the two channels stood on 15 December 2026, conda cannot make this environment as it is written.",
                       "conda-forge holds R 4.4.1 for linux-64.",
                       "bioconda holds no build of edgeR 4.2.2, of limma 3.60.6 or of DESeq2 1.44.0, for linux-64 or for any other platform.",
                       "This file records the versions of the paper and takes no others in their place."):
            self.assertIn(needed, head)
        # the versions that the head names as missing are the pins, and the nearest builds are named with their versions
        versions = pinned()
        self.assertIn(f"no build of edgeR {versions['edgeR']}, of limma {versions['limma']} or of DESeq2 {versions['DESeq2']}", head)
        self.assertIn("edgeR 4.0.16, limma 3.58.1 and DESeq2 1.42.0 (built for R 4.3)", head)
        self.assertIn("edgeR 4.4.0, limma 3.62.0 and DESeq2 1.46.0 (built for R 4.4)", head)


    def test_the_readme_of_the_study_names_the_file_with_its_versions_and_says_the_same(self):
        readme = " ".join((STUDY / "README.md").read_text(encoding="utf-8").split())
        versions = pinned()
        self.assertIn("`environment.yml` gives the versions with which the four analyses were run as an environment for conda: "
                      f"R {versions['R']}, edgeR {versions['edgeR']}, limma {versions['limma']} and DESeq2 {versions['DESeq2']}.", readme)
        self.assertIn("On 15 December 2026 bioconda had no build of the three packages in these versions, so the file records the versions, and "
                      "conda cannot make the environment from it as it is.", readme)


class TheRunnersAnswerOnThisMachine(SimpleTestCase):

    def test_the_stored_session_information_of_the_four_analyses_has_the_pinned_versions(self):
        versions, seen = pinned(), set()
        for analysis in THE_FOUR_ANALYSES:
            lines = (STUDY / "outputs" / "count_models" / analysis / "session_info.txt").read_text(encoding="utf-8").splitlines()
            said = lines[1:lines.index("")]                      # the line of R and a line for each package that the engine used
            self.assertEqual(said[0].split(" (")[0], f"R version {versions['R']}", analysis)
            for line in said[1:]:
                name, version = line.split()
                self.assertEqual(version, versions[name], (analysis, name))
                seen.add(name)
            seen.add("R")
        self.assertEqual(seen, set(versions))                    # each of the four is answered by at least one analysis

    @unittest.skipUnless(count_models.r_is_here.__wrapped__(), "R with edgeR, limma, DESeq2 and jsonlite is not installed here")
    def test_r_itself_answers_the_pinned_versions_where_it_is_installed(self):
        asked = subprocess.run(
            [shutil.which("Rscript"), "--vanilla", "-e",
             'cat(paste(R.version$major, R.version$minor, sep = "."), as.character(packageVersion("edgeR")), '
             'as.character(packageVersion("limma")), as.character(packageVersion("DESeq2")), sep = "\\n")'],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(asked.returncode, 0, asked.stderr[-300:])
        self.assertEqual(dict(zip(("R", "edgeR", "limma", "DESeq2"), asked.stdout.split())), pinned())


class TheManuscript(SimpleTestCase):

    def test_the_sentence_of_case_study_2_gives_the_pinned_versions(self):
        text = MANUSCRIPT.read_text(encoding="utf-8")
        said = re.findall(r"by the script that the service writes for the request, with R ([\d.]+), edgeR ([\d.]+) \[52\], DESeq2 ([\d.]+) \[53\] "
                          r"and limma ([\d.]+) \[54,55\]\.", text)
        self.assertEqual(len(said), 1)
        self.assertEqual(dict(zip(("R", "edgeR", "DESeq2", "limma"), said[0])), pinned())
