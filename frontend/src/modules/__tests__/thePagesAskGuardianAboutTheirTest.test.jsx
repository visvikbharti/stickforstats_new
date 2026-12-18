/**
 * A page that shows the result of a test from a route which does not ask Guardian itself asks Guardian in a request of
 * its own: about the test that the route computes, by its name, on the columns it is computed on. And it shows no result
 * of a test that does not run.
 *
 * Four of these pages asked nothing. Two of them had a Guardian panel and a badge that the answers of their routes
 * could never fill, beside checks of their own with a recommendation made in the browser; the t-test page offered one
 * rank test for every finding, from a table of its own.
 *
 * What is sent and asked stands in fixtures/theRequestsOfThePages.json, which a test of the backend puts to the server:
 * there the route and Guardian speak of the same test, case by case.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import fixture from '../../components/Guardian/__tests__/fixtures/theRequestsOfThePages.json';
import answersOfGuardian from '../../components/Guardian/__tests__/fixtures/guardianExport.json';
import guardianService from '../../services/GuardianService';
import TTestCompleteModule from '../TTestCompleteModule';
import TTestRealBackend, { guardianRequestOfThePage as askedByTheSecondTTestPage } from '../TTestRealBackend';
import ANOVACompleteModule from '../ANOVACompleteModule';
import ANOVARealBackend from '../ANOVARealBackend';
import CorrelationRegressionModuleReal from '../CorrelationRegressionModuleReal';
import EnhancedStatisticalAnalysis, { guardianRequestOfThePage as askedByTheEnhancedPage } from '../../pages/EnhancedStatisticalAnalysis';
import { guardianRequestForTTest } from '../ttestGuardianRequest';

jest.setTimeout(10 * 60 * 1000);

// Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
let mockPost;
jest.mock('axios', () => {
  const client = { post: (...args) => mockPost(...args), get: () => Promise.resolve({ data: {} }),
    interceptors: { request: { use: () => {} }, response: { use: () => {} } } };
  return { __esModule: true, default: { ...client, create: () => client } };
});
jest.mock('../../services/GuardianService', () => ({ __esModule: true, default: { checkAssumptions: jest.fn(), requestFor: jest.fn() } }));
jest.mock('../../components/Guardian/TransformationWizard', () => () => null);
jest.mock('../../components/common/ProfessionalContainer', () => ({ children }) => <div>{children}</div>);
jest.mock('notistack', () => ({ useSnackbar: () => ({ enqueueSnackbar: () => {} }) }));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});
jest.mock('../../components/statistical', () => ({
  DataInput: ({ onDataSubmit }) => <button type="button" onClick={() => onDataSubmit(global.mockColumns)}>submit the groups</button>,
  NumericTableInput: ({ onData }) => (
    <button type="button" onClick={() => onData({ n: global.mockColumns[0].length, columns: global.mockColumns.map((values, i) => ({ name: 'abc'[i], values })) })}>
      load the table
    </button>
  ),
  FactorialDataInput: () => null,
  ResultDisplay: () => <div data-testid="a-result" />,
  InterpretationPanel: () => null,
  DistributionPlot: () => null,
  TheoryCard: () => null,
  SimulationControl: () => null,
}));

const [A, B, C] = fixture.cases.find((c) => c.page === '/modules/anova').asked.data;
const caseOf = (page, analysis) => fixture.cases.find((c) => c.page === page && c.analysis === analysis);
const RUNS = answersOfGuardian.cases.find((c) => c.label === 'nothing is declared').check;
const STOPS = answersOfGuardian.cases.find((c) => c.label === 'the request is stopped').check;
const asked = () => guardianService.checkAssumptions.mock.calls.map(([data, testType, alpha, options]) => ({ data, testType, alpha, options }));

let sent;
beforeEach(() => {
  global.mockColumns = [A, B, C];
  sent = [];
  guardianService.checkAssumptions.mockResolvedValue(RUNS);
  mockPost = (url, body) => {
    sent.push({ url, body });
    return Promise.resolve({ data: ROUTES(url, body) });
  };
});

// The parts of the routes' answers that these pages read.
const ROUTES = (url, body) => {
  if (url.includes('/stats/ttest/')) {
    return { test_name: "Welch's t-test", high_precision_result: { t_statistic: '-4.21', p_value: '0.00123', df: '13.9', alternative: 'two-sided' } };
  }
  if (url.includes('/stats/anova/')) {
    return { test_name: "Welch's ANOVA", anova_type: body.anova_type, high_precision_result: { f_statistic: '27.6', p_value: '0.0011', df_between: 2, df_within: 5.8, ss_between: '1', ss_within: '1', ms_between: '1', ms_within: '1' } };
  }
  if (url.includes('/stats/correlation/')) {
    return { high_precision_result: { correlation_coefficient: '0.51', p_value: '0.19', confidence_interval_lower: '-0.3', confidence_interval_upper: '0.9', sample_size: '8', df: 6 } };
  }
  return { coefficients: { X1: '0.5' }, intercept: '4.2', metrics: { r_squared: '0.2' }, statistics: {}, p_values: { X1: '0.2' }, standard_errors: { X1: '0.4' }, warnings: [],
    ...(body.type === 'ridge' ? { guardian: { assessed: false, status: 'not assessed by Guardian' } } : {}) };
};

const inARouter = (page) => render(<MemoryRouter>{page}</MemoryRouter>);
const type = (label, values) => fireEvent.change(screen.getByLabelText(label), { target: { value: values.join(', ') } });
const choose = (index, name) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name }));
};
const press = (name) => fireEvent.click(screen.getByRole('button', { name }));

describe('what each page asks is the fixture', () => {
  test.each([
    ['two samples, equal variances assumed', ['two-sample', true, A, B]],
    ['two samples, equal variances not assumed', ['two-sample', false, A, B]],
    ['paired', ['paired', true, A, B]],
    ['one sample', ['one-sample', true, A, null, 5]],
  ])('/modules/t-test, %s', (analysis, given) => {
    const { alpha, ...request } = caseOf('/modules/t-test', analysis).asked;
    expect(guardianRequestForTTest(...given)).toEqual(request);
  });

  test.each(['two_sample', 'paired'])('/modules/t-test-real, %s', (analysis) => {
    expect(askedByTheSecondTTestPage(analysis, A, B)).toEqual(caseOf('/modules/t-test-real', analysis).asked);
  });

  test('/modules/t-test-real, one sample: it is compared with 0, because the page sends no other value', () => {
    expect(askedByTheSecondTTestPage('one_sample', A, null)).toEqual({ data: A, testType: 'one_sample_t', alpha: 0.05, options: { mu0: 0 } });
  });

  test.each(['ttest', 'correlation', 'regression'])('/enhanced-analysis, %s', (analysis) => {
    const { options, ...request } = caseOf('/enhanced-analysis', analysis).asked;
    expect(askedByTheEnhancedPage(analysis, A, B)).toEqual(Object.keys(options).length ? { ...request, options } : request);
  });

  test('/enhanced-analysis, a regression: the outcome is the first column, as the server reads the columns', () => {
    const { data } = askedByTheEnhancedPage('regression', A, B);
    expect(Object.entries(data)).toEqual([['Y', B], ['X', A]]);
  });

  test('/enhanced-analysis asks nothing about descriptive statistics', () => {
    expect(askedByTheEnhancedPage('descriptive', A, null)).toBeNull();
  });
});

/** Runs the page, and holds: what was sent to the route, what was asked, the panel, and that a stop leaves no result. */
const aPage = (name, { open, given, result, stopped = result }) => {
  describe(name, () => {
    test('sends the request of the fixture to the route, asks Guardian about the same test, and shows the answer with the result', async () => {
      await open();
      expect(await screen.findByTestId('guardian-status')).toHaveTextContent('unverified');
      expect(await result()).toBeInTheDocument();
      const { route, body, asked: expected } = given();
      const call = sent.find((each) => each.url.endsWith(route.replace('/api', '')));
      expect(call.body).toEqual(expect.objectContaining(body));
      expect(asked()).toEqual([expected]);
      expect(screen.queryByTestId('the-test-does-not-run')).toBeNull();
    });

    test('shows no result of a test that does not run, and the reason of the answer', async () => {
      guardianService.checkAssumptions.mockResolvedValue(STOPS);
      await open();
      expect(await screen.findByTestId('the-test-does-not-run')).toHaveTextContent(STOPS.guardian_status.message);
      await waitFor(() => expect(sent.length).toBeGreaterThan(0));
      await expect(stopped({ timeout: 300 })).rejects.toThrow();
    });
  });
};

