/**
 * The Verifier's page says why a result was not computed again: four cases told apart, each with what the user can do.
 * A reader saw one empty report for all of them, and above it a green box that said that no conflict was detected. The
 * answers in the fixture are the server's own (a test of the backend compares them).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, within } from '@testing-library/react';
import VerificationReport from '../VerificationReport';
import answers from './fixtures/whyNotComputed.json';

const box = () => screen.getByTestId('why-not-computed');

test('1. no claim in the text: the page says so and what to do, and shows no green box and no empty table', () => {
  const report = answers.no_claim_found;
  expect([report.n_claims, report.not_computed.map((each) => each.case)]).toEqual([0, ['no_claim_found']]);
  render(<VerificationReport report={report} />);
  expect(box()).toHaveTextContent('No statistical claim was found in the text.');
  expect(box()).toHaveTextContent(report.not_computed[0].what_to_do);
  expect(screen.queryByTestId('conflict-panel')).not.toBeInTheDocument();
  expect(screen.queryByText(/No citation–content conflicts detected/)).not.toBeInTheDocument();
  expect(screen.queryByTestId('claims-table')).not.toBeInTheDocument();
  expect(screen.queryByText(/No claims to display/)).not.toBeInTheDocument();
});

test.each([
  ['2. no data matched', 'no_data_matched', 'A claim was found, and no uploaded data could be matched to it.'],
  ['3. not supported', 'analysis_not_supported', 'The claim is of a kind of analysis that the verifier does not support.'],
  ['4. the processing failed', 'processing_failed', 'The processing failed.'],
])('%s: the sentence stands in the box with what to do, and beside its claim', (_, name, sentence) => {
  const report = answers[name];
  expect(report.not_computed.map((each) => each.case)).toEqual([name]);
  render(<VerificationReport report={report} />);
  expect(within(box()).getByText(`${sentence} (C001)`)).toBeInTheDocument();
  expect(within(box()).getByText(report.not_computed[0].what_to_do)).toBeInTheDocument();
  expect(within(screen.getByTestId('claim-row-C001')).getByText(sentence)).toBeInTheDocument();
  // the fourth case gives its reason with the claim
  const reason = name === 'processing_failed' ? 'every group is constant' : '';
  expect(report.claims[0].test_failure_reason).toContain(reason);
  expect(screen.getByTestId('claim-row-C001').textContent).toContain(reason);
  // and nothing is said to have been run again, nor to have "reproduced as cited"
  expect(screen.getByTestId('claim-row-C001')).not.toHaveTextContent(/re-ran/);
  expect(screen.queryByTestId('conflict-panel')).not.toBeInTheDocument();
});

test('a report in which everything was computed again has no such box', () => {
  render(<VerificationReport report={answers.computed_again} />);
  expect(answers.computed_again.claims.map((each) => each.verdict)).toEqual(['VERIFIED']);
  expect(screen.queryByTestId('why-not-computed')).not.toBeInTheDocument();
  expect(screen.getByTestId('conflict-panel')).toBeInTheDocument();
});
