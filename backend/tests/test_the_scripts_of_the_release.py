"""The two scripts of the day of a release, each run on a copy of the files that it changes.

scripts/take_out_the_marks.py lists and removes the marks for the authors' reading, or checks that none is left.
scripts/enter_the_release.py enters the day, the tag and the version DOI of a release into five files. Neither is run
on the repository by these tests: they copy the files into a folder of their own.
"""
import datetime
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import jsonschema
import yaml
from django.test import SimpleTestCase

from stickforstats.version import VERSION

ROOT = Path(__file__).resolve().parents[2]
FILES = ("paper/bmc_bioinformatics/manuscript.md", "paper/bmc_bioinformatics/additional_file_1.md", "CITATION.cff", ".zenodo.json", "README.md",
         "backend/stickforstats/version.py")
COMMENT = re.compile(r"<!--.*?-->", re.S)
DOI = "10.5281/zenodo.99999999"
# The day and the version DOI of the release of version 1.3.0, as the tree holds them since that day.
ENTERED_DAY, ENTERED_DOI = "2026-12-24", "10.5281/zenodo.25597240"


class OnACopy(SimpleTestCase):
    def setUp(self):
        self.copy = Path(tempfile.mkdtemp())
        self.outside = Path(tempfile.mkdtemp())
        for name in FILES:
            (self.copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, self.copy / name)

    def tearDown(self):
        shutil.rmtree(self.copy)
        shutil.rmtree(self.outside)

    def run_script(self, name, *words):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / name), *words, "--root", str(self.copy)], capture_output=True, text=True)

    def text(self, name):
        return (self.copy / name).read_text(encoding="utf-8")


class TheMarksTest(OnACopy):
    def test_the_check_fails_while_a_mark_is_left_and_passes_when_none_is(self):
        # a mark, not the initials of an author, which the article holds too
        marked = [name for name in FILES[:2]
                  if re.search(r"<!-- (DRAFT, to be read by V\.B\.|FOR V\.B\.)", (ROOT / name).read_text(encoding="utf-8"))]
        check = self.run_script("take_out_the_marks.py", "--check")
        self.assertEqual(check.returncode, 1 if marked else 0, check.stdout[-300:])
        (self.copy / FILES[0]).write_text("# A title\n\n<!-- DRAFT, to be read by V.B. (1 Jan 2027): a sentence. -->A sentence.\n", encoding="utf-8")
        (self.copy / FILES[1]).write_text("# Another\n\nNothing is marked. <!-- a note of a script -->\n", encoding="utf-8")
        check = self.run_script("take_out_the_marks.py", "--check")
        self.assertEqual(check.returncode, 1)
        self.assertIn("manuscript.md:3: <!-- DRAFT, to be read by V.B. (1 Jan 2027): a sentence. -->", check.stdout)
        self.assertIn("1 marks are left", check.stdout)
        (self.copy / FILES[0]).write_text("# A title\n\nA sentence.\n", encoding="utf-8")
        check = self.run_script("take_out_the_marks.py", "--check")
        self.assertEqual((check.returncode, check.stdout.strip()), (0, "no mark is left"))

    def test_the_marks_are_listed_and_taken_out_and_no_word_of_the_article_changes(self):
        before = {name: self.text(name) for name in FILES[:2]}
        marks = sum(len(re.findall(r"<!-- (?:DRAFT, to be read by V\.B\.|FOR V\.B\.).*?-->|<!-- end of draft -->", text, flags=re.S)) for text in before.values())
        listing = self.outside / "the_marks.md"
        ran = self.run_script("take_out_the_marks.py", "--list", str(listing))
        self.assertEqual(ran.returncode, 0, ran.stderr[-300:])
        self.assertIn(f"{marks} marks listed in the_marks.md and taken out; 0 left", ran.stdout)
        listed = listing.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"(?m)^- line \d+: <!-- ", listed)), marks)
        for name in FILES[:2]:
            after = self.text(name)
            self.assertEqual([c[:40] for c in COMMENT.findall(after) if "V.B." in c], [])          # no comment for an author is left
            self.assertNotIn("end of draft", after)
            flat = lambda words: re.sub(r"\s+", " ", COMMENT.sub("", words)).strip()                    # noqa: E731
            self.assertEqual(flat(after), flat(before[name]))                                      # what is rendered is the same
            self.assertEqual(len(COMMENT.findall(after)), len([c for c in COMMENT.findall(before[name]) if "V.B." not in c and "end of draft" not in c]))
        self.assertEqual(self.run_script("take_out_the_marks.py", "--check").returncode, 0)

    def test_the_list_is_not_written_into_the_repository(self):
        ran = self.run_script("take_out_the_marks.py", "--list", str(self.copy / "the_marks.md"))
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn("outside the repository", ran.stderr)
        self.assertFalse((self.copy / "the_marks.md").exists())


