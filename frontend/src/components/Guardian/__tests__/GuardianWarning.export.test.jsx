/**
 * The export buttons of the Guardian warning export the decision that is on the screen.
 *
 * They sent a new request built from the `data` prop (for a two-group test, one column), the test
 * type and alpha: no design, no declaration, and not the data that had been checked. They now
 * hand the report to the service, which sends that report's own request again.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import GuardianWarning from '../GuardianWarning';
import guardianService from '../../../services/GuardianService';

jest.mock('../../../services/GuardianService', () => ({
  __esModule: true,
  default: {
    requestFor: jest.fn(),
    exportPDF: jest.fn(),
    exportJSON: jest.fn(),
    downloadPDF: jest.fn(),
    downloadJSON: jest.fn(),
  },
}));
jest.mock('../TransformationWizard', () => () => null);

const report = {
  test_type: 'paired_t',
  can_proceed: true,
  violations: [{ assumption: 'normality', severity: 'warning', message: 'Not normal', p_value: 0.01, test_name: 'Shapiro-Wilk' }],
  alternative_tests: [],
  client_request: 7,
};

const button = (name) => screen.getByRole('button', { name });

beforeEach(() => {
  guardianService.requestFor.mockImplementation((r) => (r && r.client_request === 7 ? { data: {}, test_type: 'paired_t' } : undefined));
  guardianService.exportPDF.mockResolvedValue('pdf-blob');
  guardianService.exportJSON.mockResolvedValue({ decision: {} });
});

test('the report on the screen is what is exported, and the column of the page is not sent', async () => {
  render(<GuardianWarning guardianReport={report} data={[1, 2, 3]} alpha={0.01} />);

  fireEvent.click(button('Export PDF'));
  await waitFor(() => expect(guardianService.downloadPDF).toHaveBeenCalledWith('pdf-blob', 'paired_t'));
  expect(guardianService.exportPDF).toHaveBeenCalledTimes(1);
  expect(guardianService.exportPDF).toHaveBeenCalledWith(report);

  fireEvent.click(button('Export JSON'));
  await waitFor(() => expect(guardianService.downloadJSON).toHaveBeenCalledWith({ decision: {} }, 'paired_t'));
  expect(guardianService.exportJSON).toHaveBeenCalledTimes(1);
  expect(guardianService.exportJSON).toHaveBeenCalledWith(report);
});

test('a report that did not come from a check cannot be exported, whatever column the page has', () => {
  render(<GuardianWarning guardianReport={{ ...report, client_request: undefined }} data={[1, 2, 3]} />);
  expect(button('Export PDF')).toBeDisabled();
  expect(button('Export JSON')).toBeDisabled();
});

test('a checked report can be exported without any column from the page', () => {
  render(<GuardianWarning guardianReport={report} />);
  expect(button('Export PDF')).toBeEnabled();
  expect(button('Export JSON')).toBeEnabled();
});
