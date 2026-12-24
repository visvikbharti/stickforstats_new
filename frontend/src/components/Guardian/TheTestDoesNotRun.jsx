/**
 * What stands in the place of a result when Guardian's answer says that the requested test does not run.
 *
 * The reason is the server's sentence, word for word. It is never a finding on the distribution of the values: such a
 * finding is reported with the result.
 */
import React from 'react';
import { Alert, AlertTitle } from '@mui/material';
import { doesNotRun } from './theAnswer';

const TheTestDoesNotRun = ({ report, sx }) => {
  if (!doesNotRun(report)) return null;
  return (
    <Alert severity="warning" sx={{ mb: 3, ...sx }} data-testid="the-test-does-not-run">
      <AlertTitle>No result is shown: this test does not run on this request</AlertTitle>
      {report.guardian_status?.message}
    </Alert>
  );
};

export default TheTestDoesNotRun;
