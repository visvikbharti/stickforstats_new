# Known issues

This file lists results that StickForStats can return and that should not be relied on, and
endpoints that do not work. It belongs to version 1.3.0. Each entry says what the code does today,
where, and what to do until it is fixed.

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

**No analysis named in this file is one of them. Each entry below is marked "not assessed by
Guardian": no assumption behind the result is checked by Guardian, and no Guardian score, badge or
verdict applies to it.** This holds for mixed models and the intraclass correlation, Bayesian
tests, causal inference, survival analysis, meta-analysis, the handling of missing data and the
interval calculators.

The routes under `/api/bayesian/`, `/api/mixed/` and `/api/causal/` say so in every answer:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

The routes under `/api/v1/` named below return no Guardian field. They do not carry that statement
yet.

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
- **Also:** a random slope adds two parameters, its variance and its covariance with the
  intercept. The comparison counts one, so its test has one degree of freedom too few for such a
  pair.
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

- The "Random Effects" tab stays empty after a model is fitted: the page reads a field (`effects`)
  that the server does not send.
- The list of ICC types offers `ICC(1)`, `ICC(2)` and `ICC(3)`. The server knows them as
  `ICC(1,1)`, `ICC(2,1)` and `ICC(3,1)` and refuses the three names of the list with an error.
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
