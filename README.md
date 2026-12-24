# StickForStats

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)
![Node.js 22](https://img.shields.io/badge/node-22-blue.svg)

StickForStats is an open-source web platform for statistical analysis. Its Guardian system checks the
assumptions of a test before the test is run, for the 18 procedures of its registry, on the routes that ask
it, and reports what it found with the result; an analysis outside the registry is said to be not assessed.
Beside the registry stands a design check of five checks for count models of RNA-seq counts.

This is version 1.3.0. The article that describes it is in `paper/bmc_bioinformatics/`.

## What Guardian does

- It checks the assumptions of the requested test before the test is run, and reports every finding with its
  severity (minor, warning or critical) beside the result of the test.
- It stops a test only for a reason of design (the unit of analysis, the type of the outcome, the shape of the
  request) or because the statistic is not defined on the data. A finding about the distribution of the values
  never stops a test. The unit of analysis is declared by the user where the values cannot show it.
- A result reads one of four words: **clear** (every assumption was assessed, and no finding is reported),
  **caveats** (the test ran, and at least one finding is reported beside its result), **unverified** (the test
  ran, and at least one assumption was not assessed) and **blocked** (the test does not run; the answer gives
  the reason and, where the rule names one, the test that fits).

## What Guardian does not do

- It names a test that fits, and runs none in place of the requested one. The one computation that takes the
  place of a requested one is the exact test for a chi-square request on a sparse 2 x 2 table.
- It does not verify an analysis: what it could not check it reports as not assessed.
- It does not choose a test by a preliminary test of an assumption. Welch's t-test and Welch's ANOVA are the
  defaults; Student's t-test and the classical F-test run when they are requested by name.
- A score, where one is given, is a summary for display and no probability, and it decides nothing.

## Guardian's checks

<!-- The table of the checks begins. It is written by paper/replication/methods_of_the_checks_from_the_registry.py from the registry of procedures and from the answers of the router, and a test compares the two: change the registry, not the table. -->
**The 12 kinds of check**, each with the way it is made and with its method under the name that a report gives it:

| Kind of check | How it is made | Method |
|---|---|---|
| Independent units or rows | Read from what the request declares, and not computed from the values | Unit of analysis (declared design); Matching (declared design) |
| The type of the outcome | Read from what the request declares, and not computed from the values | Outcome type (declared) |
| Normality | Computed from the values | Shapiro-Wilk up to 5,000 values and Anderson-Darling above |
| Equal variances | Computed from the values | Brown-Forsythe (median-centred Levene) |
| Outliers | Computed from the values | Largest studentized residual (Grubbs' test) |
| The smallest attainable exact p-value | From the sizes of the samples or from the table itself, and by no test on the values | Smallest attainable exact p-value |
| Similar shapes of the groups | Computed from the values | Kolmogorov-Smirnov (median-centred) |
| Linearity | Computed from the values | F test of a squared term |
| Expected counts | From the sizes of the samples or from the table itself, and by no test on the values | Cochran's expected-frequency rule |
| A table of two rows and two columns | From the sizes of the samples or from the table itself, and by no test on the values | Table shape |
| Constant variance of the residuals | Computed from the values | Breusch-Pagan Test |
| Serial independence of the residuals | Computed from the values | Lag-1 Autocorrelation (Pearson); made only when the rows are declared to be in the order of time or of a sequence |
<!-- The table of the checks ends. -->

The registry is `backend/core/guardian/procedures.py`; the article's Table 1 says which of the 18 procedures has
which check. Every check that is computed from the values was set beside base R 4.4.1 on one small dataset for
each procedure (`paper/replication/checks_beside_r.py` and `paper/replication/r/checks_beside_r.R`).

## Quick Start

### Prerequisites

- Python 3.11
- Node.js 22 with npm (the version on which the tests of the client run)
- no database server: without `DATABASE_URL` the server keeps its data in a SQLite file, `backend/db.sqlite3`

The two ways below start the server and the web client without Guardian's count models for RNA-seq
counts, which need R: the Docker trial below says what the genomics page then does.

A reader who has the archive of a release unpacks it and changes into its folder in the place of
`git clone`: the commands are the same from the second on, with the name of that folder for
`stickforstats_new`. The manual way needs `python3.11` and `node` (version 22) on the PATH.

### Backend

```bash
git clone https://github.com/visvikbharti/stickforstats_new.git
cd stickforstats_new/backend

python3.11 -m venv venv   # Python 3.11; where `python` is that version, `python -m venv venv` does the same
source venv/bin/activate  # On Windows: venv\Scripts\activate

pip install -r requirements.txt
export DJANGO_DEBUG=True  # On Windows: set DJANGO_DEBUG=True
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### Frontend

In a second terminal, from the folder `stickforstats_new/backend`:

```bash
cd ../frontend
npm ci
npm start
```

The application is then at `http://localhost:3000`, and it sends its requests to the server at port
8000 of the same machine. No account is needed for an analysis.

`requirements.txt` is a lock: it names every package in one version, with the hashes of its files.
`DJANGO_DEBUG=True` is for a trial on one machine: without it the server refuses to start until a
signing key is set (`DJANGO_SECRET_KEY`), as a site needs it. `python manage.py migrate` initialises
the database. No other variable is needed.

### Docker: a trial on one machine

```bash
docker compose -f docker-compose.local.yml up --build
```

Then open `http://localhost:3000`. The file starts four containers: the database, Redis, the
server and the web client. It needs no file of settings and holds no secret: the server runs with
its debug switch on, and its database is reached by these containers alone. The server initialises
the database at every start. The first start builds two images and takes several minutes; the
image of the server is built for linux/amd64, so a machine with another processor runs it under
emulation, and Docker needs about 4 GB of memory for the build of the client's image. Count models
for RNA-seq counts are no part of this start: the genomics page then makes the design check and
offers the script, and says that the analysis was not run here.

`docker compose -f docker-compose.local.yml down -v` stops the containers and removes the database.

**Count models, one step more.** To have the genomics page run its count models (edgeR, DESeq2,
limma-voom), start the trial with a second file beside the first:

```bash
docker compose -f docker-compose.local.yml -f docker-compose.local.count-models.yml up --build
```

It adds a fifth container, a worker that runs the jobs in R; the image of the server holds R and the
three packages already. The worker runs one job at a time. Stop it with the same two `-f` options
and `down -v`.

### Docker: a site

`docker-compose.yml` is the file of a site. It refuses to start until six variables are set
(`DB_PASSWORD`, `REDIS_PASSWORD`, `SECRET_KEY`, `JWT_SECRET`, `GRAFANA_PASSWORD` and
`KEYCLOAK_ADMIN_PASSWORD`); `.env.example` names them and every other variable that the file reads.

### A contact address for public archives (optional)

Some code of the repository can fetch from public archives (NCBI E-utilities and GEO): three modules of the manuscript
checker, which no page and no route calls, and scripts under `paper/`.
Those archives ask automated clients to give a contact address, so that they can reach whoever
runs a client that misbehaves. Set it in the environment of the backend:

```bash
STICKFORSTATS_CONTACT_EMAIL=you@your-institution.example
```

It is empty by default, and then no address is sent: the request names the client only. No
address is built into the code. The four scripts under `paper/` that fetch from public archives
for the paper's analyses read the same variable.

## Count models for RNA-seq counts

The genomics page (`/genomics-analysis`) takes a table of raw counts and the sheet of its samples. Guardian's
design check runs before any model: the table holds raw counts, every condition has at least two samples, the
unit of analysis is declared, repeated subjects are in the design, and the design can be estimated. Then edgeR,
DESeq2 or limma-voom is fitted as a job of a worker that runs R (the second Docker file above), and the script
of the analysis is offered for running elsewhere. No gene is tested by a test of its own. One study from its
accession to the exported script: [docs/WORKED_EXAMPLE_RNA_SEQ.md](docs/WORKED_EXAMPLE_RNA_SEQ.md).

## The other parts of the platform

Guardian is one part of the platform. The other parts are not assessed by it, and the article makes no claim
about them: teaching modules; further analysis modules (among them power analysis, meta-analysis, survival
analysis and mixed models); and two tools for manuscripts, the Analyzer and the Verifier. Neither of the two
tools for manuscripts has been evaluated on independent manuscripts, and their output is not to be read as a
verification of a manuscript. Some pages and routes of these parts do not work as they say:
[KNOWN_ISSUES.md](KNOWN_ISSUES.md) lists what is known, and names the pages and routes that do not ask Guardian.

## The Python client

The Python client and its `sfs` command are in `sdk/python`, in version 1.3.0, and are installed from a copy of
the repository (`pip install "./sdk/python[cli]" numpy`; the example below uses NumPy, which the client does not bring). The client needs a running server. This example puts two
samples to the route `autonomous/cascade/`; Additional file 1 of the article (S1.2.2) prints what it answers:

```python
import numpy as np
from stickforstats import StickForStats

SEED = 20260804
print("seed =", SEED, "| numpy", np.__version__)
rng = np.random.default_rng(SEED)
a = rng.exponential(scale=1.0, size=20).round(6).tolist()   # skewed
b = rng.exponential(scale=2.0, size=20).round(6).tolist()   # skewed + 4x variance

sfs = StickForStats(base_url="http://localhost:8000/api/v1")
r = sfs.post("autonomous/cascade/", json={"data": {"a": a, "b": b},
                                          "test": "t_test", "alpha": 0.05})
print("original_test :", r["original_test"])
print("final_test    :", r["final_test"])
print("n_cascades    :", r["n_cascades"])
for step in r["cascade_path"]:
    print(f"  {step['test']:<14} passed={step['passed']}")
    for v in step["violations"]:
        print(f"      violation: {v}")
    if step["alternatives"]:
        print(f"      alternatives: {step['alternatives']}")
g = r["guardian_report"]
print("status        :", g["status"], "| can_proceed:", g["can_proceed"], "| rerouted:", g["rerouted"])
print("score         :", r["confidence_score"])
for note in g["notes"]:
    print("  note:", note)
t = r["result"]
print("result        :", t["test_name"], "| t =", round(t["statistic"], 4), "| df =",
      round(t["degrees_of_freedom"], 2), "| p =", round(t["p_value"], 4))
```

An R client is in `sdk/r`. It was not run against version 1.3.0.

## The API

A running server documents its routes at `/api/v1/schema/swagger/` (Swagger UI) and at
`/api/v1/schema/redoc/` (ReDoc). [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) describes the routes
of Guardian, of the tests and of the two tools for manuscripts, with examples. The routes of the t-tests, of the
one-way ANOVA, of the correlations, of the chi-square test and of the regression compute their statistics in decimal
arithmetic of 50 digits at every request; it is not an option, and the pages show the numbers rounded.

## What the application imports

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

[docs/WHAT_THE_APPLICATION_IMPORTS.md](docs/WHAT_THE_APPLICATION_IMPORTS.md) holds the same table, and the datasets that the replication scripts
download themselves.

## Documents

- [KNOWN_ISSUES.md](KNOWN_ISSUES.md): what does not work as it says, in plain words
- [docs/RELEASE_NOTES_v1.3.0.md](docs/RELEASE_NOTES_v1.3.0.md): what version 1.3.0 changes, with every wrong number that version 1.2.0 gave
- [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md): the routes, with examples
- [docs/WHAT_THE_APPLICATION_IMPORTS.md](docs/WHAT_THE_APPLICATION_IMPORTS.md): the files that are imported, with their forms and limits
- [docs/VERIFIER_GUIDE.md](docs/VERIFIER_GUIDE.md): preparing data for the Verifier, a guide for researchers
- [docs/WORKED_EXAMPLE_RNA_SEQ.md](docs/WORKED_EXAMPLE_RNA_SEQ.md): one RNA-seq study from its accession to the exported script
- [DEPLOY.md](DEPLOY.md): how a site is deployed
- `paper/replication/README.md`: the scripts that make the numbers of the article

## How to cite

[CITATION.cff](CITATION.cff) holds the citation of the software. The DOI 10.5281/zenodo.21258381 names the software in
all its versions and resolves to the latest archived one.

```bibtex
@misc{stickforstats2026,
  title  = {{StickForStats}},
  author = {Bharti, Vishal and Chakraborty, Debojyoti},
  year   = {2026},
  url    = {https://github.com/visvikbharti/stickforstats_new},
  doi    = {10.5281/zenodo.25597240},
  note   = {Software, version 1.3.0}
}
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The tests run in the two environments of Quick Start: in `backend/`,
`DJANGO_DEBUG=True python manage.py test`; in `frontend/`, `npm test`.

## Licence

MIT. See [LICENSE](LICENSE).

## Contact

- Vishal Bharti (corresponding author): vishalvikashbharti@gmail.com
- Issues: [github.com/visvikbharti/stickforstats_new/issues](https://github.com/visvikbharti/stickforstats_new/issues)
