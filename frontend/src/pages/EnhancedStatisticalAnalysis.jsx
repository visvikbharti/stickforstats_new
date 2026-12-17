import React, { useState } from 'react';
import {
  Container, Typography, Box, Paper, Grid, Card, CardContent,
  Button, TextField, Select, MenuItem, FormControl, InputLabel,
  Alert, CircularProgress, Chip, Fade, Tabs, Tab, Divider, useTheme, alpha,
  Accordion, AccordionSummary,
  AccordionDetails, Slider, List,
  ListItem, ListItemIcon, ListItemText, Stepper, Step, StepLabel,
  StepContent
} from '@mui/material';
import {
  Calculate as CalculateIcon, Clear as ClearIcon, ContentCopy as CopyIcon,
  Insights as InsightsIcon, TrendingUp as TrendingUpIcon, BarChart as BarChartIcon,
  ScatterPlot as ScatterPlotIcon,
  Science as ScienceIcon, School as SchoolIcon,
  Psychology as PsychologyIcon, MenuBook as MenuBookIcon,
  Functions as FunctionsIcon, CheckCircle as CheckCircleIcon,
  WarningAmber as WarningIcon, Info as InfoIcon,
  ExpandMore as ExpandMoreIcon, Lightbulb as LightbulbIcon,
  Timeline as TimelineIcon,
  BusinessCenter as BusinessIcon, LocalHospital as MedicalIcon,
  Factory as FactoryIcon, Nature as EnvironmentIcon,
  Campaign as MarketingIcon
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import axios from 'axios';
import { jStat } from 'jstat';
import { getApiUrl } from '../config/apiConfig';
import {
  LineChart, Line,
  XAxis, YAxis, CartesianGrid, Tooltip as ChartTooltip,
  Legend, ResponsiveContainer
} from 'recharts';
import { formatPClause } from '../utils/formatStats';
import GuardiansAnswer from '../components/Guardian/GuardiansAnswer';
import TheTestDoesNotRun from '../components/Guardian/TheTestDoesNotRun';
import { doesNotRun } from '../components/Guardian/theAnswer';

/**
 * What Guardian is asked about an analysis of this page: the test that the route computes, by its name,
 * on the columns it is computed on. For two groups that is Welch's t-test; a regression gives the
 * outcome first. Descriptive statistics rest on no assumption, and nothing is asked.
 */
export const guardianRequestOfThePage = (analysisType, first, second) => {
  if (analysisType === 'ttest') {
    return { data: { 'Group 1': first, 'Group 2': second }, testType: 'welch_t_test', alpha: 0.05, options: { design: 'independent' } };
  }
  if (analysisType === 'correlation') return { data: { X: first, Y: second }, testType: 'pearson', alpha: 0.05 };
  if (analysisType === 'regression') return { data: { Y: second, X: first }, testType: 'linear_regression', alpha: 0.05 };
  return null;
};

const EnhancedStatisticalAnalysis = () => {
  const { enqueueSnackbar } = useSnackbar();
  const theme = useTheme();
  const darkMode = theme.palette.mode === 'dark';
  const [selectedTab, setSelectedTab] = useState(0);
  const [analysisType, setAnalysisType] = useState('descriptive');
  const [inputData, setInputData] = useState('');
  const [inputData2, setInputData2] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  // What Guardian is asked about the submitted analysis, and its answer to it.
  const [guardianRequest, setGuardianRequest] = useState(null);
  const [guardianReport, setGuardianReport] = useState(null);

  // Simulation parameters
  const [sampleSize, setSampleSize] = useState(30);
  const [confidenceLevel, setConfidenceLevel] = useState(95);
  const [numSimulations, setNumSimulations] = useState(100);
  const [distribution, setDistribution] = useState('normal');
  const [simulationResults, setSimulationResults] = useState(null);
  const [isSimulating, setIsSimulating] = useState(false);

  // Heading style
  const gradientHeadingSx = {
    fontWeight: 700,
    color: 'primary.main',
  };

  // Parse comma-separated values
  const parseData = (dataString) => {
    if (!dataString.trim()) return null;
    const values = dataString
      .split(',')
      .map(val => val.trim())
      .filter(val => val !== '')
      .map(val => parseFloat(val))
      .filter(val => !isNaN(val));
    return values.length > 0 ? values : null;
  };

  // Perform statistical analysis
  const performAnalysis = async () => {
    setError(null);
    setResults(null);
    setGuardianRequest(null);
    const data1 = parseData(inputData);

    if (!data1) {
      setError('Please enter valid numerical data (comma-separated values)');
      return;
    }

    setIsAnalyzing(true);

    try {
      let endpoint = '';
      let payload = {};

      switch (analysisType) {
        case 'descriptive':
          endpoint = '/api/v1/stats/descriptive/';
          payload = { data: data1, statistics: 'all' };
          break;

        case 'ttest':
          const data2 = parseData(inputData2);
          if (!data2) {
            setError('T-Test requires two groups of data');
            setIsAnalyzing(false);
            return;
          }
          endpoint = '/api/v1/stats/ttest/';
          payload = { test_type: 'two_sample', data1: data1, data2: data2 };
          break;

        case 'correlation':
          const yData = parseData(inputData2);
          if (!yData || yData.length !== data1.length) {
            setError('Correlation requires two variables with equal number of values');
            setIsAnalyzing(false);
            return;
          }
          endpoint = '/api/v1/stats/correlation/';
          payload = { x: data1, y: yData, method: 'pearson' };
          break;

        case 'regression':
          const yValues = parseData(inputData2);
          if (!yValues || yValues.length !== data1.length) {
            setError('Regression requires X and Y values with equal length');
            setIsAnalyzing(false);
            return;
          }
          endpoint = '/api/v1/stats/regression/';
          payload = { type: 'simple_linear', X: data1, y: yValues };
          break;

        default:
          setError('Analysis type not yet implemented');
          setIsAnalyzing(false);
          return;
      }

      setGuardianRequest(guardianRequestOfThePage(analysisType, data1, parseData(inputData2)));
      const response = await axios.post(getApiUrl(endpoint), payload);

      if (response.data.high_precision_result) {
        setResults(response.data);
        enqueueSnackbar('Analysis completed successfully!', { variant: 'success' });
      } else {
        setError('Analysis completed but high precision results not available');
      }
    } catch (err) {
      console.error('Analysis error:', err);
      setError(err.response?.data?.error || 'Failed to perform analysis');
      enqueueSnackbar('Analysis failed', { variant: 'error' });
    } finally {
      setIsAnalyzing(false);
    }
  };

  // Known population mean for each generator in generateRandomData():
  //   normal -> standard normal (mu = 0)
  //   uniform -> U(0,1) (mu = 0.5)
  //   exponential -> Exp(rate=1) (mu = 1)
  const trueMeanFor = (dist) => (dist === 'uniform' ? 0.5 : dist === 'exponential' ? 1 : 0);

  // Run simulation
  const runSimulation = () => {
    setIsSimulating(true);

    // Confidence-interval coverage simulation: for each replicate, build a CI
    // from the sample and check whether it actually contains the KNOWN true
    // population mean. Empirical coverage should fluctuate around the nominal
    // level -- it is not forced to it. (Previously this set containsTrue to a
    // coin flip rigged to the nominal rate, which misrepresented CI behavior.)
    const trueMean = trueMeanFor(distribution);
    const simResults = [];
    for (let i = 0; i < numSimulations; i++) {
      // Generate random data based on distribution
      const data = generateRandomData(sampleSize, distribution);
      const mean = data.reduce((a, b) => a + b, 0) / data.length;
      const std = Math.sqrt(data.reduce((a, b) => a + Math.pow(b - mean, 2), 0) / (data.length - 1));
      // Critical value from the requested confidence level (normal approximation;
      // jStat.normal.inv is the inverse standard-normal CDF / probit)
      const z = jStat.normal.inv(1 - (1 - confidenceLevel / 100) / 2, 0, 1);
      const marginOfError = (z * std) / Math.sqrt(data.length);
      const lower = mean - marginOfError;
      const upper = mean + marginOfError;

      simResults.push({
        iteration: i + 1,
        mean: mean,
        lower: lower,
        upper: upper,
        width: 2 * marginOfError,
        containsTrue: lower <= trueMean && trueMean <= upper
      });
    }

    setSimulationResults(simResults);
    setIsSimulating(false);
    enqueueSnackbar('Simulation completed!', { variant: 'success' });
  };

  // Generate random data
  const generateRandomData = (n, dist) => {
    const data = [];
    for (let i = 0; i < n; i++) {
      if (dist === 'normal') {
        // Box-Muller transform for normal distribution
        const u1 = Math.random();
        const u2 = Math.random();
        data.push(Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2));
      } else if (dist === 'uniform') {
        data.push(Math.random());
      } else if (dist === 'exponential') {
        data.push(-Math.log(1 - Math.random()));
      }
    }
    return data;
  };

  // Load example data
  const loadExampleData = () => {
    switch (analysisType) {
      case 'descriptive':
        setInputData('12.5, 14.3, 11.8, 15.6, 13.2, 14.9, 12.1, 13.7, 15.2, 11.4, 14.8, 13.5, 12.9, 14.1, 15.8, 11.9, 13.3, 14.6, 12.7, 15.1');
        setInputData2('');
        break;
      case 'ttest':
        setInputData('23.5, 24.1, 22.8, 25.2, 23.9, 24.5, 23.2, 24.8, 23.6, 24.3');
        setInputData2('26.3, 27.1, 25.8, 28.2, 26.7, 27.5, 26.1, 27.9, 26.4, 27.3');
        break;
      case 'correlation':
      case 'regression':
        setInputData('1, 2, 3, 4, 5, 6, 7, 8, 9, 10');
        setInputData2('2.5, 5.1, 7.8, 10.2, 12.9, 15.3, 18.1, 20.7, 23.4, 26.0');
        break;
    }
    enqueueSnackbar('Example data loaded!', { variant: 'info' });
  };

  // Generate interpretation based on results
  const generateInterpretation = () => {
    if (!results || !results.high_precision_result) return null;
    const hp = results.high_precision_result;

    switch (analysisType) {
      case 'descriptive':
        const mean = parseFloat(hp.mean);
        const std = parseFloat(hp.std_dev);
        const skewness = parseFloat(hp.skewness);
        return (
          <Box>
            <Typography variant="h6" gutterBottom>
              <LightbulbIcon /> Result Interpretation
            </Typography>
            <List>
              <ListItem>
                <ListItemIcon><CheckCircleIcon color="success" /></ListItemIcon>
                <ListItemText
                  primary="Central Tendency"
                  secondary={`The mean value of ${mean.toFixed(2)} indicates the average of your dataset. This is the balance point of your data distribution.`}
                />
              </ListItem>
              <ListItem>
                <ListItemIcon><InfoIcon color="info" /></ListItemIcon>
                <ListItemText
                  primary="Variability"
                  secondary={`With a standard deviation of ${std.toFixed(2)}, your data shows ${std < mean * 0.2 ? 'low' : std < mean * 0.5 ? 'moderate' : 'high'} variability around the mean.`}
                />
              </ListItem>
              <ListItem>
                <ListItemIcon>
                  {Math.abs(skewness) < 0.5 ? <CheckCircleIcon color="success" /> : <WarningIcon color="warning" />}
                </ListItemIcon>
                <ListItemText
                  primary="Distribution Shape"
                  secondary={`Skewness of ${skewness.toFixed(2)} suggests your data is ${Math.abs(skewness) < 0.5 ? 'approximately symmetric' : skewness > 0 ? 'right-skewed (positive tail)' : 'left-skewed (negative tail)'}.`}
                />
              </ListItem>
            </List>
          </Box>
        );

      case 'ttest':
        const tStat = parseFloat(hp.t_statistic);
        const pValue = parseFloat(hp.p_value);
        return (
          <Box>
            <Typography variant="h6" gutterBottom>
              <LightbulbIcon /> Result Interpretation
            </Typography>
            <List>
              {/* The answer names the test that ran: Welch's t-test for two groups, which does not
                  pool the variances. */}
              {typeof results.test_name === 'string' && (
                <ListItem data-testid="test-that-ran">
                  <ListItemIcon><InfoIcon color="info" /></ListItemIcon>
                  <ListItemText primary="Test" secondary={results.test_name} />
                </ListItem>
              )}
              <ListItem>
                <ListItemIcon>
                  {pValue < 0.05 ? <CheckCircleIcon color="success" /> : <WarningIcon color="warning" />}
                </ListItemIcon>
                <ListItemText
                  primary="Statistical Significance"
                  secondary={pValue < 0.05
                    ? `With ${formatPClause(pValue, 'p-value')}, there is strong evidence of a significant difference between the two groups.`
                    : `With ${formatPClause(pValue, 'p-value')}, there is insufficient evidence to conclude a significant difference between the groups.`}
                />
              </ListItem>
              <ListItem>
                <ListItemIcon><InfoIcon color="info" /></ListItemIcon>
                <ListItemText
                  primary="Effect Size"
                  secondary={`The t-statistic of ${tStat.toFixed(2)} indicates ${Math.abs(tStat) < 1 ? 'a small' : Math.abs(tStat) < 2.5 ? 'a moderate' : 'a large'} effect size.`}
                />
              </ListItem>
              <ListItem>
                <ListItemIcon><PsychologyIcon /></ListItemIcon>
                <ListItemText
                  primary="Practical Implications"
                  secondary="Consider whether this statistical difference is also practically meaningful in your specific context."
                />
              </ListItem>
            </List>
          </Box>
        );

      default:
        return null;
    }
  };

  // Render theoretical foundations content
  const renderTheoreticalFoundations = () => (
    <Box>
      <Typography variant="h4" gutterBottom sx={{ mb: 4 }}>
        Theoretical Foundations
      </Typography>

      <Grid container spacing={3}>
        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="primary">
                <FunctionsIcon sx={{ mr: 1 }} />
                What are Confidence Intervals?
              </Typography>
              <Typography variant="body2" paragraph>
                A confidence interval is a range of values that is likely to contain a population parameter
                with a certain level of confidence. It provides a measure of uncertainty around a sample estimate.
              </Typography>
              <Paper sx={{ p: 2, mt: 2, bgcolor: alpha(theme.palette.primary.main, 0.05) }}>
                <Typography variant="body1" align="center" sx={{ fontFamily: 'monospace', fontWeight: 'bold' }}>
                  CI = x̄ ± z × (σ / √n)
                </Typography>
                <Typography variant="caption" display="block" sx={{ mt: 1 }} align="center">
                  Where: x̄ = sample mean, z = critical value, σ = standard deviation, n = sample size
                </Typography>
              </Paper>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="primary">
                <ScienceIcon sx={{ mr: 1 }} />
                Key Properties
              </Typography>
              <List dense>
                <ListItem>
                  <ListItemIcon><CheckCircleIcon color="success" size="small" /></ListItemIcon>
                  <ListItemText primary="Coverage Probability" secondary="Frequency of containing true parameter" />
                </ListItem>
                <ListItem>
                  <ListItemIcon><CheckCircleIcon color="success" size="small" /></ListItemIcon>
                  <ListItemText primary="Precision" secondary="Measured by interval width" />
                </ListItem>
                <ListItem>
                  <ListItemIcon><CheckCircleIcon color="success" size="small" /></ListItemIcon>
                  <ListItemText primary="Consistency" secondary="Narrows with larger samples" />
                </ListItem>
                <ListItem>
                  <ListItemIcon><CheckCircleIcon color="success" size="small" /></ListItemIcon>
                  <ListItemText primary="Efficiency" secondary="Minimum expected width" />
                </ListItem>
              </List>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12}>
          <Accordion>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Typography variant="h6">Common Misconceptions</Typography>
            </AccordionSummary>
            <AccordionDetails>
              <Grid container spacing={2}>
                <Grid item xs={12} md={6}>
                  <Paper sx={{ p: 2, bgcolor: alpha(theme.palette.error.main, 0.05) }}>
                    <Typography variant="subtitle2" color="error" gutterBottom>
                      <WarningIcon sx={{ mr: 1 }} />
                      Incorrect Interpretation
                    </Typography>
                    <Typography variant="body2">
                      "There is a 95% chance that the population parameter is in this interval."
                    </Typography>
                  </Paper>
                </Grid>
                <Grid item xs={12} md={6}>
                  <Paper sx={{ p: 2, bgcolor: alpha(theme.palette.success.main, 0.05) }}>
                    <Typography variant="subtitle2" color="success" gutterBottom>
                      <CheckCircleIcon sx={{ mr: 1 }} />
                      Correct Interpretation
                    </Typography>
                    <Typography variant="body2">
                      "95% of similarly constructed intervals would contain the true parameter."
                    </Typography>
                  </Paper>
                </Grid>
              </Grid>
            </AccordionDetails>
          </Accordion>
        </Grid>
      </Grid>
    </Box>
  );

  // Render interactive simulations
  const renderSimulations = () => (
    <Box>
      <Typography variant="h4" gutterBottom sx={{ mb: 4 }}>
        Interactive Simulations
      </Typography>

      <Grid container spacing={3}>
        <Grid item xs={12} md={4}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Simulation Parameters
              </Typography>

              <FormControl fullWidth sx={{ mb: 2 }}>
                <Typography gutterBottom>Sample Size: {sampleSize}</Typography>
                <Slider
                  value={sampleSize}
                  onChange={(e, v) => setSampleSize(v)}
                  min={10}
                  max={200}
                  marks={[{value: 10, label: '10'}, {value: 200, label: '200'}]}
                />
              </FormControl>

              <FormControl fullWidth sx={{ mb: 2 }}>
                <Typography gutterBottom>Confidence Level: {confidenceLevel}%</Typography>
                <Slider
                  value={confidenceLevel}
                  onChange={(e, v) => setConfidenceLevel(v)}
                  min={80}
                  max={99}
                  marks={[{value: 80, label: '80%'}, {value: 99, label: '99%'}]}
                />
              </FormControl>

              <FormControl fullWidth sx={{ mb: 2 }}>
                <Typography gutterBottom>Number of Simulations: {numSimulations}</Typography>
                <Slider
                  value={numSimulations}
                  onChange={(e, v) => setNumSimulations(v)}
                  min={10}
                  max={1000}
                  marks={[{value: 10, label: '10'}, {value: 1000, label: '1000'}]}
                />
              </FormControl>

              <FormControl fullWidth sx={{ mb: 2 }}>
                <InputLabel>Distribution</InputLabel>
                <Select
                  value={distribution}
                  label="Distribution"
                  onChange={(e) => setDistribution(e.target.value)}
                >
                  <MenuItem value="normal">Normal</MenuItem>
                  <MenuItem value="uniform">Uniform</MenuItem>
                  <MenuItem value="exponential">Exponential</MenuItem>
                </Select>
              </FormControl>

              <Button
                variant="contained"
                fullWidth
                onClick={runSimulation}
                disabled={isSimulating}
                startIcon={isSimulating ? <CircularProgress size={20} /> : <TimelineIcon />}
                color="secondary"
              >
                {isSimulating ? 'Running...' : 'Run Simulation'}
              </Button>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={8}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Simulation Results
              </Typography>

              {simulationResults ? (
                <Box>
                  <Typography variant="body2" gutterBottom>
                    Coverage: {simulationResults.filter(r => r.containsTrue).length}/{numSimulations}
                    ({(simulationResults.filter(r => r.containsTrue).length / numSimulations * 100).toFixed(1)}%)
                  </Typography>

                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={simulationResults.slice(0, 50)}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="iteration" />
                      <YAxis />
                      <ChartTooltip />
                      <Line type="monotone" dataKey="mean" stroke={theme.palette.primary.main} dot={false} />
                      <Line type="monotone" dataKey="lower" stroke={theme.palette.error.main} strokeDasharray="5 5" dot={false} />
                      <Line type="monotone" dataKey="upper" stroke={theme.palette.error.main} strokeDasharray="5 5" dot={false} />
                      <Legend />
                    </LineChart>
                  </ResponsiveContainer>

                  <Typography variant="body2" sx={{ mt: 2 }}>
                    Average CI Width: {(simulationResults.reduce((a, b) => a + b.width, 0) / simulationResults.length).toFixed(4)}
                  </Typography>
                </Box>
              ) : (
                <Typography variant="body2" color="text.secondary">
                  Run a simulation to see results
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );

  // Render real-world applications
  const renderApplications = () => (
    <Box>
      <Typography variant="h4" gutterBottom sx={{ mb: 4 }}>
        Real-World Applications
      </Typography>

      <Grid container spacing={3}>
        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="error.main">
                <MedicalIcon sx={{ mr: 1 }} />
                Clinical Trials
              </Typography>
              <Typography variant="body2" paragraph>
                In medical research, confidence intervals are crucial for:
              </Typography>
              <List dense>
                <ListItem>
                  <ListItemText
                    primary="Treatment Effect Estimation"
                    secondary="Determining if a new drug is more effective than placebo"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Bioequivalence Studies"
                    secondary="Assessing if generic drugs perform similarly to brand-name drugs"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Safety Monitoring"
                    secondary="Tracking adverse event rates with uncertainty bounds"
                  />
                </ListItem>
              </List>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="warning.main">
                <MarketingIcon sx={{ mr: 1 }} />
                A/B Testing & Marketing
              </Typography>
              <Typography variant="body2" paragraph>
                Business applications include:
              </Typography>
              <List dense>
                <ListItem>
                  <ListItemText
                    primary="Conversion Rate Optimization"
                    secondary="Testing website changes to improve user engagement"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Campaign Performance"
                    secondary="Measuring marketing campaign effectiveness"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Customer Satisfaction"
                    secondary="Tracking NPS scores with confidence bounds"
                  />
                </ListItem>
              </List>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="success.main">
                <EnvironmentIcon sx={{ mr: 1 }} />
                Environmental Monitoring
              </Typography>
              <Typography variant="body2" paragraph>
                Environmental applications:
              </Typography>
              <List dense>
                <ListItem>
                  <ListItemText
                    primary="Air Quality Assessment"
                    secondary="Monitoring pollution levels with uncertainty"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Water Contamination"
                    secondary="Testing water safety within regulatory limits"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Climate Research"
                    secondary="Analyzing temperature trends with confidence bands"
                  />
                </ListItem>
              </List>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" gutterBottom color="primary.main">
                <FactoryIcon sx={{ mr: 1 }} />
                Manufacturing Quality Control
              </Typography>
              <Typography variant="body2" paragraph>
                Industrial applications:
              </Typography>
              <List dense>
                <ListItem>
                  <ListItemText
                    primary="Process Capability"
                    secondary="Measuring Cp and Cpk indices with confidence"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Defect Rate Estimation"
                    secondary="Calculating PPM with uncertainty bounds"
                  />
                </ListItem>
                <ListItem>
                  <ListItemText
                    primary="Reliability Analysis"
                    secondary="Estimating MTBF with confidence intervals"
                  />
                </ListItem>
              </List>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );

  // Render teaching tips
  const renderTeachingTips = () => (
    <Box>
      <Typography variant="h4" gutterBottom sx={{ mb: 4 }}>
        Teaching Tips & Best Practices
      </Typography>

      <Grid container spacing={3}>
        <Grid item xs={12}>
          <Stepper orientation="vertical">
            <Step active>
              <StepLabel>
                <Typography variant="h6">Start with Visual Intuition</Typography>
              </StepLabel>
              <StepContent>
                <Typography paragraph>
                  Begin by showing multiple samples from the same population and their confidence intervals.
                  Demonstrate how most intervals contain the true parameter, building intuition about coverage.
                </Typography>
                <Paper sx={{ p: 2, bgcolor: alpha(theme.palette.info.main, 0.05) }}>
                  <Typography variant="body2">
                    <strong>Interactive Exercise:</strong> Have students generate 100 confidence intervals
                    and count how many contain the true value. This reinforces the frequentist interpretation.
                  </Typography>
                </Paper>
              </StepContent>
            </Step>

            <Step active>
              <StepLabel>
                <Typography variant="h6">Address Common Misconceptions</Typography>
              </StepLabel>
              <StepContent>
                <Typography paragraph>
                  Explicitly contrast correct and incorrect interpretations:
                </Typography>
                <List>
                  <ListItem>
                    <ListItemIcon><WarningIcon color="warning" /></ListItemIcon>
                    <ListItemText
                      primary="Avoid probability statements about the parameter"
                      secondary="The parameter is fixed; the interval is random"
                    />
                  </ListItem>
                  <ListItem>
                    <ListItemIcon><CheckCircleIcon color="success" /></ListItemIcon>
                    <ListItemText
                      primary="Emphasize the long-run frequency interpretation"
                      secondary="Focus on the procedure's reliability over many repetitions"
                    />
                  </ListItem>
                </List>
              </StepContent>
            </Step>

            <Step active>
              <StepLabel>
                <Typography variant="h6">Connect to Real Applications</Typography>
              </StepLabel>
              <StepContent>
                <Typography paragraph>
                  Use relatable examples from students' fields of interest:
                </Typography>
                <Grid container spacing={2}>
                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle2" gutterBottom color="primary">
                        For Biology Students
                      </Typography>
                      <Typography variant="body2">
                        Drug effectiveness trials, species population estimates
                      </Typography>
                    </Paper>
                  </Grid>
                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle2" gutterBottom color="primary">
                        For Business Students
                      </Typography>
                      <Typography variant="body2">
                        Market research, customer satisfaction surveys
                      </Typography>
                    </Paper>
                  </Grid>
                  <Grid item xs={12} md={4}>
                    <Paper sx={{ p: 2 }}>
                      <Typography variant="subtitle2" gutterBottom color="primary">
                        For Engineering Students
                      </Typography>
                      <Typography variant="body2">
                        Quality control, reliability testing
                      </Typography>
                    </Paper>
                  </Grid>
                </Grid>
              </StepContent>
            </Step>

            <Step active>
              <StepLabel>
                <Typography variant="h6">Practice Interpretation</Typography>
              </StepLabel>
              <StepContent>
                <Typography paragraph>
                  Provide multiple scenarios for students to practice:
                </Typography>
                <List>
                  <ListItem>
                    <ListItemText
                      primary="Written interpretations"
                      secondary="Have students write interpretations in plain language"
                    />
                  </ListItem>
                  <ListItem>
                    <ListItemText
                      primary="Peer review"
                      secondary="Students critique each other's interpretations"
                    />
                  </ListItem>
                  <ListItem>
                    <ListItemText
                      primary="Real data analysis"
                      secondary="Work with actual datasets from research papers"
                    />
                  </ListItem>
                </List>
              </StepContent>
            </Step>
          </Stepper>
        </Grid>
      </Grid>
    </Box>
  );

  const requiresTwoInputs = ['ttest', 'correlation', 'regression'].includes(analysisType);

  return (
      <Box
        sx={{
          minHeight: '100vh',
          backgroundColor: 'background.default',
          py: 4,
        }}
      >
        <Container maxWidth="xl">
          {/* Header */}
          <Fade in={true} timeout={1000}>
            <Box sx={{ textAlign: 'center', mb: 5 }}>
              <Typography variant="h3" gutterBottom sx={gradientHeadingSx}>
                Enhanced Statistical Analysis Suite
              </Typography>
              <Typography variant="subtitle1" color="text.secondary" sx={{ mb: 3 }}>
                Professional statistical analysis with comprehensive educational resources
              </Typography>
              <Box sx={{ display: 'flex', justifyContent: 'center', gap: 2 }}>
                <Chip icon={<ScienceIcon />} label="High-precision backend" color="primary" />
                <Chip icon={<SchoolIcon />} label="Educational Content" color="secondary" />
                <Chip icon={<TimelineIcon />} label="Interactive Simulations" color="success" />
              </Box>
            </Box>
          </Fade>

          {/* Main Tabs */}
          <Paper sx={{ mb: 3, borderRadius: 3 }}>
            <Tabs
              value={selectedTab}
              onChange={(e, v) => setSelectedTab(v)}
              variant="fullWidth"
              sx={{ borderBottom: 1, borderColor: 'divider' }}
            >
              <Tab label="Analysis" icon={<CalculateIcon />} iconPosition="start" />
              <Tab label="Theory" icon={<MenuBookIcon />} iconPosition="start" />
              <Tab label="Simulations" icon={<TimelineIcon />} iconPosition="start" />
              <Tab label="Applications" icon={<BusinessIcon />} iconPosition="start" />
              <Tab label="Teaching" icon={<SchoolIcon />} iconPosition="start" />
            </Tabs>
          </Paper>

          {/* Tab Content */}
          <Fade in={true} key={selectedTab}>
            <Box>
              {selectedTab === 0 && (
                <Grid container spacing={4}>
                  {/* Configuration Panel */}
                  <Grid item xs={12} md={4}>
                    <Card sx={{ borderRadius: 3 }}>
                      <CardContent>
                        <Typography variant="h6" gutterBottom>
                          Configuration
                        </Typography>

                        <FormControl fullWidth sx={{ mb: 3 }}>
                          <InputLabel>Analysis Type</InputLabel>
                          <Select
                            value={analysisType}
                            label="Analysis Type"
                            onChange={(e) => {
                              setAnalysisType(e.target.value);
                              setResults(null);
                              setGuardianRequest(null);
                              setError(null);
                            }}
                          >
                            <MenuItem value="descriptive">
                              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                                <BarChartIcon sx={{ mr: 1 }} />
                                Descriptive Statistics
                              </Box>
                            </MenuItem>
                            <MenuItem value="ttest">
                              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                                <InsightsIcon sx={{ mr: 1 }} />
                                T-Test (Two Sample)
                              </Box>
                            </MenuItem>
                            <MenuItem value="correlation">
                              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                                <ScatterPlotIcon sx={{ mr: 1 }} />
                                Correlation (Pearson)
                              </Box>
                            </MenuItem>
                            <MenuItem value="regression">
                              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                                <TrendingUpIcon sx={{ mr: 1 }} />
                                Linear Regression
                              </Box>
                            </MenuItem>
                          </Select>
                        </FormControl>

                        <Button
                          variant="contained"
                          fullWidth
                          onClick={loadExampleData}
                          color="info"
                          sx={{ mb: 2 }}
                          startIcon={<CopyIcon />}
                        >
                          Load Example Data
                        </Button>

                        <Divider sx={{ my: 3 }} />

                        <Box sx={{ p: 2, borderRadius: 2, bgcolor: alpha(theme.palette.primary.main, 0.05) }}>
                          <Typography variant="body2" color="text.secondary">
                            {analysisType === 'descriptive' && (
                              <>
                                <strong>Descriptive Statistics:</strong> Comprehensive analysis of central tendency,
                                dispersion, and distribution shape with 50-decimal precision.
                              </>
                            )}
                            {analysisType === 'ttest' && (
                              <>
                                <strong>T-Test:</strong> Compare means between two groups with confidence intervals
                                and effect size calculations.
                              </>
                            )}
                            {analysisType === 'correlation' && (
                              <>
                                <strong>Correlation:</strong> Measure linear relationships with significance testing
                                and confidence bounds.
                              </>
                            )}
                            {analysisType === 'regression' && (
                              <>
                                <strong>Linear Regression:</strong> Model relationships with prediction intervals
                                and diagnostic statistics.
                              </>
                            )}
                          </Typography>
                        </Box>
                      </CardContent>
                    </Card>
                  </Grid>

                  {/* Data Input Panel */}
                  <Grid item xs={12} md={8}>
                    <Card sx={{ borderRadius: 3 }}>
                      <CardContent>
                        <Typography variant="h6" gutterBottom>
                          Data Input
                        </Typography>

                        <TextField
                          fullWidth
                          multiline
                          rows={4}
                          variant="outlined"
                          label={requiresTwoInputs ? "Dataset 1 (X values)" : "Enter your data"}
                          value={inputData}
                          onChange={(e) => setInputData(e.target.value)}
                          placeholder="12.5, 14.3, 11.8, 15.6, 13.2..."
                          sx={{ mb: 3 }}
                        />

                        {requiresTwoInputs && (
                          <TextField
                            fullWidth
                            multiline
                            rows={4}
                            variant="outlined"
                            label="Dataset 2 (Y values)"
                            value={inputData2}
                            onChange={(e) => setInputData2(e.target.value)}
                            placeholder="26.3, 27.1, 25.8, 28.2, 26.7..."
                            sx={{ mb: 3 }}
                          />
                        )}

                        {error && (
                          <Alert severity="error" sx={{ mb: 3, borderRadius: 2 }}>
                            {error}
                          </Alert>
                        )}

                        <Box sx={{ display: 'flex', gap: 2 }}>
                          <Button
                            variant="contained"
                            onClick={performAnalysis}
                            disabled={isAnalyzing || !inputData.trim()}
                            startIcon={isAnalyzing ? <CircularProgress size={20} /> : <CalculateIcon />}
                          >
                            {isAnalyzing ? 'Analyzing...' : 'Perform Analysis'}
                          </Button>

                          <Button
                            variant="outlined"
                            onClick={() => {
                              setInputData('');
                              setInputData2('');
                              setResults(null);
                              setGuardianRequest(null);
                              setError(null);
                            }}
                            startIcon={<ClearIcon />}
                          >
                            Clear
                          </Button>
                        </Box>
                      </CardContent>
                    </Card>

                    {/* Guardian's answer about the test that this page computes */}
                    {guardianRequest && (
                      <GuardiansAnswer sx={{ mt: 3 }} request={guardianRequest} onAnswer={setGuardianReport} />
                    )}
                    {guardianRequest && <TheTestDoesNotRun report={guardianReport} />}

                    {/* Results and Interpretation */}
                    {results && !(guardianRequest && doesNotRun(guardianReport)) && (
                      <Card sx={{ mt: 3, borderRadius: 3 }}>
                        <CardContent>
                          <Typography variant="h6" gutterBottom>
                            Results & Interpretation
                          </Typography>
                          {generateInterpretation()}
                        </CardContent>
                      </Card>
                    )}
                  </Grid>
                </Grid>
              )}

              {selectedTab === 1 && renderTheoreticalFoundations()}
              {selectedTab === 2 && renderSimulations()}
              {selectedTab === 3 && renderApplications()}
              {selectedTab === 4 && renderTeachingTips()}
            </Box>
          </Fade>
        </Container>
      </Box>
  );
};

export default EnhancedStatisticalAnalysis;