/**
 * What the Guardian check is asked for each kind of t-test of this module: the test that is
 * computed, under that test's own name, on the columns it is computed on.
 *
 * - One sample: the one-sample test, with the mean that it is compared with.
 * - Two samples: Student's pooled-variance test when "Assume equal variances" is on, Welch's when
 *   it is off. ("t_test" is Welch's test; sending it for the pooled test left the equal-variance
 *   assumption out of the check.)
 * - Paired: BOTH columns as a paired t-test. The differences used to be sent as one column under
 *   "t_test", so the check never saw that the design was paired. Choosing the paired test is read
 *   by the server as the statement that the rows are pairs, and its report says so.
 */
export const guardianRequestForTTest = (testType, equalVariance, data1, data2, populationMean = 0) => {
  if (testType === 'one-sample') {
    return { data: data1, testType: 'one_sample_t', options: Number.isFinite(populationMean) ? { mu0: populationMean } : {} };
  }
  if (testType === 'paired') {
    return { data: { first: data1, second: data2 }, testType: 'paired_t', options: { design: 'paired' } };
  }
  return {
    data: { group1: data1, group2: data2 },
    testType: equalVariance ? 'student_t' : 'welch_t_test',
    options: {}
  };
};
