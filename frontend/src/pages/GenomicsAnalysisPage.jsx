import React, { useEffect, useState } from 'react';
import {
  Container, Typography, Paper, Box, Button, Alert, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  TextField, FormControl, FormControlLabel, FormLabel, Radio, RadioGroup, LinearProgress, Stack,
} from '@mui/material';
import { Science as ScienceIcon, Shield as ShieldIcon } from '@mui/icons-material';
import { formatPValue } from '../utils/formatStats';
import { asCsv, downloadText } from '../utils/download';

/**
 * Count models for a table of RNA-seq counts.
 *
 * The page sends a form with two files, the count table and the sample sheet, and what the user
 * declares about the samples: the condition and its two levels, the column that holds the subject
 * of every sample or the statement that every sample is another subject, a batch if there is one,
 * and the engine. Nothing is declared until the user declares it. A column of the sheet that is
 * named sample or condition, as the route names them, is taken as such; no other column is guessed.
 *
 * Before anything runs the page shows Guardian's design check with its five outcomes, and a
 * refusal with its sentence. No model is fitted inside the request: where the site runs count
 * models the request becomes a job, and the page asks the job's address until the job has ended.
 * Then it shows the genes called, the table of genes, the diagnostics and the versions, and
 * offers the results, the script and the versions for download. Where the site does not run
 * count models it shows the check, the design and the script, and says so. With the script it
 * offers the sample sheet as the script reads it (samples.csv), made by the server from the
 * columns that the user named.
 */

const API_BASE = (process.env.REACT_APP_API_URL || 'http://localhost:8000/api') + '/v1';
export const ROUTE = `${API_BASE}/genomics/count-models/`;
// The address of a job is a path of the site; it is asked where the API is.
const whereTheApiIs = /^https?:/.test(API_BASE) ? new URL(API_BASE).origin : '';

export const ENGINES = {
  '': 'The engine of the design (edgeR; limma-voom for a random block)',
  edger_ql: 'edgeR (quasi-likelihood)',
  deseq2: 'DESeq2',
  limma_voom: 'limma-voom',
};
export const OUTCOMES = { passed: 'passed', failed: 'not passed', not_reached: 'not reached' };
const CHECKS = {
  raw_counts: 'The table holds raw counts',
  replicates: 'Every condition has at least two samples',
  unit_of_analysis: 'The unit of analysis is declared',
  design: 'Repeated subjects are in the design',
  estimable: 'The design can be estimated',
};
const STATES = {
  waiting: 'The job is waiting for a worker.',
  running: 'The count model is running.',
  done: 'The job is done.',
  failed: 'The job failed.',
  expired: 'The files and the results of the job have been removed.',
};
export const SHOWN_AT_MOST = 200;
const RESULT_COLUMNS = ['gene', 'log2_fold_change', 'statistic', 'p_value', 'adjusted_p_value', 'mean'];

/** The names of the columns of a sample sheet and its lines, each as {column: value}. */
export const readSheet = (text) => {
  // (a byte-order mark before the first name is white space to trim(), so it is no part of that name)
  const lines = text.split(/\r?\n/).filter((line) => line.trim() !== '');
  if (lines.length < 2) return { columns: [], rows: [] };
  const separator = lines[0].includes('\t') ? '\t' : ',';
  const columns = lines[0].split(separator).map((name) => name.trim());
  const rows = lines.slice(1).map((line) => {
    const cells = line.split(separator);
    return Object.fromEntries(columns.map((column, place) => [column, (cells[place] || '').trim()]));
  });
  return { columns, rows };
};

const textOf = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result);
  reader.onerror = () => reject(reader.error);
  reader.readAsText(file);
});

const NativeChoice = ({ label, value, onChange, options, none }) => (
  <TextField
    select
    fullWidth
    size="small"
    label={label}
    value={value}
    onChange={(event) => onChange(event.target.value)}
    SelectProps={{ native: true }}
    InputLabelProps={{ shrink: true }}
    inputProps={{ 'aria-label': label }}
  >
    {none !== undefined && <option value="">{none}</option>}
    {options.map(([key, words]) => <option key={key} value={key}>{words}</option>)}
  </TextField>
);

// The sentence of the server speaks to a caller of the API: 'Send "subjects": ... send "declared_independent": true
// instead.' The page speaks to its user, who sends no field: it says the same in the words of its own form.
export const HOW_TO_DECLARE_ON_THIS_PAGE = 'Under "The subject of every sample", say that a column of the sheet holds the subject (patient, animal or '
  + 'culture) of every sample and choose that column, or say that every sample comes from another subject.';
export const inTheWordsOfThePage = (sentence) => (typeof sentence === 'string'
  ? sentence.replace(/Send "subjects":[\s\S]*?send "declared_independent": true instead\./, HOW_TO_DECLARE_ON_THIS_PAGE)
  : sentence);

const DesignCheck = ({ guardian }) => (
  <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="design-check">
    <Typography variant="h6" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
      <ShieldIcon color="primary" /> Guardian&apos;s design check: {guardian.design_check.outcome === 'passed' ? 'passed' : 'stopped'}
    </Typography>
    <Table size="small" aria-label="The five checks of Guardian's design check">
      <TableBody>
        {guardian.design_check.checks.map((check, place) => (
          <TableRow key={check.check} data-testid={`check-${check.check}`}>
            <TableCell>{place + 1}. {CHECKS[check.check] || check.check}</TableCell>
            <TableCell>{OUTCOMES[check.outcome] || check.outcome}</TableCell>
            <TableCell>{inTheWordsOfThePage(check.sentence)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
    <Typography variant="body2" sx={{ mt: 1 }} data-testid="the-model-is-not-assessed">
      The count model itself: {guardian.count_model.status}. {guardian.count_model.message}
    </Typography>
  </Paper>
);

const TheDesign = ({ design }) => (
  <Alert severity="info" sx={{ mb: 2 }} data-testid="the-design">
    The design: {design.design}, fitted by {design.engine}, on {design.samples} samples of {design.subjects} subjects. {design.why}
  </Alert>
);

const GenomicsAnalysisPage = ({ secondsBetweenTwoLooks = 5 }) => {
  const [countsFile, setCountsFile] = useState(null);
  const [samplesFile, setSamplesFile] = useState(null);
  const [sheet, setSheet] = useState({ columns: [], rows: [] });
  const [sampleColumn, setSampleColumn] = useState('');
  const [conditionColumn, setConditionColumn] = useState('');
  const [level, setLevel] = useState('');
  const [against, setAgainst] = useState('');
  const [unit, setUnit] = useState('');                 // '' (nothing declared) | 'subject' | 'independent'
  const [subjectColumn, setSubjectColumn] = useState('');
  const [batchColumn, setBatchColumn] = useState('');
  const [engine, setEngine] = useState('');
  const [design, setDesign] = useState('');
  const [alpha, setAlpha] = useState('0.05');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [answer, setAnswer] = useState(null);           // what the request was answered, with its status
  const [job, setJob] = useState(null);                 // what the address of the job answered last
  const [looks, setLooks] = useState(0);                // how often that address was asked

  const forget = () => { setAnswer(null); setJob(null); setError(null); };

  const takeTheSheet = async (file) => {
    setSamplesFile(file);
    forget();
    setSampleColumn(''); setConditionColumn(''); setLevel(''); setAgainst(''); setUnit(''); setSubjectColumn(''); setBatchColumn(''); setDesign('');
    if (!file) { setSheet({ columns: [], rows: [] }); return; }
    const read = readSheet(await textOf(file));
    setSheet(read);
    // The two columns that the route expects under these names are taken where the sheet has them; no other column is guessed.
    if (read.columns.includes('sample')) setSampleColumn('sample');
    if (read.columns.includes('condition')) setConditionColumn('condition');
  };

  const levels = conditionColumn ? [...new Set(sheet.rows.map((row) => row[conditionColumn]))] : [];
  const columns = sheet.columns.map((name) => [name, name]);
  const ready = Boolean(countsFile && samplesFile && sampleColumn && conditionColumn && level && against && level !== against);

  const lookAtTheJob = async (address) => {
    const response = await fetch(whereTheApiIs + address);
    const body = await response.json();
    setJob(response.ok ? body : { status: 'unknown', sentence: body.error });
    setLooks((count) => count + 1);
  };

  const send = async (named = design) => {
    setSending(true);
    forget();
    const form = new FormData();
    form.append('counts', countsFile);
    form.append('samples', samplesFile);
    form.append('level', level);
    form.append('against', against);
    form.append('sample_column', sampleColumn);
    form.append('condition_column', conditionColumn);
    if (unit === 'subject' && subjectColumn) form.append('subject_column', subjectColumn);
    if (unit === 'independent') form.append('declared_independent', 'true');
    if (batchColumn) form.append('batch_column', batchColumn);
    if (engine) form.append('engine', engine);
    if (named) form.append('design', named);
    if (alpha !== '') form.append('alpha', alpha);
    try {
      const response = await fetch(ROUTE, { method: 'POST', body: form });
      const body = await response.json();
      if (body.guardian) {
        setAnswer({ ...body, httpStatus: response.status });
        if (response.status === 202) {
          setJob({ status: body.status, sentence: body.sentence });
          await lookAtTheJob(body.job.address);
        }
      } else {
        setError(body.error || `The request was answered with status ${response.status}.`);
      }
    } catch (failure) {
      setError(`The request could not be sent: ${failure.message}`);
    } finally {
      setSending(false);
    }
  };

  // While the job waits or runs, its address is asked again after a few seconds.
  const address = answer && answer.job ? answer.job.address : null;
  const state = job ? job.status : null;
  useEffect(() => {
    if (!address || !['waiting', 'running'].includes(state)) return undefined;
    const timer = setTimeout(() => { lookAtTheJob(address).catch((failure) => setError(`The job could not be asked: ${failure.message}`)); },
      secondsBetweenTwoLooks * 1000);
    return () => clearTimeout(timer);
  }, [address, state, looks, secondsBetweenTwoLooks]);

  const script = answer && answer.script;
  const offered = answer && answer.status === 'stopped' && answer.stopped_by === 'design' && answer.design && answer.design.offered;
  const results = job && job.status === 'done' ? job.results : null;
  const shown = results ? [...results].sort((a, b) => (a.adjusted_p_value === null) - (b.adjusted_p_value === null)
    || a.adjusted_p_value - b.adjusted_p_value).slice(0, SHOWN_AT_MOST) : [];

  return (
    <Container maxWidth="xl" sx={{ py: 4 }}>
      <Box sx={{ mb: 3 }}>
        <Typography variant="h4" gutterBottom sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <ScienceIcon color="primary" fontSize="large" /> Count models for RNA-seq counts
        </Typography>
        <Typography variant="body1" color="text.secondary" data-testid="page-description">
          Upload a table of raw counts and the sheet of its samples, and say what the samples are: their condition, and the
          subject (patient, animal or culture) that each comes from. Guardian checks the design before any model is fitted. Then
          a count model (edgeR, DESeq2 or limma-voom) is fitted with the subject in the design, as a job of the site, and the
          script of the analysis is yours to run elsewhere. No gene is tested by a test of its own.
        </Typography>
      </Box>

      <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>1. The two files</Typography>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 1 }}>
          <Button variant="outlined" component="label">
            Choose the count table
            <input type="file" hidden aria-label="The count table" accept=".csv,.tsv,.txt,.gz"
              onChange={(event) => { setCountsFile(event.target.files[0] || null); forget(); }} />
          </Button>
          <Button variant="outlined" component="label">
            Choose the sample sheet
            <input type="file" hidden aria-label="The sample sheet" accept=".csv,.tsv,.txt"
              onChange={(event) => takeTheSheet(event.target.files[0] || null)} />
          </Button>
        </Stack>
        <Typography variant="body2" color="text.secondary">
          The count table: a line of sample names, then a line for every gene with its name and its raw count in every sample;
          commas or tabs; plain or gzipped; at most 50 MB. The sample sheet: a line of column names, then a line for every sample.
        </Typography>
        <Typography variant="body2" data-testid="the-files">
          {countsFile ? `Count table: ${countsFile.name}. ` : 'No count table yet. '}
          {samplesFile ? `Sample sheet: ${samplesFile.name}, ${sheet.rows.length} samples, columns ${sheet.columns.join(', ')}.` : 'No sample sheet yet.'}
        </Typography>
      </Paper>

      {samplesFile && sheet.columns.length > 0 && (
        <Paper sx={{ p: 3, mb: 3 }}>
          <Typography variant="h6" gutterBottom>2. What the samples are</Typography>
          <Stack spacing={2}>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
              <NativeChoice label="The column with the name of the sample" value={sampleColumn} onChange={setSampleColumn} options={columns} none="(choose)" />
              <NativeChoice label="The column with the condition" value={conditionColumn}
                onChange={(value) => { setConditionColumn(value); setLevel(''); setAgainst(''); }} options={columns} none="(choose)" />
            </Stack>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
              <NativeChoice label="Compare the condition" value={level} onChange={setLevel} options={levels.map((name) => [name, name])} none="(choose)" />
              <NativeChoice label="against the condition" value={against} onChange={setAgainst} options={levels.map((name) => [name, name])} none="(choose)" />
            </Stack>
            <FormControl>
              <FormLabel id="unit-of-analysis">The subject of every sample (nothing is declared until you declare it)</FormLabel>
              <RadioGroup aria-labelledby="unit-of-analysis" value={unit} onChange={(event) => setUnit(event.target.value)}>
                <FormControlLabel value="subject" control={<Radio />} label="A column of the sheet holds the subject (patient, animal or culture) of every sample" />
                <FormControlLabel value="independent" control={<Radio />} label="Every sample comes from another subject" />
              </RadioGroup>
            </FormControl>
            {unit === 'subject' && (
              <NativeChoice label="The column with the subject" value={subjectColumn} onChange={setSubjectColumn} options={columns} none="(choose)" />
            )}
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
              <NativeChoice label="The column with the batch, if there is one" value={batchColumn} onChange={setBatchColumn} options={columns} none="(no batch)" />
              <NativeChoice label="The engine" value={engine} onChange={setEngine} options={Object.entries(ENGINES)} />
              <TextField size="small" label="False discovery rate" value={alpha} onChange={(event) => setAlpha(event.target.value)}
                inputProps={{ 'aria-label': 'False discovery rate' }} />
            </Stack>
            <Box>
              <Button variant="contained" disabled={!ready || sending} onClick={() => send()}>Check the design and run</Button>
            </Box>
          </Stack>
        </Paper>
      )}

      {sending && <LinearProgress sx={{ mb: 2 }} />}
      {error && <Alert severity="error" sx={{ mb: 2 }} data-testid="error">{error}</Alert>}

      {answer && (
        <Box>
          <DesignCheck guardian={answer.guardian} />
          {answer.status === 'stopped' && (
            <Alert severity="error" sx={{ mb: 2 }} data-testid="refusal">Nothing was run. {inTheWordsOfThePage(answer.sentence)}</Alert>
          )}
          {offered && (
            <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="offered-designs">
              <FormControl>
                <FormLabel id="the-design">The subjects gave unequal sets of samples. Choose the design:</FormLabel>
                <RadioGroup aria-labelledby="the-design" value={design} onChange={(event) => setDesign(event.target.value)}>
                  {offered.map((offer) => (
                    <FormControlLabel key={offer.design} value={offer.design} control={<Radio />}
                      label={`${offer.design}: ${offer.what} (${offer.samples} samples of ${offer.subjects} subjects; ${offer.engine})`} />
                  ))}
                </RadioGroup>
              </FormControl>
              <Box><Button variant="contained" disabled={!design || sending} onClick={() => send(design)}>Run with this design</Button></Box>
            </Paper>
          )}
          {answer.design && answer.design.design && <TheDesign design={answer.design} />}
          {(answer.caveats || []).map((caveat) => <Alert severity="warning" sx={{ mb: 1 }} key={caveat}>{caveat}</Alert>)}
          {(answer.status === 'not_run_here' || answer.status === 'busy') && (
            <Alert severity={answer.status === 'busy' ? 'warning' : 'info'} sx={{ mb: 2 }} data-testid="not-run">{answer.sentence}</Alert>
          )}
          {job && (
            <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="the-job">
              <Typography data-testid="job-state">{STATES[job.status] || 'The job is not known any more.'}</Typography>
              {['waiting', 'running'].includes(job.status) && <LinearProgress sx={{ my: 1 }} />}
              {job.sentence && <Typography color={job.status === 'failed' ? 'error' : 'text.secondary'} data-testid="job-sentence">{job.sentence}</Typography>}
              {answer.job && <Typography variant="body2" color="text.secondary">{answer.job.kept_for}</Typography>}
            </Paper>
          )}
          {script && (
            <Box sx={{ mb: 2 }} data-testid="the-export">
              <Button variant="outlined" sx={{ mr: 1, mb: 1 }} onClick={() => downloadText(answer.script_name, script, 'text/plain')}>
                Download the script ({answer.script_name})
              </Button>
              {answer.sample_sheet && (
                <Button variant="outlined" sx={{ mr: 1, mb: 1 }} onClick={() => downloadText(answer.sample_sheet_name, answer.sample_sheet, 'text/csv')}>
                  Download the sample sheet ({answer.sample_sheet_name})
                </Button>
              )}
              {answer.sample_sheet && (
                <Typography variant="body2" color="text.secondary" data-testid="beside-the-script">
                  The script runs this analysis outside the site. It reads two files that stand beside it. {answer.sample_sheet_name} is
                  the sample sheet as the script reads it: the columns that you named, under the names sample, condition and subject,
                  for the samples of this design. counts.csv is your count table, saved under that name: the script reads a table with
                  commas or with tabs between its cells, plain or gzipped.
                </Typography>
              )}
            </Box>
          )}
        </Box>
      )}

      {results && (
        <Paper sx={{ p: 3 }} data-testid="the-results">
          <Typography variant="h6" gutterBottom>The results</Typography>
          <Typography data-testid="genes-called">
            {job.summary.genes_called} genes called at a false discovery rate of {job.alpha}, of {job.summary.genes_kept} genes kept
            ({job.summary.genes_read} read; {job.summary.genes_without_a_p_value} without a p-value).
          </Typography>
          {(job.caveats || []).map((caveat) => <Alert severity="warning" sx={{ my: 1 }} key={caveat}>{caveat}</Alert>)}
          <Box sx={{ my: 2 }}>
            <Button variant="outlined" sx={{ mr: 1 }} onClick={() => downloadText('results.csv', asCsv(RESULT_COLUMNS, results), 'text/csv')}>
              Download the results (results.csv)
            </Button>
            <Button variant="outlined" onClick={() => downloadText('session_info.txt', job.versions, 'text/plain')}>
              Download the versions (session_info.txt)
            </Button>
          </Box>
          <Typography variant="body2" color="text.secondary">
            {results.length > SHOWN_AT_MOST
              ? `The ${SHOWN_AT_MOST} genes with the smallest adjusted p-values, of ${results.length}; the file holds them all.`
              : `All ${results.length} genes, by their adjusted p-value.`}
          </Typography>
          <TableContainer sx={{ maxHeight: 480, mb: 2 }}>
            <Table size="small" stickyHeader aria-label="The genes">
              <TableHead>
                <TableRow>
                  <TableCell>Gene</TableCell><TableCell align="right">log2 fold change</TableCell><TableCell align="right">p-value</TableCell>
                  <TableCell align="right">Adjusted p-value</TableCell><TableCell>Called</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {shown.map((gene) => (
                  <TableRow key={gene.gene} data-testid={`gene-${gene.gene}`}>
                    <TableCell>{gene.gene}</TableCell>
                    <TableCell align="right">{gene.log2_fold_change === null ? '—' : gene.log2_fold_change.toFixed(3)}</TableCell>
                    <TableCell align="right">{gene.p_value === null ? 'no p-value' : formatPValue(gene.p_value)}</TableCell>
                    <TableCell align="right">{gene.adjusted_p_value === null ? '—' : formatPValue(gene.adjusted_p_value)}</TableCell>
                    <TableCell>{gene.adjusted_p_value !== null && gene.adjusted_p_value < job.alpha ? 'called' : 'not called'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
          <Typography variant="subtitle1">The diagnostics</Typography>
          <Box component="pre" sx={{ fontSize: 12, overflow: 'auto', maxHeight: 240 }} data-testid="the-diagnostics">{JSON.stringify(job.diagnostics, null, 2)}</Box>
          <Typography variant="subtitle1">The versions</Typography>
          <Box component="pre" sx={{ fontSize: 12, overflow: 'auto', maxHeight: 240 }} data-testid="the-versions">{job.versions}</Box>
        </Paper>
      )}
    </Container>
  );
};

export default GenomicsAnalysisPage;
