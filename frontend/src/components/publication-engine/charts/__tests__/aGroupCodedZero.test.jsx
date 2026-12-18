/**
 * /publication-plots: a group coded 0 in the scatter plot and in the line chart.
 *
 * The importer gives a cell "0" as the number 0 and an empty cell as null. Both charts asked
 * `grp ? rows of the group : every row`, which a 0 fails: the group coded 0 was drawn with every
 * row of the file, in its colour, and so was the class of the rows without a group.
 *
 * A group coded 0 is a group like any other. The rows whose cell in the group column is empty
 * are a class of their own, and the legend says what they are.
 *
 * The charts are drawn by the real d3 into jsdom, and the tests read the shapes of the SVG.
 */
import React, { useEffect, useRef } from 'react';
import { render, screen } from '@testing-library/react';
import { PlotConfigProvider, usePlotConfig } from '../../context/PlotConfigContext';
import D3ScatterPlot from '../D3ScatterPlot';
import D3LineChart from '../D3LineChart';
import { attributesOf, drawn, pointsOfALine, textsOf } from '../../../../utils/testing/drawnSvg';

// d3 ships as ES modules, which this Jest does not transform; its bundled build is the same library.
jest.mock('d3', () => jest.requireActual('d3/dist/d3.js'));

// Three rows of the dose coded 0, two of the dose coded 1, one row without a dose.
const ROWS = [
  { dose: 0, time: 1, response: 4.1 },
  { dose: 0, time: 2, response: 4.6 },
  { dose: 0, time: 3, response: 5.0 },
  { dose: 1, time: 1, response: 6.2 },
  { dose: 1, time: 2, response: 7.1 },
  { dose: null, time: 1, response: 9.0 },
];

const Drawn = ({ Plot, rows, group }) => {
  const svgRef = useRef(null);
  const { setData, setDataMapping } = usePlotConfig();
  useEffect(() => {
    setData(rows, ['dose', 'time', 'response']);
    setDataMapping({ x: 'time', y: 'response', group });
  }, [rows, group, setData, setDataMapping]);
  return (
    <svg ref={svgRef} data-testid="plot">
      <Plot svgRef={svgRef} />
    </svg>
  );
};

const draw = (Plot, rows = ROWS, group = 'dose') => {
  render(
    <PlotConfigProvider>
      <Drawn Plot={Plot} rows={rows} group={group} />
    </PlotConfigProvider>
  );
  return screen.getByTestId('plot');
};

// the names of the groups in the legend: its texts stand 62 units left of its anchor
const legend = (svg) => textsOf(svg, 'g.chart-content text[x="-62"]');
// the lines of the chart, each by the number of points it passes through
const lines = (svg) => attributesOf(svg, 'g.chart-content > path[fill="none"]', 'd').map(pointsOfALine);

describe('the scatter plot', () => {
  test('the group coded 0 is drawn with its own three rows', () => {
    const svg = draw(D3ScatterPlot);
    expect(drawn(svg, 'circle.point-0')).toHaveLength(3);
    expect(drawn(svg, 'circle.point-1')).toHaveLength(2);
  });

  test('a point is drawn once: six rows, six points', () => {
    const svg = draw(D3ScatterPlot);
    expect(drawn(svg, 'circle[class^="point-"]')).toHaveLength(ROWS.length);
  });

  test('the row without a dose is a class of its own, and the legend says what it is', () => {
    const svg = draw(D3ScatterPlot);
    expect(drawn(svg, 'circle.point-2')).toHaveLength(1);
    expect(legend(svg)).toEqual(['0', '1', '(empty cell)']);
  });

  test('without a group column every row is drawn in one colour', () => {
    const svg = draw(D3ScatterPlot, ROWS, null);
    expect(drawn(svg, 'circle.point-0')).toHaveLength(ROWS.length);
    expect(legend(svg)).toEqual([]);
  });
});

describe('the line chart', () => {
  test('the line of the group coded 0 passes through its own three points', () => {
    const svg = draw(D3LineChart);
    expect(lines(svg)).toEqual([3, 2, 1]);
    expect(drawn(svg, 'circle.line-point-0')).toHaveLength(3);
    expect(drawn(svg, 'circle.line-point-1')).toHaveLength(2);
  });

  test('the row without a dose is a class of its own, and the legend says what it is', () => {
    const svg = draw(D3LineChart);
    expect(drawn(svg, 'circle.line-point-2')).toHaveLength(1);
    expect(legend(svg)).toEqual(['0', '1', '(empty cell)']);
  });

  test('a group written as a word is drawn as before', () => {
    const named = ROWS.filter((row) => row.dose !== null).map((row) => ({ ...row, dose: row.dose === 0 ? 'none' : 'high' }));
    const svg = draw(D3LineChart, named);
    expect(lines(svg)).toEqual([3, 2]);
    expect(legend(svg)).toEqual(['none', 'high']);
  });
});
