"""
The per-gene test has left the application.

Until v1.3.0 the genomics page tested every gene by a test of its own, through two routes
(``/api/v1/genomics/differential-expression/`` and ``/api/v1/genomics/volcano-plot/``) and one
service (``core/services/genomics/differential_expression.py``). The page fits count models now,
and the two routes and the service are gone.

Four scripts of the replication package loaded that service by its file: the two scripts of the
calibration benchmark, the script of the order sensitivity, and the script that made the calls
with which the count models are compared. They are scripts of version 1.2.0 and have left the
tree: they are in the archive of that version, and the README of the replication package says
so. The calls that the last of them made are stored, and they are the file of version 1.2.0 byte
for byte.

This module holds three things:

- nothing in the server or in the client calls the old routes or names the service;
- the four scripts are gone, the README says where they are, and no script of the package needs
  the service;
- the stored calls are the file of version 1.2.0.
"""

import hashlib
import importlib.util
import re
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from django.urls import Resolver404, resolve

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
CLIENT = ROOT / "frontend" / "src"
REPLICATION = ROOT / "paper" / "replication"

OLD_ROUTES = ("/api/v1/genomics/differential-expression/", "/api/v1/genomics/volcano-plot/")
# What a call of the old routes, or a use of the service, would have to hold.
OF_THE_OLD_ROUTES = ("differential-expression", "volcano-plot", "genomics-de", "genomics-volcano", "differential_expression",
                     "volcano_plot_data", "DifferentialExpressionService")

THE_FOUR_SCRIPTS = ("verification/calibration_partA_continuous.py", "verification/calibration_partB_countglm.py",
                    "verification/independence_permutation_sensitivity.py", "case_study_4/code/phase_d_guardian_analysis.py")
# The archive of version 1.2.0, as CITATION.cff gives it.
TAG, DOI = "v1.2.0", "10.5281/zenodo.21797621"

# paper/replication/case_study_4/outputs/D_guardian_vs_naive.csv as it is in version 1.2.0 (the blob
# 906ac1279c81d97c5d46e7f815b24a90fea90ddb of the repository's history).
THE_STORED_CALLS = REPLICATION / "case_study_4" / "outputs" / "D_guardian_vs_naive.csv"
SHA256_OF_THE_STORED_CALLS_IN_VERSION_1_2_0 = "dbf820e7d64e737cc2c78102efe30275a89e0b3ca805541a4f074202172625c0"


def is_a_test(path):
    return (path.name.startswith("test_") or path.name == "tests.py" or ".test." in path.name
            or bool({"tests", "__tests__", "__mocks__"} & set(path.parts)))


def the_code_of_the_server():
    skipped = {"__pycache__", "migrations", "node_modules", "staticfiles", "media", "count_model_jobs", "htmlcov"}
    kinds = (".py", ".R", ".html", ".txt", ".json", ".yml", ".yaml", ".cfg", ".ini", ".toml")
    return [path for path in sorted(BACKEND.rglob("*")) if path.is_file() and path.suffix in kinds
            and not skipped & set(path.relative_to(BACKEND).parts) and not is_a_test(path.relative_to(BACKEND))]


def the_code_of_the_client():
    return [path for path in sorted(CLIENT.rglob("*")) if path.is_file() and path.suffix in (".js", ".jsx", ".ts", ".tsx", ".json")
            and not is_a_test(path.relative_to(CLIENT))]


def mentions(paths, base):
    found = {}
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        for word in OF_THE_OLD_ROUTES:
            if word in text:
                found.setdefault(str(path.relative_to(base)), []).append((word, text.count(word)))
    return found


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class NothingCallsTheOldRoute(SimpleTestCase):

    def test_the_two_routes_do_not_resolve(self):
        for address in OLD_ROUTES:
            with self.subTest(address=address), self.assertRaises(Resolver404):
                resolve(address)
        # the routes of the count models stand where they stood
        self.assertEqual(resolve("/api/v1/genomics/count-models/").url_name, "genomics-count-models")

    def test_the_service_is_no_module_of_the_application(self):
        self.assertIsNone(importlib.util.find_spec("core.services.genomics.differential_expression"))
        self.assertEqual(sorted(path.name for path in (BACKEND / "core" / "services" / "genomics").iterdir() if path.is_file()),
                         ["__init__.py", "count_model_jobs.py", "count_model_runner.R", "count_models.py", "environment.linux-64.lock"])
        from api.v1 import genomics_views

        self.assertEqual(sorted(name for name in vars(genomics_views) if hasattr(getattr(genomics_views, name), "cls")),
                         ["count_model_job", "count_models"])

    def test_nothing_in_the_server_calls_the_old_routes_or_names_the_service(self):
        files = the_code_of_the_server()
        self.assertGreater(len(files), 300)                                   # the search reads the server, not an empty folder
        for read in ("api/v1/urls.py", "api/v1/genomics_views.py", "core/tasks.py", "core/guardian/router.py"):
            self.assertIn(BACKEND / read, files)
        self.assertEqual(mentions(files, BACKEND), {})

    def test_nothing_in_the_client_calls_the_old_routes(self):
        files = the_code_of_the_client()
        self.assertGreater(len(files), 500)
        self.assertIn(CLIENT / "pages" / "GenomicsAnalysisPage.jsx", files)
        self.assertEqual(mentions(files, CLIENT), {})
        self.assertIn("`${API_BASE}/genomics/count-models/`", (CLIENT / "pages" / "GenomicsAnalysisPage.jsx").read_text(encoding="utf-8"))

    def test_the_search_finds_a_call_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "pages").mkdir()
            (base / "pages" / "Old.jsx").write_text("axios.post(`${API_BASE}/genomics/differential-expression/`, body)\n", encoding="utf-8")
            (base / "loads.py").write_text("from core.services.genomics.differential_expression import DifferentialExpressionService\n",
                                           encoding="utf-8")
            (base / "clean.py").write_text("from core.services.genomics import count_models\n", encoding="utf-8")
            found = mentions(sorted(path for path in base.rglob("*") if path.is_file()), base)
        self.assertEqual(found, {"pages/Old.jsx": [("differential-expression", 1)],
                                 "loads.py": [("differential_expression", 1), ("DifferentialExpressionService", 1)]})
        self.assertTrue(is_a_test(Path("tests/test_x.py")) and is_a_test(Path("pages/__tests__/A.test.jsx")) and is_a_test(Path("a/B.test.js")))
        self.assertFalse(is_a_test(Path("api/v1/urls.py")) or is_a_test(Path("pages/GenomicsAnalysisPage.jsx")))