aPage('/modules/t-test', {
  open: async () => {
    inARouter(<TTestCompleteModule />);
    fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
    type(/Sample 1 \(Control/, A);
    type(/Sample 2 \(Treatment/, B);
    // the page opens with the switch off, and Welch's t-test would run: here Student's t-test is asked for by its switch
    fireEvent.click(screen.getByRole('checkbox', { name: 'Assume equal variances' }));
    press(/Perform Analysis/);
  },
  given: () => caseOf('/modules/t-test', 'two samples, equal variances assumed'),
  result: (options) => screen.findByText('T-Statistic', {}, options),
});

aPage('/modules/t-test-real', {
  open: async () => {
    inARouter(<TTestRealBackend />);
    type(/Sample 1/, A);
    type(/Sample 2/, B);
    press(/Calculate \(Real Backend\)/);
  },
  given: () => caseOf('/modules/t-test-real', 'two_sample'),
  result: (options) => screen.findByTestId('test-that-ran', {}, options),
});

aPage('/modules/anova', {
  open: async () => {
    inARouter(<ANOVACompleteModule />);
    fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
    press('submit the groups');
  },
  given: () => caseOf('/modules/anova', 'one_way'),
  result: (options) => screen.findByTestId('test-that-ran', {}, options),
});

aPage('/modules/correlation-regression, a correlation', {
  open: async () => {
    inARouter(<CorrelationRegressionModuleReal />);
    press('load the table');
    choose(0, 'a');
    choose(1, 'b');
    press(/Calculate correlation/);
  },
  given: () => caseOf('/modules/correlation-regression', 'pearson'),
  result: (options) => screen.findByText('0.510000', {}, options),
});

aPage('/modules/correlation-regression, a regression', {
  open: async () => {
    inARouter(<CorrelationRegressionModuleReal />);
    press('load the table');
    fireEvent.click(screen.getByRole('tab', { name: 'Regression' }));
    choose(1, 'b');
    choose(2, 'a');
    press(/Fit model/);
  },
  given: () => caseOf('/modules/correlation-regression', 'simple_linear'),
  result: (options) => screen.findByText('Coefficient', {}, options),
});

aPage('/enhanced-analysis', {
  open: async () => {
    inARouter(<EnhancedStatisticalAnalysis />);
    choose(0, /T-Test/);
    type(/Dataset 1/, A);
    type(/Dataset 2/, B);
    press(/Perform Analysis/);
  },
  given: () => caseOf('/enhanced-analysis', 'ttest'),
  result: (options) => screen.findByText('Statistical Significance', {}, options),
});

test('/modules/anova-real asks about the ANOVA of Welch, which its route computes for a one-way request', async () => {
  inARouter(<ANOVARealBackend />);
  [A, B, C].forEach((values, i) => type(`Group ${i + 1}`, values));
  press(/Run ANOVA/);
  expect(await screen.findByTestId('guardian-status')).toHaveTextContent('unverified');
  expect(asked()).toEqual([{ data: [A, B, C], testType: 'welch_anova', alpha: 0.05, options: { design: 'between' } }]);
  expect(await screen.findByText(/ANOVA Results/)).toBeInTheDocument();
  // the page's own checks, and the recommendation that it made from them, are gone
  expect(screen.queryByText(/Recommendation:/)).toBeNull();
  expect(screen.queryByText(/Assumption Checks/)).toBeNull();
});

test('/modules/anova, repeated measures: Guardian is asked about the repeated-measures ANOVA', async () => {
  inARouter(<ANOVACompleteModule />);
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  press('Repeated Measures');
  press('submit the groups');
  await screen.findByTestId('guardian-status');
  expect(asked()).toEqual([caseOf('/modules/anova', 'repeated_measures').asked]);
});

test('/modules/correlation-regression, several predictors: the response first, and the predictors after it', async () => {
  inARouter(<CorrelationRegressionModuleReal />);
  press('load the table');
  fireEvent.click(screen.getByRole('tab', { name: 'Regression' }));
  choose(0, 'Multiple linear');
  choose(1, 'b');
  fireEvent.mouseDown(screen.getAllByRole('combobox')[2]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'a' }));
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'c' }));
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' });
  fireEvent.click(await screen.findByText('Fit model'));
  await screen.findByTestId('guardian-status');
  expect(asked()[0]).toEqual({ ...caseOf('/modules/correlation-regression', 'multiple_linear').asked });
});

