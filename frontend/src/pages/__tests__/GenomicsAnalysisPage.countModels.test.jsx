/**
 * The genomics page asks the route of the count models, and no gene is tested by a test of its own.
 *
 * The page sends a form with two files (the count table, the sample sheet) and what the user
 * declares: the condition and its two levels, the column of the subject or the statement that
 * every sample is another subject, a batch, the engine. Nothing is declared until the user
 * declares it. Before anything runs it shows Guardian's design check with its five outcomes, and
 * a refusal with its sentence. Where the answer offers two designs the user chooses one. A request
 * that passes becomes a job: the page asks the job's address until the job has ended, and then
 * shows the genes called, the table of genes, the diagnostics and the versions, and offers the
 * results, the script and the versions for download. Where count models are not run it shows the
 * check, the design and the script, and says so.
 *
 * The answers rendered here are the server's own (fixtures/countModelAnswers.json, taken from the
 * route; a test of the server takes them again and compares).
 */
import React from 'react';
import fs from 'fs';
import path from 'path';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import GenomicsAnalysisPage, {
  ROUTE, ENGINES, OUTCOMES, SHOWN_AT_MOST, readSheet, HOW_TO_DECLARE_ON_THIS_PAGE, inTheWordsOfThePage,
} from '../GenomicsAnalysisPage';
import { asCsv, downloadText } from '../../utils/download';
import { formatPValue } from '../../utils/formatStats';
import taken from './fixtures/countModelAnswers.json';

jest.setTimeout(60000);
jest.mock('../../utils/download', () => ({ ...jest.requireActual('../../utils/download'), downloadText: jest.fn() }));

const SHEET = taken.samples_csv;
const STUDY_SHEET = 'gsm,sample_title,patient_id,tumor_type\nG1,T1,P1,Metastasis\nG2,T3,P1,Primary_tumor\nG3,T5,P2,Primary_tumor\n';
const originalFetch = global.fetch;
afterEach(() => { global.fetch = originalFetch; downloadText.mockClear(); });

/** `fetch` answers with these, one after the other: each {status, answer}. */
const answersOfTheServer = (...answers) => {
  const left = [...answers];
  global.fetch = jest.fn(async () => {
    const next = left.length > 1 ? left.shift() : left[0];
    return { ok: next.status < 400, status: next.status, json: async () => JSON.parse(JSON.stringify(next.answer)) };
  });
};

const choose = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

const theTwoFiles = async (sheet = SHEET) => {
  fireEvent.change(screen.getByLabelText('The count table'), { target: { files: [new File([taken.counts_csv], 'counts.csv.gz')] } });
  fireEvent.change(screen.getByLabelText('The sample sheet'), { target: { files: [new File([sheet], 'samples.csv', { type: 'text/csv' })] } });
  await screen.findByText('2. What the samples are', {}, { timeout: 5000 });
};

const fill = async ({ unit = 'subject' } = {}) => {
  render(<GenomicsAnalysisPage secondsBetweenTwoLooks={0.02} />);
  await theTwoFiles();
  choose('Compare the condition', 'treated');
  choose('against the condition', 'control');
  if (unit === 'subject') {
    fireEvent.click(screen.getByLabelText('A column of the sheet holds the subject (patient, animal or culture) of every sample'));
    choose('The column with the subject', 'subject');
  } else if (unit === 'independent') {
    fireEvent.click(screen.getByLabelText('Every sample comes from another subject'));
  }
};

const run = () => fireEvent.click(screen.getByRole('button', { name: 'Check the design and run' }));
const sent = (call = 0) => Object.fromEntries([...global.fetch.mock.calls[call][1].body.entries()]);

test('the fixture holds the kinds of answer that these tests are about', () => {
  expect(Object.keys(taken).slice(3)).toEqual(['nothing_declared', 'two_designs', 'not_run_here', 'made', 'waiting', 'running', 'done', 'failed', 'busy']);
  expect(taken.nothing_declared.answer).toMatchObject({ status: 'stopped', stopped_by: 'unit_of_analysis' });
  expect(taken.two_designs.answer.design.offered.map((offer) => offer.design)).toEqual(['random_block', 'paired']);
  expect(taken.made.answer.job.address).toBe(`/api/v1/genomics/count-models/jobs/${taken.made.answer.job.id}/`);
  expect(taken.done.answer.results).toHaveLength(2);
});

