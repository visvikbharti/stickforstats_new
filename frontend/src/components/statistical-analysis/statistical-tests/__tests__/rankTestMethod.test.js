/**
 * The result panel of the hub's rank tests says how the p-value was computed, in the server's words.
 * It printed "Normal approximation" for every Mann-Whitney and signed-rank result, exact or not.
 */
import fs from 'fs';
import path from 'path';

import { isExactPValue, methodChipLabel, pValueMethodOf, pValueRowNote } from '../rankTestMethod';

describe('the method of a rank-test p-value', () => {
  const METHODS = [
    ['exact', true],
    ['exact, given the ties', true],
    ['normal approximation', false],
    ['normal approximation with the correction for ties', false],
  ];

  test.each(METHODS)('"%s" is stated as the server names it', (method, exact) => {
    const result = { p_value: '0.0571', p_value_method: method };
    expect(pValueMethodOf(result)).toBe(method);
    expect(methodChipLabel(result)).toBe(`p-value: ${method}`);
    expect(pValueRowNote(result)).toBe(method);
    expect(isExactPValue(result)).toBe(exact);
  });

  test('a result without a named method keeps the earlier wording', () => {
    expect(pValueMethodOf({ p_value: '0.03' })).toBeNull();
    expect(methodChipLabel({ p_value: '0.03' })).toBe('Normal approximation');
    expect(pValueRowNote({ p_value: '0.03' })).toBe('normal approximation');
    expect(methodChipLabel({ p_value: '0.03', exact_p_value: '0.03' })).toBe('Exact p-value');
    expect(pValueRowNote({ p_value: '0.03', exact_p_value: '0.03' })).toBe('exact');
    expect(isExactPValue(null)).toBe(false);
    expect(pValueMethodOf({ p_value_method: 7 })).toBeNull();
  });

  test('the named method wins over the field the server never set for these two tests', () => {
    const result = { p_value: '0.00018', p_value_method: 'normal approximation', exact_p_value: '0.00018' };
    expect(isExactPValue(result)).toBe(false);
    expect(methodChipLabel(result)).toBe('p-value: normal approximation');
  });

  test('the tab prints these words and no longer decides the wording itself', () => {
    const tab = fs.readFileSync(path.join(__dirname, '..', 'NonParametricTests.jsx'), 'utf8');
    expect(tab).toContain('label={methodChipLabel(result)}');
    expect(tab).toContain('<strong>p-value ({pValueRowNote(result)})</strong>');
    // handed to the code export and to the debugger panel
    expect(tab.split('pValueMethod: pValueMethodOf(result),').length - 1).toBe(2);
    expect(tab).not.toContain("'Exact p-value'");
    expect(tab).not.toContain("'(normal approximation)'");
    expect(tab).not.toContain('Exact p-values are used for small samples');
  });
});
