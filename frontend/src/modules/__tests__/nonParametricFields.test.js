/**
 * How a data field of /modules/nonparametric-real is read: one number on each line.
 *
 * These tests hold the function on its own. What the page does with it (what a field shows, what
 * is sent, what is refused and with which sentence) is in NonParametricFields.thePage.test.jsx.
 */
import { NEAR_THE_FIELDS, SAME_SUBJECT, readColumn, readFields, textOfColumn } from '../nonParametricFields';

const GENERIC = 'Write one number on each line.';
const COMMA = 'A decimal comma is not read: write the number with a decimal point.';
const MINUS = 'Its minus sign is not the hyphen of the keyboard: type the sign again.';
const TOO_LARGE = 'Its value is too large to be read.';

describe('a line that is a number', () => {
  test.each([
    ['0', 0], ['7', 7], ['-2', -2], ['+2', 2], ['1.5', 1.5], ['-1.5', -1.5], ['1.', 1], ['.5', 0.5], ['-.5', -0.5],
    ['1e3', 1000], ['1E3', 1000], ['1.5e-3', 0.0015], ['-2.5E+2', -250], ['.5e1', 5], ['007', 7], ['0.0', 0],
    ['1180', 1180], ['12345678901234567890', 12345678901234567890],
  ])('"%s" is read as %p', (line, value) => {
    expect(readColumn('A', line)).toEqual({ values: [value] });
  });

  test('spaces, tabs and carriage returns at the ends of a line are not part of it', () => {
    expect(readColumn('A', ' 1.5\t\r\n\t-2 \r\n3\r')).toEqual({ values: [1.5, -2, 3] });
  });

  test('empty lines after the last value are ignored, also lines of spaces', () => {
    expect(readColumn('A', '1\n2\n3\n')).toEqual({ values: [1, 2, 3] });
    expect(readColumn('A', '1\n2\n3\n\n \n\t\r\n')).toEqual({ values: [1, 2, 3] });
  });

  test('a value of 0 is a value, wherever it stands', () => {
    expect(readColumn('A', '0\n3\n0\n0')).toEqual({ values: [0, 3, 0, 0] });
  });
});

describe('a line that is no number', () => {
  test.each([
    ['1,5', COMMA], ['-0,25', COMMA], ['1,5e3', COMMA],
    ['1 000', GENERIC], ['1_000', GENERIC], ['12abc', GENERIC], ['abc', GENERIC], ['0x10', GENERIC], ['NaN', GENERIC],
    ['Infinity', GENERIC], ['-Infinity', GENERIC], ['inf', GENERIC], ['1e', GENERIC], ['e5', GENERIC], ['.', GENERIC],
    ['-', GENERIC], ['+', GENERIC], ['--2', GENERIC], ['1.2.3', GENERIC], ['1,000,000', GENERIC], ['1;2', GENERIC],
    ['2 3', GENERIC], ['1 000', GENERIC], [' 5', GENERIC], ['5​', GENERIC], ['١٢', GENERIC],
    ['１２', GENERIC], ['null', GENERIC], ['undefined', GENERIC], ['true', GENERIC], ['1/2', GENERIC], ['50%', GENERIC],
    ['−2', MINUS], ['–2.5', MINUS], ['—.5e1', MINUS], ['－2', MINUS], ['−abc', GENERIC],
    ['1e999', TOO_LARGE], ['-1e999', TOO_LARGE],
  ])('"%s" is refused', (line, why) => {
    expect(readColumn('Before/Group 1', `3\n${line}\n5`)).toEqual({
      refusal: `"Before/Group 1", line 2: "${line}" is not a number. ${why}`,
    });
  });

  test('the line is shown without the spaces at its ends, and the first such line is the one named', () => {
    expect(readColumn('Control', '1\n2\n  x1 \t\n4\ny')).toEqual({
      refusal: '"Control", line 3: "x1" is not a number. Write one number on each line.',
    });
  });

  test('an empty line before the last value is refused, and nothing after it moves up', () => {
    const refusal = '"After/Group 2", line 2 is empty, and values follow it. A missing value cannot be entered on this page: '
      + 'every line up to the last value holds one number.';
    expect(readColumn('After/Group 2', '3\n\n5')).toEqual({ refusal });
    expect(readColumn('After/Group 2', '3\n \t\n5\n')).toEqual({ refusal });
    expect(readColumn('After/Group 2', '\n3\n5')).toEqual({
      refusal: refusal.replace('line 2', 'line 1'),
    });
  });

  test('a field without a value is refused', () => {
    const refusal = '"Placebo" holds no value. Write one number on each line.';
    expect(readColumn('Placebo', '')).toEqual({ refusal });
    expect(readColumn('Placebo', '\n \n\t\r\n')).toEqual({ refusal });
    expect(readColumn('Placebo', undefined)).toEqual({ refusal });
    expect(readColumn('Placebo', null)).toEqual({ refusal });
  });
});

