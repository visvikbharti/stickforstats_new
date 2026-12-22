#!/usr/bin/env python
"""Section S1.3 of Additional file 1: what Guardian answers for three datasets of R, written from its answers.

    DJANGO_SETTINGS_MODULE=stickforstats.settings DJANGO_DEBUG=True \
      .venv-django/bin/python paper/replication/s1_3_guardian_on_three_r_datasets.py            # prints the section
      ...                                                                          --write    # writes it into Additional file 1

The three datasets (mtcars, ToothGrowth, PlantGrowth) were written by R 4.4.1 with write.csv and are kept under
paper/replication/data/r_datasets/; the section gives the SHA-256 of each file. Each is put to GuardianCore.check with the
request of its test and with nothing declared of the unit of analysis. The section is the answers: the status, the test that
Guardian assessed, every check of the record with its outcome, its statistic and its p-value, and the sentence of every
finding, word for word. The reference statistics beside them are computed here with SciPy. Nothing is typed by hand, and a
test of the backend fails when the section is not what this script writes.
"""
import csv
import hashlib
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "r_datasets"
ADDITIONAL = HERE.parent / "bmc_bioinformatics" / "additional_file_1.md"
BEGINS = ("<!-- Section S1.3 begins. It is written by paper/replication/s1_3_guardian_on_three_r_datasets.py from the answers of Guardian, and a test "
          "compares the two: change the code or the data, not the section. -->")
