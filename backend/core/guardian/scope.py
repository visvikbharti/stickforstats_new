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

import functools
from typing import Any, Callable, Dict, Optional

from . import procedures
from .guardian_core import GuardianCore, NotAssessedByGuardian, UnknownTestTypeError

__all__ = ["NOT_ASSESSED", "GUARDIAN_FIELDS", "NotAssessedByGuardian", "is_procedure", "not_assessed",
           "NotAssessedByGuardianMixin", "not_assessed_view", "marked_analysis"]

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


# ---------------------------------------------------------------------------
# The marker on every answer of a view
# ---------------------------------------------------------------------------
# A view of an analysis outside the registry says so in every result it returns. It does not write
# the marker itself: it is given one of the two forms below, and a test walks the URL configuration
# and fails for a route of these analyses that has neither.


def _refuse_a_procedure(analysis: str) -> None:
    """A procedure of the registry is checked before it is computed; it never gets the marker."""
    if not isinstance(analysis, str) or not analysis.strip():
        raise ValueError("the marker needs the name of the analysis")
    if is_procedure(analysis):
        raise ValueError(f"{analysis!r} is a procedure of the Guardian registry; it is assessed, not marked")


def _marked(response: Any, analysis: str) -> Any:
    """The same answer with the marker, when it is a successful answer that is a JSON object.

    An error says nothing about an analysis, and a list has no place for a key: both are left as
    they are. A key "guardian" that the answer already holds is replaced: nothing but the marker
    stands under that name.
    """
    data = getattr(response, "data", None)
    if isinstance(data, dict) and 200 <= getattr(response, "status_code", 0) < 300:
        response.data = {**data, **not_assessed(analysis)}
    return response


class NotAssessedByGuardianMixin:
    """For a class-based view or a view set of an analysis outside the registry. It goes first
    among the base classes, and the class names its analysis:

        class KaplanMeierView(NotAssessedByGuardianMixin, APIView):
            guardian_analysis = "survival"
    """

    guardian_analysis: str = ""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _refuse_a_procedure(cls.guardian_analysis)

    def finalize_response(self, request: Any, response: Any, *args: Any, **kwargs: Any) -> Any:
        return super().finalize_response(request, _marked(response, self.guardian_analysis), *args, **kwargs)


def not_assessed_view(analysis: str) -> Callable:
    """For a function view of an analysis outside the registry. It goes above @api_view:

        @not_assessed_view("survival")
        @api_view(["POST"])
        def kaplan_meier_analysis(request): ...
    """
    _refuse_a_procedure(analysis)

    def decorate(view: Callable) -> Callable:
        if not hasattr(view, "cls"):
            raise TypeError("not_assessed_view goes above @api_view, on the view that Django calls")

        @functools.wraps(view)
        def marked(request: Any, *args: Any, **kwargs: Any) -> Any:
            return _marked(view(request, *args, **kwargs), analysis)

        marked.guardian_analysis = analysis
        return marked

    return decorate


def marked_analysis(callback: Any) -> Optional[str]:
    """The analysis a view was marked with by one of the two forms above, or None.

    A class counts only when it carries the mixin: the name of an analysis on a class that does not
    is a label and marks nothing. On a function view the name is set by the decorator alone.
    """
    view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if isinstance(view, type) and issubclass(view, NotAssessedByGuardianMixin):
        return view.guardian_analysis
    return callback.__dict__.get("guardian_analysis") if hasattr(callback, "__dict__") else None
