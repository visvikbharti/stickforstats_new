# What the application imports, and what the replication scripts download

The application imports files that a user brings. No page and no route of it downloads a dataset: a public dataset is
downloaded by the user, or by a script of the replication package, and is then a file like any other. (The code of the
manuscript checker holds three modules that can fetch from public archives, `backend/core/manuscript/data_fetcher.py`,
`geo_metadata.py` and `pmc_fetcher.py`; they were written for its evaluation, and no route calls them.)

**Files that the application imports**

| What | Forms | Limit | Where |
|---|---|---|---|
| A table of data for an analysis | Delimited text (`.csv`, `.tsv`, `.tab`, `.txt`), Excel (`.xls`, `.xlsx`), JSON (`.json`), SPSS (`.sav`), SAS (`.sas7bdat`), Stata (`.dta`) | 100 MB | `POST /api/v1/data/universal-import/`; several analysis pages instead read a CSV file in the browser and send its values with the request |
| A manuscript for the manuscript checker | PDF (`.pdf`), Word (`.docx`), LaTeX (`.tex`, `.latex`), plain text (`.txt`), JATS XML (`.xml`, `.nxml`) | 25 MB | The manuscript checker and its routes under `/api/v1/manuscript/` and `/api/v1/verify/` |
| RNA-seq counts for a count model | A count table (commas or tabs; plain or gzipped) and a sample sheet (commas or tabs) | 50 MB for the two together, and for the count table unpacked | The genomics page and `POST /api/v1/genomics/count-models/`; a table of more than 100,000 genes or 200 samples is checked and not run on the site |

The limits are settings of the server (`MAX_FILE_UPLOAD_MB`, `COUNT_MODEL_UPLOAD_MB`, `COUNT_MODEL_GENES_AT_MOST`,
`COUNT_MODEL_SAMPLES_AT_MOST`); the 100 MB of the data import is fixed in `backend/api/v1/data_import_views.py`. A proxy in
front of the server has to allow a request of the same size.

**Datasets that the replication scripts download themselves**

The scripts under `paper/replication/` read their data from the repository where it is there, and download it where it is not:

| Script | Dataset | From | Kept in the repository |
|---|---|---|---|
| `case_study_4_genomics.py` | The table of raw counts of GEO accession GSE271517 | The supplementary files of the accession at NCBI GEO | Yes: `case_study_4/data/GSE271517_Sample_Counts.csv.gz`, as it was downloaded, with its MD5 in the script. The sample sheet with the patient of every sample was assembled from the sample records of the accession and is `case_study_4/data/GSE271517_sample_assignment.csv` |
| `validate_wine_quality_REAL.py`, `verify_case_studies_FINAL.py` | The red and the white table of the UCI Wine Quality data | The UCI Machine Learning Repository | Yes: `data/winequality-red.csv`, `data/winequality-white.csv` |

Two scripts of the evaluation of the manuscript checker, `verification/oa_pilot.py` and `verification/pilot_data_availability.py`,
ask the services of NCBI for open-access articles. The other data of the replication package come with the repository and are
downloaded by no script: the scores of Case Study 1 (`data/crispr_topsis_scores.json`), the sixteen trials of the magnesium
meta-analysis (`data/iv_magnesium_meta_analysis.csv`), and the datasets `mtcars`, `ToothGrowth` and `PlantGrowth`, which are part
of R.
