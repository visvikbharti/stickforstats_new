"""
T21-A3LINK — link a statistical claim to columns/groups in an imported table.
==============================================================================

Created: 2026-06-24 IST
Plan:    docs/MANUSCRIPT_MODULE_PLAN_2026-06-24.md  (A3; the XL blocker A4 is gated on)
TODO:    docs/MANUSCRIPT_MODULE_TODO_2026-06-24.md  (T21-A3LINK; deps T10/T11)

The genuinely hard, partly-manual step: turn a StatisticalClaim + a fetched dataset into the
concrete (test, group-arrays / x-y) spec the re-analysis engine needs. We match the claim's
*context text* (the sentence around it) against column names to choose the value and grouping
variables, then build a ClaimDataSpec. When the match is not confident we return ``ambiguous``
with candidate columns for a human-in-the-loop review — we NEVER fabricate a link (plan §8).
``auto_link_rate`` is meant to be MEASURED, not assumed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .test_resolver import SEVERAL_GROUPS_OF_A_TABLE, TWO_COLUMNS_OF_A_TABLE, TWO_GROUPS_OF_A_TABLE, resolve_test
from .verdicts import ClaimDataSpec


@dataclass
class LinkResult:
    status: str                       # 'linked' | 'ambiguous' | 'unlinkable'
    data_spec: Optional[ClaimDataSpec] = None
    confidence: float = 0.0
    reason: str = ""
    candidates: Dict[str, Any] = field(default_factory=dict)   # for human review when ambiguous


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def _mentions(text_norm: str, colname: str) -> bool:
    n = _norm(colname)
    return bool(n) and n in text_norm


def _true_false_cols(df: pd.DataFrame) -> List[str]:
    """Columns that hold TRUE and FALSE and nothing else but missing values. Such a column is a
    column of categories. pandas calls it numeric, and `astype(float)` turns it into 1 and 0."""
    out = []
    for c in df.columns:
        if pd.api.types.is_bool_dtype(df[c]):
            out.append(c)
        elif df[c].dtype == object:
            values = df[c].dropna()
            if len(values) and all(isinstance(v, (bool, np.bool_)) for v in values):
                out.append(c)
    return out


def _numeric_cols(df: pd.DataFrame) -> List[str]:
    """Columns of numbers. A column of TRUE and FALSE is not one of them: it is not tested as numbers."""
    true_false = set(_true_false_cols(df))
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c not in true_false]


def _not_tested_as_numbers(columns: List[str]) -> str:
    """The sentence that says why a column of TRUE and FALSE is not a value column."""
    names = ", ".join(f"'{c}'" for c in columns)
    if len(columns) == 1:
        return f"{names} holds TRUE and FALSE: it is a column of categories and is not tested as numbers"
    return f"{names} hold TRUE and FALSE: they are columns of categories and are not tested as numbers"


def _level_cols(df: pd.DataFrame, lo: int, hi: int) -> List[str]:
    """Columns usable as a grouping factor with between `lo` and `hi` distinct levels."""
    out = []
    for c in df.columns:
        nun = df[c].nunique(dropna=True)
        if lo <= nun <= hi and not (pd.api.types.is_numeric_dtype(df[c]) and nun > 2):
            out.append(c)
    return out


def _pick(mentioned: List[str], fallback_pool: List[str]) -> Optional[str]:
    """A column is confidently chosen if exactly one is mentioned, or exactly one exists."""
    if len(mentioned) == 1:
        return mentioned[0]
    if not mentioned and len(fallback_pool) == 1:
        return fallback_pool[0]
    return None


def _complete_pairs(first: List[float], second: List[float]) -> List[List[float]]:
    """The two columns of the pairs (first[i], second[i]) in which neither value is missing."""
    pairs = [(a, b) for a, b in zip(first, second) if a == a and b == b]      # NaN != NaN
    return [[a for a, _ in pairs], [b for _, b in pairs]]


def _pairs_left_out(val: str, rows: int, complete: int) -> Optional[str]:
    """The note of a paired test in which a pair has a missing value. None when every pair is complete."""
    if complete == rows:
        return None
    return (f"data: {rows - complete} of {rows} pairs of '{val}' have a missing value "
            f"and were left out as pairs; {complete} complete pairs were tested")


def link_claim_to_table(claim, df: pd.DataFrame, context_text: Optional[str] = None) -> LinkResult:
    """Link `claim` to `df`. `context_text` is the sentence/paragraph around the claim
    (the orchestrator supplies it from the manuscript; defaults to the claim's raw_text)."""
    tr = resolve_test(claim)
    if not tr.resolved:
        return LinkResult("unlinkable", reason=f"no re-runnable test: {tr.reason}")

    text = _norm(context_text or getattr(claim, "raw_text", "") or "")
    numeric = _numeric_cols(df)
    # A column of TRUE and FALSE is a column of categories. It can be the grouping of a test and never
    # its values. In a table that has such a column, a claim is linked only when its sentence names
    # the values of the test. A column of numbers that the sentence does not name is not put in
    # their place because it is the only one left: the authors may have tested the other column.
    true_false = _true_false_cols(df)

    def without_values(reason: str, candidates: Dict[str, Any]) -> LinkResult:
        return LinkResult("ambiguous", confidence=0.3, reason=f"{reason}; {_not_tested_as_numbers(true_false)}",
                          candidates={**candidates, "true_false": true_false})

    # ---- two-group / nonparametric two-group ----
    if tr.intended_test in TWO_GROUPS_OF_A_TABLE:
        groups2 = _level_cols(df, 2, 2)
        val = _pick([c for c in numeric if _mentions(text, c)], numeric)
        grp = _pick([c for c in groups2 if _mentions(text, c)], groups2)
        if true_false and not (val and _mentions(text, val)):
            return without_values("could not confidently pick one value + one 2-level group",
                                  {"numeric": numeric, "two_level_groups": groups2})
        if val and grp:
            levels = list(pd.Series(df[grp].dropna().unique()))[:2]
            missing_note = None
            if tr.intended_test == "paired_t":
                # The pairs are the rows of the two levels in the order of the table: the i-th row of
                # one level belongs to the i-th row of the other. A pair with a missing value is left
                # out as a pair. Dropping missing values level by level would shift every later pair.
                first, second = (df.loc[df[grp] == lv, val].astype(float).tolist() for lv in levels)
                if len(first) != len(second):
                    return LinkResult("ambiguous", confidence=0.3,
                                      reason=(f"a paired test needs the same number of rows in both levels of '{grp}' "
                                              f"({len(first)} and {len(second)} found); the pairs cannot be told from this table"),
                                      candidates={"numeric": numeric, "two_level_groups": groups2})
                arrays = _complete_pairs(first, second)
                n = len(arrays[0])
                missing_note = _pairs_left_out(val, len(first), n)
            else:
                arrays = [df.loc[df[grp] == lv, val].dropna().astype(float).tolist() for lv in levels]
                n = int(df[val].notna().sum())
            spec = ClaimDataSpec(intended_test=tr.intended_test, design_type="two_group",
                                 groups=arrays, variable_names=[val, grp, *map(str, levels)],
                                 n=n, missing_note=missing_note, auto_linked=True)
            if "paired_t" in tr.candidates:
                # The sentence does not say which t-test it is, and the paired test is one it may be.
                # Its pairs are the rows of the two levels in the order of the table, as above, and
                # they exist only when both levels have the same number of rows.
                first, second = (df.loc[df[grp] == lv, val].astype(float).tolist() for lv in levels)
                if len(first) == len(second):
                    spec.paired_groups = _complete_pairs(first, second)
                    spec.paired_missing_note = _pairs_left_out(val, len(first), len(spec.paired_groups[0]))
            conf = 0.9 if (_mentions(text, val) and _mentions(text, grp)) else 0.55
            return LinkResult("linked", spec, conf,
                              f"value '{val}' x group '{grp}' levels {list(map(str, levels))}")
        return LinkResult("ambiguous", confidence=0.3,
                          reason="could not confidently pick one value + one 2-level group",
                          candidates={"numeric": numeric, "two_level_groups": groups2})

    # ---- correlation ----
    if tr.intended_test in TWO_COLUMNS_OF_A_TABLE:
        ment = [c for c in numeric if _mentions(text, c)]
        pair = ment[:2] if len(ment) >= 2 else (numeric[:2] if len(numeric) == 2 else None)
        if true_false and len(ment) < 2:
            return without_values("need two mentioned numeric columns for a correlation", {"numeric": numeric})
        if pair:
            x, y = pair
            # The two variables belong to the same rows: a row with a missing value in either is left
            # out of both. Dropping missing values column by column pairs values from different rows.
            complete = df[[x, y]].dropna()
            left_out = int(len(df) - len(complete))
            missing_note = None
            if left_out:
                missing_note = (f"data: {left_out} of {len(df)} rows have a missing value in '{x}' or '{y}' and were "
                                f"left out of both columns; {len(complete)} complete rows were tested")
            spec = ClaimDataSpec(intended_test=tr.intended_test, design_type="correlation",
                                 x=complete[x].astype(float).tolist(),
                                 y=complete[y].astype(float).tolist(),
                                 variable_names=[x, y], n=int(len(complete)), missing_note=missing_note,
                                 auto_linked=True)
            return LinkResult("linked", spec, 0.9 if len(ment) >= 2 else 0.5,
                              f"correlation '{x}' x '{y}'")
        return LinkResult("ambiguous", confidence=0.3,
                          reason="need two mentioned numeric columns for a correlation",
                          candidates={"numeric": numeric})

    # ---- k-group (ANOVA / Kruskal) ----
    if tr.intended_test in SEVERAL_GROUPS_OF_A_TABLE:
        kcols = _level_cols(df, 3, 12)
        val = _pick([c for c in numeric if _mentions(text, c)], numeric)
        grp = _pick([c for c in kcols if _mentions(text, c)], kcols)
        if true_false and not (val and _mentions(text, val)):
            return without_values("could not confidently pick one value + one k-level group",
                                  {"numeric": numeric, "k_level_groups": kcols})
        if val and grp:
            levels = list(pd.Series(df[grp].dropna().unique()))
            arrays = [df.loc[df[grp] == lv, val].dropna().astype(float).tolist() for lv in levels]
            spec = ClaimDataSpec(intended_test=tr.intended_test, design_type="k_group",
                                 groups=arrays, variable_names=[val, grp], auto_linked=True)
            return LinkResult("linked", spec, 0.8, f"ANOVA '{val}' x '{grp}' ({len(levels)} groups)")
        return LinkResult("ambiguous", confidence=0.3,
                          reason="could not confidently pick one value + one k-level group",
                          candidates={"numeric": numeric, "k_level_groups": kcols})

    return LinkResult("unlinkable", reason=f"linking for '{tr.intended_test}' not implemented yet")
