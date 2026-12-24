#!/usr/bin/env python3
"""
Section S1.1 of Additional file 1, written from the registry of Guardian's procedures.

    cd <repository root>
    .venv-django/bin/python paper/replication/s1_1_from_the_registry.py            # prints the section
    .venv-django/bin/python paper/replication/s1_1_from_the_registry.py --write    # writes it into Additional file 1

The section gives the registry in numbers: its procedures, their assumptions, the assumptions that
have a diagnostic and those that have none, the kinds of check with the procedures that have each,
and what follows from a finding. Beside the registry it names Guardian's design check for count
models (``backend/core/guardian/design_check.py``) with its checks, in their order.

Nothing in the section is typed. Additional file 1 holds it between two marker lines, and a test of
the backend (``backend/tests/test_manuscript_guardians_design_check.py``) fails when the file's
section is not the one this script writes.
"""
import importlib.util
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDITIONAL_FILE = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"

BEGINS = ("<!-- Section S1.1 begins. It is written by paper/replication/s1_1_from_the_registry.py from the registry of "
          "procedures, and a test compares the two: change the registry, not the section. -->")
ENDS = "<!-- Section S1.1 ends. -->"

# What follows from a finding, in the words of Table 2 of the manuscript.
FOLLOWS = {
    "stop": "the test is stopped",
    "reroute": "an exact computation takes the place of the requested test",
    "warn": "the finding is reported with the result",
    "inform": "the finding is given for information",
}
# The checks of the design check, in words.
DESIGN_CHECK = {
    "raw_counts": "the table holds raw counts, that is, whole numbers of zero or more",
    "replicates": "every condition has at least two samples",
    "unit_of_analysis": "the unit of analysis is declared, as the subject of every sample or as the statement that every sample is another subject",
    "design": "repeated subjects are in the design",
    "estimable": "the design can be estimated",
}


def _script(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def the_guardian():
    sys.path.insert(0, str(ROOT / "backend"))
    from core.guardian import design_check, procedures
    return procedures, design_check


def counts(registry):
    """The numbers of the registry: procedures, assumptions, with and without a diagnostic."""
    assumptions = [(spec, assumption) for spec in registry.values() for assumption in spec.assumptions]
    checked = [(spec, assumption) for spec, assumption in assumptions if assumption.diagnostic is not None]
    return {"procedures": len(registry), "assumptions": len(assumptions), "with_a_diagnostic": len(checked),
            "without_a_diagnostic": len(assumptions) - len(checked),
            "follows": Counter(assumption.on_violation for _spec, assumption in checked)}


def render(registry=None, bound=None, checks=None):
    """The section between its two marker lines."""
    if registry is None or bound is None or checks is None:
        procedures, design_check = the_guardian()
        registry = procedures.REGISTRY if registry is None else registry
        bound = procedures.BOUND if bound is None else bound
        checks = design_check.CHECKS if checks is None else checks
    table_1, table_2 = _script("table_1_from_the_registry"), _script("table_2_from_the_registry")
    kinds = table_1.kinds_of_check(registry, bound)
    numbers = counts(registry)
    unknown = [name for name in numbers["follows"] if name not in FOLLOWS] + [check for check in checks if check not in DESIGN_CHECK]
    if unknown:
        raise ValueError(f"the section has no words for: {unknown}")
    without = [f"{spec.label} ({table_2.ASSUMPTION[assumption.name]})" for spec in registry.values()
               for assumption in spec.assumptions if assumption.diagnostic is None]
    lines = [
        BEGINS,
        f"The registry (`backend/core/guardian/procedures.py`) holds **{numbers['procedures']} procedures** with "
        f"**{numbers['assumptions']} assumptions** between them. {numbers['with_a_diagnostic']} of the assumptions have a diagnostic: a check "
        f"that Guardian makes on the values, or on what the request declares about them. {numbers['without_a_diagnostic']} have none: "
        + "; ".join(without) + ". Guardian cannot check these, and it reports each of them as not assessed on every result of its "
        "procedure, so such a result is never reported as clear.",
        "",
        f"The diagnostics are of **{len(kinds)} kinds**, by the name under which a report gives the check. Table 1 of the manuscript "
        "has a column for each; here each stands with the number of procedures that have it.",
        "",
        "| Kind of check | Name in a report | Procedures that have it |",
        "|---|---|---|",
    ]
    lines += [f"| {table_1.HEAD[name][1][0].upper() + table_1.HEAD[name][1][1:]} | `{name}` | {len(keys)} |" for name, keys in kinds.items()]
    # The diagnostics themselves: under one name of a report there can be more than one (normality per group, of the
    # differences, of the residuals), and each is counted once however many procedures have it.
    diagnostics = {}
    for spec in registry.values():
        for assumption in spec.assumptions:
            if assumption.diagnostic is not None:
                kind = bound.get(assumption.diagnostic, assumption.name)
                diagnostics.setdefault(assumption.diagnostic, (kind, []))[1].append(spec.key)
    lines += [
        "",
        f"The {len(kinds)} kinds are made by **{len(diagnostics)} diagnostics**, each of them used by at least one procedure. Under one name "
        "of a report there can be more than one diagnostic: normality, for one, is assessed on each group, on the differences of a paired "
        "test, or on residuals, by the procedure.",
        "",
        "| Diagnostic, by its name in the registry | Kind of check | Procedures that have it |",
        "|---|---|---|",
    ]
    lines += [f"| `{diagnostic}` | `{kind}` | {len(keys)}: " + ", ".join(f"`{key}`" for key in keys) + " |"
              for diagnostic, (kind, keys) in diagnostics.items()]
    lines += [
        "",
        f"What follows from a finding is fixed for each assumption in the registry (Table 2 of the manuscript). Of the "
        f"{numbers['with_a_diagnostic']} assumptions with a diagnostic: "
        + "; ".join(f"for {numbers['follows'][name]}, {FOLLOWS[name]}" for name in FOLLOWS if numbers["follows"][name]) + ".",
        "",
        "**The design check for count models.** A count model for RNA-seq counts is not a procedure of the registry, and the "
        f"numbers above do not count it. Before such a model is fitted Guardian makes its design check "
        f"(`backend/core/guardian/design_check.py`): {len(checks)} checks, in this order. "
        + " ".join(f"({position}) {DESIGN_CHECK[check][0].upper() + DESIGN_CHECK[check][1:]}." for position, check in enumerate(checks, 1))
        + " A check that is not passed stops the request, and the checks after it are not reached. The answer says two things: the "
        "design was checked by Guardian, with the outcome of each check; the assumptions of the count model itself are not assessed.",
        ENDS,
    ]
    return "\n".join(lines)


def replace_in(text, section):
    """`text` with what stands between the two marker lines replaced by `section`."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise ValueError("Additional file 1 does not hold the two marker lines of section S1.1, once each and in their order")
    return text[:text.index(BEGINS)] + section + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        ADDITIONAL_FILE.write_text(replace_in(ADDITIONAL_FILE.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"Section S1.1 is written into {ADDITIONAL_FILE.relative_to(ROOT)}")
    elif sys.argv[1:]:
        sys.exit("usage: s1_1_from_the_registry.py [--write]")
    else:
        print(render())
