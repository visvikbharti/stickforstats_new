# StickForStats

**A statistical analysis platform that checks the assumptions of a test before it runs**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Django 4.2](https://img.shields.io/badge/django-4.2-green.svg)](https://www.djangoproject.com/)
[![React 18](https://img.shields.io/badge/react-18-61dafb.svg)](https://reactjs.org/)
[![API Endpoints](https://img.shields.io/badge/API_endpoints-195-brightgreen.svg)](#api-endpoints)
[![Languages](https://img.shields.io/badge/i18n-16_languages-blueviolet.svg)](#internationalization)
[![Guardian Tests](https://img.shields.io/badge/Guardian_tests-38%2F38_passing-success.svg)](#guardian-system)
[![Checklist Rules](https://img.shields.io/badge/checklist_rules-45-informational.svg)](#reporting-checklist-score-rule-based)
[![Pages](https://img.shields.io/badge/frontend_pages-25-orange.svg)](#project-structure)

StickForStats is an open-source statistical analysis platform. Guardian checks the assumptions of a test before the test is run, for the 18 procedures of its registry, on the routes that ask it, and reports what it found with the result. Upload your data, choose a test, and receive the result with Guardian's report and a plain-language interpretation.

---

## Why StickForStats?

Most statistical tools force researchers to choose between power and usability. StickForStats eliminates that tradeoff through three pillars:

| Pillar | Problem it Solves | Key Capability |
|--------|-------------------|----------------|
| **Autonomous Intelligence** | "I have data but don't know which test to run" | Upload data and get a profile of its variables. This version does not read the question: the route answers that it cannot. See KNOWN_ISSUES.md. |
| **Journal Integration** | "I need to verify the statistics in this manuscript" | Parse manuscripts, extract claims, validate consistency -- a statistical-verification layer for research papers |
| **Universal Platform** | "My whole lab / department / journal needs this" | Multi-tenant RBAC, Python and R SDKs, LMS integration, GDPR compliance, SSO |

---

## Autonomous Intelligence -- Anyone Can Use It

StickForStats makes statistical analysis accessible to researchers at every skill level, without sacrificing rigor.

**SmartProfiler** -- Upload a dataset and SmartProfiler automatically detects variable types (continuous, categorical, ordinal), identifies distributions, flags quality issues, and infers possible research questions before you run a single test.

**Natural Language Interface** -- Describe your research question in plain English via the NaturalLanguageBar. Intent detection parses your query, maps it to the appropriate statistical test, and returns results with full Guardian validation. This version does not read the question: the route answers that it cannot. See KNOWN_ISSUES.md.

**The cascade engine** -- Guardian's answer says whether the requested test runs. When a finding stops it, the answer says why and, where the rule names one, names the test that fits. The one computation put in the place of a requested one is the exact test for a sparse 2 x 2 table.

**PlainLanguageTranslator** -- Every statistical result is accompanied by a plain-English interpretation. Not just "p = 0.003" but "There is strong evidence that the treatment group scores are higher than the control group scores, with a large practical effect."

**GuidedWizard** -- Seven workflow templates guide beginners through common analyses step by step: comparing two groups, comparing multiple groups, finding relationships, predicting outcomes, time-to-event analysis, before-and-after studies, and survey analysis.

**AI Statistical Advisor** -- Claude-powered natural language guidance for test selection, result interpretation, APA-formatted methods sections, and assumption troubleshooting across 11 API endpoints.

---

## Journal Integration -- Statistical Verification for Research Papers

StickForStats provides end-to-end manuscript statistical review, from parsing to journal submission.

**Manuscript Parsing** -- Accepts PDF, LaTeX, and DOCX manuscripts. The parser extracts the full text, identifies statistical sections, and prepares the content for claim analysis.

**Statistical Claim Extraction** -- A regex + LLM hybrid pipeline identifies every statistical claim in the manuscript: test statistics, p-values, confidence intervals, effect sizes, sample sizes, and degrees of freedom.

**STATCHECK-style Consistency Validation** -- Each extracted claim is recalculated from its reported components. Inconsistencies between reported test statistics and p-values are flagged with severity levels.

**7 Specialized Manuscript Validators:**

| Validator | What It Checks |
|-----------|---------------|
| Completeness | Are effect sizes, confidence intervals, and exact p-values reported? |
| Consistency | Do reported test statistics match reported p-values? |
| Power | Was an a priori power analysis conducted? |
| Multiple Comparisons | Are corrections applied when needed? |
| Assumption Reporting | Are assumption checks documented? |
| Effect Size | Are effect sizes reported and interpreted? |
| Reproducibility | Is there enough detail to reproduce the analyses? |

**Discipline-Aware Profiles** -- Pre-configured validation profiles for Medicine (CONSORT), Psychology (JARS-Quant), Economics (AEA), and general science, each emphasizing the reporting standards that matter most in that field.

**3-Tier Reports** -- Generate separate reports tailored for editors (summary + decision-relevant flags), reviewers (detailed technical analysis), and authors (actionable improvement suggestions).

**Batch Processing and Journal Submission** -- Process multiple manuscripts in a single batch. Submit validation reports directly to journals via webhook-enabled submission API.

**Journal Analytics Dashboard** -- Track submission trends, common statistical issues, and comparison metrics across manuscripts over time.

---

## Universal Platform -- Used by Everyone

StickForStats scales from a single researcher to an entire institution.

### Multi-Tenant Architecture

- **Organization workspaces** with role-based access control (RBAC): Owner, Admin, Member, Viewer
- **Project-level isolation** -- each project has its own datasets, analyses, and reports
- **Usage dashboards** with per-organization analytics
- **Billing integration** via Stripe with tiered plans (Free, Professional, Institutional)
- **API key management** for programmatic access

### Authentication and Security

- **SSO via Keycloak** -- SAML 2.0 and OpenID Connect support
- **5 SSO endpoints** for configuration, login, callback, token validation, and provider management
- **API Gateway via Kong** for rate limiting, authentication, and request routing

### GDPR and Privacy Compliance

- **Consent management** -- track and manage user consent status
- **Data export** -- users can export all their data (DSAR compliance)
- **Right to erasure** -- complete data deletion on request
- **Privacy information endpoint** -- transparent data processing disclosure
- Full implementation across 4 dedicated privacy endpoints

### SDKs and Integrations

- **Python SDK** (`pip install stickforstats`) -- Pythonic wrapper around the full API
- **R SDK** -- CRAN-ready package for R users
- **Jupyter Notebook Extension** -- run StickForStats analyses directly in notebooks
- **Browser Extension** -- analyze data on any webpage

### LMS Integration (LTI 1.3)

- Canvas, Blackboard, and Moodle integration via LTI 1.3 protocol
- Deep linking for embedding specific analyses in course content
- Grade passback for automated assessment
- 7 LTI endpoints covering configuration, login, launch, deep linking, grades, platform management, and JWKS

### Certification Program

- Structured certification levels for statistical proficiency
- Timed examinations with automated scoring
- Verifiable digital certificates with unique certificate IDs
- 6 certification endpoints

### Plugin Marketplace

- Browse, install, and review community-contributed plugins
- **In-process plugin extension API** -- plugins run with the same
  privileges as the host application; only install plugins whose source
  you have reviewed yourself, the same way you trust any package
  installed via pip. See `backend/core/services/plugin_runtime.py`
  module docstring for the trust model.
- Four built-in statistical-test functions (robust t-test, bootstrap CI,
  permutation test, Bayesian A/B); custom-function loading is documented
  but not yet implemented.
- Plugin configuration management
- 7 marketplace and runtime endpoints

### Site Licensing

- Institutional and enterprise site licenses
- License key verification and usage tracking
- Usage reporting per license
- 5 licensing endpoints

### Desktop and Mobile

- **Desktop app** via Tauri -- native performance with the full web UI
- **Mobile app** via React Native -- statistical analysis on the go

### Infrastructure

- **Docker Compose** for local development
- **Kubernetes manifests** for production deployment
- **Prometheus + Grafana** monitoring stack
- **Celery** async computation with 13 task types across 7 queue routes
- **PWA** with offline support

---

## Core Statistical Engine

The statistical engine is compared with SciPy and statsmodels for the calculations named under "Validation" below.

### Guardian System -- Automatic Assumption Validation

Guardian checks the assumptions of a test before the test is run, for the 18 procedures of its registry, on the routes that ask it, and reports what it found with the result; an analysis outside the registry is said to be not assessed.

```
User Request --> Guardian Interception --> Assumption Validation --> Analysis --> Combined Response
```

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

**Confidence Score** -- Guardian calculates a composite confidence score (0--1) based on violation severity:

| Score Range | Interpretation |
|-------------|---------------|
| 0.90 -- 1.00 | Excellent -- proceed with confidence |
| 0.70 -- 0.89 | Acceptable -- proceed with caution |
| 0.50 -- 0.69 | Questionable -- consider alternatives |
| 0.00 -- 0.49 | Poor -- use alternative test |

Formula: `confidence = max(0, 1 - sum(weights) / (max_penalty * 1.2))` where weights are critical=3.0, warning=2.0, minor=1.0.

**38/38 tests passing** (22 integration + 16 middleware).

### Statistical Tests

| Category | Tests |
|----------|-------|
| **Parametric** | Independent t-test, Paired t-test, One-sample t-test, One-way ANOVA, Factorial ANOVA, Repeated measures ANOVA, MANOVA, ANCOVA |
| **Non-parametric** | Mann-Whitney U, Wilcoxon signed-rank, Kruskal-Wallis, Friedman, Sign test, Mood's median, Jonckheere-Terpstra, Page's trend, Post-hoc tests |
| **Correlation** | Pearson, Spearman, Kendall |
| **Regression** | Linear, Multiple, Polynomial, Logistic, Ridge, Lasso |
| **Categorical** | Chi-square (independence + goodness-of-fit), Fisher's exact, McNemar, Cochran's Q, G-test, Binomial, Multinomial |
| **Effect Sizes** | Cohen's d, Hedges' g, Glass's delta, Eta-squared, Omega-squared, Categorical effect sizes, Non-parametric effect sizes |
| **Meta-Analysis** | Fixed and random effects (DerSimonian-Laird), Effect size conversion, Publication bias (Egger's, trim-and-fill), Sensitivity analysis, Subgroup analysis |
| **Power Analysis** | T-test power/sample size/effect size, ANOVA power, Correlation power, Chi-square power, Power curves, Optimal allocation, Sensitivity analysis |
| **Survival Analysis** | Kaplan-Meier, Cox regression, Survival prediction |
| **Factor Analysis** | KMO/Bartlett adequacy, Factor determination, Exploratory factor analysis, Factor rotation |
| **Causal Inference** | DAG creation/analysis, Propensity scores, Matching, Treatment effects, Mediation (Baron-Kenny + causal), Difference-in-differences (standard + event study + staggered) |
| **Mixed Models** | ICC, Linear mixed models, Random effects, Model comparison, Diagnostics |
| **Missing Data** | Pattern detection, Little's MCAR test, Multiple imputation, KNN imputation, EM algorithm, Method comparison |
| **Descriptive** | Central tendency, Dispersion, Distribution shape, Percentiles |

### Reporting checklist score (rule-based)

The score counts points for what 45 rules in 6 categories find in the words of the text; it is not a measure of the quality of the statistics. It runs from 0 to 100.

| Category | Points | Rules | What its rules look for in the text |
|----------|--------|-------|-------------------------------------|
| Effect Sizes | 20 | 11 | Reporting of standardized and unstandardized effect sizes with confidence intervals |
| Assumption Transparency | 15 | 8 | Documentation of statistical assumption testing and handling |
| Sample and Power | 15 | 6 | Sample size reporting, power analysis, and attrition documentation |
| Statistical Precision | 15 | 8 | Exact p-values, degrees of freedom, and test statistics |
| Reproducibility Indicators | 20 | 7 | Data and code availability, software versions, pre-registration |
| Guideline Compliance | 15 | 5 | Adherence to APA, JARS-Quant, CONSORT, and other reporting guidelines |

### High-Precision Computing

An optional high-precision mode computes with 50 decimal digits (mpmath).

---

## Quick Start

### Prerequisites

- Python 3.11
- Node.js 22 with npm (the version on which the tests of the client run)
- no database server: without `DATABASE_URL` the server keeps its data in a SQLite file, `backend/db.sqlite3`

The two ways below start the server and the web client without Guardian's count models for RNA-seq
counts, which need R: the Docker trial below says what the genomics page then does.

### Backend

```bash
git clone https://github.com/visvikbharti/stickforstats_new.git
cd stickforstats_new/backend

python -m venv venv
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

Two of the manuscript tools download files from public archives (NCBI E-utilities and GEO).
Those archives ask automated clients to give a contact address, so that they can reach whoever
runs a client that misbehaves. Set it in the environment of the backend:

```bash
STICKFORSTATS_CONTACT_EMAIL=you@your-institution.example
```

It is empty by default, and then no address is sent: the request names the client only. No
address is built into the code. The four scripts under `paper/` that fetch from public archives
for the paper's analyses read the same variable.

---

## API Endpoints

195 REST API endpoints organized across 22 categories.

| Category | Endpoints | Description |
|----------|-----------|-------------|
| **Core Statistics** | 10 | T-test, ANOVA, ANCOVA, correlation, regression, descriptive, comparison, test recommendation |
| **Power Analysis** | 11 | Power, sample size, effect size for t-test/ANOVA/correlation/chi-square, curves, allocation, sensitivity |
| **Regression** | 6 | Linear, multiple, polynomial, logistic, ridge, lasso |
| **Categorical** | 9 | Chi-square, Fisher's exact, McNemar, Cochran's Q, G-test, binomial, multinomial, effect sizes |
| **Non-parametric** | 10 | Mann-Whitney, Wilcoxon, Kruskal-Wallis, Friedman, sign, Mood's, Jonckheere-Terpstra, Page's, post-hoc, effect sizes |
| **Missing Data** | 9 | Detection, imputation (multiple, KNN, EM), Little's MCAR, comparison, visualization |
| **Survival Analysis** | 5 | Availability check, Kaplan-Meier, Cox regression, prediction, tutorial |
| **Factor Analysis** | 6 | Availability, adequacy, determination, EFA, transformation, tutorial |
| **Causal Inference** | 14 | DAG, adjustment sets, propensity scores, matching, treatment effects, mediation (4 types), DiD (4 types) |
| **Mixed Models** | 5 | ICC, LMM fitting, random effects, model comparison, diagnostics |
| **Meta-Analysis** | 6 | Fixed/random effects, effect size conversion, SE calculation, publication bias, sensitivity, subgroup |
| **AI Advisor** | 11 | Chat, status, conversation history, quick recommend, interpret, methods section, assumption guidance, NLP parsing, analysis plan, APA report |
| **Reporting checklist** | 7 | File analysis, text analysis, rules, fields, categories, quick check, health |
| **Autonomous** | 5 | Smart profile, query, cascade execution, result translation, next step |
| **Manuscript** | 8 | Analyze, parse, claim extraction, consistency check, submission report, journal submit, batch submit, batch status |
| **Journal Analytics** | 4 | Overview, issues, trends, comparison |
| **Reports** | 4 | List, generate, detail, export |
| **Platform** | 14 | Tiers, organizations (CRUD + members + invite), usage, billing, webhooks, API keys, projects, RBAC |
| **Privacy / GDPR** | 4 | Consent, data export, erasure, privacy info |
| **Marketplace** | 7 | Plugin listing, detail, install, review, installed, execute, config |
| **LMS (LTI 1.3)** | 7 | Config, login, launch, deep link, grade passback, platforms, JWKS |
| **Certification** | 6 | Levels, level detail, exam start, exam submit, certificate verify, user certifications |
| **SSO** | 5 | Config, login, callback, token validation, providers |
| **Site Licensing** | 5 | Tiers, create, verify, usage, reporting |
| **Audit** | 4 | Summary, record, metrics, health |
| **Data Import** | 3 | Legacy import, universal import, supported formats |
| **API Docs** | 3 | OpenAPI schema, Swagger UI, ReDoc |
| **Infrastructure** | 2 | Health check, simple test |

Full interactive documentation is available at `/api/v1/schema/swagger/` (Swagger UI) or `/api/v1/schema/redoc/` (ReDoc) when the server is running.

---

## Project Structure

```
stickforstats/
├── backend/
│   ├── api/v1/                    # 195 REST API endpoints
│   │   ├── views.py               # Core statistical views
│   │   ├── autonomous_views.py    # SmartProfiler, Cascade, Translator
│   │   ├── manuscript_views.py    # Manuscript parsing and validation
│   │   ├── causal_views.py        # DAG, propensity, DiD, mediation
│   │   ├── mixed_models_views.py  # ICC, LMM, random effects
│   │   ├── platform_views.py      # Multi-tenant, billing, API keys
│   │   ├── gdpr_views.py          # Privacy and GDPR compliance
│   │   ├── sso_views.py           # SSO / OIDC authentication
│   │   └── ...                    # 20+ view modules
│   ├── core/
│   │   ├── guardian/              # Guardian: the registry of procedures, the router, the checks
│   │   ├── services/              # SmartProfiler, CascadeEngine, Translator
│   │   ├── manuscript/            # Manuscript parsing and claim extraction
│   │   ├── sqs_rules.py           # 45 rules of the reporting checklist
│   │   ├── sqs_scoring.py         # The reporting checklist score
│   │   ├── high_precision_calculator.py  # 50-decimal mpmath
│   │   ├── meta_analysis.py       # Meta-analysis engine
│   │   ├── tasks.py               # 13 Celery async tasks
│   │   └── ...                    # Statistical computation modules
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/                 # 25 page components
│   │   ├── components/            # React UI components
│   │   ├── context/               # Settings, Theme, Dark Mode contexts
│   │   ├── i18n/                  # 16 languages, 4 namespaces each
│   │   └── services/              # API clients
│   └── package.json
├── sdk/
│   ├── python/                    # Python SDK (pip install stickforstats)
│   ├── r/                         # R SDK (CRAN package)
│   ├── jupyter/                   # Jupyter notebook extension
│   └── browser-extension/         # Browser extension
├── desktop/                       # Tauri desktop application
├── mobile/                        # React Native mobile application
├── infrastructure/
│   ├── keycloak/                  # SSO identity provider config
│   └── kong/                      # API gateway config
├── kubernetes/                    # Production K8s manifests
├── monitoring/
│   ├── prometheus.yml             # Metrics collection
│   └── grafana/                   # Dashboards
├── compliance/
│   ├── SOC2_Type_II_Controls.md
│   ├── FDA_21_CFR_Part_11.md
│   ├── SECURITY_CONTROLS_MATRIX.md
│   └── DATA_PROCESSING_AGREEMENT.md
├── paper/                         # JSS publication materials
│   ├── replication/               # Reproducibility scripts + data
│   └── figures/                   # Paper figures
├── docker-compose.yml
└── README.md
```

---

## SDKs

### Python SDK

```python
from stickforstats import Client

client = Client(base_url="https://your-instance.example.com", api_key="your-key")

# Run a t-test with automatic Guardian validation
result = client.ttest(
    data1=[23.5, 25.1, 22.8, 24.3, 26.0],
    data2=[28.2, 29.5, 27.8, 30.1, 28.9],
    test_type="independent"
)

print(f"t = {result.t_statistic}, p = {result.p_value}")
print(f"Cohen's d = {result.effect_size.cohens_d}")
print(f"Guardian confidence: {result.guardian.confidence_score}")

# Manuscript validation
report = client.manuscript.analyze(file_path="manuscript.pdf", discipline="psychology")
print(f"Consistency issues: {len(report.inconsistencies)}")
print(f"Reporting checklist score (rule-based): {report.sqs_score}/100")
```

### R SDK

```r
library(stickforstats)

client <- sfs_connect("https://your-instance.example.com", api_key = "your-key")

# Run ANOVA with Guardian validation
result <- sfs_anova(client, data = my_data, formula = score ~ group)

summary(result)
# Guardian confidence: 0.95
# F(2, 57) = 8.34, p = 0.0007
# eta-squared = 0.23

# Generate a publication-quality forest plot from meta-analysis
meta <- sfs_meta_analysis(client, effects = effect_sizes, variances = variances)
sfs_forest_plot(meta, file = "forest_plot.pdf")
```

---

## Compliance

StickForStats includes documentation and controls for regulated environments:

| Document | Scope |
|----------|-------|
| [SOC 2 Type II Controls](compliance/SOC2_Type_II_Controls.md) | Security, availability, processing integrity, confidentiality, privacy |
| [FDA 21 CFR Part 11](compliance/FDA_21_CFR_Part_11.md) | Electronic records and signatures for clinical research |
| [GDPR Data Processing Agreement](compliance/DATA_PROCESSING_AGREEMENT.md) | EU data protection compliance |
| [Security Controls Matrix](compliance/SECURITY_CONTROLS_MATRIX.md) | Security control mapping |

GDPR is also implemented at the API level with 4 dedicated endpoints for consent management, data export (DSAR), right to erasure, and privacy information disclosure.

---

## Internationalization

StickForStats supports 16 languages with 4 translation namespaces per language (common, statistics, navigation, education):

| Language | Code | Language | Code |
|----------|------|----------|------|
| English | `en` | Arabic (RTL) | `ar` |
| Spanish | `es` | Turkish | `tr` |
| Chinese | `zh` | Russian | `ru` |
| Portuguese | `pt` | Indonesian | `id` |
| French | `fr` | Thai | `th` |
| German | `de` | Vietnamese | `vi` |
| Japanese | `ja` | Polish | `pl` |
| Korean | `ko` | Hindi | `hi` |

Language is auto-detected from browser settings and can be changed at runtime. Arabic uses full RTL layout support.

---

## Validation

Numerical agreement with SciPy and statsmodels is measured by `paper/replication/reference_agreement.py`, which prints the validation table of the article: every row names its test, its reference and the measured agreement.

The statistics of the case studies are recomputed by the scripts in `paper/replication/`.

---

## What the application imports, and what the replication scripts download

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

---

## Documentation

- [API Documentation](docs/API_DOCUMENTATION.md) -- endpoint reference and usage examples
- [Deployment Guide](docs/DEPLOYMENT_GUIDE.md) -- production deployment instructions
- [Features Documentation](docs/FEATURES_DOCUMENTATION.md) -- feature reference
- [What the application imports](docs/WHAT_THE_APPLICATION_IMPORTS.md) -- the files that are imported, with their forms and limits, and the datasets that the replication scripts download
- [Preparing data for the Verifier](docs/VERIFIER_GUIDE.md) -- a guide for researchers: how to prepare a table, how a reported result is matched to its columns, which designs can be computed again, and worked examples
- [A worked genomics example](docs/WORKED_EXAMPLE_RNA_SEQ.md) -- one RNA-seq study from its accession to the exported script
- [Contributing Guidelines](CONTRIBUTING.md) -- how to contribute
- Interactive API docs at `/api/v1/schema/swagger/` (Swagger UI)
- Interactive API docs at `/api/v1/schema/redoc/` (ReDoc)

---

## Citation

If you use StickForStats in your research, please cite:

```bibtex
@misc{stickforstats2026,
  title  = {{StickForStats}: A Statistical Analysis Platform with Automatic Assumption Validation},
  author = {Bharti, Vishal and Chakraborty, Debojyoti},
  year   = {2026},
  url    = {https://github.com/visvikbharti/stickforstats_new},
  note   = {Software, version 1.3.0}
}
```

---

## Contributing

We welcome contributions. Please see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

```bash
# Development setup
cd backend
pip install -r requirements.txt
python manage.py test     # Run backend tests

cd ../frontend
npm install
npm test                  # Run frontend tests
```

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

---

## Contact

- **Author**: Vishal Bharti
- **Co-author**: Debojyoti Chakraborty
- **Email**: vishalvikashbharti@gmail.com
- **GitHub**: [github.com/visvikbharti/stickforstats_new](https://github.com/visvikbharti/stickforstats_new)
- **Issues**: [GitHub Issues](https://github.com/visvikbharti/stickforstats_new/issues)

---

**StickForStats** -- Making statistical assumptions visible, not optional.
