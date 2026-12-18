/**
 * Typing data into the sample-based calculator parses the data once, not without end.
 *
 * The effect that parses the typed data depended on the list of interval types, and the list was
 * written inside the component: a new array on every render. So the effect ran after every render,
 * parsed the data again and set them again, which rendered again. With six values typed, the
 * component as it was asked the Guardian check about 120 times a second for as long as it was on
 * the page.
 *
 * The component is rendered by React itself here, without the testing library: inside the
 * library's `act` such a loop never returns, and the test would hang where it should fail.
 */
import React from 'react';
import { createRoot } from 'react-dom/client';
import SampleBasedCalculator from '../SampleBasedCalculator';

jest.setTimeout(30000);

// Counts the parses. (A plain array: CRA's resetMocks would clear a jest.fn.)
const mockParses = [];
jest.mock('papaparse', () => {
  const actual = jest.requireActual('papaparse');
  return {
    __esModule: true,
    default: {
      ...actual,
      parse: (...args) => {
        mockParses.push(args[0]);
        return actual.parse(...args);
      },
    },
  };
});
jest.mock('axios', () => ({
  __esModule: true,
  default: { get: () => Promise.resolve({ data: [] }), post: () => Promise.resolve({ data: {} }) },
}));
jest.mock('notistack', () => ({ useSnackbar: () => ({ enqueueSnackbar: () => {} }) }));
jest.mock('../../visualizations/IntervalVisualization', () => ({ __esModule: true, default: () => null }));

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const typeInto = (container, text) => {
  const field = container.querySelector('textarea:not([aria-hidden])');
  Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(field, text);
  field.dispatchEvent(new Event('input', { bubbles: true }));
};

test('the typed data are parsed when they change, and not again and again', async () => {
  const previous = global.IS_REACT_ACT_ENVIRONMENT;
  global.IS_REACT_ACT_ENVIRONMENT = false;
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  try {
    root.render(<SampleBasedCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    await wait(500);
    expect(mockParses).toEqual([]);                    // nothing typed, nothing parsed

    typeInto(container, '1, 2, 3, 4, 5, 6');
    await wait(1500);
    expect(mockParses).toEqual(['1, 2, 3, 4, 5, 6']);  // once (a loop parses hundreds of times in this time)

    typeInto(container, '1, 2, 3, 4, 5, 6, 7');
    await wait(1000);
    expect(mockParses).toEqual(['1, 2, 3, 4, 5, 6', '1, 2, 3, 4, 5, 6, 7']);
    // the button follows the data
    const calculate = [...container.querySelectorAll('button')].find((b) => /Calculate Confidence Interval/.test(b.textContent));
    expect(calculate.disabled).toBe(false);
  } finally {
    root.unmount();
    await wait(100);
    global.IS_REACT_ACT_ENVIRONMENT = previous;
  }
});
