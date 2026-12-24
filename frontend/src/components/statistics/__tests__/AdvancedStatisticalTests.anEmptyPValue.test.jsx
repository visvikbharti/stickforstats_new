/**
 * The Multiple Testing tab of /statistics, and a field of a p-value that is emptied.
 *
 * Each field read its text with `parseFloat(...) || 0`: an emptied field became 0, the field
 * showed 0, and "Apply Correction" counted it as a p-value of 0, which every method rejects.
 *
 * A field holds what was typed. A field that holds no p-value stops the correction: the page
 * names the test, says what a p-value is, and applies nothing. The table of results shows the
 * tests that were corrected, not the fields as they stand later.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import AdvancedStatisticalTests from '../AdvancedStatisticalTests';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: (_target, name) => (name === '__esModule' ? false : Stub) });
});
jest.mock('../../statistical-analysis/utils/hubTestService', () => ({
  // Plain functions that never answer: the power tab is not under test.
  runPowerCalculation: () => new Promise(() => {}),
  runSampleSizeCalculation: () => new Promise(() => {}),
  runPowerCurve: () => new Promise(() => {}),
}));
jest.mock('../../../services/GuardianService', () => ({
  __esModule: true,
  default: new Proxy({}, { get: () => () => Promise.resolve(null) }),
}));
jest.mock('../../Guardian/GuardianWarning', () => () => null);

const open = () => {
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  fireEvent.click(screen.getByRole('tab', { name: 'Multiple Testing' }));
};
const field = (name) => screen.getByLabelText(name);
const apply = () => fireEvent.click(screen.getByRole('button', { name: 'Apply Correction' }));
// the table of results: test, original p, adjusted p, reject
const results = () =>
  screen
    .queryAllByRole('row')
    .map((row) => within(row).queryAllByRole('cell').map((cell) => cell.textContent))
    .filter((cells) => cells.length === 4);
const refused = () => (screen.queryByTestId('correction-refused') ? screen.getByTestId('correction-refused').textContent : null);

test('the five p-values of the page are corrected as they stand', () => {
  open();
  expect(['Test 1', 'Test 2', 'Test 3', 'Test 4', 'Test 5'].map((name) => field(name).value)).toEqual(['0.012', '0.045', '0.089', '0.003', '0.023']);
  apply();
  // Bonferroni with five tests: each p-value times five, at most 1
  expect(results()).toEqual([
    ['Test 1', '0.0120', '0.0600', 'No'],
    ['Test 2', '0.0450', '0.2250', 'No'],
    ['Test 3', '0.0890', '0.4450', 'No'],
    ['Test 4', '0.0030', '0.0150', 'Yes'],
    ['Test 5', '0.0230', '0.1150', 'No'],
  ]);
  expect(refused()).toBeNull();
});

test('an emptied field stays empty, is not corrected as a p-value of 0, and stops the correction', () => {
  open();
  fireEvent.change(field('Test 3'), { target: { value: '' } });
  expect(field('Test 3').value).toBe('');
  apply();
  expect(refused()).toBe('"Test 3" holds no p-value. A p-value is above 0 and at most 1. No correction was applied.');
  expect(results()).toEqual([]);
});

test.each([['0'], ['1.2'], ['-0.01'], ['abc'], ['0,04']])('"%s" is no p-value either', (text) => {
  open();
  fireEvent.change(field('Test 2'), { target: { value: text } });
  expect(field('Test 2').value).toBe(text);
  apply();
  expect(refused()).toBe('"Test 2" holds no p-value. A p-value is above 0 and at most 1. No correction was applied.');
  expect(results()).toEqual([]);
});

test('several fields without a p-value are all named, and an earlier result goes', () => {
  open();
  apply();
  expect(results()).toHaveLength(5);
  fireEvent.change(field('Test 1'), { target: { value: '' } });
  fireEvent.change(field('Test 4'), { target: { value: 'n/a' } });
  fireEvent.change(field('Test 5'), { target: { value: ' ' } });
  apply();
  expect(refused()).toBe('"Test 1", "Test 4" and "Test 5" hold no p-value. A p-value is above 0 and at most 1. No correction was applied.');
  expect(results()).toEqual([]);
});

test('a corrected field is taken, and the sentence goes', () => {
  open();
  fireEvent.change(field('Test 3'), { target: { value: '' } });
  apply();
  expect(refused()).not.toBeNull();
  ['0', '.', '0', '0', '4'].forEach((key) => fireEvent.change(field('Test 3'), { target: { value: field('Test 3').value + key } }));
  expect(field('Test 3').value).toBe('0.004');
  apply();
  expect(refused()).toBeNull();
  expect(results()[2]).toEqual(['Test 3', '0.0040', '0.0200', 'Yes']);
});

test('the table shows the tests that were corrected, also after a field changes', () => {
  open();
  apply();
  const before = results();
  fireEvent.change(field('Test 4'), { target: { value: '0.9' } });
  expect(results()).toEqual(before);
});
