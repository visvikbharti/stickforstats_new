# StickForStats v1.3.0: release notes

This file is written while version 1.3.0 is being prepared. It holds what is finished and tested on
the branch, section by section, and it is completed at the release.

## The Wilcoxon signed-rank test and the Mann-Whitney test

Results of these two tests on tied or decimal data, on data with pairs that do not differ, on two
groups of 9 to 50 values, and for one-sided signed-rank requests differ from version 1.2.0.
Compute such results again.

### What changed

- **One place.** Five files of the backend computed these two tests, and they did not agree on the
  pairs that do not differ or on the method. One module computes both now
  (`backend/core/utils/rank_tests.py`), through the functions of the Guardian router, for the two
  routes under `/api/v1/nonparametric/`, the engine behind `/api/v1/autonomous/`, and every other
  caller. A test fails when one of the two tests is computed anywhere else.
- **Pairs that do not differ are left out**, which is Wilcoxon's own method.
- **Differences that are equal on paper are ranked as ties.** In the machine 5.4 - 5.1 and
  6.3 - 6.0 differ in their last binary digit. Differences that are equal up to rounding get one
  rank, so a signed-rank result does not depend on the unit in which the data were typed.
- **Exact p-values in a stated range.** The signed-rank test reports an exact p-value for up to
  500 non-zero differences, and the Mann-Whitney test when both groups have at most 50 values, or
  the smaller at most 8 and the larger at most 1,000. With tied ranks it is the exact p-value
  given the ties. The arrangements are counted by the platform; no exact method of SciPy is
  called. Outside these sizes the p-value is SciPy's normal approximation with the correction for
  ties. The two-sided p-value is twice the smaller tail.
- **Every result names its method**: "exact", "exact, given the ties", "normal approximation" or
  "normal approximation with the correction for ties" (`p_value_method` in the answer of a route,
  `additional.method` in an answer of the engine).
- **A one-sided signed-rank request follows the direction it names.**
- **An option that asks for another computation is answered 400**: `zero_method` "pratt" or
  "zsplit", `correction` true, `use_continuity` false.

### Examples

Each line was computed with the code of version 1.2.0 and with this branch, both with SciPy 1.17.1.

| Sample | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| Seven pairs that each differ by 0.3 on paper (before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4) | signed-rank route 0.15625, engine 0.171875; written in tenths 0.375 and 0.453125 | 0.453125 in every unit, "exact, given the ties" |
| Nine pairs that do not differ and five that rise | signed-rank route 0.000122 | 0.0625, "exact" |
| Six positive and fifteen negative differences of one size | signed-rank route 0.0888, engine 0.0495 | 0.0784, "exact, given the ties" |
| [1, 1, 2] against [3, 3, 3, 4] | Mann-Whitney route 0.0416 | 0.0571, "exact, given the ties" |
| Ten values against ten, no overlap, no ties | Mann-Whitney route 0.000011, engine 0.00018 | 0.000011, "exact" |
| Ten pairs, the first sample above the second in each, signed-rank, "greater" | 1 | 0.00098, "exact" |

The third line is why the range of exact p-values is wide: with ties, the normal approximation
rejects too often. For 21 differences of one size, 6 of them positive, it gives p = 0.0495, below
the 5% level, where the exact p-value is 0.0784.

### A known limit

Outside the sizes above, a Mann-Whitney sample with very few distinct values, such as scores or
counts of 0 and 1, still gets the normal approximation, and it is too small there. With two
distinct values and 51 values against 51, a test at the 5% level rejects a true null hypothesis in
up to 11.8% of samples; with 9 against 51, in up to 15.0%. One value that differs from the other
59, and stands in the group of 9, gets p = 0.020, where the exact p-value is 0.30. SciPy and R
return the same approximation. `KNOWN_ISSUES.md` says what to do meanwhile.

### How the exact p-values are tested

`backend/tests/rank_counts.py` counts both null distributions in whole numbers, with a ranking of
its own and no rounding anywhere. The tests compare the platform's p-values with that count on
both sides of every size named above, with and without ties, and with every arrangement listed
for small samples. Another order of the rows, or of the two groups, changes no bit of a result.


## Changes of a default

### The t-test route computes Welch's t-test unless it is asked for equal variances

A two-sample request to `POST /api/v1/stats/ttest/` that says nothing about the variances was
answered with Student's t-test, which pools them. It is answered with Welch's t-test now, as the
engine and Guardian's check answer a request for "a t-test". The p-value, the degrees of freedom
and the confidence interval of such a request differ from version 1.2.0. Compute such results
again, or ask for the test you mean.

- **Student's t-test is computed when the request asks for equal variances**: `"equal_var": true`
  (or `"equal_variance": true`, or `"parameters": {"equal_var": true}`).
- **The answer names the test that ran**: `procedure` holds its name in the Guardian registry
  (`welch_t`, `independent_t`, `paired_t`, `one_sample_t`), and `test_name` its label.
- **The check of equal variances is reported with the test that ran**
  (`assumptions.equal_variance`), as the engine reports it. For Welch's t-test equal variances are
  no assumption: the check is reported for information, with the reason "Not an assumption of
  Welch's test.", and is neither met nor unmet. For Student's t-test it is an assumption: unmet,
  the block holds the reason and names `welch_t` beside it (`counterpart`). A check that could not
  be made is "not_evaluated", neither met nor unmet; version 1.2.0 reported it as not met.
- **No sentence advises another test.** Version 1.2.0 put "Variances appear unequal. Welch's
  t-test is recommended." into `recommendations`, also when Welch's t-test was the test that ran.
- Inside `parameters`, `equal_var` holds `true` or `false`. Version 1.2.0 read its value as Python
  does, so the text "no" asked for Student's t-test; such a request is answered 400 now.
- On the site, the analysis hub and `/statistics/advanced-tests` list Welch's t-test first and
  Student's t-test beside it under its name of the registry, "Student's t-test (equal
  variances)"; for three or more groups they list Welch's ANOVA first and the classical test as
  "One-way ANOVA (equal variances)". `/modules/t-test` opens with its switch "Assume equal
  variances" off and says which t-test runs. `/modules/t-test-real` and
  `/enhanced-analysis` send two groups and nothing else: they show Welch's t-test now, and name
  it. The lesson at `/modules/hypothesis-testing` sends two groups and nothing else as well.

Two samples of eight values, 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8, 8.1,
7.2, 11.5, 9.0, sent to the code of version 1.2.0 and to this branch:

| Request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| nothing about the variances | Student's: 14 degrees of freedom, p = 0.0000933, difference -4.767 to -2.058 | Welch's: 8.33 degrees of freedom, p = 0.000561, difference -4.859 to -1.966 |
| `"equal_var": true` | Student's, the same numbers | Student's, the same numbers |
| `"equal_var": false` | Welch's, p = 0.000561 | Welch's, p = 0.000561 |
| `"parameters": {"equal_var": "no"}` | Student's | status 400 |


### The ANOVA route computes Welch's ANOVA for a one-way request unless the classical test is named

A one-way request to `POST /api/v1/stats/anova/` (`"anova_type": "one_way"`, or no type) was
answered with the classical F test, which pools the variances of the groups. It is answered with
Welch's ANOVA now. F, its second degrees of freedom and the p-value of such a request differ from
version 1.2.0. Compute such results again, or name the test you mean.

- **Each of the registry's two names asks for one test**: `"anova_type": "one_way_anova"` for the
  classical one-way F test, `"welch_anova"` for Welch's. Version 1.2.0 answered both names, and
  every other name it did not know, with the classical test. A name the route does not know is
  refused with status 400 and the list of types.
- **The answer names the test that ran** (`procedure`, `test_name`).
- **Equal variances are reported with the test that ran** (`assumptions.homogeneity`), as the
  engine reports them: for information with Welch's ANOVA; as an assumption with the classical
  test, with the registry's reason and `welch_anova` beside it. A check that could not be made (a
  group of two values, for one) is "not_evaluated", neither met nor unmet, and says why; version
  1.2.0 reported it as not met. No sentence advises another test: version 1.2.0 put "Homogeneity
  of variances violated. Consider Welch's ANOVA." into `recommendations`.
- **A post-hoc test runs only when the request names one, and as named**: `tukey`, `bonferroni`,
  `scheffe` or `games_howell`. The answer names it and says whether it assumes equal variances
  (`post_hoc.name`, `post_hoc.assumes_equal_variances`). The first three do, as they are computed
  here: their error term is the pooled mean square of the classical table. When Welch's ANOVA ran
  with one of the three, `post_hoc.note` holds one sentence that says so and names the two
  consistent requests: Welch's ANOVA with the Games-Howell test, or the classical one-way ANOVA
  with that post-hoc test. The sentence follows from the request and not from the data, and
  nothing is refused.
- **`dunnett`, `sidak`, `holm` and `lsd` are refused** with status 400 and the list of the four
  tests that are computed. Version 1.2.0 accepted the four names and then ended the whole request
  with status 422.
- **Effect sizes**: eta squared, omega squared and Cohen's f come from the sums of squares of the
  classical table, whichever F test ran, and the answer says so. Observed power belongs to the
  classical F test and is absent with Welch's ANOVA.
- **What the answer says of 50 digits it says of the classical table.** Welch's F and its p-value
  are computed in double precision, and `metadata` says which is which. The comparison with
  standard precision is made for the classical test only.
- **Welch's ANOVA is not defined for a group without variation.** The answer then holds no F and
  no p-value, and says why (`not_defined`).
- On the site, the analysis hub offers Welch's ANOVA first and the classical test beside it as
  "One-way ANOVA (equal variances)", and asks for each by its name. `/modules/anova` sends a
  one-way request with Bonferroni comparisons: it shows
  Welch's ANOVA now, names it, and shows the sentence about those comparisons.

Three groups of eight values, 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0; 5.6, 5.9, 6.4, 5.2, 6.1,
5.8, 6.6, 5.4; and 7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0, sent to the code of version 1.2.0 and
to this branch. R 4.4.1 (`oneway.test`) gives the numbers of both tests.

| Request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| `"anova_type": "one_way"`, or no type | classical: F(2, 21) = 23.95, p = 0.0000038 | Welch's: F(2, 12.74) = 14.11, p = 0.00059 |
| `"anova_type": "welch_anova"` | classical, the same numbers | Welch's, the same numbers |
| `"anova_type": "one_way_anova"` | classical, the same numbers | classical, the same numbers |
| `"post_hoc": "dunnett"` | status 422, and no ANOVA | status 400, with the list |


