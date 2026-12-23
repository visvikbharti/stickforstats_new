#!/usr/bin/env python
"""Counts Guardian's own tests in the backend, for the paragraph on testing of the manuscript and for section S1.4 of
Additional file 1.

A test file is counted when it imports from Guardian's package (``core.guardian``): the registry of the
procedures, the router, the scope, the design check for count models, or the check itself. Such a file is counted
apart, whole, when it reads a document whose wording it holds to the code: the article, its additional file, the
README, the list of known issues, the release notes, the API documentation or the landing page. So there are two
numbers: the tests of Guardian's code, and the tests that hold the wording of a document. A test is a function
or a method whose name begins with ``test_``, counted once where it is written; the cases of a subTest are not
counted apart. Nothing is run: the files are read. Only the files of the repository are read: a virtual environment
that a reader has made inside ``backend/`` is not walked. A test runner reports a larger number where a class of tests
inherits the tests of another, because it runs those once more for each such class. The tests of the other parts
of the platform, and those of the web client, are not counted.

    python paper/replication/guardian_tests_counted.py            # the numbers and the files
    python paper/replication/guardian_tests_counted.py --json     # the same as JSON
    python paper/replication/guardian_tests_counted.py --write    # writes the four numbers into the manuscript's sentence,
                                                                  # and section S1.4 into Additional file 1

Additional file 1 holds section S1.4 between two marker lines, and a test of the backend
(``backend/tests/test_manuscript_true_of_version_1_3_0.py``) fails when the manuscript's sentence or the section is not
what this script writes.
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
ADDITIONAL_FILE_1 = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
BEGINS = ("<!-- Section S1.4 begins. It is written by paper/replication/guardian_tests_counted.py from the test files of the backend, and a "
          "test compares the two: change the tests, not the section. -->")
ENDS = "<!-- Section S1.4 ends. -->"
# The sentence of the manuscript that gives the four numbers; a test compares it with what count() returns.
SENTENCE = ("{tests:,} test functions in {files} files that test Guardian's code, and {document_tests:,} test functions in {document_files} "
            "files that hold the wording of a document to the code, counted by `paper/replication/guardian_tests_counted.py`")
IN_THE_MANUSCRIPT = re.compile(r"[0-9][0-9,]* test functions in [0-9]+ files(?: that test Guardian's code, and [0-9][0-9,]* test functions in "
                               r"[0-9]+ files that hold the wording of a document to the code)?, counted by "
                               r"`paper/replication/guardian_tests_counted\.py`")
#: A test file that names one of these reads a document and holds its wording to the code.
DOCUMENTS = {"manuscript.md": "the article", "additional_file_1.md": "Additional file 1", "README.md": "the README",
             "KNOWN_ISSUES.md": "the list of known issues", "RELEASE_NOTES": "the release notes",
             "API_DOCUMENTATION.md": "the API documentation", "ProfessionalLanding": "the landing page"}


def imports_guardian(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and (node.module == "core.guardian" or node.module.startswith("core.guardian.")):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "core" and any(alias.name == "guardian" for alias in node.names):
            return True
        if isinstance(node, ast.Import) and any(alias.name == "core.guardian" or alias.name.startswith("core.guardian.") for alias in node.names):
            return True
    return False


def tests_of(tree):
    return sum(1 for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"))


def test_files():
    """The test files of the repository under backend/, and no file of a virtual environment that stands there."""
    environments = [found.parent for found in BACKEND.rglob("pyvenv.cfg")]
    for path in sorted(BACKEND.rglob("test*.py")):
        if "__pycache__" in path.parts or "site-packages" in path.parts or "node_modules" in path.parts:
            continue
        if any(environment in path.parents for environment in environments):
            continue
        yield path


def documents_read(source):
    """The documents that a test file names, in words."""
    return [words for name, words in DOCUMENTS.items() if name in source]


def count():
    """The test files that import Guardian's package, in two parts: those that test its code, and those that read a
    document. The numbers of the first part are under "files", "tests" and "by_file", as they always were."""
    code, documents, reads = {}, {}, {}
    for path in test_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        if not imports_guardian(tree):
            continue
        name = str(path.relative_to(BACKEND))
        read = documents_read(source)
        if read:
            documents[name], reads[name] = tests_of(tree), read
        else:
            code[name] = tests_of(tree)
    return {"files": len(code), "tests": sum(code.values()), "by_file": code,
            "document_files": len(documents), "document_tests": sum(documents.values()), "documents_by_file": documents, "documents_read": reads}


def sentence(counted=None):
    counted = counted or count()
    return SENTENCE.format(**{key: counted[key] for key in ("tests", "files", "document_tests", "document_files")})


def render_s1_4(counted=None):
    """Section S1.4 of Additional file 1 between its two marker lines: what is counted, and the files with their counts."""
    counted = counted or count()
    lines = [BEGINS,
             "Guardian's own tests are counted here as the manuscript counts them. A test file of the backend is counted when it imports "
             "Guardian's package (`core.guardian`): the registry of the procedures, the router, the scope, the design check for count models, "
             "or the check itself. In each file the test functions are counted: a function or a method whose name begins with `test_`, once "
             "where it is written. Nothing is run for the count, and a test runner reports a larger number where a class of tests inherits the "
             "tests of another. The tests of the other parts of the platform and the tests of the web client are not counted here.",
             "",
             "Such a file is counted apart, whole, when it reads a document whose wording it holds to the code: the article, Additional "
             "file 1, the README, the list of known issues, the release notes, the API documentation or the landing page. Some of the "
             "tests of such a file test code as well; they are not counted among the tests of Guardian's code. The first table holds the "
             f"{counted['files']} files that test Guardian's code, the second the {counted['document_files']} files that hold the wording "
             "of a document.",
             "",
             "| Test file of Guardian's code | Test functions |",
             "|---|---|"]
    lines += [f"| `backend/{name}` | {tests} |" for name, tests in counted["by_file"].items()]
    lines += [f"| **All {counted['files']} files** | **{counted['tests']:,}** |",
              "",
              "| Test file that holds the wording of a document | Reads | Test functions |",
              "|---|---|---|"]
    lines += [f"| `backend/{name}` | {'; '.join(counted['documents_read'][name])} | {tests} |" for name, tests in counted["documents_by_file"].items()]
    lines += [f"| **All {counted['document_files']} files** | | **{counted['document_tests']:,}** |", ENDS]
    return "\n".join(lines)


def replace_in(text, section):
    """The text of Additional file 1 with the section between the two marker lines replaced."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise SystemExit("Additional file 1 does not hold the two marker lines of section S1.4 once each, in their order.")
    return text[:text.index(BEGINS)] + section + text[text.index(ENDS) + len(ENDS):]


def write():
    counted = count()
    text = MANUSCRIPT.read_text(encoding="utf-8")
    if len(IN_THE_MANUSCRIPT.findall(text)) != 1:
        raise SystemExit("the manuscript does not hold the sentence with the two numbers exactly once")
    MANUSCRIPT.write_text(IN_THE_MANUSCRIPT.sub(sentence(counted), text), encoding="utf-8")
    ADDITIONAL_FILE_1.write_text(replace_in(ADDITIONAL_FILE_1.read_text(encoding="utf-8"), render_s1_4(counted)), encoding="utf-8")


if __name__ == "__main__":
    counted = count()
    if "--write" in sys.argv:
        write()
        print(sentence(counted))
    elif "--json" in sys.argv:
        print(json.dumps(counted, indent=2))
    else:
        for name, tests in counted["by_file"].items():
            print(f"{tests:5d}  {name}")
        print(f"{counted['tests']} tests in {counted['files']} test files of the backend that import core.guardian and read no document")
        for name, tests in counted["documents_by_file"].items():
            print(f"{tests:5d}  {name}  (reads: {'; '.join(counted['documents_read'][name])})")
        print(f"{counted['document_tests']} tests in {counted['document_files']} test files that import core.guardian and read a document")
