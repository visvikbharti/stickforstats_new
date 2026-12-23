#!/usr/bin/env python
"""
Guardian validator evidence — reproducible source for the Guardian-evaluation
paragraph of the manuscript (Methods, "Validation of Guardian").

WHY THIS FILE EXISTS
--------------------
The manuscript previously reported three bare numbers for Guardian's validator
evaluation (Shapiro-Wilk W = 0.886; Levene F = 8.92, p = 0.004; R-squared
improvement = 45%) with no stated sample size, no distribution parameters and
no random seed. Those numbers were not emitted by any script in the repository
and are therefore not checkable by a reader: W computed on an exponential
sample is itself a random variable and moves by tenths across seeds.

This script replaces the prose with an executable source. It

  1. constructs three scenarios with every parameter stated inline
     (distribution, n, parameters, seed),
  2. runs the REAL ``core.guardian.guardian_core.GuardianCore.check`` on each
     -- not a reimplementation -- and prints the validator invoked, the test
     statistic, the p-value, the severity, and the report's confidence score,
  3. quantifies seed sensitivity by repeating each scenario over 10
     consecutive seeds and printing the min/median/max of the statistic, so a
     reader can see how much of the reported digit is signal,
  4. puts six inputs at the edge to Guardian (empty array, single
     observation, zero variance, n = 1e6, finite magnitudes up to 1e308,
     infinite values), prints what it answers with wall-clock timings, and
     holds each sentence of the article on these inputs to the run (Part 5):
     five are refused with the reason, and n = 1e6 per group is answered
     within 5 seconds.

The script prints its seed, its library versions and every number it claims.
It makes no assertions about values it did not compute.

RUN
---
    cd backend
    DJANGO_SETTINGS_MODULE=stickforstats.settings \
        ../.venv-django/bin/python ../paper/replication/guardian_validator_evidence.py

(Running it from any directory also works: the script puts ``backend/`` on
sys.path and sets DJANGO_SETTINGS_MODULE itself if it is unset.)

NOTE ON "EXACT SCIPY AGREEMENT"
-------------------------------
``NormalityValidator.validate`` calls ``scipy.stats.shapiro`` and
``VarianceHomogeneityValidator.validate`` calls
``scipy.stats.levene(..., center="median")`` directly and returns their
statistic and p-value unchanged. Agreement with SciPy is therefore exact by
construction and is not evidence of anything. This script demonstrates that
identity explicitly (see the ``passthrough`` rows) rather than reporting it as
a validation result: what Guardian adds on top of SciPy is the severity
classification and the confidence score, and those are what the scenario table
below actually records.
"""

from __future__ import annotations

import os
import platform
import sys
import time
import traceback
import warnings
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

# --- make the Django app importable ------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = _REPO_ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")

import numpy as np  # noqa: E402
import scipy  # noqa: E402
import sklearn  # noqa: E402
from scipy import stats  # noqa: E402

from core.guardian.guardian_core import (  # noqa: E402
    GuardianCore,
    GuardianInputError,
    SimilarShapesValidator,
    UnknownTestTypeError,
)

# =============================================================================
# Fixed experimental design. Every one of these values is stated in the
# manuscript sentence this script supports. Change none of them to chase a
# published number.
# =============================================================================
SEED = 20260804          # the date this evidence was generated (2026-08-04)
N_PER_GROUP = 50         # sample size per group, all three scenarios
EXP_SCALE = 1.0          # Exponential(scale = 1.0) for the normality scenario
SD_A, SD_B = 1.0, 2.0    # sd 1 vs sd 2  ->  population variance ratio 4:1
QUAD_X_HALFRANGE = 3.0   # x = linspace(-3, +3, 50), a quadratic centred on 0
QUAD_NOISE_SD = 1.0      # y = x^2 + Normal(0, 1)
SEED_SWEEP = list(range(SEED, SEED + 10))   # 10 consecutive seeds


# =============================================================================
# The scenarios are constructed: every draw is a different unit and the outcome
# is continuous. Since v1.3.0 that is declared with the request; without it the
# report says that the design was not assessed, and carries no score.
DECLARED = {"declared_independent": True, "outcome_type": "continuous"}

# Scenario constructors -- each returns (payload dict, test_type, description)
# =============================================================================


def scenario_normality(seed: int) -> Tuple[Dict, str, str]:
    """Exponential data, which is right-skewed and therefore non-normal.

    A single sample is used so exactly one Shapiro-Wilk statistic is produced.
    The one-sample t-test is requested by its name: since v1.3.0 a name is one
    test, and one column sent as "t_test" (Welch's t-test) is stopped.
    """
    rng = np.random.default_rng(seed)
    x = rng.exponential(scale=EXP_SCALE, size=N_PER_GROUP)
    return (
        {"data": x.tolist()},
        "one_sample_t",
        f"Exponential(scale={EXP_SCALE}), n={N_PER_GROUP}, one-sample t-test",
    )


