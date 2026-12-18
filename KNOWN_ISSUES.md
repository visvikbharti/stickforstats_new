# Known issues

This file lists results that StickForStats can return and that should not be relied on, and
pages and endpoints that do not work or do not do what they say. It belongs to version 1.3.0. Each entry says what the code does today,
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

### The Mann-Whitney route asks Guardian first: some requests are refused, and a missing value is left out

- **Where:** `POST /api/v1/nonparametric/mann-whitney/`.
- **What changed:** version 1.2.0 tested `true` among the values as the number 1 (two groups of
  six values: U = 25, p = 0.3095, where the numbers give U = 31, p = 0.0411). It ended a request
  with a text or a missing value among the values, or without any variation, with status 500. It
  did not read what a request declares of its design. Now the route puts the request to Guardian
  before it computes, and returns the decision (`guardian`). A text and `true` are answered 400. A
  missing value is left out, and the decision says so. Two groups declared as matched, or with the
  same subjects in both, are answered 422, with the reason and the test to request.
- **What to do:** compute again a result of version 1.2.0 that came from a request with `true`
  among its values, and send numbers.

### The Wilcoxon route and the sign route ask Guardian first: some requests are refused, and a missing value is left out

- **Where:** `POST /api/v1/nonparametric/wilcoxon/` and `POST /api/v1/nonparametric/sign/`.
- **What changed:** version 1.2.0 tested `true` among the values as the number 1, and ended a
  request with a text or a missing value among the values with status 500. It did not read what a
  request declares of its design. Now each route puts the request to Guardian before it computes,
  and returns the decision (`guardian`). A text and `true` are answered 400. A pair with a missing
  value is left out, and the decision says so. Two columns whose identifiers name different
  subjects are answered 422, with the reason and the test to request. Two columns without
  identifiers are read as pairs, and the decision says that this was read from the requested
  test. One column runs, and the decision notes that independence was not assessed, as it does for
  a one-sample t-test. Pairs that do not differ at all are answered 422, because there is nothing
  to rank or count, and two columns of unlike length are answered 400.
- **What to do:** compute again a result of version 1.2.0 that came from a request with `true`
  among its values, and send numbers.

### A rank test reads a value as it is written with 12 significant digits: some results differ, and some requests are stopped

- **Where:** every test that ranks: the Mann-Whitney, the Kruskal-Wallis and the Friedman test,
  Spearman's rank correlation and Kendall's tau, on their routes
  (`POST /api/v1/nonparametric/mann-whitney/`, `POST /api/v1/nonparametric/kruskal-wallis/`,
  `POST /api/v1/nonparametric/friedman/`, `POST /api/v1/stats/correlation/`) and through the engine
  (`POST /api/v1/autonomous/cascade/`); and the differences of the signed-rank and the sign test.
- **The rule:** a value is ranked as it is written with 12 significant digits. From 10^12 on, where
  12 digits no longer reach the units, it is the nearest whole number. So a whole number is its own
  value at any size, and two different whole numbers are two values. 0.1 + 0.2 and 0.3 are one
  value and one rank, as 3 and 3 are when the same data are written in tenths. The rule looks at
  one value at a time: the sign of a column and the order of its values change nothing, and no
  value passes another, so only ties can be made. A rank test runs on what varies both as its
  values are counted and as it ranks them, and stops with a sentence on what does not.
- **What changed:**
  - One request has one answer in every unit. Version 1.2.0 ranked the values as they were
    computed. The groups 0.3 (as 0.1 + 0.2), 0.5, 0.9, 1.3, 1.7; 0.3, 0.7, 1.1, 1.5, 1.9; and 0.2,
    0.6, 1.0, 1.4, 2.5 got H = 0.18 (p = 0.914) from its Kruskal-Wallis route and from its engine,
    and H = 0.245 (p = 0.885) when the same values were sent in tenths. Its Mann-Whitney route
    answered U = 11 with p = 0.841 for the first two of them, and U = 10.5 with p = 0.753 in
    tenths. Now the routes and the engine answer H = 0.245 (p = 0.885) and U = 10.5 (p = 0.746,
    exact, given the ties) for the values as computed and in tenths. The Mann-Whitney, the
    Kruskal-Wallis and the Friedman route rank with a calculator of their own; they hand it the
    columns as the engine's rank tests rank them, so the statistic and the p-value of an answer
    come from one set of ranks.
  - Values that a rank test reads as one value stop it. Nine values between 1.000000000001 and
    1.000000000004 are written alike with 12 significant digits. Version 1.2.0 ranked them as they
    were computed: Spearman's rho of them with nine other values was 0.575 with p = 0.105. Now a
    rank correlation of them, and a Mann-Whitney, a Kruskal-Wallis or a Friedman test of groups of
    them, is answered with status 422 (the engine answers without a result) and the sentence:
    "Values that differ only beyond their first 12 significant digits are one value for a rank
    test: it reads no more of a value. If those differences are real, measure the data from an
    origin that shows them within 12 digits (times, for instance, from the first of them) and
    request the test again."
- **What does not change:** whole numbers. Two different whole numbers are two values at every
  size, and the signed-rank and the sign test take the differences of whole numbers as they are.
  Eight pairs of times in milliseconds that differ by 1, -2, 3, 4, -5, 6, 7 and 8 get p = 0.1484375
  from the signed-rank test and p = 0.2890625 from the sign test, as the same pairs do without
  their common part and at 2^52, and as they did in version 1.2.0.
