/**
 * The page of the advanced tests, at /statistics/advanced-tests, for a visitor with or without an account.
 *
 * It computes tests on values that the visitor types, and nothing on it belongs to an account, so it asks for none.
 * It has an entry of its own in the route table, which ranks above '/statistics/*': the other pages under that
 * address are sample views and keep the guard of their entry.
 */
import React from 'react';
import { Container, Paper } from '@mui/material';
import AdvancedStatisticalTests from '../../components/statistics/AdvancedStatisticalTests';

const AdvancedTestsPage = () => (
  <Container maxWidth="lg" sx={{ mt: 4, mb: 4 }}>
    <Paper sx={{ p: 2 }}>
      <AdvancedStatisticalTests />
    </Paper>
  </Container>
);

export default AdvancedTestsPage;
