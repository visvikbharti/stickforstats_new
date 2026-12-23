/**
 * The repeated-measures ANOVA is not computed in the analysis hub.
 *
 * This tab sent the server a request that the server answered 400 and then computed the test in the browser, with a
 * correction that it applied when a quantity of its own was below 0.75: a choice by a preliminary quantity, which this
 * software does not make anywhere else. The computation has left. The repeated-measures ANOVA is computed by the server
 * on the page /modules/anova (the design "Repeated Measures"), with the Greenhouse-Geisser correction at every request
 * and with Guardian's checks beside the result. This tab points there.
 */
import React from 'react';
import { Alert, AlertTitle, Box, Button, Typography } from '@mui/material';

export const WHERE_IT_IS_COMPUTED = '/modules/anova';

const RepeatedMeasuresANOVA = () => (
  <Box data-testid="repeated-measures-is-computed-elsewhere">
    <Typography variant="h5" gutterBottom>Repeated Measures ANOVA</Typography>
    <Alert severity="info">
      <AlertTitle>This test is computed on another page</AlertTitle>
      The repeated-measures ANOVA is computed by the server on the ANOVA page, under the design "Repeated Measures":
      one column for each condition, one row for each subject. It is computed with the Greenhouse-Geisser correction,
      and Guardian's checks stand beside its result. Nothing is computed on this tab.
    </Alert>
    <Button variant="contained" component="a" href={WHERE_IT_IS_COMPUTED} sx={{ mt: 2 }}>
      Open the ANOVA page
    </Button>
  </Box>
);

export default RepeatedMeasuresANOVA;
