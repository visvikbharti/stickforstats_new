# Case Study 4 — Real RNA-seq with Guardian

## The four count-model analyses (December 2026)

The study is now analysed by count models, as the plan in
`ANALYSIS_PLAN_2026-12-14.md` fixes it: four analyses of metastasis against
primary tumour, written down and committed before any of them was run. The
replication script is `../case_study_4_genomics.py`; its results are in
`outputs/count_models/` (for each analysis the results of every gene, the
diagnostics, the versions, and the script that was run) with the reported
numbers in `outputs/count_models/summary.json`.

The four analyses were run twice, and the note of 15 December 2026 under the
plan says why. `outputs/count_models/` holds the run of the article, made in
the image of the site with the environment of `environment.yml`.
`outputs/count_models_first_run/` holds the first run, made with the packages
of the machine on which it was run, and kept as it was. Additional file 1 sets
the two side by side in one table, written by `../table_of_the_two_runs.py`.

`environment.yml` is the environment of the count models for conda: R 4.4.1,
edgeR 4.4.0, limma 3.62.0 and DESeq2 1.46.0. Beside it,
`environment.linux-64.lock` names every package of the solved environment with
its build, and the image of the site is made from that lock. The four analyses
were first run with R 4.4.1, edgeR 4.2.2, limma 3.60.6 and DESeq2 1.44.0. On 15
December 2026 the conda channels had no build of the three packages in those
versions, so the analyses are run again in this environment; the note of that
day under the plan says so, and it was committed before the environment was
made.

Everything below this section describes the per-gene analysis of May 2026,
which that plan retires. Its files are kept as they were, but for the script
that made its calls (`code/phase_d_guardian_analysis.py`): it needs the
per-gene service of version 1.2.0 and is in the archive of that version (git
tag `v1.2.0`, DOI 10.5281/zenodo.21797621). One of the files is still read:
`outputs/D_guardian_vs_naive.csv`, for the count of old calls that keep their
call.

## The per-gene analysis of May 2026

This directory contains all artifacts for Case Study 4 of the StickForStats
PLOS Comp Bio manuscript: a real-data demonstration of the genomics
differential-expression module with the Guardian assumption-checking pipeline,
running on a published GEO dataset.

The case study exists to address the most likely PLOS Comp Bio reviewer
objection of the existing manuscript ("is this really *computational
biology*?"). Case Studies 1-3 use a CRISPR scoring tool, a wine dataset, and a
1990s clinical-trial meta-analysis. Case Study 4 fills the gap with a real
high-throughput biology workflow: per-gene differential expression on a public
RNA-seq dataset, where Guardian's per-gene assumption checks lead to the
cascade of some genes from a parametric to a nonparametric test.

## Layout

```
case_study_4/
├── README.md                                          ← this file
├── PLAN_2026-05-07_case-study-4-rnaseq-guardian.md    ← the plan + anti-fabrication charter
├── TODO_2026-05-07_case-study-4-rnaseq-guardian.md    ← checkbox tracker (status of every checkpoint)
├── AUDIT_LOG_2026-05-07_case-study-4-rnaseq-guardian.md  ← append-only checkpoint evidence log
├── evidence/        ← raw API responses (NCBI eutils XML/JSON, CrossRef records, etc.)
├── data/            ← downloaded count matrix, sample sheet, derived intermediate files
├── code/            ← analysis scripts (case_study_4_genomics.py, helpers, plot generators)
└── outputs/         ← final tables (CSV), figures (PNG), summary text the manuscript cites
```

## How to read these files

Start with **PLAN** for the full plan and the anti-fabrication charter. Open
**TODO** to see what's done, what's in progress, and what's blocking. Open
**AUDIT_LOG** for the timestamped evidence trail at each checkpoint.

## How to verify nothing is fabricated

Every external claim (paper title, GEO ID, PMID, sample count, original-paper
test, named gene) must trace to either:

- a file in `evidence/` (raw API response or downloaded paper fragment), OR
- a script run in `code/` whose stdout you can re-run yourself.

If a claim in the manuscript section cannot be traced to one of those, it
should be removed or fixed.

## Scope discipline

This directory is dedicated to Case Study 4. It does **not** contain general
StickForStats files or supersede anything in `paper/replication/` proper. The
final replication script that gets cited from the manuscript will live at
`paper/replication/case_study_4_genomics.py` (one level up) and import data
from this `case_study_4/data/` directory.