describe('the fields of a test', () => {
  const fields = [
    { label: 'Self Study', text: '1\n2\n3' },
    { label: 'Online Course', text: '4\n5\n6\n' },
    { label: 'In-Person', text: '7\n8' },
  ];

  test('fields of different lengths are read as they are when the test does not pair their lines', () => {
    expect(readFields('Kruskal-Wallis Test', fields, false)).toEqual({ columns: [[1, 2, 3], [4, 5, 6], [7, 8]] });
  });

  test('a test that pairs the lines refuses fields of different lengths and gives the count of each', () => {
    expect(readFields('Friedman Test', fields, true)).toEqual({
      refusal: 'The Friedman Test needs the same number of values in every field: "Self Study" has 3, "Online Course" has 3 '
        + 'and "In-Person" has 2. Line 1 of every field belongs to the same subject, line 2 to the next, and so on.',
    });
    expect(readFields('Wilcoxon Signed-Rank Test', fields.slice(1), true)).toEqual({
      refusal: 'The Wilcoxon Signed-Rank Test needs the same number of values in every field: "Online Course" has 3 '
        + 'and "In-Person" has 2. Line 1 of every field belongs to the same subject, line 2 to the next, and so on.',
    });
  });

  test('fields of the same length are read, in the order of the page', () => {
    expect(readFields('Friedman Test', fields.slice(0, 2), true)).toEqual({ columns: [[1, 2, 3], [4, 5, 6]] });
  });

  test('a line that is no number is refused before the lengths are compared, in the first field that has one', () => {
    const withAWord = [fields[0], { label: 'Online Course', text: '4\nfive\n6' }, { label: 'In-Person', text: 'x' }];
    expect(readFields('Friedman Test', withAWord, true)).toEqual({
      refusal: '"Online Course", line 2: "five" is not a number. Write one number on each line.',
    });
  });
});

describe('what the page writes into a field itself', () => {
  test('numbers become one line each, and come back as the same numbers', () => {
    const values = [1180, 0, -2, 1.5, 1e-7, 1e21, 0.1 + 0.2, -0.000001234, 123456789.123];
    const text = textOfColumn(values);
    expect(text.split('\n')).toHaveLength(values.length);
    expect(readColumn('A', text)).toEqual({ values });
  });

  test('a value that is no number becomes a line that is refused, not a line that is dropped', () => {
    expect(readColumn('Sample 1', textOfColumn([1, null, 3]))).toEqual({
      refusal: '"Sample 1", line 2: "null" is not a number. Write one number on each line.',
    });
    expect(readColumn('Sample 1', textOfColumn([1, NaN, 3]))).toEqual({
      refusal: '"Sample 1", line 2: "NaN" is not a number. Write one number on each line.',
    });
    expect(textOfColumn(undefined)).toBe('');
  });
});

test('the reading that this function replaced took the start of a line for the whole of it', () => {
  // what the page did until version 1.2.0, with every line of a field
  const before = (text) => text.split('\n').map((v) => parseFloat(v)).filter((v) => !isNaN(v));
  expect(before('1,5\n12abc\n\nabc\n7')).toEqual([1, 12, 7]);
  // the same text now: the first line that is no number is named, and no value is taken from it
  expect(readColumn('A', '1,5\n12abc\n\nabc\n7')).toEqual({
    refusal: '"A", line 1: "1,5" is not a number. A decimal comma is not read: write the number with a decimal point.',
  });
});

test('the two sentences that stand near the fields', () => {
  expect(NEAR_THE_FIELDS).toBe(
    'One number on each line, with a decimal point. A missing value cannot be entered on this page: '
    + 'every line up to the last value holds one number.'
  );
  expect(SAME_SUBJECT).toBe('Line 1 of every field belongs to the same subject, line 2 to the next, and so on.');
});
