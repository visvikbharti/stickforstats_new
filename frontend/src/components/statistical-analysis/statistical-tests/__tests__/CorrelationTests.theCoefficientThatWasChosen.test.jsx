/**
 * The Correlation tab of the hub asks Guardian about the coefficient that was chosen.
 *
 * It asked about Pearson's r whichever coefficient was chosen, so a rank correlation was judged
 * by the assumptions of a linear one. Its list holds Kendall's tau as well now: the correlation
 * route runs it.
 *
 * This file hands the tab two columns, chooses them and a coefficient, and reads what the tab asks
 * Guardian and what it sends to the route.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import CorrelationTests from '../CorrelationTests';
import { COEFFICIENTS, guardianTestFor } from '../correlationCoefficients';

// What these tests assert is what the page asks and sends, not how fast it is.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    ScatterChart: Stub, Scatter: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub,
    Legend: Stub, ResponsiveContainer: Stub, ReferenceLine: Stub, Cell: Stub,
  };
});
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  // A plain function: CRA's resetMocks would clear a jest.fn implementation defined here.
  default: {
    checkAssumptions: (data, testType, alpha) => {
      global.askedOfGuardian.push({ data, testType, alpha });
      return Promise.resolve({ can_proceed: true, alternative_tests: [] });
    },
  },
}));
jest.mock('../../../Guardian/GuardianWarning', () => () => null);
jest.mock('../../../VisualEvidence', () => () => <div />);
jest.mock('../../../common', () => ({ CodeExportPanel: () => <div data-testid="code-export" /> }));
jest.mock('../../../statistical-debugger', () => ({ DebuggerPanel: () => <div data-testid="debugger" /> }));
jest.mock('../../../../context/SettingsContext', () => ({
  useSettings: () => ({ expertMode: false, shouldBlockTest: () => false }),
}));

const DOSE = [1, 2, 3, 4, 5, 6, 7, 8];
const RESPONSE = [2.1, 2.9, 4.2, 4.8, 6.1, 6.6, 8.3, 8.9];
const ROWS = DOSE.map((dose, index) => ({ dose, response: RESPONSE[index] }));

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

let sent;

beforeEach(() => {
  global.askedOfGuardian = [];
  sent = [];
  global.fetch = jest.fn(async (url, init) => {
    const body = JSON.parse(init.body);
    sent.push({ url: String(url), body });
    // The route's answer for a coefficient of 0.9 with a p-value; Kendall's tau comes without an interval.
    const answer = { correlation_coefficient: '0.9', p_value: '0.002', sample_size: 8 };
    if (body.method !== 'kendall') {
      answer.confidence_interval_lower = '0.5';
      answer.confidence_interval_upper = '0.98';
    }
    return { ok: true, status: 200, json: async () => ({ high_precision_result: answer }) };
  });
});

afterEach(() => {
  delete global.fetch;
  delete global.askedOfGuardian;
});

// Comboboxes in page order: Correlation Type, Significance Level, X Variable, Y Variable.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (coefficientInTheList) => {
  render(<CorrelationTests data={ROWS} />);
  if (coefficientInTheList) choose(0, coefficientInTheList);
  choose(2, 'dose');
  choose(3, 'response');
  await settle();
};

const lastAsked = () => global.askedOfGuardian[global.askedOfGuardian.length - 1];
const lastSent = () => sent[sent.length - 1];

describe('the coefficients of the tab', () => {
  test('each is asked of Guardian under its own name, and sent to the route under its own name', () => {
    expect(Object.keys(COEFFICIENTS)).toEqual(['pearson', 'spearman', 'kendall']);
    Object.entries(COEFFICIENTS).forEach(([name, coefficient]) => {
      expect(guardianTestFor(name)).toBe(name);
      expect(coefficient.guardianTest).toBe(name);
      expect(coefficient.method).toBe(name);
    });
  });

  test('the matrix and the export are not offered for Kendall\'s tau, and the square for Pearson\'s r alone', () => {
    expect(Object.entries(COEFFICIENTS).map(([name, c]) => [name, c.inTheMatrix, c.exportTest, c.rSquared, c.symbol])).toEqual([
      ['pearson', true, 'pearson_correlation', true, 'r'],
      ['spearman', true, 'spearman_correlation', false, 'ρ'],
      ['kendall', false, null, false, 'τ'],
    ]);
  });
});

describe('the list of the tab', () => {
  test('holds the three coefficients, Pearson\'s r first', async () => {
    render(<CorrelationTests data={ROWS} />);
    fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
    const options = within(screen.getByRole('listbox')).getAllByRole('option').map((option) => option.textContent);
    expect(options).toEqual(['Pearson r (Linear)', 'Spearman ρ (Rank/Monotonic)', "Kendall's τ (Rank/Concordance)"]);
  });
});

describe('what the tab asks Guardian and sends to the route', () => {
  test.each([
    [null, 'pearson'],
    ['Spearman ρ (Rank/Monotonic)', 'spearman'],
    ["Kendall's τ (Rank/Concordance)", 'kendall'],
  ])('with %s chosen, it is %s', async (inTheList, name) => {
    await open(inTheList);
    expect(global.askedOfGuardian.length).toBeGreaterThan(0);
    expect(lastAsked().testType).toBe(name);
    expect(lastAsked().data).toEqual({ 'X Variable': DOSE, 'Y Variable': RESPONSE });
    expect(lastSent().url).toContain('/stats/correlation/');
    expect(lastSent().body.method).toBe(name);
    expect(lastSent().body.x).toEqual(DOSE);
    expect(lastSent().body.y).toEqual(RESPONSE);
  });

  test('when the coefficient is changed, Guardian is asked again, about the new one', async () => {
    await open(null);
    expect(lastAsked().testType).toBe('pearson');
    choose(0, 'Spearman ρ (Rank/Monotonic)');
    await settle();
    expect(lastAsked().testType).toBe('spearman');
    choose(0, "Kendall's τ (Rank/Concordance)");
    await settle();
    expect(lastAsked().testType).toBe('kendall');
    expect(global.askedOfGuardian.map((asked) => asked.testType).filter((type) => type === 'pearson').length).toBeGreaterThan(0);
    expect(new Set(global.askedOfGuardian.map((asked) => asked.testType))).toEqual(new Set(['pearson', 'spearman', 'kendall']));
  });
});

describe('what the tab shows for Kendall\'s tau', () => {
  test('the coefficient under its own name and symbol, and no square of it', async () => {
    await open("Kendall's τ (Rank/Concordance)");
    expect(screen.getAllByText("Kendall's τ").length).toBeGreaterThan(0);
    expect(screen.getByText('Correlation Coefficient (τ)')).toBeInTheDocument();
    expect(screen.queryByText('Coefficient of Determination (R²)')).not.toBeInTheDocument();
    expect(screen.queryByText('R² (Explained Variance)')).not.toBeInTheDocument();
    expect(screen.queryByText(/of the variance/)).not.toBeInTheDocument();
    expect(screen.queryByTestId('code-export')).not.toBeInTheDocument();
    expect(screen.queryByTestId('debugger')).not.toBeInTheDocument();
  });

  test('for Spearman\'s rho: the coefficient under its own name and symbol, and no square of it as explained variance', async () => {
    // The square of a rank correlation is not the share of the variance that is explained. The tab showed it so, as for Pearson's r.
    await open('Spearman ρ (Rank/Monotonic)');
    expect(screen.getAllByText('Spearman ρ').length).toBeGreaterThan(0);
    expect(screen.getByText('Correlation Coefficient (ρ)')).toBeInTheDocument();
    expect(screen.queryByText('Coefficient of Determination (R²)')).not.toBeInTheDocument();
    expect(screen.queryByText('R² (Explained Variance)')).not.toBeInTheDocument();
    expect(screen.queryByText(/of the variance/)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/R²/);
    expect(document.body.textContent).not.toMatch(/[Ee]xplain(s|ed) /);
    // what the tab offers for Spearman's rho beside it stays: the code and the debugger know the test
    expect(screen.getByTestId('code-export')).toBeInTheDocument();
    expect(screen.getByTestId('debugger')).toBeInTheDocument();
  });

  test('for Pearson\'s r the square and the export are there as before', async () => {
    await open(null);
    expect(screen.getByText('Correlation Coefficient (r)')).toBeInTheDocument();
    expect(screen.getByText('Coefficient of Determination (R²)')).toBeInTheDocument();
    expect(screen.getByText('R² (Explained Variance)')).toBeInTheDocument();
    expect(screen.getByText(/of the variance/)).toBeInTheDocument();
    expect(document.body.textContent).toMatch(/, R² = /);
    expect(screen.getByTestId('code-export')).toBeInTheDocument();
    expect(screen.getByTestId('debugger')).toBeInTheDocument();
  });

  test('no matrix: the tab says for which coefficients the matrix is computed', async () => {
    render(<CorrelationTests data={ROWS} />);
    choose(0, "Kendall's τ (Rank/Concordance)");
    fireEvent.click(screen.getByRole('button', { name: 'Correlation Matrix' }));
    await settle();
    expect(screen.getByTestId('no-matrix-for-this-coefficient')).toHaveTextContent(
      "The correlation matrix is computed for Pearson r and Spearman ρ. For Kendall's τ, choose two columns (pairwise)."
    );
    // and no matrix of another coefficient under the name of Kendall's tau
    expect(screen.queryByText("Correlation Matrix (Kendall's τ)")).not.toBeInTheDocument();
    expect(screen.queryByText(/Correlation Matrix \(/)).not.toBeInTheDocument();
    choose(0, 'Spearman ρ (Rank/Monotonic)');
    await settle();
    expect(screen.queryByTestId('no-matrix-for-this-coefficient')).not.toBeInTheDocument();
    expect(screen.getByText('Correlation Matrix (Spearman ρ)')).toBeInTheDocument();
  });
});