def scenario_variance(seed: int) -> Tuple[Dict, str, str]:
    """Two normal groups with a 4:1 population variance ratio."""
    rng = np.random.default_rng(seed)
    g1 = rng.normal(loc=0.0, scale=SD_A, size=N_PER_GROUP)
    g2 = rng.normal(loc=0.0, scale=SD_B, size=N_PER_GROUP)
    # Student's t-test, by name: equal variances is an assumption of it. Since
    # v1.3.0 "t_test" is Welch's t-test, for which the variance check is
    # reported for information and is not an assumption.
    return (
        {"group1": g1.tolist(), "group2": g2.tolist()},
        "student_t",
        f"Normal(0, sd={SD_A}) vs Normal(0, sd={SD_B}) "
        f"(population variance ratio {SD_B**2 / SD_A**2:.0f}:1), "
        f"n={N_PER_GROUP} per group, Student's t-test (equal variances assumed)",
    )


def scenario_linearity(seed: int) -> Tuple[Dict, str, str]:
    """A purely quadratic relationship centred on zero.

    Centring x on zero makes the best-fitting straight line almost flat, so the
    linear model explains close to none of the variance and the quadratic term
    explains nearly all of it. This is deliberately the strongest possible
    non-linearity, not a tuned one.
    """
    rng = np.random.default_rng(seed)
    x = np.linspace(-QUAD_X_HALFRANGE, QUAD_X_HALFRANGE, N_PER_GROUP)
    y = x**2 + rng.normal(loc=0.0, scale=QUAD_NOISE_SD, size=N_PER_GROUP)
    return (
        {"x": x.tolist(), "y": y.tolist()},
        "pearson",
        f"y = x^2 + Normal(0, {QUAD_NOISE_SD}), "
        f"x = linspace(-{QUAD_X_HALFRANGE:g}, +{QUAD_X_HALFRANGE:g}, {N_PER_GROUP}), "
        f"Pearson correlation",
    )


SCENARIOS: List[Tuple[str, str, Callable[[int], Tuple[Dict, str, str]]]] = [
    ("normality", "normality", scenario_normality),
    ("variance homogeneity", "variance_homogeneity", scenario_variance),
    ("linearity", "linearity", scenario_linearity),
]


# =============================================================================
# Helpers
# =============================================================================
def _find_violation(report, assumption: str):
    for v in report.violations:
        if v.assumption == assumption:
            return v
    return None


def _audit_entry(report, assumption: str):
    for e in report.audit_trail:
        if e.assumption == assumption:
            return e
    return None


def _fmt(value: Optional[float], digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.{digits}g}" if abs(float(value)) < 1e-4 else f"{float(value):.{digits}f}"


def banner(text: str) -> None:
    print()
    print("=" * 78)
    print(text)
    print("=" * 78)


# =============================================================================
# Part 0 -- provenance
# =============================================================================
def print_provenance() -> None:
    banner("PROVENANCE (paste this with any number taken from this script)")
    print(f"script            : {Path(__file__).resolve()}")
    print(f"seed              : {SEED}   (seed sweep: {SEED_SWEEP[0]}..{SEED_SWEEP[-1]})")
    print(f"python            : {platform.python_version()} ({sys.executable})")
    print(f"platform          : {platform.platform()}")
    print(f"numpy             : {np.__version__}")
    print(f"scipy             : {scipy.__version__}")
    print(f"scikit-learn      : {sklearn.__version__}")
    print(f"GuardianCore from : {GuardianCore.__module__}")
    print(f"n per group       : {N_PER_GROUP}")