class TheFourScriptsOfVersion120(SimpleTestCase):

    def test_they_are_gone_from_the_tree(self):
        for script in THE_FOUR_SCRIPTS:
            self.assertFalse((REPLICATION / script).exists(), script)

    def test_the_readme_of_the_replication_package_says_where_they_are_in_two_lines(self):
        readme = (REPLICATION / "README.md").read_text(encoding="utf-8")
        # (a second paragraph of the section, of 23 Dec 2026, names what else left the package; the two lines on the four scripts stand)
        section = readme[readme.index("## What is not in this version\n"):readme.index("The scripts and data of the analyses that the revised article")]
        lines = [line for line in section.splitlines()[1:] if line.strip()]
        self.assertEqual(len(lines), 2)
        for script in THE_FOUR_SCRIPTS:
            self.assertEqual(lines[0].count(f"`{script}`"), 1, script)
        self.assertIn("belong to version 1.2.0: they need its per-gene service, which this version does not have.", lines[0])
        self.assertTrue(lines[1].startswith(f"They are in the archive of version 1.2.0: git tag `{TAG}`, DOI {DOI}."), lines[1])
        self.assertIn("(`case_study_4/outputs/D_guardian_vs_naive.csv`), unchanged.", lines[1])
        # the tag and the DOI are those that the repository gives for version 1.2.0
        release = (ROOT / "scripts" / "enter_the_release.py").read_text(encoding="utf-8")
        self.assertIn(f'"{DOI}": "1.2.0"', release)                       # the script of the release keeps it as the DOI of that version
        manuscript = (ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8")
        # since version 1.3.0 is released, the article names the tag and the DOI of 1.3.0 under its availability; it names the archive of 1.2.0 where it speaks of that analysis
        self.assertIn(f"The per-gene analysis of version 1.2.0 of the platform (archived, DOI {DOI})", manuscript)
        # the README of the study says the same of the script that made the calls
        study = " ".join((REPLICATION / "case_study_4" / "README.md").read_text(encoding="utf-8").split())
        self.assertIn(f"(`code/phase_d_guardian_analysis.py`): it needs the per-gene service of version 1.2.0 and is in the archive of that "
                      f"version (git tag `{TAG}`, DOI {DOI}).", study)

    def test_no_script_of_the_package_needs_the_service(self):
        needing = [str(path.relative_to(REPLICATION)) for path in sorted(REPLICATION.rglob("*")) if path.is_file()
                   and path.suffix in (".py", ".R") and re.search(r"DifferentialExpressionService|differential_expression\.py",
                                                                    path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(needing, [])

    def test_no_test_names_them_but_this_one(self):
        names = [Path(script).stem for script in THE_FOUR_SCRIPTS]
        naming = sorted(str(path.relative_to(BACKEND)) for path in BACKEND.rglob("test*.py")
                        if "node_modules" not in path.parts and any(name in path.read_text(encoding="utf-8", errors="replace") for name in names))
        # (the third names the stored results of one of them, which left the replication package with the other files of the benchmark)
        self.assertEqual(naming, ["tests/test_manuscript_narrowed_to_guardian.py", "tests/test_manuscript_the_genomics_page.py",
                                  "tests/test_the_per_gene_test_left_the_server.py"])


class TheStoredCallsOfVersion120(SimpleTestCase):

    def test_the_stored_calls_are_the_file_of_version_1_2_0_byte_for_byte(self):
        stored = THE_STORED_CALLS.read_bytes()
        self.assertEqual(hashlib.sha256(stored).hexdigest(), SHA256_OF_THE_STORED_CALLS_IN_VERSION_1_2_0)
        lines = stored.decode("utf-8").splitlines()
        self.assertEqual(len(lines), 27222)                                    # a line of names and 27,221 genes
        self.assertTrue(lines[0].startswith("ensembl_gene_id,"))