ENDS = "<!-- Section S1.3 ends. -->"
sys.path.insert(0, str(HERE.parent.parent / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")


def columns(name):
    with (DATA / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def four(value):
    """A p-value or a statistic as the section prints it."""
    if value is None:
        return "-"
    value = float(value)
    return f"{value:.4f}" if abs(value) >= 0.0001 else f"{value:.2e}"


def answered(guardian, title, heading, described, reference, data, test_type):
    report = guardian.check(data=data, test_type=test_type)
    statistic = {v.assumption: v.statistic for v in report.violations}
    statistic.update({entry["assumption"]: entry.get("statistic") for entry in report.information})
    lines = [f"### {heading}", "", described, reference, "",
             f"`GuardianCore.check(data=..., test_type=\"{test_type}\")`, with nothing declared, answers:", "",
             "| Assumption | Outcome | Check | Statistic | *p* |", "|---|---|---|---|---|"]
    for entry in report.audit_trail:
        lines.append(f"| `{entry.assumption}` | {str(entry.result).replace('_', ' ')}"
                     + (f" ({entry.severity})" if str(entry.severity) not in ("none", "None") else "")
                     + f" | {entry.test_performed} | {four(statistic.get(entry.assumption))} | {four(entry.p_value)} |")
    score = "none is given" if report.confidence_score is None else f"{report.confidence_score:.3f}"
    lines += ["",
              f"* The result reads **{report.status}**; the test assessed is `{report.procedure}`; the requested test "
              f"{'runs' if report.can_proceed else 'does not run'}; the score: {score}.",
              "* Not assessed: " + ("; ".join(f"`{entry['assumption']}`" for entry in report.not_evaluable) if report.not_evaluable else "nothing") + "."]
    lines += [f"* Said of what was not assessed, word for word: \"{entry['message']}\"" for entry in report.not_evaluable]
    lines += [f"* For information ({entry['test_name']}), word for word: \"{entry['message']}\"" for entry in report.information]
    for violation in report.violations:
        lines.append(f"* Finding ({violation.severity}), word for word: \"{violation.message}\"")
    if not report.violations:
        lines.append("* No finding.")
    lines.append("")
    summary = (title, test_type, report.status, ", ".join(f"{v.assumption} ({v.severity})" for v in report.violations) or "none",
               ", ".join(entry["assumption"] for entry in report.not_evaluable) or "nothing", "yes" if report.can_proceed else "no")
    return lines, summary


def render():
    import django
    django.setup()
    import numpy as np
    from scipy import stats
    from core.guardian.guardian_core import GuardianCore

    guardian = GuardianCore()
    lines = [BEGINS,
             "Three datasets of R's `datasets` package were written by R 4.4.1 with `write.csv`, so that they come from R itself and are not typed, and are kept under",
             "`paper/replication/data/r_datasets/`. Each is put to Guardian of version 1.3.0 (`GuardianCore.check`) with the request of its test. SHA-256 of the files:",
             "", "| Dataset | *n* rows | SHA-256 of the file | bytes |", "|---|---|---|---|"]
    rows = {}
    for name in ("mtcars", "ToothGrowth", "PlantGrowth"):
        raw = (DATA / f"{name}.csv").read_bytes()
        rows[name] = columns(name)
        lines.append(f"| `{name}` | {len(rows[name])} | `{hashlib.sha256(raw).hexdigest()}` | {len(raw)} |")
    lines += ["",
              "Nothing is declared of the unit of analysis in any of the three requests. Guardian therefore does not assess it, names it among what was not assessed,",
              "and gives no score: the unit is declared, not tested (Implementation, \"What the user declares\").", ""]
    summaries = []

    wt = np.array([float(row["wt"]) for row in rows["mtcars"]])
    mpg = np.array([float(row["mpg"]) for row in rows["mtcars"]])
    fit = stats.linregress(wt, mpg)
    part, summary = answered(guardian, "`mtcars`", "S1.3.1 `mtcars`: regression, `mpg ~ wt`",
                             f"*n* = {len(wt)}. `wt`: mean {wt.mean():.6f}, SD {wt.std(ddof=1):.6f}. `mpg`: mean {mpg.mean():.6f}, SD {mpg.std(ddof=1):.6f}.",
                             f"Reference fit (SciPy `linregress`): slope {fit.slope:.10f}, intercept {fit.intercept:.10f}, *R*^2^ = {fit.rvalue ** 2:.10f}, "
                             f"*p* = {fit.pvalue:.6e}.",
                             {"wt": wt.tolist(), "mpg": mpg.tolist()}, "regression")
    lines += part
    summaries.append(summary)

    oj = [float(row["len"]) for row in rows["ToothGrowth"] if row["supp"] == "OJ"]
    vc = [float(row["len"]) for row in rows["ToothGrowth"] if row["supp"] == "VC"]
    welch, student = stats.ttest_ind(oj, vc, equal_var=False), stats.ttest_ind(oj, vc, equal_var=True)
    part, summary = answered(guardian, "`ToothGrowth`", "S1.3.2 `ToothGrowth`: two-sample *t*-test, `len ~ supp`",
                             f"OJ: *n* = {len(oj)}, mean {np.mean(oj):.6f}, SD {np.std(oj, ddof=1):.6f}. VC: *n* = {len(vc)}, mean {np.mean(vc):.6f}, "
                             f"SD {np.std(vc, ddof=1):.6f}.",
                             f"Reference tests (SciPy `ttest_ind`): Welch's *t* = {welch.statistic:.10f}, *p* = {welch.pvalue:.10f}; Student's *t* = "
                             f"{student.statistic:.10f}, *p* = {student.pvalue:.10f}.",
                             {"OJ": oj, "VC": vc}, "t_test")
    lines += part
    summaries.append(summary)

    groups = {level: [float(row["weight"]) for row in rows["PlantGrowth"] if row["group"] == level] for level in ("ctrl", "trt1", "trt2")}
    anova = stats.f_oneway(*groups.values())
    part, summary = answered(guardian, "`PlantGrowth`", "S1.3.3 `PlantGrowth`: one-way ANOVA, `weight ~ group`",
                             " ".join(f"{level}: *n* = {len(values)}, mean {np.mean(values):.6f}, SD {np.std(values, ddof=1):.6f}." for level, values in groups.items()),
                             f"Reference test (SciPy `f_oneway`, equal variances): *F* = {anova.statistic:.10f}, *p* = {anova.pvalue:.10f}.",
                             groups, "anova")
    lines += part
    summaries.append(summary)

    lines += ["### S1.3.4 Summary", "",
              "| Dataset | Request | The result reads | Findings | Not assessed | The requested test runs |", "|---|---|---|---|---|---|"]
    lines += [f"| {title} | `{request}` | {status} | {findings} | {missing} | {runs} |" for title, request, status, findings, missing, runs in summaries]
    lines += ["", ENDS]
    return "\n".join(lines)


def main(argv):
    section = render()
    if "--write" not in argv:
        print(section)
        return 0
    text = ADDITIONAL.read_text(encoding="utf-8")
    start, end = text.index(BEGINS), text.index(ENDS) + len(ENDS)
    ADDITIONAL.write_text(text[:start] + section + text[end:], encoding="utf-8")
    print("Section S1.3 is written into paper/bmc_bioinformatics/additional_file_1.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
