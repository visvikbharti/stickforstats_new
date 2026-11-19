# Known issues

This file lists results that StickForStats can return and that should not be relied on, and
endpoints that do not work. It belongs to version 1.3.0. Each entry says what the code does today,
where, and what to do until it is fixed.

## The Wilcoxon signed-rank test and the Mann-Whitney test

These two tests are Guardian procedures. The entries of this section say where their results
differ from version 1.2.0 and what is not finished.

### Results on tied or decimal data, with pairs that do not differ, and one-sided results differ from version 1.2.0

- **Where:** `POST /api/v1/nonparametric/wilcoxon/`, `POST /api/v1/nonparametric/mann-whitney/`,
  the engine behind `/api/v1/autonomous/`, and the pages that call them.
- **What changed:** both tests are computed in one place now
  (`backend/core/utils/rank_tests.py`), and the routes and the engine follow one table of sizes.
  - The signed-rank test reports an exact p-value for up to 500 non-zero differences, and the
    Mann-Whitney test when both groups have at most 50 values, or the smaller at most 8 and the
    larger at most 1,000. With ties it is the exact value given the ties. Outside these sizes it
    is the normal approximation with the correction for ties. The two-sided p-value is twice the
    smaller tail. The exact values are counted by the platform, not taken from an exact method of
    SciPy.
  - Seven pairs that each differ by 0.3 on paper (before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after
    5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4): the code of version 1.2.0 returns p = 0.15625 from the
    signed-rank route and, with SciPy 1.17.1, 0.171875 from the engine; for the same pairs
    written in tenths, 0.375 and 0.453125. Differences that are equal up to rounding are ranked
    as ties now, and both return 0.453125 ("exact, given the ties") in every unit.
  - Pairs that do not differ are left out. The signed-rank route ranked them with the others
    unless the request said otherwise: nine pairs that do not differ and five that rise got
    p = 0.000122 and get 0.0625.
  - Six positive and fifteen negative differences of one size: the signed-rank route of version
    1.2.0 returns p = 0.0888 and its engine, with SciPy 1.17.1, 0.0495; both return 0.0784 now
    ("exact, given the ties").
  - [1, 1, 2] against [3, 3, 3, 4] got 0.0416 from the Mann-Whitney route and gets 0.0571.
  - Ten values against ten without overlap and without ties: the route of version 1.2.0 returns
    0.000011 and its engine 0.00018; both return 0.000011 now ("exact").
  - A one-sided signed-rank request follows the direction of the data. For ten pairs in which the
    first sample lies above the second, "greater" returned p = 1.
  - The two routes answer 400 to an option that asks for another computation: `zero_method`
    "pratt" or "zsplit", `correction` true, `use_continuity` false.
- **What to do:** compute again any result of version 1.2.0 for these two tests that came from
  data with ties, from pairs that do not differ, from two groups of 9 to 50 values, or from a
  one-sided signed-rank request. The
  answer names how the p-value was computed (`p_value_method`, or `additional.method` in an
  answer of the engine).

### Outside these sizes, data with very few distinct values get an approximation that rejects too often

- **Where:** every Mann-Whitney result whose method reads "normal approximation with the
  correction for ties" on data that hold two, three or four distinct values, such as scores, or
  counts of 0 and 1.
- **What happens:** the normal approximation is too small there. With two distinct values and 51
  values against 51, a test at the 5% level rejects a true null hypothesis in up to 11.8% of
  samples; with 9 against 51, in up to 15.0%. One value that differs from the other 59, and stands
  in the group of 9, gets p = 0.020, where the exact value is 0.30. SciPy and R return the same
  approximation, at every size.
- **Until it is fixed:** for two distinct values, cross-tabulate the groups and the values and use
  Fisher's exact test. For three or four, do not read a p-value near the level as a decision.

### The method of the p-value is shown on one page only

- **Where:** the pages that show a result of these two tests.
- **What happens:** the Non-Parametric Tests tab of the analysis hub prints the method. The page
  `/modules/nonparametric-real` and the question page do not, and the hub's code-export and
  debugger panels are handed the method and do not print it. It is in the answer of the server.
- **Until it is fixed:** take the method from the answer (`p_value_method`, or
  `additional.method`).

### A page that computes the Mann-Whitney test in the browser

- **Where:** `/statistics/advanced-tests`.
- **What happens:** the page computes U and a p-value in the browser, by a normal approximation
  without a correction for ties and without a continuity correction. It does not ask the server,
  so its result can differ from every other result of the test in this software.
- **Until it is fixed:** use the Non-Parametric Tests tab of the analysis hub.

## What Guardian assesses, and what it does not

Guardian has rules for 18 procedures (`backend/core/guardian/procedures.py`):

