/**
 * A finding without a recommendation is shown without a line for one.
 *
 * The check of one column for normality names no other test since v1.3.0, so its finding comes without
 * a recommendation. The card printed "Recommendation:" with nothing behind it, and a light bulb alone.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import GuardianWarning from '../GuardianWarning';

jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { requestFor: () => undefined } }));
// The wizard pulls in axios, which CRA's Jest cannot load; it is not under test.
jest.mock('../TransformationWizard', () => () => null);

const report = (extra) => ({
  can_proceed: true,
  violations: [
    { assumption: 'normality', severity: 'warning', message: 'Not normal', p_value: 0.0123, test_name: 'Shapiro-Wilk', ...extra },
  ],
  alternative_tests: [],
});

test.each([[{}], [{ recommendation: '' }], [{ recommendation: null }]])(
  'the dialog of a finding sent with %p has no line "Recommendation:"',
  (extra) => {
    render(<GuardianWarning guardianReport={report(extra)} />);
    fireEvent.click(screen.getByText('normality'));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('0.0123')).toBeInTheDocument();
    expect(within(dialog).queryByText('Recommendation:')).not.toBeInTheDocument();
  }
);

test('the dialog of a finding with a recommendation shows it', () => {
  render(<GuardianWarning guardianReport={report({ recommendation: 'Report the medians as well.' })} />);
  fireEvent.click(screen.getByText('normality'));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText('Recommendation:')).toBeInTheDocument();
  expect(dialog).toHaveTextContent('Recommendation: Report the medians as well.');
});

test('the block "Why These Assumptions Matter" has a light bulb only for a recommendation that is there', () => {
  const { unmount } = render(<GuardianWarning guardianReport={report({})} educationalMode />);
  fireEvent.click(screen.getByRole('button', { name: 'Learn More' }));
  expect(screen.getByText(/Why These Assumptions Matter/)).toBeInTheDocument();
  expect(screen.queryByText(/\u{1F4A1}/u)).not.toBeInTheDocument();
  unmount();
  render(<GuardianWarning guardianReport={report({ recommendation: 'Report the medians as well.' })} educationalMode />);
  fireEvent.click(screen.getByRole('button', { name: 'Learn More' }));
  expect(screen.getByText(/\u{1F4A1} Report the medians as well\./u)).toBeInTheDocument();
});
