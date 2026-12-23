# Known issues

This file lists results that StickForStats can return and that should not be relied on, and pages
and routes that do not work or do not do what they say. It belongs to version 1.3.0. Each entry says
where, what happens, and what to do instead. What changed since version 1.2.0 is in
`docs/RELEASE_NOTES_v1.3.0.md`. "The engine" is the route `POST /api/v1/autonomous/cascade/`.

## Limits of the tests

### A Mann-Whitney test of large groups with very few distinct values rejects too often

**Where:** every Mann-Whitney result whose method reads "normal approximation with the correction
for ties" on data that hold two, three or four distinct values (scores, or counts of 0 and 1).
**What happens:** the p-value is too small there. With two distinct values and 51 values against 51,
a test at the 5% level rejects a true null hypothesis in up to 11.8% of samples; with 9 against 51,
in up to 15.0%. One value that differs from the other 59, and stands in the group of 9, gets p =
0.020, where the exact value is 0.30. **Instead:** for two distinct values, cross-tabulate the
groups and the values and use Fisher's exact test. For three or four, do not read a p-value near the
level as a decision.

### A rank test reads a value as it is written with 12 significant digits

**Where:** the Mann-Whitney, the Kruskal-Wallis and the Friedman test, Spearman's rank correlation
and Kendall's tau, on their routes and through the engine. **What happens:** values that differ only
from their 13th digit on are one rank. Times in seconds since 1970 with three decimals have 13
digits, and three of them that lie one millisecond apart can be one value (1733312345.678, .679 and
.680 are). Data without two different values in this reading stop the test. Nine values between
1.000000000001 and 1.000000000004 are written alike with 12 significant digits: a rank test of them
is answered with status 422 and the sentence "Values that differ only beyond their first 12
significant digits are one value for a rank test: it reads no more of a value. If those differences
are real, measure the data from an origin that shows them within 12 digits (times, for instance,
from the first of them) and request the test again." **Instead:** send such times in whole
milliseconds, or measured from the first of them.

### The chi-square test of a 2 x 2 table is computed without a continuity correction

**Where:** `POST /api/v1/categorical/chi-square/independence/` and the engine. **What happens:**
without the correction the test can reject a true null hypothesis more often than its level says.
Counted over every table of two groups of 10 to 100 subjects with one proportion of 0.1 to 0.5: in
the 33 designs in which the chi-square test runs for at least half of the samples, a test at the 5%
level rejects in at most 6.1% of the samples in which it runs. With the correction it rejects in at
most 4.0% of them. **Instead:** where the corrected value is wanted, send the table to the first
route with `"yates_correction": true`; the answer names the method.

### Fisher's exact test of a very large table is not computed

**Where:** `POST /api/v1/categorical/fishers/`, and the tab of categorical tests of the analysis
hub. **What happens:** a table of 50,400 observations ([[8000, 16000], [12000, 14400]]) is counted;
one of 51,030 ([[8100, 16200], [12150, 14580]]) is answered 422 with a sentence that says how large
the count would be, and nothing is computed for it. A table with few observations in a row or a
column is counted whatever its total is. The interval of the odds ratio is a Wald interval at the
95% level whatever `alpha` is, and none is reported for a table with a cell of zero. **Instead:**
for a table that is answered 422, use the chi-square test of independence.

### From 10 pairs on, the p-value of a rank correlation can be an approximation

**Where:** Spearman's rho and Kendall's tau, on `POST /api/v1/stats/correlation/` and through the
engine. **What happens:** every ordering is counted for 3 to 9 pairs. Spearman's p-value from 10
pairs on without tied values, or with so few of them that the orderings cannot be listed, and
Kendall's from 50 pairs on, or from 10 pairs on with such tied values, are approximations, and the
answer names the method (`p_value_method`). For 10 pairs, counted over all 3,628,800 orderings,
without tied values and for five patterns of tied values, a test at a nominal 5% has a true level
between 5.35% and 5.73% for Spearman's rho, and between 4.46% and 5.74% for Kendall's tau. Far in
the tail the t approximation is too small by more than that: 10 pairs without tied values in which
one neighbouring pair is exchanged get p = 0.00000055, and the count gives 0.0000055. A rank
correlation of 3 or 4 pairs cannot reach p = 0.05, and nothing says so before the test runs.
**Instead:** from 10 pairs on, read a p-value of Spearman's rho that lies near the level as an
approximation.

### The check for a value that lies far from the others looks for one value in each sample

