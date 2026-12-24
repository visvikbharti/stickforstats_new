import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Paper,
  Typography,
  Grid,
  Card,
  CardContent,
  Tabs,
  Tab,
  Button,
  TextField,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  Alert,
  Chip,
  Divider,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Accordion,
  AccordionSummary,
  AccordionDetails
} from '@mui/material';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine
} from 'recharts';
import { multipleTestingAdjustments } from '../../utils/advancedStatistics';
import jStat from 'jstat';
import {
  runPowerCalculation,
  runSampleSizeCalculation,
  runPowerCurve,
} from '../statistical-analysis/utils/hubTestService';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import AssessmentIcon from '@mui/icons-material/Assessment';
import ScienceIcon from '@mui/icons-material/Science';

// Guardian Integration - Step 1: Import Dependencies
import GuardianService from '../../services/GuardianService';
import GuardianWarning from '../Guardian/GuardianWarning';
import TheTestDoesNotRun from '../Guardian/TheTestDoesNotRun';
import { doesNotRun } from '../Guardian/theAnswer';
import { RANK_TESTS_PAGE, handOverTo } from '../Guardian/whereATestRuns';
import { formatPValue, formatSixSignificant } from '../../utils/formatStats';
import { endpoints, getApiUrl } from '../../config/apiConfig';
import { A_P_VALUE_IS, typedPValue } from '../../utils/typedNumber';

/**
 * The tests of the menu, in its order, each with the name under which Guardian is asked about it. For two
 * independent samples Welch's test stands first and is the one that the page opens with; Student's t-test and
 * the classical F test stand beside it under their names in the registry of procedures.
 */
export const TESTS_OF_THE_PAGE = [
  { value: 'welch-t-test', name: "Welch's t-test", guardian: 'welch_t_test' },
  { value: 't-test', name: "Student's t-test (equal variances)", guardian: 'student_t' },
  { value: 'mann-whitney', name: 'Mann-Whitney U Test', guardian: null },
  { value: 'welch-anova', name: "Welch's ANOVA", guardian: 'welch_anova' },
  { value: 'anova', name: 'One-way ANOVA (equal variances)', guardian: 'one_way_anova' },
  { value: 'chi-square', name: 'Chi-Square Test', guardian: null },
];
const theTest = (value) => TESTS_OF_THE_PAGE.find((test) => test.value === value);
// Beside a finding on Student's t-test or the classical F test an answer may name Welch's test: it runs here.
const WELCH_IN_PLACE_OF = {
  't-test': { named: 'welch_t_test', value: 'welch-t-test' },
  anova: { named: 'welch_anova', value: 'welch-anova' },
};

/**
 * Welch's t-test of two samples. The variances are not pooled: the standard error is
 * sqrt(s1^2/n1 + s2^2/n2), and the degrees of freedom are those of Welch and Satterthwaite.
 */
