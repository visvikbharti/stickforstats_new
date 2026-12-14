/**
 * Correlation Tests Component
 *
 * Measure relationships between variables:
 * - Pearson r (linear correlation)
 * - Spearman ρ (rank correlation)
 * - Kendall's τ (rank correlation by concordant pairs), for two columns
 * - Correlation Matrix with significance testing
 * - Scatter plot visualizations
 */

import React, { useState, useMemo, useEffect } from 'react';
import {
  Box,
  Typography,
  Paper,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Grid,
  Card,
  CardContent,
  Alert,
  Chip,
  Divider,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  ToggleButtonGroup,
  ToggleButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  IconButton,
  useTheme
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import {
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer
} from 'recharts';
import ScatterPlotIcon from '@mui/icons-material/ScatterPlot';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import CancelOutlinedIcon from '@mui/icons-material/CancelOutlined';
import CircularProgress from '@mui/material/CircularProgress';
import { pearsonCorrelation, spearmanCorrelation } from '../utils/statisticalUtils';
import { runCorrelation } from '../utils/hubTestService';
import { COEFFICIENTS, guardianTestFor } from './correlationCoefficients';
import { useDeclaration, declaredOptions } from '../../Guardian/declaration';
import { formatPValue, formatNumber, formatPClause } from '../../../utils/formatStats';
import guardianService from '../../../services/GuardianService';
import GuardianWarning from '../../Guardian/GuardianWarning';
import VisualEvidence from '../../VisualEvidence';
import { CodeExportPanel } from '../../common';
import { DebuggerPanel } from '../../statistical-debugger';
import { useSettings } from '../../../context/SettingsContext';

/**
 * Main Correlation Tests Component
 */
const CorrelationTests = ({ data }) => {
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const { expertMode } = useSettings();

  const [analysisMode, setAnalysisMode] = useState('pairwise');
  const [xColumn, setXColumn] = useState('');
  const [yColumn, setYColumn] = useState('');
  const [correlationType, setCorrelationType] = useState('pearson');
  const [alpha, setAlpha] = useState(0.05);

  // The headline correlation is computed by the backend, not in this browser.
  const [pairwiseCorrelation, setPairwiseCorrelation] = useState(null);
  const [pairwiseLoading, setPairwiseLoading] = useState(false);
  const [pairwiseError, setPairwiseError] = useState(null);

  // Guardian Integration State
  const [guardianReport, setGuardianReport] = useState(null);
  const [guardianLoading, setGuardianLoading] = useState(false);
  const [guardianError, setGuardianError] = useState(null);
  const [isTestBlocked, setIsTestBlocked] = useState(false);
  const [showVisualEvidence, setShowVisualEvidence] = useState(false);
  // What the user declares about these data, for this coefficient and these two columns.
  const [declared, declare] = useDeclaration(data, [correlationType, xColumn, yColumn].join('|'));

  /**
   * Guardian Action Handlers
   */
  const handleGuardianProceed = () => {
    setIsTestBlocked(false);
  };

  const handleSelectAlternative = (alternativeTest) => {
    // Only Spearman is offered/runnable here; switch the correlation type so the
    // non-parametric alternative runs in place on the same data.
    if (alternativeTest === 'spearman') {
      setCorrelationType('spearman');
    }
  };

  // r^2 of a correlation that does not exist is not 0.
  const rSquared =
    pairwiseCorrelation && pairwiseCorrelation.coefficient !== null
      ? pairwiseCorrelation.coefficient ** 2
      : null;

  const handleViewEvidence = () => {
    setShowVisualEvidence(true);
  };

  const handleCloseVisualEvidence = () => {
    setShowVisualEvidence(false);
  };

  /**
   * Detect numeric columns
   */
  const numericColumns = useMemo(() => {
    if (!data || data.length === 0) return [];

    const columns = [];
    Object.keys(data[0]).forEach(key => {
      const values = data.map(row => row[key]).filter(v => v !== null && v !== undefined && v !== '');
      const numericCount = values.filter(v => !isNaN(parseFloat(v))).length;

      if (numericCount / values.length > 0.8) {
        columns.push(key);
      }
    });

    return columns;
  }, [data]);

  /**
   * Prepare data for VisualEvidence component
   */
  const visualEvidenceData = useMemo(() => {
    if (!data || data.length === 0) return null;

    return {
      data: data,
      columns: numericColumns
    };
  }, [data, numericColumns]);

  /**
   * Get pairwise data
   */
  const pairwiseData = useMemo(() => {
    if (!xColumn || !yColumn || !data) return [];

    return data
      .map(row => ({
        x: parseFloat(row[xColumn]),
        y: parseFloat(row[yColumn])
      }))
      .filter(point => !isNaN(point.x) && !isNaN(point.y));
  }, [data, xColumn, yColumn]);

  /**
   * Extract combined data for Guardian export (both X and Y columns)
   */
  const combinedData = useMemo(() => {
    if (pairwiseData.length === 0) return [];

    const xValues = pairwiseData.map(p => p.x);
    const yValues = pairwiseData.map(p => p.y);
    return [...xValues, ...yValues];
  }, [pairwiseData]);

  /**
   * The pairwise correlation comes from the backend.
   *
   * It used to be computed here, in the browser, by `pearsonCorrelation` -- whose p-value came
   * out of a `1 - cdf(t)` that returns exactly 0 for any |t| big enough to matter, so a
   * decisive correlation printed as "p = 0.0000". The backend computes the tail directly and
   * reports r = null (not r = 0) when a variable is constant, which is the one case where a
   * correlation genuinely does not exist.
   */
  useEffect(() => {
    let cancelled = false;

    if (analysisMode !== 'pairwise' || pairwiseData.length < 3) {
      setPairwiseCorrelation(null);
      setPairwiseError(null);
      return undefined;
    }

    const run = async () => {
      setPairwiseLoading(true);
      setPairwiseError(null);

      try {
        const result = await runCorrelation(
          pairwiseData.map((d) => d.x),
          pairwiseData.map((d) => d.y),
          correlationType,
          1 - alpha
        );
        if (cancelled) return;

        setPairwiseCorrelation({
          // `null` for r and p is preserved deliberately: `null < alpha` is TRUE in JavaScript,
          // so a missing p-value must never be handed to a `< alpha` comparison as a number.
          coefficient: result.r,
          pValue: result.pValue,
          n: result.n ?? pairwiseData.length,
          significant: result.pValue === null ? null : result.pValue < alpha,
          ciLower: result.ciLower,
          ciUpper: result.ciUpper,
          interpretation: result.interpretation
        });
      } catch (error) {
        if (cancelled) return;
        console.error('Correlation backend call failed:', error);
        setPairwiseError(error.message || 'The correlation could not be computed.');
        setPairwiseCorrelation(null);
      } finally {
        if (!cancelled) setPairwiseLoading(false);
      }
    };

    run();
    return () => { cancelled = true; };
  }, [pairwiseData, correlationType, alpha, analysisMode]);

  /**
   * Calculate correlation matrix
   */
  const coefficient = COEFFICIENTS[correlationType];

  const correlationMatrix = useMemo(() => {
    if (analysisMode !== 'matrix' || numericColumns.length < 2) return null;
    // The matrix is computed here, in the browser, and the browser has no Kendall's tau.
    if (!COEFFICIENTS[correlationType].inTheMatrix) return null;

    const matrix = {};
    const pValues = {};

    numericColumns.forEach(col1 => {
      matrix[col1] = {};
      pValues[col1] = {};

      numericColumns.forEach(col2 => {
        // Pairwise-complete rows: keep a row only if BOTH columns are numeric in it.
        //
        // This used to filter each column INDEPENDENTLY and then truncate both to the shorter
        // (`values1.slice(0, minLength)`). That destroys the row correspondence: if col1 is
        // missing at row 3 and col2 at row 7, every subsequent value is paired with a value
        // from a DIFFERENT row, and the resulting r describes nothing. It cannot be detected by
        // eye, because the number that comes out still looks like a correlation.
        const v1 = [];
        const v2 = [];
        data.forEach(row => {
          const a = parseFloat(row[col1]);
          const b = parseFloat(row[col2]);
          if (!isNaN(a) && !isNaN(b)) {
            v1.push(a);
            v2.push(b);
          }
        });

        if (v1.length < 3) {
          matrix[col1][col2] = null;
          pValues[col1][col2] = null;
          return;
        }

        if (col1 === col2) {
          matrix[col1][col2] = 1.0;
          // A variable's correlation with itself is 1 by definition -- it is not the outcome of
          // a hypothesis test, so there is no p-value. This used to be 0, which the matrix then
          // rendered with significance stars: the strongest possible evidence, for a fact that
          // was never tested.
          pValues[col1][col2] = null;
        } else {
          const result = correlationType === 'pearson'
            ? pearsonCorrelation(v1, v2)
            : spearmanCorrelation(v1, v2);

          matrix[col1][col2] = result.coefficient;
          pValues[col1][col2] = result.pValue;
        }
      });
    });

    return { matrix, pValues };
  }, [data, numericColumns, analysisMode, correlationType]);

  /**
   * Guardian Integration: Check statistical assumptions for correlation tests
   * Note: Especially important for Pearson correlation which assumes bivariate normality
   */
  useEffect(() => {
    const checkGuardianAssumptions = async () => {
      // Reset previous Guardian state
      setGuardianReport(null);
      setGuardianError(null);
      setIsTestBlocked(false);

      // Only check in pairwise mode with valid data
      if (analysisMode !== 'pairwise' || !xColumn || !yColumn || !data || data.length === 0) {
        return;
      }

      // Need sufficient data for correlation
      if (pairwiseData.length < 3) {
        return;
      }

      try {
        // Prepare data for Guardian
        // Guardian expects grouped data for correlation tests
        const xValues = pairwiseData.map(d => d.x);
        const yValues = pairwiseData.map(d => d.y);

        const dataToCheck = {
          'X Variable': xValues,
          'Y Variable': yValues
        };

        // Guardian is asked about the coefficient that was chosen.
        const backendTestType = guardianTestFor(correlationType);

        // Call Guardian service
        setGuardianLoading(true);
        const report = await guardianService.checkAssumptions(
          dataToCheck,
          backendTestType,
          alpha,
          declaredOptions(backendTestType, declared)
        );

        setGuardianReport(report);
        setIsTestBlocked(!expertMode && !report.can_proceed);
        setGuardianLoading(false);

      } catch (error) {
        console.error('Guardian check failed:', error);
        setGuardianError(error.message || 'Failed to validate assumptions');
        setGuardianLoading(false);
        // Don't block test if Guardian service fails
        setIsTestBlocked(false);
      }
    };

    checkGuardianAssumptions();
  }, [analysisMode, xColumn, yColumn, pairwiseData, alpha, data, correlationType, expertMode, declared]);

  /**
   * Get correlation strength label
   */
  const getCorrelationStrength = (r) => {
    const absR = Math.abs(r);
    if (absR >= 0.7) return 'Strong';
    if (absR >= 0.4) return 'Moderate';
    if (absR >= 0.2) return 'Weak';
    return 'Very Weak';
  };

  /**
   * Get correlation direction
   */
  const getCorrelationDirection = (r) => {
    if (r > 0) return 'Positive';
    if (r < 0) return 'Negative';
    return 'None';
  };

  /**
   * Get color for correlation heatmap
   */
  const getCorrelationColor = (r) => {
    if (r === null || isNaN(r)) return '#f0f0f0';

    const absR = Math.abs(r);
    if (r > 0) {
      // Positive correlation: white to blue
      const intensity = Math.floor(255 - absR * 200);
      return `rgb(${intensity}, ${intensity}, 255)`;
    } else {
      // Negative correlation: white to red
      const intensity = Math.floor(255 - absR * 200);
      return `rgb(255, ${intensity}, ${intensity})`;
    }
  };

  /**
   * Render data requirement message
   */
  if (!data || data.length === 0) {
    return (
      <Paper elevation={2} sx={{ p: 4 }}>
        <Alert severity="info">
          <Typography variant="body1">
            Please upload a dataset in the <strong>Data Profiling</strong> module first.
          </Typography>
        </Alert>
      </Paper>
    );
  }

  if (numericColumns.length < 2) {
    return (
      <Paper elevation={2} sx={{ p: 4 }}>
        <Alert severity="warning">
          <Typography variant="body1">
            Correlation analysis requires at least 2 numeric columns. Found: {numericColumns.length}
          </Typography>
        </Alert>
      </Paper>
    );
  }

  return (
    <Box>
      {/* Configuration Panel */}
      <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom sx={{ color: theme.palette.primary.main, display: 'flex', alignItems: 'center', gap: 1 }}>
          <ScatterPlotIcon /> Correlation Tests Configuration
        </Typography>

        <Grid container spacing={2} sx={{ mt: 1 }}>
          {/* Analysis Mode */}
          <Grid item xs={12}>
            <Typography variant="subtitle2" gutterBottom>
              Analysis Mode:
            </Typography>
            <ToggleButtonGroup
              value={analysisMode}
              exclusive
              onChange={(e, newValue) => newValue && setAnalysisMode(newValue)}
              fullWidth
            >
              <ToggleButton value="pairwise">Pairwise Correlation</ToggleButton>
              <ToggleButton value="matrix">Correlation Matrix</ToggleButton>
            </ToggleButtonGroup>
          </Grid>

          {/* Correlation Type */}
          <Grid item xs={12} md={6}>
            <FormControl fullWidth>
              <InputLabel>Correlation Type</InputLabel>
              <Select
                value={correlationType}
                label="Correlation Type"
                onChange={(e) => setCorrelationType(e.target.value)}
              >
                {Object.entries(COEFFICIENTS).map(([name, each]) => (
                  <MenuItem key={name} value={name}>{each.inTheList}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* Significance Level */}
          <Grid item xs={12} md={6}>
            <FormControl fullWidth>
              <InputLabel>Significance Level (α)</InputLabel>
              <Select
                value={alpha}
                label="Significance Level (α)"
                onChange={(e) => setAlpha(e.target.value)}
              >
                <MenuItem value={0.01}>0.01 (99% confidence)</MenuItem>
                <MenuItem value={0.05}>0.05 (95% confidence)</MenuItem>
                <MenuItem value={0.10}>0.10 (90% confidence)</MenuItem>
              </Select>
            </FormControl>
          </Grid>

          {/* Pairwise Mode: X and Y columns */}
          {analysisMode === 'pairwise' && (
            <>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>X Variable</InputLabel>
                  <Select
                    value={xColumn}
                    label="X Variable"
                    onChange={(e) => setXColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {numericColumns.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Y Variable</InputLabel>
                  <Select
                    value={yColumn}
                    label="Y Variable"
                    onChange={(e) => setYColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {numericColumns.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
            </>
          )}
        </Grid>

        {/* Correlation Type Info */}
        <Alert severity="info" sx={{ mt: 2 }}>
          <Typography variant="body2">
            {correlationType === 'pearson' && (
              <>
                <strong>Pearson r:</strong> Measures linear correlation between -1 and +1.
                Assumes both variables are normally distributed. Use for linear relationships.
              </>
            )}
            {correlationType === 'spearman' && (
              <>
                <strong>Spearman ρ:</strong> Measures monotonic correlation using ranks.
                Does not assume normality. Use for non-linear but monotonic relationships.
              </>
            )}
            {correlationType === 'kendall' && (
              <>
                <strong>Kendall&apos;s τ:</strong> Measures monotonic association by the pairs of observations
                that are ordered alike and those that are not. Does not assume normality. For two columns.
              </>
            )}
          </Typography>
        </Alert>
      </Paper>

      {/* Guardian Loading State */}
      {guardianLoading && (
        <Paper elevation={2} sx={{ p: 3, mb: 3, textAlign: 'center' }}>
          <CircularProgress size={24} sx={{ mr: 2 }} />
          <Typography variant="body1" component="span">
            Validating statistical assumptions...
          </Typography>
        </Paper>
      )}

      {/* Guardian Error State */}
      {guardianError && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          <Typography variant="body2">
            <strong>Guardian validation unavailable:</strong> {guardianError}
          </Typography>
          <Typography variant="caption" display="block" sx={{ mt: 1 }}>
            Proceeding without assumption validation. Results may be unreliable if assumptions are violated.
          </Typography>
        </Alert>
      )}

      {/* Guardian Warning Display */}
      {guardianReport && (
        <GuardianWarning
          // Of the alternatives that the backend suggests, this screen switches to
          // Spearman's rho only (see handleSelectAlternative). The others used to
          // dead-end in an alert, so only that one is offered.
          guardianReport={{
            ...guardianReport,
            alternative_tests: (guardianReport.alternative_tests || []).filter(
              (t) => t === 'spearman'
            ),
          }}
          data={combinedData}
          alpha={alpha}
          declaration={{ declared, onDeclare: declare }}
          onProceed={handleGuardianProceed}
          onSelectAlternative={handleSelectAlternative}
          onViewEvidence={handleViewEvidence}
        />
      )}

      {/* Test Blocked Notice */}
      {isTestBlocked && (
        <Paper elevation={3} sx={{ p: 3, mb: 3, bgcolor: isDarkMode ? theme.palette.warning.dark + '20' : theme.palette.warning.light + '30', border: `2px solid ${theme.palette.warning.main}` }}>
          <Typography variant="h6" gutterBottom sx={{ color: theme.palette.warning.dark, display: 'flex', alignItems: 'center', gap: 1 }}>
            🚫 Test Execution Blocked
          </Typography>
          <Typography variant="body2" paragraph>
            This correlation test cannot proceed due to critical assumption violations detected by the Guardian system.
          </Typography>
          <Typography variant="body2">
            <strong>Recommendation:</strong> Review the violations above and use the suggested alternative tests or address the data issues.
          </Typography>
        </Paper>
      )}

      {/* Pairwise Correlation Results */}
      {/* The correlation is being computed on the server */}
      {analysisMode === 'pairwise' && pairwiseLoading && (
        <Paper elevation={2} sx={{ p: 4, mb: 3, textAlign: 'center' }}>
          <CircularProgress />
          <Typography variant="body2" sx={{ mt: 2 }}>Computing the correlation...</Typography>
        </Paper>
      )}

      {/* ...and if it fails, that is what is shown. No browser-side stand-in. */}
      {analysisMode === 'pairwise' && pairwiseError && !pairwiseLoading && (
        <Alert severity="error" sx={{ mb: 3 }}>
          <Typography variant="body2" fontWeight={600} gutterBottom>
            The correlation could not be computed.
          </Typography>
          <Typography variant="body2">{pairwiseError}</Typography>
        </Alert>
      )}

      {analysisMode === 'pairwise' && pairwiseCorrelation && xColumn && yColumn && !isTestBlocked && (
        <>
          {/* Correlation Statistics */}
          <Grid container spacing={2} sx={{ mb: 3 }}>
            <Grid item xs={12} sm={6} md={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">
                    {coefficient.label}
                  </Typography>
                  <Typography variant="h6">{formatNumber(pairwiseCorrelation.coefficient, 4)}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    {getCorrelationDirection(pairwiseCorrelation.coefficient)} {getCorrelationStrength(pairwiseCorrelation.coefficient)}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} sm={6} md={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">p-value</Typography>
                  <Typography variant="h6">{formatPValue(pairwiseCorrelation.pValue)}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    {pairwiseCorrelation.significant === null
                      ? 'Undefined'
                      : pairwiseCorrelation.significant ? 'Significant' : 'Not Significant'}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} sm={6} md={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">Sample Size</Typography>
                  <Typography variant="h6">{pairwiseCorrelation.n}</Typography>
                </CardContent>
              </Card>
            </Grid>
            {coefficient.rSquared && (
            <Grid item xs={12} sm={6} md={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">R² (Explained Variance)</Typography>
                  <Typography variant="h6">{formatNumber(rSquared, 4)}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    {rSquared === null ? '\u2014' : `${(rSquared * 100).toFixed(1)}%`}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            )}
          </Grid>

          {/* Detailed Results */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Correlation Test Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: No correlation (ρ = 0) vs H₁: Correlation exists (ρ ≠ 0)
            </Typography>

            <TableContainer>
              <Table>
                <TableHead>
                  <TableRow sx={{ bgcolor: theme.palette.grey[isDarkMode ? 800 : 100] }}>
                    <TableCell><strong>Statistic</strong></TableCell>
                    <TableCell align="right"><strong>Value</strong></TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  <TableRow>
                    <TableCell>Correlation Coefficient ({coefficient.symbol})</TableCell>
                    <TableCell align="right">{formatNumber(pairwiseCorrelation.coefficient, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Sample Size (n)</TableCell>
                    <TableCell align="right">{pairwiseCorrelation.n}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>p-value</TableCell>
                    <TableCell align="right">{formatPValue(pairwiseCorrelation.pValue)}</TableCell>
                  </TableRow>
                  {coefficient.rSquared && (
                  <TableRow>
                    <TableCell>Coefficient of Determination (R²)</TableCell>
                    <TableCell align="right">{formatNumber(rSquared, 4)}</TableCell>
                  </TableRow>
                  )}
                  <TableRow>
                    <TableCell><strong>Result (α = {alpha})</strong></TableCell>
                    <TableCell align="right">
                      {pairwiseCorrelation.significant ? (
                        <Chip icon={<CheckCircleOutlineIcon />} label="Significant" color="success" size="small" />
                      ) : (
                        <Chip icon={<CancelOutlinedIcon />} label="Not Significant" color="error" size="small" />
                      )}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            <Box sx={{ mt: 2 }}>
              <Divider sx={{ mb: 2 }} />
              <Typography variant="subtitle2" gutterBottom>
                Interpretation:
              </Typography>
              <Alert severity={pairwiseCorrelation.significant ? "success" : "info"}>
                <Typography variant="body2">
                  {pairwiseCorrelation.significant ? (
                    <>
                      There is a <strong>{getCorrelationStrength(pairwiseCorrelation.coefficient).toLowerCase()}</strong>{' '}
                      <strong>{getCorrelationDirection(pairwiseCorrelation.coefficient).toLowerCase()}</strong> correlation
                      between {xColumn} and {yColumn} ({coefficient.symbol} = {formatNumber(pairwiseCorrelation.coefficient, 3)}, {formatPClause(pairwiseCorrelation.pValue)} {'<'} {alpha}).
                      {coefficient.rSquared && (
                        <> The correlation explains {rSquared === null ? '\u2014' : `${(rSquared * 100).toFixed(1)}%`} of the variance (R²).</>
                      )}
                    </>
                  ) : (
                    <>
                      There is no significant correlation between {xColumn} and {yColumn} ({coefficient.symbol} = {formatNumber(pairwiseCorrelation.coefficient, 3)}, {formatPClause(pairwiseCorrelation.pValue)} {'>='} {alpha}).
                    </>
                  )}
                </Typography>
              </Alert>
            </Box>
          </Paper>

          {/* Scatter Plot */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Scatter Plot: {xColumn} vs {yColumn}
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              {coefficient.symbol} = {formatNumber(pairwiseCorrelation.coefficient, 3)}
              {coefficient.rSquared && <>, R² = {formatNumber(rSquared, 3)}</>}
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <ScatterChart>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis
                    type="number"
                    dataKey="x"
                    name={xColumn}
                    label={{ value: xColumn, position: 'insideBottom', offset: -5 }}
                  />
                  <YAxis
                    type="number"
                    dataKey="y"
                    name={yColumn}
                    label={{ value: yColumn, angle: -90, position: 'insideLeft' }}
                  />
                  <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                  <Scatter data={pairwiseData} fill="#8884d8" />
                </ScatterChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export: for the coefficients that the export knows */}
          {coefficient.exportTest && (
          <CodeExportPanel
            testType={coefficient.exportTest}
            data={{
              xValues: pairwiseData.map(d => d.x),
              yValues: pairwiseData.map(d => d.y),
              xColumn,
              yColumn,
              n: pairwiseCorrelation.n
            }}
            results={{
              coefficient: pairwiseCorrelation.coefficient,
              pValue: pairwiseCorrelation.pValue,
              rSquared,
              significant: pairwiseCorrelation.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />

          )}

          {/* Statistical Debugger: for the coefficients that it knows */}
          {coefficient.exportTest && (
          <DebuggerPanel
            testType={coefficient.exportTest}
            data={{
              xValues: pairwiseData.map(d => d.x),
              yValues: pairwiseData.map(d => d.y),
              xColumn,
              yColumn,
              n: pairwiseCorrelation.n
            }}
            results={{
              statistic: pairwiseCorrelation.coefficient,
              coefficient: pairwiseCorrelation.coefficient,
              pValue: pairwiseCorrelation.pValue,
              rSquared,
              effectSize: pairwiseCorrelation.coefficient === null ? null : Math.abs(pairwiseCorrelation.coefficient),
              significant: pairwiseCorrelation.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />
          )}
        </>
      )}

      {/* The matrix is computed in the browser, which has no Kendall's tau */}
      {analysisMode === 'matrix' && !coefficient.inTheMatrix && (
        <Alert severity="info" sx={{ mb: 3 }} data-testid="no-matrix-for-this-coefficient">
          The correlation matrix is computed for Pearson r and Spearman ρ. For {coefficient.label}, choose two columns (pairwise).
        </Alert>
      )}

      {/* Correlation Matrix Results */}
      {analysisMode === 'matrix' && correlationMatrix && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Correlation Matrix ({coefficient.label})
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              Blue = Positive correlation, Red = Negative correlation, * = p {'<'} {alpha}
            </Typography>

            <Box sx={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: '16px' }}>
                <thead>
                  <tr>
                    <th style={{ padding: '8px', textAlign: 'left', borderBottom: `2px solid ${theme.palette.divider}`, position: 'sticky', left: 0, backgroundColor: isDarkMode ? theme.palette.grey[800] : theme.palette.grey[100], color: theme.palette.text.primary }}>
                      Variable
                    </th>
                    {numericColumns.map((col) => (
                      <th key={col} style={{ padding: '8px', textAlign: 'center', borderBottom: `2px solid ${theme.palette.divider}`, minWidth: '80px', color: theme.palette.text.primary }}>
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {numericColumns.map((row, rowIndex) => (
                    <tr key={row}>
                      <td style={{
                        padding: '8px',
                        fontWeight: 'bold',
                        borderRight: `2px solid ${theme.palette.divider}`,
                        position: 'sticky',
                        left: 0,
                        backgroundColor: rowIndex % 2 === 0 ? theme.palette.background.paper : (isDarkMode ? theme.palette.grey[900] : theme.palette.grey[50]),
                        color: theme.palette.text.primary,
                        zIndex: 1
                      }}>
                        {row}
                      </td>
                      {numericColumns.map((col) => {
                        const r = correlationMatrix.matrix[row][col];
                        const p = correlationMatrix.pValues[row][col];
                        const isSignificant = p !== null && p < alpha;

                        return (
                          <td
                            key={col}
                            style={{
                              padding: '8px',
                              textAlign: 'center',
                              backgroundColor: getCorrelationColor(r),
                              border: `1px solid ${theme.palette.divider}`,
                              fontWeight: row === col ? 'bold' : 'normal'
                            }}
                          >
                            {r !== null ? (
                              <>
                                {r.toFixed(3)}
                                {isSignificant && ' *'}
                              </>
                            ) : '-'}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Box>

            <Box sx={{ mt: 2 }}>
              <Divider sx={{ mb: 2 }} />
              <Typography variant="subtitle2" gutterBottom>
                Legend:
              </Typography>
              <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <Box sx={{ width: 20, height: 20, bgcolor: 'rgb(55, 55, 255)', border: `1px solid ${theme.palette.divider}` }} />
                  <Typography variant="caption">Strong Positive</Typography>
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <Box sx={{ width: 20, height: 20, bgcolor: 'rgb(155, 155, 255)', border: `1px solid ${theme.palette.divider}` }} />
                  <Typography variant="caption">Weak Positive</Typography>
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <Box sx={{ width: 20, height: 20, bgcolor: 'rgb(240, 240, 240)', border: `1px solid ${theme.palette.divider}` }} />
                  <Typography variant="caption">No Correlation</Typography>
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <Box sx={{ width: 20, height: 20, bgcolor: 'rgb(255, 155, 155)', border: `1px solid ${theme.palette.divider}` }} />
                  <Typography variant="caption">Weak Negative</Typography>
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <Box sx={{ width: 20, height: 20, bgcolor: 'rgb(255, 55, 55)', border: `1px solid ${theme.palette.divider}` }} />
                  <Typography variant="caption">Strong Negative</Typography>
                </Box>
                <Typography variant="caption" sx={{ fontWeight: 'bold' }}>
                  * = Significant at α = {alpha}
                </Typography>
              </Box>
            </Box>
          </Paper>

          {/* Top Correlations */}
          <Paper elevation={2} sx={{ p: 3 }}>
            <Typography variant="h6" gutterBottom>
              Strongest Correlations
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              Top 10 strongest correlations (excluding diagonal)
            </Typography>

            {(() => {
              const correlations = [];
              numericColumns.forEach((row, i) => {
                numericColumns.forEach((col, j) => {
                  if (i < j) { // Only upper triangle to avoid duplicates
                    const r = correlationMatrix.matrix[row][col];
                    const p = correlationMatrix.pValues[row][col];
                    if (r !== null) {
                      correlations.push({
                        var1: row,
                        var2: col,
                        r: r,
                        pValue: p,
                        significant: p < alpha
                      });
                    }
                  }
                });
              });

              correlations.sort((a, b) => Math.abs(b.r) - Math.abs(a.r));
              const top10 = correlations.slice(0, 10);

              return (
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow sx={{ bgcolor: theme.palette.grey[isDarkMode ? 800 : 100] }}>
                        <TableCell><strong>Variable 1</strong></TableCell>
                        <TableCell><strong>Variable 2</strong></TableCell>
                        <TableCell align="right"><strong>Correlation</strong></TableCell>
                        <TableCell align="right"><strong>p-value</strong></TableCell>
                        <TableCell align="center"><strong>Significant</strong></TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {top10.map((corr, index) => (
                        <TableRow key={index}>
                          <TableCell>{corr.var1}</TableCell>
                          <TableCell>{corr.var2}</TableCell>
                          <TableCell align="right">
                            <Chip
                              label={corr.r.toFixed(3)}
                              size="small"
                              sx={{
                                bgcolor: corr.r > 0 ? '#e3f2fd' : '#ffebee',
                                fontWeight: 'bold'
                              }}
                            />
                          </TableCell>
                          <TableCell align="right">{formatPValue(corr.pValue)}</TableCell>
                          <TableCell align="center">
                            {corr.significant ? (
                              <Chip icon={<CheckCircleOutlineIcon />} label="Yes" color="success" size="small" />
                            ) : (
                              <Chip label="No" size="small" variant="outlined" />
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              );
            })()}
          </Paper>
        </>
      )}

      {/* Selection prompts */}
      {analysisMode === 'pairwise' && (!xColumn || !yColumn) && (
        <Alert severity="info">
          <Typography variant="body2">
            Please select <strong>X and Y variables</strong> to calculate correlation.
          </Typography>
        </Alert>
      )}

      {/* Visual Evidence Dialog */}
      <Dialog
        open={showVisualEvidence}
        onClose={handleCloseVisualEvidence}
        maxWidth="lg"
        fullWidth
        PaperProps={{
          sx: {
            minHeight: '70vh',
            maxHeight: '90vh'
          }
        }}
      >
        <DialogTitle sx={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          bgcolor: 'primary.main',
          color: 'primary.contrastText'
        }}>
          <Typography variant="h6">
            📊 Visual Evidence - Assumption Diagnostics
          </Typography>
          <IconButton
            onClick={handleCloseVisualEvidence}
            sx={{ color: 'inherit' }}
          >
            <CloseIcon />
          </IconButton>
        </DialogTitle>
        <DialogContent sx={{ p: 3 }}>
          {visualEvidenceData ? (
            <VisualEvidence
              data={visualEvidenceData}
              testType="correlation"
              guardianReport={guardianReport}
            />
          ) : (
            <Alert severity="info">
              <Typography variant="body2">
                No data available for visualization. Please select variables first.
              </Typography>
            </Alert>
          )}
        </DialogContent>
        <DialogActions sx={{ p: 2, bgcolor: 'grey.100' }}>
          <Button onClick={handleCloseVisualEvidence} variant="contained">
            Close
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default CorrelationTests;