**Where:** Guardian's check for outliers, on the t-tests, the analyses of variance and Pearson's
correlation. **What happens:** the check looks for one value in each sample, so two far values on
the same side can hide each other. A sample of fewer than 3 different values is not looked at:
fourteen values of 0 and one of 500 are answered "only 2 distinct values", and no far value is
reported. **Instead:** look at a plot of the data beside the answer.

### The comparisons of the Tukey and the Games-Howell test hold no p-value

**Where:** `POST /api/v1/stats/anova/` with `post_hoc`. **What happens:** a comparison of the Tukey
test holds the statistic q, and one of the Games-Howell test holds t and its degrees of freedom.
Neither holds a p-value or a decision. The `adjusted_p_value` of a Bonferroni comparison can be
above 1. The Scheffe test decides at the level 0.05, whatever level the request names. **Instead:**
the p-value follows from the studentized range distribution: for the Tukey test from q and the
degrees of freedom within groups, for the Games-Howell test from t times the square root of 2 and
the degrees of freedom of the comparison (in SciPy, `scipy.stats.studentized_range.sf(q, k, df)`).
Read an adjusted p-value above 1 as 1.

## Pages

### The question box answers no question: this version cannot read one

**Where:** `/smart-analysis` and its route, `POST /api/v1/autonomous/query/`. **What happens:** a
question is not read and nothing is analysed. The route answers every request with status 501 and
one sentence: "This version cannot read a question, so nothing was analysed. Run the test you want
on its own page." The page shows that sentence, and says before a file is uploaded that no question
is answered. The upload and the summary of the variables work as before. The R client and the Python
client of PyPI (version 0.4.0) still have a call for a question, and get that sentence. **Instead:**
run the test you want on its own page, for example in the analysis hub
(`/statistical-analysis-tools`), or through the route of that test.

### The Guided Wizard runs no analysis

**Where:** the tab "Guided Wizard" of `/smart-analysis`. **What happens:** the wizard asks for a
goal, a file and the variables, and names a test. The button "Run Analysis" sends nothing to the
server and runs nothing. The next step, "Results", then says "No results yet. Go back to the
Analysis step and click "Run Analysis"." **Instead:** run the test on its own page.

### The manuscript check reads a t-test from the sentence that holds it, and from one form of table

**Where:** `/manuscript-verifier`, `POST /api/v1/verify/analyze/` and `POST /api/v1/verify/bundle/`.
**What happens:** only the sentence that holds the statistic is read. A test that is named once in
the Methods section is not read there. When more than one t-test reproduces the statistic, or none,
the test is "not determined": the claim is VERIFIED or DISCREPANT by its number and names no test
(`recomputed.determined_by`). The check links a table with one column of values and one column of
two groups. A table with one column for each occasion is not linked: a paired t-test of such a table
gets INSUFFICIENT_DATA. **Instead:** for a paired t-test, give the table with one column of values
and one column of the occasion, with the subjects in the same order in both occasions.

### The report of the manuscript check does not say that rows were left out

**Where:** the table of claims, for a test that was re-run on a data file with missing values.
**What happens:** the server re-runs the test on the complete rows and adds a note to the claim. The
page shows a claim's notes only when they report a conflict, so this note is not shown. In the
column "Reported p", a reported "p < .001" is printed as "0.0010". **Instead:** read the notes of
each claim in the answer of the API (`claims[].notes`), and the reported p-value in the manuscript.

### A figure image or a scanned PDF is not read

**Where:** a bundle of the manuscript check that holds a figure as an image, or a manuscript that is
a scan without a text layer. **What happens:** the page asks for "figure images" and names "PNG /
JPEG / TIFF", and no picture is read: the report is made from the other files. A statistic that is
printed only in a figure is not among the claims of the report. A scanned PDF as the only manuscript
is refused. **Instead:** give the manuscript as a file with a text layer (a PDF with text, DOCX,
LaTeX or JATS-XML), and check by hand the statistics that stand only in a figure.

### A paired or a one-sample t-test shows no mean difference

**Where:** `/modules/t-test-real`, and "Paired Samples t-test Results" on the Parametric Tests tab
of the analysis hub. **What happens:** on the first page the mean difference, the confidence
interval and the effect size of a paired test and of a one-sample test show a dash. In the hub the
row "Mean Difference" shows a dash too. The standard error, the t-statistic, the degrees of freedom and
the p-value are shown. **Instead:** the mean difference is the t-statistic times the standard error.

### The debugger of a paired test says that it has no numeric data

**Where:** "Debug Analysis" under the result of a paired t-test, of a Wilcoxon signed-rank test and
of a Friedman test, in the analysis hub. **What happens:** the panel is marked "CRITICAL", shows
"Data Quality POOR" and lists the issue "No numeric data available for analysis". A negative effect
size reads "Small" whatever its size. **Instead:** disregard the "CRITICAL" mark, the data-quality
line and the word under the effect size of this panel for these tests.

