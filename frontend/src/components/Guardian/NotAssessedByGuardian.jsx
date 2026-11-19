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
 */
const NotAssessedByGuardian = ({ analysis, sx }) => (
  <Alert severity="info" sx={{ mb: 3, ...sx }} data-testid="not-assessed-by-guardian">
    <Typography variant="body2">
      <strong>This analysis is {NOT_ASSESSED_BY_GUARDIAN}.</strong> {analysis} is not one of the procedures
      Guardian has rules for, so none of its assumptions was checked.
    </Typography>
  </Alert>
);

export default NotAssessedByGuardian;
