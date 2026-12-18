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
 * - Its first paragraph said that Guardian "guards against Type I errors before they happen" and that the
 *   platform is "Trusted by researchers who value scientific integrity over p-hacking". Guardian checks the
 *   assumptions of a test and reports what it finds; it promises no error rate, and nothing shows who trusts
 *   the platform.
 * - It counted "46+ Statistical Tests" in two places. Nobody has counted that many tests that a visitor can
 *   run from the navigation.
 * - Further down, the section on Guardian said that it guards "against the Type I errors and false positives
 *   that plague published research". It says what Guardian does, and that not every test has a check yet.
 * - Under the two buttons stood "50 Decimal Precision" and "9 Guardian Validators". Not every result is
 *   computed to 50 decimals, and one of the nine validators is run by no check: both stand without a number.
 * - Under "Data Requirements" it said "Size: Up to 1M observations supported" and "Missing values: Handled
 *   automatically with multiple imputation options". The module the page sends a visitor to (Data Profiling)
 *   is replaced by the error screen for a file of 150,000 rows, so the page names no size. Nothing is done to
 *   a missing value unless the visitor chooses it, and the choices are to drop the rows or to fill with the
 *   mean, the median or the mode: the sentence says that.
 */
import fs from 'fs';
import path from 'path';
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, within } from '@testing-library/react';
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

// The first label has no number: not every result is computed to 50 decimals. The second has the
// number of kinds of check in the file that is written from the registry.
const UNDER_THE_BUTTONS = new RegExp(
  `View Documentation\\s*High-precision arithmetic${guardianChecks.checks.length}Guardian Checks`
);

test('of the two labels under the buttons the first carries no number, the second the count of the file', () => {
  renderPage();
  expect(pageText()).toMatch(UNDER_THE_BUTTONS);
  expect(pageText()).not.toMatch(/\d\s*Decimal Precision/i);
  expect(pageText()).not.toMatch(/Decimal Precision/);
  expect(pageText()).not.toMatch(/\d\s*Guardian Validators/i);
  expect(pageText()).not.toMatch(/Guardian Validators/);
});

test('the section on Guardian says what it does, and that not every test has a check yet', () => {
  renderPage();
  expect(
    screen.getByText(
      'Guardian checks the assumptions of a test before it runs and reports what it finds. Not every test has such a check yet.'
    )
  ).toBeInTheDocument();
  // nothing on the page promises an error rate any more
  expect(pageText()).not.toMatch(/Type I/);
  expect(pageText()).not.toMatch(/guarding\s+against/i);
  expect(pageText()).not.toMatch(/BEFORE running tests/);
  expect(pageText()).not.toMatch(/that plague published research/i);
});

test('the data requirements name no size', () => {
  renderPage();
  expect(pageText()).not.toMatch(/1M/);
  expect(pageText()).not.toMatch(/observations supported/i);
  const items = screen.getAllByRole('listitem').map((item) => item.textContent.replace(/\s+/g, ' ').trim());
  expect(items).toContain('Format: CSV files with headers');
  expect(items).toContain('Columns: Numeric and categorical variables');
  expect(items.filter((item) => /^Size:/.test(item))).toEqual([]);
});

const MISSING_VALUES =
  'Missing values: counted for every column; you choose whether to keep them, drop their rows, or fill them with the mean, median or mode';

test('missing values: the page says what the two modules do, and promises nothing automatic', () => {
  renderPage();
  const items = screen.getAllByRole('listitem').map((item) => item.textContent.replace(/\s+/g, ' ').trim());
  expect(items).toContain(MISSING_VALUES);
  expect(pageText()).not.toMatch(/Handled automatically/i);
  expect(pageText()).not.toMatch(/multiple imputation/i);
  expect(pageText()).not.toMatch(/imputation/i);
});

