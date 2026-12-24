"""
Guardian's design check for a count model
==========================================

A count model for RNA-seq counts (edgeR, DESeq2, limma-voom) is not a procedure of Guardian's
registry (``procedures.REGISTRY``): Guardian has no rule for the assumptions of the model itself,
and it says so. What Guardian checks before such a model is fitted is the design of the request:
what the table holds, and whether the model that is asked for fits the way the samples were
taken. It makes five checks, in this order:

    1. raw_counts        The table holds raw counts: whole numbers, none negative.
    2. replicates        Every condition has at least two samples. Fewer than three is a caveat.
    3. unit_of_analysis  The unit is declared: a subject for every sample, or the statement that
                         every sample is another subject.
    4. design            Repeated subjects are in the design. Every subject gave every condition:
                         the paired design. Subjects gave unequal sets of samples: two designs
                         take that into account, and the request names one of them. The
                         independent design is never fitted to repeated subjects.
    5. estimable         The design can be estimated: it has full rank, and the condition is not
                         confounded with the batch. (With the subject it cannot be confounded
                         here: check 4 gives the paired design only to subjects who gave every
                         condition.)

The design is chosen from what was declared. No model is chosen by a test on the data.

``check_the_design`` is the one function. A route asks it through the bridge
(``api.v1.guardian_first.ask_about_a_design``). Its answer says two things, in this order: the
design was checked by Guardian, with the outcome of each of the five checks; the assumptions of the
count model itself are not assessed. It never says "clear": that word is the result of a procedure
of the registry whose every assumption was checked, and no count model is one.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional

import numpy as np

from .scope import NOT_ASSESSED

CHECKS = ("raw_counts", "replicates", "unit_of_analysis", "design", "estimable")
DESIGNS = ("independent", "paired", "random_block")
OUTCOMES = ("passed", "failed", "not_reached")
LARGEST_COUNT = 2 ** 31 - 1

DESIGN_CHECKED = "design checked by Guardian"
THE_MODEL_IS_NOT_ASSESSED = (
    "Guardian checked the design of this analysis and did not assess the count model itself. A count model is not one of the "
    "procedures Guardian has rules for, so none of the model's own assumptions was checked: how the variance of a count depends "
    "on its mean, how the dispersion is estimated, how the samples are normalised."
)

NOT_COUNTS = "Counts per million, TPM, FPKM and logarithms are not counts."
FROM_VERY_LITTLE = "With fewer than three in a condition the variation between samples is estimated from very little."
HOW_TO_DECLARE = (
    'Send "subjects": the patient, animal or culture that each sample comes from, one for every sample, in '
    'the order of the samples. If every sample comes from another one, send "declared_independent": true instead.'
)


class NotPassed(Exception):
    """A check that the table or the design does not pass."""

    def __init__(self, check, sentence, **more):
        super().__init__(sentence)
        self.check, self.sentence, self.more = check, sentence, more


@dataclass
class DesignChecked:
    """What Guardian's design check found for one request."""

    passed: bool = False
    #: the five checks in their order, each {"check", "outcome", "sentence"}; the outcome is one of OUTCOMES
    checks: List[Dict[str, Optional[str]]] = field(default_factory=list)
    caveats: List[str] = field(default_factory=list)
    stopped_by: Optional[str] = None        #: the check that was not passed
    sentence: Optional[str] = None          #: and its sentence
    #: what a stop adds: the designs that are offered ("offered"), how the unit is declared ("how_to_declare")
    more: Dict[str, Any] = field(default_factory=dict)
    # Where the five checks are passed:
    design: Optional[str] = None            #: one of DESIGNS
    why: Optional[str] = None               #: the sentence of the fourth check
    offered: Optional[List[Dict[str, Any]]] = None   #: the two designs, where the subjects gave unequal sets of samples
    use: Optional[List[int]] = None         #: the positions of the samples that the design uses
    #: the columns of those samples; "subject" is always among them (the sample itself where every sample is another subject)
    sheet: Optional[Dict[str, List[str]]] = None
    every_sample_is_another_subject: Optional[bool] = None

    def report(self) -> Dict[str, Any]:
        """What an answer holds under the key "guardian": the two things, in their order."""
        return {
            "design_check": {
                "status": DESIGN_CHECKED,
                "outcome": "passed" if self.passed else "stopped",
                "stopped_by": self.stopped_by,
                "checks": [dict(check) for check in self.checks],
            },
            "count_model": {"assessed": False, "status": NOT_ASSESSED, "message": THE_MODEL_IS_NOT_ASSESSED},
        }


# -------------------------------------------------------------------------------------------------
# The five checks
# -------------------------------------------------------------------------------------------------

