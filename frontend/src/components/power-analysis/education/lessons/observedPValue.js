/**
 * The p-value a visitor types into the demonstration of Lesson 9.
 *
 * The field holds what was typed. A p-value is a number above 0 and at most 1; anything else is
 * refused, and the lesson shows no power for it. The field used to replace what it could not use
 * by 0.08: a typed 0 became 0.08, and the power shown was the power for 0.08.
 */
import { A_P_VALUE_IS, typedPValue } from '../../../../utils/typedNumber';

export const P_VALUE_REFUSED = A_P_VALUE_IS;

/** The p-value that was typed, or null when the text is no p-value. */
export const readPValue = typedPValue;
