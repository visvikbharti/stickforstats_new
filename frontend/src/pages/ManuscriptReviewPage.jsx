/**
 * The page of the Analyzer
 * ========================
 * The "/manuscript-review" route. Hosts the ManuscriptAnalyzer component, which checks the
 * statistics that a manuscript reports.
 *
 * Created: February 2026
 */

import React from 'react';
import {
  Box,
  Container,
  Typography,
  Link,
  useTheme,
} from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import {
  VerifiedUser as VerifiedUserIcon,
} from '@mui/icons-material';
import ManuscriptAnalyzer from '../components/manuscript/ManuscriptAnalyzer';

function ManuscriptReviewPage() {
  const theme = useTheme();

  return (
    <Container maxWidth="lg" sx={{ py: 4 }}>
      {/* Hero Section */}
      <Box sx={{ textAlign: 'center', mb: 4 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, mb: 1 }}>
          <VerifiedUserIcon sx={{ fontSize: 36, color: theme.palette.primary.main }} />
          <Typography variant="h3" fontWeight={700}>
            Analyzer: checks of the statistics that a manuscript reports
          </Typography>
        </Box>
        <Typography variant="h6" color="text.secondary" sx={{ maxWidth: 650, mx: 'auto' }}>
          Reads the statistics that a manuscript reports, computes each p-value again from its reported statistic,
          and counts the points of a reporting checklist.
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>
          Have the raw data too?{' '}
          <Link component={RouterLink} to="/manuscript-verifier">
            Use the Verifier
          </Link>
          , which computes a reported test statistic again from the data.
        </Typography>
      </Box>

      {/* Main Analyzer */}
      <ManuscriptAnalyzer />
    </Container>
  );
}

export default ManuscriptReviewPage;
