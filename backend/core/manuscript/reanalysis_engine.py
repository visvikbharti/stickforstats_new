"""
T13-ENGINE — verify one claim by re-running the authors' test on linked raw data.
==================================================================================

Created: 2026-06-24 IST
Plan:    docs/MANUSCRIPT_MODULE_PLAN_2026-06-24.md  (A4 the headline capability)
TODO:    docs/MANUSCRIPT_MODULE_TODO_2026-06-24.md  (T13-ENGINE; +T14 gate; deps T02,T12)

Turns the T05 proof into the real adapter using the T02 contract. Given a
ClaimVerificationRequest (claim + resolved ClaimDataSpec from A3 linking), it:
  1. gates unreliable extractions  -> UNVERIFIABLE_EXTRACTION
  2. resolves the cascade test (T12); no executor / no data -> INSUFFICIENT_DATA
  3. re-runs the AUTHORS' test via execute_with_cascade(max_cascades=0)  (no substitution)
  4. reads the Guardian assumption report SEPARATELY, with the T14 independence-gate
     (the lag-1 autocorr check false-flags cross-sectional / row-shuffled data, so its
     'independence' violations are ignored unless the data are marked sequential)
  5. compares recomputed vs claimed (T15, rounding-aware) and assigns the §2 verdict (T19)

WHICH T-TEST. The words of the sentence decide it (the extractor reads them). A t statistic whose
sentence does not say is not given a test from the look of its degrees of freedom: every t-test
that the printed degrees of freedom allow on the linked data is recomputed, and the one that
reproduces the statistic is named. When more than one reproduces it, or none, the test is "not
determined": the claim is judged by its number alone and gets no verdict on assumptions.

cascade_engine is imported lazily so the pure decision/resolver paths unit-test without scipy.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Optional

from .extraction_quality import is_claim_extraction_reliable
from .test_resolver import resolve_test
from .verdict_decision import assign_verdict, statistic_matches
from .verdicts import ClaimVerdict, ClaimVerificationRequest, Verdict
from .why_not import ANALYSIS_NOT_SUPPORTED, NO_DATA_MATCHED, PROCESSING_FAILED

# statistics whose sign depends on an arbitrary group ordering -> compare magnitude
_SYMMETRIC_TESTS = frozenset({"independent_t", "welch_t", "paired_t", "one_sample_t",
                              "mann_whitney_u", "wilcoxon_signed_rank"})

# what a note calls each t-test of two groups
_T_TEST_LABELS = {"independent_t": "Student's t-test", "welch_t": "Welch's t-test", "paired_t": "the paired t-test"}
#: `test_determined_by` of a t statistic: its sentence names the test; no such word and one t-test
#: reproduces the statistic; no such word and more than one reproduces it, or none.
BY_WORDS, BY_REPRODUCTION, NOT_DETERMINED = "words", "reproduction", "not determined"

_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from core.services.cascade_engine import AutonomousCascadeEngine  # lazy (scipy)
        _ENGINE = AutonomousCascadeEngine()
    return _ENGINE


def _claims_a_matched_design(intended: str, data) -> bool:
    """True when the claimed test is a paired or blocked one and the data have two or more
    columns: then the claim itself declares the rows matched."""
    from core.guardian import procedures

    try:
        spec = procedures.REGISTRY[procedures.resolve(intended)]
    except KeyError:
        return False
    columns = len(data) if isinstance(data, (dict, list, tuple)) else 1
    return spec.family in procedures.MATCHED_FAMILIES and columns >= 2


def _critical_after_independence_gate(guardian_report, rows_sequential: bool):
    """Critical assumption violations, dropping spurious 'independence' (lag-1 autocorr) on
    non-sequential data (T14). Returns the filtered list of violation dicts."""
    viols = (guardian_report or {}).get("violations", [])
    crit = [v for v in viols if v.get("severity") == "critical"]
    if not rows_sequential:
        crit = [v for v in crit if "independ" not in (v.get("assumption", "").lower())]
    return crit


def verify_claim(request: ClaimVerificationRequest) -> ClaimVerdict:
    claim = request.claim
    cid = getattr(claim, "claim_id", "")
    spec = request.data_spec
    prov = {
        "section": getattr(claim, "location", None),
        "position": getattr(claim, "position", None),
        # cross-reference provenance (Phase 0/1/3): home file + the references the claim cites and
        # which one directed the link. Prefer the artifact-resolved reference (set on the claim);
        # fall back to the reference the data linker used to SELECT the file (set on the spec).
        "source_file": getattr(claim, "source_file", None),
        "cited_references": list(getattr(claim, "cited_references", []) or []),
        "resolved_reference": (getattr(claim, "resolved_reference", "")
                               or (getattr(spec, "resolved_reference", None) if spec else None)
                               or None),
        "resolution_confidence": getattr(claim, "resolution_confidence", None),
        "extraction_method": getattr(claim, "extraction_method", "text") or "text",
    }
    base = {
        "claim_id": cid,
        "claimed_statistic": getattr(claim, "statistic_value", None),
        "claimed_p_value": getattr(claim, "p_value", None),
        "claimed_effect_size": getattr(claim, "effect_size_value", None),
        "data_available": request.data_available(),
        "linked_dataset_id": spec.linked_dataset_id if spec else None,
        "link_method": getattr(spec, "link_method", None) if spec else None,
        **prov,
    }

    # 1. extraction reliability gate
    if not is_claim_extraction_reliable(claim):
        return ClaimVerdict.unverifiable_extraction(cid, "claim not reliably extracted", **prov)

    # 2. resolve test + data availability
    tr = resolve_test(claim)
    if not tr.resolved or not request.data_available():
        v = assign_verdict(extraction_reliable=True, test_resolved=tr.resolved,
                           data_available=request.data_available(), executed_ok=False,
                           assumptions_ok=None, statistic_match=None)
        note = tr.reason if not tr.resolved else "no linked dataset for this claim"
        # A t statistic whose sentence does not say which t-test it is has no test to name here:
        # none was recomputed, so none reproduced it.
        return ClaimVerdict(verdict=v, recomputed_test=None if tr.candidates else tr.intended_test,
                            not_computed=NO_DATA_MATCHED if tr.supported else ANALYSIS_NOT_SUPPORTED,
                            test_determined_by=_how_the_words_tell(claim, tr), notes=[note], **base)

    # 2b. a t statistic whose sentence does not say which t-test it is
    if tr.candidates:
        return _the_t_test_that_reproduces(claim, tr, spec, request, base)

    # 3. re-run the AUTHORS' test (no auto-substitution)
    intended = spec.intended_test or tr.intended_test
    try:
        # The design is the authors' statement: a claim that reports a paired or blocked test
        # declares its rows matched. Nothing else is declared on their behalf, and the decision
        # records where the declaration came from: read from the reported test, not declared to
        # this platform and not verified.
        res = _engine().execute_with_cascade(spec.as_engine_data(), intended,
                                             alpha=request.alpha, max_cascades=0,
                                             matched=_claims_a_matched_design(intended, spec.as_engine_data()),
                                             matched_source="reported_test",
                                             sequential=spec.rows_sequential)
    except Exception as exc:  # degenerate input must surface, never silently pass
        return ClaimVerdict(verdict=Verdict.INSUFFICIENT_DATA, recomputed_test=intended, not_computed=PROCESSING_FAILED,
                            test_failed=True, test_failure_reason=f"engine error: {str(exc)[:140]}", **base)
    if res.result is None:
        # The request was stopped before the test ran; the decision says why.
        notes = (res.guardian_report or {}).get("notes") or []
        reason = f"test not run: {notes[0][:160]}" if notes else "engine returned no result"
        return ClaimVerdict(verdict=Verdict.INSUFFICIENT_DATA, recomputed_test=intended, not_computed=PROCESSING_FAILED,
                            test_failed=True, test_failure_reason=reason, **base)

    return _judged(claim, tr, intended, res, spec, base, test_determined_by=_how_the_words_tell(claim, tr))


def _how_the_words_tell(claim, tr) -> Optional[str]:
    """For a t statistic: "words" when its sentence names the t-test, "not determined" when it does
    not (until a test that reproduces the statistic is found). Nothing for every other claim."""
    if getattr(claim, "claim_type", "") != "t_statistic" or not tr.resolved:
        return None
    return NOT_DETERMINED if tr.candidates else BY_WORDS


def _judged(claim, tr, intended, res, spec, base, *, test_determined_by=None, said_first=()) -> ClaimVerdict:
    """The verdict of a claim whose test ran: its assumptions, its number, and what is noted."""
    tres = res.result
    # 4. assumptions, with the T14 independence-gate
    # the engine has read `rows_sequential` as True or False by now, and refused anything else
    crit = _critical_after_independence_gate(res.guardian_report, bool(spec.rows_sequential))
    assumptions_ok = (len(crit) == 0)

    # 5. compare recomputed vs claimed (T15); sign-insensitive for order-dependent statistics
    smatch = statistic_matches(getattr(claim, "statistic_value", None), float(tres.statistic),
                               getattr(claim, "statistic_raw", None),
                               symmetric=(intended in _SYMMETRIC_TESTS))

    # 6. assign verdict (T19)
    verdict = assign_verdict(extraction_reliable=True, test_resolved=True, data_available=True,
                             executed_ok=True, assumptions_ok=assumptions_ok, statistic_match=smatch)

    notes = list(said_first)
    if tr.ambiguous and not tr.candidates:
        notes.append(f"test design inferred: {tr.reason}")
    # What was taken as declared about the design, and on what basis. A reported paired or
    # blocked test is the authors' statement that the rows are matched: it was read from the
    # reported test, not declared to this platform and not verified.
    for said in (res.guardian_report or {}).get("design") or []:
        if said.get("basis"):
            notes.append(f"design, {said['assumption'].replace('_', ' ')}: {said['basis']}")
    if verdict == Verdict.ASSUMPTION_VIOLATED and smatch:
        notes.append("note: the reported value reproduces, but the used test's assumptions fail "
                     "-> ASSUMPTION_VIOLATED takes precedence (an appropriate test should be used)")

    return ClaimVerdict(
        verdict=verdict,
        recomputed_test=res.final_test,
        recomputed_statistic=float(tres.statistic),
        recomputed_p_value=float(tres.p_value),
        recomputed_effect_size=tres.effect_size,
        recomputed_effect_name=tres.effect_size_name,
        statistic_match=smatch,
        deltas={"claimed": getattr(claim, "statistic_value", None), "recomputed": float(tres.statistic)},
        assumptions_checked=res.guardian_report is not None,
        assumptions_satisfied=assumptions_ok,
        assumption_violations=[v.get("message", "") for v in crit],
        uncalibrated_engine_confidence=res.confidence_score,
        test_determined_by=test_determined_by,
        notes=notes,
        **base,
    )


def _run(spec, test: str, request, groups=None):
    """The engine's answer for one test on the linked data (or on `groups` in their place)."""
    data = (spec if groups is None else dataclasses.replace(spec, groups=groups)).as_engine_data()
    return _engine().execute_with_cascade(data, test, alpha=request.alpha, max_cascades=0,
                                          matched=_claims_a_matched_design(test, data),
                                          matched_source="reported_test", sequential=spec.rows_sequential)


