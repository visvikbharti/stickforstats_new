/**
 * Two names on the pages that show a manuscript's result, and the sentence that stands with each of them wherever it is
 * shown: "Statistic reproduced", in the place of "verified", and "Reporting checklist score (rule-based)", in the place of
 * "Statistical Quality Score (SQS)". (A test of the backend holds the sentences to the code, and the old words to no file.)
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import VerificationReport from '../VerificationReport';
import ReviewerReport from '../ReviewerReport';
import ManuscriptAnalyzer from '../ManuscriptAnalyzer';
import SQSScoreDisplay from '../../paper-parser/SQSScoreDisplay';
import JournalAnalyticsPage from '../../../pages/JournalAnalyticsPage';
import ReceiptVerifyPage from '../../../pages/ReceiptVerifyPage';
import APIDocsPage from '../../../pages/APIDocsPage';
import { analyzeManuscript, verifyReceipt } from '../../../services/ManuscriptService';
import { apiClient } from '../../../services/api';
import { CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS, STATISTIC_REPRODUCED, STATISTIC_REPRODUCED_MEANS } from '../names';

jest.setTimeout(60000);
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});
jest.mock('../../../services/ManuscriptService', () => ({
  analyzeManuscript: jest.fn(), verifyReceipt: jest.fn(), issueReceipt: jest.fn(), receiptDownloadUrl: jest.fn(),
}));
jest.mock('../../../services/api', () => ({ apiClient: { get: jest.fn(), post: jest.fn() } }));

const body = () => document.body.textContent;
const OLD = /\bSQS\b|Statistical Quality Score/; // the addresses of the API hold "sqs", and stay
const claim = (claim_id, verdict) => ({
  claim_id, verdict, claim_text: 't(10) = 2.10, p = 0.06', notes: [], claimed: { p_value: 0.06 }, recomputed: { p_value: 0.06 },
  match: {}, provenance: { cited_references: [] },
});
const profile = (...verdicts) => ({
  n_claims: verdicts.length, verifiability_rate: 1, coverage: 1,
  verdict_distribution: verdicts.reduce((all, each) => ({ ...all, [each]: (all[each] || 0) + 1 }), {}),
  claims: verdicts.map((each, index) => claim(['C001', 'C002'][index], each)),
});

describe('"Statistic reproduced", on the report of the Verifier', () => {
  test('the claim and the distribution carry the name, and the sentence stands under the distribution', () => {
    render(<VerificationReport report={profile('VERIFIED', 'DISCREPANT')} />);
    expect(within(screen.getByTestId('claim-row-C001')).getByText(STATISTIC_REPRODUCED)).toBeInTheDocument();
    expect(screen.getByText(`${STATISTIC_REPRODUCED}: 1`)).toBeInTheDocument();
    expect(screen.getByTestId('what-reproduced-means')).toHaveTextContent(`${STATISTIC_REPRODUCED}. ${STATISTIC_REPRODUCED_MEANS}`);
    // the note that always stands on the report says it as well, also where an answer holds no note
    expect(screen.getByTestId('certify-note')).toHaveTextContent(STATISTIC_REPRODUCED_MEANS.slice(1));
    expect(body()).not.toMatch(/\bverified\b/i);
  });

  test('a report without such a claim does not explain the name', () => {
    render(<VerificationReport report={profile('INSUFFICIENT_DATA')} />);
    expect(screen.queryByTestId('what-reproduced-means')).not.toBeInTheDocument();
    expect(within(screen.getByTestId('claim-row-C001')).getByText('Insufficient data')).toBeInTheDocument();
  });
});

const REVIEW = {
  title: 'A paper', sqs_score: 72, sqs_grade: 'C', consistency_rate: 1, claims_found: 2, claims_consistent: 2, claims_inconsistent: 0,
  decision_errors: 0, gross_errors: 0, overall_assessment: 'pass', findings: [], positive_findings: [], consistency_results: [],
  extraction_summary: { total_claims: 2, claims_by_type: {}, unique_test_types: [] }, warnings: [], sections_found: [],
};
const SCORED = {
  percentage: 25, grade: 'F', text_report: '', journal_summary: '', top_recommendations: [], manuscript_stats: { word_count: 40, statistical_tests_mentioned: {} },
  category_scores: { effect_sizes: { name: 'Effect Sizes', score: 7, max_score: 20, percentage: 35, status: 'poor' } },
  findings_summary: { total: 45, found: 7, missing: 38, critical_missing: 5 },
};

const PAGES = {
  'the page of the score': async () => {
    global.fetch = jest.fn(async () => ({ ok: true, json: async () => SCORED }));
    render(<SQSScoreDisplay extractedText={'A text that is long enough. '.repeat(8)} />);
    expect(screen.getByText(CHECKLIST_SCORE)).toBeInTheDocument();
    expect(body()).toContain(CHECKLIST_SCORE_MEANS);
    fireEvent.click(screen.getByRole('button', { name: 'Calculate the checklist score' }));
    await screen.findByText('Category Breakdown');
    delete global.fetch;
  },
  'the report for a reviewer': async () => {
    render(<MemoryRouter><ReviewerReport report={REVIEW} /></MemoryRouter>);
  },
  'the analyzer': async () => {
    analyzeManuscript.mockResolvedValue(REVIEW);
    render(<MemoryRouter><ManuscriptAnalyzer /></MemoryRouter>);
    fireEvent.drop(screen.getByText('Drag and drop your manuscript here'), { dataTransfer: { files: [new File(['%PDF'], 'paper.pdf', { type: 'application/pdf' })] } });
    fireEvent.click(await screen.findByRole('button', { name: /Analyze Manuscript/ }));
    await screen.findByText('Findings of the Checks');
  },
  'the analytics of a journal': async () => {
    const overview = {
      total_submissions: 3, period_days: 30, by_status: {},
      sqs_scores: { average: 61, scored_count: 3, distribution: { excellent_80_plus: 1, good_60_79: 1, needs_work_40_59: 1, poor_below_40: 0 } },
    };
    apiClient.get.mockImplementation((url) => (url.includes('/overview/') ? Promise.resolve({ data: overview }) : Promise.reject(new Error('not answered here'))));
    render(<JournalAnalyticsPage />);
    fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
    fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'Biometrika' }));
    await screen.findByText('Average Checklist Score');
  },
  'the page of a receipt': async () => {
    verifyReceipt.mockResolvedValue({ valid: true, signature_ok: true, payload_hash_ok: true, is_revoked: false, receipt_id: 'r1', verdict: { sqs_score: 72, sqs_grade: 'C', claims_found: 2, gross_errors: 0 } });
    render(<MemoryRouter initialEntries={['/verify?id=r1']}><ReceiptVerifyPage /></MemoryRouter>);
    await screen.findByText(`${CHECKLIST_SCORE}: 72`);
  },
  'the documentation of the API': async () => {
    render(<MemoryRouter><APIDocsPage /></MemoryRouter>);
    fireEvent.click((await screen.findAllByText('Reporting Checklist: PDF')).pop());
  },
};

describe('"Reporting checklist score (rule-based)", wherever the score is shown', () => {
  test.each(Object.entries(PAGES))('%s names it, and says what it counts and what it is not', async (_, open) => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    await open();
    await waitFor(() => expect(body().toLowerCase()).toContain(CHECKLIST_SCORE.toLowerCase()));
    expect(body().toLowerCase()).toContain(CHECKLIST_SCORE_MEANS.toLowerCase());
    expect(body()).not.toMatch(OLD);
  });
});
