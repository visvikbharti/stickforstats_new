"""
What Guardian assesses, and what it says about an analysis it does not assess.

Guardian has rules for the procedures of its registry (``procedures.REGISTRY``) and for nothing
else. The answer of an analysis that is not one of them carries ``NOT_ASSESSED`` under the key
"guardian" and none of the fields of a Guardian report: no list of assumptions, no violations, no
score, no "can proceed".

Until this module existed, a Bayesian test, a mixed model, a propensity-score estimate, a mediation
analysis and a difference-in-differences estimate each came back with a Guardian report. That
report was built from the outcome column alone (for propensity scores, from the 0/1 treatment
column), checked for normality and independence as if it were the data of a t-test, and carried a
score. It said nothing about the model the endpoint had fitted.
"""

from typing import Any, Dict

from . import procedures
from .guardian_core import GuardianCore, NotAssessedByGuardian, UnknownTestTypeError

__all__ = ["NOT_ASSESSED", "GUARDIAN_FIELDS", "NotAssessedByGuardian", "is_procedure", "not_assessed"]

NOT_ASSESSED = "not assessed by Guardian"

# The fields of an answer that Guardian did assess. An answer with the marker has none of them.
GUARDIAN_FIELDS = (
    "guardian_report",
    "assumptions_checked",
    "violations",
    "confidence_score",
    "can_proceed",
    "alternative_tests",
    "not_evaluable",
    "expert_mode_override",
    "_guardian_context",
    "_contract_compliant",
)


def is_procedure(test_type: Any) -> bool:
    """True when `test_type` names one of the procedures Guardian has rules for."""
    try:
        return GuardianCore()._canonical_test_type(test_type) in procedures.REGISTRY
    except UnknownTestTypeError:
        return False


def not_assessed(analysis: str) -> Dict[str, Any]:
    """The marker for the answer of an analysis that is not a procedure of the registry."""
    return {
        "guardian": {
            "assessed": False,
            "status": NOT_ASSESSED,
            "analysis": analysis,
            "message": (
                "Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, "
                "so none of its assumptions was checked."
            ),
        }
    }
