/**
 * The Linear Mixed Model tab reads the fit the server sends.
 *
 * The fit endpoint failed on every request, so nobody saw that the page and the endpoint did not
 * agree on the answer: the page mapped over a list of fixed effects (the server sends an object
 * keyed by parameter), read a `variance_components` block (the server sends
 * `random_effects_variance` and `residual_variance`), and printed a "t-value" from a field the
 * server calls `z_value`.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import MixedModelsModule from '../MixedModelsModule';
import mixedModelsService from '../../services/MixedModelsService';
import { flattenEnvelope } from '../../services/flattenEnvelope';
import captured from './fixtures/mixedModelsFit.json';

jest.mock('../../services/MixedModelsService', () => ({
  __esModule: true,
  default: { fitLMM: jest.fn(), extractRandomEffects: jest.fn(), calculateICC: jest.fn() },
}));

// what the service's response interceptor hands to the page: the function the service itself uses
const asThePageReceivesIt = flattenEnvelope;

const combobox = (index) => screen.getAllByRole('combobox')[index];
const choose = (index, option) => {
  fireEvent.mouseDown(combobox(index));
  fireEvent.click(within(screen.getByRole('listbox')).getByText(option));
};

// (not called `fit`: that name is Jest's alias for a focused test)
const fitTheModel = async (response, randomEffects = { success: true, results: {} }) => {
  mixedModelsService.fitLMM.mockResolvedValue(asThePageReceivesIt(response));
  mixedModelsService.extractRandomEffects.mockResolvedValue(asThePageReceivesIt(randomEffects));
  render(<MixedModelsModule />);
  fireEvent.change(screen.getByPlaceholderText(/Paste data here/), { target: { value: 'y,x,g\n1,2,a\n2,3,a\n4,5,b\n5,7,b' } });
  fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
  fireEvent.click(screen.getByRole('tab', { name: 'Linear Mixed Model' }));
  choose(0, 'y');
  choose(1, 'x');
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' });
  choose(2, 'g');
  fireEvent.click(screen.getByRole('button', { name: /Fit Model/ }));
  await screen.findByText('Model Fit Statistics');
};

const rowOf = (label) => {
  const row = screen.getAllByRole('row').find((candidate) => within(candidate).queryByRole('cell', { name: label }));
  return within(row).getAllByRole('cell').map((cell) => cell.textContent);
};

test('the fixed effects of the answer are listed, one row for each parameter', async () => {
  await fitTheModel(captured.fit);
  const sent = captured.fit.results.fixed_effects;

  expect(Object.keys(sent)).toEqual(['Intercept', 'x']);
  ['Intercept', 'x'].forEach((name) => {
    const cells = rowOf(name);
    expect(cells[1]).toBe(sent[name].estimate.toFixed(4));
    expect(cells[2]).toBe(sent[name].std_error.toFixed(4));
    expect(cells[3]).toBe(sent[name].z_value.toFixed(3));
  });
  expect(screen.getByRole('columnheader', { name: 'z-value' })).toBeInTheDocument();
  expect(screen.queryByRole('columnheader', { name: 't-value' })).not.toBeInTheDocument();
});

test('the variance components of a random-intercept model, with their shares and the ICC', async () => {
  await fitTheModel(captured.fit);
  const { random_effects_variance: variance, residual_variance: residual } = captured.fit.results;
  const total = variance.Intercept + residual;

  expect(rowOf('Random intercept')).toEqual(['Random intercept', variance.Intercept.toFixed(4), Math.sqrt(variance.Intercept).toFixed(4), `${((100 * variance.Intercept) / total).toFixed(1)}%`]);
  expect(rowOf('Residual')).toEqual(['Residual', residual.toFixed(4), Math.sqrt(residual).toFixed(4), `${((100 * residual) / total).toFixed(1)}%`]);
  expect(screen.queryByRole('cell', { name: 'Random slope' })).not.toBeInTheDocument();
  expect(screen.getByText(`ICC = ${((100 * variance.Intercept) / total).toFixed(1)}% of variance is between groups`)).toBeInTheDocument();
});

test('a random slope has its own row, and no share of a total it is not part of', async () => {
  await fitTheModel(captured.fit_with_slope);
  const { random_effects_variance: variance } = captured.fit_with_slope.results;

  expect(variance.Slope).toBeGreaterThan(0);
  expect(rowOf('Random slope')).toEqual(['Random slope', variance.Slope.toFixed(4), Math.sqrt(variance.Slope).toFixed(4), '—']);
  expect(rowOf('Random intercept')[3]).toBe('—');
  expect(screen.queryByText(/of variance is between groups/)).not.toBeInTheDocument();
});

test('fit statistics the server does not have are shown as missing, the others as numbers', async () => {
  await fitTheModel(captured.fit);
  const { aic, bic, log_likelihood: logLikelihood } = captured.fit.results;

  // the default fit has no AIC and no BIC: the server sends null for both
  expect([aic, bic]).toEqual([null, null]);
  // one dash for each of the two; every other number of this fit exists
  expect(screen.getAllByText('—')).toHaveLength(2);
  expect(screen.getByText(logLikelihood.toFixed(2))).toBeInTheDocument();
  expect(screen.getByText('Model converged successfully')).toBeInTheDocument();
});

test('warnings of the fitter are shown, and a fit with warnings is not called a success', async () => {
  const withWarnings = { ...captured.fit, results: { ...captured.fit.results, warnings: ['The MLE may be on the boundary of the parameter space.'] } };
  await fitTheModel(withWarnings);

  expect(screen.getByText(/The MLE may be on the boundary of the parameter space\./)).toBeInTheDocument();
  expect(screen.queryByText('Model converged successfully')).not.toBeInTheDocument();
});

test('a fit that failed shows what the fitter said and no table rows', async () => {
  const failed = {
    success: true, method: 'linear_mixed_model',
    results: { ...captured.fit.results, converged: false, fixed_effects: {}, random_effects_variance: {}, residual_variance: null, log_likelihood: null, warnings: ['Model fitting failed: Singular matrix'] },
  };
  await fitTheModel(failed);

  expect(screen.getByText(/Model fitting failed: Singular matrix/)).toBeInTheDocument();
  expect(screen.getByText(/Model may not have converged/)).toBeInTheDocument();
  expect(screen.queryByRole('cell', { name: 'Intercept' })).not.toBeInTheDocument();
  expect(screen.queryByText(/of variance is between groups/)).not.toBeInTheDocument();
});

describe('the Random Effects tab', () => {
  // The tab read `effects.intercept` and `effects.slopes`. The server sends `blups`, keyed by
  // group, so the tab said "Fit a mixed model first" after every fit.
  const openTheTab = async () => {
    fireEvent.click(screen.getByRole('tab', { name: 'Random Effects' }));
    return screen.findByRole('table', { name: 'Predicted random effects' });
  };
  const tableRows = (table) =>
    within(table).getAllByRole('row').map((row) => within(row).getAllByRole(/cell|columnheader/).map((cell) => cell.textContent));

  test('lists the prediction of every group the server sends', async () => {
    await fitTheModel(captured.fit, captured.random_effects);
    const sent = captured.random_effects.results.blups;
    const rows = tableRows(await openTheTab());

    expect(Object.keys(sent)).toHaveLength(12);
    expect(rows[0]).toEqual(['Group', 'Intercept']);
    expect(rows.slice(1)).toEqual(Object.entries(sent).map(([group, effects]) => [group, effects.Group.toFixed(4)]));
    expect(screen.getByText(/without standard errors, so no intervals are shown/)).toBeInTheDocument();
  });

  test('has a column for the random slope when the model has one', async () => {
    await fitTheModel(captured.fit_with_slope, captured.random_effects_with_slope);
    const sent = captured.random_effects_with_slope.results.blups;
    const rows = tableRows(await openTheTab());

    expect(rows[0]).toEqual(['Group', 'Intercept', 'x']);
    expect(rows.slice(1)).toEqual(
      Object.entries(sent).map(([group, effects]) => [group, effects.Group.toFixed(4), effects.x.toFixed(4)])
    );
  });

  test('says that a model has to be fitted when the answer holds no prediction', async () => {
    await fitTheModel(captured.fit);
    fireEvent.click(screen.getByRole('tab', { name: 'Random Effects' }));
    expect(await screen.findByText('Fit a mixed model first to visualize random effects')).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: 'Predicted random effects' })).not.toBeInTheDocument();
  });
});

test('the answer of the server says that Guardian did not assess the model, and the page shows that line', async () => {
  expect(captured.fit.guardian.status).toBe('not assessed by Guardian');     // the captured answer carries the statement
  await fitTheModel(captured.fit);
  expect(screen.getByTestId('not-assessed-by-guardian').textContent).toBe(
    'This analysis is not assessed by Guardian. A linear mixed model is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
});

test('an answer without that statement shows no such line', async () => {
  const { guardian, ...withoutTheStatement } = captured.fit;
  expect(guardian).toBeDefined();
  await fitTheModel(withoutTheStatement);
  expect(screen.queryByTestId('not-assessed-by-guardian')).not.toBeInTheDocument();
});
