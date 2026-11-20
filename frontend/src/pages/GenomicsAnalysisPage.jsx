import React, { useState, useCallback } from 'react';
import {
  Container,
  Typography,
  Paper,
  Box,
  Button,
  Alert,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TableSortLabel,
  Chip,
  Grid,
  TextField,
  Select,
  MenuItem,
  FormControl,
  FormControlLabel,
  FormLabel,
  InputLabel,
  Radio,
  RadioGroup,
  Tooltip,
  LinearProgress,
  Card,
  CardContent,
} from '@mui/material';
import {
  Upload as UploadIcon,
  Science as ScienceIcon,
  BarChart as ChartIcon,
  Shield as ShieldIcon,
} from '@mui/icons-material';
import {
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  ReferenceLine,
  Cell,
} from 'recharts';
import { describeTestUsed, nameOfTest } from '../utils/genomicsTestUsed';
import { formatPValue, compareWithMissingLast } from '../utils/formatStats';
import {
  INPUT_SCALE_AUTO,
  INPUT_SCALE_LINEAR,
  INPUT_SCALE_LOG2,
  detectInputScale,
  expressionValuesFromCsv,
  resolveInputScale,
} from '../utils/inputScale';

const API_BASE = (process.env.REACT_APP_API_URL || 'http://localhost:8000/api') + '/v1';

// The scale the values are on decides what the fold change IS: the log2 of a ratio of group means
// on a linear scale, the difference of group means on a log2 one. The backend computes both, but
// only if it is told which; this page used to never say, so the API's "linear" default was applied
// to log2 uploads, giving log2 of a ratio of log-scale means -- not a fold change (issue #31).
const SCALE_LABELS = {
  [INPUT_SCALE_LINEAR]: 'linear values (counts, CPM, TPM or intensities)',
  [INPUT_SCALE_LOG2]: 'already log2-transformed values',
};

const foldChangeRule = (scale, group1, group2) =>
  scale === INPUT_SCALE_LOG2
    ? `log2 fold change = mean(${group2}) − mean(${group1})`
    : `log2 fold change = log2(mean(${group2}) / mean(${group1}))`;

const InputScaleChoice = ({ value, onChange }) => (
  <FormControl component="fieldset">
    <FormLabel component="legend" id="input-scale-label">
      Scale of the expression values
    </FormLabel>
    <RadioGroup
      name="input-scale"
      aria-labelledby="input-scale-label"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <FormControlLabel
        value={INPUT_SCALE_AUTO}
        control={<Radio />}
        label="Detect from the values (suggested)"
      />
      <FormControlLabel
        value={INPUT_SCALE_LINEAR}
        control={<Radio />}
        label="Linear: counts, CPM, TPM or intensities"
      />
      <FormControlLabel
        value={INPUT_SCALE_LOG2}
        control={<Radio />}
        label="Already log2-transformed, e.g. log2(TPM + 1)"
      />
    </RadioGroup>
  </FormControl>
);

// What the analysis is about to assume about the scale, and why -- always visible before it runs.
const InputScaleNote = ({ choice, detection, group1Name, group2Name }) => {
  if (choice === INPUT_SCALE_AUTO) {
    if (!detection || !detection.scale) {
      return (
        <Alert severity="warning" sx={{ mt: 2 }} data-testid="input-scale-note">
          The scale could not be detected{detection ? `: ${detection.reason}` : ''}. Choose linear
          or log2 above before running the analysis.
        </Alert>
      );
    }
    return (
      <Alert severity="info" sx={{ mt: 2 }} data-testid="input-scale-note">
        <strong>Assumed: {SCALE_LABELS[detection.scale]}</strong>, detected from your data
        because {detection.reason}. So {foldChangeRule(detection.scale, group1Name, group2Name)}.
        If that is wrong, choose the scale above.
      </Alert>
    );
  }
  const disagrees = Boolean(detection && detection.scale && detection.scale !== choice);
  return (
    <Alert severity={disagrees ? 'warning' : 'info'} sx={{ mt: 2 }} data-testid="input-scale-note">
      <strong>Assumed: {SCALE_LABELS[choice]}</strong>, as you chose.
      {' '}So {foldChangeRule(choice, group1Name, group2Name)}.
      {disagrees &&
        ` Check this choice: the values look like ${SCALE_LABELS[detection.scale]}, because ` +
          `${detection.reason}.`}
    </Alert>
  );
};

