/**
 * What the pages read from an answer of Guardian.
 *
 * Nothing is worked out here. The status, the sentence, the test that was assessed, the tests that are named and the
 * reason for each are the server's: the pages print them as they come, and hold no table of their own that leads from
 * one test to another.
 */

/** The name of a test in words, as the answer gives it. An answer without it is shown by the name it holds. */
export const labelOf = (report, name) => report?.test_labels?.[name] || String(name || '').replace(/_/g, ' ');

/**
 * The test whose assumptions the answer is about. Null where the answer names none: the check of one column for
 * normality is about no test.
 */
export const testAssessed = (report) => (report?.procedure ? labelOf(report, report.procedure) : null);

/** The test that was requested, where the answer is about another one that runs in its place; null otherwise. */
export const testReplaced = (report) => (report?.rerouted && report.requested ? labelOf(report, report.requested) : null);

/** The tests that the answer names, in the order of the answer, each with the reason that the answer gives. */
export const testsNamed = (report) => (report?.alternative_tests || []).map((test) => ({
  test,
  label: labelOf(report, test),
  because: (report.recommendations || []).find((named) => named.test === test)?.because || null,
}));

/**
 * What stands under the tests that an answer names beside a reported finding. (After a stop the answer names the test
 * that fits the design, and the sentence does not stand there: that test is no choice made from a check of the data.)
 */
export const CHOOSING_AFTER_THE_CHECK =
  'A test that is named here does not make the assumption in question. It is not chosen for you. Choosing a test ' +
  'after its assumption check was seen can change its error rate: where you can, decide the test before you look at ' +
  'the data.';

/** The assumptions that apply to the test and were not assessed, each with the sentence of the answer. */
export const notAssessed = (report) => report?.not_evaluable || [];

/**
 * True only for an answer which says that the requested test does not run. No answer, and an answer without a verdict,
 * are no stop; and a finding of a check is none either, whatever its severity.
 */
export const doesNotRun = (report) => Boolean(report) && report.can_proceed === false;
