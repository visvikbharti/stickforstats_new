/**
 * The two names that a reader of a manuscript's report meets, and what each of them means. The server says the same
 * (backend/core/manuscript/verdicts.py and backend/core/sqs_rules.py): a test of the backend holds the texts together.
 * The codes of the API stay: a claim's `verdict` is still "VERIFIED", and the fields of the score begin with `sqs_`.
 */
export const STATISTIC_REPRODUCED = 'Statistic reproduced';
export const STATISTIC_REPRODUCED_MEANS =
  'The reported test statistic was computed again from the uploaded data and agrees with the report, within its rounding or 2%; this does not say that the analysis was the right one, and the p-value and the effect size are not compared.';

export const CHECKLIST_SCORE = 'Reporting checklist score (rule-based)';
export const CHECKLIST_SCORE_MEANS =
  'The score counts points for what 45 rules in 6 categories find in the words of the text; it is not a measure of the quality of the statistics.';
