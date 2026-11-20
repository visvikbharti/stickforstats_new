/**
 * The Parametric tab of the hub, a group coded 0, and rows without a group.
 *
 * The tab formed its groups with `String(row[groupColumn] || 'Unknown')`. The upload gives a cell
 * "0" as the number 0 and an empty cell as an empty text, and both failed that test: a group
 * coded 0 was named "Unknown", and the rows whose group cell is empty were counted with it.
 *
 * 0 is a value like any other. A row whose cell in the group column is empty takes no part: no
 * group is made for it, it joins no other, and the tab says how many rows were left out.
 *
 * This file hands the tab rows as the upload makes them, chooses the columns, and reads what the
 * tab asks the server to test.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ParametricTests from '../ParametricTests';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

const mockAsked = [];
const mockNotSent = (test) => (...args) => {
  mockAsked.push({ test, args });
  return Promise.reject(new Error('the request was read by the test and not sent'));
};

jest.mock('../../utils/hubTestService', () => ({
  // Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
  runTTest: (...args) => mockNotSent('t-test')(...args),
  runOneWayAnova: (...args) => mockNotSent('anova')(...args),
}));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub,
    Legend: Stub, ResponsiveContainer: Stub, ErrorBar: Stub, ReferenceLine: Stub,
  };
});
const mockChecked = [];
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: {
    checkAssumptions: (...args) => {
      mockChecked.push(args);
      return Promise.resolve(null);
    },
  },
}));
jest.mock('../../../Guardian/GuardianWarning', () => () => null);
jest.mock('../../../Guardian/TransformationWizard', () => () => null);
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
const THREE_LEFT_OUT = '3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty.';

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

// Comboboxes in page order: Test Type, Significance Level, Data Column, Group Column.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (rows, testName) => {
  render(
    <MemoryRouter>
      <ParametricTests data={rows} />
    </MemoryRouter>
  );
  choose(0, testName);
  choose(2, 'response');
  choose(3, 'dose');
  await settle();
};
const lastAsked = (test) => {
  const asked = mockAsked.filter((request) => request.test === test);
  expect(asked.length).toBeGreaterThan(0);
  return asked[asked.length - 1].args[0];
};
const saidOfRows = () => (screen.queryByTestId('rows-left-out') ? screen.getByTestId('rows-left-out').textContent : null);

beforeEach(() => {
  mockAsked.length = 0;
  mockChecked.length = 0;
});

test('the independent t-test: the group coded 0 is sent as it is, and the rows without a dose are sent nowhere', async () => {
  await open(TWO_DOSES, 'Independent Samples t-test');
  const { data1, data2 } = lastAsked('t-test');
  expect(data1).toEqual(ZERO);
  expect(data2).toEqual(HIGH);
  expect(saidOfRows()).toBe(THREE_LEFT_OUT);
});

test('the independent t-test: Guardian is asked about the groups "0" and "high"', async () => {
  await open(TWO_DOSES, 'Independent Samples t-test');
  expect(mockChecked.length).toBeGreaterThan(0);
  const groups = mockChecked[mockChecked.length - 1][0];
  expect(Object.keys(groups)).toEqual(['0', 'high']);
  expect(groups['0']).toEqual(ZERO);
  expect(groups.high).toEqual(HIGH);
});

test("Welch's t-test takes the same two groups", async () => {
  await open(TWO_DOSES, "Welch's t-test (unequal variances)");
  const { data1, data2 } = lastAsked('t-test');
  expect([data1, data2]).toEqual([ZERO, HIGH]);
  expect(saidOfRows()).toBe(THREE_LEFT_OUT);
});

test('the one-way ANOVA: three groups, none of them made of rows without a dose', async () => {
  await open(THREE_DOSES, 'One-way ANOVA');
  expect(lastAsked('anova')).toEqual([ZERO, LOW, HIGH]);
  expect(saidOfRows()).toBe('3 of 21 rows take no part in this analysis: their cell in the column "dose" is empty.');
});

test('with the dose written "none" in the place of 0, the same three groups are sent', async () => {
  const rows = [...rowsOf('none', ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
  await open(rows, 'One-way ANOVA');
  expect(lastAsked('anova')).toEqual([ZERO, LOW, HIGH]);
});

test('with the dose written "none", the independent t-test finds two groups and runs', async () => {
  const rows = [...rowsOf('none', ZERO), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
  await open(rows, 'Independent Samples t-test');
  const { data1, data2 } = lastAsked('t-test');
  expect([data1, data2]).toEqual([ZERO, HIGH]);
});

test('a cell of spaces, and a cell that the file leaves out, are empty cells too', async () => {
  const rows = [...rowsOf(0, ZERO), ...rowsOf('high', HIGH), { dose: '   ', response: 9.1 }, { dose: null, response: 8.7 }, { response: 9.4 }];
  await open(rows, 'Independent Samples t-test');
  const { data1, data2 } = lastAsked('t-test');
  expect([data1, data2]).toEqual([ZERO, HIGH]);
  expect(saidOfRows()).toBe(THREE_LEFT_OUT);
});

test('one row left out is said in the singular, and no row left out is not said at all', async () => {
  const { unmount } = render(
    <MemoryRouter>
      <ParametricTests data={[...rowsOf(0, ZERO), ...rowsOf('high', HIGH), ...rowsOf('', [9.1])]} />
    </MemoryRouter>
  );
  choose(0, 'Independent Samples t-test');
  choose(2, 'response');
  choose(3, 'dose');
  await settle();
  expect(saidOfRows()).toBe('1 of 13 rows takes no part in this analysis: its cell in the column "dose" is empty.');
  unmount();
  await open([...rowsOf(0, ZERO), ...rowsOf('high', HIGH)], 'Independent Samples t-test');
  expect(saidOfRows()).toBeNull();
});

test('choosing a test that uses no group column takes the sentence away with the group column', async () => {
  await open(TWO_DOSES, 'Independent Samples t-test');
  expect(saidOfRows()).toBe(THREE_LEFT_OUT);
  // choosing another test clears the group column, and the one-sample test has none
  choose(0, 'One-Sample t-test');
  await settle();
  expect(saidOfRows()).toBeNull();
});
