"""Two fields for the Python client that is published on PyPI.

Version 0.4.0 of that client reads two fields from what an answer holds under "guardian" or "guardian_report":
``passed`` and ``confidence``. No version of the server sent them, so the client showed the values it starts from, a
passed check and a confidence of 1.0, whatever Guardian had found. Since version 1.3.0 the server sends both, beside
its own fields (``status``, ``assumptions_satisfied``, ``confidence_score``), which remain the ones to read:

passed       true only where the requested test runs, every one of its assumptions was assessed and nothing was
             found. False in every other case: a finding, an assumption that was not assessed, a test that does not
             run or that another computation replaced, an analysis that Guardian does not assess.
confidence   the score, where the answer has one. Where it has none, the field is left out. That client takes a
             number there and refuses the whole answer for a null, and the server has no number that would be true;
             the client then shows its own 1.0, beside ``passed`` = false.
"""

from typing import Any, Dict, Mapping

FIELDS = ("passed", "confidence")


def passed(report: Mapping[str, Any]) -> bool:
    """True only for an answer whose requested test runs with every assumption assessed and none violated."""
    return report.get("assumptions_satisfied") is True and report.get("can_proceed") is True


def with_its_fields(report: Dict[str, Any]) -> Dict[str, Any]:
    """`report`, what an answer holds of Guardian, with the two fields of the published client beside its own."""
    report["passed"] = passed(report)
    score = report.get("confidence_score")
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        report["confidence"] = score
    else:
        report.pop("confidence", None)
    return report
