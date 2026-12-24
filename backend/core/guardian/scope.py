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

from . import procedures, published_client
from .guardian_core import GuardianCore, NotAssessedByGuardian, UnknownTestTypeError

__all__ = ["NOT_ASSESSED", "GUARDIAN_FIELDS", "NotAssessedByGuardian", "is_procedure", "not_assessed",
           "NotAssessedByGuardianMixin", "not_assessed_view", "not_assessed_action", "MarksItsOtherAnalysesMixin",
           "marked_analysis", "other_analyses"]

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
    """The marker for the answer of an analysis that is not a procedure of the registry.

    Its last field, "passed": false, is for the Python client that is published: that client reads a passed check
    from an answer that does not say otherwise (published_client)."""
    return {
        "guardian": published_client.with_its_fields({
            "assessed": False,
            "status": NOT_ASSESSED,
            "analysis": analysis,
            "message": (
                "Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, "
                "so none of its assumptions was checked."
            ),
        })
    }


# ---------------------------------------------------------------------------
# The marker on every answer of a view
# ---------------------------------------------------------------------------
# A view of an analysis outside the registry says so in every result it returns. It does not write
# the marker itself: it is given one of the forms below, and a test walks the URL configuration
# and fails for a route that answers with such an analysis and has none of them.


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


def not_assessed_action(analysis: str) -> Callable:
    """For one action of a view set whose other actions are not analyses. It goes under @action:

        @action(detail=False, methods=["post"])
        @not_assessed_action("distribution_fit")
        def fit_distribution(self, request): ...
    """
    _refuse_a_procedure(analysis)

    def decorate(method: Callable) -> Callable:
        @functools.wraps(method)
        def marked(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
            return _marked(method(self, request, *args, **kwargs), analysis)

        marked.guardian_analysis = analysis
        return marked

    return decorate


class MarksItsOtherAnalysesMixin:
    """For a view that computes a procedure of the registry for some requests and another analysis
    for others: a one-way and a two-way ANOVA, an ordinary and a ridge regression. It goes first
    among the base classes. The class says what a request names, and which of the names are
    analyses outside the registry:

        class HighPrecisionANOVAView(MarksItsOtherAnalysesMixin, APIView):
            guardian_other_analyses = {"two_way": "two_way_anova", "manova": "manova"}

            def guardian_named(self, request):
                return request.data.get("anova_type")

    An answer to a request that names one of them carries the marker. An answer that computes a
    procedure of the registry carries none. The name is read from the request and not set by the
    handler, so that an answer taken from the cache is marked as well.
    """

    guardian_other_analyses: Dict[str, str] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for analysis in cls.guardian_other_analyses.values():
            _refuse_a_procedure(analysis)

    def guardian_named(self, request: Any) -> Any:
        raise NotImplementedError("the view says where a request names what it asks for")

    def finalize_response(self, request: Any, response: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            named = self.guardian_named(request)
        except Exception:      # a body that cannot be read names nothing, and the handler has refused it
            named = None
        analysis = self.guardian_other_analyses.get(named) if isinstance(named, str) else None
        if analysis is not None:
            response = _marked(response, analysis)
        return super().finalize_response(request, response, *args, **kwargs)


def marked_analysis(callback: Any) -> Optional[str]:
    """The analysis that every answer of a route is marked with, or None.

    A class counts only when it carries the mixin: the name of an analysis on a class that does not
    is a label and marks nothing. A route of a view set whose class does not carry the mixin counts
    when every action it leads to was marked, with one analysis. On a function view the name is set
    by the decorator alone.
    """
    view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if isinstance(view, type) and issubclass(view, NotAssessedByGuardianMixin):
        return view.guardian_analysis
    actions = getattr(callback, "actions", None)
    if isinstance(view, type) and actions:
        named = {getattr(getattr(view, action, None), "guardian_analysis", None) for action in actions.values()}
        return named.pop() if len(named) == 1 else None
    return callback.__dict__.get("guardian_analysis") if hasattr(callback, "__dict__") else None


def other_analyses(callback: Any) -> Dict[str, str]:
    """What a view of both kinds marks: {what a request names: the analysis in the marker}. Empty for
    every other view."""
    view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if isinstance(view, type) and issubclass(view, MarksItsOtherAnalysesMixin):
        return dict(view.guardian_other_analyses)
    return {}