def _is_a_count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    # (a value that is not a number, which JSON can hold as NaN, is in no range)
    return 0 <= value <= LARGEST_COUNT and float(value).is_integer()


def check_raw_counts(request):
    genes, samples, counts = request["genes"], request["samples"], request["counts"]
    bad = [(row, column) for row, values in enumerate(counts) for column, value in enumerate(values) if not _is_a_count(value)]
    if bad:
        row, column = bad[0]
        raise NotPassed("raw_counts", (
            f"A count model needs raw counts: whole numbers of zero or more. {len(bad)} of the {len(genes) * len(samples)} values are "
            f"not; the first is gene {genes[row]} in sample {samples[column]}. {NOT_COUNTS}"))
    empty = [name for column, name in enumerate(samples) if not any(values[column] for values in counts)]
    if empty:
        raise NotPassed("raw_counts", (
            f"Every sample needs reads, and {len(empty)} of the {len(samples)} samples have none: all their counts are 0. "
            f"The first is sample {empty[0]}."))
    return f"The table holds raw counts: {len(genes)} genes by {len(samples)} samples, whole numbers of zero or more."


def check_replicates(request, caveats):
    sizes = {}
    for condition in request["sheet"]["condition"]:
        sizes[condition] = sizes.get(condition, 0) + 1
    alone = [condition for condition, size in sizes.items() if size < 2]
    if alone:
        raise NotPassed("replicates", f"Every condition needs at least two samples, and the condition {alone[0]} has one.")
    for condition, size in sizes.items():
        if size < 3:
            caveats.append(f"The condition {condition} has two samples. " + FROM_VERY_LITTLE)
    return "Every condition has at least two samples: " + ", ".join(f"{condition} {size}" for condition, size in sizes.items()) + "."


def check_unit_of_analysis(request):
    subjects, declared = request["sheet"].get("subject"), request["declared_independent"]
    if subjects is not None and declared:
        raise NotPassed("unit_of_analysis", 'Send "subjects" or "declared_independent": true, not both.')
    if subjects is None and not declared:
        raise NotPassed("unit_of_analysis", "The unit of analysis is not declared, so no model is fitted. " + HOW_TO_DECLARE,
                        how_to_declare=HOW_TO_DECLARE)
    if subjects is None:
        return "Every sample is another subject: declared with the request."
    return f"The subject of every sample is given: {len(set(subjects))} subjects for {len(subjects)} samples."


def _offered(request):
    """The two designs that take unequal sets of samples into account, each with what it uses."""
    sheet = request["sheet"]
    subjects, conditions = sheet["subject"], sheet["condition"]
    every = set(conditions)
    gave = {}
    for subject, condition in zip(subjects, conditions):
        gave.setdefault(subject, set()).add(condition)
    complete = {subject for subject in gave if gave[subject] == every}
    use = [index for index, subject in enumerate(subjects) if subject in complete]
    offered = [{"design": "random_block", "engine": "limma_voom", "samples": len(subjects), "subjects": len(gave),
                "what": "all samples, with the subject as a random block"}]
    if len(complete) >= 2:
        offered.append({"design": "paired", "engine": "edger_ql, deseq2 or limma_voom", "samples": len(use), "subjects": len(complete),
                        "what": "the samples of the subjects who gave every condition, with the subject and the condition in the model"})
    return offered, use


def check_design(request):
    """The design that follows from what was declared, the samples it uses, and the sentence."""
    sheet, named, engine = request["sheet"], request["design"], request["engine"]
    everyone = list(range(len(request["samples"])))
    subjects = sheet.get("subject")
    if subjects is None or len(set(subjects)) == len(subjects):
        why = ("Every sample is another subject (declared): the independent design." if subjects is None else
               "The subjects are all different: the independent design.")
        chosen, use, offered = "independent", everyone, None
    else:
        repeated = sum(1 for subject in set(subjects) if subjects.count(subject) > 1)
        offered, complete = _offered(request)
        if len(complete) == len(subjects):
            chosen, use, offered = "paired", everyone, None
            why = "Every subject gave every condition: the paired design, with the subject and the condition in the model."
        else:
            if named == "independent":
                raise NotPassed("design", (
                    f"The independent design is not fitted to subjects who gave more than one sample: {repeated} of the "
                    f"{len(set(subjects))} subjects did."), offered=offered)
            if named not in [offer["design"] for offer in offered]:
                says = " ".join(f'"{offer["design"]}": {offer["what"]} ({offer["samples"]} samples of {offer["subjects"]} subjects).'
                                for offer in offered)
                raise NotPassed("design", (
                    f'Subjects gave unequal sets of samples, so the request names the design in "design". {says}'
                    + ("" if len(offered) == 2 else " No two subjects gave every condition, so there is no paired design.")),
                    offered=offered)
            chosen = named
            use = everyone if named == "random_block" else complete
            picked = next(offer for offer in offered if offer["design"] == named)
            why = (f"Subjects gave unequal sets of samples. The request names the design: {picked['what']} "
                   f"({picked['samples']} samples of {picked['subjects']} subjects).")
    if named is not None and named != chosen:
        raise NotPassed("design", (
            f'The design follows from what was declared, and it is {chosen}: {why} Leave "design" out, or name that one.'),
            offered=offered)
    if chosen == "random_block" and engine not in (None, "limma_voom"):
        raise NotPassed("design", "A random block is fitted by limma_voom only. Leave \"engine\" out, or name limma_voom.", offered=offered)
    return chosen, use, why, offered


