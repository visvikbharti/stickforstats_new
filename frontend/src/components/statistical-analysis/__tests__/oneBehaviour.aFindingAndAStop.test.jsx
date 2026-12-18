/**
 * One behaviour, on every page that computes a test and asks Guardian about it.
 *
 * A finding of a check stops nothing: the result is shown, and the finding stands beside it, critical or not. Only an
 * answer that says that the test does not run takes the result away, and the page then gives the answer's own reason.
 * There was a switch in the navigation, "Expert Mode", that let a held-back result through. It is gone, and a browser
 * that still holds the old setting gets the same pages as any other.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ParametricTests from '../statistical-tests/ParametricTests';
import NonParametricTests from '../statistical-tests/NonParametricTests';
import CorrelationTests from '../statistical-tests/CorrelationTests';
import CategoricalTests from '../statistical-tests/CategoricalTests';
import RepeatedMeasuresANOVA from '../advanced-stats/RepeatedMeasuresANOVA';
import LinearRegressionML from '../machine-learning/LinearRegressionML';
import RegressionCalculator from '../../statistical/RegressionCalculator';
import AdvancedStatisticalTests from '../../statistics/AdvancedStatisticalTests';
import { SettingsProvider, useSettings } from '../../../context/SettingsContext';

jest.setTimeout(10 * 60 * 1000);
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});
jest.mock('../../Guardian/TransformationWizard', () => () => null);
jest.mock('../../VisualEvidence', () => () => <div />);
jest.mock('../../common', () => ({ CodeExportPanel: () => <div /> }));
jest.mock('../../statistical-debugger', () => ({ DebuggerPanel: () => <div /> }));
// The calculator hands its data to this service. The test reads what was handed over; it draws no answer of the fit.
jest.mock('../../../services/RegressionAnalysisService', () => ({
  RegressionAnalysisService: class {
    performLinearRegression(request) { global.handedToTheFit.push(request); return Promise.reject(new Error('Handed to the fit')); }
  },
}));
jest.mock('jspdf', () => class {});
jest.mock('jspdf-autotable', () => ({}));
jest.mock('file-saver', () => ({ saveAs: () => {} }));

const FINDING = 'Normality rejected in group 1 (W = 0.6975, p = 0.0021).';
const SAYS_OF_A_FINDING = 'The test runs. One critical finding is reported with its result.';
const REASON = 'This test does not run: 12 observations come from 6 units.';
const WITH_A_CRITICAL_FINDING = {
  status: 'caveats', can_proceed: true, confidence_score: 0.444, alternative_tests: [],
  violations: [{ assumption: 'normality', test_name: 'Shapiro-Wilk', severity: 'critical', p_value: 0.0021, statistic: 0.6975, message: FINDING, recommendation: '' }],
  guardian_status: { level: 'error', message: SAYS_OF_A_FINDING },
};
const STOPPED = {
  status: 'blocked', can_proceed: false, confidence_score: null, alternative_tests: [], violations: [],
  guardian_status: { level: 'error', message: REASON },
};

const ANSWERS_OF_THE_ROUTES = [
  ['/correlation/', { high_precision_result: { correlation_coefficient: '0.9', p_value: '0.002', sample_size: 6 } }],
  ['/mann-whitney/', { success: true, results: { test_name: 'Mann-Whitney U Test', u_statistic: '0', test_statistic: '0', p_value: '0.0022', method: 'exact' } }],
  ['/ttest/', { high_precision_result: { t_statistic: '-8.1', p_value: '0.00001', degrees_of_freedom: '10', mean1: '4.08', mean2: '5.48', mean_difference: '-1.4' } }],
  ['/chi-square', (sent) => ({
    success: true,
    results: {
      test_statistic: '2.5063', p_value: '0.1134', degrees_of_freedom: 1, cramers_v: '0.25', phi_coefficient: '0.25',
      expected_frequencies: sent.contingency_table.map((row) => row.map(() => 10)), standardized_residuals: sent.contingency_table.map((row) => row.map(() => 0.5)),
      assumptions_met: { expected_frequencies_ge_5: true }, recommendations: [], interpretation: 'stub',
    },
  })],
];

let answer;

beforeEach(() => {
  localStorage.clear();
  global.handedToTheFit = [];
  global.fetch = jest.fn(async (url, init) => {
    const sent = init && init.body ? JSON.parse(init.body) : {};
    const json = (body) => ({ ok: true, status: 200, statusText: 'OK', json: async () => body });
    if (String(url).endsWith('/guardian/check/')) return json({ ...answer, test_type: sent.test_type });
    const found = ANSWERS_OF_THE_ROUTES.find(([part]) => String(url).includes(part));
    if (found) return json(typeof found[1] === 'function' ? found[1](sent) : found[1]);
    return { ok: false, status: 503, statusText: 'not here', json: async () => ({ error: 'not answered by this test' }) };
  });
  jest.spyOn(console, 'error').mockImplementation(() => {});
  jest.spyOn(console, 'warn').mockImplementation(() => {});
});

afterEach(() => {
  jest.restoreAllMocks();
  delete global.fetch;
  delete global.handedToTheFit;
});

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};
// A list of which several can be chosen stays open until it is closed.
const close = async () => {
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('listbox')).toBeNull());
};
const press = async (name) => { fireEvent.click(screen.getByRole('button', { name })); await settle(); };

const A = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8];
const B = [5.2, 5.6, 5.1, 5.9, 5.4, 5.7];
const C = [4.6, 4.9, 4.5, 5.0, 4.8, 4.7];
const groups = [...A.map((measurement) => ({ group: 'low', measurement })), ...B.map((measurement) => ({ group: 'high', measurement }))];
const wide = A.map((before, index) => ({ before, after: B[index], later: C[index] }));
const table = [['drug', 'better', 12], ['drug', 'same', 8], ['placebo', 'better', 7], ['placebo', 'same', 13]]
  .flatMap(([treatment, outcome, n]) => Array.from({ length: n }, () => ({ treatment, outcome })));
const long = Array.from({ length: 30 }, (_, i) => ({ dose: i + 1, response: 2 * i + (i % 3) }));

// Every page that computes a test and reads `can_proceed`: how it is brought to its result, what shows that the result is
// there, and, for a page that computes at the press of a button, the button.
const PAGES = [
  { name: 'the parametric tests of the hub', Page: () => <ParametricTests data={groups} />, result: "Student's t-test (equal variances) Results",
    go: async () => { choose(0, "Student's t-test (equal variances)"); choose(2, 'measurement'); choose(3, 'group'); } },
  { name: 'the rank tests of the hub', Page: () => <NonParametricTests data={groups} />, result: 'Mann-Whitney U Test',
    go: async () => { choose(0, 'Mann-Whitney U Test (2 independent groups)'); choose(2, 'measurement'); choose(3, 'group'); } },
  { name: 'the correlation of the hub', Page: () => <CorrelationTests data={A.map((x, i) => ({ x, y: B[i] }))} />, result: '0.9000',
    go: async () => { choose(2, 'x'); choose(3, 'y'); } },
  { name: 'the table of counts of the hub', Page: () => <CategoricalTests data={table} />, result: '2.5063',
    go: async () => { choose(0, 'treatment'); choose(1, 'outcome'); } },
  { name: 'the repeated-measures ANOVA of the hub', Page: () => <RepeatedMeasuresANOVA data={wide} />, result: /F-statistic|F\(/, button: 'Run Analysis',
    go: async () => {
      fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
      ['before', 'after', 'later'].forEach((name) => fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name })));
      await close();
    } },
  { name: 'the linear regression of the hub', Page: () => <LinearRegressionML data={long} />, result: 'Training Set Performance', button: 'Train Model',
    go: async () => {
      choose(0, 'response');
      await waitFor(() => expect(screen.queryByRole('listbox')).toBeNull());
      choose(1, 'dose');
      await close();
    } },
  { name: 'the regression calculator', Page: () => <RegressionCalculator />, result: 'Handed to the fit', button: 'Perform Regression',
    stoppedButton: 'This regression does not run',
    go: async () => {
      fireEvent.change(screen.getByLabelText(/Enter Data/), { target: { value: long.slice(0, 12).map((row) => `${row.response + 1}, ${row.dose}`).join('\n') } });
      fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
    } },
  { name: 'the advanced tests', Page: () => <AdvancedStatisticalTests />, result: "Welch's t-test: results", button: 'Perform Test', stoppedButton: 'This test does not run',
    go: async () => {} },
];

const open = async ({ Page, go }, saved) => {
  if (saved) localStorage.setItem('stickforstats_settings', JSON.stringify(saved));
  render(<MemoryRouter><SettingsProvider><Page /></SettingsProvider></MemoryRouter>);
  await go();
  await settle();
};

describe.each(PAGES)('$name', (page) => {
  test('a critical finding stands beside the result', async () => {
    answer = WITH_A_CRITICAL_FINDING;
    await open(page);
    expect(await screen.findByText(SAYS_OF_A_FINDING)).toBeInTheDocument();
    expect(screen.getByText(FINDING, { exact: false })).toBeInTheDocument();
    if (page.button) await press(page.button);
    expect(screen.getAllByText(page.result).length).toBeGreaterThan(0);
    expect(screen.queryByTestId('the-test-does-not-run')).not.toBeInTheDocument();
  });

  // the old setting of a browser changes neither the finding nor the stop
  test.each([['a browser without settings', null], ['a browser that still holds the old mode', { expertMode: true }]])(
    'a test that does not run: the reason, and no result (%s)', async (_, saved) => {
      answer = STOPPED;
      await open(page, saved);
      expect(await screen.findByTestId('the-test-does-not-run')).toHaveTextContent(REASON);
      const button = page.button && screen.getByRole('button', { name: page.stoppedButton || page.button });
      expect(button ? button.disabled : screen.queryAllByText(page.result).length === 0).toBe(true);
    });
});

describe('the settings of a browser', () => {
  const Show = () => {
    const context = useSettings();
    return <pre data-testid="settings">{JSON.stringify([Object.keys(context).sort(), context.settings])}</pre>;
  };

  test('a saved mode is dropped, and the other settings are kept', async () => {
    localStorage.setItem('stickforstats_settings', JSON.stringify({ expertMode: true, showEquations: false }));
    render(<SettingsProvider><Show /></SettingsProvider>);
    const [offered, settings] = JSON.parse(screen.getByTestId('settings').textContent);
    expect(settings).toEqual({ showAdvancedOptions: false, showEquations: false, autoRunGuardian: true, showEducationalContent: true });
    expect(offered.filter((name) => /expert|block/i.test(name))).toEqual([]);
    expect(JSON.parse(localStorage.getItem('stickforstats_settings'))).toEqual(settings);
  });
});
