"""The Word files of the manuscript and of Additional file 1, and the reading of tracked changes.

paper/bmc_bioinformatics/build_the_documents.py writes the two texts as Word files without their comments, with
line numbers, page numbers and double spacing inside the properties of the section, and with change tracking on.
read_the_tracked_changes.py reads back what a reader typed into such a file. The build needs pandoc: where pandoc is
not installed, the tests of the build are skipped and those of the reading run.
"""
import importlib.util
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"


def script(name):
    spec = importlib.util.spec_from_file_location(name, PAPER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheSourcesTest(unittest.TestCase):
    def test_no_line_of_text_becomes_a_heading_by_a_rule_under_it(self):
        # in Markdown a line of text with "---" on the line under it is a heading: a rule stands after an empty line
        for name in ("manuscript.md", "additional_file_1.md"):
            lines = re.sub(r"<!--.*?-->", "", (PAPER / name).read_text(encoding="utf-8"), flags=re.S).split("\n")
            under_text = [lines[i - 1][:50] for i, line in enumerate(lines) if re.fullmatch(r"-{3,}|={3,}", line.strip()) and i and lines[i - 1].strip()
                          and not lines[i - 1].startswith("|")]
            self.assertEqual(under_text, [], name)

    def test_a_comment_that_is_not_closed_stops_the_build(self):
        build = script("build_the_documents")
        self.assertEqual(build.without_comments("a <!-- mark\nover two lines --> b"), "a  b")
        with self.assertRaises(SystemExit):
            build.without_comments("a <!-- never closed")


@unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
class TheBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = script("build_the_documents")
        cls.folder = Path(tempfile.mkdtemp())
        cls.files = {name: cls.build.built(name, cls.folder, "test")[0] for name in cls.build.SOURCES}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def part(self, name, part):
        with zipfile.ZipFile(self.files[name]) as archive:
            return archive.read(part).decode("utf-8")

    def test_the_line_numbers_and_the_foot_stand_inside_the_properties_of_the_section(self):
        for name in self.files:
            document = self.part(name, "word/document.xml")
            section = re.search(r"<w:sectPr>(.*?)</w:sectPr>\s*</w:body>", document, flags=re.S)
            self.assertIsNotNone(section, name)
            self.assertIn('<w:lnNumType w:countBy="1" w:restart="continuous"/>', section.group(1))
            self.assertIn('<w:footerReference w:type="default" r:id="rIdFooterOfThePage"/>', section.group(1))
            self.assertNotIn("<w:lnNumType", document.replace(section.group(0), ""))               # and nowhere outside it
            self.assertIn(" PAGE ", self.part(name, "word/footer1.xml"))
            self.assertIn('Target="footer1.xml"', self.part(name, "word/_rels/document.xml.rels"))
            self.assertIn('w:line="480"', self.part(name, "word/styles.xml"))
            self.assertIn("<w:trackRevisions/>", self.part(name, "word/settings.xml"))

    def test_no_mark_for_the_authors_is_rendered_and_the_tables_and_figures_are_there(self):
        for name, source in self.build.SOURCES.items():
            document = self.part(name, "word/document.xml")
            for mark in ("DRAFT, to be read by", "FOR V.B.", "&lt;!--", "end of draft"):
                self.assertNotIn(mark, document, (name, mark))
            counts = self.build.checked(self.files[name], self.build.without_comments(source.read_text(encoding="utf-8")))
            self.assertGreater(counts["tables"], 0)
        self.assertEqual(self.build.checked(self.files["manuscript"], self.build.without_comments(
            self.build.SOURCES["manuscript"].read_text(encoding="utf-8")))["figures"], 3)

    def test_the_keywords_are_a_paragraph_and_no_heading(self):
        document = self.part("manuscript", "word/document.xml")
        paragraph = re.search(r"<w:p>(?:(?!</w:p>).)*Statistical assumptions; Assumption checking(?:(?!</w:p>).)*</w:p>", document, flags=re.S).group(0)
        self.assertNotIn('<w:pStyle w:val="Heading', paragraph)

    def test_the_figures_are_named_by_their_numbers(self):
        figures = self.build.figures_of(self.build.SOURCES["manuscript"].read_text(encoding="utf-8"))
        self.assertEqual([number for number, _path in figures], [1, 2, 3])
        for _number, path in figures:
            self.assertTrue(path.is_file(), path)

    def test_a_file_that_was_just_built_holds_no_change(self):
        reader = script("read_the_tracked_changes")
        self.assertEqual(reader.changes_of(self.files["manuscript"]), ([], []))


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCUMENT = f"""<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Background</w:t></w:r></w:p>
<w:p><w:r><w:t xml:space="preserve">A statistical test rests on </w:t></w:r><w:del w:id="1" w:author="V. B." w:date="2026-12-23T10:00:00Z"><w:r><w:delText>assumptions</w:delText></w:r></w:del><w:ins w:id="2" w:author="V. B." w:date="2026-12-23T10:00:00Z"><w:r><w:t>conditions</w:t></w:r></w:ins><w:r><w:t xml:space="preserve">, and they are seldom </w:t></w:r><w:ins w:id="3" w:author="V. B." w:date="2026-12-23T10:01:00Z"><w:r><w:t xml:space="preserve">fully </w:t></w:r></w:ins><w:r><w:t>reported.</w:t></w:r></w:p>
<w:p><w:r><w:t>Nothing changed here.</w:t></w:r></w:p>
<w:p><w:pPr><w:rPr><w:del w:id="4" w:author="V. B." w:date="2026-12-23T10:02:00Z"/></w:rPr></w:pPr><w:del w:id="5" w:author="V. B." w:date="2026-12-23T10:02:00Z"><w:r><w:delText>A sentence that goes.</w:delText></w:r></w:del></w:p>
<w:p><w:pPr><w:rPr><w:ins w:id="6" w:author="V. B." w:date="2026-12-23T10:03:00Z"/></w:rPr></w:pPr><w:ins w:id="7" w:author="V. B." w:date="2026-12-23T10:03:00Z"><w:r><w:t>A sentence that is new.</w:t></w:r></w:ins></w:p>
<w:sectPr/></w:body></w:document>"""
COMMENTS = f"""<?xml version="1.0" encoding="UTF-8"?><w:comments {W}><w:comment w:id="0" w:author="V. B." w:date="2026-12-23T10:05:00Z"><w:p><w:r><w:t>Is this the right year?</w:t></w:r></w:p></w:comment></w:comments>"""


class TheReadingOfTrackedChangesTest(unittest.TestCase):
    def setUp(self):
        self.reader = script("read_the_tracked_changes")
        self.folder = Path(tempfile.mkdtemp())
        self.docx = self.folder / "changed.docx"
        with zipfile.ZipFile(self.docx, "w") as archive:
            archive.writestr("word/document.xml", DOCUMENT)
            archive.writestr("word/comments.xml", COMMENTS)

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_old_words_and_new_words_with_their_places(self):
        found, notes = self.reader.changes_of(self.docx)
        self.assertEqual([(entry["paragraph"], entry["under"], entry["whole"]) for entry in found],
                         [(2, "Background", None), (4, "Background", "the paragraph was struck"), (5, "Background", "a new paragraph")])
        first = found[0]
        self.assertEqual(first["begins"], "A statistical test rests on assumptions, and they are seldom")       # its first ten words, as they were
        self.assertEqual(first["changes"], [
            {"after the words": "A statistical test rests on", "old": "assumptions", "new": "conditions", "who": "V. B.", "when": "2026-12-23"},
            {"after the words": "A statistical test rests on conditions, and they are seldom", "old": "", "new": "fully ", "who": "V. B.",
             "when": "2026-12-23"}])
        self.assertEqual(found[1]["changes"][0]["old"], "A sentence that goes.")
        self.assertEqual(found[2]["changes"][0]["new"], "A sentence that is new.")
        self.assertEqual(notes, [{"who": "V. B.", "when": "2026-12-23", "says": "Is this the right year?"}])

    def test_the_list_says_them_in_words(self):
        said = self.reader.listed(*self.reader.changes_of(self.docx))
        self.assertIn("4 changes in 3 paragraphs; 1 comments.", said)
        self.assertIn('Paragraph 2, under "Background", which begins: "A statistical test rests on assumptions, and they are seldom"', said)
        self.assertIn('after "...A statistical test rests on": "assumptions" became "conditions" [V. B. 2026-12-23]', said)
        self.assertIn('put in "fully "', said)
        self.assertIn('taken out "A sentence that goes."', said)
        self.assertIn("(a new paragraph)", said)
        self.assertIn("[V. B. 2026-12-23] Is this the right year?", said)


OLD = """# An old title

## Background

A statistical test rests on assumptions, and they are seldom checked.

## A section that goes

Its first paragraph.

Its second paragraph.

Its third paragraph, with <!-- a note --> a note.

## Results

| a | b |
|---|---|
| 1 | 2 |

This paragraph goes without a trace.

The last paragraph stays as it is.
"""
NEW = """# A new title

## Background

A statistical test rests on assumptions, and published analyses seldom say whether they were checked [1].

A paragraph that is new, with **bold** words.

## Results

| a | b |
|---|---|
| 1 | 3 |

The last paragraph stays as it is.
"""


class TheMarkedCopyTest(unittest.TestCase):
    def setUp(self):
        self.script = script("build_the_marked_copy")
        self.text, self.counted = self.script.marked(OLD, NEW)

    def test_a_changed_paragraph_is_shown_word_by_word(self):
        self.assertIn("A statistical test rests on assumptions, and [published analyses seldom say whether]{.underline} they "
                      "~~are seldom checked.~~ [were checked \\[1\\].]{.underline}", self.text)
        self.assertEqual(self.counted["changed"], 1)

    def test_what_is_new_is_underlined_and_what_stays_is_plain(self):
        self.assertIn("[A paragraph that is new, with bold words.]{.underline}", self.text)
        self.assertIn("\n\nThe last paragraph stays as it is.\n", self.text)
        self.assertIn("## Background\n", self.text)
        self.assertIn("# [A new title]{.underline}", self.text)
        self.assertIn("# ~~An old title~~", self.text)

    def test_one_removed_paragraph_is_struck_and_a_removed_section_is_told_in_a_line(self):
        self.assertIn("~~This paragraph goes without a trace.~~", self.text)
        self.assertIn('~~\\[Removed from the submitted text: 4 blocks, 17 words, under the headings "A section that goes".\\]~~', self.text)
        self.assertNotIn("Its second paragraph", self.text)
        self.assertNotIn("a note", self.text)                                   # a comment of the source is no part of either text
        self.assertEqual((self.counted["removed, shown"], self.counted["removed, told in a line"]), (3, 4))   # a title, a table, a paragraph

    def test_a_changed_table_is_shown_as_it_stands_under_a_line_that_says_so(self):
        self.assertIn("[\\[The table that follows is new or was changed; it is shown as it now stands.\\]]{.underline}\n\n| a | b |\n|---|---|\n| 1 | 3 |", self.text)
        self.assertNotIn("| 1 | 2 |", self.text)
        self.assertIn("~~\\[Removed from the submitted text: a table, which began: \\| a \\| b \\|\\]~~", self.text)

    def test_the_two_texts_alike_give_no_mark(self):
        text, counted = self.script.marked(NEW, NEW)
        self.assertNotIn("~~", text)
        self.assertNotIn("{.underline}", text)
        self.assertEqual((counted["changed"], counted["new"], counted["words taken out"], counted["words put in"]), (0, 0, 0, 0))
