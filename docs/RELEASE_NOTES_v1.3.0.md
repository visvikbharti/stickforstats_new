# StickForStats v1.3.0: release notes

What changed from version 1.2.0 to version 1.3.0. Compute again a result of version 1.2.0 that falls
under a line of "Fixed". What does not work yet, and the limits of the methods, are in
`KNOWN_ISSUES.md`. "The engine" is the route `POST /api/v1/autonomous/cascade/`.

## Fixed

Each line is a number that version 1.2.0 gave wrongly for ordinary data, with one example.

- Fixed: the signed-rank test of differences that are equal on paper. Seven pairs that each differ
  by 0.3 (before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4) got p =
  0.15625 from the route and 0.171875 from the engine; both return 0.453125 in every unit.
- Fixed: the signed-rank route ranked pairs that do not differ. Nine pairs that do not differ and
  five that rise got p = 0.000122 and get 0.0625.
- Fixed: the signed-rank test of tied differences. Six positive and fifteen negative differences of
  one size got p = 0.0888 from the route and 0.0495 from the engine; both return 0.0784 now.
- Fixed: the Mann-Whitney test of tied values. [1, 1, 2] against [3, 3, 3, 4] got 0.0416 from the
  Mann-Whitney route and gets 0.0571.
- Fixed: the Mann-Whitney test of two groups of 9 to 50 values through the engine. Ten values
  against ten without overlap and without ties got 0.00018; they get 0.000011, as from the route.
- Fixed: a one-sided signed-rank request did not follow the direction it names. For ten pairs in
  which the first sample lies above the second, "greater" returned p = 1; it returns 0.00098.
- Fixed: rank tests of values that are equal on paper and not in the machine (0.1 + 0.2 and 0.3).
  The groups 0.3 (as 0.1 + 0.2), 0.5, 0.9, 1.3, 1.7; 0.3, 0.7, 1.1, 1.5, 1.9; and 0.2, 0.6, 1.0,
  1.4, 2.5 got H = 0.18 (p = 0.914) from the Kruskal-Wallis test and get H = 0.245 (p = 0.885). The
  first two of them got U = 11 (p = 0.841) from the Mann-Whitney route and get U = 10.5 (p = 0.746).
- Fixed: Spearman's p-value of few pairs, and of rows in perfect order. Four pairs in perfect order
  got p = 0 and get 0.0833; five pairs with rho = 0.9 (x 1 to 5; y 2, 1, 3, 4, 5) got 0.0374 and get
  0.0833.
- Fixed: the p-values of both rank correlations with tied values. Nine pairs (x 1, 2, 2, 4, 5, 6, 7,
  8, 9; y 2, 1, 4, 3, 6, 6, 9, 7, 8) got 0.00127 from Spearman's test and 0.00614 from Kendall's;
  they get 0.00236 and 0.00509.
- Fixed: Kendall's tau of pairs that are tied in both variables, on
  `POST /api/v1/stats/correlation/`. Ten pairs of two values each, five and five, in full agreement
  got tau = 0.56; tau-b is 1, and the route returns 1 (p = 0.0079).
- Fixed: the confidence interval of Kendall's tau could leave the range of a correlation (0.637 to
  1.363 for 16 pairs in perfect order). The intervals of Kendall's tau and of Spearman's rho are
  computed on Fisher's scale now; both differ from version 1.2.0.
- Fixed: the chi-square test of a 2 x 2 table had two p-values: the engine applied Yates' continuity
  correction without saying so. For the table [[30, 20], [25, 35]] the engine answered p = 0.0848;
  it answers 0.0555, as `POST /api/v1/categorical/chi-square/independence/` does.
- Fixed: the two chi-square routes answered `"independence": true` and `"random_sampling": true`
  under `assumptions_met` for every table, although nothing checks either. Both are `null` now;
  `expected_frequencies_ge_5` is computed as before.
