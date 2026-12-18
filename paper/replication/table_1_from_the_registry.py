#!/usr/bin/env python3
"""
Table 1 of the manuscript, written from the registry of Guardian's procedures.

    cd <repository root>
    .venv-django/bin/python paper/replication/table_1_from_the_registry.py            # prints the table
    .venv-django/bin/python paper/replication/table_1_from_the_registry.py --write    # writes it into the manuscript

The table has a row for every procedure of ``backend/core/guardian/procedures.py`` (``REGISTRY``)
and a column for every kind of check, under the name that a report gives the check. A procedure
has a kind of check when one of its assumptions has a diagnostic that reports under that name
(``procedures.BOUND``; a diagnostic that is not bound reports under the name of its assumption).
An assumption without a diagnostic is in no column: Guardian cannot check it, and Table 2 lists it
under "No diagnostic". The last row counts, for every kind of check, the procedures that have it.

Nothing in the table is typed. The manuscript holds it between two marker lines, and a test of the
backend (``backend/tests/test_manuscript_table_1_and_fig_2.py``) fails when the manuscript's table is not the
one this script writes.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"

BEGINS = ("<!-- Table 1 begins. It is written by paper/replication/table_1_from_the_registry.py from the registry of "
          "procedures, and a test compares the two: change the registry, not the table. -->")
ENDS = "<!-- Table 1 ends. -->"

# What a kind of check is called in the head of the table, and in the note under it.
HEAD = {
    "independence": ("Indep", "independent units or rows"),
    "outcome_type": ("Outcome", "the type of the outcome"),
    "normality": ("Norm", "normality"),
    "variance_homogeneity": ("Var", "equal variances"),
    "outliers": ("Outl", "outliers"),
    "rank_resolution": ("Exact p", "the smallest attainable exact p-value"),
    "similar_shapes": ("Shapes", "similar shapes of the groups"),
    "linearity": ("Linear", "linearity"),
    "expected_frequencies": ("Counts", "expected counts"),
    "table_is_2x2": ("2x2", "a table of two rows and two columns"),
    "homoscedasticity": ("Homosc", "constant variance of the residuals"),
    "serial_independence": ("Serial", "serial independence of the residuals"),
}


IN_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")


def the_guardian():
    sys.path.insert(0, str(ROOT / "backend"))
    from core.guardian import procedures
    return procedures


def the_checks_of_the_design_check():
    sys.path.insert(0, str(ROOT / "backend"))
    from core.guardian import design_check
    return design_check.CHECKS


def kinds_of_check(registry, bound):
    """For every kind of check, in the order in which the registry first has it: the procedures that have it."""
    kinds = {}
    for spec in registry.values():
        for assumption in spec.assumptions:
            if assumption.diagnostic is not None:
                kinds.setdefault(bound.get(assumption.diagnostic, assumption.name), []).append(spec.key)
    return {name: list(dict.fromkeys(keys)) for name, keys in kinds.items()}


def made_for_information(registry, bound):
    """The sentence of the note on a check that is made for a test which does not make the assumption.

    Such a check has a mark in the table like every other. In the registry it is the check of equal variances of the
    tests that do not assume them, and the sentence is written only for a registry of which that is true."""
    informed = [(spec.label, bound.get(assumption.diagnostic, assumption.name)) for spec in registry.values()
                for assumption in spec.assumptions if assumption.on_violation == "inform" and assumption.diagnostic is not None]
    if not informed:
        return ""
    if {HEAD[kind][1] for _label, kind in informed} != {"equal variances"}:
        raise ValueError(f"another check than that of equal variances is made for information: write the sentence again ({informed})")
    labels = [label for label, _kind in informed]
    if len(labels) == 1:
        return f"For {labels[0]} the check of equal variances is made for information: the test does not assume equal variances (Table 2). "
    which = "neither test assumes" if len(labels) == 2 else "none of these tests assumes"
    return (f"For {', '.join(labels[:-1])} and {labels[-1]} the check of equal variances is made for information: "
            f"{which} equal variances (Table 2). ")


def render(registry=None, bound=None, design_checks=None):
    """The table with its heading and its note, between the two marker lines."""
    if registry is None or bound is None:
        procedures = the_guardian()
        registry = procedures.REGISTRY if registry is None else registry
        bound = procedures.BOUND if bound is None else bound
    design_checks = the_checks_of_the_design_check() if design_checks is None else design_checks
    kinds = kinds_of_check(registry, bound)
    unnamed = [name for name in kinds if name not in HEAD]
    if unnamed:
        raise ValueError(f"a kind of check has no name for the head of Table 1: {unnamed}")
    lines = [
        BEGINS,
        f"**Table 1. The checks that each test has.** One row for each of the {len(registry)} procedures of the registry "
        f"(`backend/core/guardian/procedures.py`) and one column for each of the {len(kinds)} kinds of check, written from the registry by "
        "`paper/replication/table_1_from_the_registry.py`. The last row counts the procedures that have the check.",
        "",
        "| Test | " + " | ".join(HEAD[name][0] for name in kinds) + " |",
        "|---|" + "---|" * len(kinds),
    ]
    lines += ["| " + spec.label + " | " + " | ".join("X" if spec.key in keys else "" for keys in kinds.values()) + " |" for spec in registry.values()]
    lines += [
        "| *Procedures with the check* | " + " | ".join(str(len(keys)) for keys in kinds.values()) + " |",
        "",
        "The columns: " + "; ".join(f"{HEAD[name][0]}, {HEAD[name][1]}" for name in kinds) + ". "
        "A column says that the check is made for the test. " + made_for_information(registry, bound) + "What follows from a finding (the test stops, an exact computation takes its "
        "place, or the finding is reported with the result) is in Table 2, and so are the assumptions that have no check. "
        "Guardian's design check for count models is no procedure of the registry and has no row here: its "
        f"{IN_WORDS[len(design_checks)]} checks are given under *Count models for RNA-seq counts*.",
        ENDS,
    ]
    return "\n".join(lines)


def replace_in(text, table):
    """`text` with what stands between the two marker lines replaced by `table`."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise ValueError("the manuscript does not hold the two marker lines of Table 1, once each and in their order")
    return text[:text.index(BEGINS)] + table + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        MANUSCRIPT.write_text(replace_in(MANUSCRIPT.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"Table 1 is written into {MANUSCRIPT.relative_to(ROOT)}")
    elif sys.argv[1:]:
        sys.exit("usage: table_1_from_the_registry.py [--write]")
    else:
        print(render())