export const welchTTest = (data1, data2, hypothesisType = 'two-sided', alpha = 0.05) => {
  const n1 = data1.length;
  const n2 = data2.length;
  const mean1 = jStat.mean(data1);
  const mean2 = jStat.mean(data2);
  const var1 = jStat.variance(data1, true);
  const var2 = jStat.variance(data2, true);
  const q1 = var1 / n1;
  const q2 = var2 / n2;
  const se = Math.sqrt(q1 + q2);
  const t = (mean1 - mean2) / se;
  const df = Math.pow(q1 + q2, 2) / (q1 * q1 / (n1 - 1) + q2 * q2 / (n2 - 1));

  let pValue;
  if (hypothesisType === 'two-sided') {
    pValue = 2 * (1 - jStat.studentt.cdf(Math.abs(t), df));
  } else if (hypothesisType === 'greater') {
    pValue = 1 - jStat.studentt.cdf(t, df);
  } else {
    pValue = jStat.studentt.cdf(t, df);
  }

  // Cohen's d is a description of the two samples, with their pooled standard deviation
  const pooledVar = ((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2);
  const half = jStat.studentt.inv(1 - alpha / 2, df) * se;

  return {
    testStatistic: t,
    pValue,
    degreesOfFreedom: df,
    mean1,
    mean2,
    difference: mean1 - mean2,
    standardError: se,
    confidenceInterval: [(mean1 - mean2) - half, (mean1 - mean2) + half],
    effectSize: (mean1 - mean2) / Math.sqrt(pooledVar),
    sampleSize1: n1,
    sampleSize2: n2,
  };
};

/**
 * Welch's ANOVA of two or more groups (Welch 1951): each group is weighted by its size over its
 * variance, and the second degrees of freedom are estimated from the data.
 */
export const welchAnova = (groups) => {
  const k = groups.length;
  const sizes = groups.map((group) => group.length);
  const means = groups.map((group) => jStat.mean(group));
  const weights = groups.map((group, i) => sizes[i] / jStat.variance(group, true));
  const total = weights.reduce((sum, w) => sum + w, 0);
  const weightedMean = weights.reduce((sum, w, i) => sum + w * means[i], 0) / total;
  const between = weights.reduce((sum, w, i) => sum + w * Math.pow(means[i] - weightedMean, 2), 0) / (k - 1);
  const lambda = weights.reduce((sum, w, i) => sum + Math.pow(1 - w / total, 2) / (sizes[i] - 1), 0);
  const F = between / (1 + (2 * (k - 2) / (k * k - 1)) * lambda);
  const dfBetween = k - 1;
  const dfWithin = (k * k - 1) / (3 * lambda);

  return {
    testStatistic: F,
    pValue: 1 - jStat.centralF.cdf(F, dfBetween, dfWithin),
    dfBetween,
    dfWithin,
    groupMeans: means,
  };
};

const AdvancedStatisticalTests = () => {
  const [activeTab, setActiveTab] = useState(0);
  const [testType, setTestType] = useState('welch-t-test');
  const [data1, setData1] = useState('5.1, 5.5, 4.9, 5.0, 5.2, 5.3, 4.8, 5.4, 5.1, 5.2');
  const [data2, setData2] = useState('5.7, 5.9, 6.1, 5.8, 6.0, 5.9, 6.2, 5.8, 6.1, 5.9');
  const [hypothesisType, setHypothesisType] = useState('two-sided');
  const [alpha, setAlpha] = useState(0.05);
  const [testResults, setTestResults] = useState(null);
  const [testError, setTestError] = useState(null);

  // Guardian Integration - Step 2: State Variables
  const [guardianResult, setGuardianResult] = useState(null);
  const [isCheckingAssumptions, setIsCheckingAssumptions] = useState(false);
  // True only when the answer says that the test does not run. A finding stops nothing.
  const stopped = doesNotRun(guardianResult);
  
  // Multiple testing state
  // Each field of a p-value holds what was typed. An empty field is no p-value: it is not corrected as a 0.
  const [multipleTests, setMultipleTests] = useState([
    { name: 'Test 1', pValue: '0.012' },
    { name: 'Test 2', pValue: '0.045' },
    { name: 'Test 3', pValue: '0.089' },
    { name: 'Test 4', pValue: '0.003' },
    { name: 'Test 5', pValue: '0.023' }
  ]);
  const [correctionMethod, setCorrectionMethod] = useState('bonferroni');
  const [adjustedResults, setAdjustedResults] = useState(null);
  const [correctionRefused, setCorrectionRefused] = useState(null);

  // Power analysis state
  const [powerCurve, setPowerCurve] = useState([]);
  const [powerError, setPowerError] = useState(null);
  const [requiredN, setRequiredN] = useState({ p80: null, p90: null });
  const [powerSettings, setPowerSettings] = useState({
    effectSize: 0.5,
    sampleSize: 30,
    alpha: 0.05,
    power: null
  });
  // Monotonic id: only the newest power request may write its answer. See calculatePower.
  const powerRequestRef = useRef(0);

  // Parse data string to array
  const parseData = (dataString) => {
    return dataString.split(',').map(x => parseFloat(x.trim())).filter(x => !isNaN(x));
  };

  // A rank test that Guardian's answer names runs on the page of the rank tests, on the two samples.
  const navigate = useNavigate();
  const handOver = (test) => handOverTo(test, { groups: { 'Sample 1': parseData(data1), 'Sample 2': parseData(data2) } }, 'test');

  // Guardian Integration - Step 3: Validation Logic
  useEffect(() => {
    const validateTestData = async () => {
      // Only the four tests that are Guardian procedures are asked about
      if (!theTest(testType)?.guardian) {
        setGuardianResult(null);
        return;
      }

      const arr1 = parseData(data1);
      const arr2 = parseData(data2);

      // Need valid data to validate
      if (arr1.length < 3 || arr2.length < 3) {
        setGuardianResult(null);
        return;
      }

      try {
        setIsCheckingAssumptions(true);

        // Guardian is asked about the test that the page computes, by that test's own name.
        const result = await GuardianService.checkAssumptions(
          [arr1, arr2],
          theTest(testType).guardian,
          alpha
        );

        setGuardianResult(result);

        // Guardian validation result received

      } catch (error) {
        console.error('[AdvancedStatisticalTests] Guardian validation error:', error);
        setGuardianResult(null);
      } finally {
        setIsCheckingAssumptions(false);
      }
    };

    validateTestData();
  }, [data1, data2, testType, alpha]);

  // Perform statistical test
  const performTest = async () => {
    const arr1 = parseData(data1);
    const arr2 = parseData(data2);
    
    if (arr1.length === 0 || arr2.length === 0) {
      alert('Please enter valid data');
      return;
    }
    setTestError(null);

    if (testType === 'mann-whitney') {
      setTestResults(null);
      try {
        const answered = await askTheServerForMannWhitney(arr1, arr2);
        setTestResults({ ...answered, testName: theTest(testType)?.name });
      } catch (error) {
        setTestError(`The Mann-Whitney U test was not computed: ${error.message || 'the server did not answer.'} Nothing is computed in the browser in its place.`);
      }
      return;
    }

    let results = {};
    
    switch (testType) {
      case 'welch-t-test':
        results = welchTTest(arr1, arr2, hypothesisType, alpha);
        break;
      case 't-test':
        results = performTTest(arr1, arr2);
        break;
      case 'welch-anova':
        results = welchAnova([arr1, arr2]);
        break;
      case 'anova':
        results = performANOVA([arr1, arr2]);
        break;
      case 'chi-square':
        results = performChiSquare(arr1, arr2);
        break;
      default:
        break;
    }
    
    // the result carries the name of the test that was computed
    setTestResults({ ...results, testName: theTest(testType)?.name });
  };

  // Student's t-test, with the pooled variance
  const performTTest = (data1, data2) => {
    const n1 = data1.length;
    const n2 = data2.length;
    const mean1 = jStat.mean(data1);
    const mean2 = jStat.mean(data2);
    const var1 = jStat.variance(data1, true);
    const var2 = jStat.variance(data2, true);
    
    // Pooled variance
    const pooledVar = ((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2);
    const se = Math.sqrt(pooledVar * (1/n1 + 1/n2));
    const t = (mean1 - mean2) / se;
    const df = n1 + n2 - 2;
    
    let pValue;
    if (hypothesisType === 'two-sided') {
      pValue = 2 * (1 - jStat.studentt.cdf(Math.abs(t), df));
    } else if (hypothesisType === 'greater') {
      pValue = 1 - jStat.studentt.cdf(t, df);
    } else {
      pValue = jStat.studentt.cdf(t, df);
    }
    
    // Effect size (Cohen's d)
    const cohensD = (mean1 - mean2) / Math.sqrt(pooledVar);
    
    return {
      testStatistic: t,
      pValue,
      degreesOfFreedom: df,
      mean1,
      mean2,
      difference: mean1 - mean2,
      standardError: se,
      confidenceInterval: [
        (mean1 - mean2) - jStat.studentt.inv(1 - alpha/2, df) * se,
        (mean1 - mean2) + jStat.studentt.inv(1 - alpha/2, df) * se
      ],
      effectSize: cohensD,
      sampleSize1: n1,
      sampleSize2: n2
    };
  };

  // The Mann-Whitney U test is computed by the server, as on the analysis hub: its route gives the exact p-value where
  // it can be counted and the normal approximation with the correction for ties where it cannot, and it names its method.
  // (Until version 1.3.0 this page computed U and a p-value itself, by a normal approximation without a correction for ties.)
  const askTheServerForMannWhitney = async (group1, group2) => {
    const response = await fetch(getApiUrl(endpoints.nonparametric.mannWhitney), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ group1, group2, alternative: 'two-sided', use_continuity: true, calculate_effect_size: true }),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(payload?.error || payload?.detail || `The server answered ${response.status}.`);
    }
    const inner = payload?.high_precision_result || payload?.results;
    if (!inner) throw new Error('The server returned no result for this test.');
    const number = (value) => (value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value));
    return {
      testStatistic: number(inner.u_statistic) ?? number(inner.test_statistic),
      zScore: number(inner.z_score),
      pValue: number(inner.exact_p_value) ?? number(inner.p_value),
      method: inner.method || null,
      sampleSize1: group1.length,
      sampleSize2: group2.length,
    };
  };

  // One-way ANOVA
  const performANOVA = (groups) => {
    const k = groups.length;
    const N = groups.reduce((sum, group) => sum + group.length, 0);
    const grandMean = groups.flat().reduce((sum, x) => sum + x, 0) / N;
    
    // Between-group sum of squares
    const SSB = groups.reduce((sum, group) => {
      const groupMean = jStat.mean(group);
      return sum + group.length * Math.pow(groupMean - grandMean, 2);
    }, 0);
    
    // Within-group sum of squares
    const SSW = groups.reduce((sum, group) => {
      const groupMean = jStat.mean(group);
      return sum + group.reduce((groupSum, x) => groupSum + Math.pow(x - groupMean, 2), 0);
    }, 0);
    
    const dfBetween = k - 1;
    const dfWithin = N - k;
    const MSB = SSB / dfBetween;
    const MSW = SSW / dfWithin;
    const F = MSB / MSW;
    const pValue = 1 - jStat.centralF.cdf(F, dfBetween, dfWithin);
    
    return {
      testStatistic: F,
      pValue,
      dfBetween,
      dfWithin,
      meanSquareBetween: MSB,
      meanSquareWithin: MSW,
      groupMeans: groups.map(g => jStat.mean(g)),
      grandMean
    };
  };

  // Chi-square test (for demonstration, treating as frequency data)
  const performChiSquare = (observed, expected) => {
    // For demonstration, we'll create a simple contingency table
    const chiSquare = observed.reduce((sum, obs, i) => {
      const exp = expected[i] || jStat.mean(expected);
      return sum + Math.pow(obs - exp, 2) / exp;
    }, 0);
    
    const df = Math.min(observed.length, expected.length) - 1;
    const pValue = 1 - jStat.chisquare.cdf(chiSquare, df);
    
    return {
      testStatistic: chiSquare,
      pValue,
      degreesOfFreedom: df
    };
  };

  // Apply multiple testing corrections
  const applyMultipleTestingCorrection = () => {
    // The fields are read here. A field that holds no p-value stops the correction: the page names it.
    const read = multipleTests.map(t => typedPValue(t.pValue));
    const without = multipleTests.filter((_, i) => read[i] === null).map(t => `"${t.name}"`);
    if (without.length > 0) {
      const named = without.length === 1 ? without[0] : `${without.slice(0, -1).join(', ')} and ${without[without.length - 1]}`;
      setCorrectionRefused(`${named} ${without.length === 1 ? 'holds' : 'hold'} no p-value. ${A_P_VALUE_IS} No correction was applied.`);
      setAdjustedResults(null);
      return;
    }
    setCorrectionRefused(null);
    const pValues = read;
    let results;
    
    switch (correctionMethod) {
      case 'bonferroni':
        results = multipleTestingAdjustments.bonferroni(pValues, alpha);
        break;
      case 'holm':
        results = multipleTestingAdjustments.holmBonferroni(pValues, alpha);
        break;
      case 'fdr':
        results = multipleTestingAdjustments.benjaminiHochberg(pValues, alpha);
        break;
      default:
        results = { adjustedPValues: pValues, rejected: pValues.map(p => p < alpha) };
    }
    
    // The table of results shows the tests that were corrected, not the fields as they stand later.
    setAdjustedResults({ ...results, tests: multipleTests.map((t, i) => ({ name: t.name, pValue: read[i] })) });
  };

  /**
   * Power, and the sample size to reach it. Both on the backend, against the exact non-central t.
   *
   * What was here mixed two distributions in a single expression:
   *
   *     criticalValue = jStat.studentt.inv(1 - alpha/2, 2n - 2)   <- a t critical value
   *     power = 1 - jStat.normal.cdf(criticalValue - ncp) + ...   <- fed into a NORMAL CDF
   *
   * A t critical value evaluated against the standard normal is not an approximation of the
   * non-central t; it is a different quantity. Its own comment said "(simplified)", and the
   * number it produced was written straight into `powerSettings.power` and displayed as the
   * study's power.
   *
   * The sample size used ceil(2 * ((za + zb) / d)^2), the normal closed form, which returns 63
   * for d = 0.5 at 80% power. The answer is 64; at 63 the true power is 0.795.
   */
  const calculatePower = useCallback(async () => {
    const { effectSize, sampleSize, alpha: powerAlpha } = powerSettings;
    setPowerError(null);

    // Only the newest request may write the answer. Clearing the power when the inputs change (see
    // the effect below) is not enough on its own: it no-ops while a request is already in flight,
    // so clicking Calculate at d = 0.5, then typing 0.8 before the response lands, wrote the
    // d = 0.5 power under the d = 0.8 inputs. Two quick clicks with different inputs raced the
    // same way -- nothing sequenced the responses.
    const requestId = ++powerRequestRef.current;

    try {
      const result = await runPowerCalculation({
        testType: 't-test',
        effectSize,
        sampleSize,
        alpha: powerAlpha,
      });
      if (requestId !== powerRequestRef.current) return; // a newer request has superseded this one
      // null when the design cannot support the test -- it stays null, and renders as an em dash.
      setPowerSettings((previous) => ({ ...previous, power: result.power }));
    } catch (err) {
      if (requestId !== powerRequestRef.current) return;
      setPowerError(err.message);
      setPowerSettings((previous) => ({ ...previous, power: null }));
    }
  }, [powerSettings]);

  /**
   * The headline power is computed on a button click. The curve and the required-N cards beneath
   * it refresh on every keystroke. So they drifted apart: change the effect size from 0.5 to 0.8
   * without re-clicking Calculate and the curve and "Required sample size" both moved to d = 0.8
   * while "Statistical Power: 47.8%" went on showing the d = 0.5 answer, under the new inputs.
   *
   * A stale number is not a smaller version of a wrong number -- it is a wrong number, and this
   * one was wrong in the direction of whatever the user had just typed. An answer that no longer
   * corresponds to the inputs on screen is withdrawn, not left standing.
   *
   * Deps are the INPUTS only. `power` is not among them, so the click that sets it does not
   * immediately clear it.
   */
  useEffect(() => {
    // Invalidate anything in flight as well as anything already on screen: a request launched under
    // the OLD inputs must not be allowed to answer under the new ones.
    powerRequestRef.current += 1;
    setPowerSettings((previous) => (previous.power == null ? previous : { ...previous, power: null }));
    setPowerError(null);
  }, [powerSettings.effectSize, powerSettings.sampleSize, powerSettings.alpha]);

  // These used to be called straight from the render -- `{calculateSampleSize(0.8)} per group` --
  // which was fine while the answer came from a synchronous closed form and is not now. They are
  // fetched once per parameter change instead.
  useEffect(() => {
    let cancelled = false;
    const { effectSize, alpha: powerAlpha } = powerSettings;

    Promise.all(
      [0.8, 0.9].map((target) =>
        runSampleSizeCalculation({ testType: 't-test', effectSize, power: target, alpha: powerAlpha })
          .then((result) => result.requiredN)
          .catch(() => null)
      )
    ).then(([p80, p90]) => {
      if (!cancelled) setRequiredN({ p80, p90 });
    });

    return () => {
      cancelled = true;
    };
  }, [powerSettings.effectSize, powerSettings.alpha]);

  // The power curve, from the same exact endpoint rather than recomputed inline with the hybrid
  // formula above.
  useEffect(() => {
    let cancelled = false;

    runPowerCurve({
      testType: 't-test',
      effectSize: powerSettings.effectSize,
      alpha: powerSettings.alpha,
      nMin: 4,
      nMax: 200,
      step: 4,
    })
      .then((points) => {
        if (!cancelled) {
          setPowerCurve(points.map((point) => ({ sampleSize: point.n, power: point.power * 100 })));
        }
      })
      .catch(() => {
        if (!cancelled) setPowerCurve([]);
      });

    return () => {
      cancelled = true;
    };
  }, [powerSettings.effectSize, powerSettings.alpha]);

  return (
    <Box sx={{ p: 3 }}>
      <Typography variant="h4" gutterBottom>
        Advanced Statistical Tests
      </Typography>

      <Alert severity="info" sx={{ mb: 3 }}>
        Perform comprehensive statistical analyses with multiple testing corrections, power analysis, and effect size calculations
      </Alert>

      <Paper sx={{ mb: 3 }}>
        <Tabs value={activeTab} onChange={(e, v) => setActiveTab(v)}>
          <Tab label="Hypothesis Testing" />
          <Tab label="Multiple Testing" />
          <Tab label="Power Analysis" />
          <Tab label="Effect Sizes" />
          <Tab label="Test Selection Guide" />
        </Tabs>
      </Paper>

      {activeTab === 0 && (
        <Grid container spacing={3}>
          <Grid item xs={12} md={6}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  Test Configuration
                </Typography>

                <FormControl fullWidth sx={{ mb: 2 }}>
                  <InputLabel>Test Type</InputLabel>
                  <Select
                    value={testType}
                    onChange={(e) => setTestType(e.target.value)}
                  >
                    {TESTS_OF_THE_PAGE.map(({ value, name }) => (
                      <MenuItem key={value} value={value}>{name}</MenuItem>
                    ))}
                  </Select>
                </FormControl>

                <TextField
                  label="Group 1 Data"
                  multiline
                  rows={3}
                  value={data1}
                  onChange={(e) => setData1(e.target.value)}
                  fullWidth
                  sx={{ mb: 2 }}
                  helperText="Enter comma-separated values"
                />

                <TextField
                  label="Group 2 Data"
                  multiline
                  rows={3}
                  value={data2}
                  onChange={(e) => setData2(e.target.value)}
                  fullWidth
                  sx={{ mb: 2 }}
                  helperText="Enter comma-separated values"
                />

                <FormControl fullWidth sx={{ mb: 2 }}>
                  <InputLabel>Alternative Hypothesis</InputLabel>
                  <Select
                    value={hypothesisType}
                    onChange={(e) => setHypothesisType(e.target.value)}
                  >
                    <MenuItem value="two-sided">Two-sided</MenuItem>
                    <MenuItem value="greater">Greater</MenuItem>
                    <MenuItem value="less">Less</MenuItem>
                  </Select>
                </FormControl>

                <TextField
                  label="Significance Level (α)"
                  type="number"
                  value={alpha}
                  onChange={(e) => setAlpha(parseFloat(e.target.value))}
                  fullWidth
                  sx={{ mb: 2 }}
                  inputProps={{ min: 0.001, max: 0.5, step: 0.01 }}
                />

                {/* Guardian Integration - Step 4: GuardianWarning Component */}
                {guardianResult && theTest(testType)?.guardian && (
                  <Box sx={{ mb: 2 }}>
                    <GuardianWarning
                      guardianReport={guardianResult}
                      onSelectAlternative={(test) => {
                        // Welch's tests run here; a rank test runs on the page of the rank tests
                        const here = WELCH_IN_PLACE_OF[testType];
                        if (here && here.named === test) setTestType(here.value);
                        else navigate(RANK_TESTS_PAGE, { state: handOver(test) });
                      }}
                      runsHere={(test) => WELCH_IN_PLACE_OF[testType]?.named === test || Boolean(handOver(test))}
                      onViewEvidence={() => {
                        // Visual evidence requested
                      }}
                      data={[parseData(data1), parseData(data2)]}
                      alpha={alpha}
                      onTransformComplete={(transformedData, transformationType, transformParams) => {
                        if (Array.isArray(transformedData) && transformedData.length >= 2) {
                          const transformed1 = transformedData[0];
                          const transformed2 = transformedData[1];
                          setData1(transformed1.join(', '));
                          setData2(transformed2.join(', '));
                          // Data transformed, re-validating
                        }
                      }}
                    />
                  </Box>
                )}

                <Button
                  variant="contained"
                  fullWidth
                  startIcon={<PlayArrowIcon />}
                  onClick={performTest}
                  disabled={isCheckingAssumptions || stopped}
                >
                  {isCheckingAssumptions
                    ? 'Validating Assumptions...'
                    : stopped
                    ? 'This test does not run'
                    : 'Perform Test'}
                </Button>

                <TheTestDoesNotRun report={guardianResult} sx={{ mt: 2 }} />
              </CardContent>
            </Card>
          </Grid>

          <Grid item xs={12} md={6}>
            {testError && (
              <Alert severity="error" sx={{ mb: 2 }} data-testid="the-test-was-not-computed">{testError}</Alert>
            )}
            {testResults && (
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom data-testid="title-of-the-result">
                    {testResults.testName ? `${testResults.testName}: results` : 'Test Results'}
                  </Typography>

                  <TableContainer>
                    <Table size="small">
                      <TableBody>
                        <TableRow>
                          <TableCell>Test Statistic</TableCell>
                          <TableCell align="right">{formatSixSignificant(testResults.testStatistic)}</TableCell>
                        </TableRow>
                        <TableRow>
                          <TableCell>p-value</TableCell>
                          <TableCell align="right">
                            <Chip 
                              label={formatPValue(testResults.pValue)} 
                              color={testResults.pValue < alpha ? 'error' : 'success'}
                              size="small"
                            />
                          </TableCell>
                        </TableRow>
                        {testResults.method && (
                          <TableRow>
                            <TableCell>Method</TableCell>
                            <TableCell align="right" data-testid="method-of-the-result">{testResults.method}</TableCell>
                          </TableRow>
                        )}
                        {testResults.degreesOfFreedom && (
                          <TableRow>
                            <TableCell>Degrees of Freedom</TableCell>
                            <TableCell align="right">
                              {Number.isInteger(testResults.degreesOfFreedom)
                                ? testResults.degreesOfFreedom
                                : testResults.degreesOfFreedom.toFixed(4)}
                            </TableCell>
                          </TableRow>
                        )}
                        {testResults.effectSize && (
                          <TableRow>
                            <TableCell>Effect Size (Cohen's d)</TableCell>
                            <TableCell align="right">{formatSixSignificant(testResults.effectSize)}</TableCell>
                          </TableRow>
                        )}
                        {testResults.confidenceInterval && (
                          <TableRow>
                            <TableCell>95% CI</TableCell>
                            <TableCell align="right">
                              [{formatSixSignificant(testResults.confidenceInterval[0])}, {formatSixSignificant(testResults.confidenceInterval[1])}]
                            </TableCell>
                          </TableRow>
                        )}
                      </TableBody>
                    </Table>
                  </TableContainer>

                  <Alert 
                    severity={testResults.pValue < alpha ? 'warning' : 'info'} 
                    sx={{ mt: 2 }}
                  >
                    {testResults.pValue < alpha 
                      ? `Reject null hypothesis at α = ${alpha}` 
                      : `Fail to reject null hypothesis at α = ${alpha}`}
                  </Alert>

                  {testResults.mean1 && testResults.mean2 && (
                    <Box sx={{ mt: 3 }}>
                      <Typography variant="subtitle2" gutterBottom>
                        Group Statistics
                      </Typography>
                      <Typography variant="body2">
                        Group 1 Mean: {formatSixSignificant(testResults.mean1)} (n = {testResults.sampleSize1})
                      </Typography>
                      <Typography variant="body2">
                        Group 2 Mean: {formatSixSignificant(testResults.mean2)} (n = {testResults.sampleSize2})
                      </Typography>
                      <Typography variant="body2">
                        Difference: {formatSixSignificant(testResults.difference)} ± {formatSixSignificant(testResults.standardError)}
                      </Typography>
                    </Box>
                  )}
                </CardContent>
              </Card>
            )}
          </Grid>
        </Grid>
      )}

      {activeTab === 1 && (
        <Grid container spacing={3}>
          <Grid item xs={12} md={6}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  Multiple Testing Correction
                </Typography>

                <FormControl fullWidth sx={{ mb: 2 }}>
                  <InputLabel>Correction Method</InputLabel>
                  <Select
                    value={correctionMethod}
                    onChange={(e) => setCorrectionMethod(e.target.value)}
                  >
                    <MenuItem value="bonferroni">Bonferroni</MenuItem>
                    <MenuItem value="holm">Holm-Bonferroni</MenuItem>
                    <MenuItem value="fdr">Benjamini-Hochberg (FDR)</MenuItem>
                  </Select>
                </FormControl>

                <Typography variant="subtitle2" gutterBottom>
                  P-values to Adjust
                </Typography>

                {multipleTests.map((test, index) => (
                  <Box key={index} sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                    <TextField
                      label={test.name}
                      value={test.pValue}
                      onChange={(e) => {
                        const newTests = [...multipleTests];
                        newTests[index] = { ...test, pValue: e.target.value };
                        setMultipleTests(newTests);
                      }}
                      size="small"
                      sx={{ mr: 1 }}
                      inputProps={{ inputMode: 'decimal' }}
                    />
                    <Button
                      size="small"
                      color="error"
                      onClick={() => {
                        setMultipleTests(multipleTests.filter((_, i) => i !== index));
                      }}
                    >
                      Remove
                    </Button>
                  </Box>
                ))}

                <Button
                  size="small"
                  onClick={() => {
                    setMultipleTests([...multipleTests, { 
                      name: `Test ${multipleTests.length + 1}`, 
                      pValue: '0.05'
                    }]);
                  }}
                  sx={{ mb: 2 }}
                >
                  Add Test
                </Button>

                <TextField
                  label="Family-wise Error Rate (α)"
                  type="number"
                  value={alpha}
                  onChange={(e) => setAlpha(parseFloat(e.target.value))}
                  fullWidth
                  sx={{ mb: 2 }}
                  inputProps={{ min: 0.001, max: 0.5, step: 0.01 }}
                />

                <Button
                  variant="contained"
                  fullWidth
                  onClick={applyMultipleTestingCorrection}
                >
                  Apply Correction
                </Button>

                {correctionRefused && (
                  <Alert severity="error" sx={{ mt: 2 }} data-testid="correction-refused">
                    {correctionRefused}
                  </Alert>
                )}
              </CardContent>
            </Card>
          </Grid>

          <Grid item xs={12} md={6}>
            {adjustedResults && (
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    Adjusted Results
                  </Typography>

                  <TableContainer>
                    <Table size="small">
                      <TableHead>
                        <TableRow>
                          <TableCell>Test</TableCell>
                          <TableCell>Original p</TableCell>
                          <TableCell>Adjusted p</TableCell>
                          <TableCell>Reject H₀</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {adjustedResults.tests.map((test, index) => (
                          <TableRow key={index}>
                            <TableCell>{test.name}</TableCell>
                            <TableCell>{formatPValue(test.pValue)}</TableCell>
                            <TableCell>{formatPValue(adjustedResults.adjustedPValues[index])}</TableCell>
                            <TableCell>
                              <Chip
                                label={adjustedResults.rejected[index] ? 'Yes' : 'No'}
                                color={adjustedResults.rejected[index] ? 'error' : 'default'}
                                size="small"
                              />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableContainer>

                  <Alert severity="info" sx={{ mt: 2 }}>
                    {correctionMethod === 'bonferroni' && (
                      <span>Bonferroni: Adjusted α = {(alpha / adjustedResults.tests.length).toFixed(4)}</span>
                    )}
                    {correctionMethod === 'fdr' && (
                      <span>FDR control at {alpha * 100}%</span>
                    )}
                  </Alert>
                </CardContent>
              </Card>
            )}
          </Grid>
        </Grid>
      )}

      {activeTab === 2 && (
        <Grid container spacing={3}>
          <Grid item xs={12} md={6}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  Power Analysis
                </Typography>

                <TextField
                  label="Effect Size (Cohen's d)"
                  type="number"
                  value={powerSettings.effectSize}
                  onChange={(e) => setPowerSettings({
                    ...powerSettings,
                    effectSize: parseFloat(e.target.value)
                  })}
                  fullWidth
                  sx={{ mb: 2 }}
                  inputProps={{ min: 0, max: 3, step: 0.1 }}
                  helperText="Small: 0.2, Medium: 0.5, Large: 0.8"
                />

                <TextField
                  label="Sample Size (per group)"
                  type="number"
                  value={powerSettings.sampleSize}
                  onChange={(e) => setPowerSettings({
                    ...powerSettings,
                    sampleSize: parseInt(e.target.value)
                  })}
                  fullWidth
                  sx={{ mb: 2 }}
                  inputProps={{ min: 5, max: 1000, step: 5 }}
                />

                <TextField
                  label="Significance Level (α)"
                  type="number"
                  value={powerSettings.alpha}
                  onChange={(e) => setPowerSettings({
                    ...powerSettings,
                    alpha: parseFloat(e.target.value)
                  })}
                  fullWidth
                  sx={{ mb: 2 }}
                  inputProps={{ min: 0.001, max: 0.1, step: 0.01 }}
                />

                <Button
                  variant="contained"
                  fullWidth
                  onClick={calculatePower}
                  sx={{ mb: 2 }}
                >
                  Calculate Power
                </Button>

                {powerError && (
                  <Alert severity="error" sx={{ mb: 2 }}>
                    {powerError}
                  </Alert>
                )}

                {/* `power && ...` also hides a power of exactly 0, which is a real answer. */}
                {powerSettings.power != null && (
                  <Alert severity="info">
                    Statistical Power: {(powerSettings.power * 100).toFixed(1)}%
                  </Alert>
                )}

                <Divider sx={{ my: 2 }} />

                <Typography variant="subtitle2" gutterBottom>
                  Sample Size Calculator
                </Typography>

                <Typography variant="body2" sx={{ mb: 2 }}>
                  Required sample size for 80% power: {requiredN.p80 ?? '—'} per group
                </Typography>
                <Typography variant="body2">
                  Required sample size for 90% power: {requiredN.p90 ?? '—'} per group
                </Typography>
              </CardContent>
            </Card>
          </Grid>

          <Grid item xs={12} md={6}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  Power Curve
                </Typography>

                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={powerCurve}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="sampleSize" label={{ value: 'Sample Size', position: 'insideBottom', offset: -5 }} />
                    <YAxis label={{ value: 'Power (%)', angle: -90, position: 'insideLeft' }} />
                    <Tooltip formatter={(value) => `${value.toFixed(1)}%`} />
                    <Line type="monotone" dataKey="power" stroke="#8884d8" strokeWidth={2} dot={false} />
                    <ReferenceLine y={80} stroke="red" strokeDasharray="5 5" label="80% Power" />
                    <ReferenceLine y={90} stroke="green" strokeDasharray="5 5" label="90% Power" />
                  </LineChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      )}

      {activeTab === 3 && (
        <Grid container spacing={3}>
          <Grid item xs={12}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  Effect Size Guide
                </Typography>

                <Grid container spacing={2}>
                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle1" gutterBottom color="primary">
                        Cohen's d (Mean Differences)
                      </Typography>
                      <Table size="small">
                        <TableBody>
                          <TableRow>
                            <TableCell>Small</TableCell>
                            <TableCell>0.2</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Medium</TableCell>
                            <TableCell>0.5</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Large</TableCell>
                            <TableCell>0.8</TableCell>
                          </TableRow>
                        </TableBody>
                      </Table>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        d = (μ₁ - μ₂) / σ_pooled
                      </Typography>
                    </Paper>
                  </Grid>

                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle1" gutterBottom color="primary">
                        Pearson's r (Correlation)
                      </Typography>
                      <Table size="small">
                        <TableBody>
                          <TableRow>
                            <TableCell>Small</TableCell>
                            <TableCell>0.1</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Medium</TableCell>
                            <TableCell>0.3</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Large</TableCell>
                            <TableCell>0.5</TableCell>
                          </TableRow>
                        </TableBody>
                      </Table>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        r = Cov(X,Y) / (σ_X × σ_Y)
                      </Typography>
                    </Paper>
                  </Grid>

                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle1" gutterBottom color="primary">
                        Cohen's f² (ANOVA)
                      </Typography>
                      <Table size="small">
                        <TableBody>
                          <TableRow>
                            <TableCell>Small</TableCell>
                            <TableCell>0.02</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Medium</TableCell>
                            <TableCell>0.15</TableCell>
                          </TableRow>
                          <TableRow>
                            <TableCell>Large</TableCell>
                            <TableCell>0.35</TableCell>
                          </TableRow>
                        </TableBody>
                      </Table>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        f² = R² / (1 - R²)
                      </Typography>
                    </Paper>
                  </Grid>
                </Grid>

                <Box sx={{ mt: 3 }}>
                  <Typography variant="subtitle1" gutterBottom>
                    Effect Size Calculator
                  </Typography>
                  <Grid container spacing={2}>
                    <Grid item xs={12} sm={3}>
                      <TextField
                        label="Mean 1"
                        type="number"
                        size="small"
                        fullWidth
                      />
                    </Grid>
                    <Grid item xs={12} sm={3}>
                      <TextField
                        label="Mean 2"
                        type="number"
                        size="small"
                        fullWidth
                      />
                    </Grid>
                    <Grid item xs={12} sm={3}>
                      <TextField
                        label="Pooled SD"
                        type="number"
                        size="small"
                        fullWidth
                      />
                    </Grid>
                    <Grid item xs={12} sm={3}>
                      <Button variant="outlined" fullWidth>
                        Calculate d
                      </Button>
                    </Grid>
                  </Grid>
                </Box>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      )}

      {activeTab === 4 && (
        <Grid container spacing={3}>
          <Grid item xs={12}>
            <Typography variant="h6" gutterBottom>
              Statistical Test Selection Guide
            </Typography>

            <Accordion defaultExpanded>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography variant="subtitle1">Comparing Two Groups</Typography>
              </AccordionSummary>
              <AccordionDetails>
                <Grid container spacing={2}>
                  <Grid item xs={12} md={6}>
                    <Typography variant="subtitle2" gutterBottom>
                      <ScienceIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
                      Parametric Tests
                    </Typography>
                    <Typography variant="body2" paragraph>
                      <strong>Independent Samples T-Test:</strong> Compare means of two independent groups
                    </Typography>
                    <Typography variant="body2" paragraph>
                      <strong>Paired T-Test:</strong> Compare means of matched pairs or repeated measures
                    </Typography>
                    <Typography variant="body2">
                      <strong>Assumptions:</strong> Normal distribution, equal variances (for independent t-test)
                    </Typography>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Typography variant="subtitle2" gutterBottom>
                      <AssessmentIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
                      Non-Parametric Tests
                    </Typography>
                    <Typography variant="body2" paragraph>
                      <strong>Mann-Whitney U Test:</strong> Compare distributions of two independent groups
                    </Typography>
                    <Typography variant="body2" paragraph>
                      <strong>Wilcoxon Signed-Rank Test:</strong> Compare matched pairs or repeated measures
                    </Typography>
                    <Typography variant="body2">
                      <strong>Use when:</strong> Data is ordinal or violates normality assumption
                    </Typography>
                  </Grid>
                </Grid>
              </AccordionDetails>
            </Accordion>

            <Accordion>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography variant="subtitle1">Comparing Multiple Groups</Typography>
              </AccordionSummary>
              <AccordionDetails>
                <Grid container spacing={2}>
                  <Grid item xs={12} md={6}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle2" gutterBottom>
                        One-Way ANOVA
                      </Typography>
                      <Typography variant="body2">
                        Compare means across 3+ independent groups
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        <strong>Post-hoc tests:</strong> Tukey HSD, Bonferroni, Scheffé
                      </Typography>
                    </Paper>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle2" gutterBottom>
                        Kruskal-Wallis Test
                      </Typography>
                      <Typography variant="body2">
                        Non-parametric alternative to ANOVA
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        <strong>Post-hoc:</strong> Dunn's test with corrections
                      </Typography>
                    </Paper>
                  </Grid>
                </Grid>
              </AccordionDetails>
            </Accordion>

            <Accordion>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography variant="subtitle1">Relationships Between Variables</Typography>
              </AccordionSummary>
              <AccordionDetails>
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Variable Types</TableCell>
                        <TableCell>Test</TableCell>
                        <TableCell>Purpose</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      <TableRow>
                        <TableCell>Continuous vs Continuous</TableCell>
                        <TableCell>Pearson Correlation</TableCell>
                        <TableCell>Linear relationship</TableCell>
                      </TableRow>
                      <TableRow>
                        <TableCell>Ordinal vs Ordinal</TableCell>
                        <TableCell>Spearman Correlation</TableCell>
                        <TableCell>Monotonic relationship</TableCell>
                      </TableRow>
                      <TableRow>
                        <TableCell>Categorical vs Categorical</TableCell>
                        <TableCell>Chi-Square Test</TableCell>
                        <TableCell>Independence test</TableCell>
                      </TableRow>
                      <TableRow>
                        <TableCell>Continuous vs Categorical</TableCell>
                        <TableCell>Logistic Regression</TableCell>
                        <TableCell>Predict categories</TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </TableContainer>
              </AccordionDetails>
            </Accordion>
          </Grid>
        </Grid>
      )}
    </Box>
  );
};

export default AdvancedStatisticalTests;