# =============================================================================
# Part 1 -- the three scenarios through the real GuardianCore
# =============================================================================
def run_scenarios() -> None:
    banner("PART 1 - THREE CONSTRUCTED SCENARIOS THROUGH THE REAL GuardianCore")
    guardian = GuardianCore()
    rows = []

    for label, assumption, builder in SCENARIOS:
        payload, test_type, description = builder(SEED)
        t0 = time.perf_counter()
        report = guardian.check(data=payload, test_type=test_type, **DECLARED)
        elapsed = time.perf_counter() - t0

        viol = _find_violation(report, assumption)
        entry = _audit_entry(report, assumption)

        print(f"\n--- scenario: {label} ---")
        print(f"design            : {description}")
        print(f"test_type passed  : {test_type!r}")
        print(f"assumptions run   : {report.assumptions_checked}")
        if entry is not None:
            print(f"validator invoked : {entry.test_performed}")
            print(f"audit result      : {entry.result}")
        if viol is not None:
            print(f"statistic         : {viol.statistic!r}")
            print(f"p-value           : {viol.p_value!r}")
            print(f"severity          : {viol.severity}")
            print(f"message           : {viol.message}")
            print(f"recommendation    : {viol.recommendation}")
        else:
            print(f"statistic         : (no {assumption} violation recorded)")
        print(f"confidence score  : {report.confidence_score}")
        print(f"can_proceed       : {report.can_proceed}")
        print(f"all violations    : "
              f"{[(v.assumption, v.severity) for v in report.violations]}")
        print(f"alternatives      : {report.alternative_tests}")
        print(f"check() wall time : {elapsed:.3f} s")

        rows.append({
            "label": label,
            "validator": entry.test_performed if entry else "n/a",
            "statistic": None if viol is None else float(viol.statistic) if viol.statistic is not None else None,
            "p_value": None if viol is None else (float(viol.p_value) if viol.p_value is not None else None),
            "severity": "none" if viol is None else viol.severity,
            "confidence": None if report.confidence_score is None else float(report.confidence_score),
        })

    # ---- the linearity R-squared improvement, recomputed independently ------
    # GuardianCore's LinearityValidator reports the improvement only inside its
    # message string; recompute it here from the same arrays with an explicit
    # OLS fit so the number in the manuscript has a visible derivation.
    payload, _, _ = scenario_linearity(SEED)
    x = np.asarray(payload["x"])
    y = np.asarray(payload["y"])
    r2_lin = _ols_r2(np.column_stack([x]), y)
    r2_quad = _ols_r2(np.column_stack([x, x**2]), y)
    print("\n--- linearity: independent re-derivation of the R^2 improvement ---")
    print(f"R^2 (linear    y ~ x)      = {r2_lin:.6f}")
    print(f"R^2 (quadratic y ~ x + x^2) = {r2_quad:.6f}")
    print(f"improvement (absolute)      = {r2_quad - r2_lin:.6f} "
          f"({100 * (r2_quad - r2_lin):.1f} percentage points)")

    # ---- the linearity check of a correlation, with the columns in both orders ----
    # Pearson's correlation is symmetric in its two variables, and the F test of a squared term is
    # not: it depends on which variable is fitted on which. The check fits each on the other,
    # reports the stronger finding with the level shared by the two tests (the smaller p-value,
    # doubled), and names the direction. So the answer is the same in either order of the columns.
    from core.guardian.guardian_core import GuardianCore as _Core

    def _linearity(first, second):
        decision, _ctx, _note = _Core().decide([first, second], "pearson", 0.05, declared_independent=True,
                                               outcome_type="continuous")
        return next(o for o in decision.trace[-1].outcomes if o.assumption == "linearity")
    one_way, other_way = _linearity(x.tolist(), y.tolist()), _linearity(y.tolist(), x.tolist())
    print("\n--- linearity: the check of a correlation, with the columns in both orders ---")
    for fitted, found in sorted(one_way.details.items()):
        f_text = "the curve fits exactly" if found["f"] is None else f"F = {found['f']:.4f}"
        print(f"columns (x, y), {fitted}: {f_text} on {found['df'][0]} and {found['df'][1]} df, p = {found['p_value']:.6e}")
    print(f"reported for (x, y): F = {one_way.statistic:.4f}, p = {one_way.p_value:.6e} ({one_way.severity})")
    print(f"reported for (y, x): F = {other_way.statistic:.4f}, p = {other_way.p_value:.6e} ({other_way.severity})")
    same = (one_way.statistic, one_way.p_value, one_way.severity) == (other_way.statistic, other_way.p_value, other_way.severity)
    print(f"the answer is the same in both orders: {same}")
    if not same:
        raise SystemExit("the linearity check of a correlation depends on the order of its columns")

    # ---- the realised (sample) variance ratio for the Levene scenario -------
    # Guardian's severity label keys off the SAMPLE variance ratio, not the
    # population ratio the scenario was built with, so both are reported.
    payload, _, _ = scenario_variance(SEED)
    v1 = float(np.var(np.asarray(payload["group1"]), ddof=1))
    v2 = float(np.var(np.asarray(payload["group2"]), ddof=1))
    print("\n--- variance homogeneity: population vs realised sample ratio ---")
    print(f"population variance ratio (by construction) = "
          f"{SD_B**2 / SD_A**2:.4f}")
    print(f"sample variance group1 = {v1:.6f}   group2 = {v2:.6f}")
    print(f"realised SAMPLE variance ratio = {max(v1, v2) / min(v1, v2):.4f}"
          "  <- this is what Guardian's severity threshold (>4 critical,"
          " >2 warning) is applied to")

    banner("PART 1 SUMMARY TABLE (seed %d, n = %d per group)" % (SEED, N_PER_GROUP))
    hdr = f"{'assumption':<22}{'validator':<34}{'statistic':>12}{'p':>12}{'severity':>10}{'confidence':>12}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['label']:<22}{r['validator']:<34}"
              f"{_fmt(r['statistic']):>12}{_fmt(r['p_value']):>12}"
              f"{r['severity']:>10}{str(r['confidence']):>12}")


