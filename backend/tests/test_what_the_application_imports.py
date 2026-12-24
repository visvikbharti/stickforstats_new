"""
What the application imports, and what the replication scripts download.

docs/WHAT_THE_APPLICATION_IMPORTS.md and the README hold one text. It says which files a user can
bring to the application, in which forms and up to which size, and which datasets the scripts of
the replication package download themselves. Every form, every limit and every script that it
names is held here to the code.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from api.v1 import _upload_utils, data_import_views
from core.services.data_import_service import SUPPORTED_FORMATS

ROOT = Path(__file__).resolve().parents[2]
REPLICATION = ROOT / "paper" / "replication"
MB = 1024 * 1024


def extensions(cell):
    return sorted(re.findall(r"`(\.[a-z0-9]+)`", cell))


class WhatTheApplicationImports(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.document = (ROOT / "docs" / "WHAT_THE_APPLICATION_IMPORTS.md").read_text(encoding="utf-8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.text = cls.document.split("\n\n", 1)[1]
        cls.rows = {line.split(" | ")[0][2:]: line.split(" | ") for line in cls.text.splitlines() if line.startswith("| ")}

    def test_the_readme_and_the_document_hold_the_same_text(self):
        self.assertTrue(self.document.startswith("# What the application imports, and what the replication scripts download\n\n"))
        # the README holds the first part, the files that the application imports, word for word, and points to the document
        first_part = self.text.split("\n\n**Datasets that the replication scripts download themselves**")[0]
        self.assertIn("**Files that the application imports**", first_part)
        self.assertEqual(self.readme.count("## What the application imports\n\n" + first_part), 1)
        self.assertNotIn("**Datasets that the replication scripts download themselves**", self.readme)
        self.assertIn("(docs/WHAT_THE_APPLICATION_IMPORTS.md)", self.readme)
        self.assertIn("(docs/WORKED_EXAMPLE_RNA_SEQ.md)", self.readme)
        self.assertTrue((ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").is_file())

    def test_the_forms_and_the_limit_of_a_table_of_data(self):
        row = self.rows["A table of data for an analysis"]
        self.assertEqual(extensions(row[1]), sorted(SUPPORTED_FORMATS))
        self.assertEqual(row[2], f"{data_import_views.MAX_UPLOAD_SIZE_BYTES // MB} MB")
        self.assertEqual(data_import_views.MAX_UPLOAD_SIZE_BYTES % MB, 0)
        self.assertIn("`POST /api/v1/data/universal-import/`", row[3])
        self.assertIn(f"the {data_import_views.MAX_UPLOAD_SIZE_BYTES // MB} MB of the data import is fixed in `backend/api/v1/data_import_views.py`", self.text)

    def test_the_forms_and_the_limit_of_a_manuscript(self):
        row = self.rows["A manuscript for the manuscript checker"]
        self.assertEqual(extensions(row[1]), sorted(_upload_utils.MANUSCRIPT_EXT))
        self.assertEqual(row[2], f"{settings.MAX_FILE_UPLOAD_BYTES // MB} MB")
        self.assertEqual((_upload_utils.max_upload_bytes(), settings.MAX_FILE_UPLOAD_BYTES), (25 * MB, 25 * MB))

    def test_the_forms_and_the_limits_of_the_counts(self):
        row = self.rows["RNA-seq counts for a count model"]
        self.assertEqual(row[2], f"{settings.COUNT_MODEL_UPLOAD_BYTES // MB} MB for the two together, and for the count table unpacked")
        self.assertIn(f"a table of more than {settings.COUNT_MODEL_GENES_AT_MOST:,} genes or {settings.COUNT_MODEL_SAMPLES_AT_MOST} samples is checked and "
                      "not run on the site", row[3])
        self.assertEqual((settings.COUNT_MODEL_UPLOAD_BYTES, settings.COUNT_MODEL_GENES_AT_MOST, settings.COUNT_MODEL_SAMPLES_AT_MOST),
                         (50 * MB, 100000, 200))
        self.assertIn("plain or gzipped", row[1])
        source = (ROOT / "backend" / "stickforstats" / "settings.py").read_text(encoding="utf-8")
        for name in re.findall(r"`((?:MAX|COUNT)_[A-Z_]+)`", self.text):
            self.assertIn(f'os.environ.get("{name}"', source, name)
        self.assertEqual(len(re.findall(r"`((?:MAX|COUNT)_[A-Z_]+)`", self.text)), 4)

    def test_the_scripts_that_download_are_the_ones_that_are_named(self):
        downloading = sorted(path.name for path in REPLICATION.glob("*.py") if "urlretrieve(" in path.read_text(encoding="utf-8"))
        named = sorted(name for row in self.rows.values() if row[0].startswith("| `") for name in re.findall(r"`([a-z_A-Z0-9]+\.py)`", row[0]))
        self.assertEqual(named, downloading)
        # the scripts of analyses that left the article left the package on 23 Dec 2026, and with them two that downloaded
        self.assertEqual(named, ["case_study_4_genomics.py"])
        genomics = (REPLICATION / "case_study_4_genomics.py").read_text(encoding="utf-8")
        self.assertIn("https://ftp.ncbi.nlm.nih.gov/geo/series/GSE271nnn/GSE271517/suppl/GSE271517_Sample_Counts.csv.gz", genomics)
        self.assertIn("    if not COUNTS.exists():", genomics)            # only where the file is not there
        self.assertIn('COUNTS_MD5 = "', genomics)
        for gone in ("validate_wine_quality_REAL.py", "verify_case_studies_FINAL.py", "verification/oa_pilot.py", "MASTER_VERIFICATION.py"):
            self.assertFalse((REPLICATION / gone).exists(), gone)
            self.assertNotIn(gone, self.text)

    def test_no_route_calls_the_three_modules_that_can_fetch_from_public_archives(self):
        self.assertIn("No page and no route of it downloads a dataset", self.text)
        backend = ROOT / "backend"
        modules = ("data_fetcher", "geo_metadata", "pmc_fetcher")
        for name in modules:
            self.assertTrue((backend / "core" / "manuscript" / f"{name}.py").is_file(), name)
            self.assertIn(f"{name}.py`", self.text)
        importing = []
        for file in sorted(backend.rglob("*.py")):
            relative = file.relative_to(backend)
            if relative.parts[0] in ("tests", "dev_scripts") or "tests" in relative.parts or file.stem in modules:
                continue
            source = file.read_text(encoding="utf-8", errors="replace")
            if re.search(r"^\s*(?:from|import)\b.*\b(?:" + "|".join(modules) + r")\b", source, re.M):
                importing.append(str(relative))
        self.assertEqual(importing, [])
        # the one of the three that another of them reads is read by that one alone
        self.assertIn("from .data_fetcher import", (backend / "core" / "manuscript" / "geo_metadata.py").read_text(encoding="utf-8"))
        # and the pages of the client name no archive to fetch from
        client = ROOT / "frontend" / "src"
        fetching = [str(file.relative_to(client)) for file in sorted(client.rglob("*.js*")) if "__tests__" not in file.parts and "node_modules" not in file.parts
                    and re.search(r"ftp\.ncbi|eutils\.ncbi|geo/query/acc\.cgi\?|archive\.ics\.uci", file.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(fetching, [])

    def test_every_file_that_is_said_to_be_kept_is_there(self):
        kept = re.findall(r"`((?:case_study_4/data|data)/[^`]+)`", self.text)
        self.assertEqual(sorted(kept), ["case_study_4/data/GSE271517_Sample_Counts.csv.gz", "case_study_4/data/GSE271517_sample_assignment.csv",
                                        "data/crispr_topsis_scores.json", "data/iv_magnesium_meta_analysis.csv", "data/r_datasets/",
                                        "data/winequality-red.csv"])
        for file in kept:
            self.assertTrue((REPLICATION / file).exists(), file)
        self.assertEqual(sorted(path.name for path in (REPLICATION / "data" / "r_datasets").glob("*.csv")),
                         ["PlantGrowth.csv", "ToothGrowth.csv", "mtcars.csv", "sleep.csv"])
        with open(REPLICATION / "data" / "iv_magnesium_meta_analysis.csv", encoding="utf-8") as handle:
            self.assertEqual(sum(1 for line in handle if line.strip()) - 1, 16)
        self.assertIn("the sixteen trials of a\nmagnesium meta-analysis (`data/iv_magnesium_meta_analysis.csv`), which two tests of the server use as data", self.text)
