"""The data fields of /modules/nonparametric-real hold their text, and the text is read in one place.

Each field showed the numbers it had parsed and parsed again at every key: the key Enter, a decimal
point and a minus sign were swallowed, and a blank line or a word in a pasted column was dropped
while the values after it moved up. These tests hold the shape of the repair in the page's source,
that no other file of the client builds the text of a field from parsed numbers, and the section of
the release notes. What a field holds, what is sent and each sentence of refusal are held by the
tests of the client: frontend/src/modules/__tests__/nonParametricFields.test.js and
NonParametricFields.thePage.test.jsx.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR).parent
SOURCES = ROOT / "frontend" / "src"
PAGE = SOURCES / "modules" / "NonParametricTestsRealProfessional.jsx"
READER = SOURCES / "modules" / "nonParametricFields.js"
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
TITLE = "\n## The data fields of the non-parametric page keep what is entered\n"
# a field whose text is put together from a list: value={something.join(...)}
BUILT_FROM_A_LIST = re.compile(r"value=\{[^}\n]*\.join\(")


def one_line(text):
    return " ".join(text.split())


class TheFieldsHoldTheirTextTest(SimpleTestCase):
    def setUp(self):
        self.page = PAGE.read_text(encoding="utf-8")

    def test_each_of_the_three_kinds_of_field_shows_the_text_it_was_given(self):
        for shows in ("value={pairedData.before}", "value={pairedData.after}", "value={group.text}"):
            self.assertEqual(self.page.count(shows), 1, shows)
        self.assertIsNone(BUILT_FROM_A_LIST.search(self.page))
        for changes in ("onChange={(e) => setPairedData({ ...pairedData, before: e.target.value })}",
                        "onChange={(e) => setPairedData({ ...pairedData, after: e.target.value })}",
                        "newGroups[index] = { ...group, text: e.target.value };"):
            self.assertEqual(self.page.count(changes), 1, changes)

    def test_the_text_is_read_in_one_place_and_not_at_a_key(self):
        self.assertEqual(self.page.count("readFields("), 1)
        self.assertEqual(self.page.count("const read = readFields("), 1)
        # nothing of the page parses the text of a field itself
        self.assertNotIn("e.target.value.split", self.page)
        self.assertNotIn("parseFloat(v)", self.page)
        # a refusal ends the function before anything is sent
        refusal = self.page.index("if (read.refusal) {")
        self.assertLess(refusal, self.page.index("response = await service.mannWhitneyU("))
        self.assertIn("setError(read.refusal);\n      setResults(null);\n      setPostHoc(null);\n      return;", self.page[refusal:refusal + 400])

    def test_the_two_tests_that_read_a_line_as_one_subject_ask_for_fields_of_one_length(self):
        self.assertIn("      selectedTest === 'wilcoxon' || selectedTest === 'friedman'\n    );", self.page)

    def test_the_page_says_near_the_fields_how_they_are_read(self):
        self.assertIn("{NEAR_THE_FIELDS}", self.page)
        reader = READER.read_text(encoding="utf-8")
        self.assertIn("A missing value cannot be entered on this page", reader)

    def test_the_rule_for_a_number_is_the_one_that_was_decided(self):
        reader = READER.read_text(encoding="utf-8")
        self.assertIn(r"const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;", reader)
        self.assertIn(r"const AT_THE_ENDS = /^[ \t\r]+|[ \t\r]+$/g;", reader)
        self.assertIn("Number.isFinite(Number(line))", reader)
        # the reader takes no part of a line for the whole of it
        self.assertNotIn("parseFloat", reader)
        self.assertNotIn("parseInt", reader)

    def test_no_other_file_of_the_client_builds_the_text_of_a_field_from_a_list(self):
        found = []
        for path in sorted(SOURCES.rglob("*")):
            if path.suffix not in (".js", ".jsx", ".ts", ".tsx") or "__tests__" in path.parts or ".test." in path.name:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
                if BUILT_FROM_A_LIST.search(line):
                    found.append(f"{path.relative_to(ROOT)}:{number}")
        self.assertEqual(found, [])


class TheSectionOfTheReleaseNotesTest(SimpleTestCase):
    def test_the_section(self):
        notes = NOTES.read_text(encoding="utf-8")
        self.assertEqual(notes.count(TITLE), 1)
        section = one_line(notes.split(TITLE)[1].split("\n## ")[0])
        for sentence in (
            "So the key Enter did nothing, and a second line could not be typed; the keys 1 . 5 left 15, and the keys - 2 left 2.",
            "But a blank line or a word in a pasted column was dropped, and the values after it moved up one line:",
            "A line `1,5` was read as 1, and a line `12abc` as 12.",
            'A field holds the text as it was entered now, and the text is read when "Perform Test" is pressed.',
            "Nothing else is read as a number: not `1,5`, `1 000`, `1_000`, `12abc`, `0x10`, `NaN` or `Infinity`, and not a minus sign "
            "that is not the hyphen of the keyboard.",
            "A line that is no number, and an empty line before the last value, stop the request.",
            "They need the same number of values in every field; otherwise the request stops, and the page gives the count of each field.",
            "A missing value cannot be entered on this page, and the page says so near the fields.",
            "The page computed a result from such fields; it refuses them now.",
        ):
            self.assertIn(sentence, section)

    def test_the_section_on_the_friedman_test_points_to_it(self):
        notes = one_line(NOTES.read_text(encoding="utf-8"))
        self.assertIn("No subject is left out any more: conditions with different numbers of values are refused, as the next section says.", notes)
        self.assertNotIn("is still left out, and the page does not say so", notes)
