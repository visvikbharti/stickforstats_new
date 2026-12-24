# StickForStats API Documentation

**Version of the software**: 1.3.0. Where a heading below says "v2.0", it names the second generation of the API and no release of the software.

> Developer reference for the StickForStats High-Precision Statistical Analysis API.
> The endpoints are listed below by category.

**Base URL**: `http://localhost:8000/api/v1/`

**Authentication**: Session-based (default), API key via `X-API-Key` header (journal/platform endpoints), Stripe webhook signature (billing webhook).

**Content Type**: `application/json` unless noted. File uploads use `multipart/form-data`.

**Versioning**: All endpoints are under `/api/v1/`. The prefix is included in paths below.

---

## Table of Contents

1. [Statistical Tests](#1-statistical-tests)
2. [Guardian System](#2-guardian-system)
3. [Autonomous Analysis](#3-autonomous-analysis)
4. [Manuscript Analysis](#4-manuscript-analysis)
5. [Reporting checklist score (rule-based)](#5-reporting-checklist-score-rule-based)
6. [AI Advisor](#6-ai-advisor)
7. [Data Management](#7-data-management)
8. [User Management & Platform](#8-user-management--platform)
9. [Site Licensing](#9-site-licensing)
10. [Plugin Marketplace](#10-plugin-marketplace)
11. [GDPR Compliance](#11-gdpr-compliance)
12. [Journal Integration & Analytics](#12-journal-integration--analytics)
13. [Specialized Modules](#13-specialized-modules)
14. [System](#14-system)

---

## Authentication

| Method | Header | Used By |
|--------|--------|---------|
| Session cookie | `Cookie: sessionid=...` | Browser/frontend |
| API Key | `X-API-Key: <key>` | Journal submissions, platform API |
| Stripe Signature | `Stripe-Signature: <sig>` | Billing webhooks |

Most analytical endpoints are publicly accessible (no auth required). Platform, GDPR, and journal endpoints require authentication as noted per-endpoint.

---

## Error Handling

All endpoints return consistent error responses:

```json
{
  "error": "Error message",
  "detail": "Detailed error description",
  "code": "ERROR_CODE",
  "timestamp": "2026-01-15T10:30:00Z",
  "request_id": "req_abc123"
}
```

**Common HTTP Status Codes**:

| Code | Meaning |
|------|---------|
| 200 | Success |
| 201 | Created |
| 400 | Bad Request / Validation Error |
| 401 | Authentication Required |
| 403 | Forbidden (insufficient permissions) |
| 404 | Not Found |
| 429 | Rate/Tier Limit Exceeded |
| 500 | Internal Server Error |
| 501 | Not Implemented (database models unavailable) |

---

## Rate Limits

| Endpoint Category | Limit |
|-------------------|-------|
| Standard endpoints | 1,000 requests/hour per IP |
| File uploads | 100 requests/hour per IP |
| Heavy computations (power, regression, meta-analysis) | 50 requests/hour per IP |
| Batch operations | 10 requests/hour per IP |
| Data profiling | 100 requests/hour per IP |

---

## 1. Statistical Tests

Statistical tests. All test endpoints accept `POST` with JSON data and return results including test statistics, p-values, effect sizes, confidence intervals, and APA-formatted strings.

### Core Statistical Tests

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/stats/ttest/` | Independent/paired/one-sample t-test |
| POST | `/api/v1/stats/anova/` | One-way / two-way ANOVA |
| POST | `/api/v1/multivariate/manova/` | MANOVA (alias for ANOVA with `anova_type=manova`) |
| POST | `/api/v1/anova/repeated-measures/` | Repeated measures ANOVA (alias) |
| POST | `/api/v1/stats/ancova/` | Analysis of covariance |
| POST | `/api/v1/stats/correlation/` | Pearson, Spearman, Kendall, point-biserial |
| POST | `/api/v1/stats/regression/` | Simple regression (OLS) |
| POST | `/api/v1/stats/descriptive/` | Descriptive statistics (mean, median, SD, skewness, kurtosis) |
| POST | `/api/v1/stats/comparison/` | Side-by-side comparison of two analyses |

#### Example: T-Test

**Request**:
```json
POST /api/v1/stats/ttest/
{
  "test_type": "two_sample",
  "data1": [23.1, 25.4, 22.8, 24.5, 26.1, 23.9],
  "data2": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9],
  "alternative": "two-sided"
}
```

`test_type` is `"one_sample"`, `"two_sample"` or `"paired"`. A two-sample request is Welch's
t-test. Student's t-test, which pools the two variances, is computed when the request asks for
equal variances with `"equal_var": true`. For one sample, `"mu"` holds the value to test against.

**Response** (200), shortened:
```json
{
  "test_type": "two_sample",
  "procedure": "welch_t",
  "test_name": "Welch's t-test",
  "high_precision_result": {
    "t_statistic": "-5.276573450468614...",
    "p_value": "0.0003606671115023805...",
    "df": "9.989459928908296",
    "mean1": "24.3",
    "mean2": "28.3",
    "mean_difference": "-4.0",
    "ci_lower": "-5.689321740345479...",
    "ci_upper": "-2.310678259654520...",
    "ci_level": 0.95,
    "cohens_d": -3.0464311020268875
  },
  "assumptions": {
    "equal_variance": {
      "procedure": "welch_t",
      "reported_as": "information",
      "reason": "Not an assumption of Welch's test.",
      "counterpart": null,
      "status": "satisfied",
      "is_met": null,
      "severity": null,
      "test_name": "Brown-Forsythe (median-centred Levene)",
      "test_statistic": 0.0,
      "p_value": 1.0,
      "message": ""
    }
  },
  "recommendations": []
}
```

`procedure` is the name of the test in the Guardian registry and `test_name` its label. The
block on equal variances says what that check is for the test that ran: `"information"` for
Welch's t-test, where equal variances are no assumption, and `"assumption"` for Student's t-test,
where the block also holds the reason and names `welch_t` in `counterpart`. The answer also
holds the checks of normality, a comparison with standard precision, and `effect_size_ci`, the
interval of Cohen's d from the noncentral t distribution. `assumptions.outliers` is the check for
a value that lies far from the others, as Guardian's engine reports it for the test that ran:
Grubbs' test of each sample, with `status`, `p_value`, the sentence of the finding (`message`) and
its advice (`recommendation`). A finding is a warning, and `recommendations` names no other test
because of it.

#### Example: One-way ANOVA

**Request**:
```json
POST /api/v1/stats/anova/
{
  "anova_type": "one_way",
  "groups": [
    [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0],
    [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4],
    [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]
  ],
  "post_hoc": "games_howell"
}
```

`anova_type` names a design or a test. `"one_way"`, or no type, is the one-way design, and it is
computed with Welch's ANOVA. `"welch_anova"` names that test, and `"one_way_anova"` names the
classical one-way F test, which pools the variances of the groups. The other types are `"two_way"`,
`"repeated_measures"` and `"manova"`. A type the route does not know is answered with status 400
and this list.

`post_hoc` is optional: `"tukey"`, `"bonferroni"`, `"scheffe"` or `"games_howell"`. A post-hoc test
runs only when the request names one, and it runs as named. Another name is answered with status
400 and the four names.

**Response** (200), shortened:
```json
{
  "anova_type": "one_way",
  "procedure": "welch_anova",
  "test_name": "Welch's ANOVA",
  "high_precision_result": {
    "f_statistic": "14.1057234520...",
    "p_value": "0.000588603619902...",
    "df_between": 2,
    "df_within": 12.739530576861515,
    "ss_between": "54.6658333333...",
    "ss_within": "23.9637499999...",
    "eta_squared": "0.695232392388...",
    "omega_squared": "0.656676725257...",
    "cohen_f": "1.51036042083...",
    "effect_sizes_note": "Eta squared, omega squared and Cohen's f are computed from the sums of squares of the classical one-way table, whichever F test ran.",
    "observed_power": null,
    "observed_power_note": "Observed power belongs to the classical F test. It is not reported with Welch's ANOVA.",
    "table_note": "The sums of squares and the mean squares are those of the classical one-way table. Welch's F is not their ratio: it weights each group by its size over its variance, and its second degrees of freedom are estimated from the data."
  },
  "assumptions": {
    "homogeneity": {
      "procedure": "welch_anova",
      "reported_as": "information",
      "reason": "Not an assumption of Welch's ANOVA.",
      "counterpart": null,
      "status": "violated",
      "is_met": null,
      "severity": null,
      "test_name": "Brown-Forsythe (median-centred Levene)",
      "test_statistic": 7.249866143137609,
      "p_value": 0.00403588958770411,
      "message": "Variances differ (ratio 12.62, p = 0.0040)."
    }
  },
  "post_hoc": {
    "name": "games_howell",
    "assumes_equal_variances": false
  },
  "post_hoc_results": {
    "Group_1_vs_Group_2": {
      "mean_difference": "0.475",
      "t_statistic": "1.87996429068...",
      "df": "13.8708220765...",
      "standard_error": "0.252664373654..."
    }
  },
  "metadata": {
    "version": "1.0.0",
    "f_statistic_and_p_value": {
      "precision": "double precision (float64)",
      "algorithm": "Welch's ANOVA"
    },
    "sums_of_squares_mean_squares_and_effect_sizes": {
      "precision": 50,
      "algorithm": "high_precision_decimal"
    }
  },
  "recommendations": []
}
```

`procedure` is the name of the test in the Guardian registry and `test_name` its label. With
Welch's ANOVA, `f_statistic`, `p_value` and `df_within` are Welch's, computed in double precision;
the sums of squares, the mean squares and the effect sizes are those of the classical one-way
table, computed with 50 digits, and `metadata` says which is which. The block on equal variances
(`assumptions.homogeneity`) says what that check is for the test that ran: `"information"` for
Welch's ANOVA, and `"assumption"` for the classical test, where the block also holds the reason
and names `welch_anova` in `counterpart`. For a one-way request `assumptions.outliers` is the
check for a value that lies far from the others, as Guardian's engine reports it, in the form it
has in the answer of the t-test.

`post_hoc` names the post-hoc test and says whether it assumes equal variances. Tukey, Bonferroni
and Scheffe do, as they are computed here: their error term is the pooled mean square of the
classical table. Games-Howell does not. When Welch's ANOVA ran with one of the three,
`post_hoc.note` holds one sentence that says so and names the two consistent requests. The other
comparisons of `post_hoc_results` are left out above. A comparison of the Bonferroni test holds a
p-value and its adjusted value; one of the Scheffe test a statistic, a critical value and a
decision; one of the Tukey test the statistic q; one of the Games-Howell test t, its degrees of
freedom and a standard error. The Tukey and the Games-Howell comparisons hold no p-value
(`KNOWN_ISSUES.md` says how one follows from the statistic).

Welch's ANOVA is not defined when a group has no variation. The answer then holds `null` for
`f_statistic`, `p_value` and `df_within`, and `not_defined` in `high_precision_result` says why.

### Regression Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/regression/` | General regression (auto-detect type) |
| POST | `/api/v1/regression/linear/` | Linear regression |
| POST | `/api/v1/regression/multiple/` | Multiple regression |
| POST | `/api/v1/regression/polynomial/` | Polynomial regression |
| POST | `/api/v1/regression/logistic/` | Logistic regression |
| POST | `/api/v1/regression/ridge/` | Ridge regression (L2 penalty) |
| POST | `/api/v1/regression/lasso/` | Lasso regression (L1 penalty) |

#### Example: Multiple Regression

The outcome goes into `y`, and `X` holds one row of predictors for each value of `y` (here age, dosage and weight).
A request with few rows for its predictors is answered with status 500; `KNOWN_ISSUES.md` gives the sizes.

**Request**:
```json
POST /api/v1/regression/multiple/
{
  "type": "multiple_linear",
  "X": [
    [30, 100, 70],
    [45, 150, 85],
    [52, 120, 77],
    [38, 180, 92],
    [61, 90, 68],
    [27, 160, 81],
    [49, 140, 74],
    [33, 110, 88],
    [57, 170, 79],
    [41, 130, 83],
    [36, 95, 72],
    [64, 155, 90]
  ],
  "y": [45.2, 52.1, 47.9, 58.3, 41, 55.6, 50.2, 48.8, 56.9, 51.3, 44.1, 57.7]
}
```

The answer holds the coefficients (`X1`, `X2`, `X3`) with their standard errors, p-values and intervals, the F test,
`diagnostics`, and under `assumptions` the checks of Guardian's registry for least squares, each with its statistic and p-value.

### Categorical Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/categorical/chi-square/independence/` | Chi-square test of independence |
| POST | `/api/v1/categorical/chi-square/goodness/` | Chi-square goodness of fit |
| POST | `/api/v1/categorical/fishers/` | Fisher's exact test |
| POST | `/api/v1/categorical/mcnemar/` | McNemar test (paired proportions) |
| POST | `/api/v1/categorical/cochran-q/` | Cochran's Q test |
| POST | `/api/v1/categorical/g-test/` | G-test (log-likelihood ratio) |
| POST | `/api/v1/categorical/binomial/` | Binomial test |
| POST | `/api/v1/categorical/multinomial/` | Multinomial test |
| POST | `/api/v1/categorical/effect-sizes/` | Cramer's V, Phi, Odds Ratio |

#### Example: Chi-Square Independence

**Request**:
```json
POST /api/v1/categorical/chi-square/independence/
{
  "contingency_table": [[50, 30], [20, 40]],
  "alpha": 0.05
}
```

The test is Pearson's chi-square without a continuity correction, for a table of any size, and the
answer says so: `results.method` is "Pearson's chi-square, no continuity correction" and
`results.continuity_correction` is `false`. The engine behind `/api/v1/autonomous/cascade/`
computes the same test and reports the same p-value for the same table. With
`"yates_correction": true` in the request, a 2 x 2 table is tested with Yates' correction, and
`results.method` is "Pearson's chi-square, with Yates' continuity correction". The field holds
`true` or `false`; anything else is refused with status 400.

### Nonparametric Tests

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/nonparametric/mann-whitney/` | Mann-Whitney U test |
| POST | `/api/v1/nonparametric/wilcoxon/` | Wilcoxon signed-rank test |
| POST | `/api/v1/nonparametric/kruskal-wallis/` | Kruskal-Wallis H test |
| POST | `/api/v1/nonparametric/friedman/` | Friedman test |
| POST | `/api/v1/nonparametric/sign/` | Sign test |
| POST | `/api/v1/nonparametric/mood/` | Mood's median test |
| POST | `/api/v1/nonparametric/jonckheere/` | Jonckheere-Terpstra trend test |
| POST | `/api/v1/nonparametric/page/` | Page's L trend test |
| POST | `/api/v1/nonparametric/post-hoc/` | Nonparametric post-hoc comparisons |
| POST | `/api/v1/nonparametric/effect-sizes/` | Rank-biserial r, eta-squared |

#### Example: Friedman test

Three conditions measured on six subjects.

**Request** to `POST /api/v1/nonparametric/friedman/`:
```json
{
  "groups": [
    [7.0, 9.9, 8.5, 5.1, 10.3, 6.2],
    [5.3, 5.7, 4.7, 3.5, 7.7, 4.4],
    [4.9, 7.6, 5.5, 2.8, 8.4, 3.9]
  ]
}
```

The data are sent in one of two fields. `groups` holds one list for each condition, and the i-th
value of each list belongs to the i-th subject. `measurements` holds one row for each subject. A
request that sends both is answered 400, and so is one that sends `data`. `unit_ids` (one list for
each condition), `matched`, `declared_independent`, `outcome_type` and `alpha` are read as in a
request to `POST /api/guardian/check/`.

**Response** (200), shortened:
```json
{
  "success": true,
  "results": {
    "test_statistic": "9.000000000000000000000000000000000000000000000002",
    "p_value": "0.011108996538242308",
    "sample_sizes": [
      6,
      3
    ],
    "effect_size": "0.75000000000000000000000000000000000000000000000017",
    "mean_ranks": {
      "group_1": "3.0",
      "group_2": "1.5",
      "group_3": "1.5"
    }
  },
  "procedure": "friedman",
  "test_name": "Friedman test",
  "read": {
    "field": "groups",
    "conditions": 3,
    "subjects": 6
  },
  "guardian": {
    "can_proceed": true,
    "status": "clear",
    "selected": "friedman",
    "design": [
      {
        "assumption": "matching_complete",
        "status": "satisfied",
        "basis": "declared, read from the requested test, not verified",
        "message": "Matching was read from the requested test, which is a paired or blocked test. It was not declared separately and it was not verified."
      }
    ],
    "violations": [],
    "notes": []
  }
}
```

`read` says how the request was read. `guardian` holds Guardian's decision for the request, as
`POST /api/guardian/check/` answers it; the route asks Guardian before it computes, and the test is
computed on the subjects that the decision read. When the decision is that the test does not run
(two conditions, for example), the status is 422: `error` holds the sentence of the decision,
`results` is null and `guardian` holds the decision.

`POST /api/v1/nonparametric/mann-whitney/` asks Guardian in the same way, for the two groups it is
sent as `group1` and `group2`. Its answer holds `procedure`, `test_name` and `guardian` beside what
it held, and a request that the decision stops is answered 422. So does `POST
/api/v1/nonparametric/kruskal-wallis/`, for the groups it is sent as `groups`, as a list or by
name. A missing value among them is left out; with `"nan_policy": "raise"` such a request is
answered 400.

`POST /api/v1/nonparametric/wilcoxon/` and `POST /api/v1/nonparametric/sign/` ask Guardian in the
same way. Sent `x` and `y`, a request is read as the statement that the i-th values of the two come
from one unit, and the decision says that this was read from the requested test. Sent `x` alone, it
is one column of differences: it runs, and the decision notes that independence was not assessed,
unless the request sends `"declared_independent": true` or `unit_ids`. A pair with a missing value
is left out.

`POST /api/v1/categorical/fishers/` asks Guardian as well, for the table of counts it is sent as
`table` or as `contingency_table`. Its `alternative` is `"two-sided"`, `"greater"` or `"less"`, and
another value is answered 400. The p-value is counted in whole numbers over every table that has
the margins of the one sent, and `results.method` says so. A table that is not 2 x 2, a table with a
row or a column of zeros, and a table too large for that count are answered 422.

### Power Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/power/t-test/` | Power calculation for t-test |
| POST | `/api/v1/power/sample-size/t-test/` | Required sample size for t-test |
| POST | `/api/v1/power/effect-size/t-test/` | Detectable effect size for t-test |
| POST | `/api/v1/power/anova/` | Power calculation for ANOVA |
| POST | `/api/v1/power/correlation/` | Power calculation for correlation |
| POST | `/api/v1/power/chi-square/` | Power calculation for chi-square |
| POST | `/api/v1/power/curves/` | Generate power curves |
| POST | `/api/v1/power/allocation/` | Optimal sample allocation |
| POST | `/api/v1/power/sensitivity/` | Sensitivity analysis |
| POST | `/api/v1/power/report/` | Comprehensive power report |
| GET | `/api/v1/power/info/` | Available power analysis methods |

#### Example: Power for T-Test

**Request**:
```json
POST /api/v1/power/t-test/
{
  "effect_size": 0.5,
  "sample_size_per_group": 30,
  "alpha": 0.05,
  "alternative": "two-sided"
}
```

**Response** (200):
```json
{
  "power": 0.8507,
  "effect_size": 0.5,
  "sample_size_per_group": 30,
  "alpha": 0.05,
  "interpretation": "Power of 0.85 indicates 85% chance of detecting the effect",
  "recommendations": [
    "Current sample size provides adequate power (> 0.80)",
    "Consider increasing to n=40 per group for 90% power"
  ]
}
```

---

## 2. Guardian System

<!-- guardian-check:start -->
Guardian checks the assumptions of the test you request and reports what it finds. It does not choose a test from a normality test. It has rules for 18 procedures (`backend/core/guardian/procedures.py`): Welch's t-test, Student's t-test (equal variances), Mann-Whitney U test, Paired t-test, Wilcoxon signed-rank test, Sign test, One-sample t-test, Welch's ANOVA, One-way ANOVA (equal variances), Kruskal-Wallis test, Friedman test, Repeated-measures ANOVA (Greenhouse-Geisser corrected), Pearson correlation, Spearman rank correlation, Kendall's tau, Chi-square test of independence, Fisher's exact test, Ordinary least squares. A request that names another analysis is answered "not assessed by Guardian".

**Base path**: `/api/guardian/` (served via `core.guardian.urls`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/guardian/check/` | Does the requested test run on these data, and what the checks found |
| POST | `/api/guardian/validate/normality/` | Normality of one column: a diagnostic, not a decision about a test |
| POST | `/api/guardian/detect/outliers/` | Detect outliers in data |
| GET | `/api/guardian/requirements/` | The checks of every procedure (sign-in required) |
| GET | `/api/guardian/requirements/<test_type>/` | The checks of one procedure (sign-in required) |
| POST | `/api/guardian/export/pdf/` | The answer of the check for the same request, as a PDF |
| POST | `/api/guardian/export/json/` | The answer of the check for the same request, as a JSON report |
| GET | `/api/guardian/health/` | Guardian subsystem health check |
| POST | `/api/guardian/transformation/suggest/` | Suggest data transformations for violations |
| POST | `/api/guardian/transformation/apply/` | Apply a suggested transformation |
| POST | `/api/guardian/transformation/validate/` | Validate transformation effectiveness |
| POST | `/api/guardian/transformation/export-code/` | Export transformation as R/Python code |

**The checks.** A report names its checks as follows: `independence`, `outcome_type`, `normality`, `outliers`, `variance_homogeneity`, `rank_resolution`, `similar_shapes`, `linearity`, `expected_frequencies`, `table_is_2x2`, `homoscedasticity`, `serial_independence`. Which of them are made depends on the procedure.

**The score.** `confidence_score` is a display heuristic, not a statistic: 1 - (sum of the weights of the findings) / (3.6 x the number of findings), with the weights critical 3, warning 2 and minor 1, and 1.0 when nothing was found. It is `null` unless the test runs and every assumption of the procedure was assessed.

A request could hold `"expert_mode": true` up to version 1.2.0, and a test then ran in spite of a critical finding. No finding stops a test any more, so the mode no longer exists. A request that still names it is answered as any other, and the answer says so in one line, under `expert_mode`.

#### POST `/api/guardian/check/`

Send the data and the name of the test. The answer says whether the test runs on these data (`status`), what each check found, and which test it names where one fits better. A finding of a check never stops the test: it is reported with its severity, and the test runs. A request is stopped (`"status": "blocked"`) for a reason of design or because the statistic is not defined on the data, and `notes` gives the reason. Guardian replaces the requested test in one case only: Fisher's exact test runs in place of the Chi-square test of independence on a 2 x 2 table whose expected counts are too small for the approximation.

| Field | Type | Required | Meaning |
|-------|------|----------|---------|
| `data` | list of columns, or object of named columns | yes | One column per group. A column holds numbers, and `null` for a missing value. A text (also a number written as text) or `true` and `false` in the place of a number is refused with status 400. For a test on a table of counts: `{"observed": [[...], ...]}`, or two columns of category labels. |
| `test_type` | text | no (default `"t_test"`) | The test. A name is one procedure: `"t_test"` is Welch's t-test whatever the number of columns. |
| `alpha` | number between 0 and 1 | no (default 0.05) | The level of the assumption checks. |
| `design` | `"one_sample"`, `"paired"`, `"independent"`, `"between"` or `"repeated"` | no | With a t-test or ANOVA name it picks the procedure. `"paired"` and `"repeated"` are also read as the statement that the rows are matched. |
| `matched` | `true` or `false` | no | Row i is the same unit in every column. A yes/no field holds `true` or `false`: anything else, `null` and the text `"true"` included, is refused with status 400. |
| `declared_independent` | `true` or `false` | no | Every row is a different unit. |
| `unit_ids` | one list of identifiers per column | no | Which unit each observation comes from. Texts or whole numbers, each unit written one way: identifiers are compared as written (`KNOWN_ISSUES.md`). |
| `outcome_type` | `"continuous"`, `"ordinal"`, `"count"` or `"binary"` | no | The type of the outcome. |
| `mu0` | number | no (default 0) | The null value of a test on one column. |
| `observation_order` | `"sequential"` | no | The rows are in time or sequence order. Only linear regression has a check that uses it. |
| `check_assumptions` | `true` or `false` | no (default `true`) | `false` skips the distributional checks. |
| `welch` | `true` or `false` | no | Check Student's t-test as Welch's. |

| Field of the answer | Meaning |
|---------------------|---------|
| `test_type` | the name as it was sent |
| `status` | `"clear"`, `"caveats"` or `"unverified"` (the test runs), or `"blocked"` (it does not) |
| `can_proceed` | `false` when the requested test does not run: the request is stopped, or another test runs in its place |
| `requested`, `selected`, `procedure` | the procedure that was asked for, the one that runs (`null` when none runs), and the one whose assumptions were checked |
| `rerouted` | `true` when another test runs in place of the requested one |
| `assumptions_checked` | the checks that were made |
| `assumptions_satisfied` | `true` only when the test runs, every assumption was assessed and none was violated; `false` when an assessed assumption was violated; `null` otherwise |
| `violations` | the findings, each with `assumption`, `test_name`, `severity`, `p_value`, `statistic`, `message`, `recommendation` and `visual_evidence` |
| `critical_findings` | the assumptions with a critical finding; the test runs, and the finding is to be read with the result |
| `not_evaluable` | checks that apply and could not be made, each with the reason |
| `information` | checks reported for information only, never as violations |
| `recommendations`, `alternative_tests` | the tests the decision names, with the reason for each, and their names alone |
| `test_labels` | the name in words of every test that the answer names, by its name in the registry |
| `notes` | what is shown next to the result, and for a stopped request the reason |
| `design` | what was declared about the design, and where each declaration came from |
| `confidence_score` | see "The score" above; `null` when a check that applies was not made |
| `passed`, `confidence` | two fields for the Python client of PyPI, version 0.4.0, which reads these names and no other: `passed` is `true` only when the requested test runs, every assumption was assessed and none was violated, and `false` in every other case; `confidence` is `confidence_score` where the answer has a score, and is left out where it has none. Read `status`, `assumptions_satisfied` and `confidence_score` |
| `check_assumptions` | `false` when the distributional checks were skipped on request |
| `ruleset` | the fingerprint of the rules that made this decision; the two exports carry the same value |
| `guardian_status` | one sentence on the decision (`message`), with a `level` and an `emoji` for the display |
| `data_summary` | descriptive statistics of each column, or the shape and total of a table |
| `visual_evidence` | diagnostic plots as base64-encoded PNG images; several hundred kilobytes |

A request that names an analysis outside the registry is answered 200 with `test_type` and `guardian` and none of the fields above: no list of checks, no finding and no score. The name decides before the data are read. The names: `bayesian_anova`, `bayesian_correlation`, `bayesian_t_test`, `chi_square_goodness_of_fit`, `cox_regression`, `did`, `difference_in_differences`, `factor_analysis`, `factorial_anova`, `hlm`, `iv`, `lmm`, `manova`, `mediation`, `mixed_model`, `multilevel`, `pca`, `propensity_score`, `psm`, `survival`, `two_way`, `two_way_anova`, `twoway_anova`. A request that cannot be read (no data, values that are not numbers, a name that is not recognised) is answered 400.

**Welch's t-test, with the design declared**

```json
POST /api/guardian/check/
{"test_type": "welch_t", "data": {"group1": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "group2": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9, 28.8, 29.1]}, "declared_independent": true, "outcome_type": "continuous"}
```

**Response** (200), without `data_summary` and `visual_evidence`:
```json
{
  "test_type": "welch_t",
  "assumptions_checked": [
    "independence",
    "outcome_type",
    "normality",
    "outliers"
  ],
  "violations": [],
  "can_proceed": true,
  "alternative_tests": [],
  "confidence_score": 1.0,
  "information": [
    {
      "assumption": "variance_homogeneity",
      "test_name": "Brown-Forsythe (median-centred Levene)",
      "p_value": 0.9999999999999988,
      "statistic": 2.2736083732566493e-30,
      "message": "Not an assumption of Welch's test.",
      "status": "satisfied"
    }
  ],
  "not_evaluable": [],
  "procedure": "welch_t",
  "status": "clear",
  "requested": "welch_t",
  "selected": "welch_t",
  "rerouted": false,
  "assumptions_satisfied": true,
  "critical_findings": [],
  "recommendations": [],
  "test_labels": {
    "welch_t": "Welch's t-test"
  },
  "notes": [],
  "design": [
    {
      "assumption": "unit_independence",
      "status": "satisfied",
      "basis": "declared",
      "message": "Independence was declared by the user; it was not verified."
    },
    {
      "assumption": "outcome_type",
      "status": "satisfied",
      "basis": "declared",
      "message": ""
    }
  ],
  "check_assumptions": true,
  "ruleset": "c6665ce9eb4f",
  "guardian_status": {
    "level": "success",
    "message": "Every assumption was assessed and none was violated.",
    "emoji": "🛡️"
  },
  "passed": true,
  "confidence": 1.0
}
```

**The same data, with nothing declared**

```json
POST /api/guardian/check/
{"test_type": "welch_t", "data": {"group1": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "group2": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9, 28.8, 29.1]}}
```

**Response** (200), without `data_summary` and `visual_evidence`:
```json
{
  "test_type": "welch_t",
  "assumptions_checked": [
    "normality",
    "outliers"
  ],
  "violations": [],
  "can_proceed": true,
  "alternative_tests": [],
  "confidence_score": null,
  "information": [
    {
      "assumption": "variance_homogeneity",
      "test_name": "Brown-Forsythe (median-centred Levene)",
      "p_value": 0.9999999999999988,
      "statistic": 2.2736083732566493e-30,
      "message": "Not an assumption of Welch's test.",
      "status": "satisfied"
    }
  ],
  "not_evaluable": [
    {
      "assumption": "independence",
      "test_name": "Unit of analysis (declared design)",
      "reason": "design_not_declared",
      "message": "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent."
    },
    {
      "assumption": "outcome_type",
      "test_name": "Outcome type (declared)",
      "reason": "design_not_declared",
      "message": "The outcome type was not declared; it is treated as continuous."
    }
  ],
  "procedure": "welch_t",
  "status": "unverified",
  "requested": "welch_t",
  "selected": "welch_t",
  "rerouted": false,
  "assumptions_satisfied": null,
  "critical_findings": [],
  "recommendations": [],
  "test_labels": {
    "welch_t": "Welch's t-test"
  },
  "notes": [
    "Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent.",
    "Not assessed: The outcome type was not declared; it is treated as continuous."
  ],
  "design": [
    {
      "assumption": "unit_independence",
      "status": "not_evaluable",
      "basis": null,
      "message": "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent."
    },
    {
      "assumption": "outcome_type",
      "status": "not_evaluable",
      "basis": null,
      "message": "The outcome type was not declared; it is treated as continuous."
    }
  ],
  "check_assumptions": true,
  "ruleset": "c6665ce9eb4f",
  "guardian_status": {
    "level": "info",
    "message": "2 assumptions could not be assessed, so the assumptions are not verified. No violation was found in the checks that ran.",
    "emoji": "🔍"
  },
  "passed": false
}
```

**Student's t-test on two groups of very different spread**

```json
POST /api/guardian/check/
{"test_type": "student_t", "data": {"group1": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "group2": [10.2, 41.5, 25.3, 58.9, 3.4, 36.1, 49.7, 17.8]}, "declared_independent": true, "outcome_type": "continuous"}
```

**Response** (200), without `data_summary` and `visual_evidence`:
```json
{
  "test_type": "student_t",
  "assumptions_checked": [
    "independence",
    "outcome_type",
    "normality",
    "variance_homogeneity",
    "outliers"
  ],
  "violations": [
    {
      "assumption": "variance_homogeneity",
      "test_name": "Brown-Forsythe (median-centred Levene)",
      "severity": "critical",
      "p_value": 0.00029136541963625557,
      "statistic": 22.88367516374035,
      "message": "Variances differ (ratio 287.85, p = 2.91e-4).",
      "recommendation": "",
      "visual_evidence": null
    }
  ],
  "can_proceed": true,
  "alternative_tests": [
    "welch_t_test"
  ],
  "confidence_score": 0.167,
  "information": [],
  "not_evaluable": [],
  "procedure": "independent_t",
  "status": "caveats",
  "requested": "independent_t",
  "selected": "independent_t",
  "rerouted": false,
  "assumptions_satisfied": false,
  "critical_findings": [
    "variance_homogeneity"
  ],
  "recommendations": [
    {
      "test": "welch_t_test",
      "because": "Variances differ (ratio 287.85, p = 2.91e-4)."
    }
  ],
  "test_labels": {
    "independent_t": "Student's t-test (equal variances)",
    "welch_t_test": "Welch's t-test"
  },
  "notes": [
    "Critical: Variances differ (ratio 287.85, p = 2.91e-4)."
  ],
  "design": [
    {
      "assumption": "unit_independence",
      "status": "satisfied",
      "basis": "declared",
      "message": "Independence was declared by the user; it was not verified."
    },
    {
      "assumption": "outcome_type",
      "status": "satisfied",
      "basis": "declared",
      "message": ""
    }
  ],
  "check_assumptions": true,
  "ruleset": "c6665ce9eb4f",
  "guardian_status": {
    "level": "danger",
    "message": "The test runs. A critical finding was reported for: variance_homogeneity. Read it with the result.",
    "emoji": "⛔"
  },
  "passed": false,
  "confidence": 0.167
}
```

**A paired t-test on rows that nobody declared matched**

```json
POST /api/guardian/check/
{"test_type": "paired_t", "data": {"before": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "after": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9, 28.8, 29.1]}}
```

**Response** (200), without `data_summary` and `visual_evidence`:
```json
{
  "test_type": "paired_t",
  "assumptions_checked": [],
  "violations": [],
  "can_proceed": false,
  "alternative_tests": [],
  "confidence_score": null,
  "information": [],
  "not_evaluable": [
    {
      "assumption": "independence",
      "test_name": "Matching (declared design)",
      "reason": "design_not_declared",
      "message": "Matching was not assessed: the design was not declared as matched and no identifiers were supplied."
    }
  ],
  "procedure": "paired_t",
  "status": "blocked",
  "requested": "paired_t",
  "selected": null,
  "rerouted": false,
  "assumptions_satisfied": null,
  "critical_findings": [],
  "recommendations": [],
  "test_labels": {
    "paired_t": "Paired t-test"
  },
  "notes": [
    "Paired t-test does not run: Matching was not assessed: the design was not declared as matched and no identifiers were supplied."
  ],
  "design": [
    {
      "assumption": "matching_complete",
      "status": "not_evaluable",
      "basis": null,
      "message": "Matching was not assessed: the design was not declared as matched and no identifiers were supplied."
    }
  ],
  "check_assumptions": true,
  "ruleset": "c6665ce9eb4f",
  "guardian_status": {
    "level": "danger",
    "message": "Paired t-test does not run: Matching was not assessed: the design was not declared as matched and no identifiers were supplied.",
    "emoji": "⛔"
  },
  "passed": false
}
```

**An analysis that is not one of the procedures**

```json
POST /api/guardian/check/
{"test_type": "manova", "data": {"group1": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "group2": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9, 28.8, 29.1]}}
```

**Response** (200):
```json
{
  "test_type": "manova",
  "guardian": {
    "assessed": false,
    "status": "not assessed by Guardian",
    "analysis": "manova",
    "message": "Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, so none of its assumptions was checked.",
    "passed": false
  }
}
```

**A name that is not recognised**

```json
POST /api/guardian/check/
{"test_type": "variance_test", "data": {"group1": [23.1, 25.4, 22.8, 24.5, 26.1, 24.0, 23.6, 25.0], "group2": [28.3, 27.1, 29.5, 26.8, 30.2, 27.9, 28.8, 29.1]}}
```

**Response** (400):
```json
{
  "error": "Guardian does not recognise test_type 'variance_test', so it cannot validate any assumption for it. Refusing to return a report: an unchecked test must not be reported as a passed one. Valid values: anova, anova_one_way, chi2, chi2_contingency, chi_square, chi_square_independence, chi_squared, chisquare, classic_anova, correlation, correlation_pearson, fisher_exact, fisher_exact_test, fishers_exact, friedman, independent, independent_samples_t_test, independent_t, independent_t_test, kendall, kendall_correlation, kendall_tau, kruskal, kruskal_wallis, kruskal_wallis_h, kruskalwallis, linear_regression, mann_whitney, mann_whitney_u, mann_whitney_wilcoxon, mannwhitney, multiple_linear_regression, multiple_regression, ols, ols_regression, one_sample, one_sample_t, one_sample_t_test, one_sample_ttest, one_way, one_way_anova, oneway_anova, paired, paired_samples_t_test, paired_t, paired_t_test, paired_ttest, pearson, pearson_correlation, pearson_r, regression, repeated_measures, repeated_measures_anova, rm_anova, sign_test, simple_linear_regression, spearman, spearman_correlation, spearman_rho, student_t, student_t_test, students_t, students_t_test, t, t_test, t_tests, ttest, two_sample, two_sample_t, two_sample_t_test, welch, welch_anova, welch_t, welch_t_test, welchs_t_test, wilcoxon, wilcoxon_rank_sum, wilcoxon_signed_rank, within_subjects_anova. Recognised and not assessed by Guardian: bayesian_anova, bayesian_correlation, bayesian_t_test, chi_square_goodness_of_fit, cox_regression, did, difference_in_differences, factor_analysis, factorial_anova, hlm, iv, lmm, manova, mediation, mixed_model, multilevel, pca, propensity_score, psm, survival, two_way, two_way_anova, twoway_anova",
  "error_type": "UnknownTestTypeError"
}
```
<!-- guardian-check:end -->

<!-- normality-endpoint:start -->
#### POST `/api/guardian/validate/normality/`

A normality check of one column. It is a diagnostic: it names no test to run, makes no decision about a test and returns no confidence score. To ask whether a test may run on some data, send the data and the name of the test to `/api/guardian/check/`.

| Field | Type | Required | Meaning |
|-------|------|----------|---------|
| `data` | list of numbers | yes | One column. Values that are missing (`null`) or not finite are left out and counted in `missing_removed`. A text (also a number written as text) or `true` and `false` among them is refused with status 400. |
| `alpha` | number between 0 and 1 | no (default 0.05) | The level at which normality is rejected. |

| Field of the answer | Meaning |
|---------------------|---------|
| `status` | `"satisfied"`, `"violated"` or `"not_evaluable"` |
| `is_normal` | `true`, `false`, or `null` when the check could not be made |
| `assessed` | `false` when the check could not be made |
| `reason` | why the check could not be made: `"too_few_observations"` (fewer than 3 values), `"zero_variance"` (all values identical), `"heavily_tied"` (too few distinct values), `"non_finite_result"` or `"diagnostic_error"` (the test returned no usable number, or raised); otherwise `null` |
| `test_name` | `"Shapiro-Wilk"` for up to 5,000 values, `"Anderson-Darling"` above |
| `statistic`, `p_value` | the statistic of that test (W or A²) and its p-value; `null` when the check could not be made. The Anderson-Darling p-value comes from an approximation that returns nothing below 1e-12: at that value it is an upper bound. |
| `severity`, `message` | the finding in words |
| `n`, `missing_removed` | the number of values used, and the number left out |

A column on which the test cannot be computed is neither normal nor non-normal: the answer is `"not_evaluable"` with the reason, and it is not an error. A request that cannot be read (no data, more than one column, values that are not numbers, an `alpha` outside 0 to 1) is answered with 400.

**A skewed column**

```json
POST /api/guardian/validate/normality/
{"data": [1.0, 1.1, 1.2, 1.3, 1.5, 1.8, 2.4, 3.9, 7.5, 19.0, 44.0, 120.0]}
```

**Response** (200):
```json
{
  "assumption": "normality",
  "status": "violated",
  "is_normal": false,
  "assessed": true,
  "test_name": "Shapiro-Wilk",
  "statistic": 0.5411089022483628,
  "p_value": 3.610537459864511e-05,
  "severity": "critical",
  "reason": null,
  "message": "Normality rejected in the column (W = 0.5411, p = 3.61e-5); smallest n = 12.",
  "n": 12,
  "missing_removed": 0
}
```

**A column that looks normal, with one missing value, at the 1% level**

```json
POST /api/guardian/validate/normality/
{"data": [4.1, 4.8, null, 5.2, 5.5, 5.9, 6.1, 6.3, 6.8, 7.4], "alpha": 0.01}
```

**Response** (200):
```json
{
  "assumption": "normality",
  "status": "satisfied",
  "is_normal": true,
  "assessed": true,
  "test_name": "Shapiro-Wilk",
  "statistic": 0.9959082796413373,
  "p_value": 0.9998627150307907,
  "severity": "none",
  "reason": null,
  "message": "",
  "n": 9,
  "missing_removed": 1
}
```

**Too few values to assess**

```json
POST /api/guardian/validate/normality/
{"data": [1.0, 2.0]}
```

**Response** (200):
```json
{
  "assumption": "normality",
  "status": "not_evaluable",
  "is_normal": null,
  "assessed": false,
  "test_name": "Shapiro-Wilk",
  "statistic": null,
  "p_value": null,
  "severity": "none",
  "reason": "too_few_observations",
  "message": "Normality was not assessed for the column: n = 2 is below 3.",
  "n": 2,
  "missing_removed": 0
}
```

**A request that cannot be read**

```json
POST /api/guardian/validate/normality/
{"data": [[1.0, 2.0, 3.0], [2.0, 3.0, 4.5]]}
```

**Response** (400):
```json
{
  "error": "A normality check takes one column of numbers.",
  "error_type": "GuardianInputError"
}
```
<!-- normality-endpoint:end -->

---

## 3. Autonomous Analysis

**NEW in v2.0.** The Autonomous Intelligence Layer provides a natural language interface to the full statistical pipeline. Upload data, ask a question in plain English, and receive the result with Guardian's report and an explanation in plain language.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/v1/autonomous/profile/` | Smart data profiling with research question inference | None |
| POST | `/api/v1/autonomous/query/` | Answers 501: this version cannot read a question | None |
| POST | `/api/v1/autonomous/cascade/` | Run the test the request names, after Guardian's assessment | None |
| POST | `/api/v1/autonomous/translate/` | Translate statistical results to plain English | None |
| POST | `/api/v1/autonomous/next-step/` | Get recommended next steps for analysis | None |

### POST `/api/v1/autonomous/profile/`

Upload data and receive a complete profile with research question inference, test recommendations, and a data health card.

**Accepts**: `multipart/form-data` (CSV/Excel file) or `application/json` (inline data).

**Request** (JSON):
```json
{
  "data": [
    {"age": 25, "score": 78, "group": "control"},
    {"age": 32, "score": 85, "group": "treatment"},
    {"age": 28, "score": 92, "group": "treatment"},
    {"age": 45, "score": 71, "group": "control"}
  ],
  "user_hint": "I want to compare scores between groups"
}
```

**Response** (200):
```json
{
  "profile": {
    "n_rows": 4,
    "n_columns": 3,
    "total_missing": 0,
    "missing_pattern": "none"
  },
  "inferred_questions": [
    {
      "type": "comparison",
      "text": "Is there a significant difference in scores between control and treatment groups?",
      "variables": ["score", "group"],
      "suggested_tests": ["welch_t", "mann_whitney_u"],
      "confidence": 0.91,
      "explanation": "Two-group comparison detected with continuous outcome variable."
    }
  ],
  "data_health": {
    "overall_score": 0.85,
    "completeness_score": 1.0,
    "quality_score": 0.90,
    "suitability_score": 0.75,
    "issues": ["Small sample size (n=4)"],
    "strengths": ["No missing data", "Clean variable types"]
  },
  "variables": {...},
  "suggested_workflow": ["profile", "guardian_check", "run_test", "translate"],
  "recommendations": [
    {
      "primary_test": "independent_t",
      "confidence_score": 0.88,
      "alternatives": ["mann_whitney", "welch_t"],
      "reasoning": "Two groups, continuous outcome, normality plausible",
      "warnings": ["Small sample size - consider nonparametric alternative"]
    }
  ]
}
```

### POST `/api/v1/autonomous/query/`

This version cannot read a question. The route answers every request with status 501 and one
sentence. It reads no file and runs no test.

**Response** (501):
```json
{
  "error": "This version cannot read a question, so nothing was analysed. Run the test you want on its own page."
}
```

To run a test, use the route of that test.

### POST `/api/v1/autonomous/cascade/`

Runs the test that the request names, after Guardian has assessed the request. No other test is
put in its place. A request that does not fit the declared design is not run: `result` is null, and
`guardian_report` says why and, where one fits, which test to request.

**Request**:
```json
{
  "test": "one_sample_t",
  "data": [[5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6]],
  "mu0": 5,
  "declared_independent": true,
  "outcome_type": "continuous"
}
```

`test` is a name of the Guardian registry. `data` holds one list for each column or group, or a
table of counts under `observed`. `alpha` is the level of the assumption checks, 0.05 when it is
left out. The design is declared as in a request to `POST /api/guardian/check/`: `unit_ids`,
`matched`, `declared_independent`, `outcome_type`, `observation_order` and `check_assumptions`.
`max_cascades` is accepted and ignored.

`mu0` is the value that one column of values is tested against, 0 when it is left out. It is a
number. A request that sends it with two columns or more, or with a table, is answered 400: the
test compares the columns with each other and would not use it.

**Response** (200), shortened:
```json
{
  "original_test": "one_sample_t",
  "final_test": "one_sample_t",
  "n_cascades": 0,
  "assumptions_satisfied": true,
  "confidence_score": 1.0,
  "result": {
    "test_name": "One-Sample t-test",
    "statistic": 2.744196101756936,
    "statistic_note": "",
    "p_value": 0.022691249438190623,
    "effect_size": 0.8677910027707111,
    "effect_size_name": "Cohen's d",
    "degrees_of_freedom": 9.0,
    "additional": {}
  },
  "null_value": 5.0
}
```

`null_value` is what the column was tested against: the `mu0` of the request, or 0. It is null
when the test compares columns with each other, and when the test did not run. `cascade_path` and
`guardian_report` are left out above; `guardian_report` holds Guardian's assessment of the request.

### POST `/api/v1/autonomous/translate/`

Translate raw statistical output into human-readable text in one of three modes.

**Request**:
```json
{
  "test_type": "independent_t",
  "results": {
    "statistic": 2.45,
    "p_value": 0.023,
    "effect_size": 0.65
  },
  "mode": "plain_english",
  "alpha": 0.05
}
```

### POST `/api/v1/autonomous/next-step/`

Based on the current analysis state, get recommendations for what to do next.

**Request**:
```json
{
  "has_data": true,
  "data_profiled": true,
  "test_executed": false,
  "results_translated": false
}
```

**Response** (200):
```json
{
  "next_steps": [
    {
      "step": "run_guardian_check",
      "description": "Validate assumptions before running the test",
      "priority": "high"
    },
    {
      "step": "execute_test",
      "description": "Run the recommended statistical test",
      "priority": "high"
    }
  ]
}
```

---

## 4. Manuscript Analysis

**NEW in v2.0.** Automated statistical quality review of research manuscripts. Supports PDF, LaTeX (.tex), and DOCX formats. Extracts statistical claims, checks p-value consistency, and gives the reporting checklist score.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/v1/manuscript/analyze/` | Full manuscript review pipeline | None |
| POST | `/api/v1/manuscript/parse/` | Parse manuscript structure only | None |
| POST | `/api/v1/manuscript/claims/` | Extract statistical claims | None |
| POST | `/api/v1/manuscript/consistency/` | Validate claim consistency | None |
| GET | `/api/v1/manuscript/report/<uuid:submission_id>/` | Retrieve stored review report | None |
| POST | `/api/v1/manuscript/journal/submit/` | Journal-authenticated submission | `X-API-Key` |
| POST | `/api/v1/manuscript/batch-submit/` | Batch submission (up to 10 files) | Optional `X-API-Key` |
| GET | `/api/v1/manuscript/batch-status/<batch_id>/` | Check batch progress | None |

### POST `/api/v1/manuscript/analyze/`

Full manuscript review: parse, extract claims, validate consistency, compute the reporting checklist score, generate findings. The score counts points for what 45 rules in 6 categories find in the words of the text; it is not a measure of the quality of the statistics. Its fields keep their names, `sqs_score` and `sqs_grade`; `sqs_score_name` and `sqs_score_means` hold the name and the sentence.

**Content-Type**: `multipart/form-data`

**Request**:
```
POST /api/v1/manuscript/analyze/
Content-Type: multipart/form-data

file: <manuscript.pdf>
field: psychology        (optional, default "general")
alpha: 0.05              (optional)
```

**Response** (200):
```json
{
  "submission_id": "a1b2c3d4-...",
  "title": "Effects of Mindfulness on Academic Performance",
  "authors": ["Smith, J.", "Doe, A."],
  "word_count": 8542,
  "sqs_score": 72.5,
  "sqs_grade": null,
  "claims_found": 14,
  "claims_consistent": 12,
  "claims_inconsistent": 2,
  "consistency_rate": 0.857,
  "decision_errors": 1,
  "gross_errors": 0,
  "findings": [
    {
      "category": "p_value_consistency",
      "severity": "major",
      "message": "Reported t(45)=2.12, p=.02 but computed p=.039",
      "location": "Results, paragraph 3"
    }
  ],
  "processing_time_ms": 3420
}
```

### POST `/api/v1/manuscript/parse/`

Parse a manuscript into structured sections without full analysis.

**Content-Type**: `multipart/form-data`

**Response** (200):
```json
{
  "metadata": {
    "title": "Effects of Mindfulness...",
    "authors": ["Smith, J."],
    "abstract": "This study examines...",
    "keywords": ["mindfulness", "education"],
    "word_count": 8542,
    "page_count": 24,
    "sections_found": ["abstract", "introduction", "methods", "results", "discussion"],
    "statistical_tests_mentioned": ["t-test", "ANOVA", "correlation"],
    "journal_format": "APA"
  },
  "sections": [
    {
      "section_type": "methods",
      "title": "Methods",
      "content_length": 2341,
      "content_preview": "Participants were recruited...",
      "tables_count": 2,
      "figures_mentioned": 1
    }
  ],
  "parse_quality": 0.92,
  "methods_text_length": 2341,
  "results_text_length": 3102,
  "warnings": []
}
```

### POST `/api/v1/manuscript/claims/`

Extract all statistical claims from a manuscript.

**Response** (200):
```json
{
  "claims": [
    {
      "claim_id": "c001",
      "claim_type": "t_test",
      "test_name": "independent t-test",
      "statistic_value": 2.45,
      "p_value": 0.018,
      "p_comparison": "<",
      "df": 48,
      "confidence_interval": [0.12, 1.45],
      "effect_size_type": "Cohen's d",
      "effect_size_value": 0.71,
      "sample_size": 50,
      "location": "Results, Table 2",
      "raw_text": "t(48) = 2.45, p = .018, d = 0.71",
      "confidence": 0.95
    }
  ],
  "summary": {
    "total_claims": 14,
    "claims_by_type": {"t_test": 5, "anova": 3, "correlation": 4, "chi_square": 2},
    "claims_with_p_values": 14,
    "claims_with_effect_sizes": 10,
    "claims_with_ci": 6,
    "claims_with_df": 12,
    "unique_test_types": 4,
    "extraction_warnings": []
  }
}
```

### POST `/api/v1/manuscript/consistency/`

Extract claims and validate statistical consistency (are reported p-values correct given the test statistics and df?).

**Response** (200):
```json
{
  "total_claims_extracted": 14,
  "checkable_claims": 12,
  "results": [
    {
      "claim_id": "c001",
      "claim_type": "t_test",
      "reported_statistic": 2.45,
      "reported_p": 0.018,
      "reported_p_comparison": "=",
      "computed_p": 0.0182,
      "is_consistent": true,
      "is_decision_consistent": true,
      "discrepancy": 0.0002,
      "severity": "none",
      "decision_at_05": "reject",
      "reported_decision_at_05": "reject",
      "raw_text": "t(48) = 2.45, p = .018",
      "note": ""
    }
  ],
  "summary": {
    "total_checked": 12,
    "consistent": 10,
    "inconsistent": 2,
    "decision_errors": 1,
    "gross_errors": 0,
    "could_not_check": 2,
    "overall_consistency_rate": 0.833,
    "severity_counts": {"none": 10, "minor": 1, "major": 1}
  },
  "warnings": []
}
```

### POST `/api/v1/manuscript/journal/submit/`

Journal-authenticated submission. Requires a valid API key. Triggers webhook delivery if the journal has a webhook URL configured.

**Auth**: `X-API-Key` header (required)

**Request** (`multipart/form-data`):
```
file: <manuscript.pdf>
manuscript_id: JSTAT-2026-0042    (optional, journal's internal ID)
title: My Manuscript Title        (optional)
authors: ["Smith, J."]            (optional, JSON array)
```

**Response** (201):
```json
{
  "submission_id": "uuid-...",
  "status": "completed",
  "overall_assessment": null,
  "sqs_score": 72.5,
  "sqs_grade": null,
  "claims_found": 14,
  "consistency_rate": 0.857,
  "decision_errors": 1,
  "gross_errors": 0,
  "findings_count": 4,
  "processing_time_ms": 3420,
  "report_url": "/api/v1/manuscript/report/uuid-.../",
  "webhook_delivered": true
}
```

### POST `/api/v1/manuscript/batch-submit/`

Submit up to 10 manuscripts in a single request. Files are sent as `file_0`, `file_1`, ..., `file_9`.

**Auth**: Optional `X-API-Key` for journal-authenticated batch.

**Request** (`multipart/form-data`):
```
file_0: <manuscript1.pdf>
file_1: <manuscript2.docx>
file_2: <manuscript3.tex>
field: psychology          (optional)
alpha: 0.05                (optional)
```

**Response** (201):
```json
{
  "batch_id": "uuid-...",
  "total_submitted": 3,
  "completed": 3,
  "failed": 0,
  "submissions": [
    {
      "submission_id": "uuid-...",
      "file_name": "manuscript1.pdf",
      "file_index": 0,
      "status": "completed",
      "sqs_score": 72.5,
      "sqs_grade": null,
      "claims_found": 14,
      "consistency_rate": 0.857,
      "processing_time_ms": 3420,
      "report_url": "/api/v1/manuscript/report/uuid-.../"
    }
  ],
  "errors": []
}
```

### GET `/api/v1/manuscript/batch-status/<batch_id>/`

Check the progress of a batch submission.

**Response** (200):
```json
{
  "batch_id": "uuid-...",
  "total": 3,
  "batch_status": "completed",
  "status_counts": {
    "pending": 0,
    "parsing": 0,
    "analyzing": 0,
    "completed": 3,
    "failed": 0
  },
  "submissions": [...]
}
```

---

## 5. Reporting checklist score (rule-based)

The score counts points for what 45 rules in 6 categories find in the words of the text; it is not a measure of the quality of the statistics. The addresses and the fields of the API keep the names that begin with `sqs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/sqs/analyze/` | The score of an uploaded PDF (`file`, `field`) |
| POST | `/api/v1/sqs/analyze-text/` | The score of a text (`text`, `field`) |
| GET | `/api/v1/sqs/rules/` | List all 45 rules |
| GET | `/api/v1/sqs/fields/` | List the research fields and their weights |
| GET | `/api/v1/sqs/categories/` | List the 6 categories |
| POST | `/api/v1/sqs/quick-check/` | Which of 7 elements the words of a text report |
| GET | `/api/v1/sqs/health/` | Health check |

#### Example: the score of a text

**Request**:
```json
POST /api/v1/sqs/analyze-text/
{
  "text": "Methods. We compared the two groups with Welch's t-test. Normality was assessed with the Shapiro-Wilk test. Results. The treated group scored higher, t(38.2) = 2.41, p = 0.021, Cohen's d = 0.74, 95% CI [0.12, 1.36]. The data are available at https://zenodo.org.",
  "field": "general"
}
```

**Response** (200; `total_score`, `max_score`, the counts of the text and the two written reports left out):
```json
{
  "score_name": "Reporting checklist score (rule-based)",
  "score_means": "The score counts points for what 45 rules in 6 categories find in the words of the text; it is not a measure of the quality of the statistics.",
  "percentage": 25.0,
  "grade": null,
  "category_scores": {
    "effect_sizes": {
      "name": "Effect Sizes",
      "score": 7.0,
      "max_score": 20.0,
      "percentage": 35.0,
      "status": "poor",
      "findings_count": 11
    },
    "assumptions": {
      "name": "Assumption Transparency",
      "score": 3.0,
      "max_score": 15.0,
      "percentage": 20.0,
      "status": "poor",
      "findings_count": 8
    },
    "sample_power": {
      "name": "Sample and Power",
      "score": 0.0,
      "max_score": 15.0,
      "percentage": 0.0,
      "status": "poor",
      "findings_count": 6
    },
    "precision": {
      "name": "Statistical Precision",
      "score": 6.0,
      "max_score": 15.0,
      "percentage": 40.0,
      "status": "needs_improvement",
      "findings_count": 8
    },
    "reproducibility": {
      "name": "Reproducibility Indicators",
      "score": 5.0,
      "max_score": 20.0,
      "percentage": 25.0,
      "status": "poor",
      "findings_count": 7
    },
    "guidelines": {
      "name": "Guideline Compliance",
      "score": 4.0,
      "max_score": 15.0,
      "percentage": 26.7,
      "status": "poor",
      "findings_count": 5
    }
  },
  "findings_summary": {
    "total": 45,
    "found": 7,
    "missing": 38,
    "critical_missing": 2
  },
  "top_recommendations": [
    "[CRITICAL] Report a priori power analysis with effect size, alpha, and power used.",
    "[CRITICAL] Clearly state sample size (N = X) in the participants/methods section."
  ]
}
```

---

## 6. AI Advisor

Statistical guidance answered from fixed templates. No language model is connected (see `KNOWN_ISSUES.md`). The routes cover test recommendations, result interpretation, methods section generation, and APA reporting.

### Core Advisor Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/ai-advisor/chat/` | Interactive chat session |
| GET | `/api/v1/ai-advisor/status/` | AI Advisor system status |
| GET | `/api/v1/ai-advisor/conversation/<id>/` | Retrieve conversation history |
| POST | `/api/v1/ai-advisor/quick-recommend/` | Quick test recommendation |
| POST | `/api/v1/ai-advisor/interpret/` | Interpret statistical results |
| POST | `/api/v1/ai-advisor/methods-section/` | Generate methods section text |
| POST | `/api/v1/ai-advisor/assumption-guidance/` | Guidance on assumption violations |

### NLP-Enhanced Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/ai-advisor/parse-query/` | Parse natural language query into structured intent |
| POST | `/api/v1/ai-advisor/analysis-plan/` | Generate full analysis plan from description |
| POST | `/api/v1/ai-advisor/apa-report/` | Generate APA-formatted results section |
| POST | `/api/v1/ai-advisor/enhanced-chat/` | Chat with NLP preprocessing |

#### Example: Quick Recommendation

**Request**:
```json
POST /api/v1/ai-advisor/quick-recommend/
{
  "description": "I want to compare blood pressure before and after treatment in 30 patients",
  "data_summary": {
    "n_participants": 30,
    "design": "within_subjects",
    "outcome_type": "continuous",
    "n_groups": 2
  }
}
```

#### Example: APA Report

**Request**:
```json
POST /api/v1/ai-advisor/apa-report/
{
  "test_type": "paired_t",
  "results": {
    "statistic": 3.21,
    "p_value": 0.003,
    "effect_size": 0.59,
    "df": 29,
    "mean_difference": 5.4,
    "ci": [2.1, 8.7]
  },
  "context": "Blood pressure reduction after 8-week mindfulness intervention"
}
```

---

## 7. Data Management

Endpoints for importing data in various formats (CSV, Excel, SPSS, SAS, Stata, JSON, Parquet) and retrieving data profiles.

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/data/import/` | Import data file (CSV, Excel, JSON) |
| POST | `/api/v1/data/universal-import/` | Universal import (SPSS, SAS, Stata, Parquet, and more) |
| GET | `/api/v1/data/supported-formats/` | List all supported import formats |

### POST `/api/v1/data/import/`

Basic data import for CSV, Excel, and JSON files.

**Content-Type**: `multipart/form-data`

**Request**:
```
file: <data.csv>
file_type: csv              (optional, auto-detected)
delimiter: ","              (optional, for CSV)
has_header: true            (optional)
```

**Response** (200):
```json
{
  "data_id": "uuid-...",
  "n_rows": 150,
  "n_cols": 5,
  "variables": [
    {
      "name": "sepal_length",
      "type": "continuous",
      "dtype": "float64",
      "missing_count": 0,
      "unique_count": 35,
      "sample_values": [5.1, 4.9, 4.7]
    }
  ],
  "missing_summary": {
    "total_missing": 0,
    "complete_rows": 150,
    "complete_cols": 5
  },
  "data_types": {"numeric": 4, "categorical": 1},
  "preview": [...]
}
```

### POST `/api/v1/data/universal-import/`

**NEW in v2.0.** Import from SPSS (.sav), SAS (.sas7bdat), Stata (.dta), Parquet, and more. Preserves variable labels, value labels, and metadata.

**Content-Type**: `multipart/form-data`

**Response** (200):
```json
{
  "data_id": "uuid-...",
  "format_detected": "spss",
  "n_rows": 500,
  "n_cols": 12,
  "variables": [...],
  "metadata": {
    "variable_labels": {"q1": "Satisfaction Rating", "q2": "Age Group"},
    "value_labels": {"q1": {"1": "Very Unsatisfied", "5": "Very Satisfied"}},
    "file_encoding": "UTF-8"
  }
}
```

### GET `/api/v1/data/supported-formats/`

**Response** (200):
```json
{
  "formats": [
    {"extension": ".csv", "name": "CSV", "mime": "text/csv"},
    {"extension": ".xlsx", "name": "Excel", "mime": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    {"extension": ".sav", "name": "SPSS", "mime": "application/x-spss-sav"},
    {"extension": ".sas7bdat", "name": "SAS", "mime": "application/x-sas"},
    {"extension": ".dta", "name": "Stata", "mime": "application/x-stata"},
    {"extension": ".parquet", "name": "Parquet", "mime": "application/x-parquet"},
    {"extension": ".json", "name": "JSON", "mime": "application/json"}
  ]
}
```

---

## 8. User Management & Platform

**NEW in v2.0.** Organization management, RBAC, project workspaces, billing, and API key management.

### Authentication

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/auth/register/` | Register a new user | None |
| POST | `/api/auth/login/` | Log in and receive session | None |
| GET | `/api/auth/me/` | Get current user info | Session |

### Subscription Tiers

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/platform/tiers/` | List available subscription tiers | None (public) |

**Response** (200):
```json
{
  "tiers": [
    {
      "slug": "free",
      "name": "Free",
      "price_monthly": 0,
      "price_yearly": 0,
      "max_team_members": 1,
      "max_projects": 3,
      "max_api_keys": 1,
      "features": {"guardian": true, "sqs": true, "ai_advisor": false}
    },
    {
      "slug": "pro",
      "name": "Professional",
      "price_monthly": 29,
      "price_yearly": 290,
      "max_team_members": 5,
      "max_projects": 20,
      "max_api_keys": 5,
      "features": {"guardian": true, "sqs": true, "ai_advisor": true}
    }
  ],
  "currency": "USD",
  "billing_periods": ["monthly", "yearly"]
}
```

### Organizations

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/platform/organizations/` | List user's organizations | Session |
| POST | `/api/v1/platform/organizations/` | Create organization | Session |
| GET | `/api/v1/platform/organizations/<slug>/` | Get organization details | Session |
| PATCH | `/api/v1/platform/organizations/<slug>/` | Update organization | Session |
| GET | `/api/v1/platform/organizations/<slug>/members/` | List members | Session |
| POST | `/api/v1/platform/organizations/<slug>/invite/` | Invite member by email | Session |
| PATCH | `/api/v1/platform/organizations/<slug>/members/<id>/role/` | Change member role | Session (admin+) |

#### Example: Create Organization

**Request**:
```json
POST /api/v1/platform/organizations/
{
  "name": "Research Lab Alpha",
  "description": "Statistical analysis team",
  "contact_email": "admin@researchlab.edu"
}
```

**Response** (201):
```json
{
  "id": "uuid-...",
  "name": "Research Lab Alpha",
  "slug": "research-lab-alpha",
  "tier": "Free"
}
```

#### Example: Invite Member

**Request**:
```json
POST /api/v1/platform/organizations/research-lab-alpha/invite/
{
  "email": "colleague@university.edu",
  "role": "member"
}
```

**Roles**: `owner`, `admin`, `member`, `viewer`

### Projects & RBAC

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/platform/projects/` | List organization projects | Session |
| POST | `/api/v1/platform/projects/` | Create project | Session |
| GET | `/api/v1/platform/projects/<slug>/` | Get project details | Session |
| PATCH | `/api/v1/platform/projects/<slug>/` | Update project | Session |
| DELETE | `/api/v1/platform/projects/<slug>/` | Archive project (soft delete) | Session |
| GET | `/api/v1/platform/permissions/` | Get current user's permissions | Session |

### Billing

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/platform/billing/` | Get subscription status | Session |
| POST | `/api/v1/platform/billing/` | Create Stripe checkout session | Session |
| POST | `/api/v1/platform/billing/webhook/` | Stripe webhook handler | Stripe-Signature |

### Usage & API Keys

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/platform/usage/` | Usage analytics dashboard | Session |
| GET | `/api/v1/platform/api-keys/` | List API keys | Session |
| POST | `/api/v1/platform/api-keys/` | Create new API key | Session |
| DELETE | `/api/v1/platform/api-keys/<uuid:key_id>/` | Revoke an API key | Session |

#### Example: Create API Key

**Request**:
```json
POST /api/v1/platform/api-keys/
{
  "name": "CI/CD Pipeline Key",
  "scopes": ["stats:read", "stats:write", "manuscript:submit"]
}
```

**Response** (201):
```json
{
  "id": "uuid-...",
  "name": "CI/CD Pipeline Key",
  "key": "sfs_k1_a3b4c5d6e7f8g9h0...",
  "prefix": "sfs_k1_a",
  "message": "Save this key -- it will not be shown again."
}
```

---

## 9. Site Licensing

**NEW in v2.0.** Institutional / university site license management. Supports email domain, IP range, SAML SSO, and manual verification methods.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/licensing/tiers/` | List institutional license tiers | Session |
| POST | `/api/v1/licensing/create/` | Create institutional license | Staff |
| POST | `/api/v1/licensing/verify/` | Verify user eligibility under a license | Session |
| GET | `/api/v1/licensing/usage/` | Usage statistics for a license (key in the `X-License-Key` header) | Session |
| GET | `/api/v1/licensing/report/` | Generate usage report (key in the `X-License-Key` header) | Session |

### GET `/api/v1/licensing/tiers/`

**Response** (200):
```json
{
  "tiers": [
    {
      "id": "department",
      "name": "Department License",
      "max_users": 50,
      "price_per_year": 2500,
      "features": ["guardian", "sqs", "ai_advisor", "manuscript_review"]
    },
    {
      "id": "university",
      "name": "University-Wide License",
      "max_users": 5000,
      "price_per_year": 15000,
      "features": ["guardian", "sqs", "ai_advisor", "manuscript_review", "priority_support"]
    }
  ],
  "verification_methods": ["email_domain", "ip_range", "saml_sso", "manual"]
}
```

### POST `/api/v1/licensing/create/`

**Auth**: staff only (a signed-in user whose account has `is_staff`).

**Request**:
```json
{
  "institution_name": "University of Example",
  "tier": "university",
  "admin_email": "stats-admin@example.edu",
  "domain": "example.edu",
  "verification_method": "email_domain",
  "duration_years": 1
}
```

**Response** (201):
```json
{
  "license_key": "SFS-UNIV-A3B4C5D6",
  "institution_name": "University of Example",
  "tier": "university",
  "valid_until": "2027-02-19T00:00:00Z",
  "verification_method": "email_domain",
  "domain": "example.edu"
}
```

### POST `/api/v1/licensing/verify/`

**Request**:
```json
{
  "email": "researcher@example.edu",
  "license_key": "SFS-UNIV-A3B4C5D6"
}
```

**Response** (200):
```json
{
  "eligible": true,
  "institution": "University of Example",
  "tier": "university",
  "reason": "Email domain matches institutional domain"
}
```

### GET `/api/v1/licensing/usage/`

**Auth**: Session required. Send the license key in the `X-License-Key` header, never in the URL:
the web server and the application log every URL.

**Query params**: `?period=monthly` (default) or `?period=weekly`

---

## 10. Plugin Marketplace

**NEW in v2.0.** Browse, install, execute, and configure plugins for organizations. Plugin types include statistical tests, checklist rule packs, visualizations, data connectors, and report templates.

### Browsing & Details

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/marketplace/plugins/` | Browse available plugins | None |
| GET | `/api/v1/marketplace/plugins/<slug>/` | Get plugin details + reviews | None |
| GET | `/api/v1/marketplace/installed/` | List installed plugins for org | Session |

**Query parameters for browse**:

| Param | Type | Description |
|-------|------|-------------|
| `type` | string | Filter by type: `statistical_test`, `sqs_rule_pack`, `visualization`, `data_connector`, `report_template` |
| `official` | bool | Only official plugins |
| `verified` | bool | Only verified plugins |
| `search` | string | Search by name |
| `sort` | string | `popular` (default), `newest`, `rating`, `name` |

### Installation & Management

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/v1/marketplace/plugins/<slug>/install/` | Install plugin for org | Session |
| DELETE | `/api/v1/marketplace/plugins/<slug>/install/` | Uninstall plugin | Session |
| POST | `/api/v1/marketplace/plugins/<slug>/review/` | Submit/update review (1-5 stars) | Session |

### Plugin Runtime

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/v1/marketplace/plugins/<slug>/execute/` | Execute installed plugin | Session |
| PATCH | `/api/v1/marketplace/plugins/<slug>/config/` | Update plugin configuration | Session |

#### Example: Execute Plugin

**Request**:
```json
POST /api/v1/marketplace/plugins/bayesian-ttest/execute/
{
  "data": {
    "group1": [23.1, 25.4, 22.8],
    "group2": [28.3, 27.1, 29.5]
  },
  "config": {
    "prior_scale": 0.707,
    "iterations": 10000
  }
}
```

#### Example: Update Plugin Config

**Request**:
```json
PATCH /api/v1/marketplace/plugins/bayesian-ttest/config/
{
  "config": {
    "prior_scale": 1.0,
    "default_iterations": 5000
  }
}
```

**Response** (200):
```json
{
  "status": "updated",
  "plugin": "Bayesian T-Test",
  "config": {
    "prior_scale": 1.0,
    "default_iterations": 5000
  }
}
```

---

## 11. GDPR Compliance

**NEW in v2.0.** Data subject rights endpoints compliant with GDPR Articles 13-20. Handles consent management, data export (DSAR), and right to erasure.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/privacy/consent/` | Get consent status for all activities | Session |
| POST | `/api/v1/privacy/consent/` | Update consent for an activity | Session |
| GET | `/api/v1/privacy/export/` | Export all personal data (Art. 15 + Art. 20) | Session |
| POST | `/api/v1/privacy/erase/` | Right to erasure / right to be forgotten (Art. 17) | Session |
| GET | `/api/v1/privacy/info/` | Data processing information (Art. 13/14) | None (public) |

### GET `/api/v1/privacy/consent/`

**Auth**: Session required.

**Response** (200):
```json
{
  "consents": [
    {
      "consent_type": "analytics",
      "granted": true,
      "updated_at": "2026-01-15T10:30:00Z",
      "description": "Usage analytics for platform improvement"
    },
    {
      "consent_type": "ai_processing",
      "granted": false,
      "updated_at": "2026-01-10T08:00:00Z",
      "description": "Statistical guidance using your data"
    }
  ]
}
```

### POST `/api/v1/privacy/consent/`

**Request**:
```json
{
  "consent_type": "analytics",
  "granted": true
}
```

### GET `/api/v1/privacy/export/`

**Auth**: Session required. Returns all personal data across all categories.

**Response** (200):
```json
{
  "user": {
    "username": "researcher1",
    "email": "researcher@university.edu",
    "date_joined": "2025-06-15T12:00:00Z"
  },
  "analyses": [...],
  "datasets_metadata": [...],
  "consent_history": [...],
  "audit_trail": [...],
  "exported_at": "2026-02-19T14:30:00Z"
}
```

### POST `/api/v1/privacy/erase/`

**Auth**: Session required. Requires explicit confirmation.

**Request**:
```json
{
  "confirm": true
}
```

**Response** (200):
```json
{
  "status": "erased",
  "items_deleted": {
    "analyses": 15,
    "datasets": 8,
    "reports": 12,
    "audit_records": 45
  },
  "retention_note": "Some records may be retained for legal compliance for up to 30 days."
}
```

### GET `/api/v1/privacy/info/`

Public endpoint. Returns data processing information per GDPR Art. 13/14.

---

## 12. Journal Integration & Analytics

**NEW in v2.0.** Analytics dashboard endpoints for journal editors and administrators. Provides aggregate statistics on submissions, reporting checklist scores, common issues, and trends.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/journal/analytics/overview/` | Summary metrics for journal submissions | None |
| GET | `/api/v1/journal/analytics/issues/` | Most common statistical issues | None |
| GET | `/api/v1/journal/analytics/trends/` | Trends of the reporting checklist score (weekly) | None |
| GET | `/api/v1/journal/analytics/comparison/` | Compare current vs previous period | None |

All journal analytics endpoints require the `?journal=<slug>` query parameter.

### GET `/api/v1/journal/analytics/overview/`

**Query params**: `?journal=<slug>&days=30`

**Response** (200):
```json
{
  "journal": "Journal of Statistical Software",
  "period_days": 30,
  "total_submissions": 47,
  "by_status": {
    "completed": 42,
    "analyzing": 3,
    "failed": 2
  },
  "sqs_scores": {
    "average": 68.3,
    "distribution": {
      "excellent_80_plus": 12,
      "good_60_79": 18,
      "needs_work_40_59": 8,
      "poor_below_40": 4
    },
    "scored_count": 42
  }
}
```

### GET `/api/v1/journal/analytics/issues/`

**Query params**: `?journal=<slug>&days=90`

**Response** (200):
```json
{
  "journal": "Journal of Statistical Software",
  "period_days": 90,
  "submissions_analyzed": 120,
  "top_issues": [
    {"category": "missing_effect_sizes", "count": 45, "percentage": 37.5},
    {"category": "p_value_inconsistency", "count": 28, "percentage": 23.3},
    {"category": "no_confidence_intervals", "count": 22, "percentage": 18.3}
  ],
  "severity_breakdown": {
    "critical": 8,
    "major": 35,
    "moderate": 52,
    "minor": 25
  }
}
```

### GET `/api/v1/journal/analytics/trends/`

**Query params**: `?journal=<slug>&days=180`

Returns weekly averages of the reporting checklist score and submission counts.

### GET `/api/v1/journal/analytics/comparison/`

**Query params**: `?journal=<slug>&days=30`

Compares current period with the equivalent previous period, including percentage change calculations.

---

## 13. Specialized Modules

### Count models for RNA-seq counts

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/genomics/count-models/` | Guardian's design check for a table of raw counts and, where the site runs count models, a job that fits edgeR, DESeq2 or limma-voom |
| GET | `/api/v1/genomics/count-models/jobs/<job>/` | The state of a job and, when it is done, its results |

No model is fitted inside a request. The request is checked and answered at once. Where the site runs count models, a request that passes the check becomes a job, and the address of the job gives its state and, when it is done, its results.

**The request** is a form (`multipart/form-data`) with two files and the declared design:

| Field of the form | What it holds | Needed |
|---|---|---|
| `counts` | the count table, as a file: a line of sample names, then a line for every gene with its name and its raw count in every sample; commas or tabs; plain or gzipped | yes |
| `samples` | the sample sheet, as a file: a line of column names, then a line for every sample | yes |
| `level` | the condition that is compared | yes |
| `against` | the condition that it is compared with | yes |
| `sample_column` | the column of the sheet with the name of the sample | no (default `sample`) |
| `condition_column` | the column with the condition of the sample | no (default `condition`) |
| `subject_column` | the column with the patient, animal or culture of the sample | this or `declared_independent` |
| `declared_independent` | `true`: every sample is another subject | this or `subject_column` |
| `batch_column` | the column with the batch of the sample | no |
| `engine` | `edger_ql`, `deseq2` or `limma_voom` | no |
| `design` | `independent`, `paired` or `random_block` | only where the answer offers two designs |
| `alpha` | the false discovery rate at which a gene is called | no (default 0.05) |

A column of the sheet is used only when the form names it: the subject and the batch are declared, and no column is guessed. The same request can be sent as JSON with the table in it: `gene_names`, `sample_names`, `counts`, `conditions`, `subjects` or `declared_independent`, `batches`, `contrast` (`level` and `against`), `engine`, `design`, `alpha`.

**Guardian's design check** comes before any model. It makes five checks, in this order: `raw_counts`, `replicates`, `unit_of_analysis`, `design`, `estimable`. A count model is not a procedure of Guardian's registry: the answer says that the design was checked, with the outcome of each of the five checks, and that the count model itself is not assessed.

**What the request is answered:**

| Status | `status` | What it means |
|---|---|---|
| 202 | `waiting`, or what the job has become by then | the request passed the design check and has become a job; `job.address` is the address to ask |
| 200 | `not_run_here` | the request passed the design check, and the site does not run it: it runs no count models, R is not installed on it, or the table is above the limits; `sentence` says which |
| 422 | `stopped` | one of the five checks was not passed; `stopped_by` names it and `sentence` says what to declare |
| 400 | (none) | the request cannot be read; `error` says why |
| 413 | (none) | the request is larger than the upload that the site reads |
| 503 | `busy` | as many jobs are waiting as the site lets wait; the header `Retry-After` gives the seconds to wait |

| Part of the answer | What it holds |
|---|---|
| `status`, `sentence` | as in the table above |
| `guardian` | `design_check` (its `status`, its `outcome`, `stopped_by`, and `checks`: the five checks, each with its `outcome`, which is `passed`, `failed` or `not_reached`, and its `sentence`) and `count_model` (`assessed`, which is false, `status` and `message`) |
| `stopped_by` | the check that stopped the request, or null |
| `caveats` | what the design check says of a request that passes, for example that a condition has only two samples |
| `design` | the design that follows from what was declared: `design`, `engine`, `why`, `samples`, `subjects`, `terms`, `random_block`, and `offered`, which holds the two designs where two fit |
| `contrast`, `alpha` | as they were read |
| `script`, `script_name` | the R script of the analysis, which runs it outside the site beside `counts.csv` and `samples.csv` |
| `sample_sheet`, `sample_sheet_name` | that `samples.csv`: the sample sheet as the script reads it, made from the columns that the request named |
| `job` | with status 202: `id`, `state`, `address` and `kept_for` |
| `summary`, `results`, `diagnostics`, `versions` | null in the answer of the request: the address of the job gives them |

**The address of a job** is answered with status 200. `status` and `job.state` give the state of the job: `waiting`, `running`, `done`, `failed` or `expired`. The answer holds what the request was answered and, for a job that is done, `summary` (`genes_read`, `genes_kept`, `genes_with_a_p_value`, `genes_without_a_p_value`, `genes_called`), `results` (for every gene kept: `gene`, `log2_fold_change`, `statistic`, `p_value`, `adjusted_p_value`, `mean`), `diagnostics` and `versions` (R and the packages). For a job that failed, `sentence` says why. The files and the results of a job are removed after the hours of the table below; from then on its state is `expired`. A job is known by its name alone, 32 hexadecimal digits drawn at random, so whoever holds the address can read the results. A name that is not that of a job is answered with status 404.

**The limits** are settings of the site, with these defaults:

| Limit | Default | Setting |
|---|---|---|
| Count models are run on the site | no | `COUNT_MODELS_RUN_HERE` |
| Jobs that run at a time | 1 | `COUNT_MODEL_JOBS_AT_A_TIME` |
| Jobs that wait | 5 | `COUNT_MODEL_JOBS_WAITING_AT_MOST` |
| Seconds for a job | 600 | `COUNT_MODEL_JOB_SECONDS` |
| The upload, and the count table unpacked | 50 MB | `COUNT_MODEL_UPLOAD_MB` |
| Genes of a table that is run | 100,000 | `COUNT_MODEL_GENES_AT_MOST` |
| Samples of a table that is run | 200 | `COUNT_MODEL_SAMPLES_AT_MOST` |
| Hours after its end for which the files and the results of a job are kept | 24 | `COUNT_MODEL_JOB_KEPT_HOURS` |

### Missing Data Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/missing-data/detect/` | Detect missing data patterns (MCAR/MAR/MNAR) |
| POST | `/api/v1/missing-data/impute/` | Impute missing data (mean, median, mode, regression) |
| POST | `/api/v1/missing-data/little-test/` | Little's MCAR test |
| POST | `/api/v1/missing-data/compare/` | Compare imputation methods |
| POST | `/api/v1/missing-data/visualize/` | Generate missing data visualizations |
| POST | `/api/v1/missing-data/multiple-imputation/` | Multiple imputation (MICE) |
| POST | `/api/v1/missing-data/knn/` | K-nearest neighbors imputation |
| POST | `/api/v1/missing-data/em/` | EM algorithm imputation |
| GET | `/api/v1/missing-data/info/` | Available imputation methods |

### Survival Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/survival/availability/` | Check if survival analysis is available |
| POST | `/api/v1/survival/kaplan-meier/` | Kaplan-Meier survival analysis |
| POST | `/api/v1/survival/cox-regression/` | Cox proportional hazards regression |
| POST | `/api/v1/survival/predict/` | Predict survival probabilities |
| GET | `/api/v1/survival/tutorial/` | Survival analysis tutorial |

### Factor Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/factor/availability/` | Check if factor analysis is available |
| POST | `/api/v1/factor/adequacy/` | KMO and Bartlett's test of adequacy |
| POST | `/api/v1/factor/determine/` | Determine number of factors (parallel analysis, scree) |
| POST | `/api/v1/factor/efa/` | Exploratory factor analysis |
| POST | `/api/v1/factor/transform/` | Apply factor transformations (Varimax, Promax) |
| GET | `/api/v1/factor/tutorial/` | Factor analysis tutorial |

### Meta-Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/meta-analysis/` | Run meta-analysis (fixed/random effects) |
| POST | `/api/v1/meta-analysis/convert-effect/` | Convert between effect size measures |
| POST | `/api/v1/meta-analysis/calculate-se/` | Calculate standard errors from reported stats |
| POST | `/api/v1/meta-analysis/publication-bias/` | Funnel plot, Egger's test, trim-and-fill |
| POST | `/api/v1/meta-analysis/sensitivity/` | Leave-one-out sensitivity analysis |
| POST | `/api/v1/meta-analysis/subgroup/` | Subgroup analysis |

### Causal Inference

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/core/causal/dag/create/` | Create directed acyclic graph |
| POST | `/api/v1/core/causal/dag/analyze/` | Analyze DAG for causal paths |
| POST | `/api/v1/core/causal/adjustment/` | Compute adjustment sets |
| POST | `/api/v1/core/causal/propensity/` | Propensity score estimation |
| POST | `/api/v1/core/causal/match/` | Propensity score matching |
| POST | `/api/v1/core/causal/effect/` | Estimate treatment effects (ATE/ATT) |
| POST | `/api/v1/core/causal/sensitivity/` | Sensitivity analysis for unmeasured confounding |
| POST | `/api/v1/core/causal/mediation/baron-kenny/` | Baron-Kenny mediation analysis |
| POST | `/api/v1/core/causal/mediation/causal/` | Causal mediation analysis |
| POST | `/api/v1/core/causal/mediation/sensitivity/` | Mediation sensitivity analysis |
| POST | `/api/v1/core/causal/mediation/multiple/` | Multiple mediator analysis |
| POST | `/api/v1/core/causal/did/` | Difference-in-differences |
| POST | `/api/v1/core/causal/did/event-study/` | Event study design |
| POST | `/api/v1/core/causal/did/parallel-trends/` | Parallel trends test |
| POST | `/api/v1/core/causal/did/staggered/` | Staggered DiD (Callaway-Sant'Anna) |

### Mixed Models

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/core/mixed/icc/` | Intraclass correlation coefficient |
| POST | `/api/v1/core/mixed/lmm/fit/` | Fit linear mixed model |
| POST | `/api/v1/core/mixed/lmm/random-effects/` | Extract random effects |
| POST | `/api/v1/core/mixed/lmm/compare/` | Compare nested models (LRT) |
| POST | `/api/v1/core/mixed/lmm/diagnostics/` | Model diagnostics |

### Audit System

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/audit/summary/` | Audit trail summary |
| POST | `/api/v1/audit/record/` | Record an audit event |
| GET | `/api/v1/audit/metrics/<metric_type>/` | Get audit metrics |
| GET | `/api/v1/audit/health/` | Audit subsystem health |

### SSO / OIDC

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/sso/config/` | Get SSO configuration | None |
| POST | `/api/v1/sso/login/` | Initiate SSO login flow | None |
| GET/POST | `/api/v1/sso/callback/` | SSO callback handler | None |
| POST | `/api/v1/sso/validate/` | Validate SSO token | None |
| GET | `/api/v1/sso/providers/` | List configured SSO providers | None |

### LMS Integration (LTI 1.3)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/lti/config/` | LTI tool configuration (JSON) |
| POST | `/api/v1/lti/login/` | LTI OIDC login initiation |
| POST | `/api/v1/lti/launch/` | LTI resource launch handler |
| POST | `/api/v1/lti/deep-link/` | LTI deep linking response |
| POST | `/api/v1/lti/grade/` | LTI grade passback (AGS) |
| GET | `/api/v1/lti/platforms/` | List registered LMS platforms |
| GET | `/api/v1/lti/jwks/` | JWKS endpoint for LTI key verification |

### Certification Program

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/api/v1/certification/levels/` | List certification levels | None |
| GET | `/api/v1/certification/levels/<level_id>/` | Level details and requirements | None |
| POST | `/api/v1/certification/exam/start/` | Start a certification exam | Session |
| POST | `/api/v1/certification/exam/submit/` | Submit exam answers | Session |
| GET | `/api/v1/certification/verify/<certificate_id>/` | Verify a certificate | None |
| GET | `/api/v1/certification/my-certifications/` | List user's certifications | Session |

### Additional Statistical Modules

These modules are mounted at separate URL prefixes under `/api/v1/`:

#### Confidence Intervals (`/api/v1/confidence-intervals/`)

REST framework router-based endpoints with ViewSet CRUD operations:

| Prefix | Description |
|--------|-------------|
| `projects/` | Confidence interval projects (CRUD) |
| `data/` | Interval data management |
| `results/` | Stored results |
| `simulations/` | Simulation results |
| `resources/` | Educational resources |
| `calculate/` | **Compute confidence intervals** (primary endpoint) |

#### Probability Distributions (`/api/v1/probability-distributions/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `create/` | Create a distribution object |
| POST | `calculate/` | Calculate probability for a distribution |
| POST | `sample/` | Generate random samples |
| POST | `fit/` | Fit distribution to data |
| POST | `approximations/` | Compare distribution approximations |
| POST | `process-capability/` | Process capability analysis |
| POST | `poisson-process/` | Simulate Poisson process |
| GET | `examples/` | Distribution examples |

#### SQC Analysis (`/api/v1/sqc-analysis/`)

| Prefix / Endpoint | Description |
|--------------------|-------------|
| `quick-control-chart/` | Quick control chart generation |
| `quick-capability/` | Quick process capability analysis |
| `quick-sampling/` | Quick acceptance sampling |
| `quick-msa/` | Quick MSA |
| `simulation/` | SQC simulation |
| `demo/` | Demo data |

These six compute from the request and keep nothing. The six sets of routes that were to keep an
analysis (`control-charts/`, `process-capability/`, `acceptance-sampling/`, `msa/`,
`economic-design/`, `spc-implementation/`) were removed in version 1.3.0; the release notes say
what went with them.

#### Design of Experiments (`/api/v1/doe-analysis/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `examples/` | DOE examples |

The endpoints that stored DOE designs and analyses, or read them back by ID, are not routed:
they had no sign-in or owner check, and no screen used them.

#### PCA Analysis (`/api/v1/pca-analysis/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `quick/` | Quick PCA analysis |
| POST | `interactive/` | Interactive PCA with component selection |
| POST | `gene-contribution/` | Gene/variable contribution analysis |
| POST | `comparison/` | Compare PCA results |
| POST | `simulation/` | PCA simulation |
| GET | `demo/` | Demo data for PCA |

---

## 14. System

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/health/` | Health check (for container orchestration) |
| GET | `/api/v1/test/` | Simple test endpoint (returns 200 with status) |
| GET | `/api/v1/validation/dashboard/` | Validation dashboard metrics |
| GET | `/api/v1/schema/` | OpenAPI 3.0 schema (JSON) |
| GET | `/api/v1/schema/swagger/` | Swagger UI interactive documentation |
| GET | `/api/v1/schema/redoc/` | ReDoc API documentation |

### GET `/api/v1/health/`

**Response** (200):
```json
{
  "status": "healthy",
  "version": "2.0.0",
  "timestamp": "2026-02-19T14:30:00Z",
  "components": {
    "database": "ok",
    "guardian": "ok",
    "sqs": "ok"
  }
}
```

### GET `/api/v1/schema/`

Returns the full OpenAPI 3.0 specification as JSON. Can be imported into Postman, Swagger, or other API tools.

---

## Testing the API

### Using cURL

```bash
# Health check
curl http://localhost:8000/api/v1/health/

# Run a t-test
curl -X POST http://localhost:8000/api/v1/stats/ttest/ \
  -H "Content-Type: application/json" \
  -d '{
    "test_type": "two_sample",
    "data1": [23.1, 25.4, 22.8, 24.5],
    "data2": [28.3, 27.1, 29.5, 26.8]
  }'

# Autonomous query with file upload
curl -X POST http://localhost:8000/api/v1/autonomous/profile/ \
  -F "file=@data.csv" \
  -F "user_hint=Compare groups"

# Manuscript analysis
curl -X POST http://localhost:8000/api/v1/manuscript/analyze/ \
  -F "file=@manuscript.pdf" \
  -F "field=psychology"

# Journal submission with API key
curl -X POST http://localhost:8000/api/v1/manuscript/journal/submit/ \
  -H "X-API-Key: sfs_j_abcdef1234567890" \
  -F "file=@manuscript.pdf" \
  -F "manuscript_id=JSTAT-2026-0042"
```

### Using the Integration Test Script

```bash
cd backend
python test_integration.py
```

### Using Swagger UI

Navigate to `http://localhost:8000/api/v1/schema/swagger/` for interactive API documentation with a built-in request builder.

---

## Changelog

### v2.0.0 (February 2026)
- **Autonomous Intelligence Layer**: Smart profiling, natural language queries, Guardian cascade, plain-language translation, next-step recommendations
- **Manuscript Review**: Full statistical quality review pipeline for PDF/LaTeX/DOCX manuscripts, claim extraction, consistency validation, batch submission
- **Journal Integration**: Journal-authenticated submissions with API keys, webhook delivery, analytics dashboard (overview, issues, trends, comparison)
- **Universal Platform Layer**: Organizations, RBAC, projects, Stripe billing, API key management, subscription tiers
- **Site Licensing**: Institutional licenses with email domain, IP range, SAML SSO verification
- **Plugin Marketplace**: Browse, install, execute, configure, and review plugins
- **GDPR Compliance**: Consent management, data export (DSAR), right to erasure, privacy info
- **SSO/OIDC**: Enterprise single sign-on with configurable providers
- **LMS Integration**: LTI 1.3 support for Canvas, Moodle, Blackboard
- **Certification Program**: Statistical literacy certification with exam management
- **Universal Data Import**: SPSS, SAS, Stata, Parquet format support
- **OpenAPI 3.0 Schema**: Full schema with Swagger UI and ReDoc

### v1.0.0 (January 2025)
- High-precision statistical tests (t-test, ANOVA, ANCOVA, correlation, regression)
- Guardian (8 validators, 38 tests in that version; since version 1.3.0 the checks are the kinds of check of the registry, which the README lists)
- Reporting checklist score (45 rules, 6 categories)
- AI Advisor with NLP-enhanced endpoints
- Categorical analysis (chi-square, Fisher's, McNemar, G-test, binomial, multinomial)
- Nonparametric tests (Mann-Whitney, Wilcoxon, Kruskal-Wallis, Friedman, and more)
- Missing data analysis (detection, imputation, Little's MCAR, MICE, KNN, EM)
- Survival analysis (Kaplan-Meier, Cox regression)
- Factor analysis (EFA, adequacy, parallel analysis)
- Meta-analysis (fixed/random effects, publication bias, sensitivity)
- Causal inference (DAGs, propensity scores, DiD, mediation)
- Mixed models (ICC, LMM, model comparison)
- Power analysis (t-test, ANOVA, correlation, chi-square)
- Regression (linear, multiple, polynomial, logistic, ridge, lasso)
- Report management and audit system
- Confidence intervals, probability distributions, SQC, DOE, PCA modules

---

*Last Updated: February 19, 2026*
*API Version: 2.0.0*
