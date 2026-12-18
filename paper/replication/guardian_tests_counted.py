#!/usr/bin/env python
"""Counts Guardian's own tests in the backend, for the paragraph on testing of the manuscript.

A test file is counted when it imports from Guardian's package (``core.guardian``): the registry of the
procedures, the router, the scope, the design check for count models, or the check itself. A test is a function
or a method whose name begins with ``test_``, counted once where it is written; the cases of a subTest are not
counted apart. Nothing is run: the files are read. A test runner reports a larger number where a class of tests
inherits the tests of another, because it runs those once more for each such class. The tests of the other parts
of the platform, and those of the web client, are not counted.

    python paper/replication/guardian_tests_counted.py            # the two numbers and the files
    python paper/replication/guardian_tests_counted.py --json     # the same as JSON
    python paper/replication/guardian_tests_counted.py --write    # writes the two numbers into the manuscript's sentence
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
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


def write():
    text = MANUSCRIPT.read_text(encoding="utf-8")
    if len(IN_THE_MANUSCRIPT.findall(text)) != 1:
        raise SystemExit("the manuscript does not hold the sentence with the two numbers exactly once")
    MANUSCRIPT.write_text(IN_THE_MANUSCRIPT.sub(sentence(), text), encoding="utf-8")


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
