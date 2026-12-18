/**
 * T-Test Module with REAL Backend Integration - PROFESSIONAL UI
 * ==============================================================
 * This module uses actual backend calculations with 50-decimal precision
 * Now with Professional UI featuring dark mode, gradients, and glass effects
 */

import React, { useState } from 'react';
import {
  Paper, Typography, TextField, Button, Grid,
  Card, CardContent, Alert, CircularProgress, Box,
  FormControl, InputLabel, Select, MenuItem, Divider,
  Chip, Fade, Zoom, Grow
} from '@mui/material';
import {
  Calculate, Clear,
  TrendingUp as TrendingUpIcon,
  Assessment as AssessmentIcon
} from '@mui/icons-material';
import { HighPrecisionStatisticalService } from '../services/HighPrecisionStatisticalService';
import ProfessionalContainer from '../components/common/ProfessionalContainer';
import { useNavigate } from 'react-router-dom';

import GuardiansAnswer from '../components/Guardian/GuardiansAnswer';
import TheTestDoesNotRun from '../components/Guardian/TheTestDoesNotRun';
import { doesNotRun } from '../components/Guardian/theAnswer';
import { RANK_TESTS_PAGE, handOverTo } from '../components/Guardian/whereATestRuns';
import { isSignificant, formatPValue } from '../utils/formatStats';
import { formatDegreesOfFreedom } from '../utils/degreesOfFreedom';
import { pairedRows, leftOutSentence } from './pairedRows';

/**
 * "N decimal places" for a 50-digit decimal STRING from the backend -- and an em dash when there
 * is no statistic. This used to be `results.t_statistic.split('.')[1]?.length || 0`, which throws
 * on null: a white screen the moment the backend honestly reported that t did not exist.
 */
const decimalPlacesLabel = (value) => {
  if (value === null || value === undefined) return 'no statistic';
  const decimals = String(value).split('.')[1]?.length || 0;
  return `${decimals} decimal places`;
};

/**
 * `null < 0.05` is TRUE in JavaScript, so a missing p-value used to render as "Significant".
 */
const significanceLabel = (pValue) => {
  const verdict = isSignificant(Number(pValue));
  if (pValue === null || pValue === undefined || verdict === null) return 'No p-value';
  return verdict ? 'Significant' : 'Not Significant';
};

/**
 * What Guardian is asked: the test that the route computes for this page, by its name, on the columns
 * it is computed on. For two samples that is Welch's t-test; one sample is compared with 0, because
 * the page sends no other value.
 */
export const guardianRequestOfThePage = (testType, data1, data2) => {
  if (testType === 'one_sample') return { data: data1, testType: 'one_sample_t', alpha: 0.05, options: { mu0: 0 } };
  if (testType === 'paired') return { data: [data1, data2], testType: 'paired_t', alpha: 0.05, options: { design: 'paired' } };
  return { data: { 'Sample 1': data1, 'Sample 2': data2 }, testType: 'welch_t_test', alpha: 0.05, options: { design: 'independent' } };
};