### Of the four rank tests, Guardian is asked about the Mann-Whitney test only

**Where:** the Non-Parametric Tests tab of the analysis hub. **What happens:** for the
Kruskal-Wallis, the Wilcoxon signed-rank and the Friedman test no Guardian check is requested: no
Guardian panel appears. **Instead:** the absence of a Guardian panel says nothing about the
assumptions of these three tests. Check them yourself.

### The regression module ends every run with "performLinearRegression is not a function"

**Where:** Module 7, "Advanced Regression Analysis", of the analysis hub. **What happens:** "Perform
Regression" shows "Error", and nothing is sent to the server. Before that, "Parse Data" shows a
Guardian panel for the typed rows, although no regression follows. **Instead:** ask the server
directly. `POST /api/v1/regression/` with `{"type": "simple_linear", "X": [...], "y": [...]}`
answers with the coefficients.

### A file of 150,000 rows replaces the Data Profiling module with the error screen

**Where:** Module 1, "Data Profiling", of the analysis hub. **What happens:** a file of 100,000 rows
is profiled. A file of 150,000 rows or more replaces the whole page with "Something went wrong",
"RangeError: Maximum call stack size exceeded". Where the limit lies differs from browser to
browser. **Instead:** profile a file of at most 100,000 rows, or a sample of the rows.

### No control chart can be asked for on the quality-control page

**Where:** `/sqc-analysis`, step 2, "Configure Chart Parameters"; and three lessons of `/sqc-learn`.
**What happens:** the "Measurement Column" menu offers no column. In lessons 2, 3 and 6 the button
that asks the server shows a red box that ends "is not a function", and no request is sent; the
lesson goes on with the numbers that the browser computes. **Instead:** ask for the chart through
the API (`POST /api/v1/sqc-analysis/quick-control-chart/`).

### Every calculator of confidence intervals asks for a project, and none can be made

**Where:** the Calculators tab of `/confidence-intervals/calculators`. **What happens:** each
calculator shows "Please select or create a project to start calculations." The Project menu is
disabled, and the page has no way to create a project. **Instead:** use the API:
`POST /api/v1/confidence-intervals/calculate/mean/`, `.../calculate/proportion/`,
`.../calculate/compare/` or `.../calculate/bootstrap/`.

### Analysing a causal graph replaces the page with the error screen

**Where:** `/modules/causal-inference`, tab "DAG Builder", and the result of the tab "Diff-in-Diff".
The page has no entry in the navigation. **What happens:** when a graph is analysed, the whole page
is replaced by "Something went wrong". On the tab "Diff-in-Diff" the boxes "Std. Error" and
"t-statistic" stay empty. **Instead:** ask the server directly:
`POST /api/v1/core/causal/dag/analyze/` for a graph, and `POST /api/v1/core/causal/did/` for the two
missing numbers (`results.std_error`, `results.t_statistic`).

### The AI advisor answers from fixed templates

**Where:** the panel "StickAI" (the button at the lower right of every page), and the routes under
`/api/v1/ai-advisor/`. **What happens:** no language model is connected. The server answers a
question with status 503, and the panel then shows a text of its own. The text is chosen by words of
the question and is not an answer to it. The tab "Methods Writer" writes its text from a template of
its own. **Instead:** read a text of the panel as a general note. It was not written for your
question or for your data.

### The test runner of a development build puts generated values to Guardian

**Where:** `/test-runner`, a page that only a development build of the client has (`npm start`);
the built client and the site do not have it, and no menu leads to it. **What happens:** at its step
"Guardian's Assumption Checks" the page puts two groups of 30 generated values to Guardian, not a
visitor's data. What Guardian's panel says at that step is said of the generated values.
**Instead:** use the page of the test (`/modules/t-test`, or the analysis hub), where Guardian is
asked about the data that were entered.

## Routes and clients

### Routes that compute a procedure of the registry and do not ask Guardian themselves

- **Where:** 13 routes: `POST /api/v1/anova/repeated-measures/`,
  `POST /api/v1/categorical/chi-square/independence/`, `POST /api/v1/regression/`,
  `POST /api/v1/regression/lasso/`, `POST /api/v1/regression/linear/`,
  `POST /api/v1/regression/logistic/`, `POST /api/v1/regression/multiple/`,
  `POST /api/v1/regression/polynomial/`, `POST /api/v1/regression/ridge/`,
  `POST /api/v1/stats/anova/`, `POST /api/v1/stats/correlation/`, `POST /api/v1/stats/regression/`,
  `POST /api/v1/stats/ttest/`.
