/**
 * The panel shows the score and the level that the answer gives, and makes up neither.
 *
 * An answer whose assumptions were not all assessed has no score, and neither has a test that
 * does not run: `confidence_score` is null. The panel multiplied the null by 100 and printed
 * "Confidence Score: 0.0%". It took its colour from `can_proceed` and the violations alone, so an
 * answer that says "the assumptions are not verified" stood in the green of a test whose
 * assumptions all hold. That is the answer every request gets that declares nothing about its
 * rows.
 *
 * The six answers are the captured ones (fixtures/guardianExport.json; a test of the backend
 * fails when the server no longer gives them).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { within, render, screen } from '@testing-library/react';
import GuardianWarning from '../GuardianWarning';
import fixture from './fixtures/guardianExport.json';

jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { requestFor: () => undefined } }));
jest.mock('../TransformationWizard', () => () => null);

const show = (report) => render(
  <GuardianWarning guardianReport={report} onProceed={() => {}} onSelectAlternative={() => {}} onViewEvidence={() => {}} />
);

const COLOUR = { success: 'MuiAlert-colorSuccess', info: 'MuiAlert-colorInfo', warning: 'MuiAlert-colorWarning', danger: 'MuiAlert-colorError' };
const WHEN_NOT_ALL_ASSESSED = 'Score: none. A score is given only when every assumption of the test was assessed.';
const WHEN_THE_TEST_DOES_NOT_RUN = 'Score: none. The test does not run.';
// The score is shown as a number from 0 to 1 with two decimals, with the sentence of the article, and not as a percentage.
const WHAT_THE_SCORE_IS = 'It is a summary for display and no probability, and it decides nothing: no test is stopped by it and none is chosen by it.';

test('the fixture holds an answer of each kind', () => {
  const kinds = fixture.cases.map((c) => [c.check.status, c.check.guardian_status.level, c.check.confidence_score, c.check.assumptions_satisfied]);
  expect(kinds).toEqual([
    ['clear', 'success', 1.0, true],
    ['caveats', 'danger', 0.167, false],
    ['blocked', 'danger', null, null],
    ['clear', 'warning', 1.0, true],
    ['caveats', 'danger', 0.167, false],
    ['unverified', 'info', null, null],
  ]);
});

describe.each(fixture.cases.map((c) => [c.label, c.check]))('%s', (label, check) => {
  it('stands in the colour of the level that the answer gives', () => {
    show(check);
    const panel = screen.getByRole('alert');

    expect(panel).toHaveClass(COLOUR[check.guardian_status.level]);
    Object.values(COLOUR).filter((colour) => colour !== COLOUR[check.guardian_status.level])
      .forEach((other) => expect(panel).not.toHaveClass(other));
    expect(screen.getByText(check.guardian_status.message)).toBeInTheDocument();
  });
});

const withAScore = fixture.cases.filter((c) => c.check.confidence_score !== null);
const withoutAScore = fixture.cases.filter((c) => c.check.confidence_score === null);

test('four of the six answers give a score and two give none', () => {
  expect([withAScore.length, withoutAScore.length]).toEqual([4, 2]);
  expect(withoutAScore.map((c) => [c.check.status, c.check.can_proceed])).toEqual([['blocked', false], ['unverified', true]]);
});

describe.each(withAScore.map((c) => [c.label, c.check]))('%s', (label, check) => {
  it('shows the score that the answer gives', () => {
    show(check);

    expect(screen.getByTestId('confidence-score')).toHaveTextContent(
      `Score: ${check.confidence_score.toFixed(2)} (from 0 to 1). ${WHAT_THE_SCORE_IS}`
    );
    expect(screen.queryByText(/\d%/)).toBeNull();
    expect(screen.queryByText('φ')).toBeNull();
    expect(screen.queryByTestId('no-confidence-score')).toBeNull();
  });
});

describe.each(withoutAScore.map((c) => [c.label, c.check, c.check.can_proceed ? WHEN_NOT_ALL_ASSESSED : WHEN_THE_TEST_DOES_NOT_RUN]))('%s', (label, check, sentence) => {
  it('shows no score, and says why there is none', () => {
    show(check);

    expect(screen.getByTestId('no-confidence-score')).toHaveTextContent(sentence);
    expect(screen.queryByText(/^\d+\.\d%$/)).toBeNull();
    expect(screen.queryByText('φ')).toBeNull();
  });
});

test('the heading says what the panel is', () => {
  show(fixture.cases[0].check);
  expect(screen.getByText('Guardian: assumption checks')).toBeInTheDocument();
  expect(screen.queryByText(/Protection System/)).toBeNull();
});

test('every finding is named with its severity before the panel is opened, the critical ones first', () => {
  const check = {
    ...fixture.cases[0].check,
    status: 'caveats',
    assumptions_satisfied: false,
    violations: [
      { assumption: 'outliers', severity: 'warning', test_name: "Largest studentized residual (Grubbs' test)", message: 'One value lies far from the others.', p_value: 0.01 },
      { assumption: 'normality', severity: 'minor', test_name: 'Shapiro-Wilk', message: 'Normality rejected.', p_value: 0.03 },
      { assumption: 'linearity', severity: 'critical', test_name: 'F test of a squared term', message: 'A straight line is not enough.', p_value: 0.001 },
    ],
  };
  show(check);
  const named = screen.getByTestId('findings-named');
  expect(within(named).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
    'critical: linearity (F test of a squared term)',
    "warning: outliers (Largest studentized residual (Grubbs' test))",
    'minor: normality (Shapiro-Wilk)',
  ]);
  // It is not inside the part that opens, which is closed. (The part that opens has no role and no label of its own to ask for.)
  // eslint-disable-next-line testing-library/no-node-access
  expect(named.closest('.MuiCollapse-root')).toBeNull();
  // eslint-disable-next-line testing-library/no-node-access
  expect(document.querySelector('.MuiCollapse-hidden')).not.toBeNull();
});

test('an answer without a finding names none', () => {
  show({ ...fixture.cases[0].check, violations: [] });
  expect(screen.queryByTestId('findings-named')).toBeNull();
});

describe('an answer whose assumptions are not verified', () => {
  const unverified = fixture.cases[5].check;

  it('is the captured one: the test runs, nothing is violated, and nothing is called satisfied', () => {
    expect([unverified.status, unverified.can_proceed, unverified.violations.length, unverified.assumptions_satisfied]).toEqual(['unverified', true, 0, null]);
  });

  it('is not green, and has no score of 0.0%', () => {
    show(unverified);

    expect(screen.getByRole('alert')).not.toHaveClass('MuiAlert-colorSuccess');
    expect(screen.queryByText('0.0%')).toBeNull();
    expect(screen.getByText(/the assumptions are not verified/)).toBeInTheDocument();
  });
});

describe('an answer that gives itself no level', () => {
  const plain = { test_type: 't_test', violations: [], can_proceed: true, alternative_tests: [] };

  it('is green only when it says that every assumption holds', () => {
    const { unmount } = show({ ...plain, assumptions_satisfied: true, confidence_score: 1 });
    expect(screen.getByRole('alert')).toHaveClass('MuiAlert-colorSuccess');
    unmount();

    for (const said of [null, false, undefined]) {
      const view = show({ ...plain, assumptions_satisfied: said, confidence_score: 1 });
      expect(screen.getByRole('alert')).toHaveClass('MuiAlert-colorInfo');
      view.unmount();
    }
  });

  it('is not green for the level "success" either, unless it says that every assumption holds', () => {
    show({ ...plain, guardian_status: { level: 'success', message: 'ok' }, assumptions_satisfied: null, confidence_score: 1 });

    expect(screen.getByRole('alert')).toHaveClass('MuiAlert-colorInfo');
  });

  it('is red when the test does not run', () => {
    show({ ...plain, can_proceed: false });

    expect(screen.getByRole('alert')).toHaveClass('MuiAlert-colorError');
    expect(screen.getByTestId('no-confidence-score')).toHaveTextContent(WHEN_THE_TEST_DOES_NOT_RUN);
  });

  it('has no score when it holds no field for one', () => {
    show(plain);

    expect(screen.getByTestId('no-confidence-score')).toHaveTextContent(WHEN_NOT_ALL_ASSESSED);
    expect(screen.queryByText('0.0%')).toBeNull();
  });

  it('shows a score of 0 that it does give', () => {
    show({ ...plain, confidence_score: 0 });

    expect(screen.getByTestId('confidence-score')).toHaveTextContent('Score: 0.00 (from 0 to 1).');
    expect(screen.queryByTestId('no-confidence-score')).toBeNull();
  });
});
