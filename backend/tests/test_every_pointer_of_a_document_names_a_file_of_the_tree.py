"""Every pointer of a document names a file of the tree.

Files left the tree, and a document may still point to one: by a relative link, or by a path in backticks. This test
reads the README, the documents under docs/, CONTRIBUTING.md, KNOWN_ISSUES.md, the README of the replication package,
the manuscript and Additional file 1, and holds every pointer to a file or a folder that is there.

A pointer is
- the target of a markdown link that is no address of the web, no mail address and no anchor of the same page; it is
  read from the folder of its document;
- a text in backticks without a blank that begins with a folder of the top of the repository ("backend/...") or that
  ends like a file ("worked_example.py"): it is read from the top of the repository, from the folder of its document,
  as the end of the path of a file of the tree ("core/guardian/router.py"), or, where it is a bare name, as the name
  of any file of the tree.

What an install or a run makes is no file of the tree and is named in MADE_BY_A_RUN, each with what makes it.

In a git repository the files of the tree are the tracked files; on an extracted archive, which has no repository,
they are the files of the folder.

    python backend/tests/test_every_pointer_of_a_document_names_a_file_of_the_tree.py

prints every pointer that names nothing.
"""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

DOCUMENTS = ["README.md", "CONTRIBUTING.md", "KNOWN_ISSUES.md", "paper/replication/README.md",
             "paper/bmc_bioinformatics/manuscript.md", "paper/bmc_bioinformatics/additional_file_1.md"]

#: a text in backticks that looks like a path and is none, or names a file that the document says is not here:
#: (document, text) -> why. An entry that no line needs any more fails the test.
NO_FILE_OF_THE_TREE = {
    ("CONTRIBUTING.md", "config.json"): "the file that the author of a plugin writes",
    ("paper/bmc_bioinformatics/additional_file_1.md", "write.csv"): "a function of R",
    ("paper/bmc_bioinformatics/additional_file_1.md", "results.csv"): "written by the script of the reader",
    ("docs/WORKED_EXAMPLE_RNA_SEQ.md", "results.csv"): "written by the script of the reader",
    ("docs/DEPLOYMENT_RUNBOOK.md", "docker-compose.override.yml"): "a file that the operator of a site may write",
    ("docs/DEPLOYMENT_RUNBOOK.md", "nginx/ssl"): "a folder of the host, with the certificate of the operator",
    ("docs/DEPLOYMENT_RUNBOOK.md", "nginx/ssl/cert.pem"): "the certificate of the operator",
    ("docs/DEPLOYMENT_RUNBOOK.md", "nginx/sites-enabled"): "a folder of the host",
    ("docs/DEPLOYMENT_RUNBOOK.md", "docs/plos-compbio-submission"): "the name of a branch",
}
#: a section that names what is not in the tree, and says so in its head: document -> head
SAYS_WHAT_IS_NOT_HERE = {"paper/replication/README.md": "## What is not in this version"}
#: the notes of an earlier version name the files of its tag, and say so in their first lines
OF_AN_EARLIER_TAG = {"docs/RELEASE_NOTES_v1.1.0.md"}

#: what a folder holds after an install or a run, and what a reader makes himself: no file of the tree
MADE_BY_A_RUN = {
    "backend/db.sqlite3": "made by python manage.py migrate",
    "db.sqlite3": "made by python manage.py migrate",
    "backend/venv": "made by python -m venv",
    "frontend/build": "made by npm run build",
    "frontend/node_modules": "made by npm ci",
    ".env": "written by the reader of the deploy notes",
    "backend/.env": "written by the reader of the deploy notes",
}
NOT_PART_OF_THE_TREE = {".git", "node_modules", "venv", ".venv-django", "__pycache__", "build", ".pytest_cache", "coverage"}
ENDS_LIKE_A_FILE = re.compile(r"\.(md|py|ya?ml|json|jsx?|tsx?|sh|R|Rmd|txt|csv|tsv|toml|cfg|ini|cff|docx|pdf|png|lock|conf|ipynb)$")
A_LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|!\[[^\]]*\]\(([^)\s]+)\)")
IN_BACKTICKS = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")


def files_of_the_tree():
    try:
        listed = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\n")
        files = {name for name in listed if name}
    except (OSError, subprocess.CalledProcessError):
        files = set()
    if not files:                                   # an extracted archive: the files of the folder
        for folder, folders, names in os.walk(REPO):
            folders[:] = [name for name in folders if name not in NOT_PART_OF_THE_TREE]
            files.update(str((Path(folder) / name).relative_to(REPO)) for name in names)
    return files


