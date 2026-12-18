/**
 * /sqc-analysis, the configuration of a control chart: a control limit of 0.
 *
 * The three fields of the custom limits showed `limit || ''`: a limit of 0 looked like an empty
 * field, though the configuration held 0. A lower control limit of 0 is common: a chart of
 * counts or of proportions cannot go below it. And a field that was emptied put "not a number"
 * into the configuration.
 *
 * A field shows the limit it holds, 0 included, and holds what was typed. A field without a
 * number holds none, and says that a number is needed.
 */
import React, { useState } from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import ChartConfigurationStep from '../ChartConfigurationStep';

const DATASET = {
  headers: ['defects', 'lot'],
  columnTypes: { defects: { type: 'numeric' }, lot: { type: 'categorical' } },
};

const Step = ({ limits }) => {
  const [configuration, setConfiguration] = useState({
    chartType: 'xbar_r',
    parameterColumn: '',
    groupingColumn: '',
    sampleSize: 5,
    detectRules: true,
    ruleSet: 'western_electric',
    ...limits,
  });
  return (
    <>
      <ChartConfigurationStep
        dataset={DATASET}
        configuration={configuration}
        onChange={(change) => setConfiguration((held) => ({ ...held, ...change }))}
        onSubmit={() => {}}
        isSubmitting={false}
      />
      <output data-testid="held">
        {JSON.stringify([configuration.lowerControlLimit, configuration.centerLine, configuration.upperControlLimit]
          .map((limit) => (typeof limit === 'number' && Number.isNaN(limit) ? 'not a number' : limit === undefined ? 'nothing' : limit)))}
      </output>
    </>
  );
};

const held = () => JSON.parse(screen.getByTestId('held').textContent);
const field = (label) => screen.getByLabelText(label);
const type = (label, text) => fireEvent.change(field(label), { target: { value: text } });

test('limits that the configuration holds are shown, a lower limit of 0 among them', () => {
  render(<Step limits={{ useCustomLimits: true, lowerControlLimit: 0, centerLine: 6.5, upperControlLimit: 13 }} />);
  expect(field('Lower Control Limit')).toHaveValue('0');
  expect(field('Center Line')).toHaveValue('6.5');
  expect(field('Upper Control Limit')).toHaveValue('13');
});

test('a 0 that is typed stays in its field, and the configuration holds 0', () => {
  render(<Step />);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Specify custom control limits' }));
  type('Lower Control Limit', '0');
  type('Center Line', '0');
  type('Upper Control Limit', '4.2');
  expect(field('Lower Control Limit')).toHaveValue('0');
  expect(field('Center Line')).toHaveValue('0');
  expect(held()).toEqual([0, 0, 4.2]);
});

test('a field that is emptied holds no number, and says that one is needed', () => {
  render(<Step limits={{ useCustomLimits: true, lowerControlLimit: 1, centerLine: 6.5, upperControlLimit: 13 }} />);
  type('Lower Control Limit', '');
  expect(field('Lower Control Limit')).toHaveValue('');
  expect(held()).toEqual([null, 6.5, 13]);
  expect(screen.getAllByText('Enter a number.')).toHaveLength(1);
  type('Lower Control Limit', '-0.5');
  expect(held()).toEqual([-0.5, 6.5, 13]);
  expect(screen.queryByText('Enter a number.')).not.toBeInTheDocument();
});
