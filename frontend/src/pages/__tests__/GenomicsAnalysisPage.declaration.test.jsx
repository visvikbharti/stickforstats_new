/**
 * The genomics page says where the samples come from, or nothing is sent.
 *
 * A t-test takes every sample for a separate subject. The server tests no gene until the request
 * says whether that is so: by the statement that every sample comes from a different subject, or
 * by the subject of each sample. The page used to send neither, and it could not: it had no place
 * to say that two samples came from one patient.
 *
 * The answers these tests render are the server's own (fixtures/genomicsAnswers.json, captured
 * from the route; a test of the server posts every captured request again and compares). The
 * stubbed backend answers a request only if it is one of the captured requests.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import GenomicsAnalysisPage from '../GenomicsAnalysisPage';
import captured from './fixtures/genomicsAnswers.json';

// Each test renders the whole page and waits on its data flow (FileReader, mocked API) for up to
// 5 s per step. Jest's default budget is 5 s for the whole test, which ran out under a loaded
// full-suite run ("Exceeded timeout of 5000 ms"), and CI runners can be slower.
jest.setTimeout(30000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    ScatterChart: Stub, Scatter: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub,
    Tooltip: Stub, ResponsiveContainer: Stub, ReferenceLine: Stub, Cell: Stub,
  };
});

const INDEPENDENT = 'Every sample comes from a different subject (patient, animal or culture)';
const IDENTIFIERS =
  'Some samples come from the same subject, or I am not sure: I give the subject of each sample';
const SAMPLES = captured.csv.split('\n')[0].split(',').slice(1);
const CASES = ['tested', 'shared_subjects', 'counts', 'not_declared'];

const canonical = (request) => JSON.stringify(Object.keys(request).sort().map((key) => [key, request[key]]));

const originalFetch = global.fetch;
beforeEach(() => {
  // The server's answer to a captured request; any other request is refused, so a test cannot
  // pass on an answer the server would not have given to what the page sent.
  global.fetch = jest.fn(async (_url, init) => {
    const sent = canonical(JSON.parse(init.body));
    const found = CASES.find((name) => canonical(captured[name].request) === sent);
    return found
      ? { ok: true, json: async () => captured[found].answer }
      : { ok: false, json: async () => ({ error: 'the request is none of the captured requests' }) };
  });
});
afterEach(() => {
  global.fetch = originalFetch;
});

const upload = async () => {
  render(<GenomicsAnalysisPage />);
  const file = new File([captured.csv], 'matrix.csv', { type: 'text/csv' });
  fireEvent.change(screen.getByLabelText(/choose csv file/i), { target: { files: [file] } });
  // FileReader is asynchronous; under a loaded test run the step change can exceed the default
  // 1 s wait.
  await screen.findByText('Configure Groups', {}, { timeout: 5000 });
};

const runButton = () => screen.getByRole('button', { name: /run differential expression/i });
const sentBody = () => JSON.parse(global.fetch.mock.calls[global.fetch.mock.calls.length - 1][1].body);

describe('where the samples come from', () => {
  test('nothing is chosen for the user, and the analysis cannot be sent until it is said', async () => {
    await upload();
    const choice = screen.getByRole('radiogroup', { name: 'Where the samples come from' });
    expect(within(choice).getByLabelText(INDEPENDENT)).not.toBeChecked();
    expect(within(choice).getByLabelText(IDENTIFIERS)).not.toBeChecked();
    expect(runButton()).toBeDisabled();
    expect(screen.getByTestId('still-needed')).toHaveTextContent(
      'Before the analysis can run: say where the samples come from.'
    );
    expect(screen.getByTestId('unit-of-analysis-note')).toHaveTextContent('Until you say which it is, no gene is tested.');
    expect(global.fetch).not.toHaveBeenCalled();
  });

  test('every sample from a different subject: the request says so', async () => {
    await upload();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    expect(screen.queryByTestId('still-needed')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Subject of ctrl_1')).not.toBeInTheDocument();
    fireEvent.click(runButton());
    await screen.findByTestId('guardian-summary', {}, { timeout: 5000 });
    expect(sentBody()).toEqual(captured.tested.request);
    expect(sentBody().declared_independent).toBe(true);
    expect(sentBody()).not.toHaveProperty('unit_ids');
    expect(sentBody()).not.toHaveProperty('outcome_type');
  });

  test('the subject of each sample: one identifier for every sample, and the server tests nothing when subjects repeat', async () => {
    await upload();
    fireEvent.click(screen.getByLabelText(IDENTIFIERS));
    // one field per sample, next to its group
    SAMPLES.forEach((sample) => expect(screen.getByLabelText(`Subject of ${sample}`)).toHaveValue(''));
    expect(runButton()).toBeDisabled();
    expect(screen.getByTestId('still-needed')).toHaveTextContent('give the subject of every sample');

    SAMPLES.slice(0, -1).forEach((sample, i) =>
      fireEvent.change(screen.getByLabelText(`Subject of ${sample}`), { target: { value: captured.subjects[i] } })
    );
    expect(runButton()).toBeDisabled();           // one sample still has no subject
    fireEvent.change(screen.getByLabelText(`Subject of ${SAMPLES[11]}`), { target: { value: ` ${captured.subjects[11]} ` } });
    expect(runButton()).toBeEnabled();

    fireEvent.click(runButton());
    const stopped = await screen.findByTestId('nothing-tested', {}, { timeout: 5000 });
    expect(sentBody()).toEqual(captured.shared_subjects.request);
    expect(sentBody().unit_ids).toEqual(captured.subjects);       // trimmed, in the order of the columns
    expect(sentBody()).not.toHaveProperty('declared_independent');

    expect(within(stopped).getByText('No gene was tested')).toBeInTheDocument();
    expect(screen.getByTestId('nothing-tested-reason')).toHaveTextContent(captured.shared_subjects.answer.guardian_summary.reason);
    expect(screen.getByTestId('nothing-tested-reason')).toHaveTextContent('12 observations come from 9 units');
    // the server's words are those of any kind of data; the page says what they are here
    expect(screen.getByTestId('nothing-tested-words')).toHaveTextContent(
      'In this message an observation is a sample, and a unit is a subject.'
    );
    expect(screen.queryByTestId('nothing-tested-declare')).not.toBeInTheDocument();
    // no result of any kind
    expect(screen.queryByText(/Gene Results/)).not.toBeInTheDocument();
    expect(screen.queryByTestId('guardian-summary')).not.toBeInTheDocument();
    expect(screen.queryByText(/Volcano Plot/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Significant/)).not.toBeInTheDocument();

    // back to the settings: what was entered is still there
    fireEvent.click(screen.getByRole('button', { name: 'Back to the settings' }));
    expect(screen.getByLabelText('Subject of ctrl_1')).toHaveValue('P1');
    expect(screen.getByLabelText(IDENTIFIERS)).toBeChecked();
  });

  test('values declared as counts: the request says so, and the server tests nothing', async () => {
    await upload();
    const kinds = screen.getByRole('radiogroup', { name: 'What the values are' });
    expect(within(kinds).getByLabelText('Not declared')).toBeChecked();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    fireEvent.click(within(kinds).getByLabelText('Counts: raw sequencing counts'));
    fireEvent.click(runButton());
    await screen.findByTestId('nothing-tested', {}, { timeout: 5000 });
    expect(sentBody()).toEqual(captured.counts.request);
    expect(sentBody().outcome_type).toBe('count');
    expect(screen.getByTestId('nothing-tested-reason')).toHaveTextContent(
      'The outcome was declared as count; a test of means does not apply. Use a count model'
    );
    expect(screen.queryByText(/Gene Results/)).not.toBeInTheDocument();
    // nothing in this reason speaks of units or observations
    expect(screen.queryByTestId('nothing-tested-words')).not.toBeInTheDocument();
  });

  test('an answer that says the unit was not declared sends the reader back to the settings', async () => {
    // The page does not send such a request. If the server ever answers so, the page says what to do.
    global.fetch = jest.fn(async () => ({ ok: true, json: async () => captured.not_declared.answer }));
    await upload();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    fireEvent.click(runButton());
    await screen.findByTestId('nothing-tested', {}, { timeout: 5000 });
    expect(screen.getByTestId('nothing-tested-reason')).toHaveTextContent('Independence was not assessed');
    expect(screen.getByTestId('nothing-tested-declare')).toHaveTextContent(
      'Go back to the settings and say where the samples come from.'
    );
  });

  test('a new analysis starts without a declaration', async () => {
    // What was said about the samples of one file is not carried over to the next.
    await upload();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'What the values are' })).getByLabelText(/^Continuous values/));
    global.fetch = jest.fn(async () => ({ ok: true, json: async () => captured.tested.answer }));
    fireEvent.click(runButton());
    await screen.findByTestId('guardian-summary', {}, { timeout: 5000 });
    expect(sentBody().outcome_type).toBe('continuous');

    fireEvent.click(screen.getByRole('button', { name: /new analysis/i }));
    const file = new File([captured.csv], 'next.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText(/choose csv file/i), { target: { files: [file] } });
    await screen.findByText('Configure Groups', {}, { timeout: 5000 });
    expect(screen.getByLabelText(INDEPENDENT)).not.toBeChecked();
    expect(screen.getByLabelText(IDENTIFIERS)).not.toBeChecked();
    expect(screen.getByLabelText('Not declared')).toBeChecked();
    expect(runButton()).toBeDisabled();
  });
});

describe('the two groups', () => {
  test('the label of a sample is the name of its group', async () => {
    // The server compares the two groups that are named and refuses a name that is no label. The
    // page used to send the labels "control" and "treatment" under whatever names were typed.
    global.fetch = jest.fn(async () => ({ ok: true, json: async () => captured.tested.answer }));
    await upload();
    fireEvent.change(screen.getByLabelText('Reference Group Name'), { target: { value: 'WT' } });
    fireEvent.change(screen.getByLabelText('Comparison Group Name'), { target: { value: 'KO' } });
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    fireEvent.click(runButton());
    await screen.findByTestId('guardian-summary', {}, { timeout: 5000 });
    const body = sentBody();
    expect(body.group1_name).toBe('WT');
    expect(body.group2_name).toBe('KO');
    expect(body.sample_groups).toEqual(Array(6).fill('WT').concat(Array(6).fill('KO')));
  });

  test('two groups of one name, or a group without a name, cannot be sent', async () => {
    await upload();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    expect(runButton()).toBeEnabled();
    fireEvent.change(screen.getByLabelText('Comparison Group Name'), { target: { value: 'control ' } });
    expect(runButton()).toBeDisabled();
    expect(screen.getByTestId('still-needed')).toHaveTextContent('give the two groups two different names');
    fireEvent.change(screen.getByLabelText('Comparison Group Name'), { target: { value: '' } });
    expect(runButton()).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Comparison Group Name'), { target: { value: 'treated' } });
    expect(runButton()).toBeEnabled();
  });

  test('a request the server refuses shows the server\'s words', async () => {
    global.fetch = jest.fn(async () => ({
      ok: false,
      json: async () => ({ error: "group1_name 'WT' is not one of the groups of the samples: 'control', 'treatment'" }),
    }));
    await upload();
    fireEvent.click(screen.getByLabelText(INDEPENDENT));
    fireEvent.click(runButton());
    expect(await screen.findByText(/is not one of the groups of the samples/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByTestId('nothing-tested')).not.toBeInTheDocument();
  });
});
