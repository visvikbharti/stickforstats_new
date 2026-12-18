/**
 * The line under a table of tests that Guardian does not assess.
 *
 * The hub's Normality tab shows two results: Guardian's own check of the column, in a panel, and a table
 * of normality tests computed on request. The route of the table says of its tests that Guardian does
 * not assess them; the function that read its answer used to drop that statement, and the tab showed
 * the table without it.
 */
import fs from 'fs';
import path from 'path';
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import { NOT_ASSESSED_BY_GUARDIAN, TestsOfThisTableNotAssessed } from '../NotAssessedByGuardian';
import { runNormalityTests } from '../../statistical-analysis/utils/hubTestService';

afterEach(() => jest.resetAllMocks());

const marker = { assessed: false, status: NOT_ASSESSED_BY_GUARDIAN, analysis: 'normality_test', message: '' };
const tests = [{ name: 'Shapiro-Wilk', statistic: 0.97, statistic_label: 'W', p_value: 0.62, normal: true, note: '' }];
const served = (answer) => {
  global.fetch = jest.fn().mockResolvedValue({ ok: true, status: 200, statusText: 'OK', json: () => Promise.resolve(answer) });
};

test('the line shows when the answer behind the table carries the statement, in words about the table', () => {
  render(<TestsOfThisTableNotAssessed answer={{ tests: [], guardian: marker }} />);
  expect(screen.getByTestId('table-not-assessed-by-guardian')).toHaveTextContent(
    /^The tests in this table are not assessed by Guardian\.$/
  );
});

test.each([
  ['an answer without the statement', { tests: [] }],
  ['an answer that Guardian assessed', { tests: [], guardian: { assessed: true } }],
  ['no answer yet', null],
  ['nothing', undefined],
])('no line for %s', (_name, answer) => {
  render(<TestsOfThisTableNotAssessed answer={answer} />);
  expect(screen.queryByTestId('table-not-assessed-by-guardian')).not.toBeInTheDocument();
});

test('the service that reads the normality tests keeps the statement of the server', async () => {
  served({ n: 20, alpha: 0.05, primary_test: 'Shapiro-Wilk', is_normal: true, summary: '', descriptives: {}, tests, guardian: marker });
  const result = await runNormalityTests([1, 2, 3]);
  expect(result.guardian).toEqual(marker);
  expect(result.tests.map((t) => t.name)).toEqual(['Shapiro-Wilk']);
  render(<TestsOfThisTableNotAssessed answer={result} />);
  expect(screen.getByTestId('table-not-assessed-by-guardian')).toBeInTheDocument();
});

test('an answer without the statement gives the service nothing to pass on', async () => {
  served({ n: 20, alpha: 0.05, primary_test: 'Shapiro-Wilk', is_normal: true, summary: '', descriptives: {}, tests });
  const result = await runNormalityTests([1, 2, 3]);
  expect(result.guardian).toBeNull();
  render(<TestsOfThisTableNotAssessed answer={result} />);
  expect(screen.queryByTestId('table-not-assessed-by-guardian')).not.toBeInTheDocument();
});

test('the Normality tab puts the line under its table, and keeps its Guardian panel', () => {
  const tab = fs.readFileSync(
    path.join(__dirname, '../../statistical-analysis/statistical-tests/NormalityTests.jsx'),
    'utf8'
  );
  const table = tab.indexOf('</TableContainer>');
  const line = tab.indexOf('<TestsOfThisTableNotAssessed answer={normality} />');
  const interpretation = tab.indexOf('Interpretation', table);
  expect(table).toBeGreaterThan(-1);
  expect(line).toBeGreaterThan(table);
  expect(line).toBeLessThan(interpretation);
  expect(tab.match(/<TestsOfThisTableNotAssessed /g)).toHaveLength(1);
  // the panel of Guardian's own check stands above the table
  const panel = tab.indexOf('<GuardianWarning');
  expect(panel).toBeGreaterThan(-1);
  expect(panel).toBeLessThan(tab.indexOf('<TableContainer>'));
  // the answer the line reads is the one the table is made from
  expect(tab).toContain('if (!cancelled) setNormality(response);');
});
