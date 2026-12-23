/**
 * Manuscript Verifier Page — Journal Integration (Pillar 2)
 * =========================================================
 * The "/manuscript-verifier" route. Hosts the BundleVerifier component: an editor
 * uploads a whole submission (manuscript + supplements + raw data + figure images)
 * and the platform re-runs the authors' statistical tests on their own data,
 * surfacing per-claim verdicts and citation-content conflicts.
 *
 * Distinct from "/manuscript-review" (ManuscriptAnalyzer), which is the
 * single-file, internal-consistency (statcheck-style) review.
 *
 * Created: 2026-06-29
 */

import React from 'react';
import { Box, Container, Typography, Link, useTheme } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import { FactCheck as FactCheckIcon } from '@mui/icons-material';
import BundleVerifier from '../components/manuscript/BundleVerifier';
import { NOT_EVALUATED } from '../components/manuscript/whatIsTaken';

// The guide for researchers: how to prepare a table, the rules of the match, the designs, and what the page cannot do.
export const THE_GUIDE = 'https://github.com/visvikbharti/stickforstats_new/blob/main/docs/VERIFIER_GUIDE.md';

function ManuscriptVerifierPage() {
  const theme = useTheme();

  return (
    <Container maxWidth="lg" sx={{ py: 4 }}>
      <Box sx={{ textAlign: 'center', mb: 4 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, mb: 1 }}>
          <FactCheckIcon sx={{ fontSize: 36, color: theme.palette.primary.main }} />
          <Typography variant="h3" fontWeight={700}>
            Verifier: reported test statistics computed again from uploaded data
          </Typography>
        </Box>
        <Typography variant="h6" color="text.secondary" sx={{ maxWidth: 720, mx: 'auto' }}>
          Upload a manuscript with its tables of data. Where a sentence of the text can be matched to columns of a
          table, the Verifier computes the reported test statistic again and says whether the two agree.
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5, maxWidth: 720, mx: 'auto' }} data-testid="not-evaluated">
          {NOT_EVALUATED}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>
          No raw data to attach?{' '}
          <Link component={RouterLink} to="/manuscript-review">
            Use the Analyzer
          </Link>
          , which computes each reported p-value again from its reported statistic.
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }} data-testid="the-guide-to-the-verifier">
          How to prepare a table, how a result is matched to its columns, and which designs can be computed again:{' '}
          <Link href={THE_GUIDE} target="_blank" rel="noopener noreferrer">
            the guide for researchers
          </Link>
          . A match cannot be corrected on this page.
        </Typography>
      </Box>

      <BundleVerifier />
    </Container>
  );
}

export default ManuscriptVerifierPage;