- **Limits:**
  - Values that are not whole and differ only from their 13th digit on are one rank. Twelve
    digits are one part in 10^12 of a value that begins with 9, and one part in 10^11 of a value
    that begins with 1. Times in seconds since 1970 with three decimals have 13 digits, and three
    of them that lie one millisecond apart can be one value (1733312345.678, .679 and .680 are).
    Give such times in whole milliseconds, or without their common part. Among a million values of a continuous distribution, two that agree
    in 12 digits are to be expected now and then; the result then says that there are tied values.
  - The rule has boundaries, as every rounding has. Two neighbours in double precision on either
    side of 1.000000000005 are written as 1 and as 1.00000000001: they stay two values. Only data
    that hold a 13th digit lie there.
  - A difference of typed values is ranked as the difference on paper while the values are not
    more than about 2,000 times as large as the difference: 1013.2 - 1012.4 is 0.8, and
    1000000.4 - 1000000.1 is not 0.3. The signed tests do not have this limit, because they see
    the values that were subtracted.
  - From 10^12 on every value is taken for the nearest whole number. So a change of unit that
    carries data across 10^12 can change which values are one rank. From 2^53 (9.0e15) on, double
    precision holds whole numbers only, and each double is its own value; a typed whole number of
    that size may have been rounded when it was read, and two different whole numbers that one
    double holds are refused.
  - A value that should be zero and is not, like 0.1 + 0.2 - 0.3, stays apart from 0.
  - Stopped by the count alone. Data that do not vary as their values are counted are refused or
    stopped also where a rank test would see different values: whole numbers of 13 digits or more
    that all lie within one part in 10^12 of their size (1733312345678 beside 1733312345679), and
    two neighbours on either side of a boundary of the rule. When every group is such, the request
    is refused for every test, in words that are true of the count and not of the eye ("every
    group is constant").
  - The paired tests read differences. The signed-rank and the sign test do not rank the values.
    They rank differences, which are read against the size of the data or, for whole numbers, as
    they are. So two columns whose values agree in 12 digits can have differences that these tests
    read, where the Mann-Whitney test stops on the same columns. Values that are not whole keep the
    tolerance of the largest value there.
  - A tie that the rule makes is not counted in the answer. Where some values of a variable are
    written alike and others are not, the test runs, and its result says that there are tied
    values. It does not say how many of the ties are values that differ as they were given.
  - A p-value of exactly 0. Double precision has no number between 0 and 5e-324, and a p-value
    below that comes back as 0, as the test function returns it. Two groups of 30 values, a
    thousandth apart within each group and a million apart between the groups, get t = -4.4e8
    with p = 0 from Welch's t-test, and F = 1.9e17 with p = 0 from the one-way ANOVA. Nothing in
    the result marks it. A display that prints p < 0.001 covers it, and a display that prints the
    number prints 0.
  - Pearson's correlation of an exact line is not stopped, and rounding decides its p-value: the
    coefficient is 1 or a last place below it.
  - A regression on a predictor that varies only in its far digits. A predictor near 1,000,000 is
    known to one part in 10^12 of its size, which is 10^-6, and a line with small residuals beside
    such a predictor is stopped as an exact line. Measure such a predictor from a nearer origin.
- **What to do:** compute again a rank test of version 1.2.0 on values that are equal on paper and
  not in the machine (sums, differences, quotients), on times in milliseconds, and on paired whole
  numbers of 13 digits or more. Send times that have 13 digits in whole milliseconds, or measured
  from the first of them.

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

## The genomics page

The analysis of this page is a count model for raw RNA-seq counts. A count model is not a Guardian
procedure: Guardian checks the design before the model is fitted, and the answer says that the
model itself is not assessed.

### The test for every gene is gone: results differ from version 1.2.0

- **Where:** the page `/genomics-analysis`. The two routes of version 1.2.0,
  `POST /api/v1/genomics/differential-expression/` and `POST /api/v1/genomics/volcano-plot/`,
  are gone: a request to either is answered with status 404.
- **What changed:** version 1.2.0 tested every gene by itself. It chose a test for each gene from
  that gene's own Shapiro-Wilk and Levene tests at p < 0.05: Student's t-test, Welch's t-test or
  the Mann-Whitney test, and a one-way ANOVA or a Kruskal-Wallis test for three or more groups.
  It took no information about which samples came from the same subject. The page now sends a
  table of raw counts and a sample sheet to `POST /api/v1/genomics/count-models/`, which fits
  edgeR, DESeq2 or limma-voom with the design that follows from what the user declares about the
  samples.
- **What to do:** compute again any result of version 1.2.0 of this analysis, from the raw
  counts. A table that does not hold raw counts (normalised or log-transformed values) is
  stopped and not analysed. A script that calls one of the two old routes has to be written
  again for the new one.

## Repeated-measures ANOVA

This test is a Guardian procedure. The entries of this section say where its result differs from
version 1.2.0, and what is not finished.

### The p-value is the corrected one in every case: results differ from version 1.2.0

- **Where:** `POST /api/v1/stats/anova/` and `POST /api/v1/anova/repeated-measures/` with
  `anova_type` "repeated_measures", and the Repeated Measures design of the page `/modules/anova`.
- **What changed:** version 1.2.0 ran Mauchly's test of sphericity and let it choose the p-value:
  `recommended_p_value` was the uncorrected p-value when the test passed and the
  Greenhouse-Geisser corrected one when it did not, and `p_value` was the uncorrected one in
  every case. No test of sphericity is made now. `p_value` is the Greenhouse-Geisser corrected
  p-value in every case, `p_value_method` says so, and the uncorrected one is
  `p_value_without_correction`.
  - Three conditions on eight subjects (12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9; then 13.0,
    10.1, 14.9, 11.8, 14.4, 10.9, 13.1, 10.8; then 19.5, 9.0, 22.4, 11.2, 25.1, 10.4, 16.0, 8.1):
    the code of version 1.2.0, with pingouin 0.5.5, returns `p_value` 0.0555 and
    `recommended_p_value` 0.1002. For the same values multiplied by 0.01 it returns
    `recommended_p_value` 0.0555, because its test of sphericity passes in that unit. Now
    `p_value` is 0.1002 in every unit.
  - Gone from the answer: `sphericity`, `recommended_p_value` and `recommended_p_basis`. The key
    `partial_eta_squared` held the generalized eta-squared, and is called
    `generalized_eta_squared` now.
  - An `anova_type` that the route does not know is answered 400. Version 1.2.0 answered it with
    a one-way ANOVA of independent groups. `POST /api/v1/anova/repeated-measures/` and
    `POST /api/v1/multivariate/manova/` compute the design they are named after and answer 400 to
    a request that names another design or none; without a type they computed a one-way ANOVA.
- **What to do:** compute again any repeated-measures result of version 1.2.0. A script that read
  `p_value` read the uncorrected p-value; one that read `recommended_p_value` reads `p_value` now.

### The Repeated Measures tab of the analysis hub computes in the browser

- **Where:** the tab "Repeated Measures ANOVA" under Advanced Statistics in the analysis hub.
- **What happens:** the tab sends the server a request that the server answers 400, so every
  result on it is the tab's own calculation in the browser, and the tab says so above the result
  ("Computed in your browser, not on the server"). With the setting "Auto (if needed)", which is
  the default, that calculation applies the Greenhouse-Geisser correction when a quantity it
  computes as Mauchly's W is below 0.75, and no correction otherwise: a rule of its own, and not
  the computation of the server.
- **Until it is fixed:** use the Repeated Measures design of `/modules/anova`.

## The t-test of two samples and the one-way ANOVA

Welch's t-test, Student's t-test, Welch's ANOVA and the one-way ANOVA are Guardian procedures. The
entries of this section say where the results of their two routes differ from version 1.2.0, and
what is not finished.

### A request that does not name the test gets Welch's test: results differ from version 1.2.0

- **Where:** `POST /api/v1/stats/ttest/` with two samples, `POST /api/v1/stats/anova/` with a
  one-way design, and the pages `/modules/t-test-real`, `/enhanced-analysis`,
  `/modules/hypothesis-testing` and `/modules/anova`.
- **What changed:** version 1.2.0 answered a two-sample request that said nothing about the
  variances with Student's t-test, and a one-way request with the classical F test. Both pool the
  variances of the groups. Such a request is answered with Welch's t-test and with Welch's ANOVA
  now, and the answer names the test that ran (`procedure`, `test_name`). Student's t-test is
  computed when the request asks for equal variances (`"equal_var": true`), and the classical
  one-way ANOVA when the request names it (`"anova_type": "one_way_anova"`).
  - Two samples of eight values (5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8,
    8.1, 7.2, 11.5, 9.0): the code of version 1.2.0 returns p = 0.0000933 with 14 degrees of
    freedom, and now the route returns p = 0.000561 with 8.33.
  - With a third group between them (5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4): the code of version
    1.2.0 returns F(2, 21) = 23.95, p = 0.0000038, and now the route returns F(2, 12.74) = 14.11,
    p = 0.00059.
  - With Welch's ANOVA, the sums of squares, the mean squares and the effect sizes of the answer
    are those of the classical one-way table, and the answer says so. Observed power is absent.
    Welch's F and its p-value are computed in double precision; the classical table has 50 digits.
  - Welch's ANOVA is not defined when a group has no variation. The answer then holds no F and no
    p-value, and says why.
- **What to do:** compute again any two-sample t-test or one-way ANOVA of version 1.2.0 that came
  from these routes or pages without a word on the variances, or name the test you mean. The
  analysis hub and `/statistics/advanced-tests` list Welch's t-test and Welch's ANOVA first, and
  Student's t-test and the one-way ANOVA with equal variances beside them under those names; each
  is computed when it is chosen. `/modules/t-test` opens with its switch "Assume equal variances"
  off and says which t-test runs.

### The comparisons of the Tukey and the Games-Howell test hold no p-value

- **Where:** `POST /api/v1/stats/anova/` with `post_hoc`.
- **What happens:** a comparison of the Tukey test holds the difference of the two means, a
  standard error and the statistic q; one of the Games-Howell test holds the difference, t, its
  degrees of freedom and a standard error. Neither holds a p-value or a decision. A comparison of
  the Bonferroni test holds a p-value and `adjusted_p_value`, which is the p-value times the
  number of comparisons and can be above 1. The Scheffe test decides against its critical value
  at the level 0.05, whatever level the request names.
- **What to do:** the p-value of a Tukey or a Games-Howell comparison follows from the
  studentized range distribution for the number of groups: for the Tukey test from q and the
  degrees of freedom within groups, for the Games-Howell test from t times the square root of 2
  and the degrees of freedom of the comparison (in R, `ptukey(q, k, df, lower.tail = FALSE)`; in
  SciPy, `scipy.stats.studentized_range.sf(q, k, df)`). Read an adjusted p-value above 1 as 1.

## A value that lies far from the others

The tests that this check belongs to (the t-tests, the analyses of variance and Pearson's
correlation) are Guardian procedures. The entry of this section says what the check does since
version 1.3.0 and what it does not find.

### The check is a warning, looks for one value in each sample, and needs three different values

- **Where:** Guardian's check for outliers, on the t-tests, the analyses of variance and Pearson's
  correlation: `POST /api/guardian/check/`, the engine, and `assumptions.outliers` in the answers
  of `POST /api/v1/stats/ttest/` and of a one-way design on `POST /api/v1/stats/anova/`.
- **What changed:** version 1.2.0 counted every value beyond 1.5 interquartile ranges of its
  group and called more than 10% of a group critical (where several groups held such values,
  more than 10% in the mean of those groups); the check then answered that the test cannot
  proceed. In a group of fewer than 10 values one such value is more than 10%. The check is
  Grubbs' test now, the largest studentized residual of each sample with the level of the
  request shared by the samples, and a finding is a warning: it stops no test.
- **What remains:** the check looks for one value in each sample, so two far values on the same
  side can hide each other. A sample of fewer than 3 different values is not looked at: fourteen
  values of 0 and one of 500 are answered "only 2 distinct values", and no far value is reported.
  The two-way and the repeated-measures designs of the ANOVA route still report the interquartile
  rule of that route.
- **What to do:** look at a plot of the data beside the answer.

## The chi-square test of independence

This test is a Guardian procedure.

### A chi-square test of a 2 x 2 table through the engine has another p-value than in version 1.2.0

- **Where:** a chi-square test of independence on a 2 x 2 table, computed by the engine: `POST
  /api/v1/autonomous/cascade/`. No page of the site calls that route.
- **What happens:** version 1.2.0 computed this test with Yates' continuity correction in the
  engine and without it on `POST /api/v1/categorical/chi-square/independence/`, and neither answer
  named its method. Both compute Pearson's chi-square without the correction now, and say so. For
  the table [[30, 20], [25, 35]] the engine answered p = 0.085 and answers p = 0.056. Without the
  correction the test can reject a true null hypothesis more often than its level says. Counted
  over every table of two groups of 10 to 100 subjects with one proportion of 0.1 to 0.5: in the
  33 designs in which the chi-square test runs for at least half of the samples, a test at the 5%
  level rejects in at most 6.1% of the samples in which it runs. With the correction it rejects
  in at most 4.0% of them, and in fewer than 2.5% in 13 of the 33 designs.
- **What to do:** compute such a result again. Where the corrected value is wanted, send the
  table to `POST /api/v1/categorical/chi-square/independence/` with `"yates_correction": true`;
  the answer names the method.

## Fisher's exact test

This test is a Guardian procedure, and its route puts each request to Guardian before it computes.

### P-values below one in a million could be wrong in version 1.2.0, and some requests are refused or get no result any more

- **Where:** `POST /api/v1/categorical/fishers/`. One page of the site calls that route: the tab of
  categorical tests of the analysis hub, for a 2 x 2 table, when the user asks for the test there.
- **What changed:** version 1.2.0 took a table for "as unlikely as the observed one" when its
  probability was below that of the observed table plus 1e-10. A small p-value came out too
  large: for the table [[30, 2], [3, 40]] the route answered p = 1.1e-10, where the p-value is
  3.0e-15, and its interpretation read "p = 0.0000"; for [[50, 0], [0, 50]] it answered
  p = 1.3e-10, where the p-value is 2.0e-29. Of 4,000 random tables with cells of 0 to 79, the
  1,513 with a p-value of 1e-6 or above were right; of the 747 with a p-value between 1e-12 and
  1e-6, 154 were wrong; of the 1,685 below 1e-12, 1,684. The other 55 ended the request with status
  500: a table with a zero in its first or its last cell and none in the two others. A value of
  `alternative` that was neither "two-sided" nor "greater" was computed as "less", a null and an
  unknown word among them. `true` in the place of a count was tested as the count 1. `alpha` was
  not read: the interpretation called a p-value of 0.027 "statistically significant" for a
  request at the level 0.01. The time grew with the square of the observations: a table of 12,600
  took 24 seconds on the machine of this record. Now the p-value is counted: every table with the
  margins of the observed one is weighted by the number of ways in which it arises, in whole
  numbers, and only the final division is rounded, to 50 digits. The route puts the request to
  Guardian before it computes, and returns the decision (`guardian`). A text, `true`, a missing
  value, a negative number or a number with decimals in the place of a count is answered 400, and
  so are an `alternative` that is none of the three words and an `alpha` that is no number between
  0 and 1. A table that is not 2 x 2 (400 in version 1.2.0) and a table with a row or a column of
  zeros (500) are answered 422, with the reason.
- **What remains:** the count is made while the number of tables with the margins of the observed
  one, times the binary digits of the number of ways to fill those margins, is at most
  1,000,000,000. A table of 50,400 observations ([[8000, 16000], [12000, 14400]]) is counted; one
  of 51,030 ([[8100, 16200], [12150, 14580]]) is answered 422 with a sentence that says how large
  the count would be, and nothing is computed for it. A table with few observations in a row or a
  column is counted whatever its total is. The interval of the odds ratio is a Wald interval at
  the 95% level whatever `alpha` is (`odds_ratio_ci_level` names the level), and none is reported
  for a table with a cell of zero. The odds ratio is the sample odds ratio.
- **What to do:** compute again a p-value of version 1.2.0 that was below 0.000001, and a result
  that came from a request with `true` among its counts or with an `alternative` other than
  "two-sided", "greater" and "less". Do not rely on the word "significant" in an interpretation
  of version 1.2.0 for a request whose `alpha` was not 0.05.

## The rank correlations

Spearman's rank correlation and Kendall's tau are Guardian procedures.

### P-values of few pairs, of rows in perfect order and of tied values differ from version 1.2.0

- **Where:** Spearman's rho and Kendall's tau, on `POST /api/v1/stats/correlation/` and through the
  engine (`POST /api/v1/autonomous/cascade/`).
- **What happens:** version 1.2.0 computed Spearman's p-value from the t distribution at every
  size, so rows in perfect order had p = 0: for 4 pairs, where no p-value can be below 0.083, the
  route said "highly significant (p < 0.001)". What is counted now, over every ordering of one
  variable against the other: both rank correlations for 3 to 9 pairs, tied values included;
  Kendall's tau without tied values below 50 pairs; and both with tied values from 10 to 49 pairs,
  where the orderings that give different data number at most 362,880. Two variables of two values
  each that agree in all of 10 pairs have 252 such orderings and get p = 0.0079 from both, the
  p-value of Fisher's exact test of the same table. The answer names the method ("exact",
  "exact, given the ties"). Values that are equal up to rounding are one rank: 0.1 + 0.2 and 0.3
  are tied, as 3 and 3 are when the same data are written in tenths. Rho and tau themselves are
  the engine's on both routes. Kendall's tau of the correlation route was wrong in version 1.2.0
  for pairs that are tied in both variables: 0.56 for the ten pairs above, where tau-b is 1.

  What stays an approximation: Spearman's p-value from 10 pairs on without tied values, or with so
  few of them that the orderings cannot be listed (the t distribution), and Kendall's from 50 pairs
  on, or from 10 pairs on with such tied values (the normal approximation with the correction for
  ties). Neither is reported below the smallest value that an exact p-value of the data can take.
  For 10 pairs the true level of these p-values, counted over all 3,628,800 orderings, is:

  | 10 pairs | Spearman's rho at a nominal 5% | at 1% | Kendall's tau at a nominal 5% | at 1% |
  |---|---|---|---|---|
  | no tied values | 5.44% | 1.26% | 4.66% (counted) | 0.91% (counted) |
  | one pair of equal values in one variable | 5.55% | 1.30% | 5.74% | 0.63% |
  | two pairs of equal values in one variable | 5.41% | 1.24% | 4.46% | 0.84% |
  | three pairs of equal values in one variable | 5.35% | 1.19% | 5.51% | 0.57% |
  | three equal values in one variable | 5.73% | 1.37% | 5.44% | 0.55% |
  | one pair of equal values in each variable | 5.39% | 1.24% | 4.47% | 0.84% |

  Far in the tail the t approximation is too small by more than that: 10 pairs without tied values
  in which one neighbouring pair is exchanged get p = 0.00000055, and the count gives 0.0000055.
  Two more limits remain. A rank correlation of 3 or 4 pairs cannot reach p = 0.05, and nothing
  says so before the test runs. No page shows the method of the p-value of a correlation yet; the
  answer of the route holds it (`p_value_method`).