## The chi-square test of a 2 x 2 table has one p-value

A chi-square test of independence on a 2 x 2 table that ran through the engine
(`POST /api/v1/autonomous/cascade/`) has another p-value than in version 1.2.0. Compute such
results again. No page of the site calls that route.

Fixed: the two chi-square routes answered `"independence": true` and `"random_sampling": true`
under `assumptions_met` for every table, although nothing checks either. Both are `null` now;
`expected_frequencies_ge_5` is computed as before.

### What changed

- **The engine applies no continuity correction.** Version 1.2.0 computed the engine's chi-square
  test of a 2 x 2 table with Yates' continuity correction, because SciPy applies it unless it is
  told not to, and the answer did not say so. `POST /api/v1/categorical/chi-square/independence/`
  computed the same test without the correction. One table had two p-values on the platform.
- **Both answers name the method**: "Pearson's chi-square, no continuity correction"
  (`results.method` and `results.continuity_correction` in the answer of the route,
  `additional.method` and `additional.continuity_correction` in an answer of the engine).
- **The route applies the correction when the request asks for it**, with
  `"yates_correction": true`, as before, and names "Pearson's chi-square, with Yates' continuity
  correction". The field holds `true` or `false`. Version 1.2.0 read its value as Python does, so
  the texts "no" and "false" applied the correction; such a request is answered 400 now.
- A 2 x 2 table with an expected count under 5 is computed as Fisher's exact test by the engine,
  as before.
- The schema of the API (`GET /api/v1/schema/`) described a request with the fields `observed`
  and `correction`, the second true unless the request said otherwise. The route reads
  `contingency_table` and `yates_correction`, and the schema says so now.

### Example

The table [[30, 20], [25, 35]] was sent to the code of version 1.2.0 and to this branch, both with
SciPy 1.17.1.

| Request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| `POST /api/v1/categorical/chi-square/independence/` | 0.0555 | 0.0555, "Pearson's chi-square, no continuity correction" |
| `POST /api/v1/autonomous/cascade/` | 0.0848 | 0.0555, "Pearson's chi-square, no continuity correction" |
| the first route, with `"yates_correction": true` | 0.0848 | 0.0848, "Pearson's chi-square, with Yates' continuity correction" |
| the first route, with `"yates_correction": "no"` | 0.0848 | status 400 |

### A known limit

Without the correction the chi-square test of a 2 x 2 table can reject a true null hypothesis
slightly more often than its level says. `KNOWN_ISSUES.md` has the entry, with the designs that
were counted.


## Spearman's rho and Kendall's tau of few pairs have an exact p-value

P-values of Spearman's rank correlation of 3 to 9 pairs, of rows in perfect order at any size, of
either rank correlation with tied values up to 49 pairs, and of Kendall's tau without tied values
from 34 to 49 pairs differ from version 1.2.0. Kendall's tau itself differs where pairs are tied in
both variables. Compute such results again.

Fixed: the confidence interval of Kendall's tau could leave the range of a correlation (0.637 to
1.363 for 16 pairs in perfect order). The intervals of Kendall's tau and of Spearman's rho are
computed on Fisher's scale now, each from the coefficient that the answer shows, with the variance
of Fieller, Hartley and Pearson (1957) for tau and of Bonett and Wright (2000) for rho; both differ
from version 1.2.0.

### What changed

- **Every ordering is counted up to 9 pairs.** Under the null hypothesis every ordering of one
  variable against the other is equally likely. For 3 to 9 pairs both rank correlations count all
  of them, tied values included. The two-sided p-value is twice the smaller tail, at most 1.
- **Kendall's tau without tied values is counted below 50 pairs.**
- **With tied values the orderings that differ are counted, from 10 to 49 pairs.** Tied values
  make many orderings give the same data. Where the orderings that give different data number at
  most 362,880 (9!, what is listed for 9 pairs without tied values), both rank correlations count
  them, and the method reads "exact, given the ties". Ten pairs of two values each, five and
  five, have 252.
- **Everywhere else the p-value is an approximation**: the t distribution for Spearman's rho,
  SciPy's normal approximation for Kendall's tau. Neither is reported below the smallest value
  that an exact p-value of the data can take: 2 divided by the number of orderings that differ,
  which is 2 / n! without tied values.
- **Rows in perfect order no longer have p = 0.** Version 1.2.0 computed Spearman's p-value from
  the t distribution at every size. For rows in perfect order t is infinite and the p-value was
  0, for 4 pairs as for 12.
- **Values that are written alike are one rank.** 0.1 + 0.2 is not 0.3 in double precision; the
  two are ranked as one value, as 3 and 3 are when the same data are written in tenths. A value is
  ranked as it is written with 12 significant digits. Version 1.2.0 gave such data another rho and
  another p-value in each unit.
- **One place.** `POST /api/v1/stats/correlation/` and the engine take rho, tau, the p-value and
  its method from the same two functions, so the two report the same numbers for the same rows.
  Spearman's rho is computed from the ranks in whole numbers, and Kendall's tau from the ranks:
  no value of the data is subtracted from another.
- **Kendall's tau of pairs that are tied in both variables was wrong on the correlation route.**
  Version 1.2.0 divided by the number of all pairs where tau-b leaves out the pairs that are tied
  in a variable. For ten pairs of two values each in full agreement it answered tau = 0.56; tau-b
  is 1.
- **Every result names its method**: "exact", "exact, given the ties", "t approximation",
  "normal approximation" or "normal approximation with the correction for ties"
  (`p_value_method` and `tied_values` in the answer of the route, `additional.method` and
  `additional.tied_values` in an answer of the engine).
- **The sentence of the route follows the p-value it reports.**

### Examples

Each line was sent to `POST /api/v1/stats/correlation/` and to `POST /api/v1/autonomous/cascade/`
in the code of version 1.2.0 and in this branch, both with SciPy 1.17.1. In each version the two
routes gave the same p-value.

| Sample | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| Four pairs in perfect order, Spearman | 0; "highly significant (p < 0.001)" | 0.0833, "exact"; "not significant (p ≥ 0.05)" |
| Eight pairs in perfect order, Spearman | 0 | 0.0000496, "exact" |
| Twelve pairs in perfect order, Spearman | 0 | 0.0000000042, "t approximation" |
| Five pairs, rho = 0.9 (x 1 to 5; y 2, 1, 3, 4, 5), Spearman | 0.0374; "significant (p < 0.05)" | 0.0833, "exact"; "not significant (p ≥ 0.05)" |
| Nine pairs with tied values (x 1, 2, 2, 4, 5, 6, 7, 8, 9; y 2, 1, 4, 3, 6, 6, 9, 7, 8), Spearman | 0.00127 | 0.00236, "exact, given the ties" |
| The same nine pairs, Kendall | 0.00614 | 0.00509, "exact, given the ties" |
| Forty pairs without tied values, tau = 0.549, Kendall | 0.00000061 | 0.00000014, "exact" |

These lines were sent to `POST /api/v1/stats/correlation/` in both versions.

| Sample | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| Ten pairs of two values each, five and five, in full agreement, Spearman | rho = 1, p = 0 | rho = 1, p = 0.0079, "exact, given the ties" |
| The same ten pairs, Kendall | tau = 0.56, p = 0.0027 | tau = 1, p = 0.0079, "exact, given the ties" |
| Ten pairs of three values (three, three and four) in full agreement, Kendall | tau = 0.73, p = 0.00078 | tau = 1, p = 0.00048, "exact, given the ties" |
| x = 0.1 + 0.2, 0.3, 0.5, 0.7, 0.9, 1.1 against 1 to 6, Spearman | rho = 0.943, p = 0.0048 | rho = 0.986, p = 0.0056, "exact, given the ties" |
| The same x written in tenths (3, 3, 5, 7, 9, 11), Spearman | rho = 0.986, p = 0.00031 | rho = 0.986, p = 0.0056, "exact, given the ties" |
| x = 0.1 + 0.2, 0.3, 0.5, 0.7, 0.9, 1.1 against 1 to 6, Kendall | tau = 0.867, p = 0.0167 | tau = 0.966, p = 0.0056, "exact, given the ties" |
| The same x written in tenths, Kendall | tau = 0.966, p = 0.0074 | tau = 0.966, p = 0.0056, "exact, given the ties" |

### Known limits

- A rank correlation of 3 or 4 pairs cannot reach p = 0.05: the smallest p-values are 0.33 and
  0.083. The answer holds that p-value; nothing says so before the test runs.
- From 10 pairs on without tied values, Spearman's p-value is the t approximation and no count.
  Where the smallest exact value applies, the method still reads "t approximation". Ten pairs in
  which one neighbouring pair is exchanged get p = 0.00000055; the count gives 0.0000055.
- With tied values the count stops where the orderings that differ number more than 362,880, or
  above 49 pairs. Ten pairs with one pair of equal values in one variable have 1,814,400, and get
  the approximations. `KNOWN_ISSUES.md` has the true level of both approximations at 10 pairs,
  for six patterns of tied values: between 5.35% and 5.73% at a nominal 5% for Spearman's rho, and
  between 4.46% and 5.74% for Kendall's tau.
- Kendall's tau without tied values from 50 pairs on has the normal approximation: 49 pairs with
  one pair out of order get their p-value from the count, 50 such pairs from the approximation.
- From 178 pairs on, 2 / n! is below the smallest number that double precision holds, and rows in
  perfect order get p = 0 from Spearman's test.
- Two values that are written alike with 12 significant digits are one rank. Data that hold more
  digits than that can have neighbours ranked as one value.
- Both p-values are two-sided.
- No page shows the method of the p-value of a correlation yet. The answer of the route holds it.

### How the exact p-values are tested

`backend/tests/test_one_table_one_p_value_and_exact_rank_correlations.py` counts every ordering
with code of its own, in whole numbers, and compares the p-values of the route and of the engine
with that count, with and without tied values. The 500 random requests to the correlation route
and to the engine in `backend/tests/test_no_route_chooses_by_a_preliminary_test.py` are compared
with a count as well.


## The confidence interval of Cohen's d

The interval of Cohen's d in the answer of `POST /api/v1/stats/ttest/` (`effect_size_ci`) differs
from version 1.2.0 in every case. Compute such an interval again. No page of the site shows this
field; a caller of the API reads it.

### What changed

