/**
 * Parametric Tests Component
 *
 * Classical hypothesis tests assuming normal distribution:
 * - One-Sample t-test (compare mean to population value)
 * - Independent Samples t-test (compare two groups)
 * - Welch's t-test (compare two groups without assuming equal variances)
 * - Paired Samples t-test (compare before/after measurements)
 * - One-way ANOVA (compare three or more groups)
 */

import React, { useState, useMemo, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Paper,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Grid,
  Alert,
  Chip,
  TextField,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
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
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ErrorBar,
  ReferenceLine
} from 'recharts';
import TimelineIcon from '@mui/icons-material/Timeline';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import CancelOutlinedIcon from '@mui/icons-material/CancelOutlined';
import CircularProgress from '@mui/material/CircularProgress';
import {
  calculateDescriptiveStats
} from '../utils/statisticalUtils';
import { runTTest, runOneWayAnova } from '../utils/hubTestService';
import { groupName, leftOutSentence, rowsThatTakePart } from '../utils/groupCells';
import { formatPValue, formatPClause } from '../../../utils/formatStats';
import { typedNumber } from '../../../utils/typedNumber';
import guardianService from '../../../services/GuardianService';
import { useDeclaration, declaredOptions } from '../../Guardian/declaration';
import GuardianWarning from '../../Guardian/GuardianWarning';
import {
  NON_PARAMETRIC_ROUTE,
  NP_FALLBACK_BY_DESIGN,
  buildNonParametricHandoff,
  correctAlternatives,
  displayNameFor,
} from './guardianFallback';
import VisualEvidence from '../../VisualEvidence';
import { CodeExportPanel } from '../../common';
import { DebuggerPanel } from '../../statistical-debugger';
import { useSettings } from '../../../context/SettingsContext';


/**
 * A statistic the backend reports as null does not EXIST -- for example t = 0/0 when both
 * groups are constant. Rendering it as a number would be a lie, and calling .toFixed() on it
 * throws and blanks the whole page. Em dash.
 */
const fmt = (value, digits = 4) =>
  Number.isFinite(value) ? value.toFixed(digits) : '\u2014';

/** The two two-group designs: same inputs, same group order. */
const isTwoGroupTest = (testType) => testType === 'independent' || testType === 'welch_t_test';

/**
 * Main Parametric Tests Component
 */
