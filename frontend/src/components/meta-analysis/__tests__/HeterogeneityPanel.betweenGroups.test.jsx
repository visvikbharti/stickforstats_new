/**
 * The test between subgroups: a test that was not computed is shown as not evaluated.
 *
 * The chip read `significant_difference ? 'Subgroups differ significantly' : 'No significant
 * difference'`, so a verdict of null (the server could not compute the test) was printed as
 * "No significant difference" next to "Q = —".
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import HeterogeneityPanel, { betweenGroupsSummary } from '../HeterogeneityPanel';

const heterogeneity = { i_squared: 10, q: 1.2, q_df: 3, q_p: 0.75, tau_squared: 0.01, tau: 0.1, h_squared: 1.1 };
const subgroup = (effect) => ({ k: 2, pooled_effect: effect, pooled_se: 0.1, ci_lower: effect - 0.2, ci_upper: effect + 0.2, p_value: 0.01, i_squared: 0, tau_squared: 0 });
const analysed = { A: subgroup(1.0), B: subgroup(0.2) };

const renderPanel = (test) => render(
  <HeterogeneityPanel heterogeneity={heterogeneity} subgroupAnalysis={{ subgroups: analysed, dropped_subgroups: [], not_evaluated: null, ...test }} />
);

test('a computed test that rejects prints Q, df, p and the verdict', () => {
  renderPanel({ q_between: 36.704, df_between: 1, p_between: 0.0004, significant_difference: true });
  expect(screen.getByText(/Q = 36\.70, df = 1,/)).toBeInTheDocument();
  expect(screen.getByText('Subgroups differ significantly')).toBeInTheDocument();
  expect(screen.queryByText('Not evaluated')).not.toBeInTheDocument();
});

test('a computed test that does not reject says "No significant difference"', () => {
  renderPanel({ q_between: 0.02, df_between: 1, p_between: 0.8875, significant_difference: false });
  expect(screen.getByText(/Q = 0\.02, df = 1,/)).toBeInTheDocument();
  expect(screen.getByText('No significant difference')).toBeInTheDocument();
});

test('a test that was not computed is not a "No significant difference"', () => {
  renderPanel({
    q_between: null, df_between: null, p_between: null, significant_difference: null,
    not_evaluated: 'not evaluated: the test statistic is not a finite number (a pooled standard error of zero in a subgroup)',
  });
  expect(screen.getByText('Not evaluated')).toBeInTheDocument();
  expect(screen.getByText(/^Not evaluated: the test statistic is not a finite number/)).toBeInTheDocument();
  expect(screen.queryByText('No significant difference')).not.toBeInTheDocument();
  expect(screen.queryByText(/Q = /)).not.toBeInTheDocument();
});

test('a subgroup that was left out of the test is named', () => {
  renderPanel({ q_between: 36.704, df_between: 1, p_between: 0.0004, significant_difference: true, dropped_subgroups: ['C', 'D'] });
  expect(screen.getByText('Not pooled and not in this test (one study each): C, D')).toBeInTheDocument();
});

test('nothing is said about left-out subgroups when there is none', () => {
  renderPanel({ q_between: 36.704, df_between: 1, p_between: 0.0004, significant_difference: true });
  expect(screen.queryByText(/Not pooled and not in this test/)).not.toBeInTheDocument();
});

describe('betweenGroupsSummary', () => {
  test('only true and false are verdicts', () => {
    expect(betweenGroupsSummary({ significant_difference: true }).label).toBe('Subgroups differ significantly');
    expect(betweenGroupsSummary({ significant_difference: false }).label).toBe('No significant difference');
    [null, undefined, 0, '', 'false', NaN].forEach((value) => {
      const summary = betweenGroupsSummary({ significant_difference: value });
      expect(summary.evaluated).toBe(false);
      expect(summary.label).toBe('Not evaluated');
    });
  });

  test('a response of an older server, without the new fields, still renders', () => {
    expect(betweenGroupsSummary({ significant_difference: false })).toEqual({ evaluated: true, dropped: [], label: 'No significant difference', reason: null });
    expect(betweenGroupsSummary(undefined)).toEqual({ evaluated: false, dropped: [], label: 'Not evaluated', reason: 'Not evaluated' });
  });
});
