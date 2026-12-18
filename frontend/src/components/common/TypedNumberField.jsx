/**
 * A field for one number.
 *
 * It holds what was typed, and hands its parent the number in its text, or null when the text is
 * no number. Nothing is put in the place of what was typed: an emptied field does not become a
 * 0, and a decimal point or a minus sign that is typed first is not lost.
 */
import React, { useEffect, useState } from 'react';
import { TextField } from '@mui/material';
import { typedNumber } from '../../utils/typedNumber';

export const A_NUMBER_IS_NEEDED = 'Enter a number.';

const TypedNumberField = ({ value, onNumber, helperText, error, inputProps, ...rest }) => {
  const [text, setText] = useState(value === null || value === undefined ? '' : String(value));

  // A number that arrives from elsewhere (a preset, a reset) is shown. What was typed is not
  // rewritten: "0.50" stays "0.50" while its number is 0.5.
  useEffect(() => {
    if (value !== null && value !== undefined && typedNumber(text) !== value) setText(String(value));
    // The text is left out of the dependencies on purpose: it changes with every key.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const held = typedNumber(text);
  return (
    <TextField
      {...rest}
      value={text}
      error={held === null || Boolean(error)}
      helperText={held === null ? A_NUMBER_IS_NEEDED : helperText}
      onChange={(event) => {
        setText(event.target.value);
        onNumber(typedNumber(event.target.value));
      }}
      inputProps={{ inputMode: 'decimal', ...(inputProps || {}) }}
    />
  );
};

export default TypedNumberField;
