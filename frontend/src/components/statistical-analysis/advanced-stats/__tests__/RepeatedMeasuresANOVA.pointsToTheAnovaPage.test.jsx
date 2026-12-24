/**
 * The tab "Repeated Measures ANOVA" of the analysis hub computes nothing: it points to the page that asks the server.
 * (It sent a request that the server answered 400 and then computed in the browser, applying a correction when a
 * quantity of its own was below 0.75.)
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import RepeatedMeasuresANOVA, { WHERE_IT_IS_COMPUTED } from '../RepeatedMeasuresANOVA';

const fs = require('fs');
const path = require('path');

test('the tab says where the test is computed and links there', () => {
  render(<RepeatedMeasuresANOVA data={[{ before: 1, after: 2, later: 3 }, { before: 2, after: 3, later: 5 }]} />);
  expect(screen.getByTestId('repeated-measures-is-computed-elsewhere')).toHaveTextContent('Nothing is computed on this tab.');
  expect(screen.getByRole('link', { name: 'Open the ANOVA page' })).toHaveAttribute('href', '/modules/anova');
  expect(WHERE_IT_IS_COMPUTED).toBe('/modules/anova');
  expect(screen.queryByRole('button', { name: /Run Analysis/i })).toBeNull();
});

test('its source computes no statistic and asks no route', () => {
  const source = fs.readFileSync(path.join(__dirname, '..', 'RepeatedMeasuresANOVA.jsx'), 'utf8');
  const code = source.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const gone of ['fetch(', 'calculateClientSide', 'mauchlyW', '0.75', 'jStat', 'useState']) expect(code).not.toContain(gone);
});

test('the page it points to is a route of the client', () => {
  const routes = fs.readFileSync(path.join(__dirname, '..', '..', '..', '..', 'routes', 'routeConfig.js'), 'utf8');
  expect(routes).toMatch(/path: '\/modules\/anova'/);
});