def _degrees_of_freedom(spec) -> dict:
    """The degrees of freedom that each t-test of two groups has on the linked data. Not a number
    where the test is not defined: Welch's when neither group varies, the paired test when the two
    levels do not have the same number of rows."""
    import numpy as np

    from core.services.cascade_engine import welch_degrees_of_freedom

    first, second = (np.asarray(group, dtype=float) for group in spec.groups)
    pairs = spec.paired_groups
    return {
        "independent_t": float(first.size + second.size - 2),
        "welch_t": welch_degrees_of_freedom(first, second) if min(first.size, second.size) >= 2 else float("nan"),
        "paired_t": float(len(pairs[0]) - 1) if pairs and len(pairs[0]) >= 2 else float("nan"),
    }


def _the_t_test_that_reproduces(claim, tr, spec, request, base) -> ClaimVerdict:
    """A t statistic whose sentence does not say which t-test it is.

    Every t-test that the printed degrees of freedom allow is recomputed. Exactly one reproduces the
    statistic: it is named, and the claim is judged as that test. More than one, or none: the test is
    not determined, the claim is judged by its number alone, and nothing is said of assumptions. No
    t-test has the printed degrees of freedom on these data: the data do not fit the claim.
    """
    if not spec.groups or len(spec.groups) != 2:
        return ClaimVerdict(verdict=Verdict.INSUFFICIENT_DATA, test_failed=True, test_determined_by=NOT_DETERMINED,
                            not_computed=NO_DATA_MATCHED, test_failure_reason="a t-test of two groups needs two groups of values", **base)
    printed = getattr(claim, "df_printed", None) or (str(claim.df[0]) if getattr(claim, "df", None) else None)
    on_the_data = _degrees_of_freedom(spec)
    if printed is None:
        # "t = -2.10" without degrees of freedom beside it: every t-test that is defined on the data
        allowed = [test for test in tr.candidates if not math.isnan(on_the_data[test])]
    else:
        # as a paper prints them: 16.42 allows 16.4154; 16 allows it too; 18 does not
        half_a_digit = 0.5 * 10.0 ** -(len(printed.split(".")[1]) if "." in printed else 0)
        allowed = [test for test in tr.candidates
                   if not math.isnan(on_the_data[test]) and abs(on_the_data[test] - float(printed)) <= half_a_digit + 1e-9]
    has = "; ".join(f"{_T_TEST_LABELS[test]} has {on_the_data[test]:.2f}" if not math.isnan(on_the_data[test])
                    else f"{_T_TEST_LABELS[test]} is not defined on them" for test in tr.candidates)
    if not allowed:
        # the linked table is not the one that this result was computed from
        return ClaimVerdict(verdict=Verdict.INSUFFICIENT_DATA, test_failed=True, test_determined_by=NOT_DETERMINED,
                            not_computed=NO_DATA_MATCHED,
                            test_failure_reason=(f"the printed degrees of freedom ({printed}) fit no t-test on the linked data: "
                                                 f"{has}"), **base)

    ran, did_not_run = {}, []
    for test in allowed:
        try:
            res = _run(spec, test, request, groups=spec.paired_groups if test == "paired_t" else None)
        except Exception as exc:  # a test that cannot be computed on these data is one that does not reproduce
            did_not_run.append(f"{_T_TEST_LABELS[test]}: {str(exc)[:120]}")
            continue
        if res.result is None:
            notes = (res.guardian_report or {}).get("notes") or []
            did_not_run.append(f"{_T_TEST_LABELS[test]}: {notes[0][:120] if notes else 'no result'}")
            continue
        ran[test] = res
    if not ran:
        return ClaimVerdict(verdict=Verdict.INSUFFICIENT_DATA, test_failed=True, test_determined_by=NOT_DETERMINED,
                            not_computed=PROCESSING_FAILED,
                            test_failure_reason=f"test not run: {'; '.join(did_not_run)[:200]}", **base)

    # an allowed test that could not be computed while another could: the claim says which, and why
    not_computed = [f"not computed on these data: {'; '.join(did_not_run)}"] if did_not_run else []
    claimed, raw = getattr(claim, "statistic_value", None), getattr(claim, "statistic_raw", None)
    reproduce = [test for test, res in ran.items() if statistic_matches(claimed, float(res.result.statistic), raw, symmetric=True)]
    labels = [_T_TEST_LABELS[test] for test in allowed]
    allows = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
    if printed is None:
        opening = f"the sentence does not say which t-test, and no degrees of freedom were read beside the statistic: the data allow {allows}"
    else:
        opening = f"the sentence does not say which t-test; the printed degrees of freedom ({printed}) allow {allows}"
    if len(reproduce) == 1:
        test = reproduce[0]
        said = [f"{opening} alone, which reproduces the statistic" if len(allowed) == 1
                else f"{opening}, and only {_T_TEST_LABELS[test]} reproduces the statistic"]
        if test == "paired_t" and spec.paired_missing_note:
            said.append(spec.paired_missing_note)          # the pairs that were left out for a missing value
        said.extend(not_computed)
        return _judged(claim, tr, test, ran[test], spec, base, test_determined_by=BY_REPRODUCTION, said_first=said)

    numbers = "; ".join(f"{_T_TEST_LABELS[test]}: t = {float(res.result.statistic):.4f}, df = {on_the_data[test]:.2f}, "
                        f"p = {float(res.result.p_value):.4g}" for test, res in ran.items())
    reproduced = bool(reproduce)
    if not reproduced:
        outcome = "which does not reproduce the statistic" if len(allowed) == 1 else "and none of them reproduces the statistic"
        outcome = f"{opening} alone, {outcome}" if len(allowed) == 1 else f"{opening}, {outcome}"
    else:
        how_many = "both reproduce" if len(reproduce) == len(allowed) == 2 else f"{len(reproduce)} of them reproduce"
        outcome = f"{opening}, and {how_many} the statistic"
    said = [f"the test is not determined: {outcome}; no verdict on assumptions is given", f"recomputed: {numbers}", *not_computed]
    verdict = assign_verdict(extraction_reliable=True, test_resolved=True, data_available=True, executed_ok=True,
                             assumptions_ok=None, statistic_match=reproduced)
    return ClaimVerdict(
        verdict=verdict,
        # no test is named, so no statistic and no p-value are given as the recomputed ones: the note holds
        # those of every t-test that was recomputed
        recomputed_test=None,
        recomputed_statistic=None,
        statistic_match=reproduced,
        deltas={"claimed": claimed, "recomputed": None},
        assumptions_checked=False,
        assumptions_satisfied=None,
        test_determined_by=NOT_DETERMINED,
        notes=said,
        **base,
    )

