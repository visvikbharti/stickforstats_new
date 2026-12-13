"""A route that computes a procedure of the Guardian registry puts its request to Guardian first.

The web interface asks Guardian in a request of its own before it asks a route for a test. A caller
of the API who went to the route directly met no Guardian. A route that calls `ask` puts the
request to Guardian itself: the procedure it computes, its data as one column per group (or, with
`ask_about_a_table`, its table of counts), and what the request declares of the unit of analysis. It answers with the decision in the form the check
gives it (POST /api/guardian/check/), and it computes on the data the engine would run the test on.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from core.guardian import procedures, router
from core.guardian.guardian_core import GuardianCore, read_yes_or_no_fields
from core.guardian.views import report_as_json

#: What a request declares of the unit of analysis with a yes or a no. Each is read strictly: true or
#: false, and anything else is refused.
YES_OR_NO = ("matched", "declared_independent")
#: The status of the answer to a request that Guardian's decision stops: the request was read, and
#: the test it asks for does not run on this design or on these data.
STATUS_OF_A_STOPPED_REQUEST = 422


@dataclass
class Asked:
    """Guardian's decision for one request of a route that computes a test."""

    procedure: str            #: the name of the test in the registry
    test_name: str            #: its label
    runs: bool                #: the decision lets the test run
    reason: Optional[str]     #: the sentence of a decision that stops it
    report: Dict[str, Any]    #: the decision, as the check answers it
    #: the columns as the selected test analyses them: for a matched design the complete units, lined up
    #: by identifier where identifiers were sent
    groups: List[Any]
    #: for a test on a table of counts, the table as Guardian read it: rows of whole numbers
    table: Optional[List[List[int]]] = None
    #: where the decision stops the request because the statistic of the test is not defined on the rows it
    #: analyses (a variable or a group that takes a single value, differences that are all zero, an empty row
    #: of a table): the sentence of the decision that says so. None for every other decision. It is known by
    #: the check, the rule of the registry for this procedure asked again of the same rows, and not by its words.
    not_defined: Optional[str] = None


def ask(procedure: str, columns: Any, body: Mapping[str, Any], *, design: Optional[str] = None) -> Asked:
    """Put one request of a route to Guardian.

    `procedure` is the test the route computes and `columns` its data, one column per group or
    condition. From `body`, the request as it was sent, are read the level ("alpha", 0.05 when it is
    left out) and what is declared of the unit of analysis, as the check reads them: "unit_ids",
    "matched", "declared_independent", "outcome_type".

    `design` is "paired" or "repeated" for a route whose test compares the same units under every
    condition. The request to such a route is then read as the statement that row i is the same unit
    in every column, and the decision says that this was read from the requested test and was
    neither declared nor verified. Identifiers, where the request sends them, settle it themselves.

    Raises GuardianInputError for a request that cannot be read: the caller's to correct.
    """
    declared = read_yes_or_no_fields(body, YES_OR_NO)
    report, context = GuardianCore().report_and_context(
        columns, procedure, body.get("alpha", 0.05), design=design,
        unit_ids=body.get("unit_ids"), outcome_type=body.get("outcome_type") or None, **declared,
    )
    key = procedures.resolve(procedure)
    label = procedures.REGISTRY[key].label
    runs = report.can_proceed is True
    reason = None if runs else (report.notes[0] if report.notes else f"{label} does not run.")
    table = None if context.table is None else [[int(count) for count in row] for row in context.table.tolist()]
    return Asked(procedure=key, test_name=label, runs=runs, reason=reason, report=report_as_json(report),
                 groups=list(context.groups), table=table,
                 not_defined=None if runs else _stopped_by_the_rule_of_the_procedure(key, label, context, report))


def _stopped_by_the_rule_of_the_procedure(key: str, label: str, context: Any, report: Any) -> Optional[str]:
    """The sentence of a decision that stops a request by the procedure's own rule, or None.

    The registry names for each procedure the rule by which its statistic is not defined (a variable
    that takes a single value for a correlation, as its values are counted or as a rank test reads
    them). The router asks that rule of the rows the procedure analyses, after the design is settled.
    Here the same rule is asked of the same rows, and the stop is that rule's when the decision says
    its sentence: so a caller knows which check stopped the request without reading words.
    """
    rule = procedures.REGISTRY[key].undefined
    if rule is None:
        return None
    said = router.NOT_DEFINED_WHEN[rule](router._prepare(procedures.REGISTRY[key], context))
    sentence = None if said is None else f"{label} does not run: {said}"
    return sentence if sentence is not None and sentence in list(report.notes or ()) else None


def columns_as_ranked(asked: Asked) -> List[Any]:
    """The columns of a request as a rank test ranks them, for a route that ranks with a calculator of its own.

    A rank test reads a value as it is written with 12 significant digits, and never coarser than
    whole numbers: 0.1 + 0.2 and 0.3 are one value and one rank, as 3 and 3 are when the same data
    are written in tenths. The calculator of such a route ranks what it is handed. So it is handed
    the columns as Guardian's own rank tests rank them (router.as_ranked): values that are written
    alike, in whichever column they stand, as that written value, and every other value as it was
    sent. Its statistic and its p-value then come from one set of ranks, the set the decision was
    made on.
    """
    return router.as_ranked(*asked.groups)


def ask_about_a_table(procedure: str, table: Any, body: Mapping[str, Any]) -> Asked:
    """Put one request of a route that tests a table of counts to Guardian.

    The check takes a table of counts as {"observed": table}; two lists sent bare are read as two
    columns of category labels. So the route's table is handed over under that name, whatever the
    request called it. `Asked.table` is the table as Guardian read it.

    Raises GuardianInputError for a table that cannot be read as counts: the caller's to correct.
    """
    return ask(procedure, {"observed": table}, body)


def stopped(asked: Asked, reason: Optional[str] = None, **named: Any) -> Tuple[Dict[str, Any], int]:
    """The answer of a route to a request that Guardian's decision stops, and its status.

    Every route answers such a request in this one way: "error" holds the sentence of the decision,
    which says why the test does not run and, where one fits, which test to request; "results" is
    null; "guardian" holds the decision. `named` is what the route adds of its own (its "method").
    `reason` is the sentence to give where the caller knows which one stops the request.
    """
    body = {"success": False, "error": reason or asked.reason, "results": None, **named,
            "procedure": asked.procedure, "test_name": asked.test_name, "guardian": asked.report}
    return body, STATUS_OF_A_STOPPED_REQUEST

