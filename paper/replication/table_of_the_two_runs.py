#!/usr/bin/env python3
"""
The first run and the run of the article: one small table for Additional file 1, written from the
two stored summaries of the four analyses of the RNA-seq study (GSE271517).

    cd <repository root>
    python3 paper/replication/table_of_the_two_runs.py            # prints the part
    python3 paper/replication/table_of_the_two_runs.py --write    # writes it into Additional file 1

The four analyses of the plan (``paper/replication/case_study_4/ANALYSIS_PLAN_2026-12-14.md``) were
run twice, and the note of 15 December 2026 under the plan says why: the conda channels hold no
build of the versions of the three packages with which they were first run, so they were run
again, unchanged in every other respect, with the builds that the channels hold.

    the first run             case_study_4/outputs/count_models_first_run/summary.json
    the run of the article    case_study_4/outputs/count_models/summary.json

Both summaries are computed by ``paper/replication/case_study_4_genomics.py`` from the stored
results of every gene. For each of the four analyses the table gives the genes kept and the genes
called in both runs and, for the two analyses in which the article follows the calls of version
1.2.0, how many of those calls keep their call. The versions of R and of the packages are read
from the summaries too.

Nothing in the table is typed. Additional file 1 holds the part between two marker lines, and a
test of the backend (``backend/tests/test_the_two_runs_of_the_four_analyses.py``) fails when the
part is not the one this script writes.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDITIONAL_FILE = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
STUDY = ROOT / "paper" / "replication" / "case_study_4"
FIRST = STUDY / "outputs" / "count_models_first_run" / "summary.json"
ARTICLE = STUDY / "outputs" / "count_models" / "summary.json"

BEGINS = ("<!-- The table of the two runs begins. It is written by paper/replication/table_of_the_two_runs.py from the two stored summaries "
          "of the four analyses, and a test compares the two: change the summaries, not the table. -->")
ENDS = "<!-- The table of the two runs ends. -->"
THE_OLD_CALLS = "the test chosen for each gene"            # the calls of the per-gene analysis of version 1.2.0, as the summary names them
IN_WORDS = {("edger_ql", "paired"): "edgeR, paired", ("limma_voom", "random_block"): "limma-voom, patient as a random block",
            ("edger_ql", "independent"): "edgeR, independent", ("deseq2", "paired"): "DESeq2, paired"}


def the_summaries():
    return json.loads(FIRST.read_text(encoding="utf-8")), json.loads(ARTICLE.read_text(encoding="utf-8"))


def whole(number):
    """A whole number of a table. The journal's instructions say of tables: "Commas should not be used to indicate numerical values"."""
    return f"{number}"


def versions_of(summary):
    """R and the three packages of a run, as its four analyses name them: {name: version}. Refuses a run whose analyses differ."""
    found = {}
    for letter, analysis in summary["analyses"].items():
        for line in analysis["versions"][1:]:
            name, version = ("R", line.split()[2]) if line.startswith("R version ") else line.split()[:2]
            if found.setdefault(name, version) != version:
                raise SystemExit(f"The analyses of one run name two versions of {name}: {found[name]} and {version}.")
    if sorted(found) != ["DESeq2", "R", "edgeR", "limma"]:
        raise SystemExit(f"The analyses of a run name the versions of {sorted(found)}, not of R and the three packages.")
    return found


def in_a_sentence(versions):
    return f"R {versions['R']}, edgeR {versions['edgeR']}, limma {versions['limma']} and DESeq2 {versions['DESeq2']}"


def rows(first, article):
    if list(first["analyses"]) != list(article["analyses"]) or first["data"] != article["data"]:
        raise SystemExit("The two summaries do not hold the same analyses of the same data.")
    old = (first["calls_of_the_old_per_gene_tests"][THE_OLD_CALLS], article["calls_of_the_old_per_gene_tests"][THE_OLD_CALLS])
    if old[0]["calls"] != old[1]["calls"]:
        raise SystemExit("The two summaries do not count the same calls of version 1.2.0.")
    table = []
    for letter in first["analyses"]:
        one, two = first["analyses"][letter], article["analyses"][letter]
        same = ("engine", "design", "samples", "patients", "genes_read")
        if [one[key] for key in same] != [two[key] for key in same]:
            raise SystemExit(f"Analysis {letter} is not the same analysis in the two runs.")
        keep = [whole(run[letter]["keep_their_call"]) if letter in run else "" for run in old]
        table.append((f"{letter} ({IN_WORDS[one['engine'], one['design']]}; {one['samples']} samples)",
                      whole(one["genes_kept"]), whole(two["genes_kept"]), whole(one["genes_called"]), whole(two["genes_called"]), *keep))
    return table, old[0]["calls"]


def render(first=None, article=None):
    if first is None or article is None:
        first, article = the_summaries()
    table, calls = rows(first, article)
    then, now = versions_of(first), versions_of(article)
    if then == now:
        raise SystemExit("The two runs name the same versions: they are not two runs in two environments.")
    lines = [BEGINS,
             f"**Table S1. The first run and the run of the article.** The four analyses of Case Study 2 were run twice, with the same samples, "
             f"designs, filter and false discovery rate. The first run used {in_a_sentence(then)}. The conda channels hold no build of those versions "
             f"of the three packages, so the analyses were run again with the builds that the channels hold: {in_a_sentence(now)}. That was decided "
             "and written under the plan before the second run was made. The numbers of the article are those of the second run; the results of "
             "both runs are in the replication package.",
             "",
             f"| Analysis | Genes kept, first run | Genes kept, run of the article | Genes called, first run | Genes called, run of the article | "
             f"Of the {whole(calls)} calls of version 1.2.0, keep their call: first run | The same: run of the article |",
             "|---|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(row) + " |" for row in table]
    lines += ["", "The calls of version 1.2.0 are followed in analyses A and B, as in the article; the other two cells are empty.", ENDS]
    return "\n".join(lines)


def replace_in(text, part):
    if text.count(BEGINS) != 1 or text.count(ENDS) != 1 or text.index(BEGINS) > text.index(ENDS):
        raise SystemExit("Additional file 1 does not hold the two marker lines of the table of the two runs once each, in their order.")
    return text[:text.index(BEGINS)] + part + text[text.index(ENDS) + len(ENDS):]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        ADDITIONAL_FILE.write_text(replace_in(ADDITIONAL_FILE.read_text(encoding="utf-8"), render()), encoding="utf-8")
        print(f"The table of the two runs is written into {ADDITIONAL_FILE.relative_to(ROOT)}.")
    elif sys.argv[1:]:
        sys.exit("usage: table_of_the_two_runs.py [--write]")
    else:
        print(render())
