/**
 * The drawing of a confidence interval: where the estimate stands.
 *
 * The drawing took its estimate as `mean || proportion || statistic || the middle of the interval`.
 * An estimate of 0 fails that test: a proportion of 0 was drawn at the middle of its interval and
 * labelled with the middle. The curve of the sampling distribution was left out for an estimate of
 * 0 (`if (!mean ...) return null`). And the drawing did not know the estimate of a variance
 * interval at all: it drew the middle of the interval, which the sample variance is not.
 *
 * The estimate is the one that the result names: a mean, a proportion, a statistic or a variance,
 * 0 included. A result that names none gets no marker: the middle of an interval is no estimate.
 *
 * The drawing is made by the real d3 and jStat into jsdom, and the tests read its shapes.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import IntervalVisualization from '../IntervalVisualization';
import * as StatCalc from '../../../../utils/statisticalCalculations';
import { attributesOf, drawn, textsOf } from '../../../../utils/testing/drawnSvg';

// d3 and jStat ship as ES modules, which this Jest does not transform; their bundled builds are the same libraries.
jest.mock('d3', () => jest.requireActual('d3/dist/d3.js'));
jest.mock('jstat', () => {
  const bundled = jest.requireActual('jstat/dist/jstat.js');
  return { jStat: bundled.jStat || bundled };
});

const WIDTH = 600;
beforeAll(() => {
  // jsdom lays nothing out: give the drawing a width, as a browser would
  Object.defineProperty(Element.prototype, 'clientWidth', { configurable: true, get: () => WIDTH });
});
afterAll(() => {
  delete Element.prototype.clientWidth;
});

const ESTIMATE = 'circle[fill="#e91e63"]';
const LABEL_OF_THE_ESTIMATE = 'text[fill="#e91e63"]';
const CURVE = 'path[fill="url(#distribution-gradient)"]';
// the interval is the thick line; its two ends are its x1 and x2
const INTERVAL = 'line[stroke-width="3"]';

const draw = (result) => {
  render(<div data-testid="drawing"><IntervalVisualization result={result} /></div>);
  return screen.getByTestId('drawing');
};
const where = (drawing) => ({
  estimate: attributesOf(drawing, ESTIMATE, 'cx').map(Number),
  lower: Number(attributesOf(drawing, INTERVAL, 'x1')[0]),
  upper: Number(attributesOf(drawing, INTERVAL, 'x2')[0]),
});

test('a proportion of 0 is drawn at 0, the lower end of its interval, and labelled 0.00', () => {
  // no success in 30 trials
  const interval = StatCalc.calculateWilsonInterval(0, 30, 0.95);
  expect(interval.proportion).toBe(0);
  expect(interval.lower).toBeCloseTo(0, 12);
  expect(interval.upper).toBeGreaterThan(0.1);
  const drawing = draw({ interval_type: 'PROPORTION_WILSON', confidence_level: 0.95, sample_size: 30, result: interval });
  const { estimate, lower, upper } = where(drawing);
  expect(estimate).toHaveLength(1);
  expect(estimate[0]).toBeCloseTo(lower, 6);
  expect(upper - estimate[0]).toBeGreaterThan(50);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual(['0.00']);
});

test('a mean of 0 keeps the curve of its sampling distribution', () => {
  const interval = StatCalc.calculateMeanTInterval([-2.1, -0.8, -0.3, 0.3, 0.8, 2.1], 0.95);
  expect(interval.mean).toBeCloseTo(0, 12);
  const drawing = draw({ interval_type: 'MEAN_T', confidence_level: 0.95, sample_size: 6, result: { ...interval, mean: 0 } });
  expect(drawn(drawing, CURVE)).toHaveLength(1);
  const { estimate, lower, upper } = where(drawing);
  expect(estimate[0]).toBeCloseTo((lower + upper) / 2, 6);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual(['0.00']);
});

test('the estimate of a variance interval is the sample variance, which is not the middle of the interval', () => {
  const variance = 4;
  const result = { interval_type: 'VARIANCE', confidence_level: 0.95, sample_size: 10, result: { variance, lower: 1.89, upper: 13.33, df: 9 } };
  const drawing = draw(result);
  const { estimate, lower, upper } = where(drawing);
  expect(estimate).toHaveLength(1);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual(['4.00']);
  // the variance stands at 4 on the axis of the interval from 1.89 to 13.33
  expect((estimate[0] - lower) / (upper - lower)).toBeCloseTo((variance - 1.89) / (13.33 - 1.89), 6);
  expect(estimate[0]).toBeLessThan((lower + upper) / 2);
});

test('a result that names no estimate gets no marker and no label of one', () => {
  const drawing = draw({ interval_type: 'MEAN_T', confidence_level: 0.95, sample_size: 12, result: { lower: 2, upper: 6 } });
  expect(drawn(drawing, INTERVAL)).toHaveLength(1);
  expect(drawn(drawing, ESTIMATE)).toHaveLength(0);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual([]);
});

test('a mean that is not 0 is drawn as before: at its place, with its curve', () => {
  const interval = StatCalc.calculateMeanTInterval([9.1, 10.4, 11.2, 9.8, 10.9, 10.4], 0.95);
  const drawing = draw({ interval_type: 'MEAN_T', confidence_level: 0.95, sample_size: 6, result: interval });
  const { estimate, lower, upper } = where(drawing);
  expect(estimate[0]).toBeCloseTo((lower + upper) / 2, 6);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual([interval.mean.toFixed(2)]);
  expect(drawn(drawing, CURVE)).toHaveLength(1);
});

test('a statistic of 0 from a bootstrap, with an interval that is not symmetric, is drawn at 0', () => {
  const drawing = draw({ interval_type: 'BOOTSTRAP_PERCENTILE', confidence_level: 0.95, sample_size: 40, result: { statistic: 0, lower: -0.1, upper: 0.7 } });
  const { estimate, lower, upper } = where(drawing);
  expect((estimate[0] - lower) / (upper - lower)).toBeCloseTo(0.1 / 0.8, 6);
  expect(textsOf(drawing, LABEL_OF_THE_ESTIMATE)).toEqual(['0.00']);
});
