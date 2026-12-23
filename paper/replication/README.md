# The replication package of the article

The scripts that make the numbers, the tables and the transcripts of the article on StickForStats 1.3.0 and of its Additional file 1,
the data that they read, and what they store. Every script is run from the root of the repository. A script that writes a table or a
section prints it; with `--write` it writes it into the text, and a test of the backend fails when the text is not what the script writes.

## What each script makes, what it needs, and how long it took

The times are those of one run of each script on 24 December 2026 (macOS on arm64; the R scripts in the Docker image of the worker that
runs count models, under emulation). "Server environment" is the Python environment of the backend (`backend/requirements.txt`), here
`.venv-django`, with these variables set, and no running server:

    export DJANGO_SETTINGS_MODULE=stickforstats.settings DJANGO_DEBUG=True SECRET_KEY=any-value-for-a-local-run

| Script | What it makes | Run with | Time |
|---|---|---|---|
| `table_1_from_the_registry.py` | Table 1 of the article | `.venv-django/bin/python`, server environment | 2 s |
| `table_2_from_the_registry.py` | Table 2 of the article | `.venv-django/bin/python`, server environment | 1 s |
| `methods_of_the_checks_from_the_registry.py` | the list of the 12 kinds of check with their methods, in the article, in the README of the repository and on the landing page | `.venv-django/bin/python`, server environment | 1 s |
| `s1_1_from_the_registry.py` | section S1.1 of Additional file 1: the procedures, their checks and the 21 diagnostics | `.venv-django/bin/python`, server environment | 1 s |
| `routes_that_ask_guardian.py` | section S1.1.4 of Additional file 1: the routes that ask Guardian | `python3` | under 1 s |
| `s1_3_guardian_on_three_r_datasets.py` | section S1.3 of Additional file 1: Guardian's answers for `mtcars`, `ToothGrowth` and `PlantGrowth` (`data/r_datasets/`) | `.venv-django/bin/python`, server environment | 3 s |
| `checks_beside_r.py` | the comparison of every check that Guardian computes from the values with base R (the two sentences under "Validation methodology"); it reads `r/checks_beside_r.out.tsv` and stores `checks_beside_r_guardian.tsv` | `.venv-django/bin/python`, server environment | 2 s |
| `reference_agreement.py` | Table 3 of the article: the agreement of eleven statistics with SciPy and statsmodels, in significant digits; `--store` writes this system into `reference_agreement_measured.json` | `.venv-django/bin/python`, server environment | 8 s |
| `guardian_validator_evidence.py` | the paragraph "Guardian evaluation" of the article: the three constructed scenarios, ten seeds, the inputs that are refused, the time for 10^6 values, and the check of similar shapes in small samples | `.venv-django/bin/python`, server environment | 35 s |
| `guardian_tests_counted.py` | the count of Guardian's tests in the article and in section S1.4 of Additional file 1 | `.venv-django/bin/python`, server environment | under 1 s |
| `case_study_1_crispr.py` | Case Study 1: the scores of `data/crispr_topsis_scores.json` put to Guardian with and without the unit of analysis | `.venv-django/bin/python`, server environment | 6 s |
| `case_study_4_genomics.py` | Case Study 2: every number of the RNA-seq study, held to the stored results (see below for `--run`) | `python3` | 1 s |
| `table_of_the_six_pairs.py` | Table 5 of the article: the six pairs of the four count-model analyses | `python3` | under 1 s |
| `table_of_the_two_runs.py` | the table of the two runs in Additional file 1 | `python3` | under 1 s |
| `s1_5_from_the_benchmark.py` | section S1.5 of Additional file 1, from `benchmark_results.csv` | `python3` | under 1 s |
| `other_software/chi_square_of_a_2_by_2_table.py` | what SciPy and the route of StickForStats answer for one 2 x 2 table | `.venv-django/bin/python`, server environment | 4 s |

    .venv-django/bin/python paper/replication/table_1_from_the_registry.py
    python3 paper/replication/case_study_4_genomics.py

The R scripts need R 4.4.1; the last of them also needs edgeR, DESeq2 and limma, which the image of the worker holds
(`docker-compose.local.count-models.yml` builds it):

| Script | What it makes | Time |
|---|---|---|
| `r/checks_beside_r.R` | the values of base R for the comparison of the checks; its output is stored as `r/checks_beside_r.out.tsv` | 2 s |
| `r/mtcars_regression_checks.R` | the checks of the regression of `mpg` on `wt` in R; its output is stored as `r/mtcars_regression_checks.out.txt` | 1 s |
| `other_software/t_test_default.R` | what R's `t.test` runs when nothing is said of the variances | 1 s |
| `other_software/wilcox_test_with_ties.R` | what R's `wilcox.test` gives for two samples with ties | 1 s |
| `other_software/chi_square_of_a_2_by_2_table.R` | what R's `chisq.test` gives for one 2 x 2 table | under 1 s |
| `other_software/a_design_that_cannot_be_estimated.R` | what edgeR, DESeq2 and limma answer to a design that cannot be estimated (needs the three packages) | 10 s |

    Rscript paper/replication/r/mtcars_regression_checks.R
    cd paper/replication && Rscript r/checks_beside_r.R > r/checks_beside_r.out.tsv

`other_software/jmv_t_test_default.R` needs the R package jmv in a library of its own (`other_software/README.md` says how); what it
printed is in `other_software/what_they_printed.txt`.

Five scripts need a running server (`docker-compose.local.yml` starts one on this machine):

