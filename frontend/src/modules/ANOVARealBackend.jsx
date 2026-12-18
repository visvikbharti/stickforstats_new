/**
 * ANOVA Module with REAL Backend Integration - PROFESSIONAL UI
 * =============================================================
 * Uses actual backend calculations with 50 decimal precision
 * Now with Professional UI featuring dark mode, gradients, and glass effects
 */

import React, { useState } from 'react';
import { Typography, TextField, Button, Grid,
  Card, CardContent, Alert, CircularProgress, Box, Divider,
  Chip, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, IconButton, Tooltip,
  Fade, Zoom, Grow
} from '@mui/material';
import {
  Calculate, Clear, Add, Remove,
  Assessment as AssessmentIcon
} from '@mui/icons-material';
import { HighPrecisionStatisticalService } from '../services/HighPrecisionStatisticalService';
import ProfessionalContainer from '../components/common/ProfessionalContainer';
import { useNavigate } from 'react-router-dom';

import GuardiansAnswer from '../components/Guardian/GuardiansAnswer';
import TheTestDoesNotRun from '../components/Guardian/TheTestDoesNotRun';
import { doesNotRun } from '../components/Guardian/theAnswer';
import { RANK_TESTS_PAGE, handOverTo } from '../components/Guardian/whereATestRuns';

