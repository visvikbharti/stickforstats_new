# Additional file 1: Supplementary Information

**StickForStats Guardian: assumption checks before a statistical test and a design check before an RNA-seq count model**

Vishal Bharti, Debojyoti Chakraborty

---

## Provenance and reproducibility

<!-- DRAFT, to be read by V.B. (22 Dec 2026): the paragraphs on provenance are written again (part C5). They named the commit of version 1.2.0 as the source of every number and then, in two later paragraphs, the parts that were of version 1.3.0. Every part is of version 1.3.0 now, and the paragraphs say for each which script or which run made it. -->
Every number in this document was produced by executing code of the repository
<https://github.com/visvikbharti/stickforstats_new>, and none was copied from an earlier document. All of it is of one version, 1.3.0.
<!-- DRAFT, to be read by V.B. (24 Dec 2026): the commit and the day are those of the last run. The paragraph named commit 2a0c40f and 22 December 2026; the code of the server changed on 23 and on 24 December (the checks of a regression, the checks in the answer of four routes, the field "precision"), and every script of the replication package was run once more on 24 December 2026 on the code of the commit named here. No number but the latencies of S1.5 changed by that run. A test of the backend holds the commit to the history of the repository. The lines of the list below give the day of each run. -->
They hold for the code of the server (the directory `backend/` without its tests) as it stands at commit
**`314da67fa69641b481760ec541ed3adfff822133`**, the last commit that changed it: the scripts named below were run on that code on
24 December 2026, and so were the tests of the backend. They were run on macOS 26.7.2 (arm64) with **Python 3.11.11**, **NumPy 2.4.6**, **SciPy 1.17.1**, **pandas 2.3.3**,
**scikit-learn 1.9.0** and **statsmodels 0.14.6**, the versions of the lock file of the server, and with **R 4.4.1 (2024-06-14)** for the three datasets
of S1.3 and for the comparison of S1.2.3. The git tag and the version DOI of version 1.3.0 are entered here when it is released.

What was run for each part:

- S1.1.1 is written from Guardian's registry by `paper/replication/s1_1_from_the_registry.py`, and S1.1.4 from the lists of a test of the backend by
  `paper/replication/routes_that_ask_guardian.py`. The tables of S1.1.2 and S1.1.3 are computed again by a test of the backend
  (`backend/tests/test_additional_file_1_severity_and_score.py`).
- S1.2 is a set of transcripts of a shell and of Python: the commands are quoted in that section, they were run against a local server of version 1.3.0, and the
  example that draws random numbers states its seed, 20260804. The transcripts were captured on 18 December 2026, that of S1.2.5 on 23 December 2026. On
  24 December 2026 the scripts behind S1.2.4 and S1.2.5 printed the same lines, and a test of the backend executes the examples of S1.2.2 and S1.2.3.
- S1.3 is written by `paper/replication/s1_3_guardian_on_three_r_datasets.py`, which puts three files written by R to Guardian in the script's own process.
  Nothing random is drawn.
- S1.4 is written by `paper/replication/guardian_tests_counted.py`, which counts the test functions in the files of the backend.
- S1.5 is measured by `paper/replication/benchmark_api.py` against a local server of one process and written from the file it stores by
  `paper/replication/s1_5_from_the_benchmark.py`. Its latencies are those of one machine on one day, 24 December 2026 (the run is stamped in UTC, where it
  was still 23 December); its data are drawn with the seed 20260804.
- S1.6 is the output of `paper/replication/case_study_4/worked_example.py` against a local server with the worker that holds R, edgeR, DESeq2 and limma, started
  from the Docker images of the server. The output shown is that of 22 December 2026. Run again on 24 December 2026, the script printed the same lines for
  steps 1 to 5; at step 6 it ran the exported script with the R of the machine, which holds the packages of the first run, and compared nothing, as it says then.

Where a value can be checked against an independent implementation (R, SciPy), that check is shown beside it. Tests of the backend compare the parts that
scripts write with what the scripts write, so that a part cannot be changed by hand without a failing test.

One editorial substitution is made for readability and is flagged here so the transcripts can
be taken literally otherwise: the S1.2 examples were captured against a local
`manage.py runserver` instance bound to port 8077 (to avoid a clash with another process),
whereas the quoted commands show the documented default base URL
`http://localhost:8000/api/v1`. Only that URL string was changed; no output line, and no
number anywhere in this document, was edited by hand.

---

## S1.1 Guardian's registry in numbers

<!-- DRAFT, to be read by V.B. (14 Dec 2026): section S1.1 up to its part S1.1.2. The table of nine validators and the mapping of 25 test types to them described version 1.2.0 and are gone; in their place stand the counts of the registry, written from it by a script, with Guardian's design check for count models beside them. With them went the table that set three of the validators against R and statsmodels; its values stand in section S1.3. The two parts that follow have a mark of their own (15 Dec 2026). -->
*Written by: `paper/replication/s1_1_from_the_registry.py --write`*

### S1.1.1 The procedures, their assumptions and the kinds of check

<!-- Section S1.1 begins. It is written by paper/replication/s1_1_from_the_registry.py from the registry of procedures, and a test compares the two: change the registry, not the section. -->
The registry (`backend/core/guardian/procedures.py`) holds **18 procedures** with **59 assumptions** between them. 56 of the assumptions have a diagnostic: a check that Guardian makes on the values, or on what the request declares about them. 3 have none: Wilcoxon signed-rank test (symmetry of the differences); Spearman rank correlation (monotonic relationship); Kendall's tau (monotonic relationship). Guardian cannot check these, and it reports each of them as not assessed on every result of its procedure, so such a result is never reported as clear.

The diagnostics are of **12 kinds**, by the name under which a report gives the check. Table 1 of the manuscript has a column for each; here each stands with the number of procedures that have it.

| Kind of check | Name in a report | Procedures that have it |
|---|---|---|
| Independent units or rows | `independence` | 18 |
| The type of the outcome | `outcome_type` | 6 |
| Normality | `normality` | 9 |
| Equal variances | `variance_homogeneity` | 4 |
| Outliers | `outliers` | 8 |
| The smallest attainable exact p-value | `rank_resolution` | 3 |
| Similar shapes of the groups | `similar_shapes` | 2 |
| Linearity | `linearity` | 2 |
| Expected counts | `expected_frequencies` | 1 |
| A table of two rows and two columns | `table_is_2x2` | 1 |
| Constant variance of the residuals | `homoscedasticity` | 1 |
| Serial independence of the residuals | `serial_independence` | 1 |

The 12 kinds are made by **21 diagnostics**, each of them used by at least one procedure. Under one name of a report there can be more than one diagnostic: normality, for one, is assessed on each group, on the differences of a paired test, or on residuals, by the procedure.

| Diagnostic, by its name in the registry | Kind of check | Procedures that have it |
|---|---|---|
| `unit_independence` | `independence` | 6: `welch_t`, `independent_t`, `mann_whitney_u`, `welch_anova`, `one_way_anova`, `kruskal_wallis` |
| `outcome_type` | `outcome_type` | 6: `welch_t`, `independent_t`, `paired_t`, `welch_anova`, `one_way_anova`, `repeated_measures_anova` |
| `normality_per_group` | `normality` | 6: `welch_t`, `independent_t`, `one_sample_t`, `welch_anova`, `one_way_anova`, `pearson` |
| `equal_variance` | `variance_homogeneity` | 4: `welch_t`, `independent_t`, `welch_anova`, `one_way_anova` |
| `outliers` | `outliers` | 6: `welch_t`, `independent_t`, `one_sample_t`, `welch_anova`, `one_way_anova`, `pearson` |
| `rank_resolution_two_sample` | `rank_resolution` | 1: `mann_whitney_u` |
| `similar_shapes` | `similar_shapes` | 2: `mann_whitney_u`, `kruskal_wallis` |
| `matching_complete` | `independence` | 5: `paired_t`, `wilcoxon_signed_rank`, `sign_test`, `friedman`, `repeated_measures_anova` |
| `normality_of_differences` | `normality` | 1: `paired_t` |
| `outliers_of_differences` | `outliers` | 1: `paired_t` |
| `rank_resolution_paired` | `rank_resolution` | 2: `wilcoxon_signed_rank`, `sign_test` |
| `row_independence` | `independence` | 7: `one_sample_t`, `pearson`, `spearman`, `kendall`, `chi_square_independence`, `fisher_exact`, `linear_regression` |
| `normality_of_block_residuals` | `normality` | 1: `repeated_measures_anova` |
| `outliers_of_residuals` | `outliers` | 1: `repeated_measures_anova` |
| `linearity` | `linearity` | 1: `pearson` |
| `expected_frequencies` | `expected_frequencies` | 1: `chi_square_independence` |
| `table_is_2x2` | `table_is_2x2` | 1: `fisher_exact` |
| `linearity_of_regression` | `linearity` | 1: `linear_regression` |
| `homoscedasticity` | `homoscedasticity` | 1: `linear_regression` |
| `residual_normality` | `normality` | 1: `linear_regression` |
| `serial_independence` | `serial_independence` | 1: `linear_regression` |

What follows from a finding is fixed for each assumption in the registry (Table 2 of the manuscript). Of the 56 assumptions with a diagnostic: for 25, the test is stopped; for 1, an exact computation takes the place of the requested test; for 28, the finding is reported with the result; for 2, the finding is given for information.