| Script | What it makes | Needs |
|---|---|---|
| `benchmark_api.py` | the latencies of section S1.5 of Additional file 1; it stores `benchmark_results.csv` | the address of the server; the response cache must be off, and the script says so if it is not |
| `python_client/scope_of_the_client.py` | part S1.2.4 of Additional file 1: which calls of the Python client run | the address of the server, and an environment with the client (`python_client/README.md`) |
| `python_client/the_typed_summary.py` | part S1.2.4: what the typed call of the client shows of Guardian's answer | the same |
| `python_client/the_unit_of_case_study_1.py` | part S1.2.5: the unit of analysis of Case Study 1, given through the API | the same |
| `case_study_4/worked_example.py` | the worked example of the genomics route (part S1.6 of Additional file 1 and `docs/WORKED_EXAMPLE_RNA_SEQ.md`): from the two files of GSE271517 to the exported script | the address of a server whose worker runs count models; where `Rscript` is on the machine it runs the exported script too, and compares its results with the job's only if edgeR and limma have the versions of the job |

## Case Study 2: the RNA-seq study (GSE271517) by four count-model analyses

`case_study_4_genomics.py` holds every number of Case Study 2. The data are GSE271517 (Chen Y et al. 2024, *Adv Sci* 11(41):e2404510,
PMID 39257029): raw counts of 91 synovial-sarcoma samples from 55 patients, metastasis against primary tumour. The count file of the
accession and the sample sheet are in `case_study_4/data/`. (The folder is named `case_study_4` after the number that the study had in
the submitted version.)

The analysis plan, `case_study_4/ANALYSIS_PLAN_2026-12-14.md`, was fixed and committed before any of its four analyses was run: edgeR
with the paired design on the patients who gave both tissues, limma-voom with the patient as a random block on all samples, edgeR on one
sample of each patient who gave one tissue, and DESeq2 with the paired design. The note of 23 December 2026 under the plan says which
earlier analyses of the same data existed.

    python3 paper/replication/case_study_4_genomics.py          # holds every number to the stored results; needs numpy and scipy
    python3 paper/replication/case_study_4_genomics.py --run    # runs the four analyses again; needs R with edgeR, limma, DESeq2 and jsonlite
    python3 paper/replication/case_study_4_genomics.py --run --in-the-image IMAGE    # the same, with the R of a Docker image

Without `--run` the script computes every reported number from the stored results of each gene (`case_study_4/outputs/count_models/`)
and holds it to `summary.json` there. With `--run` it first runs the four analyses again: Guardian's design check makes its five checks
on each request and chooses the design from the patients of the sample sheet, the genomics service of the site writes the script of the
analysis, and that script is run by `Rscript` beside the two files of the study. It then says whether the results of every gene are those
that were stored.

The four analyses were run twice. `case_study_4/outputs/count_models/` holds the run of the article, made in the image of the site with
the environment of `case_study_4/environment.yml` (R 4.4.1, edgeR 4.4.0, limma 3.62.0, DESeq2 1.46.0), and
`case_study_4/outputs/count_models_first_run/` the first run (R 4.4.1, edgeR 4.2.2, limma 3.60.6, DESeq2 1.44.0), kept as it was. The
note of 15 December 2026 under the plan says why, and `table_of_the_two_runs.py` writes the table of Additional file 1 that sets them
side by side. With `--run` and another R than that of the environment, the results may differ from the stored ones, and the script says
so. The versions of R and of the packages of the stored run are in `session_info.txt` beside each analysis.

The older files of `case_study_4/` (the plan, tracker and audit log of May 2026, the scripts under `code/`, the folder `evidence/` and
the outputs named `C_*`, `D_*` and `threeway/`) are the earlier analyses of the same data, which the plan retires and which the
article names. No number of the article is made by them. One of their files is still read: `outputs/D_guardian_vs_naive.csv`, for the
count of old calls that keep their call.

## What is not in this version

The three scripts of the benchmark of the per-gene cascade (`verification/calibration_partA_continuous.py`, `verification/calibration_partB_countglm.py`, `verification/independence_permutation_sensitivity.py`) and the script that made the per-gene calls of the RNA-seq study (`case_study_4/code/phase_d_guardian_analysis.py`) belong to version 1.2.0: they need its per-gene service, which this version does not have.
They are in the archive of version 1.2.0: git tag `v1.2.0`, DOI 10.5281/zenodo.21797621. The calls that the last of them made are kept here (`case_study_4/outputs/D_guardian_vs_naive.csv`), unchanged. Run on 15 December 2026 with the per-gene service of that tag, NumPy 2.4.6 and SciPy 1.17.1, that script wrote the file again byte for byte. The other files of the benchmark (its stored results, its figure and the script that drew it, its part in R and its notes) are in that archive too, and no longer here.

The scripts and data of the analyses that the revised article no longer reports are in that archive as well, and no longer here: the
runner of all scripts of the submitted version, its validation scripts, the supplementary case studies on the Wine Quality data and on
the magnesium trials, and the evaluation of the two tools for manuscripts.

## Data

- `data/crispr_topsis_scores.json`, `data/case_study_1_scores.csv`: the 40 scores of Case Study 1, the output of CRISPRArchitect v3
  (unpublished software of the authors).
- `data/r_datasets/`: `mtcars`, `ToothGrowth`, `PlantGrowth` and `sleep`, written from R 4.4.1.
- `data/winequality-red.csv`: the red table of the UCI Wine Quality data (Cortez et al. 2009), read by `reference_agreement.py`; Fisher's
  Iris is read from scikit-learn.
- `data/iv_magnesium_meta_analysis.csv`: sixteen trials of intravenous magnesium, which two tests of the server use as data; no script
  of this package reads it.
- `case_study_4/data/`: the count file of GEO accession GSE271517, as it was downloaded, and the sample sheet.

## Questions

GitHub Issues: https://github.com/visvikbharti/stickforstats_new/issues

## License

MIT License; see the repository.