test('the choices the sentence names are the choices of the preprocessing module, and its default changes nothing', () => {
  const source = (relative) =>
    fs.readFileSync(path.join(__dirname, '../../statistical-analysis', relative), 'utf8');
  const preprocessing = source('preprocessing/DataPreprocessing.jsx');
  // one group of choices for missing values; it starts at "none"
  expect(preprocessing).toContain("const [missingValueStrategy, setMissingValueStrategy] = useState('none');");
  const group = preprocessing.slice(
    preprocessing.indexOf('<RadioGroup value={missingValueStrategy}'),
    preprocessing.indexOf('</RadioGroup>', preprocessing.indexOf('<RadioGroup value={missingValueStrategy}'))
  );
  expect(group.match(/value="[a-z]+"/g)).toEqual([
    'value="none"',
    'value="drop"',
    'value="mean"',
    'value="median"',
    'value="mode"',
  ]);
  for (const label of ['None (Keep as-is)', 'Drop Rows', 'Fill with Mean', 'Fill with Median', 'Fill with Mode']) {
    expect(group).toContain(`<Typography variant="body1">${label}</Typography>`);
  }
  // and the profiling module shows the count of each column
  const chip = ['label={`$', '{analysis.missingCount} missing`}'].join('');
  expect(source('data-profiling/DataProfiling.jsx')).toContain(chip);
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

test('the first paragraph says what the platform is, and promises no error rate', () => {
  renderPage();
  expect(
    screen.getByText('A statistical analysis platform with built-in assumption checks (Guardian).')
  ).toBeInTheDocument();
  expect(pageText()).not.toMatch(/before they happen/i);
  expect(pageText()).not.toMatch(/built-in Guardian protection/i);
});

test('no sentence says who trusts the platform', () => {
  renderPage();
  expect(pageText()).not.toMatch(/Trusted by/i);
  expect(pageText()).not.toMatch(/integrity over p-hacking/i);
});

test('the page does not count the statistical tests', () => {
  renderPage();
  expect(screen.getByRole('heading', { name: 'Statistical Tests' })).toBeInTheDocument();
  expect(screen.getByText('With an educational mode')).toBeInTheDocument();
  expect(pageText()).not.toMatch(/46/);
  expect(pageText()).not.toMatch(/\d\+?\s*Statistical Tests/i);
  expect(screen.queryByText(/Comprehensive suite with educational mode/i)).not.toBeInTheDocument();
  // under the two buttons: two labels, and no count of tests before them
  expect(pageText()).toMatch(UNDER_THE_BUTTONS);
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

test('the pitfalls: no line advises against a t-test for non-normal or small samples, and two lines name the design and the two-stage choice', () => {
  renderPage();
  expect(screen.getByRole('heading', { name: 'Common Pitfalls to Avoid' })).toBeInTheDocument();
  // the list of the pitfalls is the one list of the page that speaks of P-hacking
  const lists = screen.getAllByRole('list').filter((list) => /P-hacking/.test(list.textContent));
  expect(lists).toHaveLength(1);
  const items = within(lists[0]).getAllByRole('listitem').map((item) => item.textContent);
  expect(items).toHaveLength(6);
  expect(items.slice(0, 4)).toEqual([
    '❌ Analysing repeated samples of one subject as if they were independent',
    '❌ Ignoring unequal variance warnings',
    '❌ Choosing the test from a preliminary test of its assumptions',
    '❌ P-hacking by running multiple tests without correction',
  ]);
  // the two lines of advice: the design decides the test, and no line sends the reader to a test that an answer names
  expect(items.slice(4)).toEqual([
    '✅ Decide the test from the design of the study, before you look at the data',
    '✅ Apply Bonferroni correction for multiple comparisons',
  ]);
  expect(pageText()).not.toMatch(/Use Guardian recommendations/);
  expect(pageText()).not.toMatch(/alternative tests/);
  expect(pageText()).not.toMatch(/Running parametric tests on non-normal data/);
  expect(pageText()).not.toMatch(/Using t-tests with sample sizes/);
  expect(pageText()).not.toMatch(/sample sizes\s*<\s*30/);
});
