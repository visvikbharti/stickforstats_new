/**
 * /modules/multiplicity: an effect size of 0 in the report.
 *
 * The line of a significant finding ended with
 * `{result.effectSize && ', Effect size = ...'}`. For an effect size of 0 that expression is the
 * number 0, and React prints a number: the line ended with a stray "0" behind the adjusted
 * p-value, and no effect size was named.
 *
 * An effect size of 0 is an effect size: the line names it. A finding without one names none.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import multiplicityCorrection from '../../../store/slices/multiplicityCorrectionSlice';
import MultiplicityCorrectionPanel from '../MultiplicityCorrectionPanel';

jest.mock('../MultiplicityCorrectionPanel.scss', () => ({}), { virtual: true });

// What the server answers: every hypothesis is rejected, and each adjusted p-value is twice the original.
const answer = (body) => {
  const { p_values: sent } = JSON.parse(body);
  return { p_values_adjusted: sent.map((p) => p * 2), rejected: sent.map(() => true) };
};

beforeEach(() => {
  global.fetch = jest.fn((url, options) => Promise.resolve({ ok: true, json: () => Promise.resolve(answer(options.body)) }));
});
afterEach(() => {
  delete global.fetch;
});

const open = () => render(
  <Provider store={configureStore({ reducer: { multiplicityCorrection } })}>
    <MultiplicityCorrectionPanel />
  </Provider>
);

const add = (description, p, effectSize) => {
  fireEvent.click(screen.getByRole('button', { name: '+ Add Hypothesis' }));
  fireEvent.change(screen.getByPlaceholderText('e.g., Treatment group has higher mean than control'), { target: { value: description } });
  fireEvent.change(screen.getByPlaceholderText('e.g., Independent t-test'), { target: { value: "Welch's t-test" } });
  fireEvent.change(screen.getByPlaceholderText('e.g., 0.0312'), { target: { value: p } });
  if (effectSize !== undefined) fireEvent.change(screen.getByPlaceholderText('e.g., 0.45'), { target: { value: effectSize } });
  fireEvent.click(screen.getByRole('button', { name: 'Add Hypothesis' }));
};

/** The lines of the report's list of significant findings: each begins with the name of its hypothesis. */
const findings = async () => {
  fireEvent.click(screen.getByRole('button', { name: 'Report' }));
  await screen.findByRole('heading', { name: 'Significant Findings' });
  const lines = await waitFor(() => {
    const items = screen.getAllByRole('listitem').filter((item) => /^H\d+:/.test(item.textContent));
    expect(items.length).toBeGreaterThan(0);
    return items;
  });
  return lines.map((item) => item.textContent.replace(/\s+/g, ' ').trim());
};

test('an effect size of 0 is named in the line of its finding, and no stray 0 ends the line', async () => {
  open();
  add('The two diets differ in weight loss', '0.001', '0');
  const [line] = await findings();
  // the server of this test doubles the p-value: 0.001 is adjusted to 0.002
  expect(line).toBe('H1: The two diets differ in weight lossOriginal p = 0.0010, Adjusted p = 0.0020, Effect size = 0.000');
});

test('an effect size that is not 0 is named as before, and a finding without one names none', async () => {
  open();
  add('The two diets differ in weight loss', '0.001', '0.45');
  add('The two diets differ in adherence', '0.004');
  const lines = await findings();
  expect(lines).toHaveLength(2);
  expect(lines[0]).toBe('H1: The two diets differ in weight lossOriginal p = 0.0010, Adjusted p = 0.0020, Effect size = 0.450');
  expect(lines[1]).toBe('H2: The two diets differ in adherenceOriginal p = 0.0040, Adjusted p = 0.0080');
});

test('the table of the registry shows an effect size of 0 as 0.000', async () => {
  open();
  add('The two diets differ in weight loss', '0.001', '0');
  const row = screen.getByRole('row', { name: /The two diets differ in weight loss/ });
  expect(within(row).getByText('0.000')).toBeInTheDocument();
});
