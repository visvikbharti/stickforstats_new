/**
 * The design-of-experiments builder, step "Enter Data": a response of 0 from an Excel file.
 *
 * A cell of the table showed `response || ''`. An Excel file gives a response of 0 as the number
 * 0, which that test fails: the cell looked empty, as if the run had no response, though the data
 * held 0 and the file sent to the server held 0.
 *
 * A cell shows the response it holds, 0 included. A run without a response has an empty cell.
 *
 * The test walks the builder as a visitor does: it defines a study, has a design generated (the
 * server is replaced by a design of four runs) and imports a workbook written by SheetJS.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import * as XLSX from 'xlsx';
import DesignBuilder from '../DesignBuilder';
import { drawn } from '../../../utils/testing/drawnSvg';

const mockDesign = {
  id: 7,
  runs: [
    { run_order: 1, factor_values: { Temperature: 20, Pressure: 1 } },
    { run_order: 2, factor_values: { Temperature: 80, Pressure: 1 } },
    { run_order: 3, factor_values: { Temperature: 20, Pressure: 5 } },
    { run_order: 4, factor_values: { Temperature: 80, Pressure: 5 } },
  ],
};
// Plain functions: this project's Jest resets the implementation of a jest.fn before every test.
jest.mock('../../../services/doeService', () => ({
  generateDesign: () => Promise.resolve(mockDesign),
  uploadExperimentData: () => Promise.resolve({}),
  runModelAnalysis: () => Promise.resolve({}),
  optimizeResponse: () => Promise.resolve({}),
}));

// The yields of the four runs: the first run gave nothing, and the third has no response in the file.
const YIELDS = [0, 7.5, undefined, 12];

const workbook = () => {
  const rows = mockDesign.runs.map((run, index) => {
    const row = { run_order: run.run_order, ...run.factor_values };
    if (YIELDS[index] !== undefined) row.Yield = YIELDS[index];
    return row;
  });
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, XLSX.utils.json_to_sheet(rows), 'Responses');
  const bytes = XLSX.write(book, { type: 'array', bookType: 'xlsx' });
  return new File([bytes], 'responses.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
};

const reachTheDataTable = async () => {
  render(<DesignBuilder />);
  fireEvent.change(screen.getByLabelText(/Study Name/), { target: { value: 'Yield of a reactor' } });
  fireEvent.change(screen.getByLabelText(/Factor Name/), { target: { value: 'Temperature' } });
  fireEvent.click(screen.getByRole('button', { name: /Add Factor/ }));
  fireEvent.change(screen.getAllByLabelText(/Factor Name/)[1], { target: { value: 'Pressure' } });
  fireEvent.change(screen.getByLabelText(/Response Name/), { target: { value: 'Yield' } });
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('Manual Data Entry');
};

/** The cells of the response column, one for each run, as the table shows them. */
const yields = () => screen.getAllByRole('row').slice(1).map((row) => within(row).getByRole('spinbutton').value);

test('a response of 0 from an Excel file is shown as 0, and a run without a response has an empty cell', async () => {
  await reachTheDataTable();
  expect(yields()).toEqual(['', '', '', '']);
  const [fileInput] = drawn(document.body, 'input[type="file"]');
  fireEvent.change(fileInput, { target: { files: [workbook()] } });
  await screen.findByText('Data imported successfully!');
  await waitFor(() => expect(yields()[1]).toBe('7.5'));
  expect(yields()).toEqual(['0', '7.5', '', '12']);
});

test('a 0 that is typed into a cell stays in it', async () => {
  await reachTheDataTable();
  const cells = screen.getAllByRole('row').slice(1).map((row) => within(row).getByRole('spinbutton'));
  fireEvent.change(cells[0], { target: { value: '0' } });
  fireEvent.change(cells[1], { target: { value: '3.25' } });
  expect(yields()).toEqual(['0', '3.25', '', '']);
});
