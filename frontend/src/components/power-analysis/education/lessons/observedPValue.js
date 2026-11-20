/**
 * The p-value a visitor types into the demonstration of Lesson 9.
 *
 * The field holds what was typed. A p-value is a number above 0 and at most 1; anything else is
 * refused, and the lesson shows no power for it. The field used to replace what it could not use
 * by 0.08: a typed 0 became 0.08, and the power shown was the power for 0.08.
 */

// All of the text must match, as in the data fields of the non-parametric page.
const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;

export const P_VALUE_REFUSED = 'A p-value is above 0 and at most 1.';

/** The p-value that was typed, or null when the text is no p-value. */
export const readPValue = (text) => {
  const typed = String(text === null || text === undefined ? '' : text).trim();
  if (!A_NUMBER.test(typed)) return null;
  const p = Number(typed);
  return p > 0 && p <= 1 ? p : null;
};