- Fixed: a p-value of Fisher's exact test below one in a million came out too large on
  `POST /api/v1/categorical/fishers/`. The table [[30, 2], [3, 40]] got p = 1.1e-10 and gets
  3.0e-15.
- Fixed: the confidence interval of Cohen's d (`effect_size_ci` in the answer of
  `POST /api/v1/stats/ttest/`) was wrong in every case. For d = 0.511 and two groups of 100 it was
  -0.205 to 0.552; it is 0.229 to 0.792.
- Fixed: the engine tested one column against 0 whatever `mu0` the request held. The ten values 5.1,
  4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6 with `"test": "one_sample_t"` and `"mu0": 5` got t =
  36.21; they get t = 2.744, p = 0.0227, and `null_value` says what was tested against.
- Fixed: `POST /api/v1/nonparametric/friedman/` read conditions that were sent as `groups` as
  subjects. Three conditions on six subjects got chi-square = 14.62, p = 0.0121, the test of six
  conditions on three subjects; they get chi-square = 9.00, p = 0.0111.
- Fixed: the Friedman test of `/modules/nonparametric-real` left out a subject with a value of 0.
  For eight subjects under three conditions, the second with a 0 under the first condition, the page
  sent seven rows and the answer was the test of the seven, p = 0.00091; it sends eight, and the
  answer is the test of the eight, p = 0.00034.
- Fixed: in the analysis hub, a group coded 0 was counted with the rows whose group cell is empty. A
  table of smoking, coded 1 and 0, with eight such rows was tested as [[8, 12], [15, 13]], p = 0.35;
  it is tested as [[14, 6], [8, 12]], p = 0.057. A t-test (Student's) of a group coded 0 against a
  group "high", six values each, was computed with three rows without a group among the first six, p
  = 0.81; it is computed on the two groups, p = 0.0000044.
- Fixed: the p-value of the F test of a regression was 0 when it lay below about 1e-16. For x = 1,
  2, ..., 12 and y = 2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9 the answer
  gave F = 23212.0 on 1 and 10 degrees of freedom with `f_p_value` 0. It gives 3.6e-18 now.
- Fixed: Guardian's check of normality for a regression tested a column, not the residuals. For
  `mpg ~ wt` of R's `mtcars` (32 rows) it answered p = 0.1229, which is the Shapiro-Wilk p-value of
  the column `mpg`; the residuals of the fit give 0.1044. The check of constant variance took one
  predictor only, and the lag-1 check of rows in sequence correlated each column with itself. The
  three checks are made on the residuals of the fit, with any number of predictors, and agree with
  R 4.4.1 (Additional file 1, S1.3).
- Fixed: the manuscript check recomputed Student's t-test for a sentence that reports Welch's or a
  paired t-test with whole degrees of freedom. For two groups of 8 and 14 values, "Welch's t-test"
  and "t(16) = -6.71" were compared with t = -5.26 and called DISCREPANT; the verdict is VERIFIED.

## Changes of a default

- **The t-test route computes Welch's t-test unless it is asked for equal variances**
  (`"equal_var": true`). Version 1.2.0 answered a two-sample request to `POST /api/v1/stats/ttest/`
  that says nothing about the variances with Student's t-test. Two samples of eight values (5.1,
  4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0) got p = 0.0000933
  with 14 degrees of freedom and get p = 0.000561 with 8.33.
- **The ANOVA route computes Welch's ANOVA for a one-way request unless the classical test is
  named**: `"anova_type": "one_way_anova"` for the classical one-way F test, `"welch_anova"` for
  Welch's. Version 1.2.0 answered both names with the classical test. With a third group between the
  two above (5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4), a one-way request to
  `POST /api/v1/stats/anova/` got F(2, 21) = 23.95, p = 0.0000038 and gets F(2, 12.74) = 14.11, p =
  0.00059. A post-hoc test runs only when the request names one.
