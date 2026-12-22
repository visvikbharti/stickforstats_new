"""The references of the manuscript are numbered in the order of their first citation, by a script.

The journal asks for it. paper/bmc_bioinformatics/number_the_references.py reads the text without its comments,
numbers the list again and writes the citations again; these tests hold the script on a small text, and the
manuscript and Additional file 1 to the script.
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
spec = importlib.util.spec_from_file_location("number_the_references", PAPER / "number_the_references.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)

SMALL = """# A title

First the third [3], then two at once [1, 3]. <!-- a note that cites [2] and is not read -->Then a range [1-2].

| A table | cites |
|---|---|
| the second | [2] |

## References

1. Alpha A. The first in the list.
<!-- a note on the next reference -->
2. Beta B. The second in the list.
3. Gamma C. The third in the list.

## Additional files

Nothing is cited here.
"""


class TheScriptTest(unittest.TestCase):
    def test_the_order_is_that_of_the_first_citation_and_a_comment_is_not_read(self):
        before, _list, after = script.parts(SMALL)
        self.assertEqual(script.order_of_first_citation(before, after), [3, 1, 2])
        self.assertEqual(script.mapping_of(SMALL), {3: 1, 1: 2, 2: 3})
        self.assertEqual(script.in_order(SMALL)[0], False)

    def test_the_list_and_the_citations_are_written_again_and_a_note_moves_with_its_reference(self):
        new, mapping = script.numbered_again(SMALL)
        self.assertIn("First the third [1], then two at once [1, 2].", new)
        self.assertIn("<!-- a note that cites [2] and is not read -->", new)          # a comment keeps its words
        self.assertIn("Then a range [2, 3].", new)
        self.assertIn("| the second | [3] |", new)
        self.assertIn("## References\n\n1. Gamma C. The third in the list.\n2. Alpha A. The first in the list.\n"
                      "<!-- a note on the next reference -->\n3. Beta B. The second in the list.\n\n## Additional files\n", new)
        self.assertTrue(script.in_order(new)[0])
        self.assertEqual(script.numbered_again(new)[0], new)                          # a second run changes nothing

    def test_a_reference_that_is_cited_nowhere_and_a_citation_of_none_stop_the_script(self):
        with self.assertRaises(SystemExit) as stopped:
            script.mapping_of(SMALL.replace("| the second | [2] |", "| the second | |").replace("a range [1-2]", "a word"))
        self.assertIn("listed and cited nowhere: [2]", str(stopped.exception))
        with self.assertRaises(SystemExit) as stopped:
            script.mapping_of(SMALL.replace("[1, 3]", "[1, 4]"))
        self.assertIn("cited and not in the list: [4]", str(stopped.exception))

    def test_the_sentence_of_the_additional_file_follows(self):
        self.assertEqual(script.cross_references_again("Chen et al. 2024 is reference 3\nof the main text.", {3: 1}),
                         "Chen et al. 2024 is reference 1\nof the main text.")


class TheManuscriptTest(unittest.TestCase):
    def setUp(self):
        self.text = (PAPER / "manuscript.md").read_text(encoding="utf-8")

    def test_its_references_are_numbered_in_the_order_of_their_first_citation(self):
        kept, mapping = script.in_order(self.text)
        self.assertTrue(kept, {old: new for old, new in mapping.items() if old != new})
        self.assertEqual(sorted(mapping), list(range(1, len(mapping) + 1)))
        self.assertEqual(script.numbered_again(self.text)[0], self.text)

    def test_every_citation_of_the_text_is_a_number_of_the_list_and_stands_in_rising_order(self):
        before, list_part, after = script.parts(self.text)
        listed = {int(n) for n in re.findall(r"(?m)^(\d+)\. ", list_part)}
        for is_comment, piece in script.outside_comments(before + after):
            if is_comment:
                continue
            for citation in script.CITATION.finditer(piece):
                numbers = script.numbers_of(citation.group(1))
                self.assertTrue(set(numbers) <= listed, citation.group(0))
                self.assertEqual(numbers, sorted(numbers), citation.group(0))

    def test_additional_file_1_names_the_rna_seq_study_by_its_number_in_the_list(self):
        number = re.search(r"(?m)^(\d+)\. Chen Y, Su Y, ", self.text).group(1)
        additional = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"reference\s+(\d+)\s+of\s+the\s+main\s+text", additional), [number])