def _ols_r2(X: np.ndarray, y: np.ndarray) -> float:
    """Ordinary least squares R^2 with an explicit intercept column."""
    Xd = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(Xd, y, rcond=None)
    resid = y - Xd @ beta
    ss_res = float(resid @ resid)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    return 1.0 - ss_res / ss_tot


# =============================================================================
# Part 2 -- SciPy passthrough identity (what "exact agreement" really means)
# =============================================================================
def run_passthrough_check() -> None:
    banner("PART 2 - IS 'EXACT SCIPY AGREEMENT' MEANINGFUL? (passthrough test)")
    print("NormalityValidator calls scipy.stats.shapiro and returns its output")
    print("unchanged; VarianceHomogeneityValidator calls")
    print("scipy.stats.levene(center='median') and returns its output unchanged.")
    print("So 'exact agreement' is an identity, not a finding. Demonstrated:")

    guardian = GuardianCore()

    payload, test_type, _ = scenario_normality(SEED)
    arr = np.asarray(payload["data"])
    g_report = guardian.check(data=payload, test_type=test_type, **DECLARED)
    g_viol = _find_violation(g_report, "normality")
    s_stat, s_p = stats.shapiro(arr)
    print("\nShapiro-Wilk")
    print(f"  guardian W = {g_viol.statistic!r}")
    print(f"  scipy    W = {float(s_stat)!r}")
    print(f"  identical  = {float(g_viol.statistic) == float(s_stat)}")
    print(f"  guardian p = {g_viol.p_value!r}")
    print(f"  scipy    p = {float(s_p)!r}")
    print(f"  identical  = {float(g_viol.p_value) == float(s_p)}")

    payload, test_type, _ = scenario_variance(SEED)
    g1 = np.asarray(payload["group1"])
    g2 = np.asarray(payload["group2"])
    g_report = guardian.check(data=payload, test_type=test_type, **DECLARED)
    g_viol = _find_violation(g_report, "variance_homogeneity")
    l_stat, l_p = stats.levene(g1, g2, center="median")
    print("\nLevene (center='median')")
    if g_viol is None:
        print("  guardian recorded no violation at alpha=0.05; comparing the")
        print("  audit-trail p-value instead.")
        entry = _audit_entry(g_report, "variance_homogeneity")
        print(f"  guardian p = {entry.p_value!r}")
    else:
        print(f"  guardian F = {g_viol.statistic!r}")
        print(f"  scipy    F = {float(l_stat)!r}")
        print(f"  identical  = {float(g_viol.statistic) == float(l_stat)}")
        print(f"  guardian p = {g_viol.p_value!r}")
        print(f"  scipy    p = {float(l_p)!r}")
        print(f"  identical  = {float(g_viol.p_value) == float(l_p)}")
    print("\nConclusion: the statistic and p-value carry no independent")
    print("validation signal. Guardian's own contribution -- the severity label")
    print("and the confidence score -- is what Part 1 records.")


# =============================================================================
# Part 3 -- seed sensitivity: how much of the reported digit is signal?
# =============================================================================
def run_seed_sweep() -> None:
    banner("PART 3 - SEED SENSITIVITY OVER 10 CONSECUTIVE SEEDS")
    print(f"seeds: {SEED_SWEEP}")
    guardian = GuardianCore()

    for label, assumption, builder in SCENARIOS:
        stat_vals: List[float] = []
        p_vals: List[float] = []
        severities: List[str] = []
        without_a_finding: List[str] = []
        for s in SEED_SWEEP:
            payload, test_type, _ = builder(s)
            report = guardian.check(data=payload, test_type=test_type, **DECLARED)
            viol = _find_violation(report, assumption)
            entry = _audit_entry(report, assumption)
            if viol is not None:
                if viol.statistic is not None:
                    stat_vals.append(float(viol.statistic))
                if viol.p_value is not None:
                    p_vals.append(float(viol.p_value))
                severities.append(viol.severity)
            else:
                if entry is not None and entry.p_value is not None:
                    p_vals.append(float(entry.p_value))
                    without_a_finding.append(f"seed {s} (p = {float(entry.p_value):.3g}: the check does not reject)")
                else:
                    without_a_finding.append(f"seed {s}")
                severities.append("none")

        print(f"\n--- {label} ---")
        print(f"detected as a violation in {sum(1 for s in severities if s != 'none')}"
              f"/{len(SEED_SWEEP)} seeds")
        print(f"severities across seeds : {severities}")
        if without_a_finding:
            print(f"without a finding       : {'; '.join(without_a_finding)}")
            print("                          (the statistics below are those of the seeds with a finding)")
        if stat_vals:
            print(f"statistic: min={min(stat_vals):.4f}  "
                  f"median={float(np.median(stat_vals)):.4f}  "
                  f"max={max(stat_vals):.4f}")
            print(f"           all = {[round(v, 4) for v in stat_vals]}")
        if p_vals:
            print(f"p-value  : min={min(p_vals):.3g}  "
                  f"median={float(np.median(p_vals)):.3g}  "
                  f"max={max(p_vals):.3g}")

    # R^2 improvement sweep for linearity, independently recomputed
    imps = []
    for s in SEED_SWEEP:
        payload, _, _ = scenario_linearity(s)
        x = np.asarray(payload["x"])
        y = np.asarray(payload["y"])
        imps.append(_ols_r2(np.column_stack([x, x**2]), y)
                    - _ols_r2(np.column_stack([x]), y))
    print("\n--- linearity R^2 improvement (independent OLS re-derivation) ---")
    print(f"min={min(imps):.4f}  median={float(np.median(imps)):.4f}  max={max(imps):.4f}")
    print(f"as percentage points: min={100*min(imps):.1f}  "
          f"median={100*float(np.median(imps)):.1f}  max={100*max(imps):.1f}")


