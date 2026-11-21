/**
 * /publication-plots, the forest plot: the null value of the effect.
 *
 * The field "Null Effect Value" read `+value || 1`: a 0 that was typed became 1, and so did a
 * field that was emptied. A forest plot of mean differences, whose null value is 0, could not have
 * its line at 0.
 *
 * The field holds what was typed. A 0 is the null value 0. A field that holds no number asks for
 * one and changes nothing. A logarithmic axis has no place for a null value of 0 or below: the
 * line is then not drawn, and the field says so.
 *
 * The plot is drawn by the real d3 into jsdom, and the tests read the shapes of the SVG.
 */
import React, { useEffect, useRef } from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import { PlotConfigProvider, usePlotConfig } from '../../../context/PlotConfigContext';
import ChartSpecificPanel from '../ChartSpecificPanel';
import D3ForestPlot from '../../../charts/D3ForestPlot';
import { attributesOf, drawn } from '../../../../../utils/testing/drawnSvg';

// d3 ships as ES modules, which this Jest does not transform; its bundled build is the same library.
jest.mock('d3', () => jest.requireActual('d3/dist/d3.js'));

// Mean differences of four studies with their limits. The third study found a difference of 0.
const STUDIES = [
  { study: 'North', difference: -0.42, ci_lower: -0.91, ci_upper: 0.07 },
  { study: 'South', difference: 0.31, ci_lower: -0.2, ci_upper: 0.82 },
  { study: 'East', difference: 0, ci_lower: -0.5, ci_upper: 0.5 },
  { study: 'West', difference: 0.55, ci_lower: 0.12, ci_upper: 0.98 },
];
// Risk ratios, for which the null value is 1 and the axis is logarithmic.
const RATIOS = [
  { study: 'North', ratio: 0.8, ci_lower: 0.5, ci_upper: 1.28 },
  { study: 'South', ratio: 1, ci_lower: 0.7, ci_upper: 1.43 },
  { study: 'East', ratio: 1.6, ci_lower: 1.1, ci_upper: 2.33 },
];
const NULL_LINE = 'g.chart-content line[stroke-dasharray="4,3"]';

const Forest = ({ rows, effect }) => {
  const svgRef = useRef(null);
  const { state, setData, setDataMapping, setPlotType } = usePlotConfig();
  useEffect(() => {
    setPlotType('forest');
    setData(rows, Object.keys(rows[0]));
    setDataMapping({ x: effect, y: 'study' });
  }, [rows, effect, setData, setDataMapping, setPlotType]);
  return (
    <>
      <ChartSpecificPanel />
      <output data-testid="null-value">{String(state.forest.referenceValue)}</output>
      <svg ref={svgRef} data-testid="plot">
        <D3ForestPlot svgRef={svgRef} />
      </svg>
    </>
  );
};

const open = (rows = STUDIES, effect = 'difference') => render(
  <PlotConfigProvider>
    <Forest rows={rows} effect={effect} />
  </PlotConfigProvider>
);
const field = () => screen.getByLabelText('Null Effect Value');
const type = (text) => fireEvent.change(field(), { target: { value: text } });
const nullValue = () => screen.getByTestId('null-value').textContent;
const plot = () => screen.getByTestId('plot');
/** Where the null line stands, and the middle of the square of each study, from left to right of the drawing. */
const nullLine = () => attributesOf(plot(), NULL_LINE, 'x1').map(Number);
const squares = () => drawn(plot(), 'g.chart-content rect').map((square) => Number(square.getAttribute('x')) + Number(square.getAttribute('width')) / 2);

test('a null value of 0 is the null value 0', () => {
  open();
  expect(nullValue()).toBe('1');
  type('0');
  expect(nullValue()).toBe('0');
  expect(field()).toHaveValue('0');
});

test('on a linear axis the null line of mean differences stands at 0: through the middle of the study that found 0', () => {
  open();
  fireEvent.click(screen.getByRole('checkbox', { name: 'Log Scale' }));
  type('0');
  const [line] = nullLine();
  const [north, south, east, west] = squares();
  expect(nullLine()).toHaveLength(1);
  expect(line).toBeCloseTo(east, 6);
  expect(north).toBeLessThan(line);
  expect(south).toBeGreaterThan(line);
  expect(west).toBeGreaterThan(south);
});

test('a field that is emptied asks for a number and puts none in its place', () => {
  open();
  type('2.5');
  expect(nullValue()).toBe('2.5');
  type('');
  expect(nullValue()).toBe('2.5');
  expect(field()).toHaveValue('');
  expect(screen.getByText('Enter a number.')).toBeInTheDocument();
  type('abc');
  expect(nullValue()).toBe('2.5');
  type('-0.5');
  expect(nullValue()).toBe('-0.5');
});

test('a logarithmic axis has no place for a null value of 0: no line is drawn, and the field says so', () => {
  open(RATIOS, 'ratio');
  expect(nullLine()).toHaveLength(1);
  type('0');
  expect(nullValue()).toBe('0');
  expect(nullLine()).toHaveLength(0);
  expect(screen.getByText('A logarithmic axis has no place for a value of 0 or below: the null line is not drawn.')).toBeInTheDocument();
  // every study is still drawn, at a place that is a number
  expect(squares()).toHaveLength(RATIOS.length);
  squares().forEach((middle) => expect(Number.isFinite(middle)).toBe(true));
  // with the axis made linear the line is drawn, and the sentence goes
  fireEvent.click(screen.getByRole('checkbox', { name: 'Log Scale' }));
  expect(nullLine()).toHaveLength(1);
  expect(screen.queryByText(/A logarithmic axis has no place/)).not.toBeInTheDocument();
});

test('a null value of 1 on the logarithmic axis is drawn as before: through the middle of the study with a ratio of 1', () => {
  open(RATIOS, 'ratio');
  const [line] = nullLine();
  const [north, south, east] = squares();
  expect(line).toBeCloseTo(south, 6);
  expect(north).toBeLessThan(line);
  expect(east).toBeGreaterThan(line);
});
