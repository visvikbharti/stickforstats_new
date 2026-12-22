"""The marked copy of the revised manuscript: what was taken out of the submitted text and what was put in.

    python paper/bmc_bioinformatics/build_the_marked_copy.py OUT.docx [--against COMMIT]

The submitted manuscript is paper/bmc_bioinformatics/manuscript.md as it stood at the commit 4b3f21c (5 August 2026,
the day of the submission; the Word file that was uploaded was built from it). The revised manuscript is the file as it
stands. Both are read without their comments and cut into blocks: a heading, a paragraph, a table, a figure.

How the copy is made, and how it reads:

  * A block that stands in both is shown as it is.
  * A paragraph or a heading that was changed is shown once, word by word: the words that were taken out are struck
    through, the words that were put in are underlined. Two blocks count as one changed block when they share
    enough of their words; otherwise the old one is removed and the new one is new.
  * A block that is new is underlined as a whole. A new or changed table or figure is shown as it now stands, under
    a line that says so, because a table cannot be struck through cell by cell and stay readable.
  * One or two blocks that were removed are struck through in full. Three or more in a row are told in one struck
    line: how many blocks and words went, and under which headings. Most of the submitted text was written again,
    and a copy that carried all of it struck through would be twice as long and could not be read; the submitted
    text itself is the file at the commit named above.

In a changed block the bold and the italics of the source are dropped, so that the marks stay whole. The copy has
line numbers and page numbers like the manuscript. The script prints what it counted.
"""
import difflib
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUBMITTED = "4b3f21c"
SOURCE = "paper/bmc_bioinformatics/manuscript.md"
COMMENT = re.compile(r"<!--.*?-->", re.S)
ALIKE = 0.5            # two blocks are one changed block when their words agree at least this much
IN_A_ROW = 3           # removed blocks in a row that are told in one line


def blocks_of(markdown):
    text = COMMENT.sub("", markdown)
    return [block.strip("\n") for block in re.split(r"\n\s*\n", text) if block.strip()]


def kind_of(block):
    if block.startswith("#"):
        return "heading"
    if block.lstrip().startswith("|") or re.search(r"(?m)^\|", block) and block.startswith("**Table"):
        return "table"
    if block.startswith("!["):
        return "figure"
    if re.fullmatch(r"-{3,}", block.strip()):
        return "rule"
    return "paragraph"


def plain(block):
    """The words of a block without the signs of bold, italics and code, on one line."""
    words = re.sub(r"\x60([^\x60]*)\x60", r"\1", block)
    words = re.sub(r"\*\*|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])", "", words)
    return " ".join(words.split())


def safe(words):
    """Words that keep their signs when they stand inside a mark."""
    return re.sub(r"([\\\[\]~*_\x60<>^$|#])", r"\\\1", words)


def struck(words):
    words = words.strip()
    return f"~~{safe(words)}~~" if words else ""


def underlined(words):
    words = words.strip()
    return f"[{safe(words)}]{{.underline}}" if words else ""


def word_by_word(old, new):
    """One changed block: (markdown, words taken out, words put in)."""
    a, b = plain(old).split(" "), plain(new).split(" ")
    out, taken, put = [], 0, 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(safe(" ".join(a[i1:i2])))
            continue
        if i2 > i1:
            out.append(struck(" ".join(a[i1:i2])))
            taken += i2 - i1
        if j2 > j1:
            out.append(underlined(" ".join(b[j1:j2])))
            put += j2 - j1
    return " ".join(piece for piece in out if piece), taken, put


def heading_marks(block):
    signs = re.match(r"#+ ", block)
    return (signs.group(0), block[signs.end():]) if signs else ("", block)


