/**
 * The number that a field holds.
 *
 * A field holds what was typed. Its text is a number when all of it is digits with an optional
 * sign, decimal point and exponent, and its value is finite. An empty field, a word and "1,5" are
 * no number, and nothing is put in their place: a missing value is not a value of 0.
 */

const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;

/** The number in the text of a field, or null when the text is no number. Spaces at its ends are not part of it. */
export const typedNumber = (text) => {
  const typed = String(text === null || text === undefined ? '' : text).trim();
  if (!A_NUMBER.test(typed)) return null;
  const value = Number(typed);
  return Number.isFinite(value) ? value : null;
};

export const A_P_VALUE_IS = 'A p-value is above 0 and at most 1.';

/** The p-value in the text of a field: a number above 0 and at most 1, or null. */
export const typedPValue = (text) => {
  const p = typedNumber(text);
  return p !== null && p > 0 && p <= 1 ? p : null;
};

export default typedNumber;