- **The limits are searched for the observed t.** The interval is the one from the noncentral t
  distribution: its limits are the two noncentralities under which the observed t statistic,
  d * sqrt(n1 * n2 / (n1 + n2)), stands at the upper and at the lower tail of the level. Version
  1.2.0 searched them for an observed t that was d itself. When that search failed it put d plus
  and minus two standard errors in its place, on the wrong scale and without a word. The answer
  named the method "noncentral" all the same.
- **A limit that cannot be found gives no interval**, and the result says so.
- Hedges' g takes the limits of d with its own correction.

### Examples

Each line was computed with the code of version 1.2.0 and with this branch. R 4.4.1 and SciPy
1.17.1, each with its own noncentral t distribution, give the interval of this branch.

| Cohen's d, and the two groups | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| 0.511, 100 and 100 | -0.205 to 0.552 | 0.229 to 0.792 |
| 2.746, 100 and 100 | 0.108 to 2.802 | 2.357 to 3.131 |
| -2.804, 20 and 20 | -3.085 to 3.162 | -3.677 to -1.912 |
| 1.058, 6 and 6 | -0.566 to 1.758 | -0.185 to 2.256 |

How often the 95% interval held the true effect, in 4,000 samples of two normal groups:

| True effect, and the two groups | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| 0.8, 50 and 50 | 65.6% | 95.2% |
| 0.5, 200 and 200 | 58.0% | 95.5% |
| 1.5, 10 and 30 | 77.3% | 94.2% |
| 0, 15 and 15 | 100.0% | 95.0% |

For a true effect of 0.8 and two groups of 50, the interval of version 1.2.0 held 0 in every one
of the 4,000 samples.

### How it is tested

`backend/tests/test_the_interval_of_cohens_d.py` compares the limits with a search of its own on
SciPy's distribution function, with five intervals that R computed, and with the share of 4,000
samples in which the interval holds the true effect.


## The unit of analysis

In version 1.2.0 a request held data and the name of a test. Nothing in it could say which
observations come from the same subject, animal or sample: Guardian's check gave the same answer
whatever a request said of that. Version 1.3.0 reads what the request says, and a test whose design
the request contradicts does not run. `POST /api/guardian/check/`, its two exports and
`POST /api/v1/autonomous/cascade/` read four fields:

- `unit_ids`: which unit each observation comes from, one list of identifiers for each column;
- `matched`: row i is the same unit in every column;
- `declared_independent`: every row is a different unit;
- `outcome_type`: "continuous", "ordinal", "count" or "binary".

Two columns of six values, and what Guardian decides for two tests:

| The request says | Welch's t-test | Paired t-test |
|---|---|---|
| nothing | runs; independence was not assessed, and the answer says so | does not run: matching was not assessed |
| `declared_independent` | runs | does not run; the answer names Welch's t-test |
| `matched` | does not run; the answer names the paired t-test | runs |
| identifiers of twelve units | runs | does not run; the answer names Welch's t-test |
| the same six identifiers in both columns | does not run; the answer names the paired t-test | runs |
| one unit in both columns | does not run: the observations are not independent | does not run: the identifiers do not form complete blocks |
| one unit twice within a column | does not run: the observations are not independent | does not run: the identifiers do not form complete blocks |

- **A request that is stopped is answered, not refused.** The check answers with `"status":
  "blocked"`, and the engine's route with `"result": null`. `notes` gives the reason and, where one
  fits, the test to request.
- **A declaration is taken at its word, and the answer says so.** `design` holds each statement
  with where it came from: "Independence was declared by the user; it was not verified.", or, from
  identifiers, "12 observations from 12 distinct units."
- **Identifiers decide the pairs.** With identifiers, the pairs of a paired test are the
  observations of the same unit, whatever the order of the rows.
- **A declaration that the identifiers contradict stops the test**: `declared_independent` with
  identifiers that repeat. `matched` together with `declared_independent` is answered 400.
- **The type of the outcome.** A test of means does not run on an outcome that is declared ordinal,
  count or binary; for an ordinal outcome the answer names the Mann-Whitney U test. An outcome
  that is not declared is treated as continuous, and the answer says so.
- Identifiers are compared as written, and the routes of the single tests do not read these
  fields: both are in `KNOWN_ISSUES.md`.

## A yes or a no in a request is true or false

Version 1.3.0 adds fields with which a request says a yes or a no about its data: `matched`,
`declared_independent` and `check_assumptions` on `POST /api/guardian/check/`, on the two exports
of its report and on `POST /api/v1/autonomous/cascade/`; `welch` on the check and its exports.
Each holds `true` or `false`.
Anything else is answered with status 400 and names the field, for example
`"declared_independent" must be true or false.`: `null`, a number, a list, and a text, "true" and
"no" included. To Python every text with a character in it is true, so a route that asked Python
would read "no" as a yes. A field that is left out has its default.

A caller of the Python functions (`GuardianCore.check`, `GuardianCore.decide`, the engine) gets
`GuardianInputError`, "declared_independent must be True or False", for anything that is not
True or False of Python or of numpy.

No request has a yes/no field for rows in time or sequence order. `POST /api/guardian/check/` and
`POST /api/v1/autonomous/cascade/` read that from the text field `observation_order`.

Identifiers (`unit_ids`) are texts or whole numbers. A number with decimals is refused, and so
are two identifiers that look the same and are written differently: spaces at the ends, a
character without a width, a letter with its accent written in two ways. `KNOWN_ISSUES.md` has
the entry.


## What a request may hold in the place of a number

The routes that ask Guardian read the values of a request in one place, and they read numbers:
`POST /api/guardian/check/` and the two exports of its report, `POST
/api/guardian/validate/normality/`, `POST /api/guardian/detect/outliers/` and `POST
/api/v1/autonomous/cascade/`. `POST /api/v1/nonparametric/friedman/`, `POST
/api/v1/nonparametric/mann-whitney/`, `POST /api/v1/nonparametric/kruskal-wallis/`, `POST
/api/v1/nonparametric/wilcoxon/` and `POST /api/v1/nonparametric/sign/` ask Guardian before they
compute and read their values there as well; their own sections say what they answered before. A
`null` is a missing value. Anything else in the place of a number is
refused with status 400 and a sentence that says what to send. Version 1.2.0 handed the values to
numpy as they came: some were tested as numbers that nobody had sent, and others ended in a
server error. A result of version 1.2.0 that came from a request with text, or with `true` and
`false`, in the place of numbers should be computed again from numbers.

Each line was sent to the code of version 1.2.0 and to this branch.

| In the place of the values | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| Numbers written as text | tested as numbers by the engine, the normality check and the route of differential expression; status 500 from the check and the outlier route | 400: "the data hold text, not numbers; send every value as a number" |
| `true` and `false` | tested as 1 and 0 by the engine, the normality check and the route of differential expression; status 500 from the check and the outlier route | 400: "the data hold True and False, not numbers; for a binary outcome send the table of counts" |
| One `true` among numbers | tested as the number 1 by the engine, the normality check, the outlier route and the route of differential expression | 400, the sentence about True and False |
| A word among numbers | status 500; status 400 from the route of differential expression | 400, the sentence about text |
| `null` among numbers | status 500 from the check, the engine, the normality check, the outlier route and the route of differential expression | a missing value: it is left out, and the answer says so. The outlier route refuses the column: "the data hold a missing or an infinite value; remove it first" |
| A table of counts written as text | read as counts | 400: "the table cannot be read as a rectangle of numbers" |
| A table of `true` and `false` | read as counts of 1 and 0 by the check; status 500 from the engine | 400, the sentence about the table |
| A whole number of more than 308 digits as `alpha` | status 500 | 400 |
| Two different whole numbers that one double holds (9007199254740992 and 9007199254740993) in one column | read as one value twice, with status 200 | 400: "the data hold two different whole numbers that double precision reads as one number: above 2**53 (9,007,199,254,740,992) it cannot tell neighbours apart" |

Why text and `true` or `false` are refused and not converted: the server cannot know what the
sender meant. "1,5" is one and a half in half of Europe and no number to Python, "1_000" is a
thousand to Python and to nobody else, and `true` among measurements is more likely a mask in the
wrong field than the number 1. The sender knows its own format and converts before sending.

The last line holds for the routes named above and for the two rank correlations of the
correlation route; one such number in each of two groups is refused in the same way. One such
number alone is rounded like every other number, and is read. The t-test route, the ANOVA route,
the regression routes and Pearson's correlation of the correlation route turn every number of a
request into a double before Guardian's reader sees it; there two such numbers are still read as
one value.

A caller of the Python functions (`GuardianCore.check`, the engine) meets two refusals more, which
no JSON request can cause. A column of pandas of categories is refused: "the data are categories
of pandas, not numbers; a category has no size, whatever its label looks like". And two columns of
pandas whose row labels differ are refused where rows are paired (a matched design without
identifiers, a correlation, a regression): "the columns carry row labels of pandas that differ;
values are paired by their position here, so bring the rows of the columns into one order first".

Two columns of category labels for a chi-square or Fisher's exact test are labels and no values:
texts, codes and `true` or `false` name categories there. This section is about values in the
body of a request; an uploaded file is read by the reader of its route.


## The engine's route tests one column against the value the request names

`POST /api/v1/autonomous/cascade/` did not read `mu0`, the value that a test on one column of
values is tested against. Version 1.2.0 tested the column against 0 whatever `mu0` the request
held, and nothing in the answer said so.

- The route passes `mu0` on. A one-sample t-test, and a paired t-test, a signed-rank test or a
  sign test on one column of values, are tests against that value.
- The answer says what the column was tested against: `null_value` holds the `mu0` of the request,
  or 0 when the request sent none. It is null when the test compares columns with each other, and
  when the test did not run.
- `mu0` is a number. Null, a text such as "5", true or false, a list, and a whole number that
  double precision cannot hold are answered 400, "the null value (mu0) must be a finite number".
- A request that sends `mu0` with two columns or more, or with a table of counts, is answered 400:
  the test would not use it, and such a request is not answered as if it had sent none.

Example: the ten values 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6 with `"test":
"one_sample_t"` and `"mu0": 5`. The code of version 1.2.0 returns t = 36.21, which is the test
against 0. Version 1.3.0 returns t = 2.744, p = 0.0227 and `"null_value": 5.0`.

## The manuscript check does not test a column of TRUE and FALSE as numbers

