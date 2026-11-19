/**
 * How the genomics results name the test of a gene.
 *
 * Every gene of an analysis gets the same test: Guardian decides once for the whole matrix, and
 * the answer names the test by its key in Guardian's registry. A gene whose values do not allow
 * the test (no variation in either group, fewer than two values in a group) is not computed, and
 * the answer carries the reason.
 */

const TEST_NAMES = {
  welch_t: "Welch's t-test",
};

/** The name of a test for a reader. A key this page has no name for is shown as it is. */
export const nameOfTest = (key) => TEST_NAMES[key] || key;

/** The tooltip of a gene's test: the test that ran, or why none could. */
export const describeTestUsed = ({ test_used: testUsed, test_failed: failed, test_failure_reason: reason }) =>
  failed ? `Not computed: ${reason || 'no reason was given'}` : `${nameOfTest(testUsed)}, as for every gene`;
