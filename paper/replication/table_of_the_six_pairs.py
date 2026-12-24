#!/usr/bin/env python3
"""
The table of the six pairs of Case Study 2, written from the stored summary of the four analyses.

    cd <repository root>
    python3 paper/replication/table_of_the_six_pairs.py            # prints the table
    python3 paper/replication/table_of_the_six_pairs.py --write    # writes it into the manuscript

The RNA-seq study (GSE271517) is analysed by four count models (A, B, C and D of the plan,
``paper/replication/case_study_4/ANALYSIS_PLAN_2026-12-14.md``). The table has a row for each of
their six pairs, and every number of it is read from
``paper/replication/case_study_4/outputs/count_models/summary.json``, which
``paper/replication/case_study_4_genomics.py`` computes from the stored results of every gene:

    Genes kept in both            the genes that both analyses kept after filtering
    Spearman's rho                of the log2 fold changes, over those genes
    Called by the first, the      the genes that each analysis calls at a false discovery rate of 5%,
    second                        counted among the genes kept in both
    Called by both                the genes that both call
    In the same direction         of these, the genes whose change has the same sign in both
    If the lists were unrelated   the number that both would call if their two lists were unrelated:
                                  the two counts, multiplied, and divided by the genes kept in both

The last column was not named in the plan before the results were seen; the note under the plan
says so, in its line of 15 December 2026.

Nothing in the table is typed. The manuscript holds it between two marker lines, and a test of the
backend (``backend/tests/test_manuscript_case_study_2.py``) fails when the manuscript's table is
not the one this script writes.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"
SUMMARY = ROOT / "paper" / "replication" / "case_study_4" / "outputs" / "count_models" / "summary.json"

NUMBER = 5
BEGINS = (f"<!-- Table {NUMBER} begins. It is written by paper/replication/table_of_the_six_pairs.py from "
          "paper/replication/case_study_4/outputs/count_models/summary.json, and a test compares the two: change the summary, not the table. -->")
ENDS = f"<!-- Table {NUMBER} ends. -->"

COLUMNS = ("Pair", "Genes kept in both", "Spearman's rho", "Called by the first", "Called by the second", "Called by both",
           "Of these, in the same direction", "Called by both if the lists were unrelated")
# What an engine and a design of the summary are called in the caption.
ENGINE = {"edger_ql": "edgeR", "limma_voom": "limma-voom", "deseq2": "DESeq2"}


def the_summary():
    return json.loads(SUMMARY.read_text(encoding="utf-8"))


def whole(number):
    """A whole number of a table. The journal's instructions say of tables: "Commas should not be used to indicate numerical values"."""
    return f"{number}"


def the_four(summary):
    """What the caption says of each analysis, from the summary: its engine, its design and its samples."""
    a, b, c, d = (summary["analyses"][letter] for letter in "ABCD")
    if [(row["engine"], row["design"]) for row in (a, b, c, d)] != [("edger_ql", "paired"), ("limma_voom", "random_block"),
                                                                    ("edger_ql", "independent"), ("deseq2", "paired")]:
        raise SystemExit("The four analyses of the summary are not those that the caption describes.")
    if (d["samples"], d["patients"]) != (a["samples"], a["patients"]) or c["samples"] != c["patients"] or b["samples"] != summary["data"]["samples"]:
        raise SystemExit("The samples of the four analyses are not those that the caption describes.")
    return (f"A: {ENGINE[a['engine']]}, paired, the {a['samples']} samples of the {a['patients']} patients with both tissues. "
            f"B: {ENGINE[b['engine']]} with the patient as a random block, all {b['samples']} samples. "
            f"C: {ENGINE[c['engine']]}, independent, one sample of each of the {c['patients']} patients with one tissue. "
            f"D: {ENGINE[d['engine']]}, paired, the samples of A.")


def rows(summary):
    agreement, called = summary["agreement_of_the_log2_fold_changes"], summary["genes_called_by_both_analyses_of_a_pair"]
    if list(agreement) != list(called):
        raise SystemExit("The summary does not give the same pairs for the fold changes and for the calls.")
    table = []
    for pair in agreement:
        kept, row = agreement[pair]["genes_kept_in_both"], called[pair]
        unrelated = row["called_by_the_first"] * row["called_by_the_second"] / kept
        if round(unrelated, 1) != row["expected_in_both_if_unrelated"]:
            raise SystemExit(f"{pair}: the number for two unrelated lists is not the product of the two counts over the genes kept in both.")
        table.append((pair, whole(kept), f"{agreement[pair]['spearman_rho']:.3f}", whole(row["called_by_the_first"]),
                      whole(row["called_by_the_second"]), whole(row["called_in_both"]), whole(row["in_the_same_direction"]),
                      f"{row['expected_in_both_if_unrelated']:.1f}"))
    return table


def render(summary=None):
    summary = the_summary() if summary is None else summary
    percent = f"{100 * summary['alpha']:g}%"
    caption = (f"**Table {NUMBER}. Case Study 2: how far the four analyses agree, pair by pair.** For each pair of the four analyses of metastasis "
               f"against primary tumour (GSE271517 [42]), over the genes kept in both: Spearman's rho of the log2 fold changes, the genes that each "
               f"analysis calls at a false discovery rate of {percent}, the genes that both call, and how many of these change in the same direction "
               f"in both. {the_four(summary)} The last column is the number of genes that both analyses would call if their two lists were "
               "unrelated: the genes called by the first, multiplied by the genes called by the second, and divided by the genes kept in both. "
               "It was not named in the plan before the results were seen.")
    lines = [BEGINS, caption, "", "| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(row) + " |" for row in rows(summary)]
    lines.append(ENDS)
    return "\n".join(lines)


def replace_in(text, table):
    """The manuscript's text with the table between the two marker lines replaced."""
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise SystemExit(f"The manuscript does not hold the two marker lines of Table {NUMBER} once each, in their order.")
    return text[:text.index(BEGINS)] + table + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        MANUSCRIPT.write_text(replace_in(MANUSCRIPT.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"Table {NUMBER} is written into {MANUSCRIPT.relative_to(ROOT)}.")
    elif sys.argv[1:]:
        sys.exit("usage: table_of_the_six_pairs.py [--write]")
    else:
        print(render())