test('nothing is declared until the user declares it, and no column is guessed', async () => {
  render(<GenomicsAnalysisPage />);
  expect(screen.getByTestId('the-files')).toHaveTextContent('No count table yet. No sample sheet yet.');
  await theTwoFiles();
  expect(screen.getByTestId('the-files')).toHaveTextContent('Count table: counts.csv.gz. Sample sheet: samples.csv, 12 samples, columns sample, condition, subject.');
  // the sheet has the two columns that the route knows by these names; its column "subject" is not taken as the subject
  expect(screen.getByLabelText('The column with the name of the sample')).toHaveValue('sample');
  expect(screen.getByLabelText('The column with the condition')).toHaveValue('condition');
  for (const label of ['A column of the sheet holds the subject (patient, animal or culture) of every sample', 'Every sample comes from another subject']) {
    expect(screen.getByLabelText(label)).not.toBeChecked();
  }
  expect(screen.queryByLabelText('The column with the subject')).not.toBeInTheDocument();
  expect(screen.getByLabelText('The column with the batch, if there is one')).toHaveValue('');
  expect(screen.getByLabelText('Compare the condition')).toHaveValue('');
  expect(screen.getByLabelText('against the condition')).toHaveValue('');
  // the levels that are offered are those of the column of the condition
  expect(within(screen.getByLabelText('Compare the condition')).getAllByRole('option').map((option) => option.value)).toEqual(['', 'control', 'treated']);
  // and nothing can be sent before the two conditions are chosen, or with one condition against itself
  expect(screen.getByRole('button', { name: 'Check the design and run' })).toBeDisabled();
  choose('Compare the condition', 'treated');
  expect(screen.getByRole('button', { name: 'Check the design and run' })).toBeDisabled();       // one condition is not a comparison
  choose('against the condition', 'treated');
  expect(screen.getByRole('button', { name: 'Check the design and run' })).toBeDisabled();
  choose('against the condition', 'control');
  expect(screen.getByRole('button', { name: 'Check the design and run' })).toBeEnabled();
  // a sheet with other names: neither column is taken
  fireEvent.change(screen.getByLabelText('The sample sheet'), { target: { files: [new File([STUDY_SHEET], 'sheet.csv')] } });
  await waitFor(() => expect(screen.getByTestId('the-files')).toHaveTextContent('columns gsm, sample_title, patient_id, tumor_type.'));
  expect(screen.getByLabelText('The column with the name of the sample')).toHaveValue('');
  expect(screen.getByLabelText('The column with the condition')).toHaveValue('');
  choose('The column with the condition', 'tumor_type');
  expect(within(screen.getByLabelText('Compare the condition')).getAllByRole('option').map((option) => option.value)).toEqual(['', 'Metastasis', 'Primary_tumor']);
});

test('the request is a form with the two files and what was declared, and nothing more', async () => {
  answersOfTheServer(taken.not_run_here);
  await fill();
  run();
  await screen.findByTestId('design-check');
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(global.fetch.mock.calls[0][0]).toBe(ROUTE);
  expect(ROUTE.endsWith('/v1/genomics/count-models/')).toBe(true);
  expect(global.fetch.mock.calls[0][1].method).toBe('POST');
  expect(global.fetch.mock.calls[0][1].headers).toBeUndefined();          // the browser writes the boundary of the form itself
  const form = sent();
  expect(Object.keys(form).sort()).toEqual(['against', 'alpha', 'condition_column', 'counts', 'level', 'sample_column', 'samples', 'subject_column']);
  expect([form.counts.name, form.samples.name]).toEqual(['counts.csv.gz', 'samples.csv']);
  expect(form).toMatchObject({ level: 'treated', against: 'control', sample_column: 'sample', condition_column: 'condition', subject_column: 'subject', alpha: '0.05' });
});