- Welch's t-test
- Student's t-test (equal variances)
- Mann-Whitney U test
- Paired t-test
- Wilcoxon signed-rank test
- Sign test
- One-sample t-test
- Welch's ANOVA
- One-way ANOVA (equal variances)
- Kruskal-Wallis test
- Friedman test
- Repeated-measures ANOVA (Greenhouse-Geisser corrected)
- Pearson correlation
- Spearman rank correlation
- Kendall's tau
- Chi-square test of independence
- Fisher's exact test
- Ordinary least squares

**No analysis named in the sections below is one of them. Each entry below is marked "not assessed by
Guardian": no assumption behind the result is checked by Guardian, and no Guardian score, badge or
verdict applies to it.** This holds for mixed models and the intraclass correlation, Bayesian
tests, causal inference, survival analysis, meta-analysis, the handling of missing data, the
interval calculators and quality control.

The routes of the Bayesian tests, the p-curve, the mixed models and the intraclass correlation,
causal inference, survival analysis, meta-analysis, missing data, the normality tests on request
and the interval calculators say so in every result they return:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

An answer that is an error carries no such statement. The routes of quality control return no
Guardian field and do not carry the statement.

`POST /api/guardian/check/` answers a request that names one of these analyses with the same
statement and nothing else: no list of checks, no finding and no score. Until version 1.3.0 it
answered with checks borrowed from the tests on means and, where they found nothing, a full score.

## Mixed models

### Which of two models is "preferred" (not assessed by Guardian)

- **Where:** `POST /api/v1/core/mixed/lmm/compare/`, fields `preferred_model`,
  `preference_criterion` and `interpretation`; and the function behind
  `POST /api/mixed/lmm/compare/`, fields `comparison.prefer_complex` and `comparison.conclusion`
  (that route cannot answer at present, see "Routes that do not answer").
- **What happens:** the models are fitted by REML unless the fitter is told otherwise, and the
  views do not tell it. REML likelihoods of two models with different fixed effects are not
  comparable, so the likelihood-ratio test has no p-value for such a pair; nor has it one for a
  random slope, which comes with a covariance. The reason is in `lrt_not_evaluated`, and the
  statistic is reported as computed. The function gives a p-value for one more variance component
  with the same fixed effects, and for more fixed effects on maximum-likelihood fits; the fits
  this platform makes are neither, so the first route returns no p-value at present. It then
  compares two AICs, and the AIC and BIC of a REML fit are not numbers: it names the second model,
  with the criterion "Lower AIC (Δ = nan)".
- **Until it is fixed:** do not use `preferred_model`, `preference_criterion`, or what
  `interpretation` says about AIC and BIC. The log-likelihoods and the test statistic are reported
  as computed.

### Diagnostics that report checks they did not make (not assessed by Guardian)

- **Where:** `POST /api/v1/core/mixed/lmm/diagnostics/` (and the function behind
  `POST /api/mixed/lmm/diagnostics/`).
- **What happens:** the summary "Model diagnostics look good - assumptions appear satisfied" is
  printed when no problem was recorded, including when a check did not run. Warnings of the
  optimizer are listed and do not change the convergence verdict. An error inside the check for
  influential observations is swallowed; when no influential group was found either, "No highly
  influential groups or observations detected" is printed.
- **Until it is fixed:** read the individual fields; do not rely on the summary sentence, on
  "converged" alone, or on the absence of influential points.

### Shrinkage factors (not assessed by Guardian)

- **Where:** `POST /api/v1/core/mixed/lmm/random-effects/` and
  `POST /api/mixed/lmm/random-effects/`, field `shrinkage_factors`.
- **What happens:** every group gets the same factor, computed with a group size of 10 whatever
  the sizes of the groups are.
- **Until it is fixed:** do not use this field.

### An ICC when a variance component is estimated as negative (not assessed by Guardian)

- **Where:** `POST /api/v1/core/mixed/icc/`, field `icc_value`, for every `icc_type`.
- **What happens:** the coefficient is built from estimated variance components, and an estimate
  that comes out negative is set to zero. The coefficient is therefore never negative, and
  `ICC(2,1)` and `ICC(2,k)` equal `ICC(3,1)` and `ICC(3,k)` whenever the raters' means differ by
  less than chance would make them. The formulas of Shrout and Fleiss (1979), and packages that
  follow them, do not do this, so in those cases they give another coefficient. The interval
  (`ci_lower`, `ci_upper`) is the one of Shrout and Fleiss for each form and is not truncated; it
  can lie partly below zero next to a coefficient of zero.
- **Until it is changed:** when comparing with other software, check whether a component was
  negative (the F statistic is below 1, or the rater mean square is below the error mean square).

### Routes that do not answer (not assessed by Guardian)

- `POST /api/mixed/icc/` fails on every request: it imports two names that the package does not
  export. Use `POST /api/v1/core/mixed/icc/`.
- `POST /api/mixed/lmm/fit/` fails on every request for the same reason (two other names). Use
  `POST /api/v1/core/mixed/lmm/fit/`.
