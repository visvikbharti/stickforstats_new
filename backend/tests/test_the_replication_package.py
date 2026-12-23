"""The replication package holds the scripts of the revised article, and its README names each of them.

The scripts and data of analyses that the article no longer reports left the package on 23 December 2026 (they are in the
archive of version 1.2.0). What stays is named in paper/replication/README.md with what it makes and what it needs, and
every file that the README names is there.
"""
import re
import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR).parent
PACKAGE = ROOT / "paper" / "replication"
README = (PACKAGE / "README.md").read_text(encoding="utf-8")
TICK = chr(96)
# the scripts of the earlier analyses of the RNA-seq data and the stored scripts of the four analyses, which the README names
# as folders and not one by one
EARLIER = ("case_study_4/code/", "case_study_4/outputs/", "case_study_4/evidence/")
# what the README names as NOT here is named in this part of it
NOT_HERE = README[README.index("## What is not in this version\n"):README.index("## Data\n")]
LEFT = ("MASTER_VERIFICATION.py", "run_all_validations.py", "validate_against_R.R", "validate_wine_quality_REAL.py",
        "verify_case_studies_FINAL.py", "verify_meta_analysis_real.py", "verify_real_data_analysis.py",
        "additional_real_data_analysis.py", "additional_file_1_evidence.py", "statcheck_baseline.R", "data/winequality-white.csv",
        "_pedagogical_seed_search/README.md", "manuscript_validation/README.md", "verification/README.md")


def tracked():
    listed = subprocess.run(["git", "ls-files", "paper/replication"], cwd=ROOT, capture_output=True, text=True)
    if listed.returncode != 0 or not listed.stdout.strip():          # an archive without the repository: what is in the folder
        return sorted(path.relative_to(PACKAGE).as_posix() for path in PACKAGE.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
    return sorted(line[len("paper/replication/"):] for line in listed.stdout.splitlines() if (ROOT / line).is_file())


class TheReplicationPackageTest(SimpleTestCase):
    def test_every_script_of_the_package_is_named_in_its_readme(self):
        scripts = [name for name in tracked() if name.endswith((".py", ".R", ".sh")) and not name.startswith(EARLIER)]
        self.assertGreaterEqual(len(scripts), 25)
        missing = [name for name in scripts if f"{TICK}{name}{TICK}" not in README]
        self.assertEqual(missing, [])
        self.assertIn(f"the scripts under {TICK}code/{TICK}", README)

    def test_every_file_that_the_readme_names_is_there(self):
        named = set(re.findall(TICK + r"((?:[A-Za-z0-9_]+/)*[A-Za-z0-9_.\-]+\.(?:py|R|csv|tsv|json|txt|md|yml))" + TICK, README))
        self.assertGreaterEqual(len(named), 35)
        here = {name for name in named if (PACKAGE / name).is_file() or (ROOT / name).is_file() or (PACKAGE / "case_study_4" / name).is_file()
                or ("/" not in name and any(PACKAGE.rglob(name)))}
        absent = sorted(named - here)
        self.assertEqual(len(absent), 4)                                # the four scripts of version 1.2.0
        for name in absent:
            self.assertIn(f"{TICK}{name}{TICK}", NOT_HERE)
            self.assertEqual(README.count(f"{TICK}{name}{TICK}"), 1)

    def test_what_left_is_not_there_and_is_said_to_be_in_the_archive(self):
        for name in LEFT:
            self.assertFalse((PACKAGE / name).exists(), name)
            self.assertNotIn(f"{TICK}{name}{TICK}", README)
        said = " ".join(README.split())
        self.assertIn("The scripts and data of the analyses that the revised article no longer reports are in that archive as well, and no longer "
                      "here: the runner of all scripts of the submitted version, its validation scripts, the supplementary case studies on the "
                      "Wine Quality data and on the magnesium trials, and the evaluation of the two tools for manuscripts.", said)
        self.assertIn("git tag " + TICK + "v1.2.0" + TICK + ", DOI 10.5281/zenodo.21797621", said)

    def test_every_script_that_needs_no_server_has_the_time_of_its_run(self):
        timed = [line for line in README.splitlines() if re.search(r"\| (?:under 1 s|\d+ s) \|$", line)]
        self.assertEqual(len(timed), 22)
        for line in README.splitlines():
            if line.startswith("| " + TICK) and "server environment" in line:
                self.assertIn(line, timed)