def marked(old_markdown, new_markdown):
    """The marked copy as Markdown, and what was counted."""
    old, new = blocks_of(old_markdown), blocks_of(new_markdown)
    key = lambda block: " ".join(block.split())                                                       # noqa: E731
    counted = {"the same": 0, "changed": 0, "new": 0, "removed, shown": 0, "removed, told in a line": 0, "words taken out": 0, "words put in": 0}
    out, heading = [], "(the beginning)"

    def removed(run):
        """Blocks of the submitted text that have no place in the revised one."""
        if not run:
            return
        if len(run) >= IN_A_ROW:
            under = [heading_marks(block)[1] for block in run if kind_of(block) == "heading"]
            words = sum(len(plain(block).split()) for block in run)
            where = ("under the headings " + "; ".join(f'"{name}"' for name in under[:8]) + (" and others" if len(under) > 8 else "")) if under else f'under "{heading}"'
            out.append(struck(f"[Removed from the submitted text: {len(run)} blocks, {words} words, {where}.]"))
            counted["removed, told in a line"] += len(run)
            counted["words taken out"] += words
            return
        for block in run:
            kind = kind_of(block)
            if kind in ("table", "figure"):
                first = plain(block.split("\n")[0])[:120]
                out.append(struck(f"[Removed from the submitted text: a {kind}, which began: {first}]"))
            elif kind == "heading":
                signs, words = heading_marks(block)
                out.append(signs + struck(plain(words)))
            elif kind != "rule":
                out.append(struck(plain(block)))
            counted["removed, shown"] += 1
            counted["words taken out"] += len(plain(block).split())

    def added(block):
        kind = kind_of(block)
        if kind in ("table", "figure"):
            out.append(underlined(f"[The {kind} that follows is new or was changed; it is shown as it now stands.]"))
            out.append(block)
        elif kind == "heading":
            signs, words = heading_marks(block)
            out.append(signs + underlined(plain(words)))
        elif kind == "rule":
            out.append(block)
            return
        else:
            out.append(underlined(plain(block)))
        counted["new"] += 1
        counted["words put in"] += len(plain(block).split())

    matcher = difflib.SequenceMatcher(None, [key(block) for block in old], [key(block) for block in new], autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            for block in new[j1:j2]:
                out.append(block)
                counted["the same"] += kind_of(block) != "rule"
                if kind_of(block) == "heading":
                    heading = heading_marks(block)[1]
            continue
        waiting, at = [], i1                       # removed blocks that wait to be told together
        for block in new[j1:j2]:
            kind = kind_of(block)
            best, score = None, ALIKE
            if kind in ("paragraph", "heading"):
                for index in range(at, i2):
                    if kind_of(old[index]) != kind:
                        continue
                    ratio = difflib.SequenceMatcher(None, plain(old[index]).split(), plain(block).split(), autojunk=False).ratio()
                    if ratio > score:
                        best, score = index, ratio
            if best is None:
                removed(waiting)
                waiting = []
                added(block)
            else:
                removed(waiting + old[at:best])
                waiting, at = [], best + 1
                text, taken, put = word_by_word(old[best], block)
                signs = heading_marks(block)[0] if kind == "heading" else ""
                out.append(signs + text)
                counted["changed"] += 1
                counted["words taken out"] += taken
                counted["words put in"] += put
            if kind == "heading":
                heading = heading_marks(block)[1]
        removed(waiting + old[at:i2])
    return "\n\n".join(out) + "\n", counted


def note(commit, counted):
    return ("**How this marked copy reads.** It compares the revised manuscript with the manuscript as it was submitted (the source at the commit "
            f"{commit}). Words that were taken out are struck through; words that were put in are underlined. A block that is neither is unchanged. "
            "A new or changed table or figure is shown as it now stands, under a line that says so. Where three or more blocks in a row were removed, "
            "one struck line tells how many and under which headings: most of the text was written again, and the submitted text stands in the "
            f"submitted file. Counted: {counted['the same']} blocks unchanged, {counted['changed']} changed word by word, {counted['new']} new, "
            f"{counted['removed, shown']} removed and shown, {counted['removed, told in a line']} removed and told in a line.\n\n---\n\n")


def main(argv):
    out = Path(argv[0]).expanduser().resolve()
    commit = argv[argv.index("--against") + 1] if "--against" in argv else SUBMITTED
    shown = subprocess.run(["git", "show", f"{commit}:{SOURCE}"], cwd=HERE, capture_output=True, text=True)
    if shown.returncode != 0:
        raise SystemExit(f"the manuscript at the commit {commit} cannot be read: {shown.stderr.strip()[:200]}")
    text, counted = marked(shown.stdout, (HERE / "manuscript.md").read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location("build_the_documents", HERE / "build_the_documents.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    with tempfile.TemporaryDirectory() as scratch:
        source = Path(scratch) / "marked.md"
        source.write_text(note(commit, counted) + text, encoding="utf-8")
        ran = subprocess.run(["pandoc", str(source), "--from=markdown+pipe_tables+raw_html+strikeout+bracketed_spans+tex_math_dollars", "--to=docx",
                              f"--resource-path={HERE}:{HERE / 'figures'}", f"--output={out}"], capture_output=True, text=True)
    if ran.returncode != 0:
        raise SystemExit("pandoc: " + ran.stderr[-600:])
    build.patched(out, track_changes=False)
    print(f"{out.name}: {out.stat().st_size:,} bytes; against {commit}; {counted}")
    if ran.stderr.strip():
        print("pandoc said:", ran.stderr.strip()[:300])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
