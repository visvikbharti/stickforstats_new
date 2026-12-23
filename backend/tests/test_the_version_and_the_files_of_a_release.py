"""One version in every file that names it, and the two files that an archive of a release is described by.

stickforstats/version.py holds the version. The health route, the OpenAPI schema and the receipts read it; the
client's package, the Python client of the repository, CITATION.cff, .zenodo.json, the README, the document of the
API, the release notes and the manuscript are held to it here.

CITATION.cff is held to the schema of the Citation File Format 1.2.0 (tests/data/citation_file_format_1.2.0_schema.json,
copied on 22 Dec 2026 from github.com/citation-file-format/citation-file-format, tag 1.2.0; its licence is CC-BY-4.0).
.zenodo.json is held to the fields that Zenodo reads from it when it archives a release of the repository: a file
that Zenodo cannot read makes that archive fail, and nothing says so on GitHub. The authors of both files are those
of the first lines of the manuscript, in their order, with their affiliations and their ORCID identifiers.
"""
import json
import re
from pathlib import Path

import jsonschema
import yaml
from django.test import SimpleTestCase, TestCase

from stickforstats.version import VERSION

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
ZENODO_FIELDS = {"title", "upload_type", "publication_type", "image_type", "publication_date", "description", "creators", "access_right", "license",
                 "embargo_date", "access_conditions", "doi", "prereserve_doi", "keywords", "notes", "related_identifiers", "contributors",
                 "references", "communities", "grants", "version", "language", "subjects"}
ZENODO_RELATIONS = {"isCitedBy", "cites", "isSupplementTo", "isSupplementedBy", "isContinuedBy", "continues", "isDescribedBy", "describes",
                    "hasMetadata", "isMetadataFor", "isNewVersionOf", "isPreviousVersionOf", "isPartOf", "hasPart", "isReferencedBy",
                    "references", "isDocumentedBy", "documents", "isCompiledBy", "compiles", "isVariantFormOf", "isOriginalFormOf",
                    "isIdenticalTo", "isAlternateIdentifier", "isReviewedBy", "reviews", "isDerivedFrom", "isSourceOf", "requires",
                    "isRequiredBy", "isObsoletedBy", "obsoletes"}
