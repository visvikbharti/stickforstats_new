# StickForStats Replication Package

This package contains the materials needed to reproduce the results presented in the StickForStats manuscript (assumption-aware statistical analysis with automatic validation).

## Contents

```
replication/
├── README.md                      # This file
├── MASTER_VERIFICATION.py         # Runs every verification below; exits non-zero if any fail
├── run_all_validations.py         # SciPy reference checks (t-test, ANOVA, correlation, normality, variance)
├── case_study_1_crispr.py         # Case Study 1 — CRISPR TOPSIS (ANOVA → Guardian → Kruskal-Wallis)
├── verify_case_studies_FINAL.py   # Iris (ANOVA) + Wine (correlation), real data
├── validate_wine_quality_REAL.py  # UCI Wine Quality (red + white), Pearson/Spearman
├── verify_meta_analysis_real.py   # IV-magnesium meta-analysis (Egger 1997), cross-validated vs R metafor
├── case_study_4_genomics.py       # The RNA-seq study (GSE271517) by four count-model analyses
├── additional_real_data_analysis.py
├── validate_against_R.R           # R cross-validation
├── data/                          # Cached datasets (e.g. winequality-red.csv)
├── expected_output/
└── manuscript_validation/         # Retrospective-verification corpus study (the validate_corpus run)
```

## What is not in this version

The three scripts of the benchmark of the per-gene cascade (`verification/calibration_partA_continuous.py`, `verification/calibration_partB_countglm.py`, `verification/independence_permutation_sensitivity.py`) and the script that made the per-gene calls of the RNA-seq study (`case_study_4/code/phase_d_guardian_analysis.py`) belong to version 1.2.0: they need its per-gene service, which this version does not have.
They are in the archive of version 1.2.0: git tag `v1.2.0`, DOI 10.5281/zenodo.21797621. The calls that the last of them made are kept here (`case_study_4/outputs/D_guardian_vs_naive.csv`), unchanged. Run on 15 December 2026 with the per-gene service of that tag, NumPy 2.4.6 and SciPy 1.17.1, that script wrote the file again byte for byte. The other files of the benchmark (its stored results, its figure and the script that drew it, its part in R and its notes) are in that archive too, and no longer here.

## Requirements

```
Python >= 3.10
scipy >= 1.11.0
numpy >= 1.24.0
```

Install dependencies:
```bash
pip install scipy numpy
```

## Running Validations

### Run All Validations
```bash
python MASTER_VERIFICATION.py    # runs every script below; exits non-zero if any fail
```

### Run Individual Verifications
```bash
python run_all_validations.py        # SciPy reference checks (t-test, ANOVA, correlation, normality, variance)
python case_study_1_crispr.py        # Case Study 1 (CRISPR TOPSIS)
python verify_case_studies_FINAL.py  # Iris + Wine (real data)
python verify_meta_analysis_real.py  # IV-magnesium meta-analysis (vs R metafor)
python case_study_4_genomics.py      # The RNA-seq study (GSE271517): every reported number, from the stored results
```

## Expected Output

Each validation script prints:
1. Test data used
2. SciPy reference result
3. Expected result from paper
4. PASS/FAIL status

Example output:
```
=== T-TEST VALIDATION ===
Data:
  Group 1: [23.5, 25.1, 22.8, 24.3, 26.0, 23.9, 24.7, 25.5, 22.1, 24.8]
  Group 2: [28.2, 29.5, 27.8, 30.1, 28.9, 29.3, 27.5, 30.2, 28.6, 29.8]

SciPy Result:
  t-statistic: -9.681839102936346
  p-value: 1.4654735402139705e-08

Paper Claims:
  t-statistic: -9.681839102936346
  p-value: 1.4655e-08

Status: PASS (exact match to 15 decimal places)
```

## Reproducing Specific Results

### SciPy reference validation

Run `run_all_validations.py` to reproduce the SciPy reference checks (t-test,
ANOVA, correlation, normality, and variance-homogeneity).

### Case Study 1 (CRISPR editing-strategy comparison)

