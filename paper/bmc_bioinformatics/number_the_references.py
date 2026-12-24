"""The references of the manuscript, numbered in the order of their first citation.

    python paper/bmc_bioinformatics/number_the_references.py            # checks; exit status 1 when the order is not kept
    python paper/bmc_bioinformatics/number_the_references.py --write    # numbers again, and prints old -> new as JSON

The journal asks that references be numbered consecutively in the order in which they are first cited in the
text. A citation is a number, or several, in square brackets: [3], [5, 6, 8], [40-43]. The text is read in the
order of the file, with its tables and captions where they stand, and without its comments, which are notes for
the authors and are not rendered. The list is the part between the headings "## References" and "## Additional
files": one line for each reference, "N. ...". A comment that stands on the lines before a reference moves with it.

With --write, the citations of the text, the list, and the sentence of Additional file 1 that names a reference
"of the main text" by its number are written again. A reference that is cited nowhere, or a citation of a number
that the list does not hold, stops the script.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANUSCRIPT = HERE / "manuscript.md"
ADDITIONAL = HERE / "additional_file_1.md"
START, END = "\n## References\n", "\n## Additional files\n"
CITATION = re.compile(r"\[(\d+(?:(?:, |-|–)\d+)*)\]")
COMMENT = re.compile(r"<!--.*?-->", re.S)
ENTRY = re.compile(r"^(\d+)\. ")
CROSS = re.compile(r"\breference(\s+)(\d+)(\s+)of(\s+)the(\s+)main(\s+)text")


def parts(text):
    """The text before the list, the list with its heading, and the text after it."""
    start, end = text.index(START), text.index(END)
    return text[:start], text[start:end], text[end:]


def numbers_of(group):
    """[5, 6, 8] and [40-43] as lists of numbers."""
    found = []
    for piece in group.split(", "):
        if re.search("[-–]", piece):
            first, last = (int(n) for n in re.split("[-–]", piece))
            found.extend(range(first, last + 1))
        else:
            found.append(int(piece))
    return found


def outside_comments(text):
    """(is a comment, piece) for every piece of the text, in order."""
    at = 0
    for comment in COMMENT.finditer(text):
        yield False, text[at:comment.start()]
        yield True, comment.group(0)
        at = comment.end()
    yield False, text[at:]


def order_of_first_citation(*texts):
    order = []
    for text in texts:
        for is_comment, piece in outside_comments(text):
            if is_comment:
                continue
            for citation in CITATION.finditer(piece):
                for number in numbers_of(citation.group(1)):
                    if number not in order:
                        order.append(number)
    return order


def entries_of(list_part):
    """The heading of the list, and its references as (number, lines): the comments before a reference are its lines too."""
    lines = list_part.split("\n")
    heading, entries, waiting = [], [], []
    for line in lines:
        entry = ENTRY.match(line)
        if entry:
            entries.append((int(entry.group(1)), waiting + [line]))
            waiting = []
        elif not entries and not line.startswith("<!--"):
            heading.append(line)
        else:
            waiting.append(line)
    return heading, entries, waiting


def mapping_of(text):
    """Old number -> new number, from the order of the first citation. Stops when the list and the citations disagree."""
    before, list_part, after = parts(text)
    _heading, entries, _rest = entries_of(list_part)
    listed = [number for number, _lines in entries]
    if len(set(listed)) != len(listed):
        raise SystemExit(f"the list holds a number twice: {sorted(n for n in set(listed) if listed.count(n) > 1)}")
    order = order_of_first_citation(before, after)
    never = [number for number in listed if number not in order]
    unknown = [number for number in order if number not in listed]
    if never or unknown:
        raise SystemExit(f"listed and cited nowhere: {never}; cited and not in the list: {unknown}")
    return {old: new for new, old in enumerate(order, 1)}


def cited_again(text, mapping):
    def again(citation):
        return "[" + ", ".join(str(n) for n in sorted(mapping[old] for old in numbers_of(citation.group(1)))) + "]"
    return "".join(piece if is_comment else CITATION.sub(again, piece) for is_comment, piece in outside_comments(text))


def numbered_again(text):
    """The manuscript with its references in the order of their first citation, and the mapping that was applied."""
    mapping = mapping_of(text)
    before, list_part, after = parts(text)
    heading, entries, rest = entries_of(list_part)
    lines = list(heading)
    for old, entry_lines in sorted(entries, key=lambda entry: mapping[entry[0]]):
        lines.extend(entry_lines[:-1])
        lines.append(ENTRY.sub(f"{mapping[old]}. ", entry_lines[-1], count=1))
    lines.extend(rest)
    return cited_again(before, mapping) + "\n".join(lines) + cited_again(after, mapping), mapping


def cross_references_again(text, mapping):
    """"reference N of the main text" in Additional file 1 follows the manuscript."""
    return CROSS.sub(lambda m: f"reference{m.group(1)}{mapping[int(m.group(2))]}{m.group(3)}of{m.group(4)}the{m.group(5)}main{m.group(6)}text", text)


def in_order(text):
    mapping = mapping_of(text)
    return all(old == new for old, new in mapping.items()), mapping


def main(argv):
    text = MANUSCRIPT.read_text(encoding="utf-8")
    if "--write" in argv:
        new, mapping = numbered_again(text)
        MANUSCRIPT.write_text(new, encoding="utf-8")
        additional = ADDITIONAL.read_text(encoding="utf-8")
        ADDITIONAL.write_text(cross_references_again(additional, mapping), encoding="utf-8")
        print(json.dumps({str(old): new for old, new in sorted(mapping.items())}))
        return 0
    kept, mapping = in_order(text)
    moved = {old: new for old, new in mapping.items() if old != new}
    print(f"{len(mapping)} references; " + ("numbered in the order of their first citation" if kept else f"not in the order of their first citation: {moved}"))
    return 0 if kept else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