# what version 1.2.0 said of itself and the manuscript has taken back
TAKEN_BACK = ("reroute", "autonomous test selection", "nine validators", "without deep statistical expertise", "multi-tenant",
              "default precondition", "meta-analysis", "power analysis", "power-analysis", "manuscript review", "manuscript-review",
              "calibration", "verif")


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class TheVersionIsOneTest(TestCase):
    def test_it_is_written_as_three_numbers(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")

    def test_the_server_answers_it(self):
        health = self.client.get("/api/v1/health/", secure=True)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["version"], VERSION)
        from api.v1 import schema_views
        build = next(getattr(schema_views, name) for name in dir(schema_views)
                     if callable(getattr(schema_views, name)) and (getattr(schema_views, name).__doc__ or "").startswith("Build and return the complete OpenAPI"))
        self.assertEqual(build()["info"]["version"], VERSION)
        from core.services import receipt_service
        self.assertEqual(receipt_service.PLATFORM_VERSION, VERSION)

    def test_the_two_clients_carry_it(self):
        package = json.loads(read("frontend/package.json"))
        lock = json.loads(read("frontend/package-lock.json"))
        self.assertEqual(package["version"], VERSION)
        self.assertEqual(lock["version"], VERSION)
        self.assertEqual(lock["packages"][""]["version"], VERSION)
        self.assertRegex(read("sdk/python/pyproject.toml"), rf'(?m)^version = "{re.escape(VERSION)}"$')
        # the Python client reads its version from the metadata of its package, which pyproject.toml gives
        self.assertIn("pyproject.toml", read("sdk/python/src/stickforstats/_version.py"))

    def test_the_image_of_the_client_is_built_with_it(self):
        # the version that the client shows is given to its build; where none is given, the fallback is the version too
        places = {".github/workflows/ci.yml": r"REACT_APP_VERSION=(\S+)", "docker-compose.yml": r"REACT_APP_VERSION: \$\{VERSION:-([^}]+)\}",
                  "docker-compose.local.yml": r'REACT_APP_VERSION: "([^"]+)"', "frontend/docker-entrypoint.sh": r"\$\{REACT_APP_VERSION:-([^}]+)\}",
                  "frontend/webpack.production.config.js": r"process\.env\.REACT_APP_VERSION \|\| '([^']+)'",
                  # the footer of the client reads it here
                  "frontend/src/version.js": r"process\.env\.REACT_APP_VERSION \|\| '([^']+)'"}
        for path, pattern in places.items():
            found = re.findall(pattern, read(path))
            self.assertTrue(found, path)
            self.assertEqual(set(found), {VERSION}, path)

    def test_the_tag_of_the_images_of_a_site_is_a_place_and_no_version(self):
        # docker-compose.yml names its two images with the tag 1.0.0 where no other is given, and scripts/deploy.sh puts the images
        # of the commit that it deploys under that tag and takes them back from it: the tag is where a release is put, whatever
        # its version
        compose, deploy = read("docker-compose.yml"), read("scripts/deploy.sh")
        self.assertEqual(set(re.findall(r"image: stickforstats/(?:backend|frontend):\$\{VERSION:-([^}]+)\}", compose)), {"1.0.0"})
        self.assertIn('run docker tag "$REGISTRY/$img:$SHA" "stickforstats/$img:1.0.0"', deploy)

    def test_the_two_files_of_the_archive_carry_it(self):
        self.assertEqual(str(yaml.safe_load(read("CITATION.cff"))["version"]), VERSION)
        self.assertEqual(json.loads(read(".zenodo.json"))["version"], VERSION)

    def test_the_texts_name_it(self):
        self.assertIn(f"note   = {{Software, version {VERSION}}}", read("README.md"))
        self.assertIn(f"**Version of the software**: {VERSION}.", read("docs/API_DOCUMENTATION.md"))
        notes = ROOT / "docs" / f"RELEASE_NOTES_v{VERSION}.md"
        self.assertTrue(notes.is_file())
        self.assertIn(VERSION, notes.read_text(encoding="utf-8").split("\n")[0])
        manuscript = re.sub(r"<!--.*?-->", "", (PAPER / "manuscript.md").read_text(encoding="utf-8"), flags=re.S)
        self.assertEqual(len(re.findall(rf"This article describes version {re.escape(VERSION)}[,; ]", manuscript)), 2)    # before a release and after
        self.assertIn(f"(\x60sdk/python\x60, version {VERSION})", manuscript)
        # no file of the release says that it is another version of the software
        for path in ("README.md", "CITATION.cff", ".zenodo.json"):
            said = re.findall(r"[Vv]ersion:? (\d+\.\d+\.\d+)", read(path).replace("cff-version: 1.2.0", ""))
            self.assertEqual([version for version in said if version not in (VERSION, "1.2.0")], [], path)


class Authors(SimpleTestCase):
    def of_the_manuscript(self):
        head = re.sub(r"<!--.*?-->", "", (PAPER / "manuscript.md").read_text(encoding="utf-8"), flags=re.S).split("## Abstract")[0]
        names = re.findall(r"\*\*([^*]+)\*\*\^([0-9,]+)", head)
        places = dict(re.findall(r"(?m)^(\d)\. (.+)$", head))
        orcid = dict(re.findall(r"([A-Z][a-z]+ [A-Z][a-z]+) (\d{4}-\d{4}-\d{4}-\d{3}[\dX])", head))
        self.assertEqual([name for name, _numbers in names], ["Vishal Bharti", "Debojyoti Chakraborty"])
        return [(name, "; ".join(places[n] for n in numbers.strip(",").split(",") if n), orcid[name]) for name, numbers in names]


