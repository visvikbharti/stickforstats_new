/**
 * Lesson 9, the demonstration that observed power is a function of the p-value, and its field.
 *
 * The field replaced what it could not use by 0.08: a typed 0 became 0.08, and the power shown
 * was the power for 0.08. The field holds what was typed now. A p-value is above 0 and at most 1; anything else is refused, and no power
 * is shown for it.
 *
 * A key is given to the field as the browser gives it to a controlled field: a change event with
 * the field's text and the character added.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import Lesson09 from '../Lesson09_APrioriVsPostHoc';
import { P_VALUE_REFUSED, readPValue } from '../observedPValue';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

describe('the p-value that was typed', () => {
  test.each([['0.05', 0.05], ['1', 1], ['1.0', 1], ['.5', 0.5], ['1e-10', 1e-10], ['0.001', 0.001], [' 0.2 ', 0.2], ['5E-2', 0.05], ['+0.3', 0.3]])(
    '"%s" is the p-value %p', (text, p) => {
      expect(readPValue(text)).toBe(p);
    }
  );

  test.each([['0'], ['0.0'], ['-0.05'], ['1.01'], ['2'], [''], [' '], ['abc'], ['0,05'], ['0.05abc'], ['NaN'], ['Infinity'], ['1e999'], ['.'], ['5%']])(
    '"%s" is no p-value', (text) => {
      expect(readPValue(text)).toBeNull();
    }
  );

  test('nothing typed, and nothing at all, are no p-value', () => {
    expect(readPValue(undefined)).toBeNull();
    expect(readPValue(null)).toBeNull();
  });
});

describe('the demonstration', () => {
  const open = () => {
    render(<Lesson09 />);
    // the demonstration stands on the third step of the lesson
    fireEvent.click(screen.getByRole('button', { name: /next/i }));
    fireEvent.click(screen.getByRole('button', { name: /next/i }));
    return screen.getByLabelText('Observed p-value');
  };
  const power = () => screen.getByTestId('observed-power').textContent;
  const type = (field, keys) => {
    fireEvent.change(field, { target: { value: '' } });
    keys.split('').forEach((key) => fireEvent.change(field, { target: { value: field.value + key } }));
  };

  // The powers below were computed apart from the lesson, with SciPy's normal distribution:
  // Phi(|z| - 1.96) + Phi(-|z| - 1.96) with z the quantile of p / 2.
  test('it opens with 0.08 and the power for it', () => {
    const field = open();
    expect(field.value).toBe('0.08');
    expect(power()).toBe('41.7%');
  });

  test('the keys 0 . 0 1 leave 0.01 in the field, and the power is the power for 0.01', () => {
    const field = open();
    type(field, '0.01');
    expect(field.value).toBe('0.01');
    expect(power()).toBe('73.1%');
  });

  test('a p-value of 0.05 has a power of one half, which is the point of the lesson', () => {
    const field = open();
    type(field, '0.05');
    expect(power()).toBe('50.0%');
  });

  test('a typed 0 stays 0 in the field, is refused, and gets no power', () => {
    const field = open();
    type(field, '0');
    expect(field.value).toBe('0');
    expect(power()).toBe('—');
    expect(screen.getByText(P_VALUE_REFUSED)).toBeInTheDocument();
    expect(P_VALUE_REFUSED).toBe('A p-value is above 0 and at most 1.');
  });

  test.each(['', '1.5', '-0.2', 'abc', '0,05'])('"%s" is refused in the same way, and the field keeps it', (text) => {
    const field = open();
    fireEvent.change(field, { target: { value: text } });
    expect(field.value).toBe(text);
    expect(power()).toBe('—');
    expect(screen.getByText(P_VALUE_REFUSED)).toBeInTheDocument();
  });

  test('a p-value of 1 is taken, and no sentence of refusal stands under a p-value', () => {
    const field = open();
    type(field, '1');
    expect(power()).toBe('5.0%');
    expect(screen.queryByText(P_VALUE_REFUSED)).toBeNull();
  });

  test('the power falls as the p-value rises, over the whole range', () => {
    const field = open();
    const shown = ['1e-12', '0.0001', '0.001', '0.01', '0.05', '0.08', '0.3', '0.7', '1'].map((text) => {
      fireEvent.change(field, { target: { value: text } });
      return Number(power().replace('%', ''));
    });
    shown.forEach((value) => expect(Number.isFinite(value)).toBe(true));
    for (let i = 1; i < shown.length; i += 1) expect(shown[i]).toBeLessThan(shown[i - 1]);
    expect(shown[0]).toBeLessThanOrEqual(100);
  });
});