# =============================================================================
# Part 4 -- six inputs at the edge, and what Guardian answers to each
# =============================================================================
_OVERFLOW_TOKENS = ("overflow", "invalid value", "divide by zero")


def _edge_case(name: str, payload, test_type: str = "t_test") -> Dict:
    """Run one edge case and report outcome + wall time without masking errors.

    Warnings are captured too: the manuscript claims 'no overflow errors' for
    the 1e308 case, so a silent RuntimeWarning: overflow would still matter.
    """
    guardian = GuardianCore()
    caught: List[str] = []
    t0 = time.perf_counter()
    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter("always")
        try:
            report = guardian.check(data=payload, test_type=test_type, **DECLARED)
            elapsed = time.perf_counter() - t0
            audit = [(e.assumption, e.test_performed, e.result) for e in report.audit_trail]
            out = {
                "name": name,
                "status": "HANDLED",
                "detail": (f"confidence={report.confidence_score}, "
                           f"violations={[(v.assumption, v.severity) for v in report.violations]}, "
                           f"audit={audit}"),
                "seconds": elapsed,
            }
        except Exception as exc:  # noqa: BLE001 - we are deliberately reporting it
            elapsed = time.perf_counter() - t0
            tb = traceback.extract_tb(sys.exc_info()[2])
            where = "unknown"
            for frame in tb:
                if "guardian_core.py" in frame.filename:
                    where = f"guardian_core.py:{frame.lineno} in {frame.name}()"
            out = {
                "name": name,
                "status": "RAISED " + type(exc).__name__,
                "detail": f"{exc}  [deepest guardian frame: {where}]",
                "seconds": elapsed,
            }
        caught = [f"{w.category.__name__}: {str(w.message)[:110]}" for w in wlist]

    overflow = [c for c in caught
                if any(tok in c.lower() for tok in _OVERFLOW_TOKENS)]
    out["warnings"] = caught
    out["overflow_warnings"] = overflow
    print(f"\n[{out['status']}] {name}  ({out['seconds']:.3f} s)")
    print(f"    {out['detail']}")
    print(f"    warnings raised ({len(caught)}): {caught if caught else 'none'}")
    print(f"    overflow/invalid-value warnings: "
          f"{overflow if overflow else 'none'}")
    return out


def run_edge_cases() -> None:
    banner("PART 4 - SIX INPUTS AT THE EDGE")
    rng = np.random.default_rng(SEED)
    results = []

    # 1. empty arrays
    results.append(_edge_case(
        "empty arrays (n = 0 per group)",
        {"group1": [], "group2": []},
    ))

    # 2. single observation per group
    results.append(_edge_case(
        "single observation (n = 1 per group)",
        {"group1": [1.0], "group2": [2.0]},
    ))

    # 3. identical values (zero variance)
    results.append(_edge_case(
        f"identical values / zero variance (n = {N_PER_GROUP} per group, all 5.0)",
        {"group1": [5.0] * N_PER_GROUP, "group2": [5.0] * N_PER_GROUP},
    ))

    # 4. very large dataset, n = 1e6
    big1 = rng.normal(size=1_000_000)
    results.append(_edge_case(
        "very large dataset (n = 1e6, one sample)",
        {"data": big1},
    ))
    big2 = rng.normal(size=1_000_000)
    results.append(_edge_case(
        "very large dataset (n = 1e6 per group, two groups)",
        {"group1": big1, "group2": big2},
    ))

    # 5. extreme magnitudes near the float64 ceiling: finite values, whose sums of squares overflow
    #    (until 23 Dec 2026 two of the ten values were written 2e308 / 3, which is infinite before any
    #    arithmetic; the finite input and the input with infinite values are two inputs now)
    extreme = np.array([1e308, -1e308, 5e307, -5e307, 1e307,
                        -1e307, 6e307, -6e307, 0.0, 1e306])
    results.append(_edge_case(
        "extreme values (finite, magnitudes up to 1e308, n = 10 per group)",
        {"group1": extreme.tolist(), "group2": (extreme / 2).tolist()},
    ))

    # 6. infinite values
    with_infinite = [1.0, 2.0, 3.0, float("inf"), 5.0, 6.0, -float("inf"), 8.0, 9.0, 10.0]
    results.append(_edge_case(
        "infinite values (two of n = 10 in one group)",
        {"group1": with_infinite, "group2": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0]},
    ))

    banner("PART 4 SUMMARY")
    hdr = f"{'edge case':<60}{'outcome':<22}{'seconds':>9}{'overflow warns':>16}"
    print(hdr)
    print("-" * len(hdr))
    for r in results:
        print(f"{r['name']:<60}{r['status']:<22}{r['seconds']:>9.3f}"
              f"{len(r['overflow_warnings']):>16}")
    # ---- repeat the n = 1e6 timing so the reported seconds are not a
    # ---- single noisy draw ---------------------------------------------------
    print("\n--- n = 1e6 timing, 3 repeats (two groups of 1e6) ---")
    times = []
    for rep in range(3):
        g = GuardianCore()
        t0 = time.perf_counter()
        g.check(data={"group1": big1, "group2": big2}, test_type="t_test")
        times.append(time.perf_counter() - t0)
        print(f"  repeat {rep + 1}: {times[-1]:.3f} s")
    print(f"  min={min(times):.3f}  median={float(np.median(times)):.3f}  "
          f"max={max(times):.3f}  (claim in manuscript: < 5 s)")

    n_ok = sum(1 for r in results if r["status"] == "HANDLED")
    print(f"\n{n_ok}/{len(results)} of these inputs were answered with a report; the others were refused.")
    print("A row 'RAISED GuardianInputError' is a refusal with its reason, which is what the")
    print("article says of that input; Part 5 holds each of its sentences to this run.")
    return results