The manuscript check re-runs a reported test on the authors' table. Its linker took every column
that pandas calls numeric as a column of values, and pandas calls a column of TRUE and FALSE
numeric. A t-test, a correlation or an ANOVA was then recomputed on 1 and 0, and the claim got a
verdict from that.

- A column of TRUE and FALSE is a column of categories. It can be the grouping of a test. It is
  never its values.
- In a table that has such a column, a claim is linked to the table only when its sentence names
  the values of the test. A column of numbers that the sentence does not name is not put in their
  place because it is the only one left: the authors may have tested the other column.
- A claim that is not linked for this reason gets the verdict INSUFFICIENT_DATA, and a note says
  why: "data link: could not confidently pick one value + one 2-level group; 'responder' holds
  TRUE and FALSE: it is a column of categories and is not tested as numbers".
- A column of 0 and 1 is a column of numbers, as its author typed it.

Example: a table of 20 rows with the columns `arm` (A or B) and `responder` (TRUE or FALSE), and
the sentence "Response differed between arms, t(18) = -1.78, p = .092." The code of version 1.2.0
links `responder` as the values, recomputes t = -1.90 on 1 and 0, and gives the verdict
ASSUMPTION_VIOLATED. Version 1.3.0 gives INSUFFICIENT_DATA with the note. With a third column
`weight`, a sentence that begins "Weight differed by responder" is linked: the weights of the rows
with TRUE are compared with those of the rows with FALSE.

## The manuscript check takes the t-test from the words of the sentence

The manuscript check re-runs a reported test on the authors' table. For a t statistic it took the
kind of t-test from the look of the degrees of freedom in the brackets: with a decimal point they
were recomputed as Welch's t-test; whole, as Student's t-test of two independent groups. The words
beside the statistic were not read. A Welch's t-test whose degrees of freedom are printed whole,
and every paired t-test, was recomputed as Student's t-test, and a correct result was reported as
one that does not reproduce.

- The words of the sentence that holds the statistic decide the test. "Welch", "unequal variances"
  and "equal variances not assumed" name Welch's t-test; "paired", "dependent t-test" and
  "dependent-samples t-test" name the paired t-test; "Student's t-test" and "equal variances" name
  Student's t-test. Words that name two of the tests decide nothing. "Independent-samples" and
  "unpaired" name no test: Student's and Welch's t-test are both tests of independent samples.
- Without such a word, every t-test that the printed degrees of freedom allow on the table is
  recomputed: Student's, Welch's, and the paired t-test where the two levels have the same number
  of rows. Degrees of freedom allow a test when they are the test's own, rounded as they are
  printed: "t(16)" allows a Welch's t-test with 16.42 degrees of freedom, and "t(16.0)" does not.
  The test that reproduces the printed statistic is named, and a note of the claim says so. A
  statistic that is printed without degrees of freedom is compared with every t-test that is
  defined on the table.
- When more than one of these tests reproduces the statistic, or none, the test is not determined.
  No test is named, and the claim has no recomputed statistic or p-value of its own and no verdict
  on assumptions. Its verdict is about the number alone: VERIFIED when a test reproduces it,
  DISCREPANT when none does. A note gives the statistic, the degrees of freedom and the p-value of
  every t-test that was recomputed.
- When the printed degrees of freedom fit no t-test on the table, the table does not fit the claim.
  The verdict is INSUFFICIENT_DATA, and the claim says which degrees of freedom each t-test has on
  the table. Version 1.2.0 did not look at the degrees of freedom.
- A paired t-test is recomputed as a paired t-test or not at all. Its pairs are the rows of the two
  levels in the order of the table.
- Unequal variances are not counted against Welch's t-test, which does not assume equal variances.
- A claim says how its test was told: `recomputed.determined_by` is "words", "reproduction" or
  "not determined" for a t statistic, and null for every other claim. A claim without a table names
  no test that its sentence does not name; version 1.2.0 put `independent_t` in `recomputed.test`
  although nothing was recomputed. The report of `/manuscript-verifier` shows, under the sentence
  of a claim, the note of a test that was told by reproduction or was not determined.

Examples. Table 1 has two groups of 8 and 14 values (Student's t-test: t = -5.26 with 20 degrees of
freedom; Welch's: t = -6.71 with 16.42). Table 2 has two levels of 10 rows (paired: t = -13.48
with 9; Student's and Welch's: t = -1.10 with 18). Table 3 has two groups of 8 and 14 values whose
variances differ 52.5-fold (Student's: t = -2.92 with 20; Welch's: t = -3.86 with 13.85).

| Table | The sentence holds | Version 1.2.0 | Version 1.3.0 |
|---|---|---|---|
| 1 | "Welch's t-test" and "t(16) = -6.71" | Student's t-test, t = -5.26: DISCREPANT | Welch's t-test, by the words: VERIFIED |
| 1 | "equal variances not assumed" and "t(16) = -6.71" | Student's t-test, t = -5.26: DISCREPANT | Welch's t-test, by the words: VERIFIED |
| 1 | no such word, "t(16) = -6.71" | Student's t-test, t = -5.26: DISCREPANT | Welch's t-test, the only one that 16 allows: VERIFIED |
| 1 | no such word, "t(20) = -9.99" | Student's t-test, t = -5.26: DISCREPANT | not determined (Student's t-test, the only one that 20 allows, gives t = -5.26): DISCREPANT |
| 1 | no such word, "t(33) = -5.26" | Student's t-test: VERIFIED | no t-test has 33 degrees of freedom on the table: INSUFFICIENT_DATA |
| 2 | "A paired t-test" and "t(9) = -13.48" | Student's t-test, t = -1.10: DISCREPANT | paired t-test, by the words: VERIFIED |
| 2 | no such word, "t(9) = -13.48" | Student's t-test, t = -1.10: DISCREPANT | paired t-test, the only one that 9 allows: VERIFIED |
| 2 | no such word, "t(18) = -1.10" | Student's t-test: VERIFIED | not determined (Student's and Welch's t-test both give t = -1.10 with 18): VERIFIED, no test named |
| 3 | "Welch's t-test" and "t(13.85) = -3.86" | Welch's t-test: ASSUMPTION_VIOLATED, for the variances | Welch's t-test: VERIFIED |
| 3 | "Student's t-test" and "t(20) = -2.92" | Student's t-test: ASSUMPTION_VIOLATED, for the variances | Student's t-test: ASSUMPTION_VIOLATED, for the variances |

### Known limits

- Only the sentence that holds the statistic is read. A test that is named once in the Methods
  section is not read there, and its statistics are told by reproduction.
- The check links a table with one column of values and one column of two groups. A table with one
  column for each occasion is not linked, and a paired t-test of such a table gets
  INSUFFICIENT_DATA, as in version 1.2.0. In a table of the first form the pairs are taken in the
  order of the rows; no column of subjects is read.
- "Not determined" is not a verdict of its own. Read `recomputed.determined_by`, or the note of the
  claim, beside a VERIFIED or a DISCREPANT verdict of a t statistic.

`KNOWN_ISSUES.md` has the entry.

## No answer advises a test after a normality check

Three answers told the caller to run another test when a normality check of the same data
rejected. `POST /api/v1/stats/ttest/` said "Data may not be normally distributed. Consider the
Mann-Whitney U test." and `POST /api/v1/stats/anova/` said "Normality assumption violated. Consider
the Kruskal-Wallis test.", both under `recommendations`; `POST /api/guardian/validate/normality/`
said "Consider transformation (log, sqrt) or use non-parametric tests" under
`details.recommendation`. Choosing between a test and its rank counterpart from a normality test
on the same data changes the error rate of the test that is then run. The two sentences are gone
from `recommendations`, and the answer of the normality check has no recommendation. The checks
are reported as before: `assumptions` in the first two answers, and the statistic, the p-value
and a message in the third.


## The question route reads no question, and answers 501

`POST /api/v1/autonomous/query/` took a question in plain English and a table. The part of the
server that reads a question was never loaded, so the route ran the first test that the profile
of the table suggested, whatever had been asked. It reads no file and runs no test now: every
request is answered with status 501 and one sentence, "This version cannot read a question, so
nothing was analysed. Run the test you want on its own page." The page `/smart-analysis` shows
that sentence, and `KNOWN_ISSUES.md` has the entry.

Until then, after every result with p of 0.05 or more, the first of the `suggestions` of that
route, with the priority "high", was "Run a power analysis -- you may lack statistical power to
detect the effect". Power that is computed after the result, from the effect that was observed,
is a transform of the p-value: a result that is not significant always comes out as lacking
power, so the calculation says what the p-value has said. The sentence is gone from the rules
that wrote the suggestions. The two other suggestions of such a result are as they were:
"Consider equivalence testing (TOST) to test for practical equivalence" and "Check if a Bayesian
analysis provides evidence for the null hypothesis".

## A value that lies far from the others is a warning, and stops no test

Version 1.2.0 looked for outliers by the interquartile range. Guardian's check counted a value
beyond 1.5 interquartile ranges of its group (or more than 3 standard deviations from its mean),
and a group in which more than 10% of the values were counted was a critical finding; where
several groups held such values, the mean of their shares was graded. In a group of fewer than
10 values one such value is more than 10%. A critical finding made `POST /api/guardian/check/`
answer that the test cannot proceed.

Guardian has a check of its own now: the largest studentized residual of each sample (Grubbs'
test), with the level of the request shared by the samples. A finding is a warning and never
more. Its sentence says which value it is, and its advice is: "Check that value against the
record. If it is a real observation, keep it: report the result with and without it, or use a
rank-based test." For a paired design the differences are looked at, for a repeated-measures
ANOVA the residuals of the unit + condition model. A sample of fewer than 3 values, or of fewer
than 3 different values, is not looked at, and the answer says so.

`POST /api/v1/stats/ttest/` and, for a one-way design, `POST /api/v1/stats/anova/` report the
finding as Guardian's engine makes it, under `assumptions.outliers`. Until now each had the
interquartile rule a second time (`outliers_data1` for the first sample of a t-test only,
`outliers_group_1` and so on for an ANOVA) and answered "Outliers detected. Consider robust
alternatives or a transformation." under `recommendations`. That sentence is gone, and the list is
empty.