- `POST /api/mixed/lmm/compare/` and `POST /api/mixed/lmm/diagnostics/` cannot write their answer:
  it contains the AIC and BIC of REML fits, which are not numbers, and the JSON writer refuses
  them.

### The Mixed Models page (not assessed by Guardian)

- The "Random Effects" tab lists each group's predicted random effect without a standard error and
  without an interval: the server sends neither.
- The list of ICC forms offers `ICC(2,1)`, `ICC(1,k)`, `ICC(2,k)` and `ICC(3,k)`. The server also
  computes `ICC(1,1)` and `ICC(3,1)`; the page does not offer them.
- The page words reliability in bands at 0.75, 0.5 and 0.25. The server's own interpretation uses
  0.75, 0.60 and 0.40. They are two rules of thumb; neither is a test.

## Missing data

### The mechanism label: MCAR, MAR or MNAR (not assessed by Guardian)

- **Where:** `POST /api/v1/missing-data/detect/`, fields `pattern`, `pattern_confidence` and
  `recommendations`.
- **What happens:** the label and its "confidence" come from a mean absolute correlation between
  the missingness indicators and the other columns, with cut-offs at 0.1 and 0.3. It is a rule of
  thumb and no test. MNAR cannot be shown from observed data. The advice on imputation follows the
  label and has the same limit.
- **Until it is fixed:** do not report the label as a finding. Little's test, which the same
  answer carries, is a test of MCAR against the alternative that it does not hold; the label does
  not use it.

### "Multiple" imputation (not assessed by Guardian)

- **Where:** `POST /api/v1/missing-data/multiple-imputation/`.
- **What happens:** the imputations it returns are one imputation repeated: the imputer has a
  fixed seed and does not draw from a posterior distribution. `iterations` is the maximum that was
  asked for and not the number that ran. The route returns the imputed tables and no pooled
  estimate. Since 1.3.0 `converged` is null, because nothing checks convergence.
- **Until it is fixed:** do not use this route for multiple imputation.

### The route called "EM" (not assessed by Guardian)

- **Where:** `POST /api/v1/missing-data/em/`.
- **What happens:** it runs chained equations and labels the result "EM Algorithm". `converged` is
  true for every request; nothing checks it.
- **Until it is fixed:** do not report the method as EM, and do not rely on `converged`.

## Interval calculators

### Checks that pass or warn without telling the caller (not assessed by Guardian)

- **Where:** `POST /api/v1/confidence-intervals/calculate/validate/`, `.../calculate/mean/` and
  `.../calculate/proportion/`.
- **What happens:** on data without any variation the Shapiro-Wilk p-value of the validation is
  1.0, and the data pass as normal. The warning that the z interval for a mean should not be used
  below 30 observations, and the warning that the normal-approximation interval for a proportion
  may be inaccurate, are raised on the server and are not part of the answer.
- **Until it is fixed:** check the sample size and the variation of the data yourself.

## Bayesian tests

### Two degenerate cases (not assessed by Guardian)

- **Where:** `POST /api/bayesian/correlation/` and `POST /api/bayesian/anova/`.
- **What happens:** for a sample correlation of 0.9999 or more in absolute value the Bayes factor
  is reported as infinite, also with fewer than three observations, because that case is looked at
  first. In the pairwise comparisons after a Bayesian ANOVA, a pair whose standard error is zero
  or not a number gets a Bayes factor computed from a t statistic of 0.
- **Until it is fixed:** do not use a Bayes factor from fewer than three observations or from
  groups without variation.

## Quality control

### The routes that keep an analysis do not work (not assessed by Guardian)

- **Where:** `/api/v1/sqc-analysis/control-charts/`, `/api/v1/sqc-analysis/process-capability/`,
  `/api/v1/sqc-analysis/acceptance-sampling/`, `/api/v1/sqc-analysis/msa/`,
  `/api/v1/sqc-analysis/economic-design/` and `/api/v1/sqc-analysis/spc-implementation/`, which need
  a sign-in.
- **What happens:** creating an analysis, listing the analyses, reading, changing and deleting
  one are answered 500, and so are the four actions on one kept analysis (`plot_data`,
  `recommendations`, `oc_curve`, `assessment_report`). `acceptance-sampling/compare_plans/` is
  answered 400 with the text of an internal error. The views were written for a data set, a
  session and a result record that this module does not have, so each stops at the first line
  that touches one of them. Nothing is computed and nothing is kept.
- **What does answer:** four actions that take everything from the request:
  `economic-design/calculate_roi/`, `economic-design/compare_alternatives/`,
  `economic-design/cost_of_quality/` and `spc-implementation/industry_recommendations/`.
- **Until it is fixed:** no analysis can be kept. Four routes of the same API compute without
  keeping the analysis: `POST /api/v1/sqc-analysis/quick-control-chart/`,
  `POST /api/v1/sqc-analysis/quick-capability/`, `POST /api/v1/sqc-analysis/quick-sampling/` and
  `POST /api/v1/sqc-analysis/quick-msa/`.