See `case_study_1_crispr.py` for the CRISPRArchitect v3 TOPSIS-score comparison
(Guardian detected non-normality and cascaded ANOVA F = 1122.10 to
Kruskal-Wallis H = 36.59).

### Case Study 2 (Wine Quality correlation)

See `validate_wine_quality_REAL.py` (and the Wine block of
`verify_case_studies_FINAL.py`) for the UCI Wine Quality ordinal-correlation
analysis (Pearson r = 0.476, Spearman ρ = 0.479).

### Case Study 3 (Meta-Analysis)

See `verify_meta_analysis_real.py` for the real Egger 1997 IV-magnesium
data (k = 16 trials, `metafor::dat.egger2001`) and the DerSimonian-Laird
calculation cross-validated against R metafor 4.8.0 to 4+ decimal
places.

### The RNA-seq study (GSE271517) by four count-model analyses

See `case_study_4_genomics.py` for the GSE271517 (Chen Y et al. 2024,
*Adv Sci* 11(41):e2404510, PMID 39257029) synovial-sarcoma dataset: raw
counts of 91 samples from 55 patients, metastasis against primary tumour.

The analysis plan, `case_study_4/ANALYSIS_PLAN_2026-12-14.md`, was fixed and
committed before any of its four analyses was run: edgeR with the paired
design on the patients who gave both tissues, limma-voom with the patient as
a random block on all samples, edgeR on one sample of each patient who gave
one tissue, and DESeq2 with the paired design.

```bash
python case_study_4_genomics.py          # a few seconds; needs numpy and scipy
python case_study_4_genomics.py --run    # runs the four analyses again; needs R with edgeR, limma, DESeq2 and jsonlite
python case_study_4_genomics.py --run --in-the-image IMAGE    # the same, with the R of a Docker image
```

The four analyses were run twice. `case_study_4/outputs/count_models/` holds
the run of the article, made in the image of the site with the environment of
`case_study_4/environment.yml` (R 4.4.1, edgeR 4.4.0, limma 3.62.0, DESeq2
1.46.0), and `case_study_4/outputs/count_models_first_run/` the first run (R
4.4.1, edgeR 4.2.2, limma 3.60.6, DESeq2 1.44.0), kept as it was. The note of 15
December 2026 under the plan says why, and `table_of_the_two_runs.py` writes
the table of Additional file 1 that sets them side by side. With `--run` and
another R than that of the environment, the results may differ from the
stored ones, and the script says so.

Without `--run` the script computes every reported number from the stored
results of each gene (`case_study_4/outputs/count_models/`) and holds it to
`summary.json` there. With `--run` it first runs the four analyses again:
Guardian's design check makes its five checks on each request and chooses
the design from the patients of the sample sheet, the genomics service of the
site writes the script of the analysis, and that script is run by `Rscript`
beside the two files of the study. It then says whether the results of every gene are those
that were stored. The versions of R and of the packages of the stored run are
in `session_info.txt` beside each analysis.

The older files of `case_study_4/` (the plan, tracker and audit log of May
2026, and the outputs named `C_*`, `D_*` and `threeway/`) belong to the
per-gene analysis that this plan retires. One of them is still read:
`outputs/D_guardian_vs_naive.csv`, for the count of old calls that keep
their call.

## Data Sources

All test data in this replication package is real, public, and
peer-reviewed:

1. Standard reference datasets (Iris, Wine, mtcars, ToothGrowth,
   PlantGrowth) from sklearn / R.
2. IV Magnesium meta-analysis (Egger 1997 BMJ; Sterne 2001 J Clin Epi) —
   classic published example for funnel-plot asymmetry.
3. Synovial sarcoma RNA-seq (Chen Y et al. 2024 Adv Sci, PMID 39257029,
   GEO GSE271517) — 91 tumours from 55 patients; the count file of the
   accession is in `case_study_4/data/`.

## Contact

For questions about replication:
- GitHub Issues: https://github.com/visvikbharti/stickforstats_new/issues

## License

MIT License - see repository for details.