def _columns(values):
    levels = list(dict.fromkeys(values))
    return [[1.0 if value == level else 0.0 for level in levels[1:]] for value in values]


def _full_rank(*blocks):
    rows = [[1.0] + [x for block in blocks for x in block[index]] for index in range(len(blocks[0]))]
    model = np.array(rows, dtype=float)
    return int(np.linalg.matrix_rank(model)) == model.shape[1], model.shape


def check_estimable(design, sheet):
    cannot = "The design cannot be estimated: "
    condition = _columns(sheet["condition"])
    if "batch" in sheet and not _full_rank(_columns(sheet["batch"]), condition)[0]:
        raise NotPassed("estimable", cannot + "the condition is confounded with the batch, so a difference between the conditions "
                                              "cannot be told from a difference between the batches.")
    blocks = [_columns(sheet["subject"])] if design == "paired" else ([_columns(sheet["batch"])] if "batch" in sheet else [])
    full, (samples, coefficients) = _full_rank(*blocks, condition)
    if not full:
        raise RuntimeError("a design that the checks chose does not have full rank")
    if samples - coefficients < 1:
        raise NotPassed("estimable", cannot + "it has as many coefficients as there are samples, so nothing is left from which to "
                                              "estimate the variation between samples.")
    return f"The design can be estimated: {coefficients} coefficients for {samples} samples."


# -------------------------------------------------------------------------------------------------
# The one function
# -------------------------------------------------------------------------------------------------

def check_the_design(request: Mapping[str, Any]) -> DesignChecked:
    """Guardian's design check for one request for a count model: the five checks, in their order.

    `request` holds what was sent, read and not yet judged: "genes" and "samples" (names), "counts"
    (a row for every gene, a value for every sample), "sheet" (the "condition" of every sample and,
    where they were sent, its "subject" and its "batch"), "declared_independent" (true, false or
    None), and "design" and "engine" where the request names them (else None).

    A check that is not passed ends the check: the checks after it are not reached. Nothing is
    raised for a request that fails a check; the answer says which one, in its sentence.
    """
    checked = DesignChecked()
    done = {}
    try:
        done["raw_counts"] = check_raw_counts(request)
        done["replicates"] = check_replicates(request, checked.caveats)
        done["unit_of_analysis"] = check_unit_of_analysis(request)
        design, use, why, offered = check_design(request)
        done["design"] = why
        names = [request["samples"][index] for index in use]
        sheet = {column: [values[index] for index in use] for column, values in request["sheet"].items()}
        for condition in dict.fromkeys(sheet["condition"]):
            # (said already by the second check where the request has no more of them)
            if sheet["condition"].count(condition) < 3 and request["sheet"]["condition"].count(condition) >= 3:
                checked.caveats.append(f"Of the {len(use)} samples that this design uses, the condition {condition} has two. " + FROM_VERY_LITTLE)
        every_sample_is_another_subject = "subject" not in sheet
        if every_sample_is_another_subject:
            sheet["subject"] = list(names)
        done["estimable"] = check_estimable(design, sheet)
        checked.passed, checked.design, checked.why, checked.offered, checked.use = True, design, why, offered, list(use)
        checked.sheet, checked.every_sample_is_another_subject = sheet, every_sample_is_another_subject
    except NotPassed as stop:
        checked.stopped_by, checked.sentence, checked.more = stop.check, stop.sentence, dict(stop.more)
    for check in CHECKS:
        if check in done:
            checked.checks.append({"check": check, "outcome": "passed", "sentence": done[check]})
        elif checked.stopped_by == check:
            checked.checks.append({"check": check, "outcome": "failed", "sentence": checked.sentence})
        else:
            checked.checks.append({"check": check, "outcome": "not_reached", "sentence": None})
    return checked
