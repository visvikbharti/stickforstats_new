/**
 * The panel prints Guardian's answer in the words of the server: the status, the test that was assessed, what was
 * assessed and what was not, the tests that are named with the reason for each, and the reason of a stop.
 *
 * The panel had a button "Proceed with Test" that led nowhere, a list of names without a reason, and on two tabs the
 * browser's own choice of the names. The status itself was not shown.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import GuardianWarning from '../GuardianWarning';
import TheTestDoesNotRun from '../TheTestDoesNotRun';
import fixture from './fixtures/guardianExport.json';

jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { requestFor: () => undefined } }));
jest.mock('../TransformationWizard', () => () => null);

const answers = Object.fromEntries(fixture.cases.map((c) => [c.label, c.check]));
const CRITICAL = answers['a critical finding, and the test runs'];

describe.each(fixture.cases.map((c) => [c.label, c.check]))('%s', (label, check) => {
  it('shows the status, the sentence and the test of the answer', () => {
    render(<GuardianWarning guardianReport={check} />);
    expect(screen.getByTestId('guardian-status')).toHaveTextContent(new RegExp(`^${check.status}$`));
    expect(screen.getByText(check.guardian_status.message)).toBeInTheDocument();
    expect(screen.getByTestId('the-test-assessed')).toHaveTextContent(`Test assessed: ${check.test_labels[check.procedure]}`);
  });

  it('has no button that goes on in spite of the answer', () => {
    render(<GuardianWarning guardianReport={check} onSelectAlternative={() => {}} />);
    expect(screen.queryByRole('button', { name: /Proceed/ })).toBeNull();
  });
});

const cases = (wanted) => fixture.cases.filter((c) => wanted(c.check)).map((c) => [c.label, c.check]);

describe.each(cases((check) => check.assumptions_checked.length > 0))('%s', (label, check) => {
  it('lists the assumptions that were assessed', () => {
    render(<GuardianWarning guardianReport={check} />);
    expect(screen.getByTestId('assessed')).toHaveTextContent(`Assessed: ${check.assumptions_checked.map((n) => n.replace(/_/g, ' ')).join(', ')}.`);
  });
});

describe.each(cases((check) => check.not_evaluable.length > 0))('%s', (label, check) => {
  it('lists what was not assessed, each with the sentence of the answer', () => {
    render(<GuardianWarning guardianReport={check} />);
    const lines = within(screen.getByTestId('not-assessed')).getAllByRole('listitem').map((line) => line.textContent);
    expect(lines).toEqual(check.not_evaluable.map((each) => `Not assessed: ${each.assumption.replace(/_/g, ' ')}. ${each.message}`));
  });
});

test('a stopped request lists no assessed assumption, and an answer that assessed all lists none as not assessed', () => {
  const { unmount } = render(<GuardianWarning guardianReport={answers['the request is stopped']} />);
  expect(screen.queryByTestId('assessed')).toBeNull();
  unmount();
  render(<GuardianWarning guardianReport={answers['nothing is violated']} />);
  expect(screen.queryByTestId('not-assessed')).toBeNull();
});

describe.each(cases((check) => !check.can_proceed))('%s', (label, check) => {
  it("holds the place of the result with the answer's own reason", () => {
    render(<TheTestDoesNotRun report={check} />);
    expect(screen.getByTestId('the-test-does-not-run')).toHaveTextContent(check.guardian_status.message);
  });
});

describe.each(cases((check) => check.can_proceed))('%s', (label, check) => {
  it('holds back no result, whatever was found', () => {
    render(<TheTestDoesNotRun report={check} />);
    expect(screen.queryByTestId('the-test-does-not-run')).toBeNull();
  });
});

test('the four statuses of the server are all shown by these answers', () => {
  expect([...new Set(fixture.cases.map((c) => c.check.status))].sort()).toEqual(['blocked', 'caveats', 'clear', 'unverified']);
});

test('a replaced request is named beside the test that was assessed', () => {
  render(<GuardianWarning guardianReport={answers['another test runs']} />);
  expect(screen.getByTestId('the-test-assessed')).toHaveTextContent("Test assessed: Fisher's exact test (requested: Chi-square test of independence)");
});

test('a named test stands with its reason, and the page that can run it is asked to', () => {
  const asked = jest.fn();
  render(<GuardianWarning guardianReport={CRITICAL} onSelectAlternative={asked} runsHere={(test) => test === 'welch_t_test'} />);
  const named = screen.getByTestId('named-welch_t_test');
  expect(named).toHaveTextContent(`Welch's t-test. ${CRITICAL.recommendations[0].because}`);
  fireEvent.click(within(named).getByRole('button', { name: "Run Welch's t-test" }));
  expect(asked.mock.calls).toEqual([['welch_t_test']]);
  expect(within(named).queryByRole('link')).toBeNull();
});

test('a page that cannot run it shows the page that does, in a tab of its own', () => {
  render(<GuardianWarning guardianReport={CRITICAL} onSelectAlternative={() => {}} runsHere={() => false} />);
  const link = within(screen.getByTestId('named-welch_t_test')).getByRole('link');
  expect(link).toHaveTextContent('It runs on the page Parametric Tests, in the analysis hub');
  expect(link).toHaveAttribute('href', '/statistical-analysis-tools');
  expect(link).toHaveAttribute('target', '_blank');
  expect(screen.queryByRole('button', { name: "Run Welch's t-test" })).toBeNull();
});

test('a page that runs nothing in place shows the same link', () => {
  render(<GuardianWarning guardianReport={CRITICAL} />);
  expect(within(screen.getByTestId('named-welch_t_test')).getByRole('link')).toBeInTheDocument();
});

test('a test that no page runs is named without a button or a link', () => {
  const report = { ...CRITICAL, alternative_tests: ['sign_test'], recommendations: [{ test: 'sign_test', because: 'The reason.' }], test_labels: { ...CRITICAL.test_labels, sign_test: 'Sign test' } };
  render(<GuardianWarning guardianReport={report} />);
  const named = screen.getByTestId('named-sign_test');
  expect(named).toHaveTextContent('Sign test. The reason.');
  expect(within(named).queryByRole('link')).toBeNull();
  expect(within(named).queryByRole('button')).toBeNull();
});

test('an answer that names no test has no such part', () => {
  render(<GuardianWarning guardianReport={answers['nothing is violated']} onSelectAlternative={() => {}} />);
  expect(screen.queryByTestId('tests-named')).toBeNull();
});

test('what the answer gives for information is shown as that', () => {
  const welch = answers['nothing is violated'];
  expect(welch.information.map((each) => each.assumption)).toEqual(['variance_homogeneity']);
  render(<GuardianWarning guardianReport={welch} />);
  expect(screen.getByTestId('for-information')).toHaveTextContent(/^For information: variance homogeneity\. Not an assumption of Welch's test\. .*: p = /);
});