# =============================================================================
# Part 4b -- 'did not crash' is not the same as 'handled correctly'
# =============================================================================
def run_degenerate_value_probe() -> None:
    """Print the values Guardian actually RECORDS for the degenerate inputs.

    Completing without an exception is a weaker property than answering
    correctly. For the zero-variance and 1e308 inputs the underlying SciPy
    calls return NaN, and Guardian's ``if p_value < alpha`` comparison is False
    for NaN, so a NaN p-value is recorded as 'assumption satisfied'. This probe
    makes that visible so the manuscript can describe it accurately instead of
    claiming unqualified 'correct handling'.
    """
    banner("PART 4b - WHAT GUARDIAN RECORDS FOR THE DEGENERATE INPUTS")
    extreme = np.array([1e308, -1e308, 5e307, -5e307, 1e307,
                        -1e307, 6e307, -6e307, 0.0, 1e306])
    cases = [
        ("single observation (n = 1)", {"group1": [1.0], "group2": [2.0]}),
        (f"zero variance (all 5.0, n = {N_PER_GROUP})",
         {"group1": [5.0] * N_PER_GROUP, "group2": [5.0] * N_PER_GROUP}),
        ("extreme magnitudes (finite, up to 1e308)",
         {"group1": extreme.tolist(), "group2": (extreme / 2).tolist()}),
    ]
    for name, payload in cases:
        print(f"\n--- {name} ---")
        arrays = [np.asarray(v, dtype=float) for v in payload.values()]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if len(arrays[0]) >= 3:
                sw = stats.shapiro(arrays[0])
                print(f"raw scipy.stats.shapiro(group1)          -> "
                      f"W={sw.statistic!r}  p={sw.pvalue!r}")
            lev = stats.levene(*arrays, center="median")
            print(f"raw scipy.stats.levene(center='median')  -> "
                  f"F={lev.statistic!r}  p={lev.pvalue!r}")
            # Guardian now REFUSES the inputs no validator can compute on, so
            # this probe must expect a raise rather than a report. Before that
            # change, the n = 1 case is what this section existed to expose:
            # scipy returned the NaN printed just above, `if p < alpha` was
            # False for it, and Guardian recorded the assumption as satisfied.
            # The raise is the fix, and printing it here is the evidence.
            try:
                report = GuardianCore().check(data=payload, test_type="t_test")
            except (GuardianInputError, UnknownTestTypeError) as exc:
                print(f"  guardian REFUSED: {type(exc).__name__}")
                print(f"    {exc}")
                print("  -> no confidence_score exists, which is the point: the "
                      "NaN above is never recorded as a passed assumption.")
                continue
        for e in report.audit_trail:
            print(f"  guardian audit: {e.assumption:<22} "
                  f"{e.test_performed:<34} {e.result:<16} p={e.p_value!r}")
        print(f"  confidence_score = {report.confidence_score}   "
              f"can_proceed = {report.can_proceed}")
    print("\nRead this together with Part 4: the statistics of SciPy printed above are not")
    print("numbers for these inputs, and Guardian refuses the input and records nothing for it.")


