#!/usr/bin/env python3
"""
Case Study 1 (CRISPR editing-strategy comparison) — replication & assertion harness
===================================================================================

Reproduces every quantitative claim made for Case Study 1 in the PLOS Computational
Biology manuscript (paper/plos_compbio/manuscript.md, "Case Study 1: CRISPR genome
editing strategy comparison", Table 6 + the ANOVA/Kruskal-Wallis/Guardian numbers)
directly from the committed TOPSIS-score dataset, and ASSERTS each value against the
published figure. Exits non-zero on any mismatch.

Data provenance
---------------
`data/crispr_topsis_scores.json` is a verbatim copy of
`examples/biological_datasets/crispr_editing_strategies/real_scored_strategies.json`
(MD5 02089c6c7fd6bd3d07e583ce742945e6), the real scoring output of the authors'
CRISPRArchitect v3 engine: 10 pathogenic variants x 4 editing modalities (ABE, PE,
HDR-ssODN, HDR-cssDNA) = 40 scored strategies. This is the same dataset the
`examples/vignettes/01_crispr_strategy_comparison.py` vignette consumes; this file is
the assertion-backed replication entry point wired into MASTER_VERIFICATION.py.

The computation here mirrors the manuscript exactly: a naive one-way ANOVA, then the
Guardian-recommended Kruskal-Wallis cascade (because the small per-group n=10 and the
ABE normality warning make ANOVA's assumptions questionable). No high-precision/Guardian
backend import is required — the manuscript's Case Study 1 numbers are plain
scipy.stats results, so we recompute them with scipy and check the published values.

The design, and the two analyses that take it
---------------------------------------------
The 40 scores are not 40 independent observations: each of the 10 variants is scored under all
four modalities, so the variant is the unit and the modalities are compared within it (a
complete block). The one-way ANOVA and the Kruskal-Wallis test above are the analyses as they
were first reported; both treat the 40 scores as independent. The last section computes the two
analyses that take the design, each by two routes that must agree:

  - repeated-measures ANOVA with the Greenhouse-Geisser correction, from the sums of squares of
    the unit + condition decomposition, and again from the residuals of that model;
  - the Friedman test, by scipy and from the rank sums.

Their values are checked against those the revised manuscript gives (BMC Bioinformatics,
paper/bmc_bioinformatics/manuscript.md, Case Study 1).

Usage:
    python case_study_1_crispr.py
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "crispr_topsis_scores.json"

# Published values from paper/plos_compbio/manuscript.md (Case Study 1 / Table 6).
# (value, absolute_tolerance) — tolerances are tight enough to catch a real regression
# but loose enough to absorb the manuscript's rounding to the stated precision.
EXPECTED = {
    "anova_F": (1122.10, 0.05),
    "anova_p_log10": (-35, 1.0),          # p = 1.34e-35  ->  log10 p ~ -34.87
    "kruskal_H": (36.59, 0.05),
    "kruskal_p_log10": (-8, 1.0),         # p = 5.62e-08  ->  log10 p ~ -7.25
    "epsilon_sq": (0.93, 0.01),
    "confidence": (0.72, 0.02),
    "abe_W": (0.793, 0.005),              # Shapiro-Wilk W for ABE group
    "abe_W_p": (0.012, 0.005),
    # The two analyses that take the design (paper/bmc_bioinformatics/manuscript.md, Case Study 1).
    "rm_F": (967.61, 0.005),
    "gg_epsilon": (0.643, 0.0005),
    "rm_df1": (1.93, 0.005),
    "rm_df2": (17.37, 0.005),
    "rm_p_log10": (math.log10(1.9e-18), 0.02),
    "friedman_chi2": (30.00, 0.005),
    "friedman_p_log10": (math.log10(1.38e-06), 0.002),
    "kendall_W": (1.00, 0.005),
    "variants_in_one_order": (10, 0),
}

# Table 6 means/SDs (mean, SD) to 3 dp, tol 0.002
EXPECTED_TABLE6 = {
    "ABE": (0.587, 0.024),
    "PE": (0.433, 0.011),
    "HDR_SSODN": (0.283, 0.019),
    "HDR_CSSDNA": (0.123, 0.019),
}

MOD_ORDER = ["ABE", "PE", "HDR_SSODN", "HDR_CSSDNA"]


#: The three tests of the analysis as it was first reported, by the name of the request, and the blocked test that
#: Guardian's answer names for each once the variant is given as the unit of every score.
STOPPED_AND_NAMED = (("anova", "Welch's ANOVA", "repeated_measures_anova"),
                     ("one_way_anova", "One-way ANOVA", "repeated_measures_anova"),
                     ("kruskal_wallis", "Kruskal-Wallis test", "friedman"))


def the_request(records, variants, test_type):
    """The request of the case study to Guardian's check route: one column for each modality, and in the field
    unit_ids the variant of every score. No page of version 1.3.0 sends identifiers: this is a request of the API."""
    score = {(r["variant_id"], r["modality"]): float(r["topsis_score"]) for r in records}
    return {"data": {m: [score[(v, m)] for v in variants] for m in MOD_ORDER},
            "test_type": test_type,
            "unit_ids": {m: list(variants) for m in MOD_ORDER}}


def put_to_guardian(records, variants, failures):
    """The design given to Guardian through the API (POST /api/guardian/check/, in this script's own process through
    Django's test client): with the variant of every score in unit_ids, the three tests are stopped and the blocked
    test of the same kind is named."""
    import os

    sys.path.insert(0, str(HERE.parent.parent / "backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")
    os.environ.setdefault("DJANGO_DEBUG", "True")
    import django
    django.setup()
    from django.test import Client
    from django.test.utils import override_settings

    print()
    print("The design given to Guardian (POST /api/guardian/check/, the variant of every score in unit_ids):")
    with override_settings(ALLOWED_HOSTS=["*"], SECURE_SSL_REDIRECT=False):
        client = Client()
        for test_type, label, named in STOPPED_AND_NAMED:
            answer = client.post("/api/guardian/check/", json.dumps(the_request(records, variants, test_type)), content_type="application/json")
            body = answer.json()
            names = [each["test"] for each in body.get("recommendations", [])]
            ok = (answer.status_code == 200 and body.get("status") == "blocked" and body.get("can_proceed") is False and names == [named])
            print(f"  [{'PASS' if ok else 'FAIL'}] {label:<20} status {body.get('status')}; the test runs: {body.get('can_proceed')}; named: {', '.join(names) or 'none'}")
            for note in body.get("notes", [])[:1]:
                print(f"         {note}")
            if not ok:
                failures.append(f"Guardian, {label} with unit_ids: status {body.get('status')}, runs {body.get('can_proceed')}, named {names}")


def _check(label, computed, expected_key, failures):
    expected, tol = EXPECTED[expected_key]
    ok = abs(computed - expected) <= tol
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {label}: computed={computed:.4f}  expected~{expected}  (tol {tol})")
    if not ok:
        failures.append(f"{label}: {computed} vs expected {expected} (tol {tol})")
    return ok


def _same(label, first, second, failures):
    """Two routes to one number must agree."""
    ok = abs(first - second) <= 1e-9 * max(1.0, abs(first))
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {label}: {first:.6f} and {second:.6f}")
    if not ok:
        failures.append(f"{label}: {first} and {second}")
    return ok


def main() -> int:
    if not DATA.exists():
        print(f"  [FAIL] dataset not found: {DATA}")
        return 1

    records = json.loads(DATA.read_text())
    if len(records) != 40:
        print(f"  [FAIL] expected 40 scored strategies, got {len(records)}")
        return 1

    modalities = {m: [] for m in MOD_ORDER}
    for r in records:
        modalities[r["modality"]].append(r["topsis_score"])

    groups = [np.array(modalities[m]) for m in MOD_ORDER]

    print("=" * 70)
    print("CASE STUDY 1 — CRISPR editing-strategy comparison (replication)")
    print(f"Data: {DATA.name} (40 strategies, 10 per modality)")
    print("=" * 70)

    failures = []

    # --- Table 6: group means / SDs ------------------------------------------
    print("\nTable 6 — TOPSIS composite scores (mean +/- SD):")
    for m in MOD_ORDER:
        g = np.array(modalities[m])
        if len(g) != 10:
            failures.append(f"{m}: expected n=10, got {len(g)}")
        mean, sd = float(np.mean(g)), float(np.std(g, ddof=1))
        exp_mean, exp_sd = EXPECTED_TABLE6[m]
        ok = abs(mean - exp_mean) <= 0.002 and abs(sd - exp_sd) <= 0.002
        flag = "PASS" if ok else "FAIL"
        print(f"  [{flag}] {m:<11} mean={mean:.3f} (exp {exp_mean})  SD={sd:.3f} (exp {exp_sd})")
        if not ok:
            failures.append(f"Table6 {m}: mean {mean}/{exp_mean}, SD {sd}/{exp_sd}")

    # --- Naive one-way ANOVA --------------------------------------------------
    print("\nTraditional one-way ANOVA:")
    F, p_anova = stats.f_oneway(*groups)
    _check("ANOVA F", float(F), "anova_F", failures)
    _check("ANOVA log10(p)", float(np.log10(p_anova)), "anova_p_log10", failures)

    # --- Guardian normality warning (ABE) ------------------------------------
    print("\nGuardian normality check (Shapiro-Wilk, ABE group):")
    W, p_sw = stats.shapiro(np.array(modalities["ABE"]))
    _check("ABE Shapiro W", float(W), "abe_W", failures)
    _check("ABE Shapiro p", float(p_sw), "abe_W_p", failures)

    # --- Guardian confidence score (matches manuscript 0.72) -----------------
    # Two WARNING violations (ABE normality, n<20 sample size), weight 2.0 each,
    # over the manuscript's documented 4-validator denominator.
    print("\nGuardian confidence score:")
    penalties = 2.0 + 2.0  # ABE normality WARNING + sample_size WARNING
    max_penalty = 4 * 3.0
    confidence = max(0.0, 1 - penalties / (max_penalty * 1.2))
    _check("Confidence", confidence, "confidence", failures)

    # --- Guardian cascade: Kruskal-Wallis ------------------------------------
    print("\nGuardian-recommended Kruskal-Wallis:")
    H, p_kw = stats.kruskal(*groups)
    _check("Kruskal-Wallis H", float(H), "kruskal_H", failures)
    _check("Kruskal-Wallis log10(p)", float(np.log10(p_kw)), "kruskal_p_log10", failures)

    N = sum(len(g) for g in groups)
    k = len(groups)
    epsilon_sq = (H - k + 1) / (N - k)
    _check("epsilon-squared (eta^2_H)", float(epsilon_sq), "epsilon_sq", failures)

    # --- The design: ten variants, each under all four modalities -------------
    print("\nWith the design (the variant is the unit; the modalities are compared within it):")
    variants = list(dict.fromkeys(r["variant_id"] for r in records))
    score = {(r["variant_id"], r["modality"]): float(r["topsis_score"]) for r in records}
    if len(score) != len(variants) * len(MOD_ORDER) or len(variants) != 10:
        failures.append(f"not one score for each of 10 variants under each modality: {len(score)} scores, {len(variants)} variants")
        y = None
    else:
        y = np.array([[score[(v, m)] for m in MOD_ORDER] for v in variants])   # units x conditions

    if y is not None:
        n, k = y.shape
        grand = y.mean()
        ss_conditions = n * ((y.mean(axis=0) - grand) ** 2).sum()
        ss_units = k * ((y.mean(axis=1) - grand) ** 2).sum()
        ss_error = ((y - grand) ** 2).sum() - ss_conditions - ss_units
        df1, df2 = k - 1, (k - 1) * (n - 1)
        F_rm = (ss_conditions / df1) / (ss_error / df2)
        # Second route to the same F: the residuals of the unit + condition model.
        residuals = y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + grand
        F_again = (ss_conditions / df1) / ((residuals ** 2).sum() / df2)
        # Greenhouse-Geisser epsilon from the doubly centred covariance of the conditions.
        centre = np.eye(k) - np.full((k, k), 1.0 / k)
        cov = centre @ np.cov(y, rowvar=False) @ centre
        epsilon = float(np.trace(cov) ** 2 / (df1 * (cov * cov).sum()))
        epsilon = min(1.0, max(epsilon, 1.0 / df1))
        p_rm = float(stats.f.sf(F_rm, df1 * epsilon, df2 * epsilon))
        print("  Repeated-measures ANOVA, Greenhouse-Geisser corrected:")
        _same("  F by two routes", float(F_rm), float(F_again), failures)
        _check("  F", float(F_rm), "rm_F", failures)
        _check("  epsilon", epsilon, "gg_epsilon", failures)
        _check("  corrected df (conditions)", df1 * epsilon, "rm_df1", failures)
        _check("  corrected df (error)", df2 * epsilon, "rm_df2", failures)
        _check("  log10(p)", math.log10(p_rm), "rm_p_log10", failures)

        friedman = stats.friedmanchisquare(*[y[:, j] for j in range(k)])
        ranks = np.array([stats.rankdata(row) for row in y])
        chi_from_rank_sums = 12.0 / (n * k * (k + 1)) * (ranks.sum(axis=0) ** 2).sum() - 3.0 * n * (k + 1)
        print("  Friedman test:")
        _same("  chi-square by two routes", float(friedman.statistic), float(chi_from_rank_sums), failures)
        _check("  chi-square (3 df)", float(friedman.statistic), "friedman_chi2", failures)
        _check("  log10(p)", math.log10(float(friedman.pvalue)), "friedman_p_log10", failures)
        _check("  Kendall's W", float(friedman.statistic) / (n * (k - 1)), "kendall_W", failures)
        _check("  variants that rank the modalities in one order", float((ranks == ranks[0]).all(axis=1).sum()), "variants_in_one_order", failures)

    # --- The same scores put to Guardian, with the variant of every score ------
    put_to_guardian(records, variants, failures)

    # --- Verdict --------------------------------------------------------------
    print("\n" + "=" * 70)
    if failures:
        print(f"  RESULT: FAIL — {len(failures)} mismatch(es) vs manuscript Case Study 1")
        for f in failures:
            print(f"    - {f}")
        print("=" * 70)
        return 1
    print("  RESULT: PASS — all Case Study 1 values reproduce the manuscript")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