Two groups of six values, 5.1, 4.9, 5.3, 5.0, 5.2, 9.8 and 4.7, 5.5, 5.2, 4.9, 5.1, 5.4:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| `POST /api/guardian/check/` for a t-test | the test cannot proceed: "16.7% of data are outliers", critical | the test can proceed; a warning: "One value lies far from the others in group 1: 9.8 (value 6 of 6) lies 29.7 standard deviations of the other values from their mean." |
| `POST /api/v1/stats/ttest/` | `outliers_data1`: "1 outliers detected (16.7% of data)"; "Outliers detected. Consider robust alternatives or a transformation." | `outliers`: the same warning, Grubbs' test, p = 0.00013; `recommendations` is empty |

Of 200 pairs of groups of 5 to 10 values drawn from one normal distribution, the t-test route
stops none and reports a far value for 8. A test sends these 200 requests and holds the number
between 4 and 18, which is 2% to 9%.

**Known limits.** The check looks for one value in each sample: two far values on the same side
can hide each other. Fourteen values of 0 and one of 500 are two different values, so no far value
is looked for there, and the answer says "only 2 distinct values". The two-way and the
repeated-measures designs of the ANOVA route keep the route's own interquartile rule in their
answers.


## Linearity is tested with an F test

For Pearson's correlation and for a regression Guardian called the relation non-linear when a
squared term raised R-squared by more than 0.05, without asking how much it rises by chance, or
when a runs test of the residuals found a pattern. On few points a squared term raises R-squared by
that much by chance. The check is an F test of the squared term now. For Pearson's correlation
each variable is fitted on the other and the level is shared by the two tests; for a regression
the squared terms of all predictors are tested together, so a regression with several predictors
is assessed as well. A finding is a warning, and critical below a tenth of the level. Where no
variable takes three different values, or no degree of freedom is left, the check is not made and
the answer says so.


## The Wilcoxon route and the sign route ask Guardian before they compute

`POST /api/v1/nonparametric/wilcoxon/` and `POST /api/v1/nonparametric/sign/` handed their columns
to numpy as they came, and read nothing of what a request says of its design. Each puts the request
to Guardian first now, as `POST /api/guardian/check/` would be asked for its test. The answer holds
what it held, and with it `procedure`, `test_name` and the decision under `guardian`. `unit_ids`,
`matched`, `declared_independent`, `outcome_type` and `alpha` are read as the check reads them. A
request that the decision stops is answered with status 422, as on the Friedman route.

A request with `x` and `y` is read as the statement that the i-th values of the two come from one
unit, and the decision says that this was read from the requested test. A request with one column
has nothing to match. It runs, and the decision notes that independence was not assessed, as it
does for a one-sample t-test of the same column; with `"declared_independent": true` or with
identifiers the note is gone. The level is read as well: a level that is no number between 0 and 1
(a null, a word, a list, 5) is answered 400, in the sentence of the check. Version 1.2.0 did not
read the level on these two routes.

Eight pairs, and one column of eight values, and what the two routes answer:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| two columns | p = 0.0156 (signed-rank), p = 0.0703 (sign) | the same p-values, and the decision |
| one column | p = 0.0391, p = 0.2891 | the same p-values, and the decision with the note "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent." |
| a missing value (null) in one pair | 500 | p = 0.03125, p = 0.125: the test of the seven other pairs, and the decision says that one unit was left out |
| a value written as the text "0.4" | 500 | 400: "the data hold text, not numbers; send every value as a number" |
| `true` in the place of a value | a result: `true` was tested as the number 1 | 400: "the data hold True and False, not numbers; for a binary outcome send the table of counts" |
| two columns, with identifiers that name sixteen different subjects | the same p-values as without | 422: the test compares the same units under every condition, and the decision names the Mann-Whitney U test |
| eight pairs that do not differ | p = 0.0078, "statistically significant" (signed-rank); p = 1 (sign) | 422: "every difference is zero; there is nothing to rank or count." |
| two columns of 8 and 6 values | 500 | 400: "a matched design needs two or more groups of equal length" |


## A rank test reads a value as it is written with 12 significant digits

0.1 + 0.2 and 0.3 are two numbers in double precision and one value on paper. A rank test reads
nothing of its data but their order, so it must say when two values are one.

**The rule.** A value is ranked as it is written with 12 significant digits. From 10^12 on, where 12
digits no longer reach the units, it is the nearest whole number: a whole number is its own value at
any size, and two different whole numbers are two values. The rule looks at one value at a time, so
the sign of a column and the order of its values change nothing. It holds for the Mann-Whitney, the
Kruskal-Wallis and the Friedman test and for the two rank correlations, on their routes and through
the engine. The signed-rank and the sign test rank differences: those of whole numbers are taken as
they are, at every size, and the others are read against the size of the data.

**A rank test counts its values as it ranks them.** It runs on what varies both as its values are
counted (within one part in 10^12 of the largest they are one) and as it ranks them, and it stops
with a sentence on what does not: "Values that differ only beyond their first 12 significant digits
are one value for a rank test: it reads no more of a value. If those differences are real, measure
the data from an origin that shows them within 12 digits (times, for instance, from the first of
them) and request the test again."

**One request has one answer.** The routes `POST /api/v1/nonparametric/mann-whitney/`,
`.../kruskal-wallis/` and `.../friedman/` rank with a calculator of their own. They hand it the
columns as the engine's rank tests rank them, so the statistic and the p-value come from one set of
ranks, the set the decision was made on.

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| Kruskal-Wallis test, route and engine: 0.3 (as 0.1 + 0.2), 0.5, 0.9, 1.3, 1.7; 0.3, 0.7, 1.1, 1.5, 1.9; 0.2, 0.6, 1.0, 1.4, 2.5 | H = 0.18, p = 0.914; the same values in tenths H = 0.245, p = 0.885 | H = 0.245, p = 0.885 in both units |
| Mann-Whitney route: the first two of these groups | U = 11, p = 0.841; in tenths U = 10.5, p = 0.753 | U = 10.5, p = 0.746, "exact, given the ties", in both units |
| Spearman's correlation of nine values between 1.000000000001 and 1.000000000004 with nine other values | rho = 0.575, p = 0.105 | status 422 and the sentence above (the engine: no result) |
| signed-rank and sign test of eight pairs of times in milliseconds that differ by 1, -2, 3, 4, -5, 6, 7, 8 | p = 0.1484375 and p = 0.2890625 | the same, also at 2^52 and without their common part |

**The Kruskal-Wallis and the Friedman statistic come from the ranks, in whole numbers.** The engine
handed both tests to SciPy, which takes each statistic as the difference of two numbers of one size.
Where the rank sums do not differ at all the statistic is 0, SciPy returns a little less (-8.1e-14
for three groups that each hold 32 times the value 1 and 19 times the value 2), and SciPy 1.17.1 has
no p-value for a statistic below zero. With that SciPy, version 1.2.0 answers such a request to
`POST /api/v1/autonomous/cascade/` with status 500. The engine computes each statistic as one exact
fraction now and rounds it once: 0 with p = 1 for these data, never below zero, and the same bits
whatever the order of the groups, the subjects or the conditions. Everywhere else it is SciPy's
statistic up to its last places.

**A result is a number and a probability.** A test of the engine that returns a statistic that is no
number, or a p-value outside 0 to 1, has no result: the request is answered with status 422. A
p-value that rounding put a last place above 1 is 1. SciPy returns 1.0000000000000002 for some
Pearson correlations of exactly 0 (x = -2, -1, 0, 1, 2 with y = 1, 2, 5, 2, 1), on some of its
versions and processors.

**One comparison says whether values differ beyond rounding.** The check and the test function of a
rank correlation counted the values of a variable by two comparisons, and disagreed where its range
lies within rounding of one part in 10^12 of its size: for x = 2.000000000003 and 2.000000000005,
three times each, with y = 1 to 6, the check said that the test can proceed and the engine's route
answered with status 422. That was a fault of builds of this version before its release; version
1.2.0 does not count values with a tolerance. One comparison decides in both places now, and the
request gets the answer of its ranks: rho = 0.098, p = 1.

**The correlation route asks Guardian before it computes.** `POST /api/v1/stats/correlation/`
answered a variable that takes a single value with status 500 in version 1.2.0. It answers with
status 422, the sentence of the decision and the decision (`guardian`), for Pearson's, Spearman's
and Kendall's correlation, and computes nothing. The route asks about its two columns alone: it
reads no identifiers and no declarations, and a request that sends them gets the answer of its two
columns. Two columns that Guardian refuses are answered with status 400 and the sentence of the
refusal: two variables that each take a single value, and values above 1e50 in size, of which
version 1.2.0 computed a correlation.

**Limits.** KNOWN_ISSUES.md lists them under "A rank test reads a value as it is written with 12
significant digits". The ones a user will meet first: times in seconds since 1970 with three
decimals have 13 digits, and three of them that lie one millisecond apart are one value (send whole
milliseconds, or times from the first of them); and data that do not vary as their values are
counted are refused also where a rank test would see different values, such as two times in whole
milliseconds that lie 1 apart (1733312345678 beside 1733312345679).


## The Friedman route reads `groups` as conditions, and asks Guardian before it computes

`POST /api/v1/nonparametric/friedman/` read every matrix as one row per subject, in whichever of
three fields it came: `measurements`, `groups` or `data`. `groups` is the field in which the
Kruskal-Wallis route and the ANOVA route take one list per condition. A request that sent the
conditions of a Friedman test in it was answered, with status 200, with the test of the matrix read
the other way.

- `measurements` holds one row per subject, as before.
- `groups` holds one list per condition, and the i-th value of each list belongs to the i-th
  subject.
- A request sends one of the two. A request that sends both is answered 400. So is a request that
  sends `data`: its name does not say which way its lists run, this route read it as rows, and
  Guardian's own routes read a field of that name as columns.
- The answer says how the request was read: `read` holds the field, the number of conditions and
  the number of subjects.

The route puts the request to Guardian before it computes, as `POST /api/guardian/check/` would be
asked for the Friedman test of these conditions, and the answer holds the decision under
`guardian`. A request to this route is read as the statement that the values of one row belong to
one subject, and the decision says that this was read from the requested test. `unit_ids` (one list
for each condition), `matched`, `declared_independent`, `outcome_type` and `alpha` are read as the
check reads them. The test is computed on the data that Guardian's engine would run it on: a
subject with a missing value is left out, and where identifiers are sent the values are lined up
by subject.

A request that Guardian's decision stops is answered with status 422: `error` holds the sentence of
the decision, `results` is null and `guardian` holds the decision. A request that Guardian cannot
read is answered 400 with Guardian's sentence.

