#!/usr/bin/env python
"""Counts Guardian's own tests in the backend, for the paragraph on testing of the manuscript and for section S1.4 of
Additional file 1.

A test file is counted when it imports from Guardian's package (``core.guardian``): the registry of the
procedures, the router, the scope, the design check for count models, or the check itself. A test is a function
or a method whose name begins with ``test_``, counted once where it is written; the cases of a subTest are not
counted apart. Nothing is run: the files are read. A test runner reports a larger number where a class of tests
inherits the tests of another, because it runs those once more for each such class. The tests of the other parts
of the platform, and those of the web client, are not counted.

    python paper/replication/guardian_tests_counted.py            # the two numbers and the files
    python paper/replication/guardian_tests_counted.py --json     # the same as JSON
    python paper/replication/guardian_tests_counted.py --write    # writes the two numbers into the manuscript's sentence,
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
# The sentence of the manuscript that gives the two numbers; a test compares it with what count() returns.
SENTENCE = "{tests:,} test functions in {files} files, counted by `paper/replication/guardian_tests_counted.py`"
IN_THE_MANUSCRIPT = re.compile(r"[0-9][0-9,]* test functions in [0-9]+ files, counted by `paper/replication/guardian_tests_counted\.py`")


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


def count():
    files = {}
    for path in sorted(BACKEND.rglob("test*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if imports_guardian(tree):
            files[str(path.relative_to(BACKEND))] = tests_of(tree)
    return {"files": len(files), "tests": sum(files.values()), "by_file": files}


def sentence(counted=None):
    counted = counted or count()
    return SENTENCE.format(tests=counted["tests"], files=counted["files"])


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
             "| Test file | Test functions |",
             "|---|---|"]
    lines += [f"| `backend/{name}` | {tests} |" for name, tests in counted["by_file"].items()]
    lines += [f"| **All {counted['files']} files** | **{counted['tests']:,}** |", ENDS]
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
        print(f"{counted['tests']} tests in {counted['files']} test files of the backend that import core.guardian")