class TheCitationFileTest(Authors):
    def setUp(self):
        self.cff = yaml.safe_load(read("CITATION.cff"))

    def test_it_is_valid_by_the_schema_of_its_format(self):
        schema = json.loads((Path(__file__).resolve().parent / "data" / "citation_file_format_1.2.0_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(self.cff["cff-version"], "1.2.0")
        jsonschema.validate(self.cff, schema, cls=jsonschema.Draft7Validator, format_checker=jsonschema.FormatChecker())
        with self.assertRaises(jsonschema.ValidationError):               # the schema does refuse a file that is wrong
            jsonschema.validate(dict(self.cff, version=["1.3.0"]), schema, cls=jsonschema.Draft7Validator)

    def test_the_authors_are_those_of_the_manuscript(self):
        authors = [(f"{a['given-names']} {a['family-names']}", a["affiliation"], a["orcid"].rsplit("/", 1)[1]) for a in self.cff["authors"]]
        self.assertEqual(authors, self.of_the_manuscript())
        self.assertNotIn("@", read("CITATION.cff"))

    def test_it_gives_no_day_and_no_version_doi_before_the_release(self):
        self.assertEqual(self.cff["doi"], "10.5281/zenodo.21258381")        # the concept DOI
        if "date-released" in self.cff or "identifiers" in self.cff:
            # entered at the release, both or neither, and never those of version 1.2.0
            self.assertIn("date-released", self.cff)
            self.assertIn("identifiers", self.cff)
            self.assertNotIn("10.5281/zenodo.21797621", read("CITATION.cff"))
            self.assertNotEqual(str(self.cff["date-released"]), "2026-08-05")

    def test_it_says_nothing_that_the_manuscript_took_back(self):
        said = (self.cff["abstract"] + " " + " ".join(self.cff["keywords"])).lower()
        for words in TAKEN_BACK:
            self.assertNotIn(words, said)
        self.assertIn("reports what it found with the result", self.cff["abstract"])


class TheZenodoFileTest(Authors):
    def setUp(self):
        self.zenodo = json.loads(read(".zenodo.json"))

    def test_it_holds_the_fields_that_zenodo_reads_and_no_other(self):
        self.assertEqual(sorted(set(self.zenodo) - ZENODO_FIELDS), [])
        for needed in ("title", "upload_type", "description", "creators", "access_right", "license", "version"):
            self.assertIn(needed, self.zenodo)
        self.assertEqual(self.zenodo["upload_type"], "software")
        self.assertEqual(self.zenodo["access_right"], "open")
        self.assertEqual(self.zenodo["license"], "MIT")
        for field in ("title", "description", "notes", "version", "language"):
            self.assertIsInstance(self.zenodo[field], str)
            self.assertTrue(self.zenodo[field].strip())
        self.assertTrue(all(isinstance(word, str) and word.strip() for word in self.zenodo["keywords"]))
        if "publication_date" in self.zenodo:
            self.assertRegex(self.zenodo["publication_date"], r"^\d{4}-\d{2}-\d{2}$")

    def test_every_creator_and_every_related_identifier_has_the_form_that_zenodo_reads(self):
        for creator in self.zenodo["creators"]:
            self.assertEqual(sorted(set(creator) - {"name", "affiliation", "orcid", "gnd"}), [])
            self.assertRegex(creator["name"], r"^[^,]+, [^,]+$")                       # family name, given names
            self.assertRegex(creator["orcid"], r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")      # the identifier alone, without an address
        for related in self.zenodo["related_identifiers"]:
            self.assertEqual(sorted(set(related) - {"identifier", "relation", "scheme", "resource_type"}), [])
            self.assertIn(related["relation"], ZENODO_RELATIONS)
            self.assertTrue(related["identifier"].strip())

    def test_the_creators_are_the_authors_of_the_manuscript(self):
        creators = [(" ".join(reversed(c["name"].split(", "))), c["affiliation"], c["orcid"]) for c in self.zenodo["creators"]]
        self.assertEqual(creators, self.of_the_manuscript())
        self.assertNotIn("@", read(".zenodo.json"))

    def test_it_says_what_the_readme_says_and_nothing_that_the_manuscript_took_back(self):
        readme = read("README.md")
        readme = " ".join(readme.split())
        self.assertIn("StickForStats is an open-source web platform for statistical analysis. Its Guardian system checks", readme)
        self.assertEqual(self.zenodo["title"], "StickForStats: a statistical analysis platform that checks the assumptions of a test before it runs")
        said = " ".join([self.zenodo["title"], self.zenodo["description"], self.zenodo["notes"], " ".join(self.zenodo["keywords"])]).lower()
        for words in TAKEN_BACK:
            if words == "verif":
                continue
            self.assertNotIn(words, said)
        self.assertNotIn("verif", said.replace("guardian does not verify an analysis", ""))
        sentence = ("checks the assumptions of a statistical test before the test is run, for the procedures of its registry, on the routes that "
                    "ask it, and reports what it found with the result; an analysis outside the registry is said to be not assessed")
        self.assertIn(sentence, self.zenodo["description"])
        self.assertIn(sentence.replace("a statistical test", "a test").replace("the procedures", "the 18 procedures"), readme)
        # the scores of the first case study are in the repository, as the notes say
        self.assertIn("paper/replication/data/crispr_topsis_scores.json", self.zenodo["notes"])
        self.assertTrue((ROOT / "paper/replication/data/crispr_topsis_scores.json").is_file())
        keywords = re.search(r"## Keywords\n\n(?:<!--.*?-->)?(.+)\n", (PAPER / "manuscript.md").read_text(encoding="utf-8")).group(1)
        self.assertEqual([word.lower() for word in self.zenodo["keywords"]], [word.strip().lower() for word in keywords.split(";")])
