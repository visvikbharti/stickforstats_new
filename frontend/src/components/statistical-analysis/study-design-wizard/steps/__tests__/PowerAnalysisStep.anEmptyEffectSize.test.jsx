/**
 * The power step of the study-design wizard, and its field for the effect size.
 *
 * The field read its text with `parseFloat(...) || 0`: an emptied field became an effect size of
 * 0, the step called it "small", and asked the server for a power curve of an effect of 0.
 *
 * The field holds what was typed. An empty field, a word and a value that is not above 0 are no
 * effect size: the step says so, asks for no curve, and its button is off.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, act } from '@testing-library/react';
import PowerAnalysisStep from '../PowerAnalysisStep';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

const mockCurves = [];
const mockSizes = [];
jest.mock('../../../utils/hubTestService', () => ({
  // Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
  isPowerTestSupported: () => true,
  runPowerCurve: (request) => {
    mockCurves.push(request);
    return Promise.resolve([]);
  },
  runSampleSizeCalculation: (request) => {
    mockSizes.push(request);
    return Promise.reject(new Error('the request was read by the test and not sent'));
  },
}));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: (_target, name) => (name === '__esModule' ? false : Stub) });
});

const DATA = {
  powerAnalysis: { effectSize: 0.5, alpha: 0.05, power: 0.8 },
  testSelection: { selectedTest: 'independent-t' },
  variables: { independentVariables: [{ levels: ['a', 'b'] }], hypothesisType: 'two-tailed' },
  studyType: 'experimental',
};
const NEEDED = 'Enter an effect size above 0. Nothing is calculated without it.';

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const open = async () => {
  render(<PowerAnalysisStep data={DATA} updateData={() => {}} errors={{}} />);
  await settle();
  return screen.getByLabelText("Cohen's d Value");
};
const set = async (field, text) => {
  fireEvent.change(field, { target: { value: text } });
  await settle();
};
const button = () => screen.getByRole('button', { name: /Calculate Required Sample Size/ });

beforeEach(() => {
  mockCurves.length = 0;
  mockSizes.length = 0;
});

test('the field opens with the effect size of the design, and a curve is asked for with it', async () => {
  const field = await open();
  expect(field.value).toBe('0.5');
  expect(mockCurves[mockCurves.length - 1].effectSize).toBe(0.5);
  expect(button()).toBeEnabled();
  expect(screen.queryByText(NEEDED)).toBeNull();
});

test('an emptied field stays empty: no curve is asked for an effect of 0, and the button is off', async () => {
  const field = await open();
  const before = mockCurves.length;
  await set(field, '');
  expect(field.value).toBe('');
  expect(mockCurves.length).toBe(before);
  expect(mockCurves.every((request) => request.effectSize > 0)).toBe(true);
  expect(button()).toBeDisabled();
  expect(screen.getByText(NEEDED)).toBeInTheDocument();
  // the step does not call an effect of nothing "small"
  expect(screen.queryByText(/is considered/)).toBeNull();
});

test.each(['0', '-0.3', 'abc', '0,5'])('"%s" is no effect size either', async (text) => {
  const field = await open();
  const before = mockCurves.length;
  await set(field, text);
  expect(field.value).toBe(text);
  expect(mockCurves.length).toBe(before);
  expect(button()).toBeDisabled();
  expect(screen.getByText(NEEDED)).toBeInTheDocument();
});

test('the keys 0 . 3 5 leave 0.35 in the field, and the curve and the sample size are asked for with 0.35', async () => {
  const field = await open();
  await set(field, '');
  for (const key of ['0', '.', '3', '5']) {
    // eslint-disable-next-line no-await-in-loop
    await set(field, field.value + key);
  }
  expect(field.value).toBe('0.35');
  expect(mockCurves[mockCurves.length - 1].effectSize).toBe(0.35);
  expect(screen.getByText(/Your effect size \(0\.35\) is considered/)).toBeInTheDocument();
  fireEvent.click(button());
  await settle();
  expect(mockSizes).toHaveLength(1);
  expect(mockSizes[0].effectSize).toBe(0.35);
});

test('a preset puts its value into the field', async () => {
  const field = await open();
  await set(field, '');
  fireEvent.click(screen.getByText('Large (0.8)'));
  await settle();
  expect(field.value).toBe('0.8');
  expect(mockCurves[mockCurves.length - 1].effectSize).toBe(0.8);
  expect(button()).toBeEnabled();
});