- **What happens:** each computes one of Guardian's procedures and returns the result without the
  decision of Guardian. `POST /api/v1/stats/correlation/` puts its two columns to Guardian and
  computes nothing where a variable takes a single value (status 422), but it reads no identifiers
  (`unit_ids`) and no declarations (`matched`, `declared_independent`). A request that sends them
  gets the answer of its two columns, also where Guardian's check of the same request would stop it
  (a subject that contributes more than one row, identifiers that do not line up row by row).
  Four of the routes report checks of the assumptions in their own answer: under the option
  `check_assumptions` the routes of the t-test, of the one-way ANOVA and of the correlation, and at
  every request the route of the regression by least squares, report each check of the registry as
  Guardian's engine decides it, with its severity. They stop no test and make no report of Guardian.
- **What to do:** send the same data and the name of the test to `POST /api/guardian/check/`, and
  read its answer beside the result.

### Identifiers are compared as written

**Where:** `unit_ids`, in a request to `POST /api/guardian/check/`, to
`POST /api/v1/autonomous/cascade/` and to `POST /api/v1/nonparametric/friedman/`. **What happens:**
two observations belong to one subject when their identifiers are equal as they were written. "s1"
and "S1" are two subjects, and so are "01" and "1". A request in which one subject is written in two
such ways is read as an independent design, and a test that assumes independence runs. **Instead:**
write every subject in one spelling and one case before sending.

### The Friedman call of the Python client is refused

**Where:** the Python client (0.4.0 of PyPI, and 1.3.0 of this repository). **What happens:** the
client sends `data`, and `POST /api/v1/nonparametric/friedman/` answers such a request with status 400.
**Instead:** call the route directly, with `measurements` (one row per subject) or `groups` (one
list per condition).

### A regression with an exact fit is answered with status 500 and an empty message, or without an F test

**Where:** `POST /api/v1/regression/`, the routes under it and `POST /api/v1/stats/regression/`, for
ordinary least squares; and the tab "Regression" of `/modules/correlation-regression`. **What
happens:** an exact line with one predictor, a response that does not vary and a request of two rows
are answered with status 500 and an empty message. When the response is an exact function of two or
more predictors, the answer has an R squared of 1 and no F test, or status 500, as the arithmetic
rounds. Status 500, with an empty message or one of the arithmetic, also answers a regression that
has few rows for its predictors: up to 4 rows with one or two predictors, and up to 9 rows with three (the route fits the
model again on parts of the rows, and a part can have as many rows as coefficients). **Instead:**
look at the data for an exact fit, a response that does not vary or few rows before sending the
request again.

### Nine routes outside Guardian's procedures answer with status 500

**Where and what happens:** no request was found that these nine routes answer; each fails inside
the route, on a request of the form that it asks for, and none computes a procedure of Guardian's
registry.

- `POST /api/power/calculate/`: the route takes seven names of a test and knows none of them when it
  computes. Use the routes under `/api/v1/power/`.
- `POST /api/causal/mediation/causal/`: the route hands its service an argument that the service
  does not take.
- `POST /api/mixed/icc/` and `POST /api/mixed/lmm/fit/`: each imports two names that its package
  does not export. Use `POST /api/v1/core/mixed/icc/` and `POST /api/v1/core/mixed/lmm/fit/`.
- `POST /api/mixed/lmm/compare/` and `POST /api/mixed/lmm/diagnostics/`: the answer holds the AIC
  and the BIC of a fit by restricted maximum likelihood, which are not numbers, and cannot be
  written.
- `POST /api/v1/survival/tutorial/`: the answer holds a number that is not finite and cannot be
  written.
- `POST /api/v1/factor/determine/` and `POST /api/v1/factor/efa/`: no factor model can be fitted
  with the installed libraries.

**Until it is fixed:** these routes give no result. A test holds each of them to status 500, so that
a route which begins to answer is seen.

## What Guardian assesses, and what it does not

Guardian has rules for 18 procedures: Welch's t-test; Student's t-test (equal variances);
Mann-Whitney U test; Paired t-test; Wilcoxon signed-rank test; Sign test; One-sample t-test; Welch's
ANOVA; One-way ANOVA (equal variances); Kruskal-Wallis test; Friedman test; Repeated-measures ANOVA
(Greenhouse-Geisser corrected); Pearson correlation; Spearman rank correlation; Kendall's tau;
Chi-square test of independence; Fisher's exact test; Ordinary least squares.

