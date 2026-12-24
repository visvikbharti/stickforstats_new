#!/usr/bin/env python3
"""
The list of Guardian's kinds of check, each with the way it is made and with its method, written
from the registry of procedures and from the answers of the router.

    cd <repository root>
    .venv-django/bin/python paper/replication/methods_of_the_checks_from_the_registry.py            # prints the list
    .venv-django/bin/python paper/replication/methods_of_the_checks_from_the_registry.py --write    # writes it into the manuscript
    .venv-django/bin/python paper/replication/methods_of_the_checks_from_the_registry.py --table    # prints the same as a table
    .venv-django/bin/python paper/replication/methods_of_the_checks_from_the_registry.py --write-table   # writes the table into the
                                                                                    # README and the list of the landing page

The list has an entry for every kind of check, in the order of the columns of Table 1
(``table_1_from_the_registry.py``, whose names it uses). An entry says two things.

How the check is made. The registry (``backend/core/guardian/procedures.py``) gives every assumption
a kind: declared (a fact of the design), diagnosed (computed from the data) or structural (it follows
from the sizes of the samples or from the shape of the table). The entry says it in the words of
``HOW``.

The method. It is the name under which an answer of the router gives the check (the ``diagnostic``
of an outcome). The script does not type these names: it puts one request for each of the 18
procedures to the router (``backend/core/guardian/router.py``), on numbers that it draws itself from
a fixed seed, and reads the names from the answers. For the check of normality it asks a second
time with more values than the Shapiro-Wilk test is used for, and reads the name of the statistic
that takes its place.

What is typed here, and held by a test of the backend
(``backend/tests/test_manuscript_the_overstated_sentences.py``): the number of the reference that
the manuscript cites beside a method (``CITED``), and one clause for the check that is made only
when the rows are declared to be in sequence (``ONLY_WHEN``).

The manuscript holds the list between two marker lines, and the test fails when the manuscript's
list is not the one this script writes.

The README holds the same entries as a table, without the
numbers of the manuscript's references, between two marker lines of their own; a test of the backend
(``backend/tests/test_the_readme_names_the_checks_of_the_registry.py``) compares them with what this
script writes.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"

BEGINS = ("<!-- The list of the checks begins. It is written by paper/replication/methods_of_the_checks_from_the_registry.py from the "
          "registry of procedures and from the answers of the router, and a test compares the two: change the registry, not the list. -->")
ENDS = "<!-- The list of the checks ends. -->"
DOCUMENTS_WITH_THE_TABLE = (ROOT / "README.md",)
TABLE_BEGINS = ("<!-- The table of the checks begins. It is written by paper/replication/methods_of_the_checks_from_the_registry.py from the "
                "registry of procedures and from the answers of the router, and a test compares the two: change the registry, not the table. -->")
TABLE_ENDS = "<!-- The table of the checks ends. -->"

# The kind of an assumption in the registry, in words.
HOW = {
    "declared": "read from what the request declares, and not computed from the values",
    "diagnosed": "computed from the values",
    "structural": "from the sizes of the samples or from the table itself, and by no test on the values",
}
# The reference that the manuscript cites beside a method, by the name that an answer gives the method.
CITED = {
    "Shapiro-Wilk": "[22]",
    "Anderson-Darling": "[23]",
    "Brown-Forsythe (median-centred Levene)": "[24, 25]",
    "Largest studentized residual (Grubbs' test)": "[26]",
    "Breusch-Pagan Test": "[27]",
}
# A check that is not made for every request: the clause that says when it is.
ONLY_WHEN = {
    "serial_independence": ("made only when the rows are declared to be in the order of time or of a sequence; it is not the "
                            "Durbin-Watson statistic [28]"),
}
SEED = 20261215


def the_guardian():
    sys.path.insert(0, str(ROOT / "backend"))
    from core.guardian import procedures, router
    return procedures, router


def table_1():
    """The script of Table 1, for the names and the order of the kinds of check."""
    spec = importlib.util.spec_from_file_location("table_1_from_the_registry", Path(__file__).with_name("table_1_from_the_registry.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def a_request(key, spec, procedures, router, values=14):
    """One request that fits the procedure, on numbers drawn here."""
    rng = np.random.default_rng(SEED)
    a, b, c = (rng.normal(10 + shift, 2, values) for shift in (0, 1, 2))
    x = rng.normal(0, 1, 30)
    y = 2 * x + rng.normal(0, 1, 30)
    if spec.family == "contingency":
        return router.make_context([], table=np.array([[12, 5], [3, 9]]), declared_independent=True)
    if spec.family in ("correlation", "regression"):
        return router.make_context([x, y], declared_independent=True, outcome_type="continuous")
    if spec.family == "one_sample":
        return router.make_context([a], declared_independent=True, outcome_type="continuous")
    two = spec.family in ("two_independent", "matched")
    groups = [a, b] if two else [a, b, c]
    if spec.family in procedures.MATCHED_FAMILIES:
        return router.make_context(groups, matched=True, outcome_type="continuous")
    return router.make_context(groups, declared_independent=True, outcome_type="continuous")


def methods(procedures=None, router=None):
    """For every kind of check: the kinds of its assumptions in the registry, and the names that the answers give its method.

    {name of the kind: {"kinds": [...], "methods": [...]}}, the names in the order in which the answers give them."""
    if procedures is None or router is None:
        procedures, router = the_guardian()
    found = {}
    for key, spec in procedures.REGISTRY.items():
        by_name = {assumption.name: assumption for assumption in spec.assumptions}
        decision = router.route(key, a_request(key, spec, procedures, router))
        for step in decision.trace:
            for outcome in step.outcomes:
                assumption = by_name.get(outcome.assumption)
                if assumption is None:
                    raise SystemExit(f"{key}: the answer names the assumption {outcome.assumption!r}, which the registry does not give the procedure.")
                if assumption.diagnostic is None:
                    continue
                entry = found.setdefault(procedures.BOUND.get(assumption.diagnostic, assumption.name), {"kinds": [], "methods": []})
                if assumption.kind not in entry["kinds"]:
                    entry["kinds"].append(assumption.kind)
                if outcome.diagnostic not in entry["methods"]:
                    entry["methods"].append(outcome.diagnostic)
    return found


def above_the_shapiro_wilk_test(procedures=None, router=None):
    """The largest number of values for which the Shapiro-Wilk test is used, and the name of the statistic above it."""
    if procedures is None or router is None:
        procedures, router = the_guardian()
    largest = router.SHAPIRO_WILK_LARGEST_N
    spec = procedures.REGISTRY["welch_t"]
    decision = router.route("welch_t", a_request("welch_t", spec, procedures, router, values=largest + 1))
    names = [outcome.diagnostic for step in decision.trace for outcome in step.outcomes if outcome.assumption == "normality"]
    if len(set(names)) != 1:
        raise SystemExit(f"The check of normality on {largest + 1:,} values is named {sorted(set(names))}, not by one name.")
    return largest, names[0]


def named(method, cited=True):
    return f"{method} {CITED[method]}" if cited and method in CITED else method


def rows_of_the_table(procedures=None, router=None):
    """The rows of the table: (the name of the kind of check, how it is made, its method), without the numbers of references."""
    if procedures is None or router is None:
        procedures, router = the_guardian()
    first = table_1()
    found = methods(procedures, router)
    largest, above = above_the_shapiro_wilk_test(procedures, router)
    rows = []
    for kind in first.kinds_of_check(procedures.REGISTRY, procedures.BOUND):
        entry = found[kind]
        names = "; ".join(entry["methods"])
        if kind == "normality":
            names = f"Shapiro-Wilk up to {largest:,} values and {above} above"
        if kind in ONLY_WHEN:
            names += "; made only when the rows are declared to be in the order of time or of a sequence"
        long_name = first.HEAD[kind][1]
        how = HOW[entry["kinds"][0]]
        rows.append((long_name[0].upper() + long_name[1:], how[0].upper() + how[1:], names))
    return rows


def render_table(procedures=None, router=None):
    """The table with its sentence before it, between its two marker lines."""
    rows = rows_of_the_table(procedures, router)
    lines = [TABLE_BEGINS,
             f"**The {len(rows)} kinds of check**, each with the way it is made and with its method under the name that a report gives it:",
             "",
             "| Kind of check | How it is made | Method |",
             "|---|---|---|"]
    lines += [f"| {name} | {how} | {method} |" for name, how, method in rows]
    lines.append(TABLE_ENDS)
    return "\n".join(lines)


#: The same rows for the landing page of the client, which prints them as its list of checks.
FOR_THE_LANDING_PAGE = ROOT / "frontend" / "src" / "components" / "Landing" / "guardianChecksInWords.json"


def for_the_landing_page(procedures=None, router=None):
    """The rows of the table as the file that the landing page reads."""
    import json

    rows = rows_of_the_table(procedures, router)
    held = {"written_by": "paper/replication/methods_of_the_checks_from_the_registry.py --write-table, from the registry of procedures",
            "rows": [{"check": name, "how": how, "method": method} for name, how, method in rows]}
    return json.dumps(held, indent=2, ensure_ascii=False) + "\n"


def replace_table_in(text, table):
    """A document's text with the table between its two marker lines replaced."""
    if text.count(TABLE_BEGINS) != 1 or text.count(TABLE_ENDS) != 1 or text.index(TABLE_BEGINS) > text.index(TABLE_ENDS):
        raise SystemExit("The document does not hold the two marker lines of the table of the checks once each, in their order.")
    return text[:text.index(TABLE_BEGINS)] + table + text[text.index(TABLE_ENDS) + len(TABLE_ENDS):]