Three conditions measured on six subjects, and what the route answers:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| the conditions, sent as `groups` | chi-square = 14.62, p = 0.0121: the test of six conditions on three subjects | chi-square = 9.00, p = 0.0111 |
| the subjects, sent as `measurements` | chi-square = 9.00, p = 0.0111 | chi-square = 9.00, p = 0.0111 |
| `measurements` and `groups` together | the test of `measurements` | 400 |
| the subjects, sent as `data` | chi-square = 9.00, p = 0.0111 | 400 |
| two of the conditions | chi-square = 6.00, p = 0.0143 | 422: "For two conditions request the Wilcoxon signed-rank test." |
| a text among the values ("5.7") | chi-square = 4.00, p = 0.1353: the text was ranked as a value | 400: "the data hold text, not numbers; send every value as a number" |
| a missing value (null) for one subject | 500 | chi-square = 7.60, p = 0.0224: the test of the five other subjects, and the decision says that one was left out |
| rows of unlike length | 500 | 400 |

Two more requests got a result that said "no difference" for a test that cannot be computed. Every
subject with the same value under every condition: chi-square = 0, p = 1 in version 1.2.0; now 422,
"every unit has the same value under all conditions; there is nothing to rank." Every value the
same: chi-square = 0, p = 1; now 400, "every group is constant; there is no within-group variation
to test".

The analysis hub and `/modules/nonparametric-real` send `measurements`, and their results are the
same. `KNOWN_ISSUES.md` has the entry.

## The Mann-Whitney route asks Guardian before it computes

`POST /api/v1/nonparametric/mann-whitney/` handed its two groups to numpy as they came, and read
nothing of what a request says of its design. The route puts the request to Guardian first now, as
`POST /api/guardian/check/` would be asked for the Mann-Whitney test of the two groups. The answer
holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`.
`unit_ids` (one list for each group), `matched`, `declared_independent`, `outcome_type` and `alpha`
are read as the check reads them. The test is computed on the groups as Guardian read them. A
request that the decision stops is answered with status 422, as on the Friedman route.

Two groups of six values, and what the route answers:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| the two groups | U = 31, p = 0.0411 | U = 31, p = 0.0411, and the decision |
| `true` in the place of a value | U = 25, p = 0.3095: `true` was tested as the number 1 | 400: "the data hold True and False, not numbers; for a binary outcome send the table of counts" |
| a value written as the text "9.9" | 500 | 400: "the data hold text, not numbers; send every value as a number" |
| a missing value (null) in the first group | 500 | U = 25, p = 0.0823: the test of the five other values against the six, and the decision says that one was left out |
| every value the same | 500 | 400: "every group is constant; there is no within-group variation to test" |
| the two groups, with `"matched": true` | U = 31, p = 0.0411: the declaration was not read | 422: "Request the Wilcoxon signed-rank test, or remove the matched declaration." |
| the two groups, with identifiers that name the same six subjects in both | U = 31, p = 0.0411 | 422 |

A request that declares nothing of its subjects is answered as before, and the decision says that
the independence of the observations was not assessed. `KNOWN_ISSUES.md` has the entry.

## The Kruskal-Wallis route asks Guardian before it computes

`POST /api/v1/nonparametric/kruskal-wallis/` handed its groups to numpy as they came, and read
nothing of what a request says of its design. The route puts the request to Guardian first now, as
`POST /api/guardian/check/` would be asked for the Kruskal-Wallis test of the groups. The answer
holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`.
`unit_ids` (one list for each group), `matched`, `declared_independent`, `outcome_type` and `alpha`
are read as the check reads them. `groups` holds one list for each group, or the groups by name.
The test is computed on the groups as Guardian read them, and a request that the decision stops is
answered with status 422.

A missing value among the groups is left out, and the decision says so. That is `"nan_policy":
"omit"`, and what a request gets that names no policy. With `"raise"`, a request whose groups hold
a missing value is answered 400. `"propagate"` is not offered for such a request: a result that is
no number is not returned. Any other value of `nan_policy` is answered 400; version 1.2.0 took it
without a word.

Three groups of six values, and what the route answers:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| the three groups | H = 5.10, p = 0.0781 | H = 5.10, p = 0.0781, and the decision |
| `true` in the place of a value | H = 1.31, p = 0.5195: `true` was tested as the number 1 | 400: "the data hold True and False, not numbers; for a binary outcome send the table of counts" |
| a value written as the text "9.9" | 500 | 400: "the data hold text, not numbers; send every value as a number" |
| a missing value (null) in the first group | 500, whatever `nan_policy` said | H = 3.65, p = 0.1610: the test without that value, and the decision says that one was left out |
| every value the same | H = 0.00, p = 1.0000 | 400: "every group is constant; there is no within-group variation to test" |
| one group | 500 | 422: "This test needs two or more groups of observations." |
| the three groups by name | 500 | H = 5.10, p = 0.0781, and the decision |
| the three groups, with `"matched": true` | H = 5.10, p = 0.0781: the declaration was not read | 422: "Request the Friedman test, or remove the matched declaration." |
| the three groups, with identifiers that name the same six subjects in each | H = 5.10, p = 0.0781 | 422 |

Two groups are tested as before. `KNOWN_ISSUES.md` has the entry.

## Fisher's route asks Guardian before it computes, and its p-value is counted

`POST /api/v1/categorical/fishers/` handed its table to numpy as it came, and read nothing of what
a request says of its design or of its level. The route puts the request to Guardian first now, as
`POST /api/guardian/check/` would be asked for Fisher's exact test of the table. The answer holds
what it held, and with it `procedure`, `test_name` and the decision under `guardian`.
`declared_independent` and `alpha` are read as the check reads them, and the interpretation uses
the level of the request. The test is computed on the table as Guardian read it, and a request
that the decision stops is answered with status 422.

The p-value is counted now. Every table that has the margins of the observed one is weighted by
the number of ways in which it arises, a whole number; the weights are compared and added without
rounding, and only the final division is rounded, to 50 digits. Version 1.2.0 compared
probabilities with 1e-10 added to the probability of the observed table, so that a p-value below
one in a million could come out too large, and one below 1e-12 nearly always did.
`results.method` says how the p-value was computed. The count is made up to a limit, and a table
beyond it is answered 422 with a sentence that says how large the count would be;
`KNOWN_ISSUES.md` has the limit and the entry.

What the route answers:

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| the table [[3, 1], [1, 3]] | p = 0.4857 | p = 0.4857, and the decision |
| [[30, 2], [3, 40]] | p = 1.1e-10, and "p = 0.0000" in the interpretation | p = 3.0e-15, and "p = 3.02e-15" in the interpretation |
| [[50, 0], [0, 50]] | p = 1.3e-10 | p = 2.0e-29 |
| [[0, 5], [5, 5]]: a zero in the first cell | 500 | p = 0.1009, odds ratio 0 |
| [[3, 1], [1, 3]] with `"alternative": "larger"`, or with `"alternative": null` | p = 0.9857, the p-value of "less" | 400: "\"alternative\" must be \"two-sided\", \"greater\" or \"less\"." |
| `true` in the place of the first count of that table | p = 1.0000: `true` was tested as the count 1 | 400: "the table cannot be read as a rectangle of numbers" |
| a count of 3.5 | 500 | 400: "a contingency table holds counts; these values are not whole numbers (percentages and means cannot be tested this way)" |
| a table of three rows | 400 | 422: "Fisher's exact test is implemented for 2 x 2 tables; this one is 3 x 2." |
| a row of zeros | 500 | 422: "row 1 of the table holds no observations, so the expected counts are not defined." |
| [[30, 20], [18, 32]] (p = 0.0272) with `"alpha": 0.01` | "statistically significant" | "not statistically significant" |
| [[5, 0], [5, 5]]: a zero beside the first cell | "OR = infinite (perfect association)" | "OR = infinite: a cell of the table is zero" |
| [[2000, 4000], [3000, 3600]], 12,600 observations | p = 8.0e-10, after 24 seconds | p = 5.4e-44, in 0.02 seconds |

The two times are those of the machine on which the release was tested.

A level that is no number between 0 and 1 (a null, a word, a list, 5) is answered 400 by this
route and by the routes of the Friedman, the Mann-Whitney and the Kruskal-Wallis test, in the
sentence of the check. Version 1.2.0 ended such a request with status 500 when the level was no
number, and took a level of 5 without a word.

## The Friedman test of the non-parametric page keeps a subject who has a value of 0

On `/modules/nonparametric-real` the Friedman test builds one row for each subject from the values
under the conditions. It read a value of 0 as a missing value: a subject with a 0 under any
condition was left out of the request, and the test was computed on the other subjects without a
word. A value of 0 is a value now, and its subject is sent with the others.

A result changes where the data hold a 0. For eight subjects under three conditions, the second
with a 0 under the first condition, the page sent seven rows and the answer was the test of the
seven, p = 0.00091; it sends eight, and the answer is the test of the eight, p = 0.00034. The
Friedman test on the Statistical Tests page of the hub read its columns another way and kept a 0.

No subject is left out any more: conditions with different numbers of values are refused, as the
next section says.

## The data fields of the non-parametric page keep what is entered

On `/modules/nonparametric-real` each data field showed the numbers it had read, and read them
again at every key. So the key Enter did nothing, and a second line could not be typed; the keys
1 . 5 left 15, and the keys - 2 left 2. A column could be pasted. But a blank line or a word in a
pasted column was dropped, and the values after it moved up one line: in the Wilcoxon signed-rank
test and in the Friedman test they were then paired with the values of another subject, and in
the Mann-Whitney and the Kruskal-Wallis test a value was lost. A line `1,5` was read as 1, and a
line `12abc` as 12. The page said none of it.

A field holds the text as it was entered now, and the text is read when "Perform Test" is
pressed.

- One number on each line. Spaces, tabs and carriage returns at the ends of a line are not part of
  it, and empty lines after the last value are ignored.
- A number has digits, and may have a sign, a decimal point and an exponent: `7`, `-2`, `1.5`,
  `.5`, `1e-3`. Nothing else is read as a number: not `1,5`, `1 000`, `1_000`, `12abc`, `0x10`,
  `NaN` or `Infinity`, and not a minus sign that is not the hyphen of the keyboard.
- A line that is no number, and an empty line before the last value, stop the request. The page
  names the field, the number of the line and what stands there; it sends nothing, and the fields
  keep their text.
