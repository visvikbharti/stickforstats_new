/**
 * The "Guidelines for Statistical Testing" of the analysis hub, before a category of tests is chosen.
 *
 * They said "Use normality tests before parametric tests" and "Parametric tests for normal data, non-parametric for
 * others": a check of the data chose the test. They say now that the design decides the test and that a check of an
 * assumption is a report on it, which is what the tool does.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import StatisticalTests from '../StatisticalTests';
import { CHOOSING_AFTER_THE_CHECK } from '../../../Guardian/theAnswer';

jest.mock('../NormalityTests', () => () => null);
jest.mock('../ParametricTests', () => () => null);
jest.mock('../NonParametricTests', () => () => null);
jest.mock('../CorrelationTests', () => () => null);
jest.mock('../CategoricalTests', () => () => null);

// The lines of the box are the paragraphs of the page that begin with a bullet.
const lines = () => {
  expect(screen.getByRole('heading', { name: 'Guidelines for Statistical Testing' })).toBeInTheDocument();
  return screen
    .getAllByText((content, element) => element.tagName === 'P' && content.trim().startsWith('•'))
    .map((line) => line.textContent.replace(/\s+/g, ' ').trim());
};

test('the guidelines: the design decides the test, and a check of an assumption is a report on it', () => {
  render(<StatisticalTests data={[{ a: 1, b: 2 }]} setData={() => {}} />);
  expect(lines()).toEqual([
    '• Choose the Test from the Design: The design of the study and the kind of outcome decide the test. Where you can, decide it before you look at the data',
    '• Read the Assumption Checks as a Report: A check of normality or of equal variances is shown beside the result and does not change which test runs. Choosing a test after its assumption check was seen can change its error rate',
    '• Interpret p-values Carefully: p < 0.05 suggests statistical significance, but consider effect sizes',
    '• Multiple Comparisons: Apply corrections (Bonferroni, Holm) when testing multiple hypotheses',
    "• Report Effect Sizes: Statistical significance doesn't equal practical importance",
  ]);
});

test('no line lets a check of the data choose between a test of means and a rank test', () => {
  render(<StatisticalTests data={[{ a: 1, b: 2 }]} setData={() => {}} />);
  const said = lines().join(' ');
  expect(said).not.toMatch(/normality tests before/i);
  expect(said).not.toMatch(/for normal data/i);
  expect(said).not.toMatch(/non-parametric for others/i);
  expect(said).not.toMatch(/Check Assumptions First|Choose Appropriate Tests/);
});

test('the line on choosing after a check says what the panel says under the tests that it names', () => {
  render(<StatisticalTests data={[{ a: 1, b: 2 }]} setData={() => {}} />);
  const words = 'Choosing a test after its assumption check was seen can change its error rate';
  expect(lines()[1].endsWith(words)).toBe(true);
  expect(CHOOSING_AFTER_THE_CHECK).toContain(`${words}:`);
});