def entries(procedures=None, router=None):
    """The entries of the list: (the name of the kind of check, the sentence on it)."""
    if procedures is None or router is None:
        procedures, router = the_guardian()
    first = table_1()
    found = methods(procedures, router)
    order = list(first.kinds_of_check(procedures.REGISTRY, procedures.BOUND))
    if sorted(order) != sorted(found):
        raise SystemExit(f"The answers of the router give the kinds of check {sorted(found)}, and the registry {sorted(order)}.")
    largest, above = above_the_shapiro_wilk_test(procedures, router)
    listed = []
    for kind in order:
        entry = found[kind]
        if len(entry["kinds"]) != 1:
            raise SystemExit(f"{kind}: its assumptions are of the kinds {entry['kinds']} in the registry, not of one.")
        names = [named(method) for method in entry["methods"]]
        if kind == "normality":
            if entry["methods"] != ["Shapiro-Wilk"] or above == "Shapiro-Wilk":
                raise SystemExit(f"The check of normality is named {entry['methods']} and, above {largest:,} values, {above!r}.")
            names = [f"{named('Shapiro-Wilk')} up to {largest:,} values and {named(above)} above"]
        sentence = f"{HOW[entry['kinds'][0]]}: {'; '.join(names)}"
        if kind in ONLY_WHEN:
            sentence += f"; {ONLY_WHEN[kind]}"
        long_name = first.HEAD[kind][1]
        listed.append((long_name[0].upper() + long_name[1:], sentence[0].upper() + sentence[1:] + "."))
    return listed


