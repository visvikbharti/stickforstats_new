/**
 * The landing page says what the article says of Guardian, and no more.
 *
 * The page said "Publish Research with Confidence", showed a made-up analysis ("p = 0.048 published", "Correct
 * p = 0.082", "Retraction required"), said that the software "reroutes to a test whose assumptions hold", listed
 * methods that are not those of the registry ("IQR fences and z-scores", "Runs test on the residuals") and counted
 * "40+ tests". It holds now: the sentence of the article on what Guardian does, the four words of a result, the
 * kinds of check as the registry has them, what Guardian does not do, the pages that ask it, and one line on the
 * other parts of the platform.
 */
import fs from 'fs';
import path from 'path';
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import ProfessionalLanding from '../ProfessionalLanding';
import guardianChecks from '../guardianChecks.json';
import checksInWords from '../guardianChecksInWords.json';
import { PAGES_THAT_ASK_GUARDIAN } from '../pagesThatAskGuardian';

const SRC = path.resolve(__dirname, '..', '..', '..');
const read = (...parts) => fs.readFileSync(path.resolve(...parts), 'utf8');
const renderPage = () => render(<ProfessionalLanding onEnter={() => {}} />);
const pageText = () => document.body.textContent.replace(/\s+/g, ' ');

test('the first paragraph is the sentence of the article on Guardian', () => {
  renderPage();
  const sentence = 'checks the assumptions of a test before the test is run, for the 18 procedures of its registry, '
    + 'on the routes that ask it, and reports what it found with the result; an analysis outside the registry is said to be not assessed.';
  // A test of the backend holds the same sentence to the article (tests/test_the_landing_pages_checks_are_the_registrys.py).
  expect(pageText()).toContain('Its Guardian system ' + sentence);
  expect(guardianChecks.tests).toBe(18);
});

test('the four words of a result, in their order', () => {
  renderPage();
  const words = screen.getAllByRole('heading', { level: 4 }).map((heading) => heading.textContent);
  expect(words.slice(0, 4)).toEqual(['clear', 'caveats', 'unverified', 'blocked']);
  expect(pageText()).toContain('The test does not run. The answer gives the reason and, where the rule names one, the test that fits.');
});

test('what Guardian does not do', () => {
  renderPage();
  expect(pageText()).toContain('It names a test that fits, and runs none in place of the requested one.');
  expect(pageText()).toContain('It does not verify an analysis: what it could not check it reports as not assessed.');
  expect(pageText()).toContain('It does not choose a test by a preliminary test of an assumption.');
});

test('the kinds of check are those of the file that is written from the registry, each with its method', () => {
  renderPage();
  expect(checksInWords.rows).toHaveLength(guardianChecks.checks.length);
  expect(screen.getByRole('heading', { level: 2, name: `The ${checksInWords.rows.length} kinds of check` })).toBeInTheDocument();
  checksInWords.rows.forEach((row) => {
    expect(screen.getByRole('heading', { level: 3, name: row.check })).toBeInTheDocument();
    expect(pageText()).toContain(`Method: ${row.method}`);
  });
  // No number of checks and no method is typed into the page.
  const source = read(SRC, 'components', 'Landing', 'ProfessionalLanding.jsx');
  expect(source).not.toMatch(/\b12\b|\b18\b|Shapiro|Levene|Breusch|Grubbs|Kolmogorov/);
});

test('every page that is listed is a route of the client whose source asks Guardian', () => {
  renderPage();
  const routes = read(SRC, 'routes', 'routeConfig.js');
  expect(PAGES_THAT_ASK_GUARDIAN.length).toBeGreaterThanOrEqual(6);
  PAGES_THAT_ASK_GUARDIAN.forEach((page) => {
    const route = routes.match(new RegExp(`path: '${page.path}', component: (\\w+)`));
    expect(route).not.toBeNull();
    const imported = routes.match(new RegExp(`const ${route[1]} = [^;]*import\\('([^']+)'\\)`)) || routes.match(new RegExp(`import ${route[1]} from '([^']+)'`));
    expect(imported).not.toBeNull();
    const file = ['', '.jsx', '.js'].map((ending) => path.resolve(SRC, 'routes', imported[1] + ending)).find((candidate) => fs.existsSync(candidate) && fs.statSync(candidate).isFile());
    expect(read(file)).toMatch(/Guardian/);
    expect(screen.getByRole('link', { name: page.path })).toHaveAttribute('href', page.path);
  });
});

test('one line says that the other parts of the platform are not assessed by Guardian', () => {
  renderPage();
  expect(pageText()).toContain('The platform has other parts: teaching modules, further analysis modules, and two tools for manuscripts. Guardian does not assess them.');
});

test('the note on the data says that analyses run on the server and links to the privacy page', () => {
  renderPage();
  expect(pageText()).toMatch(/Analyses run on our server, so the data you upload is sent there/);
  expect(screen.getByRole('link', { name: /Privacy & data/ })).toHaveAttribute('href', '/privacy');
  expect(pageText()).not.toMatch(/processed locally|no cloud storage|HIPAA|GDPR/i);
});

test('no demonstration with made-up numbers and none of the sentences that left the article', () => {
  renderPage();
  const text = pageText();
  expect(text).not.toMatch(/p\s*=\s*0?\.\d/);
  [/Publish Research with/i, /Confidence/, /false discover/i, /retract/i, /alternative test suggested/i, /Correct p/i, /rerout/i,
    /50[- ]decimal/i, /High-Precision/i, /IQR/i, /runs test/i, /z-score/i, /\bthe first\b/i, /\d+\+ tests/i, /validat/i, /guarantee/i,
    /Technical Excellence/i, /Trust the Guardian/i, /integrity/i].forEach((gone) => expect(text).not.toMatch(gone));
});
