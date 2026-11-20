/**
 * The Non-Parametric tab of the hub, a group coded 0, and rows without a group.
 *
 * The tab formed its groups with `String(row[groupColumn] || 'Unknown')`. The upload gives a cell
 * "0" as the number 0 and an empty cell as an empty text, and both failed that test: a group
 * coded 0 was named "Unknown", and the rows whose group cell is empty were counted with it.
 *
 * 0 is a value like any other. A row whose cell in the group column is empty takes no part: no
 * group is made for it, it joins no other, and the tab says how many rows were left out.
 *
 * This file hands the tab rows as the upload makes them, chooses the columns, and reads the
 * request the tab makes.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import NonParametricTests from '../NonParametricTests';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub,
    Legend: Stub, ResponsiveContainer: Stub, ErrorBar: Stub, ReferenceLine: Stub, Cell: Stub,
  };
});
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  // A plain function: CRA's resetMocks would clear a jest.fn implementation defined here.
  default: { checkAssumptions: () => Promise.resolve(null) },
}));
jest.mock('../../../Guardian/GuardianWarning', () => () => null);
jest.mock('../../../VisualEvidence', () => () => <div />);
jest.mock('../../../common', () => ({ CodeExportPanel: () => <div /> }));
jest.mock('../../../statistical-debugger', () => ({ DebuggerPanel: () => <div /> }));
jest.mock('../../../../context/SettingsContext', () => ({
  useSettings: () => ({ expertMode: false, shouldBlockTest: () => false }),
}));

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
const ZERO = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8];
const HIGH = [5.2, 5.6, 5.1, 5.9, 5.4, 5.7];
const LOW = [4.6, 4.9, 4.5, 5.0, 4.8, 4.7];
const NO_DOSE = [9.1, 8.7, 9.4];
const rowsOf = (dose, values) => values.map((response) => ({ dose, response }));
const TWO_DOSES = [...rowsOf(0, ZERO), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
const THREE_DOSES = [...rowsOf(0, ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

let requests;

beforeEach(() => {
  requests = [];
  global.fetch = jest.fn(async (url, init) => {
    requests.push({ url: String(url), body: JSON.parse(init.body) });
    return { ok: false, status: 500, statusText: 'not sent', json: async () => ({ error: 'the request was read by the test and not sent' }) };
  });
});

afterEach(() => {
  delete global.fetch;
});

// Comboboxes in page order: Test Type, Significance Level, Data Column, Group Column.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (rows, testName) => {
  render(<NonParametricTests data={rows} />);
  choose(0, testName);
  choose(2, 'response');
  choose(3, 'dose');
  await settle();
};

const last = (part) => {
  const found = requests.filter((request) => request.url.includes(part));
  expect(found.length).toBeGreaterThan(0);
  return found[found.length - 1].body;
};
const saidOfRows = () => (screen.queryByTestId('rows-left-out') ? screen.getByTestId('rows-left-out').textContent : null);

test('the Mann-Whitney test: the group coded 0 is sent as it is, and the rows without a dose are sent nowhere', async () => {
  await open(TWO_DOSES, 'Mann-Whitney U Test (2 independent groups)');
  const body = last('mann-whitney');
  expect(body.group1).toEqual(ZERO);
  expect(body.group2).toEqual(HIGH);
  expect(saidOfRows()).toBe('3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty.');
});

test('the Kruskal-Wallis test: the three groups of the file, the first of them named "0"', async () => {
  await open(THREE_DOSES, 'Kruskal-Wallis H Test (3+ independent groups)');
  const body = last('kruskal');
  expect(body.group_names).toEqual(['0', 'low', 'high']);
  expect(body.groups).toEqual([ZERO, LOW, HIGH]);
  expect(screen.getByText(/Found/).textContent).toContain('0, low, high');
  expect(saidOfRows()).toBe('3 of 21 rows take no part in this analysis: their cell in the column "dose" is empty.');
});

test('with the dose written "none" in the place of 0, the rows without a dose are no fourth group', async () => {
  const rows = [...rowsOf('none', ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
  await open(rows, 'Kruskal-Wallis H Test (3+ independent groups)');
  const body = last('kruskal');
  expect(body.group_names).toEqual(['none', 'low', 'high']);
  expect(body.groups).toEqual([ZERO, LOW, HIGH]);
});

test('with the dose written "none", the Mann-Whitney test finds two groups and runs', async () => {
  const rows = [...rowsOf('none', ZERO), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
  await open(rows, 'Mann-Whitney U Test (2 independent groups)');
  const body = last('mann-whitney');
  expect([body.group1, body.group2]).toEqual([ZERO, HIGH]);
  expect(screen.queryByText(/Found 3 groups/)).toBeNull();
});

test('a file in which every row has a group says nothing of rows left out', async () => {
  await open([...rowsOf(0, ZERO), ...rowsOf('high', HIGH)], 'Mann-Whitney U Test (2 independent groups)');
  expect(last('mann-whitney').group1).toEqual(ZERO);
  expect(saidOfRows()).toBeNull();
});

test('choosing a test that uses no group column takes the sentence away with the group column', async () => {
  await open(TWO_DOSES, 'Mann-Whitney U Test (2 independent groups)');
  expect(saidOfRows()).toBe('3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty.');
  // choosing another test clears the group column, and the signed-rank test has none
  choose(0, 'Wilcoxon Signed-Rank Test (paired samples)');
  await settle();
  expect(saidOfRows()).toBeNull();
});
