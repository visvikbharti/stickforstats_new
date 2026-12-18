/**
 * The export of a Guardian check holds the decision that is on the screen, ruleset included.
 *
 * The answers come from one file, captured from the server for six requests
 * (fixtures/guardianExport.json; backend/tests/test_guardian_export_fixture.py fails when the
 * server answers otherwise). The stand-in for the server answers by the body it is sent, and a
 * body it was not sent for the check is refused. So an export that sent anything but the request
 * of the check on the screen (one column of the page, for example, as the buttons once did) gets
 * no answer here.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { isDeepStrictEqual } from 'util';
import GuardianWarning from '../GuardianWarning';
import guardianService from '../../../services/GuardianService';
import fixture from './fixtures/guardianExport.json';

jest.mock('../TransformationWizard', () => () => null);

const KINDS = { '/guardian/check/': 'check', '/guardian/export/json/': 'export', '/guardian/export/pdf/': 'pdf' };
const DECISION = ['status', 'requested', 'selected', 'rerouted', 'critical_findings', 'recommendations', 'notes', 'design'];
let sent;

beforeEach(() => {
  sent = [];
  global.fetch = jest.fn(async (url, init) => {
    const kind = KINDS[Object.keys(KINDS).find((end) => url.endsWith(end))];
    const body = JSON.parse(init.body);
    const known = fixture.cases.find((c) => isDeepStrictEqual(c.request, body));
    sent.push({ kind, body });
    if (!kind || !known) {
      return { ok: false, statusText: 'this is not the request of a check in the file' };
    }
    if (kind === 'pdf') {
      return { ok: true, blob: async () => `the PDF of: ${known.label}` };
    }
    return { ok: true, json: async () => JSON.parse(JSON.stringify(known[kind])) };
  });
  jest.spyOn(guardianService, 'downloadJSON').mockImplementation(() => {});
  jest.spyOn(guardianService, 'downloadPDF').mockImplementation(() => {});
  jest.spyOn(console, 'error').mockImplementation(() => {});
});

afterEach(() => {
  jest.restoreAllMocks();
  delete global.fetch;
});

test('the file holds six requests, and every one has a ruleset', () => {
  expect(fixture.cases).toHaveLength(6);
  fixture.cases.forEach((c) => expect(c.check.ruleset).toMatch(/^[0-9a-f]{12}$/));
});

test.each(fixture.cases.map((c, i) => [c.label, c, i]))('%s: what is exported is what is on the screen', async (label, c, i) => {
  const report = await guardianService.checkAssumptions(c.call.data, c.call.testType, c.call.alpha, c.call.options);
  // the request of the page is the request the server was sent when the file was captured
  expect(sent).toEqual([{ kind: 'check', body: c.request }]);
  // another check is made afterwards: the export below is of the report on the screen, not of the latest check
  const later = fixture.cases[(i + 1) % fixture.cases.length];
  await guardianService.checkAssumptions(later.call.data, later.call.testType, later.call.alpha, later.call.options);
  expect(isDeepStrictEqual(later.request, c.request)).toBe(false);
  sent = [sent[0]];

  // `data` is the column a page hands to the panel; the export must not be built from it
  render(<GuardianWarning guardianReport={report} data={[1, 2, 3]} alpha={0.2} />);
  const sentence = c.check.guardian_status.message;
  expect(sentence.length).toBeGreaterThan(20);
  expect(screen.getByText(sentence)).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Export JSON' }));
  await waitFor(() => expect(guardianService.downloadJSON).toHaveBeenCalledTimes(1));
  expect(sent[1]).toEqual({ kind: 'export', body: c.request });
  const exported = guardianService.downloadJSON.mock.calls[0][0];
  expect(exported.decision.summary).toBe(sentence);
  expect(exported.decision.ruleset).toBe(report.ruleset);
  DECISION.forEach((field) => expect([field, exported.decision[field]]).toEqual([field, report[field]]));
  expect(exported.validation_results.can_proceed).toBe(report.can_proceed);
  expect(exported.violations.map((v) => [v.assumption, v.severity, v.message]))
    .toEqual(report.violations.map((v) => [v.assumption, v.severity, v.message]));

  // the buttons are disabled while an export is on its way
  await waitFor(() => expect(screen.getByRole('button', { name: 'Export PDF' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: 'Export PDF' }));
  await waitFor(() => expect(guardianService.downloadPDF).toHaveBeenCalledTimes(1));
  expect(sent[2]).toEqual({ kind: 'pdf', body: c.request });
  expect(guardianService.downloadPDF.mock.calls[0][0]).toBe(`the PDF of: ${label}`);
  expect(sent).toHaveLength(3);
});

test('the stand-in refuses a request that is not the request of a check', async () => {
  const response = await global.fetch('http://localhost:8000/api/guardian/export/json/', {
    body: JSON.stringify({ data: [1, 2, 3], test_type: 't_test', alpha: 0.05 }),
  });
  expect(response.ok).toBe(false);
});
