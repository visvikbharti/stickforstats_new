/**
 * /modules/anova, the tab "Simulations": a control that is set to 0.
 *
 * A slider, a list and a number field of the simulation control showed `value || default`. Set to
 * 0, the control held 0 and showed its default again: the slider "Effect Size (Cohen's f)" jumped
 * back from 0 to 0.25, while the line above it said 0.00.
 *
 * A control shows the value it holds, 0 included.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import SimulationControl from '../SimulationControl';

// The slider of the ANOVA page that can stand at 0, as that page declares it.
const EFFECT_SIZE = { id: 'effectSize', label: "Effect Size (Cohen's f)", type: 'slider', min: 0, max: 1, default: 0.25, step: 0.05, decimal: 2 };
const SLOPE = { id: 'slope', label: 'True Slope', type: 'slider', min: -5, max: 5, default: 1, step: 0.1 };
const REPLICATES = { id: 'replicates', label: 'Replicates', type: 'select', options: [0, 1, 2], default: 2 };
const SHIFT = { id: 'shift', label: 'Shift', type: 'number', default: 1.5 };

const open = (parameters) => {
  const changes = [];
  render(<SimulationControl parameters={parameters} showVisualization={false} onParameterChange={(id, value) => changes.push([id, value])} />);
  return changes;
};

test('the slider of the effect size, moved to 0, stands at 0', () => {
  const changes = open([EFFECT_SIZE]);
  const [slider] = screen.getAllByRole('slider');
  expect(slider).toHaveValue('0.25');
  fireEvent.change(slider, { target: { value: 0 } });
  expect(changes).toEqual([['effectSize', 0]]);
  expect(screen.getByText("Effect Size (Cohen's f): 0.00")).toBeInTheDocument();
  expect(screen.getAllByRole('slider')[0]).toHaveValue('0');
});

test('a slider whose range crosses 0 stops at 0', () => {
  open([SLOPE]);
  fireEvent.change(screen.getAllByRole('slider')[0], { target: { value: 0 } });
  expect(screen.getByText('True Slope: 0.00')).toBeInTheDocument();
  expect(screen.getAllByRole('slider')[0]).toHaveValue('0');
  fireEvent.change(screen.getAllByRole('slider')[0], { target: { value: -2.5 } });
  expect(screen.getAllByRole('slider')[0]).toHaveValue('-2.5');
});

test('a list that offers 0 keeps the 0 that was chosen', () => {
  const changes = open([REPLICATES]);
  fireEvent.mouseDown(screen.getByRole('combobox'));
  fireEvent.click(screen.getByRole('option', { name: '0' }));
  expect(changes).toEqual([['replicates', 0]]);
  expect(screen.getByRole('combobox')).toHaveTextContent(/^0$/);
});

test('a number field keeps a 0 that was typed', () => {
  const changes = open([SHIFT]);
  const field = screen.getByLabelText('Shift');
  expect(field).toHaveValue('1.5');
  fireEvent.change(field, { target: { value: '0' } });
  expect(changes).toEqual([['shift', 0]]);
  expect(screen.getByLabelText('Shift')).toHaveValue('0');
});