- **What to do:** compute again a result of Spearman's rho or Kendall's tau with fewer than 10
  pairs, with rows in perfect order or with tied values, and a result of Kendall's tau without tied
  values from 34 to 49 pairs. From 10 pairs on, read a p-value of Spearman's rho that lies near
  the level as an approximation: its true level is a little above the nominal one.

### A variable that takes a single value is answered with status 422 on the correlation route

- **Where:** `POST /api/v1/stats/correlation/`, for Pearson's, Spearman's and Kendall's correlation.
- **What changed:** a variable that takes a single value has no correlation. Version 1.2.0
  answered such a request with status 500 for all three methods. Now the route puts its two
  columns to Guardian before it computes. Where the decision stops them because a variable takes a
  single value, as its values are counted or, for a rank correlation, as a rank test reads them,
  nothing is computed, and the answer has status 422, the sentence of the decision (`error`) and
  the decision (`guardian`). Where Guardian refuses the two columns, nothing is computed either,
  and the answer has status 400 and the sentence of the refusal: two variables that each take a
  single value ("every group is constant; there is no within-group variation to test"), and
  values above 1e50 in size ("the values are too large or too small in magnitude for
  double-precision arithmetic; express them in another unit"). Version 1.2.0 computed a
  correlation of values near 1e60, and it answered values that hold 1e308 and -1e308 with status
  500. What the test function of a rank correlation refuses is answered with status 400 and its
  sentence, for Spearman's correlation as for Kendall's tau.
- **What remains:** the route asks about its two columns and about nothing else. It reads no
  identifiers (`unit_ids`) and no declarations (`matched`, `declared_independent`), as before. A
  request that sends them gets the answer of its two columns, also where Guardian's check of the
  same request would stop it (a subject that contributes more than one row, identifiers that do
  not line up row by row). The answer to a request that runs does not hold the decision (the
  entry on the routes that do not ask Guardian themselves, below).
- **What to do:** read status 422 from this route as "no coefficient is defined for these data".
  Express values above 1e50 in another unit.

### A rank correlation of a variable whose range lies at one part in 10^12 of its size

- **Where:** Spearman's rank correlation and Kendall's tau through the engine
  (`POST /api/v1/autonomous/cascade/`), in builds of this version before its release. Version
  1.2.0 does not count values with a tolerance and is not touched: it answers the request below
  with rho = 0.098 and p = 0.854, from the t distribution.
- **What happened:** two functions answered one question, whether values differ beyond rounding,
  by two comparisons: one compared the range of the values with the tolerance, the other compared
  a value with a rounded sum. Where the range of a variable lies within rounding of one part in
  10^12 of its size they disagreed. For x = 2.000000000003 and 2.000000000005, three times each,
  with y = 1 to 6, Guardian's check said that the test can proceed, and the engine's route
  answered with status 422: "Spearman rank correlation could not be computed: a variable that
  takes a single value has no rank correlation".
- **What changed:** one comparison says whether values differ beyond rounding, a difference above
  the tolerance, wherever values are counted. The request is answered with rho = 0.098 and p = 1
  (tau = 0.086 and p = 1), the answer of the same data written as their ranks, by the engine, by
  the correlation route and by the check alike.
- **What remains:** at the tolerance a typed pair is one value or two according to the doubles it
  is read as. That is what a tolerance does at its edge; every place says the same of one
  variable now.

## The Friedman test

This test is a Guardian procedure, and its route puts each request to Guardian before it computes.

### `groups` holds the conditions, and some requests get no result any more: results differ from version 1.2.0

- **Where:** `POST /api/v1/nonparametric/friedman/`. The analysis hub and
  `/modules/nonparametric-real` send `measurements`; their results are the same as in version
  1.2.0.
- **What changed:** version 1.2.0 read every matrix as one row per subject, whether it came as
  `measurements`, as `groups` or as `data`. Now `measurements` holds one row per subject, `groups`
  holds one list per condition (the i-th value of each list belongs to the i-th subject), and the
  answer says how the request was read (`read`). The route asks Guardian first, returns the
  decision (`guardian`), and computes only what the decision lets run.
  - Three conditions on six subjects, sent as `groups`: version 1.2.0 returned chi-square = 14.62,
    p = 0.0121, the test of six conditions on three subjects; now the route returns chi-square =
    9.00, p = 0.0111.
  - Two conditions: version 1.2.0 returned a result (chi-square = 6.00, p = 0.0143 for two of the
    three); now the answer has status 422 and names the Wilcoxon signed-rank test.
  - Data without a difference to rank (every subject with the same value under every condition,
    or every value the same): version 1.2.0 returned chi-square = 0, p = 1; now 422 or 400, with
    the reason.
  - A text among the values was ranked as a value; now 400. A missing value ended the request with
    status 500; now the subject is left out and the decision says so.
  - A request with `measurements` and `groups` together, and a request with `data`, are answered
    400. `data` does not say which way its lists run.
- **What to do:** compute again a Friedman test of version 1.2.0 that was sent as `groups` with one
  list per condition. Send `measurements` or `groups`, and not `data`. For two conditions request
  the Wilcoxon signed-rank test. The Python client 0.4.0 sends `data` and is refused, as it was
  in version 1.2.0; call the route directly.

## The Kruskal-Wallis test

This test is a Guardian procedure, and its route puts each request to Guardian before it computes.

### Some requests are refused or get no result any more, and a missing value is left out: results differ from version 1.2.0

- **Where:** `POST /api/v1/nonparametric/kruskal-wallis/`.
- **What changed:** version 1.2.0 tested `true` among the values as the number 1 (three groups of
  six values: H = 1.31, p = 0.5195, where the numbers give H = 5.10, p = 0.0781), and answered
  groups without any variation with H = 0, p = 1. A text or a missing value among the values, one
  group, and groups sent by name ended the request with status 500. It did not read what a request
  declares of its design, and it took any value of `nan_policy`. Now the route puts the request to
  Guardian before it computes, and returns the decision (`guardian`). A text, `true` and groups
  without variation are answered 400. A missing value is left out, and the decision says so; with
  `"nan_policy": "raise"` such a request is answered 400. One group, groups declared as matched,
  and the same subjects in every group are answered 422, with the reason and, where one fits, the
  test to request.
- **What to do:** compute again a result of version 1.2.0 that came from a request with `true`
  among its values, and send numbers. Do not read a result of version 1.2.0 with H = 0 and p = 1
  as "no difference": such groups cannot be tested.

### Groups whose rank sums do not differ at all: version 1.2.0 answers with status 500 through the engine

- **Where:** the Kruskal-Wallis and the Friedman test through the engine
  (`POST /api/v1/autonomous/cascade/`); in version 1.2.0 also
  `POST /api/v1/genomics/differential-expression/` with three or more groups.
- **What happens in version 1.2.0:** SciPy takes each of the two statistics as the difference of
  two numbers of one size. Where the rank sums do not differ at all the statistic is 0, and SciPy
  returns a little less: H = -8.1e-14 for three groups that each hold 32 times the value 1 and 19
  times the value 2, and -5.7e-14 for 21 subjects that hold every rank of 7 conditions three
  times. SciPy 1.11.3 returns p = 1 beside such a statistic; SciPy 1.17.1 and 1.18.1 return no
  p-value. With SciPy 1.17.1 the engine's route of version 1.2.0 answers the first request with
  status 500. It answers the same data sent as a one-way ANOVA with status 500 as well, for a
  reason of the same kind and not because the test is replaced: the means of these groups do not
  differ at all, and SciPy's one-way ANOVA returned F = -1.9e-32 for them, the rounding of an F
  of zero, with no p-value. The differential-expression route answers the three groups with
  status 200, gives the gene a statistic of -0.0 and no p-value, and leaves it out of the count
  for the adjustment. (The engine of version 1.2.0 has
  no Friedman test.) This was read on the code of version 1.2.0 with SciPy 1.17.1. Its
  requirements ask for SciPy 1.10.1 or later, so a deployment holds the SciPy of the day its
  image was built.
- **What changed:** the engine computes both statistics from the ranks, in whole numbers. The
  statistic is one exact fraction that is rounded once: it is 0 where the rank sums do not
  differ, it is never below zero, and no bit of it depends on the order of the groups, the
  subjects or the conditions. Everywhere else it is SciPy's statistic up to its last places. The
  two requests above are answered with a statistic of 0 and p = 1. For two groups of 20 and 15
  values whose mean ranks are both 18, SciPy's statistic is 1.4e-14 with p = 0.99999990; the
  engine answers 0 and 1. The engine computes the one-way ANOVA itself as well, and answers the
  three groups above with F = 0 and p = 1.
- **What does not change:** `POST /api/v1/nonparametric/kruskal-wallis/` and
  `POST /api/v1/nonparametric/friedman/` compute with the platform's own calculator, in 50 digits.
  In both versions they answer the two requests with p = 1 and a statistic of 0 up to its 46th
  decimal place (the Friedman route writes 2E-47).
- **What to do:** in version 1.2.0, a Kruskal-Wallis or a one-way ANOVA request to
  `/api/v1/autonomous/cascade/` that ends with status 500, and a gene without a p-value in a
  differential-expression result with three or more groups, can be data whose rank sums or
  means do not differ at all: the answer is a statistic of 0 with p = 1.

## The question page (`/smart-analysis`)

### The question box answers no question: this version cannot read one

- **Where:** `/smart-analysis` and its route, `POST /api/v1/autonomous/query/`.
- **What happens:** a question is not read and nothing is analysed. The part of the server that
  reads a question has never been loaded: it is imported by a path that does not exist, and the
  failure is caught. Until this version the route went on without it and answered every question
  with the first test that the profile of the file suggested. Four questions about one file with
  a column of two groups and two columns of numbers, among them "Is there a relationship between
  weight and height?" and "banana", were each answered with the same t-test of the two groups,
  and the answer did not say which question it belonged to. The route now reads no file and runs
  no test. It answers every request with status 501 and one sentence: "This version cannot read
  a question, so nothing was analysed. Run the test you want on its own page." The page shows
  that sentence where the answer would be, and says before a file is uploaded that no question
  is answered. The upload and the summary of the variables work as before. While a question is
  typed, the page still shows beside it the kind of question it finds in the words,
  "Relationship" for example; the page finds that itself and does not send it. The README and
  the documentation of the Python and R clients still describe a question in plain English as
  read. Those two clients send the question under the name `question`, which the route never
  read: they were answered 400, 'A "query" field is required.', and get the sentence now.
- **Until it is fixed:** run the test you want on its own page, for example in the analysis hub
  (`/statistical-analysis-tools`), or through the route of that test.

### The Guided Wizard runs no analysis

- **Where:** the tab "Guided Wizard" of `/smart-analysis`.
- **What happens:** the wizard asks for a goal, a file and the variables, names a test
  ("Independent Samples t-test" for a comparison of two groups) and says "The Guardian system
  will validate statistical assumptions before running the analysis." The button "Run Analysis"
  sends nothing to the server and runs nothing. The next step, "Results", then says "No results
  yet. Go back to the Analysis step and click "Run Analysis"."
- **Until it is fixed:** run the test on its own page, for example in the analysis hub
  (`/statistical-analysis-tools`).

## The manuscript check (`/manuscript-verifier`)

Student's t-test, Welch's t-test and the paired t-test are Guardian procedures.

### Which t-test is recomputed for a sentence: verdicts differ from version 1.2.0

- **Where:** the report of `/manuscript-verifier` and the answers of `POST /api/v1/verify/analyze/`
  and `POST /api/v1/verify/bundle/`, for a sentence with a t statistic and a table of data.
- **What changed:** version 1.2.0 took the kind of t-test from the degrees of freedom in the
  brackets: with a decimal point, Welch's t-test; whole, Student's t-test of two independent
  groups, also where the sentence said "Welch's t-test" or "a paired t-test". It counted unequal
  variances against Welch's t-test. Now the words of the sentence decide the test (Welch, unequal
  variances, paired, dependent t-test, Student's t-test, equal variances). Without such a word,
  every t-test that the printed degrees of freedom allow is recomputed, and the one that
  reproduces the statistic is named. Unequal variances are not counted against Welch's t-test.
  - Two groups of 8 and 14 values, "Welch's t-test" and "t(16) = -6.71": version 1.2.0 recomputed
    Student's t-test, t = -5.26, and gave DISCREPANT; now Welch's t-test is recomputed and the
    verdict is VERIFIED. The same statistic without a word is VERIFIED too, as Welch's t-test.
  - Two levels of 10 rows, "A paired t-test" and "t(9) = -13.48": version 1.2.0 recomputed
    Student's t-test of two groups, t = -1.10, and gave DISCREPANT; now the paired t-test is
    recomputed and the verdict is VERIFIED.
  - Degrees of freedom that fit no t-test on the table give INSUFFICIENT_DATA; version 1.2.0 did
    not look at them.
- **What remains:**
  - Only the sentence that holds the statistic is read. A test that is named once in the Methods
    section is not read there.
  - When more than one t-test reproduces the statistic, or none, the test is "not determined".
    That is not a verdict of its own: the claim is VERIFIED or DISCREPANT by its number, names no
    test and has no verdict on assumptions; `recomputed.determined_by` and a note of the claim say
    so. Two groups of the same size with like variances are the common case: Student's and Welch's
    t-test then have the same statistic and nearly the same degrees of freedom.
  - The check links a table with one column of values and one column of two groups. A table with
    one column for each occasion is not linked: a paired t-test of such a table gets
    INSUFFICIENT_DATA. In a table of the first form, the pairs of a paired t-test are the rows of
    the two levels in the order of the table; no column of subjects is read.
- **What to do:** run again a check of version 1.2.0 whose manuscript reports a Welch's or a paired
  t-test. For a paired t-test, give the table with one column of values and one column of the
  occasion, with the subjects in the same order in both occasions. Beside a VERIFIED or a
  DISCREPANT verdict of a t statistic, read `recomputed.determined_by`.

### The report does not say that rows were left out

- **Where:** the table of claims, for a test that was re-run on a data file with missing values.
- **What happens:** the server re-runs the test on the complete rows and adds a note to the claim,
  such as "2 of 40 rows have a missing value ... and were left out of both columns". The page
  shows a claim's notes only when they report a conflict, so this note is not shown.
- **Until it is fixed:** read the notes of each claim in the answer of the API (`claims[].notes`).

### A reported "p < .001" is printed as "0.0010"

- **Where:** the column "Reported p" of the table of claims.
- **What happens:** the page prints the bound of an inequality as if it were the reported value,
  with four decimals. A p-value of exactly 0 is printed as "0".
- **Until it is fixed:** read the reported p-value in the manuscript itself.

### A figure image or a scanned PDF is not read

- **Where:** a bundle that holds a figure as an image (PNG, JPEG, TIFF and the like), or a
  manuscript that is a scan without a text layer.
- **What happens:** the page asks for "figure images" and names "PNG / JPEG / TIFF". The server
  image holds no program that reads text from a picture, so no picture is read. With a figure
  among the files, the report is made from the other files. The line "Ingestion report" counts
  "0 image", and the table under it, which is closed until it is clicked, lists the figure as
  "skipped", with "no statistic could be extracted from the figure" and "OCR unavailable: the
  tesseract binary / pytesseract is not installed." A statistic that is printed only in a figure
  is therefore not among the claims of the report. A scanned PDF as the only manuscript is
  refused with "No manuscript text could be extracted from the bundle (no readable manuscript or
  OCR'able figure was found)."
- **Until it is fixed:** give the manuscript as a file with a text layer (a PDF with text, DOCX,
  LaTeX or JATS-XML), and check by hand the statistics that stand only in a figure.

## The routes of the tests

The tests of this section are Guardian procedures.

### Routes that compute a procedure of the registry and do not ask Guardian themselves

- **Where:** 13 routes:
  `POST /api/v1/anova/repeated-measures/`,
  `POST /api/v1/categorical/chi-square/independence/`,
  `POST /api/v1/regression/`,
  `POST /api/v1/regression/lasso/`,
  `POST /api/v1/regression/linear/`,
  `POST /api/v1/regression/logistic/`,
  `POST /api/v1/regression/multiple/`,
  `POST /api/v1/regression/polynomial/`,
  `POST /api/v1/regression/ridge/`,
  `POST /api/v1/stats/anova/`,
  `POST /api/v1/stats/correlation/`,
  `POST /api/v1/stats/regression/`,
  `POST /api/v1/stats/ttest/`.
- **What happens:** each computes one of Guardian's procedures (the list is in the next section)
  and returns the result without putting the request to Guardian. Three of them take a part of
  their answer from Guardian's engine. `POST /api/v1/stats/ttest/` for two samples and
  `POST /api/v1/stats/anova/` for a one-way design report the check of equal variances as the
  engine reports it for the test that ran (`assumptions.equal_variance`,
  `assumptions.homogeneity`), and Welch's ANOVA is computed by the engine's function, with the
  engine's sentence when it is not defined. The same two routes report a value that lies far from
  the others as the engine finds it (`assumptions.outliers`; the t-test route for each of its
  three designs). `POST /api/v1/stats/correlation/` returns Spearman's rho and Kendall's tau, their
  p-values and the method of each from the engine's two functions. It is the one route of the 13
  that asks Guardian: it puts its two columns to it, without identifiers or declarations, and
  follows a refusal (status 400) and a stop (status 422; the entry in the section on the rank
  correlations). Its answer to a request that runs does not hold the decision. Nothing else in an answer of
  these routes says what Guardian finds; the other checks that some of them report are their own.
  A page of the site
  that shows a Guardian panel beside such a result gets the panel from a request of its own to
  `POST /api/guardian/check/`. The route of the ANOVA and the routes of the regressions also
  compute analyses that are not Guardian procedures; the answers of those say "not assessed by
  Guardian" (next section).
- **What to do:** send the same data and the name of the test to `POST /api/guardian/check/`, and
  read its answer beside the result.

## The unit of analysis

### Identifiers are compared as written

- **Where:** `unit_ids`, in a request to `POST /api/guardian/check/`, to `POST
  /api/v1/autonomous/cascade/` and to `POST /api/v1/nonparametric/friedman/`.
- **What happens:** two observations belong to one subject when their identifiers are equal as
  they were written. "s1" and "S1" are two subjects, and so are "01" and "1". A request in which
  one subject is written in two such ways is read as an independent design, and a test that
  assumes independence runs. What the eye cannot tell apart is refused, because it comes from
  how a column was read or copied: a number in one group and a text in the other (1 and "1"),
  two texts that look the same and are written differently (spaces at the ends, a character
  without a width, a letter with its accent written in two ways), and an identifier that is
  missing.
- **What to do:** write every subject in one spelling and one case before sending.

## The t-test page (`/modules/t-test-real`)

### Mean difference, confidence interval and effect size read "N/A"

- **Where:** the results of a paired test and of a one-sample test.
- **What happens:** the three fields show "N/A". For these two tests the server answers with the
  statistic, the degrees of freedom, the p-value and the standard error, and with no mean
  difference, no confidence interval and no effect size. For two independent samples all three
  are shown.
- **Until it is fixed:** the answer of `POST /api/v1/stats/ttest/` holds the mean of the differences
  of a paired test as `high_precision_result.mean`, next to its standard error (`se`).

## The analysis hub (`/statistical-analysis-tools`)

### The guidelines tell the reader to choose a test from a normality test

- **Where:** "Guidelines for Statistical Testing" on the Statistical Tests page, before a category
  of tests is chosen.
- **What happens:** the text says "Use normality tests before parametric tests" and "Parametric
  tests for normal data, non-parametric for others". Choosing between a test and its rank
  counterpart from a normality test on the same data changes the error rate of the test that is
  then run. Since version 1.3.0 the answers of `POST /api/v1/stats/ttest/`,
  `POST /api/v1/stats/anova/` and `POST /api/guardian/validate/normality/` no longer give this
  advice; the page still does.
- **Until it is fixed:** choose the test from the design of the study and the kind of outcome, and
  read the assumption checks as a report on that test.

### The paired t-test shows no mean difference

- **Where:** "Paired Samples t-test Results" on the Parametric Tests tab.
- **What happens:** the row "Mean Difference" shows a dash. The standard error, the t-statistic, the
  degrees of freedom and the p-value are shown. The server sends the mean of the differences under
  one name and the tab looks for it under another.
- **Until it is fixed:** the mean difference is the t-statistic times the standard error, both of
  which the table shows.

### The debugger of a paired test says that it has no numeric data

- **Where:** "Debug Analysis" under the result of a paired t-test, of a Wilcoxon signed-rank test
  and of a Friedman test.
- **What happens:** the panel is marked "CRITICAL", shows "Data Quality POOR" and "n = N/A", and
  lists the issue "No numeric data available for analysis". It is handed the columns in a form it
  does not read. The word under "Effect Size" is chosen without regard to the sign: a negative
  effect size reads "Small" whatever its size, so a signed-rank result with r = -1.000, the
  largest there is, reads "Small".
- **Until it is fixed:** disregard the "CRITICAL" mark, the data-quality line and the word under the
  effect size of this panel for these tests.

### Of the four rank tests, Guardian is asked about the Mann-Whitney test only

- **Where:** the Non-Parametric Tests tab.
- **What happens:** a Guardian check is requested for the Mann-Whitney test. For the
  Kruskal-Wallis, the Wilcoxon signed-rank and the Friedman test none is requested: no Guardian
  panel appears, and the debugger under the result lists "No assumption checks were performed".
- **Until it is fixed:** for these three tests the absence of a Guardian panel says nothing about
  their assumptions. Check them yourself.

### The regression module ends every run with "performLinearRegression is not a function"

- **Where:** Module 7, "Advanced Regression Analysis".
- **What happens:** "Perform Regression" shows "Error" and a message that ends
  "performLinearRegression is not a function", and nothing is sent to the server. The module calls
  methods that its service does not have, for each of its eight regression types and for a
  prediction; the service has them under other names. The request the service would send is
  refused by the server as well, because it lacks the field `type`. Before that, "Parse Data"
  shows a Guardian panel for the typed rows ("All assumptions satisfied. Safe to proceed with
  analysis." for eight rows of two columns), although no regression follows.
- **Until it is fixed:** ask the server directly. `POST /api/v1/regression/` with
  `{"type": "simple_linear", "X": [...], "y": [...]}` answers with the coefficients.

### A file of 150,000 rows replaces the Data Profiling module with the error screen

- **Where:** Module 1, "Data Profiling", after a file is chosen.
- **What happens:** a file of 100,000 rows is profiled. A file of 150,000 rows or more replaces
  the whole page with "Something went wrong", "Application Error", "RangeError: Maximum call
  stack size exceeded". Tried in Chrome with files of two columns, a group and a number: 100,000
  rows (1.05 MB) were profiled; 150,000 rows (1.27 MB), 200,000 rows (1.7 MB) and 1,000,000 rows
  (8.5 MB) gave the error screen. The note under the button says "Max File Size: 10MB
  (recommended for browser performance)". The reason: for the histogram of a numeric column the
  page takes the smallest and the largest value with `Math.min(...data)` and `Math.max(...data)`,
  which hand every value of the column to one call, and a browser accepts only so many; where
  the limit lies differs from browser to browser.
- **Until it is fixed:** profile a file of at most 100,000 rows, or a sample of the rows. After
  the error screen, open the hub again; the file has to be chosen again.

## Statistical quality control (`/sqc-analysis`)

### The "Measurement Column" menu of a control chart is empty

- **Where:** step 2, "Configure Chart Parameters", after a file was uploaded or the example data
  were loaded.
- **What happens:** the menu offers no column, so no control chart can be asked for on this page.
  The upload step records each column as numeric or categorical in one form, and the chart step
  reads another.
- **Until it is fixed:** ask for the chart through the API
  (`POST /api/v1/sqc-analysis/quick-control-chart/`).

## The quality-control lessons (`/sqc-learn`)

### In three lessons the button that asks the server ends in "is not a function"

- **Where:** lesson 2, "Variables Control Charts", and lesson 3, "Attributes Control Charts", the
  button "Perform Statistical Analysis"; lesson 6, "Acceptance Sampling", the button "Generate
  Optimal Plan with Backend API".
- **What happens:** a red box appears under the button: "Backend Error: ie is not a function" in
  lessons 2 and 3, "H is not a function" in lesson 6. The letters before "is not a function" are
  the short names of one build and can differ in the next. No request is sent. The lesson stays
  on the page, with the chart and the numbers that the browser computes. The reason: the three
  lessons take `quickControlChart` and `quickAcceptanceSampling` from a helper
  (`useSQCAnalysisAPI.js`) that has no function of either name.
- **Until it is fixed:** go on with the lesson without that button.

## Confidence intervals (`/confidence-intervals/calculators`)

### Every calculator asks for a project, and none can be made

- **Where:** the Calculators tab.
- **What happens:** each calculator shows "Please select or create a project to start
  calculations." The Project menu is disabled, and the page has no way to create a project. The
  "Differences" calculator would send its request to an address that the server does not have.
- **Until it is fixed:** use the API: `POST /api/v1/confidence-intervals/calculate/mean/`,
  `.../calculate/proportion/`, `.../calculate/compare/` or `.../calculate/bootstrap/`.

## The causal-inference page (`/modules/causal-inference`)

### Analysing a graph replaces the page with the error screen, and two boxes of a result stay empty

- **Where:** the page has no entry in the navigation; it answers at its address. Tab "DAG
  Builder", and the result of the tab "Diff-in-Diff".
- **What happens:** when a graph is analysed, the whole page is replaced by "Something went
  wrong", with a message that ends "adjustment_sets.map is not a function": the page reads the
  adjustment sets as a list, and the server sends an object. On the tab "Diff-in-Diff" the
  estimate, its interval and its p-value are shown, and the boxes "Std. Error" and "t-statistic"
  stay empty: the page looks for `se` and `t_stat`, and the server sends `std_error` and
  `t_statistic`.
- **Until it is fixed:** ask the server directly: `POST /api/v1/core/causal/dag/analyze/` for a
  graph (the sets are under `results.adjustment_sets.valid_adjustment_sets`), and
  `POST /api/v1/core/causal/did/` for the two missing numbers (`results.std_error`,
  `results.t_statistic`).

## The AI advisor (the button at the lower right of every page)

### The advisor answers from fixed templates

- **Where:** the panel "StickAI", and the routes under `/api/v1/ai-advisor/`.
- **What happens:** no language model is connected. The server answers a question with status
  503, and the panel then shows a text of its own under the line "AI service unavailable —
  showing offline template responses based on Guardian context." The text is chosen by words of
  the question and is not an answer to it: "How do I compare means between two groups?" got a
  list of what the advisor can assist with. The same line tells the reader to set
  `ANTHROPIC_API_KEY` and to restart the server. Whether a key turns the advisor on was not
  tried: the request that the server then makes names the model `claude-sonnet-4-20250514`,
  which was retired on 15 June 2026. The routes `quick-recommend/`,
  `interpret/`, `methods-section/` and `assumption-guidance/` answer with status 500 and the
  sentence "AI Advisor is not available."; the tab "Methods Writer" then writes its text from a
  template of its own.
- **Until it is fixed:** read a text of the panel as a general note. It was not written for your
  question or for your data.

## The regression routes

### A regression with an exact fit is answered with status 500 and an empty message, or without an F test

- **Where:** `POST /api/v1/regression/`, the routes under it and `POST /api/v1/stats/regression/`,
  for ordinary least squares (`"type": "simple_linear"` or `"multiple_linear"`); and the tab
  "Regression" of `/modules/correlation-regression`.
- **What happens:** an exact line with one predictor, a response that does not vary and a request
  of two rows are answered with status 500 and an empty message. When the response is an exact
  function of two or more predictors, the answer depends on how the arithmetic rounds. For
  a = 1, 2, ..., 6, b = 2, 1, 5, 3, 8, 2 and y = 1 + 2a - b the answer has an R squared of 1 and
  no F test (`f_statistic` and `f_p_value` are null); with b = 2, 1, 4, 3, 6, 2 the same request
  is answered with status 500 and an empty message. The page does not show the F test. For an
  exact line it shows "Request failed with status code 500". For an exact fit with two
  predictors it shows the same message in the second example, and standard errors of 0.00000
  and an AIC of -1339.50 in the first. It shows a dash for the standard error and the p-value of
  the intercept, which the server sends. Until version 1.3.0 the p-value of the F test was
  reported as 0 when it lay below about 1e-16; it is computed in full now.
- **Until it is fixed:** a status of 500 with an empty message from these routes can mean that
  the fit is exact, that the response does not vary, or that there are two rows only. Look at the
  data for that before sending the request again.

## Closing an account

### The e-mail address, the saved projects and the receipts are kept

- **Where:** "Close my account" on `/privacy-settings`.
- **What happens:** the account is closed and its data are deleted or anonymised as the dialog
  lists. Two things are kept, and the dialog and the Privacy & data page say so: the e-mail
  address stays in the database, because it is also the username, and saved projects and receipts
  are not deleted and stay linked to the deactivated account.
- **Until it is fixed:** the software has no tool that removes the address, the projects or the
  receipts. One is planned for after version 1.3.0.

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
verdict applies to it.**

**What counts as an analysis:** a result that a reader could report in a paper, as a finding or as
a planning number, and that rests on assumptions about data. Every route that answers with an
analysis that is not one of the procedures above says so in every result it returns:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

An answer that is an error carries no such statement.

The statement stands on the answers of mixed models and the intraclass correlation, Bayesian
tests, the p-curve, causal inference, survival analysis, meta-analysis, the handling of missing
data, the normality tests on request, the interval calculators, power and sample-size
calculations, corrections for multiple testing, factor analysis, principal components, the fit of
a distribution, process capability, analysis of covariance, and four routes of quality control
(a control chart, process capability, a measurement-system analysis, an acceptance-sampling plan).
It stands on the tests on ranks and on categories that are not among the procedures above: the
binomial, multinomial, goodness-of-fit, G, McNemar and Cochran's Q tests; Mood's median test, the
Jonckheere-Terpstra and Page trend tests, the post-hoc comparisons on ranks; and the
effect sizes of both families.

It does not stand on a probability read from a distribution, a random sample, a simulation,
descriptive statistics or a recommendation in words. None of these is an analysis in the sense
above.

Two views compute both kinds, by what the request names. `POST /api/v1/stats/anova/` answers a
two-way design and a MANOVA with the statement, and a one-way or a repeated-measures ANOVA without
it. `POST /api/v1/regression/`, the routes under it and `POST /api/v1/stats/regression/` answer
ordinary least squares without it, and a polynomial, logistic, ridge, lasso, robust, quantile or
stepwise regression with it.

`backend/tests/test_every_route_is_sorted.py` holds every route of the API, sorted into those
Guardian assesses, those whose answers carry the statement, and those that are not an analysis. A
route that is in none of the three lists fails that test.

`POST /api/guardian/check/` knows 23 names of such analyses; the API documentation lists them. It
answers a request that carries one of them with the same statement and nothing else: no list of
checks, no finding and no score. Until version 1.3.0 it answered 22 of them with checks borrowed
from the tests on means and, where they found nothing, a full score. The other one is
`chi_square_goodness_of_fit`, the name under which the route of that test reports its method:
version 1.2.0 answered it with the checks of the chi-square test of a table. A name that the
check does not know is refused with status 400.

## The suggestion of a transformation

### The "estimated p-value" of a suggested transformation is not computed from a transformation (not assessed by Guardian)

- **Where:** `POST /api/guardian/transformation/suggest/`, fields `estimated_p_value` and
  `expected_improvement`; and the dialog that the "Fix Data" button of a Guardian warning opens,
  which shows them as "Estimated p-value" and "Expected Improvement".
- **What happens:** the route tests the column for normality and reports that p-value
  (`current_p_value`). The estimate for the transformation it recommends is that p-value times a
  fixed number (12, 15, 18 or 20, by the kind of skewness, with an upper limit of 0.12 to 0.20),
  or 0.15 when it recommends a rank transformation, and `expected_improvement` is computed from
  the estimate. No transformation is run for either number. For a right-skewed column of 24
  values (p = 0.00000023) the estimate was 0.0000047, and the column after the recommended
  Box-Cox transformation has p = 0.21. For a left-skewed column (p = 0.00000023) the estimate was
  0.0000028, and the column after the recommended inverse transformation has p = 3.9e-10: a
  smaller p-value than before the transformation.
- **What to do:** disregard both numbers. `POST /api/guardian/transformation/validate/` reports
  the p-value of a column that was transformed.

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

### The six sets of routes that were to keep an analysis are gone (not assessed by Guardian)

- **Where:** `/api/v1/sqc-analysis/control-charts/`, `/api/v1/sqc-analysis/process-capability/`,
  `/api/v1/sqc-analysis/acceptance-sampling/`, `/api/v1/sqc-analysis/msa/`,
  `/api/v1/sqc-analysis/economic-design/` and `/api/v1/sqc-analysis/spc-implementation/`.
- **What happens:** every address under these six is answered 404 since version 1.3.0. In version
  1.2.0 they needed a sign-in, and creating, listing, reading, changing and deleting an analysis
  were answered 500: the views were written for a data set, a session and a result record that
  this module never had. No page of the site called any of them. Four actions under them did
  compute, from the request alone, and went with them: `economic-design/calculate_roi/`,
  `economic-design/compare_alternatives/`, `economic-design/cost_of_quality/` and
  `spc-implementation/industry_recommendations/`.
- **What to do:** four routes of the same API compute without keeping the analysis:
  `POST /api/v1/sqc-analysis/quick-control-chart/`, `POST /api/v1/sqc-analysis/quick-capability/`,
  `POST /api/v1/sqc-analysis/quick-sampling/` and `POST /api/v1/sqc-analysis/quick-msa/`. For the
  four actions that went there is no route any more.