test('what else the user declares is in the form: independence, a batch, the engine', async () => {
  answersOfTheServer(taken.not_run_here);
  await fill({ unit: 'independent' });
  choose('The column with the batch, if there is one', 'subject');
  choose('The engine', 'deseq2');
  choose('False discovery rate', '0.01');
  run();
  await screen.findByTestId('design-check');
  const form = sent();
  expect(form).toMatchObject({ declared_independent: 'true', batch_column: 'subject', engine: 'deseq2', alpha: '0.01' });
  expect(form.subject_column).toBeUndefined();
  expect(Object.keys(ENGINES)).toEqual(['', 'edger_ql', 'deseq2', 'limma_voom']);
});

test('with nothing declared of the subject the request says nothing of it, and the refusal is shown with its sentence', async () => {
  answersOfTheServer(taken.nothing_declared);
  await fill({ unit: 'none' });
  run();
  const check = await screen.findByTestId('design-check');
  const form = sent();
  expect(form.subject_column).toBeUndefined();
  expect(form.declared_independent).toBeUndefined();
  expect(check).toHaveTextContent("Guardian's design check: stopped");
  const rows = within(check).getAllByRole('row').map((row) => row.textContent);
  expect(rows).toHaveLength(5);
  expect(OUTCOMES).toEqual({ passed: 'passed', failed: 'not passed', not_reached: 'not reached' });
  // (the cells of a row follow each other without a space: the check, its outcome, its sentence)
  expect(rows[0]).toContain('1. The table holds raw countspassed');
  expect(rows[1]).toContain('2. Every condition has at least two samplespassed');
  // The server's sentence tells a caller of the API which field to send. The page tells its user what to do on the page.
  expect(taken.nothing_declared.answer.sentence).toContain('Send "subjects"');
  const onThePage = inTheWordsOfThePage(taken.nothing_declared.answer.sentence);
  expect(onThePage).toBe(`The unit of analysis is not declared, so no model is fitted. ${HOW_TO_DECLARE_ON_THIS_PAGE}`);
  expect(onThePage).not.toMatch(/Send|declared_independent|"subjects"/);
  expect(rows[2]).toContain(`3. The unit of analysis is declarednot passed${onThePage}`);
  expect(rows[3]).toBe('4. Repeated subjects are in the designnot reached');
  expect(rows[4]).toBe('5. The design can be estimatednot reached');
  expect(screen.getByTestId('refusal')).toHaveTextContent('Nothing was run. ' + onThePage);
  expect(document.body.textContent).not.toMatch(/Send "subjects"|declared_independent/);
  // the two things that Guardian says, in their order
  expect(check.textContent.indexOf("Guardian's design check")).toBeLessThan(check.textContent.indexOf('The count model itself: not assessed by Guardian.'));
  expect(check.textContent.toLowerCase()).not.toContain('clear');
  for (const absent of ['the-job', 'the-results', 'not-run', 'offered-designs', 'the-design']) expect(screen.queryByTestId(absent)).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
});

test('where the answer offers two designs the user chooses one, and the request names it', async () => {
  answersOfTheServer(taken.two_designs, taken.not_run_here);
  await fill();
  run();
  const offered = await screen.findByTestId('offered-designs');
  expect(sent().design).toBeUndefined();
  const [block, paired] = taken.two_designs.answer.design.offered;
  expect(within(offered).getByLabelText(`random_block: ${block.what} (91 samples of 55 subjects; limma_voom)`)).not.toBeChecked();
  const choice = within(offered).getByLabelText(`paired: ${paired.what} (35 samples of 10 subjects; edger_ql, deseq2 or limma_voom)`);
  expect(choice).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Run with this design' })).toBeDisabled();
  expect(screen.getByTestId('refusal')).toHaveTextContent(taken.two_designs.answer.sentence);
  fireEvent.click(choice);
  fireEvent.click(screen.getByRole('button', { name: 'Run with this design' }));
  await screen.findByTestId('not-run');
  expect(global.fetch).toHaveBeenCalledTimes(2);
  expect(sent(1)).toMatchObject({ design: 'paired', subject_column: 'subject' });
  expect(screen.queryByTestId('offered-designs')).not.toBeInTheDocument();
});