class TheReleaseIsEnteredTest(OnACopy):
    def setUp(self):
        """The tree holds the release since it was made. The script is tried on a copy as it stood before: what was entered is taken out of the copy."""
        super().setUp()
        spec = importlib.util.spec_from_file_location("enter_the_release", ROOT / "scripts" / "enter_the_release.py")
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        released = datetime.date.fromisoformat(ENTERED_DAY)
        for name, before, after in script.places(VERSION, f"{released.day} {released.strftime('%B %Y')}", ENTERED_DOI):
            after = after.replace("{date}", ENTERED_DAY)
            text = self.text(name)
            self.assertEqual(text.count(after), 1, (name, after[:70]))                              # the tree holds what the script enters
            (self.copy / name).write_text(text.replace(after, before, 1), encoding="utf-8")
        zenodo = json.loads(self.text(".zenodo.json"))
        self.assertEqual(zenodo.pop("publication_date"), ENTERED_DAY)
        (self.copy / ".zenodo.json").write_text(json.dumps(zenodo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def test_the_tree_holds_the_release_of_this_version(self):
        for name in FILES[:3] + ("README.md",):
            self.assertIn(ENTERED_DOI, (ROOT / name).read_text(encoding="utf-8"), name)
            self.assertNotIn(ENTERED_DOI, self.text(name), name)                                    # and the copy of these tests does not
        cff = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
        self.assertEqual((str(cff["date-released"]), cff["identifiers"][0]["value"]), (ENTERED_DAY, ENTERED_DOI))
        self.assertEqual(json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))["publication_date"], ENTERED_DAY)

    def test_the_day_the_tag_and_the_doi_stand_in_the_five_files(self):
        ran = self.run_script("enter_the_release.py", VERSION, "2027-01-15", DOI)
        self.assertEqual(ran.returncode, 0, ran.stderr[-600:])
        self.assertIn(f"version {VERSION}, tag v{VERSION}, released on 15 January 2027, version DOI {DOI}: entered in 5 files", ran.stdout)
        manuscript = self.text(FILES[0])
        self.assertIn(f"This article describes version {VERSION} (git tag \x60v{VERSION}\x60, version DOI {DOI}, released on 15 January 2027)\n", manuscript)
        self.assertIn(f"This article describes version {VERSION} (git tag \x60v{VERSION}\x60, version DOI https://doi.org/{DOI}, released on 15 January 2027). ", manuscript)
        self.assertNotIn("entered here when it is released", manuscript)
        self.assertIn(f"Version {VERSION} is the git tag \x60v{VERSION}\x60, archived on Zenodo as {DOI} (released on 15 January 2027).", self.text(FILES[1]))
        self.assertNotIn("are entered here when it is released", self.text(FILES[1]))
        cff = yaml.safe_load(self.text("CITATION.cff"))
        self.assertEqual((str(cff["date-released"]), cff["doi"], cff["identifiers"]),
                         ("2027-01-15", "10.5281/zenodo.21258381", [{"type": "doi", "value": DOI, "description": f"Archived snapshot of v{VERSION} (this release)"}]))
        schema = json.loads((Path(__file__).resolve().parent / "data" / "citation_file_format_1.2.0_schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(cff, schema, cls=jsonschema.Draft7Validator, format_checker=jsonschema.FormatChecker())
        zenodo = json.loads(self.text(".zenodo.json"))
        self.assertEqual((zenodo["publication_date"], zenodo["version"]), ("2027-01-15", VERSION))
        without_the_day = lambda entries: {k: v for k, v in entries.items() if k != "publication_date"}     # noqa: E731
        self.assertEqual(without_the_day(json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))), without_the_day(zenodo))
        self.assertIn("  doi    = {" + DOI + "},\n  note   = {Software, version " + VERSION + "}\n", self.text("README.md"))

    def test_a_second_run_writes_nothing(self):
        self.assertEqual(self.run_script("enter_the_release.py", VERSION, "2027-01-15", DOI).returncode, 0)
        entered = {name: self.text(name) for name in FILES}
        again = self.run_script("enter_the_release.py", VERSION, "2027-01-16", "10.5281/zenodo.88888888")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("nothing was written", again.stderr)
        self.assertEqual({name: self.text(name) for name in FILES}, entered)

    def test_what_is_refused(self):
        before = {name: self.text(name) for name in FILES}
        for words, said in ((("9.9.9", "2027-01-15", DOI), "the version of the code is"), ((VERSION, "15 January 2027", DOI), "not a date"),
                            ((VERSION, "2027-02-30", DOI), "not a date"), ((VERSION, "2027-01-15", "10.5281/zenodo.21258381"), "the concept DOI"),
                            ((VERSION, "2027-01-15", "10.5281/zenodo.21797621"), "the DOI of version 1.2.0"),
                            ((VERSION, "2027-01-15", "https://doi.org/10.5281/zenodo.99999999"), "not a DOI of Zenodo")):
            ran = self.run_script("enter_the_release.py", *words)
            self.assertNotEqual(ran.returncode, 0, words)
            self.assertIn(said, ran.stderr, words)
        self.assertEqual({name: self.text(name) for name in FILES}, before)

    def test_a_file_of_the_archive_that_holds_a_day_already_and_nothing_is_written(self):
        zenodo = json.loads(self.text(".zenodo.json"))
        (self.copy / ".zenodo.json").write_text(json.dumps(dict(zenodo, publication_date="2026-08-05"), indent=2) + "\n", encoding="utf-8")
        before = {name: self.text(name) for name in FILES}
        ran = self.run_script("enter_the_release.py", VERSION, "2027-01-15", DOI)
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn(".zenodo.json: holds a publication_date already", ran.stderr)
        self.assertEqual({name: self.text(name) for name in FILES}, before)

    def test_one_place_missing_and_nothing_is_written(self):
        (self.copy / "README.md").write_text(self.text("README.md").replace("note   = {Software, version", "note = {Software, version"), encoding="utf-8")
        before = {name: self.text(name) for name in FILES}
        ran = self.run_script("enter_the_release.py", VERSION, "2027-01-15", DOI)
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn("README.md: found 0 times, not once", ran.stderr)
        self.assertEqual({name: self.text(name) for name in FILES}, before)
