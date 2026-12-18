/**
 * What a user declares about the data, because Guardian cannot see it in the values.
 *
 * Two statements: "every row is another subject", and, for the t-tests of two groups or of pairs
 * and for the ANOVA, "the outcome is a continuous measurement". Nothing is declared until the user declares it, and with nothing
 * declared a result reads "not verified".
 *
 * A declaration belongs to the data it was made for, and to the test and the columns that were
 * chosen then. With new data, another test or another column, nothing is declared.
 *
 * The request of the check carries what was declared, of what its test asks, and nothing more. A
 * paired test has its rows in pairs: it is asked for the outcome alone, and its request never says
 * that the rows are independent.
 */
import { useState } from 'react';

export const STATEMENTS = {
  rows: 'Every row is another subject',
  outcome: 'The outcome is a continuous measurement',
};

export const NOTHING_DECLARED = Object.freeze({ rows: false, outcome: false });

// What the check of each test of the pages asks its user, by the name under which Guardian is asked.
// It is what the check needs before it can answer "clear": a test of the backend puts this table to
// the check. The one-sample t-test needs the rows alone.
const ASKS = {
  one_sample_t: ['rows'],
  student_t: ['rows', 'outcome'],
  welch_t_test: ['rows', 'outcome'],
  one_way_anova: ['rows', 'outcome'],
  welch_anova: ['rows', 'outcome'],
  repeated_measures_anova: ['outcome'],
  paired_t: ['outcome'],
  mann_whitney: ['rows'],
  pearson: ['rows'],
  spearman: ['rows'],
  kendall: ['rows'],
  chi_square: ['rows'],
  linear_regression: ['rows'],
};

/** The statements that the check of this test asks for; none for a test that no page asks Guardian about. */
export const asksFor = (testType) => ASKS[testType] || [];

/** The options of a check request: what was declared, of what its test asks, and nothing more. */
export const declaredOptions = (testType, declared) => {
  const asks = asksFor(testType);
  return {
    ...(asks.includes('rows') && declared.rows ? { declaredIndependent: true } : {}),
    ...(asks.includes('outcome') && declared.outcome ? { outcomeType: 'continuous' } : {}),
  };
};

/** What a request that was sent declared, in the words of the statements. */
export const declaredInTheRequest = (sent) => {
  if (!sent) return [];
  return [
    ...(sent.declared_independent === true ? [STATEMENTS.rows] : []),
    ...(sent.outcome_type === 'continuous' ? [STATEMENTS.outcome] : []),
  ];
};

/**
 * The declaration of a tab: what is declared, and the function that declares. It holds for the
 * data and the selection (the test and the columns) it was made for; for any other, nothing is
 * declared.
 */
export const useDeclaration = (data, selection) => {
  const [made, setMade] = useState({ data, selection, declared: NOTHING_DECLARED });
  const declared = made.data === data && made.selection === selection ? made.declared : NOTHING_DECLARED;
  const declare = (name, value) => setMade({ data, selection, declared: { ...declared, [name]: Boolean(value) } });
  return [declared, declare];
};
