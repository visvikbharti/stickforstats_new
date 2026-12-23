#!/usr/bin/env python
"""Section S1.5 of Additional file 1, written from the file that the benchmark stores.

    python paper/replication/s1_5_from_the_benchmark.py            # prints the part
    python paper/replication/s1_5_from_the_benchmark.py --write    # writes it into Additional file 1

paper/replication/benchmark_api.py measures the latency of five routes against a running server and stores one row
for each route and condition in paper/replication/benchmark_results.csv: the median, the percentiles, the hits of the
response cache, and the median of the paired differences from the standard condition with its bootstrap interval. This
script writes the table of the section and the sentences that read it from that file, and nothing by hand: run the
benchmark again, then this script. A test of the backend fails when the section is not what this script writes.
"""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from routes_that_ask_guardian import IN_THEIR_OWN_ANSWER  # noqa: E402  (the same words as section S1.1.4)
RESULTS = HERE / "benchmark_results.csv"
ADDITIONAL = HERE.parent / "bmc_bioinformatics" / "additional_file_1.md"
BEGINS = ("<!-- The table of the benchmark and its reading begin. They are written by paper/replication/s1_5_from_the_benchmark.py from "
          "paper/replication/benchmark_results.csv, and a test compares the two: run the benchmark, not an editor. -->")
ENDS = "<!-- The table of the benchmark and its reading end. -->"


def number(text, digits=2):
    return f"{float(text):.{digits}f}"


def render(rows=None):
    rows = list(csv.DictReader(RESULTS.open(newline="", encoding="utf-8"))) if rows is None else rows
    measured = sum(int(row["n"]) for row in rows)
    hits = sum(int(row["cache_hits"]) for row in rows)
    day = rows[0]["timestamp_utc"][:10]
    lines = [BEGINS,
             f"Across the run below, of {day} (UTC), cache hits were **{hits} of {measured:,} measured requests**: {rows[0]['iterations']} requests for each "
             f"route and condition, after {rows[0]['warmup']} that are not counted.",
             "",
             "| Endpoint | Condition | n | median (ms) | p95 | p99 | paired difference from standard (ms) | 95% CI |",
             "|---|---|---|---|---|---|---|---|"]
    for row in rows:
        paired = row["median_paired_delta_vs_standard_ms"]
        difference = number(paired) if paired else "-"
        interval = f"[{number(row['delta_ci95_lo_ms'])}, {number(row['delta_ci95_hi_ms'])}]" if paired else "-"
        lines.append(f"| {row['endpoint']} | {row['condition']} | {row['n']} | {number(row['median_ms'])} | {number(row['p95_ms'])} | {number(row['p99_ms'])} | "
                     f"{difference} | {interval} |")
    by = {(row["endpoint"], row["condition"]): row for row in rows}
    inside = sorted(float(row["median_paired_delta_vs_standard_ms"]) for row in rows if row["condition"] == "guardian")
    alone = by[("Guardian pre-flight (/api/guardian/check/)", "preflight")]
    against_r = by[("t-test (independent)", "validate")]
    slowest = max((row for row in rows if row["condition"] == "standard"), key=lambda row: float(row["median_ms"]))
    lines += ["",
              "Read the paired differences, not the absolute medians: the absolute latency of a development server of one process drifts between runs and "
              "with the position in the run, whereas the conditions are compared on identical data within one iteration.",
              "",
              'The condition "guardian" is a request with the option `check_assumptions`, and no request to Guardian. The 13 routes that compute a '
              "procedure of the registry and do not ask Guardian themselves are listed in section S1.1.4. " + IN_THEIR_OWN_ANSWER,
              "",
              f"What the table says. The paired difference between a request with the checks of the assumptions and one without is "
              f"{number(inside[0])} to {number(inside[-1])} ms over the {len(inside)} routes (the median of each; where its interval holds 0, "
              f"no difference was measured). The call to Guardian by itself, `/api/guardian/check/`, takes a median of "
              f"{number(alone['median_ms'])} ms, which a user who clicks through the interface will feel. The validation of a result against R, where a request "
              f"asks for it, adds {number(against_r['median_paired_delta_vs_standard_ms'])} ms to the t-test, because it starts R; it is not asked for by "
              f"default. The slowest of the four routes without any check is the one of the {slowest['endpoint'].split(' (')[0]}, with a median of "
              f"{number(slowest['median_ms'])} ms.",
              ENDS]
    return "\n".join(lines)


def main(argv):
    part = render()
    if "--write" not in argv:
        print(part)
        return 0
    text = ADDITIONAL.read_text(encoding="utf-8")
    start, end = text.index(BEGINS), text.index(ENDS) + len(ENDS)
    ADDITIONAL.write_text(text[:start] + part + text[end:], encoding="utf-8")
    print("The table of the benchmark and its reading are written into paper/bmc_bioinformatics/additional_file_1.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
