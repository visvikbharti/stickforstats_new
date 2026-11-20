/**
 * The one-sample t-test of the hub's Parametric tab, and its field for the null value.
 *
 * The field read its text with `parseFloat(...) || 0`: an emptied field became 0, the field showed
 * 0, and the test ran against a null value of 0 that nobody had entered. A minus sign typed first
 * was lost in the same way.
 *
 * The field holds what was typed. An empty field, and a text that is no number, are no null
 * value: the test does not run, and the tab says what it needs.
 *
 * A key is given to the field as the browser gives it to a controlled field: a change event with
 * the field's text and the character added.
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
jest.mock('../../utils/hubTestService', () => ({
  // Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
  runTTest: (request) => {
    mockAsked.push(request);
    return Promise.reject(new Error('the request was read by the test and not sent'));
  },
  runOneWayAnova: () => Promise.reject(new Error('the request was read by the test and not sent')),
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

const VALUES = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8, 4.6, 4.2];
const ROWS = VALUES.map((response, i) => ({ id: `s${i}`, response }));
const NEEDED = 'Enter the population mean to compare against, as a number. The test does not run without it.';

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const open = async () => {
  render(
    <MemoryRouter>
      <ParametricTests data={ROWS} />
    </MemoryRouter>
  );
  // Comboboxes in page order: Test Type, Significance Level, Data Column.
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'One-Sample t-test' }));
  fireEvent.mouseDown(screen.getAllByRole('combobox')[2]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'response' }));
  await settle();
  return screen.getByLabelText('Population Mean (μ₀)');
};
const set = async (field, text) => {
  fireEvent.change(field, { target: { value: text } });
  await settle();
};
const type = async (field, keys) => {
  fireEvent.change(field, { target: { value: '' } });
  keys.split('').forEach((key) => fireEvent.change(field, { target: { value: field.value + key } }));
  await settle();
};
const nullValuesAsked = () => mockAsked.map((request) => request.populationMean);

beforeEach(() => {
  mockAsked.length = 0;
  mockChecked.length = 0;
});

test('the field opens with 0, and the test is asked for against 0', async () => {
  const field = await open();
  expect(field.value).toBe('0');
  expect(mockAsked.length).toBeGreaterThan(0);
  expect(mockAsked[mockAsked.length - 1]).toMatchObject({ testType: 'one-sample', data1: VALUES, populationMean: 0 });
});

test('an emptied field stays empty, and no test is asked for against a 0 that nobody entered', async () => {
  const field = await open();
  await set(field, '5');
  expect(nullValuesAsked()[mockAsked.length - 1]).toBe(5);
  const before = mockAsked.length;
  const checksBefore = mockChecked.length;
  await set(field, '');
  expect(field.value).toBe('');
  expect(mockAsked.length).toBe(before);
  expect(screen.getByText(NEEDED)).toBeInTheDocument();
  // Guardian is not asked about a test without a null value either
  expect(mockChecked.length).toBe(checksBefore);
  await set(field, ' ');
  expect(mockAsked.length).toBe(before);
  expect(mockChecked.length).toBe(checksBefore);
});

test('the keys - 2 . 5 leave -2.5 in the field, and the test is asked for against -2.5', async () => {
  const field = await open();
  await type(field, '-2.5');
  expect(field.value).toBe('-2.5');
  expect(nullValuesAsked()[mockAsked.length - 1]).toBe(-2.5);
  expect(screen.queryByText(NEEDED)).toBeNull();
});

test.each(['abc', '1,5', '4.1.2', '--3', 'NaN'])('"%s" is no null value: the field keeps it and nothing is asked for', async (text) => {
  const field = await open();
  const before = mockAsked.length;
  await set(field, text);
  expect(field.value).toBe(text);
  expect(mockAsked.length).toBe(before);
  expect(screen.getByText(NEEDED)).toBeInTheDocument();
});

test('Guardian is told the null value that was typed', async () => {
  const field = await open();
  await set(field, '4.5');
  expect(mockChecked.length).toBeGreaterThan(0);
  const last = mockChecked[mockChecked.length - 1];
  expect(last[1]).toBe('one_sample_t');
  expect(JSON.stringify(last)).toContain('4.5');
});