const ANOVARealBackend = () => {
  const navigate = useNavigate();
  // Get dark mode state from local storage
  const [darkMode] = useState(() => {
    const saved = localStorage.getItem('professionalDarkMode');
    return saved ? JSON.parse(saved) : false;
  });
  const [animationKey, setAnimationKey] = useState(0);

  // State for groups
  const [groups, setGroups] = useState([
    { name: 'Group 1', data: '' },
    { name: 'Group 2', data: '' },
    { name: 'Group 3', data: '' }
  ]);

  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState(null);
  // What Guardian is asked about the submitted groups (the route computes Welch's ANOVA for a one-way
  // request), and its answer to it.
  const [guardianRequest, setGuardianRequest] = useState(null);
  const [guardianReport, setGuardianReport] = useState(null);
  const [effectSizes, setEffectSizes] = useState(null);
  const [error, setError] = useState(null);

  // Service instance
  const service = new HighPrecisionStatisticalService();

  // Parse data helper
  const parseData = (dataString) => {
    if (!dataString.trim()) return [];
    return dataString
      .split(',')
      .map(val => parseFloat(val.trim()))
      .filter(val => !isNaN(val));
  };

  // Add/remove group
  const addGroup = () => {
    setGroups([...groups, { name: `Group ${groups.length + 1}`, data: '' }]);
  };

  const removeGroup = (index) => {
    if (groups.length > 2) {
      setGroups(groups.filter((_, i) => i !== index));
    }
  };

  // Update group data
  const updateGroupData = (index, data) => {
    const newGroups = [...groups];
    newGroups[index].data = data;
    setGroups(newGroups);
  };

  // Load example data (Real medical study)
  const loadExampleData = () => {
    setGroups([
      { name: 'Control', data: '120, 125, 130, 128, 132, 127, 131' },
      { name: 'Treatment A', data: '140, 138, 142, 145, 139, 143, 141' },
      { name: 'Treatment B', data: '135, 133, 137, 134, 136, 138, 135' }
    ]);
    setAnimationKey(prev => prev + 1); // Trigger re-animation
  };

  // Perform REAL ANOVA calculation
  const performRealANOVA = async () => {
    setLoading(true);
    setError(null);
    setResults(null);
    setGuardianRequest(null);
    setEffectSizes(null);

    try {
      // Parse all group data
      const groupsData = groups.map(g => parseData(g.data)).filter(g => g.length > 0);

      if (groupsData.length < 2) {
        throw new Error('At least 2 groups with data are required');
      }
      setGuardianRequest({ data: groupsData, testType: 'welch_anova', alpha: 0.05, options: { design: 'between' } });

      // Call REAL backend API
      const response = await service.performANOVA({
        groups: groupsData,
        anovaType: 'one_way',
        options: {
          check_assumptions: true,
          calculate_effect_sizes: true
        }
      });

      // Extract results
      setResults(response.high_precision_result);
      setEffectSizes(response.effect_sizes);

      // Log precision
      // High precision results received

    } catch (err) {
      setError(err.message || 'ANOVA calculation failed');
    } finally {
      setLoading(false);
    }
  };

  // A rank test that Guardian's answer names runs on the page of the rank tests, on the submitted groups.
  const handOver = (test) => handOverTo(test, {
    groups: Object.fromEntries((guardianRequest?.data || []).map((values, i) => [`Group ${i + 1}`, values])),
  }, 'ANOVA');

  // Render results with 50 decimal precision
  const renderResults = () => {
    if (!results) return null;

    // The backend serializes the high-precision p-value as a STRING (e.g.
    // "0.177978515625"). Calling .toFixed() on it throws, which crashed the
    // whole results panel for any ANOVA with p >= 0.001 -- the demo data is
    // strongly significant so it took the "<0.001" branch and hid the bug.
    const pValue = Number(results.p_value);
    const pDisplay = Number.isFinite(pValue)
      ? (pValue < 0.001 ? '<0.001' : pValue.toFixed(6))
      : 'N/A';

    return (
      <Zoom in timeout={600}>
        <Card sx={{ mt: 3 }}>
          <CardContent>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
            <Typography variant="h6" color="primary">
              📊 ANOVA Results (50 Decimal Precision)
            </Typography>
          </Box>
          <Divider sx={{ mb: 2 }} />

          <TableContainer>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>Source</TableCell>
                  <TableCell align="right">SS</TableCell>
                  <TableCell align="right">df</TableCell>
                  <TableCell align="right">MS</TableCell>
                  <TableCell align="right">F</TableCell>
                  <TableCell align="right">p-value</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                <TableRow>
                  <TableCell>Between Groups</TableCell>
                  <TableCell align="right">
                    <Tooltip title={results.ss_between}>
                      <span>{String(results.ss_between).substring(0, 10)}...</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell align="right">{results.df_between}</TableCell>
                  <TableCell align="right">
                    <Tooltip title={results.ms_between}>
                      <span>{String(results.ms_between).substring(0, 10)}...</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell align="right">
                    <Box>
                      <Typography variant="body2" sx={{
                        fontFamily: 'monospace',
                        color: 'primary.main',
                        fontWeight: 700
                      }}>
                        {String(results.f_statistic).substring(0, 15)}...
                      </Typography>
                      <Chip
                        label={`${String(results.f_statistic).split('.')[1]?.length || 0} decimals`}
                        size="small"
                        color="success"
                      />
                    </Box>
                  </TableCell>
                  <TableCell align="right">
                    <Typography
                      variant="body2"
                      color={pValue < 0.05 ? 'error' : 'textPrimary'}
                    >
                      {pDisplay}
                    </Typography>
                  </TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Within Groups</TableCell>
                  <TableCell align="right">
                    <Tooltip title={results.ss_within}>
                      <span>{String(results.ss_within).substring(0, 10)}...</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell align="right">{results.df_within}</TableCell>
                  <TableCell align="right">
                    <Tooltip title={results.ms_within}>
                      <span>{String(results.ms_within).substring(0, 10)}...</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell align="right">—</TableCell>
                  <TableCell align="right">—</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell><strong>Total</strong></TableCell>
                  <TableCell align="right">
                    <strong>{String(results.ss_total).substring(0, 10)}...</strong>
                  </TableCell>
                  <TableCell align="right">
                    <strong>{results.df_total}</strong>
                  </TableCell>
                  <TableCell align="right">—</TableCell>
                  <TableCell align="right">—</TableCell>
                  <TableCell align="right">—</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </TableContainer>

          {/* Interpretation */}
          <Alert severity={pValue < 0.05 ? "success" : "info"} sx={{ mt: 2 }}>
            <Typography variant="body2">
              <strong>Interpretation:</strong> {
                pValue < 0.05
                  ? `There IS a significant difference between groups (p = ${pDisplay})`
                  : `There is NO significant difference between groups (p = ${pDisplay})`
              }
            </Typography>
          </Alert>
        </CardContent>
      </Card>
    </Zoom>
    );
  };

  // Render effect sizes
  const renderEffectSizes = () => {
    if (!effectSizes) return null;

    return (
      <Grow in timeout={1000}>
        <Card sx={{ mt: 3 }}>
          <CardContent>
          <Typography variant="h6" gutterBottom color="primary">
            📈 Effect Sizes (50 Decimal Precision)
          </Typography>
          <Divider sx={{ mb: 2 }} />

          <Grid container spacing={2}>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Eta-squared (η²)</Typography>
              <Typography variant="h6" sx={{
                fontFamily: 'monospace',
                color: 'primary.main',
                fontWeight: 700
              }}>
                {String(effectSizes.eta_squared).substring(0, 10)}...
              </Typography>
              <Chip
                label={effectSizes.eta_squared > 0.14 ? "Large" : effectSizes.eta_squared > 0.06 ? "Medium" : "Small"}
                color="primary"
                size="small"
              />
            </Grid>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Omega-squared (ω²)</Typography>
              <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                {String(effectSizes.omega_squared).substring(0, 10)}...
              </Typography>
            </Grid>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Partial η²</Typography>
              <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                {String(effectSizes.partial_eta_squared || effectSizes.eta_squared).substring(0, 10)}...
              </Typography>
            </Grid>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Cohen's f</Typography>
              <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                {String(effectSizes.cohen_f || 'N/A').substring(0, 10)}
              </Typography>
            </Grid>
          </Grid>
        </CardContent>
      </Card>
    </Grow>
    );
  };

  return (
    <ProfessionalContainer
      title={
        <Typography variant="h4" sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center'
        }}>
          <AssessmentIcon sx={{ mr: 2, fontSize: 40 }} />
          ANOVA Analysis
          <Chip
            label="50-decimal precision"
            color="success"
            size="small"
            sx={{ ml: 2 }}
          />
        </Typography>
      }
      gradient="secondary"
      enableGlassMorphism={true}
    >
      <Typography variant="body1" color="text.secondary" paragraph align="center">
        Assumption-First Approach: Check assumptions before running analysis
      </Typography>

        {/* Group inputs */}
        <Fade in timeout={600} key={animationKey}>
          <Grid container spacing={2}>
          {groups.map((group, index) => (
            <Grid item xs={12} key={index}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <TextField
                  fullWidth
                  label={group.name}
                  placeholder="Enter comma-separated values"
                  value={group.data}
                  onChange={(e) => updateGroupData(index, e.target.value)}
                  multiline
                  rows={2}
                />
                {groups.length > 2 && (
                  <IconButton onClick={() => removeGroup(index)} color="error">
                    <Remove />
                  </IconButton>
                )}
              </Box>
            </Grid>
          ))}
        </Grid>
        </Fade>

        {/* Action buttons */}
        <Box sx={{ mt: 3, display: 'flex', gap: 2, flexWrap: 'wrap' }}>
          <Button
            variant="outlined"
            startIcon={<Add />}
            onClick={addGroup}
          >
            Add Group
          </Button>
          <Button
            variant="outlined"
            onClick={loadExampleData}
          >
            Load Medical Example
          </Button>
          <Button
            variant="contained"
            startIcon={<Calculate />}
            onClick={performRealANOVA}
            disabled={loading || groups.every(g => !g.data)}
            size="large"
          >
            Run ANOVA (Real Backend)
          </Button>
          <Button
            variant="outlined"
            startIcon={<Clear />}
            onClick={() => {
              setGroups([
                { name: 'Group 1', data: '' },
                { name: 'Group 2', data: '' },
                { name: 'Group 3', data: '' }
              ]);
              setResults(null);
              setGuardianRequest(null);
              setEffectSizes(null);
              setError(null);
            }}
          >
            Clear All
          </Button>
        </Box>

        {/* Loading */}
        {loading && (
          <Box sx={{ textAlign: 'center', mt: 3 }}>
            <CircularProgress />
            <Typography variant="body2" sx={{ mt: 2 }}>
              Calculating with 50 decimal precision...
            </Typography>
          </Box>
        )}

        {/* Error */}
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

        {/* Results */}
        {!doesNotRun(guardianReport) && renderResults()}
        {!doesNotRun(guardianReport) && renderEffectSizes()}

        {/* Proof of real backend */}
        {results && (
          <Grow in timeout={1200}>
            <Alert severity="success" sx={{ mt: 3 }}>
              <Typography variant="body2">
                ✅ This calculation used the REAL backend API with 50 decimal precision.
                Computed by the backend. The F-statistic came back with{' '}
                {results.f_statistic == null
                  ? 'no value (the test is undefined on these data)'
                  : `${String(results.f_statistic).split('.')[1]?.length || 0} decimal places`}.
              </Typography>
            </Alert>
          </Grow>
        )}
    </ProfessionalContainer>
  );
};

export default ANOVARealBackend;