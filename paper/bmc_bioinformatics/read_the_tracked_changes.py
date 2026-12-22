"""The changes that a reader typed into a Word file with change tracking on, as a list of old words and new words.

    python paper/bmc_bioinformatics/read_the_tracked_changes.py FILE.docx [--markdown]

build_the_documents.py switches change tracking on in the files that it writes, so that Word records whatever is typed
into them. This script reads such a file back. For every paragraph that holds a change it prints where the paragraph
stands (the heading above it, and its first words as they were before the change), then each change in its order:
the words that were taken out, the words that were put in, and the words that stand just before them. Words taken
out and put in at one place are one change. A paragraph that was added or struck as a whole is said to be so. The
comments that a reader wrote in the margin are listed at the end with the words that they are attached to.
"""
import re
import sys
import zipfile
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def text_of(node, deleted=False):
    wanted = W + ("delText" if deleted else "t")
    return "".join(piece.text or "" for piece in node.iter(wanted))


def runs_of(paragraph):
    """The pieces of a paragraph in their order: ("same" | "out" | "in", words, who, when)."""
    pieces = []

    def walk(node, kind, who, when):
        for child in node:
            if child.tag == W + "ins":
                walk(child, "in", child.get(W + "author", ""), child.get(W + "date", ""))
            elif child.tag == W + "del":
                walk(child, "out", child.get(W + "author", ""), child.get(W + "date", ""))
            elif child.tag == W + "r":
                words = text_of(child, deleted=(kind == "out"))
                if words:
                    pieces.append((kind, words, who, when))
            elif child.tag in (W + "hyperlink", W + "smartTag", W + "sdt", W + "sdtContent"):
                walk(child, kind, who, when)

    walk(paragraph, "same", "", "")
    return pieces


def changes_of(docx):
    """One entry for every paragraph that holds a change."""
    with zipfile.ZipFile(docx) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml")).find(W + "body")
        comments = ElementTree.fromstring(archive.read("word/comments.xml")) if "word/comments.xml" in archive.namelist() else None
    found, heading, number = [], "(before the first heading)", 0
    for paragraph in body.iter(W + "p"):
        number += 1
        properties = paragraph.find(W + "pPr")
        style = properties.find(W + "pStyle") if properties is not None else None
        pieces = runs_of(paragraph)
        before = "".join(words for kind, words, _who, _when in pieces if kind != "in")
        after = "".join(words for kind, words, _who, _when in pieces if kind != "out")
        if style is not None and style.get(W + "val", "").startswith("Heading") and after.strip():
            heading = after.strip()
        mark = properties.find(W + "rPr") if properties is not None else None
        whole = None
        if mark is not None and mark.find(W + "ins") is not None and not before.strip():
            whole = "a new paragraph"
        elif mark is not None and mark.find(W + "del") is not None and not after.strip():
            whole = "the paragraph was struck"
        changes, context, at = [], "", 0
        while at < len(pieces):
            kind, words, who, when = pieces[at]
            if kind == "same":
                context = (context + words)[-60:]
                at += 1
                continue
            out, put = "", ""
            while at < len(pieces) and pieces[at][0] != "same":
                if pieces[at][0] == "out":
                    out += pieces[at][1]
                else:
                    put += pieces[at][1]
                at += 1
            changes.append({"after the words": context.strip(), "old": out, "new": put, "who": who, "when": when[:10]})
            context = (context + put)[-60:]
        if changes:
            found.append({"paragraph": number, "under": heading, "begins": " ".join(before.split()[:10]), "whole": whole, "changes": changes})
    notes = []
    if comments is not None:
        for comment in comments.iter(W + "comment"):
            notes.append({"who": comment.get(W + "author", ""), "when": comment.get(W + "date", "")[:10], "says": text_of(comment).strip()})
    return found, notes


def listed(found, notes):
    lines = [f"{sum(len(entry['changes']) for entry in found)} changes in {len(found)} paragraphs; {len(notes)} comments."]
    for entry in found:
        lines.append("")
        lines.append(f"Paragraph {entry['paragraph']}, under \"{entry['under']}\", which begins: \"{entry['begins']}\""
                     + (f" ({entry['whole']})" if entry["whole"] else ""))
        for change in entry["changes"]:
            where = f"after \"...{change['after the words']}\"" if change["after the words"] else "at its beginning"
            signed = f" [{change['who']} {change['when']}]".rstrip() if change["who"] or change["when"] else ""
            if change["old"] and change["new"]:
                lines.append(f"  - {where}: \"{change['old']}\" became \"{change['new']}\"{signed}")
            elif change["old"]:
                lines.append(f"  - {where}: taken out \"{change['old']}\"{signed}")
            else:
                lines.append(f"  - {where}: put in \"{change['new']}\"{signed}")
    if notes:
        lines.append("")
        lines.append("Comments:")
        lines.extend(f"  - [{note['who']} {note['when']}] {note['says']}" for note in notes)
    return "\n".join(lines)


def main(argv):
    found, notes = changes_of(argv[0])
    print(listed(found, notes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