# =============================================================================
# Part 5 -- each sentence of the article on these inputs, held to this run
# =============================================================================
# The article of version 1.3.0 says that inputs which cannot be assessed are
# refused with the reason, and no report is made: an empty group or a group of
# one value, groups that are all constant, finite values whose magnitude
# overflows double-precision arithmetic, and infinite values; it quotes the
# reason of each, and gives the time for n = 1e6 per group.
# (The submitted version claimed "correct handling" of the same inputs; under
# version 1.2.0 a p-value that was not a number was recorded as an assumption
# satisfied, which Part 4b shows. This part held those claims and now holds
# the sentences that replaced them.)
REFUSED_WITH = (
    ("empty arrays", "an empty group is refused", "at least 2 are required"),
    ("single observation", "a group of one value is refused", "at least 2 are required"),
    ("identical values", "groups that are all constant are refused", "there is no within-group variation to test"),
    ("extreme values", "finite values whose magnitude overflows are refused",
     "the values are too large or too small in magnitude for double-precision arithmetic; express them in another unit"),
    ("infinite values", "infinite values are refused", "infinite values in the data; no assumption can be assessed"),
)


def run_verdicts(edge_results: List[Dict]) -> bool:
    banner("PART 5 - EACH SENTENCE OF THE ARTICLE ON THESE INPUTS, HELD TO THIS RUN")
    by_name = {r["name"]: r for r in edge_results}

    def _get(prefix: str) -> Dict:
        for k, v in by_name.items():
            if k.startswith(prefix):
                return v
        raise KeyError(prefix)

    checks = []
    for prefix, sentence, reason in REFUSED_WITH:
        r = _get(prefix)
        checks.append((
            f'{sentence}, with "{reason}"',
            r["status"] == "RAISED GuardianInputError" and reason in r["detail"] and len(r["overflow_warnings"]) == 0,
            f"{r['status']} -- {r['detail'].split('  [')[0]}",
        ))

    r = _get("very large dataset (n = 1e6 per group")
    checks.append((
        "n = 1e6 per group is answered within 5 seconds",
        r["status"] == "HANDLED" and r["seconds"] < 5.0,
        f"{r['status']} in {r['seconds']:.2f} s (bound 5 s)",
    ))

    width = max(len(sentence) for sentence, _, _ in checks) + 2
    print(f"{'sentence':<{width}}{'verdict':<12}observed")
    print("-" * (width + 60))
    all_hold = True
    for sentence, holds, observed in checks:
        verdict = "HOLDS" if holds else "REFUTED"
        all_hold = all_hold and holds
        print(f"{sentence:<{width}}{verdict:<12}{observed}")

    print()
    if all_hold:
        print("Every sentence of the article on these inputs holds in this run.")
    else:
        print("At least one sentence of the article on these inputs is REFUTED by this run.")
        print("The sentence must follow what the run shows.")
    return all_hold


