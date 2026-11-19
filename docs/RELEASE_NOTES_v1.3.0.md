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