test('/modules/correlation-regression, a fit that is no procedure of Guardian: nothing is asked, and the page says what the server says', async () => {
  inARouter(<CorrelationRegressionModuleReal />);
  press('load the table');
  fireEvent.click(screen.getByRole('tab', { name: 'Regression' }));
  choose(0, 'Ridge (L2)');
  choose(1, 'b');
  fireEvent.mouseDown(screen.getAllByRole('combobox')[2]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'a' }));
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' });
  fireEvent.click(await screen.findByText('Fit model'));
  expect(await screen.findByTestId('not-assessed-by-guardian')).toHaveTextContent('The fit "Ridge (L2)" is not one of the procedures');
  expect(guardianService.checkAssumptions).not.toHaveBeenCalled();
  expect(screen.getByText('Coefficient')).toBeInTheDocument();
});

test('/modules/correlation-regression: Spearman\'s coefficient is named beside the finding, and nothing there computes it', async () => {
  guardianService.checkAssumptions.mockResolvedValueOnce({ ...RUNS, procedure: 'pearson', status: 'caveats', alternative_tests: ['spearman'],
    recommendations: [{ test: 'spearman', because: 'The relationship is not a straight line.' }], test_labels: { pearson: 'Pearson correlation', spearman: 'Spearman rank correlation' } });
  inARouter(<CorrelationRegressionModuleReal />);
  press('load the table');
  choose(0, 'a');
  choose(1, 'b');
  press(/Calculate correlation/);
  expect(await screen.findByTestId('named-spearman')).toHaveTextContent('Spearman rank correlation. The relationship is not a straight line.');
  expect(screen.getByTestId('choosing-after-the-check')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Run Spearman rank correlation' })).toBeNull();
  await waitFor(() => expect(sent.filter((each) => each.url.includes('correlation')).map((each) => each.body.method)).toEqual(['pearson']));
  expect(asked()).toHaveLength(1);
});

test('/modules/t-test: Welch\'s t-test is named beside the finding on Student\'s test, and nothing there runs it', async () => {
  const critical = answersOfGuardian.cases.find((c) => c.label === 'a critical finding, and the test runs').check;
  guardianService.checkAssumptions.mockResolvedValueOnce(critical);
  inARouter(<TTestCompleteModule />);
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  type(/Sample 1 \(Control/, A);
  type(/Sample 2 \(Treatment/, B);
  // Student's t-test is asked for by its switch, which is off when the page opens
  expect(screen.getByRole('checkbox', { name: 'Assume equal variances' })).not.toBeChecked();
  fireEvent.click(screen.getByRole('checkbox', { name: 'Assume equal variances' }));
  press(/Perform Analysis/);
  // the finding is critical, and the result stands all the same
  expect(await screen.findByText('T-Statistic')).toBeInTheDocument();
  expect(await screen.findByTestId('named-welch_t_test')).toBeInTheDocument();
  expect(screen.getByTestId('choosing-after-the-check')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: "Run Welch's t-test" })).toBeNull();
  // Student's test is what was asked for and what ran; the switch is the way to Welch's test
  expect(sent.map((each) => each.body.equal_variance)).toEqual([true]);
  expect(asked().map((each) => each.testType)).toEqual(['student_t']);
  expect(screen.getByRole('checkbox', { name: 'Assume equal variances' })).toBeChecked();
});

test('/modules/correlation-regression: a matrix of correlations says that Guardian was not asked about its pairs', async () => {
  inARouter(<CorrelationRegressionModuleReal />);
  press('load the table');
  fireEvent.click(screen.getByRole('tab', { name: 'Correlation matrix' }));
  press(/Compute matrix/);
  expect(await screen.findByTestId('the-pairs-were-not-put-to-guardian')).toHaveTextContent('Guardian was not asked about the pairs of this matrix.');
  expect(guardianService.checkAssumptions).not.toHaveBeenCalled();
});