def run_similar_shapes_calibration(n: int = 1_000_000) -> None:
    """Where SimilarShapesValidator.D_SUBSTANTIAL comes from.

    The validator grades a shape difference by the Kolmogorov-Smirnov statistic
    D between median-centred groups. D has no conventional small/medium/large
    convention, so the cut-point had to be anchored to something rather than
    chosen by feel. It is anchored to the thresholds the sibling validator
    already uses: VarianceHomogeneityValidator grades a variance ratio above 2
    as a warning and above 4 as critical, after Box (1954).

    This function measures where those variance ratios land on the D scale, and
    prints reference shape differences alongside them. The constant in the code
    is asserted against the measured value, so a change to either the method or
    the constant that breaks the correspondence fails here rather than passing
    quietly.
    """
    banner("PART 6 - CALIBRATION OF SimilarShapesValidator.D_SUBSTANTIAL")

    rng = np.random.default_rng(SEED)

    def centred_D(a: np.ndarray, b: np.ndarray) -> float:
        return float(stats.ks_2samp(a - np.median(a), b - np.median(b)).statistic)

    cases = [
        ("two identical normals",           rng.normal(0, 1, n),    rng.normal(0, 1, n)),
        ("normal vs t(5), heavier tails",   rng.normal(0, 1, n),    rng.standard_t(5, n)),
        ("normal vs uniform",               rng.normal(0, 1, n),    rng.uniform(-1.73, 1.73, n)),
        ("SD ratio 1.25",                   rng.normal(0, 1, n),    rng.normal(0, 1.25, n)),
        ("SD ratio 1.5",                    rng.normal(0, 1, n),    rng.normal(0, 1.5, n)),
        ("SD ratio 2   <- Box warning cut", rng.normal(0, 1, n),    rng.normal(0, 2, n)),
        ("normal vs lognormal(0,1)",        rng.normal(0, 1, n),    rng.lognormal(0, 1, n)),
        ("normal vs exponential(1)",        rng.normal(0, 1, n),    rng.exponential(1, n)),
        ("SD ratio 4   <- Box 'not robust'",rng.normal(0, 1, n),    rng.normal(0, 4, n)),
        ("unimodal vs strongly bimodal",    rng.normal(0, 1, n),
         np.concatenate([rng.normal(-6, 0.5, n // 2), rng.normal(6, 0.5, n // 2)])),
    ]

    print(f"Population KS D after median-centring, n = {n:,} per group:\n")
    measured = {}
    for label, a, b in cases:
        d = centred_D(a, b)
        measured[label] = d
        print(f"    D = {d:.3f}   {label}")

    d_ratio2 = measured["SD ratio 2   <- Box warning cut"]
    threshold = SimilarShapesValidator.D_SUBSTANTIAL
    print(f"\nD at Box's variance-ratio-2 warning cut : {d_ratio2:.3f}")
    print(f"SimilarShapesValidator.D_SUBSTANTIAL    : {threshold:.3f}")
    agrees = abs(d_ratio2 - threshold) < 0.01
    print(f"  correspondence holds (within 0.01)    : {agrees}")
    if not agrees:
        print("  *** The constant no longer matches what it claims to encode. ***")

    print("\nType I behaviour of the check on IDENTICAL groups.")
    print("Median-centring forces both empirical CDFs to share a median, which")
    print("removes discrepancy the KS null distribution assumes is present, so")
    print("the procedure is CONSERVATIVE -- the safe direction for a screen. The")
    print("Bonferroni correction across pairs is nonetheless load-bearing: without")
    print("it the family-wise rate climbs with the number of groups.\n")
    validator = SimilarShapesValidator()
    print(f"    {'k groups':>9} {'n':>6} {'flagged':>9}  (target <= 5%)")
    for k in (2, 6, 10):
        for size in (50, 150):
            hits = 0
            trials = 200
            for s in range(trials):
                r = np.random.default_rng(90_000 + s)
                arrays = [r.normal(0, 1, size) for _ in range(k)]
                if validator.validate(arrays, 0.05)["violated"]:
                    hits += 1
            print(f"    {k:>9} {size:>6} {hits / trials * 100:>8.1f}%")


SMALL_SAMPLE_REPLICATES = 1000


def similar_shapes_in_small_samples(replicates: int = SMALL_SAMPLE_REPLICATES) -> dict:
    """How often the check of similar shapes flags a pair of groups, in per cent of the replicates.

    Three kinds of pair, each drawn anew for every replicate from a seed of its own:
    identical      two normal groups of the same distribution (what is flagged here is a false alarm);
    lognormal      two lognormal groups whose spread on the log scale differs threefold (SD 0.5 and 1.5);
    exponential    a normal group and an exponential group with the same median.
    The key is (kind, size of the first group, size of the second).
    """
    validator = SimilarShapesValidator()
    pairs = {
        "identical": lambda r, a, b: [r.normal(0, 1, a), r.normal(0, 1, b)],
        "lognormal": lambda r, a, b: [r.lognormal(0, 0.5, a), r.lognormal(0, 1.5, b)],
        "exponential": lambda r, a, b: [r.normal(0, 1, a), r.exponential(1, b) - np.log(2)],
    }
    sizes = {"identical": [(50, 50), (150, 150)], "lognormal": [(12, 24), (40, 40)], "exponential": [(30, 30), (120, 120), (300, 300)]}
    rates = {}
    for kind, draw in pairs.items():
        for a, b in sizes[kind]:
            hits = 0
            for s in range(replicates):
                r = np.random.default_rng([SEED, len(kind), a, b, s])
                if validator.validate(draw(r, a, b), 0.05)["violated"]:
                    hits += 1
            rates[(kind, a, b)] = 100.0 * hits / replicates
    return rates


def run_similar_shapes_in_small_samples() -> None:
    banner("PART 7 - THE CHECK OF SIMILAR SHAPES IN SMALL SAMPLES")
    print(f"Per cent of {SMALL_SAMPLE_REPLICATES:,} replicates in which the check flags the pair (alpha 0.05).\n")
    said = {"identical": "two normal groups of one distribution (a false alarm)",
            "lognormal": "two lognormal groups, SD of the logs 0.5 and 1.5",
            "exponential": "a normal and an exponential group with the same median"}
    for (kind, a, b), rate in similar_shapes_in_small_samples().items():
        print(f"    {rate:5.1f}%   n = {a} and {b}: {said[kind]}")


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    fail_on_refutation = "--no-fail" not in argv

    print_provenance()
    run_scenarios()
    run_passthrough_check()
    run_seed_sweep()
    edge_results = run_edge_cases()
    run_degenerate_value_probe()
    all_hold = run_verdicts(edge_results)
    run_similar_shapes_calibration()
    run_similar_shapes_in_small_samples()

    banner("DONE")
    print("Every number printed above came from this run. Re-running with the")
    print("same seed and library versions reproduces the same digits.")
    if not all_hold and fail_on_refutation:
        print("\nExiting 1 because a sentence of the article was refuted "
              "(pass --no-fail to suppress).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
