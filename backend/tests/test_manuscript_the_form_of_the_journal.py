"""The form that BMC Bioinformatics asks of a Software article, as its pages said on 22 December 2026.

"Submission guidelines" and "Software article" (link.springer.com/journal/12859/submission-guidelines): the sections
and their order, an abstract of three parts and at most 350 words without a citation, three to ten keywords, the
items of "Availability and requirements", a list of abbreviations, the seven headings of the Declarations, titles
of at most 15 words and legends of at most 300 for figures and tables, the four fields of an additional file, and
no unpublished work in the list of references. With them, what the authors decided for the two texts: a web
address in four places only, a paragraph for each limit, and no em dash.
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
COMMENT = re.compile(r"<!--.*?-->", re.S)
EM_DASH = chr(8212)


def script(name):
    spec = importlib.util.spec_from_file_location(name, PAPER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Form(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        cls.text = COMMENT.sub("", cls.raw)
        cls.additional = COMMENT.sub("", (PAPER / "additional_file_1.md").read_text(encoding="utf-8"))

    def section(self, heading, text=None):
        text = self.text if text is None else text
        start = text.index(f"\n{heading}\n") + 1
        level = heading.split(" ")[0]
        following = re.search(rf"(?m)^#{{1,{len(level)}}} ", text[start + len(heading):])
        return text[start:start + len(heading) + following.start()] if following else text[start:]


class TheSectionsTest(Form):
    def test_the_sections_of_a_software_article_stand_in_the_journals_order(self):
        self.assertEqual(re.findall(r"(?m)^## (.+)$", self.text),
                         ["Abstract", "Keywords", "Background", "Implementation", "Results", "Discussion", "Conclusions",
                          "Availability and requirements", "List of abbreviations", "Declarations", "References", "Additional files"])

    def test_the_abstract_has_three_parts_350_words_at_most_and_no_citation(self):
        abstract = self.section("## Abstract").split("\n", 1)[1]
        self.assertEqual(re.findall(r"\*\*([^*]+)\*\*", abstract), ["Background:", "Results:", "Conclusions:"])
        self.assertLessEqual(len(abstract.replace("**", "").split()), 350)
        self.assertEqual(re.findall(r"\[\d", abstract), [])

    def test_three_to_ten_keywords(self):
        keywords = [k for k in self.section("## Keywords").split("\n", 1)[1].replace("---", "").strip().split(";") if k.strip()]
        self.assertTrue(3 <= len(keywords) <= 10, keywords)

    def test_availability_and_requirements_lists_the_journals_items_and_no_other(self):
        items = re.findall(r"(?m)^- \*\*([^*]+):\*\*", self.section("## Availability and requirements"))
        self.assertEqual(items, ["Project name", "Project home page", "Archived version", "Operating system(s)", "Programming language",
                                 "Other requirements", "License", "Any restrictions to use by non-academics"])

    def test_the_declarations_have_the_seven_headings_in_the_journals_order(self):
        self.assertEqual(re.findall(r"(?m)^### (.+)$", self.section("## Declarations")),
                         ["Ethics approval and consent to participate", "Consent for publication", "Availability of data and materials",
                          "Competing interests", "Funding", "Authors' contributions", "Acknowledgements"])
        interests = self.section("### Competing interests")
        self.assertIn("V.B. and D.C. are the developers of CRISPRArchitect, the genome-editing", interests)     # by their initials
        self.assertNotRegex(interests, r"\[\d")

    def test_the_titles_and_legends_of_figures_and_tables_keep_the_journals_lengths(self):
        figures = re.findall(r"!\[\*\*Fig\. (\d+)\. ([^*]*)\*\*(.*?)\]\(figures/", self.text, flags=re.S)
        self.assertEqual([number for number, _title, _legend in figures], [str(n) for n in range(1, len(figures) + 1)])
        tables = re.findall(r"(?m)^\*\*Table (\d+)\. ([^*]*)\*\*", self.text)
        self.assertEqual([number for number, _title in tables], [str(n) for n in range(1, len(tables) + 1)])
        for number, title, legend in figures:
            self.assertLessEqual(len(title.split()), 15, f"Fig. {number}")
            self.assertLessEqual(len(legend.split()), 300, f"Fig. {number}")
        for number, title in tables:
            self.assertLessEqual(len(title.split()), 15, f"Table {number}")

    def test_the_additional_file_is_listed_by_the_journals_four_fields(self):
        listed = self.section("## Additional files")
        self.assertEqual(re.findall(r"(?m)^- \*\*([^*]+):\*\*", listed), ["File name", "File format", "Title of data", "Description of data"])
        self.assertIn("- **File name:** Additional file 1\n- **File format:** PDF (.pdf)\n- **Title of data:** Supplementary Information\n", listed)
        self.assertIn("# Additional file 1: Supplementary Information\n", self.additional)


class TheReferencesTest(Form):
    def test_the_unpublished_tool_is_named_in_the_text_and_is_not_in_the_list(self):
        references = self.section("## References")
        self.assertNotIn("CRISPRArchitect", references)
        self.assertNotIn("npublished", references)
        self.assertIn("the genome editing strategy scores of CRISPRArchitect v3 (unpublished software of the authors), a multi-nuclease", self.text)
        for place in re.finditer(r"CRISPRArchitect[^.\n]{0,40}", self.text):
            self.assertNotRegex(place.group(0), r"\[\d", place.group(0))


class TheAbbreviationsTest(Form):
    def setUp(self):
        self.script = script("list_the_abbreviations")

    def test_the_list_is_the_one_that_the_script_writes_from_the_text(self):
        self.assertEqual(self.script.listed(self.raw), self.script.the_list(self.raw))
        self.assertIn("CI: continuous integration;", self.script.listed(self.raw))            # the text has no confidence interval
        self.assertNotIn("confidence interval", self.text)

    def test_the_script_takes_what_the_text_uses_and_stops_at_a_word_that_it_does_not_know(self):
        small = ("## Abstract\n\nGLMs and an ANOVA, DSB-free, on <!-- CONSORT in a note --> \x60ULP\x60 of TP53.\n\n## List of abbreviations\n\n"
                 "PE: prime editing.\n\n## Declarations\n\nNothing.\n\n## References\n\n1. OLS.\n")
        self.assertEqual(self.script.used(small), ["ANOVA", "DSB", "GLM"])
        self.assertEqual(self.script.the_list(small), "ANOVA: analysis of variance; DSB: double-strand break; GLM: generalized linear model.")
        with self.assertRaises(SystemExit) as stopped:
            self.script.used(small.replace("of TP53", "of TP53 by QQQ"))
        self.assertIn("['QQQ']", str(stopped.exception))

    def test_an_abbreviation_is_no_name_and_a_name_no_abbreviation(self):
        self.assertEqual(set(self.script.ABBREVIATIONS) & self.script.NAMES, set())


class TheWordsOfTheAuthorsTest(Form):
    def test_a_web_address_stands_in_four_places_and_nowhere_else(self):
        allowed = ("## Abstract", "## Availability and requirements", "### Availability of data and materials", "## References")
        text = self.text
        for heading in allowed:
            text = text.replace(self.section(heading), "")
        self.assertEqual(re.findall(r"(?:https?://|www\.)\S+", text), [])
        abstract = self.section("## Abstract").strip()
        self.assertEqual(len(re.findall(r"https?://", abstract)), 1)
        self.assertRegex(abstract.split(". ")[-1], r"https://github\.com/")                  # in its last sentence

    def test_every_limit_has_a_paragraph_of_its_own(self):
        paragraphs = [p for p in self.section("### Limitations").split("\n\n")[1:] if p.strip()]
        self.assertEqual(paragraphs[0].strip(), "We acknowledge several limitations.")
        begins = ["*Threshold dependence:*", "*Power of assumption tests:*", "*Incomplete coverage:*", "*Power of the shape check at small n:*",
                  "*The unit of analysis is declared, not tested:*", "Four further limits are those of the RNA-seq study of Case Study 2 itself.",
                  "On the same samples and the same design", "One patient gives", "Analysis C compares other patients", "Analysis A uses",
                  "*Routes that do not ask Guardian:*", "*The named test:*", "*The count model itself:*", "*What the article does not show:*",
                  "*The other parts of the platform:*"]
        self.assertEqual(len(paragraphs), len(begins) + 1)
        for paragraph, beginning in zip(paragraphs[1:], begins):
            self.assertTrue(paragraph.strip().startswith(beginning), paragraph[:60])
            self.assertEqual(len(re.findall(r"(?<!\w)\*[A-Z][^*]+:\*", paragraph)), 1 if beginning.startswith("*") else 0, paragraph[:60])

    def test_no_em_dash_in_the_two_texts(self):
        dash = re.compile(EM_DASH + "|(?<=[\\w)*\x60])---(?=[\\w(*\x60])| -- | --- ")
        for name, text in (("manuscript.md", self.text), ("additional_file_1.md", self.additional)):
            prose = re.sub(r"(?m)^\|[-:| ]+\|?$|^---+$", "", text)                              # the rules of tables and of the page
            self.assertEqual([prose[max(0, m.start() - 30):m.end() + 30] for m in dash.finditer(prose)], [], name)

    def test_every_heading_has_an_empty_line_before_it(self):
        # without one, the heading is read as the end of the paragraph or of the list item above it, and the built document
        # prints "## Additional files" at the end of the last reference (found on 23 Dec 2026 in the built manuscript)
        for name in ("manuscript.md", "additional_file_1.md"):
            raw = (PAPER / name).read_text(encoding="utf-8")
            lines = COMMENT.sub(lambda mark: re.sub(r"[^\n]", " ", mark.group(0)), raw).split("\n")
            in_code, joined = False, []
            for number, line in enumerate(lines):
                if line.startswith("```"):
                    in_code = not in_code
                if not in_code and re.match(r"#{1,6} ", line) and number and lines[number - 1].strip():
                    joined.append((name, number + 1, line))
            self.assertEqual(joined, [])
