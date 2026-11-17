"""
Typed outcomes of Guardian's assumption checks (v1.3.0).

Every result of an assumption check is one `CheckOutcome` with one of four statuses:

    satisfied        assessed (or declared), no violation found
    violated         assessed, violation found (see `severity`)
    not_evaluable    applies to this analysis but was not assessed (see `reason`)
    not_applicable   does not apply to this procedure or design

The constructor enforces the invariants, so an unsafe outcome cannot be built: a satisfied
outcome can never carry a NaN, and a not-evaluable outcome always says why.

`outcome_from_legacy()` wraps the dict that the existing validators return. Until v1.3.0 the engine
tested `if result["violated"]`; a validator that returned a NaN p-value (Levene's test on a
constant group, for example) was therefore recorded as a pass, because `nan < alpha` is False.
Sent through `outcome_from_legacy()`, the same result is `not_evaluable`.
"""
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional

import numpy as np


class Status(str, Enum):
    SATISFIED = "satisfied"            # assessed (or declared), no violation found
    VIOLATED = "violated"              # assessed, violation found (see severity)
    NOT_EVALUABLE = "not_evaluable"    # applies to this analysis but was not assessed
    NOT_APPLICABLE = "not_applicable"  # does not apply to this procedure or design


class Reason(str, Enum):
    # Data-driven: the diagnostic exists but cannot be computed on these data.
    TOO_FEW_OBSERVATIONS = "too_few_observations"
    ZERO_VARIANCE = "zero_variance"
    HEAVILY_TIED = "heavily_tied"
    NON_FINITE_RESULT = "non_finite_result"
    DIAGNOSTIC_ERROR = "diagnostic_error"
    # Structural: nothing in the data could settle it.
    DESIGN_NOT_DECLARED = "design_not_declared"
    NO_DIAGNOSTIC = "no_diagnostic"
    SWITCHED_OFF = "switched_off"   # the caller asked for no distributional diagnostics


DATA_DRIVEN_REASONS = frozenset({
    Reason.TOO_FEW_OBSERVATIONS, Reason.ZERO_VARIANCE, Reason.HEAVILY_TIED,
    Reason.NON_FINITE_RESULT, Reason.DIAGNOSTIC_ERROR,
})

SEVERITIES = ("none", "minor", "warning", "critical")
SEVERITY_CODE = {name: code for code, name in enumerate(SEVERITIES)}


def _finite_or_none(value: Any) -> bool:
    return value is None or (isinstance(value, (int, float, np.floating, np.integer)) and math.isfinite(value))


@dataclass(frozen=True)
class CheckOutcome:
    """Result of assessing one assumption for one procedure.

    The constructor enforces the invariants, so an unsafe outcome cannot be
    built: SATISFIED can never carry a NaN, NOT_EVALUABLE always says why.
    Every consumer (can_proceed, the score, the audit trail, the PDF, the UI)
    reads `status`. Nothing reads `p < alpha` any more.
    """
    assumption: str
    diagnostic: str
    status: Status
    severity: str = "none"
    p_value: Optional[float] = None
    statistic: Optional[float] = None
    reason: Optional[Reason] = None
    message: str = ""
    recommendation: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITY_CODE:
            raise ValueError(f"unknown severity {self.severity!r}")
        if not _finite_or_none(self.p_value) or not _finite_or_none(self.statistic):
            raise ValueError(f"{self.assumption}: p_value and statistic must be finite or None; "
                             "return NOT_EVALUABLE instead of a NaN or an infinite value")
        if self.p_value is not None and not (0.0 <= self.p_value <= 1.0):
            raise ValueError(f"{self.assumption}: p_value {self.p_value} is outside [0, 1]")
        if self.status is Status.SATISFIED and (self.severity != "none" or self.reason is not None):
            raise ValueError("SATISFIED carries no severity and no reason")
        if self.status is Status.VIOLATED and (self.severity == "none" or self.reason is not None):
            raise ValueError("VIOLATED needs a severity and carries no reason")
        if self.status is Status.NOT_EVALUABLE and (
                self.reason is None or self.severity != "none" or self.p_value is not None):
            raise ValueError("NOT_EVALUABLE needs a reason and carries no severity or p-value")
        if self.status is Status.NOT_APPLICABLE and (self.severity != "none" or self.p_value is not None):
            raise ValueError("NOT_APPLICABLE carries no severity or p-value")

    @property
    def code(self) -> int:
        return SEVERITY_CODE[self.severity]


def outcome_from_legacy(assumption: str, result: Mapping[str, Any], *,
                        not_applicable_reason: Optional[Reason] = None) -> CheckOutcome:
    """Wrap the dict returned by an existing validator.validate().

    Every validator result goes through here, so a NaN from any of the nine
    validators becomes NOT_EVALUABLE without editing them, and a validator's own
    "not_evaluable" answer stays one for every caller.
    `not_applicable_reason` turns a legacy "not_applicable" into NOT_EVALUABLE,
    which the independence check needs: independence always applies.
    """
    name = str(result.get("test_name") or assumption)
    p, stat = result.get("p_value"), result.get("statistic")
    message = str(result.get("message") or "")
    recommendation = str(result.get("recommendation") or "")
    if result.get("not_evaluable"):
        # A guard in the validator found that the check cannot be computed on this input. That is
        # the validator's own answer, and it is not a pass.
        return CheckOutcome(assumption, name, Status.NOT_EVALUABLE, reason=Reason(result["reason"]),
                            message=message, recommendation=recommendation)
    if result.get("not_applicable"):
        if not_applicable_reason is not None:
            return CheckOutcome(assumption, name, Status.NOT_EVALUABLE, reason=not_applicable_reason,
                                message=message, recommendation=recommendation)
        return CheckOutcome(assumption, name, Status.NOT_APPLICABLE, message=message)
    if not _finite_or_none(p) or not _finite_or_none(stat):
        return CheckOutcome(assumption, name, Status.NOT_EVALUABLE, reason=Reason.NON_FINITE_RESULT,
                            message=f"{name} returned a non-finite value, so {assumption} was not assessed.")
    if result.get("violated"):
        return CheckOutcome(assumption, name, Status.VIOLATED, severity=str(result["severity"]),
                            p_value=p, statistic=stat, message=message, recommendation=recommendation)
    return CheckOutcome(assumption, name, Status.SATISFIED, p_value=p, statistic=stat, message=message)