- **The p-value of a repeated-measures ANOVA is the Greenhouse-Geisser corrected one in every
  case.** In version 1.2.0 `p_value` was the uncorrected one. Three conditions on eight subjects
  (12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9; then 13.0, 10.1, 14.9, 11.8, 14.4, 10.9, 13.1,
  10.8; then 19.5, 9.0, 22.4, 11.2, 25.1, 10.4, 16.0, 8.1) got `p_value` 0.0555 and get 0.1002.
- **Exact p-values.** The signed-rank test reports an exact p-value for up to 500 non-zero
  differences, and the Mann-Whitney test when both groups have at most 50 values, or the smaller at
  most 8 and the larger at most 1,000. Both rank correlations are counted for 3 to 9 pairs. Every
  answer names its method (`p_value_method`, or `additional.method` in an answer of the engine).
- **A value that lies far from the others is a warning, and stops no test.** In version 1.2.0 one
  such value in a group of fewer than 10 values stopped Guardian's check.

### The tests that the profile of an upload suggests

No suggestion depends on a normality test of a column any more. For two groups the profile suggests
Welch's t-test and names the Mann-Whitney test beside it; for three or more it suggests Welch's
ANOVA and names the Kruskal-Wallis test; for two columns of numbers it suggests Pearson's
correlation and names Spearman's. The key `degrees_of_freedom` of a Welch's t-test of the engine was
null. It holds the Welch-Satterthwaite degrees of freedom now. The APA form gives them with two
decimals, as in "t(41.32) = 2.10".

## What left

- **The question route.** `POST /api/v1/autonomous/query/` reads no question: every request is
  answered with status 501 and one sentence, and the page `/smart-analysis` shows it.
- **The test for every gene.** `POST /api/v1/genomics/differential-expression/` and
  `POST /api/v1/genomics/volcano-plot/` are gone. The page `/genomics-analysis` sends raw counts to
  `POST /api/v1/genomics/count-models/`, which fits edgeR, DESeq2 or limma-voom.
- **Six sets of routes of quality control.** `/api/v1/sqc-analysis/control-charts/`,
  `/api/v1/sqc-analysis/process-capability/`, `/api/v1/sqc-analysis/acceptance-sampling/`,
  `/api/v1/sqc-analysis/msa/`, `/api/v1/sqc-analysis/economic-design/` and
  `/api/v1/sqc-analysis/spc-implementation/` are removed, with every address under them, among them
  `economic-design/calculate_roi/`, `economic-design/compare_alternatives/`,
  `economic-design/cost_of_quality/` and `spc-implementation/industry_recommendations/`. A caller of
  one of those four has no replacement. These stay: `quick-control-chart/`, `quick-capability/`,
  `quick-sampling/`, `quick-msa/`, `simulation/` and `demo/`.
- **The route that recommended a test from the data.** `POST /api/v1/stats/recommend/` is removed,
  with the module behind it. The answer of `POST /api/v1/autonomous/profile/` keeps the key
  `recommendations`, which that module filled: it is an empty list now.
- **The choice of a correlation method from the data.** With `"auto_select": true` among its options
  it used to run normality tests and an outlier rule on the two columns of
  `POST /api/v1/stats/correlation/`. Such a request is answered 400 now: "This route does not choose
  a correlation method from the data."
- **The second recommender of a test.** `POST /api/test-recommender/recommend/`,
  `POST /api/test-recommender/check-assumptions/` and `POST /api/test-recommender/run-test/`: The
  three routes are removed, with the module behind them. The route that uploaded a table for them,
  `POST /api/test-recommender/upload-data/`, is removed as well. It kept the whole table in the
  cache for up to one hour, for a caller who was signed in; nothing read the table back any more,
  and no page called the route. The privacy page no longer has the sentence on it.
- **Advice to run another test.** `recommendations` in the answers of the t-test route and the ANOVA
  route no longer tells a caller to run another test after a check of normality, of equal variances
  or for outliers.
- **Options and names that are refused with status 400**: `zero_method` "pratt" or "zsplit",
  `correction` true and `use_continuity` false on the two rank-test routes; the post-hoc tests
  `dunnett`, `sidak`, `holm` and `lsd`; an `anova_type` that the route does not know; and the field
  `data` on the Friedman route.
