/**
 * ANOVA Analysis
 * ==============
 * The page sends the groups to the server and shows the answer: a statistic and an estimate with
 * six significant digits, a p-value as Guardian's panel prints one.
 */

import React, { useState } from 'react';
import { Typography, TextField, Button, Grid,
  Card, CardContent, Alert, CircularProgress, Box, Divider,
  Chip, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, IconButton,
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
import {
  formatPValue, formatPClause, formatSixSignificant, isSignificant, NO_P_VALUE_CAME,
} from '../utils/formatStats';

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

  // Load example data
  const loadExampleData = () => {
    setGroups([
      { name: 'Control', data: '120, 125, 130, 128, 132, 127, 131' },
      { name: 'Treatment A', data: '140, 138, 142, 145, 139, 143, 141' },
      { name: 'Treatment B', data: '135, 133, 137, 134, 136, 138, 135' }
    ]);
    setAnimationKey(prev => prev + 1); // Trigger re-animation
  };

  // Send the groups to the server and read its answer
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

      // The request to the server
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

  // The results, rounded by the rule of the result pages
  const renderResults = () => {
    if (!results) return null;

    // The server sends the p-value as a string (e.g. "0.177978515625"); formatPValue reads it.
    // true, false, or null where no p-value came: Number(null) is 0, and 0 < 0.05
    const significant = isSignificant(results.p_value);
    const pDisplay = formatPValue(results.p_value);

    return (
      <Zoom in timeout={600}>
        <Card sx={{ mt: 3 }}>
          <CardContent>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
            <Typography variant="h6" color="primary">
              ANOVA Results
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
                    {formatSixSignificant(results.ss_between)}
                  </TableCell>
                  <TableCell align="right">{results.df_between}</TableCell>
                  <TableCell align="right">
                    {formatSixSignificant(results.ms_between)}
                  </TableCell>
                  <TableCell align="right">
                    <Box>
                      <Typography variant="body2" sx={{
                        fontFamily: 'monospace',
                        color: 'primary.main',
                        fontWeight: 700
                      }}>
                        {formatSixSignificant(results.f_statistic)}
                      </Typography>
                    </Box>
                  </TableCell>
                  <TableCell align="right">
                    <Typography
                      variant="body2"
                      color={significant === true ? 'error' : 'textPrimary'}
                    >
                      {pDisplay}
                    </Typography>
                  </TableCell>
                </TableRow>
                <TableRow>
                  <TableCell>Within Groups</TableCell>
                  <TableCell align="right">
                    {formatSixSignificant(results.ss_within)}
                  </TableCell>
                  <TableCell align="right">{results.df_within}</TableCell>
                  <TableCell align="right">
                    {formatSixSignificant(results.ms_within)}
                  </TableCell>
                  <TableCell align="right">—</TableCell>
                  <TableCell align="right">—</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell><strong>Total</strong></TableCell>
                  <TableCell align="right">
                    <strong>{formatSixSignificant(results.ss_total)}</strong>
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
          <Alert severity={significant === true ? "success" : "info"} sx={{ mt: 2 }}>
            <Typography variant="body2">
              <strong>Interpretation:</strong> {
                significant === null ? NO_P_VALUE_CAME : significant
                  ? `There is a significant difference between groups (${formatPClause(results.p_value)})`
                  : `There is no significant difference between groups (${formatPClause(results.p_value)})`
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
            Effect Sizes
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
                {formatSixSignificant(effectSizes.eta_squared)}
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
                {formatSixSignificant(effectSizes.omega_squared)}
              </Typography>
            </Grid>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Partial η²</Typography>
              <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                {formatSixSignificant(effectSizes.partial_eta_squared || effectSizes.eta_squared)}
              </Typography>
            </Grid>
            <Grid item xs={12} md={3}>
              <Typography variant="body2" color="textSecondary">Cohen's f</Typography>
              <Typography variant="h6" sx={{ fontFamily: 'monospace' }}>
                {formatSixSignificant(effectSizes.cohen_f)}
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
            Calculate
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
              Calculating...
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

        {results && results.f_statistic == null && (
          <Alert severity="info" sx={{ mt: 3 }}>
            <Typography variant="body2">
              The F-statistic has no value: the test is undefined on these data.
            </Typography>
          </Alert>
        )}
    </ProfessionalContainer>
  );
};

export default ANOVARealBackend;