test('where count models are not run the page shows the check, the design and the script, and says so', async () => {
  answersOfTheServer(taken.not_run_here);
  await fill();
  run();
  const said = await screen.findByTestId('not-run');
  expect(said).toHaveTextContent(taken.not_run_here.answer.sentence);
  expect(taken.not_run_here.answer.sentence).toContain('count models are not run on this server');
  expect(screen.getByTestId('design-check')).toHaveTextContent("Guardian's design check: passed");
  expect(within(screen.getByTestId('design-check')).getAllByRole('row').every((row) => row.textContent.includes(OUTCOMES.passed))).toBe(true);
  expect(screen.getByTestId('the-design')).toHaveTextContent('The design: paired, fitted by edger_ql, on 12 samples of 6 subjects. ' + taken.not_run_here.answer.design.why);
  fireEvent.click(screen.getByRole('button', { name: 'Download the script (count_model_analysis.R)' }));
  expect(downloadText).toHaveBeenCalledWith('count_model_analysis.R', taken.not_run_here.answer.script, 'text/plain');
  // with the script, the sample sheet as the script reads it: the server made it from the columns that were named
  fireEvent.click(screen.getByRole('button', { name: 'Download the sample sheet (samples.csv)' }));
  expect(downloadText).toHaveBeenLastCalledWith('samples.csv', taken.not_run_here.answer.sample_sheet, 'text/csv');
  expect(taken.not_run_here.answer.sample_sheet.split('\n')[0]).toBe('sample,condition,subject');
  expect(screen.getByTestId('beside-the-script').textContent.replace(/\s+/g, ' ').trim()).toBe(
    'The script runs this analysis outside the site. It reads two files that stand beside it. samples.csv is the sample sheet as the '
    + 'script reads it: the columns that you named, under the names sample, condition and subject, for the samples of this design. '
    + 'counts.csv is your count table, saved under that name: the script reads a table with commas or with tabs between its cells, plain or '
    + 'gzipped.');
  expect(within(screen.getByTestId('the-export')).getAllByRole('button').map((button) => button.textContent)).toEqual([
    'Download the script (count_model_analysis.R)', 'Download the sample sheet (samples.csv)']);
  for (const absent of ['the-job', 'the-results', 'refusal']) expect(screen.queryByTestId(absent)).not.toBeInTheDocument();
  expect(global.fetch).toHaveBeenCalledTimes(1);          // there is no job to ask
});

test('a request that passes becomes a job, and the page asks its address until it has ended', async () => {
  answersOfTheServer(taken.made, taken.waiting, taken.running, taken.running, taken.done);
  await fill();
  run();
  await screen.findByTestId('the-results', {}, { timeout: 10000 });
  const asked = global.fetch.mock.calls.map((call) => call[0]);
  expect(asked[0]).toBe(ROUTE);
  expect(asked.slice(1)).toEqual(Array(4).fill(new URL(ROUTE).origin + taken.made.answer.job.address));
  expect(global.fetch.mock.calls.slice(1).every((call) => call[1] === undefined)).toBe(true);     // the address is read, not written to
  expect(screen.getByTestId('job-state')).toHaveTextContent('The job is done.');
  expect(screen.getByTestId('the-job')).toHaveTextContent(taken.made.answer.job.kept_for);
  // then it is not asked again
  await new Promise((resolve) => setTimeout(resolve, 150));
  expect(global.fetch).toHaveBeenCalledTimes(5);
});

test('a job that has ended by the time the request is answered is asked at once', async () => {
  // where the worker is quick the answer of the request already says "done": it holds no results, and the address does
  const made = { ...taken.made.answer, status: 'done', job: { ...taken.made.answer.job, state: 'done' } };
  expect(made.results).toBeNull();
  answersOfTheServer({ status: 202, answer: made }, taken.done);
  await fill();
  run();
  await screen.findByTestId('the-results', {}, { timeout: 10000 });
  expect(global.fetch).toHaveBeenCalledTimes(2);
});

