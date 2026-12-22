#!/usr/bin/env python3
"""Takes the marks for the authors' reading out of the manuscript and of Additional file 1, or checks that none is left.

    python scripts/take_out_the_marks.py --check [--root FOLDER]
    python scripts/take_out_the_marks.py --list LIST.md [--root FOLDER]

While the article is revised, a passage that an author has still to read carries a comment before it:
"<!-- DRAFT, to be read by V.B. (...): ... -->", or "<!-- FOR V.B. (...) ... -->" where nothing was changed and a
decision is asked; a marked group can end with "<!-- end of draft -->". The comments are not rendered, and they are
no part of what is released.

--check is the check for the day of the release: it prints every mark that is left, with its file and its line,
and its exit status is 1 when there is one.

--list LIST.md takes the marks out. First it writes every mark, with its file, its line and its words, to LIST.md,
so that the list of what was marked stays complete (keep it outside the repository). Then it removes the marks and
nothing else: the notes of the scripts that write the tables are comments too, and stay. A line that held a mark
alone goes with it. The words of the article are not changed: the script stops if they would be.
"""
import re
import sys
from pathlib import Path

FILES = ("paper/bmc_bioinformatics/manuscript.md", "paper/bmc_bioinformatics/additional_file_1.md")
MARK = re.compile(r"<!-- (?:DRAFT, to be read by V\.B\.|FOR V\.B\.).*?-->|<!-- end of draft -->", re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)


def marks_of(text):
    """(line, words) for every mark, in order."""
    return [(text.count("\n", 0, mark.start()) + 1, " ".join(mark.group(0).split())) for mark in MARK.finditer(text)]


def without_marks(text):
    lines = MARK.sub("\x00", text).split("\n")
    kept = [line.replace("\x00", "") for line in lines if line.strip("\x00 \t") or "\x00" not in line]
    new = "\n".join(kept)
    rendered = lambda words: re.sub(r"\s+", " ", COMMENT.sub("", words)).strip()                         # noqa: E731
    if rendered(new) != rendered(text):
        raise SystemExit("the words of the article would change: nothing was written")
    return new


def main(argv):
    root = Path(argv[argv.index("--root") + 1]).resolve() if "--root" in argv else Path(__file__).resolve().parents[1]
    found = {name: marks_of((root / name).read_text(encoding="utf-8")) for name in FILES}
    total = sum(len(marks) for marks in found.values())
    if "--check" in argv:
        for name, marks in found.items():
            for line, words in marks:
                print(f"{name}:{line}: {words[:110]}")
        print(f"{total} marks are left" if total else "no mark is left")
        return 1 if total else 0
    if "--list" not in argv:
        raise SystemExit(__doc__)
    listing = Path(argv[argv.index("--list") + 1]).expanduser().resolve()
    if root in listing.parents:
        raise SystemExit("the list of the marks is kept outside the repository")
    lines = [f"# The marks that were taken out of the two texts ({total})", ""]
    for name, marks in found.items():
        lines += [f"## {name} ({len(marks)})", ""] + [f"- line {line}: {words}" for line, words in marks] + [""]
    listing.write_text("\n".join(lines), encoding="utf-8")
    written = listing.read_text(encoding="utf-8")
    assert all(words in written for marks in found.values() for _line, words in marks)
    for name in FILES:
        text = (root / name).read_text(encoding="utf-8")
        (root / name).write_text(without_marks(text), encoding="utf-8")
    left = sum(len(marks_of((root / name).read_text(encoding="utf-8"))) for name in FILES)
    print(f"{total} marks listed in {listing.name} and taken out; {left} left")
    return 0 if left == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