**No analysis named below is one of them. Each entry below is marked "not assessed by Guardian": no
assumption behind the result is checked by Guardian, and no Guardian score, badge or verdict applies
to it.**

**What counts as an analysis:** a result that a reader could report in a paper, as a finding or as a
planning number, and that rests on assumptions about data. Every route that answers with an analysis
that is not one of the procedures above says so in every result it returns:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

The statement stands on the answers of mixed models and the intraclass correlation, Bayesian tests,
the p-curve, causal inference, survival analysis, meta-analysis, the handling of missing data, the
normality tests on request, the interval calculators, power and sample-size calculations,
corrections for multiple testing, factor analysis, principal components, the fit of a distribution,
process capability, analysis of covariance, and four routes of quality control (a control chart,
process capability, a measurement-system analysis, an acceptance-sampling plan). It stands on the
tests on ranks and on categories that are not among the procedures above: the binomial, multinomial,
goodness-of-fit, G, McNemar and Cochran's Q tests; Mood's median test, the Jonckheere-Terpstra and
Page trend tests, the post-hoc comparisons on ranks; and the effect sizes of both families.
`POST /api/v1/stats/anova/` answers a two-way design and a MANOVA with the statement, and a one-way
or a repeated-measures ANOVA without it. The regression routes answer ordinary least squares without
it, and a polynomial, logistic, ridge, lasso, robust, quantile or stepwise regression with it.
`POST /api/guardian/check/` answers the name of such an analysis with the same statement and nothing
else: no list of checks, no finding and no score.

### The "estimated p-value" of a suggested transformation is not computed from a transformation (not assessed by Guardian)

**Where:** `POST /api/guardian/transformation/suggest/`, fields `estimated_p_value` and
`expected_improvement`; and the dialog that the "Fix Data" button of a Guardian warning opens, which
shows them as "Estimated p-value" and "Expected Improvement". **What happens:** no transformation is
run for either number. For a right-skewed column of 24 values (p = 0.00000023) the estimate was
0.0000047, and the column after the recommended Box-Cox transformation has p = 0.21. **Instead:**
disregard both numbers. `POST /api/guardian/transformation/validate/` reports the p-value of a
column that was transformed.

### Mixed models: which of two models is "preferred" (not assessed by Guardian)

**Where:** `POST /api/v1/core/mixed/lmm/compare/`, fields `preferred_model`, `preference_criterion`
and `interpretation`. **What happens:** the models are fitted by REML, and the AIC and BIC of a REML
fit are not numbers: the route names the second model, with the criterion "Lower AIC (Δ = nan)".
**Instead:** do not use these fields. The log-likelihoods and the test statistic are reported as
computed.

### Mixed models: diagnostics, shrinkage factors and two older routes (not assessed by Guardian)

- `POST /api/v1/core/mixed/lmm/diagnostics/`: the summary "Model diagnostics look good - assumptions
  appear satisfied" is printed when no problem was recorded, including when a check did not run.
  Read the individual fields.
- `POST /api/v1/core/mixed/lmm/random-effects/`, field `shrinkage_factors`: every group gets the
  same factor, computed with a group size of 10 whatever the sizes of the groups are. Do not use
  this field.
- `POST /api/mixed/icc/` fails on every request: it imports two names that the package does not
  export. Use `POST /api/v1/core/mixed/icc/`.
- `POST /api/mixed/lmm/fit/` fails on every request for the same reason (two other names). Use
  `POST /api/v1/core/mixed/lmm/fit/`.

### An ICC when a variance component is estimated as negative (not assessed by Guardian)

**Where:** `POST /api/v1/core/mixed/icc/`, field `icc_value`. **What happens:** an estimate of a
variance component that comes out negative is set to zero. The coefficient is therefore never
negative, and `ICC(2,1)` and `ICC(2,k)` equal `ICC(3,1)` and `ICC(3,k)` whenever the raters' means
differ by less than chance would make them. The formulas of Shrout and Fleiss (1979) do not do this.
**Instead:** when comparing with other software, check whether a component was negative (the F
statistic is below 1, or the rater mean square is below the error mean square).

### Missing data: the mechanism label and the two imputation routes (not assessed by Guardian)

- `POST /api/v1/missing-data/detect/`, fields `pattern` and `pattern_confidence`: the label MCAR,
  MAR or MNAR comes from a rule of thumb and no test. Do not report the label as a finding.
- `POST /api/v1/missing-data/multiple-imputation/`: the imputations it returns are one imputation
  repeated, and the route returns no pooled estimate. Do not use it for multiple imputation.
- `POST /api/v1/missing-data/em/` runs chained equations and labels the result "EM Algorithm".
  `converged` is true for every request; nothing checks it.