def without_code_blocks(text):
    """The lines of a document, with the lines of a fenced block emptied (their numbers stay)."""
    out, inside = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith(chr(96) * 3):
            inside = not inside
            out.append("")
        else:
            out.append("" if inside else line)
    return out


def without_comments(text):
    """A comment of HTML is no text of the document; its lines stay, emptied."""
    return re.sub(r"<!--.*?-->", lambda match: "\n" * match.group(0).count("\n"), text, flags=re.S)


def pointers_that_name_nothing(used=None):
    files = files_of_the_tree()
    folders = {str(parent) for name in files for parent in Path(name).parents if str(parent) != "."}
    names = {Path(name).name for name in files}
    top = {name.split("/")[0] for name in files if "/" in name}
    documents = DOCUMENTS + sorted(name for name in files if name.startswith("docs/") and name.endswith(".md")
                                   and name not in OF_AN_EARLIER_TAG)

    def is_there(path):
        path = os.path.normpath(path)
        return path in files or path in folders or path in MADE_BY_A_RUN or path == "."

    found = []
    for document in documents:
        here = str(Path(document).parent)
        text_of_the_document = without_comments((REPO / document).read_text(encoding="utf-8"))
        if document in SAYS_WHAT_IS_NOT_HERE:
            head = SAYS_WHAT_IS_NOT_HERE[document]
            before, _head, after = text_of_the_document.partition("\n" + head + "\n")
            assert after, (document, head)
            rest = after.split("\n## ", 1)
            emptied = "\n" * rest[0].count("\n")
            text_of_the_document = before + "\n\n" + emptied + ("\n## " + rest[1] if len(rest) > 1 else "")
        for number, line in enumerate(without_code_blocks(text_of_the_document), 1):
            for match in A_LINK.finditer(line):
                target = (match.group(1) or match.group(2)).split("#")[0]
                if not target or re.match(r"[a-z][a-z0-9+.-]*:", target):
                    continue
                if not is_there(os.path.join(here, target)):
                    found.append((document, number, "link", target))
            for text in IN_BACKTICKS.findall(line):
                text = text.split("::")[0].rstrip(".,;:")
                if not re.fullmatch(r"[\w.+-]+(/[\w.+-]+)*/?", text) or text.startswith("."):
                    continue
                begins_at_the_top = "/" in text and text.split("/")[0] in top
                if not begins_at_the_top and not ENDS_LIKE_A_FILE.search(text):
                    continue
                text = text.rstrip("/")
                if is_there(text) or is_there(os.path.join(here, text)):
                    continue
                if "/" not in text and text in names:
                    continue
                if any(name.endswith("/" + text) for name in files) or any(name.endswith("/" + text) for name in folders):
                    continue                        # the end of the path of a file of the tree: "core/guardian/router.py"
                if (document, text) in NO_FILE_OF_THE_TREE:
                    if used is not None:
                        used.add((document, text))
                    continue
                found.append((document, number, "path", text))
    return found


class EveryPointerNamesAFileOfTheTreeTest(unittest.TestCase):
    def test_every_pointer_names_a_file_of_the_tree(self):
        found = pointers_that_name_nothing()
        self.assertEqual(found, [], "\n" + "\n".join(f"{d}:{n}: {kind} {target}" for d, n, kind, target in found))

    def test_every_text_that_is_named_as_no_file_is_still_in_its_document(self):
        used = set()
        pointers_that_name_nothing(used)
        self.assertEqual(sorted(set(NO_FILE_OF_THE_TREE) - used), [])
        for document in OF_AN_EARLIER_TAG:
            head = (REPO / document).read_text(encoding="utf-8")[:700]
            self.assertIn("The files that these notes name are those of the tag", " ".join(head.split()), document)

    def test_the_documents_are_read(self):
        # the finder finds a pointer to a file that is not there, in a link and in backticks
        files = files_of_the_tree()
        self.assertIn("README.md", files)
        self.assertGreater(len([name for name in files if name.startswith("docs/") and name.endswith(".md")]), 5)
        line = "See [the audit](docs/archive/AUDIT.md) and `backend/core/no_such_file.py`."
        self.assertEqual([m.group(1) for m in A_LINK.finditer(line)], ["docs/archive/AUDIT.md"])
        self.assertEqual(IN_BACKTICKS.findall(line), ["backend/core/no_such_file.py"])


if __name__ == "__main__":
    for document, number, kind, target in pointers_that_name_nothing():
        print(f"{document}:{number}: {kind} {target}")
    sys.exit(0)