- **Two computations in the browser.** The page `/statistics/advanced-tests` asks the server for the Mann-Whitney test, and the
  hub's tab "Repeated Measures ANOVA" points to `/modules/anova`; each computed a result of its own before.
- **Fields of a repeated-measures ANOVA.** Gone from the answer: `sphericity`, `recommended_p_value`
  and `recommended_p_basis`. The key `partial_eta_squared` held the generalized eta-squared, and is
  called `generalized_eta_squared` now.

## For a caller of the API and for a user of the Python client

### The unit of analysis

`POST /api/guardian/check/`, its two exports and `POST /api/v1/autonomous/cascade/` read four
fields:

- `unit_ids`: which unit each observation comes from, one list of identifiers for each column;
- `matched`: row i is the same unit in every column;
- `declared_independent`: every row is a different unit;
- `outcome_type`: "continuous", "ordinal", "count" or "binary".

A test whose design the request contradicts does not run: Welch's t-test on columns that are
declared `matched`, for one. A request that is stopped is answered, not refused: The check answers
with `"status": "blocked"`, and the engine's route with `"result": null`; `notes` gives the reason.
`matched` and `declared_independent` hold `true` or `false`, and anything else is answered 400.
Identifiers are compared as written (`KNOWN_ISSUES.md`).

### The columns of a regression

A request for ordinary least squares to `POST /api/guardian/check/` and to
`POST /api/v1/autonomous/cascade/` holds the outcome in its first column and the predictors in the
others. Version 1.2.0 read the first of two columns as the predictor. For `mtcars` sent as
`[mpg, wt]` the engine's route answers the fit of `mpg` on `wt` (slope -5.3445, intercept
37.2851); version 1.2.0 answered the fit of `wt` on `mpg` (slope -0.1409, intercept 6.0473).

### Routes that ask Guardian before they compute

`POST /api/v1/nonparametric/mann-whitney/`, `POST /api/v1/nonparametric/wilcoxon/`,
`POST /api/v1/nonparametric/sign/`, `POST /api/v1/nonparametric/kruskal-wallis/`,
`POST /api/v1/nonparametric/friedman/` and `POST /api/v1/categorical/fishers/` put each request to
Guardian first, as `POST /api/guardian/check/` would be asked for their test.

- The answer holds what it held, and with it `procedure`, `test_name` and the decision under
  `guardian`. The four fields above and `alpha` are read as the check reads them (Fisher's route
  reads `declared_independent` and `alpha`).
- A request that the decision stops is answered with status 422: `error` holds the sentence of the
  decision, `results` is null and `guardian` holds the decision. Two groups that are declared
  `matched` are stopped on the Mann-Whitney route, for one.
- A `null` among the values is a missing value: it is left out, and the decision says so. Anything
  else in the place of a number is answered 400.
- The Friedman route reads `measurements` as one row per subject and `groups` as one list per
  condition, and `read` in the answer says how the request was read.
- A rank test reads a value as it is written with 12 significant digits. Data that this leaves
  without variation stop the test, with status 422 and a sentence that says so (`KNOWN_ISSUES.md`).

The t-test route and the ANOVA route name the test that ran (`procedure`, `test_name`) and report
equal variances and a value that lies far from the others with it (`assumptions`).

### Answers that say "not assessed by Guardian"

Guardian has rules for 18 procedures. Every route that answers with another analysis says so in each
result it returns:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

These results gain the key `guardian`, and nothing else in them changes: power and sample size,
corrections for multiple testing, the tests of normality before and after a transformation, the
tests on ranks and on categories that are not Guardian procedures, analysis of covariance, factor
analysis, principal components, the fit of a distribution, process capability, four routes of
quality control and stored interval results; a two-way design and a MANOVA on
`POST /api/v1/stats/anova/`; and a regression that is not ordinary least squares.
`POST /api/guardian/check/` answers the name of such an analysis with the statement and nothing
else.