test('while the job waits and runs the page says so, and shows no results', async () => {
  answersOfTheServer(taken.made, taken.waiting);
  await fill();
  run();
  await waitFor(() => expect(screen.getByTestId('job-state')).toHaveTextContent('The job is waiting for a worker.'));
  expect(screen.queryByTestId('the-results')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Download the script (count_model_analysis.R)' })).toBeInTheDocument();
  answersOfTheServer(taken.running);
  await waitFor(() => expect(screen.getByTestId('job-state')).toHaveTextContent('The count model is running.'));
  expect(screen.queryByTestId('the-results')).not.toBeInTheDocument();
});

test('the results: the genes called, the table of genes, the diagnostics, the versions, and the three downloads', async () => {
  answersOfTheServer(taken.made, taken.done);
  await fill();
  run();
  const results = await screen.findByTestId('the-results', {}, { timeout: 10000 });
  const done = taken.done.answer;
  expect(screen.getByTestId('genes-called')).toHaveTextContent('1 genes called at a false discovery rate of 0.05, of 2 genes kept (3 read; 1 without a p-value).');
  const rows = within(within(results).getByRole('table')).getAllByRole('row').map((row) => [...row.cells].map((cell) => cell.textContent));
  expect(rows).toEqual([
    ['Gene', 'log2 fold change', 'p-value', 'Adjusted p-value', 'Called'],
    ['g1', '1.500', formatPValue(0.001), formatPValue(0.002), 'called'],      // a p-value as the site writes one
    ['g2', '-0.100', 'no p-value', '—', 'not called'],
  ]);
  expect(results).toHaveTextContent('All 2 genes, by their adjusted p-value.');
  expect(screen.getByTestId('the-diagnostics').textContent).toBe(JSON.stringify(done.diagnostics, null, 2));
  expect(screen.getByTestId('the-versions').textContent).toBe(done.versions);
  for (const caveat of done.caveats) expect(results).toHaveTextContent(caveat);
  fireEvent.click(screen.getByRole('button', { name: 'Download the results (results.csv)' }));
  fireEvent.click(screen.getByRole('button', { name: 'Download the versions (session_info.txt)' }));
  fireEvent.click(screen.getByRole('button', { name: 'Download the script (count_model_analysis.R)' }));
  fireEvent.click(screen.getByRole('button', { name: 'Download the sample sheet (samples.csv)' }));
  expect(downloadText.mock.calls).toEqual([
    ['results.csv', 'gene,log2_fold_change,statistic,p_value,adjusted_p_value,mean\ng1,1.5,9,0.001,0.002,7\ng2,-0.1,0.2,,,3\n', 'text/csv'],
    ['session_info.txt', done.versions, 'text/plain'],
    ['count_model_analysis.R', taken.made.answer.script, 'text/plain'],
    ['samples.csv', taken.made.answer.sample_sheet, 'text/csv'],
  ]);
  expect(screen.getAllByRole('button', { name: /^Download/ })).toHaveLength(4);
  expect(asCsv(['a', 'b'], [{ a: 1, b: null }, { a: 0, b: 'x' }])).toBe('a,b\n1,\n0,x\n');
  expect(SHOWN_AT_MOST).toBe(200);
});

test('of many genes the table shows those with the smallest adjusted p-values, and the file holds them all', async () => {
  const many = Array.from({ length: SHOWN_AT_MOST + 5 }, (_, place) => ({
    gene: `g${place}`, log2_fold_change: 1, statistic: 1, p_value: 0.5, adjusted_p_value: (SHOWN_AT_MOST + 5 - place) / 1000, mean: 1,
  }));
  many[3] = { ...many[3], p_value: null, adjusted_p_value: null };
  answersOfTheServer(taken.made, { status: 200, answer: { ...taken.done.answer, results: many } });
  await fill();
  run();
  const results = await screen.findByTestId('the-results', {}, { timeout: 10000 });
  expect(results).toHaveTextContent(`The ${SHOWN_AT_MOST} genes with the smallest adjusted p-values, of ${SHOWN_AT_MOST + 5}; the file holds them all.`);
  const shown = within(within(results).getByRole('table')).getAllByRole('row').slice(1).map((row) => row.cells[0].textContent);
  expect(shown).toHaveLength(SHOWN_AT_MOST);
  expect(shown.slice(0, 2)).toEqual([`g${SHOWN_AT_MOST + 4}`, `g${SHOWN_AT_MOST + 3}`]);       // the smallest first
  expect(shown).not.toContain('g3');                                                            // a gene without a p-value comes last
  // a gene is called below the rate, and not at it
  const called = (place) => within(results).getByTestId(`gene-g${place}`).cells[4].textContent;
  expect([many[SHOWN_AT_MOST - 44].adjusted_p_value, many[SHOWN_AT_MOST - 45].adjusted_p_value]).toEqual([0.049, 0.05]);
  expect([called(SHOWN_AT_MOST - 44), called(SHOWN_AT_MOST - 45)]).toEqual(['called', 'not called']);
  fireEvent.click(screen.getByRole('button', { name: 'Download the results (results.csv)' }));
  expect(downloadText.mock.calls[0][1].trim().split('\n')).toHaveLength(SHOWN_AT_MOST + 6);
});

test('a job that failed says why, and a site that is busy says so and still gives the script', async () => {
  answersOfTheServer(taken.made, taken.failed);
  await fill();
  run();
  await waitFor(() => expect(screen.getByTestId('job-state')).toHaveTextContent('The job failed.'));
  expect(screen.getByTestId('job-sentence')).toHaveTextContent(taken.failed.answer.sentence);
  expect(screen.queryByTestId('the-results')).not.toBeInTheDocument();
  expect(global.fetch).toHaveBeenCalledTimes(2);
  answersOfTheServer(taken.busy);
  run();
  const said = await screen.findByTestId('not-run');
  expect(said).toHaveTextContent(taken.busy.answer.sentence);
  expect(taken.busy.answer.sentence).toContain('The site is busy');
  expect(screen.queryByTestId('the-job')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Download the script (count_model_analysis.R)' }));
  expect(downloadText).toHaveBeenCalledWith('count_model_analysis.R', taken.busy.answer.script, 'text/plain');
  fireEvent.click(screen.getByRole('button', { name: 'Download the sample sheet (samples.csv)' }));
  expect(downloadText).toHaveBeenLastCalledWith('samples.csv', taken.busy.answer.sample_sheet, 'text/csv');
});

test('an answer without a sample sheet offers the script alone', async () => {
  // an answer of a server that does not send the sheet: the page offers what the answer holds, and no button for what it does not hold
  const without = { ...taken.not_run_here, answer: { ...taken.not_run_here.answer, sample_sheet: null, sample_sheet_name: null } };
  answersOfTheServer(without);
  await fill();
  run();
  await screen.findByTestId('not-run');
  expect(within(screen.getByTestId('the-export')).getAllByRole('button').map((button) => button.textContent)).toEqual([
    'Download the script (count_model_analysis.R)']);
  expect(screen.queryByTestId('beside-the-script')).not.toBeInTheDocument();
});

test('a request that cannot be read, or cannot be sent, is said in its sentence', async () => {
  answersOfTheServer({ status: 400, answer: { error: 'The sample P1_control has two lines in the sample sheet.' } });
  await fill();
  run();
  expect(await screen.findByTestId('error')).toHaveTextContent('The sample P1_control has two lines in the sample sheet.');
  expect(screen.queryByTestId('design-check')).not.toBeInTheDocument();
  global.fetch = jest.fn(async () => { throw new Error('Failed to fetch'); });
  run();
  await waitFor(() => expect(screen.getByTestId('error')).toHaveTextContent('The request could not be sent: Failed to fetch'));
});

test('the sheet is read with commas or tabs, and a byte-order mark is no part of a name', () => {
  expect(readSheet('\uFEFFsample\tcondition\nA\tx\nB\ty\n')).toEqual({ columns: ['sample', 'condition'], rows: [{ sample: 'A', condition: 'x' }, { sample: 'B', condition: 'y' }] });
  expect(readSheet('sample,condition\r\nA, x \r\n\r\n').rows).toEqual([{ sample: 'A', condition: 'x' }]);
  expect(readSheet('sample,condition\n')).toEqual({ columns: [], rows: [] });
});

test('the page holds no test for a gene of its own and does not call the old route', () => {
  const source = fs.readFileSync(path.join(__dirname, '..', 'GenomicsAnalysisPage.jsx'), 'utf8');
  for (const gone of ['differential-expression', 'volcano', 'Welch', 'unit_ids', 'input_scale', 'sample_groups', 'csv_data']) {
    expect(source).not.toContain(gone);
  }
  expect(source.match(/fetch\(/g)).toHaveLength(2);       // the route, and the address of a job
});