// The unit of analysis. A t-test takes every sample for a separate subject, so the request has to
// say whether that is so: the server tests no gene until it is declared.
const UNIT_INDEPENDENT = 'independent';
const UNIT_IDENTIFIERS = 'identifiers';

const UnitOfAnalysisChoice = ({ value, onChange }) => (
  <FormControl component="fieldset">
    <FormLabel component="legend" id="unit-of-analysis-label">
      Where the samples come from
    </FormLabel>
    <RadioGroup
      name="unit-of-analysis"
      aria-labelledby="unit-of-analysis-label"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <FormControlLabel
        value={UNIT_INDEPENDENT}
        control={<Radio />}
        label="Every sample comes from a different subject (patient, animal or culture)"
      />
      <FormControlLabel
        value={UNIT_IDENTIFIERS}
        control={<Radio />}
        label="Some samples come from the same subject, or I am not sure: I give the subject of each sample"
      />
    </RadioGroup>
  </FormControl>
);

// What the values are. Left undeclared, the server treats them as continuous and says so.
const OutcomeTypeChoice = ({ value, onChange }) => (
  <FormControl component="fieldset">
    <FormLabel component="legend" id="outcome-type-label">
      What the values are
    </FormLabel>
    <RadioGroup
      name="outcome-type"
      aria-labelledby="outcome-type-label"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <FormControlLabel value="" control={<Radio />} label="Not declared" />
      <FormControlLabel
        value="continuous"
        control={<Radio />}
        label="Continuous values: normalised expression, intensities or log-transformed values"
      />
      <FormControlLabel value="count" control={<Radio />} label="Counts: raw sequencing counts" />
    </RadioGroup>
  </FormControl>
);

// How the unit of analysis was settled, in the words of the page. The server reports the status
// and where it came from.
const unitOfAnalysisText = (guardian) => {
  if (guardian.independence === 'satisfied' && guardian.independence_basis === 'declared') {
    return 'declared: every sample comes from a different subject';
  }
  if (guardian.independence === 'satisfied' && guardian.independence_basis === 'identifiers') {
    return 'read from the subjects you gave: no subject has more than one sample';
  }
  if (guardian.independence === 'violated') {
    return 'the samples are not independent';
  }
  return 'not declared';
};

const NORMALITY_GRADES = [
  ['critical', 'critical'],
  ['warning', 'warning'],
  ['minor', 'minor'],
  ['none', 'no finding'],
  ['not_evaluable', 'not assessable'],
];

// Why the server does not test a gene, in the order of its three lists. Such a gene has no grade.
const NOT_TESTED_REASONS = [
  ['too_few_values', 'with fewer than two usable values in a group'],
  ['no_variation', 'with no variation in either group'],
  ['beyond_double_precision', 'with values beyond double precision'],
];

// The genes of the matrix that the server lists as not to be tested: how many, and how many for
// each reason. An answer without the lists has none.
const genesNotGraded = (guardian) => {
  const listed = guardian.not_tested || {};
  const reasons = NOT_TESTED_REASONS
    .map(([key, words]) => [(listed[key] || []).length, words])
    .filter(([count]) => count > 0);
  return { count: reasons.reduce((sum, [count]) => sum + count, 0), reasons };
};

const GenomicsAnalysisPage = () => {
  const [file, setFile] = useState(null);
  const [csvData, setCsvData] = useState('');
  const [sampleGroups, setSampleGroups] = useState([]);
  const [group1Name, setGroup1Name] = useState('control');
  const [group2Name, setGroup2Name] = useState('treatment');
  const [alpha, setAlpha] = useState(0.05);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [sortField, setSortField] = useState('adjusted_p_value');
  const [sortDir, setSortDir] = useState('asc');
  const [step, setStep] = useState('upload'); // upload | configure | results
  const [inputScaleChoice, setInputScaleChoice] = useState(INPUT_SCALE_AUTO);
  const [scaleDetection, setScaleDetection] = useState(null);
  // The scale the last request sent, and whether it was detected or chosen, for the results note.
  const [analysedScale, setAnalysedScale] = useState(null);
  const inputScale = resolveInputScale(inputScaleChoice, scaleDetection);
  // Nothing is chosen for the user: which subject a sample comes from is a fact of the experiment.
  const [unitOfAnalysis, setUnitOfAnalysis] = useState('');
  const [unitIds, setUnitIds] = useState([]);
  const [outcomeType, setOutcomeType] = useState('');

  // Handle file upload
  const handleFileUpload = useCallback((e) => {
    const uploadedFile = e.target.files[0];
    if (!uploadedFile) return;

    setFile(uploadedFile);
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = event.target.result;
      setCsvData(text);
      setScaleDetection(detectInputScale(expressionValuesFromCsv(text)));

      // Parse header to get sample names
      const lines = text.trim().split('\n');
      const header = lines[0].split(',');
      const samples = header.slice(1);

      // Auto-detect groups from sample names
      const groups = samples.map((s) => {
        const lower = s.toLowerCase();
        if (lower.includes('ctrl') || lower.includes('control') || lower.includes('wt'))
          return 'control';
        if (lower.includes('treat') || lower.includes('ko') || lower.includes('mut'))
          return 'treatment';
        return '';
      });
      setSampleGroups(groups);
      setUnitIds(samples.map(() => ''));
      setStep('configure');
    };
    reader.readAsText(uploadedFile);
  }, []);

  // What is still missing before the request can be sent. The server refuses each of these; the
  // page says so before the request, in its own words.
  const stillNeeded = [];
  if (sampleGroups.some((g) => !g)) stillNeeded.push('assign every sample to a group');
  if (!group1Name.trim() || !group2Name.trim() || group1Name.trim() === group2Name.trim()) {
    stillNeeded.push('give the two groups two different names');
  }
  if (!inputScale) stillNeeded.push('choose the scale of the values');
  if (!unitOfAnalysis) stillNeeded.push('say where the samples come from');
  if (unitOfAnalysis === UNIT_IDENTIFIERS && unitIds.some((id) => !id.trim())) {
    stillNeeded.push('give the subject of every sample');
  }

  // Run analysis
  const handleAnalyze = async () => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(`${API_BASE}/genomics/differential-expression/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          csv_data: csvData,
          // The label of a sample is the name of its group: the server compares the two groups
          // that are named, and refuses a name that is no label.
          sample_groups: sampleGroups.map((g) => (g === 'control' ? group1Name : group2Name)),
          group1_name: group1Name,
          group2_name: group2Name,
          alpha,
          // Always sent: left out, the API assumes "linear", which is wrong for log2 uploads.
          input_scale: inputScale,
          // One of the two is always sent: without either, the server tests no gene.
          ...(unitOfAnalysis === UNIT_INDEPENDENT
            ? { declared_independent: true }
            : { unit_ids: unitIds.map((id) => id.trim()) }),
          ...(outcomeType ? { outcome_type: outcomeType } : {}),
        }),
      });

      if (!response.ok) {
        const errData = await response.json();
        throw new Error(errData.error || 'Analysis failed');
      }

      const data = await response.json();
      setResult(data);
      setAnalysedScale({
        sent: inputScale,
        source: inputScaleChoice === INPUT_SCALE_AUTO ? 'detected' : 'chosen',
        // A choice the detector disagreed with stays flagged on the results, not just before.
        detectedOtherwise:
          scaleDetection && scaleDetection.scale && scaleDetection.scale !== inputScale
            ? scaleDetection.scale
            : null,
      });
      setStep('results');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  // Sort gene results
  const sortedGenes = result?.gene_results
    ? [...result.gene_results].sort((a, b) =>
        // Null-safe: a gene that was not computed (adjusted_p_value === null) must not
        // sort as if it were the most significant -- push missing values last.
        compareWithMissingLast(a[sortField], b[sortField], sortDir)
      )
    : [];

  const handleSort = (field) => {
    if (sortField === field) {
      setSortDir(sortDir === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortDir('asc');
    }
  };

  const startAgain = () => {
    // A new file starts from detection again: a scale chosen for the last file must not
    // carry over to the next one unnoticed. The same holds for what was declared about the
    // samples of the last file.
    setResult(null);
    setFile(null);
    setScaleDetection(null);
    setInputScaleChoice(INPUT_SCALE_AUTO);
    setAnalysedScale(null);
    setUnitOfAnalysis('');
    setUnitIds([]);
    setOutcomeType('');
    setError(null);
    setStep('upload');
  };

  // Guardian's decision for the matrix: either every gene was tested, or none.
  const guardian = result?.guardian_summary;
  const notGraded = guardian ? genesNotGraded(guardian) : { count: 0, reasons: [] };
  const tested = Boolean(result && result.summary.test);

  return (
    <Container maxWidth="xl" sx={{ py: 4 }}>
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4" gutterBottom sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <ScienceIcon color="primary" fontSize="large" />
          Genomics Differential Expression Analysis
        </Typography>
        <Typography variant="body1" color="text.secondary" data-testid="page-description">
          Upload a gene expression matrix with two groups of samples. Every gene gets the same
          test, Welch's t-test, with Benjamini-Hochberg correction over the genes. Guardian decides
          once for the whole matrix, from what you say about the samples: where they come from, and
          what the values are. No gene is moved to another test, and when the samples do not allow
          the test, no gene is tested and the page says why.
        </Typography>
      </Box>

      {/* Step 1: Upload */}
      {step === 'upload' && (
        <Paper sx={{ p: 4, textAlign: 'center' }}>
          <UploadIcon sx={{ fontSize: 64, color: 'primary.main', mb: 2 }} />
          <Typography variant="h6" gutterBottom>
            Upload Gene Expression Matrix
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
            CSV format: first column = gene names, remaining columns = sample expression values.
            First row = header with sample names.
          </Typography>
          <Box sx={{ maxWidth: 600, mx: 'auto', textAlign: 'left', mb: 3 }}>
            <InputScaleChoice value={inputScaleChoice} onChange={setInputScaleChoice} />
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              The scale decides how the fold change is computed: on linear values it is the log2 of
              the ratio of the group means; on log2 values it is the difference of the group means.
              The scale assumed is shown, with the reason, before you run the analysis. Values on
              another log scale (natural log, log10) must be converted to log2 first: the base
              cannot be detected.
            </Typography>
          </Box>
          <Button variant="contained" component="label" size="large">
            Choose CSV File
            <input type="file" hidden accept=".csv,.tsv,.txt" onChange={handleFileUpload} />
          </Button>
          {file && (
            <Typography sx={{ mt: 2 }} color="success.main">
              Loaded: {file.name}
            </Typography>
          )}
        </Paper>
      )}

      {/* Step 2: Configure */}
      {step === 'configure' && (
        <Paper sx={{ p: 4 }}>
          <Typography variant="h6" gutterBottom>
            Configure Groups
          </Typography>

          <Grid container spacing={3} sx={{ mb: 3 }}>
            <Grid item xs={12} md={4}>
              <TextField
                fullWidth
                label="Reference Group Name"
                value={group1Name}
                onChange={(e) => setGroup1Name(e.target.value)}
              />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField
                fullWidth
                label="Comparison Group Name"
                value={group2Name}
                onChange={(e) => setGroup2Name(e.target.value)}
              />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField
                fullWidth
                label="FDR Threshold (alpha)"
                type="number"
                value={alpha}
                onChange={(e) => setAlpha(parseFloat(e.target.value))}
                inputProps={{ step: 0.01, min: 0.001, max: 0.5 }}
              />
            </Grid>
          </Grid>

          <Box sx={{ mb: 3 }}>
            <InputScaleChoice value={inputScaleChoice} onChange={setInputScaleChoice} />
            <InputScaleNote
              choice={inputScaleChoice}
              detection={scaleDetection}
              group1Name={group1Name}
              group2Name={group2Name}
            />
          </Box>

          <Box sx={{ mb: 3 }}>
            <UnitOfAnalysisChoice value={unitOfAnalysis} onChange={setUnitOfAnalysis} />
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }} data-testid="unit-of-analysis-note">
              The test takes every sample for a separate subject. Two samples of one patient are
              not two patients, and tested as if they were, the p-values are wrong. Until you say
              which it is, no gene is tested.
              {unitOfAnalysis === UNIT_IDENTIFIERS &&
                ' Give the subject of each sample below, next to its group: the same name for samples of the same subject.'}
            </Typography>
          </Box>

          <Box sx={{ mb: 3 }}>
            <OutcomeTypeChoice value={outcomeType} onChange={setOutcomeType} />
          </Box>

          <Typography variant="subtitle2" gutterBottom>
            Assign samples to groups:
          </Typography>
          <Box sx={{ maxHeight: 300, overflow: 'auto', mb: 3 }}>
            {sampleGroups.map((group, idx) => {
              const header = csvData.split('\n')[0].split(',');
              const sampleName = (header[idx + 1] || `Sample ${idx + 1}`).trim();
              return (
                <Box key={idx} sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 1, pt: 1 }}>
                  <Typography variant="body2" sx={{ minWidth: 150 }}>
                    {sampleName}
                  </Typography>
                  <FormControl size="small" sx={{ minWidth: 150 }}>
                    <InputLabel>Group</InputLabel>
                    <Select
                      value={group}
                      label="Group"
                      onChange={(e) => {
                        const newGroups = [...sampleGroups];
                        newGroups[idx] = e.target.value;
                        setSampleGroups(newGroups);
                      }}
                    >
                      <MenuItem value="control">{group1Name}</MenuItem>
                      <MenuItem value="treatment">{group2Name}</MenuItem>
                    </Select>
                  </FormControl>
                  {unitOfAnalysis === UNIT_IDENTIFIERS && (
                    <TextField
                      size="small"
                      label={`Subject of ${sampleName}`}
                      value={unitIds[idx] || ''}
                      onChange={(e) => {
                        const newIds = [...unitIds];
                        newIds[idx] = e.target.value;
                        setUnitIds(newIds);
                      }}
                    />
                  )}
                </Box>
              );
            })}
          </Box>

          <Box sx={{ display: 'flex', gap: 2 }}>
            <Button variant="outlined" onClick={() => setStep('upload')}>
              Back
            </Button>
            <Button
              variant="contained"
              onClick={handleAnalyze}
              disabled={loading || stillNeeded.length > 0}
              startIcon={loading ? <CircularProgress size={20} /> : <ScienceIcon />}
            >
              {loading ? 'Analyzing...' : 'Run Differential Expression'}
            </Button>
          </Box>
          {stillNeeded.length > 0 && (
            <Alert severity="info" sx={{ mt: 2 }} data-testid="still-needed">
              Before the analysis can run: {stillNeeded.join('; ')}.
            </Alert>
          )}

          {loading && <LinearProgress sx={{ mt: 2 }} />}
          {error && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {error}
            </Alert>
          )}
        </Paper>
      )}

      {/* Step 3, when Guardian's decision is that nothing is tested: the reason, and no result. */}
      {step === 'results' && result && !tested && (
        <Paper sx={{ p: 3, mb: 3 }} data-testid="nothing-tested">
          <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
            <ShieldIcon color="primary" />
            No gene was tested
          </Typography>
          <Alert severity="warning" sx={{ mb: 2 }} data-testid="nothing-tested-reason">
            {guardian.reason}
          </Alert>
          {/* The reason is the server's, in Guardian's words for any kind of data. On this page the
              observations are the samples, and the units are the subjects that were given. */}
          {guardian.design && guardian.design.n_units != null && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }} data-testid="nothing-tested-words">
              In this message an observation is a sample, and a unit is a subject.
            </Typography>
          )}
          {guardian.independence === 'not_evaluable' && (
            <Typography variant="body2" sx={{ mb: 2 }} data-testid="nothing-tested-declare">
              Go back to the settings and say where the samples come from.
            </Typography>
          )}
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            This is Guardian's decision for the whole matrix ({result.summary.n_genes} genes,{' '}
            {result.summary.n_group1} and {result.summary.n_group2} samples). It was taken from what
            was declared about the samples, not from the values. Rules: {guardian.ruleset}.
          </Typography>
          <Box sx={{ display: 'flex', gap: 2 }}>
            <Button variant="outlined" onClick={() => setStep('configure')}>
              Back to the settings
            </Button>
            <Button variant="outlined" onClick={startAgain}>
              New Analysis
            </Button>
          </Box>
        </Paper>
      )}

      {/* Step 3: Results */}
      {step === 'results' && result && tested && (
        <Box>
          {/* The scale the backend says it computed on (echoed in its response), not the one this
              page asked for -- if the two ever differ, the note must describe what was done. */}
          {SCALE_LABELS[result.summary.input_scale] && (
            <Alert
              severity={
                result.summary.input_scale === analysedScale?.sent && !analysedScale?.detectedOtherwise
                  ? 'info'
                  : 'warning'
              }
              sx={{ mb: 3 }}
              data-testid="results-input-scale"
            >
              Fold changes were computed for {SCALE_LABELS[result.summary.input_scale]}
              {result.summary.input_scale !== analysedScale?.sent
                ? `, not the ${SCALE_LABELS[analysedScale?.sent]} this page sent`
                : analysedScale.source === 'detected'
                ? ', detected from your data'
                : analysedScale.detectedOtherwise
                ? `, as you chose, although the values looked like ${SCALE_LABELS[analysedScale.detectedOtherwise]}`
                : ', as you chose'}
              : {foldChangeRule(result.summary.input_scale, result.summary.group1_name, result.summary.group2_name)}.
            </Alert>
          )}

          {/* Summary Cards */}
          <Grid container spacing={2} sx={{ mb: 3 }}>
            <Grid item xs={6} md={3}>
              <Card>
                <CardContent data-testid="card-total-genes">
                  <Typography variant="overline" color="text.secondary">Total Genes</Typography>
                  <Typography variant="h4">{result.summary.n_genes}</Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={6} md={3}>
              <Card>
                <CardContent data-testid="card-significant">
                  {/* The level the server judged at, as its answer reports it. */}
                  <Typography variant="overline" color="text.secondary">Significant (FDR &lt; {result.summary.alpha})</Typography>
                  <Typography variant="h4" color="success.main">{result.summary.n_significant}</Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={6} md={3}>
              <Card>
                <CardContent data-testid="card-genes-tested">
                  <Typography variant="overline" color="text.secondary">Genes Tested</Typography>
                  <Typography variant="h4">{result.summary.n_tested}</Typography>
                  <Typography variant="caption" color="text.secondary" data-testid="not-computed-count">
                    {result.summary.n_not_computed > 0
                      ? `${result.summary.n_not_computed} could not be computed and have no p-value`
                      : 'every gene was computed'}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={6} md={3}>
              <Card>
                <CardContent>
                  <Typography variant="overline" color="text.secondary">Test, For Every Gene</Typography>
                  <Typography variant="h5" data-testid="the-one-test">{nameOfTest(result.summary.test)}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    {result.summary.group2_name} against {result.summary.group1_name}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
          </Grid>

          {/* Guardian Summary */}
          <Paper sx={{ p: 3, mb: 3 }} data-testid="guardian-summary">
            <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
              <ShieldIcon color="primary" />
              Guardian: one decision for the whole matrix
            </Typography>
            <Typography variant="body1" sx={{ mb: 2 }} data-testid="guardian-decision">
              {guardian.reason}
            </Typography>
            <Grid container spacing={2} sx={{ mb: 2 }}>
              <Grid item xs={12} md={6}>
                <Typography variant="body2" color="text.secondary">Where the samples come from</Typography>
                <Typography variant="body1" data-testid="guardian-unit">{unitOfAnalysisText(guardian)}</Typography>
              </Grid>
              <Grid item xs={12} md={6}>
                <Typography variant="body2" color="text.secondary">What the values are</Typography>
                <Typography variant="body1" data-testid="guardian-outcome-type">
                  {guardian.outcome_type ? `declared: ${guardian.outcome_type}` : result.outcome_type_note || 'not declared'}
                </Typography>
              </Grid>
            </Grid>
            <Typography variant="body2" color="text.secondary">Normality, gene by gene</Typography>
            <Typography variant="body2" data-testid="normality-counts">
              Guardian grades the normality of each gene by the rule it uses for a single test. The
              grades are counted here for information: no gene's test depends on its grade. Of{' '}
              {guardian.n_features - notGraded.count} genes:{' '}
              {NORMALITY_GRADES.map(([key, words]) => `${guardian.normality[key]} ${words}`).join(', ')}.
              {notGraded.count > 0 &&
                ` ${notGraded.count} ${notGraded.count === 1 ? 'gene of the matrix is' : 'genes of the matrix are'} not graded, because a single test of ${notGraded.count === 1 ? 'it' : 'them'} would be refused: ${notGraded.reasons.map(([count, words]) => `${count} ${words}`).join(', ')}.`}
              {guardian.expected_critical_by_chance > 0 &&
                ` About ${guardian.expected_critical_by_chance} would be graded critical by chance if every gene were normal.`}
            </Typography>
            <Typography variant="caption" color="text.secondary" component="p" sx={{ mt: 1 }}>
              Rules: {guardian.ruleset}
            </Typography>
          </Paper>

          {/* Volcano Plot */}
          <Paper sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
              <ChartIcon color="primary" />
              Volcano Plot
            </Typography>
            <ResponsiveContainer width="100%" height={400}>
              <ScatterChart margin={{ top: 20, right: 20, bottom: 40, left: 40 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis
                  dataKey="log2fc"
                  name="log2 Fold Change"
                  type="number"
                  label={{ value: 'log2 Fold Change', position: 'bottom', offset: 20 }}
                />
                <YAxis
                  dataKey="neg_log10_padj"
                  name="-log10(adjusted p)"
                  type="number"
                  label={{ value: '-log10(adjusted p-value)', angle: -90, position: 'left', offset: 10 }}
                />
                <RechartsTooltip
                  content={({ payload }) => {
                    if (payload && payload.length) {
                      const d = payload[0].payload;
                      return (
                        <Paper sx={{ p: 1 }}>
                          <Typography variant="body2"><strong>{d.gene}</strong></Typography>
                          <Typography variant="caption">log2FC: {d.log2fc}</Typography><br />
                          <Typography variant="caption">-log10(padj): {d.neg_log10_padj}</Typography><br />
                          <Typography variant="caption">
                            {d.significant ? 'Significant' : 'Not significant'}
                          </Typography>
                        </Paper>
                      );
                    }
                    return null;
                  }}
                />
                <ReferenceLine y={-Math.log10(result.summary.alpha)} stroke="#ff5722" strokeDasharray="5 5" />
                <ReferenceLine x={-1} stroke="#9e9e9e" strokeDasharray="3 3" />
                <ReferenceLine x={1} stroke="#9e9e9e" strokeDasharray="3 3" />
                <Scatter data={result.volcano_data} shape="circle">
                  {result.volcano_data.map((entry, index) => (
                    <Cell
                      key={index}
                      fill={
                        entry.significant && Math.abs(entry.log2fc) > 1
                          ? '#d32f2f'
                          : entry.significant
                          ? '#ff9800'
                          : '#bdbdbd'
                      }
                      r={entry.significant ? 5 : 3}
                    />
                  ))}
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
            <Box sx={{ display: 'flex', gap: 2, justifyContent: 'center', mt: 1 }}>
              <Chip size="small" sx={{ bgcolor: '#d32f2f', color: 'white' }} label="Significant + |FC| > 2" />
              <Chip size="small" sx={{ bgcolor: '#ff9800', color: 'white' }} label="Significant" />
              <Chip size="small" sx={{ bgcolor: '#bdbdbd' }} label="Not significant" />
            </Box>
            <Typography variant="caption" color="text.secondary" component="p" sx={{ mt: 1 }} data-testid="volcano-note">
              A gene is drawn when it has a fold change and a p-value: {result.volcano_data.length} of{' '}
              {result.summary.n_genes} genes.
            </Typography>
          </Paper>

          {/* Gene Results Table */}
          <Paper sx={{ p: 3, mb: 3 }}>
            <Typography variant="h6" gutterBottom>
              Gene Results ({sortedGenes.length} genes)
            </Typography>
            <Typography
              variant="caption"
              color="text.secondary"
              component="p"
              sx={{ mb: 1 }}
              data-testid="gene-table-note"
            >
              The first 100 genes in the order of the table; the export holds all of them. A gene
              that could not be computed has no p-value and is neither significant nor not
              significant: its reason is shown with its test.
            </Typography>
            <TableContainer sx={{ maxHeight: 500 }}>
              <Table stickyHeader size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Gene</TableCell>
                    <TableCell>
                      <TableSortLabel
                        active={sortField === 'log2_fold_change'}
                        direction={sortField === 'log2_fold_change' ? sortDir : 'asc'}
                        onClick={() => handleSort('log2_fold_change')}
                      >
                        log2 FC
                      </TableSortLabel>
                    </TableCell>
                    <TableCell>
                      <TableSortLabel
                        active={sortField === 'adjusted_p_value'}
                        direction={sortField === 'adjusted_p_value' ? sortDir : 'asc'}
                        onClick={() => handleSort('adjusted_p_value')}
                      >
                        Adj. p-value
                      </TableSortLabel>
                    </TableCell>
                    <TableCell>Test</TableCell>
                    <TableCell>Status</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {sortedGenes.slice(0, 100).map((gene) => (
                    <TableRow key={gene.gene_name} hover>
                      <TableCell>
                        <Typography variant="body2" fontWeight={gene.significant ? 600 : 400}>
                          {gene.gene_name}
                        </Typography>
                      </TableCell>
                      <TableCell>
                        <Typography
                          variant="body2"
                          color={gene.log2_fold_change > 0 ? 'error.main' : 'primary.main'}
                        >
                          {/* Null-safe: on a linear scale the fold change does not exist when a
                              group mean is 0, and the backend says so with null. */}
                          {gene.log2_fold_change == null
                            ? '—'
                            : `${gene.log2_fold_change > 0 ? '+' : ''}${gene.log2_fold_change.toFixed(2)}`}
                        </Typography>
                      </TableCell>
                      <TableCell>
                        <Typography variant="body2">
                          {/* Null-safe: adjusted_p_value is null for a gene that was not
                              computed (no variation in either group, common in RNA-seq);
                              formatPValue renders an em dash instead of crashing. */}
                          {formatPValue(gene.adjusted_p_value)}
                        </Typography>
                      </TableCell>
                      <TableCell>
                        <Tooltip title={describeTestUsed(gene)}>
                          <Chip
                            size="small"
                            label={gene.test_failed ? 'not computed' : nameOfTest(gene.test_used)}
                            color={gene.test_failed ? 'warning' : 'default'}
                            variant="outlined"
                          />
                        </Tooltip>
                      </TableCell>
                      <TableCell>
                        {/* Three states: a gene that was not computed is not "not significant". */}
                        {gene.significant === true ? (
                          <Chip size="small" label="DEG" color="error" />
                        ) : gene.significant === false ? (
                          <Chip size="small" label="NS" variant="outlined" />
                        ) : (
                          <Typography variant="body2" color="text.secondary">—</Typography>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>

          {/* Actions */}
          <Box sx={{ display: 'flex', gap: 2 }}>
            <Button variant="outlined" onClick={startAgain}>
              New Analysis
            </Button>
            <Button
              variant="contained"
              onClick={() => {
                const blob = new Blob(
                  [JSON.stringify(result, null, 2)],
                  { type: 'application/json' }
                );
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'differential_expression_results.json';
                a.click();
              }}
            >
              Export Results (JSON)
            </Button>
          </Box>
        </Box>
      )}
    </Container>
  );
};

export default GenomicsAnalysisPage;
