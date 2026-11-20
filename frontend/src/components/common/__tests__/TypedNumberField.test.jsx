/**
 * A field for one number, as three lessons use it: the effect-size converters of Lesson 5 of
 * /power-learn, and the two calculators of Lessons 6 and 7 of /biophysics-learn.
 *
 * Their fields read the text with `parseFloat(...) || 0`: an emptied field became 0, the field
 * showed 0, and the lesson printed a result computed from 0 (an "Infinity M" for a dissociation
 * constant). The field holds what was typed; a field that holds no number gives its lesson no
 * number, and the lesson prints a dash.
 *
 * A key is a change event with the field's text and the character added.
 */
import React, { useState } from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import TypedNumberField, { A_NUMBER_IS_NEEDED } from '../TypedNumberField';
import Lesson05 from '../../power-analysis/education/lessons/Lesson05_EffectSize';
import Lesson6 from '../../biophysics-education/lessons/Lesson6_BindingEquilibria';
import Lesson7 from '../../biophysics-education/lessons/Lesson7_DoseResponse';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: (_target, name) => (name === '__esModule' ? false : Stub) });
});

// The lessons draw on canvases, which jsdom does not have.
beforeAll(() => {
  HTMLCanvasElement.prototype.getContext = () => new Proxy({}, {
    get: (_target, name) => (name === 'canvas' ? { width: 300, height: 150 } : () => ({ addColorStop: () => {} })),
    set: () => true,
  });
});

const set = (field, text) => fireEvent.change(field, { target: { value: text } });
const type = (field, keys) => {
  set(field, '');
  keys.split('').forEach((key) => set(field, field.value + key));
};

describe('the field', () => {
  const Holder = ({ start }) => {
    const [number, setNumber] = useState(start);
    return (
      <div>
        <TypedNumberField label="Value" value={number} onNumber={setNumber} helperText="a hint" />
        <span data-testid="number">{number === null ? 'no number' : String(number)}</span>
        <button type="button" onClick={() => setNumber(7)}>seven</button>
      </div>
    );
  };
  const held = () => screen.getByTestId('number').textContent;

  test('it shows the number it is given, and hands on what is typed', () => {
    render(<Holder start={0.5} />);
    const field = screen.getByLabelText('Value');
    expect(field.value).toBe('0.5');
    type(field, '-2.5');
    expect(field.value).toBe('-2.5');
    expect(held()).toBe('-2.5');
    expect(screen.getByText('a hint')).toBeInTheDocument();
  });

  test('an emptied field stays empty and hands on no number', () => {
    render(<Holder start={0.5} />);
    const field = screen.getByLabelText('Value');
    set(field, '');
    expect(field.value).toBe('');
    expect(held()).toBe('no number');
    expect(screen.getByText(A_NUMBER_IS_NEEDED)).toBeInTheDocument();
    expect(A_NUMBER_IS_NEEDED).toBe('Enter a number.');
  });

  test.each(['abc', '1,5', '-', '.', '1e'])('"%s" stays in the field and is no number', (text) => {
    render(<Holder start={0.5} />);
    const field = screen.getByLabelText('Value');
    set(field, text);
    expect(field.value).toBe(text);
    expect(held()).toBe('no number');
  });

  test('what was typed is not rewritten: 0.50 stays 0.50, and its number is 0.5', () => {
    render(<Holder start={1} />);
    const field = screen.getByLabelText('Value');
    type(field, '0.50');
    expect(field.value).toBe('0.50');
    expect(held()).toBe('0.5');
  });

  test('a typed 0 is the number 0', () => {
    render(<Holder start={1} />);
    type(screen.getByLabelText('Value'), '0');
    expect(held()).toBe('0');
  });

  test('a number that arrives from elsewhere is shown', () => {
    render(<Holder start={0.5} />);
    const field = screen.getByLabelText('Value');
    set(field, '');
    fireEvent.click(screen.getByRole('button', { name: 'seven' }));
    expect(field.value).toBe('7');
    expect(held()).toBe('7');
  });
});

