/**
 * The landing page's claims about privacy, Guardian's validators and the tests on offer
 * must match what the code does.
 *
 * - Analyses run on the server, so "All data processed locally on your machine", "No cloud
 *   storage or external uploads" and "Complete GDPR and HIPAA compliance" were false.
 * - The page said "9 validators" and listed nine, two of which (sample size and modality) were run
 *   for no test. It reads the checks from guardianChecks.json now, which is written from Guardian's
 *   registry of procedures (backend/tests/test_the_landing_pages_checks_are_the_registrys.py holds
 *   the file to the registry): the number is the number of checks in the file.
 * - It named methods Guardian never runs: Bartlett's test, an F-test, Durbin-Watson (the
 *   independence check is a lag-1 autocorrelation), Isolation Forest, Hartigan's dip test, and
 *   power analysis for sample size (the check is a minimum group size).
 * - It listed a sign test and Fisher's exact test, which no screen offers.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import ProfessionalLanding from '../ProfessionalLanding';
import guardianChecks from '../guardianChecks.json';

const renderPage = () => render(<ProfessionalLanding onEnter={() => {}} />);
const pageText = () => document.body.textContent;

test('no claim that data stays on the visitor\'s machine, or of GDPR/HIPAA compliance', () => {
  renderPage();
  expect(pageText()).not.toMatch(/processed locally/i);
  expect(pageText()).not.toMatch(/no cloud storage/i);
  expect(pageText()).not.toMatch(/HIPAA/i);
  expect(pageText()).not.toMatch(/GDPR/i);
});

test('the data-privacy note says analyses run on the server and links to the privacy page', () => {
  renderPage();
  expect(pageText()).toMatch(/Analyses run on our server, so the data you upload is sent there/);
  const link = screen.getByRole('link', { name: /Privacy & data/ });
  expect(link).toHaveAttribute('href', '/privacy');
});

const names = guardianChecks.checks.map((check) => check.name);

test('the file holds the checks of the registry, and none that no test has', () => {
  expect(names).toHaveLength(12);
  expect(guardianChecks.tests).toBe(18);
  expect(names).not.toContain('modality');
  expect(names).not.toContain('sample_size');
  guardianChecks.checks.forEach((check) => expect(check.tests).toBeGreaterThan(0));
});

test('every count on the page is the number of checks in the file, and the list has an entry for each', () => {
  renderPage();
  const count = guardianChecks.checks.length;
  expect(screen.getByText(`${count} assumption checks; each test runs the ones that apply to it`)).toBeInTheDocument();
  // The trust indicator renders <span>12</span><span>Guardian Checks</span>.
  expect(pageText()).toMatch(new RegExp(`(^|\\D)${count}Guardian Checks`));
  expect(screen.getByRole('heading', { name: `${count} Checks` })).toBeInTheDocument();
  const entries = screen.getAllByRole('listitem').filter((item) => /for \d+ of the \d+ tests$/.test(item.textContent));
  expect(entries).toHaveLength(count);
  entries.forEach((entry, index) => {
    const check = guardianChecks.checks[index];
    expect(entry.textContent).toMatch(new RegExp(`for ${check.tests} of the ${guardianChecks.tests} tests$`));
    expect(entry.textContent).not.toContain(check.name);
    expect(entry.textContent).not.toMatch(/undefined/);
  });
  expect(entries[0].textContent).toBe('Independence of the units or rows: for 18 of the 18 tests');
  expect(entries[2].textContent).toBe('Normality: Shapiro-Wilk (Anderson-Darling above 5,000 observations); Q-Q plots in the PDF report; for 9 of the 18 tests');
  expect(pageText()).not.toMatch(/\b\d+ (assumption )?validators/i);
  expect(pageText()).not.toMatch(/Guardian Validators/);
});

test('a validator that no test has is not on the page', () => {
  renderPage();
  expect(pageText()).not.toMatch(/Modality/);
  expect(pageText()).not.toMatch(/Sample Size Adequacy/);
  expect(pageText()).not.toMatch(/Minimum group size/);
  expect(screen.queryByRole('heading', { name: 'Modality Detection' })).not.toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Sample Size Adequacy' })).not.toBeInTheDocument();
});

test.each([
  ["Bartlett's test", /Bartlett/i],
  ['an F-test of variances', /F-test/i],
  ['Durbin-Watson', /Durbin/i],
  ['Isolation Forest', /Isolation Forest/i],
  ["Hartigan's dip test", /Hartigan|dip test/i],
  ['power analysis as the sample-size check', /Power analysis/i],
])('names no method Guardian does not run: %s', (_name, pattern) => {
  renderPage();
  expect(pageText()).not.toMatch(pattern);
});

test('the methods Guardian does run are the ones named', () => {
  renderPage();
  const text = pageText();
  expect(text).toMatch(/Levene's test, median-centred/);
  expect(text).toMatch(/Lag-1 autocorrelation, run only when a request declares its data time-ordered/);
  expect(text).toMatch(/Shapiro-Wilk \(Anderson-Darling above 5,000 observations\)/);
  expect(text).toMatch(/Breusch-Pagan test on regression residuals/);
  expect(text).toMatch(/Kolmogorov-Smirnov on median-centred groups/);
});

test('the list of available tests names no test that no screen offers', () => {
  renderPage();
  expect(screen.queryByText('Sign test')).not.toBeInTheDocument();
  expect(screen.queryByText("Fisher's exact test")).not.toBeInTheDocument();
  // The tests the screens do offer are still listed.
  expect(screen.getByText('Friedman test')).toBeInTheDocument();
  expect(screen.getByText("Kendall's tau")).toBeInTheDocument();
  expect(screen.getByText('Chi-square test of independence')).toBeInTheDocument();
});

test('MANOVA is not listed: its only screen computes a statistic that ignores the covariance', () => {
  // MANOVA.jsx posts a body /api/v1/multivariate/manova/ rejects, then falls back to a browser
  // "Wilks' lambda" that sums univariate SS ratios, so it is not a MANOVA.
  renderPage();
  expect(pageText()).not.toMatch(/MANOVA/);
});

test('it says that a finding stops no test, and that a test with a check missing has no score', () => {
  renderPage();
  expect(pageText()).toMatch(/No finding stops a test: it is\s+reported with the result/);
  expect(pageText()).toMatch(/A test\s+whose assumptions were not all assessed has no score, and neither has a test that does\s+not run\./);
  expect(pageText()).not.toMatch(/stops the test|expert mode|override/i);
});

test('no confidence threshold or reference software the code does not have', () => {
  renderPage();
  expect(pageText()).not.toMatch(/Scores below 70% trigger warnings/);
  expect(pageText()).toMatch(/The confidence score summarises the severities/);
  expect(pageText()).not.toMatch(/SPSS|SAS outputs/);
  expect(pageText()).not.toMatch(/Python 3\.9/);
});

