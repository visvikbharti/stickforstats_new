/**
 * The site no longer says that a cascade of tests holds the error rate near 5%.
 *
 * The banner of the home page said it, and led to a demonstration that simulated a rule (Shapiro-Wilk, then Levene, then
 * one of three tests) that the platform no longer follows: no test is chosen by a preliminary test. The banner, the page
 * behind it and the demonstration are gone, on the two module pages that held it as well. The old address leads home.
 */
import React from 'react';
import fs from 'fs';
import path from 'path';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ShowcaseHomePage from '../ShowcaseHomePage';
import HypothesisTestingModuleReal from '../../modules/HypothesisTestingModuleReal';
import ROUTE_CONFIG from '../../routes/routeConfig';
import { AppThemeProvider } from '../../context/AppThemeContext';
import { DarkModeProvider } from '../../context/DarkModeContext';

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});
jest.mock('../../services/HighPrecisionStatisticalService', () => ({
  HighPrecisionStatisticalService: class { getDescriptiveStatistics() { return Promise.resolve(null); } },
}));

const SOURCES = path.join(__dirname, '..', '..');
const files = (folder) => fs.readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
  const full = path.join(folder, entry.name);
  if (entry.isDirectory()) return entry.name === '__tests__' ? [] : files(full);
  return /\.(js|jsx)$/.test(entry.name) && !/\.test\./.test(entry.name) ? [full] : [];
});

test('the home page opens without the banner and leads to no such page', () => {
  render(<MemoryRouter><ShowcaseHomePage /></MemoryRouter>);
  expect(screen.getByText('Why StickForStats?')).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Launch the live demo/ })).not.toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/false-positive rate|near 5%|cascade|calibration benchmark/i);
});

test('the lesson on hypothesis testing has four tabs, and is complete when the four were opened', () => {
  render(<DarkModeProvider><AppThemeProvider><MemoryRouter><HypothesisTestingModuleReal /></MemoryRouter></AppThemeProvider></DarkModeProvider>);
  const tabs = screen.getAllByRole('tab').map((tab) => tab.textContent);
  expect(tabs).toEqual(['Theory', 'Type I & II Errors', 'P-Values', 'Real Examples']);
  // each tab opens what it names: the second and third were the third and fourth
  const opened = (name) => {
    fireEvent.click(screen.getByRole('tab', { name }));
    return document.body.textContent.replace(tabs.join(''), '');
  };
  expect(opened('Type I & II Errors')).toMatch(/Type I .*Type II/);
  expect(opened('P-Values')).toMatch(/P-Value/i);
  expect(opened('Real Examples')).toMatch(/Real Data Examples from Actual Studies/);
  expect(opened('Theory')).toMatch(/The Foundation of Statistical Inference/);
  expect(screen.getByText('Module Progress: 100% Complete')).toBeInTheDocument();
});

test('the old address is kept, and leads to the home page', () => {
  expect(ROUTE_CONFIG.filter((route) => route.path === '/why-guardian')).toEqual([{ path: '/why-guardian', redirect: '/' }]);
});

test('no file of the client makes the claim, holds the demonstration or leads to it', () => {
  const claims = [/holds? (it|the error rate|~?0\.0[56])[^.\n]{0,20}(near 5%|—)/i, /GuardianCascadeSimulator/, /one t-test isn/, /calibration benchmark/i];
  const all = files(SOURCES);
  expect(all.length).toBeGreaterThan(400);
  expect(all.filter((file) => claims.some((claim) => claim.test(fs.readFileSync(file, 'utf8')))).map((file) => path.relative(SOURCES, file))).toEqual([]);
  expect(all.filter((file) => /why-guardian/.test(fs.readFileSync(file, 'utf8'))).map((file) => path.relative(SOURCES, file))).toEqual([path.join('routes', 'routeConfig.js')]);
});