// A lesson is a row of steps. Go on until the field stands on the page.
const openAt = (lesson, label) => {
  render(lesson);
  for (let step = 0; step < 14 && !screen.queryByLabelText(label); step += 1) {
    // the button that goes on is called "Next" in one lesson and "Continue" in the others
    const onward = screen.getAllByRole('button', { name: /^(next|continue)/i });
    fireEvent.click(onward[onward.length - 1]);
  }
  return screen.getByLabelText(label);
};

describe('Lesson 5 of /power-learn: the converters of effect sizes', () => {
  test('d to r: a typed d is converted, and an emptied field gives a dash, not the r of 0', () => {
    const field = openAt(<Lesson05 />, "Cohen's d");
    expect(field.value).toBe('0.5');
    expect(screen.getByText(/→ r = 0\.243/)).toBeInTheDocument();
    type(field, '0.8');
    expect(screen.getByText(/→ r = 0\.371/)).toBeInTheDocument();
    set(field, '');
    expect(field.value).toBe('');
    expect(screen.getByText('→ r = —')).toBeInTheDocument();
    expect(screen.queryByText(/→ r = 0\.000/)).toBeNull();
  });

  test('r to d: the keys - 0 . 3 leave -0.3 in the field', () => {
    const field = openAt(<Lesson05 />, 'Correlation r');
    type(field, '-0.3');
    expect(field.value).toBe('-0.3');
    expect(screen.getByText(/→ d = -0\.629/)).toBeInTheDocument();
  });
});

describe('Lesson 6 of /biophysics-learn: the dissociation constant from the two rate constants', () => {
  test('it opens with a constant of 1 nM, and an emptied field gives dashes, not "Infinity M"', () => {
    const kon = openAt(<Lesson6 />, 'kon (M⁻¹s⁻¹)');
    const box = () => screen.getByTestId('calculated-kd').textContent;
    expect(kon.value).toBe('1000000');
    expect(box()).toBe('Calculated Kd: 1.00e-9 M (1.00 nM)');
    set(kon, '');
    expect(kon.value).toBe('');
    expect(box()).toBe('Calculated Kd: — M (— nM)');
    type(kon, '2e6');
    expect(box()).toBe('Calculated Kd: 5.00e-10 M (0.50 nM)');
  });

  test('an emptied koff gives a dash for the constant and for the half-life, not a constant of 0', () => {
    const koff = openAt(<Lesson6 />, 'koff (s⁻¹)');
    const box = () => screen.getByTestId('calculated-kd').textContent;
    const halfLife = () => screen.getByTestId('half-life-of-the-complex').textContent;
    expect(halfLife()).toBe('Half-life of complex: t1/2 = ln(2)/koff = 693.0 seconds');
    set(koff, '');
    expect(box()).toBe('Calculated Kd: — M (— nM)');
    expect(halfLife()).toBe('Half-life of complex: t1/2 = ln(2)/koff = — seconds');
    // a typed 0 is a number: the constant is 0, and the half-life, which divides by it, is a dash
    set(koff, '0');
    expect(box()).toBe('Calculated Kd: 0.00e+0 M (0.00 nM)');
    expect(halfLife()).toBe('Half-life of complex: t1/2 = ln(2)/koff = — seconds');
  });
});

describe('Lesson 7 of /biophysics-learn: the Cheng-Prusoff calculator', () => {
  const result = () => screen.getByText(/Calculated K/).textContent;

  test('it opens with 100, 10 and 1, and each emptied field gives a dash', () => {
    const ic50 = openAt(<Lesson7 />, 'IC50');
    expect(result()).toBe('Calculated Ki = 9.09 nM');
    set(ic50, '');
    expect(result()).toBe('Calculated Ki = — nM');
    type(ic50, '200');
    expect(result()).toBe('Calculated Ki = 18.18 nM');
    set(screen.getByLabelText('[Ligand]'), '');
    expect(result()).toBe('Calculated Ki = — nM');
    type(screen.getByLabelText('[Ligand]'), '10');
    set(screen.getByLabelText('Kd (or Km)'), '');
    expect(result()).toBe('Calculated Ki = — nM');
  });

  test('a ligand concentration of 0 is a number: the constant is then the IC50', () => {
    openAt(<Lesson7 />, 'IC50');
    type(screen.getByLabelText('[Ligand]'), '0');
    expect(result()).toBe('Calculated Ki = 100.00 nM');
  });
});
