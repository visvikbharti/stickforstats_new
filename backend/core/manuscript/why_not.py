"""
Why the verifier did not compute a reported statistic again: four cases, and what a user can do in each.

A run that found nothing, a claim without data, a claim of an analysis that the verifier does not
support, and a step that failed used to look alike: an empty report, or the one verdict
INSUFFICIENT_DATA. Each of them is now said by name. Nothing here changes what can be computed again.

Stdlib only, like the verdicts that use it.
"""

from typing import Any, Dict, Iterable, List

NO_CLAIM_FOUND = "no_claim_found"
NO_DATA_MATCHED = "no_data_matched"
ANALYSIS_NOT_SUPPORTED = "analysis_not_supported"
PROCESSING_FAILED = "processing_failed"

#: case -> (what happened, what the user can do)
CASES = {
    NO_CLAIM_FOUND: (
        "No statistical claim was found in the text.",
        "Check that the file holds the full text of the results, and that a result stands there with its test "
        "statistic, as in t(38) = 2.41, p = 0.021: a p-value without one is not read as a claim.",
    ),
    NO_DATA_MATCHED: (
        "A claim was found, and no uploaded data could be matched to it.",
        "Upload the table that the result was computed from, with one row for each observation and with the "
        "columns named as they are in the sentence of the claim. Of a workbook only the first sheet is read.",
    ),
    ANALYSIS_NOT_SUPPORTED: (
        "The claim is of a kind of analysis that the verifier does not support.",
        "Compute this result again in the software that the authors used: the verifier computes t-tests of two "
        "groups, the paired t-test, the Mann-Whitney test, one-way ANOVA, the Kruskal-Wallis test, and Pearson's, "
        "Spearman's and Kendall's correlations.",
    ),
    PROCESSING_FAILED: (
        "The processing failed.",
        "Correct what the reason names, and send the files again: a text is read most reliably as .docx or .txt, "
        "and a table as .csv.",
    ),
}


def entry(case: str, claims: Iterable[str] = ()) -> Dict[str, Any]:
    """One entry of the answer's `not_computed`: the case, its two sentences, and the claims it holds for."""
    message, what_to_do = CASES[case]
    return {"case": case, "message": message, "what_to_do": what_to_do, "claims": list(claims)}


def of_a_report(verdicts) -> List[Dict[str, Any]]:
    """The entries of a whole report: one for each case that occurred, in the order of CASES. A report
    without any claim has the first case. Empty when every claim was computed again."""
    verdicts = list(verdicts)
    if not verdicts:
        return [entry(NO_CLAIM_FOUND)]
    by_case = {case: [v.claim_id for v in verdicts if v.not_computed == case] for case in CASES}
    return [entry(case, claims) for case, claims in by_case.items() if claims]


def failed(error: str) -> Dict[str, Any]:
    """The body of an answer to a request that could not be processed: the reason, and the fourth case."""
    return {"error": error, "not_computed": [entry(PROCESSING_FAILED)]}