const TTestRealBackend = () => {
  const navigate = useNavigate();
  // Data state
  const [sample1, setSample1] = useState('');
  const [sample2, setSample2] = useState('');
  const [testType, setTestType] = useState('two_sample');
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState(null);
  const [testName, setTestName] = useState(null);
  const [error, setError] = useState(null);
  // What Guardian is asked about the submitted samples, and its answer to it.
  const [guardianRequest, setGuardianRequest] = useState(null);
  const [guardianReport, setGuardianReport] = useState(null);
  // The sentence on the rows of a paired test that were left out, when some were.
  const [rowsNote, setRowsNote] = useState(null);
  const [animationKey, setAnimationKey] = useState(0);

  // Get dark mode state from local storage
  const [darkMode] = useState(() => {
    const saved = localStorage.getItem('professionalDarkMode');
    return saved ? JSON.parse(saved) : false;
  });

  // Service instance
  const service = new HighPrecisionStatisticalService();

  // Parse data helper
  const parseData = (dataString) => {
    if (!dataString.trim()) return null;
    return dataString
      .split(',')
      .map(val => parseFloat(val.trim()))
      .filter(val => !isNaN(val));
  };

  // Load example data (REAL data, not simulated)
  const loadExampleData = () => {
    // Medical study: Blood pressure control vs treatment
    setSample1('120, 125, 130, 128, 132, 127, 131, 129, 126, 133');
    setSample2('140, 138, 142, 145, 139, 143, 141, 144, 137, 146');
    setAnimationKey(prev => prev + 1); // Trigger re-animation
  };

  // Perform REAL calculation using backend
  const performRealCalculation = async () => {
    setLoading(true);
    setError(null);
    setResults(null);
    setTestName(null);
    setGuardianRequest(null);
    setRowsNote(null);

    try {
      // A paired test is computed on rows: entry i of sample 1 with entry i of sample 2. A row
      // with one value only is left out as a whole, and the page says how many were.
      const paired = testType === 'paired' ? pairedRows(sample1, sample2) : null;
      const data1 = paired ? paired.data1 : parseData(sample1);
      const data2 = paired ? paired.data2 : parseData(sample2);

      if (paired && paired.data1.length < 2) {
        throw new Error('A paired test needs at least 2 complete pairs: rows in which both samples have a value.');
      }
      if (!data1 || data1.length < 2) {
        throw new Error('Sample 1 must have at least 2 values');
      }
      if (testType !== 'one_sample' && (!data2 || data2.length < 2)) {
        throw new Error('Sample 2 must have at least 2 values');
      }
      setGuardianRequest(guardianRequestOfThePage(testType, data1, data2));

      // Call REAL backend API with 50 decimal precision
      const response = await service.performTTest({
        data1: data1,
        data2: data2,
        test_type: testType,
        options: {
          check_assumptions: true,
          validate_results: true,
          compare_standard: true
        }
      });

      // Extract high-precision results
      setResults(response.high_precision_result);
      // the answer names the test that ran: Welch's for two samples, unless it was asked otherwise
      setTestName(typeof response.test_name === 'string' ? response.test_name : null);
      setRowsNote(paired ? leftOutSentence(paired) : null);

      // Show precision achieved
      // High precision results achieved

    } catch (err) {
      setError(err.message || 'Calculation failed');
    } finally {
      setLoading(false);
    }
  };

  // Render results with 50 decimal precision
  const renderResults = () => {
    if (!results || doesNotRun(guardianReport)) return null;

    return (
      <Fade in timeout={800}>
        <Card sx={{ mt: 3 }}>
          <CardContent>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                <AssessmentIcon sx={{ mr: 1, color: 'primary.main' }} />
                <Typography variant="h6">
                  Results (50 Decimal Precision)
                </Typography>
              </Box>
              {testName && (
                <Typography variant="body2" color="textSecondary" data-testid="test-that-ran">
                  Test: {testName}
                </Typography>
              )}
            </Box>
            <Divider sx={{ mb: 2 }} />

          <Grid container spacing={2}>
            <Grid item xs={12} md={6}>
              <Zoom in timeout={600}>
                <Paper sx={{ p: 2 }}>
                  <Typography variant="body2" color="textSecondary">
                    T-Statistic
                  </Typography>
                  <Typography variant="h6" sx={{
                    fontFamily: 'monospace',
                    wordBreak: 'break-all',
                    color: 'primary.main',
                    fontWeight: 700
                  }}>
                    {results.t_statistic ?? '\u2014'}
                  </Typography>
                  {/* `results.t_statistic.split(...)` threw a TypeError -- a white screen -- the
                      moment the backend honestly reported a null statistic (identical constant
                      groups: t = 0/0). */}
                  <Chip
                    label={decimalPlacesLabel(results.t_statistic)}
                    color="success"
                    size="small"
                    sx={{ mt: 1 }}
                  />
                </Paper>
              </Zoom>
            </Grid>

            <Grid item xs={12} md={6}>
              <Zoom in timeout={800}>
                <Paper sx={{ p: 2 }}>
                  <Typography variant="body2" color="textSecondary">
                    P-Value
                  </Typography>
                  <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                    {formatPValue(results.p_value)}
                  </Typography>
                  <Chip
                    label={significanceLabel(results.p_value)}
                    color={
                      isSignificant(Number(results.p_value)) === null
                        ? 'default'
                        : isSignificant(Number(results.p_value))
                          ? 'success'
                          : 'warning'
                    }
                    size="small"
                    sx={{ mt: 1 }}
                  />
                </Paper>
              </Zoom>
            </Grid>

            <Grid item xs={12} md={6}>
              <Typography variant="body2" color="textSecondary">
                Mean Difference
              </Typography>
              <Typography variant="body1">
                {results.mean_difference || 'N/A'}
              </Typography>
            </Grid>

            <Grid item xs={12} md={6}>
              <Typography variant="body2" color="textSecondary">
                Degrees of Freedom
              </Typography>
              <Typography variant="body1">
                {formatDegreesOfFreedom(results.degrees_of_freedom ?? results.df)}
              </Typography>
            </Grid>

            <Grid item xs={12} md={6}>
              <Typography variant="body2" color="textSecondary">
                Confidence Interval (95%)
              </Typography>
              <Typography variant="body1">
                [{results.ci_lower || 'N/A'}, {results.ci_upper || 'N/A'}]
              </Typography>
            </Grid>

            <Grid item xs={12} md={6}>
              <Typography variant="body2" color="textSecondary">
                Effect Size (Cohen's d)
              </Typography>
              <Typography variant="body1">
                {results.effect_size || 'N/A'}
              </Typography>
            </Grid>
          </Grid>

          {/* Show comparison with standard precision */}
          {results.comparison && (
            <Alert severity="info" sx={{ mt: 2 }}>
              <Typography variant="body2">
                <strong>Precision Improvement:</strong> {results.comparison.decimal_places_gained} additional decimal places
                compared to standard double precision
              </Typography>
            </Alert>
          )}
        </CardContent>
      </Card>
    </Fade>
    );
  };

  // A rank test that Guardian's answer names runs on the page of the rank tests, on the submitted samples.
  const handOver = (test) => handOverTo(test, {
    groups: guardianRequest && !Array.isArray(guardianRequest.data) ? guardianRequest.data : {},
    pairs: guardianRequest?.testType === 'paired_t' ? guardianRequest.data : null,
  }, 't-test');

  return (
    <ProfessionalContainer
      title={
        <Typography variant="h4" sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center'
        }}>
          <TrendingUpIcon sx={{ mr: 2, fontSize: 40 }} />
          T-Test Analysis
          <Chip
            label="50-decimal precision"
            color="success"
            size="small"
            sx={{ ml: 2 }}
          />
        </Typography>
      }
      gradient="primary"
      enableGlassMorphism={true}
    >
      <Typography variant="body1" color="text.secondary" paragraph align="center">
        Using actual backend calculations, NOT simulations
      </Typography>

        <Grid container spacing={3}>
          {/* Test configuration */}
          <Grid item xs={12} md={4}>
            <FormControl fullWidth>
              <InputLabel>Test Type</InputLabel>
              <Select value={testType} onChange={(e) => setTestType(e.target.value)}>
                <MenuItem value="one_sample">One Sample</MenuItem>
                <MenuItem value="two_sample">Two Sample (Independent)</MenuItem>
                <MenuItem value="paired">Paired</MenuItem>
              </Select>
            </FormControl>
          </Grid>

          {/* Sample 1 input */}
          <Grid item xs={12} md={testType === 'one_sample' ? 8 : 6}>
            <TextField
              fullWidth
              multiline
              rows={3}
              label="Sample 1 (comma-separated)"
              value={sample1}
              onChange={(e) => setSample1(e.target.value)}
              placeholder="e.g., 23.5, 24.1, 22.8, 25.3"
            />
          </Grid>

          {/* Sample 2 input */}
          {testType !== 'one_sample' && (
            <Grid item xs={12} md={6}>
              <TextField
                fullWidth
                multiline
                rows={3}
                label="Sample 2 (comma-separated)"
                value={sample2}
                onChange={(e) => setSample2(e.target.value)}
                placeholder="e.g., 21.2, 20.8, 22.1, 21.5"
              />
            </Grid>
          )}

          {/* Action buttons */}
          <Grid item xs={12}>
            <Box sx={{ display: 'flex', gap: 2 }}>
              <Button
                variant="contained"
                startIcon={<Calculate />}
                onClick={performRealCalculation}
                disabled={loading || !sample1}
                size="large"
              >
                Calculate (Real Backend)
              </Button>
              <Button
                variant="outlined"
                onClick={loadExampleData}
              >
                Load Example
              </Button>
              <Button
                variant="outlined"
                startIcon={<Clear />}
                onClick={() => {
                  setSample1('');
                  setSample2('');
                  setResults(null);
                  setTestName(null);
                  setError(null);
                  setGuardianRequest(null);
                  setRowsNote(null);
                }}
                sx={{
                  borderWidth: 2,
                  '&:hover': {
                    borderWidth: 2,
                    transform: 'rotate(180deg)',
                    transition: 'transform 0.3s'
                  }
                }}
              >
                Clear
              </Button>
            </Box>
          </Grid>
        </Grid>

        {/* Loading indicator */}
        {loading && (
          <Box sx={{ textAlign: 'center', mt: 3 }}>
            <CircularProgress />
            <Typography variant="body2" sx={{ mt: 2 }}>
              Calculating with 50 decimal precision...
            </Typography>
          </Box>
        )}

        {/* Error display */}
        {rowsNote && (
          <Alert severity="info" sx={{ mt: 3 }}>
            {rowsNote}
          </Alert>
        )}

        {error && (
          <Alert severity="error" sx={{ mt: 3 }}>
            {error}
          </Alert>
        )}

        {/* Guardian's answer about the test that this page computes */}
        {guardianRequest && (
          <>
            <GuardiansAnswer
              sx={{ mt: 3 }}
              request={guardianRequest}
              onAnswer={setGuardianReport}
              onSelectAlternative={(test) => navigate(RANK_TESTS_PAGE, { state: handOver(test) })}
              runsHere={(test) => Boolean(handOver(test))}
            />
            <TheTestDoesNotRun report={guardianReport} />
          </>
        )}

        {/* Results display */}
        {renderResults()}

        {/* Proof of real backend */}
        {results && (
          <Grow in timeout={1200}>
            <Alert severity="success" sx={{ mt: 3 }}>
              <Typography variant="body2">
                ✅ This calculation used the REAL backend API with 50 decimal precision.
                No Math.random() or simulations were used.
              </Typography>
            </Alert>
          </Grow>
        )}
    </ProfessionalContainer>
  );
};

export default TTestRealBackend;