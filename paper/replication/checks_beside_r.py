#!/usr/bin/env python
"""Every check that Guardian computes from the values, on one small dataset for each procedure, beside base R.

    DJANGO_SETTINGS_MODULE=stickforstats.settings DJANGO_DEBUG=True \
      .venv-django/bin/python paper/replication/checks_beside_r.py            # prints Guardian's side as a table
      ...                                                         --write    # and stores it (checks_beside_r_guardian.tsv)
      ...                                                         --compare  # sets the stored output of R beside it

For each of the 18 procedures of the registry one request is put to Guardian (GuardianCore.decide, the function
that the check route and the engine call), with the unit of analysis declared so that the checks on the values are
made. Each check of the answer that is computed from the values is one line: the procedure, the data, the check,
the test that made it, its statistic and its p-value. paper/replication/r/checks_beside_r.R computes the same
quantity in base R 4.4.1 for each line, a check that base R has no function for from its definition, and writes
paper/replication/r/checks_beside_r.out.tsv. --compare prints the two side by side and returns 1 when a line
differs in the sixth significant digit or one side lacks a line. A line of R that is marked as a difference of
method is printed and not counted: the Kolmogorov-Smirnov p-value where centred values are tied.

The data: R's own datasets as R wrote them (paper/replication/data/r_datasets/: mtcars, ToothGrowth, PlantGrowth,
sleep), the 40 scores of Case Study 1 (data/crispr_topsis_scores.json, written out as
data/case_study_1_scores.csv for R to read), and one table of counts typed here and in the R script.
The Anderson-Darling statistic, which Guardian computes in place of Shapiro-Wilk above 5,000 values, is left out:
no dataset here is that large.
"""
import csv
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
STORED = HERE / "checks_beside_r_guardian.tsv"
OF_R = HERE / "r" / "checks_beside_r.out.tsv"
SCORES = DATA / "case_study_1_scores.csv"
#: The table of counts of the chi-square request: typed, and the same in the R script.
TABLE = [[12, 5, 7], [9, 14, 6]]
#: The checks of an answer that are not computed from the values: what is declared, and the shape of a table.
NOT_FROM_THE_VALUES = ("unit_independence", "row_independence", "independence", "matching_complete", "outcome_type", "table_is_2x2")
sys.path.insert(0, str(HERE.parent.parent / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")


def rows(name):
    with (DATA / "r_datasets" / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def scores():
    """The 40 scores of Case Study 1, one row for each variant and one column for each modality."""
    records = json.loads((DATA / "crispr_topsis_scores.json").read_text(encoding="utf-8"))
    variants = list(dict.fromkeys(r["variant_id"] for r in records))
    modalities = list(dict.fromkeys(r["modality"] for r in records))
    score = {(r["variant_id"], r["modality"]): float(r["topsis_score"]) for r in records}
    text = "variant," + ",".join(modalities) + "\n" + "".join(
        variant + "," + ",".join(repr(score[variant, m]) for m in modalities) + "\n" for variant in variants)
    if not SCORES.exists() or SCORES.read_text(encoding="utf-8") != text:
        SCORES.write_text(text, encoding="utf-8")
    return [[score[variant, m] for variant in variants] for m in modalities]


def requests():
    mtcars, tooth, plant, sleep = rows("mtcars"), rows("ToothGrowth"), rows("PlantGrowth"), rows("sleep")
    mpg, wt, hp = ([float(r[name]) for r in mtcars] for name in ("mpg", "wt", "hp"))
    oj = [float(r["len"]) for r in tooth if r["supp"] == "OJ"]
    vc = [float(r["len"]) for r in tooth if r["supp"] == "VC"]
    plants = [[float(r["weight"]) for r in plant if r["group"] == level] for level in ("ctrl", "trt1", "trt2")]
    first = [float(r["extra"]) for r in sleep if r["group"] == "1"]
    second = [float(r["extra"]) for r in sleep if r["group"] == "2"]
    blocks = scores()
    independent = dict(declared_independent=True, outcome_type="continuous")
    matched = dict(matched=True, outcome_type="continuous")
    return [
        ("welch_t", "ToothGrowth: len, OJ and VC", [oj, vc], "welch_t", independent),
        ("independent_t", "ToothGrowth: len, OJ and VC", [oj, vc], "independent_t", independent),
        ("mann_whitney_u", "ToothGrowth: len, OJ and VC", [oj, vc], "mann_whitney_u", dict(declared_independent=True)),
        ("paired_t", "sleep: extra, group 1 and group 2", [first, second], "paired_t", matched),
        ("wilcoxon_signed_rank", "sleep: extra, group 1 and group 2", [first, second], "wilcoxon_signed_rank", dict(matched=True)),
        ("sign_test", "sleep: extra, group 1 and group 2", [first, second], "sign_test", dict(matched=True)),
        ("one_sample_t", "mtcars: mpg", [mpg], "one_sample_t", independent),
        ("welch_anova", "PlantGrowth: weight by group", plants, "welch_anova", independent),
        ("one_way_anova", "PlantGrowth: weight by group", plants, "one_way_anova", independent),
        ("kruskal_wallis", "PlantGrowth: weight by group", plants, "kruskal_wallis", dict(declared_independent=True)),
        ("friedman", "Case Study 1: 10 variants, 4 modalities", blocks, "friedman", dict(matched=True)),
        ("repeated_measures_anova", "Case Study 1: 10 variants, 4 modalities", blocks, "repeated_measures_anova", matched),
        ("pearson", "mtcars: mpg and wt", [mpg, wt], "pearson", independent),
        ("pearson (columns in the other order)", "mtcars: wt and mpg", [wt, mpg], "pearson", independent),
        ("spearman", "mtcars: mpg and wt", [mpg, wt], "spearman", dict(declared_independent=True)),
        ("kendall", "mtcars: mpg and wt", [mpg, wt], "kendall", dict(declared_independent=True)),
        ("chi_square_independence", "a typed table of counts, 2 x 3", {"observed": TABLE}, "chi_square_independence", dict(declared_independent=True)),
        ("fisher_exact", "a typed table of counts, 2 x 2", {"observed": [row[:2] for row in TABLE]}, "fisher_exact", dict(declared_independent=True)),
        ("linear_regression", "mtcars: mpg ~ wt, rows declared sequential", [mpg, wt], "linear_regression", dict(independent, sequential=True)),
        ("linear_regression (two predictors)", "mtcars: mpg ~ wt + hp, rows declared sequential", [mpg, wt, hp], "linear_regression",
         dict(independent, sequential=True)),
    ]


def number(value):
    return "-" if value is None else format(float(value), ".10g")


def guardian_side():
    import django
    django.setup()
    from core.guardian.guardian_core import GuardianCore

    guardian = GuardianCore()
    lines = []
    for label, data_named, data, test_type, declared in requests():
        decision, _context, _note = guardian.decide(data, test_type, 0.05, **declared)
        computed = 0
        for outcome in decision.trace[-1].outcomes:
            if outcome.assumption in NOT_FROM_THE_VALUES or outcome.diagnostic in (None, "", "no diagnostic"):
                continue
            if outcome.statistic is None and outcome.p_value is None:
                lines.append((label, data_named, outcome.assumption, str(outcome.diagnostic), outcome.status.value, "-", "-"))
                continue
            computed += 1
            lines.append((label, data_named, outcome.assumption, str(outcome.diagnostic), outcome.status.value,
                          number(outcome.statistic), number(outcome.p_value)))
        if not computed and not any(line[0] == label for line in lines):
            lines.append((label, data_named, "(no check is computed from the values)", "-", "-", "-", "-"))
    return lines


HEAD = ("procedure", "data", "check", "computed by", "outcome", "statistic", "p")


def as_text(lines):
    return "\n".join("\t".join(line) for line in [HEAD] + list(lines)) + "\n"


def compare(lines):
    """Guardian's lines beside R's. Returns the number of lines that differ."""
    of_r = {}
    with OF_R.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["procedure"].startswith("#"):
                continue
            of_r[row["procedure"], row["check"]] = (row["statistic"], row["p"], row.get("how", ""))
    differ, seen = 0, set()
    print("| Procedure | Check | Computed by | Guardian: statistic | R: statistic | Guardian: *p* | R: *p* | Agree |")
    print("|---|---|---|---|---|---|---|---|")
    for label, _data, check, by, _status, statistic, p in lines:
        if by in ("-", "none"):       # no check, or an assumption that Guardian has no check for
            continue
        seen.add((label, check))
        r_statistic, r_p, _how = of_r.get((label, check), ("missing", "missing", ""))

        def same(ours, theirs):
            if ours == "-" or theirs == "-":
                return ours == theirs
            try:
                a, b = float(ours), float(theirs)
            except ValueError:
                return False
            return abs(a - b) <= 5e-6 * max(abs(a), abs(b), 1e-300)
        agree = same(statistic, r_statistic) and same(p, r_p)
        differ += 0 if agree else 1
        print(f"| {label} | {check} | {by} | {statistic} | {r_statistic} | {p} | {r_p} | {'yes' if agree else 'NO'} |")
    method = 0
    for key in sorted(set(of_r) - seen):
        if key[1].endswith("[a difference of method]"):
            method += 1
            print(f"| {key[0]} | {key[1]} | {of_r[key][2]} | | {of_r[key][0]} | | {of_r[key][1]} | another method |")
            continue
        differ += 1
        print(f"| {key[0]} | {key[1]} | only R has this line | | | | | NO |")
    print(f"\n{len(seen)} checks set beside R; {differ} differ; {method} more line(s) of R show a difference of method.")
    return differ


def main(argv):
    lines = guardian_side()
    if "--write" in argv:
        STORED.write_text(as_text(lines), encoding="utf-8")
        print(f"Guardian's side is written into {STORED.relative_to(HERE.parent.parent)} ({len(lines)} lines).")
    if "--compare" in argv:
        return 1 if compare(lines) else 0
    if "--write" not in argv:
        sys.stdout.write(as_text(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
