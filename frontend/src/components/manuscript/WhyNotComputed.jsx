import React from 'react';
import { Alert, Box, Typography } from '@mui/material';

/**
 * Why a reported result was not computed again: the cases that occurred, each with the two sentences of the answer, what
 * happened and what a user can do. No claim in the text, no data for a claim, an analysis that is not supported, a step
 * that failed: they look alike without it.
 */
const WhyNotComputed = ({ cases }) => {
  if (!cases || cases.length === 0) return null;
  return (
    <Alert severity="warning" sx={{ mb: 3 }} data-testid="why-not-computed">
      {cases.map((each) => (
        <Box key={each.case} sx={{ '& + &': { mt: 1.5 } }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {each.message}
            {each.claims.length > 0 && ` (${each.claims.join(', ')})`}
          </Typography>
          <Typography variant="body2">{each.what_to_do}</Typography>
        </Box>
      ))}
    </Alert>
  );
};

export default WhyNotComputed;