- The Wilcoxon signed-rank test and the Friedman test read line 1 of every field as one subject
  and line 2 as the next. They need the same number of values in every field; otherwise the
  request stops, and the page gives the count of each field. The Mann-Whitney test and the
  Kruskal-Wallis test take fields of different lengths.
- A missing value cannot be entered on this page, and the page says so near the fields.

A result changes where a pasted column held a blank line, a word or a decimal comma, and where
the fields of the signed-rank test or of the Friedman test held different numbers of values. The
page computed a result from such fields; it refuses them now.

## In the hub, a group coded 0 is a group, and a row without a group takes no part

Five modules of the hub named the groups of a column by a test that a 0 and an empty cell both
failed: the Parametric, the Non-Parametric and the Categorical tab of Statistical Tests, and the
two-way ANOVA and the post-hoc tests of Advanced Statistics. A group, a factor level or a category
that a file coded as 0 was shown as "Unknown" or "Missing". The rows whose cell in that column was
empty were a group of that name and took part in the analysis; when the column also coded a group
as 0, they were counted with it. No message said how many rows had an empty cell.

A group coded 0 is the group "0" now. A row whose cell in the group, factor or category column is
empty takes no part in that analysis: no group is made for it, and it joins no other. The module
says how many rows were left out and for which column, for example: "3 of 15 rows take no part in
this analysis: their cell in the column "dose" is empty."

A result changes for a file that has an empty cell in such a column. A table of smoking, coded 1
and 0, against an outcome, with eight rows whose smoking cell is empty, was tested as
[[8, 12], [15, 13]], p = 0.35; it is tested as [[14, 6], [8, 12]], p = 0.057. An independent
t-test (Student's) of a group coded 0 against a group "high", six values each, was computed with
three rows without a group among the first six, p = 0.81; it is computed on the two groups,
p = 0.0000044. With the groups written as words, the rows with an empty cell were a further group:
a t-test and a Mann-Whitney test then found three groups and did not run, and an ANOVA, a
Kruskal-Wallis test, a two-way ANOVA and the post-hoc comparisons included that group. They are
computed on the groups of the file now.

The encoding of the Data Preprocessing module read a 0 in the same way, in a column whose first row
holds text. One-hot encoding made no column for a category coded 0, so its rows had 0 in every new
column, as the rows with an empty cell had; label encoding left it as 0, which is the code of the
first category. Every distinct value gets a column or a code of its own now, 0 included. A row
with an empty cell has no value in the new columns of one-hot encoding, and keeps its empty cell
under label encoding.

The comparative and the composition chart of the Visualization Suite labelled a category coded 0
"Unknown" and counted the rows with an empty cell in it. The category is the class "0" now. A chart
describes the file and tests nothing, so it still shows the rows with an empty cell: as a class of
their own, with the label "(empty cell)".

A row whose measurement is not a number was left out without a word before, and still is.

## The lesson on post hoc power takes the p-value that was typed

In Lesson 9 of `/power-learn`, the field "Observed p-value" replaced what it could not use. A typed
0, and an empty field, became 0.08; a 2 became 0.999 and a -1 became 0.001. The "power" shown beside
the field was the power for the value that had been put there: 41.7% for a typed 0.

The field holds what was typed now. A p-value is a number above 0 and at most 1. For anything else
the lesson shows no power, and says under the field: "A p-value is above 0 and at most 1."

## A field that is emptied is not read as 0

Six fields, or groups of fields, read their text with `parseFloat(...) || 0`: an emptied field
became 0, the field showed 0, and the page computed from that 0 as if it had been entered. A minus
sign or a decimal point typed first was lost in the same way.

- **The null value of the one-sample t-test in the hub** (`/statistical-analysis-tools`, Parametric
  tab). An emptied field put the test against a null value of 0.
- **The p-values of the Multiple Testing tab of `/statistics`.** An emptied field was corrected as a
  p-value of 0: its row read "< 2.2e-16" and "Yes" under every method.
- **The effect size of the power step of the study-design wizard.** An emptied field became an
  effect size of 0: the step called it "small", and asked the server for a power curve and a sample
  size for an effect of 0.
- **The converters of effect sizes in Lesson 5 of `/power-learn`**, which printed the conversion of
  0, and **the calculators of Lessons 6 and 7 of `/biophysics-learn`**, which printed
  "Infinity M" for a dissociation constant and "0.00 nM" for an inhibition constant.

Each of these fields holds what was typed now. A field that holds no number gives no number: the
one-sample test does not run and the tab asks for the null value; the correction is not applied,
and the page names the tests without a p-value ("A p-value is above 0 and at most 1."); the wizard
asks for an effect size above 0 and calculates nothing; the lessons print a dash.

The table of the Multiple Testing tab shows the tests that were corrected. It used to show the
fields as they stood, beside adjusted values that had been computed before a field changed.

## A value of 0 is shown as a value of 0

Eight displays tested a number by its truth, which a 0 fails: a 0 was shown as if nothing were
there, or something else was put in its place. None of them changed a result that was computed. In
each of them a 0 is a value like any other now.

| Where | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| `/publication-plots`, the forest plot: the field "Null Effect Value" | a 0 that was typed became 1, and so did a field that was emptied: the null line of a plot of mean differences could not stand at 0 | the field holds what was typed, and a 0 is the null value 0; a field without a number asks for one and changes nothing; a logarithmic axis has no place for a value of 0 or below, so the line is then not drawn, and the field says so |
| `/publication-plots`, the scatter plot and the line chart with a group column | a group coded 0 was drawn with every row of the file, and so were the rows without a group: six rows (three of a group coded 0, two of a group coded 1, one without a group) were drawn as 14 points | each group is drawn with its own rows; the rows without a group are a class of their own, named "(empty cell)" in the legend |
| the drawing of a confidence interval in the interval calculators | an estimate of 0 was drawn at the middle of its interval and labelled with the middle: no success in 30 trials, with the Wilson interval from 0 to 0.1135, was labelled 0.06; a mean of 0 had no curve of its sampling distribution; the estimate of a variance interval was not read, and the middle of the interval was drawn in its place | the estimate is the one that the result names, 0 included; a result that names none gets no marker |
| `/modules/multiplicity`, the report: the line of a significant finding | for an effect size of 0 the line ended with a stray "0" behind the adjusted p-value ("Adjusted p = 0.00200" for 0.0020) and named no effect size | the line ends with ", Effect size = 0.000" |
| `/sqc-analysis`, the custom limits of a control chart | a limit of 0 looked like an empty field; an emptied field put "not a number" into the configuration | a field shows the limit it holds, 0 included; a field without a number holds none and says that one is needed |
| the design-of-experiments builder, step "Enter Data" | a response of 0 from an Excel file looked like an empty cell, as a run without a response does | the cell shows 0; only a run without a response has an empty cell |
| `/modules/anova`, the tab "Simulations": a slider, a list or a number field set to 0 | the control held 0 and showed its default again: the slider "Effect Size (Cohen's f)" jumped from 0 back to 0.25 | the control shows the value it holds |

The two charts and the forest plot are tested as they are drawn: the tests run the charting
library itself and read the shapes of the drawing.

## Routes that are gone

- **Six sets of routes of quality control.** `/api/v1/sqc-analysis/control-charts/`,
  `/api/v1/sqc-analysis/process-capability/`, `/api/v1/sqc-analysis/acceptance-sampling/`,
  `/api/v1/sqc-analysis/msa/`, `/api/v1/sqc-analysis/economic-design/` and
  `/api/v1/sqc-analysis/spc-implementation/` are removed, with every address under them. They were
  written to keep an analysis. In version 1.2.0 a request that created, listed, read, changed or
  deleted one was answered 500, and no page of the site called any of them. Four actions under
  them computed from the request alone and are removed with them: `economic-design/calculate_roi/`,
  `economic-design/compare_alternatives/`, `economic-design/cost_of_quality/` and
  `spc-implementation/industry_recommendations/`. A caller of one of those four has no
  replacement. The routes that compute without keeping an analysis stay:
  `quick-control-chart/`, `quick-capability/`, `quick-sampling/`, `quick-msa/`, `simulation/` and
  `demo/`.
- **Three view sets of the interval calculators that had no address.** `CoverageSimulationViewSet`,
  `DistributionCalculationViewSet` and an older `ConfidenceIntervalCalculationViewSet` stood in
  `confidence_intervals/api/views.py` and were mounted by no URL configuration. They are removed
  from the code. Nothing changes for a caller: the routes under
  `/api/v1/confidence-intervals/calculate/` are those of `calculation_views.py`, as before.
- **The route that recommended a test from the data.** `POST /api/v1/stats/recommend/` is removed,
  with the module behind it. It ran a normality test on the values it was sent and recommended a
  test by the outcome. No page of the site called it. The answer of
  `POST /api/v1/autonomous/profile/` keeps the key `recommendations`, which that module filled: it
  is an empty list now, and the key goes with the next release.
- **The choice of a correlation method from the data.** `POST /api/v1/stats/correlation/` computes
  Pearson's, Spearman's or Kendall's correlation as the request names it in `method`. With
  `"auto_select": true` among its options it used to run normality tests and an outlier rule on the
  two columns and to choose one of the three. Such a request is answered 400 now: "This route does
  not choose a correlation method from the data." No page of the site sent the option.
- **The second recommender of a test.** `POST /api/test-recommender/recommend/` ranked tests for an
  uploaded table by normality and variance tests of its columns,
  `POST /api/test-recommender/check-assumptions/` ran such tests on request, and
  `POST /api/test-recommender/run-test/` ran the test that was chosen. The three routes are removed,
  with the module behind them. No page of the site called them: the components written for them
  were mounted by no page, and they are removed too, with their part of the client's store. The
  route that uploaded a table for them, `POST /api/test-recommender/upload-data/`, is removed as
  well. It kept the whole table in the cache for up to one hour, for a caller who was signed in;
  nothing read the table back any more, and no page called the route. The privacy page no longer
  has the sentence on it.

## The tests that the profile of an upload suggests

`POST /api/v1/autonomous/profile/` lists the questions a file could answer, each with the tests it
suggests. `POST /api/v1/autonomous/query/` ran the first test of the first question; it answers
501 in this version (see "The question route reads no question, and answers 501").

- **No suggestion depends on a normality test of a column any more.** For a column of two groups
  and a column of numbers the profile suggests Welch's t-test and names the Mann-Whitney test beside
  it. Before, it ran a normality test on the whole column and suggested Student's t-test when the
  test passed and the Mann-Whitney test when it did not. For three or more groups it suggests
  Welch's ANOVA and names the Kruskal-Wallis test (before: a one-way ANOVA or the Kruskal-Wallis
  test, by the same normality test). For two columns of numbers it suggests Pearson's correlation
  and names Spearman's (before: one of the two, by a normality test of both columns).