**The design check for count models.** A count model for RNA-seq counts is not a procedure of the registry, and the numbers above do not count it. Before such a model is fitted Guardian makes its design check (`backend/core/guardian/design_check.py`): 5 checks, in this order. (1) The table holds raw counts, that is, whole numbers of zero or more. (2) Every condition has at least two samples. (3) The unit of analysis is declared, as the subject of every sample or as the statement that every sample is another subject. (4) Repeated subjects are in the design. (5) The design can be estimated. A check that is not passed stops the request, and the checks after it are not reached. The answer says two things: the design was checked by Guardian, with the outcome of each check; the assumptions of the count model itself are not assessed.
<!-- Section S1.1 ends. -->

<!-- DRAFT, to be read by V.B. (15 Dec 2026): parts S1.1.2 and S1.1.3 are written again from the code of version 1.3.0. Version 1.3.0 has both the score and the three rules that lower a severity. What is no longer so: a critical severity does not stop a test (the registry says what a violated assumption does), and the answer does not say that a severity was lowered. -->
### S1.1.2 Severity weights, the confidence score, and what it can take

A finding of an assumption check carries a severity: minor, warning or critical. The severity
does not decide what happens to the analysis. What a violated assumption does is fixed for each
assumption in the registry (S1.1.1): the test is stopped, an exact computation takes its place,
the finding is reported as a warning, or it is reported for information. The severity says how
loudly a finding that warns is reported, and the answer names the assumptions with a critical
finding apart (`critical_findings`).

Beside the findings the answer carries a score (`confidence_score`). It is a summary for
display and no probability. It is computed from the *k* findings that warn, with the weights
critical 3.0, warning 2.0 and minor 1.0:

*C* = max(0, 1 − Σ*w*ᵢ / (*k* × 3.0 × 1.2)), rounded to three decimals.

Because *k* stands in the numerator and in the denominator, the score measures the **mean
severity** of the findings and not how many there are. Executed on version 1.3.0 for findings of
one severity, in sets of 1, 2, 5 and 100:

| Findings that warn | Score, executed |
|---|---|
| none | 1.0 |
| any number of `minor` only | 0.722 |
| any number of `warning` only | 0.444 |
| any number of `critical` only | 0.167 |

With at least one finding that warns the score is therefore at most 0.722. A finding that is
reported for information does not enter it. The score is absent (`null`) where it would not be
earned: when the test is stopped, and when an assumption of the test was not assessed, as for a
t-test whose outcome type was not declared and for the Wilcoxon signed-rank test, one of whose
assumptions has no diagnostic. The score gates nothing: in the first example of S1.1.3 it is
0.306, and the test runs.

### S1.1.3 Contextual severity adjustment

Three rules lower a severity before it is reported. They are thresholds of one policy
(`SeverityPolicy` in `core/guardian/router.py`); each lowers a severity and none raises one.

1. **Large samples**: a normality finding is graded one level lower when the smallest group has
   at least 30 observations: `critical` becomes `warning`, and `warning` becomes `minor` (Lumley
   et al., 2002).
2. **Balanced designs**: with more than two groups, a `critical` finding on the equality of
   variances becomes `warning` when the largest group is at most 1.5 times the smallest (Box,
   1954).
3. **Borderline *p*-values**: a `critical` finding whose *p*-value is above 0.01 becomes
   `warning`.

Before the rules, a normality finding is `critical` when its *p*-value is below α/10, for the
level α of the request, and `warning` when it is below α; a finding on the variances is graded by the ratio of
the largest variance to the smallest: `critical` above 4, `warning` above 2, `minor` otherwise.

In version 1.3.0 the three rules are part of the grading itself. The answer gives the severity
after them and does not say that a severity was lowered; version 1.2.0 wrote each adjustment into
the report. What a reader sees is the size of the smallest group, in the message of a normality
finding. Executed on version 1.3.0, on two pairs of groups of lognormal values drawn with a fixed
seed (`backend/tests/test_additional_file_1_severity_and_score.py` draws them again): for two
groups of 12 values, normality is rejected at *p* = 0.0028 and the finding is `critical`; for two
groups of 40 values, normality is rejected at *p* = 5.5e-9 and the finding is `warning`. Both
tests run: neither severity stops Welch's *t*-test.

### S1.1.4 The routes that ask Guardian

<!-- DRAFT, to be read by V.B. (15 Dec 2026, D8): this part is new. The manuscript says that Guardian checks the assumptions of a test "on the routes that ask it (Additional file 1 lists them)", and this is the list. -->
<!-- Section S1.1.4 begins. It is written by paper/replication/routes_that_ask_guardian.py from the lists of backend/tests/test_every_route_is_sorted.py, and a test compares the two: change the lists, not the section. -->
A request for one of the 18 procedures of the registry is assessed by Guardian on the routes that put the request to it. **15 routes** of the server do so themselves:

- `api/guardian/check/`
- `api/guardian/detect/outliers/`
- `api/guardian/export/json/`
- `api/guardian/export/pdf/`
- `api/guardian/validate/normality/`
- `api/v1/autonomous/cascade/`
- `api/v1/categorical/fishers/`
- `api/v1/nonparametric/friedman/`
- `api/v1/nonparametric/kruskal-wallis/`
- `api/v1/nonparametric/mann-whitney/`
- `api/v1/nonparametric/sign/`
- `api/v1/nonparametric/wilcoxon/`
- `api/v1/verify/analyze/`
- `api/v1/verify/bundle/`
- `api/v1/verify/report/<uuid:run_id>/`

**13 routes** compute a procedure of the registry and do not ask Guardian themselves yet. The page that calls one of them asks Guardian in a request of its own (`POST /api/guardian/check/`), and a caller of the API who wants the assessment sends that request too. `KNOWN_ISSUES.md` names them:

- `api/v1/anova/repeated-measures/`
- `api/v1/categorical/chi-square/independence/`
- `api/v1/regression/`
- `api/v1/regression/lasso/`
- `api/v1/regression/linear/`
- `api/v1/regression/logistic/`
- `api/v1/regression/multiple/`
- `api/v1/regression/polynomial/`
- `api/v1/regression/ridge/`
- `api/v1/stats/anova/`
- `api/v1/stats/correlation/`
- `api/v1/stats/regression/`
- `api/v1/stats/ttest/`

Four of these routes report checks of the assumptions in their own answer: under the option `check_assumptions` the routes of the t-test, of the one-way ANOVA and of the correlation, and at every request the route of the regression by least squares, report for the test that runs each check of the registry as Guardian's engine decides it, with its severity. They stop no test, read no declaration of the unit of analysis and make no report of Guardian.

**2 routes** put the request to Guardian's design check for count models before a model is fitted (the second of them is the address of a job, which answers with what Guardian said of the job's request):

- `api/v1/genomics/count-models/`
- `api/v1/genomics/count-models/jobs/<str:job_id>/`

140 further routes answer with an analysis that is not a procedure of the registry. Guardian has no rules for such an analysis, and each of their answers says "not assessed by Guardian". The lists are those of `backend/tests/test_every_route_is_sorted.py`, whose tests fail when a route of the server is in none of its lists.
<!-- Section S1.1.4 ends. -->

---

## S1.2 Programmatic access

*Reproduced by the commands quoted below. All transcripts are verbatim output, captured on
18 December 2026 with the Python client of the repository, version 1.3.0: those of parts S1.2.2 to
S1.2.4 against a locally running server of version 1.3.0; the installation of part S1.2.1 does not
ask the server. The transcript of part S1.2.5 was captured in the same way on 23 December 2026.*

### S1.2.1 Installation

<!-- DRAFT, to be read by V.B. (18 Dec 2026): the installation is that of the client of the repository, version 1.3.0, from a copy of the repository. It was that of the client of PyPI, version 0.4.0 (`pip install "stickforstats[cli]"`). The sentence that the client goes to PyPI with the release is new, and it is yours to confirm. -->
The Python client and its `sfs` command-line entry point are in the repository (`sdk/python`), in
version 1.3.0. It is installed from a copy of the repository, in the folder of that copy; it goes to
PyPI with the release of version 1.3.0, and what is on PyPI until then is version 0.4.0 (part
S1.2.4):

```
$ python -m venv venv && ./venv/bin/pip install "./sdk/python[cli]"
$ ./venv/bin/python -c "import stickforstats; print(stickforstats.__version__)"
1.3.0
$ ./venv/bin/sfs --version
sfs, version 1.3.0
```

The client is a thin REST client: it requires a reachable StickForStats backend (a local
`docker compose` deployment, a `manage.py runserver` instance, or a hosted instance). The
target is set by the `base_url` argument, the `STICKFORSTATS_BASE_URL` environment
variable, or persistently with `sfs config`:

```
$ sfs config --base-url http://localhost:8000/api/v1
Configuration saved.
$ sfs config --show
        StickForStats Configuration
┏━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Key      ┃ Value                        ┃
┡━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ base_url │ http://localhost:8000/api/v1 │
└──────────┴──────────────────────────────┘
```

The base URL must include the `/api/v1` prefix. Settings are written to
`~/.stickforstats/config.json`.

### S1.2.2 Guardian's answer over the API

<!-- DRAFT, to be read by V.B. (18 Dec 2026): this part is written again, with the output of version 1.3.0. Under the heading "The Guardian cascade over the API" it showed the rerouting of version 1.2.0 (`final_test : mann_whitney`, `n_cascades : 1`, three violations and four alternatives) and said that the route returns the routing decision only (`"result": null`). The example prints five things more than it did: the status, the score, the notes, and the result of the test. -->
Two exponential samples, the second with twice the scale of the first, are drawn under a stated seed
and put to the route `autonomous/cascade/` as a *t*-test. The answer says which test ran, what
Guardian's checks found, what they could not assess, and which test the answer names beside the
finding:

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

Output, from a local server of version 1.3.0:

```
seed = 20260804 | numpy 2.4.6
original_test : t_test
final_test    : welch_t
n_cascades    : 0
  welch_t        passed=False
      violation: Normality rejected in group 1 (W = 0.8390, p = 0.0035); smallest n = 20.
      alternatives: ['mann_whitney']
status        : caveats | can_proceed: True | rerouted: False
score         : None
  note: Critical: Normality rejected in group 1 (W = 0.8390, p = 0.0035); smallest n = 20.
  note: For information (Not an assumption of Welch's test.): Variances differ (ratio 19.51, p = 8.86e-4).
  note: Not assessed: Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent.
  note: Not assessed: The outcome type was not declared; it is treated as continuous.
result        : Welch's t-test | t = -3.2265 | df = 20.94 | p = 0.0041
```

Version 1.3.0 does not replace the requested test: `final_test` is Welch's test, which the name
`t_test` means when nothing is said of the variances, `n_cascades` is 0 and `rerouted` is `False`.
`passed=False` says that a check reported a finding, and not that the test was stopped: the finding
on normality is reported with the result of the test, and the Mann-Whitney test is named beside it
and is not run. The request declares nothing about its units, so independence is reported as not
assessed and the answer carries no score. With version 1.2.0 the same request was rerouted to the
Mann-Whitney test; version 1.3.0 chooses no test by a preliminary test of its assumptions (main
text, the paragraph "Which test runs"). <!-- DRAFT, to be read by V.B. (18 Dec 2026): the next sentence is new. It says why a route called "cascade" and fields called `n_cascades`, `cascade_path` and `rerouted` stand in an answer of a version that chooses no test. -->The route `autonomous/cascade/` and its fields
`n_cascades`, `cascade_path` and `rerouted` keep the names that they had in version 1.2.0, so that
existing callers go on working; in version 1.3.0 another computation takes the place of the
requested test in one case only, Fisher's exact test for a table of two rows and two columns whose
expected counts are too small, and there `n_cascades` is 1 and `rerouted` is `True`.

### S1.2.3 A rank test, beside R's

<!-- DRAFT, to be read by V.B. (18 Dec 2026): this part is written again, with the output of version 1.3.0. Its heading was "A nonparametric test, cross-checked against R", its p-value was `0.0644906721338357`, and it said "Agreement to R's printed precision". The p-value of version 1.3.0 is `0.06366220730468877`: it is the exact one given the ties, and it is not R's, which is an approximation. An independent count of the exact p-value from the tied ranks gave the same number to its last digit. -->
```python
from stickforstats import StickForStats
sfs = StickForStats(base_url="http://localhost:8000/api/v1")
# R's ToothGrowth, tooth length by supplement
OJ = [15.2, 21.5, 17.6, 9.7, 14.5, 10.0, 8.2, 9.4, 16.5, 9.7, 19.7, 23.3, 23.6, 26.4, 20.0,
      25.2, 25.8, 21.2, 14.5, 27.3, 25.5, 26.4, 22.4, 24.5, 24.8, 30.9, 26.4, 27.3, 29.4, 23.0]
VC = [4.2, 11.5, 7.3, 5.8, 6.4, 10.0, 11.2, 11.2, 5.2, 7.0, 16.5, 16.5, 15.2, 17.3, 22.5,
      17.3, 13.6, 14.5, 18.8, 15.5, 23.6, 18.5, 33.9, 25.5, 26.4, 32.5, 26.7, 21.5, 23.3, 29.5]
r = sfs.nonparametric.mann_whitney(group1=OJ, group2=VC)
hp = r.high_precision_result
print("test_name    :", hp["test_name"])
print("U statistic  :", hp["test_statistic"])
print("p_value      :", hp["p_value"])
print("sample_sizes :", hp["sample_sizes"])
print("ties_present :", hp["ties_present"])
```

Output, from a local server of version 1.3.0 (the same with the client of PyPI and with the client of the
repository):

```
test_name    : Mann-Whitney U Test
U statistic  : 575.5
p_value      : 0.06366220730468877
sample_sizes : [30, 30]
ties_present : True
```

The p-value is the exact one given the ties: since version 1.3.0 it is counted from the permutation
distribution of the rank sum, with the tied values on their mid-ranks (main text, "Validation
methodology"). R 4.4.1, `wilcox.test(len ~ supp, data = ToothGrowth)`, returns the same statistic,
`W = 575.5`, and `p-value = 0.06449`, by the normal approximation with a continuity correction,
with the warning "cannot compute exact p-value with ties". Version 1.2.0 of the platform returned
`0.0644906721338357`, which was that approximation.

### S1.2.4 The calls of the client, and the client that is on PyPI

<!-- DRAFT, to be read by V.B. (18 Dec 2026): this part is written again for the client of the repository, version 1.3.0. Its heading was "Which server the published client serves", and its table showed ten calls as refused. Nine of them now send what the routes of version 1.3.0 read; the tenth, the call of a question in plain English, has left the client. The last paragraph says in one sentence what the client of PyPI does against a server of version 1.3.0: since version 1.3.0 the server sends the two fields that this client reads, so it no longer shows a passed check where something was found. -->
The calls of the client were each tried once against a server of version 1.3.0, by
`paper/replication/python_client/scope_of_the_client.py`, and the two subcommands of the command
line that take a data file were run on a table of two columns:

| Call of the client | With the client of the repository, version 1.3.0 |
|---|---|
| `stats.ttest` | runs |
| `stats.anova` | runs |
| `stats.correlation` | runs |
| `power.ttest` | runs |
| `power.anova` | runs |
| `power.correlation` | runs |
| `categorical.chi_square_independence` | runs |
| `categorical.fishers_exact` | runs |
| `nonparametric.kruskal_wallis` | runs |
| `nonparametric.mann_whitney` | runs |
| `nonparametric.wilcoxon` | runs |
| `autonomous.cascade` | runs |
| `autonomous.profile` | runs |
| `sfs analyze --file … --test ttest` | runs |
| `sfs profile --file …` | runs |

The client has no call for a question in plain English: the route `autonomous/query/` reads none
in version 1.3.0 and answers 501. The typed fields of the result of a test (`statistic`,
`t_statistic`, `p_value`) are empty: the numbers stand in the answer itself, which the result
keeps, as S1.2.3 reads them from `high_precision_result`. The typed summary of Guardian's answer
holds what the server gave under `confidence_score` and `assumptions_satisfied`. For the request
of S1.2.2 (`paper/replication/python_client/the_typed_summary.py`):

```
the answer itself     : status = caveats | assumptions_satisfied = False | confidence_score = None
the typed summary     : passed = False | confidence = None | status = caveats
```

The client that is on PyPI, version 0.4.0, was written for version 1.2.0 of the server: against a
server of version 1.3.0 eight of the thirteen calls of the table, and `sfs analyze`, are refused,
because it sends what the routes do not read, and its typed summary of Guardian's answer shows `passed = False` wherever
a check found something or an assumption was not assessed, and a confidence of 1.0 where the answer
has no score, which is the value that this client starts from: the score is read from
`confidence_score` of the answer itself.

### S1.2.5 The unit of analysis over the API: the request of Case Study 1

<!-- DRAFT, to be read by V.B. (23 Dec 2026): this part is new. It prints the request of Case Study 1 in which the variant of every score is given as its unit, and what Guardian answers. The main text says that the unit was given through the API and that no page sends identifiers. -->
In Case Study 1 the variant of every score was given to Guardian as its unit. No page of version 1.3.0
sends identifiers: the pages take the statement that every row is another subject. The identifiers go
through the API, in the field `unit_ids` of a request, one list for each column. The methods of the
Python client for single tests do not send that field, so the request is put to Guardian's check
route by the client's method for any route (`paper/replication/python_client/the_unit_of_case_study_1.py`;
the script of the case study, `paper/replication/case_study_1_crispr.py`, puts the same three requests
in its own process and fails when an answer is another):

```python
import json
from pathlib import Path

from stickforstats import StickForStats

records = json.loads((Path(__file__).resolve().parents[1] / "data" / "crispr_topsis_scores.json").read_text())
variants = list(dict.fromkeys(r["variant_id"] for r in records))
modalities = list(dict.fromkeys(r["modality"] for r in records))
score = {(r["variant_id"], r["modality"]): r["topsis_score"] for r in records}
data = {m: [score[v, m] for v in variants] for m in modalities}
unit_ids = {m: variants for m in modalities}
print("unit_ids      :", ", ".join(variants), "(for each of", len(modalities), "columns)")

sfs = StickForStats(base_url="http://localhost:8000/api")
for test in ("anova", "one_way_anova", "kruskal_wallis"):
    g = sfs.post("guardian/check/", json={"data": data, "test_type": test, "unit_ids": unit_ids})
    print("request       :", test)
    print("  status      :", g["status"], "| can_proceed:", g["can_proceed"])
    print("  named       :", [each["test"] for each in g["recommendations"]])
    print("  note        :", g["notes"][0])
```

Output, from a local server of version 1.3.0, on 23 December 2026:

```
unit_ids      : HBB_SCD, LMNA_HGPS, COL7A1_DEB, CFTR_CF, DMD_DMD, PCSK9_FH, SCN1A_DS, PAH_PKU, NF1_NF, TP53_LFS (for each of 4 columns)
request       : anova
  status      : blocked | can_proceed: False
  named       : ['repeated_measures_anova']
  note        : Welch's ANOVA does not run: 40 observations come from 10 units; 10 units contribute more than one (maximum 4); 10 appear in more than one group. Every unit appears exactly once in each group. If the same units were measured in every group, request the repeated-measures ANOVA (Greenhouse-Geisser corrected). If the identifiers only repeat between groups and the units are different, give every unit its own identifier, or leave the identifiers out and declare the rows independent.
request       : one_way_anova
  status      : blocked | can_proceed: False
  named       : ['repeated_measures_anova']
  note        : One-way ANOVA (equal variances) does not run: 40 observations come from 10 units; 10 units contribute more than one (maximum 4); 10 appear in more than one group. Every unit appears exactly once in each group. If the same units were measured in every group, request the repeated-measures ANOVA (Greenhouse-Geisser corrected). If the identifiers only repeat between groups and the units are different, give every unit its own identifier, or leave the identifiers out and declare the rows independent.
request       : kruskal_wallis
  status      : blocked | can_proceed: False
  named       : ['friedman']
  note        : Kruskal-Wallis test does not run: 40 observations come from 10 units; 10 units contribute more than one (maximum 4); 10 appear in more than one group. Every unit appears exactly once in each group. If the same units were measured in every group, request the Friedman test. If the identifiers only repeat between groups and the units are different, give every unit its own identifier, or leave the identifiers out and declare the rows independent.
```

With the variant given, each of the three tests of the first analysis is stopped (`blocked`), and the
answer names the blocked test of the same kind and runs none: repeated-measures ANOVA for the two
ANOVAs, and the Friedman test for the Kruskal-Wallis test. Without `unit_ids` the same three requests
run, and the unit is reported as not assessed.

---

## S1.3 Additional validation on standard R datasets

<!-- DRAFT, to be read by V.B. (22 Dec 2026): this section is written again from what Guardian of version 1.3.0 answers for the three datasets (part C3), by a script, and a test holds it. What it said of version 1.2.0 left: the scores 0.444, 0.722 and 0.167, the runs test on the residuals of mtcars, the severity of the finding on ToothGrowth lowered for n = 30, the outliers that stopped the ANOVA of PlantGrowth with Kruskal-Wallis in its place, and the note on an older script. Version 1.3.0 stops none of the three: it gives a finding for mtcars (a squared term improves the fit) and for ToothGrowth (normality in one group, minor), assesses Welch's tests, gives no score because the unit of analysis was not declared, and has no finding for PlantGrowth. -->
<!-- DRAFT, to be read by V.B. (23 Dec 2026): this section is written again by its script. The regression of mtcars is sent with the outcome in the first column, and its checks are those of the fit of mpg on wt: the section had printed, under "normality", the p-value of the column wt (0.0927; the residuals give 0.1044) and the squared term of wt on mpg (F = 6.4563; mpg on wt gives 10.6148), because the checks of a regression in the software took the columns in different ways. The software is repaired. Beside every check stands the value of base R 4.4.1, and S1.3.5 is new: every check that is computed from the values, for the 18 procedures, beside R. -->
*Regenerated by: `paper/replication/s1_3_guardian_on_three_r_datasets.py`*

<!-- Section S1.3 begins. It is written by paper/replication/s1_3_guardian_on_three_r_datasets.py from the answers of Guardian, and a test compares the two: change the code or the data, not the section. -->
Three datasets of R's `datasets` package were written by R 4.4.1 with `write.csv`, so that they come from R itself and are not typed, and are kept under
`paper/replication/data/r_datasets/`. Each is put to Guardian of version 1.3.0 (`GuardianCore.check`) with the request of its test. SHA-256 of the files:

| Dataset | *n* rows | SHA-256 of the file | bytes |
|---|---|---|---|
| `mtcars` | 32 | `439ba335c3d28dd0c1871f75bdffb389d5a3b23cf703275566700140c9523ae5` | 1783 |
| `ToothGrowth` | 60 | `443c1ac5d1b7bec0cb5be80d6cd84abff169e4e6c2864f1e86bca7fc3b86749d` | 1054 |
| `PlantGrowth` | 30 | `22d383c8996e72b7db5eaa0d51c882a2cfdef1fb2aff999f80d81e3e5058c26b` | 518 |

Nothing is declared of the unit of analysis in any of the three requests. Guardian therefore does not assess it, names it among what was not assessed,
and gives no score: the unit is declared, not tested (Implementation, "What the user declares").

Beside each check that is computed from the values stand the statistic and the *p*-value that base R 4.4.1 gives for the same quantity
(`paper/replication/r/checks_beside_r.R`; a check that base R has no function for is computed there from its definition). A request for a
regression holds the outcome in its first column and the predictors in the others, and every check of a regression is made on that fit:
linearity, the constant variance of the residuals and the normality of the residuals. Section S1.3.5 sets every computed check of the 18
procedures beside R in the same way.

### S1.3.1 `mtcars`: regression, `mpg ~ wt`

*n* = 32. `wt`: mean 3.217250, SD 0.978457. `mpg`: mean 20.090625, SD 6.026948.
Reference fit (SciPy `linregress`): slope -5.3444715727, intercept 37.2851261673, *R*^2^ = 0.7528327937, *p* = 1.293959e-10.

`GuardianCore.check(data=..., test_type="regression")`, with nothing declared, answers:

| Assumption | Outcome | Check | Statistic | *p* | R 4.4.1: statistic | R 4.4.1: *p* |
|---|---|---|---|---|---|---|
| `independence` | not evaluable | Unit of analysis (declared design) | - | - | - | - |
| `linearity` | violation (critical) | F test of a squared term | 10.6148 | 0.0029 | 10.6148 | 0.0029 |
| `homoscedasticity` | pass | Breusch-Pagan Test | 0.0404 | 0.8406 | 0.0404 | 0.8406 |
| `normality` | pass | Shapiro-Wilk | 0.9451 | 0.1044 | 0.9451 | 0.1044 |
| `serial_independence` | not applicable | Lag-1 Autocorrelation (Pearson) | - | - | - | - |

* The result reads **caveats**; the test assessed is `linear_regression`; the requested test runs; the score: none is given.
* Not assessed: `independence`.
* Said of what was not assessed, word for word: "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent."
* Finding (critical), word for word: "A straight line is not enough: squared terms of the predictors improve the fit (F = 10.61 on 1 and 29 degrees of freedom, p = 0.0029)."

### S1.3.2 `ToothGrowth`: two-sample *t*-test, `len ~ supp`

OJ: *n* = 30, mean 20.663333, SD 6.605561. VC: *n* = 30, mean 16.963333, SD 8.266029.
Reference tests (SciPy `ttest_ind`): Welch's *t* = 1.9152682687, *p* = 0.0606345079; Student's *t* = 1.9152682687, *p* = 0.0603933712.

`GuardianCore.check(data=..., test_type="t_test")`, with nothing declared, answers:

| Assumption | Outcome | Check | Statistic | *p* | R 4.4.1: statistic | R 4.4.1: *p* |
|---|---|---|---|---|---|---|
| `independence` | not evaluable | Unit of analysis (declared design) | - | - | - | - |
| `outcome_type` | not evaluable | Outcome type (declared) | - | - | - | - |
| `normality` | violation (minor) | Shapiro-Wilk | 0.9178 | 0.0236 | 0.9178 | 0.0236 |
| `variance_homogeneity` | information | Brown-Forsythe (median-centred Levene) | 1.2136 | 0.2752 | 1.2136 | 0.2752 |
| `outliers` | pass | Largest studentized residual (Grubbs' test) | 1.8868 | 1.0000 | 1.8868 | 1.0000 |

* The result reads **caveats**; the test assessed is `welch_t`; the requested test runs; the score: none is given.
* Not assessed: `independence`; `outcome_type`.
* Said of what was not assessed, word for word: "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent."
* Said of what was not assessed, word for word: "The outcome type was not declared; it is treated as continuous."
* For information (Brown-Forsythe (median-centred Levene)), word for word: "Not an assumption of Welch's test."
* Finding (minor), word for word: "Normality rejected in group 1 (W = 0.9178, p = 0.0236); smallest n = 30."

### S1.3.3 `PlantGrowth`: one-way ANOVA, `weight ~ group`

ctrl: *n* = 10, mean 5.032000, SD 0.583091. trt1: *n* = 10, mean 4.661000, SD 0.793676. trt2: *n* = 10, mean 5.526000, SD 0.442573.
Reference test (SciPy `f_oneway`, equal variances): *F* = 4.8460878624, *p* = 0.0159099583.

`GuardianCore.check(data=..., test_type="anova")`, with nothing declared, answers:

| Assumption | Outcome | Check | Statistic | *p* | R 4.4.1: statistic | R 4.4.1: *p* |
|---|---|---|---|---|---|---|
| `independence` | not evaluable | Unit of analysis (declared design) | - | - | - | - |
| `outcome_type` | not evaluable | Outcome type (declared) | - | - | - | - |
| `normality` | pass | Shapiro-Wilk | 0.9304 | 0.4519 | 0.9304 | 0.4519 |
| `variance_homogeneity` | information | Brown-Forsythe (median-centred Levene) | 1.1192 | 0.3412 | 1.1192 | 0.3412 |
| `outliers` | pass | Largest studentized residual (Grubbs' test) | 1.8488 | 1.0000 | 1.8488 | 1.0000 |

* The result reads **unverified**; the test assessed is `welch_anova`; the requested test runs; the score: none is given.
* Not assessed: `independence`; `outcome_type`.
* Said of what was not assessed, word for word: "Independence was not assessed: no subject or sample identifier was supplied and the rows were not declared independent."
* Said of what was not assessed, word for word: "The outcome type was not declared; it is treated as continuous."
* For information (Brown-Forsythe (median-centred Levene)), word for word: "Not an assumption of Welch's ANOVA."
* No finding.

### S1.3.4 Summary

| Dataset | Request | The result reads | Findings | Not assessed | The requested test runs |
|---|---|---|---|---|---|
| `mtcars` | `regression` | caveats | linearity (critical) | independence | yes |
| `ToothGrowth` | `t_test` | caveats | normality (minor) | independence, outcome_type | yes |
| `PlantGrowth` | `anova` | unverified | none | independence, outcome_type | yes |

### S1.3.5 Every check that is computed from the values, beside base R

For each of the 18 procedures of the registry one request is put to Guardian with the unit of analysis declared, so that the checks on the
values are made, and the statistic and the *p*-value of each such check are set beside what base R 4.4.1 computes for the same quantity
(`paper/replication/checks_beside_r.py` and `paper/replication/r/checks_beside_r.R`; the output of R is stored in
`paper/replication/r/checks_beside_r.out.tsv`). The data are R's own datasets (`ToothGrowth`, `sleep`, `mtcars`, `PlantGrowth`), the 40 scores of
Case Study 1 for the blocked tests, and one typed table of counts. The two regressions are sent with the rows declared sequential, so that the
lag-1 check is made. "Agree" means that the two numbers agree to the sixth significant digit. The Friedman test and Fisher's exact test have no
check that is computed from the values, and Guardian has no check for the symmetry of the differences (the Wilcoxon signed-rank test) or for a
monotonic relation (the rank correlations): it names them as not assessed. The Anderson-Darling statistic, which Guardian computes in place of
Shapiro-Wilk above 5,000 values, is left out: no dataset here is that large.

| Procedure | Check | Computed by | Guardian: statistic | R: statistic | Guardian: *p* | R: *p* | Agree |
|---|---|---|---|---|---|---|---|
| welch_t | normality | Shapiro-Wilk | 0.9178433795 | 0.9178433794 | 0.02358772922 | 0.023587729 | yes |
| welch_t | equal_variance | Brown-Forsythe (median-centred Levene) | 1.213572066 | 1.213572066 | 0.2751764616 | 0.2751764616 | yes |
| welch_t | outliers | Largest studentized residual (Grubbs' test) | 1.886794057 | 1.886794057 | 1 | 1 | yes |
| independent_t | normality | Shapiro-Wilk | 0.9178433795 | 0.9178433794 | 0.02358772922 | 0.023587729 | yes |
| independent_t | equal_variance | Brown-Forsythe (median-centred Levene) | 1.213572066 | 1.213572066 | 0.2751764616 | 0.2751764616 | yes |
| independent_t | outliers | Largest studentized residual (Grubbs' test) | 1.886794057 | 1.886794057 | 1 | 1 | yes |
| mann_whitney_u | rank_resolution | Smallest attainable exact p-value | 1.691123389e-17 | 1.691123389e-17 | - | - | yes |
| mann_whitney_u | similar_shapes | Kolmogorov-Smirnov (median-centred) | 0.2666666667 | 0.2666666667 | 0.2390730025 | 0.2390730025 | yes |
| paired_t | normality_of_differences | Shapiro-Wilk | 0.8298713321 | 0.8298713319 | 0.03334160879 | 0.03334160863 | yes |
| paired_t | outliers_of_differences | Largest studentized residual (Grubbs' test) | 2.455293569 | 2.455293569 | 0.01312874064 | 0.01312874064 | yes |
| wilcoxon_signed_rank | rank_resolution | Smallest attainable exact p-value | 0.00390625 | 0.00390625 | - | - | yes |
| sign_test | rank_resolution | Smallest attainable exact p-value | 0.00390625 | 0.00390625 | - | - | yes |
| one_sample_t | normality | Shapiro-Wilk | 0.9475647266 | 0.9475647265 | 0.1228813595 | 0.1228813585 | yes |
| one_sample_t | outliers | Largest studentized residual (Grubbs' test) | 2.291271616 | 2.291271616 | 0.5520114509 | 0.5520114509 | yes |
| welch_anova | normality | Shapiro-Wilk | 0.9304106933 | 0.9304106935 | 0.4519439581 | 0.4519439603 | yes |
| welch_anova | equal_variance | Brown-Forsythe (median-centred Levene) | 1.119185695 | 1.119185695 | 0.3412266241 | 0.3412266241 | yes |
| welch_anova | outliers | Largest studentized residual (Grubbs' test) | 1.848766831 | 1.848766831 | 1 | 1 | yes |
| one_way_anova | normality | Shapiro-Wilk | 0.9304106933 | 0.9304106935 | 0.4519439581 | 0.4519439603 | yes |
| one_way_anova | equal_variance | Brown-Forsythe (median-centred Levene) | 1.119185695 | 1.119185695 | 0.3412266241 | 0.3412266241 | yes |
| one_way_anova | outliers | Largest studentized residual (Grubbs' test) | 1.848766831 | 1.848766831 | 1 | 1 | yes |
| kruskal_wallis | similar_shapes | Kolmogorov-Smirnov (median-centred) | 0.4 | 0.4 | 0.4175236528 | 0.4175236528 | yes |
| repeated_measures_anova | normality_of_residuals | Shapiro-Wilk | 0.9538958306 | 0.9538958305 | 0.1032983419 | 0.1032983418 | yes |
| repeated_measures_anova | outliers_of_residuals | Largest studentized residual (Grubbs' test) | 1.611746565 | 1.611746565 | 1 | 1 | yes |
| pearson | normality | Shapiro-Wilk | 0.9432577192 | 0.9432577191 | 0.09265498967 | 0.09265498889 | yes |
| pearson | linearity | F test of a squared term | 10.61480483 | 10.61480483 | 0.005719790251 | 0.005719790251 | yes |
| pearson | outliers | Largest studentized residual (Grubbs' test) | 2.291271616 | 2.291271616 | 1 | 1 | yes |
| pearson (columns in the other order) | normality | Shapiro-Wilk | 0.9432577192 | 0.9432577191 | 0.09265498967 | 0.09265498889 | yes |
| pearson (columns in the other order) | linearity | F test of a squared term | 10.61480483 | 10.61480483 | 0.005719790251 | 0.005719790251 | yes |
| pearson (columns in the other order) | outliers | Largest studentized residual (Grubbs' test) | 2.291271616 | 2.291271616 | 1 | 1 | yes |
| chi_square_independence | expected_frequencies | Cochran's expected-frequency rule | 5.886792453 | 5.886792453 | - | - | yes |
| linear_regression | linearity | F test of a squared term | 10.61480483 | 10.61480483 | 0.002859895125 | 0.002859895125 | yes |
| linear_regression | homoscedasticity | Breusch-Pagan Test | 0.04043839552 | 0.04043839552 | 0.8406258537 | 0.8406258537 | yes |
| linear_regression | residual_normality | Shapiro-Wilk | 0.9450767713 | 0.9450767712 | 0.1043878364 | 0.1043878354 | yes |
| linear_regression | serial_independence | Lag-1 Autocorrelation (Pearson) | 0.3668821258 | 0.3668821258 | 0.04233791503 | 0.04233791503 | yes |
| linear_regression (two predictors) | linearity | F test of a squared term | 7.899767881 | 7.899767881 | 0.001990597841 | 0.001990597841 | yes |
| linear_regression (two predictors) | homoscedasticity | Breusch-Pagan Test | 0.8807224702 | 0.8807224702 | 0.6438038145 | 0.6438038145 | yes |
| linear_regression (two predictors) | residual_normality | Shapiro-Wilk | 0.9279164762 | 0.9279164761 | 0.03427476081 | 0.03427476061 | yes |
| linear_regression (two predictors) | serial_independence | Lag-1 Autocorrelation (Pearson) | 0.3020468447 | 0.3020468447 | 0.09864748627 | 0.09864748627 | yes |
| mann_whitney_u | similar_shapes [a difference of method] | ks.test of R 4.4.1, whose exact p-value counts the ties among the centred values; Guardian's does not | | 0.2666666667 | | 0.2266755533 | another method |

38 checks set beside R; 0 differ; 1 more line(s) of R show a difference of method. The difference of method: where values are tied after the samples are centred on their medians, `ks.test` of R 4.4.1
computes an exact *p*-value that counts the ties, and Guardian (SciPy's `ks_2samp`) computes the exact *p*-value of the statistic for samples
without ties, which is also what R's `psmirnov` gives. The statistic is the same.

<!-- Section S1.3 ends. -->

---

## S1.4 Guardian's tests

<!-- DRAFT, to be read by V.B. (18 Dec 2026): this section is written again, by a script. It gave the counts of version 1.2.0 for eight suites (160 tests of the backend and 55 of the web client, of 1,427 and 1,031), and two of the files that it named have left. It now counts Guardian's own tests in the backend as the main text does, and gives no count of the other parts. -->
<!-- Section S1.4 begins. It is written by paper/replication/guardian_tests_counted.py from the test files of the backend, and a test compares the two: change the tests, not the section. -->
Guardian's own tests are counted here as the manuscript counts them. A test file of the backend is counted when it imports Guardian's package (`core.guardian`): the registry of the procedures, the router, the scope, the design check for count models, or the check itself. In each file the test functions are counted: a function or a method whose name begins with `test_`, once where it is written. Nothing is run for the count, and a test runner reports a larger number where a class of tests inherits the tests of another. The tests of the other parts of the platform and the tests of the web client are not counted here.

Such a file is counted apart, whole, when it reads a document whose wording it holds to the code: the article, Additional file 1, the README, the list of known issues, the release notes, the API documentation or the landing page. Some of the tests of such a file test code as well; they are not counted among the tests of Guardian's code. The first table holds the 44 files that test Guardian's code, the second the 37 files that hold the wording of a document.

| Test file of Guardian's code | Test functions |
|---|---|
| `backend/core/guardian/tests/test_guardian_integration.py` | 20 |
| `backend/core/tests/test_guardian_math_fixes.py` | 12 |
| `backend/tests/test_a_declaration_is_true_or_false.py` | 19 |
| `backend/tests/test_a_page_asks_guardian_about_the_test_it_computes.py` | 6 |
| `backend/tests/test_a_request_is_read_by_the_gate.py` | 16 |
| `backend/tests/test_advice_in_words_holds_no_result.py` | 8 |
| `backend/tests/test_anderson_darling_in_one_place.py` | 22 |
| `backend/tests/test_cascade_router.py` | 49 |
| `backend/tests/test_feature_matrix_decision.py` | 13 |
| `backend/tests/test_genomics_count_models_route.py` | 41 |
| `backend/tests/test_guardian_check_constant_group.py` | 6 |
| `backend/tests/test_guardian_check_from_router.py` | 48 |
| `backend/tests/test_guardian_contingency.py` | 8 |
| `backend/tests/test_guardian_fails_loudly.py` | 36 |
| `backend/tests/test_guardian_input_guards.py` | 30 |
| `backend/tests/test_guardian_p_values.py` | 9 |
| `backend/tests/test_guardian_procedures.py` | 51 |
| `backend/tests/test_guardian_rank_methods_and_rows.py` | 21 |
| `backend/tests/test_guardian_router.py` | 39 |
| `backend/tests/test_guardian_rows_and_definedness.py` | 38 |
| `backend/tests/test_guardian_serial_independence.py` | 13 |
| `backend/tests/test_guardian_similar_shapes.py` | 19 |
| `backend/tests/test_guardian_spine.py` | 11 |
| `backend/tests/test_guardian_typed_outcomes.py` | 24 |
| `backend/tests/test_guardian_units_tables_and_results.py` | 31 |
| `backend/tests/test_guardian_validators.py` | 51 |
| `backend/tests/test_guardian_verdict_names_the_stop.py` | 5 |
| `backend/tests/test_names_outside_the_registry.py` | 26 |
| `backend/tests/test_no_route_chooses_by_a_preliminary_test.py` | 29 |
| `backend/tests/test_normality_names_its_statistic.py` | 14 |
| `backend/tests/test_not_assessed_by_guardian.py` | 8 |
| `backend/tests/test_one_table_one_p_value_and_exact_rank_correlations.py` | 17 |
| `backend/tests/test_p_values_full_precision.py` | 8 |
| `backend/tests/test_rank_tests_in_one_place.py` | 25 |
| `backend/tests/test_rows_removed_together.py` | 39 |
| `backend/tests/test_shapiro_wilk_in_one_place.py` | 11 |
| `backend/tests/test_the_hubs_correlation_tab_asks_about_its_coefficient.py` | 5 |
| `backend/tests/test_the_other_routes_carry_the_marker.py` | 14 |
| `backend/tests/test_the_published_client_reads_a_true_summary.py` | 5 |
| `backend/tests/test_the_shapes_of_two_case_studies.py` | 13 |
| `backend/tests/test_the_wilcoxon_and_the_sign_route_ask_guardian_first.py` | 17 |
| `backend/tests/test_undefined_is_not_zero.py` | 18 |
| `backend/tests/test_welch_t_test.py` | 11 |
| `backend/tests/test_welchs_tests_are_offered_first.py` | 5 |
| **All 44 files** | **911** |

| Test file that holds the wording of a document | Reads | Test functions |
|---|---|---|
| `backend/tests/test_a_rank_test_counts_its_values_as_it_ranks_them.py` | the list of known issues; the release notes | 47 |
| `backend/tests/test_a_value_that_lies_far_from_the_others_is_a_warning.py` | the list of known issues; the release notes | 17 |
| `backend/tests/test_additional_file_1_severity_and_score.py` | Additional file 1 | 7 |
| `backend/tests/test_api_documentation_count_models.py` | the API documentation | 8 |
| `backend/tests/test_api_documentation_guardian_check.py` | the list of known issues; the API documentation | 10 |
| `backend/tests/test_api_documentation_normality.py` | the API documentation | 7 |
| `backend/tests/test_every_marked_route_shows_the_marker.py` | the list of known issues | 7 |
| `backend/tests/test_every_route_is_sorted.py` | the list of known issues | 15 |
| `backend/tests/test_expert_mode_is_retired.py` | the article; the API documentation | 13 |
| `backend/tests/test_fishers_route_asks_guardian_first.py` | the README; the API documentation | 36 |
| `backend/tests/test_genomics_count_model_jobs.py` | the article | 45 |
| `backend/tests/test_known_issues_file.py` | the README; the list of known issues; the API documentation; the landing page | 57 |
| `backend/tests/test_manuscript_case_study_2.py` | the article; Additional file 1 | 22 |
| `backend/tests/test_manuscript_counts_of_checks.py` | the article | 7 |
| `backend/tests/test_manuscript_guardians_design_check.py` | the article; Additional file 1 | 12 |
| `backend/tests/test_manuscript_narrowed_to_guardian.py` | the article; Additional file 1; the README; the list of known issues | 18 |
| `backend/tests/test_manuscript_numbers_made_again.py` | the article; Additional file 1 | 31 |
| `backend/tests/test_manuscript_table_1_and_fig_2.py` | the article | 11 |
| `backend/tests/test_manuscript_table_2.py` | the article | 8 |
| `backend/tests/test_manuscript_the_genomics_page.py` | the article | 4 |
| `backend/tests/test_manuscript_the_overstated_sentences.py` | the article; Additional file 1; the list of known issues | 18 |
| `backend/tests/test_manuscript_true_of_version_1_3_0.py` | the article; the README; the release notes | 32 |
| `backend/tests/test_no_power_analysis_is_advised_after_a_result_that_is_not_significant.py` | the release notes | 6 |
| `backend/tests/test_release_notes_v130.py` | the list of known issues; the release notes | 43 |
| `backend/tests/test_the_anova_route_computes_welchs_anova_by_default.py` | the API documentation | 22 |
| `backend/tests/test_the_checks_of_a_regression_beside_r.py` | the article; the release notes | 24 |
| `backend/tests/test_the_chi_square_test_is_pearsons.py` | the article | 5 |
| `backend/tests/test_the_engines_route_passes_the_null_value_on.py` | the release notes; the API documentation | 12 |
| `backend/tests/test_the_friedman_route_asks_guardian_first.py` | the API documentation | 26 |
| `backend/tests/test_the_kruskal_wallis_route_asks_guardian_first.py` | the API documentation | 16 |
| `backend/tests/test_the_landing_pages_checks_are_the_registrys.py` | the article; the landing page | 15 |
| `backend/tests/test_the_mann_whitney_route_asks_guardian_first.py` | the API documentation | 15 |
| `backend/tests/test_the_question_path_does_not_choose_by_a_normality_test.py` | the release notes; the API documentation | 20 |
| `backend/tests/test_the_readme_names_the_checks_of_the_registry.py` | the README; the API documentation | 10 |
| `backend/tests/test_the_routes_report_the_checks_of_the_registry.py` | Additional file 1; the list of known issues; the API documentation | 11 |
| `backend/tests/test_the_t_test_route_computes_welchs_test_by_default.py` | the API documentation | 14 |
| `backend/tests/test_values_as_on_paper_whole_numbers_and_linearity.py` | the list of known issues; the release notes | 25 |
| **All 37 files** | | **696** |
<!-- Section S1.4 ends. -->

---

## S1.5 Performance benchmarks

<!-- DRAFT, to be read by V.B. (22 Dec 2026): this section is written again from a run of the benchmark of 22 Dec 2026 against a server of the candidate of version 1.3.0 (part C3). The table and the sentences that read it are written by a script from the file that the benchmark stores. What the section said of version 1.2.0 left: its table, the three sentences on it (an in-endpoint check of 1.0 to 2.4 ms, a pre-flight call of about 356 ms, a validation against R of 108 ms) and its environment. One row reads very differently now: the route of the Pearson correlation took a median of 2.2 ms in version 1.2.0 and takes about 220 ms in version 1.3.0, with or without Guardian. -->
<!-- DRAFT, to be read by V.B. (24 Dec 2026): the benchmark was run once more on 24 Dec 2026 (23 Dec in UTC), with every other script of the replication package, on the code that the paragraph on provenance names. Every latency of the table and of the paragraph under it is of that run: the paired difference 0.07 to 4.13 ms (was -0.25 to 4.04), the call to Guardian 347.39 ms (was 349.04), the validation against R 125.31 ms (was 118.71), the regression 118.90 ms (was 118.06), the Pearson correlation 3.89 ms (was 3.76). -->
<!-- DRAFT, to be read by V.B. (23 Dec 2026): the benchmark was run again on 23 Dec 2026, because two of its routes changed on that day (part B5). The route of the Pearson correlation takes a median of 3.76 ms where the run of 22 Dec measured 219.87 ms: before it computed, the route had Guardian make a whole report, which draws three pictures of the data, and used of it only whether the test is stopped; it asks the engine for its decision now. The paragraph on the condition "guardian" is new: it says what the four routes report under that option, in the words of section S1.1.4. Under that option the routes graded parts of the same data by rules of their own (the regression route answered "linearity": true for every request); they report the checks of the registry now. -->
*Regenerated by: `paper/replication/benchmark_api.py`, which stores `paper/replication/benchmark_results.csv`; the table and its reading are written from that file by `paper/replication/s1_5_from_the_benchmark.py`.*

The benchmark draws a fresh random data set for every request, so that no measured response is served from the response cache of the API. It interleaves the
conditions on identical data in a seeded random order, treats any answer but status 200 as a failure, and stops if a measured response reports a cache hit.
(The figure of the submitted manuscript, a median overhead of 0.2 ms with every latency below 10 ms, had been measured with one payload sent again and again,
and so from that cache.)

<!-- The table of the benchmark and its reading begin. They are written by paper/replication/s1_5_from_the_benchmark.py from paper/replication/benchmark_results.csv, and a test compares the two: run the benchmark, not an editor. -->
Across the run below, of 2026-12-23 (UTC), cache hits were **0 of 1,700 measured requests**: 100 requests for each route and condition, after 10 that are not counted.

| Endpoint | Condition | n | median (ms) | p95 | p99 | paired difference from standard (ms) | 95% CI |
|---|---|---|---|---|---|---|---|
| t-test (independent) | standard | 100 | 25.58 | 27.21 | 27.91 | - | - |
| t-test (independent) | guardian | 100 | 29.25 | 31.00 | 33.83 | 3.53 | [3.01, 3.90] |
| t-test (independent) | validate | 100 | 150.98 | 157.30 | 160.71 | 125.31 | [124.24, 125.93] |
| t-test (independent) | both | 100 | 153.72 | 159.19 | 166.90 | 127.87 | [126.97, 128.60] |
| ANOVA (one-way) | standard | 100 | 23.76 | 24.86 | 25.47 | - | - |
| ANOVA (one-way) | guardian | 100 | 27.86 | 29.62 | 30.20 | 4.13 | [3.98, 4.30] |
| ANOVA (one-way) | validate | 100 | 23.65 | 24.65 | 25.51 | -0.06 | [-0.21, 0.10] |
| ANOVA (one-way) | both | 100 | 27.83 | 29.73 | 30.66 | 4.23 | [3.99, 4.44] |
| Pearson correlation | standard | 100 | 3.89 | 4.45 | 4.84 | - | - |
| Pearson correlation | guardian | 100 | 4.98 | 5.58 | 6.95 | 1.08 | [1.00, 1.15] |
| Pearson correlation | validate | 100 | 3.94 | 4.41 | 4.67 | 0.01 | [-0.07, 0.06] |
| Pearson correlation | both | 100 | 4.99 | 5.84 | 6.29 | 1.09 | [1.03, 1.12] |
| Multiple linear regression | standard | 100 | 118.90 | 124.99 | 126.96 | - | - |
| Multiple linear regression | guardian | 100 | 119.06 | 126.05 | 133.80 | 0.07 | [-0.25, 0.32] |
| Multiple linear regression | validate | 100 | 119.02 | 128.36 | 190.82 | 0.01 | [-0.27, 0.46] |
| Multiple linear regression | both | 100 | 118.72 | 125.61 | 159.50 | 0.02 | [-0.50, 0.36] |
| Guardian pre-flight (/api/guardian/check/) | preflight | 100 | 347.39 | 459.51 | 474.93 | - | - |

Read the paired differences, not the absolute medians: the absolute latency of a development server of one process drifts between runs and with the position in the run, whereas the conditions are compared on identical data within one iteration.

The condition "guardian" is a request with the option `check_assumptions`, and no request to Guardian. The 13 routes that compute a procedure of the registry and do not ask Guardian themselves are listed in section S1.1.4. Four of these routes report checks of the assumptions in their own answer: under the option `check_assumptions` the routes of the t-test, of the one-way ANOVA and of the correlation, and at every request the route of the regression by least squares, report for the test that runs each check of the registry as Guardian's engine decides it, with its severity. They stop no test, read no declaration of the unit of analysis and make no report of Guardian.

What the table says. The paired difference between a request with the checks of the assumptions and one without is 0.07 to 4.13 ms over the 4 routes (the median of each; where its interval holds 0, no difference was measured). The call to Guardian by itself, `/api/guardian/check/`, takes a median of 347.39 ms, which a user who clicks through the interface will feel. The validation of a result against R, where a request asks for it, adds 125.31 ms to the t-test, because it starts R; it is not asked for by default. The slowest of the four routes without any check is the one of the Multiple linear regression, with a median of 118.90 ms.
<!-- The table of the benchmark and its reading end. -->

Environment: a server of version 1.3.0 started by `manage.py runserver 127.0.0.1:8000 --noreload` (one process), `DJANGO_DEBUG=True`, Django 4.2.30, SQLite, the cache in local memory (no Redis), Python 3.11.11, NumPy 2.4.6, macOS 26.7.2 on arm64.

<!-- DRAFT, to be read by V.B. (18 Dec 2026): section S1.6, "Supplementary case study" (the correlation of the wine data, with Table S1), stood here and has left the article. The worked genomics example, which was section S1.7, is section S1.6, and its table of the two runs, which was Table S2, is Table S1. -->
## S1.6 A worked genomics example: from a GEO accession to the exported script

<!-- DRAFT, to be read by V.B. (22 Dec 2026): three passages of this section follow the two walks of 22 Dec 2026 (part C2). (1) The paragraph after the output of step 6 is written again: the output is that of the run of 22 Dec 2026 through the composed stack of the release candidate, every line of it the line that the section showed since 18 Dec; the lines of the output of the first run left, and Table S1 says what the first run gave. (2) The walk through the genomics page was made again on 22 Dec 2026 against that stack, in a browser without an account, and its head says so; every sentence of its steps was read on the page that day. (3) Step 6 of the walk has the numbers of the run of the article, 107 genes called of 28,136 kept; it had 111 and 28,141, those of the first run. -->
<!-- DRAFT, to be read by V.B. (18 Dec 2026): the output of steps 5 and 6 is that of a run of 18 Dec 2026 through the composed stack, whose backend image holds the packages of the article: 28,136 genes kept and 107 called, as analysis A of the run of the article. The first output (15 Dec 2026, the packages of the first run: 28,141 and 111) is kept under it. A note under the plan of the analyses was committed before the run. -->
<!-- DRAFT, to be read by V.B. (14 Dec 2026): this section is new. It is the worked example of the RNA-seq study, step by step, with the output of the example script: the request is a form with the two files, and the analysis runs as a job. Its two last parts are the same example through the genomics page, step by step, as it was done in a browser on 15 December 2026, and the table of the workflow, which names the part of the application that does each step. The same text is in `docs/WORKED_EXAMPLE_RNA_SEQ.md`. -->

This example takes one public RNA-seq study from its accession to the exported script of its analysis. It is the study of
Case Study 2 of the article. Every step is carried out by `paper/replication/case_study_4/worked_example.py`, and the output shown
is what that script printed on 22 December 2026 against the Docker Compose stack of this repository on one machine, whose
backend image holds R and the packages of the article. The script was run from a container of the same image
(`python worked_example.py http://backend:8000`), so that the exported script of step 6 was run by the same R.

**What is needed.** A running StickForStats server (a local one is enough: `python manage.py runserver` in `backend/`, or the
Docker Compose stack), Python for the example script, and, for steps 5 and 6, R with the packages edgeR, limma, DESeq2 and
jsonlite: on a server that runs count models (the setting `COUNT_MODELS_RUN_HERE`) for step 5, and on the machine that runs the
exported script for step 6.

**1. The accession.** GSE271517 at the NCBI Gene Expression Omnibus: synovial sarcoma, 91 tumours of 55 patients (Chen et al.
2024). Among its supplementary files the series offers a table of raw counts, `GSE271517_Sample_Counts.csv.gz`. The replication
package holds the file as it was downloaded (`paper/replication/case_study_4/data/`), and the example checks its MD5.

```
GSE271517_Sample_Counts.csv.gz: 63677 genes by 91 samples (MD5 305be1592dd5f00670aab55c6c0375c9)
GSE271517_sample_assignment.csv: 91 samples of 55 patients
```

**2. The sample sheet, with the patient, and the upload.** A count model has to be told which samples come from the same
patient. The sample records of the accession give, for every sample, its title (which is its column in the table of counts), its
patient and its tissue; `data/GSE271517_sample_assignment.csv` holds them (the columns `gsm`, `sample_title`, `patient_id` and
`tumor_type`, and four more). The request to `POST /api/v1/genomics/count-models/` is a form with two files, and both are
uploaded as they are: the count table, gzipped as it was downloaded, and the sample sheet. The form names the columns of the
sheet that hold the sample and the condition (the tissue), and the two conditions that are compared, metastasis against primary
tumour:

```
counts: GSE271517_Sample_Counts.csv.gz, gzipped as it was downloaded; samples: GSE271517_sample_assignment.csv; 3.3 MB together
the sample is the column sample_title of the sheet, the condition its column tumor_type
```

**3. Without the patients.** Sent without the column of the patient, the request is not run:

```
status 422; stopped by the check unit_of_analysis: The unit of analysis is not declared, so no model is fitted. Send "subjects": the patient, animal or culture that each sample comes from, one for every sample, in the order of the samples. If every sample comes from another one, send "declared_independent": true instead.
```

**4. Guardian's design check.** With the patient of every sample the first three of its five checks pass. The fourth stops the
request, because the patients gave unequal sets of samples, and the answer offers the two designs that take that into account:

```
status 422; stopped by the check design: Subjects gave unequal sets of samples, so the request names the design in "design". "random_block": all samples, with the subject as a random block (91 samples of 55 subjects). "paired": the samples of the subjects who gave every condition, with the subject and the condition in the model (35 samples of 10 subjects).
```

**5. The analysis.** The request names the paired design. Guardian's design check is passed in its five checks, and the request
becomes a job: no model is fitted inside a request. The answer gives the address of the job, and the example asks that address
until the job has ended. edgeR is run by a worker of the site on the samples of the patients who gave both tissues, and the
address then holds the results of every gene, the diagnostics and the versions:

```
design checked by Guardian: passed
raw_counts: passed. The table holds raw counts: 63677 genes by 91 samples, whole numbers of zero or more.
replicates: passed. Every condition has at least two samples: Metastasis 36, Primary_tumor 55.
unit_of_analysis: passed. The subject of every sample is given: 55 subjects for 91 samples.
design: passed. Subjects gave unequal sets of samples. The request names the design: the samples of the subjects who gave every condition, with the subject and the condition in the model (35 samples of 10 subjects).
estimable: passed. The design can be estimated: 11 coefficients for 35 samples.
the count model itself: not assessed by Guardian
status 202; the engine edger_ql, the design paired, 35 samples of 10 patients
the request has become a job. The files and the results of a job are removed 24 hours after it ends.
the address of the job: status 200; done
{'genes_read': 63677, 'genes_kept': 28136, 'genes_with_a_p_value': 28136, 'genes_without_a_p_value': 0, 'genes_called': 107}
R version 4.4.1 (2024-06-14); edgeR 4.4.0; limma 3.62.0
```

**6. The export.** The answer also holds the script of the analysis, `count_model_analysis.R`: the count-model runner of the
site with the design of this request written under it. It reads two files that stand beside it. `samples.csv` (the columns
`sample`, `condition` and `subject`) is in the answer as well: the sample sheet as the script reads it, made from the columns
that the form named, for the 35 samples of the design. `counts.csv` is the count table as it was uploaded, saved under that
name and still gzipped. Nothing is renamed or written again by hand. Run by `Rscript --vanilla count_model_analysis.R`, the
script writes `results.csv`, `diagnostics.json` and `session_info.txt`, outside the site:

```
counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped
samples.csv: the sample sheet of the answer, with the columns sample,condition,subject and 35 samples
Rscript --vanilla count_model_analysis.R: 28136 genes in results.csv
The script gives the results of the job for every gene.
results.csv is the stored file of this analysis, byte for byte (count_models/A_edger_paired/results.csv.gz).
```

The output above is that of a run of 22 December 2026 through the composed stack of version 1.3.0, whose worker holds R 4.4.1 with edgeR 4.4.0 and limma 3.62.0 in the builds of the lock file: 28,136 genes kept and 107 called, the numbers of analysis A of the run of the article, and the results of the exported script are the stored file of that analysis, byte for byte. What the first run of the four analyses gave is in Table S1, under the heading "The first run and the run of the article".

**What runs where.** Guardian's design check, with its five checks, and the choice of the design run in the request, on the
server. The model runs as a job of a worker with R, on a server that runs count models; the files and the results of a job are
removed 24 hours after it ends. A server that does not run count models answers with the design check, the design and the
script, and says that the analysis was not run there, so that the model is run from the script. The steps above go through the API; the
genomics page of the web interface sends the same form to the same route and asks the same address of the job.

### The same example through the genomics page

The same study was taken through the genomics page of the web interface (`/genomics-analysis`) on 22 December 2026, in a
browser without an account, against the composed stack of version 1.3.0, whose worker runs the count models. Each step is given with what the page showed.

1. **The two files.** "Choose the count table": `GSE271517_Sample_Counts.csv.gz`, gzipped as it was downloaded. "Choose the
   sample sheet": `GSE271517_sample_assignment.csv`. The page reads the sheet and says: "Sample sheet:
   GSE271517_sample_assignment.csv, 91 samples, columns gsm, sample_title, patient_id, fusion_gene, histology, tumor_type,
   metastasis, overall_survival." It chooses no column: this sheet has none that is named `sample` or `condition`.
2. **What the samples are.** "The column with the name of the sample": `sample_title`. "The column with the condition":
   `tumor_type`. "Compare the condition": `Metastasis`; "against the condition": `Primary_tumor`. Of the subject nothing is
   declared yet: neither statement is ticked beforehand.
3. **Without the patients.** "Check the design and run". The page shows "Guardian's design check: stopped". The first two
   checks are passed ("The table holds raw counts: 63677 genes by 91 samples, whole numbers of zero or more."; "Every
   condition has at least two samples: Metastasis 36, Primary_tumor 55."); the third is not passed ("The unit of analysis is
   not declared, so no model is fitted."); the fourth and the fifth are not reached. Under the checks: "The count model
   itself: not assessed by Guardian." Nothing was run.
4. **With the patients.** "A column of the sheet holds the subject (patient, animal or culture) of every sample", and "The
   column with the subject": `patient_id`. "Check the design and run". The third check is passed ("The subject of every
   sample is given: 55 subjects for 91 samples."), and the fourth stops the request: the patients gave unequal sets of
   samples. The page offers the two designs, all samples with the subject as a random block (91 samples of 55 subjects) and
   the paired design (35 samples of 10 subjects), and "Run with this design" cannot be pressed until one is chosen.
5. **The analysis.** The paired design is chosen; "Run with this design". The page shows "Guardian's design check: passed",
   all five checks passed ("The design can be estimated: 11 coefficients for 35 samples."), the design ("paired, fitted by
   edger_ql, on 35 samples of 10 subjects"), and the state of the job until it reads "The job is done." with "The files and
   the results of a job are removed 24 hours after it ends."
6. **The results.** "107 genes called at a false discovery rate of 0.05, of 28136 genes kept (63677 read; 0 without a
   p-value)." A table of the genes, "The 200 genes with the smallest adjusted p-values, of 28136; the file holds them all.",
   the diagnostics, and the versions, which begin with R version 4.4.1.
7. **The export.** Under the job, two buttons: "Download the script (count_model_analysis.R)" and "Download the sample sheet
   (samples.csv)". The script is the one of step 6 of the example above, and the sample sheet is its `samples.csv`: the 35
   samples of the design under the names `sample`, `condition` and `subject`. Under the two buttons the page says what else
   stands beside the script: "counts.csv is your count table, saved under that name: the script reads a table with commas
   or with tabs between its cells, plain or gzipped." With the results, two
   more: "Download the results (results.csv)" and "Download the versions (session_info.txt)". What the two buttons under
   the job hand over was read in the page: beside the count table as it was uploaded, that script and that sheet give the
   stored results of this analysis.

### Which part of the application does each step

| Step of the workflow | What is done | The part that does it |
|---|---|---|
| Public data | The count table is downloaded from the accession, and the sample sheet with the patient of every sample is made from its sample records | Outside the application. The replication package holds both files (`paper/replication/case_study_4/data/`), and `paper/replication/case_study_4_genomics.py` downloads the count table when it is not there |
| Upload | The two files are chosen and sent as a form | The genomics page (`frontend/src/pages/GenomicsAnalysisPage.jsx`), to `POST /api/v1/genomics/count-models/` |
| Sample annotation | The columns of the sheet are named: the sample, the condition and its two levels, the subject or the statement that every sample is another subject, a batch | The genomics page; nothing is declared until the user declares it |
| Design check | Five checks before any model, and the design from what was declared | Guardian's design check (`backend/core/guardian/design_check.py`), in the request |
| Analysis | edgeR, DESeq2 or limma-voom is fitted | A job of a worker with R (`backend/core/services/genomics/count_model_jobs.py`, `count_model_runner.R`) |
| Results | The state of the job, the genes called, the table of genes, the diagnostics, the versions | The genomics page, from the address of the job |
| Export | The script, the sample sheet as the script reads it, the results and the versions as files | The genomics page; the sheet is made by the server (`backend/core/services/genomics/count_models.py`), and the script then runs outside the application |

Chen et al. 2024 is reference 42 of the main text.

---

### The first run and the run of the article

<!-- DRAFT, to be read by V.B. (15 Dec 2026): this part and its table are new. The table is written by paper/replication/table_of_the_two_runs.py from the two stored summaries. -->
<!-- The table of the two runs begins. It is written by paper/replication/table_of_the_two_runs.py from the two stored summaries of the four analyses, and a test compares the two: change the summaries, not the table. -->
**Table S1. The first run and the run of the article.** The four analyses of Case Study 2 were run twice, with the same samples, designs, filter and false discovery rate. The first run used R 4.4.1, edgeR 4.2.2, limma 3.60.6 and DESeq2 1.44.0. The conda channels hold no build of those versions of the three packages, so the analyses were run again with the builds that the channels hold: R 4.4.1, edgeR 4.4.0, limma 3.62.0 and DESeq2 1.46.0. That was decided and written under the plan before the second run was made. The numbers of the article are those of the second run; the results of both runs are in the replication package.

| Analysis | Genes kept, first run | Genes kept, run of the article | Genes called, first run | Genes called, run of the article | Of the 1411 calls of version 1.2.0, keep their call: first run | The same: run of the article |
|---|---|---|---|---|---|---|
| A (edgeR, paired; 35 samples) | 28141 | 28136 | 111 | 107 | 29 | 27 |
| B (limma-voom, patient as a random block; 91 samples) | 17303 | 17303 | 530 | 530 | 347 | 347 |
| C (edgeR, independent; 45 samples) | 20627 | 20627 | 443 | 450 |  |  |
| D (DESeq2, paired; 35 samples) | 28141 | 28136 | 476 | 476 |  |  |

The calls of version 1.2.0 are followed in analyses A and B, as in the article; the other two cells are empty.
<!-- The table of the two runs ends. -->

## References cited in this Additional file

Box GEP. Some theorems on quadratic forms applied in the study of analysis of variance
problems. Ann Math Stat. 1954;25(2):290-302.

Lumley T, Diehr P, Emerson S, Chen L. The importance of the normality assumption in large
public health data sets. Annu Rev Public Health. 2002;23:151-69.

R Core Team. R: a language and environment for statistical computing. Version 4.4.1.
Vienna: R Foundation for Statistical Computing; 2024. The `mtcars`, `ToothGrowth` and
`PlantGrowth` datasets are distributed in the base `datasets` package.
