/**
 * Under the tests that Guardian's panel names beside a reported finding stands one sentence on what it means to choose
 * one of them now. After a stop the panel names the test that fits the design, and the sentence does not stand there.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, within } from '@testing-library/react';
import GuardianWarning from '../GuardianWarning';
import { CHOOSING_AFTER_THE_CHECK } from '../theAnswer';

jest.mock('../../../services/GuardianService', () => ({
  __esModule: true,
  default: { requestFor: jest.fn(), exportPDF: jest.fn(), exportJSON: jest.fn(), downloadPDF: jest.fn(), downloadJSON: jest.fn() },
}));
jest.mock('../TransformationWizard', () => () => null);

const THE_WORDS =
  'A test that is named here does not make the assumption in question. It is not chosen for you. Choosing a test after ' +
  'its assumption check was seen can change its error rate: where you can, decide the test before you look at the data.';

const withAFinding = {
  status: 'caveats', can_proceed: true, procedure: 'independent_t', assumptions_checked: ['variance_homogeneity'],
  violations: [{ assumption: 'variance_homogeneity', test_name: "Levene's test", severity: 'critical', p_value: 0.001, message: 'The variances differ.' }],
  alternative_tests: ['welch_t_test', 'mann_whitney'],
  recommendations: [
    { test: 'welch_t_test', because: 'It does not assume equal variances.' },
    { test: 'mann_whitney', because: 'It does not assume normal groups.' },
  ],
  test_labels: { independent_t: "Student's t-test (equal variances)", welch_t_test: "Welch's t-test", mann_whitney: 'Mann-Whitney U test' },
};
const aStop = {
  status: 'blocked', can_proceed: false, procedure: 'independent_t', assumptions_checked: [], violations: [],
  guardian_status: { message: 'The two columns hold the same subjects: this test does not run.' },
  alternative_tests: ['paired_t'],
  recommendations: [{ test: 'paired_t', because: 'It fits two measurements of the same subjects.' }],
  test_labels: { independent_t: "Student's t-test (equal variances)", paired_t: 'Paired t-test' },
};

test('the words are those that were decided', () => {
  expect(CHOOSING_AFTER_THE_CHECK).toBe(THE_WORDS);
});

test('beside a reported finding the sentence stands under the names, once, after the last of them', () => {
  render(<GuardianWarning guardianReport={withAFinding} data={[[1, 2, 3], [4, 5, 9]]} alpha={0.05} />);
  const named = screen.getByTestId('tests-named');
  expect(within(named).getByTestId('named-welch_t_test')).toBeInTheDocument();
  expect(within(named).getByTestId('named-mann_whitney')).toBeInTheDocument();
  const sentence = within(named).getByTestId('choosing-after-the-check');
  expect(sentence).toHaveTextContent(THE_WORDS);
  expect(screen.getAllByText(THE_WORDS)).toHaveLength(1);
  // it stands below the names: the box of the names ends with it
  expect(named.textContent.endsWith(THE_WORDS)).toBe(true);
  // and nothing there runs one of them
  expect(within(named).queryByRole('button')).not.toBeInTheDocument();
  expect(within(named).queryByRole('link')).not.toBeInTheDocument();
});

test('after a stop the test that fits the design is named, and the sentence does not stand under it', () => {
  render(<GuardianWarning guardianReport={aStop} data={[[1, 2, 3], [4, 5, 9]]} alpha={0.05} />);
  expect(within(screen.getByTestId('tests-named')).getByTestId('named-paired_t')).toBeInTheDocument();
  expect(screen.queryByTestId('choosing-after-the-check')).not.toBeInTheDocument();
  expect(screen.queryByText(THE_WORDS)).not.toBeInTheDocument();
  // there the page that runs the named test can be opened
  expect(within(screen.getByTestId('named-paired_t')).getByRole('link')).toHaveTextContent('It runs on the page Parametric Tests, in the analysis hub');
});

test('an answer that names no test has no such sentence', () => {
  render(<GuardianWarning guardianReport={{ ...withAFinding, alternative_tests: [], recommendations: [] }} data={[[1, 2, 3], [4, 5, 9]]} alpha={0.05} />);
  expect(screen.queryByTestId('tests-named')).not.toBeInTheDocument();
  expect(screen.queryByTestId('choosing-after-the-check')).not.toBeInTheDocument();
});