- **The result of Welch's t-test carries its degrees of freedom.** In the answer of
  `POST /api/v1/autonomous/cascade/` the key `degrees_of_freedom` of a Welch's t-test was null.
  It holds the Welch-Satterthwaite degrees of freedom now.
- **A result of Welch's t-test or of Welch's ANOVA is worded under its own name.** The sentence
  that the server writes for a result called a Welch's t-test "an independent-samples t-test", and its
  APA form could not be written without the degrees of freedom. The APA form of a Welch's t-test
  gives them with two decimals, as in "t(41.32) = 2.10". Welch's ANOVA had no sentence of its own;
  it has one now, without an effect size, because none is computed for it.

## The F test of a regression

`POST /api/v1/regression/`, the routes under it and `POST /api/v1/stats/regression/` report the F
test of the whole model under `statistics`, before the tests of the coefficients.

- **The p-value of the F test is no longer reported as 0.** It was computed as one minus the
  distribution function, in double precision. Every p-value below about 1e-16 came out as exactly
  0, and between about 1e-16 and 1e-10 it lost digits, the more the smaller it was. It is now
  computed as the upper tail itself, at the precision of the other p-values of the answer. Example:
  for the twelve rows
  x = 1, 2, ..., 12 and y = 2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9 the
  answer gave F = 23212.0 on 1 and 10 degrees of freedom with `f_p_value` 0. It gives 3.6e-18 now,
  which is the p-value of the slope, as it must be with one predictor. A second example, for the
  digits: with y = 2.9, 3.1, 7.0, 7.2, 10.9, 11.3, 14.8, 15.1, 18.9, 19.2, 22.8, 23.1 on the same x
  the answer gave 2.23265900e-10, and it gives 2.23265894e-10 now.
- **A fit without residual variation reports no F test.** When the response is an exact function of
  the predictors, F divides by a residual variance of zero. Where such a request was answered, the
  answer said `f_statistic` 0 and `f_p_value` 1: the weakest result there is, for a model that
  reproduces the response. Both are null now. Such a request can also end in an error, before this
  change and after it.
- The p-values of the coefficients are unchanged.

## Ordinary least squares stops where it returns no test

Guardian's decision for a linear regression (`POST /api/guardian/check/` and
`POST /api/v1/autonomous/cascade/`) stops, with a sentence, on data for which ordinary least squares
returns no test: an outcome that takes a single value, a predictor that takes a single value,
predictors of which one is a constant plus multiples of the others, and an outcome that is an exact
linear function of the predictors up to the rounding of the data.

| The request | Version 1.2.0 | Version 1.3.0 |
|---|---|---|
| a predictor that takes a single value | the check and the engine: status 500 | "predictor 1 takes a single value in the rows analysed, so its coefficient cannot be told from the intercept." |
| an outcome that takes a single value | the check: status 500; the engine: no result | "the outcome takes a single value in the rows analysed, so there is nothing for a predictor to explain: R-squared and the F statistic are not defined." |
| y = 3x for x = 0.1, 0.2, ..., 0.6 | the check: can proceed; the engine: F = 1.3e8, p = 1.8e-32, numbers that rounding made | "the outcome is an exact linear function of the predictors in the rows analysed, up to the rounding of the data: no residual variation is left, so the standard errors and the t and F statistics are not defined." |

The routes under `POST /api/v1/regression/` do not ask Guardian and are not changed by this.

## Two names that a reader sees

The verdict of the manuscript verifier whose code is `VERIFIED` is shown as "Statistic reproduced", and
the Statistical Quality Score (SQS) as "Reporting checklist score (rule-based)". Each stands with one
sentence on what it means.

The codes, the addresses and the fields of the API keep their names. Each claim has `verdict_name`
beside `verdict`. An answer with the score has its name and its meaning: `score_name` and `score_means`
under `/api/v1/sqs/`, `sqs_score_name` and `sqs_score_means` beside `sqs_score` in the report of a
manuscript.

## Answers that say "not assessed by Guardian"

Guardian has rules for 18 procedures. From this version on, every route that answers with another
analysis says so in each result it returns:

```json
"guardian": {"assessed": false, "status": "not assessed by Guardian"}
```

What counts as an analysis: a result that a reader could report in a paper, as a finding or as a
planning number, and that rests on assumptions about data.

**What changes for a caller of the API.** The results of the routes below gain the key `guardian`.
No other field of their answers changes, and an answer that is an error is as it was.

- Power and sample size: `POST /api/power/calculate/`, `POST /api/preregistration/sample-size/`,
  and the seventeen `POST` routes under `/api/v1/power/`.
- Corrections for multiple testing: `POST /api/multiplicity/correct/`.
- Tests of normality before and after a transformation, and the test of normality in the
  suggestion of one: `POST /api/guardian/transformation/validate/`,
  `POST /api/guardian/transformation/suggest/`.
- Tests on ranks: `POST /api/v1/nonparametric/jonckheere/`, `POST /api/v1/nonparametric/mood/`,
  `POST /api/v1/nonparametric/page/`, `POST /api/v1/nonparametric/post-hoc/`,
  `POST /api/v1/nonparametric/effect-sizes/`.
- Tests on categories: `POST /api/v1/categorical/binomial/`,
  `POST /api/v1/categorical/chi-square/goodness/`, `POST /api/v1/categorical/cochran-q/`,
  `POST /api/v1/categorical/g-test/`, `POST /api/v1/categorical/mcnemar/`,
  `POST /api/v1/categorical/multinomial/`, `POST /api/v1/categorical/effect-sizes/`.
- Analysis of covariance: `POST /api/v1/stats/ancova/`.
- Factor analysis: `POST /api/v1/factor/efa/`, `POST /api/v1/factor/adequacy/`,
  `POST /api/v1/factor/determine/`, `POST /api/v1/factor/transform/`.
- Quality control: `POST /api/v1/sqc-analysis/quick-control-chart/`,
  `POST /api/v1/sqc-analysis/quick-capability/`, `POST /api/v1/sqc-analysis/quick-msa/`,
  `POST /api/v1/sqc-analysis/quick-sampling/`.
- Principal components: `POST /api/v1/pca-analysis/quick/`, `POST /api/v1/pca-analysis/interactive/`,
  `POST /api/v1/pca-analysis/comparison/`, `POST /api/v1/pca-analysis/gene-contribution/`, and, for a
  stored project, the routes of its results and its two actions `run_pca` and `latest_result`.
- Distributions: `POST /api/v1/probability-distributions/fit/`,
  `POST /api/v1/probability-distributions/process-capability/`,
  `POST /api/v1/probability-distributions/utilities/fit_distribution/` and
  `POST /api/v1/probability-distributions/utilities/process_capability/`.
- Stored interval results: the routes under `/api/v1/confidence-intervals/results/`.

Two views compute both kinds, by what the request names. `POST /api/v1/stats/anova/` answers a
two-way design and a MANOVA with the key, and so does `POST /api/v1/multivariate/manova/`. The
regression routes (`POST /api/v1/regression/`, the routes under it and
`POST /api/v1/stats/regression/`) answer a polynomial, logistic, ridge, lasso, robust, quantile or
stepwise regression with it. A one-way or a repeated-measures ANOVA and ordinary least squares are
Guardian procedures, and their answers carry no such key.

The answers of mixed models, Bayesian tests, the p-curve, causal inference, survival analysis,
meta-analysis, missing data, the normality tests on request and the interval calculators carried
the key before; nothing changes for them.

`backend/tests/test_every_route_is_sorted.py` lists every route of the API and how it is sorted.

One page shows the statement where it did not: under its table of normality tests, the Normality
tab of the analysis hub says "The tests in this table are not assessed by Guardian." The panel
above the table is Guardian's own check of the column and is unchanged.

### One name of the check changed its meaning

`POST /api/guardian/check/` knows 23 names of analyses outside its registry and answers each with
the statement and nothing else; the API documentation lists them. One of them is
`chi_square_goodness_of_fit`, the name under which `POST /api/v1/categorical/chi-square/goodness/`
reports its method. Version 1.2.0 read that name as the chi-square test of a table and answered
"can proceed", also for one row of observed counts, which is what a goodness-of-fit test has. It
is another test than the test of independence, and Guardian has no rules for it. Now the check
answers the name "not assessed by Guardian", whatever the request holds, and the engine's route
(`POST /api/v1/autonomous/cascade/`) refuses it with status 400, as it refuses every test it
cannot run; version 1.2.0 answered that request with status 200 and no result. `chi_square` is
the test of independence, as before. This changes nothing in the route that computes the test.

## Two fields for the Python client of PyPI, and the Python client of this repository

Version 0.4.0 of the Python client, the one on PyPI, reads `passed` and `confidence` from what an
answer holds under `guardian` or `guardian_report`. No version of the server sent them, so that
client showed a passed check and a confidence of 1.0 whatever Guardian had found. The answers hold
both now, beside their own fields:

- `passed` is `true` only where the requested test runs, every one of its assumptions was assessed
  and none was violated. It is `false` in every other case, and in the statement for an analysis
  that Guardian does not assess, which had four fields and has five.
- `confidence` is `confidence_score` where the answer has a score, and is left out where it has
  none: that client takes a number there and refuses the whole answer for a null. It then shows
  its own 1.0, beside `passed` = `false`. The score is read from `confidence_score`.

`status`, `assumptions_satisfied` and `confidence_score` are unchanged and remain the fields to
read. The Python client of this repository (`sdk/python`) is version 1.3.0 and reads them alone;
nine of its calls that a server of version 1.3.0 refused send what the routes read, and its call
of a question in plain English has left it, because the route reads none. It is not on PyPI.

## The page of the advanced tests asks for no account

`/statistics/advanced-tests` computes its tests in the browser and asks Guardian's check and the
power routes, which are open to every caller. It stood behind the login of the pages under
`/statistics`, which are sample views. It has an entry of its own in the client's route table now
and opens without an account. A test of the client holds the eleven entries that still ask for
one: saved work, administration, and sample views that compute nothing.
