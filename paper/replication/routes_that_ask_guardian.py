#!/usr/bin/env python3
"""
Section S1.1.4 of Additional file 1: the routes of the server that ask Guardian, written from the
lists of the test that sorts every route.

    cd <repository root>
    python3 paper/replication/routes_that_ask_guardian.py            # prints the section
    python3 paper/replication/routes_that_ask_guardian.py --write    # writes it into Additional file 1

``backend/tests/test_every_route_is_sorted.py`` holds every route of the URL configuration in one of
four lists, and its tests fail when a route is in none or in two. This script reads four of its
names from the source of that file, without running it:

    ASKS_GUARDIAN            the routes that put the request to Guardian themselves
    NOT_YET                  the routes that compute a procedure of the registry and do not ask
                             Guardian themselves yet
    ASKS_THE_DESIGN_CHECK    the routes that put the request to Guardian's design check for count
                             models, with the address of a job
    MARKED                   the routes that answer with an analysis which is not a procedure of the
                             registry; each of their answers says "not assessed by Guardian"

Nothing in the section is typed but its sentences. Additional file 1 holds it between two marker
lines, and a test of the backend (``backend/tests/test_manuscript_the_overstated_sentences.py``)
fails when the section is not the one this script writes, or when the lists read here are not the
lists of the test.
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDITIONAL_FILE = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
THE_TEST = ROOT / "backend" / "tests" / "test_every_route_is_sorted.py"
NAMES = ("ASKS_GUARDIAN", "NOT_YET", "ASKS_THE_DESIGN_CHECK", "MARKED")

BEGINS = ("<!-- Section S1.1.4 begins. It is written by paper/replication/routes_that_ask_guardian.py from the lists of "
          "backend/tests/test_every_route_is_sorted.py, and a test compares the two: change the lists, not the section. -->")
ENDS = "<!-- Section S1.1.4 ends. -->"


def the_lists(source=None):
    """The four lists, read from the source of the test: {name: the sorted routes}."""
    source = THE_TEST.read_text(encoding="utf-8") if source is None else source
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in NAMES:
            found[node.targets[0].id] = sorted(ast.literal_eval(node.value))
    missing = [name for name in NAMES if name not in found]
    if missing:
        raise SystemExit(f"The test does not assign {', '.join(missing)} as a plain list of routes.")
    return found


def as_a_list(routes):
    return [f"- `{route}`" for route in routes]


#: What four of the routes that do not ask Guardian report themselves. Section S1.5 says it in the same words
#: (s1_5_from_the_benchmark.py), and a test holds the two to each other.
IN_THEIR_OWN_ANSWER = (
    "Four of these routes report checks of the assumptions in their own answer: under the option `check_assumptions` the routes of the t-test, of the one-w"
    "ay ANOVA and of the correlation, and at every request the route of the regression by least squares, report for the test that runs each check of the re"
    "gistry as Guardian's engine decides it, with its severity. They stop no test, read no declaration of the unit of analysis and make no report of Guardian."
)


def render(lists=None):
    lists = the_lists() if lists is None else lists
    asks, not_yet, design, marked = (lists[name] for name in NAMES)
    lines = [BEGINS,
             "A request for one of the 18 procedures of the registry is assessed by Guardian on the routes that put the request to it. "
             f"**{len(asks)} routes** of the server do so themselves:",
             "", *as_a_list(asks), "",
             f"**{len(not_yet)} routes** compute a procedure of the registry and do not ask Guardian themselves yet. The page that calls one of "
             "them asks Guardian in a request of its own (`POST /api/guardian/check/`), and a caller of the API who wants the assessment sends "
             "that request too. `KNOWN_ISSUES.md` names them:",
             "", *as_a_list(not_yet), "",
             IN_THEIR_OWN_ANSWER, "",
             f"**{len(design)} routes** put the request to Guardian's design check for count models before a model is fitted (the second of them is "
             "the address of a job, which answers with what Guardian said of the job's request):",
             "", *as_a_list(design), "",
             f"{len(marked)} further routes answer with an analysis that is not a procedure of the registry. Guardian has no rules for such an "
             'analysis, and each of their answers says "not assessed by Guardian". The lists are those of '
             "`backend/tests/test_every_route_is_sorted.py`, whose tests fail when a route of the server is in none of its lists.",
             ENDS]
    return "\n".join(lines)


def replace_in(text, section):
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise SystemExit("Additional file 1 does not hold the two marker lines of Section S1.1.4 once each, in their order.")
    return text[:text.index(BEGINS)] + section + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        ADDITIONAL_FILE.write_text(replace_in(ADDITIONAL_FILE.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"Section S1.1.4 is written into {ADDITIONAL_FILE.relative_to(ROOT)}.")
    elif sys.argv[1:]:
        sys.exit("usage: routes_that_ask_guardian.py [--write]")
    else:
        print(render())
