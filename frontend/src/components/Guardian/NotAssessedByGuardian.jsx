/**
 * The line that an analysis shows when it is not one of Guardian's procedures.
 *
 * Guardian has rules for the procedures of its registry and for nothing else. A page that shows the
 * result of another analysis (a MANOVA, a mixed model, a Bayesian test, ...) shows this line and no
 * Guardian panel, badge, score or verdict: none of them would say anything about that analysis.
 *
 * The words are the server's. NOT_ASSESSED_BY_GUARDIAN is what it sends as `guardian.status`
 * (backend/core/guardian/scope.py), and a test on the server side compares the two.
 */

import React from 'react';
import { Alert, Typography } from '@mui/material';

export const NOT_ASSESSED_BY_GUARDIAN = 'not assessed by Guardian';

/** True for an answer of the server that carries the marker in place of a Guardian report. */
export const isNotAssessed = (answer) =>
  Boolean(answer && typeof answer === 'object' && answer.guardian && answer.guardian.assessed === false);

/**
 * @param {string} analysis - the analysis, as the subject of a sentence: "A MANOVA", "A mixed model"
 * @param {Object} [answer] - an answer of the server. When it is given, the line shows only if that
 *   answer carries the marker: the page then says what the server said, and nothing of its own.
 *   Without it the line always shows (a page whose analysis the check is never asked about).
 */
const NotAssessedByGuardian = ({ analysis, answer, sx }) => {
  if (answer !== undefined && !isNotAssessed(answer)) {
    return null;
  }
  return (
    <Alert severity="info" sx={{ mb: 3, ...sx }} data-testid="not-assessed-by-guardian">
      <Typography variant="body2">
        <strong>This analysis is {NOT_ASSESSED_BY_GUARDIAN}.</strong> {analysis} is not one of the procedures
        Guardian has rules for, so none of its assumptions was checked.
      </Typography>
    </Alert>
  );
};

/**
 * The line under a table of tests that Guardian does not assess. It shows only when the answer the
 * table was made from carries the marker. A page may show a Guardian panel for one result (Guardian's
 * own check of a column) and this line for another (a table of normality tests on request): they are
 * two results, and each says what holds for it.
 *
 * @param {Object} answer - the answer of the server behind the table
 */
export const TestsOfThisTableNotAssessed = ({ answer, sx }) => {
  if (!isNotAssessed(answer)) {
    return null;
  }
  return (
    <Typography
      variant="caption"
      color="text.secondary"
      sx={{ display: 'block', mt: 1, ...sx }}
      data-testid="table-not-assessed-by-guardian"
    >
      The tests in this table are {NOT_ASSESSED_BY_GUARDIAN}.
    </Typography>
  );
};

/**
 * The line of a matrix of correlations. Guardian is asked about one pair of columns at a time, on the
 * tab where the pair is chosen; for a matrix nobody asked it, and the page says so.
 */
export const PairsOfTheMatrixNotAsked = ({ sx }) => (
  <Typography
    variant="caption"
    color="text.secondary"
    sx={{ display: 'block', mt: 1, ...sx }}
    data-testid="the-pairs-were-not-put-to-guardian"
  >
    Guardian was not asked about the pairs of this matrix. To have the assumptions of a pair checked, choose its two
    columns for a single correlation.
  </Typography>
);

export default NotAssessedByGuardian;
