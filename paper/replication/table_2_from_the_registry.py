#!/usr/bin/env python3
"""
Table 2 of the manuscript, written from the registry of Guardian's procedures.

    cd <repository root>
    .venv-django/bin/python paper/replication/table_2_from_the_registry.py            # prints the table
    .venv-django/bin/python paper/replication/table_2_from_the_registry.py --write    # writes it into the manuscript

The table has a row for every procedure of ``backend/core/guardian/procedures.py`` (``REGISTRY``)
and puts each assumption of the procedure into the column that says what a violation does:

    Stops the test             ``on_violation`` is "stop". The test that is named is the procedure's
                               counterpart: the blocked one for units that are not independent, the
                               one for independent groups for a matching that is not complete, the
                               rank test for an outcome that was declared ordinal.
    Computed exactly instead   ``on_violation`` is "reroute": the assumption's ``alternative`` runs.
    Reported with the result   ``on_violation`` is "warn": the requested test runs. The
                               ``alternative`` is the test that is named.
    For information            ``on_violation`` is "inform".
    No diagnostic              the assumption has no ``diagnostic``: Guardian cannot check it, and no
                               test is named for it.

Nothing in the table is typed. The manuscript holds it between two marker lines, and a test of the
backend (``backend/tests/test_manuscript_table_2.py``) fails when the manuscript's table is not the
one this script writes.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"

BEGINS = ("<!-- Table 2 begins. It is written by paper/replication/table_2_from_the_registry.py from the registry of "
          "procedures, and a test compares the two: change the registry, not the table. -->")
ENDS = "<!-- Table 2 ends. -->"

COLUMNS = ("Test", "Stops the test", "Computed exactly instead", "Reported with the result", "For information", "No diagnostic")

# What an assumption of the registry is called in the table.
ASSUMPTION = {
    "unit_independence": "independent units",
    "independence": "independent rows",
    "matching_complete": "complete matching",
    "outcome_type": "outcome type",
    "normality": "normality",
    "normality_of_differences": "normality of the differences",
    "normality_of_residuals": "normality of the residuals",
    "residual_normality": "normality of the residuals",
    "equal_variance": "equal variances",
    "outliers": "outliers",
    "outliers_of_differences": "outliers among the differences",
    "outliers_of_residuals": "outliers among the residuals",
    "rank_resolution": "smallest attainable exact p-value",
    "similar_shapes": "similar shapes",
    "symmetry_of_differences": "symmetry of the differences",
    "monotonic_relationship": "monotonic relationship",
    "linearity": "linearity",
    "homoscedasticity": "constant variance of the residuals",
    "serial_independence": "serial independence of the residuals",
    "expected_frequencies": "expected counts",
    "table_is_2x2": "a 2 x 2 table",
}

# The counterpart of the procedure that a stop names, by the assumption that stopped the test.
NAMED_AFTER_A_STOP = {
    "unit_independence": "blocked_counterpart",
    "matching_complete": "independent_counterpart",
    "outcome_type": "rank_counterpart",
}


def the_registry():
    sys.path.insert(0, str(ROOT / "backend"))
    from core.guardian import procedures
    return procedures.REGISTRY


def entry(assumption, named, registry):
    words = ASSUMPTION[assumption.name]
    return f"{words} ({registry[named].label})" if named else words


def cells(spec, registry):
    """The six cells of a procedure's row."""
    stops, exact, reported, information, no_diagnostic = [], [], [], [], []
    for assumption in spec.assumptions:
        if assumption.diagnostic is None:
            no_diagnostic.append(entry(assumption, None, registry))
        elif assumption.on_violation == "stop":
            counterpart = NAMED_AFTER_A_STOP.get(assumption.name)
            stops.append(entry(assumption, getattr(spec, counterpart) if counterpart else None, registry))
        elif assumption.on_violation == "reroute":
            exact.append(entry(assumption, assumption.alternative, registry))
        elif assumption.on_violation == "warn":
            reported.append(entry(assumption, assumption.alternative, registry))
        elif assumption.on_violation == "inform":
            information.append(entry(assumption, None, registry))
        else:
            raise ValueError(f"{spec.key}.{assumption.name}: on_violation is {assumption.on_violation!r}")
    return [spec.label] + ["; ".join(column) for column in (stops, exact, reported, information, no_diagnostic)]


def render(registry=None):
    """The table with its heading and its note, between the two marker lines."""
    registry = the_registry() if registry is None else registry
    lines = [
        BEGINS,
        f"**Table 2. What Guardian does when an assumption of a test is not met.** One row for each of the {len(registry)} "
        "procedures of the registry (`backend/core/guardian/procedures.py`), written from it by "
        "`paper/replication/table_2_from_the_registry.py`.",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
    ]
    lines += ["| " + " | ".join(cells(spec, registry)) + " |" for spec in registry.values()]
    lines += [
        "",
        "A test in parentheses is the one that the message names: after a stop, where the design or the outcome fits it; "
        "beside a violation that is reported, where it can be used at the sample size. It is named for the user to request, "
        "and it is not run in place of the requested test. Only under \"Computed exactly instead\" does the test in "
        "parentheses run: it is an exact computation of the hypothesis that the requested test approximates. An assumption "
        "under \"No diagnostic\" is one that Guardian cannot check; it is reported as not assessed on every result.",
        ENDS,
    ]
    return "\n".join(lines)


def replace_in(text, table):
    """`text` with what stands between the two marker lines replaced by `table`."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise ValueError("the manuscript does not hold the two marker lines of Table 2, once each and in their order")
    return text[:text.index(BEGINS)] + table + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        MANUSCRIPT.write_text(replace_in(MANUSCRIPT.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"Table 2 is written into {MANUSCRIPT.relative_to(ROOT)}")
    elif sys.argv[1:]:
        sys.exit("usage: table_2_from_the_registry.py [--write]")
    else:
        print(render())
