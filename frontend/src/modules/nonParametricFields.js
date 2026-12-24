/**
 * The data fields of /modules/nonparametric-real: one number on each line.
 *
 * A field holds the text as it was entered, and nothing rewrites it. The text is read when
 * "Perform Test" is pressed, by readColumn, for every kind of field. A line that is no number, or
 * an empty line before the last value, stops the request. Nothing is dropped and nothing is
 * moved: in two of the page's four tests line 3 of one field and line 3 of another belong to the
 * same subject, and a value that moves up one line is then paired with another subject.
 */

// All of a line must match, and its value must be finite. Nothing else is a number.
const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
// Spaces, tabs and carriage returns at the ends of a line are not part of it.
const AT_THE_ENDS = /^[ \t\r]+|[ \t\r]+$/g;
// Signs that look like the hyphen of the keyboard and are not it: the minus sign, two hyphens of
// Unicode, the two dashes, and the small and the wide form of the hyphen.
const LOOKS_LIKE_A_MINUS = /^[−‐‑–—﹣－]/;

export const NEAR_THE_FIELDS =
  'One number on each line, with a decimal point. A missing value cannot be entered on this page: '
  + 'every line up to the last value holds one number.';
export const SAME_SUBJECT = 'Line 1 of every field belongs to the same subject, line 2 to the next, and so on.';

/** The text of a field for numbers that the page provides itself: the example data, or data handed over by another page. */
export const textOfColumn = (values) => (Array.isArray(values) ? values : []).map((value) => String(value)).join('\n');

const matches = (line) => A_NUMBER.test(line);
const isANumber = (line) => matches(line) && Number.isFinite(Number(line));

const whyNot = (line) => {
  if (matches(line)) return 'Its value is too large to be read.';
  if (line.split(',').length === 2 && isANumber(line.replace(',', '.'))) {
    return 'A decimal comma is not read: write the number with a decimal point.';
  }
  if (LOOKS_LIKE_A_MINUS.test(line) && isANumber(`-${line.slice(1)}`)) {
    return 'Its minus sign is not the hyphen of the keyboard: type the sign again.';
  }
  return 'Write one number on each line.';
};

/**
 * Read one field. The answer is { values } or { refusal }, never both.
 * Empty lines after the last value are ignored. Any other empty line, and any line that is no
 * number, is refused with the label of the field, the number of the line and the line itself.
 */
export function readColumn(label, text) {
  const lines = String(text === null || text === undefined ? '' : text)
    .split('\n')
    .map((line) => line.replace(AT_THE_ENDS, ''));
  let end = lines.length;
  while (end > 0 && lines[end - 1] === '') end -= 1;
  if (end === 0) return { refusal: `"${label}" holds no value. Write one number on each line.` };
  const values = [];
  for (let i = 0; i < end; i += 1) {
    const line = lines[i];
    if (line === '') {
      return {
        refusal: `"${label}", line ${i + 1} is empty, and values follow it. A missing value cannot be entered on this page: `
          + 'every line up to the last value holds one number.',
      };
    }
    if (!isANumber(line)) {
      return { refusal: `"${label}", line ${i + 1}: "${line}" is not a number. ${whyNot(line)}` };
    }
    values.push(Number(line));
  }
  return { values };
}

/**
 * Read every field of a test, in the order of the page. `fields` is a list of { label, text }.
 * With `sameCount`, every field must hold the same number of values: the signed-rank test and the
 * Friedman test read line i of every field as one subject.
 * The answer is { columns }, one list of numbers for each field, or { refusal }.
 */
export function readFields(testName, fields, sameCount) {
  const columns = [];
  for (let i = 0; i < fields.length; i += 1) {
    const read = readColumn(fields[i].label, fields[i].text);
    if (read.refusal) return { refusal: read.refusal };
    columns.push(read.values);
  }
  if (sameCount && new Set(columns.map((column) => column.length)).size > 1) {
    const counts = fields.map((field, i) => `"${field.label}" has ${columns[i].length}`);
    const list = `${counts.slice(0, -1).join(', ')} and ${counts[counts.length - 1]}`;
    return { refusal: `The ${testName} needs the same number of values in every field: ${list}. ${SAME_SUBJECT}` };
  }
  return { columns };
}