def render(procedures=None, router=None):
    """The list with its sentence before it, between the two marker lines."""
    if procedures is None or router is None:
        procedures, router = the_guardian()
    listed = entries(procedures, router)
    lines = [BEGINS,
             f"The {len(listed)} kinds of check are these, each with the way it is made and with its method under the name that a report gives it "
             "(Table 1 shows which procedure has which):",
             ""]
    lines += [f"{number}. **{name}.** {sentence}" for number, (name, sentence) in enumerate(listed, 1)]
    lines.append(ENDS)
    return "\n".join(lines)


def replace_in(text, the_list):
    """The manuscript's text with the list between the two marker lines replaced."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise SystemExit("The manuscript does not hold the two marker lines of the list of the checks once each, in their order.")
    return text[:text.index(BEGINS)] + the_list + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        MANUSCRIPT.write_text(replace_in(MANUSCRIPT.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"The list of the checks is written into {MANUSCRIPT.relative_to(ROOT)}.")
    elif sys.argv[1:] == ["--table"]:
        print(render_table())
    elif sys.argv[1:] == ["--write-table"]:
        table = render_table()
        for document in DOCUMENTS_WITH_THE_TABLE:
            document.write_text(replace_table_in(document.read_text(encoding="utf-8"), table), encoding="utf-8")
            print(f"The table of the checks is written into {document.relative_to(ROOT)}.")
        FOR_THE_LANDING_PAGE.write_text(for_the_landing_page(), encoding="utf-8")
        print(f"The rows of the table are written into {FOR_THE_LANDING_PAGE.relative_to(ROOT)}.")
    elif sys.argv[1:]:
        sys.exit("usage: methods_of_the_checks_from_the_registry.py [--write | --table | --write-table]")
    else:
        print(render())