### The two tools for manuscripts

The Analyzer gives no grade and no assessment of a manuscript. Four things change in what it answers:

- `sqs_grade` and `overall_assessment` hold `null`. They held a letter from A to F and one of "pass",
  "minor_issues", "major_issues" and "critical". The fields stay, in `POST /api/v1/manuscript/analyze/`,
  in the report of a stored submission, in the two batch routes and in the body of the webhook; so does
  `grade` in the answer of the reporting checklist. In the signed body of a receipt `sqs_grade` is an
  empty text.
- `consistency_rate` is `null` where no claim was computed again. It was 0, and the page printed 0%.
- The title of a finding on a category of the reporting checklist gives its points, for example
  "Guideline Compliance: 3 of 15 points (20%)". It read "Poor Guideline Compliance score (20%)".
- A file in a form that is not taken is answered with the seven forms that are: `.pdf`, `.tex`,
  `.latex`, `.docx`, `.txt`, `.xml` and `.nxml`, up to 25 MB.

### The checks of the assumptions in the answer of four routes

Under `check_assumptions` the routes of the t-test, of the one-way ANOVA and of the correlation, and the route of the
regression at every request, report the checks of Guardian's registry for the test that runs, as its engine decides them: each
with `status`, `is_met`, `severity`, `test_name`, `test_statistic`, `p_value` and `message`. They stop no test.

- t-test: `assumptions.normality` (of the differences for a paired request) replaces `normality_data1` and `normality_data2`;
  `sample_size` is gone. One-way ANOVA: `assumptions.normality` replaces `normality_group_1` and the following.
- Correlation: `normality`, `linearity` and `outliers` for Pearson's, `monotonic_relationship` (not evaluated) for the rank
  correlations; `x_normality`, `y_normality`, `x_outliers` and `y_outliers` (a rule of 1.5 interquartile ranges) are gone.
- Regression by least squares: `assumptions` is new, and `assumptions_met` holds `independence`, `linearity`,
  `homoscedasticity`, `residual_normality` and `serial_independence`, each true, false or null. It held `"linearity": true` for
  every request, which nothing computed, and graded the others by rules of the route: those numbers stay under `diagnostics`,
  and its flags for heteroscedasticity, autocorrelation and normality are `null`, with their three warnings gone.
- The correlation route answers faster: it made Guardian's report with its pictures at every request and used only its stop.

### Texts of answers that were written again

No key, no route and no stored value has another name; these texts say what the software does and no more: the descriptions
in the schema of the API (they no longer name a precision or a language model as a property of every answer); the methods paragraph and the README
of a reproducibility bundle, which named "StickForStats v1.5.0" and name the version that runs; the details of a bundle's check
("hash matches", "reproduces", "Checked k of n"); the plan of the question path, which names Grubbs' test for outliers; the
caption of a LaTeX table; the label "Name a Test That Fits" of one action; the head "Outcomes of the claims" of the client's table.
The field `precision` held one text in every answer of the categorical, non-parametric, power and descriptive routes (a number in the ANCOVA route and for the two rank correlations); it now says which numbers of that answer are computed in decimal arithmetic and which in double precision (`backend/core/precision_of_an_answer.py`).

### The Python client

Version 0.4.0 of the Python client, the one on PyPI, reads `passed` and `confidence` from what an
answer holds under `guardian` or `guardian_report`. No version of the server sent them, so that
client showed a passed check and a confidence of 1.0 whatever Guardian had found. The answers hold
both now: `passed` is `true` only where the requested test runs, every one of its assumptions was
assessed and none was violated; `confidence` is `confidence_score` where the answer has a score.
`status`, `assumptions_satisfied` and `confidence_score` remain the fields to read. The Python
client of this repository (`sdk/python`) is version 1.3.0 and reads them alone; its call of a
question in plain English has left it. It goes to PyPI after the release of version 1.3.0; until it
is there, it is installed from a copy of the repository.