const ParametricTests = ({ data }) => {
  // Get Expert Mode setting from global context
  const { expertMode, shouldBlockTest } = useSettings();
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const navigate = useNavigate();

  const [testType, setTestType] = useState('');
  const [selectedColumn, setSelectedColumn] = useState('');
  const [selectedColumn2, setSelectedColumn2] = useState('');
  const [groupColumn, setGroupColumn] = useState('');
  // The field of the null value holds what was typed. An empty field is no null value: the
  // one-sample test does not run against a 0 that nobody entered.
  const [populationMeanText, setPopulationMeanText] = useState('0');
  const populationMean = typedNumber(populationMeanText);
  const [alpha, setAlpha] = useState(0.05);

  // Guardian Integration State
  const [guardianReport, setGuardianReport] = useState(null);
  const [guardianLoading, setGuardianLoading] = useState(false);
  const [guardianError, setGuardianError] = useState(null);
  const [isTestBlocked, setIsTestBlocked] = useState(false);
  const [alternativeNotice, setAlternativeNotice] = useState(null);
  // What the user declares about these data, for this test and these columns.
  const [declared, declare] = useDeclaration(data, [testType, selectedColumn, selectedColumn2, groupColumn].join('|'));
  const [showVisualEvidence, setShowVisualEvidence] = useState(false);

  /**
   * Detect column types
   */
  const columnInfo = useMemo(() => {
    if (!data || data.length === 0) return { numeric: [], categorical: [] };

    const numeric = [];
    const categorical = [];

    Object.keys(data[0]).forEach(key => {
      const values = data.map(row => row[key]).filter(v => v !== null && v !== undefined && v !== '');
      const uniqueCount = new Set(values).size;
      const numericCount = values.filter(v => !isNaN(parseFloat(v))).length;

      if (numericCount / values.length > 0.8) {
        numeric.push(key);
      } else if (uniqueCount < 20) {
        categorical.push(key);
      }
    });

    return { numeric, categorical };
  }, [data]);

  /**
   * Get column data
   */
  const columnData = useMemo(() => {
    if (!selectedColumn || !data) return [];
    return data
      .map(row => parseFloat(row[selectedColumn]))
      .filter(v => !isNaN(v));
  }, [data, selectedColumn]);

  /**
   * Get second column data (for paired t-test)
   */
  const columnData2 = useMemo(() => {
    if (!selectedColumn2 || !data) return [];
    return data
      .map(row => parseFloat(row[selectedColumn2]))
      .filter(v => !isNaN(v));
  }, [data, selectedColumn2]);

  /**
   * Get grouped data (for independent t-test or ANOVA)
   */
  // A row whose cell in the group column is empty takes no part: no group is made for it. A group coded 0 is the group "0".
  const partaking = useMemo(() => rowsThatTakePart(data, [groupColumn]), [data, groupColumn]);

  const groupedData = useMemo(() => {
    if (!selectedColumn || !groupColumn || !data) return {};

    const groups = {};
    partaking.rows.forEach(row => {
      const groupValue = groupName(row[groupColumn]);
      const dataValue = parseFloat(row[selectedColumn]);

      if (isNaN(dataValue)) return;

      if (!groups[groupValue]) {
        groups[groupValue] = [];
      }
      groups[groupValue].push(dataValue);
    });

    return groups;
  }, [data, selectedColumn, groupColumn, partaking]);

  // Said on the tab when rows were left out. Only a test that uses the group column has one chosen:
  // choosing another test clears it.
  const rowsLeftOut = groupColumn ? leftOutSentence(partaking) : null;

  /**
   * Every test on this tab now runs on the BACKEND.
   *
   * The browser versions computed their p-values as `1 - jStat.X.cdf(...)`, which cancels in
   * floating point: `2 * (1 - jStat.studentt.cdf(40, 20))` is exactly 0, and
   * `1 - jStat.centralF.cdf(200, 2, 30)` is exactly 0. The screen then printed
   * "p = 0.0000 < 0.05 -> significantly different" -- a p-value of zero, which does not
   * exist. The backend returns the real tail (1.4e-21 for that t) and it is rendered.
   */
  const [testResult, setTestResult] = useState(null);
  const [testError, setTestError] = useState(null);
  const [testLoading, setTestLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;

    const groups = Object.values(groupedData);

    const ready =
      (testType === 'one-sample' && columnData.length >= 2 && populationMean !== null) ||
      (isTwoGroupTest(testType) &&
        groups.length === 2 &&
        groups[0].length >= 2 &&
        groups[1].length >= 2) ||
      (testType === 'paired' &&
        columnData.length >= 2 &&
        columnData.length === columnData2.length) ||
      (testType === 'anova' && groups.length >= 2 && groups.every((g) => g.length >= 2));

    if (!ready) {
      setTestResult(null);
      setTestError(null);
      return undefined;
    }

    const request =
      testType === 'anova'
        ? runOneWayAnova(groups)
        : runTTest({
            testType,
            data1: isTwoGroupTest(testType) ? groups[0] : columnData,
            data2: isTwoGroupTest(testType) ? groups[1] : columnData2,
            // only the one-sample test has a null value; the others are sent the 0 they always were
            populationMean: testType === 'one-sample' ? populationMean : 0,
          });

    setTestLoading(true);
    setTestError(null);

    request
      .then((response) => {
        if (!cancelled) setTestResult({ testType, response });
      })
      .catch((err) => {
        if (!cancelled) {
          setTestResult(null);
          setTestError(err.response?.data?.error || err.message || 'The test could not be run.');
        }
      })
      .finally(() => {
        if (!cancelled) setTestLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [testType, columnData, columnData2, groupedData, populationMean]);

  /**
   * `significant` is null -- not false -- when there is no p-value. A test whose statistic is
   * undefined (both groups constant, so t = 0/0) has not "failed to reject"; it has not run.
   */
  const isSignificant = (pValue) =>
    Number.isFinite(pValue) ? pValue < alpha : null;

  const forType = (wanted) =>
    testResult && testResult.testType === wanted ? testResult.response : null;

  const oneSampleResult = useMemo(() => {
    const r = forType('one-sample');
    if (!r) return null;
    return {
      sampleMean: r.mean1,
      standardError: r.standardError,
      statistic: r.statistic,
      df: r.df,
      pValue: r.pValue,
      significant: isSignificant(r.pValue),
      interpretation: r.interpretation,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testResult, alpha]);

  const independentResult = useMemo(() => {
    const r = forType('independent');
    if (!r) return null;
    return {
      meanDifference: r.meanDifference,
      standardError: r.standardError,
      statistic: r.statistic,
      df: r.df,
      pValue: r.pValue,
      significant: isSignificant(r.pValue),
      interpretation: r.interpretation,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testResult, alpha]);

  /**
   * Welch's t-test. t, its Welch-Satterthwaite df (fractional), p and the CI come from the
   * server; n, mean and SD per group, and Cohen's d*, from the same groups in the order sent.
   */
  const welchResult = useMemo(() => {
    const r = forType('welch_t_test');
    if (!r) return null;
    const groups = Object.entries(groupedData).map(([name, values]) => {
      const stats = calculateDescriptiveStats(values);
      return { name, n: stats.count, mean: stats.mean, sd: stats.std };
    });
    const [g1, g2] = groups;
    return {
      groups,
      meanDifference: r.meanDifference,
      ciLower: r.ciLower,
      ciUpper: r.ciUpper,
      ciLevel: r.ciLevel,
      standardError: r.standardError,
      statistic: r.statistic,
      df: r.df,
      pValue: r.pValue,
      // d* = (m1 - m2) / sqrt((s1^2 + s2^2) / 2): the variances are averaged, not pooled.
      dStar: g1 && g2 ? (g1.mean - g2.mean) / Math.sqrt((g1.sd ** 2 + g2.sd ** 2) / 2) : null,
      significant: isSignificant(r.pValue),
      interpretation: r.interpretation,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testResult, alpha, groupedData]);

  const pairedResult = useMemo(() => {
    const r = forType('paired');
    if (!r) return null;
    return {
      sampleMean: r.meanDifference,
      standardError: r.standardError,
      statistic: r.statistic,
      df: r.df,
      pValue: r.pValue,
      significant: isSignificant(r.pValue),
      interpretation: r.interpretation,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testResult, alpha]);

  const anovaResult = useMemo(() => {
    const r = forType('anova');
    if (!r) return null;
    return {
      fStatistic: r.fStatistic,
      pValue: r.pValue,
      dfb: r.dfBetween,
      dfw: r.dfWithin,
      ssb: r.ssBetween,
      ssw: r.ssWithin,
      msb: r.msBetween,
      msw: r.msWithin,
      etaSquared: r.etaSquared,
      significant: isSignificant(r.pValue),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testResult, alpha]);

  /**
   * Prepare visualization data
   */
  const vizData = useMemo(() => {
    if (testType === 'one-sample' && columnData.length > 0) {
      const stats = calculateDescriptiveStats(columnData);
      const se = stats.std / Math.sqrt(stats.count);
      const margin = 1.96 * se; // 95% CI

      return [
        {
          name: 'Sample Mean',
          value: stats.mean,
          error: margin,
          lower: stats.mean - margin,
          upper: stats.mean + margin
        },
        {
          name: 'Population Mean',
          value: populationMean,
          error: 0
        }
      ];
    }

    if ((isTwoGroupTest(testType) || testType === 'anova') && Object.keys(groupedData).length > 0) {
      return Object.entries(groupedData).map(([group, values]) => {
        const stats = calculateDescriptiveStats(values);
        const se = stats.std / Math.sqrt(stats.count);
        const margin = 1.96 * se;

        return {
          name: group,
          value: stats.mean,
          error: margin,
          lower: stats.mean - margin,
          upper: stats.mean + margin,
          n: stats.count
        };
      });
    }

    if (testType === 'paired' && columnData.length > 0 && columnData2.length > 0) {
      const stats1 = calculateDescriptiveStats(columnData);
      const stats2 = calculateDescriptiveStats(columnData2);
      const se1 = stats1.std / Math.sqrt(stats1.count);
      const se2 = stats2.std / Math.sqrt(stats2.count);
      const margin1 = 1.96 * se1;
      const margin2 = 1.96 * se2;

      return [
        {
          name: selectedColumn,
          value: stats1.mean,
          error: margin1,
          lower: stats1.mean - margin1,
          upper: stats1.mean + margin1
        },
        {
          name: selectedColumn2,
          value: stats2.mean,
          error: margin2,
          lower: stats2.mean - margin2,
          upper: stats2.mean + margin2
        }
      ];
    }

    return [];
  }, [testType, columnData, columnData2, groupedData, populationMean, selectedColumn, selectedColumn2]);

  /**
   * Guardian Integration: Check statistical assumptions
   */
  React.useEffect(() => {
    const checkGuardianAssumptions = async () => {
      // Reset previous Guardian state
      setGuardianReport(null);
      setGuardianError(null);
      setIsTestBlocked(false);
      setAlternativeNotice(null);

      // Only check if we have a test type and sufficient data
      if (!testType || !data || data.length === 0) {
        return;
      }

      // Prepare data based on test type. `design` tells the backend which
      // t-test / ANOVA sub-type this is so its normality check and its
      // recommendations are design-correct (a paired test is checked on the
      // DIFFERENCES and recommends Wilcoxon, not Mann-Whitney).
      let dataToCheck = null;
      let backendTestType = '';
      let design = null;
      let mu0;

      try {
        if (testType === 'one-sample') {
          if (columnData.length < 2 || populationMean === null) return;
          dataToCheck = columnData;
          // The one-sample test by its name, with the null value it is tested against.
          backendTestType = 'one_sample_t';
          const nullValue = Number(populationMean);
          if (Number.isFinite(nullValue)) mu0 = nullValue;
        } else if (isTwoGroupTest(testType)) {
          if (Object.keys(groupedData).length !== 2) return;
          const groups = Object.values(groupedData);
          if (groups[0].length < 2 || groups[1].length < 2) return;
          dataToCheck = groupedData;
          // Each is checked as itself: Welch's variance check comes back as information, and the
          // pooled-variance test is asked for by its own name ("t_test" is Welch's test).
          backendTestType = testType === 'welch_t_test' ? 'welch_t_test' : 'student_t';
          design = 'independent';
        } else if (testType === 'paired') {
          if (columnData.length < 2 || columnData2.length < 2) return;
          if (columnData.length !== columnData2.length) return;
          // Send BOTH columns so the backend can test the paired differences.
          dataToCheck = [columnData, columnData2];
          backendTestType = 'paired_t';
          design = 'paired';
        } else if (testType === 'anova') {
          if (Object.keys(groupedData).length < 2) return;
          const groups = Object.values(groupedData);
          if (groups.some(g => g.length < 2)) return;
          dataToCheck = groupedData;
          // The classic one-way F test is what this tab computes ("anova" is Welch's ANOVA).
          backendTestType = 'one_way_anova';
          design = 'between';
        } else {
          return;
        }

        // Call Guardian service
        setGuardianLoading(true);
        const report = await guardianService.checkAssumptions(
          dataToCheck,
          backendTestType,
          alpha,
          { design, mu0, ...declaredOptions(backendTestType, declared) }
        );

        setGuardianReport(report);
        // In Expert Mode, don't block - only show warnings
        // In normal mode, block if can_proceed is false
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
  }, [testType, columnData, columnData2, groupedData, alpha, data, expertMode, populationMean, declared]);

  /**
   * Guardian's alternative list, rewritten to fit the design the user chose.
   *
   * The backend collapses one-sample / independent / paired onto `t_test`, so it
   * would otherwise offer Mann-Whitney U for paired data. Correcting the list
   * here keeps every button's label equal to the test it actually runs.
   */
  const guardianReportForDisplay = useMemo(() => {
    if (!guardianReport) return null;
    return {
      ...guardianReport,
      alternative_tests: correctAlternatives(guardianReport.alternative_tests, testType)
    };
  }, [guardianReport, testType]);

  /**
   * Handle alternative test selection from Guardian.
   *
   * The one rank test that suits this design is run for real: we hand the user's
   * data to the non-parametric module and let it execute against the backend.
   * Welch's t-test runs on this screen: it switches the test type and keeps the
   * selected columns. The remaining suggestions (permutation, bootstrap) are sound
   * advice that this app cannot yet run, so they say so inline rather than pretending.
   */
  const handleSelectAlternative = (alternativeTest) => {
    if (alternativeTest === 'welch_t_test' && testType === 'independent') {
      setAlternativeNotice(null);
      setTestType('welch_t_test');
      return;
    }

    const fallback = NP_FALLBACK_BY_DESIGN[testType];
    const displayName = displayNameFor(alternativeTest);

    if (fallback && alternativeTest === fallback.suggestionId) {
      const handoff = buildNonParametricHandoff({ testType, columnData, columnData2, groupedData });
      if (handoff) {
        setAlternativeNotice(null);
        navigate(NON_PARAMETRIC_ROUTE, { state: handoff });
        return;
      }
      setAlternativeNotice({
        name: displayName,
        detail: 'cannot run on the current selection. Check that every group has at least two values, and that paired columns are the same length.'
      });
      return;
    }

    setAlternativeNotice({
      name: displayName,
      detail: "is a sound choice for this data, but this screen cannot run it for you. Guardian's report above records the recommendation, and you can export it alongside your results."
    });
  };

  /**
   * Handle visual evidence viewing from Guardian
   * Opens a modal with diagnostic plots
   */
  const handleViewEvidence = (evidence) => {
    setShowVisualEvidence(true);
  };

  /**
   * Close visual evidence dialog
   */
  const handleCloseVisualEvidence = () => {
    setShowVisualEvidence(false);
  };

  /**
   * Prepare data for VisualEvidence component
   */
  const visualEvidenceData = useMemo(() => {
    if (!data || data.length === 0) return null;

    // Get numeric columns from data
    const columns = Object.keys(data[0]);
    const numericColumns = columns.filter(col => {
      const values = data.map(row => parseFloat(row[col]));
      return values.some(v => !isNaN(v));
    });

    return {
      data: data,
      columns: numericColumns
    };
  }, [data]);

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

  return (
    <Box>
      {/* Configuration Panel */}
      <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom sx={{ color: '#1976d2', display: 'flex', alignItems: 'center', gap: 1 }}>
          <TimelineIcon /> Parametric Tests Configuration
        </Typography>

        <Grid container spacing={2} sx={{ mt: 1 }}>
          {/* Test Type */}
          <Grid item xs={12} md={6}>
            <FormControl fullWidth>
              <InputLabel>Test Type</InputLabel>
              <Select
                value={testType}
                label="Test Type"
                onChange={(e) => {
                  setTestType(e.target.value);
                  setSelectedColumn('');
                  setSelectedColumn2('');
                  setGroupColumn('');
                }}
              >
                <MenuItem value=""><em>Choose a test...</em></MenuItem>
                <MenuItem value="one-sample">One-Sample t-test</MenuItem>
                <MenuItem value="independent">Independent Samples t-test</MenuItem>
                <MenuItem value="welch_t_test">Welch's t-test (unequal variances)</MenuItem>
                <MenuItem value="paired">Paired Samples t-test</MenuItem>
                <MenuItem value="anova">One-way ANOVA</MenuItem>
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

          {/* One-Sample t-test fields */}
          {testType === 'one-sample' && (
            <>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Data Column</InputLabel>
                  <Select
                    value={selectedColumn}
                    label="Data Column"
                    onChange={(e) => setSelectedColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {columnInfo.numeric.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={6}>
                <TextField
                  fullWidth
                  label="Population Mean (μ₀)"
                  value={populationMeanText}
                  onChange={(e) => setPopulationMeanText(e.target.value)}
                  error={populationMean === null}
                  helperText={populationMean === null
                    ? 'Enter the population mean to compare against, as a number. The test does not run without it.'
                    : 'Hypothesized population mean to compare against'}
                  inputProps={{ inputMode: 'decimal' }}
                />
              </Grid>
            </>
          )}

          {/* Independent and Welch's t-test fields */}
          {isTwoGroupTest(testType) && (
            <>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Data Column</InputLabel>
                  <Select
                    value={selectedColumn}
                    label="Data Column"
                    onChange={(e) => setSelectedColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {columnInfo.numeric.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Group Column</InputLabel>
                  <Select
                    value={groupColumn}
                    label="Group Column"
                    onChange={(e) => setGroupColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select group column...</em></MenuItem>
                    {columnInfo.categorical.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
            </>
          )}

          {/* Paired t-test fields */}
          {testType === 'paired' && (
            <>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>First Column (Before)</InputLabel>
                  <Select
                    value={selectedColumn}
                    label="First Column (Before)"
                    onChange={(e) => setSelectedColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {columnInfo.numeric.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Second Column (After)</InputLabel>
                  <Select
                    value={selectedColumn2}
                    label="Second Column (After)"
                    onChange={(e) => setSelectedColumn2(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {columnInfo.numeric.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
            </>
          )}

          {/* ANOVA fields */}
          {testType === 'anova' && (
            <>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Data Column</InputLabel>
                  <Select
                    value={selectedColumn}
                    label="Data Column"
                    onChange={(e) => setSelectedColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select column...</em></MenuItem>
                    {columnInfo.numeric.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={6}>
                <FormControl fullWidth>
                  <InputLabel>Group Column</InputLabel>
                  <Select
                    value={groupColumn}
                    label="Group Column"
                    onChange={(e) => setGroupColumn(e.target.value)}
                  >
                    <MenuItem value=""><em>Select group column...</em></MenuItem>
                    {columnInfo.categorical.map((col) => (
                      <MenuItem key={col} value={col}>{col}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
            </>
          )}
        </Grid>
      </Paper>

      {rowsLeftOut && (
        <Alert severity="info" sx={{ mb: 3 }} data-testid="rows-left-out">
          {rowsLeftOut}
        </Alert>
      )}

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
      {guardianReportForDisplay && (
        <GuardianWarning
          guardianReport={guardianReportForDisplay}
          data={columnData}
          alpha={alpha}
          declaration={{ declared, onDeclare: declare }}
          onProceed={() => {
            setIsTestBlocked(false);
          }}
          onSelectAlternative={handleSelectAlternative}
          onViewEvidence={handleViewEvidence}
          educationalMode={true}
        />
      )}

      {/* Welch's test does not assume equal variances: its variance check is information only */}
      {guardianReportForDisplay && testType === 'welch_t_test' &&
        (guardianReport.information || []).map((info) => (
          <Alert key={info.assumption} severity="info" sx={{ mb: 3 }}>
            <Typography variant="body2">
              <strong>Variance check (information only):</strong> {info.message}.
              {info.p_value != null && ` ${info.test_name}: ${formatPClause(info.p_value)}.`}
            </Typography>
          </Alert>
        ))}

      {/* An alternative Guardian recommends but this app cannot run for you */}
      {alternativeNotice && (
        <Alert
          severity="info"
          sx={{ mb: 3 }}
          onClose={() => setAlternativeNotice(null)}
        >
          <Typography variant="body2">
            <strong>{alternativeNotice.name}</strong> {alternativeNotice.detail}
          </Typography>
        </Alert>
      )}

      {/* Test Blocked Notice */}
      {isTestBlocked && (
        <Paper elevation={3} sx={{
          p: 3,
          mb: 3,
          bgcolor: isDarkMode ? theme.palette.warning.dark + '20' : theme.palette.warning.light + '30',
          border: `2px solid ${theme.palette.warning.main}`
        }}>
          <Typography variant="h6" gutterBottom sx={{ color: theme.palette.warning.dark, display: 'flex', alignItems: 'center', gap: 1 }}>
            🚫 Test Execution Blocked
          </Typography>
          <Typography variant="body2" paragraph>
            This parametric test cannot proceed due to critical assumption violations detected by the Guardian system.
          </Typography>
          <Typography variant="body2">
            <strong>Recommendation:</strong> Review the violations above and use the suggested alternative tests or address the data issues.
          </Typography>
        </Paper>
      )}

      {/* Test Results */}
      {/* One-Sample t-test Results */}
      {/* The test runs on the server. If it is in flight, say so; if it failed, say so.
          Silently showing nothing -- or worse, falling back to a browser approximation the
          user cannot distinguish from the real thing -- is what this page used to do. */}
      {testLoading && !isTestBlocked && (
        <Paper elevation={2} sx={{ p: 3, mb: 3, display: 'flex', alignItems: 'center', gap: 2 }}>
          <CircularProgress size={20} />
          <Typography variant="body2" color="text.secondary">
            Running the test on the server…
          </Typography>
        </Paper>
      )}

      {testError && !isTestBlocked && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {testError} No result is shown rather than an approximate one.
        </Alert>
      )}

      {oneSampleResult && !isTestBlocked && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              One-Sample t-test Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: μ = {populationMean} vs H₁: μ ≠ {populationMean}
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
                    <TableCell>Sample Mean</TableCell>
                    <TableCell align="right">{fmt(oneSampleResult.sampleMean, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Standard Error</TableCell>
                    <TableCell align="right">{fmt(oneSampleResult.standardError, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>t-statistic</TableCell>
                    <TableCell align="right">{fmt(oneSampleResult.statistic, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Degrees of Freedom</TableCell>
                    <TableCell align="right">{oneSampleResult.df}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>p-value</TableCell>
                    <TableCell align="right">{formatPValue(oneSampleResult.pValue)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell><strong>Result (α = {alpha})</strong></TableCell>
                    <TableCell align="right">
                      {oneSampleResult.significant ? (
                        <Chip icon={<CancelOutlinedIcon />} label="Reject H₀" color="error" size="small" />
                      ) : (
                        <Chip icon={<CheckCircleOutlineIcon />} label="Fail to Reject H₀" color="success" size="small" />
                      )}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            {/* significant === null means there is NO p-value: the statistic is undefined for
                this input (e.g. every observation identical, so t = 0/0). Falling through to
                the "not significant" branch would report a confident null result on data that
                cannot support one. */}
            {oneSampleResult.significant === null && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                <Typography variant="body2">
                  <strong>The one-sample t-test is undefined for these data.</strong>{' '}
                  {oneSampleResult.interpretation ||
                    'The test statistic could not be computed, so there is no p-value and no conclusion to draw.'}
                </Typography>
              </Alert>
            )}

            {oneSampleResult.significant !== null && (
            <Alert severity={oneSampleResult.significant ? "warning" : "info"} sx={{ mt: 2 }}>
              <Typography variant="body2">
                {oneSampleResult.significant
                  ? `The sample mean (${fmt(oneSampleResult.sampleMean, 2)}) is significantly different from ${populationMean} (${formatPClause(oneSampleResult.pValue)} < ${alpha}).`
                  : `The sample mean (${fmt(oneSampleResult.sampleMean, 2)}) is not significantly different from ${populationMean} (${formatPClause(oneSampleResult.pValue)} >= ${alpha}).`}
              </Typography>
            </Alert>
          )}
          </Paper>

          {/* Visualization */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Mean Comparison
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <BarChart data={vizData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis label={{ value: 'Mean', angle: -90, position: 'insideLeft' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="value" fill="#8884d8" name="Mean Value">
                    <ErrorBar dataKey="error" width={4} strokeWidth={2} stroke="#f44336" />
                  </Bar>
                  <ReferenceLine y={populationMean} stroke="#666" strokeDasharray="3 3" label="H₀" />
                </BarChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export */}
          <CodeExportPanel
            testType="one_sample_t_test"
            data={{
              values: columnData,
              columnName: selectedColumn,
              n: columnData.length
            }}
            results={{
              statistic: oneSampleResult.statistic,
              pValue: oneSampleResult.pValue,
              df: oneSampleResult.df,
              sampleMean: oneSampleResult.sampleMean,
              standardError: oneSampleResult.standardError,
              significant: oneSampleResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              populationMean,
              alternative: 'two-sided'
            }}
          />

          {/* Statistical Debugger */}
          <DebuggerPanel
            testType="one_sample_t_test"
            data={{
              values: columnData,
              columnName: selectedColumn,
              n: columnData.length
            }}
            results={{
              statistic: oneSampleResult.statistic,
              pValue: oneSampleResult.pValue,
              df: oneSampleResult.df,
              sampleMean: oneSampleResult.sampleMean,
              standardError: oneSampleResult.standardError,
              significant: oneSampleResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              populationMean,
              alternative: 'two-sided'
            }}
          />
        </>
      )}

      {/* Independent t-test Results */}
      {independentResult && !isTestBlocked && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Independent Samples t-test Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: μ₁ = μ₂ vs H₁: μ₁ ≠ μ₂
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
                    <TableCell>Mean Difference</TableCell>
                    <TableCell align="right">{fmt(independentResult.meanDifference, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Standard Error</TableCell>
                    <TableCell align="right">{fmt(independentResult.standardError, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>t-statistic</TableCell>
                    <TableCell align="right">{fmt(independentResult.statistic, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Degrees of Freedom</TableCell>
                    <TableCell align="right">{independentResult.df}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>p-value</TableCell>
                    <TableCell align="right">{formatPValue(independentResult.pValue)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell><strong>Result (α = {alpha})</strong></TableCell>
                    <TableCell align="right">
                      {independentResult.significant ? (
                        <Chip icon={<CancelOutlinedIcon />} label="Reject H₀" color="error" size="small" />
                      ) : (
                        <Chip icon={<CheckCircleOutlineIcon />} label="Fail to Reject H₀" color="success" size="small" />
                      )}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            {/* significant === null means there is NO p-value: the statistic is undefined for
                this input (e.g. every observation identical, so t = 0/0). Falling through to
                the "not significant" branch would report a confident null result on data that
                cannot support one. */}
            {independentResult.significant === null && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                <Typography variant="body2">
                  <strong>The independent-samples t-test is undefined for these data.</strong>{' '}
                  {independentResult.interpretation ||
                    'The test statistic could not be computed, so there is no p-value and no conclusion to draw.'}
                </Typography>
              </Alert>
            )}

            {independentResult.significant !== null && (
            <Alert severity={independentResult.significant ? "warning" : "info"} sx={{ mt: 2 }}>
              <Typography variant="body2">
                {independentResult.significant
                  ? `The two groups have significantly different means (${formatPClause(independentResult.pValue)} < ${alpha}).`
                  : `The two groups do not have significantly different means (${formatPClause(independentResult.pValue)} >= ${alpha}).`}
              </Typography>
            </Alert>
          )}
          </Paper>

          {/* Visualization */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Group Means with 95% Confidence Intervals
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <BarChart data={vizData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis label={{ value: 'Mean', angle: -90, position: 'insideLeft' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="value" fill="#8884d8" name="Mean">
                    <ErrorBar dataKey="error" width={4} strokeWidth={2} stroke="#f44336" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export */}
          <CodeExportPanel
            testType="independent_t_test"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              statistic: independentResult.statistic,
              pValue: independentResult.pValue,
              df: independentResult.df,
              meanDifference: independentResult.meanDifference,
              standardError: independentResult.standardError,
              significant: independentResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />

          {/* Statistical Debugger */}
          <DebuggerPanel
            testType="independent_t_test"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              statistic: independentResult.statistic,
              pValue: independentResult.pValue,
              df: independentResult.df,
              meanDifference: independentResult.meanDifference,
              standardError: independentResult.standardError,
              significant: independentResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />
        </>
      )}

      {/* Welch's t-test Results */}
      {welchResult && !isTestBlocked && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Welch's t-test Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: μ₁ = μ₂ vs H₁: μ₁ ≠ μ₂, without assuming equal variances
            </Typography>

            <TableContainer sx={{ mb: 2 }}>
              <Table size="small">
                <TableHead>
                  <TableRow sx={{ bgcolor: theme.palette.grey[isDarkMode ? 800 : 100] }}>
                    <TableCell><strong>Group</strong></TableCell>
                    <TableCell align="right"><strong>n</strong></TableCell>
                    <TableCell align="right"><strong>Mean</strong></TableCell>
                    <TableCell align="right"><strong>SD</strong></TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {welchResult.groups.map((group) => (
                    <TableRow key={group.name}>
                      <TableCell>{group.name}</TableCell>
                      <TableCell align="right">{group.n}</TableCell>
                      <TableCell align="right">{fmt(group.mean, 4)}</TableCell>
                      <TableCell align="right">{fmt(group.sd, 4)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>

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
                    <TableCell>
                      Mean Difference ({welchResult.groups[0]?.name} − {welchResult.groups[1]?.name})
                    </TableCell>
                    <TableCell align="right">{fmt(welchResult.meanDifference, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>
                      {Number.isFinite(welchResult.ciLevel) ? Math.round(welchResult.ciLevel * 100) : 95}% CI of the Difference
                    </TableCell>
                    <TableCell align="right">
                      [{fmt(welchResult.ciLower, 3)}, {fmt(welchResult.ciUpper, 3)}]
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Standard Error</TableCell>
                    <TableCell align="right">{fmt(welchResult.standardError, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>t-statistic</TableCell>
                    <TableCell align="right">{fmt(welchResult.statistic, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Degrees of Freedom (Welch–Satterthwaite)</TableCell>
                    <TableCell align="right">{fmt(welchResult.df, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>p-value</TableCell>
                    <TableCell align="right">{formatPValue(welchResult.pValue)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Cohen's d*</TableCell>
                    <TableCell align="right">{fmt(welchResult.dStar, 3)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell><strong>Result (α = {alpha})</strong></TableCell>
                    <TableCell align="right">
                      {welchResult.significant === null ? '—' : welchResult.significant ? (
                        <Chip icon={<CancelOutlinedIcon />} label="Reject H₀" color="error" size="small" />
                      ) : (
                        <Chip icon={<CheckCircleOutlineIcon />} label="Fail to Reject H₀" color="success" size="small" />
                      )}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            <Typography variant="body1" sx={{ mt: 2 }}>
              {`Welch's t-test: t(${fmt(welchResult.df, 2)}) = ${fmt(welchResult.statistic, 2)}, ${formatPClause(welchResult.pValue)}`}
            </Typography>
            <Typography variant="caption" color="text.secondary" display="block">
              d* = (m₁ − m₂) / √((s₁² + s₂²) / 2): the variances are averaged, not pooled.
            </Typography>

            {welchResult.significant === null && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                <Typography variant="body2">
                  <strong>Welch's t-test is undefined for these data.</strong>{' '}
                  {welchResult.interpretation ||
                    'The test statistic could not be computed, so there is no p-value and no conclusion to draw.'}
                </Typography>
              </Alert>
            )}

            {welchResult.significant !== null && (
              <Alert severity={welchResult.significant ? "warning" : "info"} sx={{ mt: 2 }}>
                <Typography variant="body2">
                  {welchResult.significant
                    ? `The two groups have significantly different means (${formatPClause(welchResult.pValue)} < ${alpha}).`
                    : `The two groups do not have significantly different means (${formatPClause(welchResult.pValue)} >= ${alpha}).`}
                </Typography>
              </Alert>
            )}
          </Paper>

          {/* Visualization */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Group Means with 95% Confidence Intervals
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <BarChart data={vizData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis label={{ value: 'Mean', angle: -90, position: 'insideLeft' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="value" fill="#8884d8" name="Mean">
                    <ErrorBar dataKey="error" width={4} strokeWidth={2} stroke="#f44336" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export */}
          <CodeExportPanel
            testType="welch_t_test"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              statistic: welchResult.statistic,
              pValue: welchResult.pValue,
              df: welchResult.df,
              meanDifference: welchResult.meanDifference,
              standardError: welchResult.standardError,
              ciLower: welchResult.ciLower,
              ciUpper: welchResult.ciUpper,
              dStar: welchResult.dStar,
              significant: welchResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />

          {/* Statistical Debugger */}
          <DebuggerPanel
            testType="welch_t_test"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              statistic: welchResult.statistic,
              pValue: welchResult.pValue,
              df: welchResult.df,
              meanDifference: welchResult.meanDifference,
              standardError: welchResult.standardError,
              significant: welchResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />
        </>
      )}

      {/* Paired t-test Results */}
      {pairedResult && !isTestBlocked && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Paired Samples t-test Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: μ_diff = 0 vs H₁: μ_diff ≠ 0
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
                    <TableCell>Mean Difference</TableCell>
                    <TableCell align="right">{fmt(pairedResult.sampleMean, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Standard Error</TableCell>
                    <TableCell align="right">{fmt(pairedResult.standardError, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>t-statistic</TableCell>
                    <TableCell align="right">{fmt(pairedResult.statistic, 4)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Degrees of Freedom</TableCell>
                    <TableCell align="right">{pairedResult.df}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>p-value</TableCell>
                    <TableCell align="right">{formatPValue(pairedResult.pValue)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell><strong>Result (α = {alpha})</strong></TableCell>
                    <TableCell align="right">
                      {pairedResult.significant ? (
                        <Chip icon={<CancelOutlinedIcon />} label="Reject H₀" color="error" size="small" />
                      ) : (
                        <Chip icon={<CheckCircleOutlineIcon />} label="Fail to Reject H₀" color="success" size="small" />
                      )}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            {/* significant === null means there is NO p-value: the statistic is undefined for
                this input (e.g. every observation identical, so t = 0/0). Falling through to
                the "not significant" branch would report a confident null result on data that
                cannot support one. */}
            {pairedResult.significant === null && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                <Typography variant="body2">
                  <strong>The paired t-test is undefined for these data.</strong>{' '}
                  {pairedResult.interpretation ||
                    'The test statistic could not be computed, so there is no p-value and no conclusion to draw.'}
                </Typography>
              </Alert>
            )}

            {pairedResult.significant !== null && (
            <Alert severity={pairedResult.significant ? "warning" : "info"} sx={{ mt: 2 }}>
              <Typography variant="body2">
                {pairedResult.significant
                  ? `There is a significant difference between the paired measurements (${formatPClause(pairedResult.pValue)} < ${alpha}).`
                  : `There is no significant difference between the paired measurements (${formatPClause(pairedResult.pValue)} >= ${alpha}).`}
              </Typography>
            </Alert>
          )}
          </Paper>

          {/* Visualization */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Paired Measurements Comparison
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <BarChart data={vizData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis label={{ value: 'Mean', angle: -90, position: 'insideLeft' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="value" fill="#8884d8" name="Mean">
                    <ErrorBar dataKey="error" width={4} strokeWidth={2} stroke="#f44336" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export */}
          <CodeExportPanel
            testType="paired_t_test"
            data={{
              values1: columnData,
              values2: columnData2,
              column1Name: selectedColumn,
              column2Name: selectedColumn2,
              n: columnData.length
            }}
            results={{
              statistic: pairedResult.statistic,
              pValue: pairedResult.pValue,
              df: pairedResult.df,
              meanDifference: pairedResult.sampleMean,
              standardError: pairedResult.standardError,
              significant: pairedResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />

          {/* Statistical Debugger */}
          <DebuggerPanel
            testType="paired_t_test"
            data={{
              values1: columnData,
              values2: columnData2,
              column1Name: selectedColumn,
              column2Name: selectedColumn2,
              n: columnData.length
            }}
            results={{
              statistic: pairedResult.statistic,
              pValue: pairedResult.pValue,
              df: pairedResult.df,
              meanDifference: pairedResult.sampleMean,
              standardError: pairedResult.standardError,
              significant: pairedResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha,
              alternative: 'two-sided'
            }}
          />
        </>
      )}

      {/* ANOVA Results */}
      {anovaResult && !isTestBlocked && (
        <>
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              One-way ANOVA Results
            </Typography>
            <Typography variant="caption" color="text.secondary" paragraph>
              H₀: All group means are equal vs H₁: At least one group mean differs
            </Typography>

            <TableContainer>
              <Table>
                <TableHead>
                  <TableRow sx={{ bgcolor: theme.palette.grey[isDarkMode ? 800 : 100] }}>
                    <TableCell><strong>Source</strong></TableCell>
                    <TableCell align="right"><strong>SS</strong></TableCell>
                    <TableCell align="right"><strong>df</strong></TableCell>
                    <TableCell align="right"><strong>MS</strong></TableCell>
                    <TableCell align="right"><strong>F</strong></TableCell>
                    <TableCell align="right"><strong>p-value</strong></TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  <TableRow>
                    <TableCell>Between Groups</TableCell>
                    <TableCell align="right">{fmt(anovaResult.ssb, 4)}</TableCell>
                    <TableCell align="right">{anovaResult.dfb}</TableCell>
                    <TableCell align="right">{fmt(anovaResult.msb, 4)}</TableCell>
                    <TableCell align="right">{fmt(anovaResult.fStatistic, 4)}</TableCell>
                    <TableCell align="right">{formatPValue(anovaResult.pValue)}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>Within Groups</TableCell>
                    <TableCell align="right">{fmt(anovaResult.ssw, 4)}</TableCell>
                    <TableCell align="right">{anovaResult.dfw}</TableCell>
                    <TableCell align="right">{fmt(anovaResult.msw, 4)}</TableCell>
                    <TableCell align="right">-</TableCell>
                    <TableCell align="right">-</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell><strong>Total</strong></TableCell>
                    <TableCell align="right"><strong>{fmt(anovaResult.ssb + anovaResult.ssw, 4)}</strong></TableCell>
                    <TableCell align="right"><strong>{Number.isFinite(anovaResult.dfb + anovaResult.dfw) ? anovaResult.dfb + anovaResult.dfw : '\u2014'}</strong></TableCell>
                    <TableCell align="right">-</TableCell>
                    <TableCell align="right">-</TableCell>
                    <TableCell align="right">-</TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </TableContainer>

            <Box sx={{ mt: 2 }}>
              <Chip
                icon={anovaResult.significant ? <CancelOutlinedIcon /> : <CheckCircleOutlineIcon />}
                label={anovaResult.significant ? "Reject H₀" : "Fail to Reject H₀"}
                color={anovaResult.significant ? "error" : "success"}
                sx={{ mr: 1 }}
              />
              <Chip
                label={`η² = ${fmt(anovaResult.etaSquared, 4)}`}
                color="primary"
                variant="outlined"
              />
            </Box>

            {/* significant === null means there is NO p-value: the statistic is undefined for
                this input (e.g. every observation identical, so t = 0/0). Falling through to
                the "not significant" branch would report a confident null result on data that
                cannot support one. */}
            {anovaResult.significant === null && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                <Typography variant="body2">
                  <strong>The one-way ANOVA is undefined for these data.</strong>{' '}
                  {anovaResult.interpretation ||
                    'The test statistic could not be computed, so there is no p-value and no conclusion to draw.'}
                </Typography>
              </Alert>
            )}

            {anovaResult.significant !== null && (
            <Alert severity={anovaResult.significant ? "warning" : "info"} sx={{ mt: 2 }}>
              <Typography variant="body2">
                {anovaResult.significant
                  ? `At least one group mean differs significantly from the others (${formatPClause(anovaResult.pValue)} < ${alpha}). Effect size η² = ${fmt(anovaResult.etaSquared, 4)}.`
                  : `All group means appear to be equal (${formatPClause(anovaResult.pValue)} >= ${alpha}).`}
              </Typography>
            </Alert>
          )}
          </Paper>

          {/* Visualization */}
          <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Group Means with 95% Confidence Intervals
            </Typography>
            <Box sx={{ width: '100%', height: 400 }}>
              <ResponsiveContainer>
                <BarChart data={vizData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis label={{ value: 'Mean', angle: -90, position: 'insideLeft' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="value" fill="#8884d8" name="Mean">
                    <ErrorBar dataKey="error" width={4} strokeWidth={2} stroke="#f44336" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Box>
          </Paper>

          {/* R/Python Code Export */}
          <CodeExportPanel
            testType="one_way_anova"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              fStatistic: anovaResult.fStatistic,
              pValue: anovaResult.pValue,
              dfb: anovaResult.dfb,
              dfw: anovaResult.dfw,
              ssb: anovaResult.ssb,
              ssw: anovaResult.ssw,
              msb: anovaResult.msb,
              msw: anovaResult.msw,
              etaSquared: anovaResult.etaSquared,
              significant: anovaResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha
            }}
          />

          {/* Statistical Debugger */}
          <DebuggerPanel
            testType="one_way_anova"
            data={{
              groups: groupedData,
              columnName: selectedColumn,
              groupColumn: groupColumn
            }}
            results={{
              statistic: anovaResult.fStatistic,
              pValue: anovaResult.pValue,
              dfb: anovaResult.dfb,
              dfw: anovaResult.dfw,
              etaSquared: anovaResult.etaSquared,
              significant: anovaResult.significant
            }}
            assumptions={guardianReport || {}}
            options={{
              alpha
            }}
          />

          {anovaResult.significant && (
            <Alert severity="info" sx={{ mt: 2 }}>
              <Typography variant="body2">
                <strong>Post-hoc Analysis Recommended:</strong> Since ANOVA is significant,
                perform post-hoc tests (e.g., Tukey HSD) to determine which specific group
                pairs differ from each other.
              </Typography>
            </Alert>
          )}
        </>
      )}

      {/* Selection prompts */}
      {!testType && (
        <Alert severity="info">
          <Typography variant="body2">
            Please select a <strong>test type</strong> to begin.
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
              testType={testType}
              guardianReport={guardianReport}
            />
          ) : (
            <Alert severity="info" sx={{ mt: 2 }}>
              <Typography variant="body2">
                No data available for visualization. Please upload data and select a test type first.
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

export default ParametricTests